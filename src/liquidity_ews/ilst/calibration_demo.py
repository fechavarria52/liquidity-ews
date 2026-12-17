"""Demonstration calibration of three ILST run-off curves on the synthetic history (deposits, wholesale funding, committed facilities).

Plain-English summary:
    The stress test assumes how fast deposits leave (deposit_decay), how much
    wholesale funding is not rolled over (wholesale_rollover) and how much of
    the committed lines customers draw (facility_drawdown); each is a curve in
    config/ilst/*.yaml. This module shows how those curves would be calibrated
    from a history: it adds up each group's balance on every date (for
    facilities, the undrawn amount), measures the worst drop seen over 1, 7,
    30 and 90 days, and uses that as a fitted curve. It tests the method the
    sound way: fit on the earlier part of the history, check against the later
    part. Finally it reruns the stress test with the fitted curves, one module
    at a time and all three together, to show the before and after.

    It never changes a configuration file or a stored result. Every output is
    labeled "demonstration calibration on synthetic data": fitting to synthetic
    data only reproduces the generator's own assumptions, so these curves are
    not evidence about a real bank (issue ISS-02 stays open). For wholesale
    funding a fall in the balance is used as a stand-in for funding not rolled
    over; a real calibration would follow each maturing trade (Decision D-186).

Regulatory basis:
    12 CFR 252.35(a)(7)(ii) (CRO approval of the stress-test assumptions, as
    recorded in Decision D-80). Owner's choices of 2026-12-17: run the
    demonstration, labeled as such (Decision D-185), show it inside the EUC
    and extend it to wholesale funding and committed facilities (D-186). The
    held-out test follows Decision D-173.

How it fits:
    Called by the ``ilst-calibrate-demo`` command (cli_owner.py). It reads the
    stored FR 2052a snapshots through :func:`liquidity_ews.ilst.inputs.build_inputs`
    and groups records with the same rule as the engine
    (:func:`liquidity_ews.ilst.modules.assign_segments`). The workbook shows
    the result on the "ILST Calibration Demo" tab and recomputes the fit by
    formula (workbook/report_sheets.py).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ilst-calibrate-demo --date 2026-12-10``
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import shutil
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from .. import storage
from ..config import FirmConfig
from ..forecast.recalibration import HOLDOUT_ESTIMATION_DAYS
from .inputs import FACILITY_PRODUCTS, build_inputs, payment_services_exclusions
from .modules import assign_segments
from .run import run_ilst
from .schema import DEFAULT_DIR, load_config


#: The label every output of this module carries (Decision D-185).
LABEL = "demonstration calibration on synthetic data"
#: The scenario whose segments define the groups (every scenario file lists the same segment labels).
SEGMENT_SCENARIO = "IDIOSYNCRATIC"
#: The ILST modules calibrated, in the order shown (Decision D-186). Each has a run-off curve per group.
MODULES = ("deposit_decay", "wholesale_rollover", "facility_drawdown")
#: Plain names of the modules for reports and the workbook.
MODULE_NAMES = {"deposit_decay": "Deposits leaving", "wholesale_rollover": "Wholesale funding not rolled over",
                "facility_drawdown": "Committed lines drawn"}
#: Horizons (calendar days) fitted: the curve points up to 90 days. The 365-day point cannot be seen in a
#: 250-business-day history, so it keeps today's value (raised, if needed, so the curve never falls).
FIT_HORIZONS = (1, 7, 30, 90)


def module_balances(data_dir: Path, dates: list[str], firm: FirmConfig) -> dict[str, pd.DataFrame]:
    """Each group's total balance (USD mn) on every date, per module: one table per module, one row per date, one column per group.

    Why: the run-off of a group is the fall in its balance, so the balances are
    the raw material of the calibration (Decisions D-185, D-186). Deposits and
    wholesale funding come from the ladder pieces the engine owns per module;
    committed facilities from the undrawn amounts (the engine's contingent items).
    Example: on 2026-12-10 the deposit group "financial" holds about 16,298 USD mn.
    """
    cfg = load_config()
    st = cfg.settings.data
    mods = cfg.scenario(SEGMENT_SCENARIO).data["modules"]
    rows: dict[str, list[dict[str, Any]]] = {m: [] for m in MODULES}
    for d in dates:
        snap = storage.read_snapshot(data_dir, d)
        # Reading tip: dataclasses.replace copies a dataclass with one field changed (here the as-of date).
        f = dataclasses.replace(firm, as_of_date=dt.date.fromisoformat(d))
        inp = build_inputs(snap, f, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], d, None,
                           payment_services_exclusions(st["buffer"]))
        for m in MODULES:
            segs = mods[m]["segments"]
            labels = [s.get("label", f"segment {i}") for i, s in enumerate(segs)]
            if m == "facility_drawdown":
                p = inp.contingent[inp.contingent["product"].isin(FACILITY_PRODUCTS)]
            else:
                p = inp.pieces[inp.pieces["owner"] == m]
            seg = assign_segments(p, segs, m)
            g = pd.Series(p["amount_usd"].to_numpy(float)).groupby(seg).sum()
            rows[m].append({"date": d, **{labels[k]: float(v) for k, v in g.items()}})
    out = {}
    for m in MODULES:
        labels = [s.get("label", f"segment {i}") for i, s in enumerate(mods[m]["segments"])]
        df = pd.DataFrame(rows[m]).set_index("date")
        # Step: keep every group the engine knows, in config order; a group with no balance on any date is left out.
        out[m] = df[[c for c in labels if c in df.columns]].fillna(0.0)
    return out


def segment_balances(data_dir: Path, dates: list[str], firm: FirmConfig) -> pd.DataFrame:
    """Each deposit group's balance on every date (the deposit part of :func:`module_balances`)."""
    return module_balances(data_dir, dates, firm)["deposit_decay"]


def runoffs(bal: pd.DataFrame, h: int) -> pd.DataFrame:
    """Share of each group's balance gone ``h`` calendar days later, for every start date that has a date that far ahead.

    Example: a balance of 100 that is 93 thirty days later gives 0.07; a rise gives 0.
    """
    idx = pd.to_datetime(bal.index)
    out = {}
    for i, t in enumerate(idx):
        j = idx.searchsorted(t + pd.Timedelta(days=h))
        if j >= len(idx):
            break
        # Step: a fall counts as run-off; a rise counts as zero (clip at 0).
        out[bal.index[i]] = (1 - bal.iloc[j] / bal.iloc[i]).clip(lower=0)
    return pd.DataFrame(out).T


def fit(bal: pd.DataFrame) -> pd.DataFrame:
    """Fitted curve per group: the worst run-off seen at each horizon, made never to fall as the horizon grows.

    Why: a stress curve is a worst case, so the largest observed drop is used;
    a cumulative run-off cannot shrink at a longer horizon, so a running
    maximum across horizons is taken (Decision D-185).
    """
    f = pd.DataFrame({h: runoffs(bal, h).max() for h in FIT_HORIZONS})
    return f.cummax(axis=1).fillna(0.0)


def holdout(bal: pd.DataFrame, estimation_days: int = HOLDOUT_ESTIMATION_DAYS) -> pd.DataFrame:
    """Fit on the first ``estimation_days`` dates, then check the later dates: does any later drop beat the fitted curve?

    Why: the sound test of Decision D-173: a curve is only trusted if it was
    not beaten by data it never saw. Output: one row per group and horizon with
    the fitted value, the worst later drop and PASS / FAIL.
    """
    fitted = fit(bal.iloc[:estimation_days])
    later = bal.iloc[estimation_days:]
    rows = []
    for h in FIT_HORIZONS:
        worst = runoffs(later, h).max() if len(later) else pd.Series(dtype=float)
        for g in fitted.index:
            w = float(worst.get(g, float("nan")))
            rows.append({"segment": g, "horizon_days": h, "fitted_share": float(fitted.loc[g, h]), "worst_later_share": w,
                         "result": "NOT TESTED" if pd.isna(w) else ("PASS" if w <= fitted.loc[g, h] + 1e-12 else "FAIL")})
    return pd.DataFrame(rows)


def _apply(curve_dir: Path, curves: dict[str, pd.DataFrame]) -> None:
    """Write fitted curves into a copy of config/ilst (never the real files): points up to 90 days replaced, 365 kept or raised."""
    for f in curve_dir.glob("*.yaml"):
        d = yaml.safe_load(f.read_text())
        mods = d.get("modules") or {}
        changed = False
        for m, fitted in curves.items():
            if m not in mods:
                continue
            for s in mods[m]["segments"]:
                if s.get("label") in fitted.index:
                    new = {h: round(float(fitted.loc[s["label"], h]), 4) for h in FIT_HORIZONS}
                    # Step: points beyond 90 days cannot be seen in the history: keep them, raised if needed so the curve never falls.
                    for h, v in s["curve"].items():
                        if int(h) > max(FIT_HORIZONS):
                            new[int(h)] = max(float(v), max(new.values()))
                    s["curve"] = new
                    changed = True
        if changed:
            f.write_text(yaml.safe_dump(d, sort_keys=False))


def before_after(data_dir: Path, as_of: str, firm: FirmConfig, curves: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Stress-test headline per scenario with today's curves, each module's fitted curves alone, and all three together (PRE actions).

    The fitted curves go into a temporary copy of config/ilst, never the real files.
    Output: long table with columns label, applied, scenario, survival_pre, net_stressed_need_30d, buffer, surplus.
    """
    snap = storage.read_snapshot(data_dir, as_of)
    cols = ["scenario", "survival_pre", "net_stressed_need_30d", "buffer", "surplus"]
    variants = [("today", {})] + [(m, {m: curves[m]}) for m in MODULES] + [("all three", curves)]
    out = []
    for name, cv in variants:
        tmp = Path(tempfile.mkdtemp(prefix="ilst_demo_"))
        try:
            shutil.copytree(DEFAULT_DIR, tmp / "ilst")
            _apply(tmp / "ilst", cv)
            h = run_ilst(snap, firm, load_config(tmp / "ilst" / "settings.yaml"), layers=("PRE",), detail=False, as_of=as_of,
                         data_dir=data_dir).headline()[cols].copy()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        h.insert(0, "applied", name)
        out.append(h)
    m = pd.concat(out, ignore_index=True)
    m["survival_pre"] = m["survival_pre"].astype(str)
    m.insert(0, "label", LABEL)
    return m


def current_curves() -> pd.DataFrame:
    """Today's curves per scenario, module and group, for the side-by-side table."""
    cfg = load_config()
    rows = []
    for sid in cfg.scenario_ids():
        mods = cfg.scenario(sid).data["modules"]
        for m in MODULES:
            for s in mods[m]["segments"]:
                rows.append({"scenario": sid, "module": m, "segment": s.get("label"),
                             **{f"d{h}": _curve_at(s["curve"], h) for h in FIT_HORIZONS}})
    return pd.DataFrame(rows)


def _curve_at(curve: dict, h: int) -> float:
    """A curve's value at horizon h: the last point at or before h (0 before the first point).

    Example: curve {7: 0.20, 30: 0.40} gives 0 at day 1, 0.20 at day 7 and 0.40 at day 90.
    Display only: the engine's own reading of a curve is in ilst/modules.py.
    """
    pts = sorted((int(k), float(v)) for k, v in curve.items())
    vals = [v for k, v in pts if k <= h]
    return vals[-1] if vals else 0.0


def run(data_dir: Path, as_of: str, firm: FirmConfig, dates: list[str], out_dir: Path,
        estimation_days: int = HOLDOUT_ESTIMATION_DAYS) -> dict[str, Any]:
    """Write the side report (balances, fitted curves, held-out test, before / after, per module) into ``out_dir``; returns a summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bals = module_balances(data_dir, dates, firm)
    curves = {m: fit(b) for m, b in bals.items()}
    hos = []
    for m, b in bals.items():
        ho = holdout(b, estimation_days)
        ho.insert(0, "module", m)
        hos.append(ho)
        df = b.copy()
        df.insert(0, "label", LABEL)
        df.to_csv(out_dir / f"balances_{m}.csv")
    ho = pd.concat(hos, ignore_index=True)
    fc = pd.concat([c.assign(module=m) for m, c in curves.items()])
    fc.index.name = "segment"
    ba = before_after(data_dir, as_of, firm, curves)
    for name, df in (("fitted_curves", fc.reset_index()), ("holdout_test", ho), ("before_after", ba), ("current_curves", current_curves())):
        df = df.copy()
        if "label" not in df.columns:
            df.insert(0, "label", LABEL)
        df.to_csv(out_dir / f"{name}.csv", index=False)
    tested = ho[ho["result"] != "NOT TESTED"]
    per = {m: {"failures": int((g["result"] == "FAIL").sum()), "checks": int(len(g))} for m, g in tested.groupby("module")}
    n_fail = int((tested["result"] == "FAIL").sum())
    return {"label": LABEL, "as_of": as_of, "dates": len(dates), "estimation_days": estimation_days,
            "modules": list(MODULES), "per_module": per,
            "holdout_failures": n_fail, "holdout_checks": int(len(tested)),
            "conclusion": ("Curves fitted on the earlier part were beaten by later data: the fit does not hold out of sample."
                           if n_fail else "The fitted curves held on the later data."),
            "out_dir": str(out_dir)}
