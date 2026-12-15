"""CLI: ``python -m liquidity_ews workbook --date <as_of> [--out path] [--no-recalc] [--proof]``.

Plain-English summary:
    The ``workbook`` command (CLI, command-line interface): builds the Excel
    workbook for one as-of date, recalculates it with LibreOffice unless told not
    to, and with ``--proof`` runs the two what-if tests of whatif.py.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10 --proof``
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def cmd_workbook(args: argparse.Namespace) -> int:
    """``workbook``: collect the inputs, build the workbook, recalculate it with LibreOffice (unless --no-recalc) and optionally run the what-if proof (--proof)."""
    from .. import storage
    from ..cli import _data_dir
    from . import build
    from .inputs import collect

    data = _data_dir(args)
    dates = storage.list_dates(data)
    as_of = args.date or dates[-1]
    if as_of not in dates:
        print(f"error: date {as_of} not in the manifest ({dates[0]} .. {dates[-1]})")
        return 2
    t0 = time.time()
    inp = collect(as_of, config_path=args.config, data_dir=data)
    rep = build.generate(as_of, args.out, recalculate=not args.no_recalc, inputs=inp)
    ctx = rep.pop("ctx")
    print(f"workbook {rep['path']} ({rep['size_bytes'] / 1e6:.2f} MB, {len(rep['sheets'])} tabs) in {time.time() - t0:.1f}s")
    for n in rep["notes"]:
        print(f"note: {n}")
    if not rep["recalculated"]:
        print(f"not recalculated: {rep.get('recalc_error', '--no-recalc')}; Excel will calculate on open (fullCalcOnLoad)")
        build.tab_names.rename_tabs(rep["path"])  # numbered tabs (D-128), not re-verified without LibreOffice
        return 0
    print(f"LibreOffice recalculation: {rep['n_errors']} error cells; LCR Excel {rep['lcr_excel']:.10%} vs engine {rep['lcr_engine']:.10%}; "
          f"NSFR Excel {rep['nsfr_excel']:.10%} vs engine {rep['nsfr_engine']:.10%}")
    print(f"reconciliation: {rep['recon_status']} ({rep['recon_checks']} checks, {len(rep['recon_fails'])} failed; largest USD difference {rep['max_usd_diff']:.3g} USD mn)")
    status = 0 if rep["n_errors"] == 0 and rep["recon_status"] == "PASS" else 3
    if args.proof:
        from .whatif import live_formula_proof

        pr = live_formula_proof(as_of, rep["path"], ctx)
        print("live-formula proof:", json.dumps({k: v for k, v in pr.items()}, default=str, indent=1))
        status = status or (0 if pr["pass"] else 3)
    # Last step: number the tabs (D-128) and recalculate the renamed file to prove it still ties.
    nt = build.number_tabs(rep["path"], ctx)
    print(f"numbered tabs: {len(nt['sheets'])} tabs; {nt['n_errors']} error cells; LCR Excel {nt['lcr_excel']:.10%}; "
          f"NSFR Excel {nt['nsfr_excel']:.10%}; reconciliation {nt['recon_status']} ({len(nt['recon_fails'])} failed)")
    status = status or (0 if nt["n_errors"] == 0 and nt["recon_status"] == "PASS" else 3)
    return status


def add_parser(sub, common) -> None:
    """Register the ``workbook`` command and its options on the main parser."""
    p = sub.add_parser("workbook", help="Excel workbook (EUC front end) with live LCR / NSFR / wSTWF formulas, reconciled to the engine")
    common(p)
    p.add_argument("--date", help="as-of date (default: latest snapshot)")
    p.add_argument("--out", type=Path, default=None, help="output path (default 'data/workbook/2052a EUC <as_of>.xlsx')")
    p.add_argument("--no-recalc", action="store_true", help="skip the LibreOffice recalculation / verification")
    p.add_argument("--proof", action="store_true", help="also run the live-formula proof (category change and rate shocks, about 1 min)")
    p.set_defaults(func=cmd_workbook)
