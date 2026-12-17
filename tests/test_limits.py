"""Limits layer of 12 CFR 252.34(g) (counsel register Q-064, owner option 2, Decision D-157).

Why it matters to a reviewer:
    Limits are approved controls, distinct from the early-warning thresholds.
    These tests check that a blank limit is never reported as a pass, that a
    present limit gives the hand-worked utilization, headroom and status, that a
    breach is written to the audit chain with its escalation route, and that the
    shipped file covers every 252.34(g)(2) dimension with every user field blank.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import yaml

from liquidity_ews import limits as LIM
from liquidity_ews.controls.audit import AuditLog

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs" / "counsel" / "examples" / "limits_example.yaml"


def _write(tmp_path: Path, limits: list[dict], **top) -> Path:
    """Write a small limit file for one test and return its path."""
    p = tmp_path / "limits.yaml"
    p.write_text(yaml.safe_dump({"version": "T-1", "limits": limits, **top}))
    return p


def _entry(**kw) -> dict:
    """One limit entry with the required keys; keyword arguments override them."""
    e = {"id": "LIM-T1", "label": "single counterparty", "dimension": "(g)(2)(i)", "metric": "EWI-15|top1_share", "metric_definition": "top share",
         "direction": "max", "unit": "share", "value": None, "owner": "", "approval_date": "", "escalation": "", "citation": "252.34(g)(2)(i)"}
    e.update(kw)
    return e


def test_ceiling_gives_hand_worked_utilization_headroom_and_status():
    """Proves that a 0.20 ceiling gives utilization 0.75 and headroom 0.05 at 0.15 (within) and 1.25 / -0.05 at 0.25 (breach)."""
    r = LIM.evaluate_value(0.15, 0.20, "max")
    assert r["status"] == LIM.WITHIN and math.isclose(r["utilization"], 0.75) and math.isclose(r["headroom"], 0.05)
    r = LIM.evaluate_value(0.25, 0.20, "max")
    assert r["status"] == LIM.BREACH and math.isclose(r["utilization"], 1.25) and math.isclose(r["headroom"], -0.05)
    # Exactly at the ceiling is within the limit.
    assert LIM.evaluate_value(0.20, 0.20, "max")["status"] == LIM.WITHIN
    # A floor of 270 days with 250 days: utilization 270 / 250 = 1.08, headroom 250 - 270 = -20, breach.
    r = LIM.evaluate_value(250.0, 270.0, "min")
    assert r["status"] == LIM.BREACH and math.isclose(r["utilization"], 1.08) and math.isclose(r["headroom"], -20.0)


def test_blank_limit_is_placeholder_and_missing_metric_is_not_available():
    """Proves that a blank limit value is PLACEHOLDER (never a pass) and a missing metric is NOT AVAILABLE."""
    for blank in (None, "", float("nan")):
        r = LIM.evaluate_value(0.99, blank, "max")
        assert r["status"] == LIM.PLACEHOLDER == "PLACEHOLDER: not approved" and np.isnan(r["utilization"])
    assert LIM.evaluate_value(float("nan"), 0.2, "max")["status"] == LIM.NOT_AVAILABLE


def test_shipped_limits_cover_every_g2_dimension_and_carry_the_owner_values():
    """Proves that config/limits.yaml has a limit for each 252.34(g)(2) dimension, each with the owner's value, owner, approval date and escalation of 2026-12-16 (D-165)."""
    ls = LIM.load()
    dims = " ".join(e["dimension"] for e in ls.limits)
    for d in ("instrument type", "single counterparty", "counterparty type", "secured and unsecured", "(g)(2)(ii)", "(g)(2)(iii)"):
        assert d in dims, d
    for e in ls.limits:
        for k in ("value", "owner", "approval_date", "escalation"):
            assert not LIM.is_blank(e.get(k)), (e["id"], k)
        assert e["owner"] == "Felix Echavarria" and str(e["approval_date"]) == "2026-12-16"
        assert e["citation"].startswith("12 CFR 252.34(g)(2)") and "Q-064" in e["citation"] and e["related_ewis"]
    assert e["metric"] and "counterparty_id" in next(x for x in ls.limits if x["id"] == "LIM-02")["metric_definition"]
    assert ls.data["framework_owner"] == "Felix Echavarria" and str(ls.data["framework_approval_date"]) == "2026-12-16"
    # A share of 0.5 is above every share limit (BREACH); 0.5 USD mn is below every amount limit (WITHIN).
    df = LIM.evaluate({e["metric"]: 0.5 for e in ls.limits}, ls, "2026-12-10").set_index("limit_id")
    assert set(df["approval_state"]) == {LIM.APPROVED} and not (df["escalation"] == LIM.ESCALATION_NOT_SET).any()
    assert set(df.loc[["LIM-01", "LIM-02", "LIM-03", "LIM-04"], "status"]) == {LIM.BREACH}
    assert set(df.loc[["LIM-05", "LIM-06", "LIM-07", "LIM-08"], "status"]) == {LIM.WITHIN}


def test_breach_is_logged_with_escalation_and_within_is_not(tmp_path):
    """Proves that a breached limit writes one LIMIT_BREACH audit record with value, limit and escalation route, and a limit within bounds writes none."""
    p = _write(tmp_path, [_entry(value=0.20, owner="Treasurer", approval_date="2026-12-01", escalation="Treasurer and CRO same day"),
                          _entry(id="LIM-T2", metric="EWI-16|m30_usd", unit="usd_mn", value=40000)])
    ls = LIM.load(p)
    df = LIM.evaluate({"EWI-15|top1_share": 0.25, "EWI-16|m30_usd": 30000.0}, ls, "2026-12-10")
    by = df.set_index("limit_id")
    assert by.loc["LIM-T1", "status"] == LIM.BREACH and by.loc["LIM-T1", "approval_state"] == LIM.APPROVED
    assert by.loc["LIM-T2", "status"] == LIM.WITHIN and math.isclose(by.loc["LIM-T2", "utilization"], 0.75) and by.loc["LIM-T2", "approval_state"] == LIM.NOT_APPROVED
    a = AuditLog(tmp_path / "audit")
    recs = LIM.log_breaches(df, a, ls, run_id="r1", actor="tester")
    assert len(recs) == 1
    r = recs[0]
    assert r["event_type"] == "LIMIT_BREACH" and r["indicator_id"] == "LIM-T1" and r["value"] == 0.25
    assert r["thresholds_applied"]["limit"] == 0.20 and r["escalated_to"] == "Treasurer and CRO same day" and r["details"]["approval_state"] == LIM.APPROVED
    assert a.verify_chain().ok


@pytest.mark.parametrize("bad, msg", [({"unit": "percent"}, "unit"), ({"value": "0.2x"}, "not a number"), ({"approval_date": "1/12/2026"}, "YYYY-MM-DD"),
                                      ({"direction": "up"}, "direction"), ({"citation": ""}, "missing")])
def test_malformed_limit_file_is_refused(tmp_path, bad, msg):
    """Proves that a malformed limit (unknown unit or direction, non-numeric value, non-ISO date, missing citation) stops the load."""
    with pytest.raises(LIM.LimitError, match=msg):
        LIM.load(_write(tmp_path, [_entry(**bad)]))


def test_duplicate_limit_ids_are_refused(tmp_path):
    """Proves that two limits with the same id are refused."""
    with pytest.raises(LIM.LimitError, match="duplicate"):
        LIM.load(_write(tmp_path, [_entry(), _entry()]))


def test_example_file_is_labeled_illustrative_and_evaluates():
    """Proves that the illustrative example file is labeled as not limits, keeps the shipped ids and gives evaluated statuses."""
    ex, ship = LIM.load(EXAMPLE), LIM.load()
    assert "NOT LIMITS" in ex.data["approval_status"] and "ILLUSTRATIVE" in ex.version
    assert [e["id"] for e in ex.limits] == [e["id"] for e in ship.limits]
    df = LIM.evaluate({"EWI-15|max_counterparty_type_share": 0.397289}, ex, "2026-12-10").set_index("limit_id")
    # 0.397289 against the illustrative 0.35: utilization 1.1351, headroom -0.0473.
    assert df.loc["LIM-03", "status"] == LIM.BREACH and math.isclose(df.loc["LIM-03", "utilization"], 0.397289 / 0.35)
    assert df.loc["LIM-02", "approval_state"] == LIM.APPROVED and df.loc["LIM-01", "status"] == LIM.NOT_AVAILABLE


def test_ewi_map_links_indicators_to_limits():
    """Proves that each limit maps to its monitoring indicators (EWI-15 to LIM-01..04, EWI-16 to LIM-05 / LIM-06, EWI-24 to LIM-07)."""
    m = LIM.ewi_map(LIM.load())
    assert set(m.loc[m["indicator_id"] == "EWI-15", "limit_id"]) == {"LIM-01", "LIM-02", "LIM-03", "LIM-04"}
    assert set(m.loc[m["indicator_id"] == "EWI-16", "limit_id"]) == {"LIM-05", "LIM-06"}
    assert set(m.loc[m["indicator_id"] == "EWI-24", "limit_id"]) == {"LIM-07"}


def test_limit_metrics_are_computed_from_the_snapshot(generated, firm):
    """Proves that every shipped limit metric is computed for a date, and the counterparty-type share is the square root of the largest HHI component."""
    from liquidity_ews.ews import metrics as EM
    from liquidity_ews.ilst import schema as IS

    data, man = generated
    d = man["snapshots"][-1]["date"]
    inp = EM.build_inputs(data, firm, d, IS.load_config(), projection_days=[])
    M, C = EM.compute_date_metrics(inp, {})
    flat = {f"{i}|{m}": v for (i, m), v in M.items()}
    for e in LIM.load().limits:
        assert e["metric"] in flat and flat[e["metric"]] == flat[e["metric"]], e["metric"]
    # EWI-15 components are squared counterparty-type shares, so the largest share is the square root of the largest one.
    assert math.isclose(flat["EWI-15|max_counterparty_type_share"], math.sqrt(C["EWI-15"]["value"].max()), rel_tol=1e-9)
    assert 0 < flat["EWI-15|max_instrument_type_share"] <= 1
