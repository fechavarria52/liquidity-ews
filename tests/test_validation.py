"""Independent challenge (2LoD): report generated, sensitivities directionally correct, limitations pulled from decisions.md.

Why it matters to a reviewer:
    Shows the independent validation (2LoD) produces its report, that every
    adverse sensitivity moves the ratios the expected way (Decision D-96), and that
    the limitations listed come from docs/decisions.md rather than being typed
    separately.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from liquidity_ews import cli, history, storage
from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.ilst import schema
from liquidity_ews.validation import limitations as LIM, report as VR, sensitivity as S

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "firm.yaml"


@pytest.fixture(scope="module")
def sens(generated, firm):
    """Fixture: the validation sensitivities on the last test date."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    return S.run_sensitivities(storage.read_snapshot(data, d), history.firm_for_date(firm, d), schema.load_config(), d)


def test_sensitivities_directionally_correct(sens):
    """Proves that no adverse shock improves, and no favorable shock worsens, LCR, NSFR, survival or surplus."""
    base, t = sens
    t = t.set_index("sensitivity")
    assert t["direction_ok"].all(), t.loc[~t["direction_ok"], "direction_violations"]
    # deposit run-off: +10% lowers LCR, NSFR and the buffer surplus; -10% raises them
    up, dn = t.loc["DEP_RUNOFF_+10%"], t.loc["DEP_RUNOFF_-10%"]
    assert up["d_lcr"] < 0 < dn["d_lcr"] and up["d_nsfr"] < 0 < dn["d_nsfr"]
    assert up["d_buffer_surplus_binding"] < 0 < dn["d_buffer_surplus_binding"]
    # haircuts: +5pp lowers LCR and the ILST buffer for L2A / L2B; NSFR untouched (regulatory RSF weights)
    for lvl in ("L2A", "L2B"):
        assert t.loc[f"HAIRCUT_{lvl}_+5pp", "d_lcr"] < 0 < t.loc[f"HAIRCUT_{lvl}_-5pp", "d_lcr"]
        assert t.loc[f"HAIRCUT_{lvl}_+5pp", "d_nsfr"] == 0
        assert t.loc[f"HAIRCUT_{lvl}_+5pp", "d_buffer_surplus_binding"] < 0
    # Level 1 has a 0% haircut: -5pp cannot raise it above 100% of value
    assert t.loc["HAIRCUT_L1_-5pp", "d_lcr"] == pytest.approx(0.0, abs=1e-12)
    assert t.loc["HAIRCUT_L1_+5pp", "d_lcr"] < 0
    # wholesale and inflows
    assert t.loc["WHOLESALE_+10%", "d_lcr"] <= 0 and t.loc["WHOLESALE_+10%", "d_nsfr"] <= 0
    assert t.loc["INFLOW_-10%", "d_lcr"] <= 0 and t.loc["INFLOW_-10%", "d_nsfr"] == 0
    # category switch: 85% -> 100% OAP and RSF adjustment lowers both ratios, ILST untouched
    oap = t.loc["OAP_CATEGORY_100PCT"]
    assert oap["d_lcr"] < 0 and oap["d_nsfr"] < 0 and oap["d_buffer_surplus_binding"] == 0
    assert oap["lcr"] == pytest.approx(base["lcr"] * 0.85, rel=1e-9)  # TNCO scales by 100/85
    # downgrade notch: only the ILST moves, never favorably
    n = t.loc["ILST_DOWNGRADE_+1_NOTCH"]
    assert n["d_lcr"] == 0 and n["d_buffer_surplus_binding"] <= 0


def test_haircut_shift_keeps_deduction_sign():
    """Proves that a haircut shift moves a negative (deduction) factor the right way and keeps its sign (D-96)."""
    import pandas as pd

    m = pd.DataFrame({"framework": ["LCR"] * 3, "component": ["HQLA_L2A"] * 3, "table": ["I.A"] * 3, "factor": [0.85, -0.85, 0.85], "amount": [100.0, 10.0, 50.0]})
    out = S._haircut("L2A", 0.05)(m)
    assert list(out["factor"]) == pytest.approx([0.80, -0.80, 0.80])
    assert list(out["weighted_amount"]) == pytest.approx([80.0, -8.0, 40.0])


def test_limitations_pulled_from_decisions():
    """Proves that known limitation entries (D-47, D-59, D-71) are pulled from decisions.md with a summary."""
    lim = LIM.load()
    assert {"D-47", "D-59", "D-71"} <= set(lim["decision_id"])
    assert lim["summary"].str.len().gt(0).all()


def test_validation_report_and_cli(generated, firm, tmp_path):
    """Proves that validate-model writes the report files and the CLI returns success."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    out = tmp_path / "val"
    audit_dir = tmp_path / "audit"
    rc = cli.main(["validate-model", "--config", str(CONFIG), "--data", str(data), "--audit-dir", str(audit_dir), "--date", d,
                   "--out-dir", str(out), "--stability-step", "10", "--workers", "1", "--actor", "validator-2lod"])
    assert rc == 0
    md = (out / "model_validation_report.md").read_text()
    for sec in ("## 1. Scope", "## 2. Component inventory", "## 3. Tests run and results", "## 4. Sensitivities", "## 5. Findings",
                "## 6. Outcomes analysis", "## 7. Limitations", "## 8. Sign-off"):
        assert sec in md
    assert "illustrative" in md
    for k in ("inventory", "checks", "sensitivities", "outcomes", "stability_series", "findings", "limitations"):
        assert (out / f"validation_{k}.csv").exists()
    js = json.loads((out / "model_validation_report.json").read_text())
    assert set(js["sign_off"].values()) == {""}  # left blank for the validator
    chk = {c["check_id"]: c for c in js["checks"]}
    for cid in ("BM-01", "BM-02", "BM-03", "BM-05", "BM-07", "ST-DET", "ST-CONT"):
        assert chk[cid]["result"] == "PASS", chk[cid]
    assert {"model", "deterministic calculation"} <= {r["classification"] for r in js["inventory"]}
    assert any(f["finding_id"] == "F-ILST-CAL" and f["severity"] == "HIGH" for f in js["findings"])
    # Decision D-156 (Q-001 option 1): the reporting-entity scope is a standing HIGH finding tied to FND-02,
    # and the internal findings table (D-155) lists FND-01 and FND-02.
    ent = [f for f in js["findings"] if f["finding_id"] == "F-ENTITY-SCOPE"]
    assert len(ent) == 1 and ent[0]["severity"] == "HIGH" and "FND-02" in ent[0]["reference"] and "249.109(a)" in ent[0]["detail"]
    assert {r["issue_id"] for r in js["internal_findings"]} == {"FND-01", "FND-02"}
    # Decisions D-159 / D-160 (Q-058 option 3): the buffer concentration test runs on the securities master of the
    # date; with the owner's limits approved (D-165) it raises a MEDIUM finding only for a breach or an unlinked
    # part of the buffer, and never reads "limits not approved".
    bc = [f for f in js["findings"] if f["finding_id"] == "F-BUFFER-CONC"]
    assert len(bc) <= 1 and all("limits not approved" not in f["title"] for f in bc)
    assert all(f["severity"] == "MEDIUM" and "tested on the securities master" in f["title"] and "D-160" in f["reference"] for f in bc)
    assert (out / "validation_internal_findings.csv").exists() and "## 5a. Internal findings" in md
    a = AuditLog(audit_dir)
    assert a.last("VALIDATION_RUN")["actor"] == "validator-2lod" and a.verify_chain().ok
