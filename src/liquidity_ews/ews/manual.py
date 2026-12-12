"""Manual market-based inputs (EWI-X1..X4: CDS spread, share price, rating, negative press) - spec 04 B.1 / B.4 item 5.

Plain-English summary:
    Four market indicators cannot be computed from FR 2052a data: the CDS (credit
    default swap, a market price for insuring against the firm's default) spread,
    the share price, rating actions and negative press. A person enters them in a
    CSV (comma-separated values, a plain-text table) file. This module reads and
    checks that file and lays the values out by date. It never fills a gap: a
    value that was not entered stays "not provided" and is never shown as GREEN.

Regulatory basis:
    SR 10-6 ¶35 (market indicators, as cited in the original text below); spec 04
    B.1 / B.4 item 5; Decision D-98.

How it fits:
    :mod:`liquidity_ews.ews.run` merges these columns with the computed metrics
    before trends and statuses are worked out.

Details:

These indicators are not derivable from FR 2052a (SR 10-6 ¶35 names them). They come from an optional
CSV with one row per date x indicator x metric::

    date,indicator_id,metric,value,source,entered_by
    2026-12-10,EWI-X1,cds_5y_bp,145,Bloomberg screen (manual),treasury.analyst

Every value is marked ``manual input``. A missing file, date or metric means **not provided**; it is
never treated as GREEN (status ``NOT_PROVIDED``). A negative-rating-watch flag (EWI-X3 ``watch_negative``)
is also passed to EWI-13 (its red rule "trigger event approaching").
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .trend import col

# Required columns of the manual CSV, and the allowed metrics per indicator. Any
# other indicator or metric in the file is rejected rather than ignored.
COLUMNS = ["date", "indicator_id", "metric", "value", "source", "entered_by"]
METRICS = {
    "EWI-X1": ("cds_5y_bp", "d_cds_5d_bp"),
    "EWI-X2": ("share_price_d5d_pct", "share_price_d20d_pct"),
    "EWI-X3": ("notches_downgraded_90d", "outlook_negative", "watch_negative"),
    "EWI-X4": ("negative_press_score",),
}


def default_path(data_dir: str | Path) -> Path:
    """Where the manual file is expected: ``<data>/inputs/market_indicators.csv``."""
    return Path(data_dir) / "inputs" / "market_indicators.csv"


def load(path: str | Path | None) -> pd.DataFrame:
    """The manual input rows (empty frame when the file does not exist).

    Why: a control on manual data. Missing columns, unknown indicator / metric
    pairs or non-numeric values stop the run with an error instead of being
    silently dropped.
    Reading tip: ``df.apply(lambda r: ..., axis=1)`` runs the small function on
    each row; ``lambda`` is a one-line unnamed function.
    """
    if path is None or not Path(path).exists():
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(path, dtype={"date": str, "indicator_id": str, "metric": str})
    miss = [c for c in COLUMNS if c not in df.columns]
    if miss:
        raise ValueError(f"{path}: missing columns {miss}")
    bad = df[~df.apply(lambda r: r["indicator_id"] in METRICS and r["metric"] in METRICS[r["indicator_id"]], axis=1)]
    if len(bad):
        raise ValueError(f"{path}: unknown indicator / metric rows: {bad[['indicator_id', 'metric']].drop_duplicates().to_dict('records')}")
    df["value"] = pd.to_numeric(df["value"], errors="raise")
    return df[COLUMNS]


def wide(df: pd.DataFrame, dates: list[str]) -> pd.DataFrame:
    """Manual metrics as wide columns on ``dates`` (NaN = not provided), plus EWI-13 ``rating_watch``.

    "Wide" means one column per indicator and metric (for example
    ``"EWI-X1|cds_5y_bp"``) and one row per date. NaN (not a number) marks a value
    nobody entered. If two rows give the same date, the last one wins.
    """
    out = pd.DataFrame(index=pd.Index(dates, name="date"))
    if df.empty:
        return out
    for (ind, m), g in df.groupby(["indicator_id", "metric"]):
        out[col(ind, m)] = g.drop_duplicates("date", keep="last").set_index("date")["value"].reindex(out.index)
    if col("EWI-X3", "watch_negative") in out.columns:
        out[col("EWI-13", "rating_watch")] = out[col("EWI-X3", "watch_negative")]
    return out
