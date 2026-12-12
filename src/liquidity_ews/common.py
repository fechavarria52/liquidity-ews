"""Shared building blocks of the ratio engines (LCR, NSFR, wSTWF): FX, intragroup exclusion, findings, counterparty groups.

Plain-English summary:
    Small helpers that all three ratio engines need, kept in one place so
    they behave the same everywhere. Nothing here computes a ratio. What goes
    in: match rows (records already paired with a rule) and the firm
    configuration. What comes out: USD amounts, a True/False "intragroup"
    column, and ``Finding`` records.

Contents:

* :func:`usd_rate` / :func:`add_usd` - currency conversion of match rows. The
  synthetic data carry a few EUR/GBP/JPY items; they are converted at the fixed
  synthetic rates of :data:`liquidity_ews.synth.FX_RATES_USD` (D-29, D-41).
  An unknown currency raises: there is no silent 1.0 fallback.
* :func:`intragroup_mask` - the §249.32(m) / §249.33(i) (and NSFR consolidation)
  exclusion of transactions between consolidated entities (D-42).
* :class:`Finding` - a reported assumption, warning or data issue. Engines never
  drop or approximate something without adding a Finding to their result.
* Counterparty groups used by the unsecured-excess routing (spec 02 §15.4) and
  the forecast assumptions.

Regulatory basis:
    §249.3 "financial sector entity" (the FSE set below, as listed in
    Appendices VI-VIII); §249.32(m), §249.33(i) and §249.109 (intragroup
    exclusion, Decision D-42); Decision D-43 (municipalities for VRDN
    structures treated as non-financial wholesale).

How it fits:
    Imported by ``lcr.py``, ``nsfr.py``, ``stwf.py``, the forecast, the ILST
    and the controls. The FX rates themselves live in ``synth.py``
    (``FX_RATES_USD``), because the data are synthetic (Decision D-41).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable

import numpy as np
import pandas as pd

from .config import FirmConfig
from .synth import FX_RATES_USD

# Reading tip: a frozenset is an unchangeable set (a collection with no
# duplicates and no order), good for fast "is X in this group?" tests.
# FSE = financial sector entity; NFWE = non-financial wholesale entity.
#: Financial sector entities as listed in Appendices VI-VIII (§249.3 "financial sector entity").
FSE: frozenset[str] = frozenset({
    "Pension Fund", "Bank", "Broker-Dealer", "Investment Company or Advisor", "Financial Market Utility",
    "Other Supervised Non-Bank Financial Entity", "Non-Regulated Fund",
})
#: Non-financial wholesale counterparties (App VIII list plus Municipalities for VRDN Structures, D-43).
NFWE: frozenset[str] = frozenset({
    "Non-Financial Corporate", "Sovereign", "GSE", "PSE", "MDB", "Other Supranational", "Debt Issuing SPE", "Other",
    "Municipalities for VRDN Structures",
})
RETAIL: frozenset[str] = frozenset({"Retail", "Small Business"})
CENTRAL_BANK = "Central Bank"


def counterparty_group(cp: object) -> str:
    """Put an FR 2052a counterparty type into one of the rule's groups: RETAIL | FSE | CENTRAL_BANK | NFWE | NULL.

    Why: §249.32 and §249.33 set rates by counterparty group (retail,
    financial sector, non-financial wholesale), so routing needs the group.
    Example: "Broker-Dealer" -> "FSE"; "Sovereign" -> "NFWE"; blank -> "NULL"
    (counterparty not reported). An unknown spelling raises an error instead
    of being guessed.
    """
    if not isinstance(cp, str) or cp == "":
        return "NULL"
    if cp in RETAIL:
        return "RETAIL"
    if cp in FSE:
        return "FSE"
    if cp == CENTRAL_BANK:
        return "CENTRAL_BANK"
    if cp in NFWE:
        return "NFWE"
    raise ValueError(f"unknown counterparty type {cp!r}")


def usd_rate(currency: object) -> float:
    """USD value of one unit of a currency, from the fixed synthetic rates (Decision D-29, D-41).

    A blank currency means USD. An unknown currency raises an error: there is
    no silent fallback to 1.0.
    """
    cur = currency if isinstance(currency, str) and currency else "USD"
    if cur not in FX_RATES_USD:
        raise ValueError(f"no FX rate for currency {cur!r} (synthetic rates: {sorted(FX_RATES_USD)})")
    return FX_RATES_USD[cur]


def add_usd(m: pd.DataFrame, cols: Iterable[str] = ("amount", "weighted_amount")) -> pd.DataFrame:
    """Return a copy of match rows with ``fx_rate`` and ``<col>_usd`` columns.

    Example: a EUR record of 10 (millions) with a rate of 1.08 gets
    ``fx_rate`` 1.08 and ``amount_usd`` 10.8. The input table is not changed.
    """
    out = m.copy()
    # Look up each distinct currency once, then map the rate onto every row
    # (vectorised: the whole column at once, instead of row by row).
    cur = out["currency"] if "currency" in out.columns else pd.Series("USD", index=out.index)
    uniq = {c: usd_rate(c) for c in pd.unique(cur.fillna("USD"))}
    out["fx_rate"] = cur.fillna("USD").map(uniq).astype(float)
    for c in cols:
        out[f"{c}_usd"] = out[c].astype(float) * out["fx_rate"]
    return out


def consolidated_entities(firm: FirmConfig) -> frozenset[str]:
    """Legal entities inside the consolidation scope of the reporting entity (legal-entity master in ``config/firm.yaml``)."""
    return frozenset(e.name for e in firm.legal_entities if e.in_consolidation_scope)


def intragroup_mask(m: pd.DataFrame, firm: FirmConfig, keep_rules: Iterable[str] = ()) -> np.ndarray:
    """True for match rows between consolidated entities (excluded by §249.32(m), §249.33(i); D-42).

    A row is intragroup when Internal = Y and its Internal Counterparty is in the
    consolidation scope. Rules listed in ``keep_rules`` (those that explicitly
    target Internal = Y, App VI tables 21 and 25) are never excluded.

    Output: a True/False array, one value per row; True means "exclude".
    A boolean mask like this is then used as ``m[~mask]`` to keep the other rows.
    """
    if m.empty or "internal" not in m.columns:
        return np.zeros(len(m), bool)
    scope = consolidated_entities(firm)
    ic = m["internal_counterparty"] if "internal_counterparty" in m.columns else pd.Series(None, index=m.index)
    mask = (m["internal"] == "Y").to_numpy() & ic.isin(scope).to_numpy()
    if keep_rules:
        mask &= ~m["rule_id"].isin(list(keep_rules)).to_numpy()
    return mask


@dataclass(frozen=True)
class Finding:
    """Something the engine assumed, approximated or could not compute. Never silent.

    Why: a control. Every exclusion, approximation or data problem leaves a
    record a reviewer can see, with the amount involved and the cite.
    Fields: severity (info, assumption, warning or error), a short code such
    as ``UNSECURED_EXCESS_ROUTED``, a message, the amount (USD mn, if any)
    and the cite.

    Reading tip: ``@dataclass(frozen=True)`` above is a decorator (a line
    starting with @ that adds behaviour) making this a dataclass (a simple
    named container for related fields) that cannot be changed once created.
    """

    severity: str  # info | assumption | warning | error
    code: str
    message: str
    amount: float | None = None
    cite: str = ""

    def to_dict(self) -> dict[str, object]:
        """The finding as a dictionary (field name -> value), e.g. for one table row."""
        return asdict(self)


def findings_frame(findings: list[Finding]) -> pd.DataFrame:
    """Findings as a DataFrame (a table, like a spreadsheet tab), one row per finding, fixed columns even when empty."""
    return pd.DataFrame([f.to_dict() for f in findings], columns=["severity", "code", "message", "amount", "cite"])
