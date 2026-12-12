"""Deterministic driver attribution (spec 04 B.3.2).

The change of an indicator's attribution base (:data:`liquidity_ews.ews.metrics.BASES`) between
t and t-k (k = 1 and 5 business days) is decomposed by each dimension of
:data:`~liquidity_ews.ews.metrics.DIMS` (table, product, counterparty type, currency, maturity
bucket, indicator-specific detail):

* additive base S: contribution of group g = S_g(t) - S_g(t-k); the contributions sum exactly to
  ΔS (residual shown, numerically 0);
* ratio R = N / D: two-factor decomposition, contribution of g = ΔN_g / D0 - N0 ΔD_g / D0^2;
  the residual ΔR - Σ contributions (the second-order term) is an explicit row.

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

TOP_N = 5
COLUMNS = ["date", "compare_date", "lag", "indicator_id", "kind", "dimension", "group", "rank", "delta_numerator", "delta_denominator",
           "contribution", "share_of_change", "base_value", "prior_base_value", "total_change"]


def aggregate(components: pd.DataFrame) -> pd.DataFrame:
    """Sum the component rows by side x dimension x group (what is kept per date for attribution)."""
    parts = []
    for d in DIMS:
        g = components.groupby(["side", d], dropna=False)["value"].sum().reset_index().rename(columns={d: "group"})
        g.insert(1, "dimension", d)
        parts.append(g)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["side", "dimension", "group", "value"])


def _totals(a: pd.DataFrame, side: str) -> float:
    x = a[(a["side"] == side) & (a["dimension"] == DIMS[0])]
    return float(x["value"].sum())


def attribute(ind: str, cur: pd.DataFrame, prev: pd.DataFrame, date: str, compare_date: str, lag: int, top_n: int = TOP_N) -> pd.DataFrame:
    """Attribution table of one indicator between ``compare_date`` (prev) and ``date`` (cur); inputs from :func:`aggregate`."""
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
    a = att[(att["lag"] == lag) & (att["dimension"] == dimension) & (att["rank"] >= 1)]
    a = a[~a["group"].astype(str).isin(UNINFORMATIVE_GROUPS)]
    if a.empty:
        return None
    r = a.sort_values("rank").iloc[0]
    return {"dimension": dimension, "group": r["group"], "contribution": float(r["contribution"]), "share_of_change": float(r["share_of_change"]) if pd.notna(r["share_of_change"]) else None}


def attribution_ref(att: pd.DataFrame) -> str:
    """SHA-256 of the attribution table (B.3.5 ``attribution_ref``)."""
    a = att.copy()
    num = a.select_dtypes("number").columns
    a[num] = a[num].round(10)
    return hashlib.sha256(a.to_csv(index=False).encode()).hexdigest()
