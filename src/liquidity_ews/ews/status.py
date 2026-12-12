"""Indicator status, overall EWS state and escalation tier (spec 04 B.1, B.3.6).

* Each indicator gets the **worst** status of its rules, evaluated BREACH, RED, AMBER; GREEN when
  at least one of its rule metrics is available and none fires; ``N/A`` when no rule metric is
  available yet (insufficient history); ``NOT_PROVIDED`` for a manual market input that was not
  supplied (never GREEN).
* **BREACH** is separate from RED: LCR or NSFR below 100%, actual or projected, where the firm is
  subject to the rule (``requires`` metric = 1). For a firm that is not subject, the same test
  gives RED, labelled as the internal LCR / NSFR-equivalent.
* Overall state (B.3.6): BREACH if any indicator is in BREACH; RED if any is RED or 3 or more are
  AMBER in one category; AMBER if any is AMBER; GREEN if all computed indicators are GREEN.
  Indicators that are N/A or NOT_PROVIDED are counted and listed, never treated as GREEN.
* The escalation tier says who is notified; the system **never declares a CFP stage** - the
  ``cfp_stage_*`` fields are only filled from human review records (:mod:`liquidity_ews.review`).
"""

from __future__ import annotations

import json
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import reference_data
from .thresholds import NOT_AVAILABLE, NOT_PROVIDED, SEVERITY, ThresholdSet
from .trend import col

#: B.3.6 tiers (illustrative; must align with the firm's approved CFP, 252.34(f)(2)(ii)(C)).
TIERS = {
    "GREEN": {"escalation_tier": 0, "notify": "Daily dashboard", "authority": "None",
              "sla_hours": None},
    "AMBER": {"escalation_tier": 1, "notify": "Treasury and Liquidity Risk the same day; ALCO weekly summary",
              "authority": "Treasurer acknowledges", "sla_hours": 8},
    "RED": {"escalation_tier": 2, "notify": "Treasurer and Head of Liquidity Risk within 2 hours; CRO the same day",
            "authority": "CRO / ALCO decides whether to recommend CFP invocation", "sla_hours": 2},
    "BREACH": {"escalation_tier": 3, "notify": "Event management team, CEO/CFO, risk committee; regulatory notification process (249.40 / 249.110)",
               "authority": "Decision-makers named in the CFP; the system only records the decision", "sla_hours": 1},
}
MARKET_IDS = ("EWI-X1", "EWI-X2", "EWI-X3", "EWI-X4")


def catalogue() -> pd.DataFrame:
    cat = reference_data.load("indicators").copy()
    return cat


def main_category(cat: str) -> str:
    return str(cat).split(" - ")[0].split(" / ")[0].strip()


def evaluate_indicator(ts: ThresholdSet, ind: str, row: Mapping[str, float]) -> dict[str, Any]:
    """Status of one indicator on one date from its metric values ``row`` (``{"<ind>|<metric>": value}``)."""
    spec = ts.indicator(ind)
    rules = ts.for_indicator(ind)
    fired, notes = [], []
    available = False
    for m in spec.get("available_metrics", []) or []:
        x = row.get(col(ind, m), np.nan)
        if x is not None and x == x:
            available = True
    for r in rules:
        x = row.get(col(ind, r.metric), np.nan)
        if x is not None and x == x:
            available = True
        if not r.fires(x):
            continue
        status = r.status
        if status == "BREACH" and r.requires:
            subj = row.get(col(ind, r.requires), 1.0)
            if not (subj == subj and float(subj) >= 1.0):
                status = "RED"
                notes.append(f"{r.rule_id}: firm not subject - internal {'LCR' if 'lcr' in r.metric else 'NSFR'}-equivalent, RED not BREACH")
        fired.append((status, r))
    manual = spec.get("source") == "manual"
    if fired:
        worst = max(SEVERITY[s] for s, _ in fired)
        status = next(s for s, _ in fired if SEVERITY[s] == worst)
        top = [r for s, r in fired if s == status]
        rule_fired = "; ".join(r.describe() for r in top)
    elif available:
        status, rule_fired = "GREEN", "no rule fired"
    else:
        status = NOT_PROVIDED if manual else NOT_AVAILABLE
        rule_fired = "manual input not provided" if manual else "insufficient history for every rule"
    pm = spec.get("primary_metric")
    return {"indicator_id": ind, "status": status, "rule_fired": rule_fired,
            "rules_fired": ",".join(r.rule_id for _, r in fired), "notes": "; ".join(notes),
            "primary_metric": pm, "value": row.get(col(ind, pm), np.nan) if pm else np.nan,
            "display": spec.get("display", "ratio"), "source": "manual input" if manual else "computed (FR 2052a / engines)",
            "thresholds_applied": json.dumps(ts.applied(ind), sort_keys=True)}


def evaluate(W: pd.DataFrame, ts: ThresholdSet) -> pd.DataFrame:
    """Tidy status history: one row per date x indicator (catalogue + manual market indicators)."""
    cat = catalogue().set_index("id")
    rows = []
    ids = ts.indicator_ids()
    for d, r in W.sort_index().iterrows():
        rd = r.to_dict()
        for ind in ids:
            e = evaluate_indicator(ts, ind, rd)
            spec = ts.indicator(ind)
            e["date"] = d
            e["name"] = cat.loc[ind, "name"] if ind in cat.index else spec.get("name", ind)
            e["category"] = cat.loc[ind, "category"] if ind in cat.index else spec.get("category", "Market (manual input)")
            rows.append(e)
    out = pd.DataFrame(rows)
    out["main_category"] = out["category"].map(main_category)
    out = out.sort_values(["indicator_id", "date"]).reset_index(drop=True)
    g = out.groupby("indicator_id")
    out["prior_status"] = g["status"].shift(1)
    out["prior_value"] = g["value"].shift(1)
    out["status_changed"] = out["prior_status"].notna() & (out["status"] != out["prior_status"])
    out["flagged"] = out["status"].isin(["AMBER", "RED", "BREACH"])
    cols = ["date", "indicator_id", "name", "category", "main_category", "source", "status", "prior_status", "status_changed", "flagged",
            "primary_metric", "display", "value", "prior_value", "rule_fired", "rules_fired", "notes", "thresholds_applied"]
    return out[cols].sort_values(["date", "indicator_id"]).reset_index(drop=True)


def overall(status: pd.DataFrame, three_amber_rule: bool = True) -> pd.DataFrame:
    """Overall EWS state and escalation tier per date (B.3.6)."""
    rows = []
    for d, g in status.groupby("date"):
        cnt = g["status"].value_counts().to_dict()
        reasons = []
        amb = g[g["status"] == "AMBER"].groupby("main_category").size()
        cat3 = [c for c, n in amb.items() if n >= 3]
        if cnt.get("BREACH"):
            st = "BREACH"
            reasons.append("breach: " + ", ".join(g.loc[g["status"] == "BREACH", "indicator_id"]))
        elif cnt.get("RED") or (three_amber_rule and cat3):
            st = "RED"
            if cnt.get("RED"):
                reasons.append("red: " + ", ".join(g.loc[g["status"] == "RED", "indicator_id"]))
            if cat3:
                reasons.append("3+ ambers in category: " + ", ".join(cat3))
        elif cnt.get("AMBER"):
            st = "AMBER"
            reasons.append("amber: " + ", ".join(g.loc[g["status"] == "AMBER", "indicator_id"]))
        else:
            st = "GREEN"
        miss = g.loc[g["status"].isin([NOT_PROVIDED, NOT_AVAILABLE]), "indicator_id"].tolist()
        t = TIERS[st]
        rows.append({"date": d, "overall_state": st, "escalation_tier": t["escalation_tier"], "notify": t["notify"], "authority": t["authority"],
                     "sla_hours": t["sla_hours"], "n_green": cnt.get("GREEN", 0), "n_amber": cnt.get("AMBER", 0), "n_red": cnt.get("RED", 0),
                     "n_breach": cnt.get("BREACH", 0), "n_not_available": cnt.get(NOT_AVAILABLE, 0), "n_not_provided": cnt.get(NOT_PROVIDED, 0),
                     "not_green_not_computed": ", ".join(miss), "reasons": " | ".join(reasons),
                     "cfp_stage_declared": None, "cfp_stage_note": "the system never declares a CFP stage; see the review log for human-entered stages"})
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def timeline(status: pd.DataFrame, start: str | None = None) -> pd.DataFrame:
    """First date each indicator reached AMBER (or worse), RED (or worse) and BREACH, on or after ``start``."""
    s = status if start is None else status[status["date"] >= start]
    rows = []
    for ind, g in s.sort_values("date").groupby("indicator_id"):
        sev = g["status"].map(SEVERITY)
        first = lambda m: g.loc[m, "date"].min() if m.any() else None  # noqa: E731
        rows.append({"indicator_id": ind, "name": g["name"].iloc[0], "category": g["category"].iloc[0], "first_amber": first(sev >= 1),
                     "first_red": first(sev >= 2), "first_breach": first(sev >= 3), "days_amber_or_worse": int((sev >= 1).sum()),
                     "days_red_or_worse": int((sev >= 2).sum()), "status_last": g["status"].iloc[-1]})
    t = pd.DataFrame(rows)
    return t.sort_values(["first_amber", "indicator_id"], na_position="last").reset_index(drop=True)
