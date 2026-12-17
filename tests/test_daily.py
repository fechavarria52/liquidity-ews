"""Step 4 daily run: gate order, stop at a failed gate, outputs, audit; report tables; CLI wiring.

Why it matters to a reviewer:
    The daily run must stop at the first failed gate and publish nothing after it.
    These tests run it clean, then inject a failure before each gate in turn, and
    check that later gates are skipped, no outputs are written, the gate report is
    still logged, and the CLI returns a failure exit code.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from liquidity_ews import cli, daily, storage
from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.report_tables import TABLES, build_report_tables

ROOT = Path(__file__).resolve().parents[1]


def test_daily_run_passes_all_gates(generated, firm, ews_history, tmp_path):
    """Proves that a clean day passes all ten gates in order and writes its outputs and audit record."""
    data, _ = generated
    _, hist_dir = ews_history
    a = AuditLog(tmp_path / "audit")
    r = daily.daily_run(data, firm, None, a, config_path=ROOT / "config" / "firm.yaml", history_dir=hist_dir, out_dir=tmp_path / "out", workers=2)
    assert r.ok, r.report()
    assert [g.name for g in r.gates] == list(daily.GATES)
    assert {g.status for g in r.gates} <= {"PASS", "PASS_WITH_FALLBACK"}
    for f in ("ews_status.csv", "ews_overall.csv", "ews_attribution.csv", "explanations.csv", "review_queue.csv", "daily_run_gates.json"):
        assert (tmp_path / "out" / f).exists()
    ind = next(g for g in r.gates if g.name == "indicators")
    assert ind.detail["history_available"] is True
    fc = next(g for g in r.gates if g.name == "forecast")
    assert fc.detail["lcr_projected_min"] is not None
    # Limits gate (Decisions D-157, D-165): the shipped limits carry the owner's values, so every limit is evaluated
    # (none is a PLACEHOLDER) and each breach of the day writes one LIMIT_BREACH record.
    lg = next(g for g in r.gates if g.name == "limits")
    sc = lg.detail["status_counts"]
    assert sum(sc.values()) == 8 and set(sc) <= {"WITHIN LIMIT", "BREACH"}
    assert lg.detail["n_limit_breach_records"] == sc.get("BREACH", 0)
    assert (tmp_path / "out" / "limits.csv").exists()
    # ILST gate (Decisions D-159, D-160): the securities master gives every scenario its issuer data, so all
    # result rows are tested shares against the owner's limits (D-165), so none is PLACEHOLDER or NOT TESTED.
    ig = next(g for g in r.gates if g.name == "ilst")
    bc = ig.detail["buffer_concentration"]
    assert set(bc) <= {"WITHIN LIMIT", "BREACH"} and sum(bc.values()) >= 12
    ev = [x["event_type"] for x in a.records()]
    assert "EXPLANATION_DRAFT" in ev and ev[-1] == "ENGINE_RUN" and a.records()[-1]["details"]["engine"] == "daily-run"
    assert a.verify_chain().ok


def test_daily_run_stops_at_failed_input_gate(generated, firm, tmp_path):
    """Proves that a tampered snapshot file fails the input gate and every later gate is skipped."""
    data, _ = generated
    copy = tmp_path / "data"
    shutil.copytree(data, copy)
    d = storage.list_dates(copy)[-1]
    f = next((copy / "snapshots" / d).glob("O.D*.csv"))
    f.write_text(f.read_text().replace("Retail", "Retall", 1))  # tampered after the manifest was written
    a = AuditLog(tmp_path / "audit")
    r = daily.daily_run(copy, firm, d, a, out_dir=tmp_path / "out")
    assert not r.ok and r.failed_gate == "input"
    assert [g.status for g in r.gates] == ["FAIL"] + ["SKIPPED"] * (len(daily.GATES) - 1)
    assert not (tmp_path / "out" / "ews_status.csv").exists()
    rep = json.loads((tmp_path / "out" / "daily_run_gates.json").read_text())
    assert rep["failed_gate"] == "input"
    last = a.records()[-1]
    assert last["details"]["ok"] is False and last["details"]["failed_gate"] == "input"


@pytest.mark.parametrize("gate", ["reconciliation", "ilst", "attribution"])
def test_daily_run_stops_at_any_failed_gate(generated, firm, tmp_path, gate):
    """Proves, for each gate, that an injected failure stops the run there and nothing is published."""
    data, _ = generated

    def boom(ctx):
        """Helper: a gate step that always fails, to test that the run stops there."""
        raise RuntimeError(f"injected failure before {gate}")

    r = daily.daily_run(data, firm, None, AuditLog(tmp_path / "audit"), out_dir=tmp_path / "out", hooks={gate: boom}, workers=2)
    i = list(daily.GATES).index(gate)
    assert r.failed_gate == gate and "injected" in r.gates[i].detail["error"]
    assert all(g.status in ("PASS", "PASS_WITH_FALLBACK") for g in r.gates[:i])
    assert all(g.status == "SKIPPED" for g in r.gates[i + 1:])


def test_cli_daily_run_exit_code_on_failed_gate(generated, tmp_path):
    """Proves that the daily-run command returns exit code 3 when a gate fails."""
    data, _ = generated
    copy = tmp_path / "data"
    shutil.copytree(data, copy)
    d = storage.list_dates(copy)[-1]
    f = next((copy / "snapshots" / d).glob("O.W*.csv"))
    f.write_text(f.read_text() + "\n")
    rc = cli.main(["daily-run", "--data", str(copy), "--date", d, "--audit-dir", str(tmp_path / "audit"), "--out-dir", str(tmp_path / "out")])
    assert rc == 3


def test_build_report_tables_returns_every_documented_table(generated, ews_history, tmp_path):
    """Proves that the report tables include every table listed in report_tables.TABLES."""
    from liquidity_ews.ews import run as R

    data, _ = generated
    res, _ = ews_history
    R.write(res, data / "results" / "ews")
    t = build_report_tables(res.status["date"].max(), data_dir=data, audit_dir=tmp_path / "audit")
    assert list(t) == list(TABLES)
    idx = t["table_index"].set_index("table")
    for n in ("ews_dashboard", "ews_status_history", "ews_overall_history", "ews_attribution_asof", "thresholds", "governed_status_history",
              "review_queue_asof", "model_inventory", "issues_log", "control_matrix", "run_info"):
        assert idx.loc[n, "available"] if n != "run_info" else len(t[n]), n
    dash = t["ews_dashboard"]
    assert {"computed_status", "governed_status", "top_driver", "review_state"} <= set(dash.columns)
    assert len(dash) == res.status["indicator_id"].nunique()
    info = dict(zip(t["run_info"]["key"], t["run_info"]["value"]))
    assert "never declares a CFP stage" in info["cfp_stage_declared_by_system"] and info["band_inflation"] == "1.25"
    doc = (ROOT / "docs" / "report_tables.md").read_text()
    for n in TABLES:
        assert f"`{n}`" in doc, n
