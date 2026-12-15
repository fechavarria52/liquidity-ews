"""Indicator status, overall EWS state and escalation tier (spec 04 B.1, B.3.6).

Plain-English summary:
    Takes the metric values for each date, applies the threshold rules from
    config/thresholds.yaml and gives each indicator a status (GREEN, AMBER, RED,
    BREACH, N/A or NOT_PROVIDED). It then rolls the indicators up into one overall
    EWS (early-warning system) state per date and the matching escalation tier
    (who is told, and how fast). It also lists, per indicator, the first date it
    turned amber, red or breach.

    It never declares a CFP (contingency funding plan) stage; only a human can, via
    the review log.

Regulatory basis:
    Spec 04 B.1 and B.3.6; status logic recorded as Decision D-99. BREACH refers to
    the LCR / NSFR minimums (§249.10, §249.100) and the notification process of
    §249.40 / §249.110. Since Decision D-143 (register Q-062) a BREACH carries a
    ``breach_type``: ACTUAL_BREACH (notification obligation), PROJECTED_BREACH
    (BAU projection: escalate for a notification determination) or
    PROJECTED_BREACH_STRESS (monitoring and CFP escalation only). The tier table is illustrative and must align with the
    firm's approved CFP (12 CFR 252.34(f)(2)(ii)(C), as cited below).

How it fits:
    Called by :mod:`liquidity_ews.ews.run` after :mod:`.trend`; its tables are
    written to data/results/ews/ and feed the review queue and the explanation layer.

Details:

* Each indicator gets the **worst** status of its rules, evaluated BREACH, RED, AMBER; GREEN when
  at least one of its rule metrics is available and none fires; ``N/A`` when no rule metric is
  available yet (insufficient history); ``NOT_PROVIDED`` for a manual market input that was not
  supplied (never GREEN).
* **BREACH** is separate from RED: LCR or NSFR below 100%, actual or projected, where the firm is
  subject to the rule (``requires`` metric = 1). For a firm that is not subject, the same test
  gives RED, labelled as the internal LCR / NSFR-equivalent. A Reg YY buffer shortfall (EWI-07)
  is also a regulatory-minimum BREACH, but only on approved ILST parameters; on illustrative
  parameters it is RED for assessment (Decision D-142).
* Overall state (B.3.6): BREACH if any indicator is in BREACH; RED if any is RED or 3 or more are
  AMBER in one category; AMBER if any is AMBER; GREEN if all computed indicators are GREEN.
  Indicators that are N/A or NOT_PROVIDED are counted and listed, never treated as GREEN.
* The escalation tier says who is notified; the system **never declares a CFP stage** - the
  ``cfp_stage_*`` fields are only filled from human review records (:mod:`liquidity_ews.review`).
* **Deposit-baseline use limit** (Decision D-158, counsel register Q-067): while the setting
  ``baseline_use_limit.enabled`` is on, a status that only the deposit-baseline band rules drive
  (EWI-09 / EWI-11) is capped (default AMBER), unless the optional corroboration rule keeps a RED;
  ``status_raw`` keeps the uncapped status beside it, ``use_limit_applied`` marks a capped row, and
  ``cfp_trigger_excluded`` marks a baseline-driven row that does not count towards CFP-trigger
  logic (the 3-ambers RED rule and the ``cfp_trigger`` flag of the review workflow).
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

# Breach types (register Q-062, Decision D-143). The severity stays BREACH (tier 3) for all
# three, so the status vocabulary used by the review queue and the explanation checks is
# unchanged; ``breach_type`` says which obligation follows.
ACTUAL_BREACH = "ACTUAL_BREACH"
PROJECTED_BREACH = "PROJECTED_BREACH"
PROJECTED_BREACH_STRESS = "PROJECTED_BREACH_STRESS"
#: Rule metrics that are projections rather than calculated ratios.
PROJECTED_METRICS = ("lcr_projected_min", "nsfr_projected_min")
#: What each breach type triggers. Cites are those recorded in the counsel register entry Q-062.
BREACH_NOTIFY = {
    ACTUAL_BREACH: "Event management team, CEO/CFO, risk committee; notification obligation: LCR calculated below the minimum on a business day "
                   "(249.40(a); plan after three consecutive business days, 249.40(b)(2)) / NSFR below 1.0 (249.110(a), 10 business days)",
    PROJECTED_BREACH: "Event management team, CEO/CFO, risk committee; escalate the same day for a documented notification determination "
                      "(NSFR: 249.110(a) runs from the date an event has occurred that would cause the shortfall); a projected LCR is not a "
                      "calculated LCR, so no 249.40(a) notification",
    PROJECTED_BREACH_STRESS: "Event management team, CEO/CFO, risk committee; monitoring and CFP escalation only (stress-scenario projection, "
                             "not an occurred event): no notification",
}
# The four manual market indicators (see manual.py).
MARKET_IDS = ("EWI-X1", "EWI-X2", "EWI-X3", "EWI-X4")


def use_limit_settings(settings: Mapping[str, Any] | None) -> dict[str, Any]:
    """The deposit-baseline use-limit settings (``settings.baseline_use_limit`` of config/thresholds.yaml), with defaults.

    Why: Decision D-158 (counsel register Q-067, owner option 3). The use limit is a
    user setting, not a fixed rule; a threshold file without the section has it off.
    Example: ``{"enabled": True, "cap": "AMBER"}`` gives enabled, cap AMBER, no
    corroboration rule, excluded from CFP-trigger logic, indicators EWI-09 / EWI-11.
    """
    u = dict((settings or {}).get("baseline_use_limit") or {})
    return {"enabled": bool(u.get("enabled", False)), "cap": str(u.get("cap", "AMBER")),
            "require_corroboration_for_red": bool(u.get("require_corroboration_for_red", False)),
            "corroborating_indicators": list(u.get("corroborating_indicators") or []),
            "corroboration_min_status": str(u.get("corroboration_min_status", "AMBER")),
            "exclude_from_cfp_trigger": bool(u.get("exclude_from_cfp_trigger", True)),
            "indicators": list(u.get("indicators") or ["EWI-09", "EWI-11"]),
            "rule_metrics": list(u.get("rule_metrics") or ["band_flag", "band_breach_low", "band_breach_extreme"]),
            "remediation_date": u.get("remediation_date")}


def catalogue() -> pd.DataFrame:
    """Return the indicator catalogue (reference/indicators.csv): id, name, category and definition of each EWI."""
    cat = reference_data.load("indicators").copy()
    return cat


def main_category(cat: str) -> str:
    """Main category of an indicator, used by the "3 ambers in one category" rule.

    Example: "Regulatory ratio - trend" gives "Regulatory ratio" and
    "Deposits / contingent" gives "Deposits".
    """
    return str(cat).split(" - ")[0].split(" / ")[0].strip()


def evaluate_indicator(ts: ThresholdSet, ind: str, row: Mapping[str, float]) -> dict[str, Any]:
    """Status of one indicator on one date from its metric values ``row`` (``{"<ind>|<metric>": value}``).

    Why: Decision D-99. The worst fired rule wins (BREACH > RED > AMBER). A BREACH
    rule with ``requires`` (for example ``lcr_subject``) becomes RED when the firm
    is not subject to that ratio. GREEN needs at least one metric available; with
    none, the status is N/A (or NOT_PROVIDED for a manual input), never GREEN.
    Example: LCR 0.98 with rules "AMBER if < 1.10", "BREACH if < 1.00 (requires
    lcr_subject)" and lcr_subject = 1: both fire, BREACH wins.
    """
    # Step 1: is any metric of this indicator available on this date?
    # Reading tip: ``x == x`` is False only for NaN (not a number, the missing-value
    # marker), so it is a compact "is not missing" test.
    spec = ts.indicator(ind)
    rules = ts.for_indicator(ind)
    fired, notes = [], []
    available = False
    for m in spec.get("available_metrics", []) or []:
        x = row.get(col(ind, m), np.nan)
        if x is not None and x == x:
            available = True
    # Step 2: test every rule; downgrade BREACH to RED where the firm is not subject.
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
                if r.requires == "ilst_parameters_approved":
                    # Decision D-142: a buffer shortfall on DRAFT (illustrative) ILST parameters is assessed, not declared.
                    notes.append(f"{r.rule_id}: ILST parameters not approved (illustrative) - Reg YY buffer shortfall RED for assessment as a CFP trigger, not BREACH (D-142)")
                else:
                    notes.append(f"{r.rule_id}: firm not subject - internal {'LCR' if 'lcr' in r.metric else 'NSFR'}-equivalent, RED not BREACH")
        fired.append((status, r))
    # Step 3: pick the worst status among fired rules, else GREEN, else N/A /
    # NOT_PROVIDED. Reading tip: ``next(... for ...)`` returns the first item a
    # generator expression produces.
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
    # Step 3a (Decision D-158): the status this indicator would have without its
    # deposit-baseline band rules, so the use limit can tell a baseline-driven status
    # from one that other rules also support. Equal to ``status`` for other indicators.
    ul = use_limit_settings(ts.settings)
    status_wo = status
    if ind in ul["indicators"]:
        other = [(s_, r) for s_, r in fired if r.metric not in ul["rule_metrics"]]
        if other:
            w = max(SEVERITY[s_] for s_, _ in other)
            status_wo = next(s_ for s_, _ in other if SEVERITY[s_] == w)
        elif fired:
            status_wo = "GREEN"
    pm = spec.get("primary_metric")
    # Step 4 (Decision D-143): for a BREACH, say whether it is actual or projected. An actual
    # rule that fired wins; a projection is "stress" unless the projection scenario is BAU.
    breach_type = None
    if status == "BREACH":
        actual = any(s == "BREACH" and r.metric not in PROJECTED_METRICS for s, r in fired)
        scen = str((ts.settings.get("projection") or {}).get("scenario", "BAU")).upper()
        breach_type = ACTUAL_BREACH if actual else (PROJECTED_BREACH if scen == "BAU" else PROJECTED_BREACH_STRESS)
    return {"indicator_id": ind, "status": status, "rule_fired": rule_fired, "breach_type": breach_type,
            "rules_fired": ",".join(r.rule_id for _, r in fired), "notes": "; ".join(notes), "status_without_baseline": status_wo,
            "primary_metric": pm, "value": row.get(col(ind, pm), np.nan) if pm else np.nan,
            "display": spec.get("display", "ratio"), "source": "manual input" if manual else "computed (FR 2052a / engines)",
            "thresholds_applied": json.dumps(ts.applied(ind), sort_keys=True)}


def evaluate(W: pd.DataFrame, ts: ThresholdSet) -> pd.DataFrame:
    """Tidy status history: one row per date x indicator (catalogue + manual market indicators).

    "Tidy" means one fact per row. Adds the prior day's status and value, whether
    the status changed, and whether it is flagged (AMBER, RED or BREACH).
    Reading tip: ``g["status"].shift(1)`` inside ``groupby("indicator_id")`` takes
    the previous row of the same indicator, so each row sees yesterday's status.
    """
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
    out = apply_use_limit(out, use_limit_settings(ts.settings))
    out = out.sort_values(["indicator_id", "date"]).reset_index(drop=True)
    g = out.groupby("indicator_id")
    out["prior_status"] = g["status"].shift(1)
    out["prior_value"] = g["value"].shift(1)
    out["status_changed"] = out["prior_status"].notna() & (out["status"] != out["prior_status"])
    out["flagged"] = out["status"].isin(["AMBER", "RED", "BREACH"])
    # Consecutive dates (snapshot dates are business days) with an actual BREACH of the same
    # indicator: three or more on the LCR is the 249.40(b)(2) plan trigger (Decision D-143).
    # Reading tip: ``(x != x.shift()).cumsum()`` numbers each unbroken run of equal values.
    act = out["breach_type"].eq(ACTUAL_BREACH)
    run_id = (act != act.groupby(out["indicator_id"]).shift()).cumsum()
    out["consecutive_actual_breach_days"] = act.groupby([out["indicator_id"], run_id]).cumsum().where(act, 0).astype(int)
    plan = act & out["indicator_id"].eq("EWI-01") & (out["consecutive_actual_breach_days"] >= 3)
    out.loc[plan, "notes"] = out.loc[plan, "notes"].map(lambda n: (n + "; " if n else "") + "LCR below the minimum for 3 or more consecutive business days: plan to the Board (249.40(b)(2))")
    cols = ["date", "indicator_id", "name", "category", "main_category", "source", "status", "prior_status", "status_changed", "flagged",
            "primary_metric", "display", "value", "prior_value", "rule_fired", "rules_fired", "notes", "thresholds_applied", "breach_type",
            "consecutive_actual_breach_days", "status_raw", "use_limit_applied", "cfp_trigger_excluded"]
    return out[cols].sort_values(["date", "indicator_id"]).reset_index(drop=True)


def apply_use_limit(st: pd.DataFrame, ul: Mapping[str, Any]) -> pd.DataFrame:
    """Cap statuses that only the deposit-baseline band rules drive, keeping the raw status beside the capped one.

    Why: counsel register Q-067 (owner option 3, Decision D-158; counsel's recommended
    reading of non-binding SR 26-2 guidance, not settled law): while the baseline
    backtest fails Kupiec, band widening (IC-01) is an incomplete control and needs a
    real use limit, for example band breaches capped at AMBER or needing
    corroboration by another indicator before RED, and excluded from CFP-trigger logic.
    Inputs: the status table (one row per date and indicator, with
    ``status_without_baseline``) and the settings of :func:`use_limit_settings`.
    Output: the table with ``status`` capped, and ``status_raw``,
    ``use_limit_applied`` and ``cfp_trigger_excluded`` added.
    Example: EWI-09 RED only from rule R3 (below the 1% band), cap AMBER: status
    AMBER, status_raw RED, use_limit_applied True. EWI-09 RED from R1 (deposits down
    5% in 5 days) as well: no cap, because another rule supports RED.
    """
    st = st.copy()
    st["status_raw"] = st["status"]
    st["use_limit_applied"] = False
    st["cfp_trigger_excluded"] = False
    if not ul["enabled"] or st.empty:
        return st
    sev = st["status"].map(SEVERITY)
    wo = st["status_without_baseline"].map(SEVERITY)
    # Step 1: rows whose status comes from the baseline band rules alone.
    driven = st["indicator_id"].isin(ul["indicators"]) & (sev > wo)
    cap_sev = SEVERITY[ul["cap"]]
    # Step 2: the optional corroboration rule. A baseline-driven RED stays RED when another
    # listed indicator has at least the minimum status on the same date from its own,
    # non-baseline rules (``status_without_baseline``).
    corroborated = pd.Series(False, index=st.index)
    if ul["require_corroboration_for_red"]:
        min_sev = SEVERITY[ul["corroboration_min_status"]]
        ok = st["indicator_id"].isin(ul["corroborating_indicators"]) & (wo >= min_sev)
        for d, g in st[driven & (sev >= SEVERITY["RED"])].groupby("date"):
            others = st.loc[(st["date"] == d) & ok, "indicator_id"]
            for i in g.index:
                corroborated.loc[i] = bool((others != st.at[i, "indicator_id"]).any())
    # Step 3: cap, but never below what the other rules give.
    # Reading tip: ``np.maximum`` / ``np.minimum`` work element by element on whole columns.
    new_sev = np.where(driven & ~corroborated, np.maximum(wo, np.minimum(sev, cap_sev)), sev)
    by_sev = {v: k for k, v in SEVERITY.items() if k in ("GREEN", "AMBER", "RED", "BREACH")}
    capped = pd.Series(new_sev, index=st.index).map(by_sev).where(driven, st["status"])
    applied = driven & (capped != st["status"])
    st.loc[applied, "notes"] = [
        (n + "; " if n else "") + f"deposit-baseline use limit (D-158): computed {raw} from the baseline band rule(s) only, capped at {c} "
        f"while the baseline backtest fails Kupiec; excluded from CFP-trigger logic"
        for n, raw, c in zip(st.loc[applied, "notes"], st.loc[applied, "status"], capped[applied])]
    st.loc[driven & corroborated, "notes"] = [(n + "; " if n else "") + "deposit-baseline use limit (D-158): RED kept, corroborated by another indicator"
                                             for n in st.loc[driven & corroborated, "notes"]]
    st["status"] = capped
    st["use_limit_applied"] = applied
    st["cfp_trigger_excluded"] = driven & ~corroborated & bool(ul["exclude_from_cfp_trigger"])
    return st


def overall(status: pd.DataFrame, three_amber_rule: bool = True) -> pd.DataFrame:
    """Overall EWS state and escalation tier per date (B.3.6).

    Why: spec 04 B.3.6 and Decision D-99. BREACH if any indicator is in BREACH;
    RED if any is RED or 3 or more are AMBER in one main category (setting
    three_amber_same_category_is_red in config/thresholds.yaml); AMBER if any is
    AMBER; otherwise GREEN. N/A and NOT_PROVIDED indicators are listed, not
    counted as GREEN.
    Example: three indicators whose main category is "Deposits" are AMBER and
    nothing is RED: overall RED, tier 2, reason "3+ ambers in category: Deposits".
    ``cfp_stage_declared`` is always empty: the system never declares a CFP stage.
    """
    rows = []
    for d, g in status.groupby("date"):
        cnt = g["status"].value_counts().to_dict()
        reasons = []
        # A baseline-driven AMBER under the use limit does not count towards the
        # "3 ambers make RED" rule (CFP-trigger logic, Decision D-158).
        excl = g["cfp_trigger_excluded"].astype(bool) if "cfp_trigger_excluded" in g else pd.Series(False, index=g.index)
        amb = g[(g["status"] == "AMBER") & ~excl].groupby("main_category").size()
        cat3 = [c for c, n in amb.items() if n >= 3]
        btype = None
        if cnt.get("BREACH"):
            st = "BREACH"
            reasons.append("breach: " + ", ".join(g.loc[g["status"] == "BREACH", "indicator_id"]))
            # The overall breach type is the most serious one present: actual, then projected (BAU), then stress (D-143).
            types = set(g.loc[g["status"] == "BREACH", "breach_type"].dropna()) if "breach_type" in g else set()
            btype = next((b for b in (ACTUAL_BREACH, PROJECTED_BREACH, PROJECTED_BREACH_STRESS) if b in types), ACTUAL_BREACH)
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
        notify = BREACH_NOTIFY[btype] if btype else t["notify"]
        rows.append({"date": d, "overall_state": st, "breach_type": btype, "escalation_tier": t["escalation_tier"], "notify": notify, "authority": t["authority"],
                     "sla_hours": t["sla_hours"], "n_green": cnt.get("GREEN", 0), "n_amber": cnt.get("AMBER", 0), "n_red": cnt.get("RED", 0),
                     "n_breach": cnt.get("BREACH", 0), "n_not_available": cnt.get(NOT_AVAILABLE, 0), "n_not_provided": cnt.get(NOT_PROVIDED, 0),
                     "not_green_not_computed": ", ".join(miss), "reasons": " | ".join(reasons),
                     "cfp_stage_declared": None, "cfp_stage_note": "the system never declares a CFP stage; see the review log for human-entered stages"})
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def timeline(status: pd.DataFrame, start: str | None = None) -> pd.DataFrame:
    """First date each indicator reached AMBER (or worse), RED (or worse) and BREACH, on or after ``start``.

    Used to show how early each indicator warned before the stress window. Also
    counts the days spent amber-or-worse and red-or-worse.
    """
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
