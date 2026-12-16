"""Compute the Regulation YY liquidity buffer requirement: need, buffer, surplus and binding scenario (12 CFR 252.35(b) BHC, 252.157(c)(2) U.S. IHC).

Plain-English summary:
    Reg YY requires a buffer of highly liquid assets large enough to meet the
    net stressed cash-flow need over 30 days under every stress scenario.
    This module measures, per scenario: the need (stressed outflows minus
    stressed inflows through day 30, before any HQLA is sold and without
    management actions), the buffer (cash plus HQLA at the scenario's
    haircuts), the surplus (buffer minus need), and which scenario binds
    (smallest surplus). For an IHC it splits the need into external and
    internal (intragroup) parts.

    What goes in: the ILST inputs, the ILST configuration (YAML) and,
    optionally, the scenario runs already done. What comes out: a dictionary
    with the per-scenario table, the asset table, the binding scenario, need,
    buffer, surplus, status and findings.

    Example: need 40bn, cash 10bn, Level 1 securities 50bn at a 2% haircut
    (49bn): buffer 59bn, surplus 19bn, status SURPLUS.

Regulatory basis:
    Text relied on (eCFR, "up to date as of 12/09/2026", fetched 2026-12-11; see docs/decisions.md D-84):

* 252.35(b)(1)-(2): the buffer must be sufficient to meet the projected **net
  stressed cash-flow need** over the 30-day planning horizon under each scenario
  of (a)(3)(i)-(iii); the need is "the difference between the amount of its
  cash-flow need and the amount of its cash flow sources" over that horizon.
* 252.35(a)(5)(iii): a line of credit is not a cash-flow source for horizons of
  30 days or less (the engine gives committed lines purchased, I.O.4, no value
  within 30 days in every scenario and the schema forbids configuring it).
* 252.35(b)(3): highly liquid assets (cash, 249.20 HQLA, ...), unencumbered
  (pledged to a central bank / GSE with no credit extended still counts,
  (b)(3)(ii)), fair value discounted for credit risk and price volatility
  ((b)(3)(iii)), under the control of the liquidity function and shown to be
  monetizable under each scenario ((b)(3)(iv)), no significant concentrations
  except cash and securities issued or guaranteed by the U.S., a U.S. agency or
  a U.S. GSE ((b)(3)(v)).
* 252.157(c)(2) (IHC): need = **external** need (needs minus sources from
  transactions with non-affiliates over 30 days) + **internal** need (greater of
  zero and the greatest daily cumulative net intragroup cash-flow need over the
  30 days); intragroup flows secured by highly liquid assets are excluded
  ((c)(2)(iv)(D)). The 14-day U.S. branch / agency buffer (c)(3) is out of
  scope (no branch data).

Implementation:

* cash-flow need and sources = the PRE-management-action stressed flows of the
  ILST (contractual + behavioral modules) through day 30, *before* HQLA
  monetization (the buffer is what monetization draws on) and without management
  actions (they are not buffer assets);
* ``need_measure`` ``peak`` (default since Decision D-140: largest cumulative
  need on any day 0..30, never below the day-30 figure; the conservative reading
  counsel recommends, register Q-055) or ``day30`` (the literal wording:
  cumulative need on day 30); both are always reported and a finding is raised
  when the peak exceeds day 30;
* discounted buffer value = opening cash + sum over asset classes of market
  value x (1 - the scenario's monetization haircut) ((b)(3)(iii)); the part
  monetizable within 30 days under the scenario's daily caps and settlement lags
  ((b)(3)(iv)(B)) is reported beside it;
* the governing buffer (column ``buffer``) is the lower of the two
  (``governing_value: lower_of_discounted_and_monetisable_30d``, Decision D-141,
  register Q-057), and the surplus is measured on it; the discounted-value surplus
  is reported beside it (``surplus_discounted_value``). Optionally, pledged HQLA
  that supports central-bank payment-services access is left out
  (``exclude_payment_services_collateral``, D-141);
* concentration (252.35(b)(3)(v)): the non-exempt part is tested by asset class
  (``concentration_limit``, a warning only) and, in ``ilst/concentration.py``,
  by issuer group, sector, region and currency (Decision D-159). With the
  treatment ``exclude_excess`` an amount above a limit that has a value is
  taken off the governing buffer, whether or not the limit is approved yet
  (Decision D-139) (``buffer_before_concentration`` and
  ``concentration_excluded`` are reported); the issuer data come from the
  date's securities master by default (Decision D-160); without issuer data the
  tests report NOT TESTED and the buffer is unchanged;
* binding scenario = the one with the smallest surplus (buffer - need).

    Decisions D-84 (text), D-140 (peak need measure), D-141 (governing buffer), D-85 (IHC variant), D-80 (all
    haircuts, caps and the concentration limit in ``config/ilst/*.yaml`` are
    illustrative and need firm approval).

How it fits:
    Called by ilst/run.py; its output feeds the ILST report, the
    early-warning indicators EWI-07 / EWI-20 and the workbook.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..common import Finding
from . import concentration as CONC
from .engine import PRE, run_scenario
from .inputs import IlstInputs
from .schema import IlstConfig

# HQLA levels that count as "highly liquid assets" for the IHC intragroup exclusion (252.157(c)(2)(iv)(D)).
HLA_LEVELS = ("L1", "L2A", "L2B")


def regime(inputs: IlstInputs) -> str:
    """Which rule applies: 252.157(c)(2) for a U.S. IHC, 252.35(b) for a BHC (``entity_type`` in config/firm.yaml)."""
    return "252.157(c)(2) U.S. IHC" if inputs.firm.entity_type == "IHC" else "252.35(b) BHC"


def buffer_assets(inputs: IlstInputs, cfg: IlstConfig, scenario: dict[str, Any]) -> pd.DataFrame:
    """The buffer by asset class: market value, haircut, buffer value, the part monetizable within 30 days.

    Why: 252.35(b)(3)(iii) discounts fair value for credit risk and price
    volatility; (b)(3)(iv) requires the assets to be monetizable under the
    scenario. Haircuts, daily caps and settlement lags come from the scenario
    YAML (``config/ilst/``, illustrative, Decision D-80).
    Example: 20bn of Level 2A, haircut 15%, daily cap 1bn, settlement lag 2
    days: buffer value 17bn; monetizable in 30 days = min(20, 1 x 29) x 0.85 = 17bn.
    """
    mon = scenario["hqla_monetisation"]["classes"]
    st = cfg.settings.data
    rows = [{"asset_class": "CASH", "level": "cash", "diversification_exempt": True, "market_value": inputs.cash0, "haircut": 0.0,
             "buffer_value": inputs.cash0, "monetisable_30d": inputs.cash0, "non_exempt_value": 0.0}]
    for c, spec in st["asset_classes"].items():
        mv = float(inputs.inventory.loc[inputs.inventory["asset_class"] == c, "mv_usd"].sum())
        h, cap, lag = float(mon[c]["haircut"]), float(mon[c]["daily_cap_mv"]), int(mon[c]["settlement_lag_days"])
        sellable = min(mv, cap * max(0, 30 - lag + 1))
        inv = inputs.inventory[inputs.inventory["asset_class"] == c]
        mv_ne = float(inv.loc[~inv["diversification_exempt"].astype(bool), "mv_usd"].sum())
        rows.append({"asset_class": c, "level": spec["level"], "diversification_exempt": bool(spec["diversification_exempt"]), "market_value": mv,
                     "haircut": h, "buffer_value": mv * (1 - h), "monetisable_30d": sellable * (1 - h), "non_exempt_value": mv_ne * (1 - h)})
    df = pd.DataFrame(rows)
    tot = df["buffer_value"].sum()
    df["share_of_buffer"] = df["buffer_value"] / tot if tot > 0 else 0.0
    df["non_exempt_share_of_buffer"] = df["non_exempt_value"] / tot if tot > 0 else 0.0
    return df


def governing_buffer(discounted: float, monetisable_30d: float, buffer_settings: dict[str, Any]) -> tuple[float, str]:
    """The buffer figure the surplus is measured on, and which basis it is.

    Why: 252.35(b)(3)(iii) values buffer assets at discounted fair value and
    (b)(3)(iv)(B) requires the firm to "[d]emonstrate the capability to monetize"
    them under each scenario. Counsel recommends publishing the surplus on the
    lower of the two (register Q-057, Decision D-141; a recommendation, the rule
    states no 30-day cap). ``governing_value: discounted_value`` keeps the
    alternative reading.
    Example: discounted 49,418.8, monetizable in 30 days 48,943.5: governing
    48,943.5 on basis "monetisable_30d".
    """
    if buffer_settings["governing_value"] == "discounted_value" or monetisable_30d >= discounted:
        return discounted, "discounted_value"
    return monetisable_30d, "monetisable_30d"


def _need(cum: np.ndarray) -> tuple[float, float, int]:
    """(need at day 30, peak need over days 0..30, day of the peak) from a cumulative net cash-flow path.

    A negative cumulative cash flow is a need, so need = max(0, -cumulative).
    Example: cumulative path ... -50 on day 12, -30 on day 30: day-30 need 30, peak need 50 on day 12.
    """
    w = cum[:31]
    day30 = max(0.0, float(-w[30]))
    peak = max(0.0, float(-w.min()))
    return day30, peak, int(np.argmin(w))


def buffer_requirement(inputs: IlstInputs, cfg: IlstConfig, runs: dict[str, Any] | None = None,
                       concentration: dict[str, Any] | None = None) -> dict[str, Any]:
    """Need, buffer, surplus per scenario and the binding scenario (PRE-action, as the rule requires).

    ``need_measure`` ("peak" by default, or "day30") and ``concentration_limit``
    come from ``config/ilst/settings.yaml`` (Decisions D-84, D-140). The issuer,
    sector, region and currency tests come from ``concentration`` (the
    ``buffer_concentration`` settings; None = ``config/limits.yaml``, Decision
    D-159): with the treatment ``exclude_excess`` the amount above any limit
    that has a value (approved or not, Decision D-139) is taken off the governing buffer; with no issuer data nothing is
    taken off and a NOT TESTED warning is raised.
    Example: cumulative path -50 on day 12 and -30 on day 30: the peak measure
    gives need 50, the day-30 measure 30; both are reported.
    """
    st = cfg.settings.data["buffer"]
    measure = st["need_measure"]
    rg = regime(inputs)
    rows, assets, findings, conc_rows = [], [], [], []
    p = inputs.pieces
    for sid in cfg.scenario_ids():
        run = runs[sid] if runs and sid in runs else run_scenario(inputs, cfg, sid, PRE)
        scen = cfg.scenario(sid).data
        cum = run.stressed_cum
        # Step 1 (IHC, 252.157(c)(2)): external need from non-affiliate flows, plus internal need =
        # max(0, worst cumulative intragroup need); intragroup flows secured by highly liquid
        # assets count in neither (Decision D-85). ``np.add.at`` sums amounts into their day slots.
        if inputs.firm.entity_type == "IHC":
            aff = p[p["affiliate"]]
            hla = aff["collateral"].isin(HLA_LEVELS)
            aff_all = np.zeros(len(cum))
            np.add.at(aff_all, aff["day"].to_numpy(int), aff["signed_usd"].to_numpy(float))
            aff_int = np.zeros(len(cum))
            np.add.at(aff_int, aff.loc[~hla, "day"].to_numpy(int), aff.loc[~hla, "signed_usd"].to_numpy(float))
            ext_cum = cum - np.cumsum(aff_all)  # affiliate flows secured by HLA are neither external nor internal
            e30, epk, eday = _need(ext_cum)
            internal = max(0.0, float(-np.cumsum(aff_int)[:31].min()))
            external = e30 if measure == "day30" else epk
            need = external + internal
            n30, npk = e30 + internal, epk + internal
            peak_day = eday
            if aff.empty:
                findings.append(Finding("info", "IHC_NO_INTRAGROUP_DATA", f"{sid}: no affiliate (Internal = Y, outside the consolidation scope) flows in the data: internal need = 0", 0.0, "12 CFR 252.157(c)(2)(iv)"))
        else:
            # Step 1 (BHC, 252.35(b)(2)): need from the whole PRE-action stressed path.
            n30, npk, peak_day = _need(cum)
            need = n30 if measure == "day30" else npk
            external, internal = need, 0.0
        # Step 2: buffer, surplus and status for this scenario.
        ba = buffer_assets(inputs, cfg, scen).assign(scenario=sid)
        assets.append(ba)
        # Step 2a: the governing buffer is the lower of the discounted value and the 30-day
        # monetizable amount (Decision D-141); both stay reported.
        disc = float(ba["buffer_value"].sum())
        mon30 = float(ba["monetisable_30d"].sum())
        buf, basis = governing_buffer(disc, mon30, st)
        # Step 2b: issuer, sector, region and currency concentration of the non-exempt part
        # (252.35(b)(3)(v), Decision D-159). An excess over any limit that has a value, approved or
        # not (Decision D-139), changes the buffer under the treatment exclude_excess; the
        # subtraction is skipped when nothing is excluded.
        ct = CONC.for_scenario(inputs, scen, concentration, sid)
        conc_rows.append(ct["rows"])
        buf_before, excl = buf, float(ct["excluded_total"])
        if excl > 0:
            buf = buf_before - excl
        rows.append({"scenario": sid, "regime": rg, "need_measure": measure, "net_stressed_need_day30": n30, "net_stressed_need_peak": npk,
                     "peak_day": peak_day, "external_need": external, "internal_need": internal, "need": need, "buffer": buf,
                     "buffer_monetisable_30d": mon30, "surplus": buf - need, "status": "SURPLUS" if buf >= need else "SHORTFALL",
                     "buffer_discounted_value": disc, "surplus_discounted_value": disc - need, "buffer_basis": basis,
                     "buffer_before_concentration": buf_before, "concentration_excluded": excl})
        if not ct["tested"]:
            findings.append(Finding("warning", "BUFFER_CONCENTRATION_NOT_TESTED", f"{sid}: {CONC.NOT_TESTED}: issuer, sector, region and currency concentration of the "
                                    f"non-exempt buffer ({float(ct['rows']['non_exempt_value'].iloc[0]):,.1f}) is not tested; attribute source: "
                                    f"{ct['attribute_source']} (D-159, D-160)", float(ct["rows"]["non_exempt_value"].iloc[0]), "12 CFR 252.35(b)(3)(v)"))
        elif ct["unlinked_value"] > 0:
            # Decision D-160: a part of the non-exempt buffer the securities master cannot link to a
            # security is reported with its amount, never spread over the linked groups.
            findings.append(Finding("warning", "BUFFER_CONCENTRATION_UNLINKED", f"{sid}: {ct['unlinked_value']:,.1f} of the non-exempt buffer is not linked to a "
                                    f"security ({ct['attribute_source']}); that part is NOT TESTED (D-160)", ct["unlinked_value"], "12 CFR 252.35(b)(3)(v)"))
        for r in ct["rows"][ct["rows"]["status"] == "BREACH"].itertuples(index=False):
            findings.append(Finding("warning", "BUFFER_CONCENTRATION_LIMIT", f"{sid}: {r.limit_id} {r.dimension} {r.group} is {r.share_of_buffer:.1%} of the buffer (limit "
                                    f"{r.limit_value:.1%}); excess {r.excess:,.1f} {'excluded from the buffer' if r.excluded > 0 else 'flagged only'} (D-159)", r.excess, "12 CFR 252.35(b)(3)(v)"))
        # Step 3: warnings: peak need above day-30 need; buffer not monetizable in time; concentration (252.35(b)(3)(v)).
        if npk > n30 + 1e-6:
            findings.append(Finding("warning", "BUFFER_PEAK_ABOVE_DAY30", f"{sid}: peak 30-day need {npk:,.1f} (day {peak_day}) exceeds the day-30 need {n30:,.1f}", npk - n30, "12 CFR 252.35(b)(2)"))
        if basis == "monetisable_30d":
            findings.append(Finding("info", "BUFFER_GOVERNED_BY_MONETISATION", f"{sid}: buffer {disc:,.1f} at discounted value, of which {mon30:,.1f} can be monetized within 30 days; "
                                    f"the surplus is measured on {mon30:,.1f} (D-141)", disc - mon30, "12 CFR 252.35(b)(3)(iii)-(iv)"))
        if mon30 < need:
            findings.append(Finding("warning", "BUFFER_NOT_MONETISABLE_30D", f"{sid}: only {mon30:,.1f} of the buffer can be monetized within 30 days under the scenario's daily caps (need {need:,.1f})", mon30, "12 CFR 252.35(b)(3)(iv)"))
        lim = float(st["concentration_limit"])
        conc = ba[ba["non_exempt_share_of_buffer"] > lim]
        for r in conc.itertuples(index=False):
            findings.append(Finding("warning", "BUFFER_CONCENTRATION", f"{sid}: non-exempt securities of {r.asset_class} are {r.non_exempt_share_of_buffer:.1%} of the buffer "
                                    f"(limit {lim:.0%})", r.non_exempt_value, "12 CFR 252.35(b)(3)(v)"))
    # Step 4: the binding scenario is the one with the smallest surplus.
    t = pd.DataFrame(rows)
    b = t.loc[t["surplus"].idxmin()]
    findings.append(Finding("info", "BUFFER_DIVERSIFICATION", "cash and securities issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE (Appendix III A-1-Q..A-5-Q, G-1-Q..G-3-Q) "
                            "are exempt from the concentration tests (252.35(b)(3)(v)); the non-exempt part is tested by asset class (settings.yaml) and by issuer group, "
                            "sector, region and currency (config/limits.yaml buffer_concentration, D-159)", None, "12 CFR 252.35(b)(3)(v)"))
    findings.append(Finding("info", "BUFFER_CB1Q_NON_EXEMPT", "CB-1-Q (covered bonds) is treated as NON-EXEMPT in the concentration tests, pending counsel's "
                            "confirmation (counsel register Q-058, option 3, D-159)", None, "12 CFR 252.35(b)(3)(v)"))
    findings.append(Finding("info", "BUFFER_NO_LINES_OF_CREDIT", "committed lines purchased (I.O.4) have no value within 30 days in every scenario; management actions are not buffer assets", None, "12 CFR 252.35(a)(5)(iii)"))
    return {"regime": rg, "by_scenario": t, "assets": pd.concat(assets, ignore_index=True), "binding_scenario": str(b["scenario"]),
            "need": float(b["need"]), "buffer": float(b["buffer"]), "surplus": float(b["surplus"]),
            "status": "SURPLUS" if b["surplus"] >= 0 else "SHORTFALL", "findings": findings,
            "concentration": pd.concat(conc_rows, ignore_index=True).assign(as_of=inputs.as_of)}
