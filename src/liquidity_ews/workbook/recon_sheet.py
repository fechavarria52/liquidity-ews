"""Reconciliation tab: every Excel calculation line against the Python engine value.

Plain-English summary:
    Lists every Excel result registered by the calculation tabs beside the Python
    engine's value, with the difference and a PASS / FAIL formula, plus record
    count checks. This is the proof that the independent spreadsheet and the
    system of record agree.

Regulatory basis:
    Tolerances: Decision D-111 ($0.01 = 1E-08 in USD-million sheet units; ratios
    and rates 1E-10; counts exact). These are control tolerances set in code, not
    supervisory parameters.
"""

from __future__ import annotations

import math

from .calc_sheets import A, Ctx, rng
from .styles import F_INT, F_PCT, F_SCI, F_USD, Writer, pass_fail, print_setup, protect, status_colours

#: Tolerances in sheet units. Amounts are USD millions, so one cent = 0.01 / 1e6 = 1e-8.
TOL_USD = 1e-8
TOL_RATIO = 1e-10
TOL_COUNT = 0

KIND_TOL = {"usd": "TOL_USD", "ratio": "TOL_RATIO", "rate": "TOL_RATIO", "count": "TOL_COUNT"}
KIND_FMT = {"usd": F_USD, "ratio": F_PCT, "rate": F_PCT, "count": F_INT, "text": "@"}


def sheet_reconciliation(ctx: Ctx) -> None:
    """Write the Reconciliation tab: each registered Excel result beside the engine value, the difference and PASS / FAIL against the tolerance.

    Tolerances (Decision D-111): $0.01 = 1E-08 in USD-million sheet units, 1E-10 for ratios and rates, counts exact.
    """
    inp = ctx.inp
    ws = ctx.wb.create_sheet("Reconciliation")
    w = Writer(ws)
    w.title(f"Reconciliation - Excel formulas vs the Python engine, as of {inp.as_of}",
            "Column E is the live Excel result (green link to the calculation tab); column F is the engine value (purple, pasted). PASS if |E - F| <= tolerance.",
            "Amounts are USD millions: one cent = 0.01 / 1,000,000 = 1E-08 in sheet units. Both sides use IEEE double precision; differences come only from summation order "
            "(typically below 1E-10 on totals of ~200,000). Ratios and percentages use 1E-10; counts must be equal; text must match exactly. Nothing is rounded before comparison.")
    w.put(5, 2, "Overall reconciliation status", "label_b")
    w.put(6, 2, "Checks / failed", "label")
    w.put(7, 2, "Largest absolute difference, USD rows (USD mn)", "label")
    w.put(8, 2, "Largest absolute difference, ratio / rate rows", "label")
    w.put(10, 2, "Tolerance: USD amounts (USD mn; = $0.01)", "label")
    w.put(10, 4, TOL_USD, "input", F_SCI)
    w.put(11, 2, "Tolerance: ratios and percentages", "label")
    w.put(11, 4, TOL_RATIO, "input", F_SCI)
    w.put(12, 2, "Tolerance: counts", "label")
    w.put(12, 4, TOL_COUNT, "input", F_INT)
    ctx.names.update({"TOL_USD": A("Reconciliation", "D", 10), "TOL_RATIO": A("Reconciliation", "D", 11), "TOL_COUNT": A("Reconciliation", "D", 12)})
    hr = 14
    w.header(hr, 1, ["#", "Area", "Item", "CFR cite", "Excel (formula)", "Engine (Python)", "Abs difference", "Tolerance", "Result", "Kind", "USD diff", "Ratio diff"])
    rows = list(ctx.recon)
    r0 = hr + 1
    for i, rr in enumerate(rows):
        r = r0 + i
        w.put(r, 1, i + 1, "label", F_INT)
        w.put(r, 2, rr.area)
        w.put(r, 3, rr.item)
        w.put(r, 4, rr.cite)
        fmt = KIND_FMT[rr.kind]
        w.put(r, 5, f"={rr.excel}", "link", fmt)
        eng = rr.engine
        if rr.kind == "ratio" and (eng is None or (isinstance(eng, float) and math.isnan(eng))):
            eng = "n/a"
        w.put(r, 6, eng, "engine", fmt)
        if rr.kind == "text" or isinstance(eng, str):
            w.put(r, 7, None, "label")
            w.put(r, 8, "exact", "label")
            w.put(r, 9, f'=IF(E{r}&""=F{r}&"","PASS","FAIL")', "check")
        else:
            w.put(r, 7, f"=ABS(E{r}-F{r})", "formula", F_SCI)
            w.put(r, 8, f"={ctx.names[KIND_TOL[rr.kind]]}", "link", F_SCI if rr.kind != "count" else F_INT)
            w.put(r, 9, f'=IF(G{r}<=H{r},"PASS","FAIL")', "check")
        w.put(r, 10, rr.kind)
        w.put(r, 11, f'=IF(J{r}="usd",G{r},0)', "formula", F_SCI)
        w.put(r, 12, f'=IF(OR(J{r}="ratio",J{r}="rate"),G{r},0)', "formula", F_SCI)
    r1 = r0 + len(rows) - 1
    res = rng("Reconciliation", "I", r0, r1)
    w.put(5, 4, f'=IF(AND(COUNTIF({res},"FAIL")=0,COUNTIF({res},"PASS")={len(rows)}),"PASS","FAIL")', "check")
    w.put(6, 4, f'=COUNTA({res})&" / "&COUNTIF({res},"FAIL")', "formula")
    w.put(7, 4, f"=MAX({rng('Reconciliation', 'K', r0, r1)})", "formula", F_SCI)
    w.put(8, 4, f"=MAX({rng('Reconciliation', 'L', r0, r1)})", "formula", F_SCI)
    ctx.names["RECON_STATUS"] = A("Reconciliation", "D", 5)
    ctx.names["RECON_MAX_USD_DIFF"] = A("Reconciliation", "D", 7)
    ctx.refs["recon_rows"] = f"{r0}:{r1}"
    pass_fail(ws, f"D5 I{r0}:I{r1}")
    # Status words compared as text (the Indicators rows) get the status colours (D-132).
    status_colours(ws, f"E{r0}:F{r1}")
    ws.auto_filter.ref = f"A{hr}:L{r1}"
    w.widths([6, 14, 52, 24, 18, 18, 12, 10, 9, 7, 10, 10])
    ws.freeze_panes = f"A{hr + 1}"
    print_setup(ws, title_rows=f"{hr}:{hr}")
    protect(ws)


def add_count_checks(ctx: Ctx) -> None:
    """Record-count and completeness checks (FR2052a tab vs manifest; data tabs vs engine)."""
    inp = ctx.inp
    for t, n in inp.manifest_counts.items():
        ctx.rec("Completeness", f"FR 2052a records in table {t} (FR2052a tab vs manifest)", "manifest.json",
                f'COUNTIF({ctx.ranges["rec_table"]},"{t}")', n, "count")
    ctx.rec("Completeness", "FR 2052a records (all tables, excl. Comments)", "manifest.json", f'COUNTA({ctx.ranges["rec_id"]})', sum(inp.manifest_counts.values()), "count")
    ctx.rec("Completeness", "LCR match rows on LCR_Data vs engine", "", f'COUNTA({ctx.ranges["lcr_line"]})', len(inp.lcr.records), "count")
    ctx.rec("Completeness", "NSFR ASF/RSF match rows on NSFR_Data vs engine", "", f'COUNTA({ctx.ranges["nsfr_line"]})', len(inp.nsfr.records), "count")
    ctx.rec("Completeness", "Derivatives input rows on Deriv_Data vs engine", "§249.107", f'COUNTA({ctx.ranges["deriv_key"]})', len(inp.deriv_rows), "count")
    ctx.rec("Completeness", "wSTWF match rows on STWF_Data vs engine", "", f'COUNTA({ctx.ranges["stwf_item"]})', len(inp.stwf.records), "count")
    used = set(inp.lcr_rows["record_id"]) | set(inp.nsfr_rows["record_id"]) | set(inp.deriv_rows["record_id"]) | set(inp.stwf_rows["record_id"])
    unexpl = int(sum(1 for rid, o in zip(inp.records["record_id"], inp.records["other_treatment"]) if rid not in used and not o))
    ctx.rec("Completeness", "Records with no LCR / NSFR / wSTWF row and no other treatment (unexplained)", "spec 02 §15.16", ctx.refs["rec_unexplained"], unexpl, "count")
