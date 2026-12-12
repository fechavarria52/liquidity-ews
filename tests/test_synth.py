"""Synthetic generator: determinism, validity, coverage of products, coherence, rough ratios.

Why it matters to a reviewer:
    All results rest on the synthetic data. These tests show it is reproducible
    (same seed, same file hashes), valid against the FR 2052a schema, covers the
    products, behaves like a real balance sheet day to day, and gives plausible
    rough ratios that worsen in the stress window.
"""

from __future__ import annotations

import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from liquidity_ews import diagnostics, rules, schema, storage, synth, vocab
from conftest import TEST_DAYS, TEST_WINDOW


def test_manifest_and_hashes(generated) -> None:
    """Proves that the manifest lists every date with file hashes that match the stored files."""
    out, man = generated
    assert len(man["snapshots"]) == TEST_DAYS
    assert man["stress"]["window_business_days"] == TEST_WINDOW
    assert storage.verify(out) == []
    assert json.loads((out / storage.MANIFEST).read_text())["seed"] == man["seed"]
    # every product is either generated or has a documented reason
    assert "warnings" not in man
    assert set(man["products_not_generated"]) <= set(synth.NOT_GENERATED) | set(synth.STRESS_ONLY)
    assert len(man["products_generated"]) >= 140


def test_determinism(tmp_path, firm, synth_cfg) -> None:
    """Proves that two runs with the same seed give byte-identical files (same hashes)."""
    cfg = dataclasses.replace(synth_cfg, history_business_days=6, stress_window_business_days=3)
    a = storage.generate(firm, cfg, tmp_path / "a")
    b = storage.generate(firm, cfg, tmp_path / "b")
    assert [s["snapshot_sha256"] for s in a["snapshots"]] == [s["snapshot_sha256"] for s in b["snapshots"]]
    c = storage.generate(firm, dataclasses.replace(cfg, seed=cfg.seed + 1), tmp_path / "c")
    assert a["snapshots"][-1]["snapshot_sha256"] != c["snapshots"][-1]["snapshot_sha256"]


def test_overwrite_protection(tmp_path, firm, synth_cfg) -> None:
    """Proves that generating into a non-empty folder is refused unless overwrite is asked for."""
    cfg = dataclasses.replace(synth_cfg, history_business_days=3, stress_window_business_days=1)
    storage.generate(firm, cfg, tmp_path)
    with pytest.raises(storage.StorageError):
        storage.generate(firm, cfg, tmp_path)


def test_generated_snapshots_validate_without_errors(generated, firm) -> None:
    """Proves that every generated snapshot passes the FR 2052a schema checks with no errors."""
    out, man = generated
    errors = []
    for d in [s["date"] for s in man["snapshots"]]:
        raw = storage.read_raw_snapshot(out, d)
        errors += [(d, f.code, f.table, f.message) for f in schema.validate_snapshot(raw, config=firm) if f.severity == "error"]
    assert errors == []


def test_all_tables_present_and_counterparty_id(generated) -> None:
    """Proves that every FR 2052a table is present and non-retail records carry a synthetic counterparty_id."""
    out, man = generated
    snap = storage.read_snapshot(out, man["snapshots"][-1]["date"])
    for t in vocab.tables():
        assert not snap[t].empty, t
    od = snap["O.D"]
    wholesale = od[~od["counterparty"].isin(["Retail", "Small Business"])]
    assert wholesale["counterparty_id"].notna().mean() > 0.9
    assert od.loc[od["counterparty"].isin(["Retail", "Small Business"]), "counterparty_id"].isna().all()
    # synthetic ids allow a single-name concentration measure
    top = wholesale.groupby("counterparty_id")["maturity_amount"].sum().max() / wholesale["maturity_amount"].sum()
    assert 0.0 < top < 0.5


def test_day_over_day_coherence(generated) -> None:
    """Balances evolve (not redrawn): BAU day-over-day change of total deposits is small."""
    out, man = generated
    dates = [s["date"] for s in man["snapshots"]][: TEST_DAYS - TEST_WINDOW]
    totals = [storage.read_snapshot(out, d, ["O.D"])["O.D"]["maturity_amount"].sum() for d in dates]
    chg = np.abs(np.diff(totals) / np.array(totals[:-1]))
    assert chg.max() < 0.03


def test_maturities_roll_down(generated) -> None:
    """Proves that long-term debt (O.W.11) changes by less than 5% from one day to the next: it is rolled, not redrawn."""
    out, man = generated
    d0, d1 = man["snapshots"][0]["date"], man["snapshots"][1]["date"]
    ow0 = storage.read_snapshot(out, d0, ["O.W"])["O.W"]
    ow1 = storage.read_snapshot(out, d1, ["O.W"])["O.W"]
    ltd0 = ow0[ow0["product"] == "O.W.11"]["maturity_amount"].sum()
    ltd1 = ow1[ow1["product"] == "O.W.11"]["maturity_amount"].sum()
    assert abs(ltd1 / ltd0 - 1) < 0.05  # long-term debt is rolled, not redrawn


def test_rough_ratios_bau_vs_stress(generated, firm, synth_cfg) -> None:
    """BAU rough LCR ~110-130% and NSFR ~105-120% (loose bounds); stress deteriorates both."""
    out, man = generated
    first = storage.read_snapshot(out, man["snapshots"][0]["date"])
    last = storage.read_snapshot(out, man["snapshots"][-1]["date"])
    r0 = diagnostics.rough_ratios(first, firm)
    r1 = diagnostics.rough_ratios(last, firm)
    assert 1.02 <= r0.lcr <= 1.40, r0
    assert 1.00 <= r0.nsfr <= 1.25, r0
    # same seed without stress, same final date
    bank = synth.SyntheticBank(firm, dataclasses.replace(synth_cfg, stress_enabled=False))
    *_, (d, calm) = bank.run()
    rc = diagnostics.rough_ratios(calm, firm)
    assert r1.lcr < rc.lcr - 0.05, (r1.lcr, rc.lcr)
    assert r1.nsfr < rc.nsfr - 0.03, (r1.nsfr, rc.nsfr)
    assert 1.02 <= rc.lcr <= 1.40 and 1.00 <= rc.nsfr <= 1.25


def test_coverage_and_overlaps_on_generated(generated, firm) -> None:
    """Proves that the mapping rules cover the generated records without unexplained gaps or overlaps."""
    out, man = generated
    snap = storage.read_snapshot(out, man["snapshots"][-1]["date"])
    res = rules.evaluate(snap, rules.RuleContext.from_config(firm))
    for fw in rules.FRAMEWORKS:
        s = rules.coverage_summary(res, fw)
        assert s["matched"] + s["unmatched"] == s["records"]
        ov = rules.overlap_summary(res, fw)
        assert ov.empty or (ov["resolution"] != "unresolved").all(), ov
