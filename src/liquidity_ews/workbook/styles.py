"""Cell styles of the workbook (EUC legend) and a small writer helper.

Plain-English summary:
    Defines the colours and number formats of each kind of cell, so a reviewer can
    tell at a glance which cells are inputs, formulas, links, pasted engine values,
    labels or checks; only input cells are unlocked. :class:`Writer` is a helper
    that writes cells with the right style. EUC means end-user computing.

Details:

Kinds (shown in the legend on the README tab):

* ``input``   - a value a reviewer may change (what-if); blue on pale yellow; the only unlocked cells.
* ``formula`` - a live formula computed in this workbook; black.
* ``link``    - a live formula that only pulls a result from another tab; green.
* ``engine``  - a value written by the Python engine (system of record), pasted as a value; purple on lavender.
* ``label``   - text, headings, cites and row labels (including numeric row labels such as days or factors).
* ``check``   - a PASS / FAIL control formula (conditional colours).
"""

from __future__ import annotations

import re
from typing import Any, Iterable

import pandas as pd
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

FONT = "Arial"
NAVY = "1F3864"

F_USD = '#,##0.00;(#,##0.00);"-"'
F_USD0 = '#,##0;(#,##0);"-"'
F_PCT = "0.00%"
F_PCT1 = "0.0%"
F_RATE = "0.00%"
F_INT = "0"
F_SCI = "0.0E+00"
F_NUM4 = "0.0000"
F_DATE = "yyyy-mm-dd"

_thin = Side(style="thin", color="BFBFBF")
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)

KINDS: dict[str, dict[str, Any]] = {
    "input": {"font": Font(name=FONT, size=10, color="0000FF"), "fill": PatternFill("solid", fgColor="FFF2CC"), "locked": False, "border": True},
    "formula": {"font": Font(name=FONT, size=10, color="000000"), "fill": None, "locked": True, "border": True},
    "link": {"font": Font(name=FONT, size=10, color="008000"), "fill": None, "locked": True, "border": True},
    "engine": {"font": Font(name=FONT, size=10, color="5B2C83"), "fill": PatternFill("solid", fgColor="EDE7F6"), "locked": True, "border": True},
    "label": {"font": Font(name=FONT, size=10, color="000000"), "fill": None, "locked": True, "border": False},
    "label_b": {"font": Font(name=FONT, size=10, bold=True, color="000000"), "fill": None, "locked": True, "border": False},
    "check": {"font": Font(name=FONT, size=10, bold=True, color="000000"), "fill": None, "locked": True, "border": True},
    "header": {"font": Font(name=FONT, size=10, bold=True, color="FFFFFF"), "fill": PatternFill("solid", fgColor=NAVY), "locked": True, "border": True},
    "section": {"font": Font(name=FONT, size=11, bold=True, color=NAVY), "fill": PatternFill("solid", fgColor="D9E1F2"), "locked": True, "border": False},
    "title": {"font": Font(name=FONT, size=14, bold=True, color=NAVY), "fill": None, "locked": True, "border": False},
    "note": {"font": Font(name=FONT, size=9, italic=True, color="595959"), "fill": None, "locked": True, "border": False},
    "warn": {"font": Font(name=FONT, size=10, bold=True, color="9C0006"), "fill": PatternFill("solid", fgColor="FFC7CE"), "locked": True, "border": False},
    "total": {"font": Font(name=FONT, size=10, bold=True, color="000000"), "fill": PatternFill("solid", fgColor="F2F2F2"), "locked": True, "border": True},
}

#: Legend rows (kind, sample text, meaning) for the README tab.
LEGEND = [
    ("input", "1.00", "Input / assumption a reviewer may change for a what-if (unlocked). Changing it recalculates the dependent formulas."),
    ("formula", "SUMIFS(...)", "Live formula computed inside this workbook (locked)."),
    ("link", "LCR!D60", "Live formula that pulls a result from another tab (locked)."),
    ("engine", "1,234.56", "Engine output: value written by the Python engine (system of record), pasted as a value (locked). Never edit."),
    ("label", "§249.21(a)", "Label, heading, regulatory cite or row key (including numeric row keys such as day numbers or factor buckets)."),
    ("check", "PASS", "Control formula returning PASS / FAIL (green / red)."),
]

def cf_fill(colour: str) -> PatternFill:
    """A solid fill for a conditional format, with the colour set as both foreground and background.

    Why: in a conditional format Excel paints a solid fill with its background
    colour, while LibreOffice uses the foreground colour. Setting only the
    foreground left Excel showing the cell's own fill (for example the light
    purple engine fill) under the status font, so white BREACH text could not be
    read (Felix, 2026-12-16; Decision D-132). Setting both works in both programs.
    """
    return PatternFill(fill_type="solid", start_color=colour, end_color=colour)


PASS_FILL = cf_fill("C6EFCE")
FAIL_FILL = cf_fill("FFC7CE")
STATUS_FILLS = {
    "GREEN": ("C6EFCE", "006100"), "AMBER": ("FFEB9C", "9C5700"), "RED": ("FFC7CE", "9C0006"), "BREACH": ("7F0000", "FFFFFF"),
    "N/A": ("D9D9D9", "404040"), "NOT_PROVIDED": ("D9D9D9", "404040"), "SURPLUS": ("C6EFCE", "006100"), "SHORTFALL": ("FFC7CE", "9C0006"),
}


#: Spaces by which the further arguments of a function are indented under it (Felix, 2026-12-15; Decision D-125).
FORMULA_INDENT = 4


def _parse_formula(s: str, i: int = 0, stop: str | None = None) -> tuple[list, int]:
    """Split formula text into plain text pieces and function calls, as a nested list (a small parser).

    Output: (parts, position reached). A part is either text or a tuple
    (function name, [argument parts, ...]); a bracket with no function name
    (plain grouping) has the name "". Text inside "double quotes" and
    'sheet names' is kept whole, so commas and brackets in it are not split.
    """
    parts: list = []
    buf: list[str] = []
    while i < len(s):
        ch = s[i]
        if ch in "\"'":
            j = i + 1
            while j < len(s):
                if s[j] == ch:
                    if j + 1 < len(s) and s[j + 1] == ch:  # a doubled quote is a literal quote
                        j += 2
                        continue
                    break
                j += 1
            buf.append(s[i:j + 1])
            i = j + 1
            continue
        if ch == "(":
            txt = "".join(buf)
            m = re.search(r"([A-Za-z_][A-Za-z0-9_.]*)$", txt)
            name = ""
            if m and not txt[: m.start()].endswith(("!", "$")):
                name, txt = m.group(1), txt[: m.start()]
            if txt:
                parts.append(txt)
            buf = []
            args, i = [], i + 1
            while True:
                a, i = _parse_formula(s, i, stop=",)")
                args.append(a)
                if i >= len(s) or s[i] == ")":
                    i += 1
                    break
                i += 1
            parts.append((name, args))
            continue
        if stop and ch in stop:
            break
        buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf))
    return parts, i


def _has_call(parts: list) -> bool:
    """True if a list of parts contains a function call."""
    return any(isinstance(p, tuple) for p in parts)


def _line_indent(text: str) -> int:
    """The number of spaces at the start of the last line of ``text``."""
    line = text[text.rfind("\n") + 1:]
    return len(line) - len(line.lstrip(" "))


def _render(parts: list, prefix: str) -> str:
    """Lay out parsed parts that follow ``prefix`` (the text already written), returning the new text only.

    A call with no nested call stays on one line, arguments joined by ", ".
    A call that contains a call keeps its first argument on the function's line;
    each further argument that holds a function starts a new line, indented
    FORMULA_INDENT spaces more than the line the function sits on, and simple
    arguments stay on the current line. The closing bracket ends the last line.
    """
    out = ""
    for p in parts:
        if isinstance(p, str):
            out += p
            continue
        name, args = p
        if not any(_has_call(a) for a in args):
            out += name + "(" + ", ".join(_render(a, prefix + out).strip() for a in args) + ")"
            continue
        # Indent from the line the function sits on, not from its column, so the layout does
        # not change with the length of cell references (row 6 and row 1000 look the same).
        start = _line_indent(prefix + out)
        out += name + "("
        for i, a in enumerate(args):
            if i:
                # A new line only before an argument that holds a function; simple arguments stay on the line.
                out += (",\n" + " " * (start + FORMULA_INDENT)) if _has_call(a) else ", "
            out += _render(_trim(a), prefix + out)
        out += ")"
    return out


def _trim(parts: list) -> list:
    """Remove spaces at the two ends of an argument (text pieces only)."""
    parts = list(parts)
    if parts and isinstance(parts[0], str):
        parts[0] = parts[0].lstrip()
    if parts and isinstance(parts[-1], str):
        parts[-1] = parts[-1].rstrip()
    return [x for x in parts if x != ""]


def format_formula(v: Any) -> Any:
    """Lay out a formula like code: each nested function starts on a new line, indented under the function it belongs to.

    Why: Felix, 2026-12-15: formulas are easier to read and audit this way
    (Decision D-125). Excel and LibreOffice ignore the line breaks and spaces
    when they calculate. A formula with no nested function stays on one line;
    anything that is not a formula is returned unchanged.
    Example: ``=IF(A1="","",INDEX(B:B,MATCH(A1,C:C,0)))`` becomes::

        =IF(A1="", "",
            INDEX(B:B,
                MATCH(A1, C:C, 0)))
    """
    if not isinstance(v, str) or not v.startswith("=") or "(" not in v or "\n" in v:
        return v
    parts, _ = _parse_formula(v[1:])
    if not any(isinstance(p, tuple) and any(_has_call(a) for a in p[1]) for p in parts):
        return v
    return "=" + _render(parts, "=")


def _clean(v: Any) -> Any:
    """Make a value safe for a cell: missing values (None, NaN) become an empty cell."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return v.item()
        except Exception:  # noqa: BLE001
            return v
    return v


class Writer:
    """Thin helper around an openpyxl worksheet: styled cells by kind."""

    def __init__(self, ws: Worksheet):
        """Wrap one worksheet."""
        self.ws = ws

    def put(self, r: int, c: int, v: Any, kind: str = "label", fmt: str | None = None, wrap: bool = False, bold: bool = False,
            align: str | None = None, font_color: str | None = None):
        """Write one cell with a kind (input, formula, link, engine, label, check) that sets its colour and lock status."""
        cell = self.ws.cell(row=r, column=c)
        # Formulas are laid out like code, one nested function per line (D-125).
        cell.value = format_formula(_clean(v))
        k = KINDS[kind]
        font = k["font"]
        if bold or font_color:
            font = Font(name=font.name, size=font.size, bold=bold or font.bold, italic=font.italic, color=font_color or font.color)
        cell.font = font
        if k["fill"] is not None:
            cell.fill = k["fill"]
        if k["border"]:
            cell.border = BORDER
        if not k["locked"]:
            cell.protection = Protection(locked=False)
        if fmt:
            cell.number_format = fmt
        if wrap or align:
            cell.alignment = Alignment(wrap_text=wrap, vertical="top", horizontal=align)
        return cell

    def row(self, r: int, c0: int, values: Iterable[Any], kind: str = "label", fmt: str | None = None, wrap: bool = False):
        """Write several values across one row, starting at column ``c0``."""
        for i, v in enumerate(values):
            self.put(r, c0 + i, v, kind, fmt, wrap=wrap)

    def header(self, r: int, c0: int, names: Iterable[str]):
        """Write a header row (bold column names)."""
        for i, n in enumerate(names):
            self.put(r, c0 + i, n, "header", wrap=True, align="center")

    def title(self, text: str, subtitle: str | None = None, note: str | None = None):
        """Write the tab title, an optional subtitle and a note at the top."""
        self.put(1, 1, text, "title")
        if subtitle:
            self.put(2, 1, subtitle, "label_b")
        if note:
            self.put(3, 1, note, "note")

    def section(self, r: int, text: str, ncols: int = 6, c0: int = 1):
        """Write a section heading across ``ncols`` columns."""
        for c in range(c0, c0 + ncols):
            self.put(r, c, text if c == c0 else None, "section")

    def widths(self, widths: dict[str, float] | list[float]):
        """Set column widths."""
        if isinstance(widths, dict):
            for k, w in widths.items():
                self.ws.column_dimensions[k].width = w
        else:
            for i, w in enumerate(widths, start=1):
                self.ws.column_dimensions[get_column_letter(i)].width = w


def df_table(w: Writer, r0: int, c0: int, df: pd.DataFrame, kind: str = "engine", formats: dict[str, str] | None = None,
             headers: dict[str, str] | None = None, wrap_cols: Iterable[str] = (), kinds: dict[str, str] | None = None) -> int:
    """Write a DataFrame as a table (header at r0); returns the last row written."""
    formats = formats or {}
    headers = headers or {}
    kinds = kinds or {}
    wrap_cols = set(wrap_cols)
    w.header(r0, c0, [headers.get(c, c) for c in df.columns])
    for i, rec in enumerate(df.itertuples(index=False), start=1):
        for j, (col, v) in enumerate(zip(df.columns, rec)):
            w.put(r0 + i, c0 + j, v, kinds.get(col, kind), formats.get(col), wrap=col in wrap_cols)
    return r0 + len(df)


def protect(ws: Worksheet) -> None:
    """Lock the sheet without a password; unlocked (input) cells stay editable; column widths, rows and filters stay usable."""
    p = ws.protection
    p.sheet = True
    p.formatColumns = False
    p.formatRows = False
    p.autoFilter = False
    p.selectLockedCells = False
    p.selectUnlockedCells = False


def status_colours(ws: Worksheet, rng: str) -> None:
    """Conditional fills for EWS status words and PASS / FAIL in a range."""
    for word, (bg, fg) in STATUS_FILLS.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{word}"'], fill=cf_fill(bg),
                                                      font=Font(name=FONT, color=fg, bold=True)))
    pass_fail(ws, rng)


def word_fills(ws: Worksheet, rng: str, words: dict[str, tuple[str, str]]) -> None:
    """Conditional fills for any status words in a range, each word with its own (fill, font) colors.

    Why: the limit statuses (for example "PLACEHOLDER: not approved" or
    "NOT TESTED: no issuer data") are not EWS words, so :func:`status_colours`
    does not color them; a status that is not a pass must never look like one
    (Decision D-134).
    Example: ``{"BREACH": ("7F0000", "FFFFFF")}`` paints BREACH white on dark red.
    """
    for word, (bg, fg) in words.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{word}"'], fill=cf_fill(bg),
                                                      font=Font(name=FONT, color=fg, bold=True)))


def pass_fail(ws: Worksheet, rng: str) -> None:
    """Add conditional colours to a range: green for PASS, red for FAIL."""
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"PASS"'], fill=PASS_FILL, font=Font(name=FONT, color="006100", bold=True)))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=FAIL_FILL, font=Font(name=FONT, color="9C0006", bold=True)))


def print_setup(ws: Worksheet, landscape: bool = True, title_rows: str | None = None) -> None:
    """Set page orientation, fit-to-width and repeated title rows for printing."""
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.gridLines = False
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    ws.oddFooter.center.text = "&A - page &P of &N - SYNTHETIC DATA - NOT FOR REGULATORY REPORTING"
    ws.oddFooter.center.size = 8
    if title_rows:
        ws.print_title_rows = title_rows


__all__ = ["Writer", "df_table", "protect", "status_colours", "word_fills", "pass_fail", "cf_fill", "print_setup", "LEGEND", "KINDS", "FormulaRule", "get_column_letter"]
