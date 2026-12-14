"""Rough ratio diagnostics used to calibrate and sanity-check the synthetic data.

Plain-English summary:
    Quick, simplified LCR, NSFR and wSTWF figures used only while building and
    checking the synthetic data generator. They skip most of the rule's steps
    (Level 2 caps, add-on, unwind, derivatives) and must never be reported as the
    regulatory ratios; the real engines are lcr.py, nsfr.py and stwf.py.

Regulatory basis:
    Simplification recorded as Decision D-40. The 75% inflow cap (§249.30(a)) is
    read from ``reference/regulatory_parameters.csv`` (``lcr_inflow_cap``), the
    same value lcr.py uses.

Details:

These are NOT the regulatory LCR / NSFR. Step 3 assembles the real ratios
(Level 2 caps and the adjusted-excess HQLA amount of 12 CFR 249.21, the
maturity-mismatch add-on of 249.30(b), SFT unwind, NSFR derivatives netting of
12 CFR 249.107, ...). The rough measures here (``docs/decisions.md`` D-40):

* rough LCR = (sum HQLA_L1 + HQLA_L2A + HQLA_L2B weighted amounts)
  / (OAP x (sum OUTFLOW - min(sum INFLOW, 0.75 x sum OUTFLOW)))
  where OAP is the outflow adjustment percentage of 12 CFR 249.30 (the 75 %
  inflow cap of 249.30(a) is applied because without it the ratio is
  meaningless; the HQLA_ADJ_* adjustment rules are ignored);
* rough NSFR = sum ASF / (RSF adjustment x sum RSF), ignoring the
  DERIVATIVES and ADJUSTMENT rows (12 CFR 249.107 / Part 249 subpart K).

Weighted amounts of rules whose factor is not a constant (factor None) are
excluded and their count is returned, never silently dropped. Amounts in
non-USD currencies are converted at the fixed synthetic rates of
:data:`liquidity_ews.synth.FX_RATES_USD`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from . import reference_data, rules
from .config import FirmConfig
from .synth import FX_RATES_USD


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class RoughRatios:
    """The rough totals and ratios of one snapshot, plus how many matches were excluded (factor not constant)."""
    hqla: float
    outflows: float
    inflows: float
    net_outflows: float
    lcr: float
    asf: float
    rsf: float
    nsfr: float
    stwf: float
    excluded_matches: int

    def to_dict(self) -> dict[str, float]:
        """The fields as a plain dict."""
        return asdict(self)


def _usd_weighted(m: pd.DataFrame, snapshot: Mapping[str, pd.DataFrame]) -> pd.Series:
    """Weighted amounts converted to USD using the record's Currency (S.FX amounts are taken as USD)."""
    rate = pd.Series(1.0, index=m.index)
    for t, df in snapshot.items():
        if "currency" not in df.columns or df.empty:
            continue
        cur = dict(zip(df["record_id"], df["currency"]))
        sel = m["table"] == t
        if sel.any():
            rate[sel] = [FX_RATES_USD.get(cur.get(r) or "USD", np.nan) for r in m.loc[sel, "record_id"]]
    if rate.isna().any():
        raise ValueError("record in a currency without a synthetic FX rate")
    return m["weighted_amount"] * rate


def rough_ratios(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, result: rules.EvaluationResult | None = None) -> RoughRatios:
    """Compute the rough LCR / NSFR / STWF of one snapshot via the rule evaluator.

    Example: HQLA 120, outflows 100, inflows 90, OAP 85%: net = 0.85 x (100 -
    min(90, 75)) = 21.25, rough LCR = 120 / 21.25 = 5.65 (no add-on or caps).
    OAP (outflow adjustment percentage) and the RSF adjustment come from the firm
    configuration (config.py); 1.0 is used when they are not set.
    """
    if result is None:
        result = rules.evaluate(snapshot, rules.RuleContext.from_config(firm))
    m = result.matches[result.matches["active"]].copy()
    excluded = int(m["weighted_amount"].isna().sum())
    m = m[m["weighted_amount"].notna()]
    m["usd"] = _usd_weighted(m, snapshot)

    def tot(fw: str, comps: tuple[str, ...]) -> float:
        """USD total of the active matches of one framework and component(s)."""
        return float(m.loc[(m["framework"] == fw) & m["component"].isin(comps), "usd"].sum())

    hqla = tot("LCR", ("HQLA_L1", "HQLA_L2A", "HQLA_L2B"))
    out = tot("LCR", ("OUTFLOW",))
    inn = tot("LCR", ("INFLOW",))
    oap = firm.lcr_outflow_adjustment_pct or 1.0
    cap = reference_data.parameter("lcr_inflow_cap")
    net = oap * (out - min(inn, cap * out))
    asf = tot("NSFR", ("ASF",))
    rsf = tot("NSFR", ("RSF",))
    radj = firm.nsfr_rsf_adjustment_pct or 1.0
    stwf = tot("STWF", ("STWF",))
    return RoughRatios(
        hqla=hqla, outflows=out, inflows=inn, net_outflows=net, lcr=hqla / net if net > 0 else float("nan"),
        asf=asf, rsf=rsf, nsfr=asf / (radj * rsf) if rsf > 0 else float("nan"), stwf=stwf, excluded_matches=excluded,
    )
