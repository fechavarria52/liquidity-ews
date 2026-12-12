"""Excel workbook (end-user-computing front end) with live formulas that recompute the LCR / NSFR / wSTWF.

Plain-English summary:
    This package (a folder of related Python modules) writes an Excel workbook in
    which the LCR, NSFR and wSTWF are recomputed with live Excel formulas from the
    FR 2052a records and the rule rates, so a reviewer can follow and challenge
    every step in a spreadsheet. EUC means end-user computing (a tool such as a
    spreadsheet that sits outside the main system and needs its own controls).
    The Python engine stays the system of record; the workbook is the independent
    check, and its Reconciliation tab proves the two agree (Decision D-109).

    Modules: :mod:`.inputs` (collect everything), :mod:`.calc_sheets` (formula
    tabs), :mod:`.report_sheets` (report tabs), :mod:`.recon_sheet`
    (reconciliation), :mod:`.styles` (colours and cell kinds), :mod:`.build`
    (assemble and save), :mod:`.recalc` (LibreOffice recalculation),
    :mod:`.whatif` (live-formula proof), :mod:`.cli` (the command).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10``

Details:

Python is the system of record: :func:`build_workbook` writes the inputs, assumptions and live formulas,
LibreOffice recalculates them (when installed), and the Reconciliation tab proves the Excel results tie to
the engine. See docs/workbook_guide.md.
"""

from .inputs import WORKBOOK_VERSION, WorkbookInputs, collect

__all__ = ["WORKBOOK_VERSION", "WorkbookInputs", "collect"]
