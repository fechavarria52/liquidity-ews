"""Step-4 CLI commands: ``ews``, ``explain``, ``review list|decide|approve|cfp-stage|seed``, ``daily-run``.

Plain-English summary:
    The command-line (CLI) commands for the early-warning system, the explanation
    layer, the reviewer workflow and the gated daily run. Like cli.py, these only
    read options, call the packages and print or write results; no calculation is
    done here.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ews --all`` (full history), then
    ``PYTHONPATH=src python -m liquidity_ews daily-run --date 2026-12-10``.

Registered by :func:`liquidity_ews.cli.build_parser`."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

from . import storage
from .report_tables import ROOT
from .config import load_firm_config


def _c():
    """Return the cli module (imported here, at call time, to avoid a circular import between the two files)."""
    from . import cli

    return cli


def _ews_dir(args, data: Path) -> Path:
    """Folder of the stored EWS results (--out-dir, else ``<data>/results/ews``)."""
    return Path(args.out_dir) if getattr(args, "out_dir", None) else data / "results" / "ews"


def _load_ews(d: Path) -> dict:
    """Read the stored EWS tables (status, overall, attribution, metrics, run metadata); error if ``ews`` has not been run."""
    if not (d / "ews_status.csv").exists():
        raise RuntimeError(f"no stored EWS results in {d}: run `python -m liquidity_ews ews --all` first")
    rd = lambda n: pd.read_csv(d / f"{n}.csv", dtype={"date": str, "compare_date": str, "prior_status": str})  # noqa: E731
    st = rd("ews_status")
    for c in ("flagged", "status_changed"):
        st[c] = st[c].astype(str).str.lower().eq("true")
    meta = json.loads((d / "ews_run.json").read_text()) if (d / "ews_run.json").exists() else {}
    from .ews import run as R

    return {"status": st, "overall": rd("ews_overall"), "attribution": rd("ews_attribution"), "wide": R.load_prior_metrics(d), "meta": meta}


# ------------------------------------------------------------------------------------------------ ews
def cmd_ews(args: argparse.Namespace) -> int:
    """``ews``: compute the indicators for one date or all dates, write the tables and log the run in the audit log."""
    from .ews import run as R

    c = _c()
    firm = load_firm_config(args.config)
    data = c._data_dir(args)
    out = _ews_dir(args, data)
    t0 = time.time()
    all_dates = storage.list_dates(data)
    if args.all:
        dates, prior, att = all_dates, None, None
        over = {}
    else:
        d = args.date or all_dates[-1]
        i = all_dates.index(d)
        dates, prior, att = all_dates[max(0, i - 5): i + 1], R.load_prior_metrics(out), [d]
        over = {"_projection_dates": [d]}
    res = R.run_ews(data, firm, dates, args.thresholds, workers=args.workers, manual_path=args.manual_input, prior_metrics=prior, attribute_dates=att,
                    settings_override=over)
    audit = c._audit(args, data)
    rec = R.log_run(res, audit, None, args.actor, args.reason, breach_dates=None if args.all else att)
    if args.all:
        R.write(res, out)
        target = out
    else:
        target = out / dates[-1]
        R.write(res, target)
    ov = res.overall
    print(f"EWS {len(dates)} date(s) in {time.time() - t0:.1f}s -> {target}; threshold set {res.thresholds.version} ({res.thresholds.data.get('calibration_status')}); "
          f"{rec['n_breach_records']} THRESHOLD_BREACH and {rec['n_use_limit_records']} USE_LIMIT_APPLIED audit records")
    if args.all:
        with pd.option_context("display.width", 220, "display.max_colwidth", 60):
            print(res.timeline().query("window != 'full history'")[["indicator_id", "name", "first_amber", "first_red", "first_breach"]].to_string(index=False))
    last = ov.iloc[-1]
    print(f"{last['date']}: overall {last['overall_state']} (tier {last['escalation_tier']}): {last['reasons']}")
    st = res.status[res.status["date"] == last["date"]]
    with pd.option_context("display.width", 220, "display.max_colwidth", 80):
        print(st[st["flagged"]][["indicator_id", "status", "value", "rule_fired", "top_driver"]].to_string(index=False))
    return 0


# ------------------------------------------------------------------------------------------------ explain
def cmd_explain(args: argparse.Namespace) -> int:
    """``explain``: draft explanations for flagged indicators (template by default) with the C3 checks, and log them."""
    from .explain import drafters as D
    from .explain import run as XR

    c = _c()
    data = c._data_dir(args)
    d = _ews_dir(args, data)
    e = _load_ews(d)
    drafter = D.default_drafter(args.drafter, args.model)
    dates = None if args.all else [args.date or e["status"]["date"].max()]
    t0 = time.time()
    ex = XR.run_explanations(e["status"], e["attribution"], e["wide"], e["meta"].get("threshold_set_version", "?"), e["meta"].get("calibration_status", "?"),
                             drafter=drafter, overall=e["overall"], dates=dates)
    n = XR.log(ex, c._audit(args, data), e["meta"].get("run_id"), args.actor)
    p = d / ("explanations.csv" if args.all else f"explanations_{dates[0]}.csv")
    ex.to_csv(p, index=False)
    print(f"{len(ex)} explanation(s) ({drafter.name}) in {time.time() - t0:.1f}s -> {p}; {n} EXPLANATION_DRAFT audit records")
    print(XR.summary(ex).to_string(index=False))
    return 0 if len(ex) == 0 or ex["checks_passed"].all() else 1


# ------------------------------------------------------------------------------------------------ review
def _queue(args, data: Path):
    """Build the review queue from the stored EWS results and explanations; return (queue, workflow module)."""
    from .review import workflow as W

    d = _ews_dir(args, data)
    e = _load_ews(d)
    ex = None
    for p in (d / "explanations.csv",):
        if p.exists():
            ex = pd.read_csv(p, dtype={"date": str})
    q = W.build_queue(e["status"], e["overall"], e["meta"].get("run_id", "unknown"), ex)
    return q, W


def cmd_review(args: argparse.Namespace) -> int:
    """``review list | decide | approve | cfp-stage | seed``: show the queue or record a reviewer action in the audit log."""
    c = _c()
    data = c._data_dir(args)
    audit = c._audit(args, data)
    q, W = _queue(args, data)
    roles = W.load_roles(args.roles)
    if args.review_cmd == "seed":
        from .review import seeds

        # Decision D-177: the scripted decisions are written once only. The IC-01 band change is no longer seeded
        # here: the owner records it himself with ``review ic01-owner-change`` (first line only, D-177).
        recs = seeds.seed(audit, q, roles)
        print(f"{len(recs)} SYNTHETIC review records written; chain {audit.verify_chain()}")
        return 0
    if args.review_cmd == "ic01-owner-change":
        from .forecast.band_calibration import record_owner_change

        rec = record_owner_change(audit, ROOT / "config" / "forecast.yaml", args.owner)
        print(f"IC-01 owner change {'written: seq ' + str(rec['seq']) if rec else 'already in the log: nothing written'}; chain {audit.verify_chain()}")
        return 0
    if args.review_cmd == "list":
        date = args.date or q["date"].max()
        s = W.queue_state(q[q["date"] == date] if date != "all" else q, audit)
        if args.state:
            s = s[s["review_state"] == args.state]
        cols = ["item_id", "date", "indicator_id", "computed_status", "governed_status", "review_state", "last_decision", "approval", "sla_due", "sla_met",
                "requires_2lod_approval", "top_driver"]
        with pd.option_context("display.width", 250, "display.max_colwidth", 50):
            print(s[cols].to_string(index=False) if len(s) else "(no items)")
        if args.out:
            s.to_csv(args.out, index=False)
        return 0
    s = W.queue_state(q[q["item_id"] == args.item], audit)
    if s.empty:
        raise RuntimeError(f"item {args.item} not in the review queue")
    it = s.iloc[0].to_dict()
    if args.review_cmd == "decide":
        text = Path(args.text_file).read_text() if args.text_file else args.text
        r = W.decide(audit, it, args.actor, args.decision, args.comment, roles=roles, new_text=text, reason_code=args.reason_code, justification=args.justification,
                     expiry=args.expiry, governed_status=args.governed_status, escalated_to=args.escalated_to, cfp_stage_recommended=args.cfp_stage_recommended)
        print(f"recorded {r['decision']} (seq {r['seq']}); approval required: {r['details']['requires_approval']}")
    elif args.review_cmd == "approve":
        rs = W.approve(audit, it, args.actor, args.decision, args.comment, roles=roles)
        print("; ".join(f"{r['event_type']} seq {r['seq']}" for r in rs))
    elif args.review_cmd == "cfp-stage":
        r = W.record_cfp_stage(audit, it, args.actor, args.stage, args.comment, roles=roles)
        print(f"recorded CFP stage entered by {args.actor}: {args.stage} (seq {r['seq']})")
    return 0


# ------------------------------------------------------------------------------------------------ daily-run
def cmd_daily_run(args: argparse.Namespace) -> int:
    """``daily-run``: the gated daily pipeline (daily.py); exit code 3 when a gate fails (nothing published)."""
    from . import daily
    from .explain import drafters as D

    c = _c()
    firm = load_firm_config(args.config)
    data = c._data_dir(args)
    t0 = time.time()
    r = daily.daily_run(data, firm, args.date, c._audit(args, data), config_path=args.config, actor=args.actor, drafter=D.default_drafter(args.drafter),
                        thresholds=args.thresholds, out_dir=args.out_dir, workers=args.workers)
    for g in r.gates:
        print(f"  {g.name:<14} {g.status:<18} {g.seconds:6.2f}s  {json.dumps(g.detail, default=str)[:160]}")
    if not r.ok:
        print(f"DAILY RUN STOPPED at gate '{r.failed_gate}' for {r.date}; later gates skipped; nothing published", file=sys.stderr)
        return 3
    ov = r.frames["ews_overall"].iloc[0]
    print(f"daily run {r.date} OK in {time.time() - t0:.1f}s: overall {ov['overall_state']} (tier {ov['escalation_tier']}); "
          f"{len(r.frames.get('review_queue', []))} review item(s); cfp stage declared by the system: none (human decision)")
    return 0


def add_parsers(sub, common) -> None:
    """Register the step-4 commands and their options on the main parser (called from cli.build_parser)."""
    e = sub.add_parser("ews", help="early-warning indicators: status, attribution, overall state / escalation tier")
    common(e)
    e.add_argument("--date", help="YYYY-MM-DD (default: latest); uses the stored history for trends")
    e.add_argument("--all", action="store_true", help="every snapshot (history; no projection, D-105)")
    e.add_argument("--thresholds", type=Path, default=None, help="threshold set YAML (default config/thresholds.yaml)")
    e.add_argument("--manual-input", type=Path, default=None, help="market-indicator CSV (default <data>/inputs/market_indicators.csv)")
    e.add_argument("--workers", type=int, default=None)
    e.add_argument("--out-dir", type=Path, default=None, help="default <data>/results/ews")
    e.set_defaults(func=cmd_ews)

    x = sub.add_parser("explain", help="draft explanations for flagged indicators (template default; Anthropic API optional) with C3 checks")
    common(x)
    x.add_argument("--date")
    x.add_argument("--all", action="store_true")
    x.add_argument("--drafter", choices=["auto", "template", "anthropic"], default="template")
    x.add_argument("--model", default=None, help="Anthropic model id (default claude-opus-5-5)")
    x.add_argument("--out-dir", type=Path, default=None)
    x.set_defaults(func=cmd_explain)

    r = sub.add_parser("review", help="reviewer workflow: queue, decisions, 2nd-line approvals")
    common(r)
    r.add_argument("--roles", type=Path, default=None, help="review role configuration (default config/review.yaml)")
    r.add_argument("--out-dir", type=Path, default=None)
    rs = r.add_subparsers(dest="review_cmd", required=True)
    rl = rs.add_parser("list")
    rl.add_argument("--date", help="as-of date or 'all' (default latest)")
    rl.add_argument("--state", default=None)
    rl.add_argument("--out", type=Path, default=None)
    rd = rs.add_parser("decide")
    rd.add_argument("--item", required=True)
    rd.add_argument("--decision", required=True, choices=["ACKNOWLEDGE", "EDIT_EXPLANATION", "ESCALATE", "OVERRIDE_STATUS", "RERUN_REQUEST"])
    rd.add_argument("--comment", default=None)
    rd.add_argument("--text", default=None)
    rd.add_argument("--text-file", default=None)
    rd.add_argument("--reason-code", default=None)
    rd.add_argument("--justification", default=None)
    rd.add_argument("--expiry", default=None)
    rd.add_argument("--governed-status", default=None)
    rd.add_argument("--escalated-to", default=None)
    rd.add_argument("--cfp-stage-recommended", default=None)
    ra = rs.add_parser("approve")
    ra.add_argument("--item", required=True)
    ra.add_argument("--decision", choices=["APPROVE", "REJECT"], default="APPROVE")
    ra.add_argument("--comment", default=None)
    rc = rs.add_parser("cfp-stage", help="record a CFP stage entered by a CFP_AUTHORITY user (the system never declares one)")
    rc.add_argument("--item", required=True)
    rc.add_argument("--stage", required=True)
    rc.add_argument("--comment", required=True)
    rs.add_parser("seed", help="write the SYNTHETIC example decisions for the stress window (once only, D-177)")
    ro = rs.add_parser("ic01-owner-change", help="log, once, the owner's approval of the IC-01 band widening (first line; 2nd-line sign-off stays open, D-177)")
    ro.add_argument("--owner", required=True, help="the owner's name, as on the Config tab")
    r.set_defaults(func=cmd_review)

    d = sub.add_parser("daily-run", help="gated daily pipeline: input -> reconciliation -> ratios -> forecast -> ILST -> indicators -> limits -> attribution -> explanations -> review queue")
    common(d)
    d.add_argument("--date")
    d.add_argument("--thresholds", type=Path, default=None)
    d.add_argument("--drafter", choices=["auto", "template", "anthropic"], default="template")
    d.add_argument("--workers", type=int, default=None)
    d.add_argument("--out-dir", type=Path, default=None, help="default <data>/results/daily/<date>")
    d.set_defaults(func=cmd_daily_run)
