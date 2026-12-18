"""Tidy tables for the Excel workbook (built by a separate worker): :func:`build_report_tables`.

Plain-English summary:
    Collects the stored results of the latest runs (EWS, explanations, review,
    ratios, backtest, forecast, ILST, daily gates, audit log, governance
    registers) into one set of tidy tables (one fact per row) for the report
    sheets of the workbook. It recomputes nothing, so the workbook shows exactly
    what was logged. A missing source becomes an empty table flagged "not
    available", never an error.

How it fits:
    Read by workbook/report_sheets.py; the table list and meanings are in
    :data:`TABLES` and docs/report_tables.md.

Details:

Every table is a pandas DataFrame with snake_case columns, one row per grain listed in :data:`TABLES`,
dates as ISO strings. Tables are read from stored results (nothing is recomputed, so the workbook reproduces
the logged run): ``<data>/results/{ews,backtest,forecast/<as_of>,ilst/<as_of>,daily/<as_of>}``, the
audit log, and the governance CSVs in ``docs/``. A missing source gives an empty table and ``available =
False`` in ``table_index`` (never an exception), so the workbook can show "not available".
Documented in docs/report_tables.md."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Callable

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

#: name -> (grain, description)
TABLES: dict[str, tuple[str, str]] = {
    "table_index": ("table", "This index: every table, its grain, description, source and shape"),
    "run_info": ("key", "Run identity for the as-of date: run ids, threshold-set version / hash / calibration status, band parameterization, audit head, disclaimers"),
    "ews_dashboard": ("indicator", "As-of status per indicator: computed status, governed status (beside it), value, prior, rule fired, top driver, explanation and review state"),
    "ews_overall_history": ("date", "Overall EWS state, escalation tier, notification / authority (B.3.6), counts by status, reasons; CFP stage is never declared by the system"),
    "ews_status_history": ("date x indicator", "Tidy indicator status history (computed status, value, prior value, rule fired, top driver)"),
    "ews_metrics_history": ("date x indicator x metric", "All level and trend metrics behind the indicators (long format)"),
    "ews_timeline": ("indicator x window", "First amber / red / breach dates and day counts, full history and stress window"),
    "ews_attribution_asof": ("indicator x lag x dimension x group", "Driver attribution for the as-of date vs t-1 and t-5 (top 5 per dimension, other groups, explicit residual)"),
    "ews_attribution_history": ("date x indicator x lag x dimension x group", "Driver attribution for every flagged / changed indicator-date"),
    "thresholds": ("rule", "Threshold set (illustrative, uncalibrated): rule id, status, kind, metric, operator, value, text"),
    "governed_status_history": ("date x indicator", "Computed status (never changed) and governed status beside it; active override, expiry, reason code; override note and CFP trigger flag (D-142)"),
    "explanations_asof": ("indicator", "Explanation drafts for the as-of date: text, label, state, drafter / model id, prompt template version, payload / output hashes, C3 results"),
    "explanations_history": ("date x indicator", "Explanation drafts for every flagged indicator-date"),
    "explanation_checks_summary": ("check", "C3 check failures by check over the explanation history"),
    "review_queue_asof": ("item", "Review queue for the as-of date with state (OPEN / AWAITING_2LOD / CLOSED / REJECTED / RERUN_REQUESTED), SLA due / met, governed status"),
    "review_queue_history": ("item", "Review queue items of every date with their state"),
    "review_log": ("audit record", "Sign-off log (B.3.5 fields): REVIEW_DECISION / REVIEW_APPROVAL / OVERRIDE records; synthetic seeds flagged"),
    "ratios_timeseries": ("date", "LCR / NSFR / wSTWF history from the ratio engines"),
    "band_comparison": ("parameterization x sample x horizon", "Deposit-baseline band widening before (m=1.00) / after: coverage, exceedances, Kupiec, band width"),
    "backtest_metrics": ("sample x segment x horizon", "Deposit-baseline backtest metrics with the current (widened) bands"),
    "forecast_projection_summary": ("scenario x day", "Forecast roll-forward summary for the as-of date"),
    "ilst_headline": ("scenario x layer", "ILST survival horizon / headline for the as-of date"),
    "ilst_buffer": ("scenario", "ILST liquidity buffer requirement and surplus for the as-of date"),
    "ilst_buffer_concentration": ("scenario x dimension x group", "Reg YY buffer concentration by issuer group, sector, region and currency (from the date's securities master by default, NOT TESTED without issuer data, PLACEHOLDER when the limit is blank, D-159, D-160)"),
    "daily_run_gates": ("gate", "Gate results of the daily run for the as-of date (input, reconciliation, ratios, forecast, ILST, indicators, attribution, explanations, review queue)"),
    "limits_asof": ("limit", "252.34(g) limits for the as-of date: metric, limit value, utilization, headroom, status (PLACEHOLDER when blank), approval state, escalation (D-157)"),
    "limits_ewi_map": ("indicator x limit", "Which early-warning indicator monitors which 252.34(g) limit (config/limits.yaml, D-157)"),
    "audit_summary": ("event type", "Audit-log record counts by event type and the hash-chain verification result"),
    "model_inventory": ("component", "Model inventory (docs/model_inventory.csv): classification, SR 26-2 mapping, owner / validator placeholders, limitations, compensating controls"),
    "issues_log": ("issue", "Findings and limitations register (docs/findings_and_limitations.csv, D-188) incl. the open internal findings and interim compensating controls"),
    "interim_controls": ("control", "Interim compensating controls (docs/interim_controls.csv): IC-01 deposit-baseline band widening"),
    "control_matrix": ("control", "Control matrix (docs/control_matrix.csv)"),
}

# Fixed warnings shown on the workbook's run-info sheet.
DISCLAIMERS = [
    "Synthetic data: all figures describe a synthetic Category III firm, not a real balance sheet.",
    "EWS thresholds are ILLUSTRATIVE - UNCALIBRATED placeholders, not approved risk tolerances.",
    "The system never declares a CFP stage; any stage shown was entered by an authorized human (synthetic examples are labeled).",
    "Explanations are drafts (AI-drafted or template) and are not reviewed until a reviewer acts; they never change numbers or statuses.",
    "Review decisions in the stress window are SYNTHETIC EXAMPLES (details.synthetic = true).",
    # Counsel register Q-001, owner option 1 (Decision D-156; internal finding FND-02).
    "Internal early-warning dataset, not an FR 2052a filing: consolidated entity only; subsidiary HQLA / ASF limits (249.22(b)(3), 249.109(a)) "
    "assumed non-binding (internal finding FND-02).",
]


def _csv(p: Path, **kw: Any) -> pd.DataFrame | None:
    """Read a CSV if it exists, else None. Reading tip: ``**kw`` collects any extra named arguments and passes them on to ``pd.read_csv``."""
    return pd.read_csv(p, **kw) if p.exists() else None


def _bool(df: pd.DataFrame, cols: tuple[str, ...]) -> pd.DataFrame:
    """Turn text "True" / "False" columns read from CSV back into True / False values."""
    for c in cols:
        if c in df.columns:
            df[c] = df[c].astype(str).str.lower().eq("true")
    return df


def _use_limit_setting() -> dict[str, Any]:
    """The deposit-baseline use-limit setting in force (config/thresholds.yaml, Decision D-158), for the run-info table."""
    from .ews import status as ST, thresholds as TH

    return ST.use_limit_settings(TH.load().settings)


def build_report_tables(as_of: str | dt.date, data_dir: str | Path | None = None, audit_dir: str | Path | None = None,
                        docs_dir: str | Path | None = None) -> dict[str, pd.DataFrame]:
    """All workbook tables for ``as_of`` (see :data:`TABLES`).

    Inputs: the as-of date and optionally the data, audit and docs folders.
    Output: a dict of table name -> DataFrame (a table of rows and columns, from
    the pandas library), including ``table_index`` describing every table.
    """
    as_of = str(as_of)
    data = Path(data_dir) if data_dir else ROOT / "data"
    docs = Path(docs_dir) if docs_dir else ROOT / "docs"
    res = data / "results"
    ews = res / "ews"
    from .controls.audit import AuditLog

    audit = AuditLog(audit_dir) if audit_dir else AuditLog.for_data(data)
    dt_str = {"date": str, "compare_date": str, "prior_status": str, "as_of_date": str}
    out: dict[str, pd.DataFrame] = {}
    src: dict[str, str] = {}

    def put(name: str, df: pd.DataFrame | None, source: str) -> None:
        """Store one output table (empty if None) and remember where it came from."""
        out[name] = df.reset_index(drop=True) if df is not None else pd.DataFrame()
        src[name] = source

    status = _csv(ews / "ews_status.csv", dtype=dt_str)
    if status is not None:
        status = _bool(status, ("flagged", "status_changed", "use_limit_applied", "cfp_trigger_excluded"))
    overall = _csv(ews / "ews_overall.csv", dtype=dt_str)
    att = _csv(ews / "ews_attribution.csv", dtype={**dt_str, "group": str})
    meta = json.loads((ews / "ews_run.json").read_text()) if (ews / "ews_run.json").exists() else {}
    expl = _csv(ews / "explanations.csv", dtype=dt_str)
    if expl is not None:
        expl = _bool(expl, ("checks_passed", "reviewed"))

    # review
    from .review import workflow as RW

    queue = None
    gov = None
    if status is not None and overall is not None:
        q = RW.build_queue(status, overall, meta.get("run_id", "unknown"), expl)
        queue = RW.queue_state(q, audit) if len(q) else q
        gov = RW.governed_status_table(status, audit)
    put("ews_overall_history", overall, "results/ews/ews_overall.csv")
    put("ews_status_history", status.drop(columns=["thresholds_applied"]) if status is not None else None, "results/ews/ews_status.csv")
    put("ews_metrics_history", _csv(ews / "ews_metrics.csv", dtype=dt_str), "results/ews/ews_metrics.csv")
    put("ews_timeline", _csv(ews / "ews_timeline.csv"), "results/ews/ews_timeline.csv")
    put("ews_attribution_history", att, "results/ews/ews_attribution.csv")
    put("ews_attribution_asof", att[att["date"] == as_of] if att is not None else None, "results/ews/ews_attribution.csv")
    put("thresholds", _csv(ews / "ews_thresholds.csv"), "results/ews/ews_thresholds.csv")
    put("governed_status_history", gov, "results/ews/ews_status.csv + audit OVERRIDE records")
    put("explanations_history", expl, "results/ews/explanations.csv")
    put("explanations_asof", expl[expl["date"] == as_of] if expl is not None else None, "results/ews/explanations.csv")
    if expl is not None:
        from .explain.run import summary

        put("explanation_checks_summary", summary(expl), "results/ews/explanations.csv")
    else:
        put("explanation_checks_summary", None, "results/ews/explanations.csv")
    put("review_queue_history", queue, "review queue from results/ews + audit log")
    put("review_queue_asof", queue[queue["date"] == as_of] if queue is not None and len(queue) else None, "review queue from results/ews + audit log")
    put("review_log", RW.review_log(audit), "audit log")

    # dashboard
    dash = None
    if status is not None:
        s = status[status["date"] == as_of].copy()
        if len(s):
            g = gov[gov["date"] == as_of][["indicator_id", "governed_status", "override_active", "override_expiry", "override_reason_code"]] if gov is not None else None
            s = s.rename(columns={"status": "computed_status"})
            if g is not None:
                s = s.merge(g, on="indicator_id", how="left")
            if expl is not None:
                s = s.merge(expl[expl["date"] == as_of][["indicator_id", "explanation_state", "label", "explanation_text"]], on="indicator_id", how="left")
            if queue is not None and len(queue):
                s = s.merge(queue[queue["date"] == as_of][["indicator_id", "item_id", "review_state", "sla_due", "sla_met"]], on="indicator_id", how="left")
            cols = [c for c in ["date", "indicator_id", "name", "category", "main_category", "source", "computed_status", "status_raw", "use_limit_applied",
                                "cfp_trigger_excluded", "governed_status", "override_active",
                                "override_expiry", "override_reason_code", "prior_status", "status_changed", "primary_metric", "display", "value", "prior_value",
                                "rule_fired", "rules_fired", "notes", "top_driver", "top_driver_contribution", "attribution_ref", "explanation_state", "label",
                                "explanation_text", "item_id", "review_state", "sla_due", "sla_met"] if c in s.columns]
            dash = s[cols]
    put("ews_dashboard", dash, "results/ews + explanations + review")

    put("ratios_timeseries", _csv(res / "ratios_timeseries.csv", dtype=dt_str), "results/ratios_timeseries.csv")
    put("band_comparison", _csv(res / "backtest" / "band_comparison.csv"), "results/backtest/band_comparison.csv")
    bm = _csv(res / "backtest" / "backtest_metrics.csv")
    put("backtest_metrics", bm, "results/backtest/backtest_metrics.csv")
    put("forecast_projection_summary", _csv(res / "forecast" / as_of / "projection_summary.csv"), f"results/forecast/{as_of}/projection_summary.csv")
    put("ilst_headline", _csv(res / "ilst" / as_of / "ilst_headline.csv"), f"results/ilst/{as_of}/ilst_headline.csv")
    put("ilst_buffer", _csv(res / "ilst" / as_of / "ilst_buffer.csv"), f"results/ilst/{as_of}/ilst_buffer.csv")
    put("ilst_buffer_concentration", _csv(res / "ilst" / as_of / "ilst_buffer_concentration.csv"), f"results/ilst/{as_of}/ilst_buffer_concentration.csv")
    gp = res / "daily" / as_of / "daily_run_gates.json"
    gates = None
    if gp.exists():
        rep = json.loads(gp.read_text())
        gates = pd.DataFrame([{"date": rep["date"], "gate": g["name"], "status": g["status"], "seconds": g["seconds"], "detail": json.dumps(g["detail"], default=str)}
                              for g in rep["gates"]])
    put("daily_run_gates", gates, f"results/daily/{as_of}/daily_run_gates.json")

    # 252.34(g) limits (Decision D-157): the daily run's evaluation, else the ``limits`` command's.
    lim_src = next((p for p in (res / "daily" / as_of / "limits.csv", res / "limits" / as_of / "limits.csv") if p.exists()), None)
    put("limits_asof", _csv(lim_src, dtype={"date": str}) if lim_src else None, str(lim_src.relative_to(data)) if lim_src else f"results/daily/{as_of}/limits.csv")
    from . import limits as LIM

    put("limits_ewi_map", LIM.ewi_map(LIM.load()), "config/limits.yaml")

    recs = audit.records()
    chain = audit.verify_chain()
    ac = pd.DataFrame(recs)["event_type"].value_counts().rename_axis("event_type").reset_index(name="n_records") if recs else pd.DataFrame(columns=["event_type", "n_records"])
    ac["chain_verification"] = str(chain)
    put("audit_summary", ac, "audit log")
    put("model_inventory", _csv(docs / "model_inventory.csv"), "docs/model_inventory.csv")
    put("issues_log", _csv(docs / "findings_and_limitations.csv"), "docs/findings_and_limitations.csv")
    put("interim_controls", _csv(docs / "interim_controls.csv"), "docs/interim_controls.csv")
    put("control_matrix", _csv(docs / "control_matrix.csv"), "docs/control_matrix.csv")

    # run info
    from .forecast import assumptions as FA

    b = FA.load_settings().section("baseline")
    ov = overall[overall["date"] == as_of].iloc[0].to_dict() if overall is not None and (overall["date"] == as_of).any() else {}
    info = [("as_of_date", as_of), ("ews_run_id", meta.get("run_id")), ("threshold_set_version", meta.get("threshold_set_version")),
            ("threshold_set_sha256", meta.get("threshold_set_sha256")), ("threshold_calibration_status", meta.get("calibration_status")),
            ("stress_window_start", meta.get("stress_start")), ("overall_state", ov.get("overall_state")), ("escalation_tier", ov.get("escalation_tier")),
            ("cfp_stage_declared_by_system", "none - the system never declares a CFP stage"),
            ("band_inflation", b.get("band_inflation")), ("band_parameterization_version", b.get("band_parameterization_version")),
            ("baseline_use_limit", json.dumps(_use_limit_setting(), default=str)),
            ("band_parameterization_status", "Interim control: deposit forecast ranges widened until we can test them on real deposit data"),
            ("audit_head", str(chain)), ("generated_at_utc", dt.datetime.now(dt.timezone.utc).isoformat())]
    info += [(f"disclaimer_{i + 1}", t) for i, t in enumerate(DISCLAIMERS)]
    put("run_info", pd.DataFrame(info, columns=["key", "value"]).astype({"value": str}), "results/ews/ews_run.json, config, audit log")

    idx = [{"table": n, "grain": TABLES[n][0], "description": TABLES[n][1], "source": src.get(n, "-"), "available": n in out and not out[n].empty,
            "rows": len(out[n]) if n in out else 0, "columns": out[n].shape[1] if n in out else 0} for n in TABLES if n != "table_index"]
    out["table_index"] = pd.DataFrame(idx)
    return {n: out[n] for n in TABLES}


def write_report_tables(tables: dict[str, pd.DataFrame], out_dir: str | Path) -> list[Path]:
    """Write every table as ``<name>.csv`` in ``out_dir``; return the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, df in tables.items():
        p = out / f"{n}.csv"
        df.to_csv(p, index=False)
        paths.append(p)
    return paths
