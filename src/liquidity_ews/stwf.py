"""Compute weighted short-term wholesale funding (wSTWF, FR Y-15 Schedule G, 12 CFR 217.406) from one FR 2052a snapshot.

Plain-English summary:
    wSTWF measures how much of the firm's funding is short-term wholesale
    funding, weighted so that shorter and less secure funding counts more. It
    matters here because the average wSTWF decides the firm's category
    thresholds ($50bn, $75bn), and therefore the LCR outflow adjustment
    percentage (OAP) and the NSFR RSF adjustment percentage.

    What goes in: one day's snapshot and the firm configuration. What comes
    out: a ``StwfResult``: the total, a grid of FR Y-15 item x column (amount,
    weight, weighted amount) and the record-level rows.

    What it deliberately does not do: it does not change the firm's category.
    The thresholds keep using the configured ``avg_wstwf_bn`` in
    ``config/firm.yaml``, so a noisy daily estimate cannot flip the OAP
    (Decision D-59).

Regulatory basis:
    Amounts come from the App VII rows of ``stwf_mapping.csv`` (plus INFO rows
    of ``supplementary_rules.csv``); weights are the §217.406 Table 1 weights
    already held in the CSV ``factor`` column (spec 03 §13). Item 1.d
    (STWF-09, firm short positions) has no column split in App VII: the
    record's own maturity column gets the Category 1 weight (spec 03 §13
    [JUDGMENT], Decisions D-58, D-153). The FR 2052a "180 - 270 Days" bucket
    straddles columns C and D and is assigned to column C (conservative,
    register Q-011, Decision D-153); the column D figure is reported in a
    finding as the other end of the range. Intragroup funding between consolidated
    entities is excluded (Y-15 is consolidated).

    The daily figure is an early-warning estimate. The binding average wSTWF
    (§249.3) is the four-quarter average of filed FR Y-15 values;
    :func:`rolling_average` gives a daily-data proxy (Decision D-59).

How it fits:
    Called with the LCR and NSFR by the ``ratios`` command, by
    :mod:`liquidity_ews.history` and by the workbook tables (the workbook
    recomputes wSTWF with live formulas).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from . import buckets, reference_data, rules
from .common import Finding, add_usd, findings_frame, intragroup_mask
from .config import FirmConfig

# FR Y-15 Schedule G item -> §217.406 Table 1 category (1 = least risky funding).
#: §217.406 Table 1 weights by category and column.
#: Columns A-D are remaining maturity: A <= 30 days (or no maturity), B 31-90,
#: C 91-180, D 181-365 days. Example: category 3, column B -> 0.50.
#: Note: the weights are read from ``reference/regulatory_parameters.csv``
#: (``stwf_weight_category<n>_column_<x>``), a second source beside the ``factor``
#: column of ``reference/stwf_mapping.csv``. The mapping CSV drives the
#: calculation; this table cross-checks it (see the AssertionError in
#: ``compute_stwf``) and weights item 1.d.
CATEGORY_OF_ITEM = {"1.a": 1, "1.b": 1, "1.c": 1, "1.d": 1, "2.a": 2, "2.b": 2, "3.a": 3, "3.b": 3, "3.c": 3, "4": 4}
COLUMNS = ("A", "B", "C", "D")
# Reading tip: the nested comprehension builds {1: (wA, wB, wC, wD), 2: (...), ...}:
# for each category k, a tuple (an unchangeable list) of its four column weights.
WEIGHTS = {k: tuple(reference_data.parameter(f"stwf_weight_category{k}_column_{c.lower()}") for c in COLUMNS) for k in (1, 2, 3, 4)}


def column_of_bucket(label: object) -> str | None:
    """Y-15 column of a 2052a maturity bucket (spec 03 §13 tokens; Open -> A); None beyond one year.

    Example: "Day 12" -> "A"; "61 - 67 Days" -> "B"; ">= 1 Yr <= 2 Yr" -> None.
    A missing bucket counts as "no maturity" and goes to column A.
    """
    # The type hint ``str | None`` (a type union) says the result is a column letter or None.
    if not isinstance(label, str) or not label:
        return "A"
    for col, tok in zip(COLUMNS, ("LE_30D", "D31_90", "D91_180", "D181_365")):
        if label in buckets.STWF_TOKENS[tok]:
            return col
    return None


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour to the definition below); it makes the class a dataclass (a simple
# named container for related fields).
@dataclass
class StwfResult:
    """One wSTWF calculation: total (USD mn), the item x column grid, record rows and findings."""

    as_of: str
    total: float
    table: pd.DataFrame  # item x column: amount_usd, weight, weighted_usd
    records: pd.DataFrame
    findings: list[Finding]

    def summary(self) -> dict[str, object]:
        """Headline numbers: total wSTWF, unweighted total, and the weighted amount per FR Y-15 item."""
        out: dict[str, object] = {"as_of": self.as_of, "wstwf": self.total, "stwf_unweighted": float(self.table["amount_usd"].sum())}
        for item, g in self.table.groupby("item"):
            out[f"wstwf_{item}"] = float(g["weighted_usd"].sum())
        return out

    def frames(self) -> dict[str, pd.DataFrame]:
        """Tables for files and the workbook, keyed by name."""
        return {"stwf_table": self.table, "stwf_records": self.records, "stwf_findings": findings_frame(self.findings)}


def compute_stwf(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, evaluation: rules.EvaluationResult | None = None, as_of: str | None = None) -> StwfResult:
    """Compute the daily wSTWF of one snapshot.

    Inputs: the snapshot (table name -> DataFrame), the firm configuration, an
    optional shared rule evaluation and the as-of date. Output: a ``StwfResult``.
    Example: 1,000 of unsecured wholesale funding from a bank (item 3.c,
    category 3) maturing in 20 days (column A) weighs 0.75 x 1,000 = 750.
    """
    findings: list[Finding] = []
    # Step 1: match records to the App VII rules (unless already done).
    if evaluation is None:
        evaluation = rules.evaluate(snapshot, rules.RuleContext.from_config(firm), ["STWF"], supplementary=True)
    m = evaluation.matches
    m = m[(m["framework"] == "STWF") & m["active"] & (m["component"] == "STWF")].copy()
    # Step 2: exclude intragroup funding (Y-15 is consolidated) and rows with no amount.
    ig = intragroup_mask(m, firm)
    if ig.any():
        findings.append(Finding("info", "INTRAGROUP_EXCLUDED", f"{int(ig.sum())} intragroup STWF rows excluded (consolidated Y-15)", float(m.loc[ig, "amount"].sum()), "FR Y-15 Schedule G instructions"))
        m = m[~ig]
    miss = m["amount_missing"].astype(bool)
    if miss.any():
        findings.append(Finding("error", "AMOUNT_MISSING", f"{int(miss.sum())} STWF rows lack an amount; excluded", None, ""))
        m = m[~miss]
    # Step 3: item 1.d: column from the record's own maturity (spec 03 §13 [JUDGMENT], Decision D-58).
    # The weight is the Category 1 weight for that column; beyond one year it is 0.
    sel = m["stwf_item"].eq("1.d")
    if sel.any():
        cols = m.loc[sel, "maturity_bucket"].map(column_of_bucket)
        beyond = cols.isna()
        if beyond.any():
            findings.append(Finding("info", "STWF_1D_BEYOND_1Y", f"{int(beyond.sum())} item 1.d short positions with maturity > 1 year carry no weight", float(m.loc[sel, "amount"][beyond].sum()), "§217.406(a)"))
        m.loc[sel, "stwf_column"] = cols
        w = cols.map(lambda c: WEIGHTS[1][COLUMNS.index(c)] if isinstance(c, str) else 0.0)
        m.loc[sel, "factor"] = w
        m.loc[sel, "weighted_amount"] = m.loc[sel, "amount"] * w
    # Step 4: convert to USD (fixed synthetic FX rates, Decision D-41) and keep the record columns.
    m = add_usd(m, ("amount", "weighted_amount"))
    recs = m[["rule_id", "table", "record_id", "product", "counterparty", "collateral_class", "maturity_bucket", "currency", "stwf_item", "stwf_column", "amount_usd", "factor", "weighted_amount_usd"]].rename(columns={"weighted_amount_usd": "weighted_usd", "factor": "weight"}).reset_index(drop=True)
    # Step 4b: the "180 - 270 Days" bucket is in column C (D-153). Report what
    # wSTWF would be with it in column D, so the C-versus-D range is visible.
    # Example: 1,000 of category 3 funding at 180 - 270 days weighs 0.25 x 1,000 = 250
    # in column C and 0.10 x 1,000 = 100 in column D: the range is 150.
    st = recs[recs["maturity_bucket"] == buckets.STRADDLE_BUCKET_C_D]
    if not st.empty:
        cat = st["stwf_item"].map(CATEGORY_OF_ITEM)
        w_c = cat.map(lambda k: WEIGHTS[k][2])
        w_d = cat.map(lambda k: WEIGHTS[k][3])
        delta = float((st["amount_usd"] * (w_c - w_d)).sum())
        findings.append(Finding("info", "STWF_180_270_IN_COLUMN_C", f"{len(st)} records in the 180 - 270 Days bucket weighted in column C (91 to 180 days); "
                                f"in column D wSTWF would be {delta:,.1f} lower (D-153)", delta, "§217.406 Table 1"))
    # Step 5: the full Schedule G grid (every item x column, even if empty), then
    # the record amounts summed into it. ``merge(..., how="left")`` is a lookup that
    # keeps every grid cell, like a VLOOKUP that leaves blanks where nothing matches.
    grid = pd.DataFrame([(i, c, WEIGHTS[CATEGORY_OF_ITEM[i]][k]) for i in CATEGORY_OF_ITEM for k, c in enumerate(COLUMNS)], columns=["item", "column", "weight"])
    agg = recs.groupby(["stwf_item", "stwf_column"], as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("record_id", "size")).rename(columns={"stwf_item": "item", "stwf_column": "column"})
    table = grid.merge(agg, on=["item", "column"], how="left").fillna({"amount_usd": 0.0, "weighted_usd": 0.0, "n_records": 0})
    table["category"] = table["item"].map(CATEGORY_OF_ITEM)
    # Step 6: control. Amount x Table 1 weight must equal the weighted amount
    # built from the CSV factors; a difference means the CSV and the rule disagree.
    chk = np.abs(table["amount_usd"] * table["weight"] - table["weighted_usd"]).max()
    if chk > 1e-6:
        raise AssertionError(f"STWF weights in stwf_mapping.csv disagree with §217.406 Table 1 (max diff {chk})")
    return StwfResult(as_of=str(as_of or firm.as_of_date), total=float(table["weighted_usd"].sum()), table=table, records=recs, findings=findings)


def rolling_average(series: pd.Series) -> pd.DataFrame:
    """Proxy for the §249.3 average wSTWF from a daily series indexed by date (D-59).

    Each calendar quarter's value = mean of that quarter's month-end (last
    available business day of each month) values; the average is over the four
    most recent *complete* quarters, or over the quarters available if fewer.

    Input: a Series (one column of values) of daily wSTWF indexed by date.
    Output: a table with, for each date, the daily value, the number of
    quarters used and the average estimate.
    Example: on 2026-12-10 the complete quarters are 2025Q4 to 2026Q3; if
    their values are 58, 60, 61 and 61 ($bn), the estimate is 60.
    """
    s = series.copy()
    s.index = pd.to_datetime(s.index)
    s = s.sort_index()
    # Step 1: last value of each month, then the mean of the three month-ends in each quarter.
    month_end = s.groupby(s.index.to_period("M")).last()
    quarter = month_end.groupby(month_end.index.asfreq("Q")).mean()
    # Step 2: for each date, average the up to four most recent complete quarters before it.
    out = []
    for d in s.index:
        q_now = pd.Period(d, "Q")
        done = quarter[quarter.index < q_now].tail(4)
        out.append({"date": d.date().isoformat(), "wstwf": float(s.loc[d]), "quarters_used": len(done),
                    "avg_wstwf_estimate": float(done.mean()) if len(done) else np.nan})
    return pd.DataFrame(out)
