"""Deposit-baseline recalibration routine and the human decision to lift the use limit (counsel register Q-067, Decision D-158).

Why it matters to a reviewer:
    The use limit on the deposit baseline may end only on evidence and by a human
    decision. These tests check the input layout, the pass test with hand-worked
    numbers, that SYNTHETIC data can never say "may be lifted", that the command
    writes a labelled report and an audit record, and that a LIFT decision is
    refused without a report that supports it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from liquidity_ews import cli
from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.forecast import assumptions as A
from liquidity_ews.forecast import recalibration as RC

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "firm.yaml"


def test_history_layout_is_read_into_a_panel(tmp_path):
    """Proves that three long rows give a 2 x 2 panel with the missing balance as 0 and the file's label."""
    p = tmp_path / "h.csv"
    pd.DataFrame({"date": ["2026-01-02", "2026-01-02", "2026-01-05"], "segment": ["A", "B", "A"], "balance": [100.0, 50.0, 101.0],
                  "label": ["ACTUAL"] * 3}).to_csv(p, index=False)
    panel, label = RC.load_history(p)
    assert label == "ACTUAL" and panel.shape == (2, 2)
    assert panel.loc["2026-01-05", "A"] == 101.0 and panel.loc["2026-01-05", "B"] == 0.0


def test_history_without_label_is_synthetic_and_bad_layouts_are_refused(tmp_path):
    """Proves that a file with no label column is SYNTHETIC, and a missing column or mixed labels are refused."""
    p = tmp_path / "h.csv"
    pd.DataFrame({"date": ["2026-01-02"], "segment": ["A"], "balance": [1.0]}).to_csv(p, index=False)
    assert RC.load_history(p)[1] == "SYNTHETIC"
    pd.DataFrame({"date": ["2026-01-02"], "balance": [1.0]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="missing columns"):
        RC.load_history(p)
    pd.DataFrame({"date": ["2026-01-02"] * 2, "segment": ["A", "B"], "balance": [1.0, 2.0], "label": ["ACTUAL", "SYNTHETIC"]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="label"):
        RC.load_history(p)


def test_criterion_needs_coverage_in_bounds_and_kupiec_p_at_least_005():
    """Proves that coverage 0.94 with Kupiec p 0.0001 fails, coverage 0.94 with p 0.20 passes and coverage 0.99 fails (bounds 0.80 to 0.98 from forecast.yaml)."""
    m = pd.DataFrame({"sample": ["all"] * 3, "horizon": [1, 5, 20], "n_banded": [100] * 3, "coverage": [0.94, 0.94, 0.99],
                      "exceed_rate": [0.03, 0.05, 0.005], "kupiec_pvalue": [0.0001, 0.20, 0.30]})
    c = RC.criteria(m, A.load_settings(), "all").set_index("horizon")
    assert list(c["passes"]) == [False, True, False]
    assert not c.loc[1, "kupiec_ok"] and c.loc[1, "coverage_ok"] and not c.loc[20, "coverage_ok"]
    assert c.loc[1, "criterion"] == "coverage in [0.80, 0.98] and Kupiec p >= 0.05"


def _fake_backtest(monkeypatch, pvalue: float) -> None:
    """Replace the backtest with a fixed table (coverage 0.92 at every horizon, Kupiec p ``pvalue``) so the conclusion logic is tested alone."""
    from liquidity_ews.forecast import band_calibration as BC

    def fake(panel, settings, stress_start):
        return pd.DataFrame({"sample": ["all"] * 4, "horizon": [1, 5, 20, 30], "n_banded": [50] * 4, "coverage": [0.92] * 4,
                             "exceed_rate": [0.05] * 4, "kupiec_pvalue": [pvalue] * 4})

    monkeypatch.setattr(BC, "backtest_metrics", fake)
    monkeypatch.setattr(BC, "choose_inflation", lambda panel, st, ss, grid=None: (1.10, pd.DataFrame([{"band_inflation": 1.10}])))


def test_only_a_pass_on_actual_data_may_lift(monkeypatch):
    """Proves that a passing backtest says MAY BE LIFTED on ACTUAL data, MAY NOT on SYNTHETIC data, and a failing one MAY NOT on either."""
    panel = pd.DataFrame({"A": [1.0, 2.0]}, index=["2026-01-02", "2026-01-05"])
    _fake_backtest(monkeypatch, 0.40)
    act, syn = RC.recalibrate(panel, "ACTUAL"), RC.recalibrate(panel, "SYNTHETIC")
    assert act["may_lift"] and act["conclusion"].startswith("MAY BE LIFTED") and act["band_inflation_after"] == 1.10
    assert syn["passes_after"] and not syn["may_lift"] and "SYNTHETIC" in syn["conclusion"]
    _fake_backtest(monkeypatch, 0.01)
    fail = RC.recalibrate(panel, "ACTUAL")
    assert not fail["may_lift"] and "fails the backtest criterion at horizon(s) 1, 5, 20, 30" in fail["conclusion"]


def test_recalibrate_command_writes_a_labelled_report_and_never_changes_the_setting(generated, tmp_path):
    """Proves that baseline-recalibrate on the synthetic snapshots writes a SYNTHETIC-labelled report, says MAY NOT BE LIFTED, logs an ENGINE_RUN and leaves thresholds.yaml unchanged."""
    data, _ = generated
    before = (ROOT / "config" / "thresholds.yaml").read_bytes()
    out, audit_dir = tmp_path / "rc", tmp_path / "audit"
    rc = cli.main(["baseline-recalibrate", "--config", str(CONFIG), "--data", str(data), "--audit-dir", str(audit_dir), "--from-snapshots",
                   "--write-history", str(tmp_path / "hist.csv"), "--out-dir", str(out)])
    assert rc == 0
    md = (out / "recalibration_report.md").read_text()
    assert "SYNTHETIC DATA" in md and "MAY NOT BE LIFTED" in md
    js = json.loads((out / "recalibration_summary.json").read_text())
    assert js["label"] == "SYNTHETIC" and js["may_lift"] is False
    assert set(pd.read_csv(tmp_path / "hist.csv").columns) == {"date", "segment", "balance", "label"}
    run = AuditLog(audit_dir).last("ENGINE_RUN")
    assert run["details"]["engine"] == "baseline-recalibrate" and run["details"]["may_lift"] is False
    assert (ROOT / "config" / "thresholds.yaml").read_bytes() == before


def test_lift_decision_needs_a_supporting_report_and_is_audited(generated, tmp_path):
    """Proves that LIFT is refused without a MAY BE LIFTED report, KEEP is recorded, and LIFT with such a report writes a MODEL_USE_DECISION record."""
    data, _ = generated
    base = ["baseline-use-limit", "--config", str(CONFIG), "--data", str(data), "--audit-dir", str(tmp_path / "audit")]
    no = tmp_path / "no.json"
    no.write_text(json.dumps({"may_lift": False, "label": "SYNTHETIC", "conclusion": "MAY NOT BE LIFTED"}))
    assert cli.main(base + ["--actor", "model-owner", "decide", "--decision", "LIFT", "--report", str(no), "--comment", "x"]) == 2
    assert cli.main(base + ["--actor", "model-owner", "decide", "--decision", "KEEP", "--comment", "backtest still fails", "--role", "model owner"]) == 0
    yes = tmp_path / "yes.json"
    yes.write_text(json.dumps({"may_lift": True, "label": "ACTUAL", "conclusion": "MAY BE LIFTED"}))
    assert cli.main(base + ["--actor", "validator-2lod", "decide", "--decision", "LIFT", "--report", str(yes), "--comment", "passes on actual data"]) == 0
    a = AuditLog(tmp_path / "audit")
    recs = [r for r in a.records() if r["event_type"] == "MODEL_USE_DECISION"]
    assert [r["decision"] for r in recs] == ["KEEP", "LIFT"] and recs[1]["actor"] == "validator-2lod" and recs[1]["details"]["report_label"] == "ACTUAL"
    assert a.verify_chain().ok
    # The setting is still enabled (a person changes it), so status reports it as enabled and returns 0.
    assert cli.main(base + ["status"]) == 0
