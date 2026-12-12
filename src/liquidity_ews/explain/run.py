"""Run the explanation layer over flagged indicator-dates; C3 checks; audit logging.

Plain-English summary:
    For each flagged indicator on each date, in date order: build the payload,
    ask the drafter for text, add the label, run the C3 checks, and keep the
    result as an :class:`ExplanationRecord`. A draft that fails is not shown as an
    explanation; the record says "explanation unavailable" and keeps the failed
    text for the audit trail. Each explanation is logged in the audit log with the
    model, prompt version and hashes of its input and output.

    It never changes a status, number, threshold or assumption.

Regulatory basis:
    Spec 04 B.3.3 (control C3); Decision D-106.

How it fits:
    Called by the ``explain`` and ``daily-run`` CLI commands after the EWS run; the
    records go to the review queue (:mod:`liquidity_ews.review`).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews explain --date 2026-12-10``

Details:

Output is one :class:`ExplanationRecord` per flagged indicator-date. A record holds text and references only:
the stored computed status is *copied in* for display and is never read back by any engine. When the drafter
fails or a C3 check fails, the record says ``explanation unavailable`` and carries the template draft (or
nothing) for the manual path; the failed draft text is retained (``rejected_draft``) for the audit trail."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from importlib import resources
from typing import Any, Iterable, Mapping

import pandas as pd

from . import checks as C3
from . import payload as P
from .drafters import Draft, Drafter, TemplateDrafter

UNAVAILABLE = "explanation unavailable"


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class ExplanationRecord:
    """One explanation: ids, the copied status, text, label, state (DRAFTED or UNAVAILABLE), drafter and model,
    hashes of payload and output, C3 results, the template fallback text and any rejected draft."""
    explanation_id: str
    date: str
    indicator_id: str
    computed_status: str  # copy, for display only
    explanation_text: str
    label: str
    explanation_state: str  # DRAFTED (checks passed) | UNAVAILABLE (failed: template / manual path)
    drafter: str
    model_id: str
    prompt_template_version: str
    payload_hash: str
    output_hash: str
    checks_passed: bool
    checks_json: str
    fallback_text: str
    rejected_draft: str
    error: str
    explanation_version: int = 1
    reviewed: bool = False

    def as_row(self) -> dict[str, Any]:
        """The record as a dict, one row of the explanations table."""
        return asdict(self)


# Column names of the explanations table, in the field order of ExplanationRecord.
COLUMNS = list(ExplanationRecord.__dataclass_fields__)


def indicator_definitions() -> dict[str, dict[str, Any]]:
    """The indicator catalogue (reference/indicators.csv) as a dict keyed by indicator id.

    Reading tip: ``with ... as f:`` opens the file and closes it automatically at
    the end of the block, even if an error happens (a context manager).
    """
    with resources.files("liquidity_ews.reference").joinpath("indicators.csv").open() as f:
        df = pd.read_csv(f, dtype=str)
    return {r["id"]: r for r in df.to_dict("records")}


def context_from_metrics(wide_row: Mapping[str, Any] | None, overall_row: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Forecast / ILST summary for the payload (aggregates only)."""
    w = dict(wide_row or {})

    def g(k):
        """Read one metric as a float, or None if missing or not a number."""
        v = w.get(k)
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return None if v != v else v

    ctx: dict[str, Any] = {}
    if g("EWI-01|lcr") is not None:
        ctx["lcr"] = g("EWI-01|lcr")
        ctx["lcr_text"] = P.fmt(ctx["lcr"], "pct")
    if g("EWI-03|nsfr") is not None:
        ctx["nsfr"] = g("EWI-03|nsfr")
        ctx["nsfr_text"] = P.fmt(ctx["nsfr"], "pct")
    if g("EWI-01|lcr_projected_min") is not None:
        ctx["lcr_projected_min"] = g("EWI-01|lcr_projected_min")
    if g("EWI-05|surplus_usd") is not None:
        ctx["hqla_surplus_usd_mn"] = round(g("EWI-05|surplus_usd"), 1)
    if g("EWI-20|min_survival_days") is not None:
        ctx["ilst_min_survival_days"] = g("EWI-20|min_survival_days")
        ctx["ilst_survival_days_by_scenario"] = {k.split("survival_days_")[1]: g(k) for k in w if k.startswith("EWI-20|survival_days_") and g(k) is not None}
    if g("EWI-07|buffer_surplus_usd") is not None:
        ctx["ilst_buffer_surplus_usd_mn"] = round(g("EWI-07|buffer_surplus_usd"), 1)
    if overall_row:
        ctx["overall_state"] = overall_row.get("overall_state")
        ctx["escalation_tier"] = int(overall_row["escalation_tier"]) if overall_row.get("escalation_tier") is not None else None
    return ctx


def _sha(s: str) -> str:
    """SHA-256 hash (a short fingerprint of the text) as hexadecimal characters."""
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def explain_one(p: Mapping[str, Any], drafter: Drafter, vocabulary: set[str] | None = None) -> ExplanationRecord:
    """Draft, label, check. The drafter sees only ``payload.canonical(p)`` (a string).

    Three outcomes: the drafter fails (UNAVAILABLE, error kept); C3 fails
    (UNAVAILABLE, the draft kept as ``rejected_draft``); C3 passes (DRAFTED). In
    the two failure cases the template text is offered as ``fallback_text`` when
    the drafter was not already the template.
    """
    pj = P.canonical(p)
    ph = _sha(pj)
    d: Draft = drafter.draft(pj)
    cur = p["current"]
    eid = _sha(f"{p['as_of_date']}|{p['indicator']['indicator_id']}|{ph}|{d.drafter}")[:16]
    tmpl = TemplateDrafter().draft(pj).text if drafter.name != "template" else ""
    if not d.ok:
        return ExplanationRecord(eid, p["as_of_date"], p["indicator"]["indicator_id"], cur["status"], UNAVAILABLE, drafter.label, "UNAVAILABLE",
                                 d.drafter, d.model_id, d.prompt_template_version, ph, _sha(""), False,
                                 json.dumps({"passed": False, "checks": {}, "problems": [f"draft failed: {d.error}"]}), tmpl, "", d.error or "draft failed")
    text = f"[{drafter.label}] {d.text}"
    res = C3.check(text, p, drafter.label, vocabulary)
    oh = _sha(text)
    if res.passed:
        return ExplanationRecord(eid, p["as_of_date"], p["indicator"]["indicator_id"], cur["status"], text, drafter.label, "DRAFTED", d.drafter, d.model_id,
                                 d.prompt_template_version, ph, oh, True, json.dumps(res.as_dict()), tmpl, "", "")
    return ExplanationRecord(eid, p["as_of_date"], p["indicator"]["indicator_id"], cur["status"], UNAVAILABLE, drafter.label, "UNAVAILABLE", d.drafter,
                             d.model_id, d.prompt_template_version, ph, oh, False, json.dumps(res.as_dict()), tmpl, text, "C3 check failed")


def build_payloads(status: pd.DataFrame, attribution: pd.DataFrame, wide: pd.DataFrame | None, threshold_set_version: str, calibration_status: str,
                   overall: pd.DataFrame | None = None, dates: Iterable[str] | None = None, previous: Mapping[str, Mapping[str, Any]] | None = None,
                   comments: Mapping[tuple[str, str], list[str]] | None = None) -> list[dict[str, Any]]:
    """Payloads for every flagged (or status-changed) indicator-date. ``previous`` maps indicator_id to the last
    explanation row before each date (filled in as the run progresses in :func:`run_explanations`).

    Note: only rows with ``flagged`` True are selected here.
    """
    defs = indicator_definitions()
    st = status[status["flagged"].astype(bool)]
    if dates is not None:
        st = st[st["date"].isin(list(dates))]
    ov = {r["date"]: r for r in overall.to_dict("records")} if overall is not None else {}
    out = []
    for r in st.sort_values(["date", "indicator_id"]).to_dict("records"):
        wrow = wide.loc[r["date"]].to_dict() if wide is not None and r["date"] in wide.index else None
        prev = (previous or {}).get(r["indicator_id"]) or {}
        out.append(P.build(r, attribution, defs.get(r["indicator_id"], {}), r.get("thresholds_applied") or "{}", threshold_set_version, calibration_status,
                           context_from_metrics(wrow, ov.get(r["date"])), prev.get("text"), prev.get("date"),
                           list((comments or {}).get((r["date"], r["indicator_id"]), []))))
    return out


def run_explanations(status: pd.DataFrame, attribution: pd.DataFrame, wide: pd.DataFrame | None, threshold_set_version: str, calibration_status: str,
                     drafter: Drafter | None = None, overall: pd.DataFrame | None = None, dates: Iterable[str] | None = None,
                     comments: Mapping[tuple[str, str], list[str]] | None = None) -> pd.DataFrame:
    """Explanations for flagged indicator-dates (chronological; each payload carries the previous explanation).

    Dates are processed in order so that each day's payload can include the last
    explanation that passed C3 for the same indicator. Output: one row per
    explanation (columns as :data:`COLUMNS`).
    """
    drafter = drafter or TemplateDrafter()
    vocab = C3.driver_vocabulary()
    previous: dict[str, dict[str, Any]] = {}
    rows = []
    st = status[status["flagged"].astype(bool)]
    if dates is not None:
        st = st[st["date"].isin(list(dates))]
    for d in sorted(st["date"].unique()):
        for p in build_payloads(st[st["date"] == d], attribution, wide, threshold_set_version, calibration_status, overall, None, previous, comments):
            rec = explain_one(p, drafter, vocab)
            rows.append(rec.as_row())
            if rec.explanation_state == "DRAFTED":
                previous[rec.indicator_id] = {"text": rec.explanation_text, "date": rec.date}
    return pd.DataFrame(rows, columns=COLUMNS)


def summary(expl: pd.DataFrame) -> pd.DataFrame:
    """C3 results by check (count of failures) and overall pass rate.

    Example output rows: ("all", 12, 1), ("numbers", 12, 1), ("status", 12, 0), ...,
    ("draft_failed", 12, 0).
    """
    if expl.empty:
        return pd.DataFrame(columns=["check", "n", "n_failed"])
    ch = expl["checks_json"].map(json.loads)
    rows = [{"check": "all", "n": len(expl), "n_failed": int((~expl["checks_passed"].astype(bool)).sum())}]
    for k in ("numbers", "status", "drivers", "label", "forbidden"):
        rows.append({"check": k, "n": len(expl), "n_failed": int(sum(1 for c in ch if c.get("checks") and not c["checks"].get(k, True)))})
    rows.append({"check": "draft_failed", "n": len(expl), "n_failed": int(sum(1 for c in ch if not c.get("checks")))})
    return pd.DataFrame(rows)


def log(expl: pd.DataFrame, audit: Any, run_id: str | None = None, actor: str | None = None) -> int:
    """One EXPLANATION_DRAFT audit record per explanation: model id, prompt template version, payload hash,
    output hash, check results (draft text kept as a blob: ``ai_draft_ref``)."""
    items = []
    for r in expl.to_dict("records"):
        text = r["explanation_text"] if r["explanation_state"] == "DRAFTED" else (r["rejected_draft"] or "")
        items.append(("EXPLANATION_DRAFT", f"{r['indicator_id']} {r['date']}: {r['explanation_state']} ({r['drafter']}, {r['model_id']})",
                      {"indicator_id": r["indicator_id"], "as_of_date": r["date"], "run_id": run_id, "computed_status": r["computed_status"], "actor": actor,
                       "ai_draft_ref": audit.put_blob(text) if text else None, "explanation_version": int(r["explanation_version"]), "edited_by_human": False,
                       "details": {"explanation_id": r["explanation_id"], "drafter": r["drafter"], "model_id": r["model_id"],
                                   "prompt_template_version": r["prompt_template_version"], "payload_hash": r["payload_hash"], "output_hash": r["output_hash"],
                                   "checks": json.loads(r["checks_json"]), "state": r["explanation_state"], "label": r["label"], "error": r["error"] or None}}))
    audit.append_many(items)
    return len(items)
