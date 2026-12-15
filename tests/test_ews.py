"""Step 4 EWS: every indicator on hand-built inputs (expected values by arithmetic here), trend metrics,
status / threshold logic incl. BREACH and missing manual inputs, overall state, attribution additivity and
the stress timeline on the short generated history.

Why it matters to a reviewer:
    Every indicator value is checked against a hand calculation; statuses are
    checked against the threshold rules, including that BREACH is kept for a firm
    subject to the ratio and that missing data never shows GREEN (Decision D-99);
    attribution must add up exactly to the change (Decision D-100); and on the
    generated history the indicators must warn in order as the stress builds.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from liquidity_ews.ews import attribution as ATT
from liquidity_ews.ews import metrics as EM
from liquidity_ews.ews import status as ST
from liquidity_ews.ews import thresholds as TH
from liquidity_ews.ews import trend as TR
from liquidity_ews.ews.trend import col
from liquidity_ews.forecast import ladder as LAD

OAP = 0.85


def _t(rows, amount="maturity_amount"):
    """Helper: a small table from row dictionaries, in USD, with ``amt`` renamed to the table's amount field."""
    df = pd.DataFrame(rows)
    df["currency"] = "USD"
    if amount not in df:
        df[amount] = df.pop("amt")
    return df


def _run(contr, decay, wall):
    """Helper: a stand-in ILST run with flat contractual and deposit-decay flows and a given wall day."""
    n = 400
    return SimpleNamespace(contractual=np.full(n, contr), modules={"deposit_decay": np.full(n, decay)}, actions_fixed={},
                           stressed_cum=np.full(n, contr + decay), wall_day=wall)


@pytest.fixture(scope="module")
def hand(firm):
    """Fixture: a hand-built snapshot whose indicator values can be worked out on paper."""
    snap = {
        "I.A": _t([{"product": "I.A.1", "amt": 100.0}, {"product": "I.A.7", "amt": 25.0}, {"product": "I.A.3", "amt": 40.0}], "market_value"),
        "O.D": _t([
            {"product": "O.D.1", "counterparty": "Retail", "insured": "FDIC", "trigger": "N", "maturity_bucket": "Open", "amt": 50.0},
            {"product": "O.D.2", "counterparty": "Retail", "insured": "Uninsured", "trigger": "N", "maturity_bucket": "Open", "amt": 30.0},
            {"product": "O.D.4", "counterparty": "Non-Financial Corporate", "insured": "Uninsured", "trigger": "Y", "maturity_bucket": "Open", "amt": 80.0, "counterparty_id": "X4"},
            {"product": "O.D.6", "counterparty": "Pension Fund", "insured": "Uninsured", "trigger": "N", "maturity_bucket": "Open", "amt": 20.0, "counterparty_id": "X5"},
            {"product": "O.D.9", "counterparty": "Non-Financial Corporate", "insured": "FDIC", "trigger": "N", "maturity_bucket": "Open", "amt": 20.0, "counterparty_id": "X4"}]),
        "O.W": _t([{"product": "O.W.1", "counterparty": "Bank", "maturity_bucket": "Day 5", "amt": 60.0, "counterparty_id": "X1"},
                   {"product": "O.W.2", "counterparty": "Bank", "maturity_bucket": ">5 Yr", "amt": 40.0, "counterparty_id": "X2"}]),
        "O.S": _t([{"product": "O.S.1", "counterparty": "Bank", "maturity_bucket": "Day 10", "collateral_class": "A-0-Q", "amt": 30.0, "counterparty_id": "X1"},
                   {"product": "O.S.2", "counterparty": "Broker-Dealer", "maturity_bucket": "Day 20", "collateral_class": "Z-1", "amt": 20.0, "counterparty_id": "X3"},
                   {"product": "O.S.3", "counterparty": "Bank", "maturity_bucket": "Day 31", "collateral_class": "Z-1", "amt": 50.0, "counterparty_id": "X1"}]),
        "O.O": _t([{"product": "O.O.2", "counterparty": "Bank", "amt": 50.0}, {"product": "O.O.4", "counterparty": "Non-Financial Corporate", "amt": 300.0},
                   {"product": "O.O.5", "counterparty": "Bank", "amt": 100.0}, {"product": "O.O.15", "counterparty": "Bank", "amt": 25.0}]),
        "I.O": _t([{"product": "I.O.2", "counterparty": "Bank", "amt": 20.0}]),
        "S.DC": _t([{"product": "S.DC.13", "amt": 5.0}, {"product": "S.DC.8", "amt": 10.0}, {"product": "S.DC.9", "amt": 6.0}, {"product": "S.DC.10", "amt": 4.0}], "market_value"),
        "S.I": _t([{"product": "S.I.4", "amt": 70.0}], "market_value"),
        "S.L": _t([{"product": "S.L.1", "amt": 3.0}, {"product": "S.L.2", "amt": 7.0}], "market_value"),
    }
    lrec = pd.DataFrame([
        {"component": "HQLA_L1", "weighted_usd": 120.0, "collateral_class": "A-0-Q", "currency": "USD", "paragraph": "249.20(a)"},
        {"component": "HQLA_L2A", "weighted_usd": 30.0, "collateral_class": "G-1-Q", "currency": "USD", "paragraph": "249.20(b)"},
        {"component": "HQLA_L2B", "weighted_usd": 10.0, "collateral_class": "E-1-Q", "currency": "USD", "paragraph": "249.20(c)"},
        {"component": "OUTFLOW", "weighted_usd": 200.0, "collateral_class": None, "currency": "USD", "paragraph": "249.32(a)"},
        {"component": "INFLOW", "weighted_usd": 60.0, "collateral_class": None, "currency": "USD", "paragraph": "249.33(b)"}])
    tnco = OAP * (200.0 - 60.0 + 10.0)  # outflows - capped inflows (60 < 0.75 x 200) + add-on
    lcr = SimpleNamespace(records=lrec, hqla={"L1": 120.0, "L2A": 30.0, "L2B": 10.0, "adj_L1": 120.0, "adj_L2A": 30.0, "adj_L2B": 10.0, "hqla": 160.0},
                          oap=OAP, tnco=tnco, inflows=60.0, inflows_capped=60.0, inflow_cap_binding=False, addon=10.0, ratio=160.0 / tnco, regulatory=True)
    nrec = pd.DataFrame([{"component": "ASF", "weighted_usd": 300.0, "factor": 1.0}, {"component": "ASF", "weighted_usd": 100.0, "factor": 0.5},
                         {"component": "RSF", "weighted_usd": 250.0, "factor": 0.65}, {"component": "RSF", "weighted_usd": 50.0, "factor": 1.0}])
    nsfr = SimpleNamespace(records=nrec, rsf_adjustment=OAP, derivatives={"derivatives_rsf": 20.0}, asf=400.0, rsf=OAP * 320.0, ratio=400.0 / (OAP * 320.0))
    stwf = SimpleNamespace(frames=lambda: {"stwf_records": pd.DataFrame({"weighted_usd": [40_000.0, 20_000.0], "stwf_item": ["a", "b"]})},
                           summary=lambda: {"wstwf": 60_000.0})
    bys = pd.DataFrame([{"scenario": "IDIOSYNCRATIC", "need": 50.0, "buffer": 90.0, "surplus": 40.0, "need_measure": "day30"},
                        {"scenario": "COMBINED", "need": 80.0, "buffer": 90.0, "surplus": 10.0, "need_measure": "day30"}])
    assets = pd.DataFrame([{"scenario": s, "asset_class": a, "buffer_value": v} for s in ("IDIOSYNCRATIC", "COMBINED") for a, v in (("CASH", 40.0), ("L1_UST", 50.0))])
    ilst = SimpleNamespace(buffer={"by_scenario": bys, "binding_scenario": "COMBINED", "assets": assets, "surplus": 10.0},
                           runs={("IDIOSYNCRATIC", "PRE"): _run(-30.0, -20.0, 98), ("COMBINED", "PRE"): _run(-30.0, -50.0, 42)},
                           cfg=SimpleNamespace(parameters_approved=lambda: False))
    lad = pd.DataFrame([{"component": LAD.CONTRACTUAL, "table": t, "bucket": b, "day": d, "signed_usd": v, "direction": "out" if v < 0 else "in"}
                        for t, b, d, v in (("O.D", "Open", 1, -200.0), ("O.W", "Day 5", 5, -60.0), ("I.S", "Day 3", 3, 25.0), ("O.S", "Day 20", 20, -20.0),
                                           ("I.U", "Day 60", 60, 10.0))])
    inp = EM.DateInputs("2026-12-10", firm, snap, lcr, nsfr, stwf, ilst, {"lcr_projected_min": 0.99, "nsfr_projected_min": 1.2,
                                                                          "surplus_projected_min_usd": -1.0, "surplus_projected_min_pct": -0.01}, lad)
    M, C = EM.compute_date_metrics(inp, {"ewi19_exclude_non_maturity_deposits": True, "fx_significance": 0.05})
    return M, C, tnco


HQ = 160.0


def expected(tnco):
    """Helper: the indicator values expected for the hand-built snapshot, given its TNCO."""
    fund = 320.0  # O.W 100 + O.S 100 + non-retail O.D 120
    return {
        ("EWI-01", "lcr"): HQ / tnco, ("EWI-01", "lcr_projected_min"): 0.99, ("EWI-02", "lcr"): HQ / tnco,
        ("EWI-03", "nsfr"): 400.0 / (0.85 * (300.0 + 20.0)), ("EWI-04", "nsfr"): 400.0 / (0.85 * 320.0),
        ("EWI-05", "surplus_usd"): HQ - tnco, ("EWI-05", "surplus_pct"): (HQ - tnco) / tnco,
        ("EWI-06", "l1_share"): 120.0 / 160.0, ("EWI-06", "l2_cap_use"): 40.0 / (0.6667 * 120.0), ("EWI-06", "l2b_cap_use"): 10.0 / (0.1765 * 150.0),
        ("EWI-06", "max_non_l1_class_share"): 30.0 / 160.0,
        ("EWI-07", "ula_coverage"): 90.0 / 80.0, ("EWI-07", "buffer_surplus_usd"): 10.0,
        ("EWI-08", "enc_ratio"): 25.0 / 125.0,
        ("EWI-09", "balance"): 50.0 + 30.0,
        ("EWI-10", "uninsured_balance"): 130.0, ("EWI-10", "uninsured_share"): 130.0 / 200.0,
        ("EWI-11", "balance"): 100.0, ("EWI-11", "cp_balance|Non-Financial Corporate"): 80.0, ("EWI-11", "cp_balance|Pension Fund"): 20.0,
        ("EWI-12", "balance"): 20.0, ("EWI-12", "share"): 0.1,
        ("EWI-13", "trigger_ratio"): 80.0 / HQ,
        ("EWI-14", "wstwf"): 60_000.0, ("EWI-14", "proxy_ratio"): 60_000.0 / 75_000.0,
        ("EWI-15", "hhi"): (180 / fund) ** 2 + (20 / fund) ** 2 + (100 / fund) ** 2 + (20 / fund) ** 2, ("EWI-15", "top1_share"): 140.0 / fund,
        ("EWI-15", "secured_share"): 100.0 / fund,
        ("EWI-16", "m30_share"): 110.0 / 200.0, ("EWI-16", "m7_usd"): 60.0,
        ("EWI-17", "wam_days"): (60.0 * 5 + 40.0 * 2555) / 100.0,
        ("EWI-18", "nonhqla_share"): 20.0 / 50.0, ("EWI-18", "os30_balance"): 50.0,
        ("EWI-19", "gap_on_usd"): 0.0, ("EWI-19", "gap_7d_usd"): -35.0, ("EWI-19", "gap_30d_usd"): -55.0, ("EWI-19", "max_gap_ratio"): 55.0 / HQ,
        ("EWI-20", "min_survival_days"): 42.0, ("EWI-20", "survival_days_IDIOSYNCRATIC"): 98.0, ("EWI-20", "survival_scenario_surplus"): 10.0,
        ("EWI-21", "peak_ratio"): 10.0 / HQ,
        ("EWI-22", "n_significant_currencies"): 0.0, ("EWI-22", "fx_coverage|USD"): (160.0 + 60.0) / 200.0,
        ("EWI-23", "netcall_ratio"): 30.0 / HQ, ("EWI-23", "contingent_collateral_ratio"): 55.0 / HQ, ("EWI-23", "disputes_ratio"): 5.0 / HQ,
        ("EWI-23", "vm_net_posted_usd"): 10.0 + 6.0 - 4.0,
        ("EWI-24", "undrawn"): 400.0, ("EWI-24", "cp_undrawn|Non-Financial Corporate"): 300.0,
        ("EWI-25", "reserves"): 40.0, ("EWI-25", "wires_paid_usd"): 70.0, ("EWI-25", "trapped_share"): 0.3,
    }


def test_every_catalogue_indicator_on_hand_built_inputs(hand):
    """Proves that all 25 catalogue indicators equal the values worked out by hand for a small book."""
    M, C, tnco = hand
    exp = expected(tnco)
    assert {k[0] for k in exp} == {f"EWI-{i:02d}" for i in range(1, 26)}
    bad = {k: (M.get(k), v) for k, v in exp.items() if M.get(k) is None or abs(M[k] - v) > 1e-9 * max(1.0, abs(v))}
    assert not bad
    assert ("EWI-22", "min_fx_coverage") not in M  # no significant foreign currency (D-102)


def test_components_reproduce_every_base_metric(hand):
    """Proves that each indicator's components add up to its metric exactly."""
    M, C, _ = hand
    assert EM.check_components(M, C) == []
    assert set(C) >= {f"EWI-{i:02d}" for i in range(1, 26)} - {"EWI-22"}


def test_trend_metrics_on_hand_built_history():
    """Proves the trend metrics on a hand-built history: 1- and 5-day LCR changes, the 5-day draw rate (1 - 950 / 1000) and the doubling and disputes rules."""
    idx = [f"2026-01-{d:02d}" for d in range(1, 31)]
    lcr = np.linspace(1.20, 1.10, 30)
    lcr[-1] = 1.02
    W = pd.DataFrame({col("EWI-01", "lcr"): lcr, col("EWI-02", "lcr"): lcr, col("EWI-24", "undrawn"): np.r_[np.full(25, 1000.0), [990, 980, 970, 960, 950]],
                      col("EWI-21", "peak_ratio"): np.r_[np.full(25, 0.002), np.full(5, 0.005)],
                      col("EWI-23", "disputes_usd"): np.r_[np.full(26, 1.0), [2.0, 3.0, 4.0, 5.0]], col("EWI-23", "disputes_ratio"): np.full(30, 0.0005)}, index=idx)
    D = TR.derive(W, {"peak_doubling_min_ratio": 0.01, "disputes_materiality_ratio": 0.001})
    assert D[col("EWI-02", "dlcr_1d")].iloc[-1] == pytest.approx(1.02 - lcr[-2])
    assert D[col("EWI-02", "dlcr_5d")].iloc[-1] == pytest.approx(1.02 - lcr[-6])
    assert D[col("EWI-24", "draw_rate_5d")].iloc[-1] == pytest.approx(1 - 950.0 / 1000.0)
    # doubling below the 1% materiality floor does not count; disputes rising below 0.1% of HQLA does not count
    assert D[col("EWI-21", "doubling_5d")].iloc[-1] == 0.0
    assert D[col("EWI-23", "disputes_rising_days")].iloc[-1] == 0.0
    D2 = TR.derive(W, {"peak_doubling_min_ratio": 0.0, "disputes_materiality_ratio": 0.0})
    assert D2[col("EWI-21", "doubling_5d")].iloc[-1] == 1.0
    assert D2[col("EWI-23", "disputes_rising_days")].iloc[-1] == 4.0


@pytest.fixture(scope="module")
def ts():
    """Fixture: the threshold set from config/thresholds.yaml."""
    return TH.load()


def _row(**kv):
    """Helper: one wide-table row, with ``indicator__metric`` keys turned into column names."""
    return {col(*k.split("__")): v for k, v in kv.items()}


def test_threshold_set_is_versioned_hashed_and_labelled(ts):
    """Proves that the threshold file has a version, a 64-character SHA-256 hash and the UNCALIBRATED label."""
    assert ts.version and len(ts.sha256) == 64
    assert "UNCALIBRATED" in ts.data["calibration_status"]
    lcr_rules = {r.rule_id: (r.status, r.value) for r in ts.for_indicator("EWI-01")}
    assert lcr_rules["EWI-01.R1"] == ("RED", 1.05) and lcr_rules["EWI-01.B1"][1] == 1.0


@pytest.mark.parametrize("lcr,proj,subject,status", [
    (1.20, 1.20, 1.0, "GREEN"), (1.08, 1.08, 1.0, "AMBER"), (1.04, 1.04, 1.0, "RED"), (0.99, 0.99, 1.0, "BREACH"),
    (1.08, 0.98, 1.0, "BREACH"),  # projected breach
    (0.99, 0.99, 0.0, "RED"),  # firm not subject: internal LCR-equivalent, RED not BREACH
])
def test_lcr_status_levels_and_breach(ts, lcr, proj, subject, status):
    """Proves the LCR status for each level (GREEN to BREACH), including RED instead of BREACH for a firm not subject to the LCR."""
    r = ST.evaluate_indicator(ts, "EWI-01", {col("EWI-01", "lcr"): lcr, col("EWI-01", "lcr_projected_min"): proj, col("EWI-01", "lcr_subject"): subject})
    assert r["status"] == status
    if status == "RED" and subject == 0.0:
        assert "not subject" in r["notes"]


def test_nsfr_breach_and_missing_history(ts):
    """Proves that NSFR 99.5% for a subject firm is BREACH and that an indicator with no history is N/A, not GREEN."""
    assert ST.evaluate_indicator(ts, "EWI-03", {col("EWI-03", "nsfr"): 0.995, col("EWI-03", "nsfr_subject"): 1.0})["status"] == "BREACH"
    assert ST.evaluate_indicator(ts, "EWI-02", {})["status"] == TH.NOT_AVAILABLE


def test_manual_market_inputs_absent_are_not_provided_never_green(ts):
    """Proves that missing manual market inputs show NOT_PROVIDED, never GREEN."""
    for ind in ("EWI-X1", "EWI-X2", "EWI-X3", "EWI-X4"):
        r = ST.evaluate_indicator(ts, ind, {})
        assert r["status"] == TH.NOT_PROVIDED and r["source"] == "manual input"
    assert ST.evaluate_indicator(ts, "EWI-X1", {col("EWI-X1", "cds_5y_bp"): 300.0})["status"] == "RED"
    assert ST.evaluate_indicator(ts, "EWI-X1", {col("EWI-X1", "cds_5y_bp"): 100.0})["status"] == "GREEN"


def test_overall_state_tiers_and_no_cfp_declaration():
    """Proves the overall state and tier rules (including 3 ambers in one category = RED) and that no CFP stage is ever declared."""
    def st(d, rows):
        """Helper: a status table for one date from (indicator, status, category) rows."""
        return pd.DataFrame([{"date": d, "indicator_id": i, "status": s, "main_category": c} for i, s, c in rows])
    s = pd.concat([st("d1", [("A", "GREEN", "x")]), st("d2", [("A", "AMBER", "x"), ("B", "AMBER", "y")]),
                   st("d3", [("A", "AMBER", "x"), ("B", "AMBER", "x"), ("C", "AMBER", "x")]), st("d4", [("A", "RED", "x")]),
                   st("d5", [("A", "BREACH", "x"), ("B", "RED", "y")]), st("d6", [("A", "GREEN", "x"), ("X", TH.NOT_PROVIDED, "m")])])
    o = ST.overall(s).set_index("date")
    assert list(o["overall_state"]) == ["GREEN", "AMBER", "RED", "RED", "BREACH", "GREEN"]
    assert list(o["escalation_tier"]) == [0, 1, 2, 2, 3, 0]
    assert o["cfp_stage_declared"].isna().all()
    assert "X" in o.loc["d6", "not_green_not_computed"]


def _comp(rows):
    """Helper: a components table from (side, table, product, counterparty, value) rows."""
    return pd.DataFrame([{"side": s, "table": t, "product": p, "counterparty": c, "currency": "USD", "maturity_bucket": "Open", "detail": "-", "value": v}
                         for s, t, p, c, v in rows])


def _sums_by_dim(a):
    """Helper: total contribution per attribution dimension."""
    return a.groupby("dimension")["contribution"].sum()


def test_attribution_additive_sums_to_change():
    """Proves that an additive attribution sums to the change: retail -10 and bank -5 give the total -15."""
    prev = _comp([("S", "O.D", "O.D.1", "Retail", 100.0), ("S", "O.D", "O.D.4", "Bank", 50.0)])
    cur = _comp([("S", "O.D", "O.D.1", "Retail", 90.0), ("S", "O.D", "O.D.4", "Bank", 45.0)])
    a = ATT.attribute("EWI-09", ATT.aggregate(cur), ATT.aggregate(prev), "t", "t-1", 1)
    assert set(a["dimension"]) == set(EM.DIMS)
    assert _sums_by_dim(a).tolist() == pytest.approx([-15.0] * len(EM.DIMS))
    p = a[a["dimension"] == "product"].set_index("group")["contribution"]
    assert p["O.D.1"] == pytest.approx(-10.0) and p["O.D.4"] == pytest.approx(-5.0) and p["(residual)"] == pytest.approx(0.0)
    c = a[a["dimension"] == "counterparty"].set_index("group")["contribution"]
    assert c["Retail"] == pytest.approx(-10.0) and c["Bank"] == pytest.approx(-5.0)


def test_attribution_ratio_has_explicit_residual_and_sums_exactly():
    """Proves that a ratio attribution has an explicit residual row and contributions plus residual equal the change."""
    prev = _comp([("N", "I.A", "I.A.1", "-", 120.0), ("D", "O.D", "O.D.1", "Retail", 100.0)])
    cur = _comp([("N", "I.A", "I.A.1", "-", 100.0), ("D", "O.D", "O.D.1", "Retail", 110.0)])
    a = ATT.attribute("EWI-01", ATT.aggregate(cur), ATT.aggregate(prev), "t", "t-1", 1)
    change = 100.0 / 110.0 - 120.0 / 100.0
    assert _sums_by_dim(a).tolist() == pytest.approx([change] * len(EM.DIMS), abs=1e-12)
    c = a[a["dimension"] == "product"].set_index("group")["contribution"]
    # first-order terms dN/D0 and -N0 dD / D0^2; the second-order remainder is the explicit residual
    assert c["I.A.1"] == pytest.approx(-20.0 / 100.0) and c["O.D.1"] == pytest.approx(-120.0 * 10.0 / 100.0 ** 2)
    assert c["(residual)"] == pytest.approx(change - (-0.2 - 0.12), abs=1e-12) and abs(c["(residual)"]) > 1e-4


def test_stress_timeline_green_amber_red_in_order(ews_history):
    """Proves on the generated history that the firm is mostly GREEN before the stress, not RED on its first day, and RED or worse at the end."""
    res, out = ews_history
    ov = res.overall.set_index("date")
    start = res.stress_start
    pre, stress = ov[ov.index < start], ov[ov.index >= start]
    # EWI-14 (daily wSTWF near the $75bn category threshold) is a structural, not a
    # stress, signal: since D-153 (register Q-011) the 180 - 270 Days bucket takes the
    # higher FR Y-15 column C weight, and on the short test history the daily wSTWF
    # sits at 95-97% of $75bn on its first days. Days whose only non-GREEN indicator
    # is EWI-14 therefore count as calm here.
    st = res.status[res.status["date"] < start]
    other = st[(st["indicator_id"] != "EWI-14") & st["status"].isin(["AMBER", "RED", "BREACH"])]
    calm = (pre["overall_state"] == "GREEN") | ~pre.index.astype(str).isin(set(other["date"].astype(str)))
    assert calm.mean() >= 0.8
    assert stress["overall_state"].iloc[-1] in ("RED", "BREACH")
    sev = stress["overall_state"].map({"GREEN": 0, "AMBER": 1, "RED": 2, "BREACH": 3})
    assert sev.iloc[-5:].min() >= 2 and sev.iloc[0] <= 1  # not red on the first stress day, red at the end
    pos = list(range(len(sev)))
    first_amber = next(i for i in pos if sev.iloc[i] >= 1)
    first_red = next(i for i in pos if sev.iloc[i] >= 2)
    assert first_amber < first_red  # green -> amber -> red
    tl = res.timeline()
    lcr = tl[(tl["indicator_id"] == "EWI-01") & (tl["window"] != "full history")].iloc[0]
    assert lcr["first_amber"] <= lcr["first_red"]
    for f in ("ews_status.csv", "ews_overall.csv", "ews_attribution.csv", "ews_timeline.csv", "ews_thresholds.csv", "ews_metrics.csv", "ews_run.json"):
        assert (out / f).exists()


def test_attribution_of_history_sums_to_change(ews_history):
    """Proves that every attribution in the generated history adds up to its change."""
    res, _ = ews_history
    A = res.attribution
    assert len(A)
    for (d, ind, lag, dim), g in A.groupby(["date", "indicator_id", "lag", "dimension"]):
        total = g["total_change"].iloc[0]
        assert g["contribution"].sum() == pytest.approx(total, abs=1e-6 * max(1.0, abs(total))), (d, ind, lag, dim)
        assert (g["group"] == "(residual)").sum() == 1


def test_breaches_write_audit_events(ews_history, tmp_path):
    """Proves that RED and BREACH statuses are written to the audit log as THRESHOLD_BREACH records."""
    from liquidity_ews.controls.audit import AuditLog
    from liquidity_ews.ews import run as R

    res, _ = ews_history
    a = AuditLog(tmp_path)
    rec = R.log_run(res, a)
    n_red = int(res.status["status"].isin(["RED", "BREACH"]).sum())
    assert rec["n_breach_records"] == n_red
    recs = a.records()
    assert sum(r["event_type"] == "THRESHOLD_BREACH" for r in recs) == n_red
    assert any(r["event_type"] == "ASSUMPTION_REGISTERED" and r["details"]["kind"] == "ews_thresholds" for r in recs)
    assert a.verify_chain().ok


def test_buffer_shortfall_is_breach_only_on_approved_parameters(ts):
    """Proves that a Reg YY buffer shortfall is a BREACH on approved ILST parameters and RED for assessment on DRAFT ones (D-142, register Q-061)."""
    # Buffer 90 against a need of 100: coverage 0.90 < 1.00.
    draft = ST.evaluate_indicator(ts, "EWI-07", {col("EWI-07", "ula_coverage"): 0.90, col("EWI-07", "ilst_parameters_approved"): 0.0})
    assert draft["status"] == "RED" and "D-142" in draft["notes"]
    approved = ST.evaluate_indicator(ts, "EWI-07", {col("EWI-07", "ula_coverage"): 0.90, col("EWI-07", "ilst_parameters_approved"): 1.0})
    assert approved["status"] == "BREACH" and "EWI-07.B1" in approved["rules_fired"]
    # Coverage 1.05 (buffer 105, need 100) is only AMBER either way.
    assert ST.evaluate_indicator(ts, "EWI-07", {col("EWI-07", "ula_coverage"): 1.05, col("EWI-07", "ilst_parameters_approved"): 1.0})["status"] == "AMBER"


def test_breach_types_split_actual_and_projected(ts):
    """Proves that an actual LCR below 100% is ACTUAL_BREACH and a projection-only breach is PROJECTED_BREACH without 249.40 wording (D-143, register Q-062)."""
    actual = ST.evaluate_indicator(ts, "EWI-01", {col("EWI-01", "lcr"): 0.99, col("EWI-01", "lcr_projected_min"): 0.98, col("EWI-01", "lcr_subject"): 1.0})
    assert actual["status"] == "BREACH" and actual["breach_type"] == ST.ACTUAL_BREACH
    # LCR 1.02 today but projected 0.97 within 30 days (BAU roll-forward): projected only.
    proj = ST.evaluate_indicator(ts, "EWI-01", {col("EWI-01", "lcr"): 1.02, col("EWI-01", "lcr_projected_min"): 0.97, col("EWI-01", "lcr_subject"): 1.0})
    assert proj["status"] == "BREACH" and proj["breach_type"] == ST.PROJECTED_BREACH
    assert "no 249.40(a) notification" in ST.BREACH_NOTIFY[ST.PROJECTED_BREACH] and "249.40" not in ST.BREACH_NOTIFY[ST.PROJECTED_BREACH_STRESS]
    # Overall: a date whose only breach is projected carries the projected notify text.
    st = pd.DataFrame([{"date": "d1", "indicator_id": "EWI-01", "status": "BREACH", "breach_type": ST.PROJECTED_BREACH, "main_category": "Regulatory ratio"}])
    ov = ST.overall(st).iloc[0]
    assert ov["breach_type"] == ST.PROJECTED_BREACH and ov["notify"] == ST.BREACH_NOTIFY[ST.PROJECTED_BREACH]


def test_three_consecutive_actual_lcr_breaches_flag_the_plan_rule(ts):
    """Proves that the third consecutive business day of actual LCR below 100% notes the 249.40(b)(2) plan, and a day at 100.08% breaks the run (D-143)."""
    # LCR 0.99, 1.0008, 0.9996, 0.98, 0.97: the run restarts after the 100.08% day, so only the last date is day 3.
    lcr = [0.99, 1.0008, 0.9996, 0.98, 0.97]
    W = pd.DataFrame({col("EWI-01", "lcr"): lcr, col("EWI-01", "lcr_subject"): [1.0] * 5}, index=[f"2026-12-0{i}" for i in range(1, 6)])
    out = ST.evaluate(W, ts)
    e = out[out["indicator_id"] == "EWI-01"].set_index("date")
    assert e["consecutive_actual_breach_days"].tolist() == [1, 0, 1, 2, 3]
    assert "249.40(b)(2)" in e.loc["2026-12-05", "notes"] and "249.40(b)(2)" not in e.loc["2026-12-04", "notes"]
