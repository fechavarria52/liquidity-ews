"""Sensitivity analyses for independent challenge (2LoD).

Plain-English summary:
    A sensitivity asks "what happens to the ratios if one assumption is a bit
    worse (or better)?". This module defines a standard set of them (deposit
    run-off, wholesale rollover, inflow rates, HQLA haircuts, the OAP / category
    switch, rule-vs-Appendix switches and one more ILST downgrade notch), applies
    each one in turn, recomputes LCR, NSFR and ILST results, and checks that each
    metric moved in the expected direction.

    Input: one snapshot, the firm configuration and (optionally) the ILST
    configuration. Output: the base metrics and a table with one row per
    sensitivity (values, changes, expected direction, pass / fail).

    It never edits configuration files or first-line outputs: every change is made
    to an in-memory copy.

Each sensitivity is a named perturbation of the *inputs* of the first-line engines
(rule factors of the evaluated mapping matches, firm category, engine switches, ILST
scenario parameters). The engines themselves are called unchanged through their public
API; the validation never edits first-line configuration files or outputs.

Conventions (Decision D-96 in docs/decisions.md; the original text here said D-95,
which is the lineage decision):

* relative shocks of rates: ``f' = min(1, f x (1 + s))`` for LCR outflow / inflow rates
  and ILST run-off curves;
* NSFR ASF for the same funding: the *unstable share* is scaled, ``f' = max(0, 1 - (1 - f)(1 + s))``,
  so a 10% higher run-off assumption lowers the available stable funding consistently;
* haircut shifts of +/-5 percentage points by HQLA level: LCR factor ``1 - h`` moves by
  -/+0.05 (clipped to [0, 1]; a Level 1 haircut cannot fall below 0) on holdings and
  unwind-adjusted amounts; ILST monetisation haircuts move by the same amount. NSFR RSF
  factors are regulatory weights, not market haircuts, and are left unchanged;
* ILST inflow shock: the relending share ``r`` (inflows not received) moves as
  ``1 - (1 - r)(1 + s)``.

Expected direction: an adverse shock must not improve any metric (LCR, NSFR, survival
days, buffer surplus); a favourable shock must not worsen any. Equality passes (a metric a
shock does not touch is reported unchanged).

Regulatory basis:
    The shocks move the factors of the matched FR 2052a mapping rules (12 CFR 249
    LCR outflow / inflow rates and HQLA haircuts, NSFR ASF factors). The OAP (outflow
    adjustment percentage) switch moves the firm to Category III at an average
    wSTWF (weighted short-term wholesale funding) of $80bn, where the threshold is
    $75bn and the adjustment goes from 85% to 100% (Decision D-96). The four
    rule-vs-Appendix switches are Decisions D-44, D-60, D-61, D-63 and D-64.

How it fits:
    :func:`run_sensitivities` is called by :mod:`.report` and by the ST-CONT
    stability check in :mod:`.checks`. The engines (:mod:`liquidity_ews.lcr`,
    :mod:`liquidity_ews.nsfr`, :mod:`liquidity_ews.ilst`) are called unchanged.
"""

from __future__ import annotations

import copy
import dataclasses
from dataclasses import dataclass
from typing import Any, Callable, Mapping

import numpy as np
import pandas as pd

from .. import lcr, nsfr, rules
from ..config import FirmConfig
from ..ilst import engine as E, run as IR, schema

# Expected direction labels. "switch" means no expected sign (a methodology choice).
ADVERSE, FAVOURABLE, NEUTRAL = "adverse", "favourable", "switch"
# Survival reported as ">365" (beyond the 365-day ILST horizon) is counted as 366 days
# so that changes can be computed as numbers.
NONE_DAYS = 366  # survival beyond the 365-day horizon


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour to what follows); it turns the class into a dataclass (a simple named
# container for related fields), writing the set-up code automatically.
@dataclass
class Sensitivity:
    """One named sensitivity: what it changes and which way the metrics should move.

    Fields: ``sid`` (id such as ``DEP_RUNOFF_+10%``), ``family``, ``description``,
    ``direction`` (adverse / favourable / switch), and up to four ways to apply it:
    ``matches`` changes the rule factors, ``firm`` changes the firm configuration,
    ``lcr_options`` / ``nsfr_options`` switch an engine option, ``ilst`` edits each
    ILST scenario. ``affects`` lists the frameworks it touches.

    Reading tip: ``Callable[[pd.DataFrame], pd.DataFrame] | None`` is a type hint
    meaning "a function that takes a table and returns a table, or nothing".
    """
    sid: str
    family: str
    description: str
    direction: str  # adverse / favourable / switch (no expected sign)
    matches: Callable[[pd.DataFrame], pd.DataFrame] | None = None
    firm: Callable[[FirmConfig], FirmConfig] | None = None
    lcr_options: lcr.LcrOptions | None = None
    nsfr_options: nsfr.NsfrOptions | None = None
    ilst: Callable[[dict], None] | None = None  # mutates each scenario document
    affects: tuple[str, ...] = ("LCR", "NSFR", "ILST")


# ----------------------------------------------------------------------------- match perturbations
def _scale_rates(m: pd.DataFrame, sel: pd.Series, s: float) -> pd.DataFrame:
    """Scale the selected rule factors by (1 + s), capped at 100%, and re-weight the amounts.

    Why: Decision D-96 convention for LCR outflow / inflow rates, f' = min(1, f x (1 + s)).
    Example: s = +10%: a 25% outflow rate becomes 27.5%; a 100% rate stays 100%.
    Inputs: the matched-records table ``m``, a boolean mask ``sel`` (True for rows
    to change) and the shock ``s``. Output: a changed copy; ``m`` is not modified.
    """
    m = m.copy()
    f = m.loc[sel, "factor"].astype(float)
    m.loc[sel, "factor"] = np.minimum(1.0, f * (1 + s))
    m.loc[sel, "weighted_amount"] = m.loc[sel, "factor"] * m.loc[sel, "amount"]
    return m


def _scale_unstable(m: pd.DataFrame, sel: pd.Series, s: float) -> pd.DataFrame:
    """Scale the unstable share (1 - ASF factor) of the selected rows by (1 + s), within [0, 1].

    Why: Decision D-96; a higher run-off assumption should lower available stable
    funding (ASF) consistently with the LCR shock.
    Example: s = +10%: an ASF factor of 90% has unstable share 10%, which becomes
    11%, so the factor becomes 89%.
    """
    m = m.copy()
    f = m.loc[sel, "factor"].astype(float)
    m.loc[sel, "factor"] = np.clip(1 - (1 - f) * (1 + s), 0.0, 1.0)
    m.loc[sel, "weighted_amount"] = m.loc[sel, "factor"] * m.loc[sel, "amount"]
    return m


def _shift_factor(m: pd.DataFrame, sel: pd.Series, d: float) -> pd.DataFrame:
    """Shift |factor| by ``d`` within [0, 1], keeping the sign (negative factors are deductions, e.g. HQLA pledged out)."""
    m = m.copy()
    f = m.loc[sel, "factor"].astype(float)
    m.loc[sel, "factor"] = np.sign(f) * np.clip(f.abs() + d, 0.0, 1.0)
    m.loc[sel, "weighted_amount"] = m.loc[sel, "factor"] * m.loc[sel, "amount"]
    return m


def _sel(m: pd.DataFrame, fw: str, comp: str | tuple[str, ...], tables: tuple[str, ...] | None = None) -> pd.Series:
    """Return a boolean mask of matched rows for a framework, component(s) and optional FR 2052a tables.

    Example: ``_sel(m, "LCR", "OUTFLOW", ("O.D",))`` marks LCR outflow rows from the
    deposits table O.D.
    """
    comps = (comp,) if isinstance(comp, str) else comp
    s = (m["framework"] == fw) & m["component"].isin(comps)
    if tables:
        s &= m["table"].isin(tables)
    return s


def _funding(tables: tuple[str, ...], s: float) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Build a function that shocks funding run-off for the given tables: LCR outflow rates and NSFR ASF together.

    Reading tip: this returns a function (``f``) rather than a result. The inner
    function remembers ``tables`` and ``s`` (a closure) and is applied later.
    """
    def f(m: pd.DataFrame) -> pd.DataFrame:
        """Apply the run-off shock to a copy of the matched-records table."""
        m = _scale_rates(m, _sel(m, "LCR", "OUTFLOW", tables), s)
        return _scale_unstable(m, _sel(m, "NSFR", "ASF", tables), s)
    return f


def _inflows(s: float) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Build a function that scales all LCR inflow rates by (1 + s)."""
    return lambda m: _scale_rates(m, _sel(m, "LCR", "INFLOW"), s)


def _haircut(level: str, d: float) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """Build a function that raises the haircut of one HQLA level by ``d`` (lowers the LCR factor 1 - h by ``d``).

    Example: Level 2A factor 0.85 (15% haircut) with d = 0.05 becomes 0.80 (20%
    haircut). Applies to holdings (HQLA_<level>) and unwind adjustments
    (HQLA_ADJ_<level>).
    """
    return lambda m: _shift_factor(m, _sel(m, "LCR", (f"HQLA_{level}", f"HQLA_ADJ_{level}")), -d)


# ----------------------------------------------------------------------------- ILST perturbations
def _curves(module: str, s: float) -> Callable[[dict], None]:
    """Build a function that scales every run-off curve point of one ILST module by (1 + s), capped at 100%."""
    def f(doc: dict) -> None:
        """Edit one ILST scenario document in place (it is already a copy)."""
        for seg in doc["modules"][module]["segments"]:
            seg["curve"] = {k: float(min(1.0, v * (1 + s))) for k, v in seg["curve"].items()}
    return f


def _relend(s: float) -> Callable[[dict], None]:
    """Build a function that shocks the ILST share of maturing loans received.

    The relending share r is the part not received; it moves as 1 - (1 - r)(1 + s).
    Example: s = -10%, r = 50%: received 50% becomes 45%, so r becomes 55%.
    """
    def f(doc: dict) -> None:
        """Edit the inflow_rollover segments of one scenario document in place."""
        for seg in doc["modules"]["inflow_rollover"]["segments"]:
            seg["relend_share"] = float(np.clip(1 - (1 - seg["relend_share"]) * (1 + s), 0.0, 1.0))
    return f


# Which ILST monetisation classes belong to each HQLA level (L1 = Level 1, L2A =
# Level 2A, L2B = Level 2B), matching the class names in config/ilst/*.yaml.
ILST_CLASS_LEVEL = {"L1": ("L1_UST", "L1_OTHER"), "L2A": ("L2A",), "L2B": ("L2B",)}


def _ilst_haircut(level: str, d: float) -> Callable[[dict], None]:
    """Build a function that moves the ILST monetisation haircut of one HQLA level by ``d``, within [0, 1]."""
    def f(doc: dict) -> None:
        """Edit the monetisation classes of one scenario document in place."""
        for c in ILST_CLASS_LEVEL[level]:
            if c in doc["hqla_monetisation"]["classes"]:
                k = doc["hqla_monetisation"]["classes"][c]
                k["haircut"] = float(np.clip(k["haircut"] + d, 0.0, 1.0))
    return f


def _notch(doc: dict) -> None:
    """Add one downgrade notch to an ILST scenario, up to 4.

    Why: the configured notch selects one FR 2052a downgrade product, and notch 4 is
    the highest the model supports (Decision D-91).
    """
    ct = doc["modules"]["collateral_triggers"]
    ct["downgrade_notches"] = min(4, int(ct["downgrade_notches"]) + 1)


def default_sensitivities(shock: float = 0.10, haircut_pp: float = 0.05) -> list[Sensitivity]:
    """Return the standard sensitivity set.

    Why: the shock sizes, +/-10% on rates and +/-5 percentage points on haircuts, are
    the validation conventions of Decision D-96 (validation choices, not
    supervisory parameters). The $80bn in the OAP switch is the D-96 test value,
    chosen to sit above the $75bn Category III threshold in config.py.

    Output: a list of :class:`Sensitivity`, adverse and favourable in pairs, then
    the switches.
    """
    S = Sensitivity
    pct = f"{shock:.0%}"
    out = [
        S(f"DEP_RUNOFF_+{pct}", "deposit run-off", f"deposit (O.D) LCR outflow rates and ILST decay curves x(1+{pct}); NSFR O.D unstable share x(1+{pct})", ADVERSE,
          matches=_funding(("O.D",), shock), ilst=_curves("deposit_decay", shock)),
        S(f"DEP_RUNOFF_-{pct}", "deposit run-off", f"same, x(1-{pct})", FAVOURABLE, matches=_funding(("O.D",), -shock), ilst=_curves("deposit_decay", -shock)),
        S(f"WHOLESALE_+{pct}", "wholesale rollover", f"wholesale (O.W, O.S) LCR outflow rates and ILST rollover-failure curves x(1+{pct}); NSFR unstable share x(1+{pct})", ADVERSE,
          matches=_funding(("O.W", "O.S"), shock), ilst=_curves("wholesale_rollover", shock)),
        S(f"WHOLESALE_-{pct}", "wholesale rollover", f"same, x(1-{pct})", FAVOURABLE, matches=_funding(("O.W", "O.S"), -shock), ilst=_curves("wholesale_rollover", -shock)),
        S(f"INFLOW_-{pct}", "inflow rates", f"LCR inflow rates x(1-{pct}); ILST share of maturing loans received x(1-{pct})", ADVERSE,
          matches=_inflows(-shock), ilst=_relend(-shock), affects=("LCR", "ILST")),
        S(f"INFLOW_+{pct}", "inflow rates", f"same, x(1+{pct})", FAVOURABLE, matches=_inflows(shock), ilst=_relend(shock), affects=("LCR", "ILST")),
    ]
    pp = f"{haircut_pp * 100:.0f}pp"
    for lvl in ("L1", "L2A", "L2B"):
        out.append(S(f"HAIRCUT_{lvl}_+{pp}", "HQLA haircut", f"{lvl} haircut +{pp} (LCR factor and ILST monetisation haircut)", ADVERSE,
                     matches=_haircut(lvl, haircut_pp), ilst=_ilst_haircut(lvl, haircut_pp), affects=("LCR", "ILST")))
        out.append(S(f"HAIRCUT_{lvl}_-{pp}", "HQLA haircut", f"{lvl} haircut -{pp} (clipped at 0)", FAVOURABLE,
                     matches=_haircut(lvl, -haircut_pp), ilst=_ilst_haircut(lvl, -haircut_pp), affects=("LCR", "ILST")))
    out += [
        S("OAP_CATEGORY_100PCT", "OAP / category switch", "avg wSTWF set to $80bn: Category III >= $75bn -> OAP and RSF adjustment 100% (85% today)", ADVERSE,
          firm=lambda f: dataclasses.replace(f, avg_wstwf_bn=max(f.avg_wstwf_bn, 80.0)), affects=("LCR", "NSFR")),
        S("LCR_NO_EXCESS_ROUTING", "rule vs Appendix switch", "LcrOptions.route_unsecured_excess = False (D-44)", NEUTRAL,
          lcr_options=lcr.LcrOptions(route_unsecured_excess=False), affects=("LCR",)),
        S("NSFR_DFC_TOPUP_APPENDIX", "rule vs Appendix switch", "NsfrOptions.dfc_topup = 'appendix' (D-60)", NEUTRAL,
          nsfr_options=nsfr.NsfrOptions(dfc_topup="appendix"), affects=("NSFR",)),
        S("NSFR_NO_EXCESS_VM", "rule vs Appendix switch", "NsfrOptions.excess_vm_provided = False (D-61)", NEUTRAL,
          nsfr_options=nsfr.NsfrOptions(excess_vm_provided=False), affects=("NSFR",)),
        S("NSFR_SEGREGATED_ENCUMBERED", "rule vs Appendix switch", "NsfrOptions.segregated_is_unencumbered = False (D-63)", NEUTRAL,
          nsfr_options=nsfr.NsfrOptions(segregated_is_unencumbered=False), affects=("NSFR",)),
        S("NSFR_INTEREST_APPENDIX", "rule vs Appendix switch", "NsfrOptions.interest_follows_rule_text = False (D-64)", NEUTRAL,
          nsfr_options=nsfr.NsfrOptions(interest_follows_rule_text=False), affects=("NSFR",)),
        S("ILST_DOWNGRADE_+1_NOTCH", "ILST scenario", "one more downgrade notch in every scenario (max 4)", ADVERSE, ilst=_notch, affects=("ILST",)),
    ]
    return out


# ----------------------------------------------------------------------------- runner
def perturb_ilst(cfg: schema.IlstConfig, mutate: Callable[[dict], None]) -> schema.IlstConfig:
    """Return a copy of the ILST configuration with ``mutate`` applied to every scenario; the original is unchanged."""
    return dataclasses.replace(cfg, scenarios=tuple(schema.with_overrides(s, mutate) for s in cfg.scenarios))


def _days(label: str | None) -> int:
    """Turn a survival label into a number of days ("12" -> 12; ">365" or None -> 366)."""
    return NONE_DAYS if label is None or str(label).startswith(">") else int(label)


def metrics(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, ev: rules.EvaluationResult, cfg: schema.IlstConfig | None, as_of: str,
            lcr_options: lcr.LcrOptions = lcr.LcrOptions(), nsfr_options: nsfr.NsfrOptions = nsfr.NsfrOptions(), ilst_inputs=None) -> dict[str, Any]:
    """Compute the metrics a sensitivity is judged on.

    Output: a dict with LCR, HQLA, TNCO, NSFR, ASF, RSF and, when an ILST
    configuration is given, the pre-action survival days and surplus per scenario
    and the binding (worst) scenario's buffer surplus.
    """
    out: dict[str, Any] = {}
    lr = lcr.compute_lcr(snapshot, firm, ev, lcr_options, as_of=as_of)
    nr = nsfr.compute_nsfr(snapshot, firm, ev, nsfr_options, as_of=as_of)
    out.update(lcr=lr.ratio, hqla=lr.hqla["hqla"], tnco=lr.tnco, nsfr=nr.ratio, asf=nr.asf, rsf=nr.rsf)
    if cfg is not None:
        r = IR.run_ilst(snapshot, firm, cfg, layers=(E.PRE,), detail=False, as_of=as_of, inputs=ilst_inputs)
        hl = r.headline().set_index("scenario")
        for sid in hl.index:
            out[f"survival_pre_{sid}"] = _days(hl.loc[sid, "survival_pre"])
            out[f"surplus_{sid}"] = float(hl.loc[sid, "surplus"])
        out["buffer_surplus_binding"] = float(r.buffer["surplus"])
        out["binding_scenario"] = r.buffer["binding_scenario"]
    return out


def run_sensitivities(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, cfg: schema.IlstConfig | None, as_of: str,
                      sens: list[Sensitivity] | None = None, data_dir: Any = None) -> tuple[dict[str, Any], pd.DataFrame]:
    """Base metrics and one row per sensitivity (values, changes, expected direction, pass/fail).

    ``data_dir`` (the snapshot's folder) lets the buffer concentration test find
    the date's securities master (Decision D-160).
    """
    # Step 1: evaluate the mapping rules once and compute the base metrics.
    sens = sens if sens is not None else default_sensitivities()
    ev = rules.evaluate(snapshot, rules.RuleContext.from_config(firm), supplementary=True)
    from ..ilst.inputs import build_inputs, payment_services_exclusions

    inp = None
    if cfg is not None:
        st = cfg.settings.data
        inp = build_inputs(snapshot, firm, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], as_of,
                           payment_services_sub_products=payment_services_exclusions(st["buffer"]), data_dir=data_dir)
    base = metrics(snapshot, firm, ev, cfg, as_of, ilst_inputs=inp)
    # Step 2: for each sensitivity, apply its change to copies of the inputs and
    # recompute. A firm change (category) needs the rules re-evaluated, since the
    # category drives the rule context.
    rows = []
    for s in sens:
        f2 = s.firm(firm) if s.firm else firm
        ev2 = ev
        if s.matches is not None:
            ev2 = dataclasses.replace(ev, matches=s.matches(ev.matches))
        if s.firm is not None:  # category drives the rule context too
            ev2 = rules.evaluate(snapshot, rules.RuleContext.from_config(f2), supplementary=True)
            if s.matches is not None:
                ev2 = dataclasses.replace(ev2, matches=s.matches(ev2.matches))
        cfg2 = perturb_ilst(cfg, s.ilst) if (cfg is not None and s.ilst is not None) else None
        m = metrics(snapshot, f2, ev2, None, as_of, s.lcr_options or lcr.LcrOptions(), s.nsfr_options or nsfr.NsfrOptions())
        if cfg is not None:
            if cfg2 is not None:
                mi = metrics(snapshot, f2, ev2, cfg2, as_of, ilst_inputs=inp)
                m.update({k: v for k, v in mi.items() if k.startswith(("survival", "surplus", "buffer", "binding"))})
            else:
                m.update({k: v for k, v in base.items() if k.startswith(("survival", "surplus", "buffer", "binding"))})
        # Step 3: record each metric and its change from base (d_<metric>), then test
        # the direction. 1e-9 is a rounding tolerance, so "no change" passes.
        row: dict[str, Any] = {"sensitivity": s.sid, "family": s.family, "description": s.description, "expected": s.direction}
        bad = []
        for k, b in base.items():
            if k == "binding_scenario":
                row[k] = m.get(k)
                continue
            v = m.get(k)
            row[k] = v
            row[f"d_{k}"] = (v - b) if (v is not None and b is not None) else None
        for k in [c for c in base if c in ("lcr", "nsfr", "buffer_surplus_binding") or c.startswith(("survival_pre_", "surplus_"))]:
            d = row.get(f"d_{k}")
            if d is None:
                continue
            if s.direction == ADVERSE and d > 1e-9:
                bad.append(k)
            if s.direction == FAVOURABLE and d < -1e-9:
                bad.append(k)
        row["direction_ok"] = not bad
        row["direction_violations"] = ";".join(bad)
        rows.append(row)
    return base, pd.DataFrame(rows)
