"""Reconciliation control: passes on generated data, detects > $0.01, ignores < $0.01, blocks publication.

Why it matters to a reviewer:
    The reconciliation re-adds the ratios from the raw CSVs with Decimal (exact
    decimal arithmetic, no binary rounding) by separate code. These tests prove it
    agrees with the engine on real generated data, catches a 2-cent difference,
    ignores a half-cent one, and blocks publication when it fails (Decisions D-92,
    D-93, D-111).
"""

from __future__ import annotations

import copy
import dataclasses
import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import pytest

from liquidity_ews import cli, history, storage
from liquidity_ews.controls import reconciliation as R
from liquidity_ews.controls.audit import AuditLog
from liquidity_ews.forecast import ladder as L

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "firm.yaml"
TWO_CENTS = 2e-8  # USD millions
HALF_CENT = 5e-9


@pytest.fixture(scope="module")
def parts(generated, firm):
    """Fixture: the last test date's raw rows, snapshot, engine results, ladder and record counts."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    raw = R.read_raw(data, d)
    snap = storage.read_snapshot(data, d)
    dr = history.compute_date(data, firm, d)
    lad = L.build_ladder(snap, history.firm_for_date(firm, d), horizon=365)
    loaded = {t: len(snap[t]) for t in R.SNAPSHOT_TABLES}
    mc = man["snapshots"][-1]["records"]
    return d, raw, dr, lad, loaded, mc


def _run(parts, lcr=None, nsfr=None, raw=None, detail=False):
    """Helper: run the reconciliation, optionally with a replaced LCR, NSFR or raw input."""
    d, raw0, dr, lad, loaded, mc = parts
    return R.reconcile(d, raw if raw is not None else raw0, lcr or dr.lcr, nsfr or dr.nsfr, lad, loaded, mc, detail)


def test_passes_on_generated_sample_dates(generated, firm):
    """Proves that the reconciliation passes on the first, middle and last generated dates."""
    data, man = generated
    dates = [man["snapshots"][0]["date"], man["snapshots"][len(man["snapshots"]) // 2]["date"], man["snapshots"][-1]["date"]]
    for d in dates:
        rc = R.reconcile_date(data, firm, d)
        assert rc.passed, rc.checks[rc.checks["status"] == "FAIL"].head().to_dict("records")
        s = rc.summary()
        for lvl in ("LCR:record", "LCR:rule", "LCR:category", "LCR:total", "NSFR:record", "NSFR:rule", "NSFR:total", "LCR:completeness",
                    "NSFR:completeness", "DATA:count", "LADDER:ladder"):
            assert lvl in s["by_level"] and not s["by_level"][lvl].startswith("0 failed / 0")
        assert rc.max_abs_variance_usd < 0.01
        assert rc.n_checks > 5000


def test_decimal_units():
    """Proves the Decimal helpers: exact conversion, float error far below a cent, and MIN(Maturity Amount, Collateral Value) = 80.00."""
    # one cent in data units (USD millions) is 1e-8: the comparison is done on exact Decimals of both sides
    assert R.D("1234.56") == Decimal("1234.56")
    assert (R.D(0.1) - Decimal("0.1")) * R.UNITS_PER_USD < Decimal("1e-10")  # float representation error far below a cent
    assert R.independent_amount({"maturity_amount": "100.00", "collateral_value": "80.00"}, "MIN(Maturity Amount,Collateral Value)") == Decimal("80.00")


def test_detects_two_cent_line_discrepancy_and_ignores_half_cent(parts):
    """Proves that a 2-cent change on one line fails (either sign) and a half-cent change passes ($0.01 tolerance)."""
    d, raw, dr, *_ = parts
    for delta, should_fail in ((TWO_CENTS, True), (-TWO_CENTS, True), (HALF_CENT, False)):
        lcr = copy.copy(dr.lcr)
        lcr.lines = dr.lcr.lines.copy()
        i = lcr.lines.index[lcr.lines["component"] == "OUTFLOW"][0]
        lcr.lines.loc[i, "weighted_usd"] += delta
        rc = _run(parts, lcr=lcr)
        assert rc.passed is (not should_fail), delta
        if should_fail:
            f = rc.checks[rc.checks["status"] == "FAIL"]
            # the engine's category table is aggregated from its lines, so the seeded error shows at rule and category level
            assert set(f["level"]) == {"rule", "category"} and len(f) == 2
            assert all(abs(abs(v) - 0.02) < 1e-6 for v in f["variance_usd"])


def test_detects_record_and_total_discrepancies(parts):
    """Proves that a changed record amount and a changed total are both caught."""
    d, raw, dr, *_ = parts
    lcr = copy.copy(dr.lcr)
    lcr.records = dr.lcr.records.copy()
    lcr.records.loc[lcr.records.index[0], "amount_usd"] += TWO_CENTS
    rc = _run(parts, lcr=lcr)
    assert not rc.passed and set(rc.checks.loc[rc.checks["status"] == "FAIL", "level"]) == {"record"}
    nsfr = copy.copy(dr.nsfr)
    nsfr.asf = dr.nsfr.asf + TWO_CENTS
    rc = _run(parts, nsfr=nsfr)
    assert not rc.passed and list(rc.checks.loc[rc.checks["status"] == "FAIL", "key"]) == ["asf"]
    nsfr.asf = dr.nsfr.asf + HALF_CENT
    assert _run(parts, nsfr=nsfr).passed
    lcr2 = copy.copy(dr.lcr)
    lcr2.tnco = dr.lcr.tnco - TWO_CENTS
    assert not _run(parts, lcr=lcr2).passed


def test_detects_missing_record_and_raw_change(parts):
    """Proves that a record dropped between source and engine, or a changed raw value, is caught."""
    d, raw, dr, *_ = parts
    raw2 = {t: list(rows) for t, rows in raw.items()}
    raw2["O.D"] = raw2["O.D"][1:]  # a record dropped between source and engine
    rc = _run(parts, raw=raw2)
    lv = set(rc.checks.loc[rc.checks["status"] == "FAIL", "level"])
    assert {"count", "completeness"} <= lv
    raw3 = copy.deepcopy(raw)
    r0 = raw3["O.D"][0]
    r0["maturity_amount"] = str(Decimal(r0["maturity_amount"]) + Decimal("0.00000002"))  # source changed by 2 cents after the run
    assert not _run(parts, raw=raw3).passed


def test_ratios_cli_publication_gate(generated, tmp_path, monkeypatch, capsys):
    """Proves that the ratios command refuses to publish (exit 3) when reconciliation fails, unless an approved override exists."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    audit_dir = tmp_path / "audit"
    common = ["--config", str(CONFIG), "--data", str(data), "--audit-dir", str(audit_dir), "--date", d]
    out = tmp_path / "res"
    # seed a discrepancy on the independent side: one LCR factor off by 1e-6 (far above a cent on any material line)
    bad = dict(R.FACTORS)
    rid = "LCR001"
    bad[rid] = str(Decimal(bad[rid]) - Decimal("0.000001"))
    monkeypatch.setattr(R, "FACTORS", bad)
    assert cli.main(["ratios", *common, "--out-dir", str(out), "--actor", "alice"]) == 3
    assert not (out / d / "lcr_summary.csv").exists()  # nothing published
    st = json.loads((out / d / "publication_status.json").read_text())
    assert st["status"] == "BLOCKED"
    a = AuditLog(audit_dir)
    ev = [r["event_type"] for r in a.records()]
    assert "PUBLICATION" in ev and "THRESHOLD_BREACH" in ev and "RECONCILIATION" in ev
    assert a.last("PUBLICATION")["computed_status"] == "BLOCKED"
    assert any(r["indicator_id"] == "RECONCILIATION" for r in a.records() if r["event_type"] == "THRESHOLD_BREACH")
    # approved override (maker-checker) -> published under override, computed status kept
    exp = (dt.date.today() + dt.timedelta(days=3)).isoformat()
    assert cli.main(["override", "--config", str(CONFIG), "--data", str(data), "--audit-dir", str(audit_dir), "--actor", "alice", "add",
                     "--target", f"RECONCILIATION:{d}", "--computed-value", "FAIL", "--governed-value", "PASS", "--reason-code", "DATA_ERROR",
                     "--justification", "seeded test discrepancy", "--expiry", exp, "--approver", "bob"]) == 0
    assert cli.main(["ratios", *common, "--out-dir", str(out), "--actor", "alice"]) == 0
    assert (out / d / "lcr_summary.csv").exists()
    assert json.loads((out / d / "publication_status.json").read_text())["status"] == "PUBLISHED_UNDER_OVERRIDE"
    assert AuditLog(audit_dir).verify_chain().ok
    # reconcile command: exit 3 while the seeded discrepancy exists
    assert cli.main(["reconcile", *common, "--out-dir", str(tmp_path / "rc")]) == 3
    monkeypatch.undo()
    assert cli.main(["reconcile", *common, "--out-dir", str(tmp_path / "rc2")]) == 0
    assert cli.main(["audit", "--config", str(CONFIG), "--data", str(data), "--audit-dir", str(audit_dir), "verify"]) == 0


# ----------------------------------------------------------------------------- lineage
@pytest.mark.parametrize("metric", ["lcr.outflows", "lcr.inflows", "nsfr.asf", "nsfr.rsf", "lcr.line:LCR001"])
def test_trace_records_sum_to_reported_number(generated, firm, metric):
    """Proves that the records returned by lineage tracing add up exactly to the reported number."""
    from liquidity_ews.controls import lineage

    data, man = generated
    d = man["snapshots"][-1]["date"]
    t = lineage.trace(data, firm, d, metric, raw_rows=True)
    assert t.value is not None and len(t.records) > 0
    assert abs(t.records_total - t.value) < 1e-6
    assert abs(t.by_rule["weighted_usd"].sum() - t.value) < 1e-6
    assert t.snapshot_sha256 == man["snapshots"][-1]["snapshot_sha256"]
    assert set(t.summary()["file_hashes"]) == set(t.records["table"])
    assert (t.records["raw_currency"] != "").all()  # every record found in the raw files


def test_trace_ilst_ties_to_stressed_need_and_cli(generated, firm, tmp_path):
    """Proves that tracing an ILST figure ties to the stressed need and works from the command line."""
    from liquidity_ews.controls import lineage

    data, man = generated
    d = man["snapshots"][-1]["date"]
    t = lineage.trace(data, firm, d, "ilst:COMBINED")
    assert abs(t.records_total - t.value) < 1e-4  # all cumulative day-30 flow is attributed to records
    dd = lineage.trace(data, firm, d, "ilst:COMBINED:deposit_decay:30")
    assert set(dd.records["module"]) == {"deposit_decay"} and abs(dd.records_total - dd.value) < 1e-4
    out = tmp_path / "t.csv"
    assert cli.main(["trace", "--config", str(CONFIG), "--data", str(data), "--date", d, "--metric", "lcr.hqla", "--out", str(out)]) == 0
    assert out.exists()
    assert cli.main(["trace", "--config", str(CONFIG), "--data", str(data), "--metric", "bogus"]) == 2


def _recon_hand_built(res, snapshot) -> R._Checks:
    """Run the NSFR re-performance on a hand-built snapshot; the raw view is every cell as text, blanks as ""."""
    import math

    idx = {(t, str(r["record_id"])): {k: ("" if (v is None or (isinstance(v, float) and math.isnan(v))) else str(v)) for k, v in r.items()}
           for t, df in snapshot.items() for r in df.to_dict("records")}
    ck = R._Checks("T", keep_passing=False)
    R.reconcile_nsfr(ck, res, idx)
    return ck


def _nsfr_test_helpers():
    """The hand-built record helpers of test_nsfr.py."""
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    import test_nsfr

    return test_nsfr


def test_unroutable_adjustment_fallback_reconciles_independently(firm):
    """Proves that the Decimal re-performance ties an unmatched S.B.6 asset increase at 100% RSF (+40 -> 40), with its own factor copy (D-148)."""
    from liquidity_ews import nsfr

    tn = _nsfr_test_helpers()
    s = tn.snap(S_B=[tn.CAPITAL, {"product": "S.B.6", "maturity_amount": 40.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N",
                                  "collection_reference": "I.U", "product_reference": "I.U.6", "counterparty": tn.CP_NFC}])
    res = nsfr.compute_nsfr(s, firm)
    ck = _recon_hand_built(res, s)
    assert ck.failed == 0, ck.rows
    assert R.independent_factor("ADJ-FB-ASSET-INCREASE+S.B.6") == Decimal("1.00")
    assert res.rsf_lines_total == pytest.approx(40.0)


def test_aged_fail_receivables_reconcile_independently(firm):
    """Proves that the re-performance ties failed trade date receivables at 15% (bank 100 -> 15) and 50% (corporate 100 -> 50) (D-149)."""
    from liquidity_ews import nsfr

    tn = _nsfr_test_helpers()
    s = tn.snap(S_B=[tn.CAPITAL], O_S=[tn._unsettled_sale(tn.CP_FSE, 100.0, "Open"), tn._unsettled_sale(tn.CP_NFC, 100.0, "Open")])
    res = nsfr.compute_nsfr(s, firm)
    ck = _recon_hand_built(res, s)
    assert ck.failed == 0, ck.rows
    assert res.rsf_lines_total == pytest.approx(65.0)


def test_open_brokered_retail_reconciles_independently(firm):
    """Proves that the re-performance ties an Open brokered retail deposit at 0% ASF (100 -> 0) using its own factor copy (D-150)."""
    from liquidity_ews import nsfr

    tn = _nsfr_test_helpers()
    s = tn.snap(S_B=[tn.CAPITAL], O_D=[tn.dep("O.D.8", "Retail", 100.0, "Open")])
    res = nsfr.compute_nsfr(s, firm)
    ck = _recon_hand_built(res, s)
    assert ck.failed == 0, ck.rows
    assert res.asf == pytest.approx(1000.0)


def test_open_fund_shares_reconcile_independently(firm):
    """Proves that the re-performance ties an Open E-7 holding at 85% RSF (100 -> 85) using its own factor copy (D-151)."""
    from liquidity_ews import nsfr

    tn = _nsfr_test_helpers()
    s = tn.snap(S_B=[tn.CAPITAL], I_A=[tn.ia("I.A.1", 100.0, "E-7", "Open")])
    res = nsfr.compute_nsfr(s, firm)
    ck = _recon_hand_built(res, s)
    assert ck.failed == 0, ck.rows
    assert res.rsf_lines_total == pytest.approx(85.0)


def test_front_office_flag_splits_reconcile_independently(firm):
    """Proves that the re-performance ties an O.D.15 split 300 x 90% + 100 x 50% and a multifamily part on 85%, with its own factor copies, and fails a part on the wrong risk-weight line (D-171, D-172)."""
    from liquidity_ews import nsfr

    tn = _nsfr_test_helpers()
    s = tn.snap(S_B=[tn.CAPITAL], O_D=[tn.dep("O.D.15", "Retail", 400.0)], I_S=[tn.mortgage(100.0, 0.5)])
    fo = tn.front_office([("O.D-T001", 300.0, None, "Y"), ("O.D-T001", 100.0, None, None), ("I.S-T001", 60.0, "COL-1", None),
                          ("I.S-T001", 40.0, "COL-2", None)], [("COL-1", "Y"), ("COL-2", "N")])
    res = nsfr.compute_nsfr(s, firm, front_office=fo)
    ck = _recon_hand_built(res, s)
    assert ck.failed == 0, ck.rows
    assert res.asf == pytest.approx(1320.0) and res.rsf_lines_total == pytest.approx(60 * 0.65 + 40 * 0.85)
    assert R.independent_factor("SUPP-NSFR-001*UNID") == Decimal("0.50") and R.independent_factor("NSFR-072*MF-073") == Decimal("0.65")
    # A multifamily part put on the 65% line although the raw risk weight is 50% (above the 20% cut-off) is caught.
    bad = res.records.copy()
    sel = bad["rule_id"] == "NSFR-072*MF-078"
    bad.loc[sel, "rule_id"] = "NSFR-072*MF-073"
    ck2 = R._Checks("T", keep_passing=False)
    R.reconcile_nsfr(ck2, dataclasses.replace(res, records=bad), {(t, str(r["record_id"])): {k: "" if v is None or v != v else str(v) for k, v in r.items()}
                                                                  for t, df in s.items() for r in df.to_dict("records")})
    assert any(r["measure"] == "multifamily line by risk weight" and r["status"] == "FAIL" for r in ck2.rows)


def test_history_reads_the_front_office_and_falls_back_without_the_columns(generated, firm):
    """Proves that history.compute_date reaches the front office of a generated date by the D-160 route and, as the columns are not there yet, weights retail O.D.15 at 50% with the reason stated (D-171)."""
    from liquidity_ews import history, nsfr_flags

    data, man = generated
    d = man["snapshots"][-1]["date"]
    fo = nsfr_flags.load(data, d)
    assert fo.available and not fo.has(nsfr_flags.PAYEE_COLUMN) and not fo.has(nsfr_flags.FAMILY_COLUMN)
    r = history.compute_date(data, firm, d)
    f = {x.code: x for x in r.nsfr.findings}
    assert "no identified_retail_payee column" in f["OD15_PAYEE_NOT_IDENTIFIED"].message
    assert f["ONE_TO_FOUR_FAMILY_NOT_TESTED"].message.startswith("NOT TESTED")
    rc = R.reconcile_date(data, firm, d, r)
    assert rc.passed
