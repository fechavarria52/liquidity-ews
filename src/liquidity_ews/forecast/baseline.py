"""Forecast deposit balances with a simple statistical baseline and empirical bands, and flag unusual drops (spec 04 B.2.4).

Plain-English summary:
    For each deposit segment (O.D product x counterparty x insured flag) this
    module forecasts the balance 1, 5, 20 and 30 business days ahead, with a
    lower and upper band (normally the 5th and 95th percentiles of past
    forecast errors). It raises a monitoring flag when the actual balance
    falls below the 1-day-ahead lower band on two consecutive business days.
    It is an early-warning tool, not a regulatory calculation.

    What goes in: the stored daily snapshots (deposit balances by segment)
    and the ``baseline:`` section of ``config/forecast.yaml``, where every
    parameter lives (4 same-weekday observations, EWMA alpha 0.10, 250-day
    window, 60-day minimum history, 5% / 95% quantiles, 2 consecutive days,
    band inflation 1.25). What comes out: forecasts, the monitoring table and
    the parameters used.

    Vocabulary: EWMA (exponentially weighted moving average: an average that
    gives recent days more weight); quantile / percentile (the value below
    which a given share of observations fall); log balance (natural
    logarithm, so changes read as percentages); look-ahead (using data that
    would not have been known on the forecast date, which this model never does).

Regulatory basis:
    Spec 04 B.2.4. Decision D-76 (method), D-104 and interim compensating
    control IC-01 (band inflation), recorded in ``docs/model_inventory.md``
    (MI-06) and ``docs/findings_and_limitations.md``. The deposit baseline is a model under
    SR 26-2 (``docs/model_inventory.md``).

How it fits:
    Called by the ``forecast`` and ``backtest`` CLI commands; its monitoring
    flag feeds early-warning indicators EWI-09 to EWI-11; backtest.py measures it.

Method:
    Segments: O.D product x counterparty x insured flag; balance = sum of
Maturity Amount in USD per business day (snapshot history). The model works on
log balances ``y`` and is deliberately simple (Excel: MEDIAN, PERCENTILE.INC,
EXP and one recursive EWMA column):

* seasonal level ``S`` = median of the last ``same_weekday_obs`` (4) log
  balances observed on the target date's weekday, up to the origin ``t``;
* drift ``g_t`` = EWMA of daily log changes: g_t = a * (y_t - y_{t-1}) + (1 - a) * g_{t-1}
  (a = ``ewma_alpha``; g starts at the first change);
* point forecast for business-day horizon h: yhat = S + g_t * (t + h - ibar),
  where ibar = mean position of the observations in the median (the drift
  carries the seasonal level from the middle of those observations to the
  target date); forecast level = EXP(yhat);
* bands: yhat + empirical 5% / 95% quantiles of the past residuals
  y_{s+h} - yhat(s, h) of the same segment and horizon, over origins s with
  s + h <= t within the rolling ``window`` (250) - no look-ahead; at least
  ``min_residuals`` residuals, otherwise no band (flagged);
* fewer than ``min_history`` (60) observations at the origin: fallback to the
  assumptions table (BAU run-off rate of the segment) and the flag
  ``insufficient_history``;
* monitoring flag: the actual balance is below the 1-day-ahead 5% band on two
  consecutive business days (feeds EWI-09..11).
* **band inflation** (``band_inflation`` = m, default 1.0; step 4, interim
  compensating control, D-104): both band offsets are widened away from the
  point forecast, lo' = lo - (m - 1)|lo|, hi' = hi + (m - 1)|hi| (in log
  space), so the band can only get wider. A conservative parameterization
  pending empirical backtesting against actual deposit outflow data; see
  ``docs/model_inventory.md`` and ``docs/findings_and_limitations.md``.
* optional extreme lower band (``extreme_q``, e.g. 1%), inflated the same way:
  column ``lower_extreme`` and monitor flag ``breach_extreme`` (EWI-09 / 11 red rule).

Worked example (band inflation, m = 1.25): past residuals give a lower
offset of -2% and an upper offset of +1.6% (in log terms). Inflated: lower
-2% - 0.25 x 2% = -2.5%, upper +1.6% + 0.25 x 1.6% = +2.0%.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

from .. import bizdays, storage
from ..common import add_usd
from . import assumptions as A


def segment_key(product: str, counterparty: object, insured: object) -> str:
    """Segment name "product|counterparty|insured", e.g. "O.D.1|Retail|FDIC" (blank values become "NULL")."""
    return f"{product}|{counterparty if isinstance(counterparty, str) else 'NULL'}|{insured if isinstance(insured, str) else 'NULL'}"


def deposit_panel(data_dir: Path, dates: Sequence[str] | None = None) -> pd.DataFrame:
    """Balances (USD) by date x segment from stored snapshots (O.D only).

    Output: a panel (a table with one row per date and one column per segment).
    """
    dates = list(dates) if dates is not None else storage.list_dates(Path(data_dir))
    rows = []
    for d in dates:
        od = storage.read_snapshot(Path(data_dir), d, tables=["O.D"])["O.D"]
        od = add_usd(od.assign(amount=pd.to_numeric(od["maturity_amount"], errors="coerce").fillna(0.0)), ("amount",))
        od["segment"] = [segment_key(p, c, i) for p, c, i in zip(od["product"], od["counterparty"], od["insured"])]
        g = od.groupby("segment")["amount_usd"].sum()
        rows.append(g.rename(d))
    panel = pd.DataFrame(rows).fillna(0.0)
    panel.index.name = "date"
    return panel.sort_index()


def _ewma_drift(y: np.ndarray, alpha: float) -> np.ndarray:
    """EWMA drift of daily log changes: g_t = alpha x (y_t - y_{t-1}) + (1 - alpha) x g_{t-1}.

    Example (alpha 0.10): previous drift 0.001, today's change 0.011 ->
    0.10 x 0.011 + 0.90 x 0.001 = 0.002.
    """
    g = np.full(len(y), np.nan)
    for t in range(1, len(y)):
        dy = y[t] - y[t - 1]
        g[t] = dy if t == 1 or np.isnan(g[t - 1]) else alpha * dy + (1 - alpha) * g[t - 1]
    return g


def point_forecasts(y: np.ndarray, weekdays: np.ndarray, target_weekday: np.ndarray, t: int, horizons: Sequence[int], k: int, g: float) -> tuple[np.ndarray, np.ndarray]:
    """yhat(t, h) for each h; returns (yhat, ibar).

    yhat = median of the last ``k`` log balances on the target weekday, plus
    drift x (days from the middle of those observations to the target).
    """
    out, ib = [], []
    for h, w in zip(horizons, target_weekday):
        idx = np.flatnonzero(weekdays[: t + 1] == w)[-k:]
        if idx.size == 0:
            out.append(np.nan)
            ib.append(np.nan)
            continue
        ibar = float(idx.mean())
        out.append(float(np.median(y[idx])) + g * (t + h - ibar))
        ib.append(ibar)
    return np.array(out), np.array(ib)


def run_baseline(panel: pd.DataFrame, horizons: Sequence[int] = (1, 5, 20, 30), settings: A.Settings | None = None,
                 fallback_runoff: dict[str, float] | None = None, calibration_end: str | None = None) -> dict[str, pd.DataFrame]:
    """Forecast every segment from every origin date for ``horizons`` (business days).

    Returns ``baseline_forecasts`` (one row per origin x segment x horizon,
    realized value attached when known), ``baseline_monitor`` (1-day-ahead
    band check and the 2-consecutive-day flag) and ``baseline_params``.
    ``fallback_runoff`` maps a segment to a 30-day cumulative run-off used when
    history is insufficient (default 0 = flat BAU table).

    No look-ahead: the band for origin t uses only residuals whose target date
    is on or before t.

    ``calibration_end`` (a date of the panel, default None) freezes the bands
    for the held-out backtest of Decision D-173: residuals whose target date is
    after it are never added to the pools, so every band after that date uses
    only residuals realized in the estimation window. Point forecasts still use
    the balances up to each origin (no look-ahead either way). None keeps the
    production behavior (rolling pools).
    """
    # Step 1: parameters from the ``baseline:`` section of config/forecast.yaml.
    s = (settings or A.load_settings()).section("baseline")
    k, alpha, window = int(s["same_weekday_obs"]), float(s["ewma_alpha"]), int(s["window"])
    min_hist, min_res = int(s["min_history"]), int(s["min_residuals"])
    lq, uq, nflag = float(s["lower_q"]), float(s["upper_q"]), int(s["flag_consecutive_days"])
    infl = float(s.get("band_inflation", 1.0))
    if infl < 1.0:
        raise A.AssumptionError(f"baseline.band_inflation must be >= 1 (it may only widen the band), got {infl}")
    xq = s.get("extreme_q")
    xq = float(xq) if xq is not None else None
    hs = sorted(set(int(h) for h in horizons) | {1})
    dates = [pd.Timestamp(d).date() for d in panel.index]
    n = len(dates)
    weekdays = np.array([d.weekday() for d in dates])
    # target dates for every origin / horizon (business-day calendar beyond the data)
    targets = {(t, h): (dates[t + h] if t + h < n else bizdays.add_business_days(dates[t], h)) for t in range(n) for h in hs}
    # Position of the last estimation date when the bands are frozen (D-173); no freezing otherwise.
    cal_idx = None if calibration_end is None else max(i for i, d in enumerate(dates) if d <= pd.Timestamp(calibration_end).date())
    rows = []
    # Step 2: per segment, point forecasts from every origin (or the assumptions-table fallback).
    for seg in panel.columns:
        lv = panel[seg].to_numpy(float)
        y = np.log(np.where(lv > 0, lv, np.nan))  # a zero balance has no log: no forecast from / for that day
        g = _ewma_drift(y, alpha)
        resid: dict[int, list[tuple[int, float]]] = {h: [] for h in hs}  # (origin, residual) once realized
        fc = {}
        for t in range(n):
            tw = np.array([targets[(t, h)].weekday() for h in hs])
            enough = (t + 1) >= min_hist and not np.isnan(g[t])
            if enough:
                yhat, _ = point_forecasts(y, weekdays, tw, t, hs, k, g[t])
                method = "seasonal_median_ewma"
            else:
                ro = (fallback_runoff or {}).get(seg, 0.0)
                # h business days ~ h x 7/5 calendar days on the assumptions-table curve
                yhat = np.array([y[t] + np.log(max(1e-12, 1 - A.curve(h * 7 / 5, ro, ro))) for h in hs])
                method = "fallback_assumptions_insufficient_history"
            for j, h in enumerate(hs):
                fc[(t, h)] = (yhat[j], method)
        # Step 3: bands from past residuals within the rolling window, widened by band_inflation (D-104).
        for t in range(n):
            for h in hs:
                yhat, method = fc[(t, h)]
                # residuals realized by origin t: origins s with s + h <= t, s >= t - window
                pool = [r for (s0, r) in resid[h] if s0 >= t - window]
                lo = hi = lox = np.nan
                if method.startswith("seasonal") and len(pool) >= min_res:
                    lo, hi = np.quantile(pool, lq), np.quantile(pool, uq)
                    lo, hi = lo - (infl - 1.0) * abs(lo), hi + (infl - 1.0) * abs(hi)
                    if xq is not None:
                        lox = np.quantile(pool, xq)
                        lox = lox - (infl - 1.0) * abs(lox)
                actual = lv[t + h] if t + h < n else np.nan
                rows.append({"origin_date": dates[t].isoformat(), "segment": seg, "horizon": h, "target_date": targets[(t, h)].isoformat(),
                             "point": float(np.exp(yhat)) if np.isfinite(yhat) else np.nan,
                             "lower": float(np.exp(yhat + lo)) if np.isfinite(lo) else np.nan,
                             "upper": float(np.exp(yhat + hi)) if np.isfinite(hi) else np.nan,
                             "lower_extreme": float(np.exp(yhat + lox)) if np.isfinite(lox) else np.nan,
                             "method": method, "n_residuals": len(pool), "band": bool(np.isfinite(lo)), "actual": actual})
            # residuals that become known at t (origin s = t - h); none after the estimation window when frozen (D-173)
            if cal_idx is not None and t > cal_idx:
                continue
            for h in hs:
                s0 = t - h
                if s0 >= 0:
                    yh, method = fc[(s0, h)]
                    if method.startswith("seasonal") and np.isfinite(yh) and np.isfinite(y[t]):
                        resid[h].append((s0, y[t] - yh))
    fcast = pd.DataFrame(rows)
    # Step 4: monitoring: actual(tau) vs the 1-day-ahead band from origin tau-1;
    # flag after ``flag_consecutive_days`` (2) breaches in a row (a rolling sum over 2 days = 2).
    one = fcast[fcast["horizon"] == 1].copy()
    one = one[one["actual"].notna()]
    one["date"] = one["target_date"]
    one["breach_low"] = one["band"] & (one["actual"] < one["lower"])
    one["breach_extreme"] = one["band"] & one["lower_extreme"].notna() & (one["actual"] < one["lower_extreme"])
    one = one.sort_values(["segment", "date"])
    one["flag"] = one.groupby("segment")["breach_low"].transform(lambda b: b.astype(int).rolling(nflag).sum() >= nflag).astype(bool)
    monitor = one[["date", "segment", "actual", "point", "lower", "upper", "lower_extreme", "band", "breach_low", "breach_extreme", "flag"]].reset_index(drop=True)
    out_f = fcast[fcast["horizon"].isin(list(horizons))].reset_index(drop=True)
    params = pd.DataFrame([{"parameter": key, "value": val} for key, val in s.items()])
    return {"baseline_forecasts": out_f, "baseline_monitor": monitor, "baseline_params": params}
