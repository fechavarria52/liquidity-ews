"""Synthetic front-office data (masters, codes, dates) and the EUC mapping tables that turn them into FR 2052a values.

Plain-English summary:
    In a real bank the FR 2052a is built from front-office and operations
    systems that know nothing about liquidity reporting: a product catalog,
    a customer master, a securities master, a collateral master, booking
    desks, the general ledger, the settlement system. Liquidity Risk owns the
    mapping tables that turn their codes into FR 2052a values (PID and
    sub-product, Appendix III collateral class, counterparty type, business
    line and so on), and computes the maturity buckets from the dates.

    This module builds that front-office view for the fictional bank:

    * Product catalog: one product code per booking segment and FR 2052a
      product, so several front-office products map to one PID (many to one).
    * Customer master: one row per customer (or per retail pool) with a
      front-office customer type, mapped to the FR 2052a counterparty through
      ``reference/fo_customer_types.csv``.
    * Securities master: synthetic securities, each with an asset type from
      ``reference/fo_asset_types.csv`` (for example UST-NOTE), mapped to the
      Appendix III collateral class (UST-NOTE is A-1-Q).
    * Collateral master: one row per collateral item behind a position (a
      security, a loan pool, property or cash) with its pledge purpose,
      encumbrance end date and flags.
    * Booking desks mapped to business lines, and one-to-one code tables for
      the remaining enumerated fields (accounting book, settlement method...).

    The source rows then carry only ids, codes, dates and plain facts.

    How the synthetic data is made (be clear about this): the generator
    creates positions already classified for FR 2052a. This module then gives
    each position a front-office identity that is consistent with that
    classification (for example a U.S. Treasury holding gets a Treasury
    security from the securities master). The EUC sees only the front-office
    identity and must reach the FR 2052a value through the mapping tables,
    and the checks prove it reaches the stored value. Decisions D-122, D-124.

Regulatory basis:
    The FR 2052a values the codes map to come from the instructions:
    products and sub-products (Appendix I and II-a, pp. 80 and 86),
    counterparty (Appendix II-b, p. 88), collateral classes (Appendix III,
    p. 98) and the field definitions. The front-office taxonomies and their
    mapping are Liquidity Risk judgments for the synthetic bank (D-124).

How it fits:
    Used by the workbook (master tabs, Source_Mappings and Source_Rows) only.
    The engine never reads these codes: it works on the FR 2052a records.

Run it:
    ``PYTHONPATH=src python -c "from liquidity_ews import source_codes as s; print(s.asset_types().head())"``
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import buckets, vocab

REF_DIR = Path(__file__).parent / "reference"

#: Business-line labels the generator assigns (synth._business_line); the booking desk maps to them.
BUSINESS_LINES = ("Treasury", "Markets", "Consumer Banking", "Commercial Banking")

#: Enumerated FR 2052a fields with a one-to-one front-office code table: field -> (code prefix, system).
CODED_FIELDS: dict[str, tuple[str, str]] = {
    "accounting_designation": ("ACB", "Accounting book (general ledger)"),
    "settlement": ("STL", "Settlement method (settlement system)"),
    "encumbrance_type": ("PLG", "Pledge purpose (collateral master)"),
    "insured": ("INS", "Deposit insurance code (deposit system)"),
    "maturity_optionality": ("OPT", "Call or put feature (trade booking)"),
    "loss_absorbency": ("LAB", "Instrument type (capital instruments register)"),
    "sub_product2": ("CTP", "Derivative collateral type (collateral management)"),
    "collateral_level": ("CLV", "Collateral role (collateral management)"),
}

#: Codes of CODED_FIELDS that sit on the source row itself (the pledge purpose sits on the collateral master).
ROW_CODED = tuple(f for f in CODED_FIELDS if f != "encumbrance_type")

#: FR 2052a bucket fields and the front-office dates they are computed from:
#: field -> (maturity type column or None, date column). Decision D-122.
DATE_FIELDS: dict[str, tuple[str | None, str]] = {
    "maturity_bucket": ("maturity_type", "maturity_date"),
    "forward_start_bucket": (None, "forward_start_date"),
    "effective_maturity_bucket": ("encumbrance_end_type", "encumbrance_end_date"),
}

#: Front-office facts on the source row that need no liquidity mapping: the FR 2052a field
#: takes the source value as it is (for example the currency of the trade).
PASS_FIELDS: tuple[str, ...] = (
    "reporting_entity", "currency", "converted", "internal", "internal_counterparty", "treasury_control", "trigger",
    "netting_eligible", "risk_weight", "fx_option_direction", "currency1", "currency2",
)

#: FR 2052a fields read from the customer master and the collateral master (D-124).
CUSTOMER_FIELDS = ("counterparty_id", "gsib")
COLLATERAL_FLAGS = ("rehypothecated", "unencumbered")

#: Order of the FR 2052a descriptive fields on the Source_Rows and FR2052a tabs.
DERIVED_ORDER: tuple[str, ...] = (
    "table", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket", "forward_start_bucket", "effective_maturity_bucket",
    "business_line", "accounting_designation", "encumbrance_type", "settlement", "insured", "maturity_optionality", "loss_absorbency",
    "sub_product2", "collateral_level", "collection_reference", "product_reference", "sub_product_reference",
) + PASS_FIELDS + CUSTOMER_FIELDS + COLLATERAL_FLAGS

#: Fields whose presence on a source row needs a collateral master entry.
_COLLATERAL_KEYS = ("collateral_class", "encumbrance_type", "effective_maturity_bucket") + COLLATERAL_FLAGS


def _blank(v: object) -> bool:
    """True for None, NaN or an empty string."""
    return v is None or (isinstance(v, float) and v != v) or v == ""


def _pick(key: str, n: int) -> int:
    """A stable choice in 0..n-1 for a text key (a hash, so the same key always gives the same choice, with no random state)."""
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % n


# ============================================================================ reference taxonomies
@lru_cache(maxsize=None)
def asset_types() -> pd.DataFrame:
    """The front-office asset types and their Appendix III collateral class (``reference/fo_asset_types.csv``), plus a fallback type per other class.

    Why: the asset type to collateral class mapping is a Liquidity Risk judgment
    kept in one reference file (D-124). A class the file does not cover gets a
    generic type ``AT-<class>`` so any generated data can be mapped.
    """
    df = pd.read_csv(REF_DIR / "fo_asset_types.csv", dtype=str, keep_default_na=False)
    covered = set(df["collateral_class"])
    ac = vocab.ref.asset_categories()
    extra = [{"asset_type": f"AT-{c}", "description": f"Other asset of class {c}: {d}", "is_security": "N", "collateral_class": c,
              "mapping_note": "generic fallback type (D-124)"} for c, d in zip(ac["code"], ac["description"]) if c not in covered]
    return pd.concat([df, pd.DataFrame(extra)], ignore_index=True)


@lru_cache(maxsize=None)
def customer_types() -> pd.DataFrame:
    """The front-office customer types and their FR 2052a counterparty (``reference/fo_customer_types.csv``)."""
    return pd.read_csv(REF_DIR / "fo_customer_types.csv", dtype=str, keep_default_na=False)


def _values(field: str) -> tuple[str, ...]:
    """The FR 2052a values a one-to-one coded field can take, in a fixed order."""
    if field == "settlement":
        # Reading tip: dict.fromkeys(...) keeps the first occurrence of each value, in order (an ordered de-duplication).
        return tuple(dict.fromkeys(vocab.SETTLEMENT_SECURED + vocab.SETTLEMENT_FX))
    return tuple(vocab.enum_values(field) or ())


@lru_cache(maxsize=None)
def field_map(field: str) -> pd.DataFrame:
    """The one-to-one mapping table of a coded field: front-office code -> FR 2052a value.

    Output: a DataFrame (a table of rows and columns, from the pandas library)
    with columns code, source_description, value.
    Example: field_map("settlement") maps STL-02 to Triparty.
    """
    prefix, system = CODED_FIELDS[field]
    vals = _values(field)
    return pd.DataFrame({"code": [f"{prefix}-{i + 1:02d}" for i in range(len(vals))],
                         "source_description": [f"{system}: {v}" for v in vals], "value": list(vals)})


def code_of(field: str, value: object) -> str | None:
    """The front-office code of an FR 2052a value (None for a blank value); raises KeyError for a value the table lacks."""
    if _blank(value):
        return None
    df = field_map(field)
    return dict(zip(df["value"], df["code"]))[value]


# ============================================================================ the front-office view
@dataclass
class FrontOffice:
    """The front-office data of one as-of date: the source rows and the masters they point to (Decision D-124).

    Each attribute is a DataFrame (a table of rows and columns):
    rows (one per source row), products (the product catalog), desks,
    customers, securities and collateral.
    """

    rows: pd.DataFrame
    products: pd.DataFrame
    desks: pd.DataFrame
    customers: pd.DataFrame
    securities: pd.DataFrame
    collateral: pd.DataFrame


def _type_and_date(bucket: object, as_of: dt.date) -> tuple[str | None, dt.date | None]:
    """A maturity type and date that a collateral system would hold for a bucket (first day of the bucket's range).

    Used for the effective maturity bucket, which the generator sets as a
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


def _catalog(keys: list[tuple[str, str, str | None]], prefix_of) -> tuple[pd.DataFrame, dict]:
    """Number a sorted list of (segment, pid, sub-product) keys into product codes; returns the catalog and key -> code."""
    names = vocab.product_names()
    tab = vocab.table_of_pid()
    rows, code = [], {}
    count: dict[str, int] = {}
    for seg, pid, sp in sorted(set(keys), key=lambda k: (k[0], k[1], k[2] or "")):
        p = prefix_of(seg)
        count[p] = count.get(p, 0) + 1
        c = f"{p}-{count[p]:02d}"
        code[(seg, pid, sp)] = c
        rows.append({"code": c, "source_description": f"{seg} book: {names[pid]}" + (f" / {sp}" if sp else ""),
                     "table": tab[pid], "pid": pid, "sub_product": sp or ""})
    return pd.DataFrame(rows, columns=["code", "source_description", "table", "pid", "sub_product"]), code


def front_office_frame(sources: pd.DataFrame, as_of: str) -> FrontOffice:
    """Turn the generator's source rows into the front-office view: masters plus source rows that carry ids, codes, dates and facts only.

    Why: Felix, 2026-12-14 and 2026-12-15: source rows carry front-office data
    only, the liquidity mappings live in the EUC, and the security and
    collateral data come from a securities master and a collateral master
    (Decisions D-122, D-124).
    Input: the source rows with their ``key:<field>`` columns (the FR 2052a
    fields the generator set). Output: a :class:`FrontOffice`.
    Example: a U.S. Treasury holding (collateral class A-1-Q) gets a collateral
    item COL-000001 holding security SM-00003, a Treasury note (UST-NOTE).
    """
    d0 = dt.date.fromisoformat(str(as_of))
    recs = sources.to_dict("records")
    keys = [{c[4:]: (None if _blank(v) else v) for c, v in r.items() if c.startswith("key:")} for r in recs]

    # Step 1: product catalog, one code per booking segment and FR 2052a product (many to one).
    products, pcode = _catalog([(r["segment"], k["product"], k.get("sub_product")) for r, k in zip(recs, keys)]
                                 + [("reference", k["product_reference"], k.get("sub_product_reference")) for k in keys if k.get("product_reference")],
                                 lambda seg: "REF" if seg == "reference" else seg.upper())

    # Step 2: booking desks, one per segment and business line, mapped to the business line.
    dkeys = sorted({(r["segment"], k["business_line"]) for r, k in zip(recs, keys) if k.get("business_line")})
    dcode, drows = {}, []
    for seg, bl in dkeys:
        n = sum(1 for s, _ in dkeys if s == seg)
        c = f"DSK-{seg.upper()}" + (f"-{BUSINESS_LINES.index(bl) + 1}" if n > 1 else "")
        dcode[(seg, bl)] = c
        drows.append({"code": c, "source_description": f"Booking desk for the {seg} book", "value": bl})
    desks = pd.DataFrame(drows, columns=["code", "source_description", "value"])

    # Step 3: customer master. A named counterparty is a customer; retail and small business
    # rows without an id belong to a customer pool of their segment.
    ct = customer_types()
    types_of = {cp: list(g["customer_type"]) for cp, g in ct.groupby("counterparty", sort=False)}
    cust_of, crows = [], {}
    for r, k in zip(recs, keys):
        cp = k.get("counterparty")
        if cp is None:
            cust_of.append(None)
            continue
        cid = k.get("counterparty_id") or f"POOL-{r['segment'].upper()}-{''.join(w[0] for w in cp.split()).upper()}"
        cust_of.append(cid)
        if cid not in crows:
            opts = types_of[cp]
            t = opts[_pick(cid, len(opts))]
            crows[cid] = {"customer_id": cid, "customer_name": f"Synthetic customer {cid}", "customer_type": t,
                          "fr2052a_counterparty_id": k.get("counterparty_id"), "gsib": k.get("gsib"), "pool": "Y" if cid.startswith("POOL-") else "N"}
    customers = pd.DataFrame(list(crows.values()), columns=["customer_id", "customer_name", "customer_type", "fr2052a_counterparty_id", "gsib", "pool"])
    customers = customers.sort_values("customer_id").reset_index(drop=True)

    # Step 4: securities master. Each collateral class held as securities gets a small pool of
    # synthetic securities of the asset types that map to it; a holding picks one by a stable hash.
    at = asset_types()
    at_desc = dict(zip(at["asset_type"], at["description"]))
    sec_types = {c: list(g["asset_type"]) for c, g in at[at["is_security"] == "Y"].groupby("collateral_class", sort=False)}
    any_types = {c: list(g["asset_type"]) for c, g in at.groupby("collateral_class", sort=False)}
    cc_count: dict[str, int] = {}
    for k in keys:
        cc = k.get("collateral_class")
        if cc in sec_types:
            cc_count[cc] = cc_count.get(cc, 0) + 1
    srows, pool = [], {}
    rating = {"A": "AA+", "G": "AA+", "S": "AA", "I": "A", "N": "BB", "E": ""}
    # Issuer sector by the first letter of the Appendix III collateral class, and
    # region by currency. SYNTHETIC reference data for the concentration test of
    # counsel item Q-058 (issuer, issuer group, sector, region, currency); a bank
    # takes these from its securities master. Decision D-130.
    sector = {"A": "Sovereign and central bank", "G": "Government-sponsored enterprise", "S": "Sovereign and public sector",
              "I": "Corporate", "N": "Corporate", "E": "Corporate (equity)"}
    region = {"USD": "North America", "EUR": "Europe", "GBP": "Europe", "JPY": "Asia Pacific"}
    ccys = ["USD", "USD", "EUR", "GBP", "JPY"]
    for cc in sorted(cc_count):
        n = min(8, max(2, cc_count[cc] // 15))
        ids = []
        for i in range(n):
            sid = f"SM-{len(srows) + 1:05d}"
            t = sec_types[cc][i % len(sec_types[cc])]
            srows.append({"security_id": sid, "security_name": f"Synthetic {at_desc[t]} {i + 1}", "asset_type": t,
                          "issuer": f"Synthetic issuer {cc}-{i % 3 + 1}",
                          "maturity_date": None if cc.startswith("E") else d0 + dt.timedelta(days=365 * (1 + i % 10)),
                          "rating": rating.get(cc[0], ""),
                          "issuer_group": f"Synthetic group {cc[0]}-{1 if i % 3 < 2 else 2}", "sector": sector.get(cc[0], "Other"),
                          "currency": "USD" if cc[0] in "AG" else ccys[i % len(ccys)]})
            srows[-1]["region"] = region[srows[-1]["currency"]]
            ids.append(sid)
        pool[cc] = ids
    securities = pd.DataFrame(srows, columns=["security_id", "security_name", "asset_type", "issuer", "maturity_date", "rating",
                                              "issuer_group", "sector", "region", "currency"])

    # Step 5: collateral master, one item per source row that has collateral or encumbrance data.
    col_of, lrows = [], []
    for r, k in zip(recs, keys):
        if not any(k.get(f) is not None for f in _COLLATERAL_KEYS):
            col_of.append(None)
            continue
        cid = f"COL-{len(lrows) + 1:06d}"
        col_of.append(cid)
        cc = k.get("collateral_class")
        sid = pool[cc][_pick(r["source_id"], len(pool[cc]))] if cc in pool else None
        direct = None if sid or cc is None else any_types[cc][_pick(r["source_id"], len(any_types[cc]))]
        et, ed = _type_and_date(k.get("effective_maturity_bucket"), d0)
        # One-to-four-family flag of residential property (Felix, 2026-12-16; Decision D-166): the loan system
        # records the property type, which FR 2052a does not carry. The synthetic retail book is home mortgages
        # by design, so every residential item (RESI-1ST, RESI-JR) is a one-to-four-family home: "Y".
        # Other collateral has no flag (blank).
        one_to_four = ("Y" if direct in ("RESI-1ST", "RESI-JR") else "N") if cc == "P-1" else None
        lrows.append({"collateral_id": cid, "source_id": r["source_id"], "security_id": sid, "asset_type_direct": direct,
                      "pledge_code": code_of("encumbrance_type", k.get("encumbrance_type")), "encumbrance_end_type": et, "encumbrance_end_date": ed,
                      "rehypothecated": k.get("rehypothecated"), "unencumbered": k.get("unencumbered"), "one_to_four_family": one_to_four})
    collateral = pd.DataFrame(lrows, columns=["collateral_id", "source_id", "security_id", "asset_type_direct", "pledge_code",
                                              "encumbrance_end_type", "encumbrance_end_date", "rehypothecated", "unencumbered",
                                              "one_to_four_family"])

    # Step 6: the source rows: ids, codes, dates and plain facts.
    out = []
    for i, (r, k, cust, col) in enumerate(zip(recs, keys, cust_of, col_of)):
        # line_id: a unique key per row of the booking extract (a position id alone is not unique:
        # a matched-book position gives two rows).
        row = {"record_id": r.get("record_id"), "line_id": f"LN-{i + 1:06d}", **{c: r.get(c) for c in ("source_id", "source_kind", "segment")}}
        row["product_code"] = pcode[(r["segment"], k["product"], k.get("sub_product"))]
        row["reference_product_code"] = pcode[("reference", k["product_reference"], k.get("sub_product_reference"))] if k.get("product_reference") else None
        row["customer_id"] = cust
        row["collateral_id"] = col
        row["desk_code"] = dcode.get((r["segment"], k.get("business_line"))) if k.get("business_line") else None
        for f in ROW_CODED:
            row[f"code:{f}"] = code_of(f, k.get(f))
        has_mat = k.get("maturity_bucket") is not None
        row["maturity_type"] = r.get("maturity_type") if has_mat else None
        row["maturity_date"] = r.get("maturity_date") if has_mat and r.get("maturity_type") == "TERM" else None
        row["forward_start_date"] = r.get("forward_start_date") if k.get("forward_start_bucket") is not None else None
        for f in PASS_FIELDS:
            row[f] = k.get(f)
        # Identified retail payee (Felix, 2026-12-16; Decision D-166): the deposit system records whether a retail
        # O.D.15 balance has an identified payee, which FR 2052a does not carry. The synthetic retail O.D.15 row is a
        # pool of cashier's and official checks, which have no identified holder: "N". Other rows have no flag (blank).
        row["identified_retail_payee"] = "N" if k["product"] == "O.D.15" and k.get("counterparty") == "Retail" else None
        for c, v in r.items():
            if not c.startswith("key:") and c not in row and c not in ("table", "maturity_type", "maturity_date", "forward_start_date"):
                row[c] = v
        out.append(row)
    return FrontOffice(pd.DataFrame(out), products, desks, customers, securities, collateral)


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


def derive_fields(fo: FrontOffice, as_of: str) -> pd.DataFrame:
    """Apply the masters and mapping tables to the source rows, giving the FR 2052a fields (the Python twin of the EUC formulas).

    Why: proves that the mappings reproduce the stored FR 2052a record of every
    source row (Decisions D-122, D-124; tests/test_traceability.py).
    Output: one row per source row with record_id and the fields in DERIVED_ORDER.
    """
    d0 = dt.date.fromisoformat(str(as_of))
    pm = fo.products.set_index("code")
    cust = fo.customers.set_index("customer_id")
    col = fo.collateral.set_index("collateral_id")
    sec_type = dict(zip(fo.securities["security_id"], fo.securities["asset_type"]))
    cc_of = dict(zip(asset_types()["asset_type"], asset_types()["collateral_class"]))
    cp_of = dict(zip(customer_types()["customer_type"], customer_types()["counterparty"]))
    bl_of = dict(zip(fo.desks["code"], fo.desks["value"]))
    fmaps = {f: dict(zip(field_map(f)["code"], field_map(f)["value"])) for f in CODED_FIELDS}

    def nz(v: object) -> object:
        """Blank as None."""
        return None if _blank(v) else v

    rows = []
    for r in fo.rows.to_dict("records"):
        p = pm.loc[r["product_code"]]
        d = {"record_id": r["record_id"], "table": p["table"], "product": p["pid"], "sub_product": p["sub_product"] or None}
        if not _blank(r.get("reference_product_code")):
            q = pm.loc[r["reference_product_code"]]
            d.update(collection_reference=q["table"], product_reference=q["pid"], sub_product_reference=q["sub_product"] or None)
        if not _blank(r.get("customer_id")):
            c = cust.loc[r["customer_id"]]
            d.update(counterparty=cp_of[c["customer_type"]], counterparty_id=nz(c["fr2052a_counterparty_id"]), gsib=nz(c["gsib"]))
        if not _blank(r.get("collateral_id")):
            c = col.loc[r["collateral_id"]]
            atype = sec_type[c["security_id"]] if not _blank(c["security_id"]) else nz(c["asset_type_direct"])
            d["collateral_class"] = cc_of[atype] if atype else None
            d["encumbrance_type"] = fmaps["encumbrance_type"][c["pledge_code"]] if not _blank(c["pledge_code"]) else None
            d["effective_maturity_bucket"] = bucket_of(nz(c["encumbrance_end_type"]), c["encumbrance_end_date"], d0)
            d["rehypothecated"], d["unencumbered"] = nz(c["rehypothecated"]), nz(c["unencumbered"])
        d["business_line"] = bl_of.get(r.get("desk_code")) if not _blank(r.get("desk_code")) else None
        for f in ROW_CODED:
            c = r.get(f"code:{f}")
            d[f] = None if _blank(c) else fmaps[f][c]
        for f, (tcol, dcol) in DATE_FIELDS.items():
            if f == "effective_maturity_bucket":
                continue
            mtype = r.get(tcol) if tcol else ("TERM" if not _blank(r.get(dcol)) else None)
            d[f] = bucket_of(mtype, r.get(dcol), d0)
        for f in PASS_FIELDS:
            d[f] = nz(r.get(f))
        rows.append(d)
    return pd.DataFrame(rows).reindex(columns=["record_id", *DERIVED_ORDER])


__all__ = ["CODED_FIELDS", "ROW_CODED", "DATE_FIELDS", "PASS_FIELDS", "CUSTOMER_FIELDS", "COLLATERAL_FLAGS", "DERIVED_ORDER", "FrontOffice",
           "asset_types", "customer_types", "field_map", "code_of", "front_office_frame", "derive_fields", "bucket_of"]
