"""Excel workbook (end-user-computing front end) with live formulas that recompute the LCR / NSFR / wSTWF.

Python is the system of record: :func:`build_workbook` writes the inputs, assumptions and live formulas,
LibreOffice recalculates them (when installed), and the Reconciliation tab proves the Excel results tie to
the engine. See docs/workbook_guide.md.
"""

from .inputs import WORKBOOK_VERSION, WorkbookInputs, collect

__all__ = ["WORKBOOK_VERSION", "WorkbookInputs", "collect"]
