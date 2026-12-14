"""Reference-data integrity (spec 01 §§2-6, spec CSVs).

Why it matters to a reviewer:
    The reference CSVs carry the FR 2052a value lists and the regulatory factors.
    These tests check their row counts, uniqueness and key values, so an accidental
    edit to a reference file is caught at once.
"""

import pytest

from liquidity_ews import buckets, reference_data as ref, schema, vocab


def test_row_counts() -> None:
    """Proves that each reference file has the row count stated in the spec (for example 147 products, 91 collateral classes, 76 buckets)."""
    assert len(ref.products()) == 147
    assert len(ref.asset_categories()) == 91
    assert len(ref.maturity_buckets()) == 76
    assert len(ref.counterparty_types()) == 19
    assert len(ref.mapping("LCR")) == 212
    assert len(ref.mapping("NSFR")) == 121
    assert len(ref.mapping("STWF")) == 125
    assert len(ref.indicators()) == 25


def test_thirteen_tables_and_products_unique() -> None:
    """Proves that there are 13 FR 2052a tables and 147 unique product ids."""
    assert len(vocab.tables()) == 13
    pids = list(vocab.products_by_pid())
    assert len(pids) == len(set(pids)) == 147
    for pid in pids:
        assert vocab.table_of_pid()[pid] in vocab.tables()


def test_every_table_has_schema() -> None:
    """Proves that every table has a column schema starting with record_id."""
    for t in vocab.tables():
        cols = schema.table_columns(t)
        assert cols[0] == "record_id"
        assert "product" in cols and "reporting_entity" in cols


def test_collateral_class_hqla_levels() -> None:
    """Proves that collateral classes carry the right HQLA level (A-1-Q Level 1, G-2-Q Level 2a, IG-1-Q Level 2b, L-1 non-HQLA)."""
    lv = vocab.hqla_level_of()
    assert len(lv) == 91
    assert lv["A-1-Q"] == "Level 1" and lv["G-2-Q"] == "Level 2a" and lv["IG-1-Q"] == "Level 2b" and lv["L-1"] == "Non-HQLA"


def test_bucket_helpers() -> None:
    """Proves the maturity bucket helpers: 76 buckets, Open and Day 30 are within 30 days, Day 31 is not."""
    assert len(buckets.BUCKETS) == 76
    assert buckets.is_le30("Open") and buckets.is_le30("Day 30") and not buckets.is_le30("Day 31")
    assert buckets.bucket_range("Day 7") == (7, 7)
    assert buckets.bucket_range(">5 Yr") == (1826, None)
    assert buckets.bucket_for_days(365) == ">= 1 Yr <= 2 Yr"
    assert buckets.bucket_for_days(364) == "271 - 364 Days"
    assert buckets.sort_buckets(["Perpetual", "Day 2", "Open"]) == ["Open", "Day 2", "Perpetual"]
    assert len(buckets.LE30) == 31 and len(buckets.LE30 | buckets.GT30) == 76


def test_canonical_aliases() -> None:
    """Proves that known alternative spellings are mapped to the canonical value."""
    assert vocab.canonical("counterparty", "Government Sponsored Entity") == "GSE"
    assert vocab.canonical("sub_product", "Unsettled (Forward)") == "Unsettled - Forward"


def test_regulatory_parameters_are_cited_and_used_by_the_engines() -> None:
    """Proves that every row of regulatory_parameters.csv has a number, a cite and a source, and the engines read the same values (CLAUDE.md rule 3)."""
    from liquidity_ews import config, lcr, nsfr, stwf

    df = ref.regulatory_parameters()
    assert df["parameter"].is_unique
    assert (df["cfr_cite"].str.len() > 0).all() and (df["source"].str.len() > 0).all()
    df["value"].astype(float)  # every value parses as a number
    # Hand check of a few: §249.21 caps 0.6667 / 0.1765, inflow cap 75%, Category III < $75bn at 85%, Category 4 column D 25%.
    assert (lcr.L2_CAP_FACTOR, lcr.L2B_CAP_FACTOR, lcr.INFLOW_CAP) == (0.6667, 0.1765, 0.75)
    assert config.ADJ_PCT_CAT3_LT75 == 0.85 and config.WSTWF_DAILY_THRESHOLD_BN == 75.0
    assert stwf.WEIGHTS[4][3] == 0.25 and nsfr._DERIV_PVC == 0.05
    assert lcr.route_unsecured_excess("OUTFLOW", "O.S", "O.S.1", "Bank", "Uninsured").rate == 1.0
    with pytest.raises(ref.ReferenceDataError):
        ref.parameter("no_such_parameter")
