"""Reviewer workflow (step 4, spec 04 B.3.4 - B.3.6): review queue, decisions, 2nd-line approvals,
separation of duties, SLA, governed status beside the computed status, and the sign-off log.

Plain-English summary:
    This package (a folder of related Python modules) is where people act on the
    early-warning flags: a first-line reviewer (1LoD) acknowledges, edits the
    explanation, escalates, proposes a status override or asks for a rerun; a
    different second-line user (2LoD) approves or rejects where required. Every
    action is a new record in the audit log, so nothing is ever overwritten. The
    computed status is never changed; an approved override is shown beside it as
    the "governed status". SLA means service level agreement (the deadline for a
    first review).

    "Event-sourced" (below) means the current state is not stored anywhere; it is
    rebuilt each time by replaying the list of recorded events.

Regulatory basis:
    Spec 04 B.3.4 to B.3.7 (control C4, maker-checker); Decision D-107 (review
    workflow) in docs/decisions.md.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews review list --date 2026-12-10``

State is event-sourced from the hash-chained audit log (``REVIEW_DECISION`` / ``REVIEW_APPROVAL`` /
``OVERRIDE`` records); nothing is updated in place. The system never declares a CFP stage: it records a
stage only when a user with the ``CFP_AUTHORITY`` role enters one."""

# The names re-exported here form the package's public interface (``__all__``),
# so callers can write ``from liquidity_ews.review import decide``.
from .workflow import (APPROVAL_DECISIONS, DECISIONS, ReviewError, Roles, approve, build_queue, decide, governed_status_table, item_id, load_roles,
                       queue_state, record_cfp_stage, review_log, sign_off_assumption_change)

__all__ = ["APPROVAL_DECISIONS", "DECISIONS", "ReviewError", "Roles", "approve", "build_queue", "decide", "governed_status_table", "item_id", "load_roles",
           "queue_state", "record_cfp_stage", "review_log", "sign_off_assumption_change"]
