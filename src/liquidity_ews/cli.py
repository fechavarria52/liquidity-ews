"""Command line interface: ``python -m liquidity_ews generate | validate | coverage | ratios | forecast | backtest``.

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

from . import diagnostics, history, rules, schema, storage, synth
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
            res = rules.evaluate(snap, ctx, fws, supplementary=not args.appendix_only)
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
                      f"unexplained {s['unexplained']} (${s['unexplained_amount']:,.1f}m); "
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


def _results_dir(args: argparse.Namespace, data: Path, *sub: str) -> Path:
    out = args.out_dir if getattr(args, "out_dir", None) else data / "results"
    for s_ in sub:
        out = out / s_
    out.mkdir(parents=True, exist_ok=True)
    return out


def _write(frames: dict[str, pd.DataFrame], out: Path) -> None:
    for name, df in frames.items():
        df.to_csv(out / f"{name}.csv", index=False)


def _git_sha() -> str:
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True, cwd=Path(__file__).parent).stdout.strip()
    except Exception:  # noqa: BLE001 - informational only
        return "unknown"


def cmd_ratios(args: argparse.Namespace) -> int:
    firm = load_firm_config(args.config)
    data = _data_dir(args)
    t0 = time.time()
    if args.all:
        fr = history.run_history(data, firm, workers=args.workers)
        out = _results_dir(args, data)
        history.write_history(fr, out)
        ts = fr["ratios_timeseries"]
        stress = storage.load_manifest(data).get("stress", {})
        print(f"ratios for {len(ts)} dates {ts['date'].iloc[0]} .. {ts['date'].iloc[-1]} in {time.time() - t0:.1f}s -> {out}")
        with pd.option_context("display.width", 200):
            print(history.series_summary(ts, stress.get("start") if stress.get("enabled") else None).round(4).to_string(index=False))
        errs = fr["findings"][fr["findings"]["severity"] == "error"]
        print(f"findings: {fr['findings'].groupby(['framework', 'severity', 'code']).size().to_dict()}")
        unexpl = int(ts["lcr_unexplained_records"].sum() + ts["nsfr_unexplained_records"].sum())
        print(f"unexplained records over all dates: {unexpl}")
        return 1 if (len(errs) or unexpl) else 0
    (d,) = _dates(args, data)
    r = history.compute_date(data, firm, d)
    out = _results_dir(args, data, d)
    _write({**r.lcr.frames(), **r.nsfr.frames(), **r.stwf.frames()}, out)
    ls, ns, ss = r.lcr.summary(), r.nsfr.summary(), r.stwf.summary()
    print(f"{d} ({time.time() - t0:.1f}s) -> {out}")
    print(f"LCR {ls['lcr']:.4f}: HQLA {ls['hqla']:,.1f} (L1 {ls['l1']:,.1f}, L2A {ls['l2a']:,.1f}, L2B {ls['l2b']:,.1f}; caps binding {ls['caps_binding']}, "
          f"unadjusted excess {ls['unadjusted_excess']:,.1f}, adjusted excess {ls['adjusted_excess']:,.1f}); outflows {ls['outflows']:,.1f}; "
          f"inflows {ls['inflows']:,.1f} (capped {ls['inflows_capped']:,.1f}, cap binding {ls['inflow_cap_binding']}); add-on {ls['addon']:,.1f}; "
          f"OAP {ls['oap']:.2f}; TNCO {ls['tnco']:,.1f}")
    print(f"NSFR {ns['nsfr']:.4f}: ASF {ns['asf']:,.1f}; RSF {ns['rsf']:,.1f} = {ns['rsf_adjustment']:.2f} x ({ns['rsf_lines']:,.1f} + derivatives {ns['derivatives_rsf']:,.1f})")
    print(f"wSTWF {ss['wstwf']:,.1f} (unweighted {ss['stwf_unweighted']:,.1f})")
    with pd.option_context("display.width", 200, "display.max_colwidth", 120):
        print(r.lcr.by_category().round(1).to_string(index=False))
        for f in r.lcr.findings + r.nsfr.findings + r.stwf.findings:
            print(f"  [{f.severity}] {f.code}: {f.message}")
    return 1 if any(f.severity == "error" for f in r.lcr.findings + r.nsfr.findings + r.stwf.findings) else 0


def cmd_forecast(args: argparse.Namespace) -> int:
    from .forecast import assumptions as fa, baseline, ladder, projection

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    (d,) = _dates(args, data)
    settings = fa.load_settings(args.settings)
    table = fa.load_assumptions(settings)
    t0 = time.time()
    r = history.compute_date(data, firm, d)
    snap = storage.read_snapshot(data, d)
    f_d = history.firm_for_date(firm, d)
    out = _results_dir(args, data, "forecast", d) if not args.out_dir else _results_dir(args, data)
    lad = ladder.build_ladder(snap, f_d, hqla=r.lcr.hqla["hqla"], horizon=args.ladder_horizon)
    _write(lad, out)
    table.to_csv(out / "assumptions_used.csv", index=False)
    print(f"forecast from {d} (assumptions {settings.raw['assumptions_version']}, internal LCR target {settings.lcr_target:.0%}, NSFR target {settings.nsfr_target:.0%})")
    with pd.option_context("display.width", 200):
        print(lad["ladder_summary"].round(1).to_string(index=False))
    scen = args.scenario or fa.scenarios(table)
    summaries = []
    lsum = [lad["ladder_summary"].assign(scenario="contractual")]
    for sc in scen:
        params = ladder.behavioural_parameters(snap, f_d, sc, settings, table, r.lcr)
        bl = ladder.build_ladder(snap, f_d, hqla=r.lcr.hqla["hqla"], horizon=args.ladder_horizon, params=params, scenario=sc)
        _write({f"{k}_{sc}": v for k, v in bl.items() if k in ("ladder_detail", "ladder", "ladder_summary")}, out)
        lsum.append(bl["ladder_summary"])
        pr = projection.run_projection(snap, f_d, sc, settings, table, horizon=args.horizon, base_lcr=r.lcr, workers=args.workers)
        _write({f"{k}_{sc}": v for k, v in pr.frames().items()}, out)
        summaries.append(pr.summary)
        for f in pr.findings:
            print(f"  [{sc}] [{f.severity}] {f.code}: {f.message}")
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        cols = ["scenario", "horizon", "cumulative_gap", "behavioural_cumulative_gap", "hqla", "gap_plus_hqla", "behavioural_gap_plus_hqla"]
        print(pd.concat(lsum[1:], ignore_index=True)[cols].round(1).to_string(index=False))
    summ = pd.concat(summaries, ignore_index=True)
    summ.to_csv(out / "projection_summary.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(summ.round(4).to_string(index=False))
    panel = baseline.deposit_panel(data, [x for x in storage.list_dates(data) if x <= d])
    b = baseline.run_baseline(panel, horizons=range(1, 31), settings=settings)
    last = b["baseline_forecasts"][b["baseline_forecasts"]["origin_date"] == d]
    last.to_csv(out / "baseline_forecast.csv", index=False)
    b["baseline_monitor"].to_csv(out / "baseline_monitor.csv", index=False)
    flags = b["baseline_monitor"][(b["baseline_monitor"]["date"] == d) & b["baseline_monitor"]["flag"]]
    print(f"deposit baseline: {last['segment'].nunique()} segments; segments flagged on {d} (below 5% band 2 days running): {sorted(flags['segment'])}")
    print(f"outputs in {out} ({time.time() - t0:.1f}s)")
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    from .forecast import assumptions as fa, backtest, baseline

    data = _data_dir(args)
    settings = fa.load_settings(args.settings)
    bt = settings.section("backtest")
    t0 = time.time()
    panel = baseline.deposit_panel(data)
    b = baseline.run_baseline(panel, horizons=bt["horizons"], settings=settings)
    out = _results_dir(args, data, "backtest") if not args.out_dir else _results_dir(args, data)
    man = storage.load_manifest(data)
    sha = {s["date"]: s["snapshot_sha256"] for s in man["snapshots"]}
    v = b["baseline_forecasts"].copy()
    v["assumptions_version"] = settings.raw["assumptions_version"]
    v["code_version"] = _git_sha()
    v["snapshot_sha256"] = v["origin_date"].map(sha)
    store = backtest.store_vintages(v, out / "forecast_vintages.csv")
    v = backtest.attach_realised(store, panel)
    kw = dict(lower_q=float(settings.section("baseline")["lower_q"]), coverage_target=float(bt["coverage_target"]),
              escalate_below=float(bt["coverage_escalate_below"]), escalate_above=float(bt["coverage_escalate_above"]))
    m_all = backtest.metrics(v, **kw).assign(sample="all")
    stress = man.get("stress", {})
    parts = [m_all]
    if stress.get("enabled"):
        parts.append(backtest.metrics(v[v["target_date"] < stress["start"]], **kw).assign(sample="pre-stress"))
        parts.append(backtest.metrics(v[v["target_date"] >= stress["start"]], **kw).assign(sample="stress window"))
    m = pd.concat(parts, ignore_index=True)
    m.to_csv(out / "backtest_metrics.csv", index=False)
    b["baseline_monitor"].to_csv(out / "baseline_monitor.csv", index=False)
    b["baseline_params"].to_csv(out / "baseline_params.csv", index=False)
    print(f"backtest: {len(store)} vintages ({panel.shape[1]} segments x {panel.shape[0]} origins x horizons {bt['horizons']}) in {time.time() - t0:.1f}s -> {out}")
    with pd.option_context("display.width", 250):
        cols = ["sample", "horizon", "n_forecasts", "mape", "bias", "n_banded", "coverage", "exceed_rate", "kupiec_lr", "kupiec_pvalue", "escalate"]
        print(m[m["segment"] == "ALL"][cols].round(4).to_string(index=False))
    mon = b["baseline_monitor"]
    print(f"2-day band flags: {int(mon['flag'].sum())} segment-days; first flag date {mon.loc[mon['flag'], 'date'].min() if mon['flag'].any() else None}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="liquidity_ews", description="Liquidity EWS on synthetic FR 2052a data (steps 2-3).")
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
    c.add_argument("--appendix-only", action="store_true", help="Fed-derived mapping rules only (step-2 view; default adds supplementary_rules.csv)")
    c.set_defaults(func=cmd_coverage)

    r = sub.add_parser("ratios", help="LCR / NSFR / wSTWF for one date (full itemisation) or all dates (time series)")
    _common(r)
    r.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    r.add_argument("--all", action="store_true", help="every snapshot -> tidy time series")
    r.add_argument("--workers", type=int, default=None, help="processes (default: CPU count)")
    r.add_argument("--out-dir", type=Path, help="default: <data>/results")
    r.set_defaults(func=cmd_ratios)

    f = sub.add_parser("forecast", help="contractual ladder, projected LCR/NSFR paths and deposit baseline from one as-of date")
    _common(f)
    f.add_argument("--date", help="YYYY-MM-DD origin (default: latest)")
    f.add_argument("--scenario", action="append", help="scenario(s) of the assumptions table (default: all)")
    f.add_argument("--horizon", type=int, default=None, help="projection horizon in calendar days (default: forecast.yaml, 90)")
    f.add_argument("--ladder-horizon", type=int, default=90, help="cash-flow ladder horizon in calendar days (1..365, default 90)")
    f.add_argument("--settings", type=Path, default=None, help="forecast settings YAML (default: config/forecast.yaml)")
    f.add_argument("--workers", type=int, default=None, help="processes (default: CPU count)")
    f.add_argument("--out-dir", type=Path, help="default: <data>/results/forecast/<date>")
    f.set_defaults(func=cmd_forecast)

    b = sub.add_parser("backtest", help="deposit-baseline vintages for every origin, realised outcomes, MAPE / bias / coverage / Kupiec")
    _common(b)
    b.add_argument("--settings", type=Path, default=None, help="forecast settings YAML (default: config/forecast.yaml)")
    b.add_argument("--out-dir", type=Path, help="default: <data>/results/backtest")
    b.set_defaults(func=cmd_backtest)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ConfigError, storage.StorageError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
