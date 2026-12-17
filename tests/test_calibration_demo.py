"""Tests of the demonstration calibration of the ILST deposit run-off curves (Decision D-185).

Plain-English summary:
    Small made-up balance tables check the three steps: the run-off over a
    horizon, the fitted curve (worst drop, never falling as the horizon grows)
    and the held-out test (a later drop bigger than the fitted one is a FAIL).
"""

import pandas as pd

from liquidity_ews.ilst import calibration_demo as CD


def _bal(values):
    """A one-group balance table on consecutive calendar days starting 2026-01-01."""
    idx = [str(d.date()) for d in pd.date_range("2026-01-01", periods=len(values), freq="D")]
    return pd.DataFrame({"g": values}, index=idx)


def test_runoff_counts_falls_and_ignores_rises():
    """Proves that a run-off is the share of the balance gone h days later, and a rise counts as zero."""
    r = CD.runoffs(_bal([100.0, 90.0, 120.0]), 1)
    assert list(r["g"].round(6)) == [0.1, 0.0]


def test_fitted_curve_is_worst_drop_and_never_falls():
    """Proves that the fitted curve takes the worst drop per horizon and is made non-decreasing across horizons."""
    bal = _bal([100.0 - 0.1 * i for i in range(120)])
    f = CD.fit(bal)
    vals = [f.loc["g", h] for h in CD.FIT_HORIZONS]
    assert vals == sorted(vals) and vals[0] > 0


def test_holdout_fails_when_later_data_beat_the_fit():
    """Proves that the held-out test reports FAIL when a later drop is bigger than anything in the fitting window."""
    calm = [100.0] * 60
    stress = [100.0 * (0.98 ** i) for i in range(60)]
    ho = CD.holdout(_bal(calm + stress), estimation_days=60)
    assert (ho.loc[ho["horizon_days"] == 7, "result"] == "FAIL").all()


def test_holdout_passes_when_later_data_are_no_worse():
    """Proves that the held-out test reports PASS when the later data never fall faster than the fitting window did."""
    up_down = [100.0, 95.0] * 60
    ho = CD.holdout(_bal(up_down), estimation_days=60)
    assert set(ho.loc[ho["horizon_days"] == 1, "result"]) == {"PASS"}


def test_modules_cover_deposits_wholesale_and_facilities():
    """Proves that the demonstration fits exactly the three run-off curves Felix chose (Decision D-186)."""
    assert CD.MODULES == ("deposit_decay", "wholesale_rollover", "facility_drawdown")
    assert set(CD.MODULE_NAMES) == set(CD.MODULES)


def test_curve_reading_holds_the_last_point():
    """Proves that today's curve shown beside the fit reads the last point at or before each horizon."""
    c = {7: 0.20, 30: 0.40}
    assert [CD._curve_at(c, h) for h in (1, 7, 30, 90)] == [0.0, 0.20, 0.40, 0.40]
