"""Number and rename the workbook tabs in the finished 2052a EUC file.

Plain-English summary:
    The code builds the workbook with short internal tab names such as
    ``Source_Rows`` (no spaces, so formulas stay short while the code writes them).
    Felix asked for numbered tabs in a set reading order so people can find
    their way around a large EUC (Decision D-128). This module renames every tab
    in the finished file to its numbered display name, for example
    ``16 Source Rows``, and rewrites every place that names a tab so nothing
    breaks: cell formulas, conditional formatting and data validation rules,
    named ranges, hyperlinks, chart series and the tab guide text.

How it fits:
    ``cli.cmd_workbook`` builds, recalculates and proves the workbook with the
    internal names, then calls :func:`rename_tabs` as the very last step and
    recalculates the renamed file once more to prove it still has no error cells
    and the Reconciliation tab still says PASS. Tests and the what-if proof keep
    using the internal names.

Reading tip:
    An ``.xlsx`` file is a zip archive (a compressed folder) of XML text files
    (structured text with ``<tags>``). Renaming a tab safely means editing that
    text directly, because the openpyxl library (the Python library that writes
    the workbook) does not update formulas when a tab is renamed.
"""

from __future__ import annotations

import html
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

#: Internal tab name to numbered display name, in Felix's reading order (D-128).
#: Felix's list numbered 1 to 25 plus governance and control tabs; Positions was
#: added after his list was written, so it sits with the other masters. On
#: 2026-12-16 he moved Config to sit right after README (Decision D-164), and
#: Derivatives Data after the NSFR tabs, with Audit among the control tabs (D-168).
DISPLAY_NAMES: dict[str, str] = {
    "README": "01 README",
    "Config": "02 Config",
    "Dashboard": "03 Dashboard",
    "Forecast": "04 Forecast",
    "ILST": "05 ILST",
    "ILST_Daily": "06 ILST Daily",
    "ILST_Calib": "07 ILST Calibration Demo",
    "Indicators": "08 Indicators",
    "Indicator_History": "09 Indicators History",
    "Ratio_History": "10 Ratios History",
    "FR2052a": "11 FR2052a",
    "LCR": "12 LCR",
    "LCR_Data": "13 LCR Data",
    "NSFR": "14 NSFR",
    "NSFR_Data": "15 NSFR Data",
    "Deriv_Data": "16 Derivatives Data",
    "wSTWF": "17 wSTWF",
    "STWF_Data": "18 STWF Data",
    "Source_Rows": "19 Source Rows",
    "Source_Mappings": "20 Source Mappings",
    "Positions": "21 Positions",
    "Customer_Master": "22 Customer Master",
    "Securities_Master": "23 Securities Master",
    "Collateral_Master": "24 Collateral Master",
    "Appendix_Lists": "25 Appendix List",
    "Rules": "26 Rules",
    "Product_Map": "27 Product Mapping",
    # Governance tabs: human review, model inventory, issues, validation.
    "Review": "28 Review",
    "Model_Inventory": "29 Model Inventory",
    "Issues": "30 Findings and limitations",  # renamed from "30 Issues" by D-188
    "Validation": "31 Validation",
    # Control tabs: reconciliation to the engine, record checks, audit trail, build metadata.
    "Reconciliation": "32 Reconciliation",
    "Record_Checks": "33 Record Checks",
    "Audit": "34 Audit",
    "Metadata": "35 Metadata",
}

#: Tab order the builder uses (internal names), the same order as DISPLAY_NAMES.
SHEET_ORDER: list[str] = list(DISPLAY_NAMES)

# A tab reference in a formula: either 'Quoted Name'! or BareName!, not preceded
# by a letter, digit, underscore or dot (so "XLCR!" never matches "LCR!").
_REF = re.compile(r"(?<![A-Za-z0-9_.'])(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_.]*))!")


def quoted(name: str) -> str:
    """Return a tab name as a formula must write it.

    Why: a tab name with a space or that starts with a digit must sit in single
    quotes in a formula, for example ``'16 Source Rows'!B6``.
    """
    return "'" + name.replace("'", "''") + "'"


def _rename_refs(text: str, mapping: dict[str, str]) -> str:
    """Rewrite tab references in one formula, skipping text inside double quotes.

    Example: ``IF(Source_Rows!A1="x!", 1)`` becomes ``IF('16 Source Rows'!A1="x!", 1)``.
    """
    out, i = [], 0
    # Step 1: split the formula into quoted string literals and code; only code is rewritten.
    for m in re.finditer(r'"(?:[^"]|"")*"', text):
        out.append(_sub_code(text[i:m.start()], mapping))
        out.append(m.group(0))
        i = m.end()
    out.append(_sub_code(text[i:], mapping))
    return "".join(out)


def _sub_code(code: str, mapping: dict[str, str]) -> str:
    """Replace each known tab reference in a piece of formula code."""
    def rep(m: re.Match) -> str:
        name = m.group(1).replace("''", "'") if m.group(1) is not None else m.group(2)
        return quoted(mapping[name]) + "!" if name in mapping else m.group(0)
    return _REF.sub(rep, code)


def _rename_text(text: str, mapping: dict[str, str]) -> str:
    """Rewrite tab names in a text cell so guides and notes match the new tab names.

    Why: the README guide and many notes say where to look ("see Source_Rows").
    Only names with an underscore and explicit references such as ``LCR!D34``
    are changed, so ordinary words such as "LCR" in a sentence stay as they are.
    The README tab guide writes the display names itself.
    """
    text = _sub_code(text, mapping)
    for old, new in mapping.items():
        if "_" in old:
            text = re.sub(rf"(?<![A-Za-z0-9_']){re.escape(old)}(?![A-Za-z0-9_])", new, text)
    return text


def _edit_element_text(xml: str, tag: str, fn) -> str:
    """Apply fn to the unescaped text of every <tag>...</tag> element (any namespace prefix)."""
    pat = re.compile(rf"(<(?:\w+:)?{tag}(?:\s[^>]*)?>)([^<]*)(</(?:\w+:)?{tag}>)")
    return pat.sub(lambda m: m.group(1) + escape(fn(html.unescape(m.group(2)))) + m.group(3), xml)


def _edit_attr(xml: str, attr: str, fn) -> str:
    """Apply fn to the unescaped value of every attr="..." in the XML."""
    pat = re.compile(rf'(\s{attr}=")([^"]*)(")')
    return pat.sub(lambda m: m.group(1) + escape(fn(html.unescape(m.group(2))), {'"': "&quot;"}) + m.group(3), xml)


def rename_tabs(path: str | Path, mapping: dict[str, str] | None = None) -> Path:
    """Rename the tabs of a finished workbook file in place and fix every reference.

    Why: Felix's request for numbered tabs in a reading order (D-128); the file
    must still recalculate with zero errors afterwards.
    Input: the .xlsx path. Output: the same path, rewritten.
    """
    mapping = dict(mapping or DISPLAY_NAMES)
    path = Path(path)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / path.name
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                n = info.filename
                if n == "xl/workbook.xml":
                    xml = data.decode("utf-8")
                    # Step 1: the tab names themselves.
                    xml = re.sub(r'(<sheet\b[^>]*\sname=")([^"]*)(")',
                                 lambda m: m.group(1) + escape(mapping.get(html.unescape(m.group(2)), html.unescape(m.group(2))), {'"': "&quot;"}) + m.group(3), xml)
                    # Step 2: named ranges, print areas and filter ranges.
                    xml = _edit_element_text(xml, "definedName", lambda t: _rename_refs(t, mapping))
                    data = xml.encode("utf-8")
                elif n.startswith("xl/worksheets/sheet") and n.endswith(".xml"):
                    xml = data.decode("utf-8")
                    # Step 3: cell formulas, conditional formatting and data validation formulas.
                    for tag in ("f", "formula", "formula1", "formula2"):
                        xml = _edit_element_text(xml, tag, lambda t: _rename_refs(t, mapping))
                    # Step 4: hyperlinks that jump to another tab.
                    xml = _edit_attr(xml, "location", lambda t: _rename_refs(t, mapping))
                    # Step 5: text cells (tab guide and notes).
                    xml = _edit_element_text(xml, "t", lambda t: _rename_text(t, mapping))
                    data = xml.encode("utf-8")
                elif n == "xl/sharedStrings.xml":
                    # Step 5b: text cells kept in the shared-string table (openpyxl
                    # writes inline strings today, but Excel re-saves use this table).
                    data = _edit_element_text(data.decode("utf-8"), "t", lambda t: _rename_text(t, mapping)).encode("utf-8")
                elif n.startswith("xl/charts/chart") and n.endswith(".xml"):
                    # Step 6: chart series ranges.
                    data = _edit_element_text(data.decode("utf-8"), "f", lambda t: _rename_refs(t, mapping)).encode("utf-8")
                elif n == "docProps/app.xml":
                    # Step 7: the tab list Excel keeps in the file properties.
                    data = _edit_element_text(data.decode("utf-8"), "vt:lpstr", lambda t: mapping.get(t, t)).encode("utf-8")
                zout.writestr(info, data)
        shutil.move(str(tmp), path)
    return path
