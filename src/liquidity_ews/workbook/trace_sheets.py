"""Traceability tabs: Source_Rows, Appendix_Lists, Record_Checks and Product_Map.

Plain-English summary:
    Makes every FR 2052a data element traceable inside the workbook, in two
    directions below the record:

    * Amount: the Source_Rows tab lists the rows (positions and derived rows)
      that the generator added together into each record. On Record_Checks a live
      SUMIFS (an Excel function that adds the cells of one column whose row
      matches a condition) rebuilds each record's amounts from those rows.
    * Classification: the Appendix_Lists tab holds the FR 2052a Appendix I to IV
      lists (products per table, sub-products, counterparty groups, collateral
      class requirements, forward-start exclusions, asset categories, maturity
      buckets and the firm's bucket tailoring). On Record_Checks live formulas
      test each record's field values against those lists.

    * Mapping: the Product_Map tab shows how each FR 2052a product maps to the
      LCR, NSFR and wSTWF: every mapping rule (the Fed's Appendix VI, VII and
      VIII rows plus the engine's supplementary rules) with its filters on
      product, sub-product, counterparty, collateral class, maturity and other
      fields, and per product the rules that can apply and how many records
      and data-tab rows each produced on the as-of date.

    Upward tracing (record to rule to ratio) is on the FR2052a, data and
    calculation tabs, so with these tabs a number can be followed from the
    Dashboard down to the rows behind a record and the appendix rule that
    allows its classification.

Regulatory basis:
    FR 2052a instructions (02/26/2025): Appendix I (p. 80, tables, fields and
    aggregation), II-a (p. 86, sub-products), II-b (p. 88, counterparty),
    II-c (p. 91, collateral class), II-d (p. 95, forward start exclusions),
    III (p. 98, asset categories), IV-a and IV-b (pp. 101 to 102, maturity
    buckets and tailoring), VI to VIII (p. 106, the Fed staff mapping documents
    for the LCR, wSTWF and NSFR; supplementary rules per Decision D-50). Lists come from the reference CSVs
    (``src/liquidity_ews/reference/``). Design: Decisions D-116 to D-121.

How it fits:
    Called by build.py after the FR2052a tab is written (it needs that tab's
    column letters). Each check total registers its Python counterpart with
    ``ctx.rec`` for the Reconciliation tab: the tie-out from
    :func:`liquidity_ews.sources.tie_out` and the Appendix failures from
    :func:`liquidity_ews.workbook.inputs.appendix_failures`.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .. import buckets, schema, source_codes as sc, vocab
from .calc_sheets import A, Ctx, _link, rng
from openpyxl.utils import column_index_from_string

from .styles import F_DATE, F_INT, F_SCI, F_USD, Writer, get_column_letter, pass_fail, print_setup, protect

LISTS = "Appendix_Lists"
CHECKS = "Record_Checks"
SOURCES = "Source_Rows"

#: Tie-out tolerance in native-currency millions (Decision D-118): Appendix I amounts are
#: reported to 0.01, so a rounded record may differ from its unrounded source sum by up to
#: 0.005; 1E-9 more absorbs floating-point noise. A control setting, not a supervisory parameter.
TOL_SOURCE = 0.005 + 1e-9

def _ref_csv(name: str) -> pd.DataFrame:
    """Read one reference CSV shipped with the package."""
    return pd.read_csv(Path(vocab.__file__).parent / "reference" / name, dtype=str, keep_default_na=False)


# ============================================================================ Appendix_Lists
def sheet_appendix_lists(ctx: Ctx) -> None:
    """Write the Appendix_Lists tab: the FR 2052a Appendix I to IV lists the Record_Checks formulas look up.

    Why: a reviewer must see the rule that allows each classification, not only
    a pass mark (Decision D-117). Every list is copied from the reference CSVs
    and labeled with its appendix and page.
    Output: named column ranges in ``ctx.ranges`` (for example ``ap_pid``).
    """
    f = ctx.inp.firm
    ws = ctx.wb.create_sheet(LISTS)
    w = Writer(ws)
    w.title("Appendix_Lists - FR 2052a Appendix I to IV lists used by Record_Checks (from the reference CSVs)",
            "Instructions dated 02/26/2025. App. I p. 80; II-a p. 86; II-b p. 88; II-c p. 91; II-d p. 95; III p. 98; IV-a p. 101; IV-b p. 102.",
            f"Bucket tailoring shown for the firm: Appendix IV-b group {f.bucket_tailoring_group}, aggregation of >= 1 year maturities "
            f"{'elected' if f.aggregate_long_buckets else 'not elected'} (config/firm.yaml). ALL = every Appendix IV-a bucket is allowed.")
    hr = 5
    pinfo = vocab.products_by_pid()
    tab_of = vocab.table_of_pid()
    all_b = frozenset(buckets.BUCKETS)

    # Step 1: products by table (Appendix I and II), with each product's requirements.
    prod_rows, sp_rows, sp2_rows, cp_rows, mbl_rows = [], [], [], [], []
    for pid, info in pinfo.items():
        sps = vocab.sub_products(pid)
        sp2 = [v for v in (info.get("subproduct2_values") or "").split("|") if v]
        cpl = schema._canonical_cp_list(info.get("counterparty_applicable") or "")  # noqa: SLF001 - same parser as the engine
        allowed = buckets.allowed_buckets(f.bucket_tailoring_group, pid, f.aggregate_long_buckets)
        prod_rows.append([tab_of[pid], pid, info.get("product_name", ""), "Y" if sps else "N", "Y" if sp2 else "N",
                          info.get("counterparty_required", ""), "Y" if cpl is not None else "N", info.get("collateral_class_required", ""),
                          info.get("forward_start_allowed", ""), "ALL" if allowed == all_b else "LIST"])
        sp_rows += [[pid, v] for v in sps]
        sp2_rows += [[pid, v] for v in sp2]
        cp_rows += [[pid, v] for v in sorted(cpl or [])]
        if allowed != all_b:
            mbl_rows += [[pid, b] for b in buckets.BUCKETS if b in allowed]
    ac = _ref_csv("asset_categories.csv")
    valid_cc = set(vocab.enum_values("collateral_class") or ())
    from ..rules import COLLATERAL_SETS

    def grp(c: str) -> str:
        """The App VI collateral group of a class (L1, L2A, L2B, OTHER or NON_HQLA), as the engine uses it."""
        return next((g for g in ("L1", "L2A", "L2B", "OTHER") if c in COLLATERAL_SETS[g]), "NON_HQLA")

    ac_rows = [[c, d, lvl, grp(c)] for c, d, lvl in zip(ac["code"], ac["description"], ac["hqla_level"]) if c in valid_cc]
    mb_rows = [[b, i] for i, b in enumerate(buckets.BUCKETS)]
    cpv_rows = [[v] for v in (vocab.enum_values("counterparty") or ())]

    # Each block: (first column, block title, headers, rows, {range key: column offset}).
    blocks = [
        (1, "Products by table (App. I / II)", ["Table", "PID", "Product", "Sub-product required (II-a)", "Sub-Product 2 required (II-a)",
                                                 "Counterparty required (II-b)", "Counterparty group listed (II-b)", "Collateral class (II-c)",
                                                 "Forward start allowed (II-d)", "Buckets allowed (IV-b)"], prod_rows,
         {"ap_tab": 0, "ap_pid": 1, "ap_spreq": 3, "ap_sp2req": 4, "ap_cpreq": 5, "ap_cplist": 6, "ap_cc": 7, "ap_fs": 8, "ap_mb": 9}),
        (12, "Sub-products (II-a)", ["PID", "Sub-product"], sp_rows, {"sp_pid": 0, "sp_val": 1}),
        (15, "Sub-Product 2 (II-a)", ["PID", "Sub-Product 2"], sp2_rows, {"sp2_pid": 0, "sp2_val": 1}),
        (18, "Applicable counterparties (II-b)", ["PID", "Counterparty"], cp_rows, {"cp_pid": 0, "cp_val": 1}),
        (21, "Counterparty values", ["Counterparty"], cpv_rows, {"cpv": 0}),
        (23, "Asset categories (III)", ["Code", "Description", "HQLA level", "App. VI group"], ac_rows, {"ac_code": 0, "ac_grp": 3}),
        (28, "Maturity buckets (IV-a)", ["Bucket", "Order"], mb_rows, {"mb_val": 0}),
        (31, "Restricted buckets (IV-b)", ["PID", "Allowed bucket"], mbl_rows, {"mbl_pid": 0, "mbl_val": 1}),
    ]
    for c0, title, hdr, rows, keys in blocks:
        w.put(hr - 1, c0, title, "label_b")
        w.header(hr, c0, hdr)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                w.put(hr + 1 + i, c0 + j, v, "label", F_INT if isinstance(v, int) else None)
        r1 = hr + max(len(rows), 1)
        for k, off in keys.items():
            ctx.ranges[k] = rng(LISTS, get_column_letter(c0 + off), hr + 1, r1)
    w.widths([7, 8, 34, 10, 10, 10, 10, 13, 10, 10, 2, 8, 34, 2, 8, 30, 2, 8, 30, 2, 30, 2, 9, 50, 10, 10, 2, 16, 6, 2, 8, 16])
    ws.freeze_panes = f"A{hr + 1}"
    print_setup(ws)
    protect(ws)


# ============================================================================ data-tab amounts linked to FR2052a
def _commitment_weights() -> tuple[float, float]:
    """The Level 1 and Level 2A weights of the App VI committed-facility amount expression, read from lcr_mapping.csv.

    Why: rule 3 of the project (no supervisory number typed into code). The
    expression "MAX(0,Maturity Amount - SECURING_HQLA) where SECURING_HQLA =
    Collateral Value x (1.00 if Collateral Class in {L1}; 0.85 if in {L2A}; else 0)"
    is the amount field of the §249.32(e) rules; the two weights are taken from that text.
    Example: the current file gives (1.0, 0.85).
    """
    import re

    df = _ref_csv("lcr_mapping.csv")
    for e in df["amount_field"]:
        m = re.search(r"\(([\d.]+) if Collateral Class in \{L1\}; ([\d.]+) if in \{L2A\}", e)
        if m:
            return float(m.group(1)), float(m.group(2))
    raise ValueError("lcr_mapping.csv has no committed-facility amount expression")


def add_link_constants(ctx: Ctx, ws, row: int, col: int) -> int:
    """Write the two committed-facility weights as named input cells on Rules; return the next free row.

    Why: the LCR_Data amount formula for §249.32(e) rows uses them (Decision D-121).
    """
    w = Writer(ws)
    l1, l2a = _commitment_weights()
    for i, (nm, label, v) in enumerate((("COMMIT_L1", "Committed facility: weight of Level 1 collateral (App. VI amount field)", l1),
                                         ("COMMIT_L2A", "Committed facility: weight of Level 2A collateral (App. VI amount field)", l2a))):
        w.put(row + i, col, label)
        w.put(row + i, col + 1, v, "input", "0.0000")
        w.put(row + i, col + 2, "§249.32(e); lcr_mapping.csv")
        ctx.names[nm] = A("Rules", get_column_letter(col + 1), row + i)
    return row + 2


def record_amount_formula(ctx: Ctx, amount_field: str, rid: str, rows: dict[str, int]) -> str | None:
    """Excel formula for a data-tab row's amount, built from the record's cells on the FR2052a tab.

    Why: every number must be traceable by a person (Felix, 2026-12-14;
    Decision D-121). The data tabs used to carry the engine's amount as a value;
    now the amount is the record's FR 2052a field (itself the sum of its source
    rows), or the rule's amount expression applied to those fields.
    Inputs: the rule's amount field text (as in the mapping CSV), the record id
    and the record -> FR2052a row map. Output: formula text, or None when the
    expression is not one of the four known kinds (the engine value then stays).
    Examples: "Maturity Amount" gives ``=FR2052a!$N12``; "MIN(Maturity Amount,
    Collateral Value)" gives ``=MIN(FR2052a!$N12,FR2052a!$P12)``.
    """
    from .. import rules as rules_mod

    rr = rows.get(rid)
    if rr is None:
        return None

    def cell(c: str) -> str | None:
        """Reference to field ``c`` of the record on the FR2052a tab."""
        letter = ctx.refs.get(f"rec_col:{c}")
        return f"FR2052a!${letter}{rr}" if letter else None

    try:
        spec = rules_mod._parse_amount("workbook", amount_field)  # noqa: SLF001 - the engine's own parser
    except rules_mod.RuleParseError:
        return None
    refs = [cell(c) for c in spec.columns if c != "collateral_class"]
    if any(x is None for x in refs):
        return None
    if spec.kind == "field":
        return f"=N({refs[0]})"
    if spec.kind == "min":
        return f"=MIN({refs[0]},{refs[1]})"
    if spec.kind == "first_nonnull":
        return f'=IF({refs[0]}="",N({refs[1]}),{refs[0]})'
    if spec.kind == "commitment_net":
        cc = cell("collateral_class")
        if cc is None:
            return None
        grp = f'IFERROR(INDEX({ctx.ranges["ac_grp"]},MATCH({cc},{ctx.ranges["ac_code"]},0)),"")'
        return f'=MAX(0,N({refs[0]})-N({refs[1]})*IF({grp}="L1",COMMIT_L1,IF({grp}="L2A",COMMIT_L2A,0)))'
    return None


MAPS = "Source_Mappings"
POSN = "Positions"
CUST = "Customer_Master"
SECM = "Securities_Master"
COLM = "Collateral_Master"

#: Front-office columns of the Source_Rows tab: (column key, header). Ids into the masters and
#: product and desk codes first, then one-to-one codes, dates and facts. Decisions D-122, D-124.
def _fo_columns() -> list[tuple[str, str]]:
    """The front-office (input) columns of Source_Rows, in order: (key, header)."""
    cols = [("source_id", "Source id (position)"), ("source_kind", "How the row was made"), ("segment", "Segment (book)"),
            ("product_code", "Product code (product catalog)"), ("reference_product_code", "Reference product code (S.B adjustments)"),
            ("customer_id", "Customer id (Customer_Master)"), ("collateral_id", "Collateral id (Collateral_Master)"),
            ("desk_code", "Booking desk code")]
    cols += [(f"code:{f}", f"{sys_} code") for f, (_, sys_) in sc.CODED_FIELDS.items() if f in sc.ROW_CODED]
    cols += [("maturity_type", "Maturity type (TERM / OPEN / PERPETUAL)"), ("maturity_date", "Maturity date"), ("forward_start_date", "Forward start date")]
    cols += [(f, f"{f} (front office)") for f in sc.PASS_FIELDS]
    cols += [("identified_retail_payee", "Identified retail payee (Y/N, deposit system; D-166)")]
    return cols


#: Lookup columns of Source_Rows: values read from a master by id (key, header, master tab, master column key, id column key).
_LOOKUPS = [
    ("customer_type", "Customer type (from Customer_Master)", CUST, "customer_type", "customer_id"),
    ("asset_type", "Asset type (from Collateral_Master)", COLM, "asset_type", "collateral_id"),
    ("pledge_code", "Pledge purpose code (from Collateral_Master)", COLM, "pledge_code", "collateral_id"),
    ("encumbrance_end_type", "Encumbrance end type (from Collateral_Master)", COLM, "encumbrance_end_type", "collateral_id"),
    ("encumbrance_end_date", "Encumbrance end date (from Collateral_Master)", COLM, "encumbrance_end_date", "collateral_id"),
]

#: FR 2052a fields that Source_Rows derives with a formula (the rest are passed through as they are).
_DERIVED = [f for f in sc.DERIVED_ORDER if f not in sc.PASS_FIELDS]


def _src_layout(ctx: Ctx) -> None:
    """Fix every Source_Rows column letter and range before any tab is written (Decisions D-120, D-122, D-124).

    Why: the FR2052a tab is written first, but its cells are formulas over
    Source_Rows. Column positions depend only on the list of columns and the
    number of rows, which are known in advance.
    Layout: A #, B record id, C source id, D how made, E segment, then the
    front-office columns, the lookups into the masters, the derived FR 2052a
    fields, the key check, and the amounts.
    """
    fo = ctx.fo.rows
    r0, r1 = 6, 6 + max(len(fo), 1) - 1
    ctx.refs["src_r0"], ctx.refs["src_r1"] = str(r0), str(r1)
    ctx.ranges["src_rid"] = rng(SOURCES, "B", r0, r1)
    layout: list[tuple[str, str, str]] = [("fo", k, f"{h} (from Positions)") for k, h in _fo_columns()]
    layout += [("lookup", k, h) for k, h, *_ in _LOOKUPS]
    layout += [("derived", f, f"{f} (FR 2052a, mapped)") for f in _DERIVED]
    layout += [("keycheck", "fields_key", "FR 2052a fields of this row (joined)"), ("keycheck", "key_ok", "Same fields as its record")]
    fo_keys = {k for k, _ in _fo_columns()}
    layout += [("amount", a, f"{a} (from Positions)") for a in _amount_cols(ctx)]
    ctx.src_layout = []
    for c, (kind, k, h) in enumerate(layout, start=5):
        letter = get_column_letter(c)
        ctx.src_layout.append((kind, k, h, letter))
        key = {"fo": "srcc", "lookup": "srcl", "derived": "srcf", "keycheck": "srck", "amount": "src"}[kind]
        ctx.ranges[f"{key}:{k}"] = rng(SOURCES, letter, r0, r1)
        ctx.refs[f"{key}_col:{k}"] = letter


def _amount_cols(ctx: Ctx) -> list[str]:
    """The amount columns of the booking extract, in a fixed order."""
    keys = {k for k, _ in _fo_columns()}
    return [a for a in ctx.fo.rows.columns if a not in ("record_id", "line_id") and a not in keys]


def field_source_col(ctx: Ctx, f: str) -> str | None:
    """The Source_Rows range an FR 2052a field is read from: its derived column, or the front-office column for a pass-through fact."""
    return ctx.ranges.get(f"srcf:{f}") or ctx.ranges.get(f"srcc:{f}")


def plan_source_ranges(ctx: Ctx) -> None:
    """Build the front-office view, write the master tabs and Source_Mappings, and fix the Source_Rows layout (D-120, D-122, D-124).

    Why: the FR2052a tab is written first and reads Source_Rows by formula, so
    the column letters, master ranges and mapping-table ranges must exist
    before it. That the mappings reproduce the stored file is proved in the
    workbook (Record_Checks column T) and in tests/test_traceability.py.
    """
    src = ctx.inp.sources
    ctx.fo = None
    if src is None:
        return
    ctx.fo = sc.front_office_frame(src, str(ctx.inp.as_of))
    sheet_masters(ctx)
    sheet_source_mappings(ctx)
    _src_layout(ctx)


def _master(ctx: Ctx, sheet: str, title: str, notes: tuple[str, str], df: pd.DataFrame, headers: dict[str, str],
            formulas: dict[str, tuple[str, object]] | None = None) -> None:
    """Write one master tab: a title, a header row and one row per entry; record each column's range as ``<sheet>:<column>``.

    ``formulas`` maps a column key to (header, function of the row number giving
    the formula), for columns the tab works out itself (black).
    """
    ws = ctx.wb.create_sheet(sheet)
    w = Writer(ws)
    w.title(title, *notes)
    hr, r0 = 5, 6
    cols = list(headers) + list(formulas or {})
    w.header(hr, 1, [headers.get(c) or formulas[c][0] for c in cols])
    r1 = r0 + max(len(df), 1) - 1
    for j, c in enumerate(cols):
        ctx.ranges[f"{sheet}:{c}"] = rng(sheet, get_column_letter(1 + j), r0, r1)
    for i, d in enumerate(df.to_dict("records")):
        r = r0 + i
        for j, c in enumerate(cols):
            if c in headers:
                v = d.get(c)
                w.put(r, 1 + j, None if sc._blank(v) else v, "input" if j else "label", F_DATE if c.endswith("_date") else None)  # noqa: SLF001
            else:
                w.put(r, 1 + j, formulas[c][1](r), "formula")
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(cols))}{r1}"
    w.widths([16] + [24] * (len(cols) - 1))
    ws.freeze_panes = f"B{r0}"
    print_setup(ws)
    protect(ws)


def sheet_masters(ctx: Ctx) -> None:
    """Write the Customer_Master, Securities_Master and Collateral_Master tabs (Felix, 2026-12-15; Decision D-124).

    Why: front-office reference data a real bank keeps outside liquidity
    reporting. Source_Rows points into them by id; the FR 2052a counterparty
    and collateral class are reached only through these masters and the
    mapping tables on Source_Mappings. All entries are synthetic.
    """
    fo, as_of = ctx.fo, ctx.inp.as_of
    # The booking-system extract: one line per position (or derived row), raw input (Felix, 2026-12-15; D-127).
    pos = fo.rows.drop(columns=["record_id"])
    hdrs = {"line_id": "Line id"} | {k: h for k, h in _fo_columns()} | {a: a for a in _amount_cols(ctx)}
    _master(ctx, POSN, f"Positions - booking and settlement system extract of {as_of}: {len(pos):,} lines (synthetic)",
            ("Raw front-office input: ids into the masters, product and desk codes, dates, trade facts and amounts (native-currency millions, "
             "unrounded). No liquidity classification. Source_Rows reads every column from here by line id. Also saved as a CSV file.",
             "Line id is unique per line; a matched-book position gives two lines with the same position id. D-127."),
            pos, hdrs)
    note = "Synthetic front-office reference data (source_codes.py, D-124). Blue = master data; black = formulas. Also saved as a CSV file next to the workbook."
    _master(ctx, CUST, f"Customer_Master - {len(fo.customers):,} customers and retail pools of {as_of}",
            (note, "Customer type maps to the FR 2052a counterparty on Source_Mappings (reference/fo_customer_types.csv). "
                   "Retail and small business pools have no FR 2052a counterparty id."),
            fo.customers, {"customer_id": "Customer id", "customer_name": "Customer name", "customer_type": "Customer type",
                           "fr2052a_counterparty_id": "FR 2052a counterparty id", "gsib": "G-SIB (Y/N)", "pool": "Retail or small business pool"})
    _master(ctx, SECM, f"Securities_Master - {len(fo.securities):,} securities held or received as collateral on {as_of}",
            (note, "Asset type maps to the Appendix III collateral class on Source_Mappings (reference/fo_asset_types.csv)."),
            fo.securities, {"security_id": "Security id", "security_name": "Security name", "asset_type": "Asset type", "issuer": "Issuer",
                            "maturity_date": "Maturity date", "rating": "Rating", "issuer_group": "Issuer group", "sector": "Sector",
                            "region": "Region", "currency": "Currency"})
    sec_id, sec_at = ctx.ranges[f"{SECM}:security_id"], ctx.ranges[f"{SECM}:asset_type"]
    _master(ctx, COLM, f"Collateral_Master - {len(fo.collateral):,} collateral items behind the positions of {as_of}",
            (note, "A security item takes its asset type from Securities_Master; other items (loans, property, cash) carry it directly. "
                   "Pledge purpose maps to the FR 2052a encumbrance type; the end date gives the effective maturity bucket."),
            fo.collateral, {"collateral_id": "Collateral id", "source_id": "Position (source id)", "security_id": "Security id",
                            "asset_type_direct": "Asset type (non-security item)", "pledge_code": "Pledge purpose code",
                            "encumbrance_end_type": "Encumbrance end type", "encumbrance_end_date": "Encumbrance end date",
                            "rehypothecated": "Rehypothecated (Y/N)", "unencumbered": "Unencumbered (Y/N)",
                            "one_to_four_family": "One-to-four-family (Y/N, residential property; D-166)"},
            {"asset_type": ("Asset type (used)", lambda r: f'=IF($C{r}="",IF($D{r}="","",$D{r}),INDEX({sec_at},MATCH($C{r},{sec_id},0)))')})


def sheet_source_mappings(ctx: Ctx) -> None:
    """Write the Source_Mappings tab: the Liquidity Risk mapping tables that turn front-office codes into FR 2052a values.

    Why: Felix, 2026-12-14: front-office systems carry their own codes, and
    the mapping to FR 2052a lives in the EUC where a reviewer can see and test
    it (Decisions D-122, D-124). One block per mapping; each names its source
    file. The maturity bucket table (Appendix IV-a, p. 101) turns a day count
    into a bucket.
    Example: asset type UST-NOTE maps to collateral class A-1-Q; 12 days to
    maturity falls in the bucket whose first day is the largest one not above
    12, which is "Day 12".
    """
    fo = ctx.fo
    ws = ctx.wb.create_sheet(MAPS)
    w = Writer(ws)
    w.title(f"Source_Mappings - Liquidity Risk mapping tables: front-office codes to FR 2052a values (as of {ctx.inp.as_of})",
            "Source_Rows holds front-office data only; every FR 2052a field there is a formula that looks its code up here (INDEX / MATCH), "
            "directly or through Customer_Master and Collateral_Master, or computes its maturity bucket from the dates and the as-of date below.",
            "Several front-office codes may map to one FR 2052a value (many to one). Tables are copied straight from the files named in each title; "
            "the FR 2052a values themselves come from the reference CSVs the engine reads. A missing code shows UNMAPPED. D-122, D-124.")
    w.put(4, 1, "As-of date (T)", "label_b")
    w.put(4, 3, dt.date.fromisoformat(str(ctx.inp.as_of)), "input", F_DATE)
    ctx.names["AS_OF_DATE"] = A(MAPS, "C", 4)
    r = 6

    def block(key: str, title: str, cite: str, hdr: list[str], data: list[list]) -> None:
        """Write one mapping table and record the range of each of its columns as ``map:<key>:<i>``."""
        nonlocal r
        w.section(r, f"{title} ({cite})", len(hdr))
        r += 1
        w.header(r, 1, hdr)
        r0 = r + 1
        for i, row in enumerate(data):
            for j, v in enumerate(row):
                w.put(r0 + i, 1 + j, None if sc._blank(v) else v, "input" if j > 0 else "label")  # noqa: SLF001
        r1 = r0 + max(len(data), 1) - 1
        for j in range(len(hdr)):
            ctx.ranges[f"map:{key}:{j}"] = rng(MAPS, get_column_letter(1 + j), r0, r1)
        r = r1 + 2

    block("product", "Product catalog: product code to FR 2052a table, PID and sub-product",
          "FR 2052a App. I p. 80, II-a p. 86; codes: synthetic catalog (source_codes.py); values: reference/products.csv",
          ["Product code", "Front-office description", "FR 2052a table", "PID", "Sub-product"],
          [list(x) for x in fo.products[["code", "source_description", "table", "pid", "sub_product"]].itertuples(index=False)])
    at = sc.asset_types()
    block("asset", "Asset type to Appendix III collateral class", "FR 2052a App. III p. 98; file reference/fo_asset_types.csv (AT-... rows: generic fallback)",
          ["Asset type", "Description", "FR 2052a collateral class", "Security (Y/N)", "Mapping note"],
          [list(x) for x in at[["asset_type", "description", "collateral_class", "is_security", "mapping_note"]].itertuples(index=False)])
    ct = sc.customer_types()
    block("customer", "Customer type to FR 2052a counterparty", "FR 2052a App. II-b p. 88; file reference/fo_customer_types.csv",
          ["Customer type", "Description", "FR 2052a counterparty", "Mapping note"],
          [list(x) for x in ct[["customer_type", "description", "counterparty", "mapping_note"]].itertuples(index=False)])
    block("desk", "Booking desk to FR 2052a business line", "field definition; synthetic desks (source_codes.py)",
          ["Desk code", "Description", "FR 2052a business line"], [list(x) for x in fo.desks[["code", "source_description", "value"]].itertuples(index=False)])
    files = {"settlement": "settlement lists in vocab.py"}
    cites = {"sub_product2": "App. II-a p. 86"}
    for f, (prefix, system) in sc.CODED_FIELDS.items():
        fm = sc.field_map(f)
        block(f, f"{system} to FR 2052a {f}", "FR 2052a " + cites.get(f, "field definition") + f"; file {files.get(f, 'reference/field_values.csv')}",
              ["Code", "Front-office description", f"FR 2052a {f}"], [list(x) for x in fm[["code", "source_description", "value"]].itertuples(index=False)])
    # Which table has which field, so every formula in a column can decide for itself that a field
    # does not apply and return "" (Felix, 2026-12-15; Decision D-126).
    block("fields", "FR 2052a fields by table (a field not listed for a table returns blank)", "FR 2052a App. I p. 80; file reference/fields.csv",
          ["Table", "Field"], [[t, c] for t in vocab.tables() for c in ("table", *schema.table_columns(t))])
    ctx.ranges["fa_tab"], ctx.ranges["fa_field"] = ctx.ranges["map:fields:0"], ctx.ranges["map:fields:1"]
    term = [b for b in buckets.BUCKETS if b not in (buckets.OPEN, buckets.PERPETUAL)]
    block("bucket", "Days to maturity to FR 2052a maturity bucket (TERM items; OPEN gives Open, PERPETUAL gives Perpetual)",
          "FR 2052a App. IV-a p. 101; file reference/maturity_buckets.csv", ["Bucket", "From day", "To day"], [[b, *buckets.bucket_range(b)] for b in term])
    w.widths([16, 58, 26, 12, 40])
    ws.freeze_panes = "A6"
    print_setup(ws)
    protect(ws)


def applies(ctx: Ctx, table_cell: str, field: str) -> str:
    """Excel test: TRUE when the table in ``table_cell`` has ``field`` (the fields-by-table list on Source_Mappings, D-126)."""
    return f'COUNTIFS({ctx.ranges["fa_tab"]},{table_cell},{ctx.ranges["fa_field"]},"{field}")>0'


def _lookup(ctx: Ctx, key: str, code_cell: str, out_col: int) -> str:
    """Excel text: the value in column ``out_col`` of mapping table ``key`` for the code in ``code_cell`` ("" for a blank result)."""
    v = f"INDEX({ctx.ranges[f'map:{key}:{out_col}']},MATCH({code_cell},{ctx.ranges[f'map:{key}:0']},0))"
    return f'IFERROR(IF({v}="","",{v}),"UNMAPPED")'


def _master_value(ctx: Ctx, sheet: str, col: str, id_cell: str) -> str:
    """Excel formula: the value of column ``col`` on a master tab for the id in ``id_cell`` (blank id or blank value gives "")."""
    v = f"INDEX({ctx.ranges[f'{sheet}:{col}']},MATCH({id_cell},{ctx.ranges[f'{sheet}:{_ID_COL[sheet]}']},0))"
    return f'=IF({id_cell}="","",IFERROR(IF({v}="","",{v}),"UNKNOWN ID"))'


_ID_COL = {CUST: "customer_id", SECM: "security_id", COLM: "collateral_id", POSN: "line_id"}


def _derived_formula(ctx: Ctx, f: str, r: int) -> str:
    """The Source_Rows formula of one derived FR 2052a field in row ``r`` (Decisions D-122, D-124).

    Example: counterparty is the customer type (looked up on Customer_Master by
    customer id) mapped on Source_Mappings; maturity bucket is "Open" for OPEN,
    "Perpetual" for PERPETUAL, else the bucket whose first day is the largest
    not above (maturity date - as-of date).
    """
    C = lambda k: f"${ctx.refs['srcc_col:' + k]}{r}"  # noqa: E731 - Reading tip: lambda is a one-line function
    L = lambda k: f"${ctx.refs['srcl_col:' + k]}{r}"  # noqa: E731

    def mapped(key: str, cell: str, out_col: int = 2) -> str:
        """Blank stays blank; otherwise the code's value in mapping table ``key``."""
        return f'=IF({cell}="","",{_lookup(ctx, key, cell, out_col)})'

    if f in ("table", "product", "sub_product"):
        return "=" + _lookup(ctx, "product", C("product_code"), {"table": 2, "product": 3, "sub_product": 4}[f])
    if f in ("collection_reference", "product_reference", "sub_product_reference"):
        return mapped("product", C("reference_product_code"), {"collection_reference": 2, "product_reference": 3, "sub_product_reference": 4}[f])
    if f == "counterparty":
        return mapped("customer", L("customer_type"))
    if f in sc.CUSTOMER_FIELDS:
        return _master_value(ctx, CUST, {"counterparty_id": "fr2052a_counterparty_id", "gsib": "gsib"}[f], C("customer_id"))
    if f == "collateral_class":
        return mapped("asset", L("asset_type"))
    if f == "encumbrance_type":
        return mapped("encumbrance_type", L("pledge_code"))
    if f in sc.COLLATERAL_FLAGS:
        return _master_value(ctx, COLM, f, C("collateral_id"))
    if f == "business_line":
        return mapped("desk", C("desk_code"))
    if f in sc.CODED_FIELDS:
        return mapped(f, C(f"code:{f}"))
    if f in sc.DATE_FIELDS:
        tcol, dcol = sc.DATE_FIELDS[f]
        ref = L if f == "effective_maturity_bucket" else C
        days = f"{ref(dcol)}-AS_OF_DATE"
        bk = f'IFERROR(INDEX({ctx.ranges["map:bucket:0"]},MATCH({days},{ctx.ranges["map:bucket:1"]},1)),"MATURED")'
        if tcol is None:
            return f'=IF({ref(dcol)}="","",{bk})'
        t = ref(tcol)
        return f'=IF({t}="","",IF({t}="OPEN","Open",IF({t}="PERPETUAL","Perpetual",{bk})))'
    raise KeyError(f)


def _joined(cells: list[str]) -> str:
    """Excel text joining cells with "|" (the & operator), for comparing all fields of a row at once."""
    return '&"|"&'.join(cells)


def source_amount_formula(ctx: Ctx, column: str, r: int) -> str | None:
    """The FR2052a amount formula for one field of the record in row ``r``: the sum of its source rows, rounded to 0.01, blank if none has a value.

    Why: the reported FR 2052a amount is derived from the source rows (Appendix I
    aggregation, p. 80; Decision D-120). A field none of the rows fills is blank
    by formula, not zero (Felix, 2026-12-14; D-123). Returns None without source rows.
    Example: sources 10.004 and 5.003 give 15.01.
    """
    key = f"src:{column}"
    if key not in ctx.ranges:
        return None
    col, rid = ctx.ranges[key], ctx.ranges["src_rid"]
    return f'=IF(NOT({applies(ctx, f"$A{r}", column)}),"",IF(COUNTIFS({rid},$B{r},{col},">-9.9E+307")=0,"",ROUND(SUMIFS({col},{rid},$B{r}),2)))'


def record_field_formula(ctx: Ctx, f: str, r: int, first_row_cell: str) -> str | None:
    """The FR2052a formula of a descriptive field: the value on the record's first source row, blank if that is blank (D-122, D-123).

    Why: every row of a record carries the same fields (that is how Appendix I
    aggregation groups them), and Source_Rows column "Same fields as its
    record" proves it row by row. ``first_row_cell`` holds the position of the
    record's first source row (a MATCH on the record id).
    """
    col = field_source_col(ctx, f)
    if col is None:
        return None
    v = f"INDEX({col},{first_row_cell})"
    if f in ("table", "product"):
        return f'=IF({v}="","",{v})'
    return f'=IF(NOT({applies(ctx, f"$A{r}", f)}),"",IF({v}="","",{v}))'


def sheet_source_rows(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write the Source_Rows tab: front-office data of every row behind a record, the FR 2052a fields derived by formula, and the amounts.

    Why: amount and classification lineage below the record (Decisions D-116,
    D-122, D-127). Every column is a formula: front-office columns are pulled
    from the Positions tab by line id, customer and collateral details from the
    masters, and the FR 2052a fields are mapped on Source_Mappings. Each
    formula returns "" itself when the row's table lacks the field (D-126).
    Column B (the record the row aggregates into) is the engine's result.
    """
    fo = ctx.fo.rows
    ws = ctx.wb.create_sheet(SOURCES)
    w = Writer(ws)
    w.title(f"Source_Rows - the {len(fo):,} front-office rows behind the FR 2052a records of {ctx.inp.as_of} (synthetic positions)",
            "All formulas. Green = pulled from the Positions tab by line id (ids, codes, dates, facts, amounts). Black = values looked up "
            "on Customer_Master and Collateral_Master, FR 2052a fields mapped on Source_Mappings, "
            "maturity buckets from the dates (days after the as-of date, Appendix IV-a). Amounts in native-currency millions, unrounded.",
            "Column A links to the record on FR2052a; each record = the sum of its rows, rounded to 0.01. 'Same fields as its record' proves every row "
            "of a record maps to the same FR 2052a fields. The rebuilt snapshot's hash equals the manifest's (Decision D-116).")
    hr = 5
    hdr = ["#", "Record id (aggregation)", "Line id (Positions)", "Positions row (MATCH)"] + [h for _, _, h, _ in ctx.src_layout]
    w.header(hr, 1, hdr)
    r0 = hr + 1
    rec_cols = {t: set(schema.table_columns(t)) for t in vocab.tables()}
    tab_of = dict(zip(ctx.inp.sources["record_id"], ctx.inp.sources["table"]))
    keyrng = f"FR2052a!${ctx.refs['rec_col:_fields_key']}$6:${ctx.refs['rec_col:_fields_key']}${ctx.refs['rec_r1']}"
    for i, d in enumerate(fo.to_dict("records")):
        r = r0 + i
        w.put(r, 1, i + 1, "label", F_INT)
        _link(ws, r, 1, d["record_id"], rows)
        w.put(r, 2, d["record_id"], "engine")
        w.put(r, 3, d["line_id"], "label")
        w.put(r, 4, f"=MATCH($C{r},{ctx.ranges[POSN + ':line_id']},0)", "formula", F_INT)
        cols = rec_cols[tab_of[d["record_id"]]] | {"table"}
        for kind, k, _, letter in ctx.src_layout:
            c = column_index_from_string(letter)
            if kind in ("fo", "amount"):
                # Pulled from the Positions tab by the row's position there (column D), blank stays blank (D-127).
                v = f"INDEX({ctx.ranges[POSN + ':' + k]},$D{r})"
                fmt = F_DATE if k.endswith("_date") else (F_USD if kind == "amount" else None)
                w.put(r, c, f'=IF({v}="","",{v})', "link", fmt)
            elif kind == "lookup":
                _, _, sheet, col, idk = next(x for x in _LOOKUPS if x[0] == k)
                w.put(r, c, _master_value(ctx, sheet, col, f"${ctx.refs['srcc_col:' + idk]}{r}"), "formula", F_DATE if k.endswith("_date") else None)
            elif kind == "derived":
                # One formula for the whole column (D-126): it returns "" itself when the row's table lacks the field.
                f = _derived_formula(ctx, k, r)
                if k != "table":
                    f = f'=IF(NOT({applies(ctx, "$" + ctx.refs["srcf_col:table"] + str(r), k)}),"",{f[1:]})'
                w.put(r, c, f, "formula")
            elif k == "fields_key":
                w.put(r, c, "=" + _joined([f"${ctx.refs[('srcf_col:' if f in _DERIVED else 'srcc_col:') + f]}{r}" for f in sc.DERIVED_ORDER]), "formula")
            elif k == "key_ok":
                kc = ctx.refs["srck_col:fields_key"]
                w.put(r, c, f'=IF(${kc}{r}=INDEX({keyrng},MATCH($B{r},{ctx.ranges["rec_id"]},0)),"PASS","FAIL")', "check")
    r1 = r0 + max(len(fo), 1) - 1
    last = ctx.src_layout[-1][3]
    pass_fail(ws, f"{ctx.refs['srck_col:key_ok']}{r0}:{ctx.refs['srck_col:key_ok']}{r1}")
    ws.auto_filter.ref = f"A{hr}:{last}{r1}"
    w.widths([7, 14, 12, 9] + [14] * len(ctx.src_layout))
    ws.freeze_panes = f"D{r0}"
    print_setup(ws)
    protect(ws)
    ctx.rec("Traceability", "Source rows whose mapped FR 2052a fields equal their record's (D-122)", "FR 2052a App. I p. 80; D-122",
            f'COUNTIF({ctx.ranges["srck:key_ok"]},"PASS")', len(fo), "count")


# ============================================================================ Record_Checks
def _excel_text(v: object) -> str:
    """How Excel shows a value when it is joined with "&": blank as "", whole numbers without ".0" (so 1.0 is "1")."""
    if hasattr(v, "item") and not isinstance(v, str):
        v = v.item()  # a numpy number (from pandas) as a plain Python number
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    return str(v)


def stored_fields_key(rec: pd.Series, table: str) -> str:
    """The stored record's FR 2052a fields joined with "|" in Source_Rows order; fields the table lacks are "" (Decision D-122)."""
    cols = set(schema.table_columns(table)) | {"table"}
    return "|".join(_excel_text(rec.get(f)) if f in cols else "" for f in sc.DERIVED_ORDER)


def _lk(ctx: Ctx, key: str, r: int) -> str:
    """Excel text that looks up this record's product on Appendix_Lists and returns one requirement column."""
    return f"INDEX({ctx.ranges[key]},MATCH($C{r},{ctx.ranges['ap_pid']},0))"


def _check_formulas(ctx: Ctx, table: str, r: int) -> dict[str, str]:
    """The Appendix check formulas of one record row: the same formula for every record in a column (Decision D-126).

    Why: each formula repeats one step of the engine's validation (schema.validate
    steps 2 and 5 to 10) so the two can be reconciled (Decision D-117). A
    formula shows "n/a" itself when the record's table has no such field, using
    the fields-by-table list on Source_Mappings, so no cell holds a typed "n/a".
    ``table`` is kept for the caller's interface; the formulas do not depend on it.
    Example: an O.D record has no Sub-product field, so its column E shows "n/a".
    """
    def fld(c: str) -> str:
        """Reference to this record's value of field ``c`` on the FR2052a tab ("" if the tab has no such column)."""
        letter = ctx.refs.get(f"rec_col:{c}")
        return f"FR2052a!${letter}{r}" if letter else '""'

    R = ctx.ranges
    has = lambda c: applies(ctx, f"$A{r}", c)  # noqa: E731 - Reading tip: lambda is a one-line function
    gate = f'$D{r}<>"OK","n/a"'
    out = {"product": f'=IF(COUNTIFS({R["ap_tab"]},$A{r},{R["ap_pid"]},$C{r})>0,"OK","FAIL")'}
    # Step 1 (II-a): sub-product required, allowed for the product, or absent.
    sp = fld("sub_product")
    out["sub_product"] = (f'=IF(NOT({has("sub_product")}),"n/a",IF({gate},IF({_lk(ctx, "ap_spreq", r)}="Y",IF({sp}="","FAIL",'
                          f'IF(COUNTIFS({R["sp_pid"]},$C{r},{R["sp_val"]},{sp})>0,"OK","FAIL")),IF({sp}="","OK","FAIL"))))')
    s2 = fld("sub_product2")
    out["sub_product2"] = (f'=IF(NOT({has("sub_product2")}),"n/a",IF({gate},IF({_lk(ctx, "ap_sp2req", r)}="Y",IF({s2}="","FAIL",'
                           f'IF(COUNTIFS({R["sp2_pid"]},$C{r},{R["sp2_val"]},{s2})>0,"OK","FAIL")),IF({s2}="","OK","FAIL"))))')
    # Step 2 (II-b): counterparty required, a valid value, in the product's group; VRDN only for O.O.5.
    cp = fld("counterparty")
    out["counterparty"] = (f'=IF(NOT({has("counterparty")}),"n/a",IF({gate},IF(AND({_lk(ctx, "ap_cpreq", r)}="Y",{cp}=""),"FAIL",IF({cp}="","OK",'
                           f'IF(COUNTIF({R["cpv"]},{cp})=0,"FAIL",IF(AND({_lk(ctx, "ap_cplist", r)}="Y",COUNTIFS({R["cp_pid"]},$C{r},{R["cp_val"]},{cp})=0),"FAIL",'
                           f'IF(AND({cp}="Municipalities for VRDN Structures",$C{r}<>"O.O.5"),"FAIL","OK")))))))')
    # Step 3 (II-c and III): collateral class required / not applicable / dependent, and a valid asset category.
    # The Dependent test uses Collateral Value only in tables that have that field.
    cc, cv = fld("collateral_class"), fld("collateral_value")
    st = _lk(ctx, "ap_cc", r)
    dep = f'IF(NOT({has("collateral_value")}),"OK",IF(AND({st}="Dependent",{cc}<>"",{cv}=""),"FAIL",IF(AND({st}="Dependent",{cc}="",{cv}<>""),"FAIL","OK")))'
    out["collateral_class"] = (f'=IF(NOT({has("collateral_class")}),"n/a",IF({cc}<>"",IF(COUNTIF({R["ac_code"]},{cc})=0,"FAIL",'
                               f'IF({gate},IF({st}="Not Applicable","FAIL",{dep}))),IF({gate},IF({st}="Required","FAIL",{dep}))))')
    # Step 4 (II-d): forward start excluded, required, complete; bucket valid and not Perpetual.
    # S.FX has its own forward start fields (one amount per currency leg).
    fa, fb = fld("forward_start_amount"), fld("forward_start_bucket")
    a1, a2 = fld("forward_start_amount_currency1"), fld("forward_start_amount_currency2")
    fs = _lk(ctx, "ap_fs", r)
    normal = (f'IF(({fa}="")<>({fb}=""),"FAIL",IF({fb}="Perpetual","FAIL",IF(AND({fb}<>"",COUNTIF({R["mb_val"]},{fb})=0),"FAIL",'
              f'IF({gate},IF(AND({fs}="N",OR({fa}<>"",{fb}<>"")),"FAIL",IF(AND({fs}="Required",OR({fa}="",{fb}="")),"FAIL","OK"))))))')
    fx = f'IF({fb}="","OK",IF(AND({a1}="",{a2}=""),"FAIL",IF(COUNTIF({R["mb_val"]},{fb})=0,"FAIL","OK")))'
    out["forward_start"] = (f'=IF($A{r}="S.FX",{fx},IF(NOT(AND({has("forward_start_amount")},{has("forward_start_bucket")})),"n/a",{normal}))')
    # Step 5 (IV-a and IV-b): bucket is an Appendix IV-a value and allowed by the firm's tailoring.
    mb = fld("maturity_bucket")
    out["maturity_bucket"] = (f'=IF(NOT({has("maturity_bucket")}),"n/a",IF({mb}="","OK",IF(COUNTIF({R["mb_val"]},{mb})=0,"FAIL",IF($D{r}<>"OK","OK",'
                              f'IF(AND({_lk(ctx, "ap_mb", r)}="LIST",COUNTIFS({R["mbl_pid"]},$C{r},{R["mbl_val"]},{mb})=0),"FAIL","OK")))))')
    return out


#: Record_Checks columns D to J: (check name, header, appendix cite for the Reconciliation tab).
CHECK_COLS = [
    ("product", "Product in table (App. I / II)", "FR 2052a App. I p. 80; II"),
    ("sub_product", "Sub-product (II-a)", "FR 2052a App. II-a p. 86"),
    ("sub_product2", "Sub-Product 2 (II-a)", "FR 2052a App. II-a p. 86"),
    ("counterparty", "Counterparty (II-b)", "FR 2052a App. II-b p. 88"),
    ("collateral_class", "Collateral class (II-c, III)", "FR 2052a App. II-c p. 91; III p. 98"),
    ("forward_start", "Forward start (II-d)", "FR 2052a App. II-d p. 95"),
    ("maturity_bucket", "Maturity bucket (IV-a, IV-b)", "FR 2052a App. IV-a p. 101; IV-b p. 102"),
]


def sheet_record_checks(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write the Record_Checks tab: one row per FR 2052a record with its Appendix checks and its source tie-out.

    Why: every data element must be traceable (Decisions D-116 to D-118). Rows
    are in the same order as the FR2052a tab, so row n here is row n there.
    Columns: A to C the record (links); D to J the Appendix checks (OK / FAIL /
    n/a); K the Appendix result; L the number of source rows; M the largest gap
    between a reported amount and the sum of its source rows; N the tie-out;
    O the overall result; P to R the record's amount total in the stored FR
    2052a file against the source-built amounts on the FR2052a tab (D-120).
    Example: a record of 15.01 built from 10.004 + 5.003 = 15.007 has a gap of
    0.003, within the 0.005 tolerance, so N shows PASS.
    """
    inp = ctx.inp
    has_src = inp.sources is not None
    ws = ctx.wb.create_sheet(CHECKS)
    w = Writer(ws)
    w.title(f"Record_Checks - traceability of every FR 2052a record of {inp.as_of}: Appendix I to IV checks and tie-out to source rows",
            "D to J test the record's fields against the lists on Appendix_Lists (live formulas; n/a = the table has no such field). "
            "M = largest |sum of source rows - reported amount| over the record's amount fields (Source_Rows).",
            "Row n here is row n on FR2052a. Both checks are reconciled with the Python engine on the Reconciliation tab. "
            "Tolerance (D-118): amounts are reported to 0.01, so a rounded record may differ from its unrounded sources by up to 0.005.")
    w.put(4, 1, "Source tie-out tolerance (native mn)", "label_b")
    w.put(4, 5, TOL_SOURCE, "input", F_SCI)
    ctx.names["TOL_SOURCE"] = A(CHECKS, "E", 4)
    hr = 5
    hdr = ["Table", "Record id", "Product"] + [h for _, h, _ in CHECK_COLS] + ["Appendix result", "# source rows", "Largest source gap",
                                                                           "Source tie-out", "Overall", "Stored file: sum of amount fields (engine)",
                                                                           "FR2052a tab: sum of amount fields (from sources)", "Matches stored file",
                                                                           "Stored file: FR 2052a fields (engine, joined)", "Fields from sources = stored file"]
    w.header(hr, 1, hdr)
    recs = inp.records.sort_values(["table", "record_id"]).reset_index(drop=True)
    r0 = hr + 1
    amt_of = {t: [c for c in schema.numeric_columns(t) if c != "risk_weight"] for t in vocab.tables()}
    all_amt = sorted(set().union(*amt_of.values()))
    stored = inp.records.set_index("record_id")
    for i, (t, rid) in enumerate(zip(recs["table"], recs["record_id"])):
        r = r0 + i
        w.put(r, 1, f"=FR2052a!A{r}", "link")
        w.put(r, 2, f"=FR2052a!B{r}", "link")
        _link(ws, r, 2, rid, rows)
        w.put(r, 3, f"=FR2052a!C{r}", "link")
        forms = _check_formulas(ctx, t, r)
        for j, (k, _, _) in enumerate(CHECK_COLS):
            w.put(r, 4 + j, forms[k], "formula")
        w.put(r, 11, f'=IF(COUNTIF(D{r}:J{r},"FAIL")=0,"PASS","FAIL")', "check")
        if has_src:
            w.put(r, 12, f"=COUNTIF({ctx.ranges['src_rid']},$B{r})", "formula", F_INT)
            # Step 6: rebuild each amount field from the source rows (SUMIFS) and take the largest gap; every
            # amount field is in the formula so the column has one formula (D-126).
            # N() turns a blank reported field into 0, the same as SUMIFS over blank source cells.
            gaps = [f"ABS(SUMIFS({ctx.ranges['src:' + c]},{ctx.ranges['src_rid']},$B{r})-N(FR2052a!${ctx.refs['rec_col:' + c]}{r}))"
                    for c in all_amt if f"src:{c}" in ctx.ranges and f"rec_col:{c}" in ctx.refs]
            w.put(r, 13, f"=MAX({','.join(gaps)})" if gaps else 0, "formula", F_SCI)
            w.put(r, 14, f'=IF(AND(L{r}>0,M{r}<=TOL_SOURCE),"PASS","FAIL")', "check")
            w.put(r, 15, f'=IF(AND(K{r}="PASS",N{r}="PASS",R{r}="PASS",T{r}="PASS"),"PASS","FAIL")', "check")
            # Step 7: the FR2052a amounts are built from the sources (D-120); compare their total with the
            # stored FR 2052a file, so a changed source row shows here even though it ties out to itself.
            cols = [c for c in amt_of[t] if f"rec_col:{c}" in ctx.refs]
            tot = float(pd.to_numeric(stored.loc[rid, cols], errors="coerce").fillna(0.0).sum()) if cols else 0.0
            w.put(r, 16, tot, "engine", F_USD)
            # One formula for the column (D-126): all amount fields; those the table lacks are blank, so N() gives 0.
            w.put(r, 17, "=" + "+".join(f"N(FR2052a!${ctx.refs['rec_col:' + c]}{r})" for c in all_amt if f"rec_col:{c}" in ctx.refs), "formula", F_USD)
            w.put(r, 18, f'=IF(ABS(Q{r}-P{r})<=1E-8,"PASS","FAIL")', "check")
            # Step 8: the FR 2052a fields mapped from the front-office rows (D-122) against the stored file, joined.
            w.put(r, 19, stored_fields_key(stored.loc[rid], t), "engine")
            w.put(r, 20, f'=IF(FR2052a!${ctx.refs["rec_col:_fields_key"]}{r}=S{r},"PASS","FAIL")', "check")
        else:
            w.put(r, 12, "n/a")
            w.put(r, 13, "n/a")
            w.put(r, 14, "n/a")
            w.put(r, 15, f'=K{r}', "check")
    r1 = r0 + max(len(recs), 1) - 1
    pass_fail(ws, f"D{r0}:T{r1}")
    ws.auto_filter.ref = f"A{hr}:T{r1}"
    w.widths([7, 14, 9, 11, 11, 11, 11, 11, 11, 11, 10, 9, 11, 10, 9, 14, 14, 10, 40, 10])
    ws.freeze_panes = f"D{r0}"
    print_setup(ws)
    protect(ws)
    _register(ctx, r0, r1)


def _register(ctx: Ctx, r0: int, r1: int) -> None:
    """Register the Record_Checks totals against the Python values for the Reconciliation tab (Decisions D-116, D-117)."""
    inp = ctx.inp
    fails = inp.appendix_fails
    for j, (k, h, cite) in enumerate(CHECK_COLS):
        col = get_column_letter(4 + j)
        ctx.rec("Traceability", f"Records failing the Appendix check: {h} (Excel vs engine validation)", cite,
                f'COUNTIF({rng(CHECKS, col, r0, r1)},"FAIL")', len(fails.get(k, set())), "count")
    union = set().union(*fails.values()) if fails else set()
    ctx.rec("Traceability", "Records failing any Appendix I to IV check", "FR 2052a App. I to IV", f'COUNTIF({rng(CHECKS, "K", r0, r1)},"FAIL")', len(union), "count")
    if inp.sources is not None:
        tie = inp.source_tie
        ctx.rec("Traceability", "Source rows on Source_Rows vs the rebuilt generator run", "D-116", f"COUNTA({ctx.ranges['src_rid']})", len(inp.sources), "count")
        ctx.rec("Traceability", "Records with no source row", "D-116", f'COUNTIF({rng(CHECKS, "L", r0, r1)},0)', int((tie["n_sources"] == 0).sum()), "count")
        ctx.rec("Traceability", "Records whose amounts tie out to their source rows", "FR 2052a App. I p. 80; D-118",
                f'COUNTIF({rng(CHECKS, "N", r0, r1)},"PASS")', int(tie["ties"].sum()), "count")
        ctx.rec("Traceability", "Records whose source-built amounts match the stored FR 2052a file", "D-120",
                f'COUNTIF({rng(CHECKS, "R", r0, r1)},"PASS")', int(len(inp.records)), "count")
        ctx.rec("Traceability", "Records whose FR 2052a fields, mapped from front-office rows, match the stored file", "D-122",
                f'COUNTIF({rng(CHECKS, "T", r0, r1)},"PASS")', int(len(inp.records)), "count")
        # The FR2052a amounts are now formulas over Source_Rows (D-120); prove they rebuild the stored
        # FR 2052a file exactly, table by table and field by field.
        f0, f1 = int(ctx.refs["rec_r0"]), int(ctx.refs["rec_r1"])
        tab = rng("FR2052a", "A", f0, f1)
        recs = inp.records
        for t in vocab.tables():
            sub = recs[recs["table"] == t]
            for c in schema.numeric_columns(t):
                if c == "risk_weight" or f"rec_col:{c}" not in ctx.refs or sub.empty:
                    continue
                total = float(pd.to_numeric(sub[c], errors="coerce").sum())
                ctx.rec("Traceability", f"FR2052a {t} {c}: sum of the source-built amounts vs the stored FR 2052a file", "FR 2052a App. I p. 80; D-120",
                        f'SUMIFS({rng("FR2052a", ctx.refs["rec_col:" + c], f0, f1)},{tab},"{t}")', total, "usd")


# ============================================================================ Product_Map
#: Mapping files and how they are labeled: (file, framework column or fixed framework, source label).
MAP_FILES = [
    ("lcr_mapping.csv", "LCR", "FR 2052a App. VI (LCR mapping)"),
    ("stwf_mapping.csv", "STWF", "FR 2052a App. VII (wSTWF mapping)"),
    ("nsfr_mapping.csv", "NSFR", "FR 2052a App. VIII (NSFR mapping)"),
    ("supplementary_rules.csv", None, "Supplementary rule (engine, D-50)"),
]
FILTER_COLS = ["pid_filter", "sub_product_filter", "counterparty_filter", "collateral_class_filter", "maturity_bucket_filter", "other_field_filters"]


def _map_rows() -> pd.DataFrame:
    """Every mapping rule of the three Fed mapping files and the supplementary file, in one table with a framework and source column."""
    frames = []
    for name, fw, label in MAP_FILES:
        df = _ref_csv(name)
        df = df.assign(framework=df["framework"] if fw is None else fw, source=f"{label}; file reference/{name}")
        # The LCR file names the component lcr_component, the others nsfr_component or component.
        comp = next(c for c in ("lcr_component", "nsfr_component", "component") if c in df.columns)
        rate = next(c for c in ("rate_or_haircut", "factor") if c in df.columns)
        df = df.rename(columns={comp: "component_", rate: "rate_"})
        frames.append(df[["framework", "source", "rule_id", "appendix_table_no_or_title", "component_", "cfr_cite", "description", "rate_",
                          "fr2052a_table", *FILTER_COLS, "amount_field"]])
    return pd.concat(frames, ignore_index=True)


def _data_rng(ctx: Ctx, sheet: str, key: str, col: str) -> str:
    """Range of one column of a data tab (rows 6 to the tab's last row)."""
    return rng(sheet, col, 6, int(ctx.refs[f"{key}_r1"]))


def sheet_product_map(ctx: Ctx) -> None:
    """Write the Product_Map tab: how each FR 2052a product maps to the LCR, NSFR and wSTWF, rule by rule and product by product.

    Why: a reviewer must see the mapping itself (which product, counterparty,
    collateral and maturity combinations fall under which rule and cite), not
    only the engine's result per record (Decision D-119).
    Section A: one row per FR 2052a product with the number of records on the
    FR2052a tab and of rows on each data tab (COUNTIF formulas), and the rules
    that can apply to it. Section B: one row per mapping rule with its filters
    as written in the mapping file, the rate looked up on Rules, the records the
    engine matched (engine output) and the rows it produced on the data tabs
    (COUNTIF formulas).
    Example: product O.D.1 lists LCR rules LCR053 (stable retail deposits,
    §249.32(a)(1)) and LCR054 (other retail deposits, §249.32(a)(2)); the LCR
    rows column counts its rows on LCR_Data.
    """
    inp = ctx.inp
    ws = ctx.wb.create_sheet("Product_Map")
    w = Writer(ws)
    w.title(f"Product_Map - how each FR 2052a product maps to the LCR, NSFR and wSTWF, as of {inp.as_of}",
            "Rules: FR 2052a Appendix VI (LCR), VII (wSTWF) and VIII (NSFR) mapping documents (instructions p. 106; Fed staff aids, "
            "not part of the rule), plus the engine's supplementary rules for records no Fed row covers (Decision D-50).",
            "Filters are shown as written in the mapping files ({L1} etc. are collateral groups, LE_30D = maturity within 30 days, "
            "NOT_IN / IN = excluded / allowed values). Counts on the data tabs are live COUNTIF formulas; 'records matched' is the engine's result. "
            "Single source of truth: the rules are copied straight from src/liquidity_ews/reference/lcr_mapping.csv, stwf_mapping.csv, nsfr_mapping.csv "
            "and supplementary_rules.csv, the same files the engine reads; the Source column names each row's file.")
    maps = _map_rows()
    m = inp.evaluation.matches
    act = m[m["active"]]
    matched = act.groupby(["framework", "rule_id"])["record_id"].nunique().to_dict()
    # Rules per product, by framework (a rule lists its products in pid_filter, separated by |).
    per_pid: dict[tuple[str, str], list[str]] = {}
    for fw, rid, pf in zip(maps["framework"], maps["rule_id"], maps["pid_filter"]):
        for pid in (x.strip() for x in str(pf).split("|") if x.strip()):
            per_pid.setdefault((pid, fw), []).append(rid)
    rec_prod = rng("FR2052a", "C", int(ctx.refs["rec_r0"]), int(ctx.refs["rec_r1"]))
    prod_rng = {"LCR": _data_rng(ctx, "LCR_Data", "lcr", "D"), "NSFR": _data_rng(ctx, "NSFR_Data", "nsfr", "D"),
                "DERIV": _data_rng(ctx, "Deriv_Data", "deriv", "D"), "STWF": _data_rng(ctx, "STWF_Data", "stwf", "D")}
    rule_rng = {"LCR": [_data_rng(ctx, "LCR_Data", "lcr", "L")], "NSFR": [_data_rng(ctx, "NSFR_Data", "nsfr", "K"), _data_rng(ctx, "Deriv_Data", "deriv", "G")],
                "STWF": [_data_rng(ctx, "STWF_Data", "stwf", "I")]}

    # Section A: products.
    r = 5
    w.section(r, "A. Products: records and data-tab rows per FR 2052a product, and the mapping rules that can apply", 10)
    r += 1
    w.header(r, 1, ["Table", "PID", "Product", "# records (FR2052a)", "# LCR rows", "# NSFR rows (incl. derivatives)", "# wSTWF rows",
                    "LCR rules (App. VI / supplementary)", "NSFR rules (App. VIII / supplementary)", "wSTWF rules (App. VII / supplementary)"])
    tab_of = vocab.table_of_pid()
    pinfo = vocab.products_by_pid()
    a0 = r + 1
    for pid, info in pinfo.items():
        r += 1
        w.put(r, 1, tab_of[pid])
        w.put(r, 2, pid)
        w.put(r, 3, info.get("product_name", ""))
        w.put(r, 4, f"=COUNTIF({rec_prod},$B{r})", "formula", F_INT)
        w.put(r, 5, f"=COUNTIF({prod_rng['LCR']},$B{r})", "formula", F_INT)
        w.put(r, 6, f"=COUNTIF({prod_rng['NSFR']},$B{r})+COUNTIF({prod_rng['DERIV']},$B{r})", "formula", F_INT)
        w.put(r, 7, f"=COUNTIF({prod_rng['STWF']},$B{r})", "formula", F_INT)
        for j, fw in enumerate(("LCR", "NSFR", "STWF")):
            w.put(r, 8 + j, ", ".join(per_pid.get((pid, fw), [])) or "(none)", wrap=False)
    a1 = r
    ctx.rec("Mapping", "FR 2052a records counted by product on Product_Map", "FR 2052a App. I", f"SUM({rng('Product_Map', 'D', a0, a1)})",
            int(len(inp.records)), "count")

    # Section B: rules.
    r += 2
    w.section(r, "B. Mapping rules: filters as written in the mapping files, rate from Rules, records matched and data-tab rows", 18)
    r += 1
    w.header(r, 1, ["Framework", "Source", "Rule id", "Appendix table", "Component", "CFR / Y-15 cite", "Description", "2052a table", "PIDs",
                    "Sub-product filter", "Counterparty filter", "Collateral class filter", "Maturity filter", "Other field filters", "Amount field",
                    "Rate / factor (Rules)", "Records matched (engine)", "Rows on data tabs"])
    b0 = r + 1
    for d in maps.to_dict("records"):
        r += 1
        fw = d["framework"]
        vals = [fw, d["source"], d["rule_id"], d["appendix_table_no_or_title"], d["component_"], d["cfr_cite"], d["description"], d["fr2052a_table"],
                *[d[c] for c in FILTER_COLS], d["amount_field"]]
        for j, v in enumerate(vals):
            w.put(r, 1 + j, v or None)
        # Rate: looked up on Rules by rule id where the rule has its own rate key; wSTWF weights sit in the Y-15 grid
        # on Rules, so the mapping file's weight is shown as text instead.
        if fw == "STWF":
            w.put(r, 16, f"{d['rate_']} (Y-15 grid on Rules)" if d["rate_"] else None)
        else:
            w.put(r, 16, f'=IFERROR({_rate_lookup(ctx, r)},"-")', "formula", "0.00%")
        w.put(r, 17, int(matched.get((fw, d["rule_id"]), 0)), "engine", F_INT)
        # Rows on data tabs: NSFR lines may carry a suffix (rule*RT for the interest rule text, rule+S.B.6 for a routed
        # adjustment), so those are counted too. Reading tip: in COUNTIF, ~* means a literal asterisk and * any text.
        parts = []
        for rr in rule_rng.get(fw, []):
            parts.append(f"COUNTIF({rr},$C{r})")
            if fw == "NSFR":
                parts += [f'COUNTIF({rr},$C{r}&"~**")', f'COUNTIF({rr},$C{r}&"+*")']
        w.put(r, 18, f"={'+'.join(parts)}" if parts else 0, "formula", F_INT)
    b1 = r
    for fw, n in (("LCR", len(inp.lcr_rows)), ("NSFR", len(inp.nsfr_rows) + len(inp.deriv_rows)), ("STWF", len(inp.stwf_rows))):
        ctx.rec("Mapping", f"{fw} data-tab rows attributed to a mapping rule on Product_Map", "FR 2052a App. VI to VIII; D-119",
                f'SUMIFS({rng("Product_Map", "R", b0, b1)},{rng("Product_Map", "A", b0, b1)},"{fw}")', int(n), "count")
    ws.auto_filter.ref = f"A{b0 - 1}:R{b1}"
    w.widths([9, 24, 14, 30, 13, 22, 40, 10, 22, 22, 26, 22, 12, 30, 14, 12, 10, 10])
    ws.freeze_panes = f"D{a0}"
    print_setup(ws)
    protect(ws)


def _rate_lookup(ctx: Ctx, r: int) -> str:
    """Excel text that looks up the rule's rate or factor on the Rules tab by its rule id (column C of this row)."""
    return f"INDEX({ctx.ranges['rule_rate']},MATCH($C{r},{ctx.ranges['rule_key']},0))"


__all__ = ["sheet_appendix_lists", "sheet_source_rows", "sheet_record_checks", "sheet_product_map", "CHECK_COLS", "TOL_SOURCE"]
