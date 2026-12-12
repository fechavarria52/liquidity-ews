"""Deterministic driver attribution (spec 04 B.3.2).

Plain-English summary:
    When an indicator moves, reviewers want to know why. This module splits the
    change of each indicator between two dates (one and five business days apart)
    into contributions by table, product, counterparty type, currency, maturity
    bucket and an indicator-specific detail. "Deterministic" means it is pure
    arithmetic: the same inputs always give the same table, and nothing is
    estimated or drafted by AI.

    Input: the component tables built by :mod:`liquidity_ews.ews.metrics` for the
    two dates. Output: one attribution table per indicator, where the kept groups,
    "(other groups)" and "(residual)" add up exactly to the total change.

Regulatory basis:
    Spec 04 B.3.2 (attribution) and B.3.5 (attribution reference hash); method
    recorded as Decision D-100 in docs/decisions.md.

How it fits:
    Called by :mod:`liquidity_ews.ews.run` for flagged or changed indicators; the
    explanation layer (:mod:`liquidity_ews.explain`) receives only this aggregated
    table, never record-level data (B.3.3).

The change of an indicator's attribution base (:data:`liquidity_ews.ews.metrics.BASES`) between
t and t-k (k = 1 and 5 business days) is decomposed by each dimension of
:data:`~liquidity_ews.ews.metrics.DIMS` (table, product, counterparty type, currency, maturity
bucket, indicator-specific detail):

* additive base S: contribution of group g = S_g(t) - S_g(t-k); the contributions sum exactly to
  ΔS (residual shown, numerically 0);
* ratio R = N / D: two-factor decomposition, contribution of g = ΔN_g / D0 - N0 ΔD_g / D0^2;
  the residual ΔR - Σ contributions (the second-order term) is an explicit row.

  Worked example (ratio): LCR goes from N0 / D0 = 120 / 100 = 1.20 to 126 / 105 = 1.20.
  A group whose HQLA rose by 6 contributes 6 / 100 = +0.06; a group whose outflows
  rose by 5 contributes -120 x 5 / 100^2 = -0.06; the residual is
  0 - (0.06 - 0.06) = 0.00 here (small, second order, in general).

For each date, lag and dimension the top 5 groups by |contribution| are kept, the rest is summed in an
``(other groups)`` row and the residual is a ``(residual)`` row, so every kept table adds up to the
total change. Computed before, and independently of, any explanation drafting; the explanation layer
receives only this table (B.3.3).
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from .metrics import BASES, DIMS

# Number of largest groups kept per dimension; the rest are summed into "(other groups)".
TOP_N = 5
# Column order of the attribution table.
COLUMNS = ["date", "compare_date", "lag", "indicator_id", "kind", "dimension", "group", "rank", "delta_numerator", "delta_denominator",
           "contribution", "share_of_change", "base_value", "prior_base_value", "total_change"]


def aggregate(components: pd.DataFrame) -> pd.DataFrame:
    """Sum the component rows by side x dimension x group (what is kept per date for attribution).

    Example: component rows (N, product I.A.1, 50) and (N, product I.A.1, 30) become
    one row (N, dimension "product", group "I.A.1", 80).

    Reading tip: ``df.groupby([...])["value"].sum()`` groups rows sharing the same
    values in the listed columns and adds up "value" within each group, like a
    pivot table in a spreadsheet.
    """
    parts = []
    for d in DIMS:
        g = components.groupby(["side", d], dropna=False)["value"].sum().reset_index().rename(columns={d: "group"})
        g.insert(1, "dimension", d)
        parts.append(g)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["side", "dimension", "group", "value"])


def _totals(a: pd.DataFrame, side: str) -> float:
    """Total of one side (N, D or S), read from one dimension only so that rows are not counted six times."""
    x = a[(a["side"] == side) & (a["dimension"] == DIMS[0])]
    return float(x["value"].sum())


def attribute(ind: str, cur: pd.DataFrame, prev: pd.DataFrame, date: str, compare_date: str, lag: int, top_n: int = TOP_N) -> pd.DataFrame:
    """Attribution table of one indicator between ``compare_date`` (prev) and ``date`` (cur); inputs from :func:`aggregate`.

    Why: spec 04 B.3.2 and Decision D-100. For an additive base S the contribution
    of a group is its own change. For a ratio N / D it is the first-order term
    ΔN_g / D0 - N0 x ΔD_g / D0^2, and the second-order remainder is shown as a
    "(residual)" row so that the table always adds up to the total change.
    Example (additive): deposits fall from 1,000 to 950; retail fell by 40 and
    wholesale by 10; contributions -40 and -10, residual 0.
    """
    # Step 1: base values at both dates and the total change.
    kind = BASES[ind]["kind"]
    rows = []
    if kind == "ratio":
        n1, d1, n0, d0 = _totals(cur, "N"), _totals(cur, "D"), _totals(prev, "N"), _totals(prev, "D")
        if not d0 or not d1:
            return pd.DataFrame(columns=COLUMNS)
        r1, r0 = n1 / d1, n0 / d0
    else:
        r1, r0 = _totals(cur, "S"), _totals(prev, "S")
        n0 = d0 = None
    total = r1 - r0
    # Step 2: for each dimension, line up groups present on either date (missing = 0)
    # and compute each group's contribution.
    # Reading tip: ``pivot_table`` turns rows into a grid, here one row per group and
    # one column per side (N, D or S).
    for dim in DIMS:
        c = cur[cur["dimension"] == dim].pivot_table(index="group", columns="side", values="value", aggfunc="sum")
        p = prev[prev["dimension"] == dim].pivot_table(index="group", columns="side", values="value", aggfunc="sum")
        idx = c.index.union(p.index)
        c, p = c.reindex(idx).fillna(0.0), p.reindex(idx).fillna(0.0)
        if kind == "ratio":
            dn = c.get("N", 0.0) - p.get("N", 0.0)
            dd = c.get("D", 0.0) - p.get("D", 0.0)
            dn = dn if isinstance(dn, pd.Series) else pd.Series(dn, index=idx)
            dd = dd if isinstance(dd, pd.Series) else pd.Series(dd, index=idx)
            contrib = dn / d0 - n0 * dd / d0 ** 2
        else:
            ds = c.get("S", 0.0) - p.get("S", 0.0)
            dn = ds if isinstance(ds, pd.Series) else pd.Series(ds, index=idx)
            dd = pd.Series(np.nan, index=idx)
            contrib = dn
        df = pd.DataFrame({"group": idx.astype(str), "delta_numerator": dn.to_numpy(), "delta_denominator": dd.to_numpy(), "contribution": contrib.to_numpy()})
        # Step 3: rank by size of contribution (ignoring sign), keep the top N, sum
        # the rest into "(other groups)" and add the "(residual)" row.
        df = df.reindex(df["contribution"].abs().sort_values(ascending=False).index).reset_index(drop=True)
        top, rest = df.iloc[:top_n].copy(), df.iloc[top_n:]
        top["rank"] = np.arange(1, len(top) + 1)
        extra = []
        if len(rest):
            extra.append({"group": "(other groups)", "delta_numerator": rest["delta_numerator"].sum(), "delta_denominator": rest["delta_denominator"].sum(min_count=1),
                          "contribution": rest["contribution"].sum(), "rank": 0})
        resid = total - float(df["contribution"].sum())
        extra.append({"group": "(residual)", "delta_numerator": np.nan, "delta_denominator": np.nan, "contribution": resid, "rank": 0})
        t = pd.concat([top, pd.DataFrame(extra)], ignore_index=True)
        t["dimension"] = dim
        rows.append(t)
    out = pd.concat(rows, ignore_index=True)
    out["share_of_change"] = out["contribution"] / total if total else np.nan
    out["date"], out["compare_date"], out["lag"], out["indicator_id"], out["kind"] = date, compare_date, lag, ind, kind
    out["base_value"], out["prior_base_value"], out["total_change"] = r1, r0, total
    return out[COLUMNS]


#: groups that do not name a driver (missing dimension value, the aggregate of the tail)
UNINFORMATIVE_GROUPS = ("n/a", "NA", "nan", "None", "(other groups)")


def top_driver(att: pd.DataFrame, lag: int = 1, dimension: str = "product") -> dict | None:
    """Return the largest named driver for one lag and dimension, or None.

    Groups that name nothing ("n/a", "(other groups)") are skipped. Output example:
    ``{"dimension": "product", "group": "O.D.6", "contribution": -0.031,
    "share_of_change": 0.74}``. It feeds the "top driver" column of the status
    table.
    """
    a = att[(att["lag"] == lag) & (att["dimension"] == dimension) & (att["rank"] >= 1)]
    a = a[~a["group"].astype(str).isin(UNINFORMATIVE_GROUPS)]
    if a.empty:
        return None
    r = a.sort_values("rank").iloc[0]
    return {"dimension": dimension, "group": r["group"], "contribution": float(r["contribution"]), "share_of_change": float(r["share_of_change"]) if pd.notna(r["share_of_change"]) else None}


def attribution_ref(att: pd.DataFrame) -> str:
    """SHA-256 of the attribution table (B.3.5 ``attribution_ref``).

    A hash (a short fingerprint of the table's contents; any change to the table
    changes it) lets a reviewer or an explanation record point to exactly this
    attribution. Numbers are rounded to 10 decimals first so that tiny floating
    point noise does not change the fingerprint.
    """
    a = att.copy()
    num = a.select_dtypes("number").columns
    a[num] = a[num].round(10)
    return hashlib.sha256(a.to_csv(index=False).encode()).hexdigest()
