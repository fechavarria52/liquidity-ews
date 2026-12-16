"""Command line interface: ``python -m liquidity_ews generate | validate | coverage | ratios | forecast | backtest``.

Plain-English summary:
    The CLI (command-line interface, the set of commands typed in a terminal) is
    the front door of the system. Each command reads its options, calls the
    engines, prints a short summary, writes result files and returns an exit code
    (a number the operating system receives: 0 means success). This file holds no
    calculation of its own; it wires options to engine functions. Step-4 commands
    (ews, explain, review, daily-run) are in cli_step4.py and the workbook command
    in workbook/cli.py.

How it fits:
    ``python -m liquidity_ews`` runs __main__.py, which calls :func:`main` here.
    argparse (Python's standard library for reading command options) builds the
    parser in :func:`build_parser`; each sub-command points to a ``cmd_*``
    function through ``set_defaults(func=...)``.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews --help`` lists the commands;
    ``PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10`` computes
    one date's LCR, NSFR and wSTWF.

Details:

Further commands: ``ilst | reconcile | validate-model | audit verify|show | override | trace``.

Exit codes: 0 success; 1 validation errors / integrity problems found (incl. a broken
audit chain); 2 usage or configuration error; 3 control failure - publication blocked
(failed reconciliation without an approved override).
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
    """Add the options every command shares: --config, --data, --audit-dir, --actor, --reason."""
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="firm/synthetic YAML (default: %(default)s)")
    p.add_argument("--data", type=Path, default=None, help="data directory (default: synthetic.output_dir of the config)")
    p.add_argument("--audit-dir", type=Path, default=None, help="audit log directory (default: <data>/audit)")
    p.add_argument("--actor", default=None, help="who runs / changes (recorded in the audit log; default $LIQUIDITY_EWS_ACTOR or $USER)")
    p.add_argument("--reason", default=None, help="why (recorded with any assumption / configuration change)")


def _data_dir(args: argparse.Namespace) -> Path:
    """The data folder: --data if given, else synthetic.output_dir from the config file."""
    return args.data if args.data is not None else synth.load_synth_config(args.config).output_dir


def _dates(args: argparse.Namespace, data: Path) -> list[str]:
    """The dates a command runs on: every date with --all, the --date given (checked against the manifest), else the latest."""
    dates = storage.list_dates(data)
    if getattr(args, "all", False) or getattr(args, "all_dates", False):
        return dates
    if args.date:
        if args.date not in dates:
            raise ConfigError(f"date {args.date} not in the manifest ({dates[0]} .. {dates[-1]})")
        return [args.date]
    return [dates[-1]]


def cmd_generate(args: argparse.Namespace) -> int:
    """``generate``: write the synthetic FR 2052a snapshots and manifest (options can override seed, days and stress settings)."""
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
        """Print a progress line every 25 dates and at the end (unless --quiet)."""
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
    """``validate``: re-hash the stored files and run the FR 2052a schema checks; exit 1 if any error or integrity problem."""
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
    """``coverage``: apply the LCR / NSFR / wSTWF mapping rules and report unmatched records and overlaps."""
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
    """The output folder (--out-dir, else ``<data>/results``) plus any sub-folders, created if missing.

    Reading tip: ``*sub`` collects any number of extra arguments into a tuple, for
    example ``_results_dir(args, data, "forecast", "2026-12-10")``.
    """
    out = args.out_dir if getattr(args, "out_dir", None) else data / "results"
    for s_ in sub:
        out = out / s_
    out.mkdir(parents=True, exist_ok=True)
    return out


def _write(frames: dict[str, pd.DataFrame], out: Path) -> None:
    """Write each table as ``<name>.csv`` in ``out``."""
    for name, df in frames.items():
        df.to_csv(out / f"{name}.csv", index=False)


def _git_sha() -> str:
    """The short git commit id of the code (recorded with outputs), or "unknown"."""
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True, cwd=Path(__file__).parent).stdout.strip()
    except Exception:  # noqa: BLE001 - informational only
        return "unknown"


def _audit(args: argparse.Namespace, data: Path):
    """Open the audit log (--audit-dir, else ``<data>/audit``)."""
    from .controls.audit import AuditLog

    return AuditLog(args.audit_dir) if getattr(args, "audit_dir", None) else AuditLog.for_data(data)


def _snapshot_hash(data: Path, d: str) -> str | None:
    """The snapshot hash of date ``d`` from the manifest."""
    return next((s["snapshot_sha256"] for s in storage.load_manifest(data)["snapshots"] if s["date"] == d), None)


def _targets() -> tuple[float, float]:
    """The internal LCR and NSFR targets from config/forecast.yaml."""
    from .forecast import assumptions as fa

    st = fa.load_settings()
    return st.lcr_target, st.nsfr_target


def cmd_ratios(args: argparse.Namespace) -> int:
    """Ratios are PUBLISHED only when the reconciliation control passes (or an approved override is active).

    Exit 3 = publication blocked by a failed reconciliation."""
    import json

    from .controls import governance, reconciliation
    from .controls.audit import hash_frames

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    t0 = time.time()
    audit = _audit(args, data)
    cfg_hashes = governance.register_governed_files(audit, governance.ratio_files(args.config), args.actor, args.reason)
    lcr_t, nsfr_t = _targets()
    if args.all:
        fr = history.run_history(data, firm, workers=args.workers, reconcile=True)
        out = _results_dir(args, data)
        rs = fr["reconciliation_summary"]
        decisions = []
        for row in rs.itertuples(index=False):
            rr = reconciliation.ReconResult(row.date, pd.DataFrame(), int(row.n_checks), int(row.n_failed), float(row.max_abs_variance_usd), False)
            decisions.append(reconciliation.publication_decision(rr, audit))
        dec = pd.DataFrame(decisions)
        rs = rs.merge(dec[["date", "status", "override_log_id"]].rename(columns={"status": "publication"}), on="date")
        rs.to_csv(out / "reconciliation_summary.csv", index=False)
        fr["reconciliation_failures"].to_csv(out / "reconciliation_failures.csv", index=False)
        ts = fr["ratios_timeseries"]
        blocked = rs[rs["publication"] == "BLOCKED"]
        print(f"reconciliation over {len(rs)} dates: {int((rs['status'] == 'PASS').sum())} pass, {int((rs['status'] != 'PASS').sum())} fail; "
              f"max |variance| ${rs['max_abs_variance_usd'].max():.6f} (tolerance $0.01); checks {int(rs['n_checks'].sum()):,}")
        published = {k: v for k, v in fr.items() if not k.startswith("reconciliation")}
        oh = None if len(blocked) else hash_frames(published)
        status = "BLOCKED" if len(blocked) else ("PUBLISHED_UNDER_OVERRIDE" if (rs["publication"] == "PUBLISHED_UNDER_OVERRIDE").any() else "PUBLISHED")
        run = audit.record_engine_run("ratios --all", f"{ts['date'].iloc[0]}..{ts['date'].iloc[-1]}", None, cfg_hashes, oh, actor=args.actor,
                                      firm_category_config=firm.summary(), details={"dates": len(ts), "publication": status, "blocked_dates": list(blocked["date"])})
        audit.append("RECONCILIATION", f"reconciliation of {len(rs)} dates: {int((rs['status'] != 'PASS').sum())} failed", run_id=run["run_id"],
                     computed_status="PASS" if (rs["status"] == "PASS").all() else "FAIL", value=float(rs["max_abs_variance_usd"].max()),
                     thresholds_applied={"tolerance_usd": 0.01}, details={"failed_dates": list(rs.loc[rs["status"] != "PASS", "date"])})
        for row in rs[rs["status"] != "PASS"].itertuples(index=False):
            audit.record_breach("RECONCILIATION", float(row.max_abs_variance_usd), 0.01, f"reconciliation failed on {row.date}: {row.n_failed} checks", row.date, run["run_id"])
        audit.append("PUBLICATION", f"ratio time series {status}", run_id=run["run_id"], computed_status=status, governed_status=status,
                     details={"blocked_dates": list(blocked["date"])})
        for r_ in ts.itertuples(index=False):
            for b in governance.ratio_breaches(r_.date, r_.lcr, r_.nsfr, lcr_t, nsfr_t):
                audit.record_breach(b["indicator_id"], b["value"], b["threshold"], b["rule"], r_.date, run["run_id"], b["severity"])
        if len(blocked):
            (out / "publication_status.json").write_text(json.dumps({"status": "BLOCKED", "blocked_dates": list(blocked["date"])}, indent=1))
            print(f"PUBLICATION BLOCKED: reconciliation failed on {len(blocked)} date(s) without an approved override: {list(blocked['date'])[:10]}; "
                  f"see {out / 'reconciliation_failures.csv'}", file=sys.stderr)
            return 3
        history.write_history(published, out)
        (out / "publication_status.json").write_text(json.dumps({"status": status, "outputs_hash": oh}, indent=1))
        stress = storage.load_manifest(data).get("stress", {})
        print(f"ratios for {len(ts)} dates {ts['date'].iloc[0]} .. {ts['date'].iloc[-1]} in {time.time() - t0:.1f}s -> {out} ({status})")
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
    rc = reconciliation.reconcile_date(data, firm, d, r)
    dec = reconciliation.publication_decision(rc, audit)
    rc.checks.to_csv(out / "reconciliation_checks.csv", index=False)
    (out / "reconciliation_summary.json").write_text(json.dumps(rc.summary(), indent=1))
    (out / "publication_status.json").write_text(json.dumps(dec, indent=1))
    ls, ns, ss = r.lcr.summary(), r.nsfr.summary(), r.stwf.summary()
    frames = {**r.lcr.frames(), **r.nsfr.frames(), **r.stwf.frames()}
    published = dec["status"] != "BLOCKED"
    breaches = governance.ratio_breaches(d, ls["lcr"], ns["nsfr"], lcr_t, nsfr_t)
    governance.log_ratio_run(audit, d, _snapshot_hash(data, d), cfg_hashes, hash_frames(frames) if published else None, rc.summary(), dec, breaches,
                             history.firm_for_date(firm, d).summary(), {"lcr": ls["lcr"], "nsfr": ns["nsfr"], "wstwf": ss["wstwf"]}, args.actor)
    print(f"reconciliation {rc.status}: {rc.n_checks:,} checks, {rc.n_failed} failed, max |variance| ${rc.max_abs_variance_usd:.6f} (tolerance $0.01) -> {dec['status']}")
    if not published:
        print(f"PUBLICATION BLOCKED for {d}: reconciliation failed and no approved override (target {reconciliation.override_target(d)}); "
              f"ratios not written; see {out / 'reconciliation_checks.csv'}", file=sys.stderr)
        return 3
    _write(frames, out)
    print(f"{d} ({time.time() - t0:.1f}s) -> {out}")
    print(f"LCR {ls['lcr']:.4f}: HQLA {ls['hqla']:,.1f} (L1 {ls['l1']:,.1f}, L2A {ls['l2a']:,.1f}, L2B {ls['l2b']:,.1f}; caps binding {ls['caps_binding']}, "
          f"unadjusted excess {ls['unadjusted_excess']:,.1f}, adjusted excess {ls['adjusted_excess']:,.1f}); outflows {ls['outflows']:,.1f}; "
          f"inflows {ls['inflows']:,.1f} (capped {ls['inflows_capped']:,.1f}, cap binding {ls['inflow_cap_binding']}); add-on {ls['addon']:,.1f}; "
          f"OAP {ls['oap']:.2f}; TNCO {ls['tnco']:,.1f}")
    print(f"NSFR {ns['nsfr']:.4f}: ASF {ns['asf']:,.1f}; RSF {ns['rsf']:,.1f} = {ns['rsf_adjustment']:.2f} x ({ns['rsf_lines']:,.1f} + derivatives {ns['derivatives_rsf']:,.1f})")
    print(f"wSTWF {ss['wstwf']:,.1f} (unweighted {ss['stwf_unweighted']:,.1f})")
    for b in breaches:
        print(f"  BREACH logged: {b['rule']}")
    with pd.option_context("display.width", 200, "display.max_colwidth", 120):
        print(r.lcr.by_category().round(1).to_string(index=False))
        for f in r.lcr.findings + r.nsfr.findings + r.stwf.findings:
            print(f"  [{f.severity}] {f.code}: {f.message}")
    return 1 if any(f.severity == "error" for f in r.lcr.findings + r.nsfr.findings + r.stwf.findings) else 0


def cmd_reconcile(args: argparse.Namespace) -> int:
    """Reconcile 2052a schedules vs LCR / NSFR / ladder for one or all dates (exit 3 when any date fails)."""
    import json

    from .controls import reconciliation

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    t0 = time.time()
    audit = _audit(args, data)
    out = _results_dir(args, data, "reconciliation")
    dates = _dates(args, data)
    if len(dates) == 1 and not args.all:
        rc = reconciliation.reconcile_date(data, firm, dates[0], detail=args.detail)
        rc.checks.to_csv(out / f"reconciliation_checks_{dates[0]}.csv", index=False)
        summ = pd.DataFrame([{k: v for k, v in rc.summary().items() if k != "by_level"} | {"by_level": json.dumps(rc.summary()["by_level"])}])
        fails = rc.checks[rc.checks["status"] == "FAIL"]
        print(json.dumps(rc.summary(), indent=1))
    else:
        fr = history.run_history(data, firm, dates, workers=args.workers, reconcile=True)
        summ, fails = fr["reconciliation_summary"], fr["reconciliation_failures"]
    summ.to_csv(out / "reconciliation_summary.csv", index=False)
    fails.to_csv(out / "reconciliation_failures.csv", index=False)
    n_fail = int((summ["status"] != "PASS").sum())
    run = audit.record_engine_run("reconcile", f"{dates[0]}..{dates[-1]}", _snapshot_hash(data, dates[0]) if len(dates) == 1 else None, {}, None, actor=args.actor,
                                  details={"dates": len(dates)})
    audit.append("RECONCILIATION", f"reconciliation of {len(dates)} date(s): {n_fail} failed", run_id=run["run_id"], computed_status="PASS" if n_fail == 0 else "FAIL",
                 value=float(summ["max_abs_variance_usd"].max()), thresholds_applied={"tolerance_usd": 0.01},
                 details={"failed_dates": list(summ.loc[summ["status"] != "PASS", "date"]), "n_checks": int(summ["n_checks"].sum())})
    for row in summ[summ["status"] != "PASS"].itertuples(index=False):
        audit.record_breach("RECONCILIATION", float(row.max_abs_variance_usd), 0.01, f"reconciliation failed on {row.date}: {row.n_failed} checks", row.date, run["run_id"])
    print(f"reconciliation of {len(dates)} date(s) in {time.time() - t0:.1f}s: {len(dates) - n_fail} pass, {n_fail} fail; checks {int(summ['n_checks'].sum()):,}; "
          f"max |variance| ${summ['max_abs_variance_usd'].max():.6f} (tolerance $0.01) -> {out}")
    return 3 if n_fail else 0


def cmd_forecast(args: argparse.Namespace) -> int:
    """``forecast``: contractual ladder, projected LCR / NSFR paths per scenario and the deposit baseline from one as-of date."""
    from .forecast import assumptions as fa, baseline, ladder, projection

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    (d,) = _dates(args, data)
    settings = fa.load_settings(args.settings)
    table = fa.load_assumptions(settings)
    t0 = time.time()
    audit = _audit(args, data)
    from .controls import governance

    gov = governance.register_governed_files(audit, [(settings.assumptions_path, "behavioural_assumptions", settings.raw["assumptions_version"]),
                                                     (Path(args.settings) if args.settings else fa.DEFAULT_SETTINGS, "forecast_settings", settings.raw["assumptions_version"])],
                                             args.actor, args.reason)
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
    from .controls.audit import hash_frames

    audit.record_engine_run("forecast", d, _snapshot_hash(data, d), gov, hash_frames({"projection_summary": summ, "ladder_summary": lad["ladder_summary"]}),
                            assumptions_version=settings.raw["assumptions_version"], firm_category_config=f_d.summary(), actor=args.actor,
                            details={"scenarios": list(scen), "horizon": args.horizon})
    print(f"outputs in {out} ({time.time() - t0:.1f}s)")
    return 0


def cmd_backtest(args: argparse.Namespace) -> int:
    """``backtest``: deposit-baseline forecasts for every origin date against realised balances (MAPE, bias, coverage, Kupiec)."""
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
    if getattr(args, "compare_bands", False) and stress.get("enabled"):
        from .forecast import band_calibration as bc

        cmp_ = bc.comparison(panel, settings, stress["start"])
        cmp_.to_csv(out / "band_comparison.csv", index=False)
        print("band widening (interim compensating control IC-01), before / after:")
        print(cmp_[cmp_["sample"] != "all"][["parameterisation", "sample", "horizon", "coverage", "exceed_rate", "kupiec_pvalue", "median_rel_band_width_pre_stress"]].round(4).to_string(index=False))
    mon = b["baseline_monitor"]
    print(f"2-day band flags: {int(mon['flag'].sum())} segment-days; first flag date {mon.loc[mon['flag'], 'date'].min() if mon['flag'].any() else None}")
    from .controls.audit import hash_frames

    _audit(args, data).record_engine_run("backtest", storage.list_dates(data)[-1], None, {}, hash_frames({"backtest_metrics": m}),
                                         assumptions_version=settings.raw["assumptions_version"], actor=args.actor)
    return 0


def cmd_ilst(args: argparse.Namespace) -> int:
    """Internal liquidity stress test (Reg YY 252.35 / 252.157): scenarios x PRE / POST actions, buffer, reverse stress."""
    from .ilst import schema as ischema
    from .ilst.engine import POST, PRE
    from .ilst.run import ILLUSTRATIVE_NOTE, log_run, run_ilst

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    (d,) = _dates(args, data)
    cfg = ischema.load_config(args.ilst_settings)
    layers = {"pre": (PRE,), "post": (POST,), "both": (PRE, POST)}[args.actions]
    t0 = time.time()
    snap = storage.read_snapshot(data, d)
    res = run_ilst(snap, history.firm_for_date(firm, d), cfg, args.scenario, layers, reverse=args.reverse_stress, detail=True, as_of=d,
                   snapshot_hash=_snapshot_hash(data, d), target_days=args.target_days, data_dir=data)
    out = _results_dir(args, data, "ilst", d) if not args.out_dir else _results_dir(args, data)
    frames = res.frames()
    if args.horizon:
        hz = {k: v for k, v in cfg.settings.data["horizons"].items() if k in args.horizon}
        frames["ilst_waterfall"] = frames["ilst_waterfall"][frames["ilst_waterfall"]["horizon"].isin(list(hz))]
    _write(frames, out)
    audit = _audit(args, data)
    log_run(res, audit, args.actor, args.reason)
    print(f"ILST {d} ({res.regime}; config {cfg.settings.version}, hash {cfg.config_hash()[:12]}) in {time.time() - t0:.1f}s -> {out}")
    print(f"NOTE: {ILLUSTRATIVE_NOTE}")
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(res.headline().round(1).to_string(index=False))
        b = res.buffer
        print(f"Reg YY buffer: binding scenario {b['binding_scenario']}: need {b['need']:,.1f}, buffer {b['buffer']:,.1f}, {b['status'].lower()} {b['surplus']:,.1f}")
        wf = frames["ilst_waterfall"]
        w = wf[wf["through_day"] == 30]
        rank = {"stock": 0, "contractual": 1, "behavioural": 2, "monetisation": 3, "management_action": 4, "result": 5}
        key = w.assign(r=w["line_type"].map(rank)).groupby("line").agg(r=("r", "min"), o=("order", "min")).sort_values(["r", "o"])
        w30 = w.pivot_table(index="line", columns=["scenario", "layer"], values="amount_usd", sort=False).reindex(key.index)
        print("30-day waterfall (USD mn; blank = line not in that layer):")
        print(w30.round(0).to_string(na_rep=""))
        if res.reverse is not None:
            print("Reverse stress (multiplier on behavioural shocks):")
            print(res.reverse[["scenario", "layer", "target", "multiplier_label", "status", "driver", "detail"]].to_string(index=False))
    for f in res.findings:
        if f.severity != "info":
            print(f"  [{f.severity}] {f.code}: {f.message}")
    for b_ in res.breaches:
        print(f"  BREACH logged: {b_['indicator_id']}: {b_['rule']}")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    """``audit verify`` recomputes every hash in the chain (exit 1 if broken); ``audit show`` lists records."""
    import json

    data = _data_dir(args)
    audit = _audit(args, data)
    if args.audit_cmd == "verify":
        v = audit.verify_chain()
        print(f"audit log {audit.path}: {v}")
        for p_ in v.problems:
            print(f"  {p_}")
        return 0 if v.ok else 1
    recs = audit.records()
    if args.event_type:
        recs = [r for r in recs if r["event_type"] == args.event_type]
    recs = recs[-args.last:] if args.last else recs
    for r in recs:
        if args.json:
            print(json.dumps(r, sort_keys=True))
        else:
            extra = r.get("indicator_id") or r.get("override_target") or (r.get("details") or {}).get("engine") or ""
            print(f"#{r['seq']:>5} {r['timestamp_utc'][:19]} {r['event_type']:<22} {r['actor'] or '':<12} {extra:<32} {r['summary']}  [{r['record_hash'][:12]}]")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    """Lineage: reported number -> rule ids -> snapshot record ids (+ file hashes)."""
    import json

    from .controls import lineage

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    d = _dates(args, data)[0]
    t = lineage.trace(data, firm, d, args.metric, raw_rows=args.raw)
    s = t.summary()
    print(json.dumps(s, indent=1, default=str))
    show = t.by_rule.sort_values(t.by_rule.columns[-1], key=lambda x: x.abs(), ascending=False)
    print(show.head(args.top).to_string(index=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        t.records.to_csv(args.out, index=False)
        print(f"{len(t.records)} records -> {args.out}")
    else:
        print(t.records.head(args.top).to_string(index=False))
    return 0


def cmd_validate_model(args: argparse.Namespace) -> int:
    """2LoD Model Validation Summary Report (Markdown + CSV + JSON) under data/reports/validation/<date>/."""
    from .controls.audit import hash_frames
    from .validation import report as VR

    firm = load_firm_config(args.config)
    data = _data_dir(args)
    d = _dates(args, data)[0]
    t0 = time.time()
    rep = VR.run_validation(data, firm, d, args.ilst_settings, stability_step=args.stability_step, workers=args.workers, validator=args.validator or "")
    out = args.out_dir if args.out_dir else data / "reports" / "validation" / d
    paths = VR.write_report(rep, out)
    audit = _audit(args, data)
    s = rep["summary"]
    audit.append("VALIDATION_RUN", f"model validation report for {d}: {s['passed']} pass, {s['failed']} fail; findings {s['findings_by_severity']}",
                 as_of_date=d, snapshot_hash=rep["snapshot_sha256"], code_version=rep["code_version"], config_hashes={"ilst": rep["ilst_config_hash"]},
                 outputs_hash=hash_frames({k: rep[k] for k in ("checks", "sensitivities", "findings")}), actor=args.actor,
                 computed_status="FAIL" if s["failed"] else "PASS", details={"report": str(paths[-2]), "summary": s})
    print(f"validation for {d} in {time.time() - t0:.1f}s: {s['checks']} checks, {s['passed']} pass, {s['failed']} fail, {s['info']} info; "
          f"findings {s['findings_by_severity']} -> {out}")
    sens = rep["sensitivities"]
    print(sens[["sensitivity", "d_lcr", "d_nsfr", "d_buffer_surplus_binding", "direction_ok"]].to_string(index=False))
    return 0


def cmd_override(args: argparse.Namespace) -> int:
    """``override add | revoke | list``: manual overrides under maker-checker; computed values are never changed."""
    data = _data_dir(args)
    audit = _audit(args, data)
    if args.override_cmd == "add":
        r = audit.record_override(args.target, args.computed_value, args.governed_value, args.reason_code, args.justification, args.expiry,
                                  args.actor or "unknown", args.approver, args.as_of)
        print(f"override recorded #{r['seq']} {r['log_id']} on {args.target} (expires {args.expiry}, approver {args.approver})")
    elif args.override_cmd == "revoke":
        r = audit.revoke_override(args.target, args.actor or "unknown", args.comment)
        print(f"override on {args.target} revoked (#{r['seq']})")
    else:
        for r in audit.records():
            if r["event_type"] in ("OVERRIDE", "OVERRIDE_REVOKED"):
                print(f"#{r['seq']} {r['event_type']} {r['override_target']} computed={r['value']} governed={r['governed_value']} "
                      f"reason={r['reason_code']} expiry={r['override_expiry']} by={r['actor']} approver={r['approver_id']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the full command parser: every sub-command, its options and the function it runs."""
    p = argparse.ArgumentParser(prog="liquidity_ews", description="Liquidity EWS on synthetic FR 2052a data (steps 2-4).")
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
    b.add_argument("--compare-bands", action="store_true", help="also write band_comparison.csv: before (band_inflation 1.0) / after (configured) coverage and Kupiec")
    b.set_defaults(func=cmd_backtest)
    i = sub.add_parser("ilst", help="internal liquidity stress test (Reg YY): survival horizon, waterfall, buffer, reverse stress, PRE/POST actions")
    _common(i)
    i.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    i.add_argument("--scenario", action="append", help="scenario id(s) (default: all configured)")
    i.add_argument("--horizon", action="append", choices=["overnight", "30-day", "90-day", "1-year"], help="restrict the waterfall output to these horizons")
    i.add_argument("--actions", choices=["pre", "post", "both"], default="both", help="PRE and/or POST management actions (default both)")
    i.add_argument("--reverse-stress", action="store_true", help="solve the breaking-point multipliers")
    i.add_argument("--target-days", type=int, default=None, help="survival target for reverse stress (default: settings, 30)")
    i.add_argument("--ilst-settings", type=Path, default=None, help="ILST settings YAML (default config/ilst/settings.yaml)")
    i.add_argument("--out-dir", type=Path, help="default: <data>/results/ilst/<date>")
    i.set_defaults(func=cmd_ilst)

    rc = sub.add_parser("reconcile", help="reconcile FR 2052a schedules vs LCR / NSFR / ladder (independent Decimal path, $0.01 tolerance)")
    _common(rc)
    rc.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    rc.add_argument("--all", action="store_true", help="every snapshot")
    rc.add_argument("--detail", action="store_true", help="keep passing record-level checks in the output (single date)")
    rc.add_argument("--workers", type=int, default=None)
    rc.add_argument("--out-dir", type=Path, help="default: <data>/results/reconciliation")
    rc.set_defaults(func=cmd_reconcile)

    tr = sub.add_parser("trace", help="lineage: from a reported number to rule ids and snapshot record ids")
    _common(tr)
    tr.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    tr.add_argument("--metric", required=True, help="lcr.hqla | lcr.outflows | lcr.inflows | lcr.line:<id> | lcr.paragraph:<cite> | nsfr.asf | nsfr.rsf | "
                    "nsfr.rule:<id> | nsfr.derivatives | ilst:<SCENARIO>[:<module>[:<days>]]")
    tr.add_argument("--raw", action="store_true", help="attach the raw CSV fields of each record")
    tr.add_argument("--top", type=int, default=20)
    tr.add_argument("--out", type=Path, default=None, help="write all records to this CSV")
    tr.set_defaults(func=cmd_trace)

    v = sub.add_parser("validate-model", help="2LoD independent challenge: sensitivities, benchmarks, outcomes, stability -> Model Validation Summary Report")
    _common(v)
    v.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    v.add_argument("--ilst-settings", type=Path, default=None)
    v.add_argument("--stability-step", type=int, default=5, help="sample every n-th date for the stability series (default 5)")
    v.add_argument("--workers", type=int, default=None)
    v.add_argument("--validator", default=None, help="validator name pre-filled in the sign-off block (default blank)")
    v.add_argument("--out-dir", type=Path, help="default: <data>/reports/validation/<date>")
    v.set_defaults(func=cmd_validate_model)

    a = sub.add_parser("audit", help="audit log: verify the hash chain or show records")
    _common(a)
    asub = a.add_subparsers(dest="audit_cmd", required=True)
    asub.add_parser("verify", help="recompute every hash; detect edits, deletions, reordering")
    sh = asub.add_parser("show", help="list records")
    sh.add_argument("--last", type=int, default=20)
    sh.add_argument("--event-type", default=None)
    sh.add_argument("--json", action="store_true")
    a.set_defaults(func=cmd_audit)

    o = sub.add_parser("override", help="manual overrides (maker-checker; computed values are never changed)")
    _common(o)
    osub = o.add_subparsers(dest="override_cmd", required=True)
    oa = osub.add_parser("add")
    oa.add_argument("--target", required=True, help="e.g. RECONCILIATION:2026-12-10")
    oa.add_argument("--computed-value", required=True)
    oa.add_argument("--governed-value", required=True)
    oa.add_argument("--reason-code", required=True, choices=["DATA_ERROR", "TIMING_ONE_OFF", "KNOWN_EVENT", "THRESHOLD_CALIBRATION", "OTHER"])
    oa.add_argument("--justification", required=True)
    oa.add_argument("--expiry", required=True, help="YYYY-MM-DD")
    oa.add_argument("--approver", required=True, help="2nd-line approver (must differ from --actor)")
    oa.add_argument("--as-of", default=None)
    orv = osub.add_parser("revoke")
    orv.add_argument("--target", required=True)
    orv.add_argument("--comment", required=True)
    osub.add_parser("list")
    o.set_defaults(func=cmd_override)

    from . import cli_step4

    cli_step4.add_parsers(sub, _common)
    # Owner decisions on the counsel items (limits, deposit-baseline use limit; Decisions D-157, D-158).
    from . import cli_owner

    cli_owner.add_parsers(sub, _common)
    from .workbook import cli as workbook_cli

    workbook_cli.add_parser(sub, _common)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line, run the chosen command and return its exit code (2 for a usage or configuration error).

    Reading tip: ``try: ... except (A, B) as exc:`` runs the command and, if one of
    the listed errors happens, prints it and returns 2 instead of crashing.
    """
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ConfigError, storage.StorageError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
