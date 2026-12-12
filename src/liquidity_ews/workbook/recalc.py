"""LibreOffice (headless) recalculation, read-back, error scan, cached values and rendering.

openpyxl writes formulas without results. :func:`recalculate` lets LibreOffice
compute every formula on a copy (``soffice --convert-to xlsx``);
:func:`read_values` reads the results back; :func:`inject_cached_values`
writes those results into the *original* file as cached values (``<v>``) so
that viewers without a calculation engine, and Excel in Protected View, show
numbers. Nothing else in the original file is rewritten (styles, protection,
charts, conditional formats, names stay as openpyxl wrote them), and the
workbook is flagged ``fullCalcOnLoad`` so Excel recalculates on open anyway.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import openpyxl

ERRORS = ("#REF!", "#NAME?", "#VALUE!", "#DIV/0!", "#N/A", "#NUM!", "#NULL!", "Err:", "#ERR")


class RecalcUnavailable(RuntimeError):
    """LibreOffice (soffice) is not installed or failed to start."""


def soffice_path() -> str | None:
    p = shutil.which("soffice") or shutil.which("libreoffice")
    if p:
        return p
    for cand in ("/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if Path(cand).exists():
            return cand
    return None


def _run_soffice(args: list[str], timeout: int) -> None:
    exe = soffice_path()
    if exe is None:
        raise RecalcUnavailable("LibreOffice (soffice) not found on PATH; install it to recalculate / verify the workbook")
    with tempfile.TemporaryDirectory(prefix="lews_lo_profile_") as prof:
        env = dict(os.environ)
        env.setdefault("SAL_USE_VCLPLUGIN", "svp")
        cmd = [exe, f"-env:UserInstallation={Path(prof).as_uri()}", "--headless", "--norestore", "--nolockcheck", *args]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        if res.returncode != 0:
            raise RecalcUnavailable(f"soffice failed ({res.returncode}): {res.stderr[-500:]}")


def recalculate(src: str | Path, out_dir: str | Path | None = None, timeout: int = 300) -> Path:
    """LibreOffice-recalculated copy of ``src`` (xlsx) in ``out_dir`` (default: a temp dir). Returns its path."""
    src = Path(src).resolve()
    out = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="lews_recalc_"))
    out.mkdir(parents=True, exist_ok=True)
    _run_soffice(["--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out), str(src)], timeout)
    p = out / src.name
    if not p.exists():
        raise RecalcUnavailable(f"LibreOffice produced no output for {src}")
    return p


def render_pdf(src: str | Path, out_dir: str | Path, timeout: int = 300) -> Path:
    src = Path(src).resolve()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    _run_soffice(["--convert-to", "pdf", "--outdir", str(out), str(src)], timeout)
    return out / (src.stem + ".pdf")


def read_values(path: str | Path) -> dict[str, dict[str, Any]]:
    """{sheet: {coordinate: value}} of a recalculated workbook (values only)."""
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out: dict[str, dict[str, Any]] = {}
    for ws in wb.worksheets:
        d: dict[str, Any] = {}
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None and hasattr(c, "coordinate"):
                    d[c.coordinate] = c.value
        out[ws.title] = d
    wb.close()
    return out


def formula_cells(path: str | Path) -> dict[str, list[str]]:
    """{sheet: [coordinates of formula cells]} of an openpyxl-written workbook."""
    wb = openpyxl.load_workbook(path, read_only=True)
    out: dict[str, list[str]] = {}
    for ws in wb.worksheets:
        lst = []
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("=") and hasattr(c, "coordinate"):
                    lst.append(c.coordinate)
        out[ws.title] = lst
    wb.close()
    return out


def is_error(v: Any) -> bool:
    return isinstance(v, str) and any(v.startswith(e) for e in ERRORS)


def scan_errors(values: dict[str, dict[str, Any]]) -> list[tuple[str, str, str]]:
    return [(s, k, v) for s, d in values.items() for k, v in d.items() if is_error(v)]


def value(values: dict[str, dict[str, Any]], ref: str) -> Any:
    """Value of a reference like ``LCR!$D$10`` or ``'Sheet name'!D10``."""
    sheet, cell = ref.rsplit("!", 1)
    return values.get(sheet.strip("'"), {}).get(cell.replace("$", ""))


# ----------------------------------------------------------------------------- cached values
_CELL = re.compile(rb'<c r="([A-Z]+[0-9]+)"([^>]*)><f>(.*?)</f>(?:<v>.*?</v>|<v\s*/>)?</c>', re.S)


def _sheet_parts(z: zipfile.ZipFile) -> dict[str, str]:
    wbx = z.read("xl/workbook.xml").decode()
    rels = z.read("xl/_rels/workbook.xml.rels").decode()
    rid_target = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', rels))
    rid_target.update({a: b for b, a in re.findall(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
    out = {}
    for name, rid in re.findall(r'<sheet[^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wbx):
        t = rid_target[rid].lstrip("/")
        out[name.replace("&amp;", "&")] = t if t.startswith("xl/") else "xl/" + t
    return out


def inject_cached_values(src: str | Path, values: dict[str, dict[str, Any]], dst: str | Path | None = None) -> Path:
    """Write recalculated results into the formula cells of ``src`` as cached values (``dst`` defaults to ``src``)."""
    src = Path(src)
    dst = Path(dst) if dst else src
    tmp = dst.with_suffix(".tmp.xlsx")
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        parts = {v: k for k, v in _sheet_parts(zin).items()}
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename in parts:
                vals = values.get(parts[item.filename], {})

                def sub(m: re.Match) -> bytes:
                    coord, attrs, f = m.group(1).decode(), m.group(2), m.group(3)
                    attrs = re.sub(rb'\s+t="[^"]*"', b"", attrs)
                    v = vals.get(coord)
                    if v is None:
                        return b'<c r="%s"%s t="str"><f>%s</f><v></v></c>' % (coord.encode(), attrs, f)
                    if isinstance(v, bool):
                        return b'<c r="%s"%s t="b"><f>%s</f><v>%d</v></c>' % (coord.encode(), attrs, f, int(v))
                    if isinstance(v, (int, float)):
                        return b'<c r="%s"%s><f>%s</f><v>%s</v></c>' % (coord.encode(), attrs, f, repr(float(v)).encode())
                    s = str(v)
                    t = b"e" if is_error(s) else b"str"
                    return b'<c r="%s"%s t="%s"><f>%s</f><v>%s</v></c>' % (coord.encode(), attrs, t, f, escape(s).encode())

                data = _CELL.sub(sub, data)
            zout.writestr(item, data)
    os.replace(tmp, dst)
    return dst
