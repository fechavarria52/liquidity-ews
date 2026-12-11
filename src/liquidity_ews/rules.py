"""Generic evaluator for the FR 2052a mapping tables (LCR App VI, NSFR App VIII, STWF App VII).

The three mapping CSVs (``lcr_mapping.csv`` 212 rows, ``nsfr_mapping.csv`` 121,
``stwf_mapping.csv`` 125) use two filter dialects, both parsed here exactly as
the design spec defines them:

**LCR dialect** (spec 02 §14 "CSV conventions"): ``A|B`` any of; ``X EXCEPT Y``
in X and not in Y; ``{ANY}`` any value including NULL; ``NULL`` empty; blank no
filter. Set tokens ``{L1} {L2A} {L2B} {HQLA} {NON_HQLA} {NON_HQLA_LOANS}
{OTHER}`` (collateral classes, spec 02 §3.1) and ``{LE30} {GT30}`` (buckets,
spec 02 §5). Config tokens ``{AFFIL_US_DI_SUBJECT_TO_LCR}`` and
``{AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR}`` resolve Internal Counterparty
against the legal-entity master; ``reporting_entity_type=...`` filters the
reporting entity's type.

**NSFR/STWF dialect** (spec 03 §12.2): blank no constraint; ``IS_NULL`` /
``NOT_NULL``; ``IN:a|b|NULL``; ``NOT_IN:a|b`` (NULL passes [JUDGMENT, spec 03
§14.D]); ``LE:x`` / ``GT:x`` numeric; maturity tokens ``OPEN LT_6M
LT_6M_EXCL_OPEN GE_6M_LT_1Y LT_1Y GE_6M GE_1Y`` and STWF columns ``LE_30D D31_90
D91_180 D181_365`` joined by ``|`` (optionally with ``NULL``); ``NSFR_ENTITY`` /
``FR_Y15_FIRM`` scope tokens; ``MATCHES_COUNTERPARTY`` is a consistency check,
not a filter (spec 03 §13).

Every literal is mapped to its canonical spelling (:mod:`liquidity_ews.vocab`)
at parse time; an unknown literal, field, token, PID, product name, amount
expression or missing factor raises :class:`RuleParseError` - no rule is ever
skipped silently.

The evaluator returns, per rule, the matched record ids, the amount and the
weighted amount (``amount x factor``). It deliberately does **not** assemble
ratios, apply the Level 2 caps, the inflow cap, the maturity-mismatch add-on,
unsecured-excess routing or derivatives netting (step 3). It keeps the inputs
those steps need on every match row (maturity buckets, collateral, MMA tag,
NSFR derivative role, STWF item/column, unsecured excess of secured rows).
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

from . import buckets, reference_data as ref, schema, vocab
from .config import FirmConfig

FRAMEWORKS = ("LCR", "NSFR", "STWF")


class RuleParseError(ValueError):
    """A mapping-table row could not be parsed. The message names the rule and the cell."""


# ===================================================================== sets
def _collateral_sets() -> dict[str, frozenset[str]]:
    """Appendix VI collateral-class groups (spec 02 §3.1 table)."""
    lvl = vocab.hqla_level_of()
    l1 = frozenset(c for c, v in lvl.items() if v == "Level 1")
    l2a = frozenset(c for c, v in lvl.items() if v == "Level 2a")
    l2b = frozenset(c for c, v in lvl.items() if v == "Level 2b")
    other = frozenset({"C-1", "P-1", "P-2", "LC-1", "LC-2", "Z-1"})
    hqla = l1 | l2a | l2b
    non_hqla = frozenset(vocab.collateral_classes()) - hqla - other
    loans = frozenset(f"L-{i}" for i in range(1, 13))
    expected = {"L1": 12, "L2A": 7, "L2B": 4}
    for name, s in (("L1", l1), ("L2A", l2a), ("L2B", l2b)):
        if len(s) != expected[name]:
            raise RuleParseError(f"asset_categories.csv gives {len(s)} {name} classes, spec 02 §3.1 lists {expected[name]}")
    return {"L1": l1, "L2A": l2a, "L2B": l2b, "HQLA": hqla, "OTHER": other, "NON_HQLA": non_hqla, "NON_HQLA_LOANS": loans}


COLLATERAL_SETS: dict[str, frozenset[str]] = _collateral_sets()
BUCKET_SETS: dict[str, frozenset[str]] = {"LE30": buckets.LE30, "GT30": buckets.GT30}
CONFIG_TOKENS = ("AFFIL_US_DI_SUBJECT_TO_LCR", "AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR")
BUCKET_COLUMNS = ("maturity_bucket", "effective_maturity_bucket", "forward_start_bucket")
NUMERIC_FILTER_COLUMNS = ("forward_start_amount", "collateral_value", "risk_weight")

#: Table codes of the "<Name> (<code>)" spelling used in nsfr/stwf ``fr2052a_table``.
_TABLE_CODE = re.compile(r"\(([A-Z]{1,2}\.[A-Z]{1,2})\)\s*$")


# ===================================================================== model
@dataclass(frozen=True)
class Condition:
    """One field filter. NULL handling is explicit: ``include_null`` / ``exclude_null``.

    ``include=None`` means "any non-NULL value". ``context_tokens`` are resolved
    from :class:`RuleContext` at evaluation time (added to ``include``).
    ``kind`` is "filter", "scope" (reporting-entity scope token), "entity_type"
    (App VI table 21) or "check" (not a filter; recorded only).
    """

    column: str
    source: str
    expr: str
    include: frozenset[str] | None = None
    include_null: bool = False
    exclude: frozenset[str] = frozenset()
    exclude_null: bool = False
    numeric_op: tuple[str, float] | None = None
    context_tokens: tuple[str, ...] = ()
    kind: str = "filter"


@dataclass(frozen=True)
class AmountSpec:
    """The ``amount_field`` of a rule. kinds: field, min, commitment_net, first_nonnull."""

    expr: str
    kind: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    framework: str
    rule_id: str
    component: str
    table: str
    pids: tuple[str, ...]
    conditions: tuple[Condition, ...]
    amount: AmountSpec
    factor: float | None
    cite: str
    title: str
    description: str
    notes: str
    mma: str | None = None  # LCR maturity-mismatch add-on tag: N | Y_OPEN_DAY1 | Y_OPEN_EXCLUDED
    role: str | None = None  # NSFR derivatives formula role
    sign: int | None = None
    stwf_item: str | None = None
    stwf_column: str | None = None
    factor_note: str | None = None  # why factor is None
    source: str = "APPENDIX"  # APPENDIX (Fed-derived mapping CSV) | SUPPLEMENTARY (supplementary_rules.csv)
    rationale: str = ""  # supplementary rules: why this treatment (rule text cite)


# ===================================================================== parsing
def _canon_literal(rule_id: str, column: str, lit: str) -> str:
    try:
        if column in ("internal_counterparty", "reporting_entity"):
            return lit
        return vocab.canonical(column, lit)
    except vocab.UnknownValueError as exc:
        raise RuleParseError(f"{rule_id}: {exc}") from exc


def _parse_lcr_expr(rule_id: str, column: str, source: str, expr: str) -> Condition | None:
    expr = expr.strip()
    if expr == "":
        return None
    parts = expr.split(" EXCEPT ")
    if len(parts) > 2:
        raise RuleParseError(f"{rule_id}: more than one EXCEPT in {source}={expr!r}")

    def terms(part: str) -> tuple[frozenset[str] | None, bool, tuple[str, ...]]:
        vals: set[str] = set()
        anyv = False
        null = False
        ctx: list[str] = []
        for t in part.split("|"):
            t = t.strip()
            if not t:
                raise RuleParseError(f"{rule_id}: empty alternative in {source}={expr!r}")
            if t == "{ANY}":
                anyv, null = True, True
            elif t == "NULL":
                null = True
            elif t.startswith("{") and t.endswith("}"):
                name = t[1:-1]
                if name in COLLATERAL_SETS:
                    if column != "collateral_class":
                        raise RuleParseError(f"{rule_id}: collateral set {t} used on {source}")
                    vals |= COLLATERAL_SETS[name]
                elif name in BUCKET_SETS:
                    if column not in BUCKET_COLUMNS:
                        raise RuleParseError(f"{rule_id}: bucket set {t} used on {source}")
                    vals |= BUCKET_SETS[name]
                elif name in CONFIG_TOKENS:
                    if column != "internal_counterparty":
                        raise RuleParseError(f"{rule_id}: config token {t} used on {source}")
                    ctx.append(name)
                else:
                    raise RuleParseError(f"{rule_id}: unknown set token {t} in {source}={expr!r}")
            else:
                vals.add(_canon_literal(rule_id, column, t))
        return (None if anyv else frozenset(vals)), null, tuple(ctx)

    inc, inc_null, ctx = terms(parts[0])
    exc: frozenset[str] = frozenset()
    exc_null = False
    if len(parts) == 2:
        e, e_null, e_ctx = terms(parts[1])
        if e is None:
            raise RuleParseError(f"{rule_id}: '{{ANY}}' after EXCEPT in {source}={expr!r}")
        if e_ctx:
            raise RuleParseError(f"{rule_id}: config token after EXCEPT is not supported: {expr!r}")
        exc, exc_null = e, e_null
    return Condition(column, source, expr, inc, inc_null, exc, exc_null, None, ctx)


def _parse_nsfr_expr(rule_id: str, column: str, source: str, expr: str) -> Condition | None:
    expr = expr.strip()
    if expr == "":
        return None
    if expr in ("NSFR_ENTITY", "FR_Y15_FIRM"):
        if column != "reporting_entity":
            raise RuleParseError(f"{rule_id}: scope token {expr} on {source}")
        return Condition(column, source, expr, kind="scope", context_tokens=(expr,))
    if expr.startswith("MATCHES_"):
        return Condition(column, source, expr, kind="check")
    if expr == "IS_NULL":
        return Condition(column, source, expr, include=frozenset(), include_null=True)
    if expr == "NOT_NULL":
        return Condition(column, source, expr, include=None, include_null=False)
    if expr.startswith("IN:") or expr.startswith("NOT_IN:"):
        neg = expr.startswith("NOT_IN:")
        body = expr[7:] if neg else expr[3:]
        vals: set[str] = set()
        null = False
        for t in body.split("|"):
            t = t.strip()
            if t == "NULL":
                null = True
            elif not t:
                raise RuleParseError(f"{rule_id}: empty list item in {source}={expr!r}")
            else:
                vals.add(_canon_literal(rule_id, column, t))
        if neg:
            # NOT_IN lets NULL through (spec 03 §12.2 / §14.D [JUDGMENT]) unless NULL is listed
            return Condition(column, source, expr, include=None, include_null=not null, exclude=frozenset(vals), exclude_null=null)
        return Condition(column, source, expr, include=frozenset(vals), include_null=null)
    m = re.fullmatch(r"(LE|GT):(-?\d+(?:\.\d+)?)", expr)
    if m:
        if column not in NUMERIC_FILTER_COLUMNS:
            raise RuleParseError(f"{rule_id}: numeric comparison on non-numeric field {source}")
        return Condition(column, source, expr, numeric_op=(m.group(1).lower(), float(m.group(2))))
    # maturity token list
    if column not in BUCKET_COLUMNS:
        raise RuleParseError(f"{rule_id}: cannot parse {source}={expr!r}")
    vals = set()
    null = False
    for t in expr.split("|"):
        t = t.strip()
        if t == "NULL":
            null = True
        elif t in buckets.NSFR_TOKENS:
            vals |= buckets.NSFR_TOKENS[t]
        elif t in buckets.STWF_TOKENS:
            vals |= buckets.STWF_TOKENS[t]
        else:
            raise RuleParseError(f"{rule_id}: unknown maturity token {t!r} in {source}={expr!r}")
    return Condition(column, source, expr, include=frozenset(vals), include_null=null)


_AMOUNT_COLUMNS = {
    "Maturity Amount": "maturity_amount",
    "Market Value": "market_value",
    "Collateral Value": "collateral_value",
    "Forward Start Amount": "forward_start_amount",
}
_COMMITMENT_EXPR = (
    "MAX(0,Maturity Amount - SECURING_HQLA) where SECURING_HQLA = Collateral Value x "
    "(1.00 if Collateral Class in {L1}; 0.85 if in {L2A}; else 0)"
)


def _parse_amount(rule_id: str, expr: str) -> AmountSpec:
    e = expr.strip()
    if e in _AMOUNT_COLUMNS:
        return AmountSpec(e, "field", (_AMOUNT_COLUMNS[e],))
    if re.fullmatch(r"MIN\(\s*Maturity Amount\s*,\s*Collateral Value\s*\)", e):
        return AmountSpec(e, "min", ("maturity_amount", "collateral_value"))
    if e == _COMMITMENT_EXPR:
        return AmountSpec(e, "commitment_net", ("maturity_amount", "collateral_value", "collateral_class"))
    if e == "Market Value|Maturity Amount":
        return AmountSpec(e, "first_nonnull", ("market_value", "maturity_amount"))
    raise RuleParseError(f"{rule_id}: unknown amount_field {expr!r}")


def _table_code(rule_id: str, raw: str) -> str:
    raw = raw.strip()
    if raw in vocab.tables():
        return raw
    m = _TABLE_CODE.search(raw)
    if m and m.group(1) in vocab.tables():
        return m.group(1)
    raise RuleParseError(f"{rule_id}: unknown fr2052a_table {raw!r}")


def _parse_pids(rule_id: str, table: str, pid_filter: str, product_filter: str, framework: str) -> tuple[str, ...]:
    pids = tuple(p.strip() for p in pid_filter.split("|") if p.strip())
    if not pids:
        raise RuleParseError(f"{rule_id}: empty pid_filter")
    t_of = vocab.table_of_pid()
    for p in pids:
        if p not in t_of:
            raise RuleParseError(f"{rule_id}: unknown PID {p!r}")
        if t_of[p] != table:
            raise RuleParseError(f"{rule_id}: PID {p} is not in table {table}")
    if framework == "LCR":
        names = [vocab.normalize_text(n) for n in product_filter.split("|")]
        expected = [vocab.normalize_text(vocab.product_names()[p]) for p in pids]
        if names != expected:
            raise RuleParseError(f"{rule_id}: product_filter {product_filter!r} does not match the PIDs' names {expected}")
    elif product_filter.strip() != "MATCHES_PID":
        raise RuleParseError(f"{rule_id}: expected product_filter MATCHES_PID, got {product_filter!r}")
    return pids


def _parse_factor(rule_id: str, framework: str, component: str, raw: str) -> tuple[float | None, str | None]:
    raw = raw.strip()
    if raw != "":
        try:
            return float(raw), None
        except ValueError as exc:
            raise RuleParseError(f"{rule_id}: factor {raw!r} is not a number") from exc
    if framework == "LCR" and rule_id in ("LCR171", "LCR172", "LCR173"):
        return None, "§249.32(k): foreign central bank rate depends on the jurisdiction (config); not resolved here"
    if framework == "NSFR" and component == "DERIVATIVES":
        return None, "§249.107 derivatives formula input (role in notes); combined in step 3"
    if framework == "NSFR" and component == "ADJUSTMENT":
        return None, "§249.102 rule of construction: routed via reference fields to the referenced table's factor (step 3)"
    raise RuleParseError(f"{rule_id}: missing factor")


_MMA = re.compile(r"MMA=(Y|N)(\(([^)]*)\))?")


def _parse_mma(rule_id: str, notes: str) -> str:
    m = _MMA.search(notes)
    if not m:
        raise RuleParseError(f"{rule_id}: LCR notes lack the MMA= tag (spec 02 §10)")
    if m.group(1) == "N":
        return "N"
    detail = (m.group(3) or "").lower()
    if "day 1" in detail:
        return "Y_OPEN_DAY1"
    if "excluded" in detail:
        return "Y_OPEN_EXCLUDED"
    raise RuleParseError(f"{rule_id}: unrecognised MMA detail {m.group(0)!r}")


def _field_column(rule_id: str, key: str) -> str:
    key = key.strip()
    if key == "reporting_entity_type":
        return "reporting_entity"
    if key == "CID":
        return "counterparty"
    try:
        return schema.column_for(key)
    except KeyError as exc:
        raise RuleParseError(f"{rule_id}: unknown field {key!r} in other_field_filters") from exc


def _parse_row(framework: str, row: Mapping[str, str]) -> Rule:
    rid = row["rule_id"].strip()
    component = (row.get("lcr_component") or row.get("nsfr_component") or row.get("component") or "").strip()
    if not component:
        raise RuleParseError(f"{rid}: missing component")
    table = _table_code(rid, row["fr2052a_table"])
    pids = _parse_pids(rid, table, row["pid_filter"], row["product_filter"], framework)
    parse = _parse_lcr_expr if framework == "LCR" else _parse_nsfr_expr
    conds: list[Condition] = []
    table_cols = set(schema.table_columns(table))
    for col_name, column in (
        ("sub_product_filter", "sub_product"),
        ("counterparty_filter", "counterparty"),
        ("collateral_class_filter", "collateral_class"),
        ("maturity_bucket_filter", "maturity_bucket"),
    ):
        c = parse(rid, column, col_name, row[col_name])
        if c is not None:
            if column not in table_cols:
                raise RuleParseError(f"{rid}: {col_name} set but table {table} has no {column} field")
            conds.append(c)
    for kv in (x for x in row["other_field_filters"].split(";") if x.strip()):
        if "=" not in kv:
            raise RuleParseError(f"{rid}: malformed other_field_filters item {kv!r}")
        key, expr = kv.split("=", 1)
        column = _field_column(rid, key)
        if key.strip() == "reporting_entity_type":
            if framework != "LCR":
                raise RuleParseError(f"{rid}: reporting_entity_type outside LCR")
            conds.append(Condition("reporting_entity", key, expr, kind="entity_type", context_tokens=(expr.strip(),)))
            continue
        if column not in table_cols:
            raise RuleParseError(f"{rid}: field {key!r} is not in table {table}")
        c = parse(rid, column, key, expr)
        if c is not None:
            conds.append(c)
    # every sub-product literal must be valid for at least one product the rule applies to (App II-a)
    for c in conds:
        if c.column == "sub_product":
            allowed = set().union(*(vocab.sub_products(p) for p in pids))
            for lit in c.include or frozenset():  # EXCEPT literals that cannot occur are harmless (e.g. LCR001)
                if lit not in allowed:
                    raise RuleParseError(f"{rid}: sub-product {lit!r} is not a sub-product of {list(pids)}")
    amount = _parse_amount(rid, row["amount_field"])
    for c in amount.columns:
        if c not in table_cols:
            raise RuleParseError(f"{rid}: amount column {c} not in table {table}")
    factor_raw = row["rate_or_haircut"] if "rate_or_haircut" in row else row.get("factor", "")
    factor, factor_note = _parse_factor(rid, framework, component, factor_raw or "")
    notes = row.get("notes", "")
    mma = _parse_mma(rid, notes) if framework == "LCR" else None
    role = sign = None
    if framework == "NSFR" and component == "DERIVATIVES":
        m = re.search(r"role=([a-z_0-9]+)", notes)
        s = re.search(r"sign=([+-]?\d)", notes)
        if not m:
            raise RuleParseError(f"{rid}: DERIVATIVES row lacks role= in notes")
        role, sign = m.group(1), (int(s.group(1)) if s else None)
    item = column_letter = None
    if framework == "STWF" and component != "INFO":
        m = re.search(r"\[Item ([0-9a-z.]+), Column ([A-D])\]", row["appendix_table_no_or_title"])
        m2 = re.search(r"\[Item ([0-9a-z.]+)\]", row["appendix_table_no_or_title"])
        if m:
            item, column_letter = m.group(1), m.group(2)
        elif m2:
            item = m2.group(1)
        else:
            raise RuleParseError(f"{rid}: STWF title lacks [Item ..., Column ...]")
    return Rule(
        framework=framework, rule_id=rid, component=component, table=table, pids=pids, conditions=tuple(conds),
        amount=amount, factor=factor, cite=row.get("cfr_cite", ""), title=row.get("appendix_table_no_or_title", ""),
        description=row.get("description", ""), notes=notes, mma=mma, role=role, sign=sign, stwf_item=item,
        stwf_column=column_letter, factor_note=factor_note,
    )


@lru_cache(maxsize=None)
def load_rules(framework: str) -> tuple[Rule, ...]:
    """Parse every row of the framework's mapping CSV; raises RuleParseError on the first bad row."""
    framework = framework.upper()
    if framework not in FRAMEWORKS:
        raise RuleParseError(f"unknown framework {framework!r}")
    df = ref.mapping(framework)
    rules = tuple(_parse_row(framework, r) for r in df.to_dict(orient="records"))
    ids = [r.rule_id for r in rules]
    if len(set(ids)) != len(ids):
        raise RuleParseError(f"{framework}: duplicate rule ids")
    return rules


def load_all_rules() -> dict[str, tuple[Rule, ...]]:
    return {fw: load_rules(fw) for fw in FRAMEWORKS}


#: Components a supplementary rule may carry, per framework. ``INFO`` marks a record
#: class that is deliberately *not* an item of the framework (factor 0, no
#: contribution); the rule's ``rationale`` cites why (docs/decisions.md D-50).
SUPPLEMENTARY_COMPONENTS: dict[str, frozenset[str]] = {
    "LCR": frozenset({"OUTFLOW", "INFLOW", "INFO"}),
    "NSFR": frozenset({"ASF", "RSF", "INFO"}),
    "STWF": frozenset({"STWF", "INFO"}),
}


@lru_cache(maxsize=None)
def load_supplementary_rules(framework: str) -> tuple[Rule, ...]:
    """Parse the ``supplementary_rules.csv`` rows of ``framework`` (engine-added rules, not Fed-derived).

    Same grammar and checks as :func:`load_rules`; every row must carry a
    ``SUPP-`` rule id, a cite and a rationale, and its id must not collide with
    an Appendix rule.
    """
    framework = framework.upper()
    if framework not in FRAMEWORKS:
        raise RuleParseError(f"unknown framework {framework!r}")
    df = ref.supplementary_rules()
    out: list[Rule] = []
    for row in df[df["framework"] == framework].to_dict(orient="records"):
        rid = row["rule_id"].strip()
        if not rid.startswith("SUPP-"):
            raise RuleParseError(f"{rid}: supplementary rule ids must start with 'SUPP-'")
        if not row.get("cfr_cite", "").strip() or not row.get("rationale", "").strip():
            raise RuleParseError(f"{rid}: supplementary rules need a cfr_cite and a rationale")
        comp = row["component"].strip()
        if comp not in SUPPLEMENTARY_COMPONENTS[framework]:
            raise RuleParseError(f"{rid}: component {comp!r} not allowed for {framework} supplementary rules")
        r = _parse_row(framework, row)
        if comp == "INFO" and r.factor != 0.0:
            raise RuleParseError(f"{rid}: INFO rules must have factor 0")
        out.append(dataclasses.replace(r, source="SUPPLEMENTARY", rationale=row["rationale"].strip()))
    ids = [r.rule_id for r in out] + [r.rule_id for r in load_rules(framework)]
    if len(set(ids)) != len(ids):
        raise RuleParseError(f"{framework}: duplicate rule ids between the mapping table and supplementary_rules.csv")
    return tuple(out)


# ===================================================================== context
@dataclass(frozen=True)
class RuleContext:
    """Firm-specific resolution of scope and config tokens."""

    scope_entities: frozenset[str]
    entity_types: Mapping[str, str] = field(default_factory=dict)
    affil_us_di_subject_to_lcr: frozenset[str] = frozenset()
    affil_bank_not_us_or_not_lcr: frozenset[str] = frozenset()

    @classmethod
    def from_config(cls, cfg: FirmConfig) -> "RuleContext":
        types = {e.name: e.entity_type for e in cfg.legal_entities}
        types.setdefault(cfg.reporting_entity, cfg.reporting_entity_type)
        return cls(
            scope_entities=frozenset({cfg.reporting_entity}),
            entity_types=types,
            affil_us_di_subject_to_lcr=cfg.affiliates_us_di_subject_to_lcr(),
            affil_bank_not_us_or_not_lcr=cfg.affiliates_bank_not_us_or_not_lcr(),
        )

    def resolve(self, token: str) -> frozenset[str]:
        if token == "AFFIL_US_DI_SUBJECT_TO_LCR":
            return self.affil_us_di_subject_to_lcr
        if token == "AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR":
            return self.affil_bank_not_us_or_not_lcr
        if token in ("NSFR_ENTITY", "FR_Y15_FIRM"):
            return self.scope_entities
        raise RuleParseError(f"unknown context token {token!r}")


# ===================================================================== evaluation
def _isnull(s: pd.Series) -> np.ndarray:
    if s.dtype.kind in "fiu":
        return s.isna().to_numpy()
    return (s.isna() | (s.astype(str).str.strip() == "")).to_numpy()


class _Frame:
    """A snapshot table prepared for repeated rule evaluation (null masks cached)."""

    def __init__(self, table: str, df: pd.DataFrame) -> None:
        self.table = table
        if "record_id" not in df.columns:
            raise ValueError(f"table {table}: snapshot frames need a record_id column (schema.EXTENSION_COLUMNS)")
        self.df = df.reset_index(drop=True)
        self._null: dict[str, np.ndarray] = {}
        self._num: dict[str, np.ndarray] = {}

    def null(self, col: str) -> np.ndarray:
        if col not in self._null:
            self._null[col] = _isnull(self.df[col]) if col in self.df.columns else np.ones(len(self.df), bool)
        return self._null[col]

    def num(self, col: str) -> np.ndarray:
        if col not in self._num:
            if col in self.df.columns:
                self._num[col] = pd.to_numeric(self.df[col], errors="coerce").to_numpy(dtype=float)
            else:
                self._num[col] = np.full(len(self.df), np.nan)
        return self._num[col]

    def values(self, col: str) -> pd.Series:
        if col not in self.df.columns:
            return pd.Series([None] * len(self.df), dtype="object")
        return self.df[col]


def _cond_mask(c: Condition, fr: _Frame, ctx: RuleContext) -> np.ndarray:
    n = len(fr.df)
    if c.kind == "check":
        return np.ones(n, bool)
    if c.kind == "scope":
        return fr.values(c.column).isin(ctx.resolve(c.context_tokens[0])).to_numpy()
    if c.kind == "entity_type":
        want = c.context_tokens[0]
        ents = {e for e, t in ctx.entity_types.items() if t == want}
        return fr.values(c.column).isin(ents).to_numpy()
    null = fr.null(c.column)
    if c.numeric_op is not None:
        v = fr.num(c.column)
        op, x = c.numeric_op
        with np.errstate(invalid="ignore"):
            res = (v <= x) if op == "le" else (v > x)
        return res & ~np.isnan(v)
    vals = fr.values(c.column)
    include = c.include
    if c.context_tokens:
        extra: set[str] = set()
        for t in c.context_tokens:
            extra |= ctx.resolve(t)
        include = frozenset(extra) | (include or frozenset()) if include is not None else None
    inc = np.ones(n, bool) if include is None else vals.isin(include).to_numpy()
    exc = vals.isin(c.exclude).to_numpy() if c.exclude else np.zeros(n, bool)
    nonnull_ok = ~null & inc & ~exc
    null_ok = null & (c.include_null and not c.exclude_null)
    return nonnull_ok | null_ok


def _amount(rule: Rule, fr: _Frame, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Amounts for matched rows and a missing-amount flag."""
    a = rule.amount
    if a.kind == "field":
        v = fr.num(a.columns[0])[idx]
        return v, np.isnan(v)
    ma = fr.num("maturity_amount")[idx]
    if a.kind == "min":
        cv = fr.num("collateral_value")[idx]
        v = np.fmin(ma, cv)
        v = np.where(np.isnan(ma) | np.isnan(cv), np.nan, v)
        return v, np.isnan(v)
    if a.kind == "commitment_net":
        cv = np.nan_to_num(fr.num("collateral_value")[idx], nan=0.0)
        cc = fr.values("collateral_class").iloc[idx]
        w = np.where(cc.isin(COLLATERAL_SETS["L1"]).to_numpy(), 1.0, np.where(cc.isin(COLLATERAL_SETS["L2A"]).to_numpy(), 0.85, 0.0))
        v = np.maximum(0.0, ma - cv * w)
        return v, np.isnan(ma)
    if a.kind == "first_nonnull":
        mv = fr.num("market_value")[idx]
        v = np.where(np.isnan(mv), ma, mv)
        return v, np.isnan(v)
    raise AssertionError(a.kind)  # pragma: no cover


#: Record attributes carried on every match row (inputs for step 3).
MATCH_ATTRS = (
    "reporting_entity", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket",
    "effective_maturity_bucket", "forward_start_bucket", "currency", "insured", "internal", "internal_counterparty",
    "counterparty_id",
)
MATCH_COLUMNS = (
    "framework", "rule_id", "component", "table", "record_id", *MATCH_ATTRS, "amount_field", "amount", "factor",
    "weighted_amount", "amount_missing", "unsecured_excess", "mma", "role", "sign", "stwf_item", "stwf_column",
    "active", "superseded_by", "source",
)

#: Same-component precedence (winner rules listed per loser rule).
#: NSFR: spec 03 §12.3 step 4 and §14.C - T2 (capital, Loss Absorbency = Capital)
#: takes precedence over T24 / T36 (securities issued maturing < 1 year), which
#: have no Loss Absorbency filter.
PRECEDENCE: dict[str, dict[str, tuple[str, ...]]] = {
    "LCR": {},
    "NSFR": {"NSFR-024": ("NSFR-002",), "NSFR-036": ("NSFR-002",)},
    "STWF": {},
}


@dataclass
class EvaluationResult:
    """Evaluator output for one snapshot.

    ``matches`` has one row per (rule, matched record) with :data:`MATCH_COLUMNS`.
    ``records`` lists every record of the snapshot (table, record_id, product,
    primary amount) so coverage can be computed against the full universe.
    """

    matches: pd.DataFrame
    records: pd.DataFrame
    rules: dict[str, tuple[Rule, ...]]

    def rule_summary(self, framework: str | None = None) -> pd.DataFrame:
        """Per rule: matched record count, amount and weighted amount (active matches only)."""
        out = []
        for fw, rules in self.rules.items():
            if framework and fw != framework:
                continue
            m = self.matches[(self.matches["framework"] == fw) & self.matches["active"]]
            g = m.groupby("rule_id").agg(n_records=("record_id", "size"), amount=("amount", "sum"), weighted_amount=("weighted_amount", lambda s: s.sum(min_count=1)))
            for r in rules:
                row = g.loc[r.rule_id] if r.rule_id in g.index else None
                out.append(
                    {
                        "framework": fw, "rule_id": r.rule_id, "component": r.component, "table": r.table,
                        "factor": r.factor, "n_records": int(row["n_records"]) if row is not None else 0,
                        "amount": float(row["amount"]) if row is not None else 0.0,
                        "weighted_amount": (float(row["weighted_amount"]) if row is not None and pd.notna(row["weighted_amount"]) else (np.nan if r.factor is None and row is not None else 0.0)),
                        "description": r.description,
                    }
                )
        return pd.DataFrame(out)

    def component_totals(self, framework: str) -> pd.Series:
        """Sum of active weighted amounts by component (rules with factor None excluded and counted separately)."""
        m = self.matches[(self.matches["framework"] == framework) & self.matches["active"]]
        return m.groupby("component")["weighted_amount"].sum(min_count=1)

    def matched_ids(self, rule_id: str) -> list[str]:
        m = self.matches[(self.matches["rule_id"] == rule_id) & self.matches["active"]]
        return list(m["record_id"])


def _primary_amount(table: str, df: pd.DataFrame) -> pd.Series:
    for c in ("maturity_amount", "market_value", "maturity_amount_currency1"):
        if c in df.columns:
            v = pd.to_numeric(df[c], errors="coerce")
            if c == "maturity_amount" and "market_value" in df.columns:
                v = v.fillna(pd.to_numeric(df["market_value"], errors="coerce"))
            return v
    return pd.Series(np.nan, index=df.index)


def evaluate(
    snapshot: Mapping[str, pd.DataFrame],
    context: RuleContext,
    frameworks: Iterable[str] = FRAMEWORKS,
    supplementary: bool = False,
) -> EvaluationResult:
    """Apply all rules of ``frameworks`` to a snapshot (dict table -> DataFrame).

    Data must already be canonical (run :func:`liquidity_ews.schema.validate`
    first). Precedence (:data:`PRECEDENCE`) marks superseded matches
    ``active=False`` with ``superseded_by`` set; they are kept, not dropped.
    With ``supplementary=True`` the rules of ``supplementary_rules.csv`` are
    applied as well (step 3 ratio engines always do this); their match rows
    carry ``source = SUPPLEMENTARY``.
    """
    fws = tuple(f.upper() for f in frameworks)
    rules = {fw: load_rules(fw) + (load_supplementary_rules(fw) if supplementary else ()) for fw in fws}
    return evaluate_rules(snapshot, context, rules)


def evaluate_rules(
    snapshot: Mapping[str, pd.DataFrame],
    context: RuleContext,
    rules: Mapping[str, tuple[Rule, ...]],
) -> EvaluationResult:
    """Apply an explicit rule set ``{framework: rules}`` (used by :func:`evaluate` and by engines that
    evaluate derived rules, e.g. NSFR S.B.5/S.B.6 routing and the agent-cleared derivatives switch)."""
    fws = tuple(rules)
    frames = {t: _Frame(t, df) for t, df in snapshot.items() if t in vocab.tables()}
    chunks: list[pd.DataFrame] = []
    for fw in fws:
        for r in rules[fw]:
            fr = frames.get(r.table)
            if fr is None or fr.df.empty:
                continue
            mask = fr.values("product").isin(r.pids).to_numpy().copy()
            for c in r.conditions:
                if not mask.any():
                    break
                mask &= _cond_mask(c, fr, context)
            idx = np.flatnonzero(mask)
            if idx.size == 0:
                continue
            amt, missing = _amount(r, fr, idx)
            sub = fr.df.iloc[idx]
            data = {"framework": fw, "rule_id": r.rule_id, "component": r.component, "table": r.table, "record_id": sub["record_id"].to_numpy()}
            for a in MATCH_ATTRS:
                data[a] = sub[a].to_numpy() if a in sub.columns else np.full(idx.size, None, dtype=object)
            data["amount_field"] = r.amount.expr
            data["amount"] = amt
            data["factor"] = np.nan if r.factor is None else r.factor
            data["weighted_amount"] = amt * r.factor if r.factor is not None else np.full(idx.size, np.nan)
            data["amount_missing"] = missing
            if r.amount.kind == "min":
                ma, cv = fr.num("maturity_amount")[idx], fr.num("collateral_value")[idx]
                data["unsecured_excess"] = np.maximum(0.0, np.nan_to_num(ma) - np.nan_to_num(cv))
            else:
                data["unsecured_excess"] = np.nan
            data["mma"] = r.mma
            data["role"] = r.role
            data["sign"] = r.sign if r.sign is not None else np.nan
            data["stwf_item"] = r.stwf_item
            data["stwf_column"] = r.stwf_column
            data["active"] = True
            data["superseded_by"] = None
            data["source"] = r.source
            chunks.append(pd.DataFrame(data))
    matches = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame(columns=list(MATCH_COLUMNS))
    matches = matches.reindex(columns=list(MATCH_COLUMNS))
    matches["active"] = matches["active"].astype(bool)  # also for an empty frame (boolean indexing must keep the columns)
    if not matches.empty:
        _apply_precedence(matches)
    rec_chunks = []
    for t, fr in frames.items():
        d = fr.df
        rec_chunks.append(
            pd.DataFrame(
                {
                    "table": t, "record_id": d["record_id"].to_numpy(), "product": d["product"].to_numpy(),
                    "maturity_bucket": d["maturity_bucket"].to_numpy() if "maturity_bucket" in d.columns else None,
                    "counterparty": d["counterparty"].to_numpy() if "counterparty" in d.columns else None,
                    "collateral_class": d["collateral_class"].to_numpy() if "collateral_class" in d.columns else None,
                    "encumbrance_type": d["encumbrance_type"].to_numpy() if "encumbrance_type" in d.columns else None,
                    "amount": _primary_amount(t, d).to_numpy(),
                }
            )
        )
    records = pd.concat(rec_chunks, ignore_index=True) if rec_chunks else pd.DataFrame(columns=["table", "record_id", "product", "maturity_bucket", "counterparty", "collateral_class", "amount"])
    return EvaluationResult(matches=matches, records=records, rules=dict(rules))


def _apply_precedence(matches: pd.DataFrame) -> None:
    for fw, table in PRECEDENCE.items():
        for loser, winners in table.items():
            lm = (matches["framework"] == fw) & (matches["rule_id"] == loser)
            if not lm.any():
                continue
            wm = matches[(matches["framework"] == fw) & matches["rule_id"].isin(winners)]
            win_by_key = wm.groupby(["table", "record_id"])["rule_id"].first()
            keys = list(zip(matches.loc[lm, "table"], matches.loc[lm, "record_id"]))
            for i, k in zip(matches.index[lm], keys):
                if k in win_by_key.index:
                    matches.at[i, "active"] = False
                    matches.at[i, "superseded_by"] = win_by_key.loc[k]


# ===================================================================== coverage & overlap
FLOW_TABLES = ("I.U", "I.S", "I.O", "O.W", "O.S", "O.D", "O.O")
COVERAGE_REASONS: dict[str, str] = {
    "table_not_mapped": "no rule of this framework reads this table",
    "product_not_mapped": "no rule of this framework lists this product (PID)",
    "outside_horizon": "maturity outside the framework horizon (LCR: > 30 days, §249.33(a)(6) / §249.32; STWF: >= 1 year or perpetual, FR Y-15 G)",
    "not_wholesale_funding": "STWF covers wholesale funding; retail / small business counterparty not in an STWF table (App VII)",
    "appendix_v_double_count": "intentional double report under Appendix V (#4: loans in I.A at market value are mapped via I.U/I.S)",
    "not_hqla": "LCR: owned non-HQLA security; it is not in the HQLA amount and has no outflow (its contractual payments are inflows only via I.O, §249.33(c))",
    "open_maturity_no_inflow": "LCR: open-maturity asset - no contractual payment within 30 days, so no inflow (§249.31(a)(4), App VI MMA=Y(open excluded))",
    "derivative_collateral_via_sdc": "NSFR: securities encumbered as derivative VM/IM are captured through the S.DC derivatives rules (§249.107), not as I.A assets",
    "informational": "matched only by a supplementary INFO rule: deliberately not an item of this framework (cite and rationale in supplementary_rules.csv)",
    "unmatched": "in-scope record matched by no rule - mapping gap to review (spec 02 §15.16, spec 03 §14.B)",
}


def _reasons(fw: str, rec: pd.DataFrame, mapped_tables: set[str], mapped_pids: set[str]) -> np.ndarray:
    """Vectorised coverage reason for unmatched records (first applicable reason wins, D-35)."""
    t = rec["table"].astype(object).to_numpy()
    p = rec["product"].astype(object).to_numpy()
    mb = rec["maturity_bucket"].astype(object).to_numpy()
    cp = rec["counterparty"].astype(object).to_numpy()
    cc = rec["collateral_class"].astype(object).to_numpy()
    et = rec["encumbrance_type"].astype(object).to_numpy() if "encumbrance_type" in rec.columns else np.full(len(rec), None)
    isin = lambda a, s: np.isin(a, list(s)) if s else np.zeros(len(a), bool)  # noqa: E731
    conds = [
        ~isin(t, mapped_tables),
        ~isin(p, mapped_pids),
        (fw == "LCR") & isin(t, FLOW_TABLES) & isin(mb, buckets.GT30),
        (fw == "STWF") & isin(mb, buckets.NSFR_TOKENS["GE_1Y"]),
        (fw == "STWF") & isin(cp, ("Retail", "Small Business")),
        (t == "I.A") & isin(cc, COLLATERAL_SETS["NON_HQLA_LOANS"]),
        (fw == "LCR") & (t == "I.A") & (p == "I.A.1") & np.array([isinstance(x, str) for x in cc]) & ~isin(cc, COLLATERAL_SETS["HQLA"]),
        (fw == "LCR") & isin(t, ("I.U", "I.S", "I.O")) & (mb == buckets.OPEN),
        (fw == "NSFR") & (t == "I.A") & isin(et, ("Derivative VM", "Derivative IM and DFC")),
    ]
    names = ["table_not_mapped", "product_not_mapped", "outside_horizon", "outside_horizon", "not_wholesale_funding",
             "appendix_v_double_count", "not_hqla", "open_maturity_no_inflow", "derivative_collateral_via_sdc"]
    return np.select(conds, names, default="unmatched")


#: Coverage reasons that mean "explained": everything except ``unmatched``.
UNEXPLAINED_REASONS = frozenset({"unmatched"})


def coverage_report(result: EvaluationResult, framework: str, detail: bool = False) -> pd.DataFrame:
    """Records matching no (active) rule of ``framework``, grouped by table, product and reason.

    Nothing is dropped: every unmatched record is counted under one reason of
    :data:`COVERAGE_REASONS`. A record matched only by supplementary ``INFO``
    rules (deliberately not an item of the framework) gets reason
    ``informational`` and the INFO rule id(s) in ``rule_ids``. With
    ``detail=True`` one row per record is returned.
    """
    fw = framework.upper()
    rules = result.rules.get(fw) or load_rules(fw)
    scored = [r for r in rules if r.component != "INFO"]
    mapped_tables = {r.table for r in scored}
    mapped_pids = {p for r in scored for p in r.pids}
    m = result.matches[(result.matches["framework"] == fw) & result.matches["active"]]
    info = m[m["component"] == "INFO"]
    m = m[m["component"] != "INFO"]
    rec = result.records
    key = rec["table"].astype(str) + "|" + rec["record_id"].astype(str)
    matched = set(m["table"].astype(str) + "|" + m["record_id"].astype(str))
    um = rec[~key.isin(matched).to_numpy()].copy()
    cols = ["framework", "table", "product", "reason", "n_records", "amount", "explanation", "rule_ids"]
    dcols = ["framework", "table", "product", "record_id", "maturity_bucket", "counterparty", "collateral_class", "reason", "rule_ids", "amount"]
    if um.empty:
        return pd.DataFrame(columns=dcols if detail else cols)
    info_ids = (info.assign(k=info["table"].astype(str) + "|" + info["record_id"].astype(str)).groupby("k")["rule_id"]
                .agg(lambda s: "|".join(sorted(set(s)))) if not info.empty else pd.Series(dtype=object))
    ukey = um["table"].astype(str) + "|" + um["record_id"].astype(str)
    um["rule_ids"] = ukey.map(info_ids).to_numpy()
    um["reason"] = np.where(um["rule_ids"].notna(), "informational", _reasons(fw, um, mapped_tables, mapped_pids))
    um["rule_ids"] = um["rule_ids"].fillna("")
    um["framework"] = fw
    if detail:
        return um[dcols].reset_index(drop=True)
    g = um.groupby(["framework", "table", "product", "reason", "rule_ids"], dropna=False).agg(n_records=("record_id", "size"), amount=("amount", "sum")).reset_index()
    g["explanation"] = g["reason"].map(COVERAGE_REASONS)
    g["_t"] = g["product"].map(lambda p: (p.split(".")[0], p.split(".")[1], int(p.split(".")[2])) if isinstance(p, str) and p.count(".") == 2 else ("", "", 0))
    return g.sort_values(["_t", "reason"]).drop(columns="_t")[cols].reset_index(drop=True)


def coverage_summary(result: EvaluationResult, framework: str) -> dict[str, object]:
    """Counts: total records, matched, unmatched by reason."""
    fw = framework.upper()
    rep = coverage_report(result, fw)
    m = result.matches[(result.matches["framework"] == fw) & result.matches["active"]]
    matched = len(set(zip(m["table"], m["record_id"])))
    by_reason = rep.groupby("reason")["n_records"].sum().to_dict() if not rep.empty else {}
    m = m[m["component"] != "INFO"]
    matched = len(set(zip(m["table"], m["record_id"])))
    unexplained = int(rep.loc[rep["reason"].isin(UNEXPLAINED_REASONS), "n_records"].sum()) if not rep.empty else 0
    unexplained_amt = float(rep.loc[rep["reason"].isin(UNEXPLAINED_REASONS), "amount"].sum()) if not rep.empty else 0.0
    return {"framework": fw, "records": int(len(result.records)), "matched": int(matched), "unmatched": int(rep["n_records"].sum()) if not rep.empty else 0,
            "unmatched_by_reason": {k: int(v) for k, v in by_reason.items()}, "unexplained": unexplained, "unexplained_amount": unexplained_amt}


def overlap_report(result: EvaluationResult, framework: str) -> pd.DataFrame:
    """Records matched by more than one rule of the same component (before and after precedence).

    ``resolution`` is one of:

    * ``precedence`` - resolved by :data:`PRECEDENCE` (the losing match is inactive);
    * ``distinct_amount_fields`` - the rules weight different amount fields of
      the same record by design (e.g. App VI unwind tables (7)-(9): +Maturity
      Amount and -Collateral Value legs of one secured transaction);
    * ``distinct_roles`` - NSFR DERIVATIVES rules that feed different inputs of
      the §249.107 calculation (e.g. NSFR-102 potential valuation changes and
      NSFR-112 current derivative liabilities both read S.DC.2 by design);
    * ``unresolved`` - two active rules weight the same amount; a potential
      double count for review.
    """
    fw = framework.upper()
    m = result.matches[result.matches["framework"] == fw]
    cols = ["framework", "component", "table", "record_id", "product", "rule_ids", "amount_fields", "n_rules", "resolution", "superseded"]
    if m.empty:
        return pd.DataFrame(columns=cols)
    g = m.groupby(["component", "table", "record_id"])
    sizes = g.size()
    multi = sizes[sizes > 1].index
    if len(multi) == 0:
        return pd.DataFrame(columns=cols)
    sub = m.set_index(["component", "table", "record_id"]).loc[multi].reset_index()
    out = []
    for (comp, t, rid), grp in sub.groupby(["component", "table", "record_id"], sort=True):
        act = grp[grp["active"]]
        sup = grp[~grp["active"]]
        if len(act) <= 1 and len(sup) > 0:
            res = "precedence"
        elif act["amount_field"].nunique() == len(act):
            res = "distinct_amount_fields"
        elif act["role"].notna().all() and act["role"].nunique() == len(act):
            res = "distinct_roles"
        else:
            res = "unresolved"
        out.append(
            {
                "framework": fw, "component": comp, "table": t, "record_id": rid, "product": grp["product"].iloc[0],
                "rule_ids": "|".join(sorted(grp["rule_id"])), "amount_fields": "|".join(sorted(set(grp["amount_field"]))),
                "n_rules": len(grp), "resolution": res,
                "superseded": "|".join(f"{a}->{b}" for a, b in zip(sup["rule_id"], sup["superseded_by"])),
            }
        )
    return pd.DataFrame(out, columns=cols)


def overlap_summary(result: EvaluationResult, framework: str) -> pd.DataFrame:
    rep = overlap_report(result, framework)
    if rep.empty:
        return pd.DataFrame(columns=["framework", "component", "rule_ids", "resolution", "n_records"])
    return rep.groupby(["framework", "component", "rule_ids", "resolution"]).size().rename("n_records").reset_index()
