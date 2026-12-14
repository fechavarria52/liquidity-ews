"""wSTWF (FR Y-15 Schedule G, 12 CFR 217.406) and record coverage of the three frameworks.

Why it matters to a reviewer:
    Shows that the wSTWF weights equal 12 CFR 217.406 Table 1, that a small
    hand-built book gives the hand-computed weighted total, and that every record
    of the generated data is either mapped to a rule in each framework or
    explicitly explained (no record silently drops out of a ratio).
"""

from __future__ import annotations

import pandas as pd
import pytest

from liquidity_ews import history, reference_data as ref, rules, storage, stwf
from helpers import frame


def test_weights_are_217_406_table_1() -> None:
    """Proves that the wSTWF weight table equals 12 CFR 217.406 Table 1 and matches the Appendix VII rule factors."""
    assert stwf.WEIGHTS == {1: (0.25, 0.10, 0.0, 0.0), 2: (0.50, 0.25, 0.10, 0.0), 3: (0.75, 0.50, 0.25, 0.10), 4: (1.0, 0.75, 0.50, 0.25)}
    for r in rules.load_rules("STWF"):
        if r.stwf_item == "1.d":  # no column split in App VII: column from the record's maturity (spec 03 §13)
            assert r.stwf_column is None and r.factor == 0.25
            continue
        assert r.factor == stwf.WEIGHTS[stwf.CATEGORY_OF_ITEM[r.stwf_item]][stwf.COLUMNS.index(r.stwf_column)]


@pytest.mark.parametrize("bucket,col", [("Open", "A"), ("Day 30", "A"), ("Day 31", "B"), ("83 - 90 Days", "B"), ("91 - 120 Days", "C"),
                                        ("151 - 179 Days", "C"), ("180 - 270 Days", "C"), ("271 - 364 Days", "D"), (">= 1 Yr <= 2 Yr", None)])
def test_column_of_bucket(bucket, col) -> None:
    """Proves that each maturity bucket maps to the right FR Y-15 remaining-maturity column."""
    assert stwf.column_of_bucket(bucket) == col


def test_wstwf_hand_built(firm) -> None:
    """Proves that a small hand-built book gives the hand-computed weighted short-term wholesale funding."""
    s = {
        "O.D": frame("O.D", [{"product": "O.D.6", "counterparty": "Non-Financial Corporate", "maturity_amount": 100.0, "maturity_bucket": "Open",
                              "insured": "Uninsured", "trigger": "N", "internal": "N", "currency": "USD"},
                             {"product": "O.D.1", "counterparty": "Retail", "maturity_amount": 999.0, "maturity_bucket": "Open",
                              "insured": "FDIC", "trigger": "N", "internal": "N", "currency": "USD"}]),
        "O.S": frame("O.S", [{"product": "O.S.1", "maturity_amount": 200.0, "maturity_bucket": "Day 45", "collateral_class": "G-2-Q", "collateral_value": 210.0,
                              "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "rehypothecated": "N", "counterparty": "Bank", "currency": "USD"}]),
        "O.W": frame("O.W", [{"product": "O.W.9", "counterparty": "Bank", "maturity_amount": 400.0, "maturity_bucket": "121 - 150 Days", "internal": "N", "currency": "USD"},
                             {"product": "O.W.9", "counterparty": "Bank", "maturity_amount": 50.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N", "currency": "USD"}]),
    }
    r = stwf.compute_stwf(s, firm)
    t = r.table.set_index(["item", "column"])
    assert t.loc[("1.c", "A"), "weighted_usd"] == pytest.approx(0.25 * 100)   # unsecured non-financial, <= 30 days
    assert t.loc[("2.a", "B"), "weighted_usd"] == pytest.approx(0.25 * 200)   # L2A-secured, 31-90 days
    assert t.loc[("3.c", "C"), "weighted_usd"] == pytest.approx(0.25 * 400)   # unsecured financial, 91-180 days
    assert r.total == pytest.approx(25 + 50 + 100)  # retail deposits and >= 1 year funding are not STWF


def test_180_to_270_day_bucket_goes_to_column_c_with_range(firm) -> None:
    """Proves that funding in the 180 - 270 Days bucket takes the column C weight and the column D figure is reported (D-153)."""
    # O.W.9 from a bank (item 3.c, category 3) 1,000 at 180 - 270 days: column C 0.25 x 1,000 = 250; column D would give 100, range 150.
    s = {"O.W": frame("O.W", [{"product": "O.W.9", "counterparty": "Bank", "maturity_amount": 1000.0, "maturity_bucket": "180 - 270 Days",
                               "internal": "N", "currency": "USD"}])}
    r = stwf.compute_stwf(s, firm)
    assert r.table.set_index(["item", "column"]).loc[("3.c", "C"), "weighted_usd"] == pytest.approx(250.0)
    assert r.total == pytest.approx(250.0)
    rng = [f for f in r.findings if f.code == "STWF_180_270_IN_COLUMN_C"]
    assert rng and rng[0].amount == pytest.approx(150.0)


def test_item_1d_short_positions_weighted_by_own_column(firm) -> None:
    """Proves that item 1.d short positions take the Category 1 weight of their own column: Open 25%, 45 days 10%, 100 days 0% (D-58, D-153)."""
    # Shorts of 100 each (non-HQLA collateral): 0.25 x 100 + 0.10 x 100 + 0 x 100 = 35.
    def short(b: str) -> dict:
        return {"product": "O.S.8", "sub_product": "External Cash Transactions", "maturity_amount": 100.0, "maturity_bucket": b, "collateral_class": "IG-3",
                "collateral_value": 100.0, "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "rehypothecated": "N",
                "counterparty": "Bank", "currency": "USD"}
    r = stwf.compute_stwf({"O.S": frame("O.S", [short("Open"), short("Day 45"), short("91 - 120 Days")])}, firm)
    assert r.table.loc[r.table["item"] == "1.d", "weighted_usd"].sum() == pytest.approx(35.0)


def test_dollar_rolls_secured_by_non_hqla_are_item_4(firm) -> None:
    """Proves that O.S.3 dollar rolls secured by non-HQLA are item 4 funding: 100 Open -> 100, 100 at 45 days -> 75 (D-154)."""
    def roll(b: str) -> dict:
        return {"product": "O.S.3", "maturity_amount": 100.0, "maturity_bucket": b, "collateral_class": "A-3", "collateral_value": 100.0,
                "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "rehypothecated": "N", "counterparty": "Bank", "currency": "USD"}
    r = stwf.compute_stwf({"O.S": frame("O.S", [roll("Open"), roll("Day 45")])}, firm)
    t = r.table.set_index(["item", "column"])
    assert t.loc[("4", "A"), "weighted_usd"] == pytest.approx(100.0) and t.loc[("4", "B"), "weighted_usd"] == pytest.approx(75.0)
    assert r.total == pytest.approx(175.0)


def test_rolling_average_proxy() -> None:
    """Proves that the rolling average wSTWF proxy equals the average of the quarter-end values used."""
    idx = pd.bdate_range("2025-01-01", "2026-03-31")
    s = pd.Series(range(len(idx)), index=[d.date().isoformat() for d in idx], dtype=float)
    out = stwf.rolling_average(s).set_index("date")
    q = s.copy()
    q.index = pd.to_datetime(q.index)
    me = q.groupby(q.index.to_period("M")).last()
    quarters = me.groupby(me.index.asfreq("Q")).mean()
    exp = quarters[[pd.Period("2025Q1"), pd.Period("2025Q2"), pd.Period("2025Q3"), pd.Period("2025Q4")]].mean()
    assert out.loc["2026-02-02", "avg_wstwf_estimate"] == pytest.approx(exp)
    assert out.loc["2026-02-02", "quarters_used"] == 4
    assert out.loc["2025-02-03", "quarters_used"] == 0


def test_supplementary_rules_are_documented() -> None:
    """Proves that every supplementary rule has a unique SUPP- id, a CFR cite and a written rationale (Decision D-50)."""
    df = ref.supplementary_rules()
    assert df["rule_id"].is_unique and df["rule_id"].str.startswith("SUPP-").all()
    assert (df["cfr_cite"].str.len() > 0).all() and (df["rationale"].str.len() > 20).all()
    for fw in rules.FRAMEWORKS:
        rules.load_supplementary_rules(fw)  # parses with the same grammar, ids do not collide


def test_generated_history_has_no_unexplained_records(generated, firm) -> None:
    """Every record of a BAU date and of the last (stressed) date is mapped or explicitly explained."""
    out, man = generated
    dates = storage.list_dates(out)
    for d in (dates[0], dates[-1]):
        snap = storage.read_snapshot(out, d)
        f = history.firm_for_date(firm, d)
        ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
        for fw in rules.FRAMEWORKS:
            summ = rules.coverage_summary(ev, fw)
            assert summ["unexplained"] == 0, (d, fw, rules.coverage_report(ev, fw).query("reason == 'unmatched'"))
            ov = rules.overlap_report(ev, fw)
            assert not (ov["resolution"] == "unresolved").any(), (d, fw, ov[ov["resolution"] == "unresolved"])
            # an INFO ("not an item of this framework") rule must never cover a record that a scored rule weights
            m = ev.matches[(ev.matches["framework"] == fw) & ev.matches["active"]]
            info = set(m.loc[m["component"] == "INFO", "record_id"])
            scored = set(m.loc[m["component"] != "INFO", "record_id"])
            assert not (info & scored), (d, fw, sorted(info & scored)[:5])
