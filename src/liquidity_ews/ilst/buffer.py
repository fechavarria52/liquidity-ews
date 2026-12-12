"""Regulation YY liquidity buffer requirement - 12 CFR 252.35(b) (BHC) and 252.157(c)(2) (U.S. IHC).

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
  monetisable under each scenario ((b)(3)(iv)), no significant concentrations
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
  ILST (contractual + behavioural modules) through day 30, *before* HQLA
  monetisation (the buffer is what monetisation draws on) and without management
  actions (they are not buffer assets);
* ``need_measure`` ``day30`` (default, the rule's wording: cumulative need
  through day 30) or ``peak`` (largest cumulative need on any day 0..30); both
  are always reported and a finding is raised when the peak exceeds day 30;
* buffer = opening cash + sum over asset classes of market value x (1 - the
  scenario's monetisation haircut); the part monetisable within 30 days under the
  scenario's daily caps and settlement lags is reported beside it;
* binding scenario = the one with the smallest surplus (buffer - need).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..common import Finding
from .engine import PRE, run_scenario
from .inputs import IlstInputs
from .schema import IlstConfig

HLA_LEVELS = ("L1", "L2A", "L2B")


def regime(inputs: IlstInputs) -> str:
    return "252.157(c)(2) U.S. IHC" if inputs.firm.entity_type == "IHC" else "252.35(b) BHC"


def buffer_assets(inputs: IlstInputs, cfg: IlstConfig, scenario: dict[str, Any]) -> pd.DataFrame:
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


def _need(cum: np.ndarray) -> tuple[float, float, int]:
    w = cum[:31]
    day30 = max(0.0, float(-w[30]))
    peak = max(0.0, float(-w.min()))
    return day30, peak, int(np.argmin(w))


def buffer_requirement(inputs: IlstInputs, cfg: IlstConfig, runs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Need, buffer, surplus per scenario and the binding scenario (PRE-action, as the rule requires)."""
    st = cfg.settings.data["buffer"]
    measure = st["need_measure"]
    rg = regime(inputs)
    rows, assets, findings = [], [], []
    p = inputs.pieces
    for sid in cfg.scenario_ids():
        run = runs[sid] if runs and sid in runs else run_scenario(inputs, cfg, sid, PRE)
        scen = cfg.scenario(sid).data
        cum = run.stressed_cum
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
            n30, npk, peak_day = _need(cum)
            need = n30 if measure == "day30" else npk
            external, internal = need, 0.0
        ba = buffer_assets(inputs, cfg, scen).assign(scenario=sid)
        assets.append(ba)
        buf = float(ba["buffer_value"].sum())
        mon30 = float(ba["monetisable_30d"].sum())
        rows.append({"scenario": sid, "regime": rg, "need_measure": measure, "net_stressed_need_day30": n30, "net_stressed_need_peak": npk,
                     "peak_day": peak_day, "external_need": external, "internal_need": internal, "need": need, "buffer": buf,
                     "buffer_monetisable_30d": mon30, "surplus": buf - need, "status": "SURPLUS" if buf >= need else "SHORTFALL"})
        if npk > n30 + 1e-6:
            findings.append(Finding("warning", "BUFFER_PEAK_ABOVE_DAY30", f"{sid}: peak 30-day need {npk:,.1f} (day {peak_day}) exceeds the day-30 need {n30:,.1f}", npk - n30, "12 CFR 252.35(b)(2)"))
        if mon30 < need:
            findings.append(Finding("warning", "BUFFER_NOT_MONETISABLE_30D", f"{sid}: only {mon30:,.1f} of the buffer can be monetised within 30 days under the scenario's daily caps (need {need:,.1f})", mon30, "12 CFR 252.35(b)(3)(iv)"))
        lim = float(st["concentration_limit"])
        conc = ba[ba["non_exempt_share_of_buffer"] > lim]
        for r in conc.itertuples(index=False):
            findings.append(Finding("warning", "BUFFER_CONCENTRATION", f"{sid}: non-exempt securities of {r.asset_class} are {r.non_exempt_share_of_buffer:.1%} of the buffer "
                                    f"(limit {lim:.0%})", r.non_exempt_value, "12 CFR 252.35(b)(3)(v)"))
    t = pd.DataFrame(rows)
    b = t.loc[t["surplus"].idxmin()]
    findings.append(Finding("info", "BUFFER_DIVERSIFICATION", "cash and securities issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE (Appendix III A-1-Q..A-5-Q, G-1-Q..G-3-Q) "
                            "are exempt from the concentration test (252.35(b)(3)(v)); the test is by asset class on the non-exempt part and does not test single-issuer concentration", None, "12 CFR 252.35(b)(3)(v)"))
    findings.append(Finding("info", "BUFFER_NO_LINES_OF_CREDIT", "committed lines purchased (I.O.4) have no value within 30 days in every scenario; management actions are not buffer assets", None, "12 CFR 252.35(a)(5)(iii)"))
    return {"regime": rg, "by_scenario": t, "assets": pd.concat(assets, ignore_index=True), "binding_scenario": str(b["scenario"]),
            "need": float(b["need"]), "buffer": float(b["buffer"]), "surplus": float(b["surplus"]),
            "status": "SURPLUS" if b["surplus"] >= 0 else "SHORTFALL", "findings": findings}
