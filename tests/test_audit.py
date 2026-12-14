"""Hash-chained audit log: verification detects edit / delete / reorder / truncation; events fire automatically.

Why it matters to a reviewer:
    The audit log is the evidence trail. Each record carries a hash (a short
    fingerprint of its contents) that includes the previous record's hash, so
    records form a chain. These tests tamper with the file in every way (edit,
    edit with a recomputed hash, delete, reorder, truncate) and prove the check
    catches it, and that key events are logged without anyone having to remember.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from liquidity_ews.controls.audit import FIELDS, AuditError, AuditLog
from liquidity_ews.ilst import schema
from liquidity_ews.ilst.run import log_run, run_ilst
from ilst_helpers import scenario, snapshot, write_config


def _log(tmp_path, n=5):
    """Helper: a fresh audit log with ``n`` ENGINE_RUN records."""
    a = AuditLog(tmp_path / "audit")
    for i in range(n):
        a.append("ENGINE_RUN", f"run {i}", as_of_date="2026-12-10", value=float(i), details={"i": i})
    return a


def _lines(a):
    """Helper: the raw lines of the log file."""
    return a.path.read_text().splitlines()


def test_chain_ok_and_schema(tmp_path):
    """Proves that an untouched log of 5 records verifies and each record has the required fields."""
    a = _log(tmp_path)
    v = a.verify_chain()
    assert v.ok and v.n_records == 5
    recs = a.records()
    assert [r["seq"] for r in recs] == [1, 2, 3, 4, 5]
    assert recs[0]["prev_hash"] == "0" * 64 and recs[1]["prev_hash"] == recs[0]["record_hash"]
    # every record carries the full schema incl. the step-4 reviewer / approver fields (spec 04 B.3.5)
    for k in ("reviewer_id", "reviewer_role", "decision", "approver_id", "governed_status", "escalation_tier", "sla_due", "ai_draft_ref"):
        assert k in recs[0] and recs[0][k] is None
    assert set(recs[0]) == set(FIELDS)
    with pytest.raises(AuditError):
        a.append("NOT_AN_EVENT", "x")
    with pytest.raises(AuditError):
        a.append("ENGINE_RUN", "x", colour="red")


def test_detects_edit(tmp_path):
    """Proves that editing one field of a stored record is detected."""
    a = _log(tmp_path)
    ls = _lines(a)
    r = json.loads(ls[2])
    r["value"] = 999.0  # silent edit of a value
    ls[2] = json.dumps(r, sort_keys=True, separators=(",", ":"))
    a.path.write_text("\n".join(ls) + "\n")
    v = a.verify_chain()
    assert not v.ok and any("edited" in p for p in v.problems)


def test_detects_edit_with_recomputed_hash(tmp_path):
    """Proves that an edit is still detected when the forger recomputes that record's own hash (the next link breaks)."""
    from liquidity_ews.controls.audit import record_hash
    a = _log(tmp_path)
    ls = _lines(a)
    r = json.loads(ls[1])
    r["value"] = 7.0
    r["record_hash"] = record_hash(r)  # forger recomputes the record's own hash: the next link breaks
    ls[1] = json.dumps(r)
    a.path.write_text("\n".join(ls) + "\n")
    assert not a.verify_chain().ok


def test_detects_delete_middle_and_tail(tmp_path):
    """Proves that deleting a record in the middle or at the end is detected."""
    a = _log(tmp_path)
    ls = _lines(a)
    a.path.write_text("\n".join(ls[:2] + ls[3:]) + "\n")
    v = a.verify_chain()
    assert not v.ok and any("deletion" in p for p in v.problems)
    b = _log(tmp_path / "b")
    ls = _lines(b)
    b.path.write_text("\n".join(ls[:-1]) + "\n")  # tail deleted: only the head anchor shows it
    v = b.verify_chain()
    assert not v.ok and any("head anchor" in p for p in v.problems)
    with pytest.raises(AuditError, match="head anchor"):
        b.append("ENGINE_RUN", "after truncation")


def test_detects_reorder(tmp_path):
    """Proves that swapping two records is detected."""
    a = _log(tmp_path)
    ls = _lines(a)
    ls[1], ls[2] = ls[2], ls[1]
    a.path.write_text("\n".join(ls) + "\n")
    v = a.verify_chain()
    assert not v.ok and any("reordering" in p for p in v.problems)


def test_assumption_change_event(tmp_path):
    """Proves that a governed file is registered once, an unchanged file logs nothing, and a change is logged as ASSUMPTION_CHANGE with actor and reason."""
    a = AuditLog(tmp_path / "audit")
    f = tmp_path / "assumptions.csv"
    f.write_text("scenario,rate\nBAU,0.10\n")
    r1 = a.register_file(f, "behavioural_assumptions", "v1", actor="alice", reason="initial")
    assert r1["event_type"] == "ASSUMPTION_REGISTERED"
    assert a.register_file(f, "behavioural_assumptions", "v1") is None  # unchanged: no event
    f.write_text("scenario,rate\nBAU,0.12\n")
    r2 = a.register_file(f, "behavioural_assumptions", "v2", actor="bob", reason="recalibration Q4")
    assert r2["event_type"] == "ASSUMPTION_CHANGE" and r2["actor"] == "bob" and r2["justification"] == "recalibration Q4"
    d = r2["details"]
    assert "-BAU,0.10" in d["diff"] and "+BAU,0.12" in d["diff"]
    assert d["previous_version"] == "v1" and d["version"] == "v2" and not d["unattributed"]
    assert a.get_blob(d["previous_blob"]).decode() == "scenario,rate\nBAU,0.10\n"
    f.write_text("scenario,rate\nBAU,0.15\n")
    r3 = a.register_file(f, "behavioural_assumptions", "v2")
    assert r3["details"]["unattributed"] and r3["details"]["version_unchanged"]  # flagged: no who / why, version not bumped
    assert a.verify_chain().ok


def test_override_event_maker_checker_and_expiry(tmp_path):
    """Proves that an override needs a different approver (maker-checker) and an expiry, and stops applying after it."""
    a = AuditLog(tmp_path / "audit")
    exp = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    with pytest.raises(AuditError, match="maker-checker"):
        a.record_override("RECON:2026-12-10", "FAIL", "PASS", "DATA_ERROR", "known feed issue", exp, "alice", "alice")
    with pytest.raises(AuditError, match="justification"):
        a.record_override("RECON:2026-12-10", "FAIL", "PASS", "DATA_ERROR", " ", exp, "alice", "bob")
    with pytest.raises(AuditError, match="reason_code"):
        a.record_override("RECON:2026-12-10", "FAIL", "PASS", "BECAUSE", "x", exp, "alice", "bob")
    r = a.record_override("RECON:2026-12-10", "FAIL", "PASS", "DATA_ERROR", "known feed issue, ticket 123", exp, "alice", "bob")
    assert r["value"] == "FAIL" and r["governed_value"] == "PASS"  # computed value kept, governed value beside it
    assert a.active_override("RECON:2026-12-10")["log_id"] == r["log_id"]
    assert a.active_override("RECON:2026-12-10", on=dt.date.today() + dt.timedelta(days=6)) is None  # expired
    a.revoke_override("RECON:2026-12-10", "bob", "fixed")
    assert a.active_override("RECON:2026-12-10") is None
    assert a.verify_chain().ok


def test_ilst_run_and_breach_events(tmp_path, firm):
    """Proves that an ILST run is logged with snapshot, configuration and output hashes, and that short survival and a buffer shortfall are logged as breaches."""
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}])
    cfg = schema.load_config(write_config(tmp_path / "cfg", [scenario(deposit_curve={10: 0.5})]))
    res = run_ilst(snap, firm, cfg, snapshot_hash="abc123")
    a = AuditLog(tmp_path / "audit")
    recs = log_run(res, a, actor="tester")
    kinds = [r["event_type"] for r in recs]
    assert kinds.count("ASSUMPTION_REGISTERED") == 3  # settings, scenario, actions
    run = next(r for r in recs if r["event_type"] == "ENGINE_RUN")
    assert run["snapshot_hash"] == "abc123" and run["outputs_hash"] and run["code_version"]
    assert run["config_hashes"]["ilst_config"] == cfg.config_hash()
    br = [r for r in recs if r["event_type"] == "THRESHOLD_BREACH"]
    ids = {r["indicator_id"] for r in br}
    assert "ILST.S1.PRE.survival_horizon" in ids and "ILST.S1.buffer_surplus" in ids  # wall day 5 < 30; need 500 > buffer 300
    # a second run with an edited scenario logs an ASSUMPTION_CHANGE with the diff
    s = scenario(deposit_curve={10: 0.4})
    write_config(tmp_path / "cfg", [s])
    res2 = run_ilst(snap, firm, schema.load_config(tmp_path / "cfg" / "settings.yaml"))
    recs2 = log_run(res2, a, actor="tester", reason="recalibrated")
    ch = [r for r in recs2 if r["event_type"] == "ASSUMPTION_CHANGE"]
    assert len(ch) == 1 and "0.4" in ch[0]["details"]["diff"]
    assert a.verify_chain().ok
