"""Forecast layer (spec 04 B.2): ladder, assumptions, projection, deposit baseline, backtest.

Why it matters to a reviewer:
    The forecast layer must start from the actual position (day 0 = today's LCR),
    keep contractual and behavioural flows apart, apply the configured assumptions
    and backtest its deposit forecasts honestly. These tests check each of those
    properties on small inputs with expected values worked out in the test.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from liquidity_ews import history, lcr, storage
from liquidity_ews.forecast import assumptions as A, backtest, baseline, ladder, projection
from helpers import frame


def _snap(**tables: list[dict]) -> dict:
    """Helper: a snapshot from row lists keyed by table name (``O_D`` for O.D), in USD and non-internal."""
    return {t.replace("_", "."): frame(t.replace("_", "."), [{"currency": "USD", "internal": "N", **r} for r in rows]) for t, rows in tables.items()}


LADDER_SNAP = dict(
    O_D=[{"product": "O.D.6", "counterparty": "Bank", "maturity_amount": 300.0, "maturity_bucket": "Open", "insured": "Uninsured", "trigger": "N"},
         {"product": "O.D.6", "counterparty": "Bank", "maturity_amount": 100.0, "maturity_bucket": "Day 5", "insured": "Uninsured", "trigger": "N"}],
    I_U=[{"product": "I.U.1", "counterparty": "Bank", "maturity_amount": 70.0, "maturity_bucket": "61 - 67 Days", "risk_weight": 1.0},
         {"product": "I.U.6", "counterparty": "Non-Financial Corporate", "maturity_amount": 500.0, "maturity_bucket": ">5 Yr", "risk_weight": 1.0},
         {"product": "I.U.1", "counterparty": "Bank", "maturity_amount": 40.0, "maturity_bucket": "Day 3", "forward_start_amount": 40.0,
          "forward_start_bucket": "Day 2", "risk_weight": 1.0}],
    O_O=[{"product": "O.O.4", "counterparty": "Non-Financial Corporate", "maturity_amount": 1000.0, "maturity_bucket": "Open"}],
)


# ------------------------------------------------------------------ contractual ladder
def test_contractual_ladder_placement_and_totals() -> None:
    """Proves that the contractual ladder puts each flow on the right day (Open = day 0) and keeps totals."""
    L = ladder.build_ladder(_snap(**LADDER_SNAP), horizon=90)
    lad = L["ladder"].set_index("day")
    assert lad.loc[0, "contractual_outflows"] == pytest.approx(300.0)  # Open = day 0
    assert lad.loc[5, "contractual_outflows"] == pytest.approx(100.0)
    assert lad.loc[2, "contractual_inflows"] == pytest.approx(40.0)  # forward start placed in its Forward Start Bucket
    for d in range(61, 68):
        assert lad.loc[d, "contractual_inflows"] == pytest.approx(10.0) and lad.loc[d, "has_spread"]  # 70 spread over 7 days, flagged
    assert lad.loc[91, "contractual_inflows"] == pytest.approx(500.0)  # beyond the horizon
    assert not lad.loc[5, "has_spread"]
    np.testing.assert_allclose(lad["contractual_cumulative"], (lad["contractual_inflows"] - lad["contractual_outflows"]).cumsum())
    # the ladder sums to the table totals (commitments are contingent: excluded and listed)
    rec = L["ladder_reconciliation"]
    assert rec["difference"].abs().max() < 1e-9
    assert L["ladder_excluded"]["product"].tolist() == ["O.O.4"]
    s = L["ladder_summary"].set_index("horizon")
    assert list(s.index) == ["O/N", "7d", "30d", "90d"]
    assert s.loc["7d", "cumulative_gap"] == pytest.approx(40.0 - 300.0 - 100.0)
    assert s.loc["90d", "cumulative_gap"] == pytest.approx(40.0 + 70.0 - 400.0) and s.loc["90d", "includes_spread"]
    assert s.loc["30d", "includes_spread"] == False  # noqa: E712


def test_ladder_horizon_up_to_one_year() -> None:
    """Proves that range buckets up to one year are spread over their days and stay within the horizon."""
    snap = _snap(**LADDER_SNAP)
    snap["I.U"] = frame("I.U", [{"product": "I.U.1", "counterparty": "Bank", "maturity_amount": 91.0, "maturity_bucket": "180 - 270 Days",
                                  "risk_weight": 1.0, "currency": "USD", "internal": "N"}])
    L = ladder.build_ladder(snap, horizon=365)
    lad = L["ladder"].set_index("day")
    assert lad.index.max() == 366 and lad.loc[366, "label"] == ">365"
    assert lad.loc[180:270, "contractual_inflows"].sum() == pytest.approx(91.0)
    assert list(L["ladder_summary"]["horizon"]) == ["O/N", "7d", "30d", "90d", "180d", "365d"]
    with pytest.raises(ValueError):
        ladder.build_ladder(snap, horizon=366)


def test_behavioural_component_is_separate_and_conserves_amounts() -> None:
    """Proves that behavioural flows are a separate component and never create or lose amounts."""
    snap = _snap(**LADDER_SNAP)
    params = pd.DataFrame([
        {"table": "O.D", "record_id": "O.D-T001", "behaviour": "flow", "v30": 0.30, "v90": 0.60},   # open: run-off curve
        {"table": "O.D", "record_id": "O.D-T002", "behaviour": "flow", "v30": 0.50, "v90": 0.50},   # term day 5: 50% non-rolled by day 30
        {"table": "I.U", "record_id": "I.U-T001", "behaviour": "static", "v30": 0.0, "v90": 0.0},
        {"table": "I.U", "record_id": "I.U-T002", "behaviour": "flow", "v30": 0.0, "v90": 0.0},
        {"table": "I.U", "record_id": "I.U-T003", "behaviour": "flow", "v30": 1.0, "v90": 1.0},
        {"table": "O.O", "record_id": "O.O-T001", "behaviour": "commitment", "v30": 0.10, "v90": 0.15},
    ])
    L = ladder.build_ladder(snap, horizon=90, params=params, scenario="TEST")
    d = L["ladder_detail"]
    con, beh = d[d["component"] == "contractual"], d[d["component"] == "behavioural_adjustment"]
    assert set(beh["adjustment_type"]) == {"demand_reversal", "open_runoff", "rollover", "commitment_draw"}
    # open deposit: behavioural flows = 300 x curve; cumulative 30% by day 30, 60% by day 90, 40% beyond
    od1 = d[d["record_id"] == "O.D-T001"]
    tot = od1.groupby("day")["amount_usd"].sum()
    assert tot.loc[0] == pytest.approx(0.0)
    assert tot.loc[1:30].sum() == pytest.approx(0.30 * 300) and tot.loc[1:90].sum() == pytest.approx(0.60 * 300)
    assert tot.loc[91] == pytest.approx(0.40 * 300)
    # term deposit maturing day 5: non-rolled share leaves at 5, 10, ... following N(kT)
    od2 = d[d["record_id"] == "O.D-T002"].groupby("day")["amount_usd"].sum()
    assert od2.loc[5] == pytest.approx(100 * 0.5 * 5 / 30)
    assert od2.loc[1:30].sum() == pytest.approx(100 * 0.5)
    # commitment: drawn 10% within 30 days (outflow), contractual component untouched
    oo = beh[beh["record_id"] == "O.O-T001"]
    assert oo["amount_usd"].sum() == pytest.approx(0.15 * 1000) and oo[oo["day"] <= 30]["amount_usd"].sum() == pytest.approx(0.10 * 1000)
    # conservation: per record, behavioural total (incl. >horizon) = contractual total, except commitments
    tc = con.groupby("record_id")["amount_usd"].sum()
    tb = d.groupby("record_id")["amount_usd"].sum()
    for rid in tc.index:
        assert tb.loc[rid] == pytest.approx(tc.loc[rid])
    lad = L["ladder"]
    np.testing.assert_allclose(lad["behavioural_inflows"], lad["contractual_inflows"] + lad["behavioural_adj_inflows"])
    np.testing.assert_allclose(lad["contractual_inflows"], L["ladder"]["inflows"])  # contractual view unchanged
    assert L["ladder_summary"]["scenario"].eq("TEST").all()


# ------------------------------------------------------------------ assumptions table
def test_assumptions_table_validates() -> None:
    """Proves that the shipped behavioural assumptions table loads and contains the BAU and REG_STRESS scenarios."""
    s = A.load_settings()
    t = A.load_assumptions(s)
    assert set(A.scenarios(t)) >= {"BAU", "REG_STRESS"}
    assert (t["version"] == s.raw["assumptions_version"]).all()
    io4 = t[t["product"].str.split("|").map(lambda p: "I.O.4" in p)]
    assert len(io4) == len(A.scenarios(t)) and (io4["draw_30d"] == 0).all()  # 12 CFR 252.35(a)(5)(iii)
    bad = t.copy()
    bad.loc[io4.index[0], "draw_30d"] = 0.1
    bad.loc[io4.index[0], "draw_90d"] = 0.1
    with pytest.raises(A.AssumptionError, match="252.35"):
        A.validate(bad, s.raw["assumptions_version"])
    with pytest.raises(A.AssumptionError, match="version"):
        A.validate(t, "other-version")


def test_assumption_matching_specificity_and_errors() -> None:
    """Proves that the most specific matching assumption row wins and that ambiguous or missing matches are errors."""
    t = A.load_assumptions()
    recs = pd.DataFrame([
        {"table": "O.D", "record_id": "a", "product": "O.D.1", "counterparty": "Retail", "insured": "FDIC", "collateral_class": None},
        {"table": "O.D", "record_id": "b", "product": "O.D.6", "counterparty": "Bank", "insured": "Uninsured", "collateral_class": None},
        {"table": "O.S", "record_id": "c", "product": "O.S.1", "counterparty": "Bank", "insured": None, "collateral_class": "G-2-Q"},
    ])
    m = A.match(recs, t, "REG_STRESS").set_index("record_id")
    assert m.loc["a", "a_cite"] == "§249.32(a)(1)" and m.loc["b", "a_cite"] == "§249.32(h)(2)"
    assert m.loc["c", "a_collateral"] == "L2A"
    with pytest.raises(A.AssumptionError, match="no assumption rows"):
        A.match(recs, t, "NO_SUCH_SCENARIO")
    np.testing.assert_allclose(A.curve(np.array([0, 15, 30, 60, 90, 200]), 0.3, 0.6), [0, 0.15, 0.3, 0.45, 0.6, 0.6])


# ------------------------------------------------------------------ projection (re-uses the LCR / NSFR engines)
@pytest.fixture(scope="module")
def as_of_inputs(generated, firm):
    """Fixture: the last test date's snapshot, firm configuration, LCR result and date."""
    out, _ = generated
    d = storage.list_dates(out)[-1]
    snap = storage.read_snapshot(out, d)
    f = history.firm_for_date(firm, d)
    return snap, f, lcr.compute_lcr(snap, f), d


@pytest.fixture(scope="module")
def projections(as_of_inputs):
    """Fixture: 10-day BAU and REG_STRESS projections from the last test date."""
    snap, f, base, d = as_of_inputs
    s = A.load_settings()
    t = A.load_assumptions(s)
    return {sc: projection.run_projection(snap, f, sc, s, t, horizon=10, base_lcr=base, workers=1) for sc in ("BAU", "REG_STRESS")}


def test_projection_day0_equals_actual(as_of_inputs, projections) -> None:
    """Proves that every projection starts at today's actual LCR, HQLA and TNCO on day 0."""
    base = as_of_inputs[2]
    for pr in projections.values():
        p0 = pr.path.set_index("day").loc[0]
        assert p0["lcr"] == pytest.approx(base.ratio, rel=1e-9)
        assert p0["hqla"] == pytest.approx(base.hqla["hqla"], rel=1e-9) and p0["tnco"] == pytest.approx(base.tnco, rel=1e-9)


def test_projection_bau_flat_and_stress_deteriorates(as_of_inputs, projections) -> None:
    """Proves that the BAU projection stays flat (within 0.5 point) and the stress projection deteriorates."""
    base = as_of_inputs[2]
    bau = projections["BAU"].path
    assert (bau["lcr"] - base.ratio).abs().max() < 0.005  # flat balance sheet: stays at the actual ratio
    st = projections["REG_STRESS"].path.set_index("day")
    assert st.loc[10, "lcr"] < st.loc[0, "lcr"] - 0.05  # regulatory-rate run-off visibly erodes the ratio
    assert st.loc[10, "cum_cash_usd"] < 0
    summ = projections["REG_STRESS"].summary
    assert summ.empty or summ["min_lcr"].iloc[0] <= st["lcr"].min() + 1e-12
    n = projections["REG_STRESS"].nsfr_path.set_index("day")
    assert {0, 7, 10} <= set(n.index)  # weekly NSFR plus the horizon
    assert n.loc[0, "nsfr"] == pytest.approx(projections["BAU"].nsfr_path.set_index("day").loc[0, "nsfr"])


def test_projection_cash_equals_behavioural_ladder(as_of_inputs, projections) -> None:
    """Proves that the projected cash movement equals the behavioural ladder's flows."""
    snap, f, base, _ = as_of_inputs
    s = A.load_settings()
    params = ladder.behavioural_parameters(snap, f, "REG_STRESS", s, A.load_assumptions(s), base)
    L = ladder.build_ladder(snap, f, horizon=90, params=params, scenario="REG_STRESS")
    d = L["ladder_detail"]
    beh = params.set_index(["table", "record_id"]).reindex(list(zip(d["table"], d["record_id"])))["behaviour"].to_numpy()
    sel = (beh != "static") & ~d["forward_start"].astype(bool).to_numpy()
    path = projections["REG_STRESS"].path.set_index("day")
    for day in (1, 5, 10):
        assert d[sel & (d["day"] <= day).to_numpy()]["signed_usd"].sum() == pytest.approx(path.loc[day, "cum_cash_usd"], rel=1e-9, abs=1e-6)


def test_projection_summary_logic() -> None:
    """Proves the projection summary: LCR falling 1 point a day from 120.5% has minimum 90.5% on day 30, first below target day 11, below 100% day 21."""
    path = pd.DataFrame({"scenario": "X", "day": range(0, 31), "date": [f"d{i}" for i in range(31)],
                         "lcr": [1.205 - 0.01 * i for i in range(31)], "shortfall_usd": 0.0})
    npath = pd.DataFrame({"day": [0, 7, 14, 21, 28, 30], "nsfr": [1.1, 1.08, 1.06, 1.04, 1.02, 1.01]})
    s = projection.summarise(path, npath, 1.10, 1.05).iloc[0]
    assert s["min_lcr"] == pytest.approx(0.905) and s["day_of_min"] == 30
    assert s["first_day_below_target"] == 11 and s["first_day_below_100pct"] == 21
    assert s["nsfr_end"] == pytest.approx(1.01) and s["first_day_nsfr_below_target"] == 21


# ------------------------------------------------------------------ deposit baseline
def _panel(values: dict[str, np.ndarray]) -> pd.DataFrame:
    """Helper: a date-indexed table of business days starting 2025-01-06 from equal-length series."""
    n = len(next(iter(values.values())))
    idx = [d.date().isoformat() for d in pd.bdate_range("2025-01-06", periods=n)]
    return pd.DataFrame(values, index=pd.Index(idx, name="date"))


def test_baseline_constant_and_trend() -> None:
    """Proves that the deposit baseline forecasts a flat series flat and follows a steady trend."""
    n = 120
    trend = 100.0 * np.exp(0.001 * np.arange(n))
    b = baseline.run_baseline(_panel({"flat": np.full(n, 50.0), "trend": trend}), horizons=(1, 5))
    f = b["baseline_forecasts"]
    last = f[f["origin_date"] == f["origin_date"].max()].set_index(["segment", "horizon"])
    assert last.loc[("flat", 5), "point"] == pytest.approx(50.0)
    assert last.loc[("flat", 5), "lower"] == pytest.approx(50.0) and last.loc[("flat", 5), "upper"] == pytest.approx(50.0)
    # seasonal median of the last 4 same-weekday observations + EWMA drift carried to the target date
    t = n - 1
    y = np.log(trend)
    for h in (1, 5):
        wd = (t + h) % 5
        idx = [i for i in range(t + 1) if i % 5 == wd][-4:]
        exp = np.exp(np.median(y[idx]) + 0.001 * (t + h - np.mean(idx)))
        assert last.loc[("trend", h), "point"] == pytest.approx(exp, rel=1e-9)
    early = f[(f["origin_date"] == f["origin_date"].min())]
    assert (early["method"] == "fallback_assumptions_insufficient_history").all()


def test_baseline_two_day_flag() -> None:
    """Proves that a band breach flag needs two consecutive days below the lower band."""
    rng = np.random.default_rng(3)
    n = 140
    v = 1000.0 * np.exp(rng.normal(0, 0.002, n))
    v[-2], v[-1] = v[-3] * 0.9, v[-3] * 0.75  # accelerating outflow on the last two days
    b = baseline.run_baseline(_panel({"seg": v}), horizons=(1,))
    mon = b["baseline_monitor"].set_index("date")
    assert mon["breach_low"].iloc[-1] and mon["breach_low"].iloc[-2]
    assert mon["flag"].iloc[-1] and not mon["flag"].iloc[-2]  # flagged on the second consecutive day only
    assert mon["flag"].iloc[:-1].sum() <= 1


# ------------------------------------------------------------------ backtest
def test_kupiec() -> None:
    """Proves the Kupiec test: 5 misses in 100 at 5% gives LR 0 and p 1; 10 misses give the hand-computed LR and p-value."""
    lr, p = backtest.kupiec(100, 5, 0.05)
    assert lr == pytest.approx(0.0, abs=1e-12) and p == pytest.approx(1.0)
    lr, p = backtest.kupiec(100, 10, 0.05)
    exp = -2 * (90 * math.log(0.95) + 10 * math.log(0.05)) + 2 * (90 * math.log(0.9) + 10 * math.log(0.1))
    assert lr == pytest.approx(exp) and p == pytest.approx(math.erfc(math.sqrt(exp / 2)))
    assert p < 0.05


def test_metrics_and_vintage_store(tmp_path) -> None:
    """Proves the backtest metrics on four hand-made forecasts (MAPE, bias, coverage, exceedances)."""
    v = pd.DataFrame({"origin_date": ["2026-01-01"] * 4, "segment": ["s"] * 4, "horizon": [1, 1, 1, 1], "target_date": ["2026-01-02"] * 4,
                      "point": [100.0, 100.0, 100.0, 100.0], "lower": [90.0] * 4, "upper": [110.0] * 4, "actual": [100.0, 95.0, 80.0, 125.0]})
    m = backtest.metrics(v).set_index("segment").loc["s"]
    ape = np.mean([0, 5 / 95, 20 / 80, 25 / 125])
    assert m["mape"] == pytest.approx(ape)
    assert m["bias"] == pytest.approx(np.mean([0, 5 / 95, 20 / 80, -25 / 125]))
    assert m["coverage"] == pytest.approx(0.5) and m["exceed_below_lower"] == 1
    p = tmp_path / "v.csv"
    vin = v.drop(columns="actual").assign(origin_date=["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"])
    backtest.store_vintages(vin, p)
    again = backtest.store_vintages(vin.assign(point=101.0), p)
    assert len(again) == 4 and (again["point"] == 101.0).all()  # replaced, never duplicated
