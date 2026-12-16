"""Prepare the ILST inputs from one snapshot: the baseline cash-flow ladder, record ownership, contingent items and liquidity resources.

Plain-English summary:
    Before any scenario runs, this module turns one day's FR 2052a snapshot
    into the pieces every scenario shares: the contractual ladder for a
    year, the list of records with the attributes the shock modules need and
    the module that "owns" each record, the off-ladder contingent items, the
    opening cash, and the securities that can be sold or pledged.

    What goes in: the snapshot, the firm configuration and the asset-class
    settings (``config/ilst/settings.yaml``). What comes out: an
    ``IlstInputs`` object. It does not apply any shock.

Regulatory basis:
    12 CFR 252.35(b)(3)(ii) (pledged-undrawn HQLA counts), 252.35(b)(3)(v)
    (diversification exemption for U.S. government, agency and GSE
    securities). Decisions D-41, D-70, D-81 (exclusive ownership), D-87.

How it fits:
    Built by ilst/run.py once per date; used by engine.py, buffer.py,
    reverse.py and the early-warning indicators.

Built once per as-of date and shared by every scenario, module, action and the
reverse-stress solver:

* ``pieces`` - the **contractual** component of the baseline ladder
  (:func:`liquidity_ews.forecast.ladder.build_ladder`, horizon 365 days): one row
  per record piece and day (range buckets spread evenly, D-70), signed USD
  (inflow +, outflow -). Day 0 = Open (demand), days 1..365; flows beyond
  day 365 are dropped (they cannot affect a 1-year horizon).
* ``records`` - one row per flow-table record with the attributes the shock
  modules segment on (counterparty group, insured, collateral level, trigger,
  open / term, forward start, affiliate) and its **owner**: the one module that
  may change its cash flows, ``contractual_only`` or ``excluded`` (with the
  reason). Ownership is exclusive, so contractual + each module adds up to the
  total and nothing is counted twice (D-81).
* ``contingent`` - off-ladder items the modules use: undrawn facilities
  provided (O.O.4-7, O.O.17-18) and purchased (I.O.4), downgrade / MTM collateral
  (O.O.8-O.O.16), derivative deliverables (S.DC.13/15/16).
* ``cash0`` - opening liquidity: unrestricted reserve balances (I.A.3, all
  currencies at the fixed synthetic FX rates, D-41) less the reserve balance
  requirement.
* ``inventory`` - highly liquid securities available to monetise: unencumbered
  I.A.1 under treasury control in an HQLA collateral class, plus (if configured)
  HQLA pledged to a central bank / FHLB with no credit extended (I.A.2,
  12 CFR 252.35(b)(3)(ii)); each mapped to an asset class of the settings.
* ``non_hqla_mv`` - unencumbered non-HQLA securities (I.A.1), the pool of the
  ``asset_sale`` management action; ``capacity`` - undrawn central bank / FHLB
  capacity secured by non-HQLA collateral (I.A.2 lendable value), the pool of
  ``secured_borrowing`` actions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import buckets, rules
from ..common import add_usd, consolidated_entities, counterparty_group
from ..config import FirmConfig
from ..forecast import ladder as L
from ..forecast.assumptions import collateral_level

# The ILST runs to one year (the longest Reg YY planning horizon, set in config/ilst/settings.yaml).
HORIZON = 365
#: 12 CFR 252.35(b)(3)(v): cash and securities issued or guaranteed by the United States, a U.S. government
#: agency or a U.S. GSE are exempt from the diversification requirement (FR 2052a Appendix III classes).
US_EXEMPT_COLLATERAL = frozenset({"A-1-Q", "A-2-Q", "A-3-Q", "A-4-Q", "A-5-Q", "G-1-Q", "G-2-Q", "G-3-Q"})
NDAYS = HORIZON + 1  # days 0..365

# FR 2052a products used by the shock modules (by product id).
FACILITY_PRODUCTS = ("O.O.4", "O.O.5", "O.O.6", "O.O.7", "O.O.17", "O.O.18")
PURCHASED_LINES = ("I.O.4",)
NOTCH_COLLATERAL = {1: "O.O.13", 2: "O.O.14", 3: "O.O.15", 4: "O.O.16"}  # cumulative total collateral required
NOTCH_REHYP = {1: "O.O.9", 2: "O.O.10", 3: "O.O.11", 4: "O.O.12"}  # cumulative loss of rehypothecation rights
MTM_PRODUCT = "O.O.8"
SDC_DELIVERABLES = ("S.DC.13", "S.DC.15", "S.DC.16")  # disputes deliverable, sleeper deliverable, required deliverable
# Default owner module of each flow table's records (Decision D-81); exceptions are set in build_inputs.
MODULE_OF_TABLE = {"O.D": "deposit_decay", "O.W": "wholesale_rollover", "O.S": "wholesale_rollover",
                   "I.U": "inflow_rollover", "I.S": "inflow_rollover", "I.O": "inflow_rollover", "O.O": "contractual_only"}


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour) making the class a dataclass (a simple named container for related fields).
@dataclass
class IlstInputs:
    """Everything the ILST scenarios share for one as-of date (see the module docstring for each field)."""

    as_of: str
    firm: FirmConfig
    pieces: pd.DataFrame
    records: pd.DataFrame
    contingent: pd.DataFrame
    cash0: float
    cash_detail: pd.DataFrame
    inventory: pd.DataFrame
    non_hqla_mv: float
    capacity: dict[str, float]
    excluded: pd.DataFrame
    snapshot_hash: str | None = None
    notes: list[str] = field(default_factory=list)
    #: Data folder the snapshot was read from; the buffer concentration test finds the date's
    #: securities master through it (Decision D-160). None for a snapshot built in memory.
    data_dir: Path | None = None

    def contractual_daily(self, affiliate: bool | None = None) -> np.ndarray:
        """Signed contractual flows per day 0..365 (``affiliate`` None = all, True/False = intragroup affiliate flows only / excluded)."""
        p = self.pieces
        if affiliate is not None:
            p = p[p["affiliate"] == affiliate]
        out = np.zeros(NDAYS)
        if not p.empty:
            np.add.at(out, p["day"].to_numpy(int), p["signed_usd"].to_numpy(float))
        return out


def _attrs(snapshot: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per flow-table record with the columns the modules segment on (missing columns filled with None)."""
    rows = []
    for t in L.INFLOW_TABLES + L.OUTFLOW_TABLES:
        df = snapshot.get(t)
        if df is None or df.empty:
            continue
        cols = {}
        for c in ("record_id", "product", "counterparty", "insured", "collateral_class", "trigger", "maturity_bucket", "forward_start_bucket",
                  "internal", "internal_counterparty", "maturity_amount", "currency"):
            cols[c] = df[c].to_numpy() if c in df.columns else np.full(len(df), None, dtype=object)
        f = pd.DataFrame(cols)
        f["table"] = t
        rows.append(f)
    if not rows:
        return pd.DataFrame(columns=["record_id", "product", "counterparty", "insured", "collateral_class", "trigger", "maturity_bucket",
                                     "forward_start_bucket", "internal", "internal_counterparty", "maturity_amount", "currency", "table"])
    return pd.concat(rows, ignore_index=True)


def payment_services_exclusions(buffer_settings: Mapping[str, Any]) -> tuple[str, ...]:
    """I.A.2 sub-products whose pledged-undrawn HQLA is left out of the buffer as payment-services collateral.

    Why: counsel's optional conservative policy (register Q-057, Decision D-141),
    aligning the Reg YY buffer with the 12 CFR 249.3 "Encumbered" test, which
    keeps pledged collateral out when it supports access to central-bank payment
    services. Read from ``buffer`` in config/ilst/settings.yaml; empty when the
    switch ``exclude_payment_services_collateral`` is off.
    Example: switch on, list ["Federal Reserve Bank"]: HQLA pledged at the Federal
    Reserve Bank with no credit drawn no longer counts.
    """
    if not buffer_settings.get("exclude_payment_services_collateral"):
        return ()
    return tuple(buffer_settings.get("payment_services_sub_products") or ())


def build_inputs(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, asset_classes: Mapping[str, Mapping],
                 include_pledged_undrawn_hqla: bool = True, as_of: str | None = None, snapshot_hash: str | None = None,
                 payment_services_sub_products: tuple[str, ...] = (), data_dir: str | Path | None = None) -> IlstInputs:
    """Ingest one snapshot for the ILST (see module docstring).

    ``payment_services_sub_products`` (from :func:`payment_services_exclusions`)
    removes pledged-undrawn HQLA at those I.A.2 sub-products (Decision D-141).
    ``data_dir`` is the folder the snapshot came from, kept so the buffer
    concentration test can find the date's securities master (Decision D-160).
    """
    as_of = as_of or str(firm.as_of_date)
    # Step 1: the contractual ladder for 365 days, the same as the forecast ladder (Decision D-87).
    lad = L.build_ladder(snapshot, firm, horizon=HORIZON)
    det = lad["ladder_detail"]
    pieces = det[(det["component"] == L.CONTRACTUAL) & (det["day"] <= HORIZON)][["table", "product", "record_id", "direction", "bucket", "forward_start", "day", "amount_usd", "signed_usd", "spread"]].copy()
    pieces["day"] = pieces["day"].astype(int)

    # Step 2: record attributes: intragroup (consolidated) vs affiliate, counterparty group, collateral level, open, forward, trigger.
    rec = _attrs(snapshot)
    rec = add_usd(rec.assign(amount=pd.to_numeric(rec["maturity_amount"], errors="coerce").fillna(0.0)), ("amount",))
    scope = consolidated_entities(firm)
    internal = rec["internal"] == "Y"
    rec["consolidated_intragroup"] = internal & rec["internal_counterparty"].isin(scope)
    rec["affiliate"] = internal & ~rec["consolidated_intragroup"]
    rec["cp_group"] = rec["counterparty"].map(counterparty_group)
    rec["insured"] = rec["insured"].fillna("")
    rec["collateral"] = rec["collateral_class"].map(collateral_level)
    rec["is_open"] = rec["maturity_bucket"] == buckets.OPEN
    rec["forward"] = rec["forward_start_bucket"].map(lambda x: isinstance(x, str) and x != "")
    rec["trigger"] = rec["trigger"].fillna("N")

    # Step 3: owner of each record (Decision D-81). Start from the table default, then override:
    # consolidated intragroup -> excluded; affiliate -> contractual only; forward-starting -> contractual only;
    # off-ladder facilities -> facility_drawdown; collateral triggers -> collateral_triggers; anything else off-ladder -> excluded.
    # ``series.mask(condition, value)`` replaces the values where the condition is True.
    excl = lad["ladder_excluded"]
    excl_ids = set(zip(excl["table"], excl["record_id"]))
    in_ladder = [(t, r) not in excl_ids for t, r in zip(rec["table"], rec["record_id"])]
    rec["in_ladder"] = in_ladder
    owner = rec["table"].map(MODULE_OF_TABLE)
    reason = pd.Series("", index=rec.index, dtype=object)
    prod = rec["product"]
    owner = owner.mask(rec["consolidated_intragroup"], "excluded")
    reason = reason.mask(rec["consolidated_intragroup"], "intragroup between consolidated entities (no consolidated cash flow)")
    owner = owner.mask(rec["affiliate"] & ~rec["consolidated_intragroup"], "contractual_only")
    reason = reason.mask(rec["affiliate"] & ~rec["consolidated_intragroup"], "affiliate (intragroup outside the consolidation scope): contractual, no behavioural shock")
    fwd = rec["forward"] & rec["in_ladder"] & ~rec["consolidated_intragroup"] & ~rec["affiliate"]
    owner = owner.mask(fwd, "contractual_only")
    reason = reason.mask(fwd, "forward-starting: contractual (no behavioural change, D-70)")
    perp = (rec["maturity_bucket"] == buckets.PERPETUAL) & ~rec["consolidated_intragroup"]
    reason = reason.mask(perp & (owner != "excluded"), "perpetual: no cash flow within 365 days")
    notin = ~rec["in_ladder"] & ~rec["consolidated_intragroup"]
    fac = notin & prod.isin(FACILITY_PRODUCTS + PURCHASED_LINES)
    trig = notin & prod.isin([MTM_PRODUCT, *NOTCH_COLLATERAL.values(), *NOTCH_REHYP.values()])
    owner = owner.mask(fac, "facility_drawdown").mask(trig, "collateral_triggers")
    other = notin & ~fac & ~trig
    owner = owner.mask(other, "excluded")
    reason = reason.mask(other, rec["product"].map(L.LADDER_EXCLUDED).fillna("not a cash flow of the ladder"))
    # trigger deposits (O.D Trigger = Y, open maturity): owned by collateral_triggers when a downgrade is applied (engine decides)
    rec["trigger_deposit"] = (rec["table"] == "O.D") & (rec["trigger"] == "Y") & rec["is_open"] & (owner == "deposit_decay")
    rec["owner"] = owner
    rec["reason"] = reason

    # contingent items used by modules
    cont = rec[fac | trig][["table", "record_id", "product", "cp_group", "insured", "collateral", "maturity_bucket", "amount_usd"]].copy()
    sdc = snapshot.get("S.DC")
    if sdc is not None and not sdc.empty:
        s = sdc[sdc["product"].isin(SDC_DELIVERABLES)].copy()
        if not s.empty:
            s = add_usd(s.assign(amount=pd.to_numeric(s["market_value"], errors="coerce").fillna(0.0)), ("amount",))
            s["table"] = "S.DC"
            s["cp_group"] = s["counterparty"].map(lambda c: counterparty_group(c) if isinstance(c, str) and c else "NULL")
            s["insured"] = ""
            s["collateral"] = s["collateral_class"].map(collateral_level)
            s["maturity_bucket"] = None
            cont = pd.concat([cont, s[cont.columns]], ignore_index=True)

    # opening liquidity and inventory
    ia = snapshot.get("I.A")
    ia = add_usd(ia.assign(amount=pd.to_numeric(ia["market_value"], errors="coerce").fillna(0.0), lend=pd.to_numeric(ia["lendable_value"], errors="coerce").fillna(0.0)), ("amount", "lend"))
    cash = ia[ia["product"] == "I.A.3"][["record_id", "product", "sub_product", "currency", "amount_usd"]].copy()
    # Deducted only when I.A.3 is supplied gross; FR 2052a I.A.3 is net of it (Decision D-144).
    rbr = float(firm.reserve_balance_deduction_mn)
    cash0 = float(cash["amount_usd"].sum()) - rbr
    cls_of: dict[str, tuple[str, str, bool]] = {}
    for name, spec in asset_classes.items():
        for cc in spec["collateral_classes"]:
            if cc in cls_of:
                raise ValueError(f"collateral class {cc} is in two asset classes ({cls_of[cc][0]}, {name})")
            cls_of[cc] = (name, spec["level"], bool(spec["diversification_exempt"]))
    fs_empty = ia["forward_start_bucket"].isna() | (ia["forward_start_bucket"].astype(str) == "")
    unenc = (ia["product"] == "I.A.1") & (ia["treasury_control"] == "Y") & ia["encumbrance_type"].isna() & fs_empty
    inv = ia[unenc & ia["collateral_class"].isin(list(cls_of))].copy()
    inv["pledged_undrawn"] = False
    if include_pledged_undrawn_hqla:
        pl = ia[(ia["product"] == "I.A.2") & ia["collateral_class"].isin(list(cls_of)) & ~ia["sub_product"].isin(list(payment_services_sub_products))].copy()
        pl["pledged_undrawn"] = True
        inv = pd.concat([inv, pl], ignore_index=True)
    inv["asset_class"] = inv["collateral_class"].map(lambda c: cls_of[c][0])
    inv["level"] = inv["collateral_class"].map(lambda c: cls_of[c][1])
    inv["diversification_exempt"] = inv["collateral_class"].isin(list(US_EXEMPT_COLLATERAL))
    inv = inv.rename(columns={"amount_usd": "mv_usd"})[["record_id", "product", "sub_product", "collateral_class", "asset_class", "level", "diversification_exempt", "pledged_undrawn", "mv_usd"]]
    hqla_all = set(rules.COLLATERAL_SETS["HQLA"])
    nonh = ia[(ia["product"] == "I.A.1") & ia["encumbrance_type"].isna() & fs_empty & ~ia["collateral_class"].isin(list(hqla_all))]
    nonh = nonh[~nonh["collateral_class"].isin(list(rules.COLLATERAL_SETS["NON_HQLA_LOANS"]))]
    cap = ia[(ia["product"] == "I.A.2") & ~ia["collateral_class"].isin(list(hqla_all))]
    capacity = {str(k): float(v) for k, v in cap.groupby("sub_product")["lend_usd"].sum().items()}
    notes = []
    if rbr:
        notes.append(f"reserve balance requirement {rbr:,.1f} deducted from opening liquidity")
    ex = rec[rec["owner"] == "excluded"][["table", "record_id", "product", "amount_usd", "reason"]]
    return IlstInputs(as_of=as_of, firm=firm, pieces=_tag_pieces(pieces, rec), records=rec, contingent=cont.reset_index(drop=True), cash0=cash0,
                      cash_detail=cash, inventory=inv.reset_index(drop=True), non_hqla_mv=float(nonh["amount_usd"].sum()), capacity=capacity,
                      excluded=ex.reset_index(drop=True), snapshot_hash=snapshot_hash, notes=notes,
                      data_dir=Path(data_dir) if data_dir is not None else None)


def _tag_pieces(pieces: pd.DataFrame, rec: pd.DataFrame) -> pd.DataFrame:
    """Copy each record's owner and segment attributes onto its ladder pieces (a lookup by table and record id)."""
    r = rec.set_index(["table", "record_id"])
    key = pd.MultiIndex.from_arrays([pieces["table"], pieces["record_id"]])
    p = pieces.copy()
    for c in ("owner", "affiliate", "cp_group", "insured", "collateral", "is_open", "trigger_deposit"):
        p[c] = r[c].reindex(key).to_numpy()
    p["affiliate"] = p["affiliate"].astype(bool)
    return p.reset_index(drop=True)
