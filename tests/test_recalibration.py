"""Deposit-baseline recalibration routine and the human decision to lift the use limit (counsel register Q-067, Decision D-158).

Why it matters to a reviewer:
    The use limit on the deposit baseline may end only on evidence and by a human
    decision. These tests check the input layout, the pass test with hand-worked
    numbers, that SYNTHETIC data can never say "may be lifted", that the command
    writes a labeled report and an audit record, and that a LIFT decision is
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


def test_recalibrate_command_writes_a_labeled_report_and_never_changes_the_setting(generated, tmp_path):
    """Proves that baseline-recalibrate on the synthetic snapshots writes a SYNTHETIC-labeled report, says MAY NOT BE LIFTED, logs an ENGINE_RUN and leaves thresholds.yaml unchanged."""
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


# ------------------------------------------------------------------ held-out mode (Decision D-173)
def _panel(days: int = 140, seed: int = 7) -> pd.DataFrame:
    """A small random-walk deposit panel: three segments, ``days`` business days from 2026-01-02, balances near 100 to 300."""
    import numpy as np

    from liquidity_ews import bizdays
    import datetime as dt

    rng = np.random.default_rng(seed)
    d0, dates = dt.date(2026, 1, 2), []
    while len(dates) < days:
        dates.append(d0.isoformat())
        d0 = bizdays.add_business_days(d0, 1)
    cols = {s: base * np.exp(np.cumsum(rng.normal(0, 0.01, days))) for s, base in (("A", 100.0), ("B", 200.0), ("C", 300.0))}
    return pd.DataFrame(cols, index=pd.Index(dates, name="date"))


def test_kupiec_acceptance_and_power_on_100_observations():
    """Proves that with 100 observations at 5% the Kupiec test accepts 2 to 9 misses, rejects a true 2.5% rate only 28% of the time and a true 10% rate 55% of the time."""
    assert RC.kupiec_acceptance(100, 0.05, 0.05) == (2, 9)
    assert RC.kupiec_power(100, 0.05, 0.05, 0.025) == pytest.approx(0.2836, abs=1e-3)
    assert RC.kupiec_power(100, 0.05, 0.05, 0.10) == pytest.approx(0.5490, abs=1e-3)


def test_held_out_data_cannot_reach_the_band_calibration():
    """Proves that changing every balance after the estimation window (day 100 of 140) leaves the estimated multiplier and the band offsets unchanged, while the held-out results move."""
    import numpy as np

    st = A.load_settings()
    p1 = _panel()
    p2 = p1.copy()
    p2.iloc[100:] = p2.iloc[100:] * np.linspace(0.7, 1.3, 40)[:, None]
    r1 = RC.holdout(p1, "SYNTHETIC", st, estimation_days=100, diagnostic_multipliers=())
    r2 = RC.holdout(p2, "SYNTHETIC", st, estimation_days=100, diagnostic_multipliers=())
    assert r1["band_inflation_estimated"] == r2["band_inflation_estimated"]
    assert r1["estimation_last"] == r2["estimation_last"] == str(p1.index[99]) and r1["test_first"] == str(p1.index[100])
    pd.testing.assert_frame_equal(r1["band_parameters"], r2["band_parameters"])
    assert not r1["held_out_metrics"]["exceed_below_lower"].equals(r2["held_out_metrics"]["exceed_below_lower"])


def test_held_out_counts_and_expected_misses():
    """Proves that the held-out sample uses only origins after the estimation window: 40 held-out days give 39 one-day origins per segment, 117 forecasts and 5.85 expected misses."""
    r = RC.holdout(_panel(), "SYNTHETIC", A.load_settings(), estimation_days=100, diagnostic_multipliers=(1.0,))
    h1 = r["held_out_metrics"].set_index("horizon").loc[1]
    assert h1["n_origin_dates"] == 39 and h1["n_banded"] == 117 and h1["expected_misses"] == pytest.approx(117 * 0.05)
    assert r["test_days"] == 40 and not r["may_lift"] and set(r["diagnostic_multipliers"]["band_inflation"]) == {1.0}
    with pytest.raises(ValueError, match="estimation window"):
        RC.holdout(_panel(), "SYNTHETIC", A.load_settings(), estimation_days=50)


def test_frozen_bands_use_only_residuals_up_to_the_calibration_end():
    """Proves that with calibration_end the residual count of every band stops growing after that date, and without it the bands keep rolling."""
    from liquidity_ews.forecast import baseline

    p = _panel()
    cut = str(p.index[99])
    f = baseline.run_baseline(p, horizons=[1], settings=A.load_settings(), calibration_end=cut)["baseline_forecasts"]
    g = baseline.run_baseline(p, horizons=[1], settings=A.load_settings())["baseline_forecasts"]
    late = f[(f["origin_date"] > cut) & (f["segment"] == "A") & (f["horizon"] == 1)]
    assert late["n_residuals"].nunique() == 1
    assert g[(g["origin_date"] > cut) & (g["segment"] == "A") & (g["horizon"] == 1)]["n_residuals"].nunique() > 1


def test_holdout_command_writes_a_synthetic_report_and_changes_no_setting(tmp_path):
    """Proves that baseline-recalibrate --holdout on a SYNTHETIC history writes the labeled report, says MAY NOT BE LIFTED, and leaves forecast.yaml and thresholds.yaml unchanged."""
    h = _panel().reset_index().melt(id_vars="date", var_name="segment", value_name="balance").assign(label="SYNTHETIC")
    h.to_csv(tmp_path / "h.csv", index=False)
    before = [(ROOT / "config" / f).read_bytes() for f in ("forecast.yaml", "thresholds.yaml")]
    out = tmp_path / "ho"
    rc = cli.main(["baseline-recalibrate", "--config", str(CONFIG), "--data", str(tmp_path), "--audit-dir", str(tmp_path / "audit"),
                   "--history", str(tmp_path / "h.csv"), "--holdout", "--estimation-days", "100", "--out-dir", str(out)])
    assert rc == 0
    md = (out / "holdout_report.md").read_text()
    assert "SYNTHETIC DATA" in md and "MAY NOT BE LIFTED" in md and "Held-out window" in md
    js = json.loads((out / "recalibration_summary.json").read_text())
    assert js["mode"] == "holdout" and js["may_lift"] is False and js["estimation_days"] == 100
    assert AuditLog(tmp_path / "audit").last("ENGINE_RUN")["details"]["mode"] == "holdout"
    assert [(ROOT / "config" / f).read_bytes() for f in ("forecast.yaml", "thresholds.yaml")] == before
