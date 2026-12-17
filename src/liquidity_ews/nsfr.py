"""Compute the net stable funding ratio (NSFR, 12 CFR part 249 subpart K) from one FR 2052a snapshot.

Plain-English summary:
    The NSFR compares available stable funding (ASF: liabilities and capital
    weighted by how reliably they stay over one year) with required stable
    funding (RSF: assets and commitments weighted by how much stable funding
    they need). NSFR = ASF / RSF, and must be at least 100%.

    What goes in: one day's snapshot of FR 2052a records, the firm
    configuration (for the RSF adjustment percentage) and engine switches
    (``NsfrOptions``). What comes out: an ``NsfrResult`` with ASF, RSF, the
    derivatives build-up, one line per Appendix VIII rule, one row per record,
    and findings.

    What it deliberately does not do: it does not decide which rule a record
    falls under (that is :mod:`liquidity_ews.rules`, reading the Fed's
    Appendix VIII mapping in ``reference/nsfr_mapping.csv``), and it does not
    drop records silently.

Regulatory basis:
    Steps (spec 03 §12.3):

    1. ASF (§249.103-104) and RSF (§249.105-106) by rule line from the App
       VIII rows plus ``supplementary_rules.csv``; the factor is the line's
       factor. Encumbrance (§249.106(c)) and off-balance-sheet items
       (§249.106(a)(2), (d)) are separate App VIII tables, so each line
       carries its own cite.
    2. S.B.5 / S.B.6 rules of construction (§249.102): each adjustment record
       is routed through its reference fields to the ASF/RSF line its
       referenced product would hit and takes that line's factor (spec 03 §4,
       Decision D-67). S.B.6 is read from the amount field of that line;
       an adjustment that cannot be routed takes a conservative fallback
       factor (register Q-007, Decision D-148).
    3. Derivatives (§249.107) per the App VIII formula verified in spec 03 §7:
       current RSF = max(0, (T110 - T111) - (T112 - T113)); potential
       valuation changes 5% x (T102 + T103); 85% x (DFC T104 + IM T105); 15%
       top-up for 100%-RSF assets pledged as IM (T106-T109). (DFC: default
       fund contributions to a central counterparty; IM: initial margin; VM:
       variation margin; "T110" etc. are the App VIII derivative line numbers.)
    4. RSF = RSF adjustment percentage (§249.105(b)) x (RSF lines +
       derivatives RSF). NSFR = ASF / RSF.

    Two facts FR 2052a does not carry come from the bank's front-office layer
    (:mod:`liquidity_ews.nsfr_flags`): whether a retail O.D.15 payee is an
    identified retail customer (90% if so, else 50% as wholesale, Decision
    D-171) and whether a retail P-1 loan is on one-to-four family property
    (multifamily loans leave the retail mortgage lines, Decision D-172).

    Where the spec documents a divergence between App VIII and the rule text
    the engine follows the **rule text** by default and keeps App VIII behind
    a named switch (:class:`NsfrOptions`; ``docs/decisions.md`` D-60..D-67).
    Method write-up: ``docs/methodology.md`` section 3.

How it fits:
    Called by the ``ratios`` CLI command, :mod:`liquidity_ews.history`, the
    forecast projection (weekly NSFR), the early-warning indicators and the
    workbook tables. :mod:`liquidity_ews.controls.reconciliation` re-performs
    the arithmetic independently before publication.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10``
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from . import buckets, nsfr_flags, reference_data, rules, vocab
from .common import FSE, Finding, add_usd, findings_frame, intragroup_mask
from .config import FirmConfig

# Reading tip: ``from __future__ import annotations`` lets type hints (labels
# such as ``x: float`` that say what kind of value is expected) name classes
# defined further down. ``pd`` is pandas (tables called DataFrames, like
# spreadsheet tabs) and ``np`` is numpy (arithmetic on whole columns at once).

#: S.DC Sub-Product 2 values for agent-cleared derivatives (the firm clears for a
#: customer as agent). These are only on balance sheet in some cases (Decision D-62).
#: A tuple (a fixed, unchangeable list) of the exact FR 2052a spellings.
AGENT_SP2 = ("OTC - Centralized (Agent)", "Exchange-traded (Agent)")


# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with
# @ that adds behavior to the definition below). It makes the class a dataclass
# (a simple named container for related fields) that cannot be changed after
# it is created.
@dataclass(frozen=True)
class NsfrOptions:
    """Switches for the documented App VIII vs rule-text divergences (spec 03 §14.A). Defaults = rule text.

    Why: Appendix VIII (the Fed's FR 2052a-to-NSFR mapping) and 12 CFR 249
    disagree in a few places. The rule text is the law, so it is the default;
    the App VIII behavior is kept available so the difference can be shown.
    Any non-default switch is reported as an ``APPENDIX_VIII_SWITCHES`` finding.
    """

    #: §249.107(b)(6) gives DFC a flat 85%; the "higher of 85% or asset RSF" top-up is IM-only ((b)(7)).
    #: "rule": top-up applied to the IM share only; "appendix": App VIII T106-T109 apply it to IM *and* DFC (D-60).
    dfc_topup: str = "rule"
    #: §249.107(b)(3): VM provided in excess of the liability gets the RSF of the asset provided (no App VIII term) (D-61).
    excess_vm_provided: bool = True
    #: §249.107(a)/(b)(7): agent-cleared customer derivatives/margin count to the extent on balance sheet (firm fact) (D-62).
    agent_cleared_on_balance_sheet: bool = False
    #: §249.106(c)(3): segregation alone is not encumbrance; App VIII does not exclude it (D-63).
    segregated_is_unencumbered: bool = True
    #: §249.104(d)(1) / §249.106(a)(3)(ii) instead of App VIII T43 0% / T71 50% for interest payable / receivable (D-64).
    interest_follows_rule_text: bool = True
    #: §249.106(a)(1)(v): a trade date receivable gets 0% only if "not more than five business days past the
    #: scheduled settlement date". FR 2052a cannot show the age of a fail, so failed receivables (O.S.8,
    #: Forward Start Bucket = Open) are treated as aged fails at 15% (FSE) / 50% (other) (register Q-038, D-149).
    #: False keeps App VIII T53 at 0% and raises a warning.
    aged_fail_receivables: bool = True
    #: §249.104(e)(2) / (d)(7): App VIII T26 reads Maturity Bucket "Open" as "held in a transactional account" (50%).
    #: "Open" shows only that there is no contractual maturity, so without a transactional-account flag an Open
    #: non-reciprocal brokered retail deposit (O.D.8) is a day-1 (e)(2) item at 0% (register Q-039, D-150).
    #: False restores the App VIII proxy.
    open_brokered_retail_is_transactional: bool = False
    #: §249.101(c) / (d): non-HQLA ETFs, fund shares and other equity (E-5 to E-10) reported Open are read as
    #: perpetual (one year or more, §249.106(a)(6)(iv) 85%) rather than open maturity (App VIII T70, 50%).
    #: A recommended conservative reading, not settled law (register Q-047 (ii), D-151). False keeps T70.
    open_fund_equity_is_perpetual: bool = True
    #: §249.104(c)(1) / (d)(1): a retail O.D.15 balance is a retail deposit (90%) only where the payee or
    #: purchaser is an identified retail customer; otherwise it is treated as wholesale at 50% (register
    #: Q-039 (i), owner decision 4a of 2026-12-16, D-171). The identification is the front-office flag
    #: ``identified_retail_payee``. False restores 90% for every retail O.D.15 balance.
    od15_unidentified_payee_is_wholesale: bool = True


@dataclass
class NsfrResult:
    """Everything one NSFR calculation produced, for one firm and one as-of date (amounts USD millions).

    Key fields:
        regulatory: False when the firm is not subject and the ratio is an
            internal NSFR-equivalent at 100% RSF adjustment.
        rsf_adjustment: the RSF adjustment percentage (§249.105(b)), derived
            in config.py from ``config/firm.yaml``.
        asf: total ASF. rsf_lines_total: RSF of the ordinary lines.
        derivatives: every §249.107 term (see ``derivatives_table``).
        rsf_before_adjustment, rsf: RSF before and after the adjustment percentage.
        ratio: ASF / RSF, or None when RSF is not positive.
        lines, records, findings, coverage: as in the LCR result.
        options: the switches used, so the output says how it was produced.
        rsf_adjustment_fully_phased / ratio_fully_phased: the Table 1
            percentage and the NSFR it gives, beside the applied ones while a
            §249.105(c) transition runs (Decision D-147).

    Reading tip: ``pd.DataFrame | None`` is a type union: a table, or None.
    """

    as_of: str
    firm: str
    regulatory: bool
    rsf_adjustment: float
    asf: float
    rsf_lines_total: float
    derivatives: dict[str, float]
    rsf_before_adjustment: float
    rsf: float
    ratio: float | None
    lines: pd.DataFrame
    records: pd.DataFrame
    findings: list[Finding]
    coverage: pd.DataFrame
    options: NsfrOptions
    #: S.DC (and other) match rows feeding the §249.107 derivatives formula (rule id, record, amount) - for reconciliation / lineage.
    derivative_records: pd.DataFrame | None = None
    rsf_adjustment_fully_phased: float | None = None
    ratio_fully_phased: float | None = None

    def by_factor(self) -> pd.DataFrame:
        """ASF and RSF grouped by factor (0%, 5%, 50%, 85%, ...), the shape of the FR 2052a NSFR summary.

        Reading tip: ``df.groupby([...]).agg(new=("col", "sum"))`` works like a
        pivot table: group rows with the same values, then sum within each group.
        """
        ln = self.lines[self.lines["component"].isin(["ASF", "RSF"])]
        return ln.groupby(["component", "factor"], as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("n_records", "sum")).sort_values(["component", "factor"]).reset_index(drop=True)

    def rsf_by_encumbrance(self) -> pd.DataFrame:
        """RSF split by encumbrance class (§249.106(c): unencumbered, < 6 months, 6-12 months, >= 1 year, ...)."""
        r = self.records[self.records["component"] == "RSF"]
        return r.groupby("encumbrance_class", as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("record_id", "size"))

    def derivatives_table(self) -> pd.DataFrame:
        """The §249.107 derivatives build-up as a table: one row per term with its cite."""
        cites = {
            "T110_gross_asset": "§249.107(f)(1)", "T111_vm_received_eligible": "§249.107(f)(1)(i)-(ii)", "T112_gross_liability": "§249.107(f)(2)",
            "T113_vm_provided": "§249.107(f)(2)", "total_derivative_asset": "§249.107(e)(1)", "total_derivative_liability": "§249.107(e)(2)",
            "nsfr_derivatives_asset_amount": "§249.107(d)(1)", "nsfr_derivatives_liability_amount": "§249.107(d)(2) (ASF 0%, §249.107(c))",
            "current_rsf": "§249.107(b)(1)", "T102_T103_gross_liability_plus_settlements": "§249.107(b)(5)", "potential_valuation_rsf": "§249.107(b)(5) x 5%",
            "T104_dfc": "§249.107(b)(6)", "T105_im_provided": "§249.107(b)(7)", "dfc_im_rsf": "§249.107(b)(6)-(7) x 85%",
            "T106_T109_100pct_assets_pledged": "§249.107(b)(7)", "topup_share": "D-60", "topup_rsf": "§249.107(b)(7) x 15%",
            "excess_vm_provided": "§249.107(b)(3)", "excess_vm_rsf": "§249.107(b)(3)", "agent_im_rsf": "§249.107(b)(7) last sentence",
            "derivatives_rsf": "§249.107(b)",
        }
        return pd.DataFrame([{"item": k, "cite": cites.get(k, ""), "value_usd": v} for k, v in self.derivatives.items()])

    def summary(self) -> dict[str, object]:
        """One flat dictionary of headline numbers, plus one entry per factor (e.g. ``rsf_0.85``)."""
        bf = self.by_factor()
        out: dict[str, object] = {"as_of": self.as_of, "regulatory": self.regulatory, "rsf_adjustment": self.rsf_adjustment, "asf": self.asf,
                                  "rsf_lines": self.rsf_lines_total, "derivatives_rsf": self.derivatives["derivatives_rsf"],
                                  "rsf_before_adjustment": self.rsf_before_adjustment, "rsf": self.rsf, "nsfr": self.ratio,
                                  "rsf_adjustment_fully_phased": self.rsf_adjustment_fully_phased, "nsfr_fully_phased": self.ratio_fully_phased}
        # Reading tip: f"..." is an f-string (text with values inserted in {braces});
        # ``:g`` prints 0.85 as "0.85" and 1.0 as "1".
        for _, r in bf.iterrows():
            out[f"{r['component'].lower()}_{r['factor']:g}"] = r["weighted_usd"]
        out["unexplained_records"] = int(self.coverage.loc[self.coverage["reason"].isin(rules.UNEXPLAINED_REASONS), "n_records"].sum()) if not self.coverage.empty else 0
        return out

    def frames(self) -> dict[str, pd.DataFrame]:
        """Intermediate tables for files and the workbook, keyed by name (``nsfr_lines``, ``nsfr_derivatives``, ...)."""
        return {
            "nsfr_summary": pd.DataFrame([{"item": k, "value": v} for k, v in self.summary().items()]),
            "nsfr_lines": self.lines, "nsfr_by_factor": self.by_factor(), "nsfr_rsf_encumbrance": self.rsf_by_encumbrance(),
            "nsfr_derivatives": self.derivatives_table(), "nsfr_records": self.records, "nsfr_findings": findings_frame(self.findings),
            "nsfr_coverage": self.coverage,
            "nsfr_options": pd.DataFrame([{"switch": k, "value": v} for k, v in dataclasses.asdict(self.options).items()]),
        }


# ===================================================================== helpers
def asset_rsf_factor(collateral_class: object) -> float:
    """§249.106 factor of an asset posted as margin, from its collateral class (D-61 approximation).

    Cash and level 1: 0%; level 2A: 15%; level 2B: 50% (§249.106(a)(1),(3),(4));
    other equities and securities: 85% (§249.106(a)(6)(iii)-(iv), maturity of
    posted securities not reported in S.DC, >= 1 year assumed); loans and other
    assets: 100% (§249.106(a)(7)).

    Why: excess variation margin posted (§249.107(b)(3), Decision D-61) and
    agent-cleared initial margin (§249.107(b)(7), Decision D-62) keep the RSF
    factor of the asset posted, and S.DC only tells us its collateral class.
    Counsel confirms the approach and the 85% default for non-HQLA securities of
    unknown maturity (register Q-052 refinement (1), Decision D-152); excess
    cash VM stays at the level 1 factor until the Controller confirms how it is
    carried (refinement (2), deferred).
    Example (RSF factor lookup): collateral class "A-1-Q" (a Level 1 sovereign)
    gives 0%; a class starting "E-" (equities) gives 85%; an unknown class
    gives 100%.

    The factors are read from ``reference/regulatory_parameters.csv``
    (``nsfr_margin_asset_rsf_*``), because App VIII has no row for these terms.
    """
    p = reference_data.parameter
    # ``isinstance(x, str)`` checks "is x text?"; a missing class (None / NaN) becomes "".
    cc = collateral_class if isinstance(collateral_class, str) else ""
    # Step 1: HQLA levels, using the collateral sets defined for the rules (Appendix III codes).
    if cc in rules.COLLATERAL_SETS["L1"]:
        return p("nsfr_margin_asset_rsf_level1")
    if cc in rules.COLLATERAL_SETS["L2A"]:
        return p("nsfr_margin_asset_rsf_level2a")
    if cc in rules.COLLATERAL_SETS["L2B"]:
        return p("nsfr_margin_asset_rsf_level2b")
    # Step 2: other securities and equities by the first two characters of the
    # class code (``cc[:2]`` = first two characters): 85%.
    if cc[:2] in ("E-", "IG", "N-", "S-", "G-", "A-", "CB") or cc[:2] == "Y-":
        return p("nsfr_margin_asset_rsf_non_hqla_security")
    # Step 3: everything else (loans, other assets): 100%.
    return p("nsfr_margin_asset_rsf_other")


def prepare_snapshot(snapshot: Mapping[str, pd.DataFrame], options: NsfrOptions) -> tuple[dict[str, pd.DataFrame], int]:
    """§249.106(c)(3): with the switch on, segregation-only encumbrance is removed before evaluation.

    Why: segregation for customer protection alone does not make an asset
    encumbered under the rule text, but App VIII does not exclude it (Decision D-63).
    Inputs: the snapshot and the options. Output: (adjusted snapshot, number of
    records changed). The input tables are copied, never modified in place.
    """
    # ``dict(snapshot)`` makes a shallow copy: a new dictionary pointing at the same tables.
    out = dict(snapshot)
    n = 0
    if options.segregated_is_unencumbered:
        for t in ("I.A", "I.U", "I.S", "S.B"):
            df = snapshot.get(t)
            if df is None or "encumbrance_type" not in df.columns:
                continue
            sel = df["encumbrance_type"] == "Segregated for Customer Protection"
            if sel.any():
                d = df.copy()
                d.loc[sel, "encumbrance_type"] = None
                if "effective_maturity_bucket" in d.columns:
                    d.loc[sel, "effective_maturity_bucket"] = None
                out[t] = d
                n += int(sel.sum())
    return out, n


def _adjustment_side(ref: object, table: object) -> str:
    """Balance-sheet side of the product an adjustment refers to: "asset" (I.*), "liability" (O.*) or "unknown"."""
    for v in (ref, table):
        if isinstance(v, str) and v[:2] in ("I.", "O."):
            return "asset" if v.startswith("I.") else "liability"
    return "unknown"


def _fallback_amount(r: pd.Series) -> float | None:
    """Amount of an unroutable adjustment: the one amount field reported, or the larger in size if both are.

    Why: an unroutable S.B.6 has no referenced line to say which field it
    corrects (register Q-007). Taking the larger in absolute size is the
    conservative choice for both a 100% RSF increase and a 100% ASF
    deduction (Decision D-148). S.B.5 is always Maturity Amount.
    Example: Market Value blank, Maturity Amount -40 -> -40; both 30 and -50 -> -50.
    """
    if r["product"] == "S.B.5":
        return None if pd.isna(r.get("maturity_amount")) else float(r["maturity_amount"])
    vals = [float(v) for v in (r.get("maturity_amount"), r.get("market_value")) if not pd.isna(v)]
    return max(vals, key=abs) if vals else None


def _adjustment_fallback(r: pd.Series, side: str, findings: list[Finding]) -> dict | None:
    """Conservative weighting of an S.B.5/S.B.6 adjustment that reaches no ASF/RSF line.

    Why: §249.102(a) gives every on-balance-sheet asset an RSF factor and the
    residual factor is 100% (§249.106(a)(7)), so dropping an unroutable asset
    increase understates RSF. Counsel's recommended fallback (register Q-007,
    a recommendation: the rule does not address unroutable data; Decision
    D-148): asset increase 100% RSF; liability increase 0% ASF; asset
    decrease excluded (RSF stays at the gross, higher amount); liability
    decrease deducted from ASF at 100%. An unknown side takes the more
    conservative of the two for its sign: increase as an asset, decrease as a
    liability. The factors are in ``reference/regulatory_parameters.csv``.
    Output: one match-like row, or None when the adjustment is excluded.
    Example: S.B.6 of +40 on an unknown product -> RSF 40 x 100% = 40;
    S.B.6 of -25 on an O.D product -> ASF -25 x 100% = -25.
    """
    amt = _fallback_amount(r)
    if amt is None or amt == 0:
        return None
    increase = amt > 0
    if side == "unknown":
        side = "asset" if increase else "liability"
    if side == "asset" and not increase:
        findings.append(Finding("info", "ADJUSTMENT_FALLBACK_EXCLUDED", f"{r['record_id']} ({r['product']}): unroutable asset decrease {amt:,.2f} excluded; "
                                "RSF stays at the gross amount (D-148)", amt, "§249.102"))
        return None
    case, comp, cite = {("asset", True): ("ASSET-INCREASE", "RSF", "§249.106(a)(7)"),
                        ("liability", True): ("LIABILITY-INCREASE", "ASF", "§249.102(a); §249.103"),
                        ("liability", False): ("LIABILITY-DECREASE", "ASF", "§249.102(a); §249.103")}[(side, increase)]
    factor = reference_data.parameter(f"nsfr_adjustment_fallback_{case.lower().replace('-', '_')}_{comp.lower()}")
    findings.append(Finding("warning", "ADJUSTMENT_FALLBACK", f"{r['record_id']} ({r['product']}): unroutable {case.lower().replace('-', ' ')} {amt:,.2f} "
                            f"weighted at {factor:.0%} {comp} (D-148)", amt, cite))
    field = "Maturity Amount" if (r["product"] == "S.B.5" or (not pd.isna(r.get("maturity_amount")) and float(r["maturity_amount"]) == amt)) else "Market Value"
    return {"framework": "NSFR", "rule_id": f"ADJ-FB-{case}+{r['product']}", "component": comp, "table": "S.B", "record_id": r["record_id"],
            "product": r["product"], "sub_product": r.get("sub_product"), "counterparty": r.get("counterparty"), "collateral_class": r.get("collateral_class"),
            "maturity_bucket": r.get("maturity_bucket"), "effective_maturity_bucket": r.get("effective_maturity_bucket"), "currency": r.get("currency"),
            "reporting_entity": r.get("reporting_entity"), "internal": r.get("internal"), "internal_counterparty": r.get("internal_counterparty"),
            "forward_start_bucket": None, "amount_field": field, "amount": amt, "factor": factor, "weighted_amount": factor * amt,
            "amount_missing": False, "active": True, "source": "ADJUSTMENT", "cfr_cite": f"{cite} [unroutable adjustment fallback, D-148]",
            "description": f"Unroutable {r['product']} adjustment: {case.lower().replace('-', ' ')} (fallback, D-148)"}


def _route_adjustments(snapshot: Mapping[str, pd.DataFrame], ctx: rules.RuleContext, findings: list[Finding]) -> pd.DataFrame:
    """§249.102 rules of construction: route S.B.5/S.B.6 records via their reference fields (spec 03 §4).

    Why: S.B.5 / S.B.6 are balance-sheet adjustments that say "this amount
    belongs to product X". §249.102 wants them weighted like product X, so
    each one is turned into a pseudo-record (a stand-in record) of product X,
    run through the NSFR rules, and given that rule's factor (Decision D-67).
    The amount is S.B.5 Maturity Amount, and for S.B.6 the amount field the
    referenced line aggregates (Market Value for securities, Maturity Amount
    for loans and interest), per the App VIII rules of construction as read
    in register Q-007 (Decision D-148); Market Value is no longer a general
    default. An adjustment that cannot be routed or matched keeps its error /
    warning finding and takes the conservative fallback of
    :func:`_adjustment_fallback`.
    Output: match rows tagged ``source = "ADJUSTMENT"``.
    Example: an S.B.5 of 10 that references I.U.1 (a loan) to a non-financial
    corporate maturing beyond one year takes that loan line's RSF factor.
    """
    sb = snapshot.get("S.B")
    if sb is None or sb.empty:
        return pd.DataFrame()
    adj = sb[sb["product"].isin(["S.B.5", "S.B.6"])]
    if adj.empty:
        return pd.DataFrame()
    # Step 1: build a pseudo-record for each adjustment, in the table of the
    # referenced product (PID = product identifier such as "I.U.1").
    t_of = vocab.table_of_pid()
    frames: dict[str, list[dict]] = {}
    fallback: list[dict] = []
    raw_of: dict[str, pd.Series] = {}
    for _, r in adj.iterrows():
        ref = r.get("product_reference")
        table = r.get("collection_reference") if isinstance(r.get("collection_reference"), str) else t_of.get(ref)
        if not isinstance(ref, str) or ref not in t_of or t_of[ref] != table:
            findings.append(Finding("error", "ADJUSTMENT_UNROUTABLE", f"{r['record_id']} ({r['product']}): product reference {ref!r} / collection {table!r} cannot be routed; "
                                    "conservative fallback applied (D-148)", None, "§249.102"))
            fb = _adjustment_fallback(r, _adjustment_side(ref, table), findings)
            if fb is not None:
                fallback.append(fb)
            continue
        raw_of[r["record_id"]] = r
        # S.B.5: Maturity Amount in both fields (App VIII: "negative [Maturity Amount]").
        # S.B.6: each field as reported, so the referenced rule's own amount field picks it.
        mat = r["maturity_amount"]
        mv = r["maturity_amount"] if r["product"] == "S.B.5" else r.get("market_value")
        rec = {"record_id": f"{r['record_id']}#ADJ", "reporting_entity": r["reporting_entity"], "product": ref, "sub_product": r.get("sub_product_reference"),
               "counterparty": r.get("counterparty"), "gsib": r.get("gsib"), "maturity_bucket": r.get("maturity_bucket"),
               "effective_maturity_bucket": r.get("effective_maturity_bucket"), "encumbrance_type": r.get("encumbrance_type"),
               "collateral_class": r.get("collateral_class"), "risk_weight": r.get("risk_weight"), "internal": r.get("internal"),
               "internal_counterparty": r.get("internal_counterparty"), "currency": r.get("currency"), "converted": r.get("converted"),
               "maturity_amount": mat, "market_value": mv, "counterparty_id": r.get("counterparty_id"), "_adj_of": r["record_id"], "_adj_product": r["product"]}
        # ``setdefault`` starts an empty list for a new table, then the record is appended to it.
        frames.setdefault(table, []).append(rec)
    out = list(fallback)
    if frames:
        # Step 2: evaluate the pseudo-records against the ASF / RSF rules only.
        pseudo = {t: pd.DataFrame(rows) for t, rows in frames.items()}
        rs = tuple(r for r in rules.load_rules("NSFR") + rules.load_supplementary_rules("NSFR") if r.component in ("ASF", "RSF", "INFO"))
        ev = rules.evaluate_rules(pseudo, ctx, {"NSFR": rs})
        m = ev.matches[ev.matches["active"]]
        # Step 3: give each hit back the S.B record id and product, so the line
        # reads "<rule>+S.B.5" and traces to the original adjustment record. A hit
        # whose amount field is blank on the S.B.6 cannot be applied: fallback.
        for t, df in pseudo.items():
            for _, rec in df.iterrows():
                hits = m[(m["table"] == t) & (m["record_id"] == rec["record_id"]) & m["component"].isin(["ASF", "RSF"])]
                if not hits.empty and hits["amount_missing"].astype(bool).any():
                    findings.append(Finding("warning", "ADJUSTMENT_FIELD_MISSING", f"{rec['_adj_of']} ({rec['_adj_product']} -> {rec['product']}): the line's amount field "
                                            f"({', '.join(sorted(set(hits['amount_field'])))}) is blank on the adjustment; conservative fallback applied (D-148)", None, "§249.102"))
                    hits = hits.iloc[0:0]
                elif hits.empty:
                    findings.append(Finding("warning", "ADJUSTMENT_UNMATCHED", f"{rec['_adj_of']} ({rec['_adj_product']} -> {rec['product']}, {rec['counterparty']}, {rec['maturity_bucket']}, RW {rec['risk_weight']}): "
                                            "the referenced record matches no ASF/RSF line; conservative fallback applied (D-148)", float(rec["maturity_amount"]) if not pd.isna(rec["maturity_amount"]) else None, "§249.102"))
                if hits.empty:
                    fb = _adjustment_fallback(raw_of[rec["_adj_of"]], _adjustment_side(rec["product"], t), findings)
                    if fb is not None:
                        out.append(fb)
                    continue
                for _, h in hits.iterrows():
                    d = h.to_dict()
                    d.update(record_id=rec["_adj_of"], table="S.B", rule_id=f"{h['rule_id']}+{rec['_adj_product']}", product=rec["_adj_product"], source="ADJUSTMENT")
                    out.append(d)
    return pd.DataFrame(out)


def _encumbrance_class(rec: pd.DataFrame) -> np.ndarray:
    """Label each RSF record with its §249.106(c)/(d)/(a)(2) encumbrance class, read from its rule's cite.

    ``np.select([cond1, cond2, ...], [label1, label2, ...], default=...)``
    gives each row the label of the first condition that is True: a vectorized
    (whole column at once) if / elif / else.
    """
    cite = rec["cfr_cite"].astype(str)
    emb = rec["effective_maturity_bucket"]
    return np.select(
        [cite.str.contains(r"106\(c\)\(1\)\(ii\)", regex=True), cite.str.contains(r"106\(c\)\(1\)\(iii\)", regex=True), cite.str.contains(r"106\(d\)", regex=True),
         cite.str.contains(r"106\(a\)\(2\)", regex=True), emb.notna() & (emb.astype(str) != "")],
        ["encumbered >= 6m < 1y (§249.106(c)(1)(ii))", "encumbered >= 1y (§249.106(c)(1)(iii))", "off-balance-sheet rehypothecated (§249.106(d))",
         "undrawn commitments (§249.106(a)(2))", "encumbered < 6m: unencumbered factor (§249.106(c)(1)(i))"],
        default="unencumbered",
    )


def _split_by_flag(m: pd.DataFrame, sel: pd.Series, sh: pd.DataFrame, treat) -> pd.DataFrame:
    """Split the selected match rows by the flag shares of their records and give each part its treatment.

    Why: a record adds up several source rows, and a front-office flag belongs
    to the row; when the rows disagree, the record's amount is split by the
    rows' amounts (Decisions D-171, D-172). Each part keeps the record id and
    carries ``split_share`` (its share of the record), so the reconciliation
    and the lineage still find the record.
    Inputs: the match rows, the selection, the shares of
    :func:`liquidity_ews.nsfr_flags.shares` and ``treat(flag, row)``, which
    returns None (keep the line) or (rule id suffix, factor, cite).
    Output: the match rows with the selected ones replaced by their parts, in
    the original order.
    Worked example: an O.D.15 record of 400 split Y 0.75 / UNKNOWN 0.25 gives
    300 at 90% and 100 at 50%: weighted 270 + 50 = 320 instead of 360.
    """
    if not sel.any():
        return m
    by_rec = {rid: g for rid, g in sh.groupby("record_id")}
    parts = []
    for idx, r in m[sel].iterrows():
        for s in by_rec[str(r["record_id"])].itertuples(index=False):
            d = r.copy()
            d["amount"] = float(r["amount"]) * float(s.share)
            d["split_share"] = float(s.share)
            t = treat(s.flag, r)
            if t is not None:
                sfx, f, cite = t
                d["rule_id"] = str(r["rule_id"]) + sfx
                d["factor"] = f
                d["cfr_cite"] = cite
            d["weighted_amount"] = float(d["factor"]) * d["amount"]
            parts.append((idx, d))
    new = pd.DataFrame([d for _, d in parts], index=[i for i, _ in parts])
    # Reading tip: ``sort_index(kind="stable")`` puts rows back in their original order and keeps the
    # parts of one record together, in the order they were made.
    return pd.concat([m[~sel], new]).sort_index(kind="stable").reset_index(drop=True)


def _derivatives(m: pd.DataFrame, snapshot: Mapping[str, pd.DataFrame], ctx: rules.RuleContext, options: NsfrOptions, findings: list[Finding]) -> dict[str, float]:
    """Compute the derivatives RSF of §249.107 from the App VIII derivative lines (T102..T113).

    Why: derivatives are not weighted record by record; §249.107 nets
    derivative assets against liabilities and adds margin-based terms.
    Output: a dictionary of every term (inputs, intermediate amounts, total
    ``derivatives_rsf``), shown line by line in the workbook.
    Worked example (USD mn): gross derivative asset T110 = 100, eligible VM
    received T111 = 30, gross liability T112 = 80, VM provided T113 = 20.
    Total derivative asset = 70, liability = 60, current RSF = max(0, 70 - 60)
    = 10. With T102 + T103 = 80, potential valuation RSF = 5% x 80 = 4. With
    DFC 2 and IM 8, 85% x 10 = 8.5. Derivatives RSF = 10 + 4 + 8.5 (+ top-up) = 22.5.

    Note: the multipliers 5%, 85% and 15% are written in this function, from
    §249.107(b)(5)-(7) (verified against App VIII in spec 03 §7); they are
    not read from a reference file.
    """
    d = m[m["component"] == "DERIVATIVES"]

    def s(rule_ids: tuple[str, ...]) -> float:
        """Sum of the USD amounts matched by the given App VIII derivative rule ids."""
        return float(d.loc[d["rule_id"].isin(rule_ids), "amount_usd"].sum())

    # Step 1: the App VIII inputs. T110 gross derivative asset, T111 eligible VM
    # received, T112 gross liability, T113 VM provided, T102+T103 gross
    # liabilities for potential valuation changes, T104 DFC, T105 IM provided,
    # T106-T109 100%-RSF assets pledged as IM.
    t110, t111, t112, t113 = s(("NSFR-110",)), s(("NSFR-111",)), s(("NSFR-112",)), s(("NSFR-113",))
    t102_103 = s(("NSFR-102", "NSFR-103"))
    t104, t105 = s(("NSFR-104",)), s(("NSFR-105",))
    t106_109 = s(("NSFR-106", "NSFR-107", "NSFR-108", "NSFR-109"))
    agent_im_rsf = 0.0
    # Step 2 (optional, Decision D-62): agent-cleared customer trades counted as on balance sheet.
    # The App VIII S.DC rules exclude agent-cleared records by Sub-Product 2, so
    # copies of those rules without that condition are evaluated on the agent records.
    if options.agent_cleared_on_balance_sheet:
        sdc = snapshot.get("S.DC")
        if sdc is not None and not sdc.empty:
            ag = sdc[sdc["sub_product2"].isin(AGENT_SP2)]
            if not ag.empty:
                base = [r for r in rules.load_rules("NSFR") if r.component == "DERIVATIVES" and r.table == "S.DC"]
                derived = tuple(dataclasses.replace(r, conditions=tuple(c for c in r.conditions if c.column != "sub_product2")) for r in base)
                ev = rules.evaluate_rules({"S.DC": ag}, ctx, {"NSFR": derived})
                am = add_usd(ev.matches[ev.matches["active"]], ("amount",)) if not ev.matches.empty else pd.DataFrame(columns=["rule_id", "amount_usd"])
                # Reading tip: ``lambda ids: ...`` is a small unnamed function. "# noqa: E731"
                # tells the style checker (linter) that this use is intentional.
                g = lambda ids: float(am.loc[am["rule_id"].isin(ids), "amount_usd"].sum())  # noqa: E731
                t110 += g(("NSFR-110",)); t111 += g(("NSFR-111",)); t112 += g(("NSFR-112",)); t113 += g(("NSFR-113",))  # noqa: E702
                t102_103 += g(("NSFR-102", "NSFR-103"))
                im = am[am["rule_id"] == "NSFR-105"]
                if not im.empty:  # §249.107(b)(7): agent IM without guarantee gets its §249.106 factor (on balance sheet)
                    agent_im_rsf = float(sum(asset_rsf_factor(c) * a for c, a in zip(im["collateral_class"], im["amount_usd"])))
                findings.append(Finding("assumption", "AGENT_CLEARED_INCLUDED", f"{len(ag)} agent-cleared S.DC records included as on-balance-sheet (switch agent_cleared_on_balance_sheet)", float(ag["market_value"].sum()), "§249.107(a), (b)(7)"))
    # Step 3: total derivative asset and liability amounts net of eligible VM
    # (§249.107(e)(1)-(2)), and the current RSF on the net asset (§249.107(b)(1)).
    tda, tdl = t110 - t111, t112 - t113
    current = max(0.0, tda - tdl)
    # Step 4: 5% of gross derivative liabilities for potential valuation changes (§249.107(b)(5)).
    # The 5%, 85% and 15% rates are read from ``reference/regulatory_parameters.csv``.
    pvc = _DERIV_PVC * t102_103
    # Step 5: 85% of default fund contributions and initial margin provided (§249.107(b)(6)-(7)).
    dfc_im = _DERIV_DFC_IM * (t104 + t105)
    # Step 6: the 15% top-up for 100%-RSF assets pledged as IM (§249.107(b)(7)).
    # Rule text applies it to IM only; FR 2052a does not split IM from DFC, so
    # the default uses the IM share of T104 + T105 (Decision D-60).
    if options.dfc_topup == "appendix":
        share = 1.0
    elif options.dfc_topup == "rule":
        share = t105 / (t104 + t105) if (t104 + t105) > 0 else 1.0
        if t106_109 > 0:
            findings.append(Finding("assumption", "DFC_TOPUP_IM_SHARE", f"Encumbrance Type 'Derivative IM and DFC' does not separate IM from DFC; the 15% top-up is applied to the IM share {share:.1%} of T104+T105", t106_109, "§249.107(b)(6)-(7); D-60"))
    else:
        raise ValueError(f"dfc_topup must be 'rule' or 'appendix', got {options.dfc_topup!r}")
    topup = _DERIV_TOPUP * t106_109 * share
    # Step 7: VM provided beyond the derivative liability keeps the RSF factor of
    # the asset posted (§249.107(b)(3), Decision D-61); S.DC.8 / S.DC.9 records
    # with Collateral Level "Overcollateralized".
    excess_vm = excess_vm_rsf = 0.0
    if options.excess_vm_provided:
        sdc = snapshot.get("S.DC")
        if sdc is not None and not sdc.empty:
            ov = sdc[sdc["product"].isin(["S.DC.8", "S.DC.9"]) & (sdc["collateral_level"] == "Overcollateralized")]
            if not options.agent_cleared_on_balance_sheet:
                ov = ov[~ov["sub_product2"].isin(AGENT_SP2)]
            if not ov.empty:
                ov = add_usd(ov.assign(amount=ov["market_value"]), ("amount",))
                excess_vm = float(ov["amount_usd"].sum())
                excess_vm_rsf = float(sum(asset_rsf_factor(c) * a for c, a in zip(ov["collateral_class"], ov["amount_usd"])))
                findings.append(Finding("assumption", "EXCESS_VM_RSF", f"VM provided in excess of the liability ({len(ov)} records) assigned the §249.106 factor of the asset provided (collateral-class approximation)", excess_vm, "§249.107(b)(3); D-61"))
    # Step 8: derivatives RSF = sum of all terms (§249.107(b)).
    total = current + pvc + dfc_im + topup + excess_vm_rsf + agent_im_rsf
    return {
        "T110_gross_asset": t110, "T111_vm_received_eligible": t111, "T112_gross_liability": t112, "T113_vm_provided": t113,
        "total_derivative_asset": tda, "total_derivative_liability": tdl, "nsfr_derivatives_asset_amount": current,
        "nsfr_derivatives_liability_amount": max(0.0, tdl - tda), "current_rsf": current,
        "T102_T103_gross_liability_plus_settlements": t102_103, "potential_valuation_rsf": pvc, "T104_dfc": t104, "T105_im_provided": t105,
        "dfc_im_rsf": dfc_im, "T106_T109_100pct_assets_pledged": t106_109, "topup_share": share, "topup_rsf": topup,
        "excess_vm_provided": excess_vm, "excess_vm_rsf": excess_vm_rsf, "agent_im_rsf": agent_im_rsf, "derivatives_rsf": total,
    }


# Interest payable / receivable re-weighted to the rule text instead of App VIII
# (Decision D-64, switch ``interest_follows_rule_text``). The factors 50% and 15%
# are written here, with their cite, because no reference row carries them.
#: §249.107(b)(5)-(7) derivatives rates: 5% of gross derivative liabilities, 85% of
#: default fund contributions and initial margin, 15% top-up (spec 03 §7).
_DERIV_PVC = reference_data.parameter("nsfr_derivatives_potential_valuation_rate")
_DERIV_DFC_IM = reference_data.parameter("nsfr_derivatives_dfc_im_rate")
_DERIV_TOPUP = reference_data.parameter("nsfr_derivatives_im_topup_rate")

#: FR 2052a Appendix III collateral classes for ETFs, mutual fund shares and other equity investments
#: (preferred shares, warrants, options): the classes register Q-047 (ii) names (Decision D-151).
_FUND_EQUITY_CLASSES = frozenset({"E-5", "E-6", "E-7", "E-8", "E-9", "E-10"})

_INTEREST_OVERRIDES = {
    # rule_id: (counterparty set or None = all matched, maturity token set or None, factor, cite)
    "NSFR-043": (None, None, reference_data.parameter("nsfr_interest_payable_rule_text_asf"), "12 CFR 249.104(d)(1) (rule text; App VIII T43 gives 0%)"),
    "NSFR-071": (FSE, frozenset(buckets.NSFR_TOKENS["LT_6M"]), reference_data.parameter("nsfr_interest_receivable_fse_lt6m_rule_text_rsf"),
                 "12 CFR 249.106(a)(3)(ii) (rule text; App VIII T71 gives 50%)"),
}


# ===================================================================== engine
def compute_nsfr(
    snapshot: Mapping[str, pd.DataFrame],
    firm: FirmConfig,
    evaluation: rules.EvaluationResult | None = None,
    options: NsfrOptions = NsfrOptions(),
    as_of: str | dt.date | None = None,
    front_office: nsfr_flags.FrontOfficeInput | None = None,
) -> NsfrResult:
    """Compute the NSFR of one snapshot (``evaluation`` may be shared with the LCR if it used supplementary rules).

    Inputs: the snapshot (table name -> DataFrame), the firm configuration,
    an optional existing rule evaluation, the switches, the as-of date and
    the front office the two bank-internal flags come from
    (:func:`liquidity_ews.nsfr_flags.load`; None = not available, so the
    conservative fallbacks of Decisions D-171 and D-172 apply with a finding).
    Output: an ``NsfrResult``.
    Worked example (USD mn): ASF 1,000; RSF lines 1,050; derivatives RSF 20;
    RSF adjustment 85% (Category III below $75bn wSTWF). RSF = 0.85 x 1,070 =
    909.5, NSFR = 1,000 / 909.5 = 110.0%.
    """
    findings: list[Finding] = []
    ctx = rules.RuleContext.from_config(firm)
    # Step 1: segregation-only encumbrance treated as unencumbered (§249.106(c)(3), Decision D-63).
    prepared, n_seg = prepare_snapshot(snapshot, options)
    if n_seg:
        findings.append(Finding("assumption", "SEGREGATION_NOT_ENCUMBRANCE", f"{n_seg} records encumbered only by segregation treated as unencumbered", None, "§249.106(c)(3); D-63"))
    # Step 2: match records to App VIII rules. A shared evaluation is re-done if
    # step 1 changed any record, because the match could differ.
    if evaluation is None or n_seg:
        evaluation = rules.evaluate(prepared, ctx, ["NSFR"], supplementary=True)
    if not any(r.source == "SUPPLEMENTARY" for r in evaluation.rules.get("NSFR", ())):
        raise ValueError("compute_nsfr needs an evaluation with supplementary=True (supplementary_rules.csv)")
    as_of_s = str(as_of) if as_of is not None else str(firm.as_of_date)
    all_m = evaluation.matches
    m = all_m[(all_m["framework"] == "NSFR") & all_m["active"]].copy()
    # Step 3: exclude intragroup transactions between consolidated entities
    # (§249.109; Decision D-42) and records with no amount.
    ig = intragroup_mask(m, firm)
    if ig.any():
        findings.append(Finding("info", "INTRAGROUP_EXCLUDED", f"{int(ig.sum())} match rows between consolidated entities excluded", float(m.loc[ig, "amount"].sum()), "§249.109; spec 03 §12.3 step 1"))
        m = m[~ig]
    miss = m["amount_missing"].astype(bool)
    if miss.any():
        findings.append(Finding("error", "AMOUNT_MISSING", f"{int(miss.sum())} matched records lack the amount field; excluded", None, ""))
        m = m[~miss]
    # Step 4: S.B.5 / S.B.6 adjustments routed to the line of the product they
    # reference (§249.102, Decision D-67); the raw ADJUSTMENT matches are replaced.
    adj_rows = _route_adjustments(prepared, ctx, findings)
    m = m[m["component"] != "ADJUSTMENT"]
    if not adj_rows.empty:
        m = pd.concat([m, adj_rows], ignore_index=True)
    # Step 5: attach each rule's cite and description. ``base_id`` is the rule id
    # before any "+S.B.5" suffix added in step 4.
    rule_index = {r.rule_id: r for r in evaluation.rules["NSFR"]}
    base_id = m["rule_id"].str.split("+").str[0]
    # Fallback rows for unroutable adjustments ("ADJ-FB-...", Decision D-148) carry their own cite.
    known = base_id.isin(list(rule_index))
    if "cfr_cite" not in m.columns:
        m["cfr_cite"] = None
        m["description"] = None
    m.loc[known, "cfr_cite"] = base_id[known].map(lambda x: rule_index[x].cite)
    m.loc[known, "description"] = base_id[known].map(lambda x: rule_index[x].description)
    # Each row is a whole record (share 1) unless Step 6e or 6f splits it by a front-office flag.
    m["split_share"] = 1.0
    # Step 6: interest payable / receivable re-weighted to the rule text (Decision D-64).
    # Overridden lines get "*RT" (rule text) appended to their rule id so they stand out.
    # ``sel &= ...`` narrows the selection: keep rows that also meet the next condition.
    if options.interest_follows_rule_text:
        for rid, (cps, mats, f, cite) in _INTEREST_OVERRIDES.items():
            sel = (base_id == rid) & m["component"].isin(["ASF", "RSF"])
            if cps is not None:
                sel &= m["counterparty"].isin(list(cps))
            if mats is not None:
                sel &= m["maturity_bucket"].isin(list(mats))
            if sel.any():
                m.loc[sel, "factor"] = f
                m.loc[sel, "weighted_amount"] = f * m.loc[sel, "amount"]
                m.loc[sel, "cfr_cite"] = cite
                m.loc[sel, "rule_id"] = m.loc[sel, "rule_id"] + "*RT"
                findings.append(Finding("assumption", "INTEREST_RULE_TEXT", f"{rid}: {int(sel.sum())} records re-weighted at {f:.0%} per {cite}", float(m.loc[sel, "amount"].sum()), cite))
    # Step 6b: failed trade date receivables (register Q-038, Decision D-149).
    # §249.106(a)(1)(v) gives 0% only to a receivable "not more than five business
    # days past the scheduled settlement date"; FR 2052a reports any fail with
    # Forward Start Bucket "Open" and cannot show its age, so each Open receivable
    # is treated as an aged fail: a day-1 claim (§249.101(d)) at 15% for a financial
    # sector entity (§249.106(a)(3)(ii)) or 50% otherwise (§249.106(a)(4)(iv)).
    # Payables (T34, §249.104(e)(1)) test only the contractual settlement period,
    # so a failed purchase stays at 0%. Lines get "*AF-FSE" / "*AF" appended.
    fail = (base_id == "NSFR-053") & (m["forward_start_bucket"] == "Open") & (m["component"] == "RSF")
    if fail.any() and options.aged_fail_receivables:
        fse = m["counterparty"].isin(list(FSE))
        for sel, sfx, key, cite in ((fail & fse, "*AF-FSE", "nsfr_aged_fail_receivable_fse_rsf", "12 CFR 249.106(a)(3)(ii) (aged fail; D-149)"),
                                    (fail & ~fse, "*AF", "nsfr_aged_fail_receivable_other_rsf", "12 CFR 249.106(a)(4)(iv) (aged fail; D-149)")):
            if sel.any():
                f = reference_data.parameter(key)
                m.loc[sel, "factor"] = f
                m.loc[sel, "weighted_amount"] = f * m.loc[sel, "amount"]
                m.loc[sel, "cfr_cite"] = cite
                m.loc[sel, "rule_id"] = m.loc[sel, "rule_id"] + sfx
        findings.append(Finding("assumption", "AGED_FAIL_RECEIVABLES", f"{int(fail.sum())} failed trade date receivables (Forward Start Bucket = Open) treated as "
                                "more than five business days past settlement: 15% FSE / 50% other (D-149)", float(m.loc[fail, "amount"].sum()), "§249.106(a)(1)(v)"))
    # Step 6c: Open non-reciprocal brokered retail deposits (register Q-039 (iii),
    # Decision D-150). App VIII T26 (NSFR-026) treats Maturity Bucket "Open" as
    # "held in a transactional account" and gives 50% under §249.104(d)(7). FR 2052a
    # has no transactional-account flag, and an open deposit with no such evidence
    # matures on day 1 (§249.101(d)) and meets §249.104(e)(2): 0% ASF. The
    # >= 6 months to < 1 year part of T26 is unchanged. Lines get "*NTX" appended.
    otx = (base_id == "NSFR-026") & (m["maturity_bucket"] == "Open") & (m["component"] == "ASF")
    if otx.any() and not options.open_brokered_retail_is_transactional:
        f = reference_data.parameter("nsfr_open_brokered_retail_not_transactional_asf")
        m.loc[otx, "factor"] = f
        m.loc[otx, "weighted_amount"] = f * m.loc[otx, "amount"]
        m.loc[otx, "cfr_cite"] = "12 CFR 249.104(e)(2) (Open is not evidence of a transactional account; D-150)"
        m.loc[otx, "rule_id"] = m.loc[otx, "rule_id"] + "*NTX"
        findings.append(Finding("assumption", "OPEN_BROKERED_RETAIL_NOT_TRANSACTIONAL", f"{int(otx.sum())} Open non-reciprocal brokered retail deposits weighted at "
                                f"{f:.0%} (§249.104(e)(2)) instead of App VIII T26 50%: no transactional-account flag (D-150)", float(m.loc[otx, "amount"].sum()), "§249.104(e)(2)"))
    # Step 6d: non-HQLA fund shares, ETFs and other equity with no stated maturity
    # (register Q-047 (ii), Decision D-151). App VIII T70 (NSFR-070) gives the
    # Open bucket of E-5 to E-10 50% under §249.106(a)(4)(iv). Counsel's
    # recommended, conservative reading treats an instrument with no maturity date
    # as perpetual, which §249.101(c) treats as maturing in one year or more:
    # §249.106(a)(6)(iv) 85%. Instruments with a contractual maturity under one
    # year keep 50%. Lines get "*PERP" appended.
    perp = (base_id == "NSFR-070") & (m["maturity_bucket"] == "Open") & m["collateral_class"].isin(list(_FUND_EQUITY_CLASSES)) & (m["component"] == "RSF")
    if perp.any() and options.open_fund_equity_is_perpetual:
        f = reference_data.parameter("nsfr_open_fund_equity_perpetual_rsf")
        m.loc[perp, "factor"] = f
        m.loc[perp, "weighted_amount"] = f * m.loc[perp, "amount"]
        m.loc[perp, "cfr_cite"] = "12 CFR 249.106(a)(6)(iv); 249.101(c) (no stated maturity read as perpetual; D-151)"
        m.loc[perp, "rule_id"] = m.loc[perp, "rule_id"] + "*PERP"
        findings.append(Finding("assumption", "OPEN_FUND_EQUITY_PERPETUAL", f"{int(perp.sum())} Open E-5 to E-10 holdings weighted at {f:.0%} as perpetual "
                                "(recommended conservative reading; App VIII T70 gives 50%) (D-151)", float(m.loc[perp, "amount"].sum()), "§249.101(c); §249.106(a)(6)(iv)"))
    # Steps 6e and 6f read two bank-internal flags from the front office (Decisions D-171, D-172).
    fo = front_office if front_office is not None else nsfr_flags.unavailable("no front office passed to the NSFR engine")
    # Step 6e: retail O.D.15 "other accounts" (register Q-039 (i), Decision D-150, owner decision 4a, D-171).
    # §249.104(c)(1) gives 90% to a retail deposit, which needs an identified retail customer. A balance
    # whose payee or purchaser is not identified is treated as wholesale: 50% (counsel's example of
    # §249.104(d)(1)). Only source rows flagged identified_retail_payee = Y keep 90%; a missing column or
    # front office means "not identified". Lines get "*UNID" appended. Routed S.B adjustments keep their line.
    od15 = (base_id == "SUPP-NSFR-001") & (m["component"] == "ASF") & (m["source"] != "ADJUSTMENT")
    if od15.any() and options.od15_unidentified_payee_is_wholesale:
        f_unid = reference_data.parameter("nsfr_od15_unidentified_payee_asf")
        cite_unid = "12 CFR 249.104(d)(1) (O.D.15 with no identified retail payee treated as wholesale, register Q-039 (i); D-171)"
        sh = nsfr_flags.shares(fo, nsfr_flags.PAYEE_COLUMN, m.loc[od15, "record_id"].unique())
        amt = m.loc[od15].assign(record_id=m.loc[od15, "record_id"].astype(str)).merge(sh, on="record_id")
        not_id = float((amt["amount"] * amt["share"])[amt["flag"] != nsfr_flags.YES].sum())
        m = _split_by_flag(m, od15, sh, lambda flag, r: None if flag == nsfr_flags.YES else ("*UNID", f_unid, cite_unid))
        base_id = m["rule_id"].str.split("+").str[0]
        if not fo.has(nsfr_flags.PAYEE_COLUMN):
            why = f"no {nsfr_flags.PAYEE_COLUMN} column" if fo.available else fo.source
            findings.append(Finding("warning", "OD15_PAYEE_NOT_IDENTIFIED", f"retail O.D.15 balance {not_id:,.2f} weighted at {f_unid:.0%} ASF as wholesale "
                                    f"(§249.104(d)(1)) instead of 90% (§249.104(c)(1)): payee identification not available ({why}) (D-171)", not_id, "§249.104(c)(1), (d)(1)"))
        elif not_id > 0:
            findings.append(Finding("assumption", "OD15_PAYEE_SPLIT", f"retail O.D.15: {not_id:,.2f} without an identified retail payee weighted at {f_unid:.0%} "
                                    f"ASF as wholesale; identified part kept at 90% ({fo.source}) (D-171)", not_id, "§249.104(c)(1), (d)(1)"))
    elif od15.any():
        findings.append(Finding("assumption", "OD15_ALL_RETAIL", f"{int(od15.sum())} retail O.D.15 records kept at 90% ASF without payee identification "
                                "(switch od15_unidentified_payee_is_wholesale off) (D-171)", float(m.loc[od15, "amount"].sum()), "§249.104(c)(1)"))
    # Step 6f: retail loans on residential property, collateral class P-1 (register Q-047 (i), Decision D-151,
    # owner decision 4b, D-172). App VIII T72 / T77 (NSFR-072 / NSFR-077) use P-1 as a proxy for "retail
    # mortgage", which §249.3 limits to one-to-four family property. The part of a record whose collateral is
    # flagged one_to_four_family = N is multifamily: other retail lending at §249.106(a)(5)(ii) 65% if
    # risk-weighted 20% or less, else §249.106(a)(6)(ii) 85%, the factors of App VIII rows NSFR-073 / NSFR-078.
    # Lines get "*MF-073" or "*MF-078" appended. A part flagged Y, or with no flag, keeps today's line; the
    # owner rejected applying the multifamily rate by default, so a missing flag is reported NOT TESTED.
    mort = base_id.isin(["NSFR-072", "NSFR-077"]) & (m["component"] == "RSF") & (m["source"] != "ADJUSTMENT")
    mort_amt = float(m.loc[mort, "amount"].sum())
    if not fo.has(nsfr_flags.FAMILY_COLUMN):
        why = f"no {nsfr_flags.FAMILY_COLUMN} column on the collateral master" if fo.available else fo.source
        findings.append(Finding("warning" if mort.any() else "info", "ONE_TO_FOUR_FAMILY_NOT_TESTED",
                                f"NOT TESTED: no one-to-four-family flag ({why}); {int(mort.sum())} retail P-1 records on NSFR-072 / NSFR-077 "
                                f"({mort_amt:,.2f}) keep the retail mortgage treatment (D-172)", mort_amt, "§249.3; §249.106(a)(5)-(6)"))
    elif mort.any():
        cut = reference_data.parameter("nsfr_multifamily_risk_weight_cutoff")
        rw = pd.to_numeric(snapshot["I.S"].set_index("record_id")["risk_weight"], errors="coerce") if "I.S" in snapshot else pd.Series(dtype=float)
        rid_mf = {"NSFR-073": rule_index["NSFR-073"], "NSFR-078": rule_index["NSFR-078"]}

        def mf(flag: str, r: pd.Series):
            """Treatment of one part: multifamily (N) moves to NSFR-073 / NSFR-078 by risk weight; Y and UNKNOWN keep the line."""
            if flag != nsfr_flags.NO:
                return None
            w = rw.get(r["record_id"], np.nan)
            tgt = "NSFR-073" if (not pd.isna(w) and float(w) <= cut) else "NSFR-078"
            return (f"*MF-{tgt[-3:]}", float(rid_mf[tgt].factor),
                    f"{rid_mf[tgt].cite} (multifamily: not a retail mortgage, §249.3; register Q-047 (i); D-172)")

        sh = nsfr_flags.shares(fo, nsfr_flags.FAMILY_COLUMN, m.loc[mort, "record_id"].unique())
        amt = m.loc[mort].assign(record_id=m.loc[mort, "record_id"].astype(str)).merge(sh, on="record_id")
        part = {k: float((amt["amount"] * amt["share"])[amt["flag"] == k].sum()) for k in (nsfr_flags.NO, nsfr_flags.UNKNOWN)}
        m = _split_by_flag(m, mort, sh, mf)
        base_id = m["rule_id"].str.split("+").str[0]
        if part[nsfr_flags.NO] > 0:
            findings.append(Finding("assumption", "MULTIFAMILY_RETAIL_LOANS", f"{part[nsfr_flags.NO]:,.2f} of retail P-1 loans flagged multifamily moved from the "
                                    "retail mortgage lines to §249.106(a)(5)(ii) / (a)(6)(ii) (D-172)", part[nsfr_flags.NO], "§249.3; §249.106(a)(5)(ii), (a)(6)(ii)"))
        if part[nsfr_flags.UNKNOWN] > 0:
            findings.append(Finding("warning", "ONE_TO_FOUR_FAMILY_NOT_TESTED", f"NOT TESTED: no one-to-four-family flag on part of the retail P-1 loans "
                                    f"({part[nsfr_flags.UNKNOWN]:,.2f}); that part keeps the retail mortgage treatment (D-172)", part[nsfr_flags.UNKNOWN], "§249.3"))
    # Step 7: convert to USD with the fixed synthetic FX rates (Decision D-41).
    m = add_usd(m, ("amount", "weighted_amount"))
    m["weighted_usd"] = m["weighted_amount_usd"]
    # Step 8: known gaps, reported as warnings rather than guessed (Decisions D-65, D-66).
    # §249.108(b): CFRFF (Covered Federal Reserve Facility Funding) secured by
    # own-issued securities is not mapped by App VIII.
    os_ = snapshot.get("O.S")
    if os_ is not None and not os_.empty:
        own = os_[(os_["sub_product"] == "Covered Federal Reserve Facility Funding") & os_["collateral_class"].isin(["Y-1", "Y-2", "Y-3"])]
        if not own.empty:
            findings.append(Finding("warning", "CFRFF_OWN_ISSUED_NOT_MAPPED", f"{len(own)} CFRFF records secured by own-issued securities should stay in the NSFR (§249.108(b)); App VIII excludes all CFRFF and no rule-text mapping exists", float(own["maturity_amount"].sum()), "§249.108(b)"))
    # Trade date receivables: the five-business-day limit cannot be tested from
    # FR 2052a. Warn only when failed receivables are left at 0% (switch off,
    # D-149); payables need no age test (§249.104(e)(1), register Q-038).
    td = m[(m["rule_id"].str.split("+").str[0] == "NSFR-053") & (m["forward_start_bucket"] == "Open")]
    if not td.empty:
        findings.append(Finding("warning", "FAILED_TRADES_AS_TRADE_DATE", f"{len(td)} failed trade date receivables (Forward Start Bucket = Open) still weighted at 0% "
                                "although §249.106(a)(1)(v) excludes those more than five business days past settlement", float(td["amount_usd"].sum()), "§249.106(a)(1)(v)"))

    # Step 9: derivatives RSF (§249.107).
    deriv = _derivatives(m, prepared, ctx, options, findings)
    # Step 10: record table and lines for ASF and RSF, with each RSF record's encumbrance class.
    scored = m[m["component"].isin(["ASF", "RSF"])].copy()
    scored["encumbrance_class"] = ""
    rsf_sel = scored["component"] == "RSF"
    scored.loc[rsf_sel, "encumbrance_class"] = _encumbrance_class(scored[rsf_sel])
    rec_cols = ["rule_id", "source", "component", "cfr_cite", "table", "record_id", "product", "sub_product", "counterparty", "collateral_class",
                "maturity_bucket", "effective_maturity_bucket", "currency", "fx_rate", "amount_field", "amount", "amount_usd", "factor", "weighted_usd", "encumbrance_class",
                "split_share"]
    records = scored[rec_cols].reset_index(drop=True)
    lines = records.groupby(["rule_id", "source", "component", "cfr_cite", "factor"], as_index=False, dropna=False).agg(
        n_records=("record_id", "size"), amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"))
    lines["description"] = lines["rule_id"].str.split("+").str[0].str.split("*").str[0].map(lambda x: rule_index[x].description if x in rule_index else "")
    # derivatives lines (for the workbook: one line per formula term)
    dl = pd.DataFrame([
        {"rule_id": "DERIV-CURRENT", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(1)", "factor": 1.0, "n_records": 0, "amount_usd": deriv["current_rsf"], "weighted_usd": deriv["current_rsf"], "description": "NSFR derivatives asset amount x 100%"},
        {"rule_id": "DERIV-PVC", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(5)", "factor": _DERIV_PVC, "n_records": 0, "amount_usd": deriv["T102_T103_gross_liability_plus_settlements"], "weighted_usd": deriv["potential_valuation_rsf"], "description": "5% of gross derivative liabilities"},
        {"rule_id": "DERIV-DFC-IM", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(6)-(7)", "factor": _DERIV_DFC_IM, "n_records": 0, "amount_usd": deriv["T104_dfc"] + deriv["T105_im_provided"], "weighted_usd": deriv["dfc_im_rsf"], "description": "CCP default fund contributions and IM provided x 85%"},
        {"rule_id": "DERIV-TOPUP", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(7)", "factor": _DERIV_TOPUP, "n_records": 0, "amount_usd": deriv["T106_T109_100pct_assets_pledged"] * deriv["topup_share"], "weighted_usd": deriv["topup_rsf"], "description": "15% top-up of 100%-RSF assets pledged as IM"},
        {"rule_id": "DERIV-EXCESS-VM", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(3)", "factor": np.nan, "n_records": 0, "amount_usd": deriv["excess_vm_provided"], "weighted_usd": deriv["excess_vm_rsf"], "description": "VM provided in excess of the liability at the asset's RSF"},
        {"rule_id": "DERIV-AGENT-IM", "source": "ENGINE", "component": "RSF_DERIVATIVES", "cfr_cite": "§249.107(b)(7)", "factor": np.nan, "n_records": 0, "amount_usd": np.nan, "weighted_usd": deriv["agent_im_rsf"], "description": "IM posted for unguaranteed agent-cleared trades (on balance sheet) at §249.106 factor"},
    ])
    lines = pd.concat([lines, dl], ignore_index=True)
    # Step 11: ASF total (§249.103) and RSF from the ordinary lines (§249.105).
    asf = float(records.loc[records["component"] == "ASF", "weighted_usd"].sum())
    rsf_lines = float(records.loc[records["component"] == "RSF", "weighted_usd"].sum())
    # Step 12: RSF adjustment percentage (§249.105(b)), derived in config.py from
    # the category and average wSTWF in ``config/firm.yaml``. None = not subject:
    # an internal NSFR-equivalent at 100% is computed and flagged.
    adj = firm.nsfr_rsf_adjustment_pct
    regulatory = adj is not None
    if not regulatory:
        adj = 1.0
        findings.append(Finding("info", "NOT_SUBJECT", "firm is not subject to the NSFR; internal NSFR-equivalent with RSF adjustment 100%", None, "§249.1(b)(1)(i)(E)"))
    # Step 12b: a change in the RSF adjustment percentage is phased in
    # (§249.105(c), Decision D-147); the fully phased figure is kept beside it.
    adj_full = firm.adjustment_pct_fully_phased if regulatory else adj
    until = firm.adjustment_transition_until
    if regulatory and until is not None:
        sub = "(1)" if adj_full > adj else "(2)"
        findings.append(Finding("info", "ADJUSTMENT_TRANSITION", f"RSF adjustment {adj:.0%} applied until {until.isoformat()}; fully phased {adj_full:.0%}", adj_full, f"§249.105(c){sub}"))
    # Step 13: RSF = adjustment x (RSF lines + derivatives RSF); NSFR = ASF / RSF.
    before = rsf_lines + deriv["derivatives_rsf"]
    rsf = adj * before
    ratio = asf / rsf if rsf > 0 else None
    rsf_full = adj_full * before
    # Step 14: report any App VIII switch in use, then the completeness check
    # (every record scored or explained, Decision D-35, D-50).
    if (not options.excess_vm_provided or options.dfc_topup == "appendix" or not options.segregated_is_unencumbered or not options.interest_follows_rule_text
            or not options.aged_fail_receivables or options.open_brokered_retail_is_transactional or not options.open_fund_equity_is_perpetual
            or not options.od15_unidentified_payee_is_wholesale):
        findings.append(Finding("info", "APPENDIX_VIII_SWITCHES", f"non-default switches (App VIII behavior): {dataclasses.asdict(options)}", None, "spec 03 §14.A"))
    cov = rules.coverage_report(evaluation, "NSFR")
    unexpl = cov[cov["reason"].isin(rules.UNEXPLAINED_REASONS)] if not cov.empty else cov
    if not unexpl.empty:
        findings.append(Finding("warning", "UNEXPLAINED_RECORDS", f"{int(unexpl['n_records'].sum())} records match no NSFR rule: {sorted(set(unexpl['product']))}", float(unexpl["amount"].sum()), "spec 03 §14.B"))
    return NsfrResult(as_of=as_of_s, firm=firm.name, regulatory=regulatory, rsf_adjustment=float(adj), asf=asf, rsf_lines_total=rsf_lines,
                      derivatives=deriv, rsf_before_adjustment=before, rsf=rsf, ratio=ratio, lines=lines, records=records, findings=findings,
                      coverage=cov, options=options, rsf_adjustment_fully_phased=float(adj_full),
                      ratio_fully_phased=asf / rsf_full if rsf_full > 0 else None,
                      derivative_records=m.loc[m["component"] == "DERIVATIVES", ["rule_id", "table", "record_id", "product", "collateral_class", "currency", "amount_field", "amount", "amount_usd"]].reset_index(drop=True))
