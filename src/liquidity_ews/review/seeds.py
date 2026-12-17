"""SYNTHETIC example reviewer decisions for the stress window (so the workbook's review sheets have content).

Plain-English summary:
    Writes a fixed script of made-up reviewer actions (acknowledgments,
    escalations, an edit, an approved and a rejected override, a rerun request and
    one CFP stage entered by the authorized user) into the audit log, so that the
    review sheets and the sign-off log show every kind of event. Each record is
    clearly marked synthetic. They go through the same rules as real decisions
    (:mod:`.workflow`), so a scripted step that breaks a rule fails the same way.
    It is test and demonstration data only.

How it fits:
    Called by ``review seed`` (cli_step4.py) and the workbook / test set-up.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews review seed``

Details:

Every record written here carries ``details.synthetic = true`` and ``[SYNTHETIC]`` in its summary, and every
comment starts with ``[SYNTHETIC EXAMPLE]``. The users are the placeholder identities of ``config/review.yaml``.
Decision timestamps are set on the as-of dates (inside / outside the SLA on purpose); the audit records' own
``timestamp_utc`` is the real time of writing."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd

from ..controls.audit import AuditLog
from . import workflow as W

# Prefix added to every seeded comment, so no one mistakes it for a real review.
TAG = "[SYNTHETIC EXAMPLE] "


def _at(date: str, hhmm: str, days: int = 0) -> dt.datetime:
    """UTC timestamp at ``hhmm`` on ``date`` plus ``days``. Example: ``_at("2026-11-04", "05:30", 1)`` is 2026-11-05 05:30 UTC."""
    h, m = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(dt.date.fromisoformat(date) + dt.timedelta(days=days), dt.time(h, m), tzinfo=dt.timezone.utc)


def _item(q: pd.DataFrame, date: str, ind: str) -> dict[str, Any] | None:
    """The queue item for one date and indicator, or None if that indicator was not flagged that day."""
    x = q[(q["date"] == date) & (q["indicator_id"] == ind)]
    return x.iloc[0].to_dict() if len(x) else None


def already_seeded(audit: AuditLog) -> bool:
    """Whether the log already holds the scripted synthetic review decisions (so a rebuild must not write them again).

    Why: the audit log only grows (CLAUDE.md rule 7), so each rerun of the seed used to add the
    same example decisions again; they appeared three times on the Review tab (Decision D-177).
    Example: after one ``review seed`` this is True; a fresh log gives False.
    """
    return any(r["event_type"] in ("REVIEW_DECISION", "REVIEW_APPROVAL") and (r.get("details") or {}).get("synthetic")
               and str(r.get("comment") or "").startswith(TAG) and not str((r.get("details") or {}).get("item_id") or "").startswith("ASSUMPTION:")
               for r in audit.records())


def seed(audit: AuditLog, queue: pd.DataFrame, roles: W.Roles | None = None, band_change_record: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Write the synthetic decisions whose items exist in ``queue``; returns the records written (none if already seeded, D-177)."""
    roles = roles or W.load_roles()
    out: list[dict[str, Any]] = []
    if already_seeded(audit):
        return out

    def state(date, ind):
        """The item's current review state, rebuilt from the audit log (None if not in the queue)."""
        it = _item(queue, date, ind)
        if it is None:
            return None
        s = W.queue_state(pd.DataFrame([it]), audit, now=_at(date, "23:59", 3))
        return s.iloc[0].to_dict()

    # The script: for each (date, indicator), a list of steps
    # (kind, user, decision, keyword arguments, time hh:mm, days after the as-of date).
    # Some times are deliberately after the SLA deadline so the log shows misses.
    plan = [
        # (date, indicator, steps)
        ("2026-11-04", "EWI-01", [("decide", "t.reviewer1", "ACKNOWLEDGE", {"comment": "LCR below the 110% internal target on the first stress day; deposit outflows noted. Monitoring daily."}, "05:30", 1)]),
        ("2026-11-06", "EWI-02", [("decide", "t.reviewer1", "ESCALATE", {"comment": "Second consecutive day of LCR decline; escalated to Liquidity Risk for heightened monitoring."}, "04:10", 1)]),
        ("2026-11-09", "EWI-01", [
            ("decide", "t.reviewer1", "EDIT_EXPLANATION", {"comment": "Explanation edited to add the funding-desk context.",
                                                           "new_text": "LCR is RED (below the 105% early-warning floor). Retail and operational deposit outflows "
                                                                       "and lower HQLA drive the decline; see the attribution table. Funding desk confirms no "
                                                                       "data issue."}, "06:40", 1),
            ("approve", "lr.approver1", "APPROVE", {"comment": "2nd line concurs with the RED flag and the edited explanation."}, "08:00", 1)]),
        ("2026-11-09", "EWI-23", [
            ("decide", "t.reviewer2", "OVERRIDE_STATUS", {"comment": "Collateral call spike is a one-off settlement timing difference.", "reason_code": "TIMING_ONE_OFF",
                                                          "justification": "Variation margin returned T+1 by the CCP (settlement timing); disputes resolved the same day.",
                                                          "governed_status": "AMBER", "expiry": "2026-11-13"}, "23:15", 0),
            ("approve", "lr.approver2", "APPROVE", {"comment": "Approved for 4 days; re-assess if calls persist."}, "00:30", 1)]),
        ("2026-11-12", "EWI-03", [("decide", "t.reviewer2", "ACKNOWLEDGE", {"comment": "NSFR below the 110% amber level; ASF from wholesale funding falling."}, "10:00", 1)]),
        ("2026-12-01", "EWI-04", [
            ("decide", "t.reviewer1", "ESCALATE", {"comment": "NSFR down more than 5pp over 20 days; escalated to ALCO chair / Treasurer.",
                                                   "cfp_stage_recommended": "Stage 2 - alert (reviewer recommendation; human-entered)"}, "23:20", 0),
            ("approve", "lr.approver1", "APPROVE", {"comment": "2nd line concurs with escalation."}, "23:45", 0)]),
        ("2026-12-07", "EWI-01", [
            ("decide", "t.reviewer2", "OVERRIDE_STATUS", {"comment": "Request to treat the LCR breach as a data error pending reconciliation.", "reason_code": "DATA_ERROR",
                                                          "justification": "Suspected late booking of an inflow.", "governed_status": "RED", "expiry": "2026-12-08"}, "22:30", 0),
            ("approve", "lr.approver2", "REJECT", {"comment": "Rejected: reconciliation passed; no evidence of a data error. The BREACH stands."}, "22:40", 0),
            ("decide", "t.reviewer1", "ESCALATE", {"comment": "LCR below 100%: escalated to the liquidity stress event management team; regulatory notification process started.",
                                                   "escalated_to": "Liquidity stress event management team", "notification_refs": ["SYN-NOTIF-0001"],
                                                   "cfp_stage_recommended": "Stage 3 (reviewer recommendation; human-entered)"}, "22:50", 0),
            ("approve", "lr.approver1", "APPROVE", {"comment": "2nd line concurs; event management team convened."}, "23:20", 0),
            ("cfp", "cfp.authority", "Stage 3 - CFP invoked (entered by the authorized decision-maker; synthetic)",
             {"comment": "Decision recorded from the event management team meeting minutes.", "notification_refs": ["SYN-NOTIF-0001"]}, "23:55", 0)]),
        ("2026-12-09", "EWI-03", [("decide", "t.reviewer2", "RERUN_REQUEST", {"comment": "NSFR RED: re-run requested after a late S.L adjustment (original run kept)."}, "23:30", 0)]),
        ("2026-12-10", "EWI-01", [("decide", "t.reviewer1", "ACKNOWLEDGE", {"comment": "LCR back above 100% but RED; awaiting 2nd-line sign-off."}, "23:10", 0)]),
    ]
    for date, ind, steps in plan:
        for kind, user, what, kw, hhmm, days in steps:
            it = state(date, ind)
            if it is None:
                break
            kw = dict(kw)
            if "comment" in kw:
                kw["comment"] = TAG + kw["comment"]
            now = _at(date, hhmm, days)
            # seeds adapt to the data they are written against (e.g. the short test history): skip a step whose
            # precondition does not hold instead of failing
            if kind == "approve" and it["review_state"] != "AWAITING_2LOD":
                continue
            if kind == "decide" and kw.get("governed_status") == it["computed_status"]:
                break
            if kind == "decide":
                out.append(W.decide(audit, it, user, what, roles=roles, now=now, synthetic=True, **kw))
            elif kind == "approve":
                out.extend(W.approve(audit, it, user, what, kw.get("comment"), roles=roles, now=now, synthetic=True))
            else:
                out.append(W.record_cfp_stage(audit, it, user, what, kw["comment"], roles=roles, now=now, notification_refs=kw.get("notification_refs"), synthetic=True))
    if band_change_record is not None:
        from ..forecast.band_calibration import INTERIM_CONTROL_LABEL

        out.extend(W.sign_off_assumption_change(audit, band_change_record, "t.reviewer1", "lr.approver1",
                                                TAG + "Deposit-baseline band widening (band_inflation 1.25) accepted as an " + INTERIM_CONTROL_LABEL + ".",
                                                roles=roles, now=_at("2026-12-10", "12:00"), synthetic=True))
    return out
