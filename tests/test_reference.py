"""Reference-data integrity (spec 01 §§2-6, spec CSVs)."""

from liquidity_ews import buckets, reference_data as ref, schema, vocab


def test_row_counts() -> None:
    assert len(ref.products()) == 147
    assert len(ref.asset_categories()) == 91
    assert len(ref.maturity_buckets()) == 76
    assert len(ref.counterparty_types()) == 19
    assert len(ref.mapping("LCR")) == 212
    assert len(ref.mapping("NSFR")) == 121
    assert len(ref.mapping("STWF")) == 125
    assert len(ref.indicators()) == 25


def test_thirteen_tables_and_products_unique() -> None:
    assert len(vocab.tables()) == 13
    pids = list(vocab.products_by_pid())
    assert len(pids) == len(set(pids)) == 147
    for pid in pids:
        assert vocab.table_of_pid()[pid] in vocab.tables()


def test_every_table_has_schema() -> None:
    for t in vocab.tables():
        cols = schema.table_columns(t)
        assert cols[0] == "record_id"
        assert "product" in cols and "reporting_entity" in cols


def test_collateral_class_hqla_levels() -> None:
    lv = vocab.hqla_level_of()
    assert len(lv) == 91
    assert lv["A-1-Q"] == "Level 1" and lv["G-2-Q"] == "Level 2a" and lv["IG-1-Q"] == "Level 2b" and lv["L-1"] == "Non-HQLA"


def test_bucket_helpers() -> None:
    assert len(buckets.BUCKETS) == 76
    assert buckets.is_le30("Open") and buckets.is_le30("Day 30") and not buckets.is_le30("Day 31")
    assert buckets.bucket_range("Day 7") == (7, 7)
    assert buckets.bucket_range(">5 Yr") == (1826, None)
    assert buckets.bucket_for_days(365) == ">= 1 Yr <= 2 Yr"
    assert buckets.bucket_for_days(364) == "271 - 364 Days"
    assert buckets.sort_buckets(["Perpetual", "Day 2", "Open"]) == ["Open", "Day 2", "Perpetual"]
    assert len(buckets.LE30) == 31 and len(buckets.LE30 | buckets.GT30) == 76


def test_canonical_aliases() -> None:
    assert vocab.canonical("counterparty", "Government Sponsored Entity") == "GSE"
    assert vocab.canonical("sub_product", "Unsettled (Forward)") == "Unsettled - Forward"
