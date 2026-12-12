"""Project the LCR (daily) and NSFR (weekly) forward by rolling the balance sheet day by day, re-using the ratio engines (spec 04 B.2.3).

Plain-English summary:
    Starting from today's FR 2052a snapshot, this module builds a projected
    snapshot for each future day: balances run off, mature, roll over or are
    drawn according to the behavioural assumptions; the net cash is booked to
    the Federal Reserve balance (selling HQLA if reserves would go
    negative). Each projected snapshot is then fed to the **same** LCR and
    NSFR engines used for the actual ratios, so the projection cannot drift
    from the regulatory calculation.

    What goes in: the as-of snapshot, the firm configuration, a scenario name
    (BAU or REG_STRESS) and the assumptions table and settings. What comes
    out: a ``ProjectionResult`` with the daily LCR path, the NSFR path, a
    summary (minimum, day of minimum, first day below the internal target and
    below 100%, survival day) and the per-record assumptions used.

    What it deliberately does not do: it does not apply its own ratio
    arithmetic, and the path after the survival day is mechanical, not a
    meaningful ratio (Decision D-73).

Regulatory basis:
    Spec 04 B.2.3; Decisions D-71 (assumptions, REG_STRESS reuses each
    record's own Part 249 rate), D-72 (I.O.4), D-73 (cash and survival), D-74
    (static items), D-75 (maturity profile). Internal targets come from
    ``config/forecast.yaml`` and are illustrative (D-80).

How it fits:
    Called by the ``forecast`` CLI command, the daily run, the early-warning
    indicators (projected LCR / NSFR) and the validation sensitivities.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews forecast``

Mechanics, for each calendar day ``d`` = 0..horizon a projected FR 2052a snapshot is built
from the as-of snapshot and the behavioural assumptions, and the **same**
:func:`liquidity_ews.lcr.compute_lcr` (daily) and
:func:`liquidity_ews.nsfr.compute_nsfr` (weekly, plus days 30 and 90) are run on it.

Mechanics per record of the flow tables (I.U, I.S, I.O, O.W, O.S, O.D, O.O),
all closed-form so that step 4 can reproduce them with Excel formulas:

* ``v30`` / ``v90``: the record's cumulative run-off (open maturity), non-roll
  share (term) or draw share (commitment) at day 30 / 90 from its assumption
  row; ``LCR_RATE`` rows use the record's own Part 249 rate from the as-of LCR
  (weighted amount / amount), 90-day = min(1, multiplier x rate).
  ``N(d)`` = :func:`~liquidity_ews.forecast.assumptions.curve` (linear).
* **open maturity** (bucket Open): balance(d) = B x (1 - N(d)).
* **term** with residual maturity T days: unchanged until day T. At each
  maturity date m = T, 2T, 3T ... the balance is reset to B x (1 - N(m))
  (the non-rolled share leaves, the rest is rolled like-for-like).
  Range buckets starting on or before day 120 are first spread evenly over
  their days (as in the ladder); later range buckets use their midpoint.
  Maturity profile (``projection.profile``, D-75):
  ``stationary`` (default) - the bucket of every balance is held constant:
  as a balance ages, the like-for-like replacement of maturing business
  refills its bucket (a constant, stationary book; the "flat balance sheet"
  of spec 04 B.2.3). ``ageing`` - buckets age day by day (remaining T - d) and
  rolled items restart with tenor T; this shows the pure contractual drift of
  the as-of profile (items beyond day 30 move into the LCR window) and is
  reported for information.
* **commitment**: undrawn(d) = U x (1 - D(d)); the drawn amount becomes a
  loan (I.U.5, or I.U.6 retail for mortgage commitments) maturing in
  ``drawn_loan_maturity_days``.
* **static**: held at the reported amount and bucket.
* Cash: liabilities that run off / are not rolled and drawn commitments pay
  cash; assets that run off / are not rolled receive cash (all in USD at the
  fixed synthetic FX rates). The cumulative cash is booked to Federal Reserve
  balances (I.A.3). If reserves would turn negative, unencumbered level 1,
  then level 2A, then level 2B securities (I.A.1) are sold pro rata (``monetise``
  rows, with their haircut); if those are exhausted, reserves are left
  negative (``shortfall_usd``; the projected LCR can then turn negative) and an
  error finding is raised - the first such day is the stressed survival horizon.
* Secured funding (O.S) that is not rolled releases its collateral: the
  collateral value is added back to unencumbered I.A.1 of the same class and
  removed pro rata from encumbered I.A.7 of that class (if present).
* Intragroup records between consolidated entities are held static (no cash at
  consolidated level). Records with a forward start are held static.
* Stock tables (I.A apart from reserves / sales / released collateral) and
  supplemental tables (S.*) are held constant (like-for-like reinvestment).

Worked example (open deposit, REG_STRESS): a stable retail deposit of 1,000
with its Part 249 run-off rate of 3% has v30 = 3%; on day 10 its balance is
1,000 x (1 - 0.03 x 10/30) = 990, and 10 of cash has left reserves.
"""

from __future__ import annotations

import datetime as dt
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from .. import buckets, lcr, nsfr, rules
from ..common import Finding, consolidated_entities, findings_frame, usd_rate
from ..config import FirmConfig
from . import assumptions as A

# Inflow tables: their run-off brings cash in (+1); every other flow table pays cash out (-1).
ASSET_TABLES = ("I.U", "I.S", "I.O")


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour) making the class a dataclass (a simple named container for
# related fields). "Picklable" means it can be copied to another process for
# parallel runs.
@dataclass
class Prepared:
    """Everything needed to build the projected snapshot of any day (picklable)."""

    scenario: str
    base: dict[str, pd.DataFrame]
    pieces: pd.DataFrame
    record_assumptions: pd.DataFrame
    monetise: tuple[tuple[str, float], ...]
    drawn_loan_days: int
    fed_template: pd.Series
    findings: list[Finding]
    profile: str = "stationary"


def _lcr_rates(base_lcr: lcr.LcrResult) -> pd.Series:
    """Weighted LCR amount (USD) per (table, record id) from the as-of LCR; divided by the amount later to get each record's rate."""
    r = base_lcr.records
    r = r[r["component"].isin(["OUTFLOW", "INFLOW"])]
    w = r.groupby(["table", "record_id"])["weighted_usd"].sum()
    return w


def prepare(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, table: pd.DataFrame, scenario: str,
            settings: A.Settings, base_lcr: lcr.LcrResult) -> Prepared:
    """Do the one-off work for a scenario: match assumptions, derive each record's v30 / v90, split records into pieces.

    Output: a ``Prepared`` object from which any day's snapshot can be built
    quickly by :func:`project_snapshot`.
    """
    findings: list[Finding] = []
    proj = settings.section("projection")
    split_upto = int(proj.get("split_range_buckets_up_to_day", 120))
    profile = str(proj.get("profile", "stationary"))
    if profile not in ("stationary", "ageing"):
        raise A.AssumptionError(f"projection.profile must be 'stationary' or 'ageing', got {profile!r}")
    # Step 1: gather the flow-table records with the columns the projection needs.
    recs = []
    for t in A.FLOW_TABLES:
        df = snapshot.get(t)
        if df is None or df.empty:
            continue
        d = df.reset_index(drop=True)
        cols = {c: d[c] if c in d.columns else pd.Series(None, index=d.index, dtype=object) for c in
                ("record_id", "product", "counterparty", "insured", "collateral_class", "maturity_bucket", "forward_start_bucket",
                 "currency", "maturity_amount", "collateral_value", "internal", "internal_counterparty")}
        f = pd.DataFrame(cols)
        f["table"] = t
        f["row"] = np.arange(len(d))
        recs.append(f)
    # Step 2: assumption row per record (most specific match), USD amounts.
    R = pd.concat(recs, ignore_index=True)
    R = A.match(R, table, scenario)
    R["fx"] = R["currency"].map(usd_rate)
    R["ma"] = pd.to_numeric(R["maturity_amount"], errors="coerce").fillna(0.0)
    R["cv"] = pd.to_numeric(R["collateral_value"], errors="coerce")
    R["ma_usd"] = R["ma"] * R["fx"]
    # Step 3: intragroup, forward-starting and perpetual "flow" records are held static (Decision D-74).
    beh = R["a_behaviour"].copy()
    scope = consolidated_entities(firm)
    ig = (R["internal"] == "Y") & R["internal_counterparty"].isin(scope)
    fwd = R["forward_start_bucket"].notna() & (R["forward_start_bucket"].astype(str) != "")
    perp = R["maturity_bucket"] == buckets.PERPETUAL
    beh[ig | (fwd & (beh == "flow")) | (perp & (beh == "flow"))] = "static"
    if ig.any():
        findings.append(Finding("assumption", "INTRAGROUP_STATIC", f"{int(ig.sum())} intragroup records held static (no consolidated cash flow)", float(R.loc[ig, "ma_usd"].sum()), "spec 04 B.2.3"))
    if (fwd & (R["a_behaviour"] == "flow")).any():
        findings.append(Finding("assumption", "FORWARD_START_STATIC", f"{int((fwd & (R['a_behaviour'] == 'flow')).sum())} forward-starting records held static", None, "spec 04 B.2.3"))
    R["behaviour"] = beh
    is_open = R["maturity_bucket"] == buckets.OPEN
    # Step 4: 30 / 90 day cumulative parameters (run-off for open balances, 1 - rollover for term, draw for commitments)
    t30 = np.where(R["behaviour"] == "commitment", R["a_draw_30d"], np.where(is_open, R["a_runoff_30d"], 1.0 - R["a_rollover_30d"]))
    t90 = np.where(R["behaviour"] == "commitment", R["a_draw_90d"], np.where(is_open, R["a_runoff_90d"], 1.0 - R["a_rollover_90d"]))
    # Step 5: LCR_RATE rows (REG_STRESS) use the record's own Part 249 rate =
    # weighted amount / amount from the as-of LCR; 90-day = min(1, multiplier x rate)
    # (Decision D-71). Records with no LCR rate fall back to the table numbers.
    w = _lcr_rates(base_lcr)
    key = pd.MultiIndex.from_arrays([R["table"], R["record_id"]])
    wt = pd.Series(w.reindex(key).to_numpy(), index=R.index)
    rate = (wt / R["ma_usd"].replace(0, np.nan)).clip(0, 1)
    use_lcr = (R["a_rate_basis"] == "LCR_RATE") & R["behaviour"].isin(["flow", "commitment"])
    has = use_lcr & rate.notna()
    R["rate_source"] = np.where(R["behaviour"].isin(["flow", "commitment"]), np.where(has, "LCR_RATE", np.where(use_lcr, "TABLE_FALLBACK", "TABLE")), "n/a")
    R["v30"] = np.where(has, rate.fillna(0), t30)
    R["v90"] = np.where(has, np.minimum(1.0, rate.fillna(0) * R["a_ext_90d_multiplier"].astype(float).fillna(1.0)), t90)
    R.loc[R["behaviour"] == "static", ["v30", "v90"]] = 0.0
    nfb = int((R["rate_source"] == "TABLE_FALLBACK").sum())
    if nfb:
        findings.append(Finding("info", "LCR_RATE_FALLBACK", f"{nfb} records without an as-of LCR rate (maturity > 30 days / not an LCR item) use the table rates of their assumption row", float(R.loc[R["rate_source"] == "TABLE_FALLBACK", "ma_usd"].sum()), "spec 04 B.2.2"))
    R["side"] = np.where(R["table"].isin(ASSET_TABLES), 1.0, -1.0)
    # Step 6: residual maturity / pieces. Range buckets up to day 120 (setting
    # ``split_range_buckets_up_to_day``) are split into one piece per day, as in the ladder;
    # later ones use the bucket midpoint. ``rem0`` = remaining days (0 = open, -1 = not maturing).
    pieces = []
    for i, r in R.iterrows():
        b = r["maturity_bucket"]
        if r["behaviour"] in ("static", "commitment") or b == buckets.OPEN:
            pieces.append((i, r["record_id"], 1.0, 0 if b == buckets.OPEN and r["behaviour"] == "flow" else -1))
            continue
        lo, hi = buckets.bucket_range(b)
        if hi is not None and hi > lo and lo <= split_upto:
            n = hi - lo + 1
            for k, dd in enumerate(range(lo, hi + 1)):
                pieces.append((i, f"{r['record_id']}#d{dd}", 1.0 / n, dd))
        else:
            mid = buckets.bucket_midpoint_days(b)
            pieces.append((i, r["record_id"], 1.0, int(round(mid))))
    P = pd.DataFrame(pieces, columns=["ri", "rid", "share", "rem0"])
    for c in ("table", "row", "product", "behaviour", "side", "fx", "ma", "cv", "v30", "v90", "collateral_class", "currency", "counterparty"):
        P[c] = R[c].to_numpy()[P["ri"].to_numpy()]
    # Step 7: the HQLA sale order and haircuts come from the "monetise" rows of the assumptions table.
    mon = table[(table["scenario"] == scenario) & (table["behaviour"] == "monetise")]
    if mon.empty or "L1" not in set(mon["collateral"]):
        raise A.AssumptionError(f"scenario {scenario}: no level 1 'monetise' row (needed for the reserve shortfall step)")
    order = {"L1": 0, "L2A": 1, "L2B": 2}
    monetise = tuple((r["collateral"], float(r["haircut"])) for _, r in mon.sort_values("collateral", key=lambda c: c.map(order)).iterrows())
    ia = snapshot.get("I.A")
    fed = ia[(ia["product"] == "I.A.3") & (ia["currency"] == "USD")] if ia is not None else pd.DataFrame()
    if fed.empty:
        raise ValueError("projection needs a USD I.A.3 (Federal Reserve balance) record to book cash")
    ra = R[["table", "record_id", "product", "counterparty", "insured", "collateral_class", "maturity_bucket", "ma_usd", "behaviour", "rate_source", "v30", "v90",
            "a_row", "a_product", "a_counterparty_group", "a_insured", "a_collateral", "a_rate_basis", "a_cite"]].rename(columns={"ma_usd": "amount_usd"})
    ra.insert(0, "scenario", scenario)
    return Prepared(scenario=scenario, base={k: v.reset_index(drop=True) for k, v in snapshot.items()}, pieces=P, record_assumptions=ra,
                    monetise=monetise, drawn_loan_days=int(proj.get("drawn_loan_maturity_days", 730)),
                    fed_template=fed.iloc[0], findings=findings, profile=profile)


def _state(P: pd.DataFrame, d: int, profile: str = "stationary") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """scale of each piece, remaining days (0 = Open, -1 = unchanged bucket), applied cumulative share N.

    For day ``d``: open balances have run off N(d); a term piece with tenor T
    has been reset at each maturity m = T, 2T, ... to 1 - N(m); commitments
    have drawn N(d). ``scale`` = 1 - N is the share of the original amount left.
    Example: term piece T = 10, v30 = 30%, day 25: matured at 10 and 20, last
    reset at m = 20, N = 30% x 20/30 = 20%, so 80% remains.
    ``//`` is whole-number division (25 // 10 = 2).
    """
    beh = P["behaviour"].to_numpy()
    rem0 = P["rem0"].to_numpy()
    v30, v90 = P["v30"].to_numpy(float), P["v90"].to_numpy(float)
    rem = rem0.astype(int).copy()
    N = np.zeros(len(P))
    flow = beh == "flow"
    op = flow & (rem0 == 0)
    N[op] = A.curve(d, v30[op], v90[op])
    term = flow & (rem0 > 0)
    T = np.where(term, rem0, 1)
    matured = term & (d >= T)
    k = np.where(matured, (d - T) // T, 0)
    mk = T + k * T
    N[matured] = A.curve(mk[matured], v30[matured], v90[matured])
    rem = np.where(term, np.where(matured, T - (d - mk), T - d), rem)
    rem = np.where(term & (rem <= 0), T, rem)
    if profile == "stationary":
        rem = np.where(term, -1, rem)  # bucket held constant
    com = beh == "commitment"
    N[com] = A.curve(d, v30[com], v90[com])
    scale = 1.0 - N
    return scale, rem, N


def project_snapshot(prep: Prepared, d: int) -> tuple[dict[str, pd.DataFrame], dict[str, float], list[Finding]]:
    """Build the projected FR 2052a snapshot for day ``d`` and the cash information for that day.

    Output: (projected snapshot, cash summary: cumulative cash, securities
    sold, collateral released, reserves, shortfall; findings).
    """
    P = prep.pieces
    base = prep.base
    findings: list[Finding] = []
    scale, rem, N = _state(P, d, prep.profile)
    lab_lookup = buckets._days_lookup()
    labels = np.array([None] * len(P), dtype=object)
    pos = rem > 0
    labels[pos] = [lab_lookup[x] if x < len(lab_lookup) else ">5 Yr" for x in rem[pos]]
    labels[rem == 0] = buckets.OPEN
    # Step 1: non-flow tables are copied unchanged (Decision D-74).
    out: dict[str, pd.DataFrame] = {k: v for k, v in base.items() if k not in A.FLOW_TABLES}
    beh = P["behaviour"].to_numpy()
    ma_usd = (P["ma"] * P["share"] * P["fx"]).to_numpy()
    # Step 2: cumulative cash per piece. Assets run off -> +; liabilities -> -; commitment draws -> - (O.O); I.O.4 has draw 0 by the hard rule
    cash = np.where(beh == "commitment", -np.abs(ma_usd) * N * (P["table"].to_numpy() == "O.O"), P["side"].to_numpy() * ma_usd * N)
    cash = np.where(beh == "static", 0.0, cash)
    # Step 3: scale each flow record to what is left on day d, and update its bucket if ageing.
    for t in A.FLOW_TABLES:
        sel = (P["table"] == t).to_numpy()
        if t not in base or not sel.any():
            if t in base:
                out[t] = base[t]
            continue
        Pt = P[sel]
        df = base[t].iloc[Pt["row"].to_numpy()].copy().reset_index(drop=True)
        sc = scale[sel] * Pt["share"].to_numpy()
        df["record_id"] = Pt["rid"].to_numpy()
        for c in ("maturity_amount", "collateral_value"):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce") * sc
        lt = labels[sel]
        keep_lab = pd.isna(lt) | (rem[sel] < 0)
        df["maturity_bucket"] = np.where(keep_lab, df["maturity_bucket"], lt)
        out[t] = df[sc > 1e-12].reset_index(drop=True)  # fully run-off pieces leave the balance sheet
    # Step 4: drawn commitments -> loans (I.U.5, or I.U.6 for retail mortgages), maturing after
    # ``drawn_loan_maturity_days`` (config/forecast.yaml). The risk weights 0.5 / 1.0 given to
    # these synthetic loans are written here, not read from a config file.
    com = (beh == "commitment") & (N > 0)
    if com.any():
        Pc = P[com]
        rows = []
        bucket = buckets.bucket_for_days(prep.drawn_loan_days)
        for (j, r), n_ in zip(Pc.iterrows(), N[com]):
            if r["table"] != "O.O":
                continue
            src = base["O.O"].iloc[int(r["row"])]
            retail_mortgage = r["product"] == "O.O.6"
            rows.append({"record_id": f"{r['rid']}#DRAWN", "reporting_entity": src.get("reporting_entity"), "product": "I.U.6" if retail_mortgage else "I.U.5",
                         "counterparty": "Retail" if retail_mortgage and not isinstance(src.get("counterparty"), str) else src.get("counterparty"),
                         "gsib": src.get("gsib"), "maturity_amount": float(r["ma"]) * float(r["share"]) * n_, "maturity_bucket": bucket,
                         "internal": "N", "risk_weight": 0.5 if retail_mortgage else 1.0, "business_line": src.get("business_line"),
                         "currency": src.get("currency"), "converted": False, "counterparty_id": src.get("counterparty_id")})
        if rows:
            iu = out.get("I.U", pd.DataFrame())
            out["I.U"] = pd.concat([iu, pd.DataFrame(rows).reindex(columns=iu.columns)], ignore_index=True)
    # Step 5: collateral released by secured funding not rolled: moved from encumbered I.A.7 back
    # to unencumbered I.A.1 of the same class.
    ia = base["I.A"].copy()
    os_sel = (P["table"] == "O.S").to_numpy() & (beh == "flow") & (N > 0)
    released = 0.0
    if os_sel.any():
        Po = P[os_sel]
        rel = (Po["cv"].fillna(0.0) * Po["share"]).to_numpy() * N[os_sel]
        add = pd.DataFrame({"collateral_class": Po["collateral_class"].to_numpy(), "currency": Po["currency"].to_numpy(), "mv": rel})
        add = add[add["mv"] > 0].groupby(["collateral_class", "currency"], as_index=False)["mv"].sum()
        new_rows = []
        for _, a in add.iterrows():
            enc = (ia["product"] == "I.A.7") & (ia["collateral_class"] == a["collateral_class"]) & (ia["currency"] == a["currency"])
            mvc = pd.to_numeric(ia.loc[enc, "market_value"], errors="coerce")
            if enc.any() and mvc.sum() > 0:
                f = min(1.0, a["mv"] / mvc.sum())
                ia.loc[enc, "market_value"] = mvc * (1 - f)
                if "lendable_value" in ia.columns:
                    ia.loc[enc, "lendable_value"] = pd.to_numeric(ia.loc[enc, "lendable_value"], errors="coerce") * (1 - f)
                mb = ia.loc[enc, "maturity_bucket"].iloc[0]
            else:
                mb = buckets.bucket_for_days(prep.drawn_loan_days)
            new_rows.append({"record_id": f"PROJ-REL-{a['collateral_class']}-{a['currency']}", "reporting_entity": prep.fed_template.get("reporting_entity"),
                             "product": "I.A.1", "market_value": a["mv"], "lendable_value": a["mv"], "maturity_bucket": mb, "collateral_class": a["collateral_class"],
                             "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "business_line": "Treasury", "currency": a["currency"], "converted": False})
            released += a["mv"] * usd_rate(a["currency"])
        if new_rows:
            ia = pd.concat([ia, pd.DataFrame(new_rows).reindex(columns=ia.columns)], ignore_index=True)
    # Step 6: cash to reserves; if reserves would go negative, sell unencumbered HQLA under
    # treasury control, L1 then L2A then L2B, pro rata, at the "monetise" haircut (Decision D-73).
    # A-0-Q (cash, Appendix III) is not a security and is not sold.
    cum_cash = float(cash.sum())
    fed_mask = (ia["product"] == "I.A.3") & (ia["currency"] == "USD")
    reserves0 = float(pd.to_numeric(ia.loc[fed_mask, "market_value"], errors="coerce").sum())
    sold = 0.0
    shortfall = 0.0
    if reserves0 + cum_cash < 0:
        need = -(reserves0 + cum_cash)
        unenc = (ia["product"] == "I.A.1") & (ia["treasury_control"] == "Y") & (ia["encumbrance_type"].isna() | (ia["encumbrance_type"].astype(str) == ""))
        for level, hc in prep.monetise:  # L1, then L2A, then L2B (assumption rows)
            if need <= 1e-9:
                break
            sel = unenc & ia["collateral_class"].isin(rules.COLLATERAL_SETS[level]) & (ia["collateral_class"] != "A-0-Q")
            mv = pd.to_numeric(ia.loc[sel, "market_value"], errors="coerce").fillna(0.0)
            avail = float((mv * ia.loc[sel, "currency"].map(usd_rate)).sum()) * (1 - hc)
            if avail <= 0:
                continue
            f = min(1.0, need / avail)
            ia.loc[sel, "market_value"] = mv * (1 - f)
            if "lendable_value" in ia.columns:
                ia.loc[sel, "lendable_value"] = pd.to_numeric(ia.loc[sel, "lendable_value"], errors="coerce") * (1 - f)
            sold += f * avail
            need -= f * avail
        # Anything still uncovered is a shortfall: the survival horizon has been reached.
        if need > 1e-6:
            shortfall = need
            findings.append(Finding("error", "RESERVES_NEGATIVE", f"day {d}: projected reserves negative by {need:,.1f} after selling all unencumbered level 1, 2A and 2B securities (stressed survival horizon reached)", need, "spec 04 B.2.3; EWI-20"))
    # Step 7: one extra I.A.3 record ("PROJ-CASH") carries the cumulative cash plus sale proceeds.
    cash_row = prep.fed_template.copy()
    cash_row["record_id"] = "PROJ-CASH"
    cash_row["market_value"] = cum_cash + sold
    if "lendable_value" in cash_row.index:
        cash_row["lendable_value"] = cum_cash + sold
    ia = pd.concat([ia, cash_row.to_frame().T.reindex(columns=ia.columns)], ignore_index=True)
    ia["market_value"] = pd.to_numeric(ia["market_value"], errors="coerce")
    out["I.A"] = ia
    info = {"cum_cash_usd": cum_cash, "securities_sold_usd": sold, "collateral_released_usd": released, "reserves_usd": reserves0 + cum_cash + sold, "shortfall_usd": shortfall}
    return out, info, findings


def _project_one(args: tuple) -> tuple[dict, dict | None, list[Finding]]:
    """Project one day and run the LCR (and on NSFR days the NSFR) engines on it.

    Takes one tuple argument so it can be handed to a pool of worker
    processes (parallel runs). Output: (LCR path row, NSFR path row or None, findings).
    """
    # Unpack the tuple into named variables.
    prep, firm, d, as_of, do_nsfr = args
    snap, info, fnd = project_snapshot(prep, d)
    ctx = rules.RuleContext.from_config(firm)
    ev = rules.evaluate(snap, ctx, ["LCR", "NSFR"] if do_nsfr else ["LCR"], supplementary=True)
    date = (as_of + dt.timedelta(days=d)).isoformat()
    L = lcr.compute_lcr(snap, firm, ev, as_of=date)
    s = L.summary()
    row = {"scenario": prep.scenario, "day": d, "date": date, "lcr": s["lcr"], "hqla": s["hqla"], "l1": s["l1"], "l2a": s["l2a"], "l2b": s["l2b"],
           "caps_binding": s["caps_binding"], "outflows": s["outflows"], "inflows": s["inflows"], "inflows_capped": s["inflows_capped"],
           "inflow_cap_binding": s["inflow_cap_binding"], "addon": s["addon"], "tnco": s["tnco"], **info}
    nrow = None
    if do_nsfr:
        Nn = nsfr.compute_nsfr(snap, firm, ev, as_of=date)
        nrow = {"scenario": prep.scenario, "day": d, "date": date, "nsfr": Nn.ratio, "asf": Nn.asf, "rsf": Nn.rsf}
    return row, nrow, fnd


@dataclass
class ProjectionResult:
    """One scenario's projection: LCR path, NSFR path, summary, per-record assumptions and findings."""

    scenario: str
    path: pd.DataFrame
    nsfr_path: pd.DataFrame
    summary: pd.DataFrame
    record_assumptions: pd.DataFrame
    findings: list[Finding]

    def frames(self) -> dict[str, pd.DataFrame]:
        """Tables for files and the workbook, keyed by name."""
        return {"projection_lcr_path": self.path, "projection_nsfr_path": self.nsfr_path, "projection_summary": self.summary,
                "projection_record_assumptions": self.record_assumptions, "projection_findings": findings_frame(self.findings)}


def summarise(path: pd.DataFrame, nsfr_path: pd.DataFrame, lcr_target: float, nsfr_target: float) -> pd.DataFrame:
    """For 30 and 90 days: minimum LCR and its day, first day below the internal target and below 100%,
    end-of-horizon LCR and NSFR, first shortfall day (survival horizon) and NSFR versus its target.

    The 100% (1.0) is the regulatory minimum (§249.10); the targets come from ``config/forecast.yaml``.
    ``idxmin`` gives the row label of the smallest value.
    """
    rows = []
    for h in (30, 90):
        if path.empty or path["day"].max() < h:
            continue
        p = path[path["day"] <= h]
        i = p["lcr"].idxmin()
        bt = p[p["lcr"] < lcr_target]
        b100 = p[p["lcr"] < 1.0]
        n = nsfr_path[nsfr_path["day"] <= h]
        nat = n.loc[n["day"].idxmax()] if not n.empty else None
        rows.append({"scenario": p["scenario"].iloc[0], "horizon_days": h, "lcr_day0": float(p.loc[p["day"].idxmin(), "lcr"]), "min_lcr": float(p.loc[i, "lcr"]),
                     "day_of_min": int(p.loc[i, "day"]), "date_of_min": p.loc[i, "date"], "internal_target": lcr_target,
                     "first_day_below_target": int(bt["day"].min()) if not bt.empty else None,
                     "first_day_below_100pct": int(b100["day"].min()) if not b100.empty else None,
                     "lcr_end": float(p.loc[p["day"].idxmax(), "lcr"]),
                     "nsfr_end": float(nat["nsfr"]) if nat is not None else None, "nsfr_end_day": int(nat["day"]) if nat is not None else None,
                     "first_day_shortfall": int(p[p["shortfall_usd"] > 0]["day"].min()) if (p["shortfall_usd"] > 0).any() else None,
                     "min_nsfr": float(n["nsfr"].min()) if not n.empty else None, "nsfr_target": nsfr_target,
                     "first_day_nsfr_below_target": int(n[n["nsfr"] < nsfr_target]["day"].min()) if not n.empty and (n["nsfr"] < nsfr_target).any() else None})
    return pd.DataFrame(rows)


def run_projection(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, scenario: str, settings: A.Settings | None = None,
                   table: pd.DataFrame | None = None, horizon: int | None = None, base_lcr: lcr.LcrResult | None = None,
                   workers: int | None = 1, as_of: str | dt.date | None = None) -> ProjectionResult:
    """Run one scenario's projection over the horizon (default 90 days from ``config/forecast.yaml``).

    Inputs: snapshot, firm, scenario, optional settings / assumptions / horizon /
    as-of LCR, number of parallel worker processes, as-of date.
    The NSFR is computed every ``nsfr_every_days`` (default 7), on day 30 and on the last day.
    """
    settings = settings or A.load_settings()
    table = table if table is not None else A.load_assumptions(settings)
    proj = settings.section("projection")
    H = int(horizon if horizon is not None else proj.get("horizon_days", 90))
    every = int(proj.get("nsfr_every_days", 7))
    base_lcr = base_lcr or lcr.compute_lcr(snapshot, firm)
    prep = prepare(snapshot, firm, table, scenario, settings, base_lcr)
    a0 = dt.date.fromisoformat(str(as_of)) if as_of is not None else firm.as_of_date
    nsfr_days = set(range(0, H + 1, every)) | ({30} if H >= 30 else set()) | {H}
    jobs = [(prep, firm, d, a0, d in nsfr_days) for d in range(0, H + 1)]
    workers = workers if workers is not None else (os.cpu_count() or 1)
    # Parallel: ``ProcessPoolExecutor`` runs days in several processes at once;
    # ``with ... as ex:`` (a context manager) shuts the workers down afterwards.
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = list(ex.map(_project_one, jobs, chunksize=max(1, len(jobs) // (workers * 2))))
    else:
        res = [_project_one(j) for j in jobs]
    path = pd.DataFrame([r[0] for r in res])
    path["below_target"] = path["lcr"] < settings.lcr_target
    path["below_100pct"] = path["lcr"] < 1.0
    npath = pd.DataFrame([r[1] for r in res if r[1] is not None])
    fnd = list(prep.findings)
    seen = set()
    for _, _, fl in res:
        for f in fl:
            if f.code not in seen:  # one finding per code (first day it occurs); the path carries the daily numbers
                fnd.append(f)
                seen.add(f.code)
    summary = summarise(path, npath, settings.lcr_target, settings.nsfr_target)
    return ProjectionResult(scenario, path, npath, summary, prep.record_assumptions, fnd)
