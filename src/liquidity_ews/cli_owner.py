"""CLI commands for the owner decisions on the counsel items: ``limits``, ``baseline-recalibrate`` and ``baseline-use-limit``.

Plain-English summary:
    The command-line (CLI) commands added for the owner's choices on the
    counsel register items Q-064 (a limits layer beside the early-warning
    indicators) and Q-067 (a use limit on the deposit baseline and a routine
    to recalibrate it). Like cli.py, these only read options, call the
    packages and print or write results; no calculation is done here.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews limits --date 2026-12-10``

Registered by :func:`liquidity_ews.cli.build_parser`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import storage
from .config import load_firm_config


def _c():
    """Return the cli module (imported at call time, to avoid a circular import between the two files)."""
    from . import cli

    return cli


# ------------------------------------------------------------------------------------------------ limits
def cmd_limits(args: argparse.Namespace) -> int:
    """``limits``: evaluate the 252.34(g) limits for one date (or every stored EWS date), write the tables and log any breach.

    Why: counsel register Q-064, owner option 2 (Decision D-157). Blank limits
    are reported as PLACEHOLDER, never as within limit.
    """
    from . import limits as LIM
    from .controls.audit import hash_frames
    from .ews import run as R

    c = _c()
    data = c._data_dir(args)
    ls = LIM.load(args.limits)
    audit = c._audit(args, data)
    audit.register_file(ls.path, "limits", ls.version, args.actor, args.reason)
    if args.all:
        wide = R.load_prior_metrics(data / "results" / "ews")
        if wide is None:
            raise RuntimeError("no stored EWS metrics: run `python -m liquidity_ews ews --all` first, or give --date")
        df = LIM.evaluate_history(wide, ls)
        date = str(wide.index.max())
    else:
        date = c._dates(args, data)[0]
        df = LIM.evaluate(LIM.metrics_for_date(data, load_firm_config(args.config), date), ls, date)
    out = Path(args.out_dir) if args.out_dir else data / "results" / "limits" / ("history" if args.all else date)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "limits.csv", index=False)
    LIM.ewi_map(ls).to_csv(out / "limits_ewi_map.csv", index=False)
    run = audit.record_engine_run("limits", date, None, {"limits": ls.sha256}, hash_frames({"limits": df}), actor=args.actor,
                                  details={"limits_version": ls.version, "status_counts": LIM.summary(df), "n_dates": int(df["date"].nunique())})
    recs = LIM.log_breaches(df, audit, ls, run_id=run.get("run_id"), actor=args.actor)
    print(f"limits {ls.version} ({ls.data.get('approval_status')}) on {df['date'].nunique()} date(s) -> {out}; {len(recs)} LIMIT_BREACH audit record(s)")
    last = df[df["date"] == date]
    with pd.option_context("display.width", 220, "display.max_colwidth", 50):
        print(last[["limit_id", "label", "metric_value", "limit_value", "utilization", "headroom", "status", "approval_state"]].to_string(index=False))
    return 0


# ------------------------------------------------------------------------------------------------ deposit baseline
def cmd_baseline_recalibrate(args: argparse.Namespace) -> int:
    """``baseline-recalibrate``: re-run the deposit baseline and backtest on a deposit history and say whether the use limit may be lifted.

    Why: counsel register Q-067, owner option 3 (Decision D-158). The command
    never lifts the limit; it writes a report and an ENGINE_RUN audit record.
    """
    from .controls.audit import sha256_text
    from .forecast import recalibration as RC

    c = _c()
    data = c._data_dir(args)
    stress = args.stress_start
    if args.from_snapshots:
        hist = RC.history_from_snapshots(data)
        man = storage.load_manifest(data)
        st_m = man.get("stress", {}) if isinstance(man, dict) else {}
        stress = stress or (st_m.get("start") if st_m.get("enabled") else None)
        src = data / "deposit_history_synthetic.csv" if args.write_history is None else Path(args.write_history)
        src.parent.mkdir(parents=True, exist_ok=True)
        hist.to_csv(src, index=False)
    elif args.history:
        src = Path(args.history)
    else:
        raise RuntimeError("give --history <csv> (layout: date, segment, balance[, label]) or --from-snapshots")
    panel, label = RC.load_history(src)
    # The held-out mode (owner decision 6b, Decision D-173) estimates on the first days and tests on the rest.
    if args.holdout:
        res = RC.holdout(panel, label, estimation_days=args.estimation_days or RC.HOLDOUT_ESTIMATION_DAYS, stress_start=stress)
        out = Path(args.out_dir) if args.out_dir else data / "results" / "baseline_recalibration" / f"{label.lower()}_holdout"
        RC.write_holdout_report(res, out)
    else:
        res = RC.recalibrate(panel, label, stress_start=stress)
        out = Path(args.out_dir) if args.out_dir else data / "results" / "baseline_recalibration" / label.lower()
        RC.write_report(res, out)
    audit = c._audit(args, data)
    audit.record_engine_run("baseline-recalibrate", res["last_date"], None, {"deposit_history": sha256_text(src.read_bytes())}, sha256_text((out / "recalibration_summary.json").read_bytes()),
                            actor=args.actor, details={"label": label, "history_file": str(src), "band_inflation_before": res["band_inflation_before"],
                                                        "band_inflation_after": res["band_inflation_after"], "passes_after": res["passes_after"],
                                                        "may_lift": res["may_lift"], "mode": res.get("mode", "in-sample"),
                                                        "report": str(out / ("holdout_report.md" if args.holdout else "recalibration_report.md"))})
    print(f"baseline recalibration on {label} history ({res['n_dates']} dates, {res['n_segments']} segments) -> {out}")
    with pd.option_context("display.width", 200):
        tab = res["criteria_held_out"] if args.holdout else res["criteria_after"]
        print(tab[[c for c in ("sample", "horizon", "n_banded", "exceed_below_lower", "coverage", "exceed_rate", "kupiec_pvalue", "passes") if c in tab.columns]].to_string(index=False))
    print(res["conclusion"])
    return 0


def cmd_baseline_use_limit(args: argparse.Namespace) -> int:
    """``baseline-use-limit status|decide``: show the use-limit setting, or record the human decision to keep or lift it.

    Why: Decision D-158. Lifting the limit is a human decision written to the
    audit chain (MODEL_USE_DECISION). LIFT is refused unless a recalibration
    report says the limit may be lifted (criterion met on ACTUAL data); the
    setting in config/thresholds.yaml is then changed by a person.
    """
    from .ews import status as ST, thresholds as TH

    c = _c()
    data = c._data_dir(args)
    audit = c._audit(args, data)
    ul = ST.use_limit_settings(TH.load(args.thresholds).settings)
    last = audit.last("MODEL_USE_DECISION")
    if args.use_limit_cmd == "status":
        print(f"deposit-baseline use limit: {'ENABLED' if ul['enabled'] else 'DISABLED'} (cap {ul['cap']}, corroboration {ul['require_corroboration_for_red']}, "
              f"excluded from CFP-trigger logic {ul['exclude_from_cfp_trigger']}); last decision: "
              + (f"{last['decision']} by {last['actor']} on {last['timestamp_utc']}" if last else "none recorded"))
        if not ul["enabled"] and not (last and last.get("decision") == "LIFT"):
            print("WARNING: the use limit is disabled but no LIFT decision is recorded in the audit chain", file=sys.stderr)
            return 1
        return 0
    rep = json.loads(Path(args.report).read_text()) if args.report else None
    if args.decision == "LIFT" and not (rep and rep.get("may_lift")):
        raise RuntimeError("LIFT refused: give --report with a recalibration_summary.json whose conclusion is MAY BE LIFTED "
                           "(backtest criterion met on ACTUAL deposit data, Decision D-158)")
    if not args.comment:
        raise RuntimeError("--comment is required: say why the use limit is kept or lifted")
    rec = audit.append("MODEL_USE_DECISION", f"deposit-baseline use limit: {args.decision} ({args.comment})"[:500], actor=args.actor, actor_role=args.role,
                       decision=args.decision, comment=args.comment, indicator_id="EWI-09; EWI-11",
                       details={"control": "deposit-baseline use limit (D-158)", "setting_in_force": ul, "report": args.report,
                                "report_conclusion": rep.get("conclusion") if rep else None, "report_label": rep.get("label") if rep else None,
                                "next_step": "set settings.baseline_use_limit.enabled to false in config/thresholds.yaml" if args.decision == "LIFT" else None})
    print(f"MODEL_USE_DECISION {args.decision} recorded (seq {rec['seq']}); the setting in config/thresholds.yaml is unchanged"
          + ("; a person must now set baseline_use_limit.enabled to false" if args.decision == "LIFT" else ""))
    return 0


def cmd_ilst_calibrate_demo(args: argparse.Namespace) -> int:
    """``ilst-calibrate-demo``: fit the ILST deposit run-off curves to the stored history, test them held-out, show before / after.

    Why: owner's choice of 2026-12-17 (Decision D-185): show the calibration
    method working end to end, labeled a demonstration on synthetic data. It
    never changes config/ilst; it writes a side report and an ENGINE_RUN record.
    """
    import datetime as dt

    from .controls.audit import sha256_text
    from .ilst import calibration_demo as CD
    from .report_tables import ROOT

    c = _c()
    data = c._data_dir(args)
    man = storage.load_manifest(data)
    dates = sorted(x["date"] if isinstance(x, dict) else str(x) for x in man["snapshots"])
    as_of = args.date or dates[-1]
    firm = load_firm_config(ROOT / "config" / "firm.yaml")
    out = Path(args.out_dir) if args.out_dir else data / "reports" / "calibration_demo" / as_of
    res = CD.run(data, as_of, firm, [d for d in dates if d <= as_of], out, args.estimation_days or CD.HOLDOUT_ESTIMATION_DAYS)
    (out / "summary.json").write_text(json.dumps(res, indent=1))
    ba = pd.read_csv(out / "before_after.csv")
    print(f"{CD.LABEL.upper()} ({res['dates']} dates; fit on the first {res['estimation_days']}, test on the rest)")
    print(f"held-out test: {res['holdout_failures']} of {res['holdout_checks']} checks FAIL. {res['conclusion']}")
    print(ba.drop(columns=["label"]).round(1).to_string(index=False))
    print(f"written to {out}; config/ilst unchanged")
    audit = c._audit(args, data)
    audit.record_engine_run("ilst-calibrate-demo", as_of, None, {}, sha256_text((out / "summary.json").read_bytes()), actor=args.actor,
                            details={"label": CD.LABEL, "decision_id": "D-185; D-186", "modules": list(CD.MODULES), "holdout_failures": res["holdout_failures"],
                                     "run_date_utc": dt.datetime.now(dt.timezone.utc).date().isoformat()})
    return 0


def add_parsers(sub, common) -> None:
    """Register the owner-decision commands and their options on the main parser (called from cli.build_parser)."""
    lm = sub.add_parser("limits", help="252.34(g) liquidity risk limits (config/limits.yaml): utilization, headroom, breaches; blank = PLACEHOLDER")
    common(lm)
    lm.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    lm.add_argument("--all", action="store_true", help="every date of the stored EWS metric history (results/ews/ews_metrics.csv)")
    lm.add_argument("--limits", type=Path, default=None, help="limit file (default config/limits.yaml)")
    lm.add_argument("--out-dir", type=Path, default=None, help="default <data>/results/limits/<date>")
    lm.set_defaults(func=cmd_limits)

    br = sub.add_parser("baseline-recalibrate", help="re-run the deposit baseline and Kupiec backtest on a deposit history; says whether the use limit may be lifted (never lifts it)")
    common(br)
    br.add_argument("--history", type=Path, default=None, help="deposit history CSV: date, segment, balance[, label SYNTHETIC|ACTUAL]")
    br.add_argument("--from-snapshots", action="store_true", help="build the history from the stored (synthetic) snapshots, labeled SYNTHETIC")
    br.add_argument("--write-history", type=Path, default=None, help="where --from-snapshots writes the history CSV (default <data>/deposit_history_synthetic.csv)")
    br.add_argument("--stress-start", default=None, help="first date of a stress window to leave out of the evaluation sample (default: the manifest's, with --from-snapshots)")
    br.add_argument("--holdout", action="store_true", help="held-out mode (D-173): estimate the band on the first days, backtest only on the rest")
    br.add_argument("--estimation-days", type=int, default=None, help="with --holdout: business days in the estimation window (default 150, RC.HOLDOUT_ESTIMATION_DAYS)")
    br.add_argument("--out-dir", type=Path, default=None, help="default <data>/results/baseline_recalibration/<label>[_holdout]")
    br.set_defaults(func=cmd_baseline_recalibrate)

    cd = sub.add_parser("ilst-calibrate-demo", help="DEMONSTRATION calibration of the ILST deposit run-off curves on the stored (synthetic) history: held-out test and before / after; never changes config (D-185)")
    common(cd)
    cd.add_argument("--date", default=None, help="as-of date of the before / after run (default: the last stored date)")
    cd.add_argument("--estimation-days", type=int, default=None, help="business days in the fitting window (default 150, as D-173)")
    cd.add_argument("--out-dir", type=Path, default=None, help="default <data>/reports/calibration_demo/<date>")
    cd.set_defaults(func=cmd_ilst_calibrate_demo)

    bu = sub.add_parser("baseline-use-limit", help="deposit-baseline use limit: show the setting, or record the human decision to keep or lift it")
    common(bu)
    bu.add_argument("--thresholds", type=Path, default=None, help="threshold set YAML (default config/thresholds.yaml)")
    bus = bu.add_subparsers(dest="use_limit_cmd", required=True)
    bus.add_parser("status", help="setting in force and the last recorded decision")
    bd = bus.add_parser("decide", help="record KEEP or LIFT (LIFT needs a recalibration report that says MAY BE LIFTED)")
    bd.add_argument("--decision", required=True, choices=["KEEP", "LIFT"])
    bd.add_argument("--report", default=None, help="recalibration_summary.json written by baseline-recalibrate")
    bd.add_argument("--comment", default=None)
    bd.add_argument("--role", default=None, help="role of the decision-maker, for example model owner or validator")
    bu.set_defaults(func=cmd_baseline_use_limit)
