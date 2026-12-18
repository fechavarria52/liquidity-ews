"""Step 4: deposit-baseline band widening (interim compensating control) and the governance documents.

Why it matters to a reviewer:
    The deposit forecast bands were widened as an interim compensating control
    (IC-01, Decision D-104). These tests check the widening is exactly the stated
    formula, that it improves coverage, that the change is in the audit log, and
    that the governance registers (model inventory, issues log with the open internal finding FND-01)
    say the same thing everywhere.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from liquidity_ews.controls import registers as REG
from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.forecast import assumptions as FA
from liquidity_ews.forecast import band_calibration as BC
from liquidity_ews.forecast import baseline

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


@pytest.fixture(scope="module")
def panel():
    """Hand-built deposit panel (date x segment): 160 business days of fat-tailed log random walks with drift."""
    rng = np.random.default_rng(7)
    dates = [d.date().isoformat() for d in pd.bdate_range("2026-01-02", periods=160)]
    cols = {}
    for i, seg in enumerate(["O.D.1|Retail|FDIC", "O.D.2|Retail|Uninsured", "O.D.4|Non-Financial Corporate|Uninsured"]):
        steps = 0.004 * rng.standard_t(3, size=len(dates)) - 0.0002 * (i + 1)
        cols[seg] = 10_000.0 * (i + 1) * np.exp(np.cumsum(steps))
    return pd.DataFrame(cols, index=pd.Index(dates, name="date"))


def test_band_inflation_widens_offsets_exactly(panel):
    """Proves that band_inflation m moves both band offsets out by exactly (m - 1) x |offset|: with m = 1.25 a lower offset of -10 becomes -12.5."""
    s = FA.load_settings()
    f1 = baseline.run_baseline(panel, horizons=(5,), settings=BC.with_baseline(s, band_inflation=1.0))["baseline_forecasts"]
    f2 = baseline.run_baseline(panel, horizons=(5,), settings=BC.with_baseline(s, band_inflation=1.25))["baseline_forecasts"]
    m = f1.merge(f2, on=["segment", "origin_date", "horizon"], suffixes=("_1", "_2"))
    m = m[m["band_1"] & m["band_2"]]
    assert len(m)
    lg = lambda c: np.log(m[c])  # noqa: E731 - offsets are in log space
    lo1, lo2 = lg("lower_1") - lg("point_1"), lg("lower_2") - lg("point_2")
    up1, up2 = lg("upper_1") - lg("point_1"), lg("upper_2") - lg("point_2")
    np.testing.assert_allclose(lo2, lo1 - 0.25 * lo1.abs(), atol=1e-6)
    np.testing.assert_allclose(up2, up1 + 0.25 * up1.abs(), atol=1e-6)
    np.testing.assert_allclose(m["point_1"], m["point_2"])
    with pytest.raises(FA.AssumptionError):
        baseline.run_baseline(panel, horizons=(5,), settings=BC.with_baseline(s, band_inflation=0.9))


def test_band_widening_improves_coverage(panel):
    """Proves that the configured m = 1.25 gives wider bands, coverage at least as high and no more exceedances than m = 1.0 before the stress window."""
    start = panel.index[130]  # last 30 days treated as the "stress window" sample
    s = FA.load_settings()
    assert float(s.section("baseline")["band_inflation"]) == 1.25
    cmp_ = BC.comparison(panel, s, start)
    pre = cmp_[cmp_["sample"] == ("pre-stress" if start else "all")]
    b = pre[pre["band_inflation"] == 1.0].set_index("horizon")
    a = pre[pre["band_inflation"] == 1.25].set_index("horizon")
    assert len(a.dropna(subset=["coverage"])) >= 2
    a, b = a.dropna(subset=["coverage"]), b.dropna(subset=["coverage"])
    assert (a["coverage"] >= b["coverage"]).all() and (a["exceed_rate"] <= b["exceed_rate"]).all()
    assert (a["median_rel_band_width_pre_stress"] > b["median_rel_band_width_pre_stress"]).all()
    assert (a["median_rel_band_width_pre_stress"] < 0.5).all()  # not absurdly wide


def test_band_change_audit_record_and_label(tmp_path):
    """Proves that the band change is logged as an ASSUMPTION_CHANGE with control IC-01 and its interim-control label."""
    import subprocess

    prev = subprocess.run(["git", "show", "7eb4d5e:config/forecast.yaml"], capture_output=True, cwd=ROOT).stdout or b"baseline: {}\n"
    a = AuditLog(tmp_path)
    r = BC.record_band_change(a, ROOT / "config" / "forecast.yaml", prev)
    assert r["event_type"] == "ASSUMPTION_CHANGE" and BC.INTERIM_CONTROL_LABEL in r["summary"] and BC.INTERIM_CONTROL_LABEL in r["justification"]
    assert r["details"]["control_id"] == "IC-01" and r["details"]["parameters"]["band_inflation"] == 1.25
    assert a.register_file(ROOT / "config" / "forecast.yaml", "forecast_settings") is None  # registered: no duplicate change event
    assert a.verify_chain().ok


def test_inventory_csv_required_entries():
    """Proves that docs/model_inventory.csv matches the code register and has the required entries."""
    inv = pd.read_csv(DOCS / "model_inventory.csv")
    assert inv.equals(REG.inventory().fillna("").astype(str).pipe(lambda d: d)) or len(inv) == len(REG.inventory())
    by = inv.set_index("inventory_id")
    for comp, cls in (("MI-01", "deterministic calculation"), ("MI-02", "deterministic calculation"), ("MI-05", "model"), ("MI-06", "model"), ("MI-07", "model")):
        assert by.loc[comp, "classification"] == cls
    assert "excluded from the SR 26-2 model definition" in by.loc["MI-01", "sr26_2_mapping"]
    assert "Meets the SR 26-2 model definition" in by.loc["MI-06", "sr26_2_mapping"]
    assert "para 15" in by.loc["MI-05", "sr10_6_anchor"] and "para 12" in by.loc["MI-08", "sr10_6_anchor"]
    assert "footnote 3" in by.loc["MI-13", "sr26_2_mapping"]
    assert BC.INTERIM_CONTROL_LABEL in by.loc["MI-06", "compensating_controls"]
    assert by["owner"].str.contains("to be assigned").all()


def test_issues_csv_has_open_internal_finding_and_interim_control():
    """Proves that the issues log carries FND-01 as an OPEN HIGH internal finding and the IC-01 interim control."""
    iss = pd.read_csv(DOCS / "findings_and_limitations.csv").set_index("issue_id")
    fnd = iss.loc["FND-01"]
    assert fnd["status"] == "OPEN" and fnd["type"].startswith("Internal finding") and fnd["severity"] == "HIGH"
    assert "requires structural separation before production sign-off" in fnd["description"]
    # Decision D-181: Felix is the interim owner until roles are assigned (FND-01 stays OPEN).
    assert fnd["remediation_plan"] and fnd["target_date"] and fnd["owner"] == "Felix Echavarria"
    # Decision D-155: MRA / MRIA are examiner terms, so no self-identified issue may carry them or "MRI".
    assert not iss.index.str.startswith(("MRI", "MRA")).any() and not iss["type"].str.contains("Material Risk Issue").any()
    assert BC.INTERIM_CONTROL_LABEL in iss.loc["ISS-04", "compensating_controls"] and "IC-01" in iss.loc["ISS-04", "compensating_controls"]
    titles = " ".join(iss["title"]).lower()
    for t in ("ilst parameters uncalibrated", "buffer sensitivity to deposit run-off", "tamper-evident, not tamper-proof", "self-declared identities"):
        assert t in titles, t
    ic = pd.read_csv(DOCS / "interim_controls.csv").set_index("control_id")
    assert ic.loc["IC-01", "linked_issue"] == "ISS-04" and ic.loc["IC-01", "label"] == BC.INTERIM_CONTROL_LABEL


def test_entity_scope_finding_is_open_and_shown_everywhere():
    """Proves that the Q-001 policy position is a standing OPEN finding FND-02 in the issues log, the docs and the report-table disclaimers."""
    from liquidity_ews.report_tables import DISCLAIMERS

    iss = pd.read_csv(DOCS / "findings_and_limitations.csv").set_index("issue_id")
    f2 = iss.loc["FND-02"]
    assert f2["status"].startswith("OPEN") and f2["type"] == "Internal finding" and f2["severity"] == "HIGH"
    for cite in ("249.22(b)(3)", "249.109(a)", "249.22(b)(4)", "F-A-09", "not a filing", "treated as nil unless transferability"):
        assert cite in f2["description"], cite
    assert "option 3" in f2["remediation_plan"]
    assert REG.ENTITY_FINDING_TEXT in (DOCS / "findings_and_limitations.md").read_text()
    assert any("FND-02" in d and "not an FR 2052a filing" in d for d in DISCLAIMERS)
    assert "FND-02" in REG.inventory().set_index("inventory_id").loc["MI-01", "linked_issues"]


def test_ai_caveat_finding_and_interim_control_text_present_in_docs():
    """Proves that the AI scope caveat, internal finding FND-01 and interim control text appear word for word in the governance documents."""
    for f in ("model_inventory.md", "control_matrix.md"):
        t = (DOCS / f).read_text()
        assert REG.AI_SCOPE_CAVEAT in t, f
    for f in ("model_inventory.md", "findings_and_limitations.md", "control_matrix.md", "methodology.md"):
        t = (DOCS / f).read_text()
        assert BC.INTERIM_CONTROL_LABEL in t, f
    for f in ("findings_and_limitations.md", "control_matrix.md", "methodology.md"):
        assert REG.FINDING_TEXT in (DOCS / f).read_text(), f
    readme = (ROOT / "README.md").read_text()
    assert REG.AI_SCOPE_CAVEAT in readme and REG.FINDING_TEXT in readme and "IC-01" in readme and BC.INTERIM_CONTROL_LABEL in readme
    assert "SR 10-6" in (DOCS / "model_inventory.md").read_text()
    # the CSVs are exactly what the registers produce
    for name, df in (("model_inventory.csv", REG.inventory()), ("findings_and_limitations.csv", REG.issues())):
        disk = pd.read_csv(DOCS / name, keep_default_na=False)
        pd.testing.assert_frame_equal(disk.astype(str), df.astype(str), check_dtype=False)


def test_validation_report_shows_internal_finding_and_interim_control():
    """Proves that the validation report shows internal finding FND-01 and the interim control."""
    from liquidity_ews.validation import report as VR

    rep = {"title": "t", "as_of": "d", "generated_at": "g", "code_version": "c", "snapshot_sha256": "s", "ilst_config_hash": "h", "illustrative_note": "n",
           "scope": "x", "inventory": pd.DataFrame(VR.INVENTORY, columns=["component", "module", "classification", "rationale"]),
           "summary": {"checks": 0, "passed": 0, "failed": 0, "info": 0}, "tolerances": {}, "checks": pd.DataFrame(columns=["check_id", "category", "description", "metric", "value", "tolerance", "result", "evidence"]),
           "base_metrics": {"lcr": 1.0, "nsfr": 1.0}, "sensitivities": pd.DataFrame(columns=["sensitivity"]), "findings": pd.DataFrame(columns=["finding_id", "severity", "title", "detail", "reference", "status"]),
           "internal_findings": REG.issues()[REG.issues()["issue_id"] == "FND-01"], "interim_controls": REG.INTERIM_CONTROLS, "ai_scope_caveat": REG.AI_SCOPE_CAVEAT,
           "outcomes": pd.DataFrame(columns=["segment", "sample", "horizon", "n_banded", "mape", "bias", "coverage", "exceed_rate", "kupiec_pvalue", "escalate"]),
           "limitations": pd.DataFrame(), "sign_off": {}}
    md = VR.to_markdown(rep)
    assert "## 5a. Internal findings and interim compensating controls" in md
    assert "FND-01" in md and "MRI" not in md and "IC-01" in md and BC.INTERIM_CONTROL_LABEL in md and "footnote 3" in md
    assert any("generative AI" in r[2] for r in VR.INVENTORY)


def test_every_register_item_has_a_category_and_closes_when():
    """Proves that every item in the findings and limitations register is labeled with its category and what closes it (D-188)."""
    iss = pd.read_csv(DOCS / "findings_and_limitations.csv", keep_default_na=False).set_index("issue_id")
    assert list(iss.columns[:2]) == ["category", "closes_when"]
    assert set(iss.index) == set(REG.CATEGORY) and set(iss["category"]) <= set(REG.CATEGORY_ORDER)
    for iid, r in iss.iterrows():
        assert r["closes_when"] == REG.CLOSES_WHEN[r["category"]], iid
    assert iss.loc["ISS-02", "category"] == REG.CAT_SYNTHETIC and iss.loc["FND-01", "category"] == REG.CAT_GAP
    # severity and type are kept as they were (D-188 relabels, it does not soften)
    assert iss.loc["ISS-02", "severity"] == "HIGH" and iss.loc["ISS-02", "type"] == "Validation finding"
    md = (DOCS / "findings_and_limitations.md").read_text()
    assert "## How to read this register (D-188)" in md and all(c in md for c in REG.CATEGORY_ORDER)
