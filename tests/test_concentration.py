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
    assert row["share_of_buffer"] == pytest.approx(0.30) and row["utilization"] == pytest.approx(1.2)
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
    """Proves that a misspelled treatment or dimension stops the run instead of skipping a test."""
    with pytest.raises(LIM.LimitError):
        C.check_section(_settings("exclude"))
    bad = _settings()
    bad["limits"][0]["dimension"] = "issuer_name"
    with pytest.raises(LIM.LimitError):
        C.check_section(bad)


def test_shipped_settings_carry_the_owner_limits_and_exclude_excess():
    """Proves that the shipped config/limits.yaml has the owner's six BCL limits of 2026-12-16 (10%, 15%, 25% and 25% at home, 10% and 10% outside), home North America / USD, no attribute files and exclude_excess (D-165, D-170)."""
    st = C.settings()
    assert st["treatment"] == "exclude_excess"
    assert st["security_attributes_file"] == "" and st["holding_link_file"] == ""
    assert st["home_region"] == "North America" and st["home_currency"] == "USD"
    assert [e["id"] for e in st["limits"]] == [f"BCL-0{i}" for i in range(1, 7)]
    assert [e["dimension"] for e in st["limits"]] == ["issuer_group", "sector", "region", "currency", "region", "currency"]
    assert [C.scope_of(e) for e in st["limits"]] == ["all", "all", "home", "home", "outside_home", "outside_home"]
    assert [float(e["value"]) for e in st["limits"]] == [0.10, 0.15, 0.25, 0.25, 0.10, 0.10]
    assert all(e["owner"] == "Felix Echavarria" and str(e["approval_date"]) == "2026-12-16" for e in st["limits"])


def _home_settings(treatment="exclude_excess", home=0.25, outside=0.10):
    """Region and currency limits as shipped (home 25%, every other group 10%, D-170), issuer group and sector blank."""
    lims = [{"id": "BCL-01", "label": "issuer", "dimension": "issuer_group", "unit": "share", "value": None},
            {"id": "BCL-02", "label": "sector", "dimension": "sector", "unit": "share", "value": None},
            {"id": "BCL-03", "label": "home region", "dimension": "region", "scope": "home", "unit": "share", "value": home},
            {"id": "BCL-04", "label": "home currency", "dimension": "currency", "scope": "home", "unit": "share", "value": home},
            {"id": "BCL-05", "label": "other regions", "dimension": "region", "scope": "outside_home", "unit": "share", "value": outside},
            {"id": "BCL-06", "label": "other currencies", "dimension": "currency", "scope": "outside_home", "unit": "share", "value": outside}]
    for e in lims:
        e.update(owner="", approval_date="", escalation="", citation="test")
    return {"treatment": treatment, "security_attributes_file": "", "holding_link_file": "", "home_region": "North America",
            "home_currency": "USD", "limits": lims}


def _world():
    """Buffer 1,000: exempt UST 300; non-exempt F1 150 (Europe, EUR), F2 80 (Asia Pacific, JPY), D1 200 (North America, USD)."""
    h = pd.DataFrame({"record_id": ["UST", "F1", "F2", "D1"], "diversification_exempt": [True, False, False, False],
                      "buffer_value": [300.0, 150.0, 80.0, 200.0]})
    a = pd.DataFrame({"record_id": ["F1", "F2", "D1"], "security_id": ["S1", "S2", "S3"], "weight": [1.0] * 3,
                      "issuer": ["Bank E", "Bank J", "Corp U"], "issuer_group": ["GE", "GJ", "GU"], "sector": ["Financials"] * 3,
                      "region": ["Europe", "Asia Pacific", "North America"], "currency": ["EUR", "JPY", "USD"]})
    return h, a, 1000.0


def test_foreign_region_and_currency_are_each_tested_against_ten_percent():
    """Proves that Europe / EUR at 15% breach the 10% outside-home limits (excess 50 each), Asia Pacific / JPY at 8% are within, home North America / USD at 20% is within 25%, and F1 is excluded once (50, not 100)."""
    h, a, total = _world()
    r = C.assess(h, total, a, _home_settings())
    rows = r["rows"].set_index(["limit_id", "group"])
    assert rows.loc[("BCL-05", "Europe"), "status"] == LIM.BREACH and rows.loc[("BCL-05", "Europe"), "excess"] == pytest.approx(50.0)
    assert rows.loc[("BCL-05", "Europe"), "share_of_buffer"] == pytest.approx(0.15) and rows.loc[("BCL-05", "Europe"), "limit_value"] == 0.10
    assert rows.loc[("BCL-05", "Asia Pacific"), "status"] == LIM.WITHIN and rows.loc[("BCL-05", "Asia Pacific"), "share_of_buffer"] == pytest.approx(0.08)
    assert rows.loc[("BCL-06", "EUR"), "excess"] == pytest.approx(50.0) and rows.loc[("BCL-06", "JPY"), "status"] == LIM.WITHIN
    assert rows.loc[("BCL-03", "North America"), "status"] == LIM.WITHIN and rows.loc[("BCL-03", "North America"), "share_of_buffer"] == pytest.approx(0.20)
    assert rows.loc[("BCL-04", "USD"), "status"] == LIM.WITHIN
    # The home limits never see a foreign group, and the outside limits never see the home group.
    assert set(r["rows"].loc[r["rows"]["limit_id"] == "BCL-03", "group"]) == {"North America"}
    assert "USD" not in set(r["rows"].loc[r["rows"]["limit_id"] == "BCL-06", "group"])
    # F1 is over the region and the currency limit by 50 each: left out once, at its largest excess.
    assert r["excluded_total"] == pytest.approx(50.0)


def test_home_only_buffer_shows_zero_outside_and_excludes_nothing():
    """Proves that a buffer held only in North America / USD (200 of 1,000) shows BCL-05 and BCL-06 at 0 within limit, nothing excluded."""
    h, a, total = _world()
    h = h[h["record_id"].isin(["UST", "D1"])]
    r = C.assess(h, total, a[a["record_id"] == "D1"], _home_settings())
    out = r["rows"][r["rows"]["limit_id"].isin(["BCL-05", "BCL-06"])]
    assert out["group"].tolist() == ["(none outside North America)", "(none outside USD)"]
    assert out["non_exempt_value"].tolist() == [0.0, 0.0] and set(out["status"]) == {LIM.WITHIN}
    assert out["share_of_buffer"].tolist() == [0.0, 0.0] and r["excluded_total"] == 0.0


def test_home_limit_breach_and_foreign_breach_exclude_each_holding_once():
    """Proves that North America at 30% over 25% (excess 50) and Europe at 15% over 10% (excess 50) exclude 100 in total, each holding once."""
    h, a, total = _world()
    h.loc[h["record_id"] == "D1", "buffer_value"] = 300.0
    r = C.assess(h, total, a, _home_settings())
    rows = r["rows"].set_index(["limit_id", "group"])
    assert rows.loc[("BCL-03", "North America"), "excess"] == pytest.approx(50.0) and rows.loc[("BCL-04", "USD"), "excess"] == pytest.approx(50.0)
    assert r["excluded_total"] == pytest.approx(100.0)
    # flag_only reports the same breaches and leaves the buffer alone.
    f = C.assess(h, total, a, _home_settings("flag_only"))
    assert f["excluded_total"] == 0.0 and (f["rows"]["status"] == LIM.BREACH).sum() == 4


def test_scoped_limits_without_issuer_data_report_not_tested_per_limit():
    """Proves that without attribute data each of the six limits gets its own NOT TESTED row with the non-exempt value 430."""
    h, _a, total = _world()
    r = C.assess(h, total, None, _home_settings())
    assert r["rows"]["limit_id"].tolist() == [f"BCL-0{i}" for i in (1, 2, 3, 5, 4, 6)]
    assert set(r["rows"]["status"]) == {C.NOT_TESTED} and r["rows"]["non_exempt_value"].tolist() == [430.0] * 6


def test_check_section_refuses_bad_scopes():
    """Proves that a scope on sector, a scope without a home key, two home limits or an unscoped limit beside a scoped one on the same dimension stop the run."""
    C.check_section(_home_settings())
    for change in ("sector", "no_home", "two_home", "all_and_home", "typo"):
        st = _home_settings()
        if change == "sector":
            st["limits"][1]["scope"] = "home"
        elif change == "no_home":
            st["home_region"] = ""
        elif change == "two_home":
            st["limits"][4]["scope"] = "home"
        elif change == "all_and_home":
            st["limits"][4]["scope"] = ""
        else:
            st["limits"][4]["scope"] = "outside"
        with pytest.raises(LIM.LimitError):
            C.check_section(st)


def test_home_groups_come_from_the_settings_or_the_shipped_file():
    """Proves that the home region and currency are read from the settings, and from config/limits.yaml when hand-made settings leave them out."""
    assert C.home_groups({"home_region": "Europe", "home_currency": "EUR"}) == {"region": "Europe", "currency": "EUR"}
    assert C.home_groups({}) == {"region": "North America", "currency": "USD"}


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


# ---------------------------------------------------------------- the securities master (Decision D-160)
def _fake_front_office():
    """Two I.A records: I.A-000001 = 60 in SM-1 + 40 in SM-2; I.A-000002 = 50 in SM-1 + 50 with no security (a loan row)."""
    from liquidity_ews.source_codes import FrontOffice

    rows = pd.DataFrame({"record_id": ["I.A-000001", "I.A-000001", "I.A-000002", "I.A-000002", "O.D-000001"],
                         "collateral_id": ["COL-1", "COL-2", "COL-3", None, None], "market_value": [60.0, 40.0, 50.0, 50.0, None]})
    coll = pd.DataFrame({"collateral_id": ["COL-1", "COL-2", "COL-3"], "security_id": ["SM-1", "SM-2", "SM-1"]})
    sec = pd.DataFrame({"security_id": ["SM-1", "SM-2"], "security_name": ["Bond 1", "Bond 2"], "asset_type": ["CORP", "CORP"], "issuer": ["A", "B"],
                        "maturity_date": [None, None], "rating": ["A", "A"], "issuer_group": ["G1", "G2"], "sector": ["Corporate"] * 2,
                        "region": ["North America"] * 2, "currency": ["USD"] * 2})
    empty = pd.DataFrame()
    return FrontOffice(rows, empty, empty, empty, sec, coll)


def test_master_links_split_records_by_market_value_and_keep_unlinked_part(monkeypatch, tmp_path):
    """Proves that the master links I.A-000001 0.6 / 0.4 to SM-1 / SM-2 and I.A-000002 0.5 to SM-1 with 0.5 left unlinked."""
    from liquidity_ews import source_codes as SC, storage

    monkeypatch.setattr(storage, "load_manifest", lambda d: {"snapshots": [{"date": "2026-12-10", "snapshot_sha256": "x"}]})
    monkeypatch.setattr(C, "_rebuilt_sources", lambda as_of, d: pd.DataFrame())
    monkeypatch.setattr(SC, "front_office_frame", lambda s, a: _fake_front_office())
    C._LINKS.clear()
    lk = C.master_links("2026-12-10", tmp_path)
    w = {(r.record_id, r.security_id): r.weight for r in lk.itertuples()}
    assert w[("I.A-000001", "SM-1")] == pytest.approx(0.6) and w[("I.A-000001", "SM-2")] == pytest.approx(0.4)
    assert w[("I.A-000002", "SM-1")] == pytest.approx(0.5) and lk[lk["security_id"].isna()]["weight"].tolist() == pytest.approx([0.5])
    assert "O.D-000001" not in set(lk["record_id"])
    # Buffer 1,000 with I.A-000001 worth 200 and I.A-000002 worth 100 (non-exempt):
    # G1 = 200 x 0.6 + 100 x 0.5 = 170 (17%), G2 = 200 x 0.4 = 80 (8%), not linked = 100 x 0.5 = 50.
    h = pd.DataFrame({"record_id": ["I.A-000001", "I.A-000002"], "diversification_exempt": [False, False], "buffer_value": [200.0, 100.0]})
    r = C.assess(h, 1000.0, lk, _settings(), "S", "securities master", C.NOT_LINKED_GROUP)
    ig = r["rows"][r["rows"]["dimension"] == "issuer_group"].set_index("group")
    assert ig.loc["G1", "non_exempt_value"] == pytest.approx(170.0) and ig.loc["G1", "share_of_buffer"] == pytest.approx(0.17)
    assert ig.loc["G2", "non_exempt_value"] == pytest.approx(80.0) and ig.loc["G1", "status"] == LIM.PLACEHOLDER
    assert ig.loc[C.NOT_LINKED_GROUP, "non_exempt_value"] == pytest.approx(50.0) and ig.loc[C.NOT_LINKED_GROUP, "status"] == C.NOT_TESTED
    assert r["unlinked_value"] == pytest.approx(50.0) and r["excluded_total"] == 0.0 and r["tested"]


def test_override_files_win_over_the_master(tmp_path):
    """Proves that a configured but missing override file gives no attribute data (NOT TESTED), never a silent fall back to the master."""
    st = _settings()
    st.update(security_attributes_file=str(tmp_path / "missing.csv"), holding_link_file=str(tmp_path / "missing_link.csv"))

    class Inp:
        as_of, data_dir = "2026-12-10", tmp_path

    at, src = C.attribute_data(st, Inp())
    assert at is None and src.startswith("none: override file not found")


def test_snapshot_without_data_folder_has_no_master():
    """Proves that a snapshot built in memory (no data folder) reads NOT TESTED with the reason stated."""

    class Inp:
        as_of, data_dir = "2026-12-10", None

    at, src = C.attribute_data(_settings(), Inp())
    assert at is None and "without a data folder" in src


def test_master_on_generated_history_tests_every_holding_and_keeps_the_buffer(generated, firm):
    """Proves that on the generated history the master links the whole non-exempt buffer: shares add up to it, 0 unlinked, every group within the shipped limits, 0 excluded, buffer unchanged."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    cfg = schema.load_config()
    st = cfg.settings.data
    snap = storage_read(data, d)
    with_master = build_inputs(snap, firm, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], d, data_dir=data)
    without = build_inputs(snap, firm, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], d)
    for sid in cfg.scenario_ids():
        r = C.for_scenario(with_master, cfg.scenario(sid).data, None, sid)
        assert r["tested"] and r["attribute_source"].startswith("securities master") and r["unlinked_value"] == 0.0
        assert r["excluded_total"] == 0.0 and set(r["rows"]["status"]) == {LIM.WITHIN}
        h, _ = C.holdings(with_master.inventory, with_master.cash0, {c: float(v["haircut"]) for c, v in cfg.scenario(sid).data["hqla_monetization"]["classes"].items()})
        ne = float(h.loc[~h["diversification_exempt"].astype(bool), "buffer_value"].sum())
        for dim, g in r["rows"].groupby("dimension"):
            assert g["non_exempt_value"].sum() == pytest.approx(ne)
    a = B.buffer_requirement(with_master, cfg)["by_scenario"]
    b = B.buffer_requirement(without, cfg)["by_scenario"]
    assert a["buffer"].tolist() == pytest.approx(b["buffer"].tolist()) and a["surplus"].tolist() == pytest.approx(b["surplus"].tolist())


def test_master_refused_when_the_stored_i_a_table_differs(generated, firm, tmp_path):
    """Proves that a manifest whose I.A hash does not match the rebuilt records gives no attribute data, with the reason, instead of a guessed link."""
    import json
    import shutil

    data, man = generated
    d = man["snapshots"][-1]["date"]
    m = json.loads((data / "manifest.json").read_text())
    m["snapshots"][-1]["files"]["I.A"] = "0" * 64
    m["snapshots"][-1]["snapshot_sha256"] = "changed"
    shutil.copytree(data / "snapshots", tmp_path / "snapshots")
    (tmp_path / "manifest.json").write_text(json.dumps(m))

    class Inp:
        as_of, data_dir = d, tmp_path

    at, src = C.attribute_data(_settings(), Inp())
    assert at is None and "securities master not available" in src and "differs from the manifest" in src


def storage_read(data, d):
    """Read one stored snapshot (a small wrapper so the tests above read in plain words)."""
    from liquidity_ews import storage

    return storage.read_snapshot(data, d)
