"""Synthetic front-office codes and the EUC mapping tables that turn them into FR 2052a values.

Plain-English summary:
    In a real bank the FR 2052a is built from front-office and operations
    systems (booking, settlement, customer master, securities master, general
    ledger) that know nothing about liquidity reporting. They carry their own
    codes: a product code, a security type, a customer segment, a booking desk,
    an accounting book, a settlement method, dates. Liquidity Risk owns the
    mapping tables that turn those codes into FR 2052a values (PID and
    sub-product, Appendix III collateral class, counterparty type, business
    line, and so on), and computes the maturity buckets from the dates.

    This module defines such codes for the fictional bank and the mapping
    tables, so the workbook can keep the source rows free of liquidity
    classifications (Felix, 2026-12-14) and show every FR 2052a field being
    derived by a mapping table or a date formula.

    All codes are SYNTHETIC: made up here, one per FR 2052a value, in a fixed
    order, so the same code always means the same thing.

Regulatory basis:
    The FR 2052a values the codes map to come from the instructions:
    products and sub-products (Appendix I and II-a, pp. 80 and 86), collateral
    classes (Appendix III, p. 98) and the field definitions for counterparty,
    accounting designation, settlement, encumbrance type and insured.
    Design: Decision D-122.

How it fits:
    Used by the workbook (Source_Mappings and Source_Rows tabs) only. The
    engine never reads these codes: it works on the FR 2052a records.

Run it:
    ``PYTHONPATH=src python -c "from liquidity_ews import source_codes as s; print(s.product_map().head())"``
"""

from __future__ import annotations

import datetime as dt
from functools import lru_cache
import pandas as pd

from . import buckets, vocab

#: Business-line labels the generator assigns (synth._business_line); the booking desk maps to them.
BUSINESS_LINES = ("Treasury", "Markets", "Consumer Banking", "Commercial Banking")

#: FR 2052a field -> (code prefix, the front-office system the code comes from).
#: Product and sub-product are mapped together by :func:`product_map`.
CODED_FIELDS: dict[str, tuple[str, str]] = {
    "counterparty": ("CUS", "Customer segment (customer master)"),
    "collateral_class": ("SEC", "Security type (securities and collateral master)"),
    "business_line": ("DSK", "Booking desk (front office)"),
    "accounting_designation": ("ACB", "Accounting book (general ledger)"),
    "settlement": ("STL", "Settlement method (settlement system)"),
    "encumbrance_type": ("PLG", "Pledge purpose (collateral management)"),
    "insured": ("INS", "Deposit insurance code (deposit system)"),
    "maturity_optionality": ("OPT", "Call or put feature (trade booking)"),
    "loss_absorbency": ("LAB", "Instrument type (capital instruments register)"),
    "sub_product2": ("CTP", "Derivative collateral type (collateral management)"),
    "collateral_level": ("CLV", "Collateral role (collateral management)"),
}

#: FR 2052a bucket fields and the front-office dates they are computed from:
#: field -> (maturity type column or None, date column). Decision D-122.
DATE_FIELDS: dict[str, tuple[str | None, str]] = {
    "maturity_bucket": ("maturity_type", "maturity_date"),
    "forward_start_bucket": (None, "forward_start_date"),
    "effective_maturity_bucket": ("encumbrance_end_type", "encumbrance_end_date"),
}

#: Front-office facts that need no liquidity mapping: the FR 2052a field takes the
#: source value as it is (for example the currency of the trade, or the Y/N flag the
#: collateral system holds for "rehypothecated").
PASS_FIELDS: tuple[str, ...] = (
    "reporting_entity", "currency", "converted", "internal", "internal_counterparty", "counterparty_id", "gsib", "treasury_control",
    "unencumbered", "rehypothecated", "trigger", "netting_eligible", "risk_weight", "fx_option_direction", "currency1", "currency2",
)

#: Order of the FR 2052a descriptive fields on the Source_Rows and FR2052a tabs.
DERIVED_ORDER: tuple[str, ...] = (
    "table", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket", "forward_start_bucket", "effective_maturity_bucket",
    "business_line", "accounting_designation", "encumbrance_type", "settlement", "insured", "maturity_optionality", "loss_absorbency",
    "sub_product2", "collateral_level", "collection_reference", "product_reference", "sub_product_reference",
) + PASS_FIELDS


def _values(field: str) -> tuple[str, ...]:
    """The FR 2052a values a coded field can take, in a fixed order."""
    if field == "business_line":
        return BUSINESS_LINES
    if field == "settlement":
        # Reading tip: dict.fromkeys(...) keeps the first occurrence of each value, in order (an ordered de-duplication).
        return tuple(dict.fromkeys(vocab.SETTLEMENT_SECURED + vocab.SETTLEMENT_FX))
    return tuple(vocab.enum_values(field) or ())


@lru_cache(maxsize=None)
def product_map() -> pd.DataFrame:
    """The product mapping table: one synthetic front-office product code per FR 2052a product and sub-product.

    Output: a DataFrame (a table of rows and columns, from the pandas library)
    with columns code, source_description, table, pid, sub_product (blank when
    the product has no Appendix II-a sub-products).
    Example: code PRD-0001 maps to table I.A, PID I.A.1 (Unencumbered Assets).
    """
    rows = []
    tab_of = vocab.table_of_pid()
    for pid, info in vocab.products_by_pid().items():
        name = info.get("product_name", "")
        for sp in vocab.sub_products(pid) or (None,):
            rows.append({"source_description": name + (f" / {sp}" if sp else ""), "table": tab_of[pid], "pid": pid, "sub_product": sp or ""})
    df = pd.DataFrame(rows)
    df.insert(0, "code", [f"PRD-{i + 1:04d}" for i in range(len(df))])
    return df


@lru_cache(maxsize=None)
def field_map(field: str) -> pd.DataFrame:
    """The mapping table of one coded field: front-office code -> FR 2052a value.

    Output: columns code, source_description, value.
    Example: field_map("collateral_class") maps SEC-002 to A-1-Q (Debt issued by the U.S. Treasury).
    """
    prefix, system = CODED_FIELDS[field]
    vals = _values(field)
    desc = {}
    if field == "collateral_class":
        ac = vocab.ref.asset_categories()
        desc = dict(zip(ac["code"], ac["description"]))
    width = 3 if len(vals) > 99 or field == "collateral_class" else 2
    return pd.DataFrame({"code": [f"{prefix}-{i + 1:0{width}d}" for i in range(len(vals))],
                         "source_description": [f"{system}: {desc.get(v, v)}" for v in vals], "value": list(vals)})


def code_of(field: str, value: object) -> str | None:
    """The front-office code of an FR 2052a value (None for a blank value); raises KeyError for a value the table lacks."""
    if value is None or (isinstance(value, float) and value != value):
        return None
    return _reverse(field)[value]


def product_code(pid: str, sub_product: object) -> str:
    """The front-office product code of a PID and sub-product; raises KeyError for a pair the table lacks."""
    sp = sub_product if isinstance(sub_product, str) and sub_product else None
    return _reverse("product")[(pid, sp)]


@lru_cache(maxsize=None)
def _reverse(field: str) -> dict:
    """FR 2052a value -> code, used to give the synthetic source rows their codes (cached)."""
    if field == "product":
        df = product_map()
        return {(p, s if isinstance(s, str) and s else None): c for c, p, s in zip(df["code"], df["pid"], df["sub_product"])}
    df = field_map(field)
    return dict(zip(df["value"], df["code"]))


def _blank(v: object) -> bool:
    """True for None, NaN or an empty string."""
    return v is None or (isinstance(v, float) and v != v) or v == ""


def _type_and_date(bucket: object, as_of: dt.date) -> tuple[str | None, dt.date | None]:
    """A maturity type and date that a source system would hold for a bucket (first day of the bucket's range).

    Used only for the effective maturity bucket, which the generator sets as a
    bucket: the synthetic encumbrance end date is the first day of that bucket.
    Example: "Day 12" on 2026-12-10 gives ("TERM", 2026-12-22).
    """
    if _blank(bucket):
        return None, None
    if bucket == buckets.OPEN:
        return "OPEN", None
    if bucket == buckets.PERPETUAL:
        return "PERPETUAL", None
    lo, _ = buckets.bucket_range(str(bucket))
    return "TERM", as_of + dt.timedelta(days=int(lo))


def front_office_frame(sources: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """Turn the generator's source rows into front-office rows: codes, dates and plain facts, no FR 2052a classifications.

    Why: Felix, 2026-12-14: source rows carry front-office data (booking,
    settlement) only; the liquidity mappings live in the EUC (Decision D-122).
    Input: the source rows with their ``key:<field>`` columns. Output: one row
    per source row with record_id, source_id, source_kind, segment, one code
    column per mapped field (``code:<field>``, product as ``code:product``,
    the S.B reference product as ``code:product_reference``), the date columns
    and the pass-through facts, plus the amount columns unchanged.
    Example: a deposit with key product O.D.1, counterparty Retail, gets
    code:product PRD-0xxx and code:counterparty CUS-01.
    """
    d0 = dt.date.fromisoformat(str(as_of))
    out = []
    for r in sources.to_dict("records"):
        k = {c[4:]: (None if _blank(v) else v) for c, v in r.items() if c.startswith("key:")}
        row = {c: r.get(c) for c in ("record_id", "source_id", "source_kind", "segment")}
        row["code:product"] = product_code(k["product"], k.get("sub_product"))
        row["code:product_reference"] = product_code(k["product_reference"], k.get("sub_product_reference")) if k.get("product_reference") else None
        for f in CODED_FIELDS:
            row[f"code:{f}"] = code_of(f, k.get(f))
        has_mat = k.get("maturity_bucket") is not None
        row["maturity_type"] = r.get("maturity_type") if has_mat else None
        row["maturity_date"] = r.get("maturity_date") if has_mat and r.get("maturity_type") == "TERM" else None
        row["forward_start_date"] = r.get("forward_start_date") if k.get("forward_start_bucket") is not None else None
        row["encumbrance_end_type"], row["encumbrance_end_date"] = _type_and_date(k.get("effective_maturity_bucket"), d0)
        for f in PASS_FIELDS:
            row[f] = k.get(f)
        for c, v in r.items():
            if not c.startswith("key:") and c not in row and c not in ("table", "maturity_type", "maturity_date", "forward_start_date"):
                row[c] = v
        out.append(row)
    return pd.DataFrame(out)


def bucket_of(mtype: object, date: object, as_of: dt.date) -> str | None:
    """The FR 2052a bucket a maturity type and date give (Appendix IV-a); the Python twin of the Source_Rows formula.

    Example: TERM, 2026-12-22 on 2026-12-10 is 12 days, so "Day 12"; OPEN gives "Open".
    """
    if mtype == "OPEN":
        return buckets.OPEN
    if mtype == "PERPETUAL":
        return buckets.PERPETUAL
    if _blank(date):
        return None
    return buckets.bucket_for_days((pd.Timestamp(date).date() - as_of).days)


def derive_fields(fo: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """Apply the mapping tables and date rules to front-office rows, giving the FR 2052a fields (the Python twin of the EUC formulas).

    Why: proves before the workbook is written that the mappings reproduce the
    stored FR 2052a record of every source row (Decision D-122).
    Output: one row per source row with record_id and the fields in DERIVED_ORDER.
    """
    d0 = dt.date.fromisoformat(str(as_of))
    pm = product_map().set_index("code")
    fmaps = {f: dict(zip(field_map(f)["code"], field_map(f)["value"])) for f in CODED_FIELDS}
    rows = []
    for r in fo.to_dict("records"):
        p = pm.loc[r["code:product"]]
        d = {"record_id": r["record_id"], "table": p["table"], "product": p["pid"], "sub_product": p["sub_product"] or None}
        if not _blank(r.get("code:product_reference")):
            q = pm.loc[r["code:product_reference"]]
            d.update(collection_reference=q["table"], product_reference=q["pid"], sub_product_reference=q["sub_product"] or None)
        for f in CODED_FIELDS:
            c = r.get(f"code:{f}")
            d[f] = None if _blank(c) else fmaps[f][c]
        for f, (tcol, dcol) in DATE_FIELDS.items():
            mtype = r.get(tcol) if tcol else ("TERM" if not _blank(r.get(dcol)) else None)
            d[f] = bucket_of(mtype, r.get(dcol), d0)
        for f in PASS_FIELDS:
            d[f] = None if _blank(r.get(f)) else r.get(f)
        rows.append(d)
    return pd.DataFrame(rows)


__all__ = ["CODED_FIELDS", "BUSINESS_LINES", "DATE_FIELDS", "PASS_FIELDS", "DERIVED_ORDER", "product_map", "field_map", "code_of",
           "product_code", "front_office_frame", "derive_fields", "bucket_of"]
