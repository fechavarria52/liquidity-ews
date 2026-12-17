"""Recalibrate the deposit baseline on a supplied deposit history and say whether its use limit may be lifted (counsel register Q-067).

Plain-English summary:
    The deposit baseline's backtest fails the Kupiec test, so its use is
    limited (statuses it drives alone are capped, Decision D-158). This module
    is the routine that can end that limit on evidence. It takes a deposit
    history (a CSV file in the layout below, so actual data can be loaded
    later), re-runs the baseline on it, re-estimates the band widening
    multiplier, re-runs the backtest with the Kupiec test, and writes a before
    and after report with one plain conclusion: the use limit MAY or MAY NOT be
    lifted.

    It never lifts the limit and never changes a configuration file. Lifting is
    a human decision, recorded in the audit chain with the
    ``baseline-use-limit decide`` command, and the setting
    ``baseline_use_limit.enabled`` in config/thresholds.yaml is then changed by
    a person (that change is itself logged as an ASSUMPTION_CHANGE).

    Input layout (CSV, one row per date and segment):

    ======== ============================================================
    column   meaning
    ======== ============================================================
    date     business date, YYYY-MM-DD
    segment  deposit segment, for example ``O.D.1|Retail|FDIC``
    balance  end-of-day balance, one currency unit for the whole file
    label    optional: ``SYNTHETIC`` or ``ACTUAL`` (the file must use one)
    ======== ============================================================

    A file without a ``label`` column is treated as SYNTHETIC, so it can never
    by accident support lifting the limit.

Regulatory basis:
    Counsel register Q-067 (owner option 3, Decision D-158): SR 26-2 names
    recalibration as a response to persistent deviations and ties "placing
    limits on model use" to use before validation is complete (counsel's
    recommended reading of non-binding guidance, not settled law). The exit
    criterion of interim control IC-01 is "empirical backtesting against actual
    deposit outflow data" (``docs/interim_controls.csv``). The pass test is the
    validation check of Decision D-104: band coverage within the escalation
    bounds and a Kupiec p-value of at least ``backtest.kupiec_p`` at every
    backtest horizon (``config/forecast.yaml``).

    Held-out mode (:func:`holdout`, owner decision 6b of 2026-12-16, Decision
    D-173): the band multiplier and the band offsets are estimated on the
    earlier part of the history only (default the first 150 business days),
    and the Kupiec backtest is run only on the later, held-out part. Nothing
    from the held-out part reaches the calibration: the multiplier is chosen
    on the estimation window alone, and the residual pools behind the bands
    are frozen at its last date. The point forecasts still move with the
    balances known at each origin, as in production.

How it fits:
    Uses :mod:`.baseline`, :mod:`.backtest` and :mod:`.band_calibration`. Called
    by the ``baseline-recalibrate`` command (:mod:`liquidity_ews.cli_owner`).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews baseline-recalibrate --from-snapshots``
    (add ``--holdout`` for the held-out mode of D-173)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import assumptions as A
from . import backtest as BT
from . import band_calibration as BC
from . import baseline

#: Default length of the estimation window of the held-out mode, in business days (owner decision 6b,
#: Decision D-173). A method setting, not a supervisory parameter; the command takes another value.
HOLDOUT_ESTIMATION_DAYS = 150

LABELS = ("SYNTHETIC", "ACTUAL")
HISTORY_COLUMNS = ("date", "segment", "balance")


def load_history(path: str | Path) -> tuple[pd.DataFrame, str]:
    """Read a deposit history CSV (layout in the module docstring) into a panel, and return its label.

    Why: control. The file layout is fixed and checked, so actual data can be
    loaded later without code changes, and a file without a label is SYNTHETIC.
    Output: (panel with one row per date and one column per segment, label).
    Example: rows (2026-01-02, A, 100), (2026-01-02, B, 50), (2026-01-05, A, 101)
    give a 2 x 2 panel with B = 0 on 2026-01-05.
    """
    df = pd.read_csv(path, dtype={"date": str, "segment": str})
    missing = [c for c in HISTORY_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{path}: missing columns {missing} (layout: date, segment, balance[, label])")
    labels = set(df["label"].dropna().astype(str).str.upper()) if "label" in df.columns else {"SYNTHETIC"}
    if len(labels) != 1 or not labels <= set(LABELS):
        raise ValueError(f"{path}: label must be one of {LABELS} for the whole file, found {sorted(labels)}")
    pd.to_datetime(df["date"], format="%Y-%m-%d")  # refuses a malformed date
    panel = df.pivot_table(index="date", columns="segment", values="balance", aggfunc="sum").fillna(0.0).sort_index()
    panel.index.name = "date"
    return panel, labels.pop()


def history_from_snapshots(data_dir: str | Path) -> pd.DataFrame:
    """The deposit history of the stored snapshots in the input layout, labeled SYNTHETIC.

    Used to prove the routine on the synthetic data (the label makes the output
    say so). Output: a long table with columns date, segment, balance, label.
    """
    panel = baseline.deposit_panel(Path(data_dir))
    long = panel.reset_index().melt(id_vars="date", var_name="segment", value_name="balance")
    return long.assign(label="SYNTHETIC").sort_values(["date", "segment"]).reset_index(drop=True)


def criteria(metrics: pd.DataFrame, settings: A.Settings, sample: str) -> pd.DataFrame:
    """Pass or fail per horizon on one sample: coverage within the escalation bounds and Kupiec p >= ``backtest.kupiec_p``.

    Why: the validation check of Decision D-104, with bounds and p-value from
    ``config/forecast.yaml`` (no number is fixed in code).
    Example: coverage 0.94 within [0.80, 0.98] but Kupiec p 0.0001 < 0.05: FAIL.
    """
    bt = settings.section("backtest")
    lo, hi, p = float(bt["coverage_escalate_below"]), float(bt["coverage_escalate_above"]), float(bt["kupiec_p"])
    m = metrics[metrics["sample"] == sample].copy()
    m["coverage_ok"] = m["coverage"].between(lo, hi)
    m["kupiec_ok"] = m["kupiec_pvalue"] >= p
    m["passes"] = m["coverage_ok"] & m["kupiec_ok"]
    m["criterion"] = f"coverage in [{lo:.2f}, {hi:.2f}] and Kupiec p >= {p:.2f}"
    return m[["sample", "horizon", "n_banded", "coverage", "exceed_rate", "kupiec_pvalue", "coverage_ok", "kupiec_ok", "passes", "criterion"]].reset_index(drop=True)


def recalibrate(panel: pd.DataFrame, label: str, settings: A.Settings | None = None, stress_start: str | None = None,
                grid: list[float] | None = None) -> dict[str, Any]:
    """Re-run the baseline and backtest on ``panel``, before (current settings) and after (re-estimated band multiplier).

    Why: counsel register Q-067 option 3 (Decision D-158). The use limit may be
    lifted only when the recalibrated baseline passes the backtest criterion at
    every horizon AND the history is ACTUAL data: the IC-01 exit criterion is
    empirical backtesting against actual deposit outflow data, so a pass on
    synthetic data proves the routine works, not the model.
    Inputs: the deposit panel, its label, the forecast settings (default
    config/forecast.yaml), the first date of a stress window to keep out of the
    evaluation sample (optional) and the multiplier grid (default 1.00 to 2.50).
    Output: a dict with the before / after metrics, the criteria tables, the
    re-estimated multiplier and the conclusion.
    """
    st = settings or A.load_settings()
    b = st.section("baseline")
    m_before = float(b.get("band_inflation", 1.0))
    sample = "pre-stress" if stress_start else "all"
    # Step 1: the backtest with the parameters in force today.
    before = BC.backtest_metrics(panel, st, stress_start).assign(parameterization=f"before (current, m={m_before:.2f})", band_inflation=m_before)
    # Step 2: re-estimate the band multiplier on this history: the smallest grid value whose
    # coverage meets the target at every horizon (band_calibration.choose_inflation).
    try:
        m_after, grid_tab = BC.choose_inflation(panel, BC.with_baseline(st, band_inflation=1.0), stress_start, grid=grid)
        note = ""
    except ValueError as exc:
        m_after, grid_tab, note = m_before, pd.DataFrame(), f"no multiplier on the grid meets the coverage target ({exc}); 'after' keeps m={m_before:.2f}"
    after_st = BC.with_baseline(st, band_inflation=m_after)
    after = BC.backtest_metrics(panel, after_st, stress_start).assign(parameterization=f"after (re-estimated, m={m_after:.2f})", band_inflation=m_after)
    # Step 3: the pass test on both, and the conclusion.
    crit_before, crit_after = criteria(before, st, sample), criteria(after, st, sample)
    passes = bool(len(crit_after) and crit_after["passes"].all())
    actual = label == "ACTUAL"
    may_lift = passes and actual
    if may_lift:
        conclusion = ("MAY BE LIFTED: the recalibrated baseline passes the backtest criterion at every horizon on ACTUAL data. Lifting is a human "
                      "decision: record it with `baseline-use-limit decide --decision LIFT`, then set baseline_use_limit.enabled to false.")
    elif passes:
        conclusion = ("MAY NOT BE LIFTED: the recalibrated baseline passes the backtest criterion, but the history is SYNTHETIC; the exit criterion is "
                      "empirical backtesting against actual deposit outflow data.")
    else:
        fails = ", ".join(str(int(h)) for h in crit_after.loc[~crit_after["passes"], "horizon"])
        conclusion = (f"MAY NOT BE LIFTED: the recalibrated baseline fails the backtest criterion at horizon(s) {fails} business days"
                      + (" (history is SYNTHETIC)." if not actual else "."))
    return {"label": label, "sample": sample, "stress_start": stress_start, "n_dates": int(len(panel)), "n_segments": int(panel.shape[1]),
            "first_date": str(panel.index.min()), "last_date": str(panel.index.max()), "band_inflation_before": m_before, "band_inflation_after": m_after,
            "before_after": pd.concat([before, after], ignore_index=True), "criteria_before": crit_before, "criteria_after": crit_after,
            "inflation_grid": grid_tab, "passes_after": passes, "may_lift": may_lift, "conclusion": conclusion, "note": note}


def _md(df: pd.DataFrame, cols: list[str]) -> str:
    """A small Markdown table (pipes and dashes) of some columns, numbers to 4 decimals."""
    head = "| " + " | ".join(cols) + " |\n| " + " | ".join("---" for _ in cols) + " |\n"
    fmt = lambda v: (f"{v:.2e}" if 0 < abs(v) < 1e-3 else f"{v:.4f}") if isinstance(v, float) else str(v)  # noqa: E731
    return head + "".join("| " + " | ".join(fmt(r[c]) for c in cols) + " |\n" for _, r in df.iterrows())


def write_report(res: dict[str, Any], out_dir: str | Path) -> list[Path]:
    """Write the before / after tables (CSV), the criteria, a Markdown report and a JSON summary; return the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for k in ("before_after", "criteria_before", "criteria_after", "inflation_grid"):
        p = out / f"recalibration_{k}.csv"
        res[k].to_csv(p, index=False)
        paths.append(p)
    banner = ("**SYNTHETIC DATA: this output proves that the routine works; it is not evidence about the model.**\n\n" if res["label"] != "ACTUAL" else "")
    md = (f"# Deposit-baseline recalibration report ({res['label']})\n\n{banner}"
          f"History: {res['n_dates']} dates ({res['first_date']} to {res['last_date']}), {res['n_segments']} segments, label {res['label']}. "
          f"Evaluation sample: {res['sample']}" + (f" (stress window from {res['stress_start']} left out)" if res["stress_start"] else "") + ".\n\n"
          f"Band multiplier: before {res['band_inflation_before']:.2f} (config/forecast.yaml), after {res['band_inflation_after']:.2f} (re-estimated on this history).\n\n"
          f"## Conclusion\n\n{res['conclusion']}\n\n" + (f"Note: {res['note']}\n\n" if res["note"] else "")
          + "The routine never lifts the use limit and never changes a configuration file (Decision D-158).\n\n"
          "## Criterion before (current parameters)\n\n" + _md(res["criteria_before"], ["horizon", "n_banded", "coverage", "exceed_rate", "kupiec_pvalue", "passes"])
          + "\n## Criterion after (re-estimated multiplier)\n\n" + _md(res["criteria_after"], ["horizon", "n_banded", "coverage", "exceed_rate", "kupiec_pvalue", "passes"])
          + f"\nCriterion: {res['criteria_after']['criterion'].iloc[0] if len(res['criteria_after']) else '-'} at every horizon (Decision D-104), on ACTUAL data.\n")
    p = out / "recalibration_report.md"
    p.write_text(md, encoding="utf-8")
    paths.append(p)
    summ = {k: v for k, v in res.items() if not isinstance(v, pd.DataFrame)}
    p = out / "recalibration_summary.json"
    p.write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    paths.append(p)
    return paths


# ============================================================================ held-out mode (Decision D-173)
def kupiec_acceptance(n: int, p: float, level: float) -> tuple[int, int]:
    """The smallest and largest number of misses out of ``n`` that the Kupiec test accepts (p-value >= ``level``).

    Why: shows how coarse the test is on a small sample. Example: n = 100,
    p = 5%, level 5% gives about 1 to 10 misses accepted, around the 5 expected.
    """
    ok = [x for x in range(n + 1) if BT.kupiec(n, x, p)[1] >= level]
    return (min(ok), max(ok)) if ok else (-1, -1)


def kupiec_power(n: int, p: float, level: float, true_rate: float) -> float:
    """Probability that the Kupiec test rejects when misses really happen at ``true_rate`` (binomial, independent observations).

    Example: n = 100, p = 5%: if the true miss rate is 2.5%, the test rejects
    only 28% of the time; at 10% it rejects 55% of the time.
    """
    from math import comb

    lo, hi = kupiec_acceptance(n, p, level)
    acc = sum(comb(n, x) * true_rate ** x * (1 - true_rate) ** (n - x) for x in range(max(lo, 0), hi + 1)) if lo >= 0 else 0.0
    return float(1.0 - acc)


def _held_out_metrics(v: pd.DataFrame, settings: A.Settings, name: str) -> pd.DataFrame:
    """Pooled (ALL segments) backtest metrics by horizon on one held-out sample, with counts in plain words."""
    bt, b = settings.section("backtest"), settings.section("baseline")
    lq = float(b["lower_q"])
    m = BT.metrics(v, lower_q=lq, coverage_target=float(bt["coverage_target"]), escalate_below=float(bt["coverage_escalate_below"]),
                   escalate_above=float(bt["coverage_escalate_above"]))
    seg = m[m["segment"] != "ALL"]
    m = m[m["segment"] == "ALL"].copy()
    banded = v[v["lower"].notna() & v["actual"].notna() & v["point"].notna() & (v["actual"] != 0)]
    m["n_origin_dates"] = m["horizon"].map(banded.groupby("horizon")["origin_date"].nunique()).fillna(0).astype(int)
    m["expected_misses"] = m["n_banded"] * lq
    # Per-segment view: each segment is one series of about one observation per date, the sample the
    # "100 days, about 5 expected misses" reading refers to.
    p = float(bt["kupiec_p"])
    m["segments_tested"] = m["horizon"].map(seg[seg["n_banded"] > 0].groupby("horizon").size()).fillna(0).astype(int)
    m["segments_kupiec_ok"] = m["horizon"].map(seg[seg["n_banded"] > 0].assign(ok=lambda d: d["kupiec_pvalue"] >= p).groupby("horizon")["ok"].sum()).fillna(0).astype(int)
    return m.assign(sample=name)


def _subset(v: pd.DataFrame, name: str, stress_start: str | None) -> pd.DataFrame:
    """The held-out forecasts of one named sample: the whole window, its calm part or its stress part."""
    if name.startswith("held-out calm"):
        return v[v["target_date"] < stress_start]
    if name.startswith("held-out stress"):
        return v[v["target_date"] >= stress_start]
    return v


def holdout(panel: pd.DataFrame, label: str, settings: A.Settings | None = None, estimation_days: int = HOLDOUT_ESTIMATION_DAYS,
            stress_start: str | None = None, grid: list[float] | None = None,
            diagnostic_multipliers: tuple[float, ...] = (1.0, 1.25)) -> dict[str, Any]:
    """Estimate the band on the first ``estimation_days`` business days and backtest it only on the rest of the history.

    Why: owner decision 6b of 2026-12-16 ("Recalibrate the sound way"), Decision
    D-173. The in-sample choice of the multiplier (D-104) cannot show whether
    the band works on data it was not fitted to; this mode can. The pass test
    is the one already used (Decision D-104: coverage within the escalation
    bounds and Kupiec p >= ``backtest.kupiec_p`` at every horizon).
    Steps: (1) choose the multiplier on the estimation window alone (the panel
    is cut there, so later balances cannot reach it); (2) run the baseline on
    the whole panel with that multiplier and the residual pools frozen at the
    last estimation date; (3) score only forecasts made from held-out origins,
    for the whole held-out window and, when a stress start is given, for its
    calm part (targets before the stress start) and its stress part.
    Inputs: the panel, its label, the settings (default config/forecast.yaml),
    the estimation length, the stress start (optional), the multiplier grid
    and the multipliers of the diagnostic table (step 5).
    Output: a dict with the estimated parameters, the metrics and criteria per
    sample, the power figures, the diagnostic and the conclusion. It never
    changes a file.
    """
    st = settings or A.load_settings()
    b, bt = st.section("baseline"), st.section("backtest")
    if estimation_days < int(b["min_history"]) + int(b["min_residuals"]) or estimation_days >= len(panel):
        raise ValueError(f"estimation window of {estimation_days} days needs at least {int(b['min_history']) + int(b['min_residuals'])} days "
                         f"and must leave a held-out part of a {len(panel)}-day history")
    est = panel.iloc[:estimation_days]
    cal_end, test_start = str(est.index[-1]), str(panel.index[estimation_days])
    est_stress = stress_start if (stress_start and stress_start <= cal_end) else None
    # Step 1: the multiplier from the estimation window only (the D-104 rule: smallest grid value whose coverage meets the target).
    try:
        m_est, grid_tab = BC.choose_inflation(est, BC.with_baseline(st, band_inflation=1.0), est_stress, grid=grid)
        note = ""
    except ValueError as exc:
        m_est, grid_tab = float(b.get("band_inflation", 1.0)), pd.DataFrame()
        note = f"no multiplier on the grid meets the coverage target in the estimation window ({exc}); the configured m={m_est:.2f} is used"
    st_est = BC.with_baseline(st, band_inflation=m_est)
    est_metrics = BC.backtest_metrics(est, st_est, est_stress)
    est_metrics["sample"] = "estimation window (in-sample): " + est_metrics["sample"]
    # Step 2: forecasts over the whole history, bands frozen at the end of the estimation window.
    run = baseline.run_baseline(panel, horizons=bt["horizons"], settings=st_est, calibration_end=cal_end)
    f = run["baseline_forecasts"]
    v = BT.attach_realized(f, panel)
    v = v[v["origin_date"] >= test_start]
    # The band parameters actually used in the held-out window: log offsets of the band from the point forecast.
    fb = f[(f["origin_date"] >= test_start) & f["band"]]
    params = (fb.assign(lower_offset=np.log(fb["lower"] / fb["point"]), upper_offset=np.log(fb["upper"] / fb["point"]))
              .groupby("horizon", as_index=False).agg(segments=("segment", "nunique"), median_lower_offset=("lower_offset", "median"),
                                                      median_upper_offset=("upper_offset", "median"), residuals_per_band=("n_residuals", "median")))
    params["band_inflation"] = m_est
    # Step 3: the backtest on the held-out samples only.
    names = ["held-out (whole window)"]
    if stress_start and stress_start > test_start:
        names += ["held-out calm part (target before stress start)", "held-out stress part (target on or after stress start)"]
    samples = [(n, _subset(v, n, stress_start)) for n in names]
    mets = pd.concat([_held_out_metrics(x, st, name) for name, x in samples], ignore_index=True)
    crit = pd.concat([criteria(mets, st, name) for name, _ in samples], ignore_index=True)
    crit = crit.merge(mets[["sample", "horizon", "n_origin_dates", "expected_misses", "exceed_below_lower", "kupiec_lr", "segments_tested",
                            "segments_kupiec_ok"]], on=["sample", "horizon"])
    # Step 4: how much the test can see. Per segment there is about one observation per held-out date.
    lq, lvl = float(b["lower_q"]), float(bt["kupiec_p"])
    power = []
    for h, n in mets[mets["sample"] == samples[0][0]][["horizon", "n_origin_dates"]].itertuples(index=False):
        lo, hi = kupiec_acceptance(int(n), lq, lvl)
        power.append({"horizon": int(h), "observations_per_segment": int(n), "expected_misses": int(n) * lq, "accepted_misses_from": lo,
                      "accepted_misses_to": hi, "power_if_true_rate_2_5pct": kupiec_power(int(n), lq, lvl, lq / 2),
                      "power_if_true_rate_10pct": kupiec_power(int(n), lq, lvl, lq * 2)})
    power = pd.DataFrame(power)
    # Step 5 (diagnostic only, never used to choose): the same frozen bands with other multipliers, to show
    # whether any single multiplier would pass the held-out window. Choosing from this table would let the
    # held-out data into the calibration, which is exactly what this mode must not do.
    diag = []
    for md in diagnostic_multipliers:
        fd = baseline.run_baseline(panel, horizons=bt["horizons"], settings=BC.with_baseline(st, band_inflation=float(md)), calibration_end=cal_end)
        vd = BT.attach_realized(fd["baseline_forecasts"], panel)
        vd = vd[vd["origin_date"] >= test_start]
        for name, _x in samples:
            cd = criteria(_held_out_metrics(_subset(vd, name, stress_start), st, name), st, name)
            diag.append(cd.assign(band_inflation=float(md)))
    diag = pd.concat(diag, ignore_index=True) if diag else pd.DataFrame()
    whole = crit[crit["sample"] == samples[0][0]]
    passes = bool(len(whole) and whole["passes"].all())
    actual = label == "ACTUAL"
    may_lift = passes and actual
    fails = ", ".join(str(int(h)) for h in whole.loc[~whole["passes"], "horizon"])
    if may_lift:
        conclusion = ("MAY BE LIFTED: the band estimated on the estimation window passes the backtest criterion at every horizon on the held-out "
                      "ACTUAL data. Lifting is a human decision: record it with `baseline-use-limit decide --decision LIFT`.")
    elif passes:
        conclusion = ("MAY NOT BE LIFTED: the band passes the backtest criterion on the held-out window at every horizon, but the history is "
                      "SYNTHETIC; the exit criterion is empirical backtesting against actual deposit outflow data.")
    else:
        conclusion = (f"MAY NOT BE LIFTED: the band estimated on the estimation window FAILS the backtest criterion on the held-out window at "
                      f"horizon(s) {fails} business days" + (" (history is SYNTHETIC)." if not actual else "."))
    return {"mode": "holdout", "label": label, "estimation_days": int(estimation_days), "estimation_first": str(panel.index.min()),
            "estimation_last": cal_end, "test_first": test_start, "test_last": str(panel.index.max()), "test_days": int(len(panel) - estimation_days),
            "stress_start": stress_start, "n_dates": int(len(panel)), "n_segments": int(panel.shape[1]), "first_date": str(panel.index.min()),
            "last_date": str(panel.index.max()), "band_inflation_configured": float(b.get("band_inflation", 1.0)), "band_inflation_estimated": m_est,
            "band_inflation_before": float(b.get("band_inflation", 1.0)), "band_inflation_after": m_est,
            "estimation_metrics": est_metrics, "inflation_grid": grid_tab, "band_parameters": params, "held_out_metrics": mets,
            "criteria_held_out": crit, "power": power, "diagnostic_multipliers": diag, "passes_after": passes, "may_lift": may_lift, "conclusion": conclusion, "note": note}


def write_holdout_report(res: dict[str, Any], out_dir: str | Path) -> list[Path]:
    """Write the held-out tables (CSV), a Markdown report and a JSON summary (``may_lift`` read by ``baseline-use-limit decide``); return the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for k in ("estimation_metrics", "inflation_grid", "band_parameters", "held_out_metrics", "criteria_held_out", "power", "diagnostic_multipliers"):
        p = out / f"holdout_{k}.csv"
        res[k].to_csv(p, index=False)
        paths.append(p)
    banner = ("**SYNTHETIC DATA: this output tests the method on the generator's history; it is not evidence about the model.**\n\n"
              if res["label"] != "ACTUAL" else "")
    c = res["criteria_held_out"]
    md = (f"# Deposit-baseline held-out backtest ({res['label']})\n\n{banner}"
          f"History: {res['n_dates']} dates, {res['n_segments']} segments. Estimation window: {res['estimation_first']} to {res['estimation_last']} "
          f"({res['estimation_days']} business days). Held-out window: {res['test_first']} to {res['test_last']} ({res['test_days']} business days)"
          + (f"; stress start {res['stress_start']}" if res["stress_start"] else "") + ".\n\n"
          f"Band multiplier estimated on the estimation window: {res['band_inflation_estimated']:.2f} (configured today: "
          f"{res['band_inflation_configured']:.2f}, unchanged). Bands frozen at {res['estimation_last']}.\n\n"
          f"## Conclusion\n\n{res['conclusion']}\n\n" + (f"Note: {res['note']}\n\n" if res["note"] else "")
          + "This routine never changes the bands in config/forecast.yaml and never lifts the use limit (Decisions D-158, D-173).\n\n"
          "## Band parameters used in the held-out window\n\n" + _md(res["band_parameters"], list(res["band_parameters"].columns))
          + "\n## Held-out backtest\n\n" + _md(c, ["sample", "horizon", "n_banded", "n_origin_dates", "expected_misses", "exceed_below_lower",
                                                    "coverage", "kupiec_lr", "kupiec_pvalue", "passes", "segments_kupiec_ok", "segments_tested"])
          + f"\nCriterion: {c['criterion'].iloc[0] if len(c) else '-'} at every horizon (Decision D-104).\n\n"
          "## How much the test can see\n\n" + _md(res["power"], list(res["power"].columns))
          + "\n## Diagnostic only: the same frozen bands with other multipliers (never used to choose)\n\n"
          + (_md(res["diagnostic_multipliers"], ["band_inflation", "sample", "horizon", "coverage", "exceed_rate", "kupiec_pvalue", "passes"])
             if len(res["diagnostic_multipliers"]) else "none\n"))
    p = out / "holdout_report.md"
    p.write_text(md, encoding="utf-8")
    paths.append(p)
    summ = {k: v for k, v in res.items() if not isinstance(v, pd.DataFrame)}
    p = out / "recalibration_summary.json"
    p.write_text(json.dumps(summ, indent=1, default=str), encoding="utf-8")
    paths.append(p)
    return paths
