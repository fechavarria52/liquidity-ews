"""Deposit-baseline use limit (counsel register Q-067, owner option 3, Decision D-158).

Why it matters to a reviewer:
    The deposit baseline fails its Kupiec backtest, so counsel recommends a real
    limit on its use: a status driven only by the baseline band rules is capped
    (default AMBER) and kept out of CFP-trigger logic. These tests check the cap on
    hand-made metric rows, that other rules still give RED, that the setting can be
    switched off or require corroboration, that the raw and capped statuses are both
    kept and logged, and that a malformed setting is refused.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.ews import status as ST, thresholds as TH

ROOT = Path(__file__).resolve().parents[1]


def _ts(tmp_path: Path, **ul) -> TH.ThresholdSet:
    """The shipped threshold set with the use-limit settings changed by ``ul``."""
    doc = yaml.safe_load((ROOT / "config" / "thresholds.yaml").read_text())
    doc["settings"]["baseline_use_limit"].update(ul)
    p = tmp_path / "thresholds.yaml"
    p.write_text(yaml.safe_dump(doc, sort_keys=False))
    return TH.load(p)


def _wide(rows: dict[str, dict[str, float]]) -> pd.DataFrame:
    """A wide metric table (one row per date) from ``{date: {"EWI-09|d5d_pct": -0.01, ...}}``."""
    return pd.DataFrame(rows).T.sort_index()


# A calm EWI-09 day except that the balance is below the baseline's 1% band (rule EWI-09.R3, RED).
BAND_ONLY = {"EWI-09|d5d_pct": -0.001, "EWI-09|d1d_pct": -0.001, "EWI-09|band_breach_extreme": 1.0, "EWI-09|band_flag": 0.0}


def _row(st: pd.DataFrame, ind: str, d: str = "2026-12-10") -> pd.Series:
    """The status row of one indicator on one date."""
    return st[(st["indicator_id"] == ind) & (st["date"] == d)].iloc[0]


def test_baseline_only_red_is_capped_at_amber_with_raw_status_kept(tmp_path):
    """Proves that a RED from the 1% baseline band rule alone shows AMBER, keeps RED as status_raw, and is excluded from CFP-trigger logic."""
    st = ST.evaluate(_wide({"2026-12-10": BAND_ONLY}), _ts(tmp_path))
    r = _row(st, "EWI-09")
    assert (r["status_raw"], r["status"]) == ("RED", "AMBER")
    assert r["use_limit_applied"] and r["cfp_trigger_excluded"] and "D-158" in r["notes"] and "capped at AMBER" in r["notes"]
    assert r["rules_fired"] == "EWI-09.R3"


def test_red_from_another_rule_is_not_capped(tmp_path):
    """Proves that a RED that a non-baseline rule also gives (deposits down 6% in 5 days, rule R1 at -5%) stays RED and counts for CFP-trigger logic."""
    row = {**BAND_ONLY, "EWI-09|d5d_pct": -0.06}
    r = _row(ST.evaluate(_wide({"2026-12-10": row}), _ts(tmp_path)), "EWI-09")
    assert (r["status_raw"], r["status"]) == ("RED", "RED") and not r["use_limit_applied"] and not r["cfp_trigger_excluded"]


def test_cap_never_goes_below_the_other_rules(tmp_path):
    """Proves that with cap RED a baseline-only RED stays RED but is still excluded from CFP-trigger logic."""
    r = _row(ST.evaluate(_wide({"2026-12-10": BAND_ONLY}), _ts(tmp_path, cap="RED")), "EWI-09")
    assert r["status"] == "RED" and not r["use_limit_applied"] and r["cfp_trigger_excluded"]


def test_use_limit_switched_off_leaves_statuses_unchanged(tmp_path):
    """Proves that with enabled: false the baseline band RED is reported as RED and nothing is marked."""
    r = _row(ST.evaluate(_wide({"2026-12-10": BAND_ONLY}), _ts(tmp_path, enabled=False)), "EWI-09")
    assert r["status"] == r["status_raw"] == "RED" and not r["use_limit_applied"] and not r["cfp_trigger_excluded"]


def test_corroboration_keeps_red_only_when_another_indicator_flags(tmp_path):
    """Proves that with the corroboration option a baseline RED stays RED when EWI-10 is AMBER from its own rules (uninsured down 4% in 5 days), and is capped otherwise."""
    ts = _ts(tmp_path, require_corroboration_for_red=True)
    calm10 = {"EWI-10|d5d_pct": -0.001, "EWI-10|d1d_pct": 0.0, "EWI-10|d_share_20d": 0.0}
    flag10 = {**calm10, "EWI-10|d5d_pct": -0.04}
    st = ST.evaluate(_wide({"2026-12-09": {**BAND_ONLY, **calm10}, "2026-12-10": {**BAND_ONLY, **flag10}}), ts)
    alone, corr = _row(st, "EWI-09", "2026-12-09"), _row(st, "EWI-09", "2026-12-10")
    assert alone["status"] == "AMBER" and alone["use_limit_applied"]
    assert corr["status"] == "RED" and not corr["use_limit_applied"] and not corr["cfp_trigger_excluded"] and "corroborated" in corr["notes"]
    assert _row(st, "EWI-10")["status"] == "AMBER"


def test_baseline_amber_does_not_count_towards_three_amber_red(tmp_path):
    """Proves that three Deposits ambers make overall RED only when none of them is baseline-driven under the use limit."""
    row = {"EWI-09|d5d_pct": -0.001, "EWI-09|d1d_pct": 0.0, "EWI-09|band_breach_extreme": 0.0, "EWI-09|band_flag": 1.0,  # EWI-09.A1: baseline only
           "EWI-10|d5d_pct": -0.04, "EWI-10|d1d_pct": 0.0, "EWI-10|d_share_20d": 0.0,  # EWI-10.A1
           "EWI-11|d5d_pct": -0.06, "EWI-11|max_cp_drop_5d": 0.0, "EWI-11|band_breach_extreme": 0.0, "EWI-11|band_flag": 0.0}  # EWI-11.A2
    W = _wide({"2026-12-10": row})
    on = ST.evaluate(W, _ts(tmp_path))
    assert set(on.loc[on["indicator_id"].isin(["EWI-09", "EWI-10", "EWI-11"]), "status"]) == {"AMBER"}
    assert {_row(on, i)["main_category"] for i in ("EWI-09", "EWI-10", "EWI-11")} == {"Deposits"}
    assert ST.overall(on).iloc[0]["overall_state"] == "AMBER"
    off = ST.evaluate(W, _ts(tmp_path, exclude_from_cfp_trigger=False))
    assert ST.overall(off).iloc[0]["overall_state"] == "RED"


def test_capped_status_is_logged_with_raw_and_capped(tmp_path):
    """Proves that log_run writes one USE_LIMIT_APPLIED record per capped status, with raw RED and capped AMBER, and no THRESHOLD_BREACH for it."""
    from liquidity_ews.ews.run import EwsResult, log_run

    ts = _ts(tmp_path)
    W = _wide({"2026-12-10": BAND_ONLY})
    st = ST.evaluate(W, ts)
    st["top_driver"], st["attribution_ref"] = None, None
    res = EwsResult("run-1", ts, W, st, ST.overall(st), pd.DataFrame(), {})
    a = AuditLog(tmp_path / "audit")
    out = log_run(res, a, actor="tester")
    recs = [r for r in a.records() if r["event_type"] == "USE_LIMIT_APPLIED"]
    assert out["n_use_limit_records"] == 1 and len(recs) == 1
    r = recs[0]
    assert r["indicator_id"] == "EWI-09" and r["computed_status"] == "RED" and r["governed_status"] == "AMBER"
    assert r["details"]["raw_status"] == "RED" and r["details"]["capped_status"] == "AMBER" and r["details"]["excluded_from_cfp_trigger"] is True
    assert not any(x["event_type"] == "THRESHOLD_BREACH" and x["indicator_id"] == "EWI-09" for x in a.records())
    assert a.verify_chain().ok


@pytest.mark.parametrize("bad", [{"cap": "GREEN"}, {"enabled": "yes"}, {"corroboration_min_status": "BREACH"}])
def test_malformed_use_limit_setting_is_refused(tmp_path, bad):
    """Proves that an unknown cap, a non-boolean switch or an unknown corroboration status stops the threshold load."""
    with pytest.raises(TH.ThresholdError, match="baseline_use_limit"):
        _ts(tmp_path, **bad)


def test_shipped_default_is_cap_amber_without_corroboration():
    """Proves that the shipped setting is the default recorded in D-158: enabled, cap AMBER, no corroboration, excluded from CFP-trigger logic."""
    ul = ST.use_limit_settings(TH.load().settings)
    assert ul["enabled"] and ul["cap"] == "AMBER" and not ul["require_corroboration_for_red"] and ul["exclude_from_cfp_trigger"]
    assert ul["indicators"] == ["EWI-09", "EWI-11"] and set(ul["rule_metrics"]) == {"band_flag", "band_breach_low", "band_breach_extreme"}
    assert ul["remediation_date"]
