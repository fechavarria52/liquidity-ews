"""Build the cash-flow maturity ladder, day 0 to the horizon (spec 04 B.2.1; 12 CFR 252.34(e)(2)(iii) per spec 04).

Plain-English summary:
    A maturity ladder lists, for each future day, the cash that comes in and
    goes out, and the running (cumulative) gap. This module builds it from
    one day's FR 2052a records. It keeps two views side by side and never
    mixes them: the **contractual** view (what the records say, no
    behaviour) and a **behavioural adjustment** (what a scenario of the
    assumptions table changes: deposit run-off, rollover, facility draws).

    What goes in: a snapshot, the firm configuration, optionally the HQLA
    amount and per-record behavioural parameters. What comes out: a
    dictionary of tables (``ladder_detail``, ``ladder``, ``ladder_summary``,
    ``ladder_currency``, ``ladder_excluded``, ``ladder_reconciliation``).
    It does not compute ratios and does not book cash to reserves (that is
    projection.py).

Regulatory basis:
    Spec 04 B.2.1 and 12 CFR 252.34(e)(2)(iii) (cash-flow projections, as
    recorded in spec 04); 12 CFR 252.35(a)(5)(iii) for committed lines
    purchased. Decisions D-70 (ladder), D-41 (FX), D-42 (intragroup).

How it fits:
    Called by the ``forecast`` CLI command, by the ILST inputs (ilst/inputs.py
    uses the same contractual view, Decision D-87), by the early-warning
    indicator EWI-19 and by the reconciliation (ladder totals = table totals).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews forecast``

Two components are built and kept **separate and labelled** (the follow-on
internal liquidity stress-testing engine combines them under its own shocks):

* ``contractual`` - what the FR 2052a records say, with no behaviour:

  - inflows from I.U, I.S, I.O; outflows from O.W, O.S, O.D, O.O; amount =
    Maturity Amount in USD (fixed synthetic FX rates, D-41). Securities held
    (I.A) are a stock, not a contractual flow: they are counterbalancing
    capacity (the ``hqla`` column of the summary), not part of the gap;
  - products that are not contractual cash flows of the firm are excluded and
    listed with the reason (:data:`LADDER_EXCLUDED`): contingent items
    (commitments, downgrade triggers), non-cash exchanges (collateral swaps,
    synthetics, short positions) and FR 2052a Appendix V double counts;
  - day mapping: Open -> day 0 (demand / overnight); Day k -> day k; a range
    bucket (e.g. "61 - 67 Days") is spread evenly over its days, each piece
    flagged ``spread=True`` (the data do not say which day); the part beyond
    the horizon, buckets starting after it and Perpetual go to the
    ``>horizon`` row (day = horizon + 1). Forward-starting records are placed
    in their Forward Start Bucket (``forward_start=True``);
  - intragroup records between consolidated entities are excluded.

* ``behavioural_adjustment`` - the change to the contractual flows implied by
  a scenario of the versioned assumptions table (B.2.2), per record:

  - open-maturity ``flow`` balances: the day-0 demand amount is reversed
    (``demand_reversal``) and replaced by the run-off curve
    B x (N(d) - N(d-1)) (``open_runoff``); what has not run off by the horizon
    stays in the ``>horizon`` row;
  - term ``flow`` items maturing on day T: the contractual repayment is
    replaced by the non-rolled share, B x (N(kT) - N((k-1)T)) at k = 1, 2, ...
    (``rollover``: rolled amounts are renewed like-for-like with the same tenor);
  - ``commitment`` rows (undrawn facilities, contingent and therefore not in
    the contractual ladder): draws B x (D(d) - D(d-1)) (``commitment_draw``);
    committed lines *purchased* (I.O.4) can never be drawn within 30 days
    (12 CFR 252.35(a)(5)(iii), enforced by the assumptions validator);
  - ``static`` and ``monetise`` rows: no adjustment.

  N and D are the cumulative curves of :func:`~liquidity_ews.forecast.assumptions.curve`
  (linear to day 30, linear to day 90, flat afterwards). The flows are the
  same closed-form cash flows the roll-forward projection books to reserves.

``behavioural = contractual + behavioural_adjustment``. Horizons up to
:data:`MAX_HORIZON` (365) days are supported; the default is 90.
Everything is reproducible with SUMIFS on ``ladder_detail``.

Worked example (spreading a range bucket): 70 maturing in "61 - 67 Days" is
spread as 10 on each of days 61 to 67, each piece flagged ``spread=True``.
With a 64-day horizon, days 61 to 64 get 10 each and 30 goes to ">64".
"""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from .. import buckets
from ..common import add_usd, consolidated_entities
from ..config import FirmConfig
from . import assumptions as A

# Inflow tables (unsecured, secured, other) and outflow tables (wholesale, secured, deposits, other).
INFLOW_TABLES = ("I.U", "I.S", "I.O")
OUTFLOW_TABLES = ("O.W", "O.S", "O.D", "O.O")
DEFAULT_HORIZON = 90
MAX_HORIZON = 365
# Report points: (label, through day). O/N = overnight.
SUMMARY_POINTS = (("O/N", 1), ("7d", 7), ("30d", 30), ("90d", 90), ("180d", 180), ("365d", 365))
CONTRACTUAL, BEHAVIOURAL = "contractual", "behavioural_adjustment"

# Products left out of the ladder, each with its reason (Decision D-70).
# Reading tip: ``**{p: _DOUBLE for p in (...)}`` builds a dictionary with a
# dictionary comprehension and ``**`` merges it into the outer one.
_DOUBLE = "FR 2052a Appendix V double count (inside the net 30-day derivative lines / other products)"
_CONT = "contingent, not a contractual cash flow (behavioural component only)"
_NONCASH = "no cash leg for the firm at maturity (securities exchange / synthetic / short position)"
LADDER_EXCLUDED: dict[str, str] = {
    **{p: _DOUBLE for p in ("I.O.1", "I.O.2", "I.O.3", "O.O.1", "O.O.2", "O.O.3", "O.D.12")},
    **{p: _CONT for p in ("I.O.4", "O.O.4", "O.O.5", "O.O.6", "O.O.7", "O.O.8", "O.O.9", "O.O.10", "O.O.11", "O.O.12",
                          "O.O.13", "O.O.14", "O.O.15", "O.O.16", "O.O.17", "O.O.18")},
    **{p: _NONCASH for p in ("I.S.4", "O.S.4", "I.S.9", "I.S.10", "O.S.7", "O.S.8", "O.S.9", "O.S.10")},
}
DETAIL_COLUMNS = ["component", "adjustment_type", "table", "product", "record_id", "currency", "direction", "bucket", "forward_start",
                  "day", "amount_usd", "signed_usd", "spread"]


def _check_horizon(horizon: int) -> int:
    """Return the horizon as a whole number of days, or raise if it is outside 1..365."""
    h = int(horizon)
    if not 1 <= h <= MAX_HORIZON:
        raise ValueError(f"ladder horizon must be within 1..{MAX_HORIZON} days, got {horizon}")
    return h


def day_range(label: object, horizon: int) -> tuple[int, int] | None:
    """(first_day, last_day) of a bucket for the ladder; None = no maturity day within the horizon.

    Example: "Open" -> (0, 0); "Day 5" -> (5, 5); "61 - 67 Days" -> (61, 67);
    "Perpetual" -> None. The type hint ``tuple[int, int] | None`` (a type
    union) says "a pair of whole numbers, or None".
    """
    if not isinstance(label, str) or label == "":
        return None
    if label == buckets.OPEN:
        return (0, 0)
    if label == buckets.PERPETUAL:
        return None
    lo, hi = buckets.bucket_range(label)
    assert lo is not None
    if lo > horizon:
        return None
    return (lo, hi if hi is not None else lo)


def _flow_records(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split flow-table records into (kept, excluded-with-reason), amounts in USD.

    Excluded: the products in ``LADDER_EXCLUDED`` and intragroup records between
    consolidated entities (Decision D-42).
    """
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
        e["intragroup"] = ig[ex | ig].to_numpy()
        excl.append(e)
        rows.append(d[~(ex | ig)])
    recs = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    exc = pd.concat(excl, ignore_index=True) if excl else pd.DataFrame()
    for f in (recs, exc):
        if not f.empty:
            f["amount"] = pd.to_numeric(f["maturity_amount"], errors="coerce").fillna(0.0)
    recs = add_usd(recs, ("amount",)) if not recs.empty else recs
    exc = add_usd(exc, ("amount",)) if not exc.empty else exc
    return recs, exc


def _contractual_detail(recs: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Place each record's maturity amount on its day(s): one row per record piece.

    Inflows are positive and outflows negative in ``signed_usd``. A forward-starting
    record is placed at its Forward Start Bucket (Decision D-70).
    Reading tip: ``itertuples`` walks the table row by row; ``(*base, d, ...)``
    builds a new tuple from the items of ``base`` followed by more values.
    """
    beyond = horizon + 1
    pieces = []
    has_fs = "forward_start_bucket" in recs.columns
    for r in recs.itertuples(index=False):
        fs = getattr(r, "forward_start_bucket") if has_fs else None
        fwd = isinstance(fs, str) and fs != ""
        lab = fs if fwd else r.maturity_bucket
        rng = day_range(lab, horizon)
        sign = 1.0 if r.direction == "inflow" else -1.0
        base = (CONTRACTUAL, "", r.table, r.product, r.record_id, r.currency, r.direction, lab, fwd)
        amt = float(r.amount_usd)
        if rng is None:
            pieces.append((*base, beyond, amt, sign * amt, False))
            continue
        # Spread evenly over the n days of the bucket; the part past the horizon goes to the ">horizon" row.
        lo, hi = rng
        n = hi - lo + 1
        share = amt / n
        within = max(0, min(hi, horizon) - lo + 1)
        for d in range(lo, lo + within):
            pieces.append((*base, d, share, sign * share, n > 1))
        if within < n:
            pieces.append((*base, beyond, share * (n - within), sign * share * (n - within), True))
    return pd.DataFrame(pieces, columns=DETAIL_COLUMNS)


def _curve_increments(days: np.ndarray, v30: float, v90: float) -> np.ndarray:
    """N(d) - N(d_prev) for an increasing day sequence starting after day 0.

    Turns a cumulative curve into per-day amounts. Example: cumulative run-off
    of 3%, 5%, 6% on days 1, 2, 3 gives increments 3%, 2%, 1%.
    """
    n = A.curve(days, v30, v90)
    return np.diff(np.concatenate([[0.0], n]))


def _behavioural_detail(contractual: pd.DataFrame, excluded: pd.DataFrame, params: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Behavioural adjustments per record from per-record parameters (behaviour, v30, v90).

    v30 / v90 are the cumulative run-off (or non-rollover, or draw) rates at
    day 30 and day 90 from the assumptions table (Decision D-71).
    Worked example (open deposit): balance 1,000 sits on day 0 in the
    contractual view. With v30 = 10% the adjustment reverses -1,000 on day 0
    (``demand_reversal``) and puts the run-off on days 1..30 (about 3.3 a day,
    ``open_runoff``); the 900 that has not run off by day 30 (more by day 90)
    stays in the ">horizon" row.
    """
    beyond = horizon + 1
    need = {"table", "record_id", "behaviour", "v30", "v90"}
    if not need <= set(params.columns):
        raise ValueError(f"behavioural parameters need columns {sorted(need)}")
    p = params.drop_duplicates(["table", "record_id"]).set_index(["table", "record_id"])
    out: list[tuple] = []
    all_days = np.arange(1, horizon + 1)
    # Step 1: contractual pieces of "flow" records: open run-off and term rollover.
    for key, g in contractual.groupby(["table", "record_id"], sort=False):
        if key not in p.index:
            raise ValueError(f"no behavioural parameters for record {key}")
        beh, v30, v90 = p.loc[key, "behaviour"], float(p.loc[key, "v30"]), float(p.loc[key, "v90"])
        if beh != "flow":
            continue
        for r in g.itertuples(index=False):
            if r.day == beyond or r.forward_start:
                continue  # beyond the horizon / forward start: no behavioural change inside the horizon
            sign = 1.0 if r.direction == "inflow" else -1.0
            base = (BEHAVIOURAL, "", r.table, r.product, r.record_id, r.currency, r.direction, r.bucket, False)
            amt = float(r.amount_usd)
            if r.day == 0:  # open maturity: demand amount replaced by the run-off curve
                inc = amt * _curve_increments(all_days, v30, v90)
                rows = [("demand_reversal", 0, -amt, False)]
                rows += [("open_runoff", int(d), float(x), False) for d, x in zip(all_days, inc) if x != 0.0]
                rows.append(("open_runoff", beyond, amt * (1.0 - float(A.curve(horizon, v30, v90))), False))
            else:  # term: repayment at T replaced by the non-rolled share at T, 2T, ...
                T = int(r.day)
                ks = np.arange(T, horizon + 1, T)
                inc = amt * _curve_increments(ks, v30, v90)
                rows = [("rollover", T, -amt, r.spread)]
                rows += [("rollover", int(d), float(x), r.spread) for d, x in zip(ks, inc) if x != 0.0]
                rows.append(("rollover", beyond, amt * (1.0 - float(A.curve(ks[-1], v30, v90))), r.spread))
            for typ, d, a, spread in rows:
                b = list(base)
                b[1] = typ
                b[8] = False
                out.append((*b, d, a, sign * a, spread))
    # Step 2: commitments: undrawn amounts (contingent, excluded from the contractual ladder) are drawn
    if not excluded.empty:
        com = excluded[~excluded.get("intragroup", pd.Series(False, index=excluded.index)).astype(bool)]
        for r in com.itertuples(index=False):
            key = (r.table, r.record_id)
            if key not in p.index or p.loc[key, "behaviour"] != "commitment":
                continue
            v30, v90 = float(p.loc[key, "v30"]), float(p.loc[key, "v90"])
            amt = float(r.amount_usd)
            inc = amt * _curve_increments(all_days, v30, v90)
            sign = 1.0 if r.direction == "inflow" else -1.0
            for d, x in zip(all_days, inc):
                if x != 0.0:
                    out.append((BEHAVIOURAL, "commitment_draw", r.table, r.product, r.record_id, r.currency, r.direction, r.maturity_bucket, False,
                                int(d), float(x), sign * float(x), False))
    return pd.DataFrame(out, columns=DETAIL_COLUMNS)


def behavioural_parameters(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, scenario: str, settings: A.Settings | None = None,
                           table: pd.DataFrame | None = None, base_lcr=None) -> pd.DataFrame:
    """Per-record behaviour, v30 and v90 of ``scenario`` (same derivation as the projection, incl. ``LCR_RATE`` rows).

    ``LCR_RATE`` rows reuse each record's own Part 249 rate from the as-of LCR
    (REG_STRESS scenario, Decision D-71), so the LCR is computed if not given.
    """
    # Imported inside the function to avoid a circular import (projection imports this module).
    from .. import lcr
    from . import projection

    settings = settings or A.load_settings()
    table = table if table is not None else A.load_assumptions(settings)
    base_lcr = base_lcr or lcr.compute_lcr(snapshot, firm)
    prep = projection.prepare(snapshot, firm, table, scenario, settings, base_lcr)
    return prep.record_assumptions


def build_ladder(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig | None = None, hqla: float | None = None,
                 horizon: int = DEFAULT_HORIZON, params: pd.DataFrame | None = None, scenario: str | None = None) -> dict[str, pd.DataFrame]:
    """Contractual (and, with ``params``, behavioural) ladder day 0..horizon plus a ``>horizon`` row.

    Returns ``ladder_detail`` (one row per record piece and component),
    ``ladder`` (one row per day), ``ladder_summary`` (O/N, 7d, 30d, 90d, 180d,
    365d within the horizon), ``ladder_currency`` (contractual cumulative gap
    by currency at the summary points), ``ladder_excluded`` and
    ``ladder_reconciliation`` (contractual ladder total = table total per table).

    Inputs: snapshot, firm (for the intragroup exclusion), HQLA amount (to show
    "gap + HQLA", the counterbalancing capacity), horizon in days, optional
    per-record parameters and the scenario name.
    """
    # Step 1: records and exclusions, then the contractual pieces (and behavioural pieces if given).
    horizon = _check_horizon(horizon)
    beyond = horizon + 1
    recs, exc = _flow_records(snapshot, firm)
    detail = _contractual_detail(recs, horizon) if not recs.empty else pd.DataFrame(columns=DETAIL_COLUMNS)
    if params is not None:
        bd = _behavioural_detail(detail, exc, params, horizon)
        detail = pd.concat([detail, bd], ignore_index=True) if not bd.empty else detail
    detail["scenario"] = scenario if params is not None else ""
    # Step 2: one ladder row per day 0..horizon plus the ">horizon" row.
    days = pd.DataFrame({"day": range(0, beyond + 1)})
    lad = days.copy()
    lad["label"] = lad["day"].map(lambda d: f">{horizon}" if d == beyond else ("Open/day 0" if d == 0 else f"day {d}"))

    def col(comp: str, direction: str) -> pd.Series:
        """Per-day total of one component and direction (like a SUMIFS on ladder_detail)."""
        sel = detail[(detail["component"] == comp) & (detail["direction"] == direction)]
        return lad["day"].map(sel.groupby("day")["amount_usd"].sum()).fillna(0.0)

    # Step 3: daily and cumulative gaps; ``cumsum`` is a running total.
    # behavioural = contractual + behavioural adjustment.
    lad["contractual_inflows"] = col(CONTRACTUAL, "inflow")
    lad["contractual_outflows"] = col(CONTRACTUAL, "outflow")
    lad["contractual_net"] = lad["contractual_inflows"] - lad["contractual_outflows"]
    lad["contractual_cumulative"] = lad["contractual_net"].cumsum()
    lad["behavioural_adj_inflows"] = col(BEHAVIOURAL, "inflow")
    lad["behavioural_adj_outflows"] = col(BEHAVIOURAL, "outflow")
    lad["behavioural_inflows"] = lad["contractual_inflows"] + lad["behavioural_adj_inflows"]
    lad["behavioural_outflows"] = lad["contractual_outflows"] + lad["behavioural_adj_outflows"]
    lad["behavioural_net"] = lad["behavioural_inflows"] - lad["behavioural_outflows"]
    lad["behavioural_cumulative"] = lad["behavioural_net"].cumsum()
    # Step 4: share of each day's contractual amount that comes from spreading a range bucket.
    c = detail[detail["component"] == CONTRACTUAL]
    g_sp = c[c["spread"].astype(bool)].groupby("day")["amount_usd"].sum()
    g_all = c.groupby("day")["amount_usd"].sum()
    lad["spread_share"] = (lad["day"].map(g_sp).fillna(0.0) / lad["day"].map(g_all).replace(0, np.nan)).fillna(0.0)
    lad["has_spread"] = lad["spread_share"] > 0
    # backward-compatible aliases (contractual view)
    lad["inflows"], lad["outflows"] = lad["contractual_inflows"], lad["contractual_outflows"]
    lad["net_gap"], lad["cumulative_gap"] = lad["contractual_net"], lad["contractual_cumulative"]
    lad["scenario"] = scenario if params is not None else ""
    # Step 5: summary at O/N, 7d, 30d, ... with "gap + HQLA".
    summ = []
    for name, h in SUMMARY_POINTS:
        if h > horizon:
            continue
        w = lad[lad["day"] <= h]
        cg, bg = float(w["contractual_net"].sum()), float(w["behavioural_net"].sum())
        summ.append({"horizon": name, "through_day": h, "cum_inflows": float(w["contractual_inflows"].sum()),
                     "cum_outflows": float(w["contractual_outflows"].sum()), "cumulative_gap": cg,
                     "behavioural_cum_inflows": float(w["behavioural_inflows"].sum()) if params is not None else np.nan,
                     "behavioural_cum_outflows": float(w["behavioural_outflows"].sum()) if params is not None else np.nan,
                     "behavioural_cumulative_gap": bg if params is not None else np.nan,
                     "hqla": hqla, "gap_plus_hqla": (cg + hqla) if hqla is not None else np.nan,
                     "behavioural_gap_plus_hqla": (bg + hqla) if (hqla is not None and params is not None) else np.nan,
                     "includes_spread": bool(w["has_spread"].any()), "scenario": scenario if params is not None else ""})
    summary = pd.DataFrame(summ)
    # Step 6: contractual cumulative gap by currency.
    cur_rows = []
    for name, h in SUMMARY_POINTS:
        if h > horizon:
            continue
        w = c[c["day"] <= h].groupby("currency")["signed_usd"].sum()
        for cur, v in w.items():
            cur_rows.append({"horizon": name, "through_day": h, "currency": cur, "contractual_cumulative_gap_usd": float(v)})
    by_cur = pd.DataFrame(cur_rows, columns=["horizon", "through_day", "currency", "contractual_cumulative_gap_usd"])
    # Step 7: control. Ladder total per table must equal the table's total (difference 0).
    tot = recs.groupby(["table", "direction"], as_index=False)["amount_usd"].sum().rename(columns={"amount_usd": "table_total_usd"}) if not recs.empty else pd.DataFrame(columns=["table", "direction", "table_total_usd"])
    lt = c.groupby(["table", "direction"], as_index=False)["amount_usd"].sum().rename(columns={"amount_usd": "ladder_total_usd"})
    rec = tot.merge(lt, on=["table", "direction"], how="outer").fillna(0.0)
    rec["difference"] = rec["ladder_total_usd"] - rec["table_total_usd"]
    ecols = ["table", "record_id", "product", "maturity_bucket", "amount_usd", "reason"]
    exc_out = exc[ecols] if not exc.empty else pd.DataFrame(columns=ecols)
    return {"ladder_detail": detail, "ladder": lad, "ladder_summary": summary, "ladder_currency": by_cur,
            "ladder_excluded": exc_out, "ladder_reconciliation": rec}
