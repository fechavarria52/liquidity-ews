"""FirmConfig derivations (12 CFR 249.30 Table 1, 249.105 Table 1, FR 2052a frequency).

Why it matters to a reviewer:
    The firm category drives the OAP (§249.30 Table 1), the RSF adjustment
    (§249.105 Table 1) and the FR 2052a reporting frequency. These tests check
    each category / wSTWF combination gives the right percentages and that invalid
    settings are refused.
"""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

from liquidity_ews.config import ConfigError, FirmConfig, firm_from_dict


def make(category: str, wstwf: float, entity: str = "BHC", **kw) -> FirmConfig:
    """Helper: a minimal FirmConfig for a category and average wSTWF (USD bn)."""
    return FirmConfig(name="T", category=category, entity_type=entity, avg_wstwf_bn=wstwf, reserve_balance_requirement_mn=0.0,
                      as_of_date=dt.date(2026, 12, 10), reporting_currency="USD", reporting_entity="T", **kw)


def test_default_config(firm) -> None:
    """Proves that the default firm is a Category III BHC with $60bn average wSTWF, OAP and RSF adjustment 85%, monthly T+2 reporting."""
    assert firm.category == "III" and firm.entity_type == "BHC" and firm.avg_wstwf_bn == 60
    assert firm.lcr_outflow_adjustment_pct == 0.85 and firm.nsfr_rsf_adjustment_pct == 0.85
    assert firm.reporting_frequency.frequency == "monthly" and firm.reporting_frequency.due_days == 2
    assert firm.bucket_tailoring_group == 2


@pytest.mark.parametrize(
    "category, wstwf, adj, freq, due",
    [
        ("I", 10.0, 1.00, "daily", 2),
        ("II", 10.0, 1.00, "daily", 2),
        ("III", 75.0, 1.00, "daily", 2),
        ("III", 74.99, 0.85, "monthly", 2),
        ("III", 10.0, 0.85, "monthly", 2),
        ("IV", 50.0, 0.70, "monthly", 10),
        ("IV", 80.0, 0.70, "monthly", 10),
        ("IV", 49.99, None, "monthly", 10),
    ],
)
def test_adjustments_and_frequency(category: str, wstwf: float, adj: float | None, freq: str, due: int) -> None:
    """Proves that each category and wSTWF level gives the right OAP, RSF adjustment and reporting frequency."""
    f = make(category, wstwf)
    assert f.lcr_outflow_adjustment_pct == adj
    assert f.nsfr_rsf_adjustment_pct == adj
    assert f.lcr_applicable == (adj is not None)
    assert f.reporting_frequency.frequency == freq and f.reporting_frequency.due_days == due


def test_cat4_calendar_days_and_lcr_month_end() -> None:
    """Proves that a Category IV firm reports on calendar days and calculates the LCR at month end only."""
    f = make("IV", 60.0)
    assert f.reporting_frequency.due_basis == "calendar"
    assert f.lcr_calculation_frequency == "month_end"
    assert make("IV", 10.0).lcr_calculation_frequency is None
    assert make("IV", 10.0).bucket_tailoring_group == 3


def test_cat3_subsidiary_of_large_cat3() -> None:
    """Proves that a consolidated subsidiary of a Category III firm with wSTWF >= $75bn gets OAP 100%."""
    assert make("III", 10.0, is_consolidated_sub_of_cat3_ge75=True).lcr_outflow_adjustment_pct == 1.00


def test_ihc_allowed_except_cat1() -> None:
    """Proves that an IHC (intermediate holding company) is accepted except in Category I."""
    assert make("II", 10.0, entity="IHC").lcr_outflow_adjustment_pct == 1.00
    with pytest.raises(ConfigError):
        make("I", 10.0, entity="IHC")


def test_invalid_values() -> None:
    """Proves that invalid settings (unknown category and so on) are refused with ConfigError."""
    with pytest.raises(ConfigError):
        make("V", 10.0)
    with pytest.raises(ConfigError):
        make("III", -1.0)
    with pytest.raises(ConfigError):
        dataclasses.replace(make("III", 1.0), as_of_date=dt.date(2026, 12, 12))  # Saturday
    with pytest.raises(ConfigError):
        firm_from_dict({"name": "x", "category": "III", "entity_type": "BHC", "avg_wstwf_bn": 1, "as_of_date": "2026-12-10",
                        "reporting_currency": "USD", "reporting_entity": "x", "colour": "blue"})


def test_affiliate_sets(firm) -> None:
    """Proves that affiliates are sorted into the right sets (U.S. depository subject to LCR, other banks)."""
    assert "LAKESHORE EXAMPLE BANK NA" in firm.affiliates_us_di_subject_to_lcr()
    assert "LAKESHORE EXAMPLE BANK INTERNATIONAL LTD" in firm.affiliates_bank_not_us_or_not_lcr()
