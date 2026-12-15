"""Review queue, decisions and approvals (spec 04 B.3.4 / B.3.5).

Plain-English summary:
    Builds the review queue (one item per flagged indicator-date), records
    reviewer decisions and second-line approvals as audit-log events, enforces
    who may do what (roles from config/review.yaml), works out each item's state
    and SLA (service level agreement, the review deadline), and produces the
    sign-off log. The computed status is never changed: an approved override is
    recorded beside it.

Regulatory basis:
    Spec 04 B.3.4 (decisions, comments), B.3.5 (sign-off log fields), B.3.6
    (escalation tiers) and B.3.7 control C4 (maker-checker: the approver must be a
    different person). Decision D-107. CFP stages are only recorded when entered by
    a human with the CFP_AUTHORITY role (Decision D-99).

How it fits:
    Called by the ``review`` CLI commands (cli_step4.py) and by the daily run,
    which builds the queue after the explanation layer. Records go to the
    hash-chained audit log (:mod:`liquidity_ews.controls.audit`).

Decisions (1st line, role ``1LoD``):

* ``ACKNOWLEDGE`` - flag and explanation accurate (comment required for RED / BREACH);
* ``EDIT_EXPLANATION`` - new explanation version; the AI / template draft is retained (``ai_draft_ref``)
  and a unified diff against the previous version is stored;
* ``ESCALATE`` - next tier (``escalated_to`` from ``config/review.yaml``);
* ``OVERRIDE_STATUS`` - reason code, justification, expiry, proposed governed status; takes effect only
  after a **different** user with role ``2LoD`` approves. The computed status is never changed: the
  governed status is recorded beside it (an ``OVERRIDE`` audit record, target ``EWS:<indicator>``);
* ``RERUN_REQUEST`` - the run's results for that as-of date are invalidated and must be re-run; the
  original run and its records stay (other items of the same as-of date show ``RERUN_REQUESTED``).

Approvals (2nd line, role ``2LoD``, approver != the deciding reviewer): ``APPROVE`` / ``REJECT`` of an
override and of every decision on a RED / BREACH item.

``record_cfp_stage`` records a CFP stage entered by a user with role ``CFP_AUTHORITY``; the system itself
never sets ``cfp_stage_declared``.
"""

from __future__ import annotations

import datetime as dt
import difflib
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

import pandas as pd
import yaml

from ..controls.audit import REASON_CODES, AuditLog

# The allowed decision words. Roles, approval rules, comment rules, the escalation
# route and the publication time come from config/review.yaml; the defaults in
# load_roles() apply only when a key is missing there.
DECISIONS = ("ACKNOWLEDGE", "EDIT_EXPLANATION", "ESCALATE", "OVERRIDE_STATUS", "RERUN_REQUEST")
APPROVAL_DECISIONS = ("APPROVE", "REJECT")
GOVERNABLE_STATUSES = ("GREEN", "AMBER", "RED", "BREACH")
DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config" / "review.yaml"
# Columns of the sign-off log, following the spec 04 B.3.5 field list.
SIGN_OFF_COLUMNS = ["seq", "log_id", "timestamp_utc", "event_type", "item_id", "run_id", "as_of_date", "indicator_id", "entity_scope", "value", "prior_value",
                    "computed_status", "rule_fired", "thresholds_applied", "attribution_ref", "threshold_set_version", "assumptions_version", "ai_draft_ref",
                    "final_explanation_text", "explanation_version", "edited_by_human", "reviewer_id", "reviewer_role", "decision", "reason_code", "comment",
                    "decision_timestamp_utc", "governed_status", "override_expiry", "justification", "approver_id", "approval_timestamp_utc",
                    "escalation_tier", "escalated_to", "cfp_stage_recommended", "cfp_stage_declared", "notification_refs", "sla_due", "sla_met", "synthetic",
                    "record_hash", "prev_hash"]


class ReviewError(ValueError):
    """Raised when a review action breaks a rule (wrong role, missing comment, same person approving, and so on)."""
    pass


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class Roles:
    """The review configuration: users and their roles, which decisions and statuses need 2LoD approval,
    which statuses need a comment, the escalation route by tier, and the daily publication time (UTC)."""
    version: str
    users: dict[str, dict[str, Any]]
    approval_decisions: tuple[str, ...]
    approval_statuses: tuple[str, ...]
    comment_statuses: tuple[str, ...]
    escalation_route: dict[int, str]
    publication_time: str

    def role(self, user: str) -> str:
        """The role of a user (1LoD, 2LoD or CFP_AUTHORITY); an unknown user is refused."""
        if user not in self.users:
            raise ReviewError(f"unknown user {user!r} (not in the review role configuration)")
        return str(self.users[user]["role"])

    def needs_approval(self, decision: str, status: str) -> bool:
        """True if this decision needs 2LoD approval: always for an override, and for any decision
        except a rerun request on a RED or BREACH item (per config/review.yaml)."""
        return decision in self.approval_decisions or (status in self.approval_statuses and decision != "RERUN_REQUEST")


def load_roles(path: str | Path | None = None) -> Roles:
    """Read config/review.yaml (or the given file) into a :class:`Roles`.

    Reading tip: ``with open(...) as f:`` opens the file and closes it automatically
    at the end of the block (a context manager).
    """
    with open(path or DEFAULT_CONFIG) as f:
        c = yaml.safe_load(f)
    ap = c.get("approval_required", {}) or {}
    return Roles(str(c["version"]), dict(c["users"]), tuple(ap.get("decisions", ["OVERRIDE_STATUS"])), tuple(ap.get("statuses", ["RED", "BREACH"])),
                 tuple(c.get("comment_required_statuses", ["RED", "BREACH"])), {int(k): str(v) for k, v in (c.get("escalation_route") or {}).items()},
                 str(c.get("run_publication_time_utc", "22:00")))


def item_id(run_id: str, date: str, indicator_id: str) -> str:
    """Stable 16-character id of a queue item, from a hash of run id, date and indicator (same inputs, same id)."""
    return hashlib.sha256(f"{run_id}|{date}|{indicator_id}".encode()).hexdigest()[:16]


def _utc(x: dt.datetime | str | None) -> dt.datetime:
    """A timezone-aware UTC timestamp: now if None, parsed if text, UTC assumed if no timezone given."""
    if x is None:
        return dt.datetime.now(dt.timezone.utc)
    if isinstance(x, str):
        x = dt.datetime.fromisoformat(x)
    return x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)


def sla_due(date: str, sla_hours: float | None, roles: Roles) -> str | None:
    """Review deadline: the as-of date at the publication time plus the tier's SLA hours.

    Example: date 2026-12-10, publication 22:00 UTC, RED tier SLA 2 hours: due
    2026-12-11T00:00:00+00:00. The SLA hours come from the tier table in
    ews/status.py (illustrative, spec 04 B.3.6). None when the tier has no SLA.
    """
    if sla_hours is None or sla_hours != sla_hours:
        return None
    hh, mm = (int(x) for x in roles.publication_time.split(":"))
    start = dt.datetime.combine(dt.date.fromisoformat(date), dt.time(hh, mm), tzinfo=dt.timezone.utc)
    return (start + dt.timedelta(hours=float(sla_hours))).isoformat()


# ---------------------------------------------------------------------------------------------- queue
def build_queue(status: pd.DataFrame, overall: pd.DataFrame, run_id: str, explanations: pd.DataFrame | None = None,
                dates: Iterable[str] | None = None, roles: Roles | None = None) -> pd.DataFrame:
    """One item per flagged indicator-date (AMBER / RED / BREACH) of the run.

    Each item carries the computed status, values, rule fired, top driver,
    escalation tier, SLA deadline, whether a comment and 2LoD approval are needed,
    and the explanation (if any).
    """
    roles = roles or load_roles()
    st = status[status["flagged"].astype(bool)]
    if dates is not None:
        st = st[st["date"].isin(list(dates))]
    ov = overall.set_index("date")
    ex = {}
    if explanations is not None and not explanations.empty:
        ex = {(r["date"], r["indicator_id"]): r for r in explanations.to_dict("records")}
    rows = []
    for r in st.sort_values(["date", "indicator_id"]).to_dict("records"):
        o = ov.loc[r["date"]] if r["date"] in ov.index else None
        tier = int(o["escalation_tier"]) if o is not None else None
        sla_h = float(o["sla_hours"]) if o is not None and o["sla_hours"] == o["sla_hours"] else None
        e = ex.get((r["date"], r["indicator_id"]), {})
        rows.append({"item_id": item_id(run_id, r["date"], r["indicator_id"]), "run_id": run_id, "date": r["date"], "indicator_id": r["indicator_id"],
                     "name": r.get("name"), "computed_status": r["status"], "prior_status": r.get("prior_status"), "value": r.get("value"),
                     "prior_value": r.get("prior_value"), "rule_fired": r.get("rule_fired"), "thresholds_applied": r.get("thresholds_applied"),
                     "top_driver": r.get("top_driver"), "attribution_ref": r.get("attribution_ref"), "overall_state": o["overall_state"] if o is not None else None,
                     "escalation_tier": tier, "sla_hours": sla_h, "sla_due": sla_due(r["date"], sla_h, roles),
                     "requires_2lod_approval": roles.needs_approval("ACKNOWLEDGE", r["status"]), "comment_required": r["status"] in roles.comment_statuses,
                     "explanation_id": e.get("explanation_id"), "explanation_state": e.get("explanation_state"),
                     "explanation_text": e.get("explanation_text"), "explanation_label": e.get("label"), "ai_draft_hash": e.get("output_hash")})
    return pd.DataFrame(rows)


def _events(audit: AuditLog) -> list[dict[str, Any]]:
    """All review-related records from the audit log (decisions, approvals, overrides, revocations), in order."""
    return [r for r in audit.records() if r["event_type"] in ("REVIEW_DECISION", "REVIEW_APPROVAL", "OVERRIDE", "OVERRIDE_REVOKED")]


def queue_state(queue: pd.DataFrame, audit: AuditLog, now: dt.datetime | str | None = None) -> pd.DataFrame:
    """Queue with the review state derived from the audit log: OPEN, AWAITING_2LOD, CLOSED, REJECTED,
    RERUN_REQUESTED; latest decision, governed status, explanation version, SLA met / overdue.

    The state is rebuilt from the audit records every time (event-sourced), so it
    can always be traced back to who did what and when.
    """
    # Step 1: group the review events by queue item, and note which (run, date)
    # pairs have a rerun request.
    now = _utc(now)
    ev = _events(audit)
    by_item: dict[str, list[dict[str, Any]]] = {}
    for r in ev:
        iid = (r.get("details") or {}).get("item_id")
        if iid:
            by_item.setdefault(iid, []).append(r)
    rerun_runs = {(r.get("run_id"), r.get("as_of_date")) for r in ev if r["event_type"] == "REVIEW_DECISION" and r.get("decision") == "RERUN_REQUEST"}
    # Step 2: for each item, the latest decision and its approval decide the state.
    # SLA is met if the first decision came before the deadline; it is missed if no
    # decision exists and the deadline has passed.
    out = []
    for q in queue.to_dict("records"):
        recs = by_item.get(q["item_id"], [])
        decs = [r for r in recs if r["event_type"] == "REVIEW_DECISION"]
        last = decs[-1] if decs else None
        appr = [r for r in recs if r["event_type"] == "REVIEW_APPROVAL" and last is not None and (r.get("details") or {}).get("decision_seq") == last["seq"]]
        if last is None:
            state = "RERUN_REQUESTED" if (q["run_id"], q["date"]) in rerun_runs else "OPEN"
        elif last.get("decision") == "RERUN_REQUEST":
            state = "RERUN_REQUESTED"
        elif (last.get("details") or {}).get("requires_approval") and not appr:
            state = "AWAITING_2LOD"
        elif appr and appr[-1].get("decision") == "REJECT":
            state = "REJECTED"
        else:
            state = "CLOSED"
        edits = [r for r in decs if r.get("decision") == "EDIT_EXPLANATION"]
        gov = governed_status(audit, q["indicator_id"], q["date"], ev)
        sla_met = None
        if q.get("sla_due"):
            first = decs[0] if decs else None
            if first is not None:
                sla_met = _utc(first["decision_timestamp_utc"]) <= _utc(q["sla_due"])
            elif now > _utc(q["sla_due"]):
                sla_met = False
        out.append({**q, "review_state": state, "last_decision": last.get("decision") if last else None, "last_reviewer": last.get("reviewer_id") if last else None,
                    "approval": appr[-1].get("decision") if appr else None, "approver_id": appr[-1].get("approver_id") if appr else None,
                    "explanation_version": 1 + len(edits), "final_explanation_text": edits[-1]["final_explanation_text"] if edits else q.get("explanation_text"),
                    "governed_status": governed_value(q["computed_status"], gov["governed_status"])[0] if gov else None,
                    "override_expiry": gov["override_expiry"] if gov else None,
                    "sla_met": sla_met, "n_decisions": len(decs)})
    return pd.DataFrame(out)


# ---------------------------------------------------------------------------------------------- decisions
def _item_fields(q: Mapping[str, Any]) -> dict[str, Any]:
    """The B.3.5 fields copied from a queue item into every decision record (values, status, rule, thresholds, SLA)."""
    def f(x):
        """A float, or None if missing or not a number."""
        try:
            v = float(x)
        except (TypeError, ValueError):
            return None
        return None if v != v else v

    return {"run_id": q["run_id"], "as_of_date": q["date"], "indicator_id": q["indicator_id"], "entity_scope": "consolidated", "value": f(q.get("value")),
            "prior_value": f(q.get("prior_value")), "computed_status": q["computed_status"], "rule_fired": q.get("rule_fired"),
            "thresholds_applied": {"rules": q.get("thresholds_applied")}, "attribution_ref": q.get("attribution_ref"),
            "escalation_tier": q.get("escalation_tier"), "sla_due": q.get("sla_due")}


def decide(audit: AuditLog, item: Mapping[str, Any], reviewer_id: str, decision: str, comment: str | None = None, *, roles: Roles | None = None,
           now: dt.datetime | str | None = None, new_text: str | None = None, reason_code: str | None = None, justification: str | None = None,
           expiry: str | None = None, governed_status: str | None = None, escalated_to: str | None = None, cfp_stage_recommended: str | None = None,
           notification_refs: list[str] | None = None, synthetic: bool = False) -> dict[str, Any]:
    """Record a 1st-line decision on a queue item (a row of :func:`build_queue` / :func:`queue_state`).

    Why: spec 04 B.3.4. Rules enforced: the reviewer must have role 1LoD; RED and
    BREACH need a written comment; an edit keeps the earlier draft and stores a
    diff (a line-by-line list of changes); an override needs a reason code (from
    controls/audit.py REASON_CODES), a justification, an expiry not in the past and
    a governed status different from the computed one.
    Output: the new audit record.

    Reading tip: the ``*`` in the parameter list means every parameter after it
    must be given by name (``roles=...``), not by position.
    """
    # Step 1: check the decision word, the reviewer's role and the comment rule.
    roles = roles or load_roles()
    now = _utc(now)
    if decision not in DECISIONS:
        raise ReviewError(f"decision must be one of {DECISIONS}")
    role = roles.role(reviewer_id)
    if role != "1LoD":
        raise ReviewError(f"{reviewer_id} has role {role}; review decisions are taken by the 1st line (1LoD); the 2nd line approves")
    status = item["computed_status"]
    if status in roles.comment_statuses and not (comment and comment.strip()):
        raise ReviewError(f"a written comment is required for {status} flags (B.3.4)")
    # Step 2: build the record fields; each decision type adds its own (Steps 3 to 5).
    f = _item_fields(item)
    details: dict[str, Any] = {"item_id": item["item_id"], "synthetic": bool(synthetic), "requires_approval": roles.needs_approval(decision, status),
                               "roles_version": roles.version, "explanation_id": item.get("explanation_id")}
    prior_text = item.get("final_explanation_text") or item.get("explanation_text") or ""
    version = int(item.get("explanation_version") or 1)
    extra: dict[str, Any] = {}
    # Step 3: EDIT_EXPLANATION, store the new text as version n+1, the old text and
    # the AI / template draft as blobs (stored copies referenced by hash), and the diff.
    if decision == "EDIT_EXPLANATION":
        if not new_text or not new_text.strip():
            raise ReviewError("EDIT_EXPLANATION needs the new text")
        diff = "\n".join(difflib.unified_diff(prior_text.splitlines(), new_text.splitlines(), fromfile=f"v{version}", tofile=f"v{version + 1}", lineterm=""))
        extra.update(final_explanation_text=new_text, explanation_version=version + 1, edited_by_human=True,
                     ai_draft_ref=audit.put_blob(item.get("explanation_text") or ""))
        details.update(diff=diff, previous_text_blob=audit.put_blob(prior_text), ai_draft_hash=item.get("ai_draft_hash"))
    else:
        extra.update(final_explanation_text=prior_text or None, explanation_version=version, edited_by_human=version > 1)
    # Step 4: ESCALATE, to the next tier on the escalation route (or the named person).
    if decision == "ESCALATE":
        tier = int(item.get("escalation_tier") or 0)
        extra["escalated_to"] = escalated_to or roles.escalation_route.get(min(tier + 1, max(roles.escalation_route or {1: ""})), "next tier")
        extra["cfp_stage_recommended"] = cfp_stage_recommended
    elif cfp_stage_recommended:
        extra["cfp_stage_recommended"] = cfp_stage_recommended
    # Step 5: OVERRIDE_STATUS, validated here but effective only after 2LoD approval.
    if decision == "OVERRIDE_STATUS":
        if reason_code not in REASON_CODES:
            raise ReviewError(f"reason_code must be one of {REASON_CODES}")
        if not justification or not justification.strip():
            raise ReviewError("an override needs a written justification")
        if governed_status not in GOVERNABLE_STATUSES or governed_status == status:
            raise ReviewError(f"governed status must be one of {GOVERNABLE_STATUSES} and differ from the computed status {status}")
        if not expiry:
            raise ReviewError("an override needs an expiry date")
        exp = dt.date.fromisoformat(expiry)
        if exp < dt.date.fromisoformat(item["date"]) or exp < now.date():
            raise ReviewError(f"override expiry {expiry} is before the as-of date or the decision date")
        extra.update(reason_code=reason_code, justification=justification, override_expiry=expiry, governed_status=governed_status)
        details["proposed_governed_status"] = governed_status
    elif reason_code:
        extra["reason_code"] = reason_code
    if decision == "RERUN_REQUEST":
        details["invalidates"] = {"run_id": item["run_id"], "as_of_date": item["date"]}
    if notification_refs:
        extra["notification_refs"] = list(notification_refs)
    # Step 6: append the decision to the audit log.
    # Reading tip: ``**f, **extra`` passes every key of the two dicts as named arguments.
    sla_met = None if not item.get("sla_due") else now <= _utc(item["sla_due"])
    return audit.append("REVIEW_DECISION", f"{decision} {item['indicator_id']} {item['date']} ({status}) by {reviewer_id}" + (" [SYNTHETIC]" if synthetic else ""),
                        actor=reviewer_id, actor_role=role, reviewer_id=reviewer_id, reviewer_role=role, decision=decision, comment=comment,
                        decision_timestamp_utc=now.isoformat(), sla_met=sla_met, details=details, **f, **extra)


def approve(audit: AuditLog, item: Mapping[str, Any], approver_id: str, decision: str = "APPROVE", comment: str | None = None, *,
            roles: Roles | None = None, now: dt.datetime | str | None = None, synthetic: bool = False) -> list[dict[str, Any]]:
    """2nd-line approval / rejection of the item's latest decision that requires approval. An approved
    override writes an ``OVERRIDE`` record (governed status beside the computed status).

    Why: maker-checker, spec 04 B.3.7 control C4. Rules enforced: the approver has
    role 2LoD, is not the person who made the decision, the latest decision needs
    approval and has not been approved or rejected already, and a rejection has a
    comment.
    """
    roles = roles or load_roles()
    now = _utc(now)
    if decision not in APPROVAL_DECISIONS:
        raise ReviewError(f"approval decision must be one of {APPROVAL_DECISIONS}")
    role = roles.role(approver_id)
    if role != "2LoD":
        raise ReviewError(f"{approver_id} has role {role}; approvals require the 2nd line (2LoD)")
    decs = [r for r in audit.records() if r["event_type"] == "REVIEW_DECISION" and (r.get("details") or {}).get("item_id") == item["item_id"]]
    if not decs:
        raise ReviewError("nothing to approve: no decision recorded for this item")
    last = decs[-1]
    if not (last.get("details") or {}).get("requires_approval"):
        raise ReviewError(f"the latest decision ({last['decision']}) does not require 2nd-line approval")
    done = [r for r in audit.records() if r["event_type"] == "REVIEW_APPROVAL" and (r.get("details") or {}).get("decision_seq") == last["seq"]]
    if done:
        raise ReviewError(f"decision seq {last['seq']} already {done[-1]['decision']}")
    if approver_id == last.get("reviewer_id"):
        raise ReviewError("separation of duties: the approver must be a different person from the reviewer (maker-checker, B.3.7 C4)")
    if decision == "REJECT" and not (comment and comment.strip()):
        raise ReviewError("a rejection needs a comment")
    ts = now.isoformat()
    common = {k: last.get(k) for k in ("run_id", "as_of_date", "indicator_id", "entity_scope", "value", "prior_value", "computed_status", "rule_fired",
                                         "thresholds_applied", "attribution_ref", "escalation_tier", "sla_due", "final_explanation_text", "explanation_version")}
    items: list[tuple[str, str, Mapping[str, Any]]] = [(
        "REVIEW_APPROVAL", f"{decision} of {last['decision']} on {item['indicator_id']} {item['date']} by {approver_id}" + (" [SYNTHETIC]" if synthetic else ""),
        {**common, "actor": approver_id, "actor_role": role, "approver_id": approver_id, "approval_timestamp_utc": ts, "decision": decision, "comment": comment,
         "reviewer_id": last.get("reviewer_id"), "reviewer_role": last.get("reviewer_role"),
         "governed_status": last.get("governed_status") if decision == "APPROVE" else None, "override_expiry": last.get("override_expiry"),
         "reason_code": last.get("reason_code"), "justification": last.get("justification"),
         "details": {"item_id": item["item_id"], "decision_seq": last["seq"], "decision_record_hash": last["record_hash"], "synthetic": bool(synthetic)}})]
    if decision == "APPROVE" and last["decision"] == "OVERRIDE_STATUS":
        items.append(("OVERRIDE", f"override of EWS:{item['indicator_id']}: {last['reason_code']} ({last['computed_status']} -> {last['governed_status']})",
                      {"override_target": f"EWS:{item['indicator_id']}", "value": last.get("value"), "computed_status": last["computed_status"],
                       "governed_value": last["governed_status"], "governed_status": last["governed_status"], "reason_code": last["reason_code"],
                       "justification": last["justification"], "override_expiry": last["override_expiry"], "actor": last["reviewer_id"],
                       "approver_id": approver_id, "approval_timestamp_utc": ts, "as_of_date": item["date"], "run_id": last.get("run_id"),
                       "indicator_id": item["indicator_id"], "details": {"item_id": item["item_id"], "decision_seq": last["seq"], "synthetic": bool(synthetic),
                                                                       "effective_from": item["date"]}}))
    return audit.append_many(items)


def record_cfp_stage(audit: AuditLog, item: Mapping[str, Any], actor_id: str, stage: str, comment: str, *, roles: Roles | None = None,
                     now: dt.datetime | str | None = None, notification_refs: list[str] | None = None, synthetic: bool = False) -> dict[str, Any]:
    """Record a CFP stage *entered by a human* with the CFP_AUTHORITY role. The system never sets a stage itself.

    CFP means contingency funding plan; its stages are decided by the people the
    plan names (Decision D-99). The record is marked ``entered_by_human``.
    """
    roles = roles or load_roles()
    now = _utc(now)
    role = roles.role(actor_id)
    if role != "CFP_AUTHORITY":
        raise ReviewError(f"{actor_id} has role {role}; only a decision-maker named in the CFP (CFP_AUTHORITY) can record a CFP stage")
    if not stage or not comment:
        raise ReviewError("stage and comment are required")
    return audit.append("REVIEW_DECISION", f"CFP stage entered by {actor_id}: {stage}" + (" [SYNTHETIC]" if synthetic else ""), actor=actor_id, actor_role=role,
                        reviewer_id=actor_id, reviewer_role=role, decision="RECORD_CFP_STAGE", comment=comment, decision_timestamp_utc=now.isoformat(),
                        cfp_stage_declared=stage, notification_refs=list(notification_refs or []), as_of_date=item["date"], run_id=item.get("run_id"),
                        indicator_id=item.get("indicator_id"), computed_status=item.get("computed_status"), escalation_tier=item.get("escalation_tier"),
                        details={"item_id": item.get("item_id"), "synthetic": bool(synthetic), "entered_by_human": True, "requires_approval": False})


def sign_off_assumption_change(audit: AuditLog, change_record: Mapping[str, Any], reviewer_id: str, approver_id: str, comment: str, *,
                               roles: Roles | None = None, now: dt.datetime | str | None = None, synthetic: bool = False) -> list[dict[str, Any]]:
    """Reviewer (1LoD) acknowledgement and 2LoD approval of an ASSUMPTION_CHANGE record (e.g. the band widening).

    Used for interim compensating control IC-01 (Decision D-104). Writes two
    linked audit records: the acknowledgement and the approval.
    """
    roles = roles or load_roles()
    now = _utc(now)
    if roles.role(reviewer_id) != "1LoD" or roles.role(approver_id) != "2LoD" or reviewer_id == approver_id:
        raise ReviewError("assumption sign-off needs a 1LoD reviewer and a different 2LoD approver")
    iid = "ASSUMPTION:" + str((change_record.get("details") or {}).get("sha256", ""))[:16]
    base = {"assumptions_version": change_record.get("assumptions_version"), "comment": comment, "decision_timestamp_utc": now.isoformat()}
    d = audit.append("REVIEW_DECISION", f"ACKNOWLEDGE assumption change seq {change_record['seq']} by {reviewer_id}" + (" [SYNTHETIC]" if synthetic else ""),
                     actor=reviewer_id, actor_role="1LoD", reviewer_id=reviewer_id, reviewer_role="1LoD", decision="ACKNOWLEDGE", **base,
                     details={"item_id": iid, "assumption_change_seq": change_record["seq"], "assumption_change_hash": change_record["record_hash"],
                              "requires_approval": True, "synthetic": bool(synthetic), **{k: (change_record.get("details") or {}).get(k)
                                                                                          for k in ("control_id", "issue_id", "inventory_id", "reason")}})
    a = audit.append("REVIEW_APPROVAL", f"APPROVE of assumption change seq {change_record['seq']} by {approver_id}" + (" [SYNTHETIC]" if synthetic else ""),
                     actor=approver_id, actor_role="2LoD", approver_id=approver_id, approval_timestamp_utc=now.isoformat(), decision="APPROVE",
                     reviewer_id=reviewer_id, reviewer_role="1LoD", comment=comment, assumptions_version=change_record.get("assumptions_version"),
                     details={"item_id": iid, "decision_seq": d["seq"], "decision_record_hash": d["record_hash"], "synthetic": bool(synthetic)})
    return [d, a]


# ---------------------------------------------------------------------------------------------- governed status, log
def governed_status(audit: AuditLog, indicator_id: str, date: str, events: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The approved, unexpired, unrevoked override of ``EWS:<indicator>`` in force on ``date``.

    Example: an override approved effective 2026-12-08 with expiry 2026-12-15 is in
    force on 2026-12-10, unless an OVERRIDE_REVOKED record follows it.
    """
    target = f"EWS:{indicator_id}"
    d = dt.date.fromisoformat(date)
    best = None
    for r in events if events is not None else _events(audit):
        if r.get("override_target") != target:
            continue
        if r["event_type"] == "OVERRIDE_REVOKED":
            best = None
            continue
        if r["event_type"] == "OVERRIDE":
            start = dt.date.fromisoformat((r.get("details") or {}).get("effective_from") or r.get("as_of_date") or date)
            if start <= d <= dt.date.fromisoformat(r["override_expiry"]):
                best = r
    return best


def governed_value(computed_status: str, override_status: str | None) -> tuple[str, str | None]:
    """The governed status an override may publish, and any annotation it leaves instead.

    Why: a regulatory-minimum BREACH (LCR or NSFR below 100%, or a Reg YY buffer
    shortfall on approved parameters) is a fact, not a judgment, and the CFP
    trigger of 12 CFR 252.34(f)(2)(i)(C) is keyed to the computed status. An
    override may annotate a BREACH but not downgrade it (register Q-061,
    Decision D-142). Other statuses can be overridden as before (D-107).
    Example: computed BREACH, override RED -> ("BREACH", "override to RED not
    applied: ..."); computed RED, override AMBER -> ("AMBER", None).
    """
    if override_status is None:
        return computed_status, None
    if computed_status == "BREACH" and override_status != "BREACH":
        return "BREACH", f"override to {override_status} not applied: a regulatory-minimum BREACH may be annotated, not downgraded (D-142)"
    return override_status, None


def governed_status_table(status: pd.DataFrame, audit: AuditLog) -> pd.DataFrame:
    """Computed status (unchanged) with the governed status beside it.

    Without an override in force, the governed status equals the computed status.
    A BREACH is never governed below BREACH (:func:`governed_value`, D-142), and
    ``cfp_trigger`` marks a computed BREACH, the state the CFP trigger is keyed to.
    """
    ev = _events(audit)
    out = status[["date", "indicator_id", "status"]].rename(columns={"status": "computed_status"}).copy()
    gov, exp, reason, note = [], [], [], []
    for r in out.itertuples(index=False):
        g = governed_status(audit, r.indicator_id, r.date, ev) if any(e.get("override_target") == f"EWS:{r.indicator_id}" for e in ev) else None
        value, ann = governed_value(r.computed_status, g["governed_status"] if g else None)
        gov.append(value)
        note.append(ann)
        exp.append(g["override_expiry"] if g else None)
        reason.append(g["reason_code"] if g else None)
    out["governed_status"] = gov
    out["override_active"] = [e is not None for e in exp]
    out["override_expiry"] = exp
    out["override_reason_code"] = reason
    out["override_note"] = note
    out["cfp_trigger"] = out["computed_status"] == "BREACH"
    # A status driven only by the deposit-baseline band rules is excluded from
    # CFP-trigger logic while the use limit is on (Decision D-158).
    if "cfp_trigger_excluded" in status.columns:
        out["cfp_trigger"] &= ~status["cfp_trigger_excluded"].astype(str).str.lower().eq("true").to_numpy()
    return out


def review_log(audit: AuditLog) -> pd.DataFrame:
    """The sign-off log (B.3.5 fields) from the audit log: decisions, approvals, overrides."""
    rows = []
    for r in _events(audit):
        d = r.get("details") or {}
        row = {k: r.get(k) for k in SIGN_OFF_COLUMNS if k in r}
        row.update(item_id=d.get("item_id"), synthetic=bool(d.get("synthetic")))
        for k in ("thresholds_applied", "notification_refs"):
            if row.get(k) is not None and not isinstance(row[k], str):
                row[k] = str(row[k])
        rows.append(row)
    return pd.DataFrame(rows, columns=SIGN_OFF_COLUMNS)
