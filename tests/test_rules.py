"""Mapping-rule parser and evaluator (spec 02 §14, spec 03 filter syntax) on hand-built records.

Why it matters to a reviewer:
    The mapping rules decide which FR 2052a record falls under which regulatory
    line. These tests check that all 458 rules load, that bad rule text fails
    loudly, and, rule by rule, that a hand-built record gets the expected rate and
    weighted amount.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from liquidity_ews import rules
from helpers import frame


@pytest.fixture(scope="module")
def ctx(firm) -> rules.RuleContext:
    """Fixture: the rule context of the test firm."""
    return rules.RuleContext.from_config(firm)


def _eval(ctx: rules.RuleContext, snapshot: dict[str, pd.DataFrame], fw: str) -> rules.EvaluationResult:
    """Helper: evaluate one framework's rules on a snapshot."""
    return rules.evaluate(snapshot, ctx, [fw])


def _active(res: rules.EvaluationResult, rule_id: str) -> pd.DataFrame:
    """Helper: the active matches of one rule."""
    m = res.matches
    return m[(m["rule_id"] == rule_id) & m["active"]]


# ------------------------------------------------------------------ parsing
def test_all_458_rules_parse() -> None:
    """Proves that all 458 mapping rules load (LCR 212, NSFR 121, STWF 125) with unique ids."""
    rs = rules.load_all_rules()
    assert {k: len(v) for k, v in rs.items()} == {"LCR": 212, "NSFR": 121, "STWF": 125}
    ids = [r.rule_id for v in rs.values() for r in v]
    assert len(ids) == len(set(ids)) == 458


def test_parse_failures_are_loud() -> None:
    """Proves that a malformed rule expression stops the load with an error instead of being skipped."""
    with pytest.raises(rules.RuleParseError):
        rules._parse_lcr_expr("X", "collateral_class", "collateral_class_filter", "{NO_SUCH_SET}")
    with pytest.raises(rules.RuleParseError):
        rules._parse_nsfr_expr("X", "maturity_bucket", "maturity_bucket", "NO_SUCH_TOKEN")
    with pytest.raises(rules.RuleParseError):
        rules._parse_lcr_expr("X", "counterparty", "counterparty_filter", "Martians")


def test_named_sets() -> None:
    """Proves that the named sets (Level 1 and 2A collateral classes, <= 30 and > 30 day buckets) contain the expected members."""
    assert "A-0-Q" in rules.COLLATERAL_SETS["L1"] and "G-2-Q" in rules.COLLATERAL_SETS["L2A"]
    assert "Open" in rules.BUCKET_SETS["LE30"] and "Day 31" in rules.BUCKET_SETS["GT30"]


# ------------------------------------------------------------------ LCR
def test_lcr001_level1_securities(ctx) -> None:
    """Proves that LCR001 counts only Level 1 securities under treasury control at 100%."""
    ia = frame("I.A", [
        {"product": "I.A.1", "market_value": 100.0, "lendable_value": 98.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q", "treasury_control": "Y", "accounting_designation": "Available-for-Sale"},
        {"product": "I.A.1", "market_value": 50.0, "lendable_value": 49.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q", "treasury_control": "N", "accounting_designation": "Trading Asset"},
        {"product": "I.A.7", "market_value": 70.0, "lendable_value": 0.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q", "treasury_control": "N", "accounting_designation": "Available-for-Sale", "encumbrance_type": "Derivative VM"},
    ])
    res = _eval(ctx, {"I.A": ia}, "LCR")
    m = _active(res, "LCR001")
    assert list(m["record_id"]) == ["I.A-T001"]  # treasury control N and encumbered I.A.7 excluded
    assert m["weighted_amount"].iloc[0] == pytest.approx(100.0)


def test_lcr002_level2a_haircut(ctx) -> None:
    """Proves that LCR002 applies the 15% Level 2A haircut: 200 x 0.85 = 170."""
    ia = frame("I.A", [{"product": "I.A.1", "market_value": 200.0, "lendable_value": 190.0, "maturity_bucket": ">5 Yr", "collateral_class": "G-2-Q", "treasury_control": "Y", "accounting_designation": "Available-for-Sale"}])
    m = _active(_eval(ctx, {"I.A": ia}, "LCR"), "LCR002")
    assert m["factor"].iloc[0] == 0.85 and m["weighted_amount"].iloc[0] == pytest.approx(170.0)


def test_lcr053_stable_retail_and_lcr105_financial(ctx) -> None:
    """Proves that stable insured retail deposits and financial-sector deposits get their §249.32 run-off rates."""
    od = frame("O.D", [
        {"product": "O.D.1", "counterparty": "Retail", "maturity_amount": 1000.0, "maturity_bucket": "Open", "insured": "FDIC", "trigger": "N", "internal": "N"},
        {"product": "O.D.6", "counterparty": "Non-Regulated Fund", "maturity_amount": 300.0, "maturity_bucket": "Open", "insured": "Uninsured", "trigger": "N", "internal": "N", "counterparty_id": "NRF-0001"},
        {"product": "O.D.6", "counterparty": "Non-Regulated Fund", "maturity_amount": 300.0, "maturity_bucket": "Day 45", "insured": "Uninsured", "trigger": "N", "internal": "N"},
    ])
    res = _eval(ctx, {"O.D": od}, "LCR")
    assert _active(res, "LCR053")["weighted_amount"].sum() == pytest.approx(30.0)
    m = _active(res, "LCR105")
    assert list(m["record_id"]) == ["O.D-T002"]  # the Day 45 deposit is outside the 30-day horizon
    cov = rules.coverage_report(res, "LCR", detail=True)
    assert cov.set_index("record_id").loc["O.D-T003", "reason"] == "outside_horizon"


def test_lcr101_excludes_fdic_insured(ctx) -> None:
    """Proves that LCR101 takes only the uninsured part of non-financial corporate deposits."""
    od = frame("O.D", [
        {"product": "O.D.6", "counterparty": "Non-Financial Corporate", "maturity_amount": 500.0, "maturity_bucket": "Open", "insured": "Uninsured", "trigger": "N", "internal": "N"},
        {"product": "O.D.6", "counterparty": "Non-Financial Corporate", "maturity_amount": 500.0, "maturity_bucket": "Open", "insured": "FDIC", "trigger": "N", "internal": "N"},
    ])
    m = _active(_eval(ctx, {"O.D": od}, "LCR"), "LCR101")
    assert list(m["record_id"]) == ["O.D-T001"] and m["weighted_amount"].iloc[0] == pytest.approx(200.0)


def test_lcr069_commitment_net_of_hqla(ctx) -> None:
    """Proves that a committed facility outflow is net of HQLA collateral: max(0, 1000 - 200 x 0.85) x 10% (§249.32(e)(1)(iv))."""
    oo = frame("O.O", [{"product": "O.O.4", "counterparty": "Non-Financial Corporate", "maturity_amount": 1000.0, "maturity_bucket": "Open", "collateral_class": "G-2-Q", "collateral_value": 200.0}])
    m = _active(_eval(ctx, {"O.O": oo}, "LCR"), "LCR069")
    # MAX(0, 1000 - 200 x 0.85) x 10% (§249.32(e)(1)(iv))
    assert m["amount"].iloc[0] == pytest.approx(830.0) and m["weighted_amount"].iloc[0] == pytest.approx(83.0)


def test_lcr118_min_amount_and_unsecured_excess(ctx) -> None:
    """Proves that LCR118 takes the collateralized amount (90) at 0% and leaves the excess to the unsecured route."""
    os_ = frame("O.S", [{"product": "O.S.1", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Day 3", "collateral_class": "A-1-Q", "collateral_value": 90.0, "treasury_control": "Y", "settlement": "Triparty", "rehypothecated": "N", "internal": "N"}])
    m = _active(_eval(ctx, {"O.S": os_}, "LCR"), "LCR118")
    assert m["amount"].iloc[0] == pytest.approx(90.0) and m["weighted_amount"].iloc[0] == 0.0
    assert m["unsecured_excess"].iloc[0] == pytest.approx(10.0)  # left for step 3 (§249.32(j)(3))


def test_lcr180_inflow_excludes_segregated(ctx) -> None:
    """Proves that an encumbered (segregated) loan does not count as an LCR inflow."""
    iu = frame("I.U", [
        {"product": "I.U.2", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Day 5", "risk_weight": 0.2, "internal": "N"},
        {"product": "I.U.2", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Day 5", "risk_weight": 0.2, "internal": "N", "encumbrance_type": "Segregated for Customer Protection"},
    ])
    m = _active(_eval(ctx, {"I.U": iu}, "LCR"), "LCR180")
    assert list(m["record_id"]) == ["I.U-T001"]


# ------------------------------------------------------------------ NSFR
def test_nsfr_capital_and_precedence(ctx) -> None:
    """Proves that regulatory capital gets 100% ASF and that capital-type wholesale funding is not counted twice."""
    sb = frame("S.B", [{"product": "S.B.1", "maturity_amount": 1000.0, "maturity_bucket": "Perpetual"}])
    ow = frame("O.W", [{"product": "O.W.11", "maturity_amount": 300.0, "maturity_bucket": "Day 40", "loss_absorbency": "Capital", "internal": "N"}])
    res = _eval(ctx, {"S.B": sb, "O.W": ow}, "NSFR")
    assert _active(res, "NSFR-001")["weighted_amount"].sum() == pytest.approx(1000.0)
    # subordinated debt counted as capital: NSFR-002 supersedes the <6m 0% rule NSFR-036 (spec 03)
    assert _active(res, "NSFR-002")["weighted_amount"].sum() == pytest.approx(300.0)
    lost = res.matches[res.matches["rule_id"] == "NSFR-036"]
    assert len(lost) == 1 and not lost["active"].iloc[0] and lost["superseded_by"].iloc[0] == "NSFR-002"
    ov = rules.overlap_report(res, "NSFR")
    assert list(ov["resolution"]) == ["precedence"]


def test_nsfr008_stable_retail(ctx) -> None:
    """Proves that stable retail deposits get 95% ASF: 1,000 x 0.95 = 950."""
    od = frame("O.D", [{"product": "O.D.2", "counterparty": "Retail", "maturity_amount": 1000.0, "maturity_bucket": "Open", "insured": "FDIC", "trigger": "N", "internal": "N"}])
    assert _active(_eval(ctx, {"O.D": od}, "NSFR"), "NSFR-008")["weighted_amount"].sum() == pytest.approx(950.0)


def test_nsfr072_mortgage_risk_weight_and_encumbrance(ctx) -> None:
    """Proves that a mortgage's RSF factor depends on its risk weight and encumbrance."""
    base = {"product": "I.S.8", "counterparty": "Retail", "maturity_amount": 100.0, "maturity_bucket": ">5 Yr", "collateral_class": "P-1", "collateral_value": 130.0, "unencumbered": "Y", "treasury_control": "N", "internal": "N", "settlement": "Bilateral"}
    iss = frame("I.S", [
        {**base, "risk_weight": 0.5},
        {**base, "risk_weight": 1.0},
        {**base, "risk_weight": 0.5, "encumbrance_type": "Securities Financing Transaction", "effective_maturity_bucket": ">5 Yr"},
    ])
    res = _eval(ctx, {"I.S": iss}, "NSFR")
    assert list(_active(res, "NSFR-072")["record_id"]) == ["I.S-T001"]  # LE:0.5 and encumbered >= 1y excluded
    assert "I.S-T003" in set(_active(res, "NSFR-099")["record_id"])  # encumbered >= 1 year -> 100% RSF


def test_nsfr038_financial_short_deposit(ctx) -> None:
    """Proves that a short-term deposit from a financial counterparty gets 0% ASF."""
    od = frame("O.D", [{"product": "O.D.6", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Open", "insured": "Uninsured", "trigger": "N", "internal": "N"}])
    m = _active(_eval(ctx, {"O.D": od}, "NSFR"), "NSFR-038")
    assert len(m) == 1 and m["weighted_amount"].iloc[0] == 0.0


def test_nsfr_scope_other_entity_unmatched(ctx) -> None:
    """Proves that records of another reporting entity are not matched."""
    sb = frame("S.B", [{"product": "S.B.1", "maturity_amount": 10.0, "maturity_bucket": "Perpetual"}], entity="SOMEONE ELSE")
    res = _eval(ctx, {"S.B": sb}, "NSFR")
    assert res.matches.empty
    assert rules.coverage_summary(res, "NSFR")["unmatched"] == 1


# ------------------------------------------------------------------ STWF
def test_stwf21a_unsecured_from_financials(ctx) -> None:
    """Proves that STWF-21-A weights unsecured funding from financials: 80 x 0.75 = 60."""
    iss = frame("I.S", [{"product": "I.S.4", "sub_product": "No Collateral Pledged", "counterparty": "Broker-Dealer", "maturity_amount": 0.0, "maturity_bucket": "Day 10", "collateral_class": "E-1-Q", "collateral_value": 80.0, "unencumbered": "Y", "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "risk_weight": 1.0}])
    m = _active(_eval(ctx, {"I.S": iss}, "STWF"), "STWF-21-A")
    assert m["amount"].iloc[0] == pytest.approx(80.0) and m["weighted_amount"].iloc[0] == pytest.approx(60.0)
    assert m["stwf_item"].iloc[0] and m["stwf_column"].iloc[0] == "A"


def test_stwf13b_asset_exchange_31_90(ctx) -> None:
    """Proves that an asset exchange maturing in 31 to 90 days gets its column weight: 100 x 0.25 = 25."""
    os_ = frame("O.S", [{"product": "O.S.4", "sub_product": "Level 1 Received", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Day 45", "collateral_class": "G-2-Q", "collateral_value": 105.0, "treasury_control": "Y", "settlement": "Bilateral", "rehypothecated": "N", "internal": "N"}])
    m = _active(_eval(ctx, {"O.S": os_}, "STWF"), "STWF-13-B")
    assert m["weighted_amount"].iloc[0] == pytest.approx(25.0)


def test_null_semantics_not_in_passes_null(ctx) -> None:
    """NSFR NOT_IN: NULL passes (spec 03 filter syntax); LCR '{ANY}' includes NULL (spec 02 §14)."""
    c = rules._parse_nsfr_expr("T", "encumbrance_type", "encumbrance_type", "NOT_IN:Derivative VM")
    assert c is not None and c.include_null and not c.exclude_null
    c2 = rules._parse_lcr_expr("T", "encumbrance_type", "encumbrance_type", "{ANY} EXCEPT Derivative VM")
    assert c2 is not None and c2.include_null


def test_rule_summary_shape(ctx) -> None:
    """Proves that the per-rule summary table has the expected columns and counts."""
    sb = frame("S.B", [{"product": "S.B.1", "maturity_amount": 10.0, "maturity_bucket": "Perpetual"}])
    res = _eval(ctx, {"S.B": sb}, "NSFR")
    rs = res.rule_summary("NSFR")
    assert len(rs) == 121 and set(rs.columns) >= {"rule_id", "component", "n_records", "amount", "weighted_amount"}
    assert not math.isnan(res.component_totals("NSFR")["ASF"])
