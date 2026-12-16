"""Define one canonical (official, agreed) spelling for every enumerated FR 2052a value, plus the alias map.

Plain-English summary:
    An enumerated value is a field that may only hold values from a fixed
    list (an "enum"): counterparty types, products, sub-products, collateral
    classes, maturity buckets, Y/N flags. The same value is often spelled
    differently in different parts of the FR 2052a instructions. This module
    fixes one spelling for each, lists the known variants (aliases), and
    provides the lookups other modules need (product -> table, product ->
    sub-products, collateral class -> HQLA level).

    What goes in: the reference CSVs shipped in ``src/liquidity_ews/reference/``.
    What comes out: lists, lookup dictionaries and :func:`canonical`. It never
    changes data by itself (Decision D-09): validation reports a variant
    spelling as an error, and only ``schema.normalize_frame`` rewrites.

How it fits:
    Used by the rule parser (rules.py) so that a rule and a record compare the
    same stored value, by schema validation, and by the data generator.

Background (spec 01 §7 item 2):
    The FR 2052a instructions do not fix a literal encoding (spec 01 §7 item 2): the
same value is spelled differently in the body text, in Appendix II-a/II-b, in
Appendix VI (LCR) and in Appendices VII/VIII (STWF/NSFR). This module chooses
**one canonical spelling per value** and maps every known variant to it.

Canonical choices (documented in ``docs/decisions.md`` D-01 .. D-08):

* **Product**: the full PID, e.g. ``"I.A.1"`` (not "1" or the product name).
* **Sub-Product**: the Appendix II-a spelling exactly as in ``products.csv``,
  including the source typo "Rehypothecateable".
* **Counterparty**: the short forms of ``counterparty_types.csv`` ``value``
  (``GSE``, ``PSE``, ``MDB``, ``Debt Issuing SPE``), which are also what
  Appendix VI uses. Appendix II-b long forms are aliases.
* **Collateral Class**: the Appendix III codes (``A-1-Q``, ``L-10`` ...).
* **Maturity buckets**: the Appendix IV-a labels of ``maturity_buckets.csv``.
* **Flags** (Treasury Control, Internal, Unencumbered, Rehypothecated,
  Trigger, Netting Eligible): ``"Y"`` / ``"N"`` - the spelling all three mapping
  tables use. "Yes", "True", ... are aliases.
* **Converted**: ``"True"`` / ``"False"`` (field_values.csv).
* **Risk Weight**: a decimal fraction (0.2 = 20%), because the NSFR mapping
  compares ``LE:0.2``/``GT:0.5``.
* **NULL**: an empty cell / missing value. No sentinel strings.
* Dashes: en/em dashes are normalized to ASCII ``-`` before alias lookup.

Reading tip: many functions below carry ``@lru_cache``, a decorator (a line
starting with @ that adds behavior to the function below it) that remembers
the result of the first call, so each reference CSV is read only once.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import reference_data as ref

# Text that counts as an empty (NULL) value (Decision D-07).
NULL_TOKENS = ("", "NULL")

# Flags are stored as "Y" / "N" (Decision D-05); the aliases map other spellings to them.
FLAG_VALUES: tuple[str, ...] = ("Y", "N")
FLAG_ALIASES: dict[str, str] = {
    "Yes": "Y", "YES": "Y", "yes": "Y", "True": "Y", "TRUE": "Y", "true": "Y", "1": "Y",
    "No": "N", "NO": "N", "no": "N", "False": "N", "FALSE": "N", "false": "N", "0": "N",
}
CONVERTED_VALUES: tuple[str, ...] = ("True", "False")
CONVERTED_ALIASES: dict[str, str] = {"TRUE": "True", "true": "True", "Y": "True", "FALSE": "False", "false": "False", "N": "False"}

#: Flag-typed columns (field_values.csv "Flag").
FLAG_COLUMNS: tuple[str, ...] = (
    "treasury_control", "internal", "unencumbered", "rehypothecated", "trigger", "netting_eligible",
)

# Currencies the FR 2052a reports separately (plus USD).
CURRENCIES: tuple[str, ...] = ("USD", "EUR", "GBP", "CHF", "JPY", "AUD", "CAD")

#: Sub-product spellings used outside Appendix II-a -> canonical II-a value.
SUB_PRODUCT_ALIASES: dict[str, str] = {
    # body text / Appendix VI / VIII spellings of the S.DC sub-products
    "Rehypothecatable - Unencumbered": "Rehypothecateable Collateral Unencumbered",
    "Rehypothecatable - Encumbered": "Rehypothecateable Collateral Encumbered",
    "Non-Rehypothecatable": "Non-Rehypothecateable Collateral",
    # O.S.6 abbreviation (2052a p.50; nsfr_mapping NOT_IN:FRFF)
    "FRFF": "Covered Federal Reserve Facility Funding",
    # O.S.7/O.S.8 variants (Appendix VI/VII/VIII)
    "Unsettled (Regular Way)": "Unsettled - Regular Way",
    "Unsettled (Forward)": "Unsettled - Forward",
    "Customer Long": "Customer Longs",
    "Firm Long": "Firm Longs",
    "firm long": "Firm Longs",
    "External Cash Transaction": "External Cash Transactions",
    "External Non-Cash Transaction": "External Non-Cash Transactions",
    # I.S.4 Appendix VI wording
    "Level 1 HQLA": "Level 1 Pledged",
    "Level 2a HQLA": "Level 2a Pledged",
    "Level 2b HQLA": "Level 2b Pledged",
    # I.A.2 / I.A.3 / O.S.6 body-text abbreviations
    "FRB": "Federal Reserve Bank", "SNB": "Swiss National Bank", "BOE": "Bank of England",
    "ECB": "European Central Bank", "BOJ": "Bank of Japan", "RBA": "Reserve Bank of Australia",
    "BOC": "Bank of Canada", "OCB": "Other Central Bank", "FHLB": "Federal Home Loan Bank",
    "Other GSE": "Other Government Sponsored Entity",
}

#: Appendix IV-b bucket spellings -> Appendix IV-a canonical labels.
BUCKET_ALIASES: dict[str, str] = {
    "> 5 Years": ">5 Yr",
    "> 5 Yr": ">5 Yr",
    "≥ 1 Year and ≤ 2 Years": ">= 1 Yr <= 2 Yr",
    "> 1 Year and ≤ 2 Years": ">= 1 Yr <= 2 Yr",
    ">=1 Yr <=2 Yr": ">= 1 Yr <= 2 Yr",
}

_DASHES = re.compile(r"[‐‑‒–—−]")
_SPACES = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    """Normalize dashes to ASCII hyphen and collapse whitespace (no other changes).

    Example: "S.L.3 – Level 2a" (en dash, double space) -> "S.L.3 - Level 2a" (Decision D-08).
    """
    return _SPACES.sub(" ", _DASHES.sub("-", value)).strip()


@lru_cache(maxsize=None)
def products_by_pid() -> dict[str, dict[str, str]]:
    """PID -> products.csv row (as dict)."""
    return {row["pid"]: dict(row) for _, row in ref.products().iterrows()}


@lru_cache(maxsize=None)
def product_names() -> dict[str, str]:
    """PID -> canonical product name (ASCII hyphens, as in products.csv)."""
    return {pid: row["product_name"] for pid, row in products_by_pid().items()}


@lru_cache(maxsize=None)
def table_of_pid() -> dict[str, str]:
    """PID (product id) -> FR 2052a table code, e.g. "O.D.1" -> "O.D"."""
    return {pid: row["table"] for pid, row in products_by_pid().items()}


@lru_cache(maxsize=None)
def tables() -> tuple[str, ...]:
    """The 13 data tables in Appendix I order (Comments excluded)."""
    seen: list[str] = []
    for t in ref.products()["table"]:
        if t not in seen:
            seen.append(t)
    return tuple(seen)


@lru_cache(maxsize=None)
def sub_products(pid: str) -> tuple[str, ...]:
    """Canonical sub-product list for ``pid`` (empty if the product has none)."""
    raw = products_by_pid()[pid]["subproduct_values"]
    return tuple(v for v in raw.split("|") if v)


@lru_cache(maxsize=None)
def all_sub_products() -> frozenset[str]:
    """Every sub-product spelling used by any product (Appendix II-a)."""
    out: set[str] = set()
    for pid in products_by_pid():
        out.update(sub_products(pid))
    return frozenset(out)


@lru_cache(maxsize=None)
def sub_product2_values() -> tuple[str, ...]:
    """Allowed values of the S.DC "Sub-Product 2" field (field_values.csv)."""
    return field_value_list("Sub-Product 2")


@lru_cache(maxsize=None)
def counterparty_values() -> tuple[str, ...]:
    """Canonical counterparty types (short forms), in Appendix order."""
    df = ref.counterparty_types()
    return tuple(df.sort_values("order", key=lambda s: s.astype(int))["value"])


@lru_cache(maxsize=None)
def counterparty_aliases() -> dict[str, str]:
    """Appendix II-b long form -> canonical short form."""
    df = ref.counterparty_types()
    return {r["appendix_ii_b_name"]: r["value"] for _, r in df.iterrows() if r["appendix_ii_b_name"] != r["value"]}


@lru_cache(maxsize=None)
def collateral_classes() -> tuple[str, ...]:
    """All Appendix III asset category codes, from asset_categories.csv (for example A-1-Q)."""
    return tuple(ref.asset_categories()["code"])


@lru_cache(maxsize=None)
def hqla_level_of() -> dict[str, str]:
    """Collateral class -> "Level 1" / "Level 2a" / "Level 2b" / "Non-HQLA" (Appendix III)."""
    return dict(zip(ref.asset_categories()["code"], ref.asset_categories()["hqla_level"]))


@lru_cache(maxsize=None)
def field_value_list(field: str) -> tuple[str, ...]:
    """The allowed values of one FR 2052a field from field_values.csv; raises KeyError if the file lists none."""
    df = ref.field_values()
    vals = tuple(df.loc[df["field"] == field, "value"])
    if not vals:
        raise KeyError(f"field_values.csv has no values for {field!r}")
    return vals


#: Enumerated text columns -> allowed canonical values (built lazily).
def enum_values(column: str) -> tuple[str, ...] | None:
    """Allowed canonical values of an enumerated column, or None for free text / numeric.

    Example: ``enum_values("internal")`` -> ("Y", "N"); ``enum_values("maturity_amount")`` -> None.
    """
    # Imported here rather than at the top to avoid a circular import (buckets imports reference data too).
    from . import buckets

    if column in FLAG_COLUMNS:
        return FLAG_VALUES
    simple = {
        "currency": CURRENCIES,
        "currency1": CURRENCIES,
        "currency2": CURRENCIES,
        "converted": CONVERTED_VALUES,
        "encumbrance_type": "Encumbrance Type",
        "collateral_level": "Collateral Level",
        "accounting_designation": "Accounting Designation",
        "loss_absorbency": "Loss Absorbency",
        "maturity_optionality": "Maturity Optionality",
        "insured": "Insured",
        "fx_option_direction": "Foreign Exchange Option Direction",
        "sub_product2": "Sub-Product 2",
        "collection_reference": "Collection Reference",
    }
    if column in simple:
        v = simple[column]
        return v if isinstance(v, tuple) else field_value_list(v)
    if column in ("maturity_bucket", "forward_start_bucket", "effective_maturity_bucket"):
        return buckets.BUCKETS
    if column == "counterparty":
        return counterparty_values()
    if column == "collateral_class":
        return collateral_classes()
    if column in ("product", "product_reference"):
        return tuple(products_by_pid())
    if column in ("sub_product", "sub_product_reference"):
        return tuple(sorted(all_sub_products()))
    if column == "collection":
        return tables()
    return None


# Settlement values: secured tables and the FX table use different lists.
SETTLEMENT_SECURED: tuple[str, ...] = ("FICC", "Triparty", "Other", "Bilateral")
SETTLEMENT_FX: tuple[str, ...] = ("CLS", "Other", "Bilateral")


class UnknownValueError(ValueError):
    """Raised when a literal cannot be mapped to a canonical value."""


def canonical(column: str, value: str) -> str:
    """Return the canonical spelling of ``value`` for ``column`` or raise UnknownValueError.

    Used by the rule parser (rule literals may use variant spellings) and by
    :func:`liquidity_ews.schema.normalize_frame` for user-supplied data. The data
    generator always writes canonical values, so validation treats any
    non-canonical spelling in data as an error rather than silently fixing it.

    Example: ``canonical("counterparty", "Government Sponsored Entity")`` -> "GSE";
    ``canonical("internal", "Yes")`` -> "Y"; an unknown value raises.
    """
    # Step 1: tidy dashes and spaces, find the allowed list for the column.
    v = normalize_text(value)
    allowed = enum_values(column)
    if column == "settlement":
        allowed = tuple(dict.fromkeys(SETTLEMENT_SECURED + SETTLEMENT_FX))
    if allowed is None:
        return v
    if v in allowed:
        return v
    # Step 2: not already canonical, so look it up in the alias map for this column.
    candidates: dict[str, str] = {}
    if column in FLAG_COLUMNS:
        candidates = FLAG_ALIASES
    elif column == "converted":
        candidates = CONVERTED_ALIASES
    elif column in ("sub_product", "sub_product_reference"):
        candidates = SUB_PRODUCT_ALIASES
    elif column == "counterparty":
        candidates = counterparty_aliases()
    elif column in ("maturity_bucket", "forward_start_bucket", "effective_maturity_bucket"):
        candidates = BUCKET_ALIASES
    elif column == "sub_product2":
        candidates = {}
    if v in candidates and candidates[v] in allowed:
        return candidates[v]
    raise UnknownValueError(f"{value!r} is not a known value for column {column!r}")
