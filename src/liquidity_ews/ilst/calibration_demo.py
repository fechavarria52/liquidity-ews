"""Demonstration calibration of the ILST deposit run-off curves on the synthetic history (a side report only).

Plain-English summary:
    The stress test assumes how fast each group of deposits leaves (the
    deposit_decay curves in config/ilst/*.yaml). This module shows how those
    curves would be calibrated from a deposit history: it adds up each deposit
    group's balance on every date, measures the worst drop seen over 1, 7, 30
    and 90 days, and uses that as a fitted curve. It then tests the method the
    sound way: fit on the earlier part of the history, check against the later
    part. Finally it reruns the stress test with the fitted curves to show the
    before and after.

    It never changes a configuration file or a stored result. Every output is
    labeled "demonstration calibration on synthetic data": fitting to synthetic
    data only reproduces the generator's own assumptions, so these curves are
    not evidence about a real bank (issue ISS-02 stays open).

Regulatory basis:
    12 CFR 252.35(a)(7)(ii) (CRO approval of the stress-test assumptions, as
    recorded in Decision D-80). Owner's choice of 2026-12-17: run the
    demonstration, labeled as such (Decision D-185). The held-out test follows
    Decision D-173.

How it fits:
    Called by the ``ilst-calibrate-demo`` command (cli_owner.py). It reads the
    stored FR 2052a snapshots through :func:`liquidity_ews.ilst.inputs.build_inputs`
    and segments deposits with the same rule as the engine
    (:func:`liquidity_ews.ilst.modules.assign_segments`).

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
from .inputs import build_inputs, payment_services_exclusions
from .modules import assign_segments
from .run import run_ilst
from .schema import DEFAULT_DIR, load_config

#: The label every output of this module carries (Decision D-185).
LABEL = "demonstration calibration on synthetic data"
#: The scenario whose deposit segments define the groups (every scenario file lists the same segment labels).
SEGMENT_SCENARIO = "IDIOSYNCRATIC"
#: Horizons (calendar days) fitted: the curve points up to 90 days. The 365-day point cannot be seen in a
#: 250-business-day history, so it keeps today's value (raised, if needed, so the curve never falls).
FIT_HORIZONS = (1, 7, 30, 90)


def segment_balances(data_dir: Path, dates: list[str], firm: FirmConfig) -> pd.DataFrame:
    """Each deposit group's total balance (USD mn) on every date: one row per date, one column per group.

    Why: the run-off of a group is the fall in its balance, so the balances are
    the raw material of the calibration (Decision D-185).
    Example: on 2026-12-10 the "financial" group holds about 16,298 USD mn.
    """
    cfg = load_config()
    st = cfg.settings.data
    segs = cfg.scenario(SEGMENT_SCENARIO).data["modules"]["deposit_decay"]["segments"]
    labels = [s.get("label", f"segment {i}") for i, s in enumerate(segs)]
    rows = []
    for d in dates:
        snap = storage.read_snapshot(data_dir, d)
        # Reading tip: dataclasses.replace copies a dataclass with one field changed (here the as-of date).
        f = dataclasses.replace(firm, as_of_date=dt.date.fromisoformat(d))
        inp = build_inputs(snap, f, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], d, None,
                           payment_services_exclusions(st["buffer"]))
        p = inp.pieces[inp.pieces["owner"] == "deposit_decay"]
        seg = assign_segments(p, segs, "deposit_decay")
        g = pd.Series(p["amount_usd"].to_numpy(float)).groupby(seg).sum()
        rows.append({"date": d, **{labels[k]: float(v) for k, v in g.items()}})
    return pd.DataFrame(rows).set_index("date").fillna(0.0)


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


def before_after(data_dir: Path, as_of: str, firm: FirmConfig, curves: pd.DataFrame) -> pd.DataFrame:
    """Stress-test headline per scenario with today's curves and with the fitted curves (PRE actions).

    The fitted curves go into a temporary copy of config/ilst, never the real files.
    """
    snap = storage.read_snapshot(data_dir, as_of)
    cols = ["scenario", "survival_pre", "net_stressed_need_30d", "buffer", "surplus"]
    before = run_ilst(snap, firm, load_config(), layers=("PRE",), detail=False, as_of=as_of, data_dir=data_dir).headline()[cols]
    tmp = Path(tempfile.mkdtemp(prefix="ilst_demo_"))
    try:
        shutil.copytree(DEFAULT_DIR, tmp / "ilst")
        for f in (tmp / "ilst").glob("*.yaml"):
            d = yaml.safe_load(f.read_text())
            mods = d.get("modules") or {}
            if "deposit_decay" not in mods:
                continue
            for s in mods["deposit_decay"]["segments"]:
                if s.get("label") in curves.index:
                    new = {h: round(float(curves.loc[s["label"], h]), 4) for h in FIT_HORIZONS}
                    old365 = s["curve"].get(365)
                    if old365 is not None:
                        new[365] = max(float(old365), max(new.values()))
                    s["curve"] = new
            f.write_text(yaml.safe_dump(d, sort_keys=False))
        after = run_ilst(snap, firm, load_config(tmp / "ilst" / "settings.yaml"), layers=("PRE",), detail=False, as_of=as_of,
                         data_dir=data_dir).headline()[cols]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    m = before.merge(after, on="scenario", suffixes=("_before", "_after"))
    m.insert(0, "label", LABEL)
    return m


def current_curves() -> pd.DataFrame:
    """Today's deposit curves per scenario and group, for the side-by-side table."""
    cfg = load_config()
    rows = []
    for sid in cfg.scenario_ids():
        for s in cfg.scenario(sid).data["modules"]["deposit_decay"]["segments"]:
            rows.append({"scenario": sid, "segment": s.get("label"), **{f"d{h}": s["curve"].get(h) for h in FIT_HORIZONS}})
    return pd.DataFrame(rows)


def run(data_dir: Path, as_of: str, firm: FirmConfig, dates: list[str], out_dir: Path,
        estimation_days: int = HOLDOUT_ESTIMATION_DAYS) -> dict[str, Any]:
    """Write the side report (balances, fitted curves, held-out test, before / after) into ``out_dir``; returns a summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bal = segment_balances(data_dir, dates, firm)
    curves = fit(bal)
    ho = holdout(bal, estimation_days)
    ba = before_after(data_dir, as_of, firm, curves)
    for name, df in (("segment_balances", bal), ("fitted_curves", curves), ("holdout_test", ho), ("before_after", ba),
                     ("current_curves", current_curves())):
        df = df.copy()
        df.insert(0, "label", LABEL) if "label" not in df.columns else None
        df.to_csv(out_dir / f"{name}.csv", index=name in ("segment_balances", "fitted_curves"))
    n_fail = int((ho["result"] == "FAIL").sum())
    return {"label": LABEL, "as_of": as_of, "dates": len(dates), "estimation_days": estimation_days,
            "holdout_failures": n_fail, "holdout_checks": int((ho["result"] != "NOT TESTED").sum()),
            "conclusion": ("The curves fitted on the earlier part were beaten by later data: the fit does not hold out of sample."
                           if n_fail else "The fitted curves held on the later data."),
            "out_dir": str(out_dir)}
