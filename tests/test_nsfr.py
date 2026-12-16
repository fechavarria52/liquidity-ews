"""NSFR engine (12 CFR 249 subpart K) on small hand-built snapshots.

Expected values are computed in the test from the factors of §249.104 (ASF)
and §249.106 (RSF), the encumbrance rule §249.106(c), the derivatives
algorithm §249.107 and the RSF adjustment §249.105(b). Amounts in USD mn.

Why it matters to a reviewer:
    Each test fixes one NSFR rule (an ASF or RSF factor, the encumbrance rule, the
    derivatives algorithm, the RSF adjustment) on a tiny hand-built book and checks
    the engine against arithmetic written in the test. Where the rule text and FR
    2052a Appendix VIII differ, the tests show both settings of the engine switch
    (Decisions D-60 to D-64).
"""

from __future__ import annotations

import dataclasses

import pytest

from liquidity_ews import nsfr, schema
from helpers import frame

CP_FSE, CP_NFC = "Bank", "Non-Financial Corporate"


def snap(**tables: list[dict]) -> dict:
    """Helper: a snapshot from row lists keyed by table name; fails if any row breaks the schema."""
    out = {t.replace("_", "."): frame(t.replace("_", "."), [{"currency": "USD", **r} for r in rows]) for t, rows in tables.items()}
    for t, df in out.items():
        errs = [f for f in schema.validate(t, df) if f.severity == "error"]
        assert not errs, [(f.code, f.message) for f in errs[:5]]
    return out


def ia(product: str, mv: float, cc: str, bucket: str = ">5 Yr", **kw) -> dict:
    """Helper: one I.A asset row (reserve balances get the Federal Reserve Bank sub-product)."""
    d = {"product": product, "market_value": mv, "lendable_value": mv, "maturity_bucket": bucket, "collateral_class": cc,
         "treasury_control": "Y", "accounting_designation": "Available-for-Sale"}
    if product == "I.A.3":
        d.update(sub_product="Federal Reserve Bank", accounting_designation="Not Applicable", maturity_bucket="Open")
    d.update(kw)
    return d


def dep(product: str, cp: str, amt: float, bucket: str = "Open", insured: str = "Uninsured") -> dict:
    """Helper: one O.D deposit row."""
    return {"product": product, "counterparty": cp, "maturity_amount": amt, "maturity_bucket": bucket, "insured": insured, "trigger": "N", "internal": "N"}


def loan(product: str, cp: str, amt: float, bucket: str, rw: float = 1.0, **kw) -> dict:
    """Helper: one loan or receivable row with a risk weight."""
    return {"product": product, "counterparty": cp, "maturity_amount": amt, "maturity_bucket": bucket, "internal": "N", "risk_weight": rw, **kw}


def sdc(product: str, mv: float, cc: str = "A-1-Q", sub: str | None = None, level: str | None = None, sp2: str = "OTC - Bilateral", **kw) -> dict:
    """Helper: one S.DC derivatives and collateral row."""
    d = {"product": product, "market_value": mv, "collateral_class": cc, "counterparty": CP_FSE, "netting_eligible": "Y", "internal": "N",
         "sub_product2": sp2, "sub_product": sub, "collateral_level": level}
    d.update(kw)
    return d


CAPITAL = {"product": "S.B.1", "maturity_amount": 1000.0, "market_value": None, "maturity_bucket": "Perpetual", "internal": "N"}


def run(firm, s, **kw) -> nsfr.NsfrResult:
    """Helper: run the NSFR engine on a snapshot."""
    return nsfr.compute_nsfr(s, firm, **kw)


# ------------------------------------------------------------------ factor buckets
def test_asf_and_rsf_factor_buckets(firm) -> None:
    """Proves that funding and assets land in the right §249.104 ASF and §249.106 RSF factor buckets."""
    s = snap(
        S_B=[CAPITAL],
        O_D=[dep("O.D.1", "Retail", 500.0, insured="FDIC"), dep("O.D.1", "Retail", 200.0), dep("O.D.6", CP_NFC, 300.0), dep("O.D.6", CP_FSE, 400.0)],
        O_W=[{"product": "O.W.11", "counterparty": CP_NFC, "maturity_amount": 250.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N"}],
        I_A=[ia("I.A.3", 300.0, "A-0-Q"), ia("I.A.1", 400.0, "A-1-Q"), ia("I.A.1", 200.0, "G-2-Q"), ia("I.A.1", 100.0, "IG-1-Q")],
        I_U=[loan("I.U.6", CP_NFC, 1000.0, ">2 Yr <= 3 Yr", 1.0), loan("I.U.6", CP_NFC, 500.0, ">2 Yr <= 3 Yr", 0.2),
             loan("I.U.1", CP_FSE, 200.0, "Day 5"), loan("I.U.6", CP_NFC, 100.0, "83 - 90 Days")],
        O_O=[{"product": "O.O.4", "counterparty": CP_NFC, "maturity_amount": 1000.0, "maturity_bucket": "Open", "internal": "N"}],
    )
    s["S.B"] = frame("S.B", [{**CAPITAL, "currency": "USD"},
                             {"product": "S.B.3", "maturity_amount": 40.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N",
                              "collection_reference": "I.U", "product_reference": "I.U.6", "counterparty": CP_NFC, "currency": "USD"}])
    r = run(firm, s)
    asf = 1.00 * 1000 + 0.95 * 500 + 0.90 * 200 + 0.50 * 300 + 0.0 * 400 + 1.00 * 250
    rsf_lines = (0 * 300 + 0 * 400 + 0.15 * 200 + 0.50 * 100 + 0.85 * 1000 + 0.65 * 500 + 0.15 * 200 + 0.50 * 100 + 0.05 * 1000 + 1.00 * 40)
    assert r.asf == pytest.approx(asf)
    assert r.rsf_lines_total == pytest.approx(rsf_lines)
    assert r.derivatives["derivatives_rsf"] == 0
    assert r.rsf == pytest.approx(0.85 * rsf_lines)
    assert r.ratio == pytest.approx(asf / (0.85 * rsf_lines))
    bf = r.by_factor().set_index(["component", "factor"])["weighted_usd"]
    assert bf[("ASF", 0.95)] == pytest.approx(475.0) and bf[("RSF", 0.85)] == pytest.approx(850.0) and bf[("RSF", 0.05)] == pytest.approx(50.0)
    assert r.summary()["unexplained_records"] == 0


# ------------------------------------------------------------------ encumbrance
@pytest.mark.parametrize("cc,emb,expected", [
    ("A-1-Q", "Day 30", 0.0),             # < 6 months: unencumbered factor (§249.106(c)(1)(i))
    ("A-1-Q", "180 - 270 Days", 0.50),    # 6-12 months, unencumbered factor <= 50% -> 50% ((c)(1)(ii)(A))
    ("IG-1-Q", "180 - 270 Days", 0.50),   # level 2B (50%) encumbered 6-12 months -> 50%
    ("A-1-Q", ">= 1 Yr <= 2 Yr", 1.00),   # >= 1 year -> 100% ((c)(1)(iii))
    ("G-2-Q", "Day 10", 0.15),
])
def test_encumbered_securities_by_term(firm, cc, emb, expected) -> None:
    """Proves that encumbered securities take the RSF factor set by the remaining encumbrance term (§249.106(c))."""
    s = snap(I_A=[ia("I.A.7", 100.0, cc, effective_maturity_bucket=emb, encumbrance_type="Securities Financing Transaction", treasury_control="N")], S_B=[CAPITAL])
    r = run(firm, s)
    assert r.rsf_lines_total == pytest.approx(expected * 100.0)


@pytest.mark.parametrize("emb,expected", [
    (None, 0.85), ("Day 60", 0.85),
    ("180 - 270 Days", 0.85),  # unencumbered factor > 50%: keeps its factor ((c)(1)(ii)(B))
    (">2 Yr <= 3 Yr", 1.00),   # encumbered >= 1 year
])
def test_encumbered_loan_by_term(firm, emb, expected) -> None:
    """Proves that an encumbered loan takes the RSF factor set by the encumbrance term, and the loan factor when unencumbered."""
    kw = {"effective_maturity_bucket": emb, "encumbrance_type": "Securities Financing Transaction"} if emb else {}
    s = snap(I_U=[loan("I.U.6", CP_NFC, 100.0, ">2 Yr <= 3 Yr", 1.0, **kw)], S_B=[CAPITAL])
    r = run(firm, s)
    assert r.rsf_lines_total == pytest.approx(expected * 100.0)
    enc = r.rsf_by_encumbrance().set_index("encumbrance_class")
    assert enc["weighted_usd"].sum() == pytest.approx(expected * 100.0)


def test_segregation_is_not_encumbrance_switch(firm) -> None:
    """Proves that segregated-for-customer assets are unencumbered by default (0% RSF for L1) and 100% under the Appendix VIII switch (D-63)."""
    s = snap(I_A=[ia("I.A.7", 100.0, "A-1-Q", effective_maturity_bucket=">= 1 Yr <= 2 Yr", encumbrance_type="Segregated for Customer Protection", treasury_control="N")], S_B=[CAPITAL])
    assert run(firm, s).rsf_lines_total == pytest.approx(0.0)  # §249.106(c)(3): L1, unencumbered -> 0%
    r_app = run(firm, s, options=nsfr.NsfrOptions(segregated_is_unencumbered=False))
    assert r_app.rsf_lines_total == pytest.approx(100.0)  # App VIII literal: encumbered >= 1 year


# ------------------------------------------------------------------ derivatives (§249.107)
def deriv_snapshot(agent: bool = False) -> dict:
    """Helper: a snapshot with derivative assets, liabilities and collateral for the §249.107 test (T-values in the comments)."""
    rows = [
        sdc("S.DC.1", 500.0, cc=None),                                      # gross derivative asset (T110)
        sdc("S.DC.10", 100.0, "A-1-Q", "Rehypothecateable Collateral Unencumbered", "Fully Collateralized"),  # eligible VM received (T111)
        sdc("S.DC.10", 40.0, "IG-1-Q", "Non-Rehypothecateable Collateral", "Fully Collateralized"),           # not eligible (not L1)
        sdc("S.DC.2", 300.0, cc=None),                                      # gross derivative liability (T112)
        sdc("S.DC.8", 120.0, "A-1-Q", "Rehypothecateable Collateral Encumbered", "Fully Collateralized"),     # VM provided (T113)
        sdc("S.DC.8", 30.0, "IG-1-Q", "Rehypothecateable Collateral Encumbered", "Overcollateralized"),       # excess VM provided
        sdc("S.DC.3", 20.0, "A-0-Q", "Non-Segregated Cash"),               # settlement payments delivered (T103)
        sdc("S.DC.11", 40.0, "A-1-Q"),                                      # CCP default fund (T104)
        sdc("S.DC.5", 60.0, "A-1-Q", "Rehypothecateable Collateral Encumbered", "Fully Collateralized"),      # IM provided (T105)
    ]
    if agent:
        rows.append(sdc("S.DC.6", 50.0, "IG-1-Q", "Rehypothecateable Collateral Encumbered", "Fully Collateralized", sp2="OTC - Centralized (Agent)"))
    for r in rows:
        if r["product"] in ("S.DC.1", "S.DC.2", "S.DC.11"):
            r.pop("sub_product"); r.pop("collateral_level")  # noqa: E702
        if r["product"] == "S.DC.11":
            r.pop("sub_product2")
    return snap(S_DC=rows, S_B=[CAPITAL],
                I_A=[ia("I.A.7", 10.0, "Z-1", effective_maturity_bucket=">= 1 Yr <= 2 Yr", encumbrance_type="Derivative IM and DFC", treasury_control="N",
                        accounting_designation="Not Applicable", maturity_bucket="Open")])


def test_derivatives_algorithm(firm) -> None:
    """Proves the §249.107 derivatives steps: assets net of eligible VM received (500 - 100) and liabilities net of VM provided (300 - 120)."""
    r = run(firm, deriv_snapshot())
    d = r.derivatives
    tda = 500.0 - 100.0          # §249.107(f)(1): net of eligible (L1, rehypothecatable) VM received
    tdl = 300.0 - 120.0          # §249.107(f)(2): net of VM provided (excess excluded, App VIII fn 4-5)
    current = max(0.0, tda - tdl)
    pvc = 0.05 * (300.0 + 20.0)  # §249.107(b)(5): gross liabilities incl. settlement payments delivered
    dfc_im = 0.85 * (40.0 + 60.0)  # §249.107(b)(6)-(7)
    topup_rule = 0.15 * 10.0 * (60.0 / 100.0)  # (b)(7) 100%-RSF asset pledged as IM: IM share only (rule text)
    excess_vm = 0.50 * 30.0      # §249.107(b)(3): level 2B asset provided in excess -> its §249.106 factor
    assert d["total_derivative_asset"] == pytest.approx(tda) and d["total_derivative_liability"] == pytest.approx(tdl)
    assert d["nsfr_derivatives_asset_amount"] == pytest.approx(current) and d["nsfr_derivatives_liability_amount"] == 0
    assert d["potential_valuation_rsf"] == pytest.approx(pvc)
    assert d["dfc_im_rsf"] == pytest.approx(dfc_im)
    assert d["topup_rsf"] == pytest.approx(topup_rule)
    assert d["excess_vm_rsf"] == pytest.approx(excess_vm)
    total = current + pvc + dfc_im + topup_rule + excess_vm
    assert d["derivatives_rsf"] == pytest.approx(total)
    assert r.rsf_lines_total == pytest.approx(0.0)  # pledged Z-1 asset is only in §249.107 (Encumbrance Type filter)
    assert r.rsf == pytest.approx(0.85 * total)  # adjustment applies to the derivatives RSF too (§249.105(a))
    assert r.asf == pytest.approx(1000.0)


def test_derivatives_liability_position_and_appendix_switches(firm) -> None:
    """Proves the derivatives result when liabilities exceed assets, and the effect of the Appendix VIII switches."""
    s = deriv_snapshot()
    s["S.DC"].loc[s["S.DC"]["product"] == "S.DC.2", "market_value"] = 900.0
    r = run(firm, s)
    tda, tdl = 400.0, 900.0 - 120.0
    assert r.derivatives["nsfr_derivatives_asset_amount"] == 0  # §249.107(d)
    assert r.derivatives["nsfr_derivatives_liability_amount"] == pytest.approx(tdl - tda)  # 0% ASF (§249.107(c))
    assert r.derivatives["potential_valuation_rsf"] == pytest.approx(0.05 * 920.0)
    app = run(firm, deriv_snapshot(), options=nsfr.NsfrOptions(dfc_topup="appendix", excess_vm_provided=False))
    assert app.derivatives["topup_rsf"] == pytest.approx(0.15 * 10.0)  # App VIII: IM and DFC
    assert app.derivatives["excess_vm_rsf"] == 0  # App VIII has no (b)(3) term
    assert any(f.code == "APPENDIX_VIII_SWITCHES" for f in app.findings)


def test_agent_cleared_margin_switch(firm) -> None:
    """Proves that agent-cleared initial margin is excluded by default (off balance sheet) and included under the switch."""
    base = run(firm, deriv_snapshot(agent=False))
    off = run(firm, deriv_snapshot(agent=True))
    assert off.derivatives["derivatives_rsf"] == pytest.approx(base.derivatives["derivatives_rsf"])  # off balance sheet: excluded
    on = run(firm, deriv_snapshot(agent=True), options=nsfr.NsfrOptions(agent_cleared_on_balance_sheet=True))
    # on balance sheet: IM posted for unguaranteed agent trades gets its §249.106 factor (level 2B: 50%) (§249.107(b)(7))
    assert on.derivatives["agent_im_rsf"] == pytest.approx(0.50 * 50.0)
    assert on.derivatives["dfc_im_rsf"] == pytest.approx(base.derivatives["dfc_im_rsf"])  # not at 85%
    assert any(f.code == "AGENT_CLEARED_INCLUDED" for f in on.findings)


# ------------------------------------------------------------------ RSF adjustment
@pytest.mark.parametrize("category,wstwf,expected", [("I", 10.0, 1.0), ("II", 10.0, 1.0), ("III", 75.0, 1.0), ("III", 74.9, 0.85),
                                                      ("IV", 50.0, 0.70), ("IV", 10.0, None)])
def test_rsf_adjustment_by_category(firm, category, wstwf, expected) -> None:
    """Proves that RSF is scaled by the RSF adjustment for each category (§249.105(b)); a not-subject firm gets an internal ratio."""
    f = dataclasses.replace(firm, category=category, avg_wstwf_bn=wstwf)
    s = snap(S_B=[CAPITAL], I_U=[loan("I.U.6", CP_NFC, 1000.0, ">2 Yr <= 3 Yr", 1.0)])
    r = run(f, s)
    if expected is None:
        assert not r.regulatory and r.rsf_adjustment == 1.0 and r.rsf == pytest.approx(850.0)
    else:
        assert r.regulatory and r.rsf == pytest.approx(expected * 850.0)
        assert r.ratio == pytest.approx(1000.0 / (expected * 850.0))
        assert r.asf == pytest.approx(1000.0)  # the adjustment never touches ASF


# ------------------------------------------------------------------ rules of construction and judgment switches
def test_counterparty_netting_and_carrying_value_adjustments(firm) -> None:
    """Proves that S.B carrying-value adjustments are applied to the referenced asset or liability line."""
    sb = [CAPITAL,
          {"product": "S.B.6", "maturity_amount": 50.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N", "collection_reference": "I.U",
           "product_reference": "I.U.6", "counterparty": CP_NFC, "risk_weight": 1.0},
          {"product": "S.B.5", "maturity_amount": -80.0, "maturity_bucket": "Day 7", "internal": "N", "collection_reference": "O.S",
           "product_reference": "O.S.1", "counterparty": "Broker-Dealer", "collateral_class": "A-1-Q"}]
    s = snap(S_B=sb, I_U=[loan("I.U.6", CP_NFC, 1000.0, ">2 Yr <= 3 Yr", 1.0)],
             O_S=[{"product": "O.S.1", "maturity_amount": 500.0, "maturity_bucket": "Day 7", "collateral_class": "A-1-Q", "collateral_value": 510.0,
                   "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "rehypothecated": "N", "counterparty": "Broker-Dealer"}])
    r = run(firm, s)
    assert r.rsf_lines_total == pytest.approx(0.85 * (1000.0 + 50.0))  # S.B.6 takes the I.U.6 >= 1y RW>20% factor
    assert r.asf == pytest.approx(1000.0 + 0.0 * (500.0 - 80.0))  # FSE repo < 6 months: 0% ASF
    adj = r.records[r.records["rule_id"].str.contains(r"\+S\.B\.")]
    assert set(adj["product"]) == {"S.B.5", "S.B.6"}


def test_interest_payable_switch(firm) -> None:
    """Proves that interest payable gets 50% ASF under the rule text (§249.104(d)(1)) and 0% under Appendix VIII (D-64): ASF 1,050 versus 1,000."""
    s = snap(S_B=[CAPITAL], O_O=[{"product": "O.O.19", "counterparty": CP_NFC, "maturity_amount": 100.0, "maturity_bucket": "Day 20", "internal": "N"}])
    assert run(firm, s).asf == pytest.approx(1000.0 + 50.0)  # §249.104(d)(1) (rule text default)
    assert run(firm, s, options=nsfr.NsfrOptions(interest_follows_rule_text=False)).asf == pytest.approx(1000.0)  # App VIII T43 0%


def test_subsidiary_funding_deduction(firm) -> None:
    """Proves that S.L.7 subsidiary funding is deducted from ASF (§249.109): 1,000 - 70 = 930."""
    s = snap(S_B=[CAPITAL], S_L=[{"product": "S.L.7", "market_value": 70.0, "internal": "N"}])
    assert run(firm, s).asf == pytest.approx(1000.0 - 70.0)  # §249.109 / App VIII T114


def test_carrying_value_adjustment_uses_the_referenced_line_amount_field(firm) -> None:
    """Proves that an S.B.6 on a loan is read from Maturity Amount (the loan line's field), not Market Value (D-148)."""
    # Maturity Amount 50, Market Value 70: the I.U.6 line aggregates Maturity Amount -> RSF 0.85 x (1000 + 50) = 892.5 (not 0.85 x 1070).
    sb = [CAPITAL, {"product": "S.B.6", "maturity_amount": 50.0, "market_value": 70.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N",
                    "collection_reference": "I.U", "product_reference": "I.U.6", "counterparty": CP_NFC, "risk_weight": 1.0}]
    r = run(firm, snap(S_B=sb, I_U=[loan("I.U.6", CP_NFC, 1000.0, ">2 Yr <= 3 Yr", 1.0)]))
    assert r.rsf_lines_total == pytest.approx(892.5)


def test_unmatched_asset_increase_takes_100_percent_rsf(firm) -> None:
    """Proves that an S.B.6 asset increase that reaches no RSF line takes the 100% residual factor of §249.106(a)(7) (D-148)."""
    # The I.U.6 adjustment has no risk weight, so no I.U.6 line matches: +40 x 100% = 40 RSF.
    sb = [CAPITAL, {"product": "S.B.6", "maturity_amount": 40.0, "maturity_bucket": ">2 Yr <= 3 Yr", "internal": "N",
                    "collection_reference": "I.U", "product_reference": "I.U.6", "counterparty": CP_NFC}]
    r = run(firm, snap(S_B=sb))
    assert r.rsf_lines_total == pytest.approx(40.0)
    assert {"ADJUSTMENT_UNMATCHED", "ADJUSTMENT_FALLBACK"} <= {f.code for f in r.findings}
    assert r.records.loc[r.records["record_id"] == "S.B-T002", "rule_id"].tolist() == ["ADJ-FB-ASSET-INCREASE+S.B.6"]


def test_unroutable_adjustment_fallback_cases() -> None:
    """Proves the four fallback cases: asset increase 100% RSF, liability increase 0% ASF, asset decrease excluded, liability decrease -100% ASF (D-148)."""
    import pandas as pd

    def rec(amt: float) -> pd.Series:
        return pd.Series({"record_id": "X", "product": "S.B.6", "maturity_amount": amt, "market_value": float("nan"), "currency": "USD"})

    f: list = []
    up = nsfr._adjustment_fallback(rec(40.0), "asset", f)
    assert (up["component"], up["weighted_amount"]) == ("RSF", pytest.approx(40.0))
    li = nsfr._adjustment_fallback(rec(30.0), "liability", f)
    assert (li["component"], li["weighted_amount"]) == ("ASF", pytest.approx(0.0))
    assert nsfr._adjustment_fallback(rec(-20.0), "asset", f) is None
    dn = nsfr._adjustment_fallback(rec(-25.0), "unknown", f)  # unknown side, decrease: treated as a liability, ASF -25 x 100% = -25
    assert (dn["component"], dn["weighted_amount"]) == ("ASF", pytest.approx(-25.0))
    # Both fields reported: the larger in size is used (-50, not 30).
    both = pd.Series({"record_id": "Y", "product": "S.B.6", "maturity_amount": 30.0, "market_value": -50.0, "currency": "USD"})
    assert nsfr._fallback_amount(both) == -50.0


def _unsettled_sale(cp: str, amt: float, fsb: str) -> dict:
    """An unsettled regular-way sale (O.S.8): a trade date receivable of ``amt`` from ``cp``."""
    return {"product": "O.S.8", "sub_product": "Unsettled - Regular Way", "maturity_amount": amt, "forward_start_amount": amt, "forward_start_bucket": fsb,
            "maturity_bucket": "Day 2", "collateral_class": "A-1-Q", "collateral_value": amt, "treasury_control": "Y", "internal": "N",
            "settlement": "Bilateral", "rehypothecated": "N", "counterparty": cp}


def test_failed_trade_date_receivables_are_aged_fails(firm) -> None:
    """Proves that Open (failed) trade date receivables take 15% (FSE) / 50% (other) RSF and on-time ones 0% (§249.106(a)(1)(v), D-149)."""
    # Bank 100 failed -> 0.15 x 100 = 15; corporate 100 failed -> 0.50 x 100 = 50; bank 100 settling day 2 -> 0. RSF lines 65.
    s = snap(S_B=[CAPITAL], O_S=[_unsettled_sale(CP_FSE, 100.0, "Open"), _unsettled_sale(CP_NFC, 100.0, "Open"), _unsettled_sale(CP_FSE, 100.0, "Day 1")])
    r = run(firm, s)
    t53 = r.records[r.records["rule_id"].str.startswith("NSFR-053")]
    assert t53["weighted_usd"].sum() == pytest.approx(65.0)
    assert "AGED_FAIL_RECEIVABLES" in {f.code for f in r.findings} and "FAILED_TRADES_AS_TRADE_DATE" not in {f.code for f in r.findings}
    off = run(firm, s, options=nsfr.NsfrOptions(aged_fail_receivables=False))
    assert off.records.loc[off.records["rule_id"].str.startswith("NSFR-053"), "weighted_usd"].sum() == pytest.approx(0.0)
    assert "FAILED_TRADES_AS_TRADE_DATE" in {f.code for f in off.findings}


def test_open_brokered_retail_deposit_is_not_assumed_transactional(firm) -> None:
    """Proves that an Open non-reciprocal brokered retail deposit gets 0% ASF (§249.104(e)(2)) and a 6-12 month one keeps 50% (D-150)."""
    # O.D.8 retail Open 100 -> 0; O.D.8 retail 200 at 180-270 days -> 0.50 x 200 = 100. ASF = capital 1000 + 100 = 1100.
    s = snap(S_B=[CAPITAL], O_D=[dep("O.D.8", "Retail", 100.0, "Open"), dep("O.D.8", "Retail", 200.0, "180 - 270 Days")])
    r = run(firm, s)
    assert r.asf == pytest.approx(1100.0)
    assert "OPEN_BROKERED_RETAIL_NOT_TRANSACTIONAL" in {f.code for f in r.findings}
    # App VIII proxy (Open = transactional): 1000 + 0.50 x 100 + 100 = 1150.
    assert run(firm, s, options=nsfr.NsfrOptions(open_brokered_retail_is_transactional=True)).asf == pytest.approx(1150.0)


def test_open_fund_shares_read_as_perpetual(firm) -> None:
    """Proves that an Open non-HQLA mutual fund holding (E-7) takes 85% RSF (perpetual reading) and a 6-month one keeps 50% (D-151)."""
    # E-7 Open 100 -> 0.85 x 100 = 85; E-7 at 91-120 days 100 -> 0.50 x 100 = 50. RSF lines 135 (before the 85% adjustment percentage).
    s = snap(S_B=[CAPITAL], I_A=[ia("I.A.1", 100.0, "E-7", "Open"), ia("I.A.1", 100.0, "E-7", "91 - 120 Days")])
    r = run(firm, s)
    assert r.rsf_lines_total == pytest.approx(135.0)
    assert "OPEN_FUND_EQUITY_PERPETUAL" in {f.code for f in r.findings}
    assert run(firm, s, options=nsfr.NsfrOptions(open_fund_equity_is_perpetual=False)).rsf_lines_total == pytest.approx(100.0)


def test_margin_asset_factor_defaults_unknown_maturity_non_hqla_to_85_percent() -> None:
    """Proves that posted margin takes its asset's factor by class: cash 0%, L2A 15%, non-HQLA debt of unknown maturity 85%, loans 100% (D-61, D-152)."""
    # Excess VM of 100 in each class: A-0-Q (cash) -> 0; G-2-Q (L2A) -> 15; IG-3 (non-HQLA corporate debt) -> 85; L-1 (loans) -> 100.
    assert [100 * nsfr.asset_rsf_factor(c) for c in ("A-0-Q", "G-2-Q", "IG-3", "L-1")] == pytest.approx([0.0, 15.0, 85.0, 100.0])


# ------------------------------------------------------------------ front-office flags (D-171, D-172)
def mortgage(amt: float, rw: float) -> dict:
    """Helper: one retail I.S.8 loan on residential property (P-1) maturing beyond five years, unencumbered."""
    return loan("I.S.8", "Retail", amt, ">5 Yr", rw, collateral_class="P-1", collateral_value=1.5 * amt, unencumbered="N",
                treasury_control="N", settlement="Bilateral")


def front_office(rows: list[tuple], collateral: list[tuple] | None = None, payee: bool = True, family: bool = True):
    """Helper: a hand-made front office: source rows (record_id, amount, collateral_id, payee flag) and collateral (id, one-to-four-family flag)."""
    import pandas as pd

    from liquidity_ews import nsfr_flags

    r = pd.DataFrame(rows, columns=["record_id", "maturity_amount", "collateral_id", nsfr_flags.PAYEE_COLUMN])
    c = pd.DataFrame(collateral or [], columns=["collateral_id", nsfr_flags.FAMILY_COLUMN])
    if not payee:
        r = r.drop(columns=nsfr_flags.PAYEE_COLUMN)
    if not family:
        c = c.drop(columns=nsfr_flags.FAMILY_COLUMN)
    return nsfr_flags.FrontOfficeInput(r, c, "hand-made front office")


def test_od15_without_payee_identification_is_wholesale_at_50_percent(firm) -> None:
    """Proves that a retail O.D.15 balance of 400 with no front office takes 50% ASF (200, not 360) with a warning, and the switch restores 90% (D-171)."""
    s = snap(S_B=[CAPITAL], O_D=[dep("O.D.15", "Retail", 400.0)])
    r = run(firm, s)
    # ASF = capital 1000 x 100% + 400 x 50% = 1200.
    assert r.asf == pytest.approx(1200.0)
    assert r.records.loc[r.records["record_id"] == "O.D-T001", "rule_id"].tolist() == ["SUPP-NSFR-001*UNID"]
    f = {x.code: x for x in r.findings}["OD15_PAYEE_NOT_IDENTIFIED"]
    assert f.severity == "warning" and f.amount == pytest.approx(400.0)
    # The switch off: 1000 + 400 x 90% = 1360, as before D-171.
    assert run(firm, s, options=nsfr.NsfrOptions(od15_unidentified_payee_is_wholesale=False)).asf == pytest.approx(1360.0)
    # A front office without the column reads the same as none at all.
    no_col = run(firm, s, front_office=front_office([("O.D-T001", 400.0, None, "Y")], payee=False))
    assert no_col.asf == pytest.approx(1200.0) and "no identified_retail_payee column" in {x.code: x for x in no_col.findings}["OD15_PAYEE_NOT_IDENTIFIED"].message


def test_od15_split_by_payee_flag_of_its_source_rows(firm) -> None:
    """Proves that an O.D.15 record of 400 whose source rows are 300 identified (Y) and 100 blank is split: 300 x 90% + 100 x 50% = 320 (D-171)."""
    s = snap(S_B=[CAPITAL], O_D=[dep("O.D.15", "Retail", 400.0)])
    r = run(firm, s, front_office=front_office([("O.D-T001", 300.0, None, "Y"), ("O.D-T001", 100.0, None, None)]))
    assert r.asf == pytest.approx(1320.0)
    parts = r.records[r.records["record_id"] == "O.D-T001"].set_index("rule_id")
    assert parts.loc["SUPP-NSFR-001", "amount_usd"] == pytest.approx(300.0) and parts.loc["SUPP-NSFR-001", "split_share"] == pytest.approx(0.75)
    assert parts.loc["SUPP-NSFR-001*UNID", "weighted_usd"] == pytest.approx(50.0) and parts.loc["SUPP-NSFR-001*UNID", "split_share"] == pytest.approx(0.25)
    assert "OD15_PAYEE_SPLIT" in {x.code for x in r.findings} and "OD15_PAYEE_NOT_IDENTIFIED" not in {x.code for x in r.findings}
    # Every source row identified: the whole 400 keeps 90%: 1000 + 360 = 1360, one line, no finding.
    ally = run(firm, s, front_office=front_office([("O.D-T001", 300.0, None, "Y"), ("O.D-T001", 100.0, None, "y ")]))
    assert ally.asf == pytest.approx(1360.0) and ally.records["rule_id"].tolist().count("SUPP-NSFR-001") == 1
    assert not {"OD15_PAYEE_SPLIT", "OD15_PAYEE_NOT_IDENTIFIED"} & {x.code for x in ally.findings}


def test_multifamily_part_of_p1_retail_loans_leaves_the_mortgage_lines(firm) -> None:
    """Proves that P-1 retail loans are split by the one-to-four-family flag: 60 Y / 40 N at RW 50% gives 39 + 34; N at RW 20% goes to 65%, N at RW 100% to 85% (D-172)."""
    # T001 RW 50% (NSFR-072, 65%): source rows 60 on COL-1 (Y) and 40 on COL-2 (N) -> 60 x 65% + 40 x 85% (RW > 20%, NSFR-078) = 73.
    # T002 RW 100% (NSFR-077, 85%): all N -> NSFR-078 85% = 85.  T003 RW 20% (NSFR-072): all N -> NSFR-073 65% = 65.
    s = snap(S_B=[CAPITAL], I_S=[mortgage(100.0, 0.5), mortgage(100.0, 1.0), mortgage(100.0, 0.2)])
    base = run(firm, s)
    assert base.rsf_lines_total == pytest.approx(65.0 + 85.0 + 65.0)
    fo = front_office([("I.S-T001", 60.0, "COL-1", None), ("I.S-T001", 40.0, "COL-2", None), ("I.S-T002", 100.0, "COL-3", None),
                       ("I.S-T003", 100.0, "COL-4", None)], [("COL-1", "Y"), ("COL-2", "N"), ("COL-3", "N"), ("COL-4", "N")])
    r = run(firm, s, front_office=fo)
    assert r.rsf_lines_total == pytest.approx(73.0 + 85.0 + 65.0)
    lines = r.records.groupby("rule_id")["weighted_usd"].sum()
    assert lines["NSFR-072"] == pytest.approx(39.0) and lines["NSFR-072*MF-078"] == pytest.approx(34.0)
    assert lines["NSFR-077*MF-078"] == pytest.approx(85.0) and lines["NSFR-072*MF-073"] == pytest.approx(65.0)
    assert {x.code: x for x in r.findings}["MULTIFAMILY_RETAIL_LOANS"].amount == pytest.approx(40.0 + 100.0 + 100.0)


def test_missing_one_to_four_family_flag_keeps_the_mortgage_treatment_and_says_not_tested(firm) -> None:
    """Proves that with no flag (no front office, no column, or a blank row) the P-1 loans keep 65% / 85% and the finding reads NOT TESTED (D-172)."""
    s = snap(S_B=[CAPITAL], I_S=[mortgage(100.0, 0.5), mortgage(100.0, 1.0)])
    for fo in (None, front_office([("I.S-T001", 100.0, "COL-1", None)], [("COL-1", "N")], family=False)):
        r = run(firm, s, front_office=fo)
        assert r.rsf_lines_total == pytest.approx(65.0 + 85.0)
        f = {x.code: x for x in r.findings}["ONE_TO_FOUR_FAMILY_NOT_TESTED"]
        assert f.message.startswith("NOT TESTED: no one-to-four-family flag") and f.severity == "warning" and f.amount == pytest.approx(200.0)
    # Flag present but blank on T002's collateral and T001 not in the front office: both keep their lines, 200 not tested.
    part = run(firm, s, front_office=front_office([("I.S-T002", 100.0, "COL-2", None)], [("COL-2", "")]))
    assert part.rsf_lines_total == pytest.approx(150.0)
    assert {x.code: x for x in part.findings}["ONE_TO_FOUR_FAMILY_NOT_TESTED"].amount == pytest.approx(200.0)


def test_flags_do_not_touch_other_lines(firm) -> None:
    """Proves that a non-retail O.D.15 (corporate, 100 at 50%) and a non-P-1 retail loan keep their lines whatever the flags say (D-171, D-172)."""
    s = snap(S_B=[CAPITAL], O_D=[dep("O.D.15", CP_NFC, 100.0)], I_S=[loan("I.S.8", "Retail", 100.0, ">5 Yr", 1.0, collateral_class="P-2",
                                                                       collateral_value=150.0, unencumbered="N", treasury_control="N", settlement="Bilateral")])
    fo = front_office([("O.D-T001", 100.0, None, "N"), ("I.S-T001", 100.0, "COL-1", None)], [("COL-1", "N")])
    a, b = run(firm, s), run(firm, s, front_office=fo)
    assert a.asf == pytest.approx(b.asf) and a.rsf_lines_total == pytest.approx(b.rsf_lines_total)
    assert not any("*UNID" in x or "*MF-" in x for x in b.records["rule_id"])


def test_flag_shares_split_by_source_amount():
    """Proves that shares follow the source amounts (300 Y / 100 blank -> 0.75 / 0.25), fall back to row counts at zero amounts, and a record with no row is UNKNOWN in full."""
    from liquidity_ews import nsfr_flags as F

    fo = front_office([("R1", 300.0, None, "Y"), ("R1", 100.0, None, ""), ("R2", 0.0, None, "Y"), ("R2", 0.0, None, "N")])
    sh = F.shares(fo, F.PAYEE_COLUMN, ["R1", "R2", "R3"]).set_index(["record_id", "flag"])["share"]
    assert sh[("R1", "Y")] == pytest.approx(0.75) and sh[("R1", "UNKNOWN")] == pytest.approx(0.25)
    assert sh[("R2", "Y")] == pytest.approx(0.5) and sh[("R2", "N")] == pytest.approx(0.5)
    assert sh[("R3", "UNKNOWN")] == 1.0
    assert not F.unavailable("x").available and F.load(None, "2026-12-10").source.startswith("none:")
