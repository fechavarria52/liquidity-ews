"""Describe the FR 2052a tables (fields, column names, types) and validate snapshot records against the instructions.

Plain-English summary:
    A schema is the agreed shape of a table: which columns it has, what type
    each holds, which are mandatory and which values are allowed. This
    module holds that shape for the 13 FR 2052a tables (plus Comments), and
    :func:`validate` checks a table of records against it, returning a list
    of findings (errors and warnings) with the record id, column and value.

    What goes in: one snapshot table (a DataFrame: a table of rows and
    columns, like a spreadsheet tab, from the pandas library) and optionally
    the firm configuration. What comes out: a list of ``Finding`` objects; an
    empty list means clean. Validation never changes data (Decision D-09);
    :func:`normalize_frame` is the explicit opt-in that rewrites known alias
    spellings, and reports each change.

Regulatory basis:
    FR 2052a Appendix I (field list, mandatory fields, aggregation of
    identical rows, 0.01 reporting floor), Appendix II-a to II-d (sub-products,
    counterparty groups, collateral classes, forward-start exclusions),
    Appendix III / IV-a (value lists), Appendix IV-b (bucket tailoring).
    Decisions D-15 (mandatory-field reliefs), D-16 (duplicate rows), D-17
    (extension columns), D-24 (counterparty_id).

How it fits:
    Called by the ``validate`` CLI command on every snapshot, and by tests;
    rules.py and the engines assume validated (canonical) data.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews validate --all``

Column naming: each FR 2052a field gets one snake_case column name (see
:data:`FIELD_TO_COLUMN`); e.g. "Maturity Bucket" -> ``maturity_bucket``,
"Sub-Product 2" -> ``sub_product2``, "G-SIB" -> ``gsib``. Value spellings are the
canonical ones of :mod:`liquidity_ews.vocab`.

Two **extension columns** that are *not* FR 2052a fields are allowed
(:data:`EXTENSION_COLUMNS`):

* ``record_id`` - unique row identifier within a snapshot table (needed to
  report rule matches per record);
* ``counterparty_id`` - an anonymised synthetic single-name identifier on
  tables that carry a Counterparty field (spec 04 B.1, EWI-15). It must be
  dropped from any 2052a-shaped export (:func:`to_fr2052a_shape`).

:func:`validate` checks a table DataFrame against the Appendix I field list
(``fields.csv``), Appendix II-a sub-products, II-b counterparty groups, II-c
collateral classes, II-d forward-start exclusions, Appendix III/IV value
lists and the Appendix IV-b bucket tailoring for the firm's category.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Iterable

import numpy as np
import pandas as pd

from . import buckets, reference_data as ref, vocab
from .config import FirmConfig

# Reading tip: ``# noqa: F401`` tells the style checker (linter) that importing
# names without using them here is deliberate.
# Re-export bucket helpers so ``schema`` is the single entry point (step 3 relies on them).
from .buckets import (  # noqa: F401
    BUCKETS, GT30, LE30, NSFR_TOKENS, STWF_TOKENS, allowed_buckets, bucket_for_days, bucket_midpoint_days,
    bucket_order, bucket_range, is_le30, sort_buckets,
)

FIELD_TO_COLUMN: dict[str, str] = {
    "Reporting Entity": "reporting_entity",
    "Product": "product",
    "Sub-Product": "sub_product",
    "Sub-Product 2": "sub_product2",
    "Market Value": "market_value",
    "Lendable Value": "lendable_value",
    "Maturity Bucket": "maturity_bucket",
    "Forward Start Amount": "forward_start_amount",
    "Forward Start Bucket": "forward_start_bucket",
    "Collateral Class": "collateral_class",
    "Collateral Value": "collateral_value",
    "Treasury Control": "treasury_control",
    "Accounting Designation": "accounting_designation",
    "Effective Maturity Bucket": "effective_maturity_bucket",
    "Encumbrance Type": "encumbrance_type",
    "Internal": "internal",
    "Internal Counterparty": "internal_counterparty",
    "Business Line": "business_line",
    "Currency": "currency",
    "Converted": "converted",
    "Counterparty": "counterparty",
    "G-SIB": "gsib",
    "Maturity Amount": "maturity_amount",
    "Maturity Optionality": "maturity_optionality",
    "Risk Weight": "risk_weight",
    "Unencumbered": "unencumbered",
    "Settlement": "settlement",
    "Loss Absorbency": "loss_absorbency",
    "Rehypothecated": "rehypothecated",
    "Insured": "insured",
    "Trigger": "trigger",
    "Collateral Level": "collateral_level",
    "Netting Eligible": "netting_eligible",
    "Collection Reference": "collection_reference",
    "Product Reference": "product_reference",
    "Sub-Product Reference": "sub_product_reference",
    "Maturity Amount Currency 1": "maturity_amount_currency1",
    "Maturity Amount Currency 2": "maturity_amount_currency2",
    "Forward Start Amount Currency 1": "forward_start_amount_currency1",
    "Forward Start Amount Currency 2": "forward_start_amount_currency2",
    "Foreign Exchange Option Direction": "fx_option_direction",
    "Currency 1": "currency1",
    "Currency 2": "currency2",
    "Collection": "collection",
    "Comments": "comments",
}
COLUMN_TO_FIELD: dict[str, str] = {v: k for k, v in FIELD_TO_COLUMN.items()}

#: Aliases used for field names in the mapping CSVs (nsfr/stwf use Title Case, lcr snake_case).
FIELD_NAME_ALIASES: dict[str, str] = {"Sub-Product2": "sub_product2", "sub_product2": "sub_product2"}

EXTENSION_COLUMNS: tuple[str, ...] = ("record_id", "counterparty_id")
NOT_2052A_NOTE = "record_id and counterparty_id are synthetic extension columns, NOT FR 2052a fields"

#: The Comments table is part of the report but not one of the 13 data tables.
COMMENTS_TABLE = "Comments"


def column_for(field_name: str) -> str:
    """Canonical column for an FR 2052a field name (Title Case or snake_case); raises KeyError if unknown."""
    if field_name in FIELD_NAME_ALIASES:
        return FIELD_NAME_ALIASES[field_name]
    if field_name in FIELD_TO_COLUMN:
        return FIELD_TO_COLUMN[field_name]
    if field_name in COLUMN_TO_FIELD:
        return field_name
    raise KeyError(f"unknown FR 2052a field {field_name!r}")


# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with @
# that adds behaviour) making the class a dataclass (a simple named container
# for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class FieldSpec:
    """One field of one table, from ``reference/fields.csv`` (Appendix I)."""

    table: str
    field: str
    column: str
    data_type: str  # text | numeric | percent | boolean
    required: str  # mandatory | dependent


@lru_cache(maxsize=None)
def table_fields(table: str) -> tuple[FieldSpec, ...]:
    """Appendix I field list of ``table`` (fields.csv), in order."""
    df = ref.fields()
    rows = df[df["table"] == table]
    if rows.empty:
        raise KeyError(f"unknown FR 2052a table {table!r}")
    return tuple(FieldSpec(table, r["field_name"], column_for(r["field_name"]), r["data_type"], r["required"]) for _, r in rows.iterrows())


def all_tables() -> tuple[str, ...]:
    """The 13 data tables plus Comments."""
    return vocab.tables() + (COMMENTS_TABLE,)


@lru_cache(maxsize=None)
def table_columns(table: str) -> tuple[str, ...]:
    """Ordered columns of a snapshot table: record_id, the 2052a fields, then counterparty_id if applicable."""
    cols = [f.column for f in table_fields(table)]
    out = ["record_id"] + cols
    if "counterparty" in cols:
        out.append("counterparty_id")
    return tuple(out)


@lru_cache(maxsize=None)
def numeric_columns(table: str) -> tuple[str, ...]:
    """Columns of a table that hold numbers (amounts, percentages)."""
    return tuple(f.column for f in table_fields(table) if f.data_type in ("numeric", "percent"))


def empty_frame(table: str) -> pd.DataFrame:
    """An empty, correctly typed DataFrame for ``table``."""
    cols = table_columns(table)
    num = set(numeric_columns(table))
    return pd.DataFrame({c: pd.Series(dtype="float64" if c in num else "object") for c in cols})


def coerce_types(table: str, df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with numeric fields as float64 and text fields as object with None for NULL.

    Empty strings are NULL (spec 03 §12.3 step 2). Unparseable numbers become NaN
    and are reported by :func:`validate` (it is called on the raw frame).
    """
    out = df.copy()
    num = set(numeric_columns(table))
    # ``errors="coerce"`` turns text that is not a number into NaN ("not a number", i.e. missing).
    for c in out.columns:
        if c in num:
            out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
        else:
            s = out[c].astype("object")
            s = s.where(~(s.isna() | (s.astype(str).str.strip() == "")), None)
            out[c] = s.map(lambda v: v if v is None else str(v)).astype("object")
    return out


def to_fr2052a_shape(table: str, df: pd.DataFrame) -> pd.DataFrame:
    """Drop the extension columns so the frame contains FR 2052a fields only (spec 04 B.1)."""
    return df[[c for c in df.columns if c not in EXTENSION_COLUMNS]].copy()


# ===================================================================== findings
@dataclass(frozen=True)
class Finding:
    """One validation result. ``severity`` is "error" or "warning".

    ``code`` is a short stable identifier such as ``E_MANDATORY_NULL``; the
    E_ / W_ prefix repeats the severity.
    """

    severity: str
    code: str
    table: str
    message: str
    record_id: str | None = None
    product: str | None = None
    column: str | None = None
    value: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """The finding as a dictionary (field name -> value)."""
        return asdict(self)


def findings_frame(findings: Iterable[Finding]) -> pd.DataFrame:
    """Validation findings as a table, one row per finding."""
    cols = ["severity", "code", "table", "product", "column", "value", "record_id", "message"]
    rows = [f.to_dict() for f in findings]
    return pd.DataFrame(rows, columns=cols)


# ===================================================================== helpers
def _null(s: pd.Series) -> pd.Series:
    """True where a value is NULL: missing, or blank text (Decision D-07)."""
    if s.dtype.kind in "fiu":
        return s.isna()
    return s.isna() | (s.astype(str).str.strip() == "")


def _rid(df: pd.DataFrame) -> pd.Series:
    """Record ids to quote in findings ("row0", "row1", ... if the table has none)."""
    if "record_id" in df.columns:
        return df["record_id"].astype(str)
    return pd.Series([f"row{i}" for i in range(len(df))], index=df.index)


class _Collector:
    """Gathers findings for one table, capping each check at ``max_per_check`` rows so output stays readable."""

    def __init__(self, table: str, df: pd.DataFrame, max_per_check: int) -> None:
        """Start collecting findings for one table; ``max_per_check`` caps the findings kept per check."""
        self.table = table
        self.df = df
        self.rid = _rid(df)
        self.prod = df["product"].astype(str) if "product" in df.columns else pd.Series([None] * len(df), index=df.index)
        self.out: list[Finding] = []
        self.max_per_check = max_per_check

    def add_mask(self, mask: pd.Series, severity: str, code: str, column: str | None, msg: str) -> None:
        """Add one finding per row where ``mask`` (a True/False column) is True, quoting the offending value."""
        idx = mask[mask.fillna(False).astype(bool)].index
        n = len(idx)
        for k, i in enumerate(idx):
            if k >= self.max_per_check:
                self.out.append(Finding(severity, code, self.table, f"{n - k} more rows with the same finding suppressed", None, None, column, None))
                break
            val = None
            if column is not None and column in self.df.columns:
                v = self.df.at[i, column]
                val = None if (v is None or (isinstance(v, float) and np.isnan(v))) else str(v)
            self.out.append(Finding(severity, code, self.table, msg, self.rid.at[i], self.prod.at[i], column, val))

    def add(self, severity: str, code: str, msg: str, column: str | None = None) -> None:
        """Add one table-level finding (not tied to a row)."""
        self.out.append(Finding(severity, code, self.table, msg, None, None, column, None))


# Mandatory-field reliefs stated in the field definitions (spec 01 §2.2).
def _mandatory_relief(table: str, column: str, df: pd.DataFrame) -> pd.Series:
    """Rows where a mandatory field may legitimately be NULL (Decision D-15).

    Example: in O.S, "Rehypothecated" is "not set for unsettled trades", so an
    unsettled O.S.7 record with Rehypothecated blank is not an error.
    """
    none = pd.Series(False, index=df.index)
    fs_set = ~_null(df["forward_start_bucket"]) if "forward_start_bucket" in df.columns else none
    if table == "I.S" and column == "unencumbered":
        # "Not set if unsettled or pre-positioned at a central bank or FHLB"
        return fs_set
    if table == "O.S" and column == "rehypothecated":
        # "Not set for unsettled trades"
        unsettled = df["sub_product"].isin(["Unsettled - Regular Way", "Unsettled - Forward"]) if "sub_product" in df.columns else none
        return fs_set | unsettled
    if column == "collateral_class" and "product" in df.columns:
        # Appendix II-c relief: product-level "Not Applicable" overrides the table colour.
        na = {pid for pid, r in vocab.products_by_pid().items() if r["collateral_class_required"] == "Not Applicable"}
        return df["product"].isin(na)
    return none


# S.B.5 / S.B.6 balance-sheet adjustments may be negative; every other amount may not.
_NONNEG_EXEMPT = {("S.B", "S.B.5"), ("S.B", "S.B.6")}
# Products whose definition names an Internal Counterparty even when Internal = N.
_IC_WITHOUT_INTERNAL_OK = {"S.L.1", "S.L.2", "S.L.7", "S.L.8", "S.I.5", "S.I.6"}
_AMOUNT_COLUMNS = ("market_value", "maturity_amount", "collateral_value", "maturity_amount_currency1")


def validate(table: str, df: pd.DataFrame, config: FirmConfig | None = None, max_per_check: int = 50) -> list[Finding]:
    """Validate one snapshot table. Returns findings; an empty list means the table is clean.

    Checks (codes in brackets): table/columns [E_UNKNOWN_TABLE, E_MISSING_COLUMN,
    E_UNKNOWN_COLUMN]; record ids [E_RECORD_ID]; product belongs to table
    [E_PRODUCT_TABLE]; mandatory fields (fields.csv ``required`` = mandatory,
    with the product-level reliefs of the field definitions) [E_MANDATORY_NULL];
    numeric fields [E_NUMERIC, E_NEGATIVE]; enumerated values
    [E_NOT_CANONICAL, E_INVALID_VALUE]; Appendix II-a sub-products
    [E_SUBPRODUCT_*]; Sub-Product 2 for S.DC.1-10 [E_SUBPRODUCT2_*]; II-b
    counterparty groups [E_COUNTERPARTY_*]; II-c collateral class
    [E_COLLATERAL_*]; II-d forward-start exclusions [E_FORWARD_START_*];
    Appendix IV-b bucket tailoring [E_BUCKET_TAILORING]; Internal / Internal
    Counterparty consistency [E_INTERNAL_COUNTERPARTY]; I.A encumbrance
    [E_ENCUMBRANCE]; S.B.5 sign [E_SB5_SIGN]; aggregation of identical data
    elements [W_DUPLICATE_ELEMENT]; amounts below the 0.01 reporting floor
    [W_BELOW_REPORTING_FLOOR].

    Inputs: the table code (e.g. "O.D"), the records, the firm configuration
    (needed for the Appendix IV-b tailoring and the legal-entity master) and
    a cap on findings per check. Output: the list of findings.
    Pattern used throughout: build a boolean mask (a True/False column, one
    value per record) for "this row breaks the check", then ``col.add_mask``
    turns each True row into a finding.
    """
    col = _Collector(table, df, max_per_check)
    if table == COMMENTS_TABLE:
        return _validate_comments(df, col)
    if table not in vocab.tables():
        col.add("error", "E_UNKNOWN_TABLE", f"{table!r} is not an FR 2052a table")
        return col.out
    specs = table_fields(table)
    expected = set(table_columns(table))
    missing = [c for c in table_columns(table) if c not in df.columns and c != "counterparty_id"]
    for c in missing:
        col.add("error", "E_MISSING_COLUMN", f"column {c!r} ({COLUMN_TO_FIELD.get(c, 'extension')}) is missing", c)
    for c in df.columns:
        if c not in expected:
            col.add("error", "E_UNKNOWN_COLUMN", f"column {c!r} is neither an FR 2052a field of {table} nor an extension column", c)
    if missing:
        return col.out  # row checks below need the full shape
    if df.empty:
        return col.out

    # Step 1: record ids present and unique (Decision D-17).
    rid = df["record_id"]
    col.add_mask(_null(rid), "error", "E_RECORD_ID", "record_id", "record_id is empty")
    col.add_mask(rid.duplicated(keep="first") & ~_null(rid), "error", "E_RECORD_ID", "record_id", "record_id is not unique")

    # Step 2: each product (PID) belongs to this table.
    pids_of_table = {pid for pid, t in vocab.table_of_pid().items() if t == table}
    prod = df["product"]
    bad_prod = ~prod.isin(pids_of_table)
    col.add_mask(bad_prod, "error", "E_PRODUCT_TABLE", "product", f"product is not a PID of table {table} (canonical encoding is the full PID, e.g. 'I.A.1')")
    ok = ~bad_prod
    pinfo = vocab.products_by_pid()

    # Step 3: mandatory fields (Appendix I, fields.csv ``required``) with the reliefs of Decision D-15.
    for f in specs:
        if f.required != "mandatory":
            continue
        relief = _mandatory_relief(table, f.column, df)
        col.add_mask(_null(df[f.column]) & ~relief & ok, "error", "E_MANDATORY_NULL", f.column, f"mandatory field {f.field!r} is NULL (Appendix I)")

    # Step 4: numbers are numbers; amounts are not negative (except S.B.5 / S.B.6);
    # Risk Weight is a decimal fraction (Decision D-06) up to 12.5 (1250%, the
    # largest risk weight); amounts below 0.01 (USD 10,000 in millions) are
    # below the Appendix I reporting floor. 12.5 and 0.01 are written here.
    for c in numeric_columns(table):
        raw = df[c]
        num = pd.to_numeric(raw, errors="coerce")
        col.add_mask(num.isna() & ~_null(raw), "error", "E_NUMERIC", c, f"{c} is not numeric")
    for c in _AMOUNT_COLUMNS + ("lendable_value", "forward_start_amount", "maturity_amount_currency2"):
        if c not in df.columns:
            continue
        num = pd.to_numeric(df[c], errors="coerce")
        exempt = df["product"].isin([p for (t, p) in _NONNEG_EXEMPT if t == table])
        col.add_mask((num < 0) & ~exempt, "error", "E_NEGATIVE", c, f"{c} must not be negative for this product")
    if "risk_weight" in df.columns:
        rw = pd.to_numeric(df["risk_weight"], errors="coerce")
        col.add_mask((rw < 0) | (rw > 12.5), "error", "E_INVALID_VALUE", "risk_weight", "risk_weight must be a decimal fraction in [0, 12.5] (0.2 = 20%)")
    present_amounts = [c for c in _AMOUNT_COLUMNS if c in df.columns]
    if present_amounts:
        amt = pd.concat([pd.to_numeric(df[c], errors="coerce").abs() for c in present_amounts], axis=1).max(axis=1)
        col.add_mask(amt < 0.01, "warning", "W_BELOW_REPORTING_FLOOR", present_amounts[0], "aggregate amount rounds below 0.01 (10,000 currency units) and should not be reported (Appendix I)")

    # Step 5: enumerated values. A known alias is E_NOT_CANONICAL (the canonical
    # spelling exists, Decision D-09); anything else is E_INVALID_VALUE.
    for c in df.columns:
        if c in ("product", "record_id", "counterparty_id"):
            continue
        allowed = vocab.enum_values(c)
        if c == "settlement":
            allowed = vocab.SETTLEMENT_FX if table == "S.FX" else vocab.SETTLEMENT_SECURED
        if allowed is None:
            continue
        s = df[c]
        nn = ~_null(s)
        bad = nn & ~s.astype(str).isin(allowed)
        if bad.any():
            alias_ok = pd.Series(False, index=df.index)
            for i in bad[bad].index:
                try:
                    canon = vocab.canonical(c, str(s.at[i]))
                    alias_ok.at[i] = canon in allowed
                except vocab.UnknownValueError:
                    pass
            col.add_mask(bad & alias_ok, "error", "E_NOT_CANONICAL", c, f"{c} uses a non-canonical spelling (see liquidity_ews.vocab)")
            col.add_mask(bad & ~alias_ok, "error", "E_INVALID_VALUE", c, f"{c} value is not in the allowed list")

    # Step 6: sub-product (Appendix II-a) and Sub-Product 2 (S.DC.1-10).
    if "sub_product" in df.columns:
        sp = df["sub_product"]
        sp_null = _null(sp)
        need = prod.map(lambda p: bool(vocab.sub_products(p)) if p in pinfo else False)
        allowed_ok = pd.Series(
            [(not n) and (v in vocab.sub_products(p)) if p in pinfo else True for p, v, n in zip(prod, sp, sp_null)], index=df.index
        )
        # S.DC.1-2: II-a groups them with S.DC.1-10 but text requires Sub-Product only for S.DC.3-10 (spec 01 §7 item 5)
        col.add_mask(need & sp_null & ok, "error", "E_SUBPRODUCT_REQUIRED", "sub_product", "sub-product is required for this product (Appendix II-a)")
        col.add_mask(need & ~sp_null & ~allowed_ok & ok, "error", "E_SUBPRODUCT_NOT_ALLOWED", "sub_product", "sub-product is not in this product's Appendix II-a list")
        col.add_mask(~need & ~sp_null & ok, "error", "E_SUBPRODUCT_NOT_APPLICABLE", "sub_product", "product has no Appendix II-a sub-products")
    if "sub_product2" in df.columns:
        sp2 = df["sub_product2"]
        need2 = prod.map(lambda p: bool(pinfo.get(p, {}).get("subproduct2_values")))
        col.add_mask(need2 & _null(sp2) & ok, "error", "E_SUBPRODUCT2_REQUIRED", "sub_product2", "Sub-Product 2 is required for S.DC.1-10")
        col.add_mask(~need2 & ~_null(sp2) & ok, "error", "E_SUBPRODUCT2_NOT_APPLICABLE", "sub_product2", "Sub-Product 2 applies only to S.DC.1-10")

    # Step 7: counterparty (Appendix II-b), including the counterparty_id extension (Decision D-24).
    if "counterparty" in df.columns:
        cp = df["counterparty"]
        cp_null = _null(cp)
        req = prod.map(lambda p: pinfo.get(p, {}).get("counterparty_required") == "Y")
        col.add_mask(req & cp_null & ok, "error", "E_COUNTERPARTY_REQUIRED", "counterparty", "counterparty is required for this product (Appendix II-b)")
        applic = {p: _canonical_cp_list(r["counterparty_applicable"]) for p, r in pinfo.items()}
        bad_grp = pd.Series(
            [
                (not n) and p in applic and applic[p] is not None and v not in applic[p]
                for p, v, n in zip(prod, cp, cp_null)
            ],
            index=df.index,
        )
        col.add_mask(bad_grp & ok, "error", "E_COUNTERPARTY_NOT_APPLICABLE", "counterparty", "counterparty type is not applicable to this product (Appendix II-b group)")
        vrdn = (cp == "Municipalities for VRDN Structures") & (prod != "O.O.5")
        col.add_mask(vrdn & ok, "error", "E_COUNTERPARTY_NOT_APPLICABLE", "counterparty", "'Municipalities for VRDN Structures' is valid only for O.O.5")
        if "counterparty_id" in df.columns:
            col.add_mask(~_null(df["counterparty_id"]) & cp_null, "error", "E_COUNTERPARTY_ID", "counterparty_id", "counterparty_id set without a Counterparty type")
            retail = cp.isin(["Retail", "Small Business"])
            col.add_mask(~_null(df["counterparty_id"]) & retail, "error", "E_COUNTERPARTY_ID", "counterparty_id", "counterparty_id is not used for aggregated Retail / Small Business records (synthetic extension, docs/decisions.md D-24)")

    # Step 8: collateral class (Appendix II-c): required, not applicable, or "dependent"
    # (class and value must be given together).
    if "collateral_class" in df.columns:
        cc_null = _null(df["collateral_class"])
        status = prod.map(lambda p: pinfo.get(p, {}).get("collateral_class_required"))
        col.add_mask((status == "Required") & cc_null & ok, "error", "E_COLLATERAL_REQUIRED", "collateral_class", "collateral class is required for this product (Appendix II-c)")
        col.add_mask((status == "Not Applicable") & ~cc_null & ok, "error", "E_COLLATERAL_NOT_APPLICABLE", "collateral_class", "collateral class is not applicable to this product (Appendix II-c)")
        if "collateral_value" in df.columns:
            cv_null = _null(df["collateral_value"])
            dep = status == "Dependent"
            col.add_mask(dep & ~cc_null & cv_null & ok, "error", "E_COLLATERAL_VALUE_MISSING", "collateral_value", "collateral class given without collateral value")
            col.add_mask(dep & cc_null & ~cv_null & ok, "error", "E_COLLATERAL_CLASS_MISSING", "collateral_class", "collateral value given without collateral class")
    elif "collateral_value" in df.columns:  # pragma: no cover - no such table
        pass

    # Step 9: forward start (Appendix II-d). ``^`` is "exclusive or": exactly one of the two is NULL.
    fs_cols = [c for c in ("forward_start_amount", "forward_start_bucket") if c in df.columns]
    if len(fs_cols) == 2:
        fa_null, fb_null = _null(df["forward_start_amount"]), _null(df["forward_start_bucket"])
        allowed_fs = prod.map(lambda p: pinfo.get(p, {}).get("forward_start_allowed"))
        col.add_mask((allowed_fs == "N") & (~fa_null | ~fb_null) & ok, "error", "E_FORWARD_START_NOT_ALLOWED", "forward_start_bucket", "forward start fields are excluded for this product (Appendix II-d)")
        col.add_mask((allowed_fs == "Required") & (fa_null | fb_null) & ok, "error", "E_FORWARD_START_REQUIRED", "forward_start_bucket", "forward start amount and bucket are required for this product")
        col.add_mask(fa_null ^ fb_null, "error", "E_FORWARD_START_INCOMPLETE", "forward_start_bucket", "forward start amount and bucket must be given together")
        col.add_mask(df["forward_start_bucket"] == buckets.PERPETUAL, "error", "E_INVALID_VALUE", "forward_start_bucket", "Perpetual is not a valid forward start bucket")
    elif table == "S.FX" and "forward_start_bucket" in df.columns:
        fb_null = _null(df["forward_start_bucket"])
        fa = _null(df["forward_start_amount_currency1"]) & _null(df["forward_start_amount_currency2"])
        # S.FX.3: a settled near leg keeps its amounts without a bucket (spec 01 §4 S.FX.3)
        col.add_mask(~fb_null & fa, "error", "E_FORWARD_START_INCOMPLETE", "forward_start_bucket", "forward start bucket without near-leg amounts")

    # Step 10: maturity bucket tailoring (Appendix IV-b, Decision D-14).
    if config is not None and "maturity_bucket" in df.columns:
        grp = config.bucket_tailoring_group
        allowed_cache: dict[str, frozenset[str]] = {}
        bad = []
        for p, b in zip(prod, df["maturity_bucket"]):
            if p not in pinfo or b is None or (isinstance(b, float) and np.isnan(b)) or b not in buckets.BUCKETS:
                bad.append(False)
                continue
            if p not in allowed_cache:
                allowed_cache[p] = buckets.allowed_buckets(grp, p, config.aggregate_long_buckets)
            bad.append(b not in allowed_cache[p])
        col.add_mask(pd.Series(bad, index=df.index), "error", "E_BUCKET_TAILORING", "maturity_bucket", f"bucket not allowed under Appendix IV-b for tailoring group {grp} (aggregate_long_buckets={config.aggregate_long_buckets})")

    # Step 11: Internal / Internal Counterparty consistency, against the legal-entity master.
    if "internal" in df.columns and "internal_counterparty" in df.columns:
        ic_null = _null(df["internal_counterparty"])
        col.add_mask((df["internal"] == "Y") & ic_null, "error", "E_INTERNAL_COUNTERPARTY", "internal_counterparty", "Internal = Y requires Internal Counterparty")
        exempt = df["product"].isin(_IC_WITHOUT_INTERNAL_OK)
        col.add_mask((df["internal"] == "N") & ~ic_null & ~exempt, "error", "E_INTERNAL_COUNTERPARTY", "internal_counterparty", "Internal Counterparty given while Internal = N")
        if config is not None and config.legal_entities:
            known = {e.name for e in config.legal_entities}
            col.add_mask(~ic_null & ~df["internal_counterparty"].isin(known), "error", "E_INTERNAL_COUNTERPARTY", "internal_counterparty", "Internal Counterparty is not in the legal-entity master")

    # Step 12: table-specific checks.
    # I.A encumbrance: I.A.7 needs an Encumbrance Type; I.A.1-I.A.6 are unencumbered by definition
    if table == "I.A":
        et_null = _null(df["encumbrance_type"])
        col.add_mask((prod == "I.A.7") & et_null, "error", "E_ENCUMBRANCE", "encumbrance_type", "I.A.7 Encumbered Assets requires Encumbrance Type")
        col.add_mask(prod.isin(["I.A.1", "I.A.2", "I.A.3", "I.A.4", "I.A.5", "I.A.6"]) & ~et_null, "error", "E_ENCUMBRANCE", "encumbrance_type", "Encumbrance Type applies only to I.A.7 in I.A")
    if table == "S.B":
        ma = pd.to_numeric(df["maturity_amount"], errors="coerce")
        mv = pd.to_numeric(df["market_value"], errors="coerce")
        col.add_mask((prod == "S.B.5") & ~((ma < 0) | (mv < 0)), "error", "E_SB5_SIGN", "maturity_amount", "S.B.5 Counterparty Netting must be reported as a negative number")
        col.add_mask(prod.isin(["S.B.5", "S.B.6"]) & _null(df["collection_reference"]), "error", "E_MANDATORY_NULL", "collection_reference", "S.B.5/S.B.6 require Collection Reference and Product Reference")
        col.add_mask(prod.isin(["S.B.5", "S.B.6"]) & _null(df["product_reference"]), "error", "E_MANDATORY_NULL", "product_reference", "S.B.5/S.B.6 require Collection Reference and Product Reference")
        bad_ref = ~_null(df["product_reference"]) & ~_null(df["collection_reference"]) & (
            df["product_reference"].map(lambda p: vocab.table_of_pid().get(p)) != df["collection_reference"]
        )
        col.add_mask(bad_ref, "error", "E_INVALID_VALUE", "product_reference", "Product Reference is not a product of the Collection Reference table")

    # Step 13: aggregation: identical non-numeric values must be one row (Appendix I, Decision D-16)
    # Risk Weight is a characteristic of the exposure, not an additive amount, so it is part of the key.
    nonnum = [c for c in df.columns if (c not in numeric_columns(table) or c == "risk_weight") and c != "record_id"]
    key = df[nonnum].astype(str)
    col.add_mask(key.duplicated(keep="first"), "warning", "W_DUPLICATE_ELEMENT", None, "row duplicates the non-numeric values of another row; numeric fields should be aggregated (Appendix I)")
    return col.out


@lru_cache(maxsize=None)
def _canonical_cp_list_cached(raw: str) -> frozenset[str] | None:
    """Parse a product's "applicable counterparties" list (Appendix II-b) into canonical names; None = any."""
    if not raw:
        return None
    return frozenset(vocab.canonical("counterparty", v) for v in raw.split("|"))


def _canonical_cp_list(raw: str) -> frozenset[str] | None:
    """Cached wrapper of the function above."""
    return _canonical_cp_list_cached(raw)


def _validate_comments(df: pd.DataFrame, col: _Collector) -> list[Finding]:
    """Checks for the Comments table: columns present, mandatory fields, product belongs to the named table."""
    expected = ["record_id"] + [f.column for f in table_fields(COMMENTS_TABLE)]
    for c in expected:
        if c not in df.columns:
            col.add("error", "E_MISSING_COLUMN", f"column {c!r} is missing", c)
    if col.out or df.empty:
        return col.out
    for c in ("reporting_entity", "collection", "product", "comments"):
        col.add_mask(_null(df[c]), "error", "E_MANDATORY_NULL", c, f"mandatory field {c} is NULL")
    col.add_mask(~df["collection"].isin(vocab.tables()), "error", "E_INVALID_VALUE", "collection", "Collection must be a table code")
    bad = df["product"].map(lambda p: p not in vocab.table_of_pid()) | (df["product"].map(vocab.table_of_pid().get) != df["collection"])
    col.add_mask(bad, "error", "E_PRODUCT_TABLE", "product", "product is not a PID of the Collection table")
    return col.out


def validate_snapshot(tables: dict[str, pd.DataFrame], config: FirmConfig | None = None) -> list[Finding]:
    """Validate every table of a snapshot; missing data tables are reported as warnings."""
    out: list[Finding] = []
    for t in vocab.tables():
        if t not in tables:
            out.append(Finding("warning", "W_TABLE_ABSENT", t, "table not present in snapshot"))
    for t, df in tables.items():
        out.extend(validate(t, df, config))
    return out


def normalize_frame(table: str, df: pd.DataFrame) -> tuple[pd.DataFrame, list[Finding]]:
    """Map known alias spellings in enumerated columns to canonical values.

    Intended for externally supplied data. Every change is returned as a
    warning finding (W_NORMALIZED) - nothing is changed silently. Values that
    cannot be mapped are left as they are for :func:`validate` to report.
    """
    out = df.copy()
    notes: list[Finding] = []
    rid = _rid(df)
    for c in out.columns:
        allowed = vocab.enum_values(c)
        if allowed is None and c != "settlement":
            continue
        for i, v in out[c].items():
            if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
                continue
            try:
                canon = vocab.canonical(c, str(v))
            except vocab.UnknownValueError:
                continue
            if canon != v:
                out.at[i, c] = canon
                notes.append(Finding("warning", "W_NORMALIZED", table, f"{v!r} -> {canon!r}", rid.at[i], None, c, str(v)))
    return out, notes
