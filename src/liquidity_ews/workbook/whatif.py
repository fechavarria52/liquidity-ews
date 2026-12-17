"""Live-formula proof: change an input in a copy of the workbook, recalculate with LibreOffice and compare
the Excel LCR / NSFR with the Python engine run with the same change.

Plain-English summary:
    Proves the workbook formulas are live (not pasted numbers): if a change to an
    input moves the Excel ratio exactly as it moves the Python ratio, the formulas
    are really computing. Decision D-113 records the design.

    Reading tip: ``@contextlib.contextmanager`` turns a generator (a function with
    ``yield``) into a context manager for use in a ``with`` block; the code before
    ``yield`` runs on entry and the ``finally`` part always runs on exit, here
    putting the original rules back.

Two what-ifs: (1) the firm category in Config (e.g. III < $75bn -> I: OAP and RSF adjustment 85% -> 100%);
(2) one LCR outflow rate and one NSFR RSF factor on the Rules tab (+10 percentage points on the largest line).
"""

from __future__ import annotations

import contextlib
import dataclasses
import tempfile
from pathlib import Path
from typing import Any

import openpyxl

from .. import lcr, nsfr, nsfr_flags, rules, storage
from ..config import load_firm_config
from ..history import firm_for_date
from ..report_tables import ROOT
from . import recalc


@contextlib.contextmanager
def _patched_rates(shocks: dict[str, float]):
    """Temporarily change mapping-rule factors at the source (``rules.load_rules``), so every engine path
    (evaluation, S.B adjustment routing) sees the same change as the workbook's Rules tab."""
    orig = rules.load_rules
    if not shocks:
        yield
        return

    def patched(framework: str):
        """The mapping rules of one framework with the shocked factors swapped in."""
        return tuple(dataclasses.replace(r, factor=shocks[r.rule_id]) if r.rule_id in shocks else r for r in orig(framework))

    rules.load_rules = patched
    try:
        yield
    finally:
        rules.load_rules = orig


def engine_ratios(as_of: str, category: str | None = None, rate_shocks: dict[str, float] | None = None, data_dir: Path | None = None) -> dict[str, float]:
    """LCR / NSFR from the engine with an optional category change and rule-rate shocks {rule_id: new rate}."""
    firm = load_firm_config(ROOT / "config" / "firm.yaml")
    if category:
        firm = dataclasses.replace(firm, category=category)
    f = firm_for_date(firm, as_of)
    snap = storage.read_snapshot(Path(data_dir) if data_dir else ROOT / "data", as_of)
    with _patched_rates(rate_shocks or {}):
        ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
        for rid in rate_shocks or {}:
            if not (ev.matches["rule_id"] == rid).any():
                raise ValueError(f"rule {rid} matches nothing on {as_of}")
        L = lcr.compute_lcr(snap, f, ev, as_of=as_of)
        N = nsfr.compute_nsfr(snap, f, ev, as_of=as_of, front_office=nsfr_flags.load(Path(data_dir) if data_dir else ROOT / "data", as_of))
    return {"lcr": L.ratio, "nsfr": N.ratio, "oap": L.oap, "rsf_adjustment": N.rsf_adjustment}


def pick_shocks(inp) -> dict[str, tuple[float, float]]:
    """Largest LCR outflow line and largest NSFR RSF line with a rate strictly inside (0, 0.9]: {rule_id: (old, new)}."""
    ll = inp.lcr.lines
    ll = ll[(ll["component"] == "OUTFLOW") & (ll["source"] == "APPENDIX") & (ll["rate"] > 0) & (ll["rate"] <= 0.9) & ~ll["line_id"].str.contains(r"\+")]
    lrow = ll.sort_values("weighted_usd", ascending=False).iloc[0]
    nl = inp.nsfr.lines
    nl = nl[(nl["component"] == "RSF") & (nl["source"] == "APPENDIX") & (nl["factor"] > 0) & (nl["factor"] <= 0.9) & ~nl["rule_id"].str.contains(r"[+*]")]
    nrow = nl.sort_values("weighted_usd", ascending=False).iloc[0]
    return {str(lrow["line_id"]): (float(lrow["rate"]), round(float(lrow["rate"]) + 0.10, 10)),
            str(nrow["rule_id"]): (float(nrow["factor"]), round(float(nrow["factor"]) + 0.10, 10))}


def _edit_and_recalc(src: Path, edits: list[tuple[str, str, Any]], names: dict[str, str], workdir: Path) -> dict[str, Any]:
    """Copy the workbook, change the given input cells, recalculate with LibreOffice and read back LCR, NSFR, OAP, RSF adjustment, error count and reconciliation status."""
    wb = openpyxl.load_workbook(src)
    for sheet, cell, v in edits:
        wb[sheet][cell] = v
    workdir.mkdir(parents=True, exist_ok=True)
    p = workdir / "whatif.xlsx"
    wb.save(p)
    vals = recalc.read_values(recalc.recalculate(p, workdir / "out"))
    return {"lcr": recalc.value(vals, names["LCR"]), "nsfr": recalc.value(vals, names["NSFR"]), "oap": recalc.value(vals, names["OAP"]),
            "rsf_adjustment": recalc.value(vals, names["RSF_ADJ"]), "errors": len(recalc.scan_errors(vals)),
            "recon_status": recalc.value(vals, names["RECON_STATUS"])}


def rules_row(wb_path: Path, key: str) -> int:
    """Row number of a rate key on the Rules tab."""
    ws = openpyxl.load_workbook(wb_path, read_only=True)["Rules"]
    for i, row in enumerate(ws.iter_rows(min_col=1, max_col=1, values_only=True), start=1):
        if row[0] == key:
            return i
    raise KeyError(key)


def live_formula_proof(as_of: str, workbook: str | Path, ctx, category: str = "I", tol: float = 1e-12) -> dict[str, Any]:
    """Run both what-ifs; returns Excel vs engine values and pass flags."""
    workbook = Path(workbook)
    names = ctx.names
    out: dict[str, Any] = {"as_of": as_of}
    shocks = pick_shocks(ctx.inp)
    with tempfile.TemporaryDirectory(prefix="lews_whatif_") as td:
        td = Path(td)
        cat_sheet, cat_cell = names["CATEGORY"].split("!")
        x = _edit_and_recalc(workbook, [(cat_sheet, cat_cell.replace("$", ""), category)], names, td / "cat")
        e = engine_ratios(as_of, category=category)
        out["category"] = {"change": f"{ctx.inp.firm.category} -> {category}", "excel": x, "engine": e,
                           "pass": x["errors"] == 0 and abs(x["lcr"] - e["lcr"]) <= tol and abs(x["nsfr"] - e["nsfr"]) <= tol}
        edits = [("Rules", f"F{rules_row(workbook, k)}", new) for k, (_old, new) in shocks.items()]
        x2 = _edit_and_recalc(workbook, edits, names, td / "rate")
        e2 = engine_ratios(as_of, rate_shocks={k: new for k, (_o, new) in shocks.items()})
        out["rates"] = {"change": {k: f"{o:g} -> {n:g}" for k, (o, n) in shocks.items()}, "excel": x2, "engine": e2,
                        "pass": x2["errors"] == 0 and abs(x2["lcr"] - e2["lcr"]) <= tol and abs(x2["nsfr"] - e2["nsfr"]) <= tol}
    out["base"] = {"lcr": ctx.inp.lcr.ratio, "nsfr": ctx.inp.nsfr.ratio}
    out["pass"] = out["category"]["pass"] and out["rates"]["pass"]
    return out
