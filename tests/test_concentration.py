"""Tests for the Reg YY buffer concentration tests by issuer group, sector, region and currency (ilst/concentration.py, Decision D-159).

Plain-English summary:
    Small hand-made holdings and attribute tables, with round numbers, so each
    share, excess and excluded amount can be worked out by hand.
"""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from helpers import frame
from ilst_helpers import SETTINGS, scenario, write_config
from liquidity_ews import limits as LIM
from liquidity_ews.ilst import buffer as B
from liquidity_ews.ilst import concentration as C
from liquidity_ews.ilst import schema
from liquidity_ews.ilst.inputs import build_inputs


def _settings(treatment="exclude_excess", **values):
    """Settings with the given limit values by dimension (others blank) and no files."""
    lims = [{"id": f"BCL-0{i}", "label": d, "dimension": d, "unit": "share", "value": values.get(d), "owner": "", "approval_date": "",
             "escalation": "", "citation": "test"} for i, d in enumerate(C.DIMENSIONS, 1)]
    return {"treatment": treatment, "security_attributes_file": "", "holding_link_file": "", "limits": lims}


def _holdings():
    """Buffer 1,000: cash 400, an exempt UST holding 300 and non-exempt holdings H1 200 and H2 100 (issuer group G1)."""
    h = pd.DataFrame({"record_id": ["UST", "H1", "H2"], "diversification_exempt": [True, False, False], "buffer_value": [300.0, 200.0, 100.0]})
    return h, 1000.0


def _attrs(**over):
    """Attributes for H1 and H2: same issuer group G1, sector Financials, region Europe, currency EUR."""
    a = pd.DataFrame({"record_id": ["H1", "H2"], "security_id": ["S1", "S2"], "weight": [1.0, 1.0], "issuer": ["Bank A", "Bank A sub"], "issuer_group": ["G1", "G1"],
                      "sector": ["Financials", "Financials"], "region": ["Europe", "Europe"], "currency": ["EUR", "EUR"]})
    for k, v in over.items():
        a[k] = v
    return a


def test_no_issuer_data_reports_not_tested_and_excludes_nothing():
    """Proves that without attribute data every dimension reports NOT TESTED with the non-exempt value 300 and nothing is excluded."""
    h, total = _holdings()
    r = C.assess(h, total, None, _settings(issuer_group=0.10))
    assert not r["tested"] and r["excluded_total"] == 0.0
    assert list(r["rows"]["status"]) == [C.NOT_TESTED] * 4
    assert r["rows"]["non_exempt_value"].tolist() == [300.0] * 4
    assert r["rows"]["share_of_buffer"].iloc[0] == pytest.approx(0.30)


def test_issuer_group_excess_is_excluded_by_hand():
    """Proves that group G1 at 300 of 1,000 against a 25% limit breaches with excess 50, excluded pro rata (H1 33.33, H2 16.67)."""
    h, total = _holdings()
    r = C.assess(h, total, _attrs(), _settings(issuer_group=0.25))
    row = r["rows"][r["rows"]["dimension"] == "issuer_group"].iloc[0]
    assert row["group"] == "G1" and row["status"] == LIM.BREACH
    assert row["share_of_buffer"] == pytest.approx(0.30) and row["utilisation"] == pytest.approx(1.2)
    assert row["excess"] == pytest.approx(50.0) and row["excluded"] == pytest.approx(50.0)
    assert r["excluded_total"] == pytest.approx(50.0)


def test_flag_only_reports_breach_but_excludes_nothing():
    """Proves that with treatment flag_only the same breach (excess 50) is reported and nothing is excluded."""
    h, total = _holdings()
    r = C.assess(h, total, _attrs(), _settings("flag_only", issuer_group=0.25))
    row = r["rows"][r["rows"]["dimension"] == "issuer_group"].iloc[0]
    assert row["status"] == LIM.BREACH and row["excess"] == pytest.approx(50.0) and row["excluded"] == 0.0
    assert r["excluded_total"] == 0.0


def test_blank_limit_is_placeholder_with_share_shown():
    """Proves that a blank limit reports PLACEHOLDER with the share (sector Financials 30%) and no excess."""
    h, total = _holdings()
    r = C.assess(h, total, _attrs(), _settings())
    row = r["rows"][r["rows"]["dimension"] == "sector"].iloc[0]
    assert row["status"] == LIM.PLACEHOLDER and row["share_of_buffer"] == pytest.approx(0.30) and row["excess"] == 0.0
    assert r["excluded_total"] == 0.0


def test_blank_issuer_group_falls_back_to_issuer():
    """Proves that a blank issuer_group groups by issuer: Bank A 200 (20%) and Bank A sub 100 (10%), limit 15% gives excess 50 on Bank A only."""
    h, total = _holdings()
    r = C.assess(h, total, _attrs(issuer_group=["", None]), _settings(issuer_group=0.15))
    rows = r["rows"][r["rows"]["dimension"] == "issuer_group"].set_index("group")
    assert rows.loc["Bank A", "excess"] == pytest.approx(50.0) and rows.loc["Bank A", "status"] == LIM.BREACH
    assert rows.loc["Bank A sub", "status"] == LIM.WITHIN
    assert r["excluded_total"] == pytest.approx(50.0)


def test_holding_is_excluded_once_across_dimensions():
    """Proves that the largest per-holding excess across dimensions is excluded, not the sum: issuer 50 and region 100 give 100."""
    # Issuer group G1 300 vs 25% of 1,000: excess 50. Region Europe 300 vs 20%: excess 100.
    # Per holding: H1 max(33.33, 66.67) = 66.67, H2 max(16.67, 33.33) = 33.33; total 100, not 150.
    h, total = _holdings()
    r = C.assess(h, total, _attrs(), _settings(issuer_group=0.25, region=0.20))
    assert r["excluded_total"] == pytest.approx(100.0)


def test_holding_without_attributes_is_not_tested():
    """Proves that a holding missing from the attribute file shows as NOT TESTED (100) and the covered one is tested alone (200)."""
    h, total = _holdings()
    r = C.assess(h, total, _attrs().iloc[:1], _settings(currency=0.25))
    cur = r["rows"][r["rows"]["dimension"] == "currency"].set_index("group")
    assert cur.loc["EUR", "non_exempt_value"] == pytest.approx(200.0) and cur.loc["EUR", "status"] == LIM.WITHIN
    assert cur.loc[C.NO_DATA_GROUP, "non_exempt_value"] == pytest.approx(100.0) and cur.loc[C.NO_DATA_GROUP, "status"] == C.NOT_TESTED
    assert r["coverage"] == pytest.approx(2 / 3)


def test_check_section_rejects_unknown_treatment_and_dimension():
    """Proves that a misspelt treatment or dimension stops the run instead of skipping a test."""
    with pytest.raises(LIM.LimitError):
        C.check_section(_settings("exclude"))
    bad = _settings()
    bad["limits"][0]["dimension"] = "issuer_name"
    with pytest.raises(LIM.LimitError):
        C.check_section(bad)


def test_shipped_settings_are_blank_and_exclude_excess():
    """Proves that the shipped config/limits.yaml has four blank, unapproved BCL limits, no attribute files and treatment exclude_excess."""
    st = C.settings()
    assert st["treatment"] == "exclude_excess"
    assert st["security_attributes_file"] == "" and st["holding_link_file"] == ""
    assert [e["dimension"] for e in st["limits"]] == list(C.DIMENSIONS)
    assert all(LIM.is_blank(e.get(k)) for e in st["limits"] for k in ("value", "owner", "approval_date", "escalation"))


def _snap():
    """Cash 100, UST 200 (exempt) and two IG-1-Q corporate bonds of 100 each (non-exempt): discounted buffer 500 at a 0% haircut."""
    ia = [{"product": "I.A.3", "sub_product": "Federal Reserve Bank", "market_value": 100.0, "lendable_value": 100.0, "maturity_bucket": "Open",
           "collateral_class": "A-0-Q", "currency": "USD"},
          {"product": "I.A.1", "market_value": 200.0, "lendable_value": 200.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q",
           "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "currency": "USD"}]
    ia += [{"product": "I.A.1", "market_value": 100.0, "lendable_value": 100.0, "maturity_bucket": ">5 Yr", "collateral_class": "IG-1-Q",
            "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "currency": "USD"} for _ in range(2)]
    return {"I.A": frame("I.A", ia)}


def test_buffer_requirement_takes_excess_off_the_buffer(tmp_path, firm):
    """Proves that issuer groups G1 and G2 at 100 of 500 each against a 10% limit take 2 x 50 = 100 off the buffer (500 to 400)."""
    cfg = schema.load_config(write_config(tmp_path, [scenario()], buffer=dict(SETTINGS["buffer"], governing_value="discounted_value")))
    inp = build_inputs(_snap(), firm, cfg.settings.data["asset_classes"])
    ne = inp.inventory[~inp.inventory["diversification_exempt"]]
    assert ne["mv_usd"].sum() == pytest.approx(200.0)
    pd.DataFrame({"security_id": ["S1", "S2"], "issuer": ["A", "B"], "issuer_group": ["G1", "G2"], "sector": ["Corp"] * 2,
                  "region": ["US"] * 2, "currency": ["USD"] * 2}).to_csv(tmp_path / "attrs.csv", index=False)
    pd.DataFrame({"record_id": list(ne["record_id"]), "security_id": ["S1", "S2"]}).to_csv(tmp_path / "link.csv", index=False)
    st = _settings(issuer_group=0.10)
    st.update(security_attributes_file=str(tmp_path / "attrs.csv"), holding_link_file=str(tmp_path / "link.csv"))
    row = B.buffer_requirement(inp, cfg, concentration=st)["by_scenario"].iloc[0]
    assert row["buffer_before_concentration"] == pytest.approx(500.0)
    assert row["concentration_excluded"] == pytest.approx(100.0) and row["buffer"] == pytest.approx(400.0)
    flag = B.buffer_requirement(inp, cfg, concentration=dict(st, treatment="flag_only"))
    assert flag["by_scenario"].iloc[0]["buffer"] == pytest.approx(500.0)
    assert any(f.code == "BUFFER_CONCENTRATION_LIMIT" for f in flag["findings"])


def test_no_issuer_data_leaves_buffer_unchanged_and_warns(tmp_path, firm):
    """Proves that with no issuer data the buffer stays 500, nothing is excluded and a NOT TESTED warning names the 200 non-exempt value."""
    cfg = schema.load_config(write_config(tmp_path, [scenario()], buffer=dict(SETTINGS["buffer"], governing_value="discounted_value")))
    inp = build_inputs(_snap(), firm, cfg.settings.data["asset_classes"])
    out = B.buffer_requirement(inp, cfg, concentration=_settings(issuer_group=0.10))
    row = out["by_scenario"].iloc[0]
    assert row["buffer"] == pytest.approx(500.0) and row["concentration_excluded"] == 0.0
    nt = [f for f in out["findings"] if f.code == "BUFFER_CONCENTRATION_NOT_TESTED"]
    assert len(nt) == 1 and nt[0].severity == "warning" and nt[0].amount == pytest.approx(200.0)
    assert any(f.code == "BUFFER_CB1Q_NON_EXEMPT" for f in out["findings"])
    assert set(out["concentration"]["status"]) == {C.NOT_TESTED}


def test_limit_file_with_bad_concentration_section_is_refused(tmp_path):
    """Proves that limits.load refuses a limit file whose buffer_concentration treatment is not exclude_excess or flag_only."""
    data = yaml.safe_load(LIM.DEFAULT_LIMITS.read_text())
    data["buffer_concentration"]["treatment"] = "drop"
    p = tmp_path / "limits.yaml"
    p.write_text(yaml.safe_dump(data))
    with pytest.raises(LIM.LimitError):
        LIM.load(p)


def test_record_split_over_two_securities_by_market_value(tmp_path):
    """Proves that a record linked to two securities at 60 and 40 is split 0.6 / 0.4, and that without market_value it is refused."""
    pd.DataFrame({"security_id": ["S1", "S2"], "issuer": ["A", "B"], "issuer_group": ["G1", "G2"], "sector": ["Corp"] * 2,
                  "region": ["US"] * 2, "currency": ["USD"] * 2}).to_csv(tmp_path / "a.csv", index=False)
    pd.DataFrame({"record_id": ["H1", "H1"], "security_id": ["S1", "S2"], "market_value": [60.0, 40.0]}).to_csv(tmp_path / "k.csv", index=False)
    st = _settings(issuer_group=0.15)
    st.update(security_attributes_file=str(tmp_path / "a.csv"), holding_link_file=str(tmp_path / "k.csv"))
    at = C.load_attributes(st)
    assert at.set_index("security_id")["weight"].to_dict() == pytest.approx({"S1": 0.6, "S2": 0.4})
    # H1 is worth 200 of a 1,000 buffer: G1 gets 120 (12%), G2 80 (8%); H2 (100) is not in the link: NOT TESTED.
    h, total = _holdings()
    rows = C.assess(h, total, at, st)["rows"]
    ig = rows[rows["dimension"] == "issuer_group"].set_index("group")
    assert ig.loc["G1", "non_exempt_value"] == pytest.approx(120.0) and ig.loc["G1", "status"] == LIM.WITHIN
    assert ig.loc[C.NO_DATA_GROUP, "non_exempt_value"] == pytest.approx(100.0)
    pd.DataFrame({"record_id": ["H1", "H1"], "security_id": ["S1", "S2"]}).to_csv(tmp_path / "k.csv", index=False)
    with pytest.raises(ValueError):
        C.load_attributes(st)
