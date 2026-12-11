"""Liquidity coverage ratio (12 CFR part 249 subparts B-D) from one FR 2052a snapshot.

The engine reuses the mapping-rule evaluator (:mod:`liquidity_ews.rules`, App VI
rows plus ``supplementary_rules.csv``) for the record-level weights and then
assembles the ratio exactly as the rule text does:

1. **HQLA** (§249.21). Level amounts from the ``HQLA_L1/L2A/L2B`` rows (haircuts
   embedded in the rates: 100% / 85% / 50%, §249.21(b)); the Regulation D
   reserve balance requirement is deducted from level 1 and adjusted level 1
   (§249.21(b)(1), (f)(1)). Adjusted amounts add the App VI unwind rows
   ``HQLA_ADJ_*`` (§249.21(f), spec 02 §3.4). Level 2 cap excess and level 2B
   cap excess for the unadjusted and adjusted amounts (§249.21(c)-(e), (g)-(i)),
   with the rule's own constants 0.6667 and 0.1765. HQLA = L1 + L2A + L2B -
   max(unadjusted excess, adjusted excess) (§249.21(a)).
2. **Outflows / inflows** by rule line (§249.32, §249.33). Secured rows weight
   ``MIN(Maturity Amount, Collateral Value)``; the uncovered remainder of an
   under-collateralised transaction is routed to the unsecured category of its
   counterparty (:func:`route_unsecured_excess`, spec 02 §15.4, D-44).
3. **Inflow cap**: inflows counted are min(inflows, 75% x outflows) (§249.30(a)(2)).
4. **Maturity mismatch add-on** (§249.30(b), spec 02 §10): daily net cumulative
   maturity outflow over days 1..30 for the in-scope categories, open
   maturities per §249.30(b)(3)/§249.31(a)(4), later-of maturity for re-used
   collateral per §249.31(a)(3); add-on = max(0, peak) - max(0, day 30).
5. **Outflow adjustment percentage** (§249.30(c)) multiplies outflows - capped
   inflows + add-on (§249.30(a)). A firm that is not subject (§249.1(b)(1)(i)(E))
   gets an internal "LCR-equivalent" at 100% (D-45) with ``regulatory=False``.

Every output line carries its rule id and CFR cite; nothing is dropped without
a :class:`~liquidity_ews.common.Finding`.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Mapping

import numpy as np
import pandas as pd

from . import bizdays, buckets, rules
from .common import FSE, NFWE, RETAIL, Finding, add_usd, counterparty_group, findings_frame, intragroup_mask
from .config import FirmConfig

#: §249.21(d)-(e), (h)-(i): constants exactly as written in the rule (spec 02 §3.3).
L2_CAP_FACTOR = 0.6667
L2B_CAP_FACTOR = 0.1765
#: §249.30(a)(2)(ii)
INFLOW_CAP = 0.75
HQLA_LEVELS = ("L1", "L2A", "L2B")
HAIRCUT_FACTOR = {"L1": 1.0, "L2A": 0.85, "L2B": 0.50}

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
_PARA = re.compile(r"(§249\.3[23]\([a-z]\))")
#: Outflow / inflow paragraphs in scope of the add-on, §249.30(b)(1).
MMA_OUTFLOW_PARAGRAPHS = ("§249.32(g)", "§249.32(h)(1)", "§249.32(h)(2)", "§249.32(h)(5)", "§249.32(j)", "§249.32(k)", "§249.32(l)")
MMA_INFLOW_PARAGRAPHS = ("§249.33(c)", "§249.33(d)", "§249.33(e)", "§249.33(f)")
#: §249.31(a)(3): secured lending (f)(1)(iii)-(vii) and asset exchanges (f)(2)(ii)-(x).
_REUSED_COLLATERAL = re.compile(r"§249\.33\(f\)\(1\)\((?:iii|iv|v|vi|vii)\)|§249\.33\(f\)\(2\)\((?:ii|iii|iv|v|vi|vii|viii|ix|x)\)")


def paragraph(cite: str) -> str:
    m = _PARA.search(cite or "")
    return m.group(1) if m else ""


def mma_in_scope(cite: str, component: str) -> bool:
    """§249.30(b)(1): is a cite inside the add-on categories? (first cite of a compound cite counts)."""
    first = (cite or "").split(";")[0].strip()
    paras = MMA_OUTFLOW_PARAGRAPHS if component == "OUTFLOW" else MMA_INFLOW_PARAGRAPHS
    return any(first.startswith(p) for p in paras)


def check_mma_tags() -> list[str]:
    """Consistency of the CSV ``MMA=`` tags with §249.30(b)(1); returns problems (empty = consistent)."""
    out = []
    for r in rules.load_rules("LCR") + rules.load_supplementary_rules("LCR"):
        if r.component not in ("OUTFLOW", "INFLOW"):
            continue
        tagged = r.mma != "N"
        if tagged != mma_in_scope(r.cite, r.component):
            out.append(f"{r.rule_id} {r.cite}: MMA tag {r.mma} vs rule scope {mma_in_scope(r.cite, r.component)}")
    return out


# ===================================================================== unsecured excess routing
@dataclass(frozen=True)
class ExcessRoute:
    line_suffix: str
    cite: str
    rate: float
    mma: str  # N | Y_OPEN_DAY1 | Y_OPEN_EXCLUDED
    description: str


def route_unsecured_excess(component: str, table: str, product: str, counterparty: object, insured: object) -> ExcessRoute:
    """Unsecured category for the part of a secured transaction not covered by collateral (spec 02 §15.4, D-44).

    App VI: "to the extent the Collateral Value is less than the Maturity Amount,
    treat the difference as unsecured wholesale funding (§249.32(h)) / lending
    (§249.33(d))". The routing below applies the rule's own categories by
    counterparty; the open-maturity treatment follows §249.31(a)(4) /
    §249.30(b)(3) for the category the excess lands in.
    """
    g = counterparty_group(counterparty)
    if component == "OUTFLOW":
        if table == "O.D" and product in ("O.D.4", "O.D.7") and g != "RETAIL":
            if insured == "FDIC" and product == "O.D.4":
                return ExcessRoute("XS-H3", "§249.32(h)(3)", 0.05, "N", "unsecured excess of collateralised operational deposit, fully insured")
            return ExcessRoute("XS-H4", "§249.32(h)(4)", 0.25, "N", "unsecured excess of collateralised operational deposit")
        if g == "RETAIL":
            if table == "O.D":
                return ExcessRoute("XS-A2", "§249.32(a)(2)", 0.10, "N", "unsecured excess of collateralised retail deposit (other retail deposit)")
            return ExcessRoute("XS-A5", "§249.32(a)(5)", 0.40, "N", "unsecured excess of retail secured funding (other retail funding)")
        if g == "FSE":
            return ExcessRoute("XS-H2", "§249.32(h)(2)", 1.00, "Y_OPEN_DAY1", "unsecured excess, financial sector counterparty")
        if g in ("NFWE", "CENTRAL_BANK"):
            if table == "O.D" and insured == "FDIC":
                return ExcessRoute("XS-H1I", "§249.32(h)(1)(i)", 0.20, "Y_OPEN_EXCLUDED", "unsecured excess, non-financial wholesale, fully insured deposit")
            return ExcessRoute("XS-H1II", "§249.32(h)(1)(ii)(A)", 0.40, "Y_OPEN_EXCLUDED", "unsecured excess, non-financial wholesale, not fully insured")
        return ExcessRoute("XS-H5", "§249.32(h)(5)", 1.00, "Y_OPEN_DAY1", "unsecured excess, counterparty not reported")
    if component == "INFLOW":
        if g == "RETAIL":
            return ExcessRoute("XS-C", "§249.33(c)", 0.50, "Y_OPEN_EXCLUDED", "unsecured excess of secured lending to retail")
        if g in ("FSE", "CENTRAL_BANK"):
            return ExcessRoute("XS-D1", "§249.33(d)(1)", 1.00, "Y_OPEN_DAY1", "unsecured excess of secured lending to financial sector / central bank")
        if g == "NFWE":
            if product == "I.S.7":
                return ExcessRoute("XS-D2R", "§249.33(d)(2) proviso", 0.0, "N", "unsecured excess on a revolving facility: existing loan not an inflow")
            return ExcessRoute("XS-D2", "§249.33(d)(2)", 0.50, "Y_OPEN_DAY1", "unsecured excess of secured lending to non-financial wholesale")
        return ExcessRoute("XS-H", "§249.33(h)", 0.0, "N", "unsecured excess, counterparty not reported: other inflow at 0%")
    raise ValueError(component)


# ===================================================================== options and result
@dataclass(frozen=True)
class LcrOptions:
    """Engine switches. Defaults follow the rule text; every non-default is reported."""

    #: Route the uncovered part of under-collateralised secured transactions (spec 02 §15.4).
    route_unsecured_excess: bool = True
    #: §249.32(k): outflow rate per foreign central bank sub-product (the jurisdiction's own LCR rate).
    foreign_central_bank_rates: Mapping[str, float] = field(default_factory=dict)


@dataclass
class LcrResult:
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

    # ------------------------------------------------------------------
    def by_category(self) -> pd.DataFrame:
        """Outflows and inflows by §249.32 / §249.33 paragraph (weighted, USD mn)."""
        ln = self.lines[self.lines["component"].isin(["OUTFLOW", "INFLOW"])]
        g = ln.groupby(["component", "paragraph"], as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("n_records", "sum"))
        g["label"] = g["paragraph"].map(PARAGRAPH_LABELS).fillna("")
        return g.sort_values(["component", "paragraph"], ascending=[False, True]).reset_index(drop=True)

    def summary(self) -> dict[str, object]:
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
            "tnco": self.tnco, "lcr": self.ratio, "n_findings": len(self.findings),
            "unexplained_records": int(self.coverage.loc[self.coverage["reason"].isin(rules.UNEXPLAINED_REASONS), "n_records"].sum()) if not self.coverage.empty else 0,
        }

    def hqla_table(self) -> pd.DataFrame:
        h = self.hqla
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
        return pd.DataFrame([{"item": k, "description": d, "cite": c, "value_usd": h[k]} for k, d, c in rows])

    def frames(self) -> dict[str, pd.DataFrame]:
        """Intermediate tables for the step-4 workbook."""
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
    """Day number for Day 1..Day 60 buckets, 0 for Open, NaN otherwise (incl. NULL)."""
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
    """
    day = _bucket_day(rec["maturity_bucket"])
    tag = rec["mma"].to_numpy()
    # §249.31(a)(4) gives day 1 only to open transactions that are *not operational deposits*; the App VI
    # (j)(1) rows that include O.D.4 / O.D.7 carry the generic open->day-1 tag, so the engine overrides it (D-46).
    operational = rec["product"].isin(OPERATIONAL_DEPOSIT_PIDS).to_numpy() if "product" in rec.columns else np.zeros(len(rec), bool)
    open_day1 = (tag == "Y_OPEN_DAY1") & ~operational
    out = np.where(day == 0, np.where(open_day1, 1.0, np.nan), day)
    out = np.where(np.isin(tag, ["Y_OPEN_DAY1", "Y_OPEN_EXCLUDED"]), out, np.nan)
    own_cite = rec["cfr_cite"].astype(str).str.split(" [", regex=False).str[0]
    reused = own_cite.str.contains(_REUSED_COLLATERAL).to_numpy() & (rec["component"] == "INFLOW").to_numpy()
    if "effective_maturity_bucket" in rec.columns and reused.any():
        emb = rec["effective_maturity_bucket"]
        eff = _bucket_day(emb)
        eff = np.where(eff == 0, 1.0, eff)  # an open onward pledge matures on day 1 (§249.31(a)(4))
        out = np.where(reused & ~np.isnan(eff) & ~np.isnan(out), np.maximum(out, eff), out)
        out = np.where(reused & _beyond_30(emb), np.nan, out)
    out = np.where(out > 30, np.nan, out)
    return out


def maturity_mismatch(records: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    """§249.30(b): add-on and the day-by-day table (uncapped inflows, before the OAP)."""
    r = records[records["mma_day"].notna()]
    days = np.arange(1, 31)
    out_d = r[r["component"] == "OUTFLOW"].groupby("mma_day")["weighted_usd"].sum().reindex(days.astype(float), fill_value=0.0).to_numpy()
    in_d = r[r["component"] == "INFLOW"].groupby("mma_day")["weighted_usd"].sum().reindex(days.astype(float), fill_value=0.0).to_numpy()
    cum_out, cum_in = np.cumsum(out_d), np.cumsum(in_d)
    ncmo = cum_out - cum_in
    peak = float(ncmo.max())
    addon = max(0.0, peak) - max(0.0, float(ncmo[-1]))
    tab = pd.DataFrame({"day": days, "outflow_day": out_d, "inflow_day": in_d, "cum_outflow": cum_out, "cum_inflow": cum_in, "net_cumulative_outflow": ncmo})
    tab["is_peak"] = tab["net_cumulative_outflow"] == peak
    return addon, tab


def hqla_amount(l1: float, l2a: float, l2b: float, al1: float, al2a: float, al2b: float) -> dict[str, float]:
    """§249.21(a), (c)-(e), (g)-(i) on already haircut level amounts."""
    l2_cap = max(0.0, l2a + l2b - L2_CAP_FACTOR * l1)
    l2b_cap = max(0.0, l2b - l2_cap - L2B_CAP_FACTOR * (l1 + l2a))
    unadj = l2_cap + l2b_cap
    al2_cap = max(0.0, al2a + al2b - L2_CAP_FACTOR * al1)
    al2b_cap = max(0.0, al2b - al2_cap - L2B_CAP_FACTOR * (al1 + al2a))
    adj = al2_cap + al2b_cap
    excess = max(unadj, adj)
    binding = "none" if excess <= 0 else ("adjusted" if adj > unadj else "unadjusted")
    return {
        "l2_cap_excess": l2_cap, "l2b_cap_excess": l2b_cap, "unadjusted_excess": unadj,
        "adj_l2_cap_excess": al2_cap, "adj_l2b_cap_excess": al2b_cap, "adjusted_excess": adj,
        "excess_deducted": excess, "binding_excess": binding, "hqla": l1 + l2a + l2b - excess,
    }


_REUSE_FALLBACK = {"L1": 0.0, "L2A": 0.15, "L2B": 0.50}


def _resolve_foreign_cb(m: pd.DataFrame, options: LcrOptions, findings: list[Finding]) -> pd.DataFrame:
    """§249.32(k) rows (factor blank in the CSV): configured jurisdiction rate, else the §249.32(j) rate."""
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
            rate, how = _REUSE_FALLBACK.get(lvl, 1.0), "no jurisdiction rate configured: §249.32(j)(1) rate for the collateral"
            findings.append(Finding("assumption", "FOREIGN_CB_RATE_FALLBACK", f"{m.at[i, 'record_id']} ({sp}): {how} = {rate:.0%}", float(m.at[i, "amount"]), "§249.32(k)"))
        m.at[i, "factor"] = rate
        m.at[i, "weighted_amount"] = rate * m.at[i, "amount"]
    return m


# ===================================================================== engine
def _keep_internal_rules() -> tuple[str, ...]:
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
    """Compute the LCR of one snapshot. ``evaluation`` may be passed to share one rule evaluation with NSFR/STWF."""
    findings: list[Finding] = []
    ctx = rules.RuleContext.from_config(firm)
    if evaluation is None:
        evaluation = rules.evaluate(snapshot, ctx, ["LCR"], supplementary=True)
    if not any(r.source == "SUPPLEMENTARY" for r in evaluation.rules.get("LCR", ())):
        raise ValueError("compute_lcr needs an evaluation with supplementary=True (supplementary_rules.csv)")
    as_of_s = str(as_of) if as_of is not None else str(firm.as_of_date)
    all_m = evaluation.matches
    m = all_m[(all_m["framework"] == "LCR") & all_m["active"]].copy()

    # --- global exclusions (§249.32(m), §249.33(i)); CFRFF (§249.34) is in the rule filters
    ig = intragroup_mask(m, firm, _keep_internal_rules())
    if ig.any():
        findings.append(Finding("info", "INTRAGROUP_EXCLUDED", f"{int(ig.sum())} match rows between consolidated entities excluded", float(m.loc[ig, "amount"].sum()), "§249.32(m); §249.33(i)"))
        m = m[~ig]
    miss = m["amount_missing"].astype(bool)
    if miss.any():
        findings.append(Finding("error", "AMOUNT_MISSING", f"{int(miss.sum())} matched records have no amount in the rule's amount field; excluded: {sorted(m.loc[miss, 'record_id'])[:10]}", None, ""))
        m = m[~miss]
    m = _resolve_foreign_cb(m, options, findings)
    m = add_usd(m, ("amount", "weighted_amount", "unsecured_excess"))

    rule_index = {r.rule_id: r for r in evaluation.rules["LCR"]}
    m["cfr_cite"] = m["rule_id"].map(lambda x: rule_index[x].cite)
    m["description"] = m["rule_id"].map(lambda x: rule_index[x].description)
    m["line_id"] = m["rule_id"]

    # --- unsecured excess of under-collateralised secured transactions (spec 02 §15.4)
    xs_rows = []
    sec = m[(m["amount_field"].str.startswith("MIN(")) & (m["unsecured_excess_usd"] > 0) & m["component"].isin(["OUTFLOW", "INFLOW"])]
    if not sec.empty:
        if options.route_unsecured_excess:
            for _, r in sec.iterrows():
                rt = route_unsecured_excess(r["component"], r["table"], r["product"], r["counterparty"], r["insured"])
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

    # --- record table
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
    info = records[records["component"] == "INFO"]
    records = records[records["component"] != "INFO"]

    # --- lines (one per rule / routed line)
    lines = records.groupby(["line_id", "source", "component", "cfr_cite", "paragraph"], as_index=False, dropna=False).agg(
        rate=("rate", "first"), n_records=("record_id", "size"), amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"))
    desc = {**{k: v.description for k, v in rule_index.items()}, **{x["line_id"]: x["description"] for x in xs_rows}}
    lines["description"] = lines["line_id"].map(desc)
    lines["in_mma_scope"] = [mma_in_scope(c, comp) if comp in ("OUTFLOW", "INFLOW") else False for c, comp in zip(lines["cfr_cite"], lines["component"])]

    # --- HQLA
    def comp_sum(c: str, col: str = "weighted_usd") -> float:
        return float(records.loc[records["component"] == c, col].sum())

    def fair(c: str) -> float:
        r = records[records["component"] == c]
        return float((r["amount_usd"] * np.sign(r["rate"])).sum())

    rbr = float(firm.reserve_balance_requirement_mn)
    l1 = comp_sum("HQLA_L1") - rbr
    l2a, l2b = comp_sum("HQLA_L2A"), comp_sum("HQLA_L2B")
    u1, u2a, u2b = comp_sum("HQLA_ADJ_L1"), comp_sum("HQLA_ADJ_L2A"), comp_sum("HQLA_ADJ_L2B")
    caps = hqla_amount(l1, l2a, l2b, l1 + u1, l2a + u2a, l2b + u2b)
    hqla = {"L1_fair_value": fair("HQLA_L1"), "reserve_balance_requirement": rbr, "L1": l1, "L2A_fair_value": fair("HQLA_L2A"), "L2A": l2a,
            "L2B_fair_value": fair("HQLA_L2B"), "L2B": l2b, "unwind_L1": u1, "unwind_L2A": u2a, "unwind_L2B": u2b,
            "adj_L1": l1 + u1, "adj_L2A": l2a + u2a, "adj_L2B": l2b + u2b, **caps}
    if rbr > 0:
        findings.append(Finding("info", "RESERVE_REQUIREMENT_DEDUCTED", f"reserve balance requirement {rbr:,.1f} deducted from level 1 and adjusted level 1", rbr, "§249.21(b)(1), (f)(1)"))
    findings.append(Finding("assumption", "UNWIND_NO_DERIVATIVES", "§249.21(f) unwind covers secured funding/lending and asset exchanges via App VI tables 7-9; "
                            "collateralised derivative transactions are not unwound (no App VI table; S.DC carries no maturity to test 'matures within 30 days')", None, "§249.21(f); spec 02 §15.3"))

    # --- outflows, inflows, cap, add-on, OAP
    out = comp_sum("OUTFLOW")
    inn = comp_sum("INFLOW")
    capped = min(inn, INFLOW_CAP * out)
    addon, mma_tab = maturity_mismatch(records)
    oap = firm.lcr_outflow_adjustment_pct
    regulatory = oap is not None
    oap_cite = "§249.30(c) Table 1"
    if not regulatory:
        oap, oap_cite = 1.0, "not subject (§249.1(b)(1)(i)(E)); internal LCR-equivalent at 100% (D-45)"
        findings.append(Finding("info", "NOT_SUBJECT", "firm is not subject to the LCR; ratio reported as an internal LCR-equivalent with OAP 100%", None, "§249.1(b)(1)(i)(E)"))
    net = out - capped + addon
    tnco = oap * net
    ratio = hqla["hqla"] / tnco if tnco > 0 else None
    if tnco <= 0:
        findings.append(Finding("warning", "TNCO_NOT_POSITIVE", f"total net cash outflow {tnco:,.2f} <= 0: ratio undefined", tnco, "§249.30(a)"))
    calc_required = True
    if firm.lcr_calculation_frequency == "month_end":
        d = dt.date.fromisoformat(as_of_s)
        calc_required = bizdays.is_month_end_business_day(d)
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
    )
