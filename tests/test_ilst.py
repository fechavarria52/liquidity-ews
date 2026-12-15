"""ILST engine: hand-built ladders with expected results computed by arithmetic in the test.

Why it matters to a reviewer:
    The internal liquidity stress test (12 CFR 252.35) drives the Reg YY buffer.
    These tests build small ladders where the survival day, buffer and reverse
    stress point can be worked out by hand, and check the engine gives the same
    numbers. They also check that the scenario files are validated and marked
    illustrative (Decision D-80).
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
import yaml

from liquidity_ews import storage
from liquidity_ews.ilst import buffer as B
from liquidity_ews.ilst import reverse as R
from liquidity_ews.ilst import schema
from liquidity_ews.ilst.engine import POST, PRE, run_scenario
from liquidity_ews.ilst.inputs import build_inputs
from liquidity_ews.ilst.run import run_ilst
from ilst_helpers import SETTINGS, actions, scenario, snapshot, write_config


def _setup(tmp_path, firm, snap, scens, acts=None, **settings):
    """Helper: write an ILST configuration to a temporary folder and build the inputs from a snapshot."""
    cfg = schema.load_config(write_config(tmp_path, scens, acts, **settings))
    inp = build_inputs(snap, firm, cfg.settings.data["asset_classes"])
    return cfg, inp


def _first_wall(cum_out, resources_cum):
    """Helper: the first day the cumulative resources fall below the cumulative outflows, or None."""
    for d in range(366):
        if resources_cum[d] - cum_out[d] < -1e-6:
            return d
    return None


# --------------------------------------------------------------------- survival day and buffer by arithmetic
def test_survival_day_and_buffer_by_arithmetic(tmp_path, firm):
    """Proves the survival day and buffer on a ladder whose cash path is computed by hand in the test."""
    # cash 100, UST 200 (no haircut, no cap). Retail deposit 1000 open, run-off 50% linear to day 10 (50/day).
    # CP 100 from a fund maturing day 3, 100% rollover failure. Expected wall: first d with 50*min(d,10) + 100*[d>=3] > 300.
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}],
                    wholesale=[{"maturity_amount": 100.0, "maturity_bucket": "Day 3"}])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(deposit_curve={10: 0.5}, wholesale_curve={1: 1.0})])
    out = [50 * min(d, 10) + (100 if d >= 3 else 0) for d in range(366)]
    expected = _first_wall(out, [300.0] * 366)
    assert expected == 5
    r = run_scenario(inp, cfg, "S1", PRE)
    assert r.wall_day == expected and r.survival == "5"
    # 30-day need (day30 measure) = 500 + 100 = 600; buffer = 100 + 200 = 300 -> shortfall 300
    b = B.buffer_requirement(inp, cfg)
    row = b["by_scenario"].iloc[0]
    assert row["need"] == pytest.approx(600.0) and row["buffer"] == pytest.approx(300.0)
    assert row["surplus"] == pytest.approx(-300.0) and row["status"] == "SHORTFALL"
    assert b["binding_scenario"] == "S1"


def test_contractual_behavioural_separation_sums_to_total(tmp_path, firm):
    """Proves that contractual flows plus each behavioural module equal the total stressed flow every day."""
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}, {"maturity_amount": 300.0, "maturity_bucket": "Day 20"}],
                    wholesale=[{"maturity_amount": 100.0, "maturity_bucket": "Day 3"}],
                    inflows=[{"maturity_amount": 80.0, "maturity_bucket": "Day 10"}],
                    oo=[{"product": "O.O.4", "counterparty": "Non-Financial Corporate", "maturity_amount": 400.0, "maturity_bucket": "Open"}])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(deposit_curve={10: 0.2, 90: 0.4}, wholesale_curve={1: 0.5}, facility_curve={30: 0.25}, relend=0.5)])
    r = run_scenario(inp, cfg, "S1", PRE, detail=True)
    # contractual (day 0 open deposit -1000, day 3 -100, day 10 +80, day 20 -300) is unchanged by the modules
    assert r.contractual[0] == pytest.approx(-1000.0) and r.contractual[20] == pytest.approx(-1000 - 100 + 80 - 300)
    total = r.contractual + sum(r.modules.values())
    assert np.allclose(total, r.stressed_cum)
    # deposits: reversal +1000 on day 0, run-off N(30) = 0.2 + 0.2*20/80 = 0.25; term 300 on day 20: N(20) = 0.2 + 0.2*10/80 leaves
    dd = r.modules["deposit_decay"]
    assert dd[0] == pytest.approx(1000.0)
    assert dd[30] == pytest.approx(1000 - 1000 * 0.25 + 300 - 300 * (0.2 + 0.2 * 10 / 80))
    assert r.modules["wholesale_rollover"][30] == pytest.approx(50.0)  # half of the CP rolls
    assert r.modules["facility_drawdown"][30] == pytest.approx(-100.0)  # 25% of 400 drawn
    assert r.modules["inflow_rollover"][10] == pytest.approx(-40.0)  # half the loan re-lent
    # waterfall lines add up to the closing position at every horizon
    wf = r.waterfall()
    for h, g in wf.groupby("horizon"):
        body = g[g["line"] != "closing_position"]["amount_usd"].sum()
        assert body == pytest.approx(float(g[g["line"] == "closing_position"]["amount_usd"].iloc[0]))
    # per-record contributions reproduce the module totals at each horizon
    det = r.detail
    for h in (1, 30, 90, 365):
        for m, v in r.modules.items():
            assert det[det["module"] == m][f"cum_{h}"].sum() == pytest.approx(v[h], abs=1e-6)
        assert det[det["module"] == "contractual"][f"cum_{h}"].sum() == pytest.approx(r.contractual[h])


def test_monetisation_daily_cap_binds(tmp_path, firm):
    """Proves that HQLA monetisation stops at the daily cap, so the cash path follows the capped schedule."""
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}],
                    wholesale=[{"maturity_amount": 100.0, "maturity_bucket": "Day 3"}])
    out = [50 * min(d, 10) + (100 if d >= 3 else 0) for d in range(366)]
    # cap 30 of market value per day from day 0, haircut 10% -> 27 of proceeds per day, at most 200 x 0.9 in total
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(deposit_curve={10: 0.5}, wholesale_curve={1: 1.0}, haircut=0.1, cap=30.0)])
    res = [100 + min(27.0 * (d + 1), 180.0) for d in range(366)]
    exp = _first_wall(out, res)
    r = run_scenario(inp, cfg, "S1", PRE)
    assert exp == 3 and r.wall_day == exp
    # no cap: the same scenario survives to day 5 (resources 100 + 180 = 280 -> 50*4+100 = 300 > 280 on day 4)
    cfg2, inp2 = _setup(tmp_path / "nocap", firm, snap, [scenario(deposit_curve={10: 0.5}, wholesale_curve={1: 1.0}, haircut=0.1)])
    assert run_scenario(inp2, cfg2, "S1", PRE).wall_day == _first_wall(out, [280.0] * 366) == 4
    # settlement lag 2: nothing on days 0-1
    cfg3, inp3 = _setup(tmp_path / "lag", firm, snap, [scenario(deposit_curve={10: 0.5}, haircut=0.0, cap=1e9, lag=2)])
    r3 = run_scenario(inp3, cfg3, "S1", PRE)
    assert r3.funding.proceeds.iloc[:2].to_numpy().sum() == 0.0


@pytest.mark.parametrize("notch,expected", [(0, 0.0), (1, 10 + 1), (2, 25 + 2), (3, 45 + 3), (4, 70 + 4)])
def test_downgrade_trigger_by_notch(tmp_path, firm, notch, expected):
    """Proves that the downgrade notch selects exactly one FR 2052a trigger product and trigger deposits run off only when notches > 0 (D-91)."""
    oo = [{"product": p, "maturity_amount": a, "maturity_bucket": "Open", "collateral_class": "A-0-Q", "collateral_value": a}
          for p, a in (("O.O.13", 10.0), ("O.O.14", 25.0), ("O.O.15", 45.0), ("O.O.16", 70.0), ("O.O.9", 1.0), ("O.O.10", 2.0), ("O.O.11", 3.0), ("O.O.12", 4.0))]
    trig_dep = {"maturity_amount": 50.0, "maturity_bucket": "Open", "product": "O.D.6", "counterparty": "Non-Financial Corporate", "insured": "Uninsured", "trigger": "Y"}
    snap = snapshot(oo=oo, deposits=[trig_dep])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(notches=notch)])
    r = run_scenario(inp, cfg, "S1", PRE)
    ct = r.modules["collateral_triggers"]
    dep = 50.0 if notch > 0 else 0.0  # trigger deposit runs 100% on the downgrade day (day 1)
    # collateral is posted on day 1 (posting_days 1); the day-0 reversal of the trigger deposit offsets its contractual -50
    assert ct[0] == pytest.approx(dep)
    assert ct[1] == pytest.approx(-expected)  # +50 reversal - 50 run-off - collateral
    if notch == 0:  # no downgrade: the trigger deposit stays with deposit_decay (zero curve -> it stays)
        assert r.modules["deposit_decay"][1] == pytest.approx(50.0)
    else:
        assert r.modules["deposit_decay"][1] == pytest.approx(0.0)
    # without rehypothecation loss only the collateral-required amount
    if notch:
        cfg2, inp2 = _setup(tmp_path / "norehyp", firm, snap, [scenario(notches=notch, loss_of_rehypothecation=False)])
        assert run_scenario(inp2, cfg2, "S1", PRE).modules["collateral_triggers"][1] == pytest.approx(-(expected - notch))


def test_pre_vs_post_management_actions(tmp_path, firm):
    """Proves that management actions (for example FHLB borrowing) appear only in the POST layer and extend survival."""
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}], fhlb_capacity=400.0,
                    inflows=[{"maturity_amount": 60.0, "maturity_bucket": "Day 10"}])
    acts = actions(
        {"id": "FHLB", "type": "secured_borrowing", "description": "fhlb", "enabled": True, "scenarios": ["ALL"], "source": "Federal Home Loan Bank",
         "availability_share": 0.5, "daily_cap": 1000.0, "start_day": 1, "priority": 20},
        {"id": "CURTAIL", "type": "curtail_relending", "description": "c", "enabled": True, "scenarios": ["ALL"], "counterparty_groups": ["NFWE"],
         "tables": ["I.U"], "start_day": 5},
    )
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(deposit_curve={10: 0.5}, relend=0.5)], acts)
    pre, post = run_scenario(inp, cfg, "S1", PRE), run_scenario(inp, cfg, "S1", POST)
    # PRE lines are repeated unchanged in POST; actions are separate lines
    assert np.array_equal(pre.contractual, post.contractual)
    for k in pre.modules:
        assert np.array_equal(pre.modules[k], post.modules[k])
    assert pre.actions_fixed == {} and set(post.actions_fixed) == {"CURTAIL"}
    assert post.actions_fixed["CURTAIL"][10] == pytest.approx(30.0)  # the half that PRE re-lends is received
    assert "FHLB" not in pre.funding.proceeds.columns and "FHLB" in post.funding.proceeds.columns
    # PRE: resources 300, cum out 50d - (+60 - 30 on day 10): wall when 50d > 300 + 30[d>=10] -> d = 7
    assert pre.wall_day == 7
    # POST: + 200 FHLB (50% of 400) + 30 curtailment -> 50d > 530 + ... day 10 has +60 -> first d with 50*min(d,10) > 300 + 200 + 60[d>=10] ; 500 at d=10 vs 560 -> survives
    assert post.wall_day is None and post.survival == ">365"
    assert post.funding.usage.set_index("channel").loc["FHLB", "proceeds"] == pytest.approx(200.0)
    res = run_ilst(snap, firm, cfg)
    hl = res.headline().iloc[0]
    assert hl["survival_pre"] == "7" and hl["survival_post"] == ">365"
    lay = set(res.frames()["ilst_waterfall"]["layer"])
    assert lay == {PRE, POST}


def test_reverse_stress_reproduces_breaking_point(tmp_path, firm):
    """Proves that the reverse-stress multiplier found by bisection (repeated halving of the search range) reproduces the breaking point."""
    # deposit 1000, N(d) = 0.01 d (curve {30: 0.3, 365: 1.0} is 0.01d to day 30). Resources 300.
    # wall when 10 m d > 300; survival < 30 <=> wall day <= 29 <=> m > 300 / 290.
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(deposit_curve={30: 0.3})])
    bp = R.solve_survival(inp, cfg, "S1", PRE, 30)
    assert bp.status == "FOUND" and bp.driver == "deposit_decay"
    assert bp.multiplier == pytest.approx(300 / 290, abs=1e-5)
    assert run_scenario(inp, cfg, "S1", PRE, bp.multiplier).wall_day < 30
    assert run_scenario(inp, cfg, "S1", PRE, bp.lower).wall_day is None or run_scenario(inp, cfg, "S1", PRE, bp.lower).wall_day >= 30
    # buffer: need(m) = 300 m (day 30), buffer 300 -> m = 1
    bb = R.solve_buffer(inp, cfg, "S1")
    assert bb.status == "FOUND" and bb.multiplier == pytest.approx(1.0, abs=1e-5)
    # bracket handling: no shock ever breaks (no liabilities) -> NOT_REACHED; already broken at m = 0
    cfg0, inp0 = _setup(tmp_path / "none", firm, snapshot(), [scenario()])
    assert R.solve_survival(inp0, cfg0, "S1", PRE, 30).status == "NOT_REACHED"
    snap_b = snapshot(wholesale=[{"maturity_amount": 1000.0, "maturity_bucket": "Day 2"}])
    cfg_b, inp_b = _setup(tmp_path / "broken", firm, snap_b, [scenario(wholesale_curve={1: 1.0})])
    # m scales the rollover failure: 1000 m leaves on day 2 -> wall on day 2 as soon as 1000 m > 300
    bz = R.solve_survival(inp_b, cfg_b, "S1", PRE, 30)
    assert bz.status == "FOUND" and bz.multiplier == pytest.approx(0.3, abs=1e-5) and bz.driver == "wholesale_rollover"


def test_reverse_stress_breaks_at_zero(tmp_path, firm):
    """Proves that a firm already short without any stress is reported as breaking at multiplier 0."""
    # an inflow-free firm whose committed-line purchased cannot help, and a contractual outflow with no behaviour: owned by contractual_only (O.O.22)
    snap = snapshot(oo=[{"product": "O.O.22", "maturity_amount": 500.0, "maturity_bucket": "Day 5"}])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario()])
    bp = R.solve_survival(inp, cfg, "S1", PRE, 30)
    assert bp.status == "BREAKS_AT_ZERO" and bp.multiplier == 0.0


def test_ihc_buffer_external_plus_internal(tmp_path, firm):
    """Proves that an IHC buffer adds the external need (100) and the peak intragroup need (80)."""
    ihc = dataclasses.replace(firm, entity_type="IHC", category="III")
    # external: deposit 1000 runs 10% by day 30 -> 100. Affiliate (parent FBO, outside the consolidation scope):
    # unsecured borrowing 80 maturing day 5 and a placement 50 maturing day 12 -> cumulative intragroup need peaks at 80 (days 5-11).
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}],
                    wholesale=[{"maturity_amount": 80.0, "maturity_bucket": "Day 5", "internal": "Y", "internal_counterparty": "PARENT FBO", "counterparty": "Bank"}],
                    inflows=[{"maturity_amount": 50.0, "maturity_bucket": "Day 12", "internal": "Y", "internal_counterparty": "PARENT FBO", "counterparty": "Bank"}])
    cfg, inp = _setup(tmp_path, ihc, snap, [scenario(deposit_curve={30: 0.1})])
    assert set(inp.records.loc[inp.records["affiliate"], "owner"]) == {"contractual_only"}
    b = B.buffer_requirement(inp, cfg)
    row = b["by_scenario"].iloc[0]
    assert b["regime"].startswith("252.157")
    assert row["external_need"] == pytest.approx(100.0)
    assert row["internal_need"] == pytest.approx(80.0)
    assert row["need"] == pytest.approx(180.0)


def test_no_value_from_purchased_lines_within_30_days(tmp_path, firm):
    """Proves that purchased credit lines give no buffer value within 30 days."""
    snap = snapshot(oo=[{"product": "O.O.22", "maturity_amount": 10.0, "maturity_bucket": "Day 5"}])
    snap["I.O"] = __import__("helpers").frame("I.O", [{"product": "I.O.4", "counterparty": "Bank", "maturity_amount": 500.0, "maturity_bucket": "Open", "internal": "N", "currency": "USD"}])
    sc = scenario()
    sc["modules"]["facility_drawdown"]["purchased_lines_draw_after_30d"] = 1.0
    cfg, inp = _setup(tmp_path, firm, snap, [sc])
    r = run_scenario(inp, cfg, "S1", PRE)
    assert r.modules["facility_drawdown"][30] == 0.0 and r.modules["facility_drawdown"][31] == pytest.approx(500.0)
    bad = scenario()
    bad["modules"]["facility_drawdown"]["segments"].insert(0, {"products": ["I.O.4"], "curve": {1: 1.0}})
    with pytest.raises(schema.IlstConfigError, match="252.35"):
        schema.parse(yaml.safe_dump(bad), "scenario")


# --------------------------------------------------------------------- schema
@pytest.mark.parametrize("mutate,msg", [
    (lambda d: d.update(colour="red"), "unknown key"),
    (lambda d: d["modules"]["deposit_decay"]["segments"][0].update(curve={7: 0.5, 30: 0.4}), "decreases"),
    (lambda d: d["modules"]["deposit_decay"]["segments"][0].update(curve={400: 0.5}), "1..365"),
    (lambda d: d["modules"]["deposit_decay"]["segments"][0].update(curve={30: 1.5}), "within"),
    (lambda d: d["modules"]["deposit_decay"].update(segments=[{"products": ["O.D.1"], "curve": {30: 0.1}}]), "catch-all"),
    (lambda d: d["hqla_monetisation"]["classes"]["L1_UST"].update(haircut=-0.1), "below minimum"),
    (lambda d: d["modules"]["collateral_triggers"].update(downgrade_notches=7), "above maximum"),
    (lambda d: d["modules"]["collateral_triggers"].pop("posting_days"), "required key missing"),
    (lambda d: d.update(kind="actions"), "expected 'scenario'"),
    (lambda d: d.update(scenario_type="WEIRD"), "not in"),
    (lambda d: d["modules"]["wholesale_rollover"]["segments"][0].update(counterparty_group="BANKS"), "not in"),
])
def test_schema_rejects_bad_scenario(mutate, msg):
    """Proves that each kind of invalid scenario file is refused with a clear message."""
    s = scenario()
    mutate(s)
    with pytest.raises(schema.IlstConfigError, match=msg):
        schema.parse(yaml.safe_dump(s), "scenario")


def test_schema_settings_actions_and_hash(tmp_path):
    """Proves the settings checks (required horizons) and that the configuration hash changes when content changes."""
    st = dict(SETTINGS)
    st["horizons"] = {"overnight": 1, "30-day": 30}
    with pytest.raises(schema.IlstConfigError, match="90-day"):
        schema.parse(yaml.safe_dump(st), "settings")
    a = actions({"id": "X", "type": "repo_hqla", "description": "x", "enabled": True, "scenarios": ["ALL"], "start_day": 1})
    with pytest.raises(schema.IlstConfigError, match="needs key 'classes'"):
        schema.parse(yaml.safe_dump(a), "actions")
    p = write_config(tmp_path, [scenario()])
    c1 = schema.load_config(p)
    assert len(c1.settings.sha256) == 64 and c1.settings.version == "test-v1"
    h1 = c1.config_hash()
    s = yaml.safe_load((tmp_path / "S1.yaml").read_text())
    s["modules"]["deposit_decay"]["segments"][0]["curve"] = {30: 0.2}
    (tmp_path / "S1.yaml").write_text(yaml.safe_dump(s))
    assert schema.load_config(p).config_hash() != h1
    # scenario monetisation classes must match the settings
    s["hqla_monetisation"]["classes"].pop("L2B")
    (tmp_path / "S1.yaml").write_text(yaml.safe_dump(s))
    with pytest.raises(schema.IlstConfigError, match="must equal"):
        schema.load_config(p)


def test_shipped_configs_valid_and_marked_illustrative():
    """Proves that the shipped scenarios load and every file is marked illustrative and DRAFT."""
    c = schema.load_config()
    assert c.scenario_ids() == ["IDIOSYNCRATIC", "MARKET_WIDE", "COMBINED"]
    for f in (c.settings, *c.scenarios, c.actions):
        assert f.data["illustrative"] is True and "illustrative" in f.data["approval_status"].lower()


# --------------------------------------------------------------------- generated data
def test_generated_severity_ordering_and_outputs(generated, firm):
    """Proves on the generated data that the combined scenario is at least as severe as each single one and outputs are complete."""
    data, man = generated
    d = man["snapshots"][-1]["date"]
    snap = storage.read_snapshot(data, d)
    from liquidity_ews import history
    f = history.firm_for_date(firm, d)
    cfg = schema.load_config()
    res = run_ilst(snap, f, cfg, detail=False, snapshot_hash=man["snapshots"][-1]["snapshot_sha256"])
    bs = res.buffer["by_scenario"].set_index("scenario")
    # COMBINED takes the more severe value of every parameter -> need >= each single scenario, survival <= each
    assert bs.loc["COMBINED", "need"] >= bs.loc["IDIOSYNCRATIC", "need"] - 1e-6
    assert bs.loc["COMBINED", "need"] >= bs.loc["MARKET_WIDE", "need"] - 1e-6
    wall = {s: res.runs[(s, PRE)].wall_day or 999 for s in cfg.scenario_ids()}
    assert wall["COMBINED"] <= wall["IDIOSYNCRATIC"] and wall["COMBINED"] <= wall["MARKET_WIDE"]
    # POST never worse than PRE
    for s in cfg.scenario_ids():
        assert (res.runs[(s, POST)].wall_day or 999) >= wall[s]
    # every flow-table record has exactly one owner; excluded ones carry a reason
    rm = res.record_map()
    assert not rm.duplicated(["table", "record_id"]).any()
    assert (rm.loc[rm["owner"] == "excluded", "reason"] != "").all()
    # a zero multiplier removes the behavioural shock: stressed flows = contractual + full reversal of demand amounts
    r0 = run_scenario(res.inputs, cfg, "COMBINED", PRE, 0.0)
    # (only the day-0 reversal of open trigger deposits remains: with no shock they stay)
    p = res.inputs.pieces
    assert r0.modules["collateral_triggers"][365] == pytest.approx(float(p.loc[p["trigger_deposit"].astype(bool), "amount_usd"].sum()))
    assert r0.modules["facility_drawdown"][30] == pytest.approx(0.0)


def test_diversification_exemption_by_collateral_class(tmp_path):
    """252.35(b)(3)(v): only U.S. Treasury / agency / GSE securities are exempt; a class mixing in non-U.S. sovereigns cannot be marked exempt."""
    import copy

    import yaml

    from liquidity_ews.ilst import schema

    from pathlib import Path

    src = Path(schema.DEFAULT_DIR)
    for f in src.glob("*.yaml"):
        (tmp_path / f.name).write_text(f.read_text())
    st = yaml.safe_load((tmp_path / "settings.yaml").read_text())
    bad = copy.deepcopy(st)
    bad["asset_classes"]["L1_OTHER"]["diversification_exempt"] = True  # holds S-1-Q / CB-1-Q
    (tmp_path / "settings.yaml").write_text(yaml.safe_dump(bad))
    with pytest.raises(schema.IlstConfigError, match="diversification_exempt"):
        schema.load_config(tmp_path / "settings.yaml")


# --------------------------------------------------------------------- counsel changes (docs/counsel)
def test_peak_need_measure_sizes_buffer_to_worst_day(tmp_path, firm):
    """Proves that the peak measure (D-140, register Q-055) sizes the buffer to the worst cumulative need within 30 days."""
    # CP of 400 matures on day 5 and does not roll (100% failure); a loan of 300 repays on day 20 (no re-lending).
    # Cumulative stressed flow: -400 from day 5, -400 + 300 = -100 from day 20. Buffer = cash 100 + UST 200 = 300.
    # Peak need 400 (day 5) -> shortfall 100; day-30 need 100 -> surplus 200.
    snap = snapshot(wholesale=[{"maturity_amount": 400.0, "maturity_bucket": "Day 5"}],
                    inflows=[{"maturity_amount": 300.0, "maturity_bucket": "Day 20"}])
    buf = dict(SETTINGS["buffer"], need_measure="peak")
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(wholesale_curve={1: 1.0})], buffer=buf)
    row = B.buffer_requirement(inp, cfg)["by_scenario"].iloc[0]
    assert row["net_stressed_need_day30"] == pytest.approx(100.0) and row["net_stressed_need_peak"] == pytest.approx(400.0)
    assert row["peak_day"] == 5 and row["need"] == pytest.approx(400.0)
    assert row["surplus"] == pytest.approx(-100.0) and row["status"] == "SHORTFALL"
    # The same ladder under the literal day-30 reading gives a surplus of 200.
    cfg30, inp30 = _setup(tmp_path / "d30", firm, snap, [scenario(wholesale_curve={1: 1.0})])
    assert B.buffer_requirement(inp30, cfg30)["by_scenario"].iloc[0]["surplus"] == pytest.approx(200.0)


def test_shipped_settings_use_peak_need_measure():
    """Proves that the shipped ILST settings default the need measure to peak (D-140)."""
    cfg = schema.load_config()
    assert cfg.settings.data["buffer"]["need_measure"] == "peak"


def test_governing_buffer_is_lower_of_discounted_and_monetisable(tmp_path, firm):
    """Proves that the surplus is measured on min(discounted value, 30-day monetisable amount) (D-141, register Q-057)."""
    # Cash 100 and UST 200 at a 10% haircut, daily cap 5 from day 0 (lag 0): sellable in 30 days = min(200, 5 x 31) = 155.
    # Discounted buffer = 100 + 200 x 0.9 = 280; monetisable = 100 + 155 x 0.9 = 239.5. CP of 250 matures day 3 and does not roll.
    snap = snapshot(wholesale=[{"maturity_amount": 250.0, "maturity_bucket": "Day 3"}])
    cfg, inp = _setup(tmp_path, firm, snap, [scenario(wholesale_curve={1: 1.0}, haircut=0.10, cap=5.0)])
    row = B.buffer_requirement(inp, cfg)["by_scenario"].iloc[0]
    assert row["buffer_discounted_value"] == pytest.approx(280.0) and row["buffer_monetisable_30d"] == pytest.approx(239.5)
    assert row["buffer"] == pytest.approx(239.5) and row["buffer_basis"] == "monetisable_30d"
    assert row["surplus"] == pytest.approx(239.5 - 250.0) and row["status"] == "SHORTFALL"
    assert row["surplus_discounted_value"] == pytest.approx(30.0)
    # The alternative reading (discounted value governs) keeps the surplus of 30.
    buf = dict(SETTINGS["buffer"], governing_value="discounted_value")
    cfg2, inp2 = _setup(tmp_path / "alt", firm, snap, [scenario(wholesale_curve={1: 1.0}, haircut=0.10, cap=5.0)], buffer=buf)
    assert B.buffer_requirement(inp2, cfg2)["by_scenario"].iloc[0]["surplus"] == pytest.approx(30.0)


def test_payment_services_collateral_can_be_excluded(firm):
    """Proves that pledged-undrawn HQLA at a listed I.A.2 sub-product leaves the buffer when the switch is on (D-141)."""
    from helpers import frame
    from liquidity_ews.ilst.inputs import payment_services_exclusions

    snap = snapshot()
    pledged = {"product": "I.A.2", "sub_product": "Federal Reserve Bank", "market_value": 50.0, "lendable_value": 50.0, "maturity_bucket": ">5 Yr",
               "collateral_class": "A-1-Q", "currency": "USD"}
    snap["I.A"] = frame("I.A", snap["I.A"].to_dict("records") + [pledged])
    ac = SETTINGS["asset_classes"]
    on = dict(SETTINGS["buffer"], exclude_payment_services_collateral=True)
    assert payment_services_exclusions(SETTINGS["buffer"]) == ()
    assert payment_services_exclusions(on) == ("Federal Reserve Bank",)
    kept = build_inputs(snap, firm, ac).inventory["mv_usd"].sum()
    dropped = build_inputs(snap, firm, ac, payment_services_sub_products=payment_services_exclusions(on)).inventory["mv_usd"].sum()
    assert kept == pytest.approx(250.0) and dropped == pytest.approx(200.0)


def test_buffer_shortfall_on_illustrative_parameters_is_logged_red(tmp_path, firm):
    """Proves that a buffer shortfall on illustrative ILST parameters is recorded as RED for assessment, not BREACH (D-142, register Q-061)."""
    # Need 600 (deposit run-off 500 + CP 100) against a buffer of 300, as in the first test: shortfall 300.
    snap = snapshot(deposits=[{"maturity_amount": 1000.0, "maturity_bucket": "Open"}], wholesale=[{"maturity_amount": 100.0, "maturity_bucket": "Day 3"}])
    cfg = schema.load_config(write_config(tmp_path, [scenario(deposit_curve={10: 0.5}, wholesale_curve={1: 1.0})]))
    assert cfg.parameters_approved() is False
    res = run_ilst(snap, firm, cfg, layers=(PRE,), detail=False)
    b = [x for x in res.breaches if x["indicator_id"].endswith("buffer_surplus")][0]
    assert b["value"] == pytest.approx(-300.0) and b["severity"] == "RED" and "D-142" in b["rule"]
