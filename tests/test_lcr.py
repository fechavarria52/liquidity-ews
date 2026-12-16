"""LCR engine (12 CFR 249 subparts B-D) on small hand-built snapshots.

Every expected value is computed independently in the test with plain
arithmetic from the rule text (rates of §249.32/§249.33, haircuts of
§249.21(b), cap formulas of §249.21(c)-(i), add-on of §249.30(b), OAP of
§249.30(c)). Amounts are USD millions.

Why it matters to a reviewer:
    These tests pin the LCR engine to the rule text. Each one builds a tiny
    balance sheet, works out the expected number by hand in the test (visible
    arithmetic you can check against 12 CFR 249), and requires the engine to give
    the same answer. A failure means the engine no longer applies the regulation
    as written.

Reading tip: ``pytest.approx(x)`` compares decimal numbers allowing for tiny
rounding differences; ``@pytest.mark.parametrize`` runs the same test once per
row of inputs. A fixture (such as ``firm``) is a ready-made input that pytest
passes to the test automatically.
"""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

import numpy as np
import pandas as pd

from liquidity_ews import lcr, schema
from helpers import frame

L1_CC, L2A_CC, L2B_CC = "A-1-Q", "G-2-Q", "IG-1-Q"


# ------------------------------------------------------------------ record builders
def sec(mv: float, cc: str, **kw) -> dict:
    """Unencumbered, treasury-controlled security held (I.A.1)."""
    return {"product": "I.A.1", "market_value": mv, "lendable_value": mv, "maturity_bucket": ">5 Yr", "collateral_class": cc,
            "treasury_control": "Y", "accounting_designation": "Available-for-Sale", **kw}


def reserves(mv: float) -> dict:
    """A Federal Reserve balance record (I.A.3, Level 1) of the given market value."""
    return {"product": "I.A.3", "market_value": mv, "lendable_value": mv, "maturity_bucket": "Open", "collateral_class": "A-0-Q",
            "sub_product": "Federal Reserve Bank", "treasury_control": "Y", "accounting_designation": "Not Applicable"}


def dep(product: str, cp: str, amt: float, bucket: str = "Open", insured: str = "Uninsured", **kw) -> dict:
    """A deposit record (O.D) with product, counterparty, amount and bucket."""
    return {"product": product, "counterparty": cp, "maturity_amount": amt, "maturity_bucket": bucket, "insured": insured, "trigger": "N", "internal": "N", **kw}


def loan(product: str, cp: str, amt: float, bucket: str, **kw) -> dict:
    """A loan inflow record (I.U)."""
    return {"product": product, "counterparty": cp, "maturity_amount": amt, "maturity_bucket": bucket, "internal": "N", "risk_weight": 1.0, **kw}


def repo(amt: float, cv: float, cc: str, bucket: str, cp: str = "Bank", product: str = "O.S.1", **kw) -> dict:
    """A secured funding record (O.S): amount borrowed against collateral of value ``cv``."""
    return {"product": product, "maturity_amount": amt, "maturity_bucket": bucket, "collateral_class": cc, "collateral_value": cv,
            "treasury_control": "Y", "internal": "N", "settlement": "Bilateral", "rehypothecated": "Y", "counterparty": cp, **kw}


def snap(**tables: list[dict]) -> dict:
    """Hand-built snapshot; every table must pass the FR 2052a schema checks (no silent typos in test data)."""
    out = {t.replace("_", "."): frame(t.replace("_", "."), [{"currency": "USD", **r} for r in rows]) for t, rows in tables.items()}
    for t, df in out.items():
        errs = [f for f in schema.validate(t, df) if f.severity == "error"]
        assert not errs, [(f.code, f.message) for f in errs[:5]]
    return out


def firm_variant(firm, **kw):
    """The test firm with some settings changed (for example category or reserve requirement)."""
    return dataclasses.replace(firm, **kw)


def run(firm, s: dict, **kw) -> lcr.LcrResult:
    """Evaluate the rules and compute the LCR for a hand-built snapshot."""
    return lcr.compute_lcr(s, firm, **kw)


RETAIL_STABLE = dep("O.D.1", "Retail", 1000.0, insured="FDIC")  # 3% -> 30 outflow, not in the add-on


# ------------------------------------------------------------------ HQLA and caps
def test_caps_not_binding(firm) -> None:
    """Proves that HQLA haircuts follow §249.21(b) (L1 100%, L2A 85%, L2B 50%) and no cap applies when Level 2 is small."""
    s = snap(I_A=[sec(1000, L1_CC), sec(200, L2A_CC), sec(100, L2B_CC)], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    l1, l2a, l2b = 1000.0, 0.85 * 200, 0.50 * 100
    assert (r.hqla["L1"], r.hqla["L2A"], r.hqla["L2B"]) == pytest.approx((l1, l2a, l2b))
    assert max(0, l2a + l2b - 0.6667 * l1) == 0
    assert r.hqla["excess_deducted"] == 0 and r.hqla["hqla"] == pytest.approx(l1 + l2a + l2b)
    assert r.outflows == pytest.approx(30.0) and r.addon == 0
    assert r.tnco == pytest.approx(0.85 * 30.0)
    assert r.ratio == pytest.approx((l1 + l2a + l2b) / (0.85 * 30.0))
    assert not r.summary()["caps_binding"]


def test_level2_cap_binding(firm) -> None:
    """Proves that the 40% Level 2 cap (§249.21(d)) removes Level 2 above 0.6667 x Level 1: 170 - 0.6667 x 100 = 103.33 excess."""
    s = snap(I_A=[sec(100, L1_CC), sec(200, L2A_CC)], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    l1, l2a = 100.0, 170.0
    l2_excess = l2a - 0.6667 * l1  # §249.21(d)
    assert r.hqla["l2_cap_excess"] == pytest.approx(l2_excess)
    assert r.hqla["l2b_cap_excess"] == 0
    assert r.hqla["hqla"] == pytest.approx(l1 + l2a - l2_excess)
    # level 2 is now 40% of HQLA (up to the rounding of the rule's 0.6667)
    assert (l2a - l2_excess) / r.hqla["hqla"] == pytest.approx(0.40, abs=1e-4)
    assert r.summary()["caps_binding"] and r.hqla["binding_excess"] == "unadjusted"


def test_level2b_cap_binding(firm) -> None:
    """Proves that the 15% Level 2B cap (§249.21(e)) binds on its own: 300 - 0.1765 x 1000 = 123.5 excess."""
    s = snap(I_A=[sec(1000, L1_CC), sec(600, L2B_CC)], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    l1, l2b = 1000.0, 300.0
    assert l2b - 0.6667 * l1 < 0  # level 2 cap not binding
    l2b_excess = l2b - 0 - 0.1765 * (l1 + 0)  # §249.21(e)
    assert r.hqla["l2_cap_excess"] == 0
    assert r.hqla["l2b_cap_excess"] == pytest.approx(l2b_excess)
    assert r.hqla["hqla"] == pytest.approx(l1 + l2b - l2b_excess)
    assert (l2b - l2b_excess) / r.hqla["hqla"] == pytest.approx(0.15, abs=1e-4)


def test_both_caps_binding(firm) -> None:
    """Proves that both caps apply in sequence when Level 2A and 2B are both large (§249.21(d) then (e))."""
    s = snap(I_A=[sec(1000, L1_CC), sec(100, L2A_CC), sec(1200, L2B_CC)], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    l1, l2a, l2b = 1000.0, 85.0, 600.0
    l2x = max(0.0, l2a + l2b - 0.6667 * l1)
    l2bx = max(0.0, l2b - l2x - 0.1765 * (l1 + l2a))
    assert l2x > 0 and l2bx > 0
    assert r.hqla["unadjusted_excess"] == pytest.approx(l2x + l2bx)
    assert r.hqla["hqla"] == pytest.approx(l1 + l2a + l2b - l2x - l2bx)


def test_reserve_balance_requirement_deducted(firm) -> None:
    """Proves that the reserve balance requirement is deducted from Level 1 reserves when I.A.3 is supplied gross (§249.21(b)(1); D-144): 100 - 40 = 60."""
    f = firm_variant(firm, reserve_balance_requirement_mn=40.0, ia3_reported_gross_of_reserve_requirement=True)
    s = snap(I_A=[reserves(100), sec(200, L2A_CC)], O_D=[RETAIL_STABLE])
    r = run(f, s)
    l1 = 100.0 - 40.0  # §249.21(b)(1)
    l2a = 170.0
    l2x = l2a - 0.6667 * l1  # deduction also reduces the level 2 cap headroom
    assert r.hqla["L1_fair_value"] == pytest.approx(100.0)
    assert r.hqla["L1"] == pytest.approx(l1) and r.hqla["adj_L1"] == pytest.approx(l1)  # §249.21(f)(1) too
    assert r.hqla["hqla"] == pytest.approx(l1 + l2a - l2x)
    assert any(x.code == "RESERVE_REQUIREMENT_DEDUCTED" for x in r.findings)
    r0 = run(firm, s)
    assert r0.hqla["L1"] == pytest.approx(100.0)


def test_adjusted_excess_binds_after_unwind(firm) -> None:
    """Repo of L2A collateral (cash borrowed, L2A pledged) maturing in 10 days, §249.21(f)."""
    s = snap(I_A=[reserves(200), sec(100, L2A_CC)], O_S=[repo(85, 100, L2A_CC, "Day 10")], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    l1, l2a = 200.0, 85.0
    assert r.hqla["unadjusted_excess"] == 0  # 85 < 0.6667 x 200
    al1 = l1 - 85.0  # cash repaid at unwind
    al2a = l2a + 0.85 * 100.0  # L2A collateral comes back
    adj = max(0.0, al2a - 0.6667 * al1)
    assert (r.hqla["adj_L1"], r.hqla["adj_L2A"]) == pytest.approx((al1, al2a))
    assert r.hqla["adjusted_excess"] == pytest.approx(adj)
    assert r.hqla["binding_excess"] == "adjusted"
    assert r.hqla["hqla"] == pytest.approx(l1 + l2a - adj)
    # the repo itself: §249.32(j)(1)(ii) 15% of MIN(85, 100)
    assert r.outflows == pytest.approx(30.0 + 0.15 * 85.0)


def test_unwind_ignores_transactions_beyond_30_days(firm) -> None:
    """Proves that the §249.21(f) unwind uses only transactions maturing within 30 days (a Day 45 repo is ignored)."""
    s = snap(I_A=[reserves(200), sec(100, L2A_CC)], O_S=[repo(85, 100, L2A_CC, "Day 45")], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    assert r.hqla["adj_L1"] == pytest.approx(200.0) and r.hqla["adjusted_excess"] == 0


def test_reverse_repo_unwind_and_collateral_in_hqla(firm) -> None:
    """Secured lending (reverse repo) against L1 collateral received and held unencumbered."""
    s = snap(I_A=[reserves(50)], I_S=[{"product": "I.S.1", "maturity_amount": 100.0, "maturity_bucket": "Day 5", "collateral_class": L1_CC,
                                       "collateral_value": 102.0, "unencumbered": "Y", "treasury_control": "Y", "internal": "N",
                                       "counterparty": "Bank", "settlement": "Bilateral", "sub_product": None}], O_D=[RETAIL_STABLE])
    r = run(firm, s)
    assert r.hqla["L1"] == pytest.approx(50.0 + 102.0)  # collateral received counts (App VI table 2)
    assert r.hqla["adj_L1"] == pytest.approx(50.0 + 102.0 + 100.0 - 102.0)  # unwind: cash back, collateral returned
    assert r.inflows == pytest.approx(0.0)  # §249.33(f)(1)(iii): 0% on L1-secured lending


# ------------------------------------------------------------------ outflows, inflows, cap, add-on
def test_inflow_cap_binding_and_addon(firm) -> None:
    """Proves that inflows are capped at 75% of outflows (§249.30(a)) and the maturity mismatch add-on (§249.30(b)) is computed on the same book."""
    s = snap(I_A=[reserves(500)], O_D=[dep("O.D.6", "Bank", 100.0, "Open")], I_U=[loan("I.U.1", "Bank", 200.0, "Day 5")])
    r = run(firm, s)
    out, inn = 100.0, 200.0  # (h)(2) 100%; (d)(1) 100%
    capped = min(inn, 0.75 * out)
    # add-on: open (h)(2) outflow on day 1; inflow on day 5
    ncmo = [out - (inn if d >= 5 else 0.0) for d in range(1, 31)]
    addon = max(0.0, max(ncmo)) - max(0.0, ncmo[-1])
    assert addon == 100.0
    assert r.inflow_cap_binding and r.inflows_capped == pytest.approx(capped)
    assert r.addon == pytest.approx(addon)
    assert r.tnco == pytest.approx(0.85 * (out - capped + addon))
    assert r.ratio == pytest.approx(500.0 / (0.85 * (out - capped + addon)))


def test_addon_mid_window_peak(firm) -> None:
    """Proves that the add-on takes the peak day-by-day net cumulative outflow inside the 30 days, not just day 30."""
    s = snap(I_A=[reserves(1000)],
             O_D=[RETAIL_STABLE, dep("O.D.6", "Bank", 300.0, "Day 10")],
             I_U=[loan("I.U.1", "Bank", 150.0, "Day 20")])
    r = run(firm, s)
    ncmo = [(300.0 if d >= 10 else 0.0) - (150.0 if d >= 20 else 0.0) for d in range(1, 31)]
    addon = max(0.0, max(ncmo)) - max(0.0, ncmo[-1])
    assert addon == 150.0
    assert r.addon == pytest.approx(addon)
    t = r.mma_table.set_index("day")
    assert t.loc[10, "net_cumulative_outflow"] == pytest.approx(300.0)
    assert t.loc[30, "net_cumulative_outflow"] == pytest.approx(150.0)
    out, inn = 30.0 + 300.0, 150.0
    assert not r.inflow_cap_binding
    assert r.tnco == pytest.approx(0.85 * (out - inn + addon))  # OAP multiplies the add-on too (§249.30(a))


def test_addon_open_maturity_rules(firm) -> None:
    """Open (h)(1) deposits are not in the add-on; open (h)(2)/(h)(5) are day 1 (§249.30(b)(3), §249.31(a)(4))."""
    s = snap(I_A=[reserves(1000)],
             O_D=[dep("O.D.6", "Non-Financial Corporate", 1000.0, "Open"), dep("O.D.6", "Bank", 50.0, "Open")],
             I_U=[loan("I.U.1", "Bank", 200.0, "Day 3")])
    r = run(firm, s)
    ncmo = [50.0 - (200.0 if d >= 3 else 0.0) for d in range(1, 31)]  # 400 of (h)(1) open excluded
    addon = max(0.0, max(ncmo)) - max(0.0, ncmo[-1])
    assert r.addon == pytest.approx(addon) == pytest.approx(50.0)
    assert r.outflows == pytest.approx(0.40 * 1000 + 50.0)


def test_addon_reused_collateral_later_maturity(firm) -> None:
    """§249.31(a)(3): reverse repo maturing day 2 whose collateral is repo'd out to day 20 counts on day 20."""
    s = snap(I_A=[reserves(1000)], O_D=[dep("O.D.6", "Bank", 100.0, "Day 10")],
             I_S=[{"product": "I.S.1", "maturity_amount": 100.0, "maturity_bucket": "Day 2", "collateral_class": "IG-3", "collateral_value": 110.0,
                   "effective_maturity_bucket": "Day 20", "unencumbered": "N", "treasury_control": "N", "internal": "N",
                   "counterparty": "Bank", "settlement": "Bilateral"}])
    r = run(firm, s)
    inn = r.inflows
    assert inn == pytest.approx(100.0)  # §249.33(f)(1)(vi) non-HQLA 100% of MIN(100, 110)
    rec = r.records[r.records["component"] == "INFLOW"]
    assert list(rec["mma_day"]) == [20.0]
    ncmo = [(100.0 if d >= 10 else 0.0) - (100.0 if d >= 20 else 0.0) for d in range(1, 31)]
    assert r.addon == pytest.approx(max(0.0, max(ncmo)) - max(0.0, ncmo[-1])) == pytest.approx(100.0)


def test_addon_reused_collateral_beyond_30_days(firm) -> None:
    """Collateral re-used beyond day 30: §249.33(f)(1)(i) 0% inflow (App VI table 117), so nothing enters the add-on."""
    s = snap(I_A=[reserves(1000)], O_D=[dep("O.D.6", "Bank", 100.0, "Day 10")],
             I_S=[{"product": "I.S.1", "maturity_amount": 100.0, "maturity_bucket": "Day 2", "collateral_class": "IG-3", "collateral_value": 110.0,
                   "effective_maturity_bucket": "61 - 67 Days", "unencumbered": "N", "treasury_control": "N", "internal": "N",
                   "counterparty": "Bank", "settlement": "Bilateral"}])
    r = run(firm, s)
    rec = r.records[r.records["component"] == "INFLOW"]
    assert list(rec["cfr_cite"]) == ["§249.33(f)(1)(i)"] and rec["weighted_usd"].sum() == 0
    assert r.addon == pytest.approx(0.0)  # outflows only: peak = day-30 value


def test_maturity_days_later_of_rule() -> None:
    """Unit test of the add-on day assignment (§249.30(b), §249.31(a)(3)-(4))."""
    rec = pd.DataFrame({
        "component": ["INFLOW"] * 4 + ["OUTFLOW"] * 4,
        "cfr_cite": ["§249.33(f)(1)(iii)", "§249.33(f)(1)(iii)", "§249.33(f)(2)(ii)", "§249.33(d)(1) [unsecured excess of §249.33(f)(1)(iii)]",
                     "§249.32(h)(2)", "§249.32(h)(1)(i)", "§249.32(h)(3)", "§249.32(j)(1)(i)"],
        "maturity_bucket": ["Day 3", "Day 3", "Open", "Day 3", "Open", "Open", "Day 4", "Day 31"],
        "effective_maturity_bucket": ["Day 12", "61 - 67 Days", "Day 7", "Day 12", None, None, None, None],
        "mma": ["Y_OPEN_DAY1", "Y_OPEN_DAY1", "Y_OPEN_DAY1", "Y_OPEN_DAY1", "Y_OPEN_DAY1", "Y_OPEN_EXCLUDED", "N", "Y_OPEN_DAY1"],
        "product": ["I.S.1", "I.S.1", "I.S.4", "I.S.1", "O.D.6", "O.D.6", "O.D.4", "O.S.1"],
    })
    got = lcr.maturity_days(rec)
    exp = [12, np.nan, 7, 3, 1, np.nan, np.nan, np.nan]
    np.testing.assert_array_equal(got, np.array(exp, dtype=float))
    # an open collateralized operational deposit under §249.32(j)(1) is not day 1 (§249.31(a)(4) carve-out)
    op = pd.DataFrame({"component": ["OUTFLOW", "OUTFLOW"], "cfr_cite": ["§249.32(j)(1)(ii)"] * 2, "maturity_bucket": ["Open", "Open"],
                       "effective_maturity_bucket": [None, None], "mma": ["Y_OPEN_DAY1"] * 2, "product": ["O.D.4", "O.D.6"]})
    got = lcr.maturity_days(op)
    exp = [np.nan, 1]
    np.testing.assert_array_equal(got, np.array(exp, dtype=float))


# ------------------------------------------------------------------ OAP
@pytest.mark.parametrize("category,wstwf,sub75,expected", [
    ("I", 10.0, False, 1.00), ("II", 10.0, False, 1.00), ("III", 80.0, False, 1.00), ("III", 60.0, True, 1.00),
    ("III", 60.0, False, 0.85), ("IV", 50.0, False, 0.70), ("IV", 49.9, False, None),
])
def test_outflow_adjustment_percentage(firm, category, wstwf, sub75, expected) -> None:
    """Proves that TNCO is scaled by the OAP for each firm category and wSTWF level (§249.30(c)); a not-subject firm gets an internal ratio at 100%."""
    f = firm_variant(firm, category=category, avg_wstwf_bn=wstwf, is_consolidated_sub_of_cat3_ge75=sub75)
    s = snap(I_A=[reserves(100)], O_D=[dep("O.D.6", "Bank", 100.0, "Day 10")], I_U=[loan("I.U.1", "Bank", 40.0, "Day 20")])
    r = run(f, s)
    net = 100.0 - 40.0 + (100.0 - 60.0)  # add-on: peak 100 on days 10-19, 60 on day 30
    if expected is None:
        assert not r.regulatory and r.oap == 1.0  # internal LCR-equivalent, not a regulatory ratio
        assert any(x.code == "NOT_SUBJECT" for x in r.findings)
        assert r.tnco == pytest.approx(net)
    else:
        assert r.regulatory and r.oap == expected
        assert r.tnco == pytest.approx(expected * net)
        assert r.ratio == pytest.approx(100.0 / (expected * net))


# ------------------------------------------------------------------ under-collateralized secured transactions
def test_undercollateralized_secured_funding_routed_by_counterparty(firm) -> None:
    """Proves that the unsecured excess of under-collateralized secured funding is routed to the unsecured outflow rate of its counterparty."""
    s = snap(I_A=[reserves(1000)], O_S=[
        repo(100, 60, L1_CC, "Day 5", cp="Bank"),  # 0% on 60; excess 40 -> (h)(2) 100%
        repo(100, 70, L2A_CC, "Day 5", cp="Non-Financial Corporate"),  # 15% on 70; excess 30 -> (h)(1)(ii) 40%
    ])
    r = run(firm, s)
    secured = 0.0 * 60 + 0.15 * 70
    excess = 1.0 * 40 + 0.40 * 30
    assert r.outflows == pytest.approx(secured + excess)
    xs = r.lines[r.lines["line_id"].str.contains(r"\+XS")].set_index("line_id")
    assert set(xs["cfr_cite"].str.split(" ").str[0]) == {"§249.32(h)(2)", "§249.32(h)(1)(ii)(A)"}
    assert xs["weighted_usd"].sum() == pytest.approx(excess)
    # the excess is in the add-on scope: all outflows on day 5
    assert r.mma_table.set_index("day").loc[5, "net_cumulative_outflow"] == pytest.approx(secured + excess)
    r_off = run(firm, s, options=lcr.LcrOptions(route_unsecured_excess=False))
    assert r_off.outflows == pytest.approx(secured)
    assert any(x.code == "UNSECURED_EXCESS_NOT_ROUTED" for x in r_off.findings)


def test_undercollateralized_secured_lending_excess_is_unsecured_inflow(firm) -> None:
    """Proves that the uncollateralized excess of secured lending is an unsecured inflow: 0% x 80 + 50% x 20 = 10."""
    s = snap(I_A=[reserves(1000)], O_D=[dep("O.D.6", "Bank", 1000.0, "Day 30")],
             I_S=[{"product": "I.S.1", "maturity_amount": 100.0, "maturity_bucket": "Day 5", "collateral_class": L1_CC, "collateral_value": 80.0,
                   "unencumbered": "Y", "treasury_control": "Y", "internal": "N", "counterparty": "Non-Financial Corporate", "settlement": "Bilateral"}])
    r = run(firm, s)
    assert r.inflows == pytest.approx(0.0 * 80 + 0.50 * 20)  # (f)(1)(iii) 0% + (d)(2) 50% on the excess


# ------------------------------------------------------------------ itemization
def test_every_line_has_rule_and_cite(firm) -> None:
    """Proves that every LCR line and record carries a rule id and a §249 cite (traceability)."""
    s = snap(I_A=[reserves(100), sec(50, L2A_CC)], O_D=[RETAIL_STABLE, dep("O.D.6", "Bank", 10.0)], O_S=[repo(100, 60, L1_CC, "Day 5")],
             I_U=[loan("I.U.1", "Bank", 5.0, "Day 3")])
    r = run(firm, s)
    assert r.lines["line_id"].notna().all() and (r.lines["cfr_cite"].str.contains("§249")).all()
    assert (r.records["cfr_cite"].str.len() > 0).all()
    cats = r.by_category()
    assert cats.loc[cats["component"] == "OUTFLOW", "weighted_usd"].sum() == pytest.approx(r.outflows)
    h = r.hqla_table().set_index("item")["value_usd"]
    assert h["hqla"] == pytest.approx(r.hqla["hqla"])
    assert set(r.frames()) >= {"lcr_summary", "lcr_hqla", "lcr_lines", "lcr_categories", "lcr_records", "lcr_mma", "lcr_findings"}


def test_mma_tags_consistent_with_rule_scope() -> None:
    """Proves that the MMA (maturity mismatch add-on) tags on the mapping rules agree with each rule's scope."""
    assert lcr.check_mma_tags() == []


def test_month_end_frequency_for_category_iv(firm) -> None:
    """Proves that a Category IV firm calculates only at month end (§249.10(a)) and has OAP 70%."""
    import datetime as dt
    f = firm_variant(firm, category="IV", avg_wstwf_bn=55.0, as_of_date=dt.date(2026, 12, 10))
    r = run(f, snap(I_A=[reserves(100)], O_D=[RETAIL_STABLE]))
    assert r.oap == 0.70 and not r.calculation_required  # §249.10(a): month-end calculation only


# ------------------------------------------------------------------ property tests (seeded random, no extra dependency)
def test_property_hqla_caps() -> None:
    """Proves, on 2,000 random mixes, that capped Level 2 never exceeds 40% of HQLA (and Level 2B alone never 15%)."""
    rng = np.random.default_rng(7)
    for _ in range(2000):
        l1, l2a, l2b = rng.uniform(0, 1000, 3) * rng.integers(0, 2, 3)
        h = lcr.hqla_amount(l1, l2a, l2b, l1, l2a, l2b)
        total = h["hqla"]
        assert total <= l1 + l2a + l2b + 1e-9 and total >= l1 - 1e-9
        assert h["adjusted_excess"] == pytest.approx(h["unadjusted_excess"])  # no unwind -> same excess
        if total > 0:
            l2_kept = l2a + l2b - h["excess_deducted"]
            assert l2_kept / total <= 0.40 + 1e-4  # §249.21(d): level 2 at most 40% of HQLA
            if l2a == 0:  # level 2B only: §249.21(e) keeps level 2B at most 15% of HQLA
                assert (l2b - h["excess_deducted"]) / total <= 0.15 + 1e-4
        if l2a + l2b <= 0.6667 * l1 and l2b <= 0.1765 * (l1 + l2a):
            assert h["excess_deducted"] == 0 and total == pytest.approx(l1 + l2a + l2b)


def test_property_inflow_cap(firm) -> None:
    """Proves, on random books, that the cap binds exactly when inflows exceed 75% of outflows and TNCO = 0.85 x (out - min(in, 0.75 x out) + add-on)."""
    rng = np.random.default_rng(11)
    for _ in range(15):
        out_amt = float(rng.uniform(1, 500))
        in_amt = float(rng.uniform(0, 1000))
        s = snap(I_A=[reserves(100)], O_D=[dep("O.D.6", "Bank", out_amt, f"Day {int(rng.integers(1, 31))}")],
                 I_U=[loan("I.U.1", "Bank", in_amt, f"Day {int(rng.integers(1, 31))}")])
        r = run(firm, s)
        assert r.inflows_capped == pytest.approx(min(in_amt, 0.75 * out_amt))
        assert r.inflow_cap_binding == (in_amt > 0.75 * out_amt)
        assert r.net_before_oap >= 0.25 * out_amt - 1e-9  # the cap guarantees at least 25% of outflows
        assert r.addon >= 0
        assert r.tnco == pytest.approx(0.85 * (out_amt - min(in_amt, 0.75 * out_amt) + r.addon))


def test_undercollateralized_operational_deposit_excess_at_operational_rate(firm) -> None:
    """Collateralized operational deposit (O.D.4) with Collateral Value < balance: excess at the (h)(3)/(h)(4) rate."""
    s = snap(I_A=[reserves(1000)], O_D=[
        dep("O.D.4", "Non-Financial Corporate", 100.0, "Open", insured="FDIC", collateral_class=L1_CC, collateral_value=60.0, rehypothecated="Y"),
        dep("O.D.4", "Non-Financial Corporate", 100.0, "Open", insured="Uninsured", collateral_class=L1_CC, collateral_value=60.0, rehypothecated="Y"),
    ])
    r = run(firm, s)
    assert r.outflows == pytest.approx(0.0 * 60 * 2 + 0.05 * 40 + 0.25 * 40)
    assert r.addon == 0  # operational deposits are outside the add-on


def test_reserve_requirement_not_deducted_twice_from_net_ia3(firm) -> None:
    """Proves that with FR 2052a I.A.3 (net of the requirement) the 40 requirement is not deducted again: Level 1 stays 100 (D-144, register Q-014)."""
    f = firm_variant(firm, reserve_balance_requirement_mn=40.0)
    s = snap(I_A=[reserves(100), sec(200, L2A_CC)], O_D=[RETAIL_STABLE])
    r = run(f, s)
    assert r.hqla["reserve_balance_requirement"] == 0.0 and r.hqla["L1"] == pytest.approx(100.0)
    assert any(x.code == "RESERVE_REQUIREMENT_IN_IA3" for x in r.findings)



def test_routed_excess_add_on_scope_follows_its_paragraph() -> None:
    """Proves that routed excess enters the add-on only when its own paragraph is in §249.30(b)(1): retail (a) and operational (h)(3)/(h)(4) are out (D-145, register Q-020)."""
    cases = [("OUTFLOW", "O.S", "O.S.1", "Retail", None), ("OUTFLOW", "O.D", "O.D.4", "Non-Financial Corporate", "FDIC"),
             ("OUTFLOW", "O.D", "O.D.7", "Non-Financial Corporate", None), ("OUTFLOW", "O.S", "O.S.1", "Bank", None),
             ("OUTFLOW", "O.D", "O.D.6", "Non-Financial Corporate", "FDIC"), ("INFLOW", "I.S", "I.S.1", "Retail", None)]
    for comp, table, prod, cp, ins in cases:
        rt = lcr.route_unsecured_excess(comp, table, prod, cp, ins)
        assert (rt.mma != "N") == lcr.mma_in_scope(rt.cite, comp), (prod, cp, rt)
    assert lcr.route_unsecured_excess("OUTFLOW", "O.S", "O.S.1", "Retail", None).cite == "§249.32(a)(5)"
    assert lcr.route_unsecured_excess("INFLOW", "I.S", "I.S.1", "Retail", None).rate == 0.50  # §249.33(c)


def test_insured_brokered_excess_is_not_at_20_percent() -> None:
    """Proves that the excess of a fully insured non-financial deposit takes 20% only if it is not brokered: O.D.6 20%, O.D.8 40% (D-145)."""
    # Excess of 10 on each: O.D.6 -> 0.20 x 10 = 2; O.D.8 (brokered) -> 0.40 x 10 = 4.
    assert lcr.route_unsecured_excess("OUTFLOW", "O.D", "O.D.6", "Non-Financial Corporate", "FDIC").rate * 10 == pytest.approx(2.0)
    rt = lcr.route_unsecured_excess("OUTFLOW", "O.D", "O.D.8", "Non-Financial Corporate", "FDIC")
    assert rt.cite == "§249.32(h)(1)(ii)(B)" and rt.rate * 10 == pytest.approx(4.0)


def test_retail_free_credits_beyond_30_days_are_40_percent(firm) -> None:
    """Proves that retail free credits beyond 30 days take the §249.32(a)(5) 40% rate, not 0% (D-146)."""
    # 100 at day 45 -> 0.40 x 100 = 40 outflow; retail funding is outside the add-on.
    s = snap(I_A=[reserves(1000)], O_W=[{"product": "O.W.18", "counterparty": "Retail", "maturity_amount": 100.0, "maturity_bucket": "Day 45",
                                          "internal": "N"}])
    r = run(firm, s)
    assert r.outflows == pytest.approx(40.0)
    assert r.addon == 0


def test_coverage_gap_fallback_weights_and_flags_fdic_l2a_rehypothecated(firm) -> None:
    """Proves that an FDIC-insured O.D.4 against rehypothecated L2A is weighted 15% on the covered part plus routed excess, and flagged (D-146)."""
    # Balance 100, collateral 90: 0.15 x 90 = 13.5, excess 10 at (h)(3) 5% (fully insured operational) = 0.5. Total 14.0.
    s = snap(I_A=[reserves(1000)], O_D=[
        dep("O.D.4", "Non-Financial Corporate", 100.0, "Open", insured="FDIC", collateral_class=L2A_CC, collateral_value=90.0, rehypothecated="Y")])
    r = run(firm, s)
    assert r.outflows == pytest.approx(13.5 + 0.5)
    assert any(f.code == "COVERAGE_GAP_FALLBACK" for f in r.findings)
    assert "UNEXPLAINED_RECORDS" not in {f.code for f in r.findings}


def test_coverage_gap_fallback_sovereign_deposit_uses_conservative_rate(firm) -> None:
    """Proves that FDIC-insured sovereign O.D.6 takes (j)(1)(iv) 50% on L2B and (j)(1)(vi) 100% on non-HQLA when rehypothecated, else (j)(2) 20% (D-146)."""
    # Rehypothecated: L2B 0.50 x 100 = 50; non-HQLA (class A-2) 1.00 x 100 = 100.
    # Not rehypothecated, L2B: (j)(2) lower unsecured rate (h)(1)(i) 0.20 x 100 = 20. Total 170.
    s = snap(I_A=[reserves(1000)], O_D=[
        dep("O.D.6", "Sovereign", 100.0, "Day 5", insured="FDIC", collateral_class=L2B_CC, collateral_value=100.0, rehypothecated="Y"),
        dep("O.D.6", "Sovereign", 100.0, "Day 5", insured="FDIC", collateral_class="A-2", collateral_value=100.0, rehypothecated="Y"),
        dep("O.D.6", "Sovereign", 100.0, "Day 5", insured="FDIC", collateral_class=L2B_CC, collateral_value=100.0, rehypothecated="N")])
    r = run(firm, s)
    assert r.outflows == pytest.approx(170.0)
    assert any(f.code == "COVERAGE_GAP_FALLBACK" for f in r.findings)


def test_transition_ratio_shown_beside_fully_phased(firm) -> None:
    """Proves that during an OAP increase transition the LCR uses the prior 85% and also reports the 100% figure (D-147)."""
    from liquidity_ews.config import AdjustmentTransition

    # Retail stable 1000 at 3% = 30 outflow. HQLA 1000. At 85%: TNCO 25.5, LCR 39.2157; fully phased 100%: TNCO 30, LCR 33.3333.
    f = firm_variant(firm, avg_wstwf_bn=80.0, adjustment_transition=AdjustmentTransition(0.85, "2027Q1"), as_of_date=dt.date(2027, 6, 30))
    r = run(f, snap(I_A=[reserves(1000)], O_D=[RETAIL_STABLE]))
    assert r.oap == 0.85 and r.tnco == pytest.approx(25.5)
    assert r.oap_fully_phased == 1.00 and r.ratio_fully_phased == pytest.approx(1000 / 30)
    assert r.oap_cite.startswith("§249.30(d)(1)")
    assert any(f_.code == "ADJUSTMENT_TRANSITION" for f_ in r.findings)
