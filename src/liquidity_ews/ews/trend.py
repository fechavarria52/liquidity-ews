"""Trend metrics derived from the indicator history (spec 04 B.1 conventions).

Plain-English summary:
    Some early-warning rules look at movement rather than level: "the LCR fell 5
    points in 5 days", "retail deposits fell 3% in a day", "the LCR is unusually low
    compared with the last 60 days". This module computes those movement (trend)
    metrics from the history of level metrics. Input and output: a wide table,
    one row per date and one column per indicator metric. It does not apply
    thresholds; :mod:`liquidity_ews.ews.status` does.

Regulatory basis:
    Spec 04 B.1 conventions. Window lengths and materiality settings come from
    config/thresholds.yaml ``settings`` (z_window, z_min_obs,
    min_share_counterparty_type, min_share_draw_concentration,
    disputes_materiality_ratio, peak_doubling_min_ratio; the last two TUNED per
    Decision D-103). The defaults written in the code repeat those YAML values.

How it fits:
    :mod:`liquidity_ews.ews.run` builds the history of level metrics, calls
    :func:`derive` (and :func:`baseline_flags` for the deposit baseline bands), then
    passes the result to the status logic.

Details:

``Δkd`` is a change against the value k business days earlier (positions in the date
index, not calendar days); percentage changes are x_t / x_{t-k} - 1; ``z`` is the
robust z-score of the level against the previous ``z_window`` (60) business days,
(x - median) / (1.4826 MAD), needing ``z_min_obs`` observations. A derived metric is
NaN until enough history exists, and a rule on a NaN metric never fires.

Input / output: a wide frame indexed by date (ascending) with columns ``"<indicator>|<metric>"``.
"""

from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd


def col(ind: str, metric: str) -> str:
    """Column name for an indicator metric: ``col("EWI-01", "lcr")`` gives ``"EWI-01|lcr"``."""
    return f"{ind}|{metric}"


def _get(W: pd.DataFrame, ind: str, metric: str) -> pd.Series:
    """Return one metric column as numbers, or an all-NaN column if the metric is absent.

    A Series is one column of a pandas table, with the dates as its index.
    """
    c = col(ind, metric)
    return W[c].astype(float) if c in W.columns else pd.Series(np.nan, index=W.index)


def diff(s: pd.Series, k: int) -> pd.Series:
    """Change against k business days earlier: x_t - x_(t-k). Example: LCR 1.15 today, 1.20 five days ago, k=5: -0.05.

    Reading tip: ``s.shift(k)`` moves the column down k rows, so each date lines up
    with the value k positions earlier.
    """
    return s - s.shift(k)


def pct(s: pd.Series, k: int) -> pd.Series:
    """Percentage change against k business days earlier: x_t / x_(t-k) - 1 (NaN if the earlier value is 0).

    Example: deposits 970 today and 1,000 one day ago, k=1: -0.03 (a 3% fall).
    """
    prev = s.shift(k)
    return (s / prev.where(prev != 0)) - 1.0


def robust_z(s: pd.Series, window: int = 60, min_obs: int = 20) -> pd.Series:
    """z_t = (x_t - median(x_{t-w..t-1})) / (1.4826 * MAD) over the previous ``window`` values (t excluded).

    A robust z-score says how unusual today's value is compared with recent
    history. It uses the median and the MAD (median absolute deviation) instead of
    the mean and standard deviation, so one extreme day does not distort it. The
    factor 1.4826 is a statistical constant that puts the MAD on the same scale as
    a standard deviation for normal data (not a regulatory parameter).
    Example: past median 1.20, MAD 0.01 (scaled 0.0148), today 1.15:
    z = (1.15 - 1.20) / 0.0148 = -3.4.
    Window and minimum observations come from config/thresholds.yaml (z_window 60,
    z_min_obs 20).
    """
    x = s.to_numpy(float)
    out = np.full(len(x), np.nan)
    for t in range(len(x)):
        hist = x[max(0, t - window):t]
        hist = hist[np.isfinite(hist)]
        if len(hist) < min_obs or not np.isfinite(x[t]):
            continue
        med = np.median(hist)
        mad = 1.4826 * np.median(np.abs(hist - med))
        if mad > 0:
            out[t] = (x[t] - med) / mad
    return pd.Series(out, index=s.index)


def consecutive_increases(s: pd.Series) -> pd.Series:
    """Number of consecutive business days (ending at t) on which the series increased."""
    inc = (s.diff() > 0).to_numpy()
    out = np.zeros(len(s))
    for i in range(1, len(s)):
        out[i] = out[i - 1] + 1 if inc[i] else 0
    return pd.Series(out, index=s.index)


def _group_metric(W: pd.DataFrame, ind: str, prefix: str) -> pd.DataFrame:
    """Pick the per-group columns of one indicator (for example ``EWI-11|cp_balance|<type>``), named by group."""
    cols = [c for c in W.columns if c.startswith(f"{ind}|{prefix}|")]
    return W[cols].astype(float).rename(columns=lambda c: c.split("|", 2)[2])


def _max_group_change(W: pd.DataFrame, ind: str, prefix: str, k: int, min_share: float, decline: bool = True) -> pd.Series:
    """Largest k-day decline (as a positive fraction) of any group that is at least ``min_share`` of the total at t-k.

    Example: counterparty type A was 400 of 1,000 five days ago and is now 300 (a
    25% fall); type B was 30 (3%, below a 5% ``min_share``) and fell 50%. The
    result is 0.25, because B is too small to count.
    """
    g = _group_metric(W, ind, prefix)
    if g.empty:
        return pd.Series(np.nan, index=W.index)
    prev = g.shift(k)
    share = prev.div(prev.sum(axis=1), axis=0)
    chg = -(g / prev.where(prev != 0) - 1.0) if decline else (g / prev.where(prev != 0) - 1.0)
    chg = chg.where(share >= min_share)
    return chg.max(axis=1, skipna=True)


def derive(W: pd.DataFrame, settings: Mapping[str, Any] | None = None, baseline_flags: pd.DataFrame | None = None) -> pd.DataFrame:
    """Add the derived (trend) metrics of every indicator to the wide history ``W`` (returns a new frame).

    Inputs: the wide history, the ``settings`` section of config/thresholds.yaml
    and optional deposit baseline flags. Output: the same table with extra
    columns, for example ``EWI-02|dlcr_5d`` (5-day LCR change) or
    ``EWI-24|draw_rate_5d`` (share of undrawn commitments drawn in 5 days).
    """
    s = dict(settings or {})
    zw, zmin = int(s.get("z_window", 60)), int(s.get("z_min_obs", 20))
    ms = float(s.get("min_share_counterparty_type", 0.05))
    W = W.sort_index().copy()
    new: dict[str, pd.Series] = {}

    # Each block below adds the trend metrics one indicator's rules refer to in
    # config/thresholds.yaml (the metric names must match exactly).
    lcr = _get(W, "EWI-01", "lcr")
    new[col("EWI-02", "dlcr_1d")] = diff(lcr, 1)
    new[col("EWI-02", "dlcr_5d")] = diff(lcr, 5)
    new[col("EWI-02", "z_lcr")] = robust_z(lcr, zw, zmin)
    nsfr = _get(W, "EWI-03", "nsfr")
    new[col("EWI-04", "dnsfr_20d")] = diff(nsfr, 20)
    new[col("EWI-08", "d_enc_5d")] = diff(_get(W, "EWI-08", "enc_ratio"), 5)
    for ind, m in (("EWI-09", "balance"), ("EWI-11", "balance"), ("EWI-12", "balance")):
        b = _get(W, ind, m)
        for k in (1, 5, 20):
            new[col(ind, f"d{k}d_pct")] = pct(b, k)
    ub = _get(W, "EWI-10", "uninsured_balance")
    new[col("EWI-10", "d1d_pct")] = pct(ub, 1)
    new[col("EWI-10", "d5d_pct")] = pct(ub, 5)
    new[col("EWI-10", "d_share_20d")] = diff(_get(W, "EWI-10", "uninsured_share"), 20)
    new[col("EWI-11", "max_cp_drop_5d")] = _max_group_change(W, "EWI-11", "cp_balance", 5, ms)
    new[col("EWI-12", "d_share_20d")] = diff(_get(W, "EWI-12", "share"), 20)
    new[col("EWI-17", "d20d_pct")] = pct(_get(W, "EWI-17", "wam_days"), 20)
    new[col("EWI-18", "d_share_5d")] = diff(_get(W, "EWI-18", "nonhqla_share"), 5)
    new[col("EWI-18", "os30_d5d_pct")] = pct(_get(W, "EWI-18", "os30_balance"), 5)
    pk = _get(W, "EWI-21", "peak_ratio")
    prev = pk.shift(5)
    pmin = float(s.get("peak_doubling_min_ratio", 0.0))
    # EWI-21: 1 when the peak ratio at least doubled in 5 days and is at least
    # peak_doubling_min_ratio of HQLA (D-103); NaN when there is no value 5 days back.
    new[col("EWI-21", "doubling_5d")] = ((pk > 0) & (pk >= pmin) & (pk >= 2 * prev) & prev.notna()).astype(float).where(prev.notna())
    new[col("EWI-23", "vm_net_d5_usd")] = diff(_get(W, "EWI-23", "vm_net_posted_usd"), 5)
    rising = consecutive_increases(_get(W, "EWI-23", "disputes_usd"))
    dmin = float(s.get("disputes_materiality_ratio", 0.0))
    new[col("EWI-23", "disputes_rising_days")] = rising.where(_get(W, "EWI-23", "disputes_ratio").fillna(0) >= dmin, 0.0)
    und = _get(W, "EWI-24", "undrawn")
    new[col("EWI-24", "draw_rate_5d")] = -pct(und, 5)
    new[col("EWI-24", "max_cp_draw_rate_5d")] = _max_group_change(W, "EWI-24", "cp_undrawn", 5, float(s.get("min_share_draw_concentration", 0.10)))
    res = _get(W, "EWI-25", "reserves")
    wires = _get(W, "EWI-25", "wires_paid_usd")
    avg20 = wires.rolling(20, min_periods=1).mean()
    new[col("EWI-25", "wires_avg20_usd")] = avg20
    # EWI-25: reserves divided by the larger of today's wires paid and their 20-day
    # average (``rolling(20)`` is a moving window over the last 20 rows).
    new[col("EWI-25", "intraday_cover")] = res / np.maximum(wires, avg20)
    new[col("EWI-25", "reserves_d1d_pct")] = pct(res, 1)
    if baseline_flags is not None and not baseline_flags.empty:
        bf = baseline_flags.reindex(W.index)
        for c in bf.columns:
            new[c] = bf[c].astype(float)
    return pd.concat([W, pd.DataFrame(new, index=W.index)], axis=1)


def baseline_flags(W: pd.DataFrame, settings: Any = None) -> pd.DataFrame:
    """Deposit-baseline flags (B.2.4) on the EWI-09 and EWI-11 aggregate balances, with the governed band parameterization.

    ``band_flag``: actual below the 1-day-ahead lower band on 2 consecutive days; ``band_breach_low``:
    below it today; ``band_breach_extreme``: below the extreme (1%) lower band. NaN before the baseline has
    enough history for a band."""
    from ..forecast import assumptions as FA, baseline

    st = settings or FA.load_settings()
    cols = {"EWI-09": col("EWI-09", "balance"), "EWI-11": col("EWI-11", "balance")}
    panel = pd.DataFrame({k: W[c] for k, c in cols.items() if c in W.columns}).sort_index()
    out = pd.DataFrame(index=W.index)
    if panel.empty or len(panel) < 2:
        return out
    panel.index.name = "date"
    mon = baseline.run_baseline(panel, horizons=(1,), settings=st)["baseline_monitor"]
    for ind in panel.columns:
        m = mon[mon["segment"] == ind].set_index("date")
        m = m[m["band"]]
        out[col(ind, "band_flag")] = m["flag"].astype(float).reindex(out.index)
        out[col(ind, "band_breach_low")] = m["breach_low"].astype(float).reindex(out.index)
        out[col(ind, "band_breach_extreme")] = m["breach_extreme"].astype(float).reindex(out.index)
        out[col(ind, "band_lower")] = m["lower"].reindex(out.index)
    return out
