"""EWS run: metrics for every date (parallel) -> trends -> statuses -> overall state -> attribution -> outputs / audit.

Plain-English summary:
    Runs the whole early-warning system (EWS) for a set of dates, in this order:
    compute the level metrics of every date (several dates at once, in parallel
    processes), add manual market inputs, derive trends, apply the threshold rules,
    roll up the overall state, explain the drivers of flagged or changed
    indicators, then write the output tables and the audit records.

    Input: the data folder with the daily snapshots, the firm configuration and
    the threshold file. Output: an :class:`EwsResult` and CSV files. Statuses are
    final before any explanation is drafted; nothing here uses AI.

Regulatory basis:
    Spec 04 B.1 to B.3.7; Decisions D-98 to D-105 in docs/decisions.md.

How it fits:
    Called by the ``ews`` and ``daily-run`` CLI commands (cli_step4.py). Its outputs
    feed the explanation layer, the review queue, report_tables.py and the workbook.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ews --date 2026-12-10``

Details:

:func:`run_ews` returns an :class:`EwsResult`; :meth:`EwsResult.frames` are the tidy tables written to
``data/results/ews/`` (and read by :func:`liquidity_ews.report_tables.build_report_tables`):

* ``ews_metrics`` - date x indicator x metric x value (level and derived trend metrics);
* ``ews_status`` - date x indicator: status (GREEN / AMBER / RED / BREACH / N/A / NOT_PROVIDED),
  prior status, change flag, rule fired, primary value, thresholds applied, top driver;
* ``ews_overall`` - date: overall state, escalation tier, counts, reasons (B.3.6);
* ``ews_attribution`` - flagged or changed date x indicator x lag (1, 5) x dimension: top-5 drivers,
  other groups and the explicit residual (B.3.2);
* ``ews_timeline`` - first amber / red / breach per indicator (whole history and stress window);
* ``ews_thresholds`` - the threshold set applied (version, hash, every rule).

Statuses are computed and frozen here (B.3.1 C2) before any explanation is drafted.
"""

from __future__ import annotations

import json

import os
import uuid
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from .. import storage
from ..config import FirmConfig
from . import attribution as ATT, manual as MAN, metrics as EM, status as ST, thresholds as TH, trend as TR

# The ILST configuration, loaded once per process and then reused (a cache).
_ILST_CFG = None


def _ilst_cfg():
    """Return the ILST configuration, loading it on first use.

    Reading tip: ``global _ILST_CFG`` lets the function change the module-level
    variable rather than create a local one.
    """
    global _ILST_CFG
    if _ILST_CFG is None:
        from ..ilst import schema as IS

        _ILST_CFG = IS.load_config()
    return _ILST_CFG


def compute_one(data_dir: str, firm: FirmConfig, date: str, settings: dict[str, Any]) -> tuple[str, dict[str, float], dict[str, pd.DataFrame], list[str]]:
    """Worker: level metrics and aggregated attribution components of one date.

    "Worker" means it runs in a separate process so many dates can be computed at
    once. It also runs the component check (the pieces must add up to each metric)
    and stops with an error if they do not.
    Output: (date, metrics as ``{"EWI-01|lcr": 1.18, ...}``, aggregated components,
    notes).
    """
    proj = settings.get("projection", {}) or {}
    # projection: every date when projection.in_history is true, otherwise only the dates listed in the
    # run-time setting _projection_dates (daily run: the as-of date) - D-105
    days = list(proj.get("days", []) or []) if (proj.get("in_history") or date in (settings.get("_projection_dates") or ())) else []
    inp = EM.build_inputs(Path(data_dir), firm, date, _ilst_cfg(), projection_days=days,
                          projection_scenario=str(proj.get("scenario", "BAU")))
    M, C = EM.compute_date_metrics(inp, settings)
    probs = EM.check_components(M, C)
    if probs:
        raise AssertionError(f"{date}: attribution components do not reproduce the metrics: {probs}")
    flat = {TR.col(i, m): v for (i, m), v in M.items()}
    agg = {ind: ATT.aggregate(c) for ind, c in C.items()}
    return date, flat, agg, inp.notes


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour to what follows); it makes the class a dataclass (a simple named
# container for related fields).
@dataclass
class EwsResult:
    """Everything one EWS run produced.

    Fields: a unique run id, the threshold set used, the wide metric history, the
    status table, the overall state per date, the attribution table, notes per
    date, the start of the synthetic stress window (if any) and run metadata.
    """
    run_id: str
    thresholds: TH.ThresholdSet
    wide: pd.DataFrame
    status: pd.DataFrame
    overall: pd.DataFrame
    attribution: pd.DataFrame
    notes: dict[str, list[str]]
    stress_start: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def metrics_long(self) -> pd.DataFrame:
        """The metrics as a long table: one row per date, indicator and metric.

        Reading tip: ``melt`` turns columns into rows (wide to long), the reverse of
        a pivot.
        """
        w = self.wide.copy()
        w.index.name = "date"
        long = w.reset_index().melt(id_vars="date", var_name="key", value_name="value").dropna(subset=["value"])
        long[["indicator_id", "metric"]] = long["key"].str.split("|", n=1, expand=True)
        return long[["date", "indicator_id", "metric", "value"]].sort_values(["date", "indicator_id", "metric"]).reset_index(drop=True)

    def timeline(self) -> pd.DataFrame:
        """First amber / red / breach dates per indicator, for the full history and for the stress window."""
        a = ST.timeline(self.status).assign(window="full history")
        parts = [a]
        if self.stress_start:
            parts.append(ST.timeline(self.status, self.stress_start).assign(window=f"stress window (from {self.stress_start})"))
        return pd.concat(parts, ignore_index=True)

    def frames(self) -> dict[str, pd.DataFrame]:
        """The output tables by name (ews_metrics, ews_status, ews_overall, ews_attribution, ews_timeline, ews_thresholds)."""
        return {"ews_metrics": self.metrics_long(), "ews_status": self.status, "ews_overall": self.overall,
                "ews_attribution": self.attribution, "ews_timeline": self.timeline(), "ews_thresholds": self.thresholds.table()}


def compute_metrics(data_dir: Path, firm: FirmConfig, dates: Sequence[str], settings: dict[str, Any], workers: int | None = None
                    ) -> tuple[pd.DataFrame, dict[tuple[str, str], pd.DataFrame], dict[str, list[str]]]:
    """Compute the level metrics of many dates, in parallel when more than one worker is allowed.

    Output: the wide metric table (one row per date), the aggregated components by
    (date, indicator) and the notes by date.

    Reading tip: ``with ProcessPoolExecutor(...) as ex:`` is a context manager (a
    ``with`` block that sets something up and always cleans it up afterwards);
    here it starts a pool of worker processes and shuts them down at the end.
    ``compute_one(*a)`` unpacks the tuple ``a`` into separate arguments.
    """
    workers = workers if workers is not None else min(len(dates), os.cpu_count() or 1)
    args = [(str(data_dir), firm, d, settings) for d in dates]
    if workers <= 1 or len(dates) == 1:
        out = [compute_one(*a) for a in args]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            out = list(ex.map(compute_one, *zip(*args), chunksize=max(1, len(dates) // (workers * 4))))
    W = pd.DataFrame({d: m for d, m, _, _ in out}).T.sort_index()
    W.index.name = "date"
    comps = {(d, ind): a for d, _, agg, _ in out for ind, a in agg.items()}
    notes = {d: n for d, _, _, n in out}
    return W, comps, notes


def run_ews(data_dir: str | Path, firm: FirmConfig, dates: Sequence[str] | None = None, thresholds: TH.ThresholdSet | str | Path | None = None,
            workers: int | None = None, manual_path: str | Path | None = None, prior_metrics: pd.DataFrame | None = None,
            attribute_dates: Sequence[str] | None = None, settings_override: dict[str, Any] | None = None) -> EwsResult:
    """Compute the EWS for ``dates`` (default: every snapshot).

    ``prior_metrics`` (a wide frame of earlier level metrics, e.g. from a stored history) supplies the
    history needed for trend metrics without recomputing it. Attribution is computed for flagged or
    changed rows on ``attribute_dates`` (default: all computed dates) where the t-1 / t-5 components
    were computed in this run."""
    # Step 1: load the thresholds; run-time overrides win over file settings.
    # Reading tip: ``{**a, **b}`` merges two dicts; keys in b replace those in a.
    data_dir = Path(data_dir)
    ts = thresholds if isinstance(thresholds, TH.ThresholdSet) else TH.load(thresholds)
    settings = {**ts.settings, **(settings_override or {})}
    all_dates = storage.list_dates(data_dir)
    dates = list(dates) if dates is not None else all_dates
    # Step 2: level metrics for the requested dates, prefixed with any stored
    # earlier history so that trends (for example 20-day changes) can be computed.
    W, comps, notes = compute_metrics(data_dir, firm, dates, settings, workers)
    if prior_metrics is not None and not prior_metrics.empty:
        pm = prior_metrics[~prior_metrics.index.isin(W.index)]
        level_cols = [c for c in pm.columns if c in W.columns]
        W = pd.concat([pm[level_cols], W]).sort_index()
    # Step 3: add the manual market inputs, the deposit baseline flags and the trend
    # metrics; then statuses and the overall state.
    mp = manual_path if manual_path is not None else MAN.default_path(data_dir)
    mw = MAN.wide(MAN.load(mp), list(W.index))
    if not mw.empty:
        W = W.join(mw, how="left")
    bf = TR.baseline_flags(W)
    Wd = TR.derive(W, settings, bf)
    st = ST.evaluate(Wd, ts)
    st = st[st["date"].isin(dates)].reset_index(drop=True)
    ov = ST.overall(st, bool(settings.get("three_amber_same_category_is_red", True)))
    # Step 4: attribution for flagged / changed rows, against 1 and 5 business days
    # earlier (Decision D-100), where both dates' components exist in this run.
    pos = {d: i for i, d in enumerate(Wd.index)}
    order = list(Wd.index)
    targets = st[(st["flagged"] | st["status_changed"]) & st["indicator_id"].isin(EM.BASES)]
    if attribute_dates is not None:
        targets = targets[targets["date"].isin(list(attribute_dates))]
    att = []
    for r in targets.itertuples(index=False):
        i = pos[r.date]
        for lag in (1, 5):
            if i - lag < 0:
                continue
            d0 = order[i - lag]
            cur, prev = comps.get((r.date, r.indicator_id)), comps.get((d0, r.indicator_id))
            if cur is None or prev is None:
                continue
            att.append(ATT.attribute(r.indicator_id, cur, prev, r.date, d0, lag))
    A = pd.concat(att, ignore_index=True) if att else pd.DataFrame(columns=ATT.COLUMNS)
    # Step 5: add the top driver and attribution hash to each status row, and pack
    # the result.
    st = _add_drivers(st, A)
    man = storage.load_manifest(data_dir)
    stress = man.get("stress", {}) if isinstance(man, dict) else {}
    res = EwsResult(str(uuid.uuid4()), ts, Wd, st, ov, A, notes, stress.get("start") if stress.get("enabled") else None,
                    meta={"settings": settings, "dates": [dates[0], dates[-1]], "n_dates": len(dates),
                          "manual_input_file": str(mp), "manual_input_present": Path(mp).exists()})
    return res


def _add_drivers(st: pd.DataFrame, A: pd.DataFrame) -> pd.DataFrame:
    """Add ``top_driver``, its contribution and ``attribution_ref`` (hash) to each status row that has an attribution.

    The 1-day comparison is preferred. Dimensions are tried in the order product,
    counterparty, table, currency, maturity bucket; the first with a named driver
    wins. Example result: "product O.D.6".
    """
    st = st.copy()
    st["top_driver"] = None
    st["top_driver_contribution"] = np.nan
    st["attribution_ref"] = None
    if A.empty:
        return st
    for (d, ind), g in A.groupby(["date", "indicator_id"]):
        m = (st["date"] == d) & (st["indicator_id"] == ind)
        lag = 1 if (g["lag"] == 1).any() else int(g["lag"].min())
        td = next((t for t in (ATT.top_driver(g, lag, dim) for dim in ("product", "counterparty", "table", "currency", "maturity_bucket")) if t), None)
        if td:
            st.loc[m, "top_driver"] = f"product {td['group']}" if td["dimension"] == "product" else f"{td['dimension']} {td['group']}"
            st.loc[m, "top_driver_contribution"] = td["contribution"]
        st.loc[m, "attribution_ref"] = ATT.attribution_ref(g)
    return st


def write(res: EwsResult, out_dir: Path) -> list[Path]:
    """Write each output table as CSV plus ``ews_run.json`` (run id, threshold version and hash); return the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for k, v in res.frames().items():
        p = out_dir / f"{k}.csv"
        v.to_csv(p, index=False)
        paths.append(p)
    meta = {"run_id": res.run_id, "threshold_set_version": res.thresholds.version, "threshold_set_sha256": res.thresholds.sha256,
            "calibration_status": res.thresholds.data.get("calibration_status"), "stress_start": res.stress_start,
            **{k: v for k, v in res.meta.items() if k != "settings"}}
    (out_dir / "ews_run.json").write_text(json.dumps(meta, indent=1, default=str))
    paths.append(out_dir / "ews_run.json")
    return paths


def load_prior_metrics(out_dir: Path) -> pd.DataFrame | None:
    """Wide level-metric history from a stored ``ews_metrics.csv`` (None when absent).

    Lets a one-date run reuse the stored history for its trend metrics instead of
    recomputing every earlier date.
    """
    p = Path(out_dir) / "ews_metrics.csv"
    if not p.exists():
        return None
    long = pd.read_csv(p, dtype={"date": str})
    w = long.assign(key=long["indicator_id"] + "|" + long["metric"]).pivot_table(index="date", columns="key", values="value", aggfunc="last")
    return w.sort_index()


def log_run(res: EwsResult, audit: Any, snapshot_hashes: dict[str, str] | None = None, actor: str | None = None,
            reason: str | None = None, breach_dates: Sequence[str] | None = None) -> dict[str, Any]:
    """Audit records of an EWS run: threshold-set registration (ASSUMPTION_REGISTERED / _CHANGE with diff),
    one ENGINE_RUN (engine ``ews``), one THRESHOLD_BREACH per RED / BREACH indicator-date and one
    USE_LIMIT_APPLIED per status capped by the deposit-baseline use limit (D-158), on ``breach_dates``
    (default: every computed date).

    Why: control. The audit log (hash-chained, see controls/audit.py) proves which
    threshold file and inputs produced each status; every RED or BREACH is recorded
    with its value, rule and attribution reference.
    """
    from ..controls.audit import hash_frames

    ts = res.thresholds
    audit.register_file(ts.path, "ews_thresholds", ts.version, actor, reason)
    frames = res.frames()
    last = res.overall.iloc[-1].to_dict() if len(res.overall) else {}
    run = audit.record_engine_run("ews", last.get("date"), (snapshot_hashes or {}).get(last.get("date")), {"ews_thresholds": ts.sha256},
                                  hash_frames({k: v for k, v in frames.items() if k != "ews_metrics"}), run_id=res.run_id, actor=actor,
                                  details={"threshold_set_version": ts.version, "dates": res.meta.get("dates"), "n_dates": res.meta.get("n_dates"),
                                           "overall_last": last.get("overall_state"), "escalation_tier_last": last.get("escalation_tier"),
                                           "calibration_status": ts.data.get("calibration_status")})
    sel = res.status[res.status["status"].isin(["RED", "BREACH"])]
    if breach_dates is not None:
        sel = sel[sel["date"].isin(list(breach_dates))]
    items = []
    for r in sel.itertuples(index=False):
        items.append(("THRESHOLD_BREACH", f"{r.indicator_id} {r.status} on {r.date}: {r.rule_fired}"[:500],
                      {"indicator_id": r.indicator_id, "value": None if pd.isna(r.value) else float(r.value), "prior_value": None if pd.isna(r.prior_value) else float(r.prior_value),
                       "computed_status": r.status, "rule_fired": r.rule_fired, "thresholds_applied": {"rules": r.thresholds_applied},
                       "as_of_date": r.date, "run_id": res.run_id, "threshold_set_version": ts.version, "attribution_ref": r.attribution_ref,
                       "snapshot_hash": (snapshot_hashes or {}).get(r.date), "entity_scope": "consolidated",
                       "details": {"source": "ews", "rules_fired": r.rules_fired, "top_driver": r.top_driver}}))
    # Decision D-158: every status capped by the deposit-baseline use limit is logged with
    # the raw and the capped status, so the cap is visible in the audit chain.
    capped = res.status[res.status["use_limit_applied"].astype(bool)] if "use_limit_applied" in res.status else res.status.iloc[0:0]
    if breach_dates is not None:
        capped = capped[capped["date"].isin(list(breach_dates))]
    ul = ST.use_limit_settings(ts.settings)
    n_breach = len(items)
    for r in capped.itertuples(index=False):
        items.append(("USE_LIMIT_APPLIED", f"{r.indicator_id} on {r.date}: computed {r.status_raw}, capped at {r.status} by the deposit-baseline use limit (D-158)",
                      {"indicator_id": r.indicator_id, "value": None if pd.isna(r.value) else float(r.value), "computed_status": r.status_raw,
                       "governed_status": r.status, "rule_fired": r.rule_fired, "thresholds_applied": {"rules": r.thresholds_applied}, "as_of_date": r.date,
                       "run_id": res.run_id, "threshold_set_version": ts.version, "snapshot_hash": (snapshot_hashes or {}).get(r.date), "entity_scope": "consolidated",
                       "details": {"source": "ews", "control": "deposit-baseline use limit (D-158)", "raw_status": r.status_raw, "capped_status": r.status,
                                   "cap": ul["cap"], "excluded_from_cfp_trigger": bool(r.cfp_trigger_excluded), "remediation_date": ul["remediation_date"]}}))
    audit.append_many(items)
    return {"run": run, "n_breach_records": n_breach, "n_use_limit_records": len(items) - n_breach}
