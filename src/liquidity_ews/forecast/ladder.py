"""Contractual cash-flow ladder, day 0-90 (spec 04 B.2.1; 12 CFR 252.34(e)(2)(iii) per spec 04).

Rules (all reproducible with SUMIFS in Excel):

* Inflows: I.U, I.S, I.O records; outflows: O.W, O.S, O.D, O.O records;
  amount = Maturity Amount in USD (fixed synthetic FX rates, D-41).
  Securities held (I.A) are a stock, not a contractual flow: they are shown as
  counterbalancing capacity, not in the gap.
* Products that are not contractual cash flows of the firm are excluded and
  listed with the reason (:data:`LADDER_EXCLUDED`): contingent items
  (commitments, downgrade triggers - shown in the contingent table), non-cash
  exchanges (collateral swaps, synthetics, short positions) and FR 2052a
  Appendix V double counts.
* Day mapping: Open -> day 0 (demand / overnight); Day k -> day k; a range
  bucket (e.g. 61-67 days) is spread evenly over its days with ``spread=True``;
  the part beyond day 90 (and buckets starting after day 90, Perpetual) goes to
  the ">90" row. Forward-starting records are placed in their Forward Start
  Bucket (spec 04 B.2.1 step 1), ``forward_start=True``.
* Intragroup records between consolidated entities are excluded (consolidated view).
"""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from .. import buckets
from ..common import add_usd, consolidated_entities
from ..config import FirmConfig

INFLOW_TABLES = ("I.U", "I.S", "I.O")
OUTFLOW_TABLES = ("O.W", "O.S", "O.D", "O.O")
HORIZON = 90
BEYOND = HORIZON + 1  # the ">90" row
SUMMARY_POINTS = (("O/N", 1), ("7d", 7), ("30d", 30), ("90d", 90))

_DOUBLE = "FR 2052a Appendix V double count (inside the net 30-day derivative lines / other products)"
_CONT = "contingent, not a contractual cash flow (shown in the contingent table)"
_NONCASH = "no cash leg for the firm at maturity (securities exchange / synthetic / short position)"
LADDER_EXCLUDED: dict[str, str] = {
    **{p: _DOUBLE for p in ("I.O.1", "I.O.2", "I.O.3", "O.O.1", "O.O.2", "O.O.3", "O.D.12")},
    **{p: _CONT for p in ("I.O.4", "O.O.4", "O.O.5", "O.O.6", "O.O.7", "O.O.8", "O.O.9", "O.O.10", "O.O.11", "O.O.12",
                          "O.O.13", "O.O.14", "O.O.15", "O.O.16", "O.O.17", "O.O.18")},
    **{p: _NONCASH for p in ("I.S.4", "O.S.4", "I.S.9", "I.S.10", "O.S.7", "O.S.8", "O.S.9", "O.S.10")},
}


def _days_of(label: object) -> tuple[int, int] | None:
    """(first_day, last_day) for the ladder; None = beyond day 90 / no maturity."""
    if not isinstance(label, str) or label == "":
        return None
    if label == buckets.OPEN:
        return (0, 0)
    if label == buckets.PERPETUAL:
        return None
    lo, hi = buckets.bucket_range(label)
    assert lo is not None
    if lo > HORIZON:
        return None
    return (lo, hi if hi is not None else lo)


def _flow_records(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, excl = [], []
    scope = consolidated_entities(firm) if firm is not None else frozenset()
    for t in INFLOW_TABLES + OUTFLOW_TABLES:
        df = snapshot.get(t)
        if df is None or df.empty:
            continue
        d = df.copy()
        d["table"] = t
        d["direction"] = "inflow" if t in INFLOW_TABLES else "outflow"
        ex = d["product"].isin(list(LADDER_EXCLUDED))
        if "internal" in d.columns and "internal_counterparty" in d.columns and scope:
            ig = (d["internal"] == "Y") & d["internal_counterparty"].isin(scope)
        else:
            ig = pd.Series(False, index=d.index)
        e = d[ex | ig].copy()
        e["reason"] = np.where(ig[ex | ig], "intragroup between consolidated entities", e["product"].map(LADDER_EXCLUDED))
        excl.append(e)
        rows.append(d[~(ex | ig)])
    recs = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    exc = pd.concat(excl, ignore_index=True) if excl else pd.DataFrame()
    if not recs.empty:
        recs["amount"] = pd.to_numeric(recs["maturity_amount"], errors="coerce").fillna(0.0)
        recs = add_usd(recs, ("amount",))
    if not exc.empty:
        exc["amount"] = pd.to_numeric(exc["maturity_amount"], errors="coerce").fillna(0.0)
        exc = add_usd(exc, ("amount",))
    return recs, exc


def build_ladder(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig | None = None, hqla: float | None = None) -> dict[str, pd.DataFrame]:
    """Return ``ladder_detail``, ``ladder`` (day 0..90 + >90), ``ladder_summary``, ``ladder_excluded``, ``ladder_reconciliation``."""
    recs, exc = _flow_records(snapshot, firm)
    pieces = []
    for i, r in recs.iterrows():
        fs = r.get("forward_start_bucket") if "forward_start_bucket" in recs.columns else None
        fwd = isinstance(fs, str) and fs != ""
        rng = _days_of(fs if fwd else r["maturity_bucket"])
        sign = 1.0 if r["direction"] == "inflow" else -1.0
        base = {"table": r["table"], "product": r["product"], "record_id": r["record_id"], "currency": r.get("currency"),
                "direction": r["direction"], "bucket": fs if fwd else r["maturity_bucket"], "forward_start": fwd}
        if rng is None:
            pieces.append({**base, "day": BEYOND, "amount_usd": r["amount_usd"], "signed_usd": sign * r["amount_usd"], "spread": False})
            continue
        lo, hi = rng
        n = hi - lo + 1
        share = r["amount_usd"] / n
        within = max(0, min(hi, HORIZON) - lo + 1)
        for d in range(lo, lo + within):
            pieces.append({**base, "day": d, "amount_usd": share, "signed_usd": sign * share, "spread": n > 1})
        if within < n:
            pieces.append({**base, "day": BEYOND, "amount_usd": share * (n - within), "signed_usd": sign * share * (n - within), "spread": True})
    detail = pd.DataFrame(pieces, columns=["table", "product", "record_id", "currency", "direction", "bucket", "forward_start", "day", "amount_usd", "signed_usd", "spread"])
    days = pd.DataFrame({"day": range(0, BEYOND + 1)})
    g_in = detail[detail["direction"] == "inflow"].groupby("day")["amount_usd"].sum()
    g_out = detail[detail["direction"] == "outflow"].groupby("day")["amount_usd"].sum()
    g_sp = detail[detail["spread"]].groupby("day")["amount_usd"].sum()
    g_all = detail.groupby("day")["amount_usd"].sum()
    lad = days.copy()
    lad["label"] = lad["day"].map(lambda d: ">90" if d == BEYOND else ("Open/day 0" if d == 0 else f"day {d}"))
    lad["inflows"] = lad["day"].map(g_in).fillna(0.0)
    lad["outflows"] = lad["day"].map(g_out).fillna(0.0)
    lad["net_gap"] = lad["inflows"] - lad["outflows"]
    lad["cumulative_gap"] = lad["net_gap"].cumsum()
    lad["spread_share"] = (lad["day"].map(g_sp).fillna(0.0) / lad["day"].map(g_all).replace(0, np.nan)).fillna(0.0)
    lad["has_spread"] = lad["spread_share"] > 0
    summ = []
    for name, h in SUMMARY_POINTS:
        w = lad[lad["day"] <= h]
        summ.append({"horizon": name, "through_day": h, "cum_inflows": w["inflows"].sum(), "cum_outflows": w["outflows"].sum(),
                     "cumulative_gap": w["net_gap"].sum(), "hqla": hqla, "gap_plus_hqla": (w["net_gap"].sum() + hqla) if hqla is not None else np.nan,
                     "includes_spread": bool(w["has_spread"].any())})
    summary = pd.DataFrame(summ)
    tot = recs.groupby(["table", "direction"], as_index=False)["amount_usd"].sum().rename(columns={"amount_usd": "table_total_usd"}) if not recs.empty else pd.DataFrame(columns=["table", "direction", "table_total_usd"])
    lt = detail.groupby(["table", "direction"], as_index=False)["amount_usd"].sum().rename(columns={"amount_usd": "ladder_total_usd"})
    rec = tot.merge(lt, on=["table", "direction"], how="outer").fillna(0.0)
    rec["difference"] = rec["ladder_total_usd"] - rec["table_total_usd"]
    exc_out = exc[["table", "record_id", "product", "maturity_bucket", "amount_usd", "reason"]] if not exc.empty else pd.DataFrame(columns=["table", "record_id", "product", "maturity_bucket", "amount_usd", "reason"])
    return {"ladder_detail": detail, "ladder": lad, "ladder_summary": summary, "ladder_excluded": exc_out, "ladder_reconciliation": rec}
