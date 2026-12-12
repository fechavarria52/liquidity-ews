"""Backtest the deposit baseline: store forecast vintages, attach what actually happened, and score accuracy (spec 04 B.2.5; SR 26-2 outcomes analysis).

Plain-English summary:
    A backtest compares past forecasts with the balances that actually
    followed. A vintage is one stored forecast (origin date, segment,
    horizon, point and band). This module keeps those vintages in a CSV
    store, adds the realised balance, and computes MAPE (mean absolute
    percentage error), bias (average signed error), band coverage (share of
    actuals inside the band) and the Kupiec test (does the actual fall below
    the 5% band about 5% of the time?).

    What goes in: forecast vintages and the deposit panel. What comes out:
    metrics per segment and horizon, with an escalation flag. The coverage
    target and escalation limits (90%, 80%, 98%) and the horizons are passed
    in from the ``backtest:`` section of ``config/forecast.yaml``; the values
    in the function signatures below are defaults only.

Regulatory basis:
    Spec 04 B.2.5; SR 26-2 outcomes analysis (as recorded in spec 04 and
    ``docs/model_inventory.md``); Decision D-77.

How it fits:
    Called by the ``backtest`` CLI command; results feed the validation
    report and the band-calibration step (band_calibration.py).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews backtest``

Contents:

* :func:`store_vintages` - append forecast vintages (origin, horizon, segment,
  point, band, method, assumptions version) to a CSV store; an existing vintage
  with the same key is replaced, never duplicated.
* :func:`attach_realised` - add the realised balance at the target date.
* :func:`metrics` - per segment x horizon (and ALL): MAPE, bias, band coverage
  (target 90%), exceedances below the 5% band and the Kupiec proportion-of-
  failures likelihood-ratio test against p = 5%:

      LR = -2 ln[(1-p)^(n-x) p^x] + 2 ln[(1-x/n)^(n-x) (x/n)^x],  p-value = ERFC(SQRT(LR/2))

  (chi-squared, 1 degree of freedom). Overlapping multi-day horizons are
  autocorrelated, so the test is "Kupiec-style" (indicative) beyond h = 1.
* Escalation flags: coverage below 80% or above 98% (illustrative limits).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

# A vintage is identified by origin date, segment and horizon; storing the same key again replaces it,
# so re-running is idempotent (safe to run twice with the same result).
VINTAGE_KEY = ["origin_date", "segment", "horizon"]
VINTAGE_COLUMNS = ["origin_date", "segment", "horizon", "target_date", "point", "lower", "upper", "method", "n_residuals", "assumptions_version", "code_version", "snapshot_sha256"]


def store_vintages(vintages: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Merge ``vintages`` into the CSV store at ``path`` (key: origin_date, segment, horizon).

    Old rows with the same key are dropped before the new ones are appended.
    """
    v = vintages.reindex(columns=VINTAGE_COLUMNS)
    path = Path(path)
    if path.exists():
        old = pd.read_csv(path, dtype={"origin_date": str, "segment": str, "target_date": str})
        old = old[~old.set_index(VINTAGE_KEY).index.isin(v.set_index(VINTAGE_KEY).index)]
        v = pd.concat([old, v], ignore_index=True)
    v = v.sort_values(VINTAGE_KEY).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    v.to_csv(path, index=False)
    return v


def attach_realised(vintages: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Add ``actual`` = realised balance of the segment on the target date (NaN if not yet known).

    ``panel.stack()`` turns the date x segment grid into one long list of
    (date, segment, balance) rows so it can be joined (merged) on date and segment.
    """
    long = panel.stack().rename("actual").reset_index()
    long.columns = ["target_date", "segment", "actual"]
    long["target_date"] = long["target_date"].astype(str)
    v = vintages.drop(columns=["actual"], errors="ignore")
    return v.merge(long, on=["target_date", "segment"], how="left")


def kupiec(n: int, x: int, p: float = 0.05) -> tuple[float, float]:
    """Kupiec POF likelihood ratio and its chi-squared(1) p-value.

    POF = proportion of failures. Inputs: n forecasts, x exceedances (actual
    below the lower band), p the nominal rate (5%). A small p-value (< 0.05)
    means the band is breached more (or less) often than it should be.
    Example: n = 100, x = 5 gives LR = 0 and p-value 1 (exactly as expected);
    n = 100, x = 12 gives LR of about 7.5 and p-value of about 0.006 (band too narrow).
    """
    if n <= 0:
        return (np.nan, np.nan)

    def xlogy(a: float, b: float) -> float:
        """a x ln(b), defined as 0 when a = 0 (so log(0) is never evaluated)."""
        return 0.0 if a == 0 else a * math.log(b)

    phat = x / n
    lr = -2 * (xlogy(n - x, 1 - p) + xlogy(x, p)) + 2 * (xlogy(n - x, 1 - phat) + xlogy(x, phat))
    lr = max(lr, 0.0)
    return lr, math.erfc(math.sqrt(lr / 2))


def metrics(vintages: pd.DataFrame, lower_q: float = 0.05, coverage_target: float = 0.90, escalate_below: float = 0.80, escalate_above: float = 0.98) -> pd.DataFrame:
    """Outcome metrics for vintages with a realised ``actual`` and a band.

    One row per segment and horizon, plus "ALL" per horizon. ``escalate`` is
    True when coverage is below ``escalate_below`` or above ``escalate_above``
    (too narrow or too wide). Values come from ``config/forecast.yaml``.
    """
    v = vintages[vintages["actual"].notna() & vintages["point"].notna() & (vintages["actual"] != 0)].copy()
    v["ape"] = (v["point"] - v["actual"]).abs() / v["actual"].abs()
    v["pe"] = (v["point"] - v["actual"]) / v["actual"].abs()
    banded = v["lower"].notna() & v["upper"].notna()
    v["inside"] = banded & (v["actual"] >= v["lower"]) & (v["actual"] <= v["upper"])
    v["below"] = banded & (v["actual"] < v["lower"])
    rows = []
    groups = [("ALL", h, g) for h, g in v.groupby("horizon")] + [(s, h, g) for (s, h), g in v.groupby(["segment", "horizon"])]
    for seg, h, g in groups:
        b = g[g["lower"].notna()]
        n, x = len(b), int(b["below"].sum())
        lr, pv = kupiec(n, x, lower_q)
        cov = float(b["inside"].mean()) if n else np.nan
        rows.append({"segment": seg, "horizon": int(h), "n_forecasts": len(g), "mape": float(g["ape"].mean()), "bias": float(g["pe"].mean()),
                     "n_banded": n, "coverage": cov, "coverage_target": coverage_target, "exceed_below_lower": x,
                     "exceed_rate": x / n if n else np.nan, "kupiec_lr": lr, "kupiec_pvalue": pv,
                     "kupiec_reject_5pct": bool(pv < 0.05) if n else None,
                     "escalate": bool(n and (cov < escalate_below or cov > escalate_above))})
    return pd.DataFrame(rows)
