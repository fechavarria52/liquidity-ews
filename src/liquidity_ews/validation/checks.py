"""Benchmark / challenger checks, outcomes analysis and stability checks (2LoD).

Every check returns rows ``{check_id, category, description, metric, value, tolerance, passed, evidence}``
so the report can show pass / fail against a stated tolerance.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import history, lcr, storage
from ..config import FirmConfig
from ..controls import reconciliation as R
from ..ilst import buffer as B, engine as E, reverse as RV, run as IR, schema
from ..ilst.inputs import IlstInputs, build_inputs


def _row(cid: str, cat: str, desc: str, metric: str, value: Any, tol: str, passed: bool | None, evidence: str = "") -> dict[str, Any]:
    return {"check_id": cid, "category": cat, "description": desc, "metric": metric, "value": value, "tolerance": tol,
            "passed": passed, "result": "PASS" if passed else ("INFO" if passed is None else "FAIL"), "evidence": evidence}


# ----------------------------------------------------------------------------- benchmarks / challengers
def benchmark_checks(data_dir: Path, firm: FirmConfig, date: str, cfg: schema.IlstConfig, inputs: IlstInputs) -> list[dict[str, Any]]:
    rows = []
    # 1. independent re-aggregation (reconciliation control re-run by the validator)
    rc = R.reconcile_date(data_dir, firm, date)
    rows.append(_row("BM-01", "benchmark", "Independent Decimal re-aggregation of LCR / NSFR / ladder from the raw CSVs (record -> rule -> category -> total, counts, completeness)",
                     "max |variance| USD", rc.max_abs_variance_usd, "<= $0.01 on every check", rc.passed, f"{rc.n_checks:,} checks, {rc.n_failed} failed"))
    # 2. projection day 0 = actual
    from ..forecast import assumptions as fa, projection

    f = history.firm_for_date(firm, date)
    snap = storage.read_snapshot(data_dir, date)
    base = lcr.compute_lcr(snap, f, as_of=date)
    s = fa.load_settings()
    t = fa.load_assumptions(s)
    worst = 0.0
    for sc in fa.scenarios(t):
        p = projection.run_projection(snap, f, sc, s, t, horizon=1, base_lcr=base, workers=1, as_of=date).path.set_index("day").loc[0]
        worst = max(worst, abs(p["lcr"] - base.ratio) / abs(base.ratio), abs(p["hqla"] - base.hqla["hqla"]) / base.hqla["hqla"], abs(p["tnco"] - base.tnco) / base.tnco)
    rows.append(_row("BM-02", "benchmark", "Projection day 0 reproduces the actual LCR, HQLA and TNCO (every assumptions scenario)", "max relative difference", worst, "<= 1e-9", worst <= 1e-9))
    # 3. ILST waterfall identity and contractual / behavioural separation
    worst = 0.0
    for sid in cfg.scenario_ids():
        for layer in (E.PRE, E.POST):
            r = E.run_scenario(inputs, cfg, sid, layer)
            dl = r.daily()
            parts = dl["contractual_cum"] + sum(dl[f"{k}_cum"] for k in r.modules) + sum(dl[f"action_{k}_cum"] for k in r.actions_fixed)
            worst = max(worst, float((parts - pd.Series(r.stressed_cum[: len(dl)])).abs().max()))
            fund = r.funding.proceeds.sum(axis=1).cumsum().to_numpy()[: len(dl)]
            worst = max(worst, float(np.abs(r.cash0 + r.stressed_cum[: len(dl)] + fund - r.funding.closing[: len(dl)]).max()))
    rows.append(_row("BM-03", "benchmark", "ILST: contractual + each behavioural module (+ actions) = stressed flow; opening + flow + monetisation = closing, every day / scenario / layer",
                     "max abs difference USD mn", worst, "<= 1e-6", worst <= 1e-6))
    # 4. ILST contractual component equals the forecast ladder's contractual cash flow (same records, other aggregation)
    from ..forecast import ladder as L

    lad = L.build_ladder(snap, f, horizon=L.MAX_HORIZON)["ladder"]
    lad_net = (lad["contractual_inflows"] - lad["contractual_outflows"]).to_numpy() if "contractual_inflows" in lad else None
    if lad_net is not None:
        n = min(len(lad_net), 366)
        intra = inputs.pieces["affiliate"].astype(bool) if "affiliate" in inputs.pieces else None
        d = float(np.abs(np.cumsum(lad_net[:n]) - np.cumsum(inputs.contractual_daily())[:n]).max())
        rows.append(_row("BM-04", "benchmark", "ILST contractual cumulative flow vs forecast-ladder contractual cumulative flow (days 0..365)", "max abs difference USD mn", d,
                         "<= 1e-6 (informational if intragroup / excluded scopes differ)", d <= 1e-6 if intra is None or not intra.any() else None))
    # 5. severity ordering and LCR challenger
    res = IR.run_ilst(snap, f, cfg, layers=(E.PRE,), detail=False, as_of=date, inputs=inputs)
    bs = res.buffer["by_scenario"].set_index("scenario")
    if "COMBINED" in bs.index:
        singles = [s for s in bs.index if s != "COMBINED"]
        ok = all(bs.loc["COMBINED", "need"] >= bs.loc[s, "need"] - 1e-6 for s in singles)
        rows.append(_row("BM-05", "benchmark", "Scenario severity: combined 30-day net stressed need >= each single scenario", "combined need - max single",
                         float(bs.loc["COMBINED", "need"] - max(bs.loc[s, "need"] for s in singles)), ">= 0", ok))
    rows.append(_row("BM-06", "challenger", "ILST binding 30-day net stressed need vs LCR total net cash outflow (different assumptions; ratio informational)",
                     "need / TNCO", float(res.buffer["need"]) / base.tnco, "informational", None,
                     f"need {res.buffer['need']:,.0f} vs TNCO {base.tnco:,.0f}; buffer {res.buffer['buffer']:,.0f} vs HQLA {base.hqla['hqla']:,.0f}"))
    # 6. reverse stress reproduces its breaking point (binding scenario)
    sid = res.buffer["binding_scenario"]
    bp = RV.solve_buffer(inputs, cfg, sid)
    if bp.status == "FOUND":
        buf = float(B.buffer_assets(inputs, cfg, cfg.scenario(sid).data)["buffer_value"].sum())
        need = lambda m: max(0.0, -float(E.run_scenario(inputs, cfg, sid, E.PRE, m).stressed_cum[30]))  # noqa: E731
        lo, hi = need(bp.multiplier * 0.999), need(bp.multiplier * 1.001)
        ok = lo < buf <= hi
        rows.append(_row("BM-07", "benchmark", f"Reverse stress ({sid}, buffer): need(m*-0.1%) < buffer <= need(m*+0.1%)", "multiplier m*", bp.multiplier, "bracket within +/-0.1%", ok,
                         f"need {lo:,.1f} / {hi:,.1f} vs buffer {buf:,.1f}"))
    bs2 = RV.solve_survival(inputs, cfg, sid, E.PRE)
    if bs2.status == "FOUND":
        tgt = int(cfg.settings.data["survival_target_days"])
        w_lo = E.run_scenario(inputs, cfg, sid, E.PRE, bs2.multiplier * 0.999).wall_day
        w_hi = E.run_scenario(inputs, cfg, sid, E.PRE, bs2.multiplier * 1.001).wall_day
        ok = (w_lo is None or w_lo >= tgt) and (w_hi is not None and w_hi < tgt)
        rows.append(_row("BM-08", "benchmark", f"Reverse stress ({sid}, survival < {tgt}d): bracket reproduces the breaking point", "multiplier m*", bs2.multiplier,
                         "bracket within +/-0.1%", ok, f"wall day {w_lo} / {w_hi}"))
    return rows


# ----------------------------------------------------------------------------- outcomes analysis
def outcomes_analysis(data_dir: Path) -> tuple[list[dict[str, Any]], pd.DataFrame]:
    from ..forecast import assumptions as fa, backtest, baseline

    s = fa.load_settings()
    bt = s.section("backtest")
    panel = baseline.deposit_panel(data_dir)
    b = baseline.run_baseline(panel, horizons=bt["horizons"], settings=s)
    v = backtest.attach_realised(b["baseline_forecasts"], panel)
    kw = dict(lower_q=float(s.section("baseline")["lower_q"]), coverage_target=float(bt["coverage_target"]),
              escalate_below=float(bt["coverage_escalate_below"]), escalate_above=float(bt["coverage_escalate_above"]))
    man = storage.load_manifest(data_dir)
    st = man.get("stress", {})
    parts = [backtest.metrics(v, **kw).assign(sample="all")]
    if st.get("enabled"):
        parts.append(backtest.metrics(v[v["target_date"] < st["start"]], **kw).assign(sample="pre-stress"))
        parts.append(backtest.metrics(v[v["target_date"] >= st["start"]], **kw).assign(sample="stress window"))
    m = pd.concat(parts, ignore_index=True)
    allm = m[m["segment"] == "ALL"]
    rows = []
    for r in allm.itertuples(index=False):
        if r.n_banded == 0:
            continue
        ok = (kw["escalate_below"] <= r.coverage <= kw["escalate_above"]) and not r.kupiec_reject_5pct
        rows.append(_row(f"OA-{r.sample}-{r.horizon}", "outcomes", f"Deposit baseline backtest, {r.sample}, horizon {r.horizon} business days: 5-95% band coverage and Kupiec lower-tail test",
                         "coverage / lower-tail exceedance rate / Kupiec p", f"{r.coverage:.3f} / {r.exceed_rate:.3f} / {r.kupiec_pvalue:.2g}",
                         f"coverage in [{kw['escalate_below']:.2f}, {kw['escalate_above']:.2f}] and Kupiec p >= 0.05", bool(ok),
                         f"n={r.n_banded}, MAPE {r.mape:.4f}, bias {r.bias:+.4f}"))
    rows.append(_row("OA-ILST", "outcomes", "ILST behavioural parameters: no outcomes analysis possible (no observed stress outflows by segment; synthetic data)",
                     "n/a", None, "n/a", None, "limitation L-ILST-CAL"))
    return rows, m


# ----------------------------------------------------------------------------- stability
def _ratio_series(data_dir: Path, firm: FirmConfig, dates: list[str], workers: int | None) -> pd.DataFrame:
    fr = history.run_history(data_dir, firm, dates, workers=workers)
    return fr["ratios_timeseries"][["date", "lcr", "nsfr"]]


def stability_checks(data_dir: Path, firm: FirmConfig, date: str, cfg: schema.IlstConfig, inputs: IlstInputs, step: int = 5,
                     workers: int | None = None, max_jump_pp: float = 10.0) -> tuple[list[dict[str, Any]], pd.DataFrame]:
    rows = []
    dates = storage.list_dates(data_dir)
    sample = dates[::step] if dates[-1] in dates[::step] else [*dates[::step], dates[-1]]
    ts = _ratio_series(data_dir, firm, sample, workers)
    st = storage.load_manifest(data_dir).get("stress", {})
    ilst_rows = []
    for d in sample:
        snap = storage.read_snapshot(data_dir, d)
        r = IR.run_ilst(snap, history.firm_for_date(firm, d), cfg, layers=(E.PRE,), detail=False, as_of=d)
        hl = r.headline().set_index("scenario")
        ilst_rows.append({"date": d, **{f"survival_pre_{s}": hl.loc[s, "survival_pre"] for s in hl.index}, "binding_scenario": r.buffer["binding_scenario"],
                          "buffer_surplus": float(r.buffer["surplus"]), "need_30d": float(r.buffer["need"])})
    series = ts.merge(pd.DataFrame(ilst_rows), on="date")
    series["in_stress_window"] = (series["date"] >= st["start"]) if st.get("enabled") else False
    pre = series[~series["in_stress_window"]]
    for col in ("lcr", "nsfr"):
        jump = float(pre[col].diff().abs().max() * 100) if len(pre) > 1 else 0.0
        rows.append(_row(f"ST-{col.upper()}", "stability", f"{col.upper()} change between consecutive sampled dates (every {step} business days) outside the stress window",
                         "max |change| pp", jump, f"<= {max_jump_pp:g}pp", jump <= max_jump_pp, f"{len(pre)} pre-stress dates"))
    j = float(pre["buffer_surplus"].pct_change().abs().replace([np.inf], np.nan).max()) if len(pre) > 1 else 0.0
    rows.append(_row("ST-ILST", "stability", "ILST binding buffer surplus relative change between consecutive sampled pre-stress dates", "max |relative change|", j,
                     "<= 0.50", bool(j <= 0.5)))
    # determinism: same inputs -> identical outputs
    snap = storage.read_snapshot(data_dir, date)
    f = history.firm_for_date(firm, date)
    h = []
    for _ in range(2):
        r = IR.run_ilst(snap, f, cfg, detail=False, as_of=date, inputs=inputs)
        h.append(hashlib.sha256(json.dumps(r.headline().to_dict("records"), sort_keys=True, default=str).encode()).hexdigest())
    rows.append(_row("ST-DET", "stability", "Determinism: two ILST runs on the same snapshot and configuration give identical headline outputs", "hash equal", h[0][:12], "identical", h[0] == h[1]))
    # local continuity: a 1% deposit shock moves the ratios by less than 1pp
    from . import sensitivity as S

    base, t = S.run_sensitivities(snap, f, None, date, [s for s in S.default_sensitivities(shock=0.01) if s.family == "deposit run-off"])
    mx = float(t[["d_lcr", "d_nsfr"]].abs().max().max() * 100)
    rows.append(_row("ST-CONT", "stability", "Local continuity: +/-1% deposit run-off moves LCR and NSFR by less than 1pp", "max |change| pp", mx, "< 1pp", mx < 1.0))
    return rows, series
