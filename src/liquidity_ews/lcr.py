"""Compute the liquidity coverage ratio (LCR, 12 CFR part 249 subparts B-D) from one FR 2052a snapshot.

Plain-English summary:
    This module turns one day's FR 2052a records into the LCR, laid out the way
    the rule text builds it: HQLA (high-quality liquid assets) on top, total
    net cash outflows (TNCO) underneath, ratio = HQLA / TNCO.

    What goes in: a snapshot (one table of records per FR 2052a table, for one
    as-of date), the firm's configuration (category, reserve balance
    requirement, outflow adjustment percentage) and, optionally, a rule
    evaluation that has already been run. What comes out: an ``LcrResult``
    holding the ratio, every intermediate amount, one line per mapping rule,
    one row per record and rule, the day-by-day maturity mismatch table, and a
    list of findings (notes, assumptions, warnings, errors).

    What it deliberately does not do: it does not decide which rule a record
    falls under (that is :mod:`liquidity_ews.rules`, reading the Fed's
    Appendix VI mapping), it does not read files from disk, and it never drops
    a record silently: anything left out is recorded as a ``Finding``.

Regulatory basis:
    The steps below follow the order of the rule.

    1. **HQLA** (§249.21). Level amounts from the ``HQLA_L1/L2A/L2B`` rows
       (haircuts embedded in the rates: 100% / 85% / 50%, §249.21(b)); the
       Regulation D reserve balance requirement is deducted from level 1 and
       adjusted level 1 (§249.21(b)(1), (f)(1)) only when I.A.3 is supplied
       gross; FR 2052a I.A.3 is already net of it (Decision D-144). Adjusted amounts add the
       App VI unwind rows ``HQLA_ADJ_*`` (§249.21(f), spec 02 §3.4). Level 2
       cap excess and level 2B cap excess for the unadjusted and adjusted
       amounts (§249.21(c)-(e), (g)-(i)), with the rule's own constants 0.6667
       and 0.1765. HQLA = L1 + L2A + L2B - max(unadjusted excess, adjusted
       excess) (§249.21(a)).
    2. **Outflows / inflows** by rule line (§249.32, §249.33). Secured rows
       weight ``MIN(Maturity Amount, Collateral Value)``; the uncovered
       remainder of an under-collateralised transaction is routed to the
       unsecured category of its counterparty (:func:`route_unsecured_excess`,
       spec 02 §15.4, Decision D-44).
    3. **Inflow cap**: inflows counted are min(inflows, 75% x outflows)
       (§249.30(a)(2)).
    4. **Maturity mismatch add-on** (§249.30(b), spec 02 §10): daily net
       cumulative maturity outflow over days 1..30 for the in-scope
       categories, open maturities per §249.30(b)(3)/§249.31(a)(4), later-of
       maturity for re-used collateral per §249.31(a)(3); add-on = max(0,
       peak) - max(0, day 30). Decisions D-46, D-48, D-49.
    5. **Outflow adjustment percentage** (OAP, §249.30(c) Table 1) multiplies
       outflows - capped inflows + add-on (§249.30(a)). A firm that is not
       subject (§249.1(b)(1)(i)(E)) gets an internal "LCR-equivalent" at 100%
       (Decision D-45) with ``regulatory=False``.

    Every output line carries its rule id and CFR cite; nothing is dropped
    without a :class:`~liquidity_ews.common.Finding`. Method write-up:
    ``docs/methodology.md`` section 2.

How it fits:
    Called by the ``ratios`` CLI command (command-line interface, i.e. a
    command typed in a terminal), by :mod:`liquidity_ews.history` for every
    date, by the forecast projection (which re-runs this same engine on each
    projected day), by the ILST, the early-warning indicators and the workbook
    tables. :mod:`liquidity_ews.controls.reconciliation` re-performs the
    arithmetic independently and must agree to $0.01 before results are
    published.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10``

Reading tip: ``pd`` is the pandas library (tables of rows and columns, called
DataFrames, like spreadsheet tabs) and ``np`` is numpy (fast arithmetic on
whole columns of numbers at once). Both are imported under these short names
by convention.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Mapping

import numpy as np
import pandas as pd

from . import bizdays, buckets, reference_data, rules
from .common import FSE, NFWE, RETAIL, Finding, add_usd, counterparty_group, findings_frame, intragroup_mask
from .config import FirmConfig

# Reading tip: ``from __future__ import annotations`` above lets type hints
# (labels such as ``cite: str`` that say what kind of value a variable holds;
# Python does not enforce them) refer to classes defined later in the file.
# ``from . import rules`` means "import the module rules.py from this same
# package (folder)".

# Rule-text constants. These are fixed numbers written into 12 CFR 249 itself.
# They are read from ``reference/regulatory_parameters.csv``, where each row
# carries its cite (CLAUDE.md rule 3), and kept under these names so the code
# below reads like the rule. The ``#:`` marker is a documentation comment that
# tools attach to the constant below it.
_P = reference_data.parameter  # a short local name for the look-up function
#: §249.21(d)-(e), (h)-(i): constants exactly as written in the rule (spec 02 §3.3).
#: 0.6667 is the rule's rounding of 40/60 (Level 2 may be at most 40% of HQLA,
#: i.e. at most 40/60 of Level 1); 0.1765 is its rounding of 15/85 (Level 2B at
#: most 15% of HQLA).
L2_CAP_FACTOR = _P("lcr_level2_cap_factor")
L2B_CAP_FACTOR = _P("lcr_level2b_cap_factor")
#: §249.30(a)(2)(ii): inflows count only up to 75% of outflows.
INFLOW_CAP = _P("lcr_inflow_cap")
HQLA_LEVELS = ("L1", "L2A", "L2B")
#: §249.21(b)(1)-(3): share of fair value that counts (0% / 15% / 50% haircuts).
#: The calculation itself takes the rates from the App VI mapping rows
#: (``reference/lcr_mapping.csv``); this dictionary (a lookup table of
#: key -> value pairs) is kept as a reference copy for reports and tests.
HAIRCUT_FACTOR = {"L1": _P("lcr_haircut_factor_level1"), "L2A": _P("lcr_haircut_factor_level2a"), "L2B": _P("lcr_haircut_factor_level2b")}

PARAGRAPH_LABELS: dict[str, str] = {
    "§249.32(a)": "Retail funding", "§249.32(b)": "Structured transactions", "§249.32(c)": "Net derivative cash outflow",
    "§249.32(d)": "Mortgage commitments", "§249.32(e)": "Credit and liquidity facilities", "§249.32(f)": "Collateral",
    "§249.32(g)": "Brokered deposits", "§249.32(h)": "Unsecured wholesale funding", "§249.32(i)": "Debt security buyback",
    "§249.32(j)": "Secured funding and asset exchange", "§249.32(k)": "Foreign central bank borrowing",
    "§249.32(l)": "Other contractual outflows",
    "§249.33(b)": "Net derivative cash inflow", "§249.33(c)": "Retail cash inflow", "§249.33(d)": "Unsecured wholesale cash inflow",
    "§249.33(e)": "Securities cash inflow", "§249.33(f)": "Secured lending and asset exchange", "§249.33(g)": "Broker-dealer segregated account",
    "§249.33(h)": "Other cash inflow (0%)",
}
# A regex (regular expression: a compact pattern for matching text) that picks
# the paragraph out of a longer cite, e.g. "§249.32(h)(1)(ii)(A)" -> "§249.32(h)".
# A leading underscore in a name means "internal to this module".
_PARA = re.compile(r"(§249\.3[23]\([a-z]\))")
#: Outflow / inflow paragraphs in scope of the maturity mismatch add-on (MMA), §249.30(b)(1).
MMA_OUTFLOW_PARAGRAPHS = ("§249.32(g)", "§249.32(h)(1)", "§249.32(h)(2)", "§249.32(h)(5)", "§249.32(j)", "§249.32(k)", "§249.32(l)")
MMA_INFLOW_PARAGRAPHS = ("§249.33(c)", "§249.33(d)", "§249.33(e)", "§249.33(f)")
#: §249.31(a)(3): secured lending (f)(1)(iii)-(vii) and asset exchanges (f)(2)(ii)-(x).
_REUSED_COLLATERAL = re.compile(r"§249\.33\(f\)\(1\)\((?:iii|iv|v|vi|vii)\)|§249\.33\(f\)\(2\)\((?:ii|iii|iv|v|vi|vii|viii|ix|x)\)")


def paragraph(cite: str) -> str:
    """Return the §249.32 / §249.33 paragraph of a cite, or "" if there is none.

    Why: outflows and inflows are reported by paragraph (e.g. all of §249.32(h)
    together), as in the FR 2052a LCR summary.
    Example: ``paragraph("§249.32(h)(1)(ii)(A)")`` gives ``"§249.32(h)"``.
    """
    # ``cite or ""`` turns a missing cite (None) into an empty string so the search never fails.
    m = _PARA.search(cite or "")
    return m.group(1) if m else ""


def mma_in_scope(cite: str, component: str) -> bool:
    """Say whether a rule's cite falls inside the maturity mismatch add-on categories.

    Why: §249.30(b)(1) lists the outflow and inflow categories that enter the
    add-on; only those are summed day by day.
    Inputs: the rule's cite and its component ("OUTFLOW" or "INFLOW").
    Output: True or False. For a compound cite such as "§249.32(j)(1); §249.21"
    only the first cite counts.
    Example: ``mma_in_scope("§249.32(h)(2)", "OUTFLOW")`` is True;
    ``mma_in_scope("§249.32(e)(1)", "OUTFLOW")`` (facilities) is False.
    """
    first = (cite or "").split(";")[0].strip()
    paras = MMA_OUTFLOW_PARAGRAPHS if component == "OUTFLOW" else MMA_INFLOW_PARAGRAPHS
    return any(first.startswith(p) for p in paras)


def check_mma_tags() -> list[str]:
    """Check that every rule's add-on tag in the mapping CSV agrees with §249.30(b)(1).

    Why: a control. The add-on uses the ``MMA`` tag on each App VI row; this
    re-derives the same answer from the cite and lists any row where the two
    disagree, so a mistyped tag cannot quietly change the add-on.
    Output: a list of problem descriptions; an empty list means consistent.
    """
    out = []
    for r in rules.load_rules("LCR") + rules.load_supplementary_rules("LCR"):
        if r.component not in ("OUTFLOW", "INFLOW"):
            continue
        tagged = r.mma != "N"
        if tagged != mma_in_scope(r.cite, r.component):
            out.append(f"{r.rule_id} {r.cite}: MMA tag {r.mma} vs rule scope {mma_in_scope(r.cite, r.component)}")
    return out


# ===================================================================== unsecured excess routing
#: FR 2052a deposit products that are brokered deposits by their product definition:
#: O.D.8 non-reciprocal brokered accounts ("obtained through a deposit broker") and
#: O.D.13 reciprocal accounts ("brokered deposits received through a reciprocal deposit
#: placement network"), as worded in reference/products.csv. Used for §249.32(h)(1)(ii)(B).
BROKERED_DEPOSIT_PIDS = ("O.D.8", "O.D.13")

# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with
# @ that adds behaviour to the definition below it). It turns the class into a
# dataclass (a simple named container for related fields) whose fields cannot
# be changed after creation ("frozen"), so a routing result cannot be altered
# by accident later on.
@dataclass(frozen=True)
class ExcessRoute:
    """Where the uncovered part of one secured transaction goes: line suffix, cite, rate, add-on tag, label."""

    line_suffix: str
    cite: str
    rate: float
    mma: str  # N | Y_OPEN_DAY1 | Y_OPEN_EXCLUDED
    description: str


def _xs_rate(suffix: str) -> float:
    """Rate of one routed-excess line, e.g. "XS-H2" -> 1.0, from ``regulatory_parameters.csv`` (Decision D-44)."""
    return _P(f"lcr_unsecured_excess_rate_{suffix.lower().replace('-', '_')}")


def route_unsecured_excess(component: str, table: str, product: str, counterparty: object, insured: object) -> ExcessRoute:
    """Unsecured category for the part of a secured transaction not covered by collateral (spec 02 §15.4, D-44).

    App VI: "to the extent the Collateral Value is less than the Maturity Amount,
    treat the difference as unsecured wholesale funding (§249.32(h)) / lending
    (§249.33(d))". The routing below applies the rule's own categories by
    counterparty; the open-maturity treatment follows §249.31(a)(4) /
    §249.30(b)(3) for the category the excess lands in.

    Why: the secured rates apply only "to the extent that the funds are secured
    by" the stated collateral (§249.32(j)(1), §249.33(f)(1)), so the rest needs
    an unsecured rate (Decision D-44, cite corrected by D-145 per register Q-020).
    The add-on tag follows the paragraph the excess lands in: excess routed to
    §249.32(a) (retail) or (h)(3) / (h)(4) (operational deposits) is outside the
    maturity mismatch add-on, because §249.30(b)(1) lists only (h)(1), (h)(2)
    and (h)(5) of paragraph (h) and does not list (a) (D-145).
    Inputs: outflow or inflow, the FR 2052a table and product id (PID), the
    counterparty type and the deposit-insurance flag.
    Output: an ``ExcessRoute`` (cite, rate, add-on tag).
    Example: repo funding of 100 from a bank, collateral worth 80. The secured
    rule weights MIN(100, 80) = 80; the remaining 20 goes to §249.32(h)(2)
    (financial sector entity, 100%), so 20 more of outflow.

    Note: the rates (5%, 25%, 10%, 40%, 100%, 20%, 50%, 0%) are read from
    ``reference/regulatory_parameters.csv`` (``lcr_unsecured_excess_rate_*``,
    one per line suffix), not from ``reference/lcr_mapping.csv``. Each one is
    the rate the cited paragraph itself gives; there is no App VI row to take
    it from, because App VI only says "treat the difference as unsecured".
    """
    # Step 1: put the counterparty into one of the rule's groups (retail,
    # financial sector entity, non-financial wholesale, central bank, ...).
    g = counterparty_group(counterparty)
    # Step 2 (outflows, §249.32): pick the unsecured paragraph for that group.
    # Operational deposits first, because §249.32(h)(3)/(h)(4) take precedence
    # over the generic wholesale rates.
    if component == "OUTFLOW":
        if table == "O.D" and product in ("O.D.4", "O.D.7") and g != "RETAIL":
            if insured == "FDIC" and product == "O.D.4":
                return ExcessRoute("XS-H3", "§249.32(h)(3)", _xs_rate("XS-H3"), "N", "unsecured excess of collateralised operational deposit, fully insured")
            return ExcessRoute("XS-H4", "§249.32(h)(4)", _xs_rate("XS-H4"), "N", "unsecured excess of collateralised operational deposit")
        if g == "RETAIL":
            if table == "O.D":
                return ExcessRoute("XS-A2", "§249.32(a)(2)", _xs_rate("XS-A2"), "N", "unsecured excess of collateralised retail deposit (other retail deposit)")
            return ExcessRoute("XS-A5", "§249.32(a)(5)", _xs_rate("XS-A5"), "N", "unsecured excess of retail secured funding (other retail funding)")
        if g == "FSE":
            return ExcessRoute("XS-H2", "§249.32(h)(2)", _xs_rate("XS-H2"), "Y_OPEN_DAY1", "unsecured excess, financial sector counterparty")
        if g in ("NFWE", "CENTRAL_BANK"):
            # (h)(1)(i) 20% needs the whole amount insured *and* not a brokered deposit
            # ((h)(1)(ii)(B) gives 40% to a brokered deposit), Decision D-145.
            if table == "O.D" and insured == "FDIC" and product not in BROKERED_DEPOSIT_PIDS:
                return ExcessRoute("XS-H1I", "§249.32(h)(1)(i)", _xs_rate("XS-H1I"), "Y_OPEN_EXCLUDED", "unsecured excess, non-financial wholesale, fully insured deposit")
            if table == "O.D" and product in BROKERED_DEPOSIT_PIDS:
                return ExcessRoute("XS-H1II", "§249.32(h)(1)(ii)(B)", _xs_rate("XS-H1II"), "Y_OPEN_EXCLUDED", "unsecured excess, non-financial wholesale, brokered deposit")
            return ExcessRoute("XS-H1II", "§249.32(h)(1)(ii)(A)", _xs_rate("XS-H1II"), "Y_OPEN_EXCLUDED", "unsecured excess, non-financial wholesale, not fully insured")
        return ExcessRoute("XS-H5", "§249.32(h)(5)", _xs_rate("XS-H5"), "Y_OPEN_DAY1", "unsecured excess, counterparty not reported")
    # Step 3 (inflows, §249.33): retail (c), wholesale (d), anything else (h) at 0%.
    if component == "INFLOW":
        if g == "RETAIL":
            return ExcessRoute("XS-C", "§249.33(c)", _xs_rate("XS-C"), "Y_OPEN_EXCLUDED", "unsecured excess of secured lending to retail")
        if g in ("FSE", "CENTRAL_BANK"):
            return ExcessRoute("XS-D1", "§249.33(d)(1)", _xs_rate("XS-D1"), "Y_OPEN_DAY1", "unsecured excess of secured lending to financial sector / central bank")
        if g == "NFWE":
            if product == "I.S.7":
                return ExcessRoute("XS-D2R", "§249.33(d)(2) proviso", _xs_rate("XS-D2R"), "N", "unsecured excess on a revolving facility: existing loan not an inflow")
            return ExcessRoute("XS-D2", "§249.33(d)(2)", _xs_rate("XS-D2"), "Y_OPEN_DAY1", "unsecured excess of secured lending to non-financial wholesale")
        return ExcessRoute("XS-H", "§249.33(h)", _xs_rate("XS-H"), "N", "unsecured excess, counterparty not reported: other inflow at 0%")
    # Anything other than OUTFLOW / INFLOW is a programming error: stop loudly
    # (``raise`` stops the run with an error message) rather than guess.
    raise ValueError(component)


# ===================================================================== options and result
@dataclass(frozen=True)
class LcrOptions:
    """Engine switches. Defaults follow the rule text; every non-default is reported.

    Reading tip: ``name: type = default`` inside a dataclass declares a field
    with its default value; ``field(default_factory=dict)`` gives each new
    options object its own empty dictionary.
    """

    #: Route the uncovered part of under-collateralised secured transactions (spec 02 §15.4, Decision D-44).
    route_unsecured_excess: bool = True
    #: §249.32(k): outflow rate per foreign central bank sub-product (the jurisdiction's own LCR rate).
    #: Empty by default; Decision D-54 explains the fallback when no rate is configured.
    foreign_central_bank_rates: Mapping[str, float] = field(default_factory=dict)


@dataclass
class LcrResult:
    """Everything one LCR calculation produced, for one firm and one as-of date.

    Key fields (amounts in USD millions):
        regulatory: False when the firm is not subject and the ratio is an
            internal LCR-equivalent (Decision D-45).
        oap / oap_cite: outflow adjustment percentage and where it comes from
            (§249.30(c) Table 1, via ``config/firm.yaml``).
        hqla: every HQLA step (fair values, levels, cap excesses, final amount).
        outflows, inflows, inflows_capped, addon, net_before_oap, tnco, ratio:
            the TNCO build-up of §249.30(a); ``ratio`` is None when TNCO <= 0.
        lines: one row per mapping rule (or routed excess line).
        records: one row per record and rule, the audit trail behind ``lines``.
        mma_table: the day 1..30 table behind the maturity mismatch add-on.
        findings: notes, assumptions, warnings and errors raised on the way.
        coverage: records no rule scored, each with its reason.
        calculation_required: False on days a monthly-calculating firm need
            not calculate (§249.30 frequency, from ``firm.yaml``).
        oap_fully_phased / ratio_fully_phased: the Table 1 percentage and the
            LCR it gives, shown beside the applied ones while a §249.30(d)
            transition runs (Decision D-147); equal to ``oap`` / ``ratio`` otherwise.

    Reading tip: ``float | None`` is a type union: the value is either a
    decimal number or None (Python's "no value").
    """

    as_of: str
    firm: str
    regulatory: bool
    oap: float
    oap_cite: str
    hqla: dict[str, float]
    outflows: float
    inflows: float
    inflows_capped: float
    inflow_cap_binding: bool
    addon: float
    net_before_oap: float
    tnco: float
    ratio: float | None
    lines: pd.DataFrame
    records: pd.DataFrame
    mma_table: pd.DataFrame
    findings: list[Finding]
    coverage: pd.DataFrame
    calculation_required: bool = True
    oap_fully_phased: float | None = None
    ratio_fully_phased: float | None = None

    # ------------------------------------------------------------------
    def by_category(self) -> pd.DataFrame:
        """Outflows and inflows by §249.32 / §249.33 paragraph (weighted, USD mn).

        Reading tip: ``self`` is the result object the method belongs to.
        ``df.groupby([...]).agg(new=("col", "sum"))`` works like a pivot
        table: group rows sharing the same values in the listed columns, then
        sum (or count) another column within each group.
        """
        # A boolean mask (a True/False column used to keep only the True rows):
        # keep outflow and inflow lines, drop HQLA lines.
        ln = self.lines[self.lines["component"].isin(["OUTFLOW", "INFLOW"])]
        g = ln.groupby(["component", "paragraph"], as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("n_records", "sum"))
        g["label"] = g["paragraph"].map(PARAGRAPH_LABELS).fillna("")
        return g.sort_values(["component", "paragraph"], ascending=[False, True]).reset_index(drop=True)

    def summary(self) -> dict[str, object]:
        """One flat dictionary of headline numbers (HQLA steps, TNCO steps, ratio) for reports and time series."""
        h = self.hqla
        return {
            "as_of": self.as_of, "regulatory": self.regulatory, "oap": self.oap,
            "l1_fair_value": h["L1_fair_value"], "reserve_balance_requirement": h["reserve_balance_requirement"],
            "l1": h["L1"], "l2a": h["L2A"], "l2b": h["L2B"], "adj_l1": h["adj_L1"], "adj_l2a": h["adj_L2A"], "adj_l2b": h["adj_L2B"],
            "l2_cap_excess": h["l2_cap_excess"], "l2b_cap_excess": h["l2b_cap_excess"], "unadjusted_excess": h["unadjusted_excess"],
            "adj_l2_cap_excess": h["adj_l2_cap_excess"], "adj_l2b_cap_excess": h["adj_l2b_cap_excess"], "adjusted_excess": h["adjusted_excess"],
            "excess_deducted": h["excess_deducted"], "caps_binding": h["excess_deducted"] > 0, "binding_excess": h["binding_excess"],
            "hqla": h["hqla"], "outflows": self.outflows, "inflows": self.inflows, "inflows_capped": self.inflows_capped,
            "inflow_cap_binding": self.inflow_cap_binding, "addon": self.addon, "net_before_oap": self.net_before_oap,
            "tnco": self.tnco, "lcr": self.ratio, "oap_fully_phased": self.oap_fully_phased, "lcr_fully_phased": self.ratio_fully_phased,
            "n_findings": len(self.findings),
            "unexplained_records": int(self.coverage.loc[self.coverage["reason"].isin(rules.UNEXPLAINED_REASONS), "n_records"].sum()) if not self.coverage.empty else 0,
        }

    def hqla_table(self) -> pd.DataFrame:
        """The HQLA build-up as a table, one row per step with its §249.21 cite, in the order of the rule."""
        h = self.hqla
        # Each tuple is (key in self.hqla, plain description, cite).
        rows = [
            ("L1_fair_value", "Level 1 eligible HQLA fair value (incl. subtractive items)", "§249.21(b)(1)"),
            ("reserve_balance_requirement", "Reserve balance requirement (Reg D §204.5)", "§249.21(b)(1)"),
            ("L1", "Level 1 liquid asset amount", "§249.21(b)(1)"),
            ("L2A_fair_value", "Level 2A fair value", "§249.21(b)(2)"), ("L2A", "Level 2A liquid asset amount (85%)", "§249.21(b)(2)"),
            ("L2B_fair_value", "Level 2B fair value", "§249.21(b)(3)"), ("L2B", "Level 2B liquid asset amount (50%)", "§249.21(b)(3)"),
            ("l2_cap_excess", "Level 2 cap excess amount", "§249.21(d)"), ("l2b_cap_excess", "Level 2B cap excess amount", "§249.21(e)"),
            ("unadjusted_excess", "Unadjusted excess HQLA amount", "§249.21(c)"),
            ("unwind_L1", "Unwind adjustment to level 1", "§249.21(f)(1)"), ("unwind_L2A", "Unwind adjustment to level 2A (85%)", "§249.21(f)(2)"),
            ("unwind_L2B", "Unwind adjustment to level 2B (50%)", "§249.21(f)(3)"),
            ("adj_L1", "Adjusted level 1 liquid asset amount", "§249.21(f)(1)"), ("adj_L2A", "Adjusted level 2A liquid asset amount", "§249.21(f)(2)"),
            ("adj_L2B", "Adjusted level 2B liquid asset amount", "§249.21(f)(3)"),
            ("adj_l2_cap_excess", "Adjusted level 2 cap excess amount", "§249.21(h)"), ("adj_l2b_cap_excess", "Adjusted level 2B cap excess amount", "§249.21(i)"),
            ("adjusted_excess", "Adjusted excess HQLA amount", "§249.21(g)"),
            ("excess_deducted", "Greater of unadjusted and adjusted excess", "§249.21(a)(4)"), ("hqla", "HQLA amount", "§249.21(a)"),
        ]
        # Reading tip: ``[... for k, d, c in rows]`` is a list comprehension (a
        # one-line loop that builds a list); here it builds one table row per tuple.
        return pd.DataFrame([{"item": k, "description": d, "cite": c, "value_usd": h[k]} for k, d, c in rows])

    def frames(self) -> dict[str, pd.DataFrame]:
        """Intermediate tables for the step-4 workbook, keyed by the file / tab name (``lcr_summary``, ``lcr_lines``, ...)."""
        s = self.summary()
        return {
            "lcr_summary": pd.DataFrame([{"item": k, "value": v} for k, v in s.items()]),
            "lcr_hqla": self.hqla_table(),
            "lcr_lines": self.lines,
            "lcr_categories": self.by_category(),
            "lcr_records": self.records,
            "lcr_mma": self.mma_table,
            "lcr_findings": findings_frame(self.findings),
            "lcr_coverage": self.coverage,
        }


# ===================================================================== helpers
#: Operational deposit products (O.D.4 operational account balances, O.D.7 operational escrow).
OPERATIONAL_DEPOSIT_PIDS = ("O.D.4", "O.D.7")


def _bucket_day(mb: pd.Series) -> np.ndarray:
    """Day number for Day 1..Day 60 buckets, 0 for Open, NaN otherwise (incl. NULL).

    Input: a Series (one column of a DataFrame) of FR 2052a maturity bucket
    labels. Output: a numpy array (a plain column of numbers) of day numbers.
    NaN ("not a number") marks a missing value.
    Example: ["Day 3", "Open", "61 - 67 Days", None] gives [3, 0, NaN, NaN].
    """
    s = pd.Series(mb).astype(object)
    out = np.full(len(s), np.nan)
    v = s.to_numpy()
    isstr = np.array([isinstance(x, str) for x in v], dtype=bool)
    out[isstr & (v == buckets.OPEN)] = 0
    day = isstr & np.array([x.startswith("Day ") if isinstance(x, str) else False for x in v], dtype=bool)
    out[day] = [int(x[4:]) for x in v[day]]
    return out


def _beyond_30(mb: pd.Series) -> np.ndarray:
    """True for a populated bucket that lies beyond day 30 (Day 31+, ranges, years, Perpetual)."""
    s = pd.Series(mb).astype(object)
    return s.isin(list(buckets.GT30)).to_numpy()


def maturity_days(rec: pd.DataFrame) -> np.ndarray:
    """Add-on maturity day (1..30) of each record row, NaN when outside the add-on (spec 02 §10).

    * tag ``N`` (category outside §249.30(b)(1)) -> NaN;
    * Day k -> k; Open -> day 1 for ``Y_OPEN_DAY1`` (§249.30(b)(3), §249.31(a)(4)), NaN for
      ``Y_OPEN_EXCLUDED``; buckets beyond day 30 -> NaN;
    * §249.31(a)(3): secured lending §249.33(f)(1)(iii)-(vii) and asset exchanges (f)(2)(ii)-(x)
      whose collateral is re-used (Effective Maturity Bucket populated) mature on the later of the
      two buckets; an open onward transaction counts as day 1, one beyond day 30 takes the record
      out of the add-on. Only the row's own cite counts (the bracketed origin of an
      unsecured-excess line does not).

    Decisions D-46 (open operational deposits), D-48 (later-of maturity), D-49
    (add-on method). The work is vectorised (applied to a whole column at once
    instead of row by row) with ``np.where(condition, if_true, if_false)``.
    Example: a reverse repo maturing on day 5 whose collateral was re-pledged
    in a repo maturing on day 12 counts on day 12; if the repo ran to day 40,
    the reverse repo leaves the add-on.
    """
    # Step 1: day number from the maturity bucket (Open = 0 for now).
    day = _bucket_day(rec["maturity_bucket"])
    tag = rec["mma"].to_numpy()
    # §249.31(a)(4) gives day 1 only to open transactions that are *not operational deposits*; the App VI
    # (j)(1) rows that include O.D.4 / O.D.7 carry the generic open->day-1 tag, so the engine overrides it (D-46).
    operational = rec["product"].isin(OPERATIONAL_DEPOSIT_PIDS).to_numpy() if "product" in rec.columns else np.zeros(len(rec), bool)
    # Step 2: open maturities go to day 1 where the tag allows it (§249.30(b)(3),
    # §249.31(a)(4)); ``~`` means "not", ``&`` means "and" on True/False columns.
    open_day1 = (tag == "Y_OPEN_DAY1") & ~operational
    out = np.where(day == 0, np.where(open_day1, 1.0, np.nan), day)
    # Step 3: categories outside §249.30(b)(1) (tag "N") are not in the add-on.
    out = np.where(np.isin(tag, ["Y_OPEN_DAY1", "Y_OPEN_EXCLUDED"]), out, np.nan)
    # Step 4: §249.31(a)(3) later-of maturity for re-used collateral (Decision D-48).
    # The row's own cite is the part before " [", so a routed excess line does
    # not inherit the rule through its bracketed origin.
    own_cite = rec["cfr_cite"].astype(str).str.split(" [", regex=False).str[0]
    reused = own_cite.str.contains(_REUSED_COLLATERAL).to_numpy() & (rec["component"] == "INFLOW").to_numpy()
    if "effective_maturity_bucket" in rec.columns and reused.any():
        emb = rec["effective_maturity_bucket"]
        eff = _bucket_day(emb)
        eff = np.where(eff == 0, 1.0, eff)  # an open onward pledge matures on day 1 (§249.31(a)(4))
        out = np.where(reused & ~np.isnan(eff) & ~np.isnan(out), np.maximum(out, eff), out)
        out = np.where(reused & _beyond_30(emb), np.nan, out)
    # Step 5: only days 1..30 are in the add-on window (§249.30(b)).
    out = np.where(out > 30, np.nan, out)
    return out


def maturity_mismatch(records: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    """Compute the maturity mismatch add-on of §249.30(b) and the day-by-day table behind it.

    Why: §249.30(b) adds the amount by which the net cumulative maturity
    outflow peaks inside the 30 days above its day-30 value, so a firm whose
    outflows come early is not flattered by inflows that come late
    (Decision D-49). Inflows here are uncapped and the OAP is applied later.
    Input: the record table with ``mma_day`` filled (1..30, or NaN when out of scope).
    Output: (add-on amount, table with one row per day 1..30).
    Example: cumulative net outflow is 10 on day 5 and 4 on day 30. Add-on =
    max(0, 10) - max(0, 4) = 6. If the peak were on day 30 the add-on would be 0.
    """
    r = records[records["mma_day"].notna()]
    days = np.arange(1, 31)
    # Step 1: weighted outflows and inflows per day; ``reindex`` fills days with no flows with 0.
    out_d = r[r["component"] == "OUTFLOW"].groupby("mma_day")["weighted_usd"].sum().reindex(days.astype(float), fill_value=0.0).to_numpy()
    in_d = r[r["component"] == "INFLOW"].groupby("mma_day")["weighted_usd"].sum().reindex(days.astype(float), fill_value=0.0).to_numpy()
    # Step 2: running totals, then net cumulative maturity outflow (NCMO) per day.
    cum_out, cum_in = np.cumsum(out_d), np.cumsum(in_d)
    ncmo = cum_out - cum_in
    # Step 3: add-on = max(0, peak NCMO) - max(0, NCMO on day 30); ``ncmo[-1]`` is the last element (day 30).
    peak = float(ncmo.max())
    addon = max(0.0, peak) - max(0.0, float(ncmo[-1]))
    tab = pd.DataFrame({"day": days, "outflow_day": out_d, "inflow_day": in_d, "cum_outflow": cum_out, "cum_inflow": cum_in, "net_cumulative_outflow": ncmo})
    tab["is_peak"] = tab["net_cumulative_outflow"] == peak
    return addon, tab


def hqla_amount(l1: float, l2a: float, l2b: float, al1: float, al2a: float, al2b: float) -> dict[str, float]:
    """Apply the Level 2 and Level 2B caps and return the HQLA amount (§249.21(a), (c)-(e), (g)-(i)).

    Why: Level 2 assets may be at most 40% of HQLA and Level 2B at most 15%.
    The rule tests both on today's balances (unadjusted) and on balances after
    unwinding secured transactions maturing within 30 days (adjusted, §249.21(f))
    and deducts the larger excess.
    Inputs: level amounts already after haircuts (l1, l2a, l2b) and the
    adjusted level amounts (al1, al2a, al2b), USD millions.
    Output: a dictionary with every cap excess, the excess deducted, which test
    binds ("none", "unadjusted" or "adjusted") and the HQLA amount.
    Example (Level 2 cap): L1 = 50, L2A = 40, L2B = 0. Level 2 cap excess =
    max(0, 40 - 0.6667 x 50) = 6.67, so HQLA = 90 - 6.67 = 83.33, of which
    Level 2A is 33.33 = 40% of 83.33.
    """
    # Step 1: unadjusted Level 2 cap excess (§249.21(d)) and Level 2B cap excess (§249.21(e)).
    l2_cap = max(0.0, l2a + l2b - L2_CAP_FACTOR * l1)
    l2b_cap = max(0.0, l2b - l2_cap - L2B_CAP_FACTOR * (l1 + l2a))
    # Step 2: unadjusted excess HQLA amount (§249.21(c)).
    unadj = l2_cap + l2b_cap
    # Step 3: the same two tests on the adjusted amounts (§249.21(h), (i)) giving the adjusted excess (§249.21(g)).
    al2_cap = max(0.0, al2a + al2b - L2_CAP_FACTOR * al1)
    al2b_cap = max(0.0, al2b - al2_cap - L2B_CAP_FACTOR * (al1 + al2a))
    adj = al2_cap + al2b_cap
    # Step 4: deduct the greater of the two (§249.21(a)(4)).
    excess = max(unadj, adj)
    binding = "none" if excess <= 0 else ("adjusted" if adj > unadj else "unadjusted")
    return {
        "l2_cap_excess": l2_cap, "l2b_cap_excess": l2b_cap, "unadjusted_excess": unadj,
        "adj_l2_cap_excess": al2_cap, "adj_l2b_cap_excess": al2b_cap, "adjusted_excess": adj,
        "excess_deducted": excess, "binding_excess": binding, "hqla": l1 + l2a + l2b - excess,
    }


# Fallback outflow rate for foreign central bank borrowing when no jurisdiction
# rate is configured (Decision D-54): the §249.32(j)(1) secured funding rate for
# the collateral's HQLA level (0% Level 1, 15% Level 2A, 50% Level 2B, 100%
# non-HQLA), read from ``reference/regulatory_parameters.csv``.
_REUSE_FALLBACK = {"L1": _P("lcr_foreign_cb_fallback_level1"), "L2A": _P("lcr_foreign_cb_fallback_level2a"), "L2B": _P("lcr_foreign_cb_fallback_level2b")}
_REUSE_FALLBACK_NON_HQLA = _P("lcr_foreign_cb_fallback_non_hqla")


def _resolve_foreign_cb(m: pd.DataFrame, options: LcrOptions, findings: list[Finding]) -> pd.DataFrame:
    """§249.32(k) rows (factor blank in the CSV): configured jurisdiction rate, else the §249.32(j) rate.

    Why: §249.32(k) uses the foreign jurisdiction's own LCR rate, which the Fed
    mapping cannot know, so App VI leaves the factor blank (Decision D-54).
    Each fallback adds an "assumption" finding so it is visible to a reviewer.
    """
    miss = m["factor"].isna() & (m["component"] == "OUTFLOW")
    if not miss.any():
        return m
    m = m.copy()
    for i in m.index[miss]:
        sp = m.at[i, "sub_product"]
        if sp in options.foreign_central_bank_rates:
            rate, how = float(options.foreign_central_bank_rates[sp]), "configured jurisdiction rate"
        else:
            cc = m.at[i, "collateral_class"]
            lvl = next((k for k in HQLA_LEVELS if cc in rules.COLLATERAL_SETS[k]), None)
            rate, how = _REUSE_FALLBACK.get(lvl, _REUSE_FALLBACK_NON_HQLA), "no jurisdiction rate configured: §249.32(j)(1) rate for the collateral"
            findings.append(Finding("assumption", "FOREIGN_CB_RATE_FALLBACK", f"{m.at[i, 'record_id']} ({sp}): {how} = {rate:.0%}", float(m.at[i, "amount"]), "§249.32(k)"))
        m.at[i, "factor"] = rate
        m.at[i, "weighted_amount"] = rate * m.at[i, "amount"]
    return m


# ===================================================================== engine
def _keep_internal_rules() -> tuple[str, ...]:
    """Ids of LCR rules that deliberately match Internal = Y records, so the intragroup exclusion spares them."""
    out = []
    for r in rules.load_rules("LCR"):
        for c in r.conditions:
            if c.column == "internal" and c.include is not None and "Y" in c.include:
                out.append(r.rule_id)
    return tuple(out)


def compute_lcr(
    snapshot: Mapping[str, pd.DataFrame],
    firm: FirmConfig,
    evaluation: rules.EvaluationResult | None = None,
    options: LcrOptions = LcrOptions(),
    as_of: str | dt.date | None = None,
) -> LcrResult:
    """Compute the LCR of one snapshot. ``evaluation`` may be passed to share one rule evaluation with NSFR/STWF.

    Inputs:
        snapshot: dictionary of table name -> DataFrame for one as-of date.
        firm: the firm configuration (``config/firm.yaml``), which supplies the
            OAP, the reserve balance requirement and the calculation frequency.
        evaluation: an existing rule evaluation, to avoid matching twice.
        options: engine switches (``LcrOptions``); defaults follow the rule text.
        as_of: the calculation date; defaults to the firm's as-of date.
    Output: an ``LcrResult``.

    Worked example of the TNCO steps (USD mn): outflows 100, inflows 90,
    add-on 5, OAP 85%. Inflow cap: min(90, 0.75 x 100) = 75. Net = 100 - 75 +
    5 = 30. TNCO = 0.85 x 30 = 25.5. With HQLA of 30 the LCR is 30 / 25.5 = 117.6%.
    """
    findings: list[Finding] = []
    # Step 0: match every record to its App VI rule (unless done already).
    ctx = rules.RuleContext.from_config(firm)
    if evaluation is None:
        evaluation = rules.evaluate(snapshot, ctx, ["LCR"], supplementary=True)
    if not any(r.source == "SUPPLEMENTARY" for r in evaluation.rules.get("LCR", ())):
        raise ValueError("compute_lcr needs an evaluation with supplementary=True (supplementary_rules.csv)")
    as_of_s = str(as_of) if as_of is not None else str(firm.as_of_date)
    all_m = evaluation.matches
    # Keep LCR matches only, and only "active" ones (a match that lost a
    # precedence contest is kept for audit but inactive, Decision D-34).
    # ``.copy()`` makes an independent table so later edits do not touch the original.
    m = all_m[(all_m["framework"] == "LCR") & all_m["active"]].copy()

    # Step 1: global exclusions. Intragroup transactions between consolidated
    # entities are out (§249.32(m), §249.33(i), Decision D-42); CFRFF (§249.34)
    # is already excluded by the rule filters.
    ig = intragroup_mask(m, firm, _keep_internal_rules())
    if ig.any():
        findings.append(Finding("info", "INTRAGROUP_EXCLUDED", f"{int(ig.sum())} match rows between consolidated entities excluded", float(m.loc[ig, "amount"].sum()), "§249.32(m); §249.33(i)"))
        m = m[~ig]
    # Step 2: a matched record with no amount cannot be weighted: exclude it with an error finding.
    miss = m["amount_missing"].astype(bool)
    if miss.any():
        # Reading tip: f"..." is an f-string (text with values inserted where {braces} appear).
        findings.append(Finding("error", "AMOUNT_MISSING", f"{int(miss.sum())} matched records have no amount in the rule's amount field; excluded: {sorted(m.loc[miss, 'record_id'])[:10]}", None, ""))
        m = m[~miss]
    # Step 3: fill the blank §249.32(k) rates, then convert amounts to USD
    # (fixed synthetic FX rates, Decision D-41).
    m = _resolve_foreign_cb(m, options, findings)
    m = add_usd(m, ("amount", "weighted_amount", "unsecured_excess"))

    # Step 4: attach each rule's cite and description to its matched records.
    # Reading tip: ``{r.rule_id: r for r in ...}`` is a dictionary comprehension
    # (builds a lookup table in one line); ``lambda x: ...`` is a small unnamed
    # function, here "given a rule id, return that rule's cite".
    rule_index = {r.rule_id: r for r in evaluation.rules["LCR"]}
    m["cfr_cite"] = m["rule_id"].map(lambda x: rule_index[x].cite)
    m["description"] = m["rule_id"].map(lambda x: rule_index[x].description)
    m["line_id"] = m["rule_id"]
    # Step 4b: coverage-gap fallbacks (register Q-022, Decision D-146). A few
    # record types reach no Appendix VI row; supplementary rows tagged
    # "FALLBACK=" in their notes weight them at the rate counsel read from the
    # rule text. They are weighted, never silently dropped, and flagged so a
    # reviewer sees that a fallback, not a Fed row, carried them.
    fallback_ids = {r.rule_id for r in evaluation.rules["LCR"] if "FALLBACK=" in (r.notes or "")}
    fb = m["rule_id"].isin(fallback_ids)
    if fb.any():
        findings.append(Finding("warning", "COVERAGE_GAP_FALLBACK", f"{int(fb.sum())} records reach no App VI row and are weighted by a coverage-gap fallback "
                                f"(D-146): {sorted(set(m.loc[fb, 'rule_id']))}", float(m.loc[fb, "amount_usd"].sum()), "App VI; supplementary_rules.csv"))

    # Step 5: unsecured excess of under-collateralised secured transactions
    # (spec 02 §15.4, Decision D-44). Secured rules weight MIN(Maturity Amount,
    # Collateral Value); each record whose maturity amount exceeds its collateral
    # gets an extra line for the difference at the unsecured rate.
    xs_rows = []
    sec = m[(m["amount_field"].str.startswith("MIN(")) & (m["unsecured_excess_usd"] > 0) & m["component"].isin(["OUTFLOW", "INFLOW"])]
    if not sec.empty:
        if options.route_unsecured_excess:
            # Row by row here (``iterrows``) because each record needs its own routing decision;
            # the number of such records is small.
            for _, r in sec.iterrows():
                rt = route_unsecured_excess(r["component"], r["table"], r["product"], r["counterparty"], r["insured"])
                # Copy the original match row and overwrite the fields that differ: a new line id
                # "<rule>+XS-..", source ENGINE (not a Fed row), the routed cite and rate, the excess amount.
                d = r.to_dict()
                d.update(line_id=f"{r['rule_id']}+{rt.line_suffix}", rule_id=f"{r['rule_id']}+{rt.line_suffix}", source="ENGINE",
                         cfr_cite=f"{rt.cite} [unsecured excess of {rule_index[r['rule_id']].cite}]", description=rt.description,
                         amount=r["unsecured_excess"], amount_usd=r["unsecured_excess_usd"], factor=rt.rate,
                         weighted_amount=rt.rate * r["unsecured_excess"], weighted_amount_usd=rt.rate * r["unsecured_excess_usd"], mma=rt.mma,
                         amount_field="Maturity Amount - Collateral Value")
                xs_rows.append(d)
            findings.append(Finding("assumption", "UNSECURED_EXCESS_ROUTED", f"{len(xs_rows)} under-collateralised secured transactions: uncovered part routed by counterparty (D-44)", float(sec["unsecured_excess_usd"].sum()), "§249.32(h); §249.33(c)-(d); App VI"))
        else:
            findings.append(Finding("warning", "UNSECURED_EXCESS_NOT_ROUTED", "routing switched off: uncovered part of secured transactions carries no outflow/inflow", float(sec["unsecured_excess_usd"].sum()), "App VI"))
    if xs_rows:
        m = pd.concat([m, pd.DataFrame(xs_rows)], ignore_index=True)

    # Step 6: the record table (one row per record and rule), with the
    # paragraph and the add-on day of each flow (§249.30(b)).
    m["paragraph"] = m["cfr_cite"].map(paragraph)
    m["mma_day"] = np.nan
    flows = m["component"].isin(["OUTFLOW", "INFLOW"])
    if flows.any():
        m.loc[flows, "mma_day"] = maturity_days(m.loc[flows])
    m["weighted_usd"] = m["weighted_amount_usd"]
    m["amount_usd"] = m["amount_usd"].astype(float)
    rec_cols = ["line_id", "source", "component", "cfr_cite", "paragraph", "table", "record_id", "product", "sub_product", "counterparty",
                "collateral_class", "maturity_bucket", "effective_maturity_bucket", "insured", "currency", "fx_rate", "amount_field",
                "amount", "amount_usd", "factor", "weighted_usd", "mma", "mma_day"]
    records = m[rec_cols].rename(columns={"factor": "rate"}).reset_index(drop=True)
    # INFO rows come from supplementary_rules.csv: records explained as "not an
    # LCR item" (Decision D-50). They are set aside, not scored.
    info = records[records["component"] == "INFO"]
    records = records[records["component"] != "INFO"]

    # Step 7: lines, one per rule or routed excess line: count of records,
    # gross amount and weighted amount. ``dropna=False`` keeps groups whose
    # paragraph is blank instead of silently dropping them.
    lines = records.groupby(["line_id", "source", "component", "cfr_cite", "paragraph"], as_index=False, dropna=False).agg(
        rate=("rate", "first"), n_records=("record_id", "size"), amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"))
    desc = {**{k: v.description for k, v in rule_index.items()}, **{x["line_id"]: x["description"] for x in xs_rows}}
    lines["description"] = lines["line_id"].map(desc)
    lines["in_mma_scope"] = [mma_in_scope(c, comp) if comp in ("OUTFLOW", "INFLOW") else False for c, comp in zip(lines["cfr_cite"], lines["component"])]

    # Step 8: HQLA (§249.21).
    # Two small helper functions defined inside this function (they can see ``records``).
    def comp_sum(c: str, col: str = "weighted_usd") -> float:
        """Sum of one column (default: weighted USD) over the records of one component."""
        return float(records.loc[records["component"] == c, col].sum())

    def fair(c: str) -> float:
        """Fair value of one HQLA level before haircuts; the sign of the rate keeps subtractive items negative."""
        r = records[records["component"] == c]
        return float((r["amount_usd"] * np.sign(r["rate"])).sum())

    # Step 8a: Level 1 amount, net of the Regulation D reserve balance
    # requirement, §249.21(b)(1). The requirement comes from
    # ``config/firm.yaml`` (reserve_balance_requirement_mn) and is deducted only
    # when I.A.3 is supplied gross: FR 2052a I.A.3 is already net of it (D-144).
    rbr = float(firm.reserve_balance_deduction_mn)
    l1 = comp_sum("HQLA_L1") - rbr
    # Step 8b: Level 2A and 2B amounts after the 15% / 50% haircuts carried by
    # the App VI rates, §249.21(b)(2)-(3).
    l2a, l2b = comp_sum("HQLA_L2A"), comp_sum("HQLA_L2B")
    # Step 8c: unwind adjustments for secured transactions maturing within 30
    # days, §249.21(f) (App VI tables 7-9; derivatives not unwound, Decision D-47).
    u1, u2a, u2b = comp_sum("HQLA_ADJ_L1"), comp_sum("HQLA_ADJ_L2A"), comp_sum("HQLA_ADJ_L2B")
    # Step 8d: caps and the HQLA amount, §249.21(a), (c)-(e), (g)-(i).
    caps = hqla_amount(l1, l2a, l2b, l1 + u1, l2a + u2a, l2b + u2b)
    # ``**caps`` copies every key/value pair of ``caps`` into this dictionary.
    hqla = {"L1_fair_value": fair("HQLA_L1"), "reserve_balance_requirement": rbr, "L1": l1, "L2A_fair_value": fair("HQLA_L2A"), "L2A": l2a,
            "L2B_fair_value": fair("HQLA_L2B"), "L2B": l2b, "unwind_L1": u1, "unwind_L2A": u2a, "unwind_L2B": u2b,
            "adj_L1": l1 + u1, "adj_L2A": l2a + u2a, "adj_L2B": l2b + u2b, **caps}
    if firm.reserve_balance_requirement_mn > 0 and rbr == 0:
        findings.append(Finding("info", "RESERVE_REQUIREMENT_IN_IA3", f"reserve balance requirement {firm.reserve_balance_requirement_mn:,.1f} not deducted again: "
                                "FR 2052a I.A.3 is reported net of it (D-144)", firm.reserve_balance_requirement_mn, "§249.21(b)(1), (f)(1); FR 2052a I.A.3"))
    if rbr > 0:
        findings.append(Finding("info", "RESERVE_REQUIREMENT_DEDUCTED", f"reserve balance requirement {rbr:,.1f} deducted from level 1 and adjusted level 1", rbr, "§249.21(b)(1), (f)(1)"))
    findings.append(Finding("assumption", "UNWIND_NO_DERIVATIVES", "§249.21(f) unwind covers secured funding/lending and asset exchanges via App VI tables 7-9; "
                            "collateralised derivative transactions are not unwound (no App VI table; S.DC carries no maturity to test 'matures within 30 days')", None, "§249.21(f); spec 02 §15.3"))

    # Step 9: total outflows (§249.32) and total inflows (§249.33), weighted.
    out = comp_sum("OUTFLOW")
    inn = comp_sum("INFLOW")
    # Step 10: inflow cap, §249.30(a)(2): inflows count up to 75% of outflows.
    # Example: outflows 100, inflows 90 -> capped inflows = min(90, 75) = 75.
    capped = min(inn, INFLOW_CAP * out)
    # Step 11: maturity mismatch add-on, §249.30(b) (Decision D-49).
    addon, mma_tab = maturity_mismatch(records)
    # Step 12: outflow adjustment percentage, §249.30(c) Table 1. It is derived
    # in config.py from the category and average wSTWF in ``config/firm.yaml``
    # (Decision D-53); None means the firm is not subject to the LCR.
    oap = firm.lcr_outflow_adjustment_pct
    regulatory = oap is not None
    oap_cite = "§249.30(c) Table 1"
    # Not subject (§249.1(b)(1)(i)(E)): compute an internal LCR-equivalent at
    # 100% so monitoring still works, and flag it (Decision D-45).
    if not regulatory:
        oap, oap_cite = 1.0, "not subject (§249.1(b)(1)(i)(E)); internal LCR-equivalent at 100% (D-45)"
        findings.append(Finding("info", "NOT_SUBJECT", "firm is not subject to the LCR; ratio reported as an internal LCR-equivalent with OAP 100%", None, "§249.1(b)(1)(i)(E)"))
    # Step 12b: a change in the OAP is phased in (§249.30(d), Decision D-147):
    # the applied OAP stays at the prior percentage until the date in
    # ``adjustment_transition_until``. The fully phased figure is kept beside it.
    oap_full = firm.adjustment_pct_fully_phased if regulatory else oap
    until = firm.adjustment_transition_until
    if regulatory and until is not None:
        sub = "(1)" if oap_full > oap else "(2)"
        oap_cite = f"§249.30(d){sub} transition: prior {oap:.0%} applies until {until.isoformat()} (Table 1 now {oap_full:.0%}; D-147)"
        findings.append(Finding("info", "ADJUSTMENT_TRANSITION", f"OAP {oap:.0%} applied until {until.isoformat()}; fully phased Table 1 OAP {oap_full:.0%}", oap_full, f"§249.30(d){sub}"))
    # Step 13: TNCO = OAP x (outflows - capped inflows + add-on), §249.30(a).
    net = out - capped + addon
    tnco = oap * net
    tnco_full = oap_full * net
    # Step 14: LCR = HQLA amount / TNCO. Undefined (None) if TNCO is not positive.
    # Reading tip: ``a if condition else b`` is a one-line if/else.
    ratio = hqla["hqla"] / tnco if tnco > 0 else None
    if tnco <= 0:
        findings.append(Finding("warning", "TNCO_NOT_POSITIVE", f"total net cash outflow {tnco:,.2f} <= 0: ratio undefined", tnco, "§249.30(a)"))
    # Step 15: is a calculation required today? Firms calculating monthly
    # (``lcr_calculation_frequency`` from config.py) need one only on the last
    # business day of the month; the engine still computes daily for monitoring.
    calc_required = True
    if firm.lcr_calculation_frequency == "month_end":
        d = dt.date.fromisoformat(as_of_s)
        calc_required = bizdays.is_month_end_business_day(d)
    # Step 16: completeness controls. Every in-scope record must be scored or
    # explained (Decision D-35, D-50), and no record may be both INFO and scored.
    cov = rules.coverage_report(evaluation, "LCR")
    unexpl = cov[cov["reason"].isin(rules.UNEXPLAINED_REASONS)] if not cov.empty else cov
    if not unexpl.empty:
        findings.append(Finding("warning", "UNEXPLAINED_RECORDS", f"{int(unexpl['n_records'].sum())} in-scope records match no rule: {sorted(set(unexpl['product']))}", float(unexpl["amount"].sum()), "spec 02 §15.16"))
    conflict = set(info["record_id"]) & set(records.loc[records["source"] != "ENGINE", "record_id"])
    if conflict:
        findings.append(Finding("error", "INFO_RULE_CONFLICT", f"records matched by both an INFO rule and a scored rule: {sorted(conflict)[:10]}", None, "supplementary_rules.csv"))
    return LcrResult(
        as_of=as_of_s, firm=firm.name, regulatory=regulatory, oap=float(oap), oap_cite=oap_cite, hqla=hqla, outflows=out, inflows=inn,
        inflows_capped=capped, inflow_cap_binding=inn > INFLOW_CAP * out, addon=addon, net_before_oap=net, tnco=tnco, ratio=ratio,
        lines=lines, records=records.reset_index(drop=True), mma_table=mma_tab, findings=findings, coverage=cov, calculation_required=calc_required,
        oap_fully_phased=float(oap_full), ratio_fully_phased=hqla["hqla"] / tnco_full if tnco_full > 0 else None,
    )
