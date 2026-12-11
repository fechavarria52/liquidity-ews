"""Command line interface: ``python -m liquidity_ews generate | validate | coverage``.

Exit codes: 0 success; 1 validation errors / integrity problems found; 2 usage or
configuration error.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import time
from pathlib import Path
from typing import Sequence

import pandas as pd

from . import diagnostics, rules, schema, storage, synth
from .config import DEFAULT_CONFIG_PATH, ConfigError, load_firm_config


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="firm/synthetic YAML (default: %(default)s)")
    p.add_argument("--data", type=Path, default=None, help="data directory (default: synthetic.output_dir of the config)")


def _data_dir(args: argparse.Namespace) -> Path:
    return args.data if args.data is not None else synth.load_synth_config(args.config).output_dir


def _dates(args: argparse.Namespace, data: Path) -> list[str]:
    dates = storage.list_dates(data)
    if getattr(args, "all", False) or getattr(args, "all_dates", False):
        return dates
    if args.date:
        if args.date not in dates:
            raise ConfigError(f"date {args.date} not in the manifest ({dates[0]} .. {dates[-1]})")
        return [args.date]
    return [dates[-1]]


def cmd_generate(args: argparse.Namespace) -> int:
    firm = load_firm_config(args.config)
    cfg = synth.load_synth_config(args.config)
    changes: dict[str, object] = {}
    if args.seed is not None:
        changes["seed"] = args.seed
    if args.days is not None:
        changes["history_business_days"] = args.days
    if args.severity is not None:
        changes["stress_severity"] = args.severity
    if args.no_stress:
        changes["stress_enabled"] = False
    if args.stress_days is not None:
        changes["stress_window_business_days"] = args.stress_days
    if args.out is not None:
        changes["output_dir"] = args.out
    cfg = dataclasses.replace(cfg, **changes)
    t0 = time.time()

    def progress(k: int, n: int, d: object) -> None:
        if not args.quiet and (k == n or k % 25 == 0):
            print(f"  {k}/{n} {d}", file=sys.stderr)

    man = storage.generate(firm, cfg, cfg.output_dir, overwrite=args.overwrite, progress=progress)
    snaps = man["snapshots"]
    print(f"generated {len(snaps)} snapshots {snaps[0]['date']} .. {snaps[-1]['date']} into {cfg.output_dir / storage.SNAPSHOT_DIR} in {time.time() - t0:.1f}s")
    print(f"seed {cfg.seed}; stress: {man['stress']}")
    print(f"products generated: {len(man['products_generated'])} of 147; not generated: {len(man['products_not_generated'])}")
    for p, why in man["products_not_generated"].items():
        print(f"  {p}: {why}")
    print(f"last snapshot sha256: {snaps[-1]['snapshot_sha256']}")
    for w in man.get("warnings", []):
        print(f"WARNING: {w}")
    return 1 if man.get("warnings") else 0


def cmd_validate(args: argparse.Namespace) -> int:
    firm = load_firm_config(args.config)
    data = _data_dir(args)
    problems = storage.verify(data)
    for p in problems:
        print(f"INTEGRITY: {p}")
    rows = []
    for d in _dates(args, data):
        raw = storage.read_raw_snapshot(data, d)
        for f in schema.validate_snapshot(raw, config=firm):
            rows.append({"date": d, **f.to_dict()})
    df = pd.DataFrame(rows, columns=["date", "severity", "code", "table", "message", "record_id", "product", "column", "value"])
    n_err = int((df["severity"] == "error").sum()) if not df.empty else 0
    n_warn = int((df["severity"] == "warning").sum()) if not df.empty else 0
    dates = _dates(args, data)
    print(f"validated {len(dates)} snapshot(s) {dates[0]} .. {dates[-1]}: {n_err} errors, {n_warn} warnings, {len(problems)} integrity problems")
    if not df.empty:
        summary = df.groupby(["severity", "code", "table"]).size().rename("n").reset_index()
        print(summary.to_string(index=False))
    if args.out:
        df.to_csv(args.out, index=False)
        print(f"findings written to {args.out}")
    return 1 if (n_err or problems) else 0


def cmd_coverage(args: argparse.Namespace) -> int:
    firm = load_firm_config(args.config)
    data = _data_dir(args)
    ctx = rules.RuleContext.from_config(firm)
    fws = rules.FRAMEWORKS if args.framework.upper() == "ALL" else (args.framework.upper(),)
    cov_all, ovl_all, ratio_rows = [], [], []
    with pd.option_context("display.width", 200, "display.max_rows", 500, "display.max_colwidth", 60):
        for d in _dates(args, data):
            snap = storage.read_snapshot(data, d)
            res = rules.evaluate(snap, ctx, fws)
            for fw in fws:
                s = rules.coverage_summary(res, fw)
                cov = rules.coverage_report(res, fw, detail=args.detail)
                cov.insert(0, "date", d)
                cov_all.append(cov)
                ovl = rules.overlap_summary(res, fw)
                ovl.insert(0, "date", d)
                ovl_all.append(ovl)
                n_unres = int(ovl.loc[ovl["resolution"] == "unresolved", "n_records"].sum()) if not ovl.empty else 0
                print(f"{d} {fw}: {s['matched']}/{s['records']} records matched; unmatched {s['unmatched']} {s['unmatched_by_reason']}; "
                      f"overlapping records {int(ovl['n_records'].sum()) if not ovl.empty else 0} (unresolved {n_unres})")
            if set(fws) == set(rules.FRAMEWORKS):
                r = diagnostics.rough_ratios(snap, firm, res)
                ratio_rows.append({"date": d, **r.to_dict()})
        if len(_dates(args, data)) == 1:
            cov = pd.concat(cov_all, ignore_index=True)
            if not cov.empty and not args.detail:
                print("\nUnmatched records by table/product/reason:")
                print(cov.drop(columns=["date", "explanation"]).to_string(index=False))
            ovl = pd.concat(ovl_all, ignore_index=True)
            if not ovl.empty:
                print("\nOverlaps (records matched by >1 rule of the same component):")
                print(ovl.drop(columns=["date"]).to_string(index=False))
        if ratio_rows:
            rr = pd.DataFrame(ratio_rows)
            print("\nRough ratios (diagnostic only: no L2 caps, no add-on, no unwind, no derivatives netting; see diagnostics.py):")
            print(rr[["date", "hqla", "outflows", "inflows", "lcr", "asf", "rsf", "nsfr", "stwf", "excluded_matches"]].round(3).to_string(index=False))
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        pd.concat(cov_all, ignore_index=True).to_csv(args.out_dir / "coverage.csv", index=False)
        pd.concat(ovl_all, ignore_index=True).to_csv(args.out_dir / "overlaps.csv", index=False)
        if ratio_rows:
            pd.DataFrame(ratio_rows).to_csv(args.out_dir / "rough_ratios.csv", index=False)
        print(f"reports written to {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="liquidity_ews", description="Liquidity EWS on synthetic FR 2052a data (step 2).")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate synthetic daily FR 2052a snapshots")
    g.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    g.add_argument("--seed", type=int)
    g.add_argument("--days", type=int, help="business days of history (default from config: 250)")
    g.add_argument("--severity", type=float, help="stress severity (0..3; default from config)")
    g.add_argument("--no-stress", action="store_true", help="business as usual throughout")
    g.add_argument("--stress-days", type=int, help="length of the stress window in business days")
    g.add_argument("--out", type=Path, help="output directory (default: synthetic.output_dir)")
    g.add_argument("--overwrite", action="store_true", help="replace existing snapshots")
    g.add_argument("--quiet", action="store_true")
    g.set_defaults(func=cmd_generate)

    v = sub.add_parser("validate", help="validate stored snapshots against the schema and verify manifest hashes")
    _common(v)
    v.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    v.add_argument("--all", action="store_true", help="validate every snapshot")
    v.add_argument("--out", type=Path, help="write all findings to this CSV")
    v.set_defaults(func=cmd_validate)

    c = sub.add_parser("coverage", help="apply the LCR/NSFR/STWF mapping rules; report unmatched records and overlaps")
    _common(c)
    c.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    c.add_argument("--all-dates", action="store_true", help="every snapshot (summary lines and rough ratios only)")
    c.add_argument("--framework", default="all", choices=["all", "LCR", "NSFR", "STWF", "lcr", "nsfr", "stwf"])
    c.add_argument("--detail", action="store_true", help="one row per unmatched record")
    c.add_argument("--out-dir", type=Path, help="write coverage.csv, overlaps.csv, rough_ratios.csv here")
    c.set_defaults(func=cmd_coverage)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ConfigError, storage.StorageError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
