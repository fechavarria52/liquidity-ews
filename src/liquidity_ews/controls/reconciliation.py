"""Reconcile the LCR, NSFR and ladder results independently from the raw files before anything is published (the publication gate).

Plain-English summary:
    A control that re-does the arithmetic a second, independent way and
    compares. It re-reads the raw CSV files without pandas, uses exact
    Decimal numbers (exact decimal arithmetic, unlike ordinary binary floats
    which can be off in the last digits), re-weights every record, re-adds
    every line, category and total, re-applies the caps and recomputes the
    ratios. If anything differs by more than one cent, the date fails and
    publication is blocked unless an approved override exists.

    What goes in: the raw snapshot files, the engine results for that date
    and the ladder. What comes out: a ``ReconResult`` (one row per check with
    engine value, independent value, variance and PASS / FAIL) and a
    publication decision.

    Worked example (tolerance): engine weighted outflows 12,345.678901 (USD
    mn), independent 12,345.6789011 -> variance 0.0000001 USD mn = $0.10,
    above $0.01: FAIL.

Regulatory basis:
    The rule cites are those of the engines (12 CFR 249.21, 249.30-33,
    249.100-107); the control design is Decisions D-86 (units and
    tolerance), D-92 (what is taken from the engine), D-93 (publication gate
    and overrides). ``docs/control_matrix.md`` maps it to the standards.

How it fits:
    Called by the ``reconcile`` and ``ratios`` CLI commands and the daily
    run; a FAIL makes ``ratios`` exit with code 3 (Decision D-93).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews reconcile --date 2026-12-10``

Details:

Independent code path: the raw snapshot CSV files are read again with the
standard-library ``csv`` module (not pandas, not :mod:`liquidity_ews.storage`),
every amount is parsed as an exact :class:`decimal.Decimal`, factors are read
from the mapping CSVs as written, and every aggregate (record -> rule ->
category -> total, caps, ratio) is recomputed in Decimal arithmetic. The only
thing taken from the first-line run is *which rule each record was assigned to*
(the mapping step) - the engines' amounts, weighting, aggregation, caps and
ratios are all re-performed.

Checks per date (each a row with engine value, independent value, variance in
US dollars and PASS / FAIL):

* **record**: per engine record line, amount (USD) and weighted amount;
* **rule**: per rule / line id, sum of amounts, sum of weighted amounts and
  record count;
* **category**: LCR outflows / inflows by §249.32 / §249.33 paragraph; NSFR ASF /
  RSF by factor;
* **total**: LCR level 1 / 2A / 2B (and the §249.21(f) adjusted amounts), cap
  excesses, HQLA amount, outflows, inflows, capped inflows, TNCO and the LCR;
  NSFR ASF, RSF lines, the §249.107 derivatives terms, RSF and the NSFR;
* **count**: raw CSV rows per table = rows loaded by the engine = manifest count;
* **completeness**: per table / product, raw records = scored + informational +
  reported unmapped (coverage reasons), by count and by amount;
* **ladder**: per flow table, raw total = contractual ladder total + records
  excluded from the ladder (with reason).

Units and tolerance (D-86): snapshot amounts are **USD millions** (native-currency
millions for non-USD items, converted at the fixed synthetic FX rates, D-41).
The tolerance is one cent: a variance is flagged when
``|engine - independent| x 1,000,000 > 0.01`` US dollars, i.e. more than
1e-8 in data units. The independent side is exact (Decimal); engine floats are
converted exactly (``Decimal(float)``), so the only variance below the tolerance
is binary floating-point error (about 1e-9 USD mn = $0.001 on the largest
totals), which is why float comparison alone would not be safe at this
tolerance but Decimal on both sides of the difference is. Ratios are compared
with an absolute tolerance of 1e-9 (no currency unit).

A failed reconciliation **blocks publication** (:func:`publication_decision`)
unless an unexpired override of target ``RECONCILIATION:<date>`` is in the
audit log (reason code, justification, expiry, approver != requester).
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, getcontext
from importlib import resources
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from ..synth import FX_RATES_USD

# Decimal arithmetic with 50 significant digits (far more than any amount here needs).
getcontext().prec = 50
# One cent (Decision D-86); a control parameter written here.
TOLERANCE_USD = Decimal("0.01")
UNITS_PER_USD = Decimal(1_000_000)  # data are USD millions
RATIO_TOLERANCE = Decimal("1e-9")
ZERO = Decimal(0)

# Independent copies of the constants the engines use (a change in an engine that is not mirrored here is flagged).
# They are deliberately written out again here rather than imported from lcr.py / nsfr.py / rules.py,
# so that a mistake in one place shows up as a reconciliation failure.
L2_CAP = Decimal("0.6667")  # §249.21(d)
L2B_CAP = Decimal("0.1765")  # §249.21(e)
INFLOW_CAP = Decimal("0.75")  # §249.30(a)(2)
#: Unsecured-excess routing rates (spec 02 §15.4, D-44), by line suffix.
EXCESS_RATES = {"XS-H3": "0.05", "XS-H4": "0.25", "XS-A2": "0.10", "XS-A5": "0.40", "XS-H2": "1.00", "XS-H1I": "0.20", "XS-H1II": "0.40",
                "XS-H5": "1.00", "XS-C": "0.50", "XS-D1": "1.00", "XS-D2R": "0", "XS-D2": "0.50", "XS-H": "0"}
#: NSFR rule-text overrides of interest payable / receivable (D-64).
RT_FACTORS = {"NSFR-043": "0.50", "NSFR-071": "0.15"}
#: Fallback factors for unroutable S.B.5 / S.B.6 adjustments (register Q-007, D-148), by line id
#: prefix: asset increase 100% RSF (§249.106(a)(7)), liability increase 0% ASF, liability decrease 100% ASF.
#: Failed trade date receivables treated as aged fails (register Q-038, D-149), by line suffix:
#: financial sector entity 15% (§249.106(a)(3)(ii)), other 50% (§249.106(a)(4)(iv)).
AGED_FAIL_FACTORS = {"AF-FSE": "0.15", "AF": "0.50"}
#: Open non-reciprocal brokered retail deposits not evidenced as transactional (register Q-039, D-150): §249.104(e)(2) 0%.
NTX_FACTOR = "0"
#: Open E-5 to E-10 holdings read as perpetual (register Q-047, D-151): §249.106(a)(6)(iv) 85%.
PERP_FACTOR = "0.85"
#: Retail O.D.15 balances with no identified retail payee, treated as wholesale (register Q-039 (i), D-171):
#: §249.104(d)(1) 50%, by line suffix "*UNID".
UNID_FACTOR = "0.50"
#: Retail P-1 loans flagged multifamily (register Q-047 (i), D-172), by line suffix: §249.106(a)(5)(ii) 65% when
#: risk-weighted 20% or less ("MF-073"), else §249.106(a)(6)(ii) 85% ("MF-078"). The 20% cut-off is written out
#: here too, so the routing by risk weight is re-performed from the raw record.
MF_FACTORS = {"MF-073": "0.65", "MF-078": "0.85"}
MF_RISK_WEIGHT_CUTOFF = Decimal("0.20")
ADJ_FALLBACK_FACTORS = {"ADJ-FB-ASSET-INCREASE": "1.00", "ADJ-FB-LIABILITY-INCREASE": "0", "ADJ-FB-LIABILITY-DECREASE": "1.00"}
# Level 1 and Level 2A collateral classes (Appendix III), written out independently of asset_categories.csv;
# used only for the committed-facility amount expression (§249.32(e)).
L1_SET = {"A-0-Q", "A-1-Q", "A-2-Q", "A-3-Q", "A-4-Q", "A-5-Q", "CB-1-Q", "CB-2-Q", "S-1-Q", "S-2-Q", "S-3-Q", "S-4-Q"}
L2A_SET = {"CB-3-Q", "G-1-Q", "G-2-Q", "G-3-Q", "S-5-Q", "S-6-Q", "S-7-Q"}
#: §249.30(b)(1)(i): outflow and inflow paragraphs in the maturity mismatch add-on, written out
#: independently of lcr.py (Decision D-145): a routed excess line counts by its own paragraph.
MMA_OUTFLOW_SCOPE = ("§249.32(g)", "§249.32(h)(1)", "§249.32(h)(2)", "§249.32(h)(5)", "§249.32(j)", "§249.32(k)", "§249.32(l)")
MMA_INFLOW_SCOPE = ("§249.33(c)", "§249.33(d)", "§249.33(e)", "§249.33(f)")
SNAPSHOT_TABLES = ("I.A", "I.U", "I.S", "I.O", "O.W", "O.S", "O.D", "O.O", "S.DC", "S.L", "S.B", "S.I", "S.FX")
LADDER_TABLES = {"I.U": "inflow", "I.S": "inflow", "I.O": "inflow", "O.W": "outflow", "O.S": "outflow", "O.D": "outflow", "O.O": "outflow"}


def D(x: Any) -> Decimal:
    """Exact Decimal of a raw string (empty -> 0) or of a float (exact binary value)."""
    if x is None:
        return ZERO
    if isinstance(x, Decimal):
        return x
    if isinstance(x, str):
        return Decimal(x) if x.strip() else ZERO
    if isinstance(x, float) and x != x:  # NaN
        return ZERO
    return Decimal(x)


def fx(cur: str) -> Decimal:
    """FX rate to USD as an exact Decimal (via its printed form, so 1.08 stays 1.08, not 1.0800000000000000710...)."""
    return Decimal(repr(FX_RATES_USD[cur or "USD"]))


# ----------------------------------------------------------------------------- raw input (independent path)
def read_raw(data_dir: str | Path, date: str) -> dict[str, list[dict[str, str]]]:
    """Every snapshot table as a list of raw string rows (stdlib csv; no type coercion)."""
    d = Path(data_dir) / "snapshots" / date
    out = {}
    for t in SNAPSHOT_TABLES:
        with open(d / f"{t}.csv", newline="", encoding="utf-8") as fh:
            out[t] = list(csv.DictReader(fh))
    return out


def _factor_table() -> dict[str, str]:
    """Rule id -> factor exactly as written in the mapping CSVs (read again here with the standard csv module)."""
    out: dict[str, str] = {}
    ref = resources.files("liquidity_ews") / "reference"
    for name, col in (("lcr_mapping.csv", "rate_or_haircut"), ("nsfr_mapping.csv", "factor"), ("supplementary_rules.csv", "factor")):
        with (ref / name).open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                out[r["rule_id"]] = (r.get(col) or "").strip()
    return out


FACTORS = _factor_table()


def independent_amount(raw: Mapping[str, str], amount_field: str, product: str = "") -> Decimal:
    """Amount of a raw record per the rule's amount field (native currency, data units).

    Example: "MIN(Maturity Amount, Collateral Value)" with "100" and "80" gives Decimal("80").
    """
    ma, cv, mv = D(raw.get("maturity_amount")), D(raw.get("collateral_value")), D(raw.get("market_value"))
    af = amount_field.replace(" ", "")
    if af == "MaturityAmount":
        return ma
    if af == "MarketValue":
        return mv
    if af == "CollateralValue":
        return cv
    if af == "ForwardStartAmount":
        return D(raw.get("forward_start_amount"))
    if af.startswith("MIN(MaturityAmount,CollateralValue)"):
        return min(ma, cv)
    if af.startswith("MAX(0,MaturityAmount-SECURING_HQLA)"):
        cc = raw.get("collateral_class") or ""
        w = Decimal(1) if cc in L1_SET else Decimal("0.85") if cc in L2A_SET else ZERO
        return max(ZERO, ma - cv * w)
    if af == "MarketValue|MaturityAmount":
        return mv if (raw.get("market_value") or "").strip() else ma
    if af == "MaturityAmount-CollateralValue":
        return ma - cv
    raise ValueError(f"reconciliation: unknown amount field {amount_field!r}")


def independent_factor(rule_id: str) -> Decimal:
    """Factor of a rule or line: routed excess lines (EXCESS_RATES), rule-text overrides (RT_FACTORS), else the CSV."""
    if "+XS-" in rule_id:
        return Decimal(EXCESS_RATES[rule_id.split("+", 1)[1]])
    base = rule_id.split("+")[0]
    if base.startswith("ADJ-FB-"):
        return Decimal(ADJ_FALLBACK_FACTORS[base])
    if base.endswith("*PERP"):
        return Decimal(PERP_FACTOR)
    if base.endswith("*NTX"):
        return Decimal(NTX_FACTOR)
    if base.endswith("*UNID"):
        return Decimal(UNID_FACTOR)
    if "*MF-" in base:
        return Decimal(MF_FACTORS[base.split("*", 1)[1]])
    if "*AF" in base:
        return Decimal(AGED_FAIL_FACTORS[base.split("*", 1)[1]])
    if base.endswith("*RT"):
        return Decimal(RT_FACTORS[base[:-3]])
    f = FACTORS.get(base)
    if f is None or f == "":
        raise ValueError(f"reconciliation: no factor for rule {rule_id}")
    return Decimal(f)


# ----------------------------------------------------------------------------- result
@dataclass
class ReconResult:
    """One date's reconciliation: the table of checks and the counts; ``passed`` is True only with zero failures."""

    date: str
    checks: pd.DataFrame
    n_checks: int
    n_failed: int
    max_abs_variance_usd: float
    detail: bool
    by_level: dict[str, list[int]] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """True when no check failed."""
        return self.n_failed == 0

    @property
    def status(self) -> str:
        """"PASS" or "FAIL" for the date."""
        return "PASS" if self.passed else "FAIL"

    def summary(self) -> dict[str, Any]:
        """Short dictionary for run logs: date, status, counts, largest variance and failures by framework and level."""
        return {"date": self.date, "status": self.status, "n_checks": self.n_checks, "n_failed": self.n_failed,
                "max_abs_variance_usd": self.max_abs_variance_usd,
                "by_level": {k: f"{v[0]} failed / {v[1]}" for k, v in sorted(self.by_level.items())}}


class _Checks:
    """Collects the check rows for one date; ``money`` compares amounts at $0.01, ``exact`` counts, ``ratio`` at 1e-9."""

    def __init__(self, date: str, keep_passing: bool) -> None:
        """Start an empty set of checks for one date; ``keep_passing`` keeps passing record-level rows too (detail mode)."""
        self.date, self.keep = date, keep_passing
        self.rows: list[dict[str, Any]] = []
        self.n = 0
        self.failed = 0
        self.max_var = ZERO
        self.by_level: dict[str, list[int]] = {}

    def money(self, fw: str, level: str, key: str, engine: Any, indep: Decimal, what: str = "amount") -> None:
        """Compare an amount: variance in US dollars = (engine - independent) x 1,000,000; FAIL above $0.01."""
        e = D(engine)
        var = (e - indep) * UNITS_PER_USD
        bad = abs(var) > TOLERANCE_USD
        self._add(fw, level, key, what, e, indep, var, bad, "USD")

    def exact(self, fw: str, level: str, key: str, engine: Any, indep: Any, what: str) -> None:
        """Compare a count or a label exactly; any difference is a FAIL."""
        bad = engine != indep
        self._add(fw, level, key, what, engine, indep, None, bad, "count")

    def ratio(self, fw: str, level: str, key: str, engine: Any, indep: Decimal) -> None:
        """Compare a ratio within RATIO_TOLERANCE; one side missing and the other present is also a FAIL."""
        e = D(engine) if engine is not None else None
        bad = (e is None) != (indep is None) or (e is not None and abs(e - indep) > RATIO_TOLERANCE)
        self._add(fw, level, key, "ratio", e, indep, None, bad, "ratio")

    def _add(self, fw: str, level: str, key: str, what: str, e: Any, i: Any, var: Decimal | None, bad: bool, unit: str) -> None:
        """Record one check: update the counts and the largest variance, and keep the row if it failed, if detail is on, or if it is not a record-level check."""
        self.n += 1
        c = self.by_level.setdefault(f"{fw}:{level}", [0, 0])
        c[1] += 1
        c[0] += int(bad)
        if var is not None and abs(var) > self.max_var:
            self.max_var = abs(var)
        if bad:
            self.failed += 1
        if bad or self.keep or level not in ("record",):
            self.rows.append({"date": self.date, "framework": fw, "level": level, "key": key, "measure": what, "unit": unit,
                              "engine_value": float(e) if isinstance(e, Decimal) else e, "independent_value": float(i) if isinstance(i, Decimal) else i,
                              "variance_usd": float(var) if var is not None else None, "status": "FAIL" if bad else "PASS"})


# ----------------------------------------------------------------------------- framework reconciliations
def _index(raw: Mapping[str, list[dict[str, str]]]) -> dict[tuple[str, str], dict[str, str]]:
    """Look-up of raw rows by (table, record id)."""
    return {(t, r["record_id"]): r for t, rows in raw.items() for r in rows}


def _records(ck: _Checks, fw: str, recs: pd.DataFrame, idx: Mapping, rule_col: str, factor_col: str) -> pd.DataFrame:
    """Record level; returns the independent record table (Decimal columns)."""
    out = []
    for r in recs.itertuples(index=False):
        rid, tab, line = r.record_id, r.table, getattr(r, rule_col)
        raw = idx.get((tab, rid))
        key = f"{line}|{tab}|{rid}"
        if raw is None:
            ck.exact(fw, "record", key, "present", "missing in raw snapshot", "record exists")
            continue
        src = getattr(r, "source", "")
        if src == "ADJUSTMENT":
            # §249.102 S.B.5 / S.B.6 routing (D-67, D-148): S.B.5 is Maturity Amount; a routed S.B.6
            # takes the amount field of the line it reaches; an unroutable one ("ADJ-FB-" line) takes the
            # reported field, or the larger in size if both are reported.
            prod = raw.get("product")
            if prod == "S.B.5":
                amt = D(raw.get("maturity_amount"))
            elif str(line).startswith("ADJ-FB-"):
                vals = [D(raw.get(k)) for k in ("maturity_amount", "market_value") if (raw.get(k) or "").strip()]
                amt = max(vals, key=abs)
            else:
                amt = independent_amount(raw, r.amount_field)
        else:
            amt = independent_amount(raw, r.amount_field)
        # A record split by a front-office flag (D-171, D-172) appears once per part with its share of the
        # record; the share is taken from the engine (it comes from the front office, not the FR 2052a file)
        # and the shares of each record are checked to add up to 1 in reconcile_nsfr.
        share = D(repr(float(getattr(r, "split_share", 1.0))))
        rate = fx(raw.get("currency") or "USD")
        a_usd = amt * share * rate
        f = independent_factor(line)
        w_usd = a_usd * f
        ck.money(fw, "record", key, r.amount_usd, a_usd, "amount")
        ck.money(fw, "record", key, r.weighted_usd, w_usd, "weighted")
        ck.ratio(fw, "record", key, getattr(r, factor_col), f)
        out.append((line, tab, rid, a_usd, w_usd, f, raw.get("product")))
    return pd.DataFrame(out, columns=["line", "table", "record_id", "a_usd", "w_usd", "factor", "product"])


def _sum(s: pd.Series) -> Decimal:
    """Exact Decimal sum (starting from Decimal 0, so no float creeps in)."""
    return sum(s, ZERO)


def reconcile_lcr(ck: _Checks, res, idx: Mapping) -> dict[str, Decimal]:
    """Re-perform the LCR from the raw records: record, rule, category and total checks, mirroring lcr.compute_lcr."""
    recs = res.records
    # Step 1: record level: independent amount and weighted amount for every engine record line.
    ind = _records(ck, "LCR", recs, idx, "line_id", "rate")
    comp = recs[["line_id", "component", "paragraph"]].drop_duplicates("line_id").set_index("line_id")
    ind["component"] = ind["line"].map(comp["component"])
    ind["paragraph"] = ind["line"].map(comp["paragraph"])
    # Step 2: rule level: sums and record counts per line; every engine line must be backed by records.
    g = ind.groupby("line")
    lines = res.lines.set_index("line_id")
    for line, grp in g:
        if line not in lines.index:
            ck.exact("LCR", "rule", line, "missing", "present", "line exists in engine output")
            continue
        e = lines.loc[line]
        ck.money("LCR", "rule", line, e["amount_usd"], _sum(grp["a_usd"]), "amount")
        ck.money("LCR", "rule", line, e["weighted_usd"], _sum(grp["w_usd"]), "weighted")
        ck.exact("LCR", "rule", line, int(e["n_records"]), len(grp), "n_records")
    for line in set(lines.index) - set(g.groups):
        ck.exact("LCR", "rule", line, "present", "no independent records", "line backed by records")
    # Step 3: category level: §249.32 / §249.33 paragraphs.
    cat = res.by_category().set_index(["component", "paragraph"])
    fl = ind[ind["component"].isin(["OUTFLOW", "INFLOW"])]
    for (c, p), grp in fl.groupby(["component", "paragraph"]):
        e = cat.loc[(c, p)] if (c, p) in cat.index else None
        ck.money("LCR", "category", f"{c}|{p}", e["weighted_usd"] if e is not None else 0.0, _sum(grp["w_usd"]), "weighted")
    # Step 4: totals: HQLA with the reserve balance requirement, caps and unwind (§249.21), then TNCO and the ratio (§249.30).
    tot = {c: _sum(ind.loc[ind["component"] == c, "w_usd"]) for c in ("HQLA_L1", "HQLA_L2A", "HQLA_L2B", "HQLA_ADJ_L1", "HQLA_ADJ_L2A", "HQLA_ADJ_L2B", "OUTFLOW", "INFLOW")}
    rbr = D(res.hqla["reserve_balance_requirement"])
    l1, l2a, l2b = tot["HQLA_L1"] - rbr, tot["HQLA_L2A"], tot["HQLA_L2B"]
    a1, a2a, a2b = l1 + tot["HQLA_ADJ_L1"], l2a + tot["HQLA_ADJ_L2A"], l2b + tot["HQLA_ADJ_L2B"]

    def excess(x1: Decimal, x2a: Decimal, x2b: Decimal) -> Decimal:
        """Level 2 cap excess plus Level 2B cap excess (§249.21(c)-(e)), written independently of lcr.hqla_amount."""
        c2 = max(ZERO, x2a + x2b - L2_CAP * x1)
        return c2 + max(ZERO, x2b - c2 - L2B_CAP * (x1 + x2a))

    un, ad = excess(l1, l2a, l2b), excess(a1, a2a, a2b)
    hq = l1 + l2a + l2b - max(un, ad)
    h = res.hqla
    for k, v in (("L1", l1), ("L2A", l2a), ("L2B", l2b), ("adj_L1", a1), ("adj_L2A", a2a), ("adj_L2B", a2b), ("unadjusted_excess", un),
                 ("adjusted_excess", ad), ("hqla", hq)):
        ck.money("LCR", "total", k, h[k], v)
    out, inn = tot["OUTFLOW"], tot["INFLOW"]
    capped = min(inn, INFLOW_CAP * out)
    oap = D(repr(res.oap))
    addon = D(res.addon)
    # add-on: its day table must be backed by the in-scope weighted records (engine day mapping, independent sums)
    mma_recs = res.records[res.records["mma_day"].notna()]
    # add-on scope: every record in the day table must carry, as its own cite (the part before
    # " [" on a routed excess line), a paragraph listed in §249.30(b)(1) (Decision D-145).
    own = mma_recs["cfr_cite"].astype(str).str.split(" [", regex=False).str[0].str.split(";").str[0].str.strip()
    scope = [MMA_OUTFLOW_SCOPE if c == "OUTFLOW" else MMA_INFLOW_SCOPE for c in mma_recs["component"]]
    out_of_scope = sum(1 for o, sc in zip(own, scope) if not o.startswith(sc))
    ck.exact("LCR", "total", "add-on records outside §249.30(b)(1) scope", out_of_scope, 0, "n_records")
    ind_k = ind.set_index(["line", "table", "record_id"])
    for c, col in (("OUTFLOW", "outflow_day"), ("INFLOW", "inflow_day")):
        sel = mma_recs[mma_recs["component"] == c]
        v = _sum(pd.Series([ind_k.loc[(a, b, r), "w_usd"] for a, b, r in zip(sel["line_id"], sel["table"], sel["record_id"]) if (a, b, r) in ind_k.index]))
        ck.money("LCR", "total", f"add-on day table {c.lower()}s", float(res.mma_table[col].sum()), v)
    tnco = oap * (out - capped + addon)
    for k, e, v in (("outflows", res.outflows, out), ("inflows", res.inflows, inn), ("inflows_capped", res.inflows_capped, capped), ("tnco", res.tnco, tnco)):
        ck.money("LCR", "total", k, e, v)
    ck.ratio("LCR", "total", "lcr", res.ratio, hq / tnco if tnco > 0 else None)
    return {"hqla": hq, "tnco": tnco}


def reconcile_nsfr(ck: _Checks, res, idx: Mapping) -> dict[str, Decimal]:
    """Re-perform the NSFR: records, rules, ASF / RSF by factor, §249.107 derivatives terms, RSF adjustment and ratio.

    Three derivative terms are taken from the engine (IM / DFC top-up share,
    excess VM RSF, agent-cleared IM RSF) because they depend on classification;
    their inputs are re-aggregated (Decision D-92).
    """
    recs = res.records
    ind = _records(ck, "NSFR", recs, idx, "rule_id", "factor")
    # Records split by a front-office flag (D-171, D-172): the parts of each record add up to the whole record,
    # and a multifamily part is on the risk-weight line its raw record calls for (own 20% cut-off).
    if "split_share" in recs.columns:
        sp = recs[recs["split_share"].astype(float) != 1.0]
        for (tab, rid), g in recs[recs.set_index(["table", "record_id"]).index.isin(sp.set_index(["table", "record_id"]).index)].groupby(["table", "record_id"]):
            tot = sum((D(repr(float(x))) for x in g["split_share"]), ZERO)
            ck.ratio("NSFR", "record", f"split|{tab}|{rid}", tot, Decimal(1))
    for r in recs[recs["rule_id"].astype(str).str.contains(r"\*MF-", regex=True)].itertuples(index=False):
        raw = idx.get((r.table, r.record_id)) or {}
        rw = (raw.get("risk_weight") or "").strip()
        want = "MF-073" if rw and Decimal(rw) <= MF_RISK_WEIGHT_CUTOFF else "MF-078"
        ck.exact("NSFR", "record", f"{r.rule_id}|{r.table}|{r.record_id}", str(r.rule_id).split("+")[0].split("*", 1)[1], want, "multifamily line by risk weight")
    meta = recs[["rule_id", "component"]].drop_duplicates("rule_id").set_index("rule_id")
    ind["component"] = ind["line"].map(meta["component"])
    lines = res.lines[res.lines["component"].isin(["ASF", "RSF"])].set_index("rule_id")
    g = ind.groupby("line")
    for line, grp in g:
        if line not in lines.index:
            ck.exact("NSFR", "rule", line, "missing", "present", "line exists in engine output")
            continue
        e = lines.loc[line]
        ck.money("NSFR", "rule", line, e["amount_usd"], _sum(grp["a_usd"]), "amount")
        ck.money("NSFR", "rule", line, e["weighted_usd"], _sum(grp["w_usd"]), "weighted")
        ck.exact("NSFR", "rule", line, int(e["n_records"]), len(grp), "n_records")
    bf = res.by_factor()
    for (c, f), grp in ind.groupby(["component", ind["factor"].map(lambda x: float(x))]):
        e = bf[(bf["component"] == c) & ((bf["factor"] - f).abs() < 1e-12)]
        ck.money("NSFR", "category", f"{c}|factor {f:g}", float(e["weighted_usd"].sum()) if not e.empty else 0.0, _sum(grp["w_usd"]), "weighted")
    asf = _sum(ind.loc[ind["component"] == "ASF", "w_usd"])
    rsf_lines = _sum(ind.loc[ind["component"] == "RSF", "w_usd"])
    ck.money("NSFR", "total", "asf", res.asf, asf)
    ck.money("NSFR", "total", "rsf_lines", res.rsf_lines_total, rsf_lines)
    # §249.107 derivatives: T-values re-aggregated from the raw S.DC records the derivative rules matched
    dv = res.derivatives
    dr = res.derivative_records if res.derivative_records is not None else pd.DataFrame(columns=["rule_id", "table", "record_id", "amount_field"])
    T: dict[str, Decimal] = {}
    for r in dr.itertuples(index=False):
        raw = idx.get((r.table, r.record_id))
        if raw is None:
            ck.exact("NSFR", "record", f"{r.rule_id}|{r.table}|{r.record_id}", "present", "missing in raw snapshot", "record exists")
            continue
        T[r.rule_id] = T.get(r.rule_id, ZERO) + independent_amount(raw, r.amount_field) * fx(raw.get("currency") or "USD")
    t = lambda *ids: sum((T.get(i, ZERO) for i in ids), ZERO)  # noqa: E731
    t110, t111, t112, t113 = t("NSFR-110"), t("NSFR-111"), t("NSFR-112"), t("NSFR-113")
    for k, v in (("T110_gross_asset", t110), ("T111_vm_received_eligible", t111), ("T112_gross_liability", t112), ("T113_vm_provided", t113),
                 ("T102_T103_gross_liability_plus_settlements", t("NSFR-102", "NSFR-103")), ("T104_dfc", t("NSFR-104")), ("T105_im_provided", t("NSFR-105")),
                 ("T106_T109_100pct_assets_pledged", t("NSFR-106", "NSFR-107", "NSFR-108", "NSFR-109"))):
        if not res.options.agent_cleared_on_balance_sheet:
            ck.money("NSFR", "total", f"derivatives {k}", dv[k], v)
    current = max(ZERO, (t110 - t111) - (t112 - t113))
    pvc = Decimal("0.05") * t("NSFR-102", "NSFR-103")
    dfcim = Decimal("0.85") * (t("NSFR-104") + t("NSFR-105"))
    share = D(dv["topup_share"])
    topup = Decimal("0.15") * t("NSFR-106", "NSFR-107", "NSFR-108", "NSFR-109") * share
    deriv = current + pvc + dfcim + topup + D(dv["excess_vm_rsf"]) + D(dv["agent_im_rsf"])
    ck.money("NSFR", "total", "derivatives_rsf", dv["derivatives_rsf"], deriv)
    adj = D(repr(res.rsf_adjustment))
    rsf = adj * (rsf_lines + deriv)
    ck.money("NSFR", "total", "rsf", res.rsf, rsf)
    ck.ratio("NSFR", "total", "nsfr", res.ratio, asf / rsf if rsf > 0 else None)
    return {"asf": asf, "rsf": rsf}


def _primary(raw: Mapping[str, str]) -> Decimal:
    """Main amount of a raw record (maturity amount, else market value), for the completeness check."""
    for c in ("maturity_amount", "market_value", "maturity_amount_currency1"):
        if c in raw:
            v = raw.get(c) or ""
            if c == "maturity_amount" and not v.strip() and "market_value" in raw:
                v = raw.get("market_value") or ""
            return D(v)
    return ZERO


def reconcile_completeness(ck: _Checks, fw: str, raw: Mapping[str, list[dict[str, str]]], scored: set[tuple[str, str]], coverage: pd.DataFrame) -> None:
    """raw records per table / product = scored + coverage (informational + unmapped with a reason), by count and amount.

    Why: completeness control. Every raw record is either scored by a rule,
    informational, or reported unmapped with a reason (Decision D-35, D-50).
    """
    cov = coverage.groupby(["table", "product"]).agg(n=("n_records", "sum"), amount=("amount", "sum")) if not coverage.empty else pd.DataFrame(columns=["n", "amount"])
    keys: dict[tuple[str, str], list[dict[str, str]]] = {}
    for t, rows in raw.items():
        for r in rows:
            keys.setdefault((t, r["product"]), []).append(r)
    unexplained = coverage.loc[coverage["reason"] == "unmatched", "n_records"].sum() if not coverage.empty else 0
    ck.exact(fw, "completeness", "unexplained records (coverage reason 'unmatched')", int(unexplained), 0, "n_records")
    raw_keys = {(t, r["record_id"]) for t, rows in raw.items() for r in rows}
    ck.exact(fw, "completeness", "engine-scored records absent from the raw snapshot", len(scored - raw_keys), 0, "n_records")
    for (t, p), rows in sorted(keys.items()):
        ns = sum(1 for r in rows if (t, r["record_id"]) in scored)
        nc = int(cov.loc[(t, p), "n"]) if (t, p) in cov.index else 0
        ck.exact(fw, "completeness", f"{t}|{p}", ns + nc, len(rows), "scored + informational + unmapped = raw records")
        amt_unscored = sum((_primary(r) for r in rows if (t, r["record_id"]) not in scored), ZERO)
        ck.money(fw, "completeness", f"{t}|{p}", float(cov.loc[(t, p), "amount"]) if (t, p) in cov.index else 0.0, amt_unscored, "amount not scored (native units)")


def reconcile_counts(ck: _Checks, raw: Mapping[str, list[dict[str, str]]], loaded: Mapping[str, int], manifest_counts: Mapping[str, int] | None) -> None:
    """Row counts agree three ways: raw CSV = rows the engine loaded = the manifest."""
    for t in SNAPSHOT_TABLES:
        ck.exact("DATA", "count", t, int(loaded.get(t, -1)), len(raw[t]), "rows loaded by engine = raw CSV rows")
        if manifest_counts is not None:
            ck.exact("DATA", "count", t, int(manifest_counts.get(t, -1)), len(raw[t]), "manifest record count = raw CSV rows")


def reconcile_ladder(ck: _Checks, raw: Mapping[str, list[dict[str, str]]], lad: Mapping[str, pd.DataFrame]) -> None:
    """Per flow table: raw total = contractual ladder total + records excluded from the ladder."""
    det = lad["ladder_detail"]
    c = det[det["component"] == "contractual"]
    ex = lad["ladder_excluded"]
    for t, direction in LADDER_TABLES.items():
        raw_tot = sum((D(r.get("maturity_amount")) * fx(r.get("currency") or "USD") for r in raw[t]), ZERO)
        e = float(c.loc[c["table"] == t, "amount_usd"].sum()) + float(ex.loc[ex["table"] == t, "amount_usd"].sum())
        ck.money("LADDER", "ladder", f"{t} ({direction})", e, raw_tot, "ladder total incl. beyond-horizon row + excluded = raw maturity amount")


# ----------------------------------------------------------------------------- driver
def reconcile(date: str, raw: Mapping[str, list[dict[str, str]]], lcr_res, nsfr_res, ladder: Mapping[str, pd.DataFrame] | None,
              loaded_counts: Mapping[str, int], manifest_counts: Mapping[str, int] | None = None, detail: bool = False) -> ReconResult:
    """Reconcile one date's engine results against the raw snapshot (see module docstring)."""
    ck = _Checks(date, detail)
    idx = _index(raw)
    reconcile_counts(ck, raw, loaded_counts, manifest_counts)
    reconcile_lcr(ck, lcr_res, idx)
    reconcile_completeness(ck, "LCR", raw, set(zip(lcr_res.records["table"], lcr_res.records["record_id"])), lcr_res.coverage)
    reconcile_nsfr(ck, nsfr_res, idx)
    nscored = set(zip(nsfr_res.records["table"], nsfr_res.records["record_id"]))
    if nsfr_res.derivative_records is not None:
        nscored |= set(zip(nsfr_res.derivative_records["table"], nsfr_res.derivative_records["record_id"]))
    reconcile_completeness(ck, "NSFR", raw, nscored, nsfr_res.coverage)
    if ladder is not None:
        reconcile_ladder(ck, raw, ladder)
    checks = pd.DataFrame(ck.rows)
    return ReconResult(date, checks, ck.n, ck.failed, float(ck.max_var), detail, ck.by_level)


def reconcile_date(data_dir: str | Path, firm, date: str, date_result=None, detail: bool = False) -> ReconResult:
    """Load raw files and (unless given) compute the engines for ``date``, then :func:`reconcile`."""
    from .. import history, storage
    from ..forecast import ladder as L

    data_dir = Path(data_dir)
    raw = read_raw(data_dir, date)
    snap = storage.read_snapshot(data_dir, date)
    dr = date_result or history.compute_date(data_dir, firm, date)
    lad = L.build_ladder(snap, history.firm_for_date(firm, date), horizon=L.MAX_HORIZON)
    man = storage.load_manifest(data_dir)
    mc = next((s.get("records") for s in man["snapshots"] if s["date"] == date), None)
    loaded = {t: len(snap[t]) for t in SNAPSHOT_TABLES}
    return reconcile(date, raw, dr.lcr, dr.nsfr, lad, loaded, mc, detail)


# ----------------------------------------------------------------------------- publication gate
def override_target(date: str) -> str:
    """Name an override must use to release a failed date, e.g. "RECONCILIATION:2026-12-10"."""
    return f"RECONCILIATION:{date}"


def publication_decision(recon: ReconResult, audit=None, today: dt.date | None = None) -> dict[str, Any]:
    """PUBLISHED (reconciled), PUBLISHED_UNDER_OVERRIDE (failed, active override) or BLOCKED.

    Why: a control (Decision D-93). A number that does not reconcile is not
    published unless a second person approved an unexpired override.
    """
    if recon.passed:
        return {"date": recon.date, "status": "PUBLISHED", "reconciliation": "PASS", "override_log_id": None}
    ov = audit.active_override(override_target(recon.date), today) if audit is not None else None
    if ov is not None:
        return {"date": recon.date, "status": "PUBLISHED_UNDER_OVERRIDE", "reconciliation": "FAIL", "override_log_id": ov["log_id"]}
    return {"date": recon.date, "status": "BLOCKED", "reconciliation": "FAIL", "override_log_id": None}
