"""Step 4 reviewer workflow: decisions, separation of duties, override with a distinct 2LoD approver, expiry,
governed vs computed status, SLA, CFP stage only by a human, audit chain intact, synthetic seeds.

Why it matters to a reviewer:
    The review workflow is a control: a person on the first line decides, a
    different person on the second line approves, the computed status is never
    changed, and only a named authority can record a CFP stage (Decision D-107).
    These tests try each forbidden action and check it is refused, and that the
    audit chain stays intact.
"""

from __future__ import annotations

import pandas as pd
import pytest

from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.review import seeds
from liquidity_ews.review import workflow as W


def _status():
    """Helper: a small status history and overall state for two indicators over four dates."""
    rows = []
    for d, s in (("2026-11-09", "RED"), ("2026-11-10", "RED"), ("2026-11-13", "RED"), ("2026-11-16", "RED")):
        rows.append({"date": d, "indicator_id": "EWI-23", "name": "Derivatives collateral", "status": s, "prior_status": "AMBER", "flagged": True,
                     "status_changed": False, "value": 0.05, "prior_value": 0.04, "rule_fired": "EWI-23.R1", "thresholds_applied": "{}", "top_driver": "product O.O.2",
                     "attribution_ref": "abc"})
        rows.append({"date": d, "indicator_id": "EWI-24", "name": "OBS draws", "status": "AMBER", "prior_status": "GREEN", "flagged": True, "status_changed": True,
                     "value": 0.03, "prior_value": 0.01, "rule_fired": "EWI-24.A1", "thresholds_applied": "{}", "top_driver": "product O.O.4", "attribution_ref": "def"})
    st = pd.DataFrame(rows)
    ov = pd.DataFrame([{"date": d, "overall_state": "RED", "escalation_tier": 2, "sla_hours": 2.0} for d in st["date"].unique()])
    return st, ov


@pytest.fixture()
def env(tmp_path):
    """Fixture: an empty audit log, a review queue, the status table and the roles."""
    st, ov = _status()
    q = W.build_queue(st, ov, "run-1")
    return AuditLog(tmp_path), q, st, W.load_roles()


def _item(a, q, date, ind):
    """Helper: the current state of one queue item."""
    return W.queue_state(q[(q["date"] == date) & (q["indicator_id"] == ind)], a).iloc[0].to_dict()


def test_queue_items_sla_and_approval_flags(env):
    """Proves that the queue has one item per flag with the right SLA deadline and approval and comment flags."""
    a, q, st, roles = env
    assert len(q) == 8
    it = q[(q["indicator_id"] == "EWI-23")].iloc[0]
    assert it["requires_2lod_approval"] and it["comment_required"] and it["sla_due"] == "2026-11-10T00:00:00+00:00"
    assert not q[q["indicator_id"] == "EWI-24"].iloc[0]["requires_2lod_approval"]


def test_override_needs_distinct_2lod_approver_and_keeps_computed_status(env):
    """Proves that an override takes effect only after a different 2LoD approver, and the computed status stays unchanged beside it."""
    a, q, st, roles = env
    it = _item(a, q, "2026-11-09", "EWI-23")
    kw = dict(comment="settlement timing", reason_code="TIMING_ONE_OFF", justification="VM returned T+1", governed_status="AMBER", expiry="2026-11-13",
              roles=roles, now="2026-11-09T23:00:00+00:00")
    with pytest.raises(W.ReviewError):  # the 2nd line cannot take the 1st-line decision
        W.decide(a, it, "lr.approver1", "OVERRIDE_STATUS", **kw)
    with pytest.raises(W.ReviewError):  # reason code required
        W.decide(a, it, "t.reviewer1", "OVERRIDE_STATUS", **{**kw, "reason_code": "BECAUSE"})
    with pytest.raises(W.ReviewError):  # expiry before the as-of date
        W.decide(a, it, "t.reviewer1", "OVERRIDE_STATUS", **{**kw, "expiry": "2026-11-01"})
    with pytest.raises(W.ReviewError):  # comment required on RED
        W.decide(a, it, "t.reviewer1", "ACKNOWLEDGE", roles=roles)
    d = W.decide(a, it, "t.reviewer1", "OVERRIDE_STATUS", **kw)
    assert d["governed_status"] == "AMBER" and d["computed_status"] == "RED" and d["sla_met"] is True
    it = _item(a, q, "2026-11-09", "EWI-23")
    assert it["review_state"] == "AWAITING_2LOD" and it["governed_status"] is None  # not in force before approval
    with pytest.raises(W.ReviewError):  # a 1LoD user cannot approve
        W.approve(a, it, "t.reviewer2", roles=roles)
    with pytest.raises(W.ReviewError):  # unknown / self-declared user not in the role config
        W.approve(a, it, "someone.else", roles=roles)
    recs = W.approve(a, it, "lr.approver1", "APPROVE", "ok", roles=roles, now="2026-11-09T23:30:00+00:00")
    assert [r["event_type"] for r in recs] == ["REVIEW_APPROVAL", "OVERRIDE"]
    assert recs[1]["approver_id"] == "lr.approver1" and recs[1]["actor"] == "t.reviewer1"
    with pytest.raises(W.ReviewError):  # cannot approve twice
        W.approve(a, it, "lr.approver2", roles=roles)
    g = W.governed_status_table(st, a).set_index(["date", "indicator_id"])
    # governed status beside the computed one, in force from the item date to the expiry; computed never changed
    assert g.loc[("2026-11-09", "EWI-23"), "computed_status"] == "RED" and g.loc[("2026-11-09", "EWI-23"), "governed_status"] == "AMBER"
    assert g.loc[("2026-11-13", "EWI-23"), "governed_status"] == "AMBER"
    assert g.loc[("2026-11-16", "EWI-23"), "governed_status"] == "RED" and not g.loc[("2026-11-16", "EWI-23"), "override_active"]  # expired
    assert (st["status"] == _status()[0]["status"]).all()
    assert a.verify_chain().ok


def test_reviewer_cannot_approve_own_decision(env, tmp_path):
    """Proves that a reviewer cannot approve their own decision (maker-checker), even if later given a 2LoD role."""
    a, q, st, _ = env
    import yaml

    cfg = yaml.safe_load(open(W.DEFAULT_CONFIG))
    cfg["users"]["dual.hat"] = {"role": "1LoD"}
    p = tmp_path / "roles.yaml"
    p.write_text(yaml.safe_dump(cfg))
    roles = W.load_roles(p)
    it = _item(a, q, "2026-11-10", "EWI-23")
    W.decide(a, it, "dual.hat", "ACKNOWLEDGE", "seen", roles=roles)
    cfg["users"]["dual.hat"] = {"role": "2LoD"}  # even if the same person later holds a 2LoD role
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(W.ReviewError, match="separation of duties"):
        W.approve(a, _item(a, q, "2026-11-10", "EWI-23"), "dual.hat", roles=W.load_roles(p))


def test_edit_explanation_is_versioned_with_diff_and_ai_draft_retained(env):
    """Proves that an edited explanation becomes version 2 with a stored diff, and the AI draft is kept."""
    a, q, _, roles = env
    q = q.copy()
    q["explanation_text"] = "[AI-drafted; not reviewed] Draft v1."
    it = W.queue_state(q[(q["date"] == "2026-11-09") & (q["indicator_id"] == "EWI-24")], a).iloc[0].to_dict()
    r = W.decide(a, it, "t.reviewer2", "EDIT_EXPLANATION", "clarified", new_text="Reviewed text v2.", roles=roles)
    assert r["explanation_version"] == 2 and r["edited_by_human"] is True and r["final_explanation_text"] == "Reviewed text v2."
    assert a.get_blob(r["ai_draft_ref"]).decode() == "[AI-drafted; not reviewed] Draft v1."
    assert "-[AI-drafted; not reviewed] Draft v1." in r["details"]["diff"] and "+Reviewed text v2." in r["details"]["diff"]
    it = W.queue_state(q[(q["date"] == "2026-11-09") & (q["indicator_id"] == "EWI-24")], a).iloc[0].to_dict()
    assert it["explanation_version"] == 2 and it["review_state"] == "CLOSED"


def test_escalation_rerun_and_cfp_stage_only_by_human_authority(env):
    """Proves escalation and rerun requests, and that only a CFP_AUTHORITY user can record a CFP stage."""
    a, q, _, roles = env
    it = _item(a, q, "2026-11-10", "EWI-24")
    r = W.decide(a, it, "t.reviewer1", "ESCALATE", "worsening", roles=roles, now="2026-11-11T05:00:00+00:00")
    assert r["escalated_to"] == "Liquidity stress event management team" and r["sla_met"] is False and r["cfp_stage_declared"] is None
    with pytest.raises(W.ReviewError):
        W.record_cfp_stage(a, it, "t.reviewer1", "Stage 2", "not allowed", roles=roles)
    c = W.record_cfp_stage(a, it, "cfp.authority", "Stage 2 - alert", "minutes ref", roles=roles)
    assert c["cfp_stage_declared"] == "Stage 2 - alert" and c["details"]["entered_by_human"]
    it2 = _item(a, q, "2026-11-13", "EWI-24")
    W.decide(a, it2, "t.reviewer2", "RERUN_REQUEST", "late data", roles=roles)
    s = W.queue_state(q, a)
    assert set(s.loc[s["date"] == "2026-11-13", "review_state"]) == {"RERUN_REQUESTED"}
    assert "RERUN_REQUESTED" not in set(s.loc[s["date"] == "2026-11-16", "review_state"])
    log = W.review_log(a)
    for f in ("reviewer_id", "reviewer_role", "decision", "decision_timestamp_utc", "sla_due", "sla_met", "governed_status", "approver_id",
              "escalation_tier", "cfp_stage_declared", "record_hash", "prev_hash", "attribution_ref", "computed_status", "thresholds_applied"):
        assert f in log.columns
    assert a.verify_chain().ok


def test_synthetic_seeds_are_labelled_and_chain_intact(ews_history, tmp_path):
    """Proves that seeded decisions are labelled synthetic and the audit chain still verifies."""
    res, _ = ews_history
    q = W.build_queue(res.status, res.overall, res.run_id)
    a = AuditLog(tmp_path)
    recs = seeds.seed(a, q)
    for r in recs:
        assert r["details"]["synthetic"] is True and "[SYNTHETIC]" in r["summary"]
        if r.get("comment"):
            assert r["comment"].startswith(seeds.TAG)
    assert a.verify_chain().ok


def test_band_widening_sign_off_in_reviewer_data(tmp_path):
    """Proves that the band-widening assumption change (IC-01) is acknowledged by 1LoD and approved by a different 2LoD user."""
    from liquidity_ews.forecast.band_calibration import INTERIM_CONTROL_LABEL

    a = AuditLog(tmp_path)
    chg = a.append("ASSUMPTION_CHANGE", "band widening", assumptions_version="BL-v2", details={"sha256": "0" * 64, "control_id": "IC-01", "reason": INTERIM_CONTROL_LABEL})
    d, ap = W.sign_off_assumption_change(a, chg, "t.reviewer1", "lr.approver1", "accepted as " + INTERIM_CONTROL_LABEL)
    assert d["details"]["assumption_change_seq"] == chg["seq"] and ap["approver_id"] == "lr.approver1"
    assert INTERIM_CONTROL_LABEL in W.review_log(a)["comment"].iloc[0]
    with pytest.raises(W.ReviewError):
        W.sign_off_assumption_change(a, chg, "t.reviewer1", "t.reviewer1", "x")


def test_override_cannot_downgrade_a_regulatory_minimum_breach():
    """Proves that an override can annotate but not downgrade a computed BREACH, and that the CFP trigger follows the computed status (D-142, register Q-061)."""
    assert W.governed_value("BREACH", "RED")[0] == "BREACH" and "D-142" in W.governed_value("BREACH", "RED")[1]
    assert W.governed_value("RED", "AMBER") == ("AMBER", None)
    assert W.governed_value("BREACH", None) == ("BREACH", None)
