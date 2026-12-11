"""Weighted short-term wholesale funding (FR Y-15 Schedule G, 12 CFR 217.406) from one FR 2052a snapshot.

Amounts come from the App VII rows of ``stwf_mapping.csv`` (plus INFO rows of
``supplementary_rules.csv``); weights are the §217.406 Table 1 weights already
held in the CSV ``factor`` column (spec 03 §13). Item 1.d (STWF-09, firm short
positions) has no column split in App VII: the record's own maturity column
gets the Category 1 weight (spec 03 §13 [JUDGMENT], D-58). Intragroup funding
between consolidated entities is excluded (Y-15 is consolidated).

The daily figure is an early-warning estimate. The binding average wSTWF
(§249.3) is the four-quarter average of filed FR Y-15 values; :func:`rolling_average`
gives a daily-data proxy (D-59).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from . import buckets, rules
from .common import Finding, add_usd, findings_frame, intragroup_mask
from .config import FirmConfig

#: §217.406 Table 1 weights by category and column.
CATEGORY_OF_ITEM = {"1.a": 1, "1.b": 1, "1.c": 1, "1.d": 1, "2.a": 2, "2.b": 2, "3.a": 3, "3.b": 3, "3.c": 3, "4": 4}
WEIGHTS = {1: (0.25, 0.10, 0.0, 0.0), 2: (0.50, 0.25, 0.10, 0.0), 3: (0.75, 0.50, 0.25, 0.10), 4: (1.0, 0.75, 0.50, 0.25)}
COLUMNS = ("A", "B", "C", "D")


def column_of_bucket(label: object) -> str | None:
    """Y-15 column of a 2052a maturity bucket (spec 03 §13 tokens; Open -> A); None beyond one year."""
    if not isinstance(label, str) or not label:
        return "A"
    for col, tok in zip(COLUMNS, ("LE_30D", "D31_90", "D91_180", "D181_365")):
        if label in buckets.STWF_TOKENS[tok]:
            return col
    return None


@dataclass
class StwfResult:
    as_of: str
    total: float
    table: pd.DataFrame  # item x column: amount_usd, weight, weighted_usd
    records: pd.DataFrame
    findings: list[Finding]

    def summary(self) -> dict[str, object]:
        out: dict[str, object] = {"as_of": self.as_of, "wstwf": self.total, "stwf_unweighted": float(self.table["amount_usd"].sum())}
        for item, g in self.table.groupby("item"):
            out[f"wstwf_{item}"] = float(g["weighted_usd"].sum())
        return out

    def frames(self) -> dict[str, pd.DataFrame]:
        return {"stwf_table": self.table, "stwf_records": self.records, "stwf_findings": findings_frame(self.findings)}


def compute_stwf(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, evaluation: rules.EvaluationResult | None = None, as_of: str | None = None) -> StwfResult:
    findings: list[Finding] = []
    if evaluation is None:
        evaluation = rules.evaluate(snapshot, rules.RuleContext.from_config(firm), ["STWF"], supplementary=True)
    m = evaluation.matches
    m = m[(m["framework"] == "STWF") & m["active"] & (m["component"] == "STWF")].copy()
    ig = intragroup_mask(m, firm)
    if ig.any():
        findings.append(Finding("info", "INTRAGROUP_EXCLUDED", f"{int(ig.sum())} intragroup STWF rows excluded (consolidated Y-15)", float(m.loc[ig, "amount"].sum()), "FR Y-15 Schedule G instructions"))
        m = m[~ig]
    miss = m["amount_missing"].astype(bool)
    if miss.any():
        findings.append(Finding("error", "AMOUNT_MISSING", f"{int(miss.sum())} STWF rows lack an amount; excluded", None, ""))
        m = m[~miss]
    # item 1.d: column from the record's own maturity (spec 03 §13 [JUDGMENT])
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
    m = add_usd(m, ("amount", "weighted_amount"))
    recs = m[["rule_id", "table", "record_id", "product", "counterparty", "collateral_class", "maturity_bucket", "currency", "stwf_item", "stwf_column", "amount_usd", "factor", "weighted_amount_usd"]].rename(columns={"weighted_amount_usd": "weighted_usd", "factor": "weight"}).reset_index(drop=True)
    grid = pd.DataFrame([(i, c, WEIGHTS[CATEGORY_OF_ITEM[i]][k]) for i in CATEGORY_OF_ITEM for k, c in enumerate(COLUMNS)], columns=["item", "column", "weight"])
    agg = recs.groupby(["stwf_item", "stwf_column"], as_index=False).agg(amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"), n_records=("record_id", "size")).rename(columns={"stwf_item": "item", "stwf_column": "column"})
    table = grid.merge(agg, on=["item", "column"], how="left").fillna({"amount_usd": 0.0, "weighted_usd": 0.0, "n_records": 0})
    table["category"] = table["item"].map(CATEGORY_OF_ITEM)
    chk = np.abs(table["amount_usd"] * table["weight"] - table["weighted_usd"]).max()
    if chk > 1e-6:
        raise AssertionError(f"STWF weights in stwf_mapping.csv disagree with §217.406 Table 1 (max diff {chk})")
    return StwfResult(as_of=str(as_of or firm.as_of_date), total=float(table["weighted_usd"].sum()), table=table, records=recs, findings=findings)


def rolling_average(series: pd.Series) -> pd.DataFrame:
    """Proxy for the §249.3 average wSTWF from a daily series indexed by date (D-59).

    Each calendar quarter's value = mean of that quarter's month-end (last
    available business day of each month) values; the average is over the four
    most recent *complete* quarters, or over the quarters available if fewer.
    """
    s = series.copy()
    s.index = pd.to_datetime(s.index)
    s = s.sort_index()
    month_end = s.groupby(s.index.to_period("M")).last()
    quarter = month_end.groupby(month_end.index.asfreq("Q")).mean()
    out = []
    for d in s.index:
        q_now = pd.Period(d, "Q")
        done = quarter[quarter.index < q_now].tail(4)
        out.append({"date": d.date().isoformat(), "wstwf": float(s.loc[d]), "quarters_used": len(done),
                    "avg_wstwf_estimate": float(done.mean()) if len(done) else np.nan})
    return pd.DataFrame(out)
