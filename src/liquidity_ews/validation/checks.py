"""Benchmark / challenger checks, outcomes analysis and stability checks (2LoD).

Plain-English summary:
    This module holds the second line of defence (2LoD, the independent model
    validation function) tests that are not sensitivities. There are three families:

    * benchmark / challenger checks (BM-nn): re-perform a result another way and
      compare, for example the Decimal re-aggregation of the LCR from the raw CSVs,
      or "projection day 0 must equal today's actual LCR";
    * outcomes analysis (OA-...): compare the deposit baseline forecasts with what
      actually happened (a backtest, testing a forecast against realised values);
    * stability checks (ST-...): ratios should not jump between nearby dates outside
      the stress window, two identical runs must give identical results, and a 1%
      shock must move ratios by less than 1 percentage point.

    Every check returns rows ``{check_id, category, description, metric, value,
    tolerance, passed, evidence}`` so the report can show pass / fail against a
    stated tolerance. ``passed=None`` means "informational" (shown as INFO).

    It does not read first-line result files and does not change any configuration;
    it calls the engines through their public functions.

Regulatory basis:
    Validation design and grading follow Decision D-97 (validation independence and
    grading) in docs/decisions.md. The tolerances below (1e-9, 1e-6, $0.01, 10pp,
    50%, 1pp) are validation tolerances chosen in this code, not supervisory
    parameters. The backtest coverage bounds come from config/forecast.yaml
    (``backtest`` section).

How it fits:
    Called by :func:`liquidity_ews.validation.report.run_validation`, which grades
    failures into findings and writes the Model Validation Summary Report.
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
    """Build one result row in the common check format.

    Inputs: check id, category, description, the metric measured, its value, the
    tolerance as text, and ``passed`` (True, False, or None for informational).
    Output: a dict (a set of key-to-value pairs, like one row of a table) with a
    ``result`` label PASS / FAIL / INFO added.

    Reading tip: ``"PASS" if passed else (...)`` is a conditional expression, Python's
    one-line "if / else" that picks one of two values.
    """
    return {"check_id": cid, "category": cat, "description": desc, "metric": metric, "value": value, "tolerance": tol,
            "passed": passed, "result": "PASS" if passed else ("INFO" if passed is None else "FAIL"), "evidence": evidence}


# ----------------------------------------------------------------------------- benchmarks / challengers
def benchmark_checks(data_dir: Path, firm: FirmConfig, date: str, cfg: schema.IlstConfig, inputs: IlstInputs) -> list[dict[str, Any]]:
    """Run the benchmark and challenger checks BM-01 to BM-08 for one as-of date.

    Why: a validator must re-perform key results by an independent route and confirm
    internal identities hold (Decision D-97). A failed benchmark is graded HIGH.

    Inputs: the data folder, the firm configuration, the date, the ILST configuration
    and the prepared ILST inputs. Output: a list of check rows (see ``_row``).
    """
    rows = []
    # Step 1 (BM-01): independent re-aggregation. The validator re-runs the
    # reconciliation control (Decimal arithmetic, a separate code path from the
    # engine) and requires every check to agree within $0.01.
    rc = R.reconcile_date(data_dir, firm, date)
    rows.append(_row("BM-01", "benchmark", "Independent Decimal re-aggregation of LCR / NSFR / ladder from the raw CSVs (record -> rule -> category -> total, counts, completeness)",
                     "max |variance| USD", rc.max_abs_variance_usd, "<= $0.01 on every check", rc.passed, f"{rc.n_checks:,} checks, {rc.n_failed} failed"))
    # Step 2 (BM-02): projection day 0 must reproduce today's actual LCR, HQLA
    # (high-quality liquid assets) and TNCO (total net cash outflows) in every
    # assumptions scenario. Day 0 applies no assumptions, so any gap is a bug.
    # Reading tip: an ``import`` inside a function only loads that module when the
    # function runs (used here to avoid loading heavy modules unless needed).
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
    # Step 3 (BM-03): ILST (internal liquidity stress test) identities, every day,
    # scenario and layer:
    #   contractual flow + each behavioural module + fixed actions = stressed flow;
    #   opening cash + stressed flow + monetisation proceeds = closing cash.
    # E.PRE / E.POST are the layers before and after management actions.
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
    # Step 4 (BM-04): the ILST contractual component must equal the forecast
    # ladder's contractual cash flow (same records, aggregated by different code).
    # If intragroup (affiliate) records exist the two scopes may differ, so the
    # check becomes informational (passed=None).
    from ..forecast import ladder as L

    lad = L.build_ladder(snap, f, horizon=L.MAX_HORIZON)["ladder"]
    lad_net = (lad["contractual_inflows"] - lad["contractual_outflows"]).to_numpy() if "contractual_inflows" in lad else None
    if lad_net is not None:
        n = min(len(lad_net), 366)
        intra = inputs.pieces["affiliate"].astype(bool) if "affiliate" in inputs.pieces else None
        d = float(np.abs(np.cumsum(lad_net[:n]) - np.cumsum(inputs.contractual_daily())[:n]).max())
        rows.append(_row("BM-04", "benchmark", "ILST contractual cumulative flow vs forecast-ladder contractual cumulative flow (days 0..365)", "max abs difference USD mn", d,
                         "<= 1e-6 (informational if intragroup / excluded scopes differ)", d <= 1e-6 if intra is None or not intra.any() else None))
    # Step 5 (BM-05, BM-06): severity ordering, the combined scenario must need at
    # least as much as any single scenario; then a challenger comparison of the ILST
    # 30-day need with the LCR TNCO (different assumptions, so informational only).
    # Reading tip: ``all(... for s in singles)`` is True only if the condition holds
    # for every item; the ``for`` inside the brackets is a generator expression
    # (a list comprehension that produces values one at a time).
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
    # Step 6 (BM-07, BM-08): reverse stress. The solver finds the stress multiplier
    # m* at which the binding scenario just exhausts the buffer (or survival drops
    # below the target). Re-running at m* -0.1% and +0.1% must bracket that point.
    # Example: buffer 100; need at 0.999 m* = 99.9 and at 1.001 m* = 100.1, so
    # 99.9 < 100 <= 100.1 passes.
    # Reading tip: a ``def`` inside a function defines a helper that can see the
    # surrounding variables (``peak``, ``sid``); here ``need(m)`` gives the 30-day net stressed need at multiplier m. The buffer and the
    # need are re-derived here from the settings, not taken from the solver: the
    # governing buffer is the lower of the discounted value and the 30-day monetisable
    # amount (Decision D-141) and the need is the peak or day-30 measure (Decision D-140).
    sid = res.buffer["binding_scenario"]
    bp = RV.solve_buffer(inputs, cfg, sid)
    if bp.status == "FOUND":
        bst = cfg.settings.data["buffer"]
        ba = B.buffer_assets(inputs, cfg, cfg.scenario(sid).data)
        buf = float(ba["buffer_value"].sum())
        if bst["governing_value"] != "discounted_value":
            buf = min(buf, float(ba["monetisable_30d"].sum()))
        peak = bst["need_measure"] == "peak"

        def need(m: float) -> float:
            """Net stressed need at multiplier m: worst day 0..30 (peak) or day 30."""
            c = E.run_scenario(inputs, cfg, sid, E.PRE, m).stressed_cum[:31]
            return max(0.0, -float(c.min() if peak else c[30]))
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
    """Backtest the deposit baseline forecasts against realised balances.

    Why: outcomes analysis is one of the validation steps (Decision D-97). Each
    horizon passes when the 5-95% band coverage lies within the escalation bounds
    and the Kupiec test (a statistical test of whether the number of lower-tail
    misses is consistent with the band) does not reject at 5%. The bounds come from
    config/forecast.yaml (``backtest`` section), the band quantile from its
    ``baseline`` section. If the manifest records a stress window, the sample is
    also split pre-stress / stress window.

    Output: (check rows, the full metrics table as a DataFrame (a table of rows
    and columns, like a spreadsheet tab, from the pandas library)).
    """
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
    # Reading tip: ``itertuples`` walks a DataFrame one row at a time, giving each row
    # as an object whose columns are read as ``r.coverage``, ``r.horizon`` and so on.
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
    """Return the LCR and NSFR for each of the given dates (columns date, lcr, nsfr)."""
    fr = history.run_history(data_dir, firm, dates, workers=workers)
    return fr["ratios_timeseries"][["date", "lcr", "nsfr"]]


def stability_checks(data_dir: Path, firm: FirmConfig, date: str, cfg: schema.IlstConfig, inputs: IlstInputs, step: int = 5,
                     workers: int | None = None, max_jump_pp: float = 10.0) -> tuple[list[dict[str, Any]], pd.DataFrame]:
    """Run the stability checks ST-LCR, ST-NSFR, ST-ILST, ST-DET and ST-CONT.

    Why: a model whose outputs jump without cause, or that gives different answers
    on the same inputs, cannot be relied on (Decision D-97: a failed stability
    check is graded MEDIUM).

    Inputs: the data folder, firm, as-of date, ILST configuration and inputs;
    ``step`` samples every n-th business day; ``max_jump_pp`` is the allowed change
    in percentage points (a validation tolerance set here, default 10pp).
    Output: (check rows, the sampled time series as a DataFrame).
    Example: LCR 118% on one sampled date and 131% five business days later is a
    13pp jump, above 10pp, so ST-LCR fails (unless inside the stress window).
    """
    rows = []
    # Step 1: sample every ``step``-th date, always including the latest one.
    # Reading tip: ``dates[::step]`` is slicing; it takes every step-th item.
    # ``[*a, b]`` builds a new list from the items of a plus b.
    dates = storage.list_dates(data_dir)
    sample = dates[::step] if dates[-1] in dates[::step] else [*dates[::step], dates[-1]]
    ts = _ratio_series(data_dir, firm, sample, workers)
    st = storage.load_manifest(data_dir).get("stress", {})
    ilst_rows = []
    for d in sample:
        snap = storage.read_snapshot(data_dir, d)
        r = IR.run_ilst(snap, history.firm_for_date(firm, d), cfg, layers=(E.PRE,), detail=False, as_of=d, data_dir=data_dir)
        hl = r.headline().set_index("scenario")
        ilst_rows.append({"date": d, **{f"survival_pre_{s}": hl.loc[s, "survival_pre"] for s in hl.index}, "binding_scenario": r.buffer["binding_scenario"],
                          "buffer_surplus": float(r.buffer["surplus"]), "need_30d": float(r.buffer["need"])})
    # Step 2: join the ratio series with the ILST results by date, and flag dates in
    # the synthetic stress window (from the data manifest). Large moves there are
    # expected, so the jump checks use only pre-stress dates.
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
    # Step 3 (ST-DET): determinism, the same inputs must give identical outputs.
    # The headline table is turned into JSON text and hashed (SHA-256, a short
    # fingerprint of the content; any change gives a different hash); the two
    # fingerprints must match.
    snap = storage.read_snapshot(data_dir, date)
    f = history.firm_for_date(firm, date)
    h = []
    for _ in range(2):
        r = IR.run_ilst(snap, f, cfg, detail=False, as_of=date, inputs=inputs)
        h.append(hashlib.sha256(json.dumps(r.headline().to_dict("records"), sort_keys=True, default=str).encode()).hexdigest())
    rows.append(_row("ST-DET", "stability", "Determinism: two ILST runs on the same snapshot and configuration give identical headline outputs", "hash equal", h[0][:12], "identical", h[0] == h[1]))
    # Step 4 (ST-CONT): local continuity, a 1% deposit run-off shock (both
    # directions) must move LCR and NSFR by less than 1 percentage point.
    from . import sensitivity as S

    base, t = S.run_sensitivities(snap, f, None, date, [s for s in S.default_sensitivities(shock=0.01) if s.family == "deposit run-off"])
    mx = float(t[["d_lcr", "d_nsfr"]].abs().max().max() * 100)
    rows.append(_row("ST-CONT", "stability", "Local continuity: +/-1% deposit run-off moves LCR and NSFR by less than 1pp", "max |change| pp", mx, "< 1pp", mx < 1.0))
    return rows, series
