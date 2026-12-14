"""Validation catches seeded errors (spec 01: Appendix I fields, II-a/b/c/d, IV-b).

Why it matters to a reviewer:
    Bad input data gives wrong ratios. These tests seed one error at a time into an
    otherwise clean FR 2052a record and check that validation reports it with the
    right code, so data problems are caught before any calculation.
"""

from __future__ import annotations

import pandas as pd
import pytest

from liquidity_ews import schema
from helpers import frame


def codes(findings: list[schema.Finding]) -> set[str]:
    """Helper: the error codes in a list of findings."""
    return {f.code for f in findings if f.severity == "error"}


GOOD_OD = {"product": "O.D.6", "counterparty": "Non-Financial Corporate", "maturity_amount": 100.0, "maturity_bucket": "Open",
           "insured": "Uninsured", "trigger": "N", "internal": "N", "currency": "USD", "counterparty_id": "NFC-0001"}


def test_clean_record_passes(firm) -> None:
    """Proves that a correct deposit record raises no validation finding."""
    assert codes(schema.validate("O.D", frame("O.D", [GOOD_OD]), config=firm)) == set()


@pytest.mark.parametrize(
    "change, code",
    [
        ({"product": "O.W.9"}, "E_PRODUCT_TABLE"),
        ({"maturity_amount": None}, "E_MANDATORY_NULL"),
        ({"counterparty": "Martian"}, "E_INVALID_VALUE"),
        ({"maturity_bucket": "Day 99"}, "E_INVALID_VALUE"),
        ({"insured": "fdic"}, "E_INVALID_VALUE"),
        ({"counterparty": "Government Sponsored Entity"}, "E_NOT_CANONICAL"),
        ({"maturity_amount": -5.0}, "E_NEGATIVE"),
        ({"product": "O.D.1", "counterparty": "Bank"}, "E_COUNTERPARTY_NOT_APPLICABLE"),
        ({"product": "O.D.1", "counterparty": "Retail", "counterparty_id": "NFC-0001"}, "E_COUNTERPARTY_ID"),
        ({"collateral_class": "A-1-Q"}, "E_COLLATERAL_VALUE_MISSING"),
    ],
)
def test_seeded_errors_od(firm, change: dict, code: str) -> None:
    """Proves that each seeded error in a deposit record (bad value, missing mandatory field and so on) gives its specific error code."""
    rec = {**GOOD_OD, **change}
    assert code in codes(schema.validate("O.D", frame("O.D", [rec]), config=firm))


def test_missing_and_unknown_columns(firm) -> None:
    """Proves that a missing column and an unexpected extra column are both reported."""
    df = frame("O.D", [GOOD_OD]).drop(columns=["insured"])
    df["colour"] = "blue"
    c = codes(schema.validate("O.D", df, config=firm))
    assert {"E_MISSING_COLUMN", "E_UNKNOWN_COLUMN"} <= c


def test_subproduct_rules(firm) -> None:
    """Proves that products needing a sub-product are flagged when it is missing."""
    base = {"product": "I.A.3", "market_value": 10.0, "lendable_value": 10.0, "maturity_bucket": "Open", "collateral_class": "A-0-Q",
            "treasury_control": "Y", "accounting_designation": "Not Applicable", "currency": "USD"}
    assert "E_SUBPRODUCT_REQUIRED" in codes(schema.validate("I.A", frame("I.A", [base]), config=firm))
    bad = {**base, "sub_product": "Federal Home Loan Bank"}
    assert codes(schema.validate("I.A", frame("I.A", [bad]), config=firm)) & {"E_SUBPRODUCT_NOT_ALLOWED", "E_INVALID_VALUE"}
    assert codes(schema.validate("I.A", frame("I.A", [{**base, "sub_product": "Federal Reserve Bank"}]), config=firm)) == set()


def test_forward_start_exclusion(firm) -> None:
    """Proves the forward-start field rules on deposit records."""
    rec = {**GOOD_OD, "product": "O.D.6"}
    df = frame("O.D", [rec])
    if "forward_start_bucket" in df.columns:
        df.loc[0, "forward_start_bucket"] = "Day 3"
        assert codes(schema.validate("O.D", df, config=firm)) & {"E_FORWARD_START_NOT_ALLOWED", "E_UNKNOWN_COLUMN"}
    ia = {"product": "I.A.5", "market_value": 10.0, "lendable_value": 10.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q",
          "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "currency": "USD"}
    assert "E_FORWARD_START_REQUIRED" in codes(schema.validate("I.A", frame("I.A", [ia]), config=firm)) or \
        "E_FORWARD_START_INCOMPLETE" in codes(schema.validate("I.A", frame("I.A", [ia]), config=firm))


def test_bucket_tailoring_group3(firm) -> None:
    """Proves that a Category IV firm with long-bucket aggregation gets the tailored maturity bucket checks."""
    import dataclasses

    cat4 = dataclasses.replace(firm, category="IV", avg_wstwf_bn=20.0, aggregate_long_buckets=True)
    ia = {"product": "I.A.1", "market_value": 10.0, "lendable_value": 10.0, "maturity_bucket": "Day 7", "collateral_class": "A-1-Q",
          "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "currency": "USD"}
    assert "E_BUCKET_TAILORING" in codes(schema.validate("I.A", frame("I.A", [ia]), config=cat4))
    assert "E_BUCKET_TAILORING" not in codes(schema.validate("I.A", frame("I.A", [ia]), config=firm))
    # group 2 with the aggregation election: inflows >= 1 year must use '>5 Yr'
    cat3_agg = dataclasses.replace(firm, aggregate_long_buckets=True)
    ia2 = {**ia, "maturity_bucket": ">2 Yr <= 3 Yr"}
    assert "E_BUCKET_TAILORING" in codes(schema.validate("I.A", frame("I.A", [ia2]), config=cat3_agg))


def test_encumbrance_rules(firm) -> None:
    """Proves that an encumbered asset record (I.A.7) without encumbrance details is flagged."""
    ia7 = {"product": "I.A.7", "market_value": 10.0, "lendable_value": 0.0, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q",
           "treasury_control": "N", "accounting_designation": "Available-for-Sale", "currency": "USD"}
    assert "E_ENCUMBRANCE" in codes(schema.validate("I.A", frame("I.A", [ia7]), config=firm))


def test_internal_counterparty_master(firm) -> None:
    """Proves that an internal record naming an affiliate not in the firm configuration is flagged."""
    rec = {**GOOD_OD, "internal": "Y", "internal_counterparty": "UNKNOWN AFFILIATE"}
    assert "E_INTERNAL_COUNTERPARTY" in codes(schema.validate("O.D", frame("O.D", [rec]), config=firm))


def test_sb5_sign(firm) -> None:
    """Proves that an S.B.5 adjustment with the wrong sign is flagged."""
    rec = {"product": "S.B.5", "maturity_amount": 10.0, "maturity_bucket": "Day 7", "collection_reference": "I.S", "product_reference": "I.S.1",
           "counterparty": "Broker-Dealer", "collateral_class": "A-1-Q", "currency": "USD"}
    assert "E_SB5_SIGN" in codes(schema.validate("S.B", frame("S.B", [rec]), config=firm))


def test_duplicate_rows_warn(firm) -> None:
    """Proves that two identical records give a duplicate warning."""
    f = schema.validate("O.D", frame("O.D", [GOOD_OD, GOOD_OD]), config=firm)
    assert any(x.code == "W_DUPLICATE_ELEMENT" for x in f)


def test_unknown_table() -> None:
    """Proves that an unknown table name gives E_UNKNOWN_TABLE."""
    assert codes(schema.validate("X.Y", pd.DataFrame())) == {"E_UNKNOWN_TABLE"}
