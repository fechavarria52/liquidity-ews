"""Daily run orchestration with gates (step 4): input gate -> reconciliation -> ratios -> forecast -> ILST ->
indicators -> attribution -> explanations -> review queue. The run stops at the first failed gate (later
gates are SKIPPED, nothing after the failed gate is published) and the gate report is written to the audit
log either way.

The EWS indicator step recomputes the engines it needs inside :func:`liquidity_ews.ews.run.run_ews` (for the
as-of date and the five previous business days that attribution compares against); the forecast and ILST
gates run the engines once on their own so that a failure stops the run with a named gate. Trend indicators
use the stored EWS history (``<data>/results/ews/ews_metrics.csv``) for earlier dates when it exists."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from . import history, schema, storage
from .config import FirmConfig
from .controls.audit import AuditLog

GATES = ("input", "reconciliation", "ratios", "forecast", "ilst", "indicators", "attribution", "explanations", "review_queue")


@dataclass
class Gate:
    name: str
    status: str  # PASS | FAIL | SKIPPED | PASS_WITH_FALLBACK
    detail: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0


@dataclass
class DailyRunResult:
    date: str
    gates: list[Gate]
    frames: dict[str, pd.DataFrame]
    run_id: str | None = None

    @property
    def ok(self) -> bool:
        return all(g.status in ("PASS", "PASS_WITH_FALLBACK") for g in self.gates)

    @property
    def failed_gate(self) -> str | None:
        return next((g.name for g in self.gates if g.status == "FAIL"), None)

    def report(self) -> dict[str, Any]:
        return {"date": self.date, "ok": self.ok, "failed_gate": self.failed_gate, "run_id": self.run_id, "gates": [asdict(g) for g in self.gates]}


def _check_attribution(status: pd.DataFrame, att: pd.DataFrame, date: str, tol: float = 1e-6) -> dict[str, Any]:
    """Every flagged / changed indicator at ``date`` has an attribution whose contributions (+ residual) sum to the change."""
    tgt = status[(status["date"] == date) & (status["flagged"] | status["status_changed"]) & status["attribution_ref"].notna()]
    bad = []
    for (ind, lag, dim), g in att[att["date"] == date].groupby(["indicator_id", "lag", "dimension"]):
        if dim == "residual":
            continue
        res = att[(att["date"] == date) & (att["indicator_id"] == ind) & (att["lag"] == lag) & (att["group"] == "(residual)")]
        total = float(g["total_change"].iloc[0])
        s = float(g["contribution"].sum()) + (float(res["contribution"].sum()) if dim not in set(res["dimension"]) else 0.0)
        if abs(s - total) > tol * max(1.0, abs(total)):
            bad.append({"indicator_id": ind, "lag": int(lag), "dimension": dim, "sum": s, "total_change": total})
    missing = sorted(set(tgt["indicator_id"]) - set(att.loc[att["date"] == date, "indicator_id"]))
    return {"n_attributed": int(att.loc[att["date"] == date, "indicator_id"].nunique()), "not_additive": bad[:10], "missing": missing}


def daily_run(data: Path, firm: FirmConfig, date: str | None, audit: AuditLog, *, config_path: Path | None = None, actor: str | None = None,
              drafter: Any = None, thresholds: Any = None, history_dir: Path | None = None, out_dir: Path | None = None, workers: int | None = None,
              hooks: dict[str, Callable[..., None]] | None = None) -> DailyRunResult:
    """Run the daily pipeline for ``date`` (default: latest snapshot). ``hooks`` (tests) may inject a failure before a gate."""
    from .controls import governance, reconciliation
    from .controls.audit import hash_frames

    data = Path(data)
    dates = storage.list_dates(data)
    date = date or dates[-1]
    gates: list[Gate] = []
    frames: dict[str, pd.DataFrame] = {}
    ctx: dict[str, Any] = {}
    out_dir = Path(out_dir) if out_dir else data / "results" / "daily" / date
    history_dir = Path(history_dir) if history_dir else data / "results" / "ews"

    def g_input():
        if date not in dates:
            return "FAIL", {"error": f"date {date} not in the manifest"}
        probs = [p for p in storage.verify(data) if p.startswith(date)]
        raw = storage.read_raw_snapshot(data, date)
        errs = [f.to_dict() for f in schema.validate_snapshot(raw, config=history.firm_for_date(firm, date)) if f.severity == "error"]
        ctx["snapshot_hash"] = next((s["snapshot_sha256"] for s in storage.load_manifest(data)["snapshots"] if s["date"] == date), None)
        return ("FAIL" if probs or errs else "PASS"), {"integrity_problems": probs[:20], "schema_errors": len(errs), "snapshot_hash": ctx["snapshot_hash"]}

    def g_recon():
        rc = reconciliation.reconcile_date(data, firm, date)
        dec = reconciliation.publication_decision(rc, audit)
        ctx["recon"], ctx["decision"] = rc, dec
        return ("FAIL" if dec["status"] == "BLOCKED" else "PASS"), {**{k: v for k, v in rc.summary().items() if k != "by_level"}, "publication": dec["status"]}

    def g_ratios():
        r = history.compute_date(data, firm, date)
        ctx["ratios"] = r
        errs = [f for f in r.lcr.findings + r.nsfr.findings + r.stwf.findings if f.severity == "error"]
        ls, ns = r.lcr.summary(), r.nsfr.summary()
        cfg_hashes = governance.register_governed_files(audit, governance.ratio_files(config_path), actor) if config_path else {}
        from .forecast import assumptions as fa

        st = fa.load_settings()
        breaches = governance.ratio_breaches(date, ls["lcr"], ns["nsfr"], st.lcr_target, st.nsfr_target)
        fr = {**r.lcr.frames(), **r.nsfr.frames(), **r.stwf.frames()}
        governance.log_ratio_run(audit, date, ctx.get("snapshot_hash"), cfg_hashes, hash_frames(fr), ctx["recon"].summary(), ctx["decision"], breaches,
                                 history.firm_for_date(firm, date).summary(), {"lcr": ls["lcr"], "nsfr": ns["nsfr"], "wstwf": r.stwf.summary()["wstwf"]}, actor)
        return ("FAIL" if errs else "PASS"), {"lcr": ls["lcr"], "nsfr": ns["nsfr"], "errors": [f.code for f in errs]}

    def g_forecast():
        from .ews import metrics as EM

        snap = storage.read_snapshot(data, date)
        th = _thresholds(thresholds)
        days = list((th.settings.get("projection") or {}).get("days", [30]))
        pm = EM.project_min(snap, history.firm_for_date(firm, date), ctx["ratios"].lcr, days, str((th.settings.get("projection") or {}).get("scenario", "BAU")), as_of=date)
        ctx["projection"] = pm
        return ("FAIL" if not pm else "PASS"), {"scenario": (th.settings.get("projection") or {}).get("scenario", "BAU"), "days": days, **(pm or {})}

    def g_ilst():
        from .ilst import schema as IS
        from .ilst.engine import PRE
        from .ilst.run import log_run, run_ilst

        res = run_ilst(storage.read_snapshot(data, date), history.firm_for_date(firm, date), IS.load_config(), layers=(PRE,), detail=False, as_of=date)
        log_run(res, audit, actor)
        b = res.buffer
        return "PASS", {"binding_scenario": b.get("binding_scenario") if isinstance(b, dict) else None,
                        "buffer_surplus_usd": float(b.get("surplus")) if isinstance(b, dict) and b.get("surplus") is not None else None}

    def g_indicators():
        from .ews import run as R

        i = dates.index(date)
        win = dates[max(0, i - 5): i + 1]
        prior = R.load_prior_metrics(history_dir)
        th = _thresholds(thresholds)
        res = R.run_ews(data, firm, win, th, workers=workers, prior_metrics=prior, attribute_dates=[date], settings_override={"_projection_dates": [date]})
        ctx["ews"] = res
        st = res.status[res.status["date"] == date]
        frames["ews_status"] = st.reset_index(drop=True)
        frames["ews_overall"] = res.overall[res.overall["date"] == date].reset_index(drop=True)
        frames["ews_metrics"] = res.metrics_long().query("date == @date").reset_index(drop=True)
        R.log_run(res, audit, {date: ctx.get("snapshot_hash")}, actor, breach_dates=[date])
        o = frames["ews_overall"].iloc[0]
        return "PASS", {"overall_state": o["overall_state"], "escalation_tier": int(o["escalation_tier"]), "n_flagged": int(st["flagged"].sum()),
                        "history_available": prior is not None, "run_id": res.run_id}

    def g_attr():
        res = ctx["ews"]
        frames["ews_attribution"] = res.attribution[res.attribution["date"] == date].reset_index(drop=True)
        chk = _check_attribution(res.status, res.attribution, date)
        return ("FAIL" if chk["not_additive"] or chk["missing"] else "PASS"), chk

    def g_expl():
        from .explain import run as XR

        res = ctx["ews"]
        ex = XR.run_explanations(res.status, res.attribution, res.wide, res.thresholds.version, str(res.thresholds.data.get("calibration_status")),
                                 drafter=drafter, overall=res.overall, dates=[date])
        XR.log(ex, audit, res.run_id, actor)
        frames["explanations"] = ex
        n_unav = int((ex["explanation_state"] != "DRAFTED").sum()) if len(ex) else 0
        return ("PASS_WITH_FALLBACK" if n_unav else "PASS"), {"n": len(ex), "n_unavailable": n_unav, "c3": XR.summary(ex).to_dict("records")}

    def g_queue():
        from .review import workflow as RW

        res = ctx["ews"]
        q = RW.build_queue(res.status, res.overall, res.run_id, frames.get("explanations"), dates=[date])
        frames["review_queue"] = RW.queue_state(q, audit) if len(q) else q
        return "PASS", {"n_items": len(q), "requires_2lod": int(q["requires_2lod_approval"].sum()) if len(q) else 0}

    steps = dict(zip(GATES, (g_input, g_recon, g_ratios, g_forecast, g_ilst, g_indicators, g_attr, g_expl, g_queue)))
    failed = False
    for name, fn in steps.items():
        if failed:
            gates.append(Gate(name, "SKIPPED"))
            continue
        t0 = time.time()
        try:
            if hooks and name in hooks:
                hooks[name](ctx)
            stt, det = fn()
        except Exception as e:  # noqa: BLE001 - a crashed gate is a failed gate
            stt, det = "FAIL", {"error": f"{type(e).__name__}: {e}"}
        gates.append(Gate(name, stt, det, round(time.time() - t0, 2)))
        failed = stt == "FAIL"
    run_id = ctx["ews"].run_id if "ews" in ctx else None
    result = DailyRunResult(date, gates, frames, run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    if result.ok:
        for k, v in frames.items():
            v.to_csv(out_dir / f"{k}.csv", index=False)
    (out_dir / "daily_run_gates.json").write_text(json.dumps(result.report(), indent=1, default=str))
    audit.record_engine_run("daily-run", date, ctx.get("snapshot_hash"), {}, hash_frames(frames) if result.ok and frames else None, run_id=run_id, actor=actor,
                            details={"ok": result.ok, "failed_gate": result.failed_gate, "gates": {g.name: g.status for g in gates}})
    return result


def _thresholds(t: Any):
    from .ews import thresholds as TH

    return t if isinstance(t, TH.ThresholdSet) else TH.load(t)
