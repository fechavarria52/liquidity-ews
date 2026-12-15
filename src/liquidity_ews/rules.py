"""Match FR 2052a records to the Fed's mapping rules (LCR App VI, NSFR App VIII, STWF App VII).

Plain-English summary:
    The Fed's FR 2052a appendices say, row by row, which records feed which
    line of the LCR, NSFR and wSTWF ("product O.D.1, counterparty Retail,
    insured FDIC -> §249.32(a)(1), 3%"). Those rows live in three reference
    CSV files. This module reads every row, turns its filter text into a
    precise test, applies the tests to a snapshot, and returns one match row
    per (rule, record) with the amount and the weighted amount.

    What goes in: the mapping CSVs (``reference/lcr_mapping.csv``,
    ``nsfr_mapping.csv``, ``stwf_mapping.csv``, plus
    ``supplementary_rules.csv``), a snapshot, and a ``RuleContext`` (the
    firm-specific facts some rules need, from ``config/firm.yaml``). What
    comes out: an ``EvaluationResult`` (the match rows and the record list),
    plus coverage and overlap reports.

    What it deliberately does not do: assemble any ratio (see the
    "Regulatory basis" paragraphs below and ``lcr.py`` / ``nsfr.py`` /
    ``stwf.py``). It never edits the Fed-derived CSVs.

Regulatory basis:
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

Judgment calls: Decisions D-30 (fail loudly), D-31 (NULL semantics), D-32
(config-dependent tokens), D-33 (output shape), D-34 (precedence), D-35
(coverage reasons), D-50 (supplementary rules).

How it fits:
    Every ratio engine starts here; the forecast, ILST, reconciliation (which
    takes only the record-to-rule assignment from this module, Decision D-92)
    and lineage also use the match rows. The ``coverage`` CLI command
    (command-line interface) prints the coverage and overlap reports.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews coverage``

Vocabulary used below:
    * parse: read text (here, a CSV cell) and turn it into a structured
      object the program can use; a "parser" does that.
    * NULL: an empty cell (Decision D-07).
    * mask: a True/False column with one value per record; ``&`` combines
      two masks with "and", ``|`` with "or", ``~`` means "not".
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


# Reading tip: ``class RuleParseError(ValueError)`` defines a new kind of error
# based on Python's ValueError. ``raise RuleParseError("...")`` stops the run
# with that message, so a bad mapping row can never be skipped quietly (Decision D-30).
class RuleParseError(ValueError):
    """A mapping-table row could not be parsed. The message names the rule and the cell."""


# ===================================================================== sets
def _collateral_sets() -> dict[str, frozenset[str]]:
    """Appendix VI collateral-class groups (spec 02 §3.1 table).

    Output: a dictionary of set name -> collateral classes, e.g. "L1" -> the
    12 Level 1 classes from ``reference/asset_categories.csv``.
    The level counts (12 / 7 / 4) are checked against spec 02 §3.1 so a
    changed reference file is caught at start-up.
    """
    # Reading tip: ``frozenset(c for c, v in lvl.items() if v == "Level 1")`` is a
    # generator expression (a one-line loop producing values on demand) wrapped in
    # a frozenset (an unchangeable set): "every class whose level is Level 1".
    lvl = vocab.hqla_level_of()
    l1 = frozenset(c for c, v in lvl.items() if v == "Level 1")
    l2a = frozenset(c for c, v in lvl.items() if v == "Level 2a")
    l2b = frozenset(c for c, v in lvl.items() if v == "Level 2b")
    other = frozenset({"C-1", "P-1", "P-2", "LC-1", "LC-2", "Z-1"})
    # On sets, ``|`` is union (all members of either) and ``-`` removes members.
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
# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with
# @ that adds behaviour to the definition below) that makes the class a
# dataclass (a simple named container for related fields) which cannot be
# changed after creation. Parsed rules are frozen so nothing can alter them.
@dataclass(frozen=True)
class Condition:
    """One field filter. NULL handling is explicit: ``include_null`` / ``exclude_null``.

    ``include=None`` means "any non-NULL value". ``context_tokens`` are resolved
    from :class:`RuleContext` at evaluation time (added to ``include``).
    ``kind`` is "filter", "scope" (reporting-entity scope token), "entity_type"
    (App VI table 21) or "check" (not a filter; recorded only).

    Example: the LCR cell ``counterparty_filter = "Bank|Broker-Dealer"`` becomes
    ``Condition(column="counterparty", include={"Bank", "Broker-Dealer"})``;
    the NSFR cell ``risk_weight = "LE:0.2"`` becomes ``numeric_op=("le", 0.2)``.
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
    """The ``amount_field`` of a rule. kinds: field, min, commitment_net, first_nonnull.

    Example: "MIN(Maturity Amount, Collateral Value)" (secured transactions)
    has kind "min" and reads the two columns ``maturity_amount`` and
    ``collateral_value``.
    """

    expr: str
    kind: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    """One parsed mapping row: which records it selects, which amount it reads, its factor and its cite.

    ``factor`` is the run-off / inflow rate, haircut, ASF / RSF factor or
    wSTWF weight exactly as given in the CSV. It is None only where the spec
    allows a blank (Decision D-30), with the reason in ``factor_note``.
    Reading tip: ``str | None = None`` is a type union with a default: text,
    or None when not given.
    """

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
    """Return the canonical spelling of a value written in a rule (vocab.py, Decisions D-01 to D-09).

    Reading tip: ``try: ... except X as exc: raise Y from exc`` catches one kind
    of error and re-raises it as another, keeping the original as the cause.
    """
    try:
        if column in ("internal_counterparty", "reporting_entity"):
            return lit
        return vocab.canonical(column, lit)
    except vocab.UnknownValueError as exc:
        raise RuleParseError(f"{rule_id}: {exc}") from exc


def _parse_lcr_expr(rule_id: str, column: str, source: str, expr: str) -> Condition | None:
    """Parse one LCR (App VI dialect) filter cell into a ``Condition``; blank gives None (no filter).

    Grammar (spec 02 §14): ``A|B`` any of; ``X EXCEPT Y``; ``{ANY}`` includes
    NULL; ``NULL``; set tokens such as ``{L1}`` or ``{LE30}``.
    Example: ``"{ANY} EXCEPT Retail|Small Business"`` keeps every counterparty
    (including NULL) except retail and small business (Decision D-31).
    """
    expr = expr.strip()
    if expr == "":
        return None
    parts = expr.split(" EXCEPT ")
    if len(parts) > 2:
        raise RuleParseError(f"{rule_id}: more than one EXCEPT in {source}={expr!r}")

    def terms(part: str) -> tuple[frozenset[str] | None, bool, tuple[str, ...]]:
        """Parse one side of EXCEPT: (values or None for "any", NULL allowed?, config tokens)."""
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
    """Parse one NSFR / STWF (App VIII / VII dialect) filter cell into a ``Condition``.

    Grammar (spec 03 §12.2): ``IS_NULL``, ``NOT_NULL``, ``IN:a|b``,
    ``NOT_IN:a|b``, ``LE:x`` / ``GT:x``, maturity tokens such as ``LT_6M``.
    Example: ``"NOT_IN:Retail|Small Business"`` lets a NULL counterparty
    through (Decision D-31), so an unreported counterparty counts as wholesale.
    """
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
    # A regex (regular expression: a compact text pattern) for "LE:0.2" / "GT:0.5".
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


# CSV amount-field names -> snapshot column names.
_AMOUNT_COLUMNS = {
    "Maturity Amount": "maturity_amount",
    "Market Value": "market_value",
    "Collateral Value": "collateral_value",
    "Forward Start Amount": "forward_start_amount",
}
# The exact amount expression used by App VI for committed facilities secured by
# HQLA (§249.32(e)): only the undrawn amount not covered by Level 1 (100%) or
# Level 2A (85%) collateral is an outflow. The 1.00 / 0.85 here are copied from
# the CSV text, and ``_amount`` below applies them.
_COMMITMENT_EXPR = (
    "MAX(0,Maturity Amount - SECURING_HQLA) where SECURING_HQLA = Collateral Value x "
    "(1.00 if Collateral Class in {L1}; 0.85 if in {L2A}; else 0)"
)


def _parse_amount(rule_id: str, expr: str) -> AmountSpec:
    """Turn a rule's ``amount_field`` text into an ``AmountSpec``; unknown text raises (Decision D-30)."""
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
    """Table code from a CSV cell, e.g. "Outflows-Secured (O.S)" -> "O.S"."""
    raw = raw.strip()
    if raw in vocab.tables():
        return raw
    m = _TABLE_CODE.search(raw)
    if m and m.group(1) in vocab.tables():
        return m.group(1)
    raise RuleParseError(f"{rule_id}: unknown fr2052a_table {raw!r}")


def _parse_pids(rule_id: str, table: str, pid_filter: str, product_filter: str, framework: str) -> tuple[str, ...]:
    """Product ids (PIDs, e.g. "O.D.1") of a rule, checked to exist and to belong to the rule's table.

    For the LCR the product names in the CSV must also match the PIDs' names,
    a cross-check against typos in the mapping.
    """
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
    """The rule's factor as a number, or (None, reason) for the blanks the spec allows (Decision D-30).

    Allowed blanks: LCR171-173 (§249.32(k) foreign central bank, rate set in
    config), NSFR DERIVATIVES rows (inputs to §249.107) and NSFR ADJUSTMENT
    rows (§249.102 routing). Any other blank raises.
    """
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
    """Read the maturity mismatch add-on tag (§249.30(b)) from an LCR row's notes.

    Example: notes containing "MMA=Y(open = day 1)" give "Y_OPEN_DAY1";
    "MMA=N" gives "N". A missing tag raises (spec 02 §10).
    """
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
    """Snapshot column for a field name used in ``other_field_filters`` (e.g. "Insured" -> "insured")."""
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
    """Parse one CSV row into a ``Rule``, checking every field against the table's schema.

    Steps: table and PIDs; the four standard filters; the free-form
    ``other_field_filters``; sub-product literals valid for the PIDs
    (Appendix II-a); amount field; factor; LCR add-on tag; NSFR derivative
    role; STWF item and column.
    """
    rid = row["rule_id"].strip()
    component = (row.get("lcr_component") or row.get("nsfr_component") or row.get("component") or "").strip()
    if not component:
        raise RuleParseError(f"{rid}: missing component")
    table = _table_code(rid, row["fr2052a_table"])
    pids = _parse_pids(rid, table, row["pid_filter"], row["product_filter"], framework)
    parse = _parse_lcr_expr if framework == "LCR" else _parse_nsfr_expr
    conds: list[Condition] = []
    table_cols = set(schema.table_columns(table))
    # Step 1: the four standard filter columns of the CSV.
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
    # Step 2: other_field_filters, written "Field=expr; Field=expr".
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
    # Step 3: every sub-product literal must be valid for at least one product the rule applies to (App II-a)
    for c in conds:
        if c.column == "sub_product":
            allowed = set().union(*(vocab.sub_products(p) for p in pids))
            for lit in c.include or frozenset():  # EXCEPT literals that cannot occur are harmless (e.g. LCR001)
                if lit not in allowed:
                    raise RuleParseError(f"{rid}: sub-product {lit!r} is not a sub-product of {list(pids)}")
    # Step 4: amount field, factor and the framework-specific tags.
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


# Reading tip: ``@lru_cache`` is a decorator that remembers the result of the
# first call, so the CSV is parsed once per run and later calls are instant.
@lru_cache(maxsize=None)
def load_rules(framework: str) -> tuple[Rule, ...]:
    """Parse every row of the framework's mapping CSV; raises RuleParseError on the first bad row.

    Example: ``load_rules("LCR")`` returns the 212 App VI rules.
    """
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
    """All 458 Fed-derived rules, keyed by framework."""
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
    """Firm-specific resolution of scope and config tokens (Decision D-32).

    Some App VI / VIII rows depend on facts about the firm, e.g. "Internal
    Counterparty is a U.S. depository institution affiliate subject to the
    LCR". Those facts come from the legal-entity master in ``config/firm.yaml``.
    """

    scope_entities: frozenset[str]
    entity_types: Mapping[str, str] = field(default_factory=dict)
    affil_us_di_subject_to_lcr: frozenset[str] = frozenset()
    affil_bank_not_us_or_not_lcr: frozenset[str] = frozenset()

    # Reading tip: ``@classmethod`` marks an alternative way to build the object;
    # call it as ``RuleContext.from_config(firm)``.
    @classmethod
    def from_config(cls, cfg: FirmConfig) -> "RuleContext":
        """Build the context from the firm configuration."""
        types = {e.name: e.entity_type for e in cfg.legal_entities}
        types.setdefault(cfg.reporting_entity, cfg.reporting_entity_type)
        return cls(
            scope_entities=frozenset({cfg.reporting_entity}),
            entity_types=types,
            affil_us_di_subject_to_lcr=cfg.affiliates_us_di_subject_to_lcr(),
            affil_bank_not_us_or_not_lcr=cfg.affiliates_bank_not_us_or_not_lcr(),
        )

    def resolve(self, token: str) -> frozenset[str]:
        """The set of entity names a config or scope token stands for."""
        if token == "AFFIL_US_DI_SUBJECT_TO_LCR":
            return self.affil_us_di_subject_to_lcr
        if token == "AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR":
            return self.affil_bank_not_us_or_not_lcr
        if token in ("NSFR_ENTITY", "FR_Y15_FIRM"):
            return self.scope_entities
        raise RuleParseError(f"unknown context token {token!r}")


# ===================================================================== evaluation
def _isnull(s: pd.Series) -> np.ndarray:
    """True where a column is NULL: missing, or text that is empty after trimming (Decision D-07)."""
    # ``dtype.kind in "fiu"`` means the column holds numbers (float, int, unsigned).
    if s.dtype.kind in "fiu":
        return s.isna().to_numpy()
    return (s.isna() | (s.astype(str).str.strip() == "")).to_numpy()


class _Frame:
    """A snapshot table prepared for repeated rule evaluation (null masks cached).

    Hundreds of rules test the same columns, so each column's NULL mask and
    numeric version are computed once and remembered (cached).
    Reading tip: ``__init__`` is the method that runs when the object is created.
    """

    def __init__(self, table: str, df: pd.DataFrame) -> None:
        """Wrap one snapshot table for fast rule evaluation; the record_id column is required, and NULL and numeric views are cached per column."""
        self.table = table
        if "record_id" not in df.columns:
            raise ValueError(f"table {table}: snapshot frames need a record_id column (schema.EXTENSION_COLUMNS)")
        self.df = df.reset_index(drop=True)
        self._null: dict[str, np.ndarray] = {}
        self._num: dict[str, np.ndarray] = {}

    def null(self, col: str) -> np.ndarray:
        """NULL mask of a column (a missing column counts as all NULL)."""
        if col not in self._null:
            self._null[col] = _isnull(self.df[col]) if col in self.df.columns else np.ones(len(self.df), bool)
        return self._null[col]

    def num(self, col: str) -> np.ndarray:
        """A column as numbers; text that is not a number becomes NaN ("not a number", i.e. missing)."""
        if col not in self._num:
            if col in self.df.columns:
                self._num[col] = pd.to_numeric(self.df[col], errors="coerce").to_numpy(dtype=float)
            else:
                self._num[col] = np.full(len(self.df), np.nan)
        return self._num[col]

    def values(self, col: str) -> pd.Series:
        """A column's raw values (all None if the table has no such column)."""
        if col not in self.df.columns:
            return pd.Series([None] * len(self.df), dtype="object")
        return self.df[col]


def _cond_mask(c: Condition, fr: _Frame, ctx: RuleContext) -> np.ndarray:
    """Apply one condition to a whole table at once: True for each record that passes.

    NULL handling follows Decision D-31: a NULL value passes only if the
    condition explicitly allows NULL; numeric tests never pass NULL.
    """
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
        # Reading tip: ``with ...:`` opens a context manager (a setting that applies
        # only inside the indented block); here it silences numpy warnings about NaN.
        with np.errstate(invalid="ignore"):
            res = (v <= x) if op == "le" else (v > x)
        return res & ~np.isnan(v)
    vals = fr.values(c.column)
    include = c.include
    # Config tokens (e.g. AFFIL_US_DI_SUBJECT_TO_LCR) add the firm's entity names to the allowed values.
    if c.context_tokens:
        extra: set[str] = set()
        for t in c.context_tokens:
            extra |= ctx.resolve(t)
        include = frozenset(extra) | (include or frozenset()) if include is not None else None
    # Non-NULL rows pass if included and not excluded; NULL rows pass only if NULL is allowed.
    inc = np.ones(n, bool) if include is None else vals.isin(include).to_numpy()
    exc = vals.isin(c.exclude).to_numpy() if c.exclude else np.zeros(n, bool)
    nonnull_ok = ~null & inc & ~exc
    null_ok = null & (c.include_null and not c.exclude_null)
    return nonnull_ok | null_ok


def _amount(rule: Rule, fr: _Frame, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Amounts for matched rows and a missing-amount flag.

    Example ("min" kind, secured funding): maturity amount 100, collateral
    value 80 gives 80. Example ("commitment_net", §249.32(e)): undrawn 100
    secured by Level 2A collateral worth 40 gives max(0, 100 - 0.85 x 40) = 66.
    """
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
    # The 1.0 / 0.85 weights mirror the App VI amount expression ``_COMMITMENT_EXPR`` above;
    # they are the §249.21(b)(1)-(2) shares of fair value that count, read from
    # ``reference/regulatory_parameters.csv``.
    if a.kind == "commitment_net":
        cv = np.nan_to_num(fr.num("collateral_value")[idx], nan=0.0)
        cc = fr.values("collateral_class").iloc[idx]
        w1, w2a = ref.parameter("lcr_haircut_factor_level1"), ref.parameter("lcr_haircut_factor_level2a")
        w = np.where(cc.isin(COLLATERAL_SETS["L1"]).to_numpy(), w1, np.where(cc.isin(COLLATERAL_SETS["L2A"]).to_numpy(), w2a, 0.0))
        v = np.maximum(0.0, ma - cv * w)
        return v, np.isnan(ma)
    if a.kind == "first_nonnull":
        mv = fr.num("market_value")[idx]
        v = np.where(np.isnan(mv), ma, mv)
        return v, np.isnan(v)
    # Cannot happen (the parser only creates the four kinds above); "pragma: no cover"
    # tells the test-coverage tool not to count this line.
    raise AssertionError(a.kind)  # pragma: no cover


#: Record attributes carried on every match row (inputs for step 3).
MATCH_ATTRS = (
    "reporting_entity", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket",
    "effective_maturity_bucket", "forward_start_bucket", "currency", "insured", "internal", "internal_counterparty",
    "counterparty_id",
)
# Columns of the match table. ``*MATCH_ATTRS`` unpacks (inserts) the tuple's items here.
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
        """Per rule: matched record count, amount and weighted amount (active matches only).

        Every rule appears, including rules that matched nothing (zero rows).
        """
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
        """Record ids actively matched by one rule (used in tests and lineage)."""
        m = self.matches[(self.matches["rule_id"] == rule_id) & self.matches["active"]]
        return list(m["record_id"])


def _primary_amount(table: str, df: pd.DataFrame) -> pd.Series:
    """The main amount of each record, for coverage totals: maturity amount, else market value."""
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
    # Fed-derived rules, plus the engine-added supplementary rules when asked (Decision D-50).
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
            # Step 1: start with records of the rule's products (PIDs), then
            # narrow by each condition in turn (stop early if nothing is left).
            mask = fr.values("product").isin(r.pids).to_numpy().copy()
            for c in r.conditions:
                if not mask.any():
                    break
                mask &= _cond_mask(c, fr, context)
            idx = np.flatnonzero(mask)
            if idx.size == 0:
                continue
            # Step 2: amounts and weighted amounts (amount x factor) for the matched records.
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
            # Step 3: for secured rows, keep the uncovered part (maturity amount minus
            # collateral value) so lcr.py can route it (Decision D-44).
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
    # Step 4: stack all rules' matches into one table (``pd.concat`` appends tables
    # under each other) and apply precedence (Decision D-34).
    matches = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame(columns=list(MATCH_COLUMNS))
    matches = matches.reindex(columns=list(MATCH_COLUMNS))
    matches["active"] = matches["active"].astype(bool)  # also for an empty frame (boolean indexing must keep the columns)
    if not matches.empty:
        _apply_precedence(matches)
    # Step 5: the full record list, so coverage can find records no rule matched.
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
    """Mark a losing match inactive where a winning rule matched the same record (Decision D-34).

    Example: an O.W.11 capital instrument matched by both NSFR-002 (capital)
    and NSFR-024 keeps NSFR-002; the NSFR-024 row stays in the table with
    ``active = False`` and ``superseded_by = "NSFR-002"``.
    The table is changed in place (nothing is returned).
    """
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
# Inflow and outflow tables (the "flow" tables, as opposed to stock tables such as I.A).
FLOW_TABLES = ("I.U", "I.S", "I.O", "O.W", "O.S", "O.D", "O.O")
# Every reason a record may legitimately match no rule, with the cite (Decision D-35).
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
    # Reading tip: ``lambda a, s: ...`` is a small unnamed function; "# noqa" silences a style-checker warning.
    isin = lambda a, s: np.isin(a, list(s)) if s else np.zeros(len(a), bool)  # noqa: E731
    # One condition per reason, in priority order; ``np.select`` picks the first True one.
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
    """Counts: total records, matched, unmatched by reason, and the unexplained count and amount (target: 0)."""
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
    """The overlap report counted by rule combination and resolution."""
    rep = overlap_report(result, framework)
    if rep.empty:
        return pd.DataFrame(columns=["framework", "component", "rule_ids", "resolution", "n_records"])
    return rep.groupby(["framework", "component", "rule_ids", "resolution"]).size().rename("n_records").reset_index()
