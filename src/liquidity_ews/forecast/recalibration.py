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

How it fits:
    Uses :mod:`.baseline`, :mod:`.backtest` and :mod:`.band_calibration`. Called
    by the ``baseline-recalibrate`` command (:mod:`liquidity_ews.cli_owner`).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews baseline-recalibrate --from-snapshots``
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from . import assumptions as A
from . import band_calibration as BC
from . import baseline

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
    """The deposit history of the stored snapshots in the input layout, labelled SYNTHETIC.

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
    before = BC.backtest_metrics(panel, st, stress_start).assign(parameterisation=f"before (current, m={m_before:.2f})", band_inflation=m_before)
    # Step 2: re-estimate the band multiplier on this history: the smallest grid value whose
    # coverage meets the target at every horizon (band_calibration.choose_inflation).
    try:
        m_after, grid_tab = BC.choose_inflation(panel, BC.with_baseline(st, band_inflation=1.0), stress_start, grid=grid)
        note = ""
    except ValueError as exc:
        m_after, grid_tab, note = m_before, pd.DataFrame(), f"no multiplier on the grid meets the coverage target ({exc}); 'after' keeps m={m_before:.2f}"
    after_st = BC.with_baseline(st, band_inflation=m_after)
    after = BC.backtest_metrics(panel, after_st, stress_start).assign(parameterisation=f"after (re-estimated, m={m_after:.2f})", band_inflation=m_after)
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
