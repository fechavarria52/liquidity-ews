"""Canonical vocabulary for every enumerated FR 2052a value, plus the alias map.

The FR 2052a instructions do not fix a literal encoding (spec 01 §7 item 2): the
same value is spelt differently in the body text, in Appendix II-a/II-b, in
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
* Dashes: en/em dashes are normalised to ASCII ``-`` before alias lookup.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import reference_data as ref

NULL_TOKENS = ("", "NULL")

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
    """Normalise dashes to ASCII hyphen and collapse whitespace (no other changes)."""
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
    out: set[str] = set()
    for pid in products_by_pid():
        out.update(sub_products(pid))
    return frozenset(out)


@lru_cache(maxsize=None)
def sub_product2_values() -> tuple[str, ...]:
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
    return tuple(ref.asset_categories()["code"])


@lru_cache(maxsize=None)
def hqla_level_of() -> dict[str, str]:
    """Collateral class -> "Level 1" / "Level 2a" / "Level 2b" / "Non-HQLA" (Appendix III)."""
    return dict(zip(ref.asset_categories()["code"], ref.asset_categories()["hqla_level"]))


@lru_cache(maxsize=None)
def field_value_list(field: str) -> tuple[str, ...]:
    df = ref.field_values()
    vals = tuple(df.loc[df["field"] == field, "value"])
    if not vals:
        raise KeyError(f"field_values.csv has no values for {field!r}")
    return vals


#: Enumerated text columns -> allowed canonical values (built lazily).
def enum_values(column: str) -> tuple[str, ...] | None:
    """Allowed canonical values of an enumerated column, or None for free text / numeric."""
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
    """
    v = normalize_text(value)
    allowed = enum_values(column)
    if column == "settlement":
        allowed = tuple(dict.fromkeys(SETTLEMENT_SECURED + SETTLEMENT_FX))
    if allowed is None:
        return v
    if v in allowed:
        return v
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
