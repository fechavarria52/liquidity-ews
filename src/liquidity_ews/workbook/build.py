"""Assemble the workbook: tab order, named ranges, metadata, cached values, verification.

Plain-English summary:
    Puts the workbook together: creates the tabs in a reviewer-friendly order,
    defines named ranges (names such as LCR or HQLA that point to a cell, so a
    formula can say ``=LCR`` instead of a cell address), saves the file, has
    LibreOffice recalculate it and checks that no formula returns an error and
    that every reconciliation line passes.

How it fits:
    Called by workbook/cli.py; uses inputs.py, calc_sheets.py, report_sheets.py,
    recon_sheet.py and recalc.py. Design: Decisions D-109 to D-115.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.properties import CalcProperties

from . import calc_sheets as cs
from .inputs import WorkbookInputs
from . import tab_names
from .recon_sheet import add_count_checks, sheet_reconciliation

#: Final tab order (Felix's reading order, D-128): reports first, then the
#: FR 2052a and ratio tabs, sources and masters, rules, config, governance and
#: control tabs. The numbered display names are applied to the finished file by
#: tab_names.rename_tabs.
SHEET_ORDER = list(tab_names.SHEET_ORDER)

# Named ranges defined on the key results, used by the Dashboard and the what-if proof.
KEY_NAMES = ("LCR", "NSFR", "HQLA", "TNCO", "ASF", "RSF", "OAP")


def build(inp: WorkbookInputs, with_reports: bool = True) -> tuple[Workbook, cs.Ctx]:
    """Create every tab in the agreed order, define the named ranges (LCR, NSFR, HQLA, ...) and add the reconciliation.

    Output: the openpyxl workbook object (openpyxl is the library that writes .xlsx files) and the build context.
    """
    wb = Workbook()
    wb.remove(wb.active)
    ctx = cs.Ctx(wb=wb, inp=inp)
    cs._plan_data_ranges(ctx)
    cs.sheet_config(ctx)
    cs.sheet_rules(ctx)
    rows = cs._record_rows(inp)
    # Traceability below the record (Decisions D-116 to D-120): appendix lists, source rows, per-record checks.
    from . import trace_sheets as ts

    ts.plan_source_ranges(ctx)
    cs.sheet_records(ctx)

    ts.sheet_appendix_lists(ctx)
    if inp.sources is not None:
        ts.sheet_source_rows(ctx, rows)
    ts.sheet_record_checks(ctx, rows)
    cs.sheet_lcr_data(ctx, rows)
    cs.sheet_nsfr_data(ctx, rows)
    cs.sheet_deriv_data(ctx, rows)
    cs.sheet_stwf_data(ctx, rows)
    ts.sheet_product_map(ctx)  # needs the data tabs' rule columns (Decision D-119)
    cs.sheet_lcr(ctx)
    cs.sheet_nsfr(ctx)
    cs.sheet_stwf(ctx)
    if with_reports:
        from . import report_sheets as rs

        rs.build_reports(ctx)
    add_count_checks(ctx)
    sheet_reconciliation(ctx)
    if with_reports:
        rs.finish(ctx)
    order = [n for n in SHEET_ORDER if n in wb.sheetnames] + [n for n in wb.sheetnames if n not in SHEET_ORDER]
    wb._sheets = [wb[n] for n in order]  # noqa: SLF001 - openpyxl has no public reorder
    for nm, ref in sorted(ctx.names.items()):
        wb.defined_names[nm] = DefinedName(nm, attr_text=ref)
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    wb.properties.title = f"Liquidity EWS workbook {inp.as_of} (synthetic)"
    wb.properties.creator = "liquidity_ews.workbook"
    wb.properties.subject = "SYNTHETIC DATA - illustrative, uncalibrated - not for regulatory reporting"
    wb.active = 0
    return wb, ctx


def write(inp: WorkbookInputs, out: str | Path, with_reports: bool = True) -> tuple[Path, cs.Ctx]:
    """Build the workbook and save it to ``out``; return the path and the build context."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb, ctx = build(inp, with_reports)
    wb.save(out)
    export_masters(ctx, out)
    return out, ctx


def export_masters(ctx: cs.Ctx, out: Path) -> list[Path]:
    """Save the front-office masters and the source rows as CSV files next to the workbook (Felix, 2026-12-15; Decision D-124).

    Why: in a bank these are separate files from separate systems; the copies
    let a reviewer open them outside the EUC. The workbook tabs hold the same
    data. Output: the list of files written, in a folder named after the
    workbook, for example ``2052a EUC 2026-12-10 masters/``.
    """
    fo = ctx.fo
    if fo is None:
        return []
    folder = out.parent / f"{out.stem} masters"
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for name, df in (("customer_master", fo.customers), ("securities_master", fo.securities), ("collateral_master", fo.collateral),
                     ("product_catalogue", fo.products), ("booking_desks", fo.desks), ("positions", fo.rows.drop(columns=["record_id"]))):
        path = folder / f"{name}.csv"
        df.to_csv(path, index=False)
        files.append(path)
    return files


# ----------------------------------------------------------------------------- generate + verify
def default_output(as_of: str, root: Path | None = None) -> Path:
    """Default output path: ``<repo>/data/workbook/2052a EUC <as_of>.xlsx``.

    Why: Felix named the workbook "2052a EUC" (EUC: end-user computing, a spreadsheet
    that business staff use beside the system of record). The as-of date stays in the
    name so a run for one date never overwrites the workbook for another date.
    Example: as_of "2026-12-10" gives ``data/workbook/2052a EUC 2026-12-10.xlsx``.
    """
    from ..report_tables import ROOT

    return (root or ROOT) / "data" / "workbook" / f"2052a EUC {as_of}.xlsx"


def verify_values(values: dict, ctx: cs.Ctx) -> dict:
    """Checks on a recalculated workbook: error cells, ratios vs engine, reconciliation status."""
    from . import recalc

    errs = recalc.scan_errors(values)
    lcr_x = recalc.value(values, ctx.names["LCR"])
    nsfr_x = recalc.value(values, ctx.names["NSFR"])
    r0, r1 = map(int, ctx.refs["recon_rows"].split(":"))
    R = values["Reconciliation"]
    fails = [(R.get(f"B{r}"), R.get(f"C{r}"), R.get(f"E{r}"), R.get(f"F{r}"), R.get(f"G{r}")) for r in range(r0, r1 + 1) if R.get(f"I{r}") != "PASS"]
    usd = [R.get(f"G{r}") for r in range(r0, r1 + 1) if R.get(f"J{r}") == "usd" and isinstance(R.get(f"G{r}"), (int, float))]
    eng_l, eng_n = ctx.inp.lcr.ratio, ctx.inp.nsfr.ratio
    return {
        "errors": errs, "n_errors": len(errs), "lcr_excel": lcr_x, "nsfr_excel": nsfr_x, "lcr_engine": eng_l, "nsfr_engine": eng_n,
        "lcr_diff": abs(lcr_x - eng_l) if isinstance(lcr_x, (int, float)) and eng_l is not None else None,
        "nsfr_diff": abs(nsfr_x - eng_n) if isinstance(nsfr_x, (int, float)) and eng_n is not None else None,
        "recon_status": recalc.value(values, ctx.names["RECON_STATUS"]), "recon_checks": r1 - r0 + 1, "recon_fails": fails,
        "max_usd_diff": max(usd) if usd else None,
    }


def generate(as_of: str, out: str | Path | None = None, recalculate: bool = True, inputs: WorkbookInputs | None = None) -> dict:
    """Build the workbook; when LibreOffice is available recalculate, verify and store cached values in the file."""
    from . import recalc
    from .inputs import collect

    inp = inputs or collect(as_of)
    out = Path(out) if out else default_output(as_of)
    path, ctx = write(inp, out)
    report: dict = {"path": str(path), "as_of": as_of, "recalculated": False, "sheets": list(ctx.wb.sheetnames), "notes": list(inp.notes)}
    if recalculate:
        try:
            import tempfile

            with tempfile.TemporaryDirectory(prefix="lews_wb_") as td:
                rc = recalc.recalculate(path, td)
                values = recalc.read_values(rc)
            report.update(verify_values(values, ctx))
            recalc.inject_cached_values(path, values)
            report["recalculated"] = True
        except recalc.RecalcUnavailable as exc:
            report["recalc_error"] = str(exc)
    report["size_bytes"] = path.stat().st_size
    report["ctx"] = ctx
    return report


def number_tabs(path: str | Path, ctx: cs.Ctx) -> dict:
    """Rename the finished file's tabs to their numbered display names, then prove nothing broke.

    Why: Felix asked for numbered tabs in a reading order (D-128). Renaming
    rewrites every formula, so the renamed file is recalculated once more and
    must again show zero error cells, ratios equal to the engine and a PASS on
    the Reconciliation tab.
    Input: the workbook path and the build context. Output: the same checks
    as :func:`verify_values`, run on the renamed file.
    """
    import tempfile

    from . import recalc

    path = tab_names.rename_tabs(path)
    back = {v: k for k, v in tab_names.DISPLAY_NAMES.items()}
    with tempfile.TemporaryDirectory(prefix="lews_tabs_") as td:
        values = recalc.read_values(recalc.recalculate(path, td))
    # Reading tip: a dict comprehension builds a new dictionary in one line; here
    # it maps the numbered names back to the internal ones the checks use.
    values = {back.get(k, k): v for k, v in values.items()}
    rep = verify_values(values, ctx)
    rep["sheets"] = [tab_names.DISPLAY_NAMES.get(n, n) for n in ctx.wb.sheetnames]
    return rep
