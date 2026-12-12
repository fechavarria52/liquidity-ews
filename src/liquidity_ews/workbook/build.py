"""Assemble the workbook: tab order, named ranges, metadata, cached values, verification."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.properties import CalcProperties

from . import calc_sheets as cs
from .inputs import WorkbookInputs
from .recon_sheet import add_count_checks, sheet_reconciliation

#: Final tab order (reviewer-friendly; README first, Metadata last).
SHEET_ORDER = ["README", "Dashboard", "Config", "FR2052a", "LCR_Data", "NSFR_Data", "Deriv_Data", "STWF_Data", "Rules", "LCR", "NSFR", "wSTWF",
               "Forecast", "ILST", "ILST_Daily", "Indicators", "Ratio_History", "Review", "Model_Inventory", "Issues", "Validation",
               "Reconciliation", "Audit", "Metadata"]

KEY_NAMES = ("LCR", "NSFR", "HQLA", "TNCO", "ASF", "RSF", "OAP")


def build(inp: WorkbookInputs, with_reports: bool = True) -> tuple[Workbook, cs.Ctx]:
    wb = Workbook()
    wb.remove(wb.active)
    ctx = cs.Ctx(wb=wb, inp=inp)
    cs._plan_data_ranges(ctx)
    cs.sheet_config(ctx)
    cs.sheet_rules(ctx)
    rows = cs._record_rows(inp)
    cs.sheet_records(ctx)
    cs.sheet_lcr_data(ctx, rows)
    cs.sheet_nsfr_data(ctx, rows)
    cs.sheet_deriv_data(ctx, rows)
    cs.sheet_stwf_data(ctx, rows)
    cs.sheet_lcr(ctx)
    cs.sheet_nsfr(ctx)
    cs.sheet_stwf(ctx)
    if with_reports:
        from . import report_sheets as rs

        rs.build_reports(ctx)
    add_count_checks(ctx)
    sheet_reconciliation(ctx)
    if with_reports:
        rs.sheet_dashboard_finish(ctx)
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
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb, ctx = build(inp, with_reports)
    wb.save(out)
    return out, ctx
