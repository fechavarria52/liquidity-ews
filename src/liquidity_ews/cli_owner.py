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
        print(last[["limit_id", "label", "metric_value", "limit_value", "utilisation", "headroom", "status", "approval_state"]].to_string(index=False))
    return 0


def add_parsers(sub, common) -> None:
    """Register the owner-decision commands and their options on the main parser (called from cli.build_parser)."""
    lm = sub.add_parser("limits", help="252.34(g) liquidity risk limits (config/limits.yaml): utilisation, headroom, breaches; blank = PLACEHOLDER")
    common(lm)
    lm.add_argument("--date", help="YYYY-MM-DD (default: latest)")
    lm.add_argument("--all", action="store_true", help="every date of the stored EWS metric history (results/ews/ews_metrics.csv)")
    lm.add_argument("--limits", type=Path, default=None, help="limit file (default config/limits.yaml)")
    lm.add_argument("--out-dir", type=Path, default=None, help="default <data>/results/limits/<date>")
    lm.set_defaults(func=cmd_limits)
