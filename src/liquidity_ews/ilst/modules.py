"""Behavioural shock modules of the ILST: pluggable components (deposit decay, wholesale rollover failure, inflow rollover, facility drawdown, collateral triggers), each with its own parameters.

Plain-English summary:
    Each module models one way a stress hurts liquidity, applied only to the
    records it "owns". It returns, for each day 0..365, the cumulative change
    it makes to the contractual cash flows. "Pluggable" means a new module can
    be added without touching the others (see :func:`register_module`).
    Parameters (run-off curves, failure rates, notches, shares) come from the
    scenario files in ``config/ilst/`` and are illustrative (Decision D-80).

Regulatory basis:
    12 CFR 252.35(a) stress test assumptions; 12 CFR 252.35(a)(5)(iii) (no
    value from lines of credit within 30 days); Decisions D-81 (exclusive
    record ownership), D-87 (open deposits), D-91 (downgrade triggers by notch).

How it fits:
    Built by engine.build_modules; the multiplier is used by reverse.py and
    the validation sensitivities.

Vocabulary: a base class (``ShockModule``) defines what every module looks
like; a subclass (e.g. ``DepositDecay(_LiabilityRunoff)``) inherits that and
fills in the details. ``floor(h / T)`` is h divided by T rounded down.

Worked example (deposit decay, open deposit): balance 1,000, cumulative
run-off curve 20% by day 30. Contractual view: -1,000 on day 0. Module
adjustment through day 30: +1,000 - 1,000 x 0.20 = +800, so the stressed
cumulative flow is -200 (the run-off). With multiplier m = 2 the curve is
min(1, 2 x 20%) = 40% and the stressed flow is -400.

Design:

A module owns a set of records (``IlstInputs.records.owner``; ownership is
exclusive) and returns its **adjustment** to the contractual cash flows of those
records (or, for off-ladder contingent items, the full stressed flow) as a
cumulative signed amount per day 0..365 (inflow +, outflow -). Contractual flows
are never modified in place: ``total = contractual + sum(module adjustments)``.

Every module takes a severity ``multiplier`` m (reverse stress, sensitivities):
rate-like parameters (cumulative run-off / failure / draw curves, re-lend shares,
trigger run-off) are scaled ``min(1, m x value)``; amount-like parameters
(downgrade collateral, MTM collateral, deliverables) are scaled ``m x value``.
m = 1 is the configured scenario; m = 0 removes the behavioural shock.

Closed forms (Excel-reproducible), with N the cumulative curve of a segment:

* **liability run-off** (deposit_decay, wholesale_rollover):
  open balance B (contractual: -B on day 0): adjustment through day h =
  +B - B N(h) (the demand amount is reversed and replaced by the run-off curve);
  term piece a maturing on day T (contractual: -a on day T): adjustment through
  day h = a [T <= h] - a N(floor(h / T) T) - the non-rolled share leaves at each
  maturity T, 2T, ... and the rest is rolled like-for-like (same as the forecast
  ladder, D-70);
* **inflow rollover** (inflow_rollover): term asset piece a maturing on T,
  re-lend share r: received through h = a (1 - r^K), K = floor(h / T); adjustment
  = received - a [T <= h]. Open assets: adjustment -a (1 - open_assets_inflow) on day 0;
* **facility drawdown**: undrawn U, cumulative draw D(h): -U D(h); committed
  lines purchased (I.O.4) give nothing within 30 days (12 CFR 252.35(a)(5)(iii))
  and ``purchased_lines_draw_after_30d`` x U on day 31;
* **collateral triggers**: cumulative collateral required at the configured
  notch (O.O.13-16) plus lost rehypothecation rights (O.O.9-12), posted evenly
  over ``posting_days`` from ``downgrade_day``; open trigger deposits (O.D
  Trigger = Y) reversed on day 0 and ``trigger_deposit_runoff`` x B paid on the
  downgrade day; ``mtm_collateral_share`` x O.O.8 spread over days 1..30;
  ``required_deliverables_share`` x S.DC.13/15/16 on day 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

import numpy as np
import pandas as pd

from .inputs import NDAYS, NOTCH_COLLATERAL, NOTCH_REHYP, MTM_PRODUCT, SDC_DELIVERABLES, PURCHASED_LINES, IlstInputs

# Day numbers 0..365 (NDAYS = 366) as a numpy array, so curves are computed for all days at once.
DAYS = np.arange(NDAYS)


def curve_array(points: Mapping[int, float]) -> np.ndarray:
    """Cumulative curve N(d), d = 0..365: 0 at day 0, linear between the points, flat after the last one.

    Example: points {30: 0.2, 90: 0.35} -> N(15) = 0.10, N(30) = 0.20, N(60) = 0.275, N(200) = 0.35.
    ``np.interp`` does the straight-line interpolation.
    """
    xs = [0] + sorted(int(k) for k in points)
    ys = [0.0] + [float(points[k]) for k in sorted(points, key=int)]
    return np.interp(DAYS, xs, ys)


# Specificity weights for segment matching (same scheme as forecast/assumptions.match).
SEG_FILTERS = (("products", "product", 16), ("tables", "table", 8))


def assign_segments(recs: pd.DataFrame, segments: list[dict[str, Any]], module: str) -> np.ndarray:
    """Most specific matching segment per record (products 16 > tables 8; counterparty group 2; insured 1; collateral 1).

    Raises when a record matches no segment or two segments equally well (no silent default)."""
    n = len(recs)
    if n == 0:
        return np.zeros(0, int)
    score = np.full((n, len(segments)), -1, dtype=int)
    for j, s in enumerate(segments):
        sc = np.zeros(n, dtype=int)
        ok = np.ones(n, dtype=bool)
        for key, col, w in SEG_FILTERS:
            if key in s:
                m = recs[col].isin(s[key]).to_numpy()
                ok &= m
                sc += w
        for key, col, w in (("counterparty_group", "cp_group", 2), ("insured", "insured", 1), ("collateral", "collateral", 1)):
            if key in s and s[key] != "ANY":
                ok &= (recs[col] == s[key]).to_numpy()
                sc += w
        score[:, j] = np.where(ok, sc, -1)
    best = score.max(axis=1)
    if (best < 0).any():
        bad = recs[best < 0][["table", "record_id", "product"]].head(5).to_dict("records")
        raise ValueError(f"{module}: {int((best < 0).sum())} records match no segment, e.g. {bad}")
    nb = (score == best[:, None]).sum(axis=1)
    if (nb > 1).any():
        bad = recs[nb > 1][["table", "record_id", "product"]].head(5).to_dict("records")
        raise ValueError(f"{module}: ambiguous segments (equally specific) for {bad}")
    return score.argmax(axis=1)


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour) making the class a dataclass (a simple named container for related fields).
@dataclass
class ModuleOutput:
    """A module's result: its cumulative signed adjustment per day and, optionally, per-record detail."""

    name: str
    cumulative: np.ndarray  # cumulative signed adjustment through day d, d = 0..365
    detail: pd.DataFrame | None = None  # per record: table, record_id, product, segment, cum_<h> for the requested horizons

    @property
    def daily(self) -> np.ndarray:
        """Day-by-day amounts (differences of the cumulative series)."""
        return np.diff(np.concatenate([[0.0], self.cumulative]))


class ShockModule:
    """Base class. Subclasses set ``name`` and implement :meth:`run`."""

    name = "base"
    owns_tables: tuple[str, ...] = ()

    def __init__(self, params: Mapping[str, Any], inputs: IlstInputs, scenario: Mapping[str, Any]) -> None:
        """Store the module's parameters (from the scenario YAML), the shared ILST inputs and the scenario; ``enabled`` switches the module off."""
        self.params = dict(params)
        self.inputs = inputs
        self.scenario = scenario
        self.enabled = bool(params.get("enabled", True))

    def run(self, multiplier: float = 1.0, horizons: tuple[int, ...] = (), extra: Mapping[str, Any] | None = None) -> ModuleOutput:
        """Compute the module's adjustment; every subclass must provide its own version."""
        raise NotImplementedError

    def _zero(self, horizons: tuple[int, ...]) -> ModuleOutput:
        """An all-zero result: no stressed flows (used when the module is off or has no records)."""
        return ModuleOutput(self.name, np.zeros(NDAYS), pd.DataFrame(columns=["module", "table", "record_id", "product", "segment", *[f"cum_{h}" for h in horizons]]) if horizons else None)


def _detail(name: str, keys: pd.DataFrame, seg_labels: list[str], seg: np.ndarray, cum_at: Callable[[int], np.ndarray], horizons: tuple[int, ...]) -> pd.DataFrame:
    """Per-record adjustment at each requested horizon (for lineage); ``cum_at`` is a function giving the amounts at day h."""
    d = keys[["table", "record_id", "product"]].copy()
    d.insert(0, "module", name)
    d["segment"] = [seg_labels[i] for i in seg] if len(seg) else []
    for h in horizons:
        d[f"cum_{h}"] = cum_at(h)
    return d.groupby(["module", "table", "record_id", "product", "segment"], as_index=False, sort=False).sum()


class _LiabilityRunoff(ShockModule):
    """Shared engine of deposit_decay and wholesale_rollover."""

    def _records(self) -> pd.DataFrame:
        """The flow pieces this module owns (Decision D-81), minus any it hands to another module."""
        p = self.inputs.pieces
        return p[(p["owner"] == self.name) & ~self._excluded_mask(p)]

    def _excluded_mask(self, p: pd.DataFrame) -> pd.Series:
        """Pieces to leave out of this module; none by default (DepositDecay overrides this)."""
        return pd.Series(False, index=p.index)

    def run(self, multiplier: float = 1.0, horizons: tuple[int, ...] = (), extra: Mapping[str, Any] | None = None) -> ModuleOutput:
        """Stress the owned liabilities: each piece runs off along its segment's curve, scaled by ``multiplier``; returns the cumulative adjustment per day."""
        if not self.enabled:
            return self._zero(horizons)
        p = self._records()
        if p.empty:
            return self._zero(horizons)
        # Step 1: segment of each record, and its curve scaled by the multiplier (capped at 100%).
        segs = self.params["segments"]
        seg = assign_segments(p, segs, self.name)
        curves = np.stack([np.minimum(1.0, multiplier * curve_array(s["curve"])) for s in segs])
        a = p["amount_usd"].to_numpy(float)
        T = p["day"].to_numpy(int)
        # Step 2: aggregate by (segment, T): cumulative adjustment matrix
        key = pd.DataFrame({"seg": seg, "T": T, "a": a}).groupby(["seg", "T"], as_index=False)["a"].sum()
        cum = np.zeros(NDAYS)
        for s, t, amt in key.itertuples(index=False):
            cum += amt * _liab_cum(curves[s], int(t))
        det = None
        if horizons:
            def cum_at(h: int) -> np.ndarray:
                """Per-record cumulative adjustment on day ``h`` (for the detail table)."""
                return a * np.array([_liab_cum(curves[s], int(t))[h] for s, t in zip(seg, T)])
            det = _detail(self.name, p, [s.get("label", f"segment {i}") for i, s in enumerate(segs)], seg, cum_at, horizons)
        return ModuleOutput(self.name, cum, det)


def _liab_cum(N: np.ndarray, T: int) -> np.ndarray:
    """Cumulative signed adjustment per unit amount, liability piece maturing on day T (0 = open).

    Example (T = 10, N(10) = 5%, N(20) = 10%): day 9 -> 0; day 10 -> 1 - 0.05
    = 0.95 (the contractual -1 is undone except the 5% that leaves); day 20 ->
    1 - 0.10 = 0.90.
    """
    if T == 0:
        return 1.0 - N  # +1 on day 0 (reversal), -N(d) cumulative run-off
    K = DAYS // T
    return (DAYS >= T).astype(float) - N[np.minimum(K * T, NDAYS - 1)] * (K >= 1)


class DepositDecay(_LiabilityRunoff):
    """Deposit decay curves by product x counterparty group x insured (O.D records)."""

    name = "deposit_decay"

    def _excluded_mask(self, p: pd.DataFrame) -> pd.Series:
        """Leave out trigger deposits when the scenario has a downgrade: collateral_triggers stresses them instead (Decision D-91)."""
        # open trigger deposits move to collateral_triggers when the scenario applies a downgrade
        ct = self.scenario["modules"]["collateral_triggers"]
        if ct["enabled"] and ct["downgrade_notches"] > 0:
            return p["trigger_deposit"].astype(bool)
        return pd.Series(False, index=p.index)


class WholesaleRollover(_LiabilityRunoff):
    """Wholesale rollover failure by counterparty group x collateral level (O.W, O.S records)."""

    name = "wholesale_rollover"


class InflowRollover(ShockModule):
    """Share of maturing contractual inflows re-lent (franchise preservation) instead of received (I.U, I.S, I.O)."""

    name = "inflow_rollover"

    def run(self, multiplier: float = 1.0, horizons: tuple[int, ...] = (), extra: Mapping[str, Any] | None = None) -> ModuleOutput:
        """Stress contractual inflows: a share of each maturing inflow is re-lent instead of received, scaled by ``multiplier``; POST actions may stop re-lending from a given day."""
        if not self.enabled:
            return self._zero(horizons)
        p = self.inputs.pieces
        p = p[p["owner"] == self.name]
        if p.empty:
            return self._zero(horizons)
        segs = self.params["segments"]
        seg = assign_segments(p, segs, self.name)
        r = np.array([min(1.0, multiplier * float(s["relend_share"])) for s in segs])[seg]
        open_in = float(self.params["open_assets_inflow"])
        a = p["amount_usd"].to_numpy(float)
        T = p["day"].to_numpy(int)
        curtail = np.full(len(p), np.inf)
        if extra and extra.get("curtail"):
            for c in extra["curtail"]:
                m = p["cp_group"].isin(c["counterparty_groups"]).to_numpy() & p["table"].isin(c["tables"]).to_numpy()
                curtail = np.where(m, np.minimum(curtail, float(c["start_day"])), curtail)
        key = pd.DataFrame({"r": r, "T": T, "c": curtail, "a": a}).groupby(["r", "T", "c"], as_index=False)["a"].sum()
        cum = np.zeros(NDAYS)
        for rr, t, cc, amt in key.itertuples(index=False):
            cum += amt * _inflow_cum(float(rr), int(t), float(cc), open_in)
        det = None
        if horizons:
            def cum_at(h: int) -> np.ndarray:
                """Per-record cumulative adjustment on day ``h`` (for the detail table)."""
                return a * np.array([_inflow_cum(float(rr), int(t), float(cc), open_in)[h] for rr, t, cc in zip(r, T, curtail)])
            det = _detail(self.name, p, [s.get("label", f"segment {i}") for i, s in enumerate(segs)], seg, cum_at, horizons)
        return ModuleOutput(self.name, cum, det)


def _inflow_cum(r: float, T: int, curtail_from: float, open_in: float) -> np.ndarray:
    """Cumulative signed adjustment per unit of a contractual inflow piece maturing on day T.

    Example (T = 10, re-lend share r = 0.5): day 10 -> received 1 - 0.5 = 0.5,
    adjustment 0.5 - 1 = -0.5; day 20 -> received 1 - 0.25 = 0.75, adjustment -0.25.
    ``curtail_from`` (POST action) stops re-lending from that day on.
    """
    if T == 0:
        return np.full(NDAYS, -(1.0 - open_in))
    K = DAYS // T
    received = 1.0 - np.power(r, K)
    if np.isfinite(curtail_from):
        kstar = max(1, int(np.ceil(curtail_from / T)))
        received = np.where(K >= kstar, 1.0, received)
    return received - (DAYS >= T).astype(float)


class FacilityDrawdown(ShockModule):
    """Draws on undrawn committed facilities provided; committed lines purchased (I.O.4) never within 30 days."""

    name = "facility_drawdown"

    def run(self, multiplier: float = 1.0, horizons: tuple[int, ...] = (), extra: Mapping[str, Any] | None = None) -> ModuleOutput:
        """Stress committed facilities: provided lines are drawn along the segment curves; purchased lines count only after day 30 (12 CFR 252.35(a)(5)(iii))."""
        if not self.enabled:
            return self._zero(horizons)
        c = self.inputs.contingent
        prov = c[c["product"].isin(["O.O.4", "O.O.5", "O.O.6", "O.O.7", "O.O.17", "O.O.18"])]
        purch = c[c["product"].isin(PURCHASED_LINES)]
        segs = self.params["segments"]
        seg = assign_segments(prov, segs, self.name)
        curves = np.stack([np.minimum(1.0, multiplier * curve_array(s["curve"])) for s in segs])
        U = prov["amount_usd"].to_numpy(float)
        cum = np.zeros(NDAYS)
        for s in np.unique(seg):
            cum -= U[seg == s].sum() * curves[s]
        share31 = float(self.params["purchased_lines_draw_after_30d"])
        pu = purch["amount_usd"].to_numpy(float)
        step = (DAYS >= 31).astype(float)  # 12 CFR 252.35(a)(5)(iii): no value within 30 days
        cum += pu.sum() * share31 * step
        det = None
        if horizons:
            labels = [s.get("label", f"segment {i}") for i, s in enumerate(segs)]
            d1 = _detail(self.name, prov, labels, seg, lambda h: -U * curves[seg, h], horizons)
            d2 = _detail(self.name, purch, ["committed lines purchased (I.O.4)"], np.zeros(len(purch), int), lambda h: pu * share31 * step[h], horizons)
            det = pd.concat([d1, d2], ignore_index=True)
        return ModuleOutput(self.name, cum, det)


class CollateralTriggers(ShockModule):
    """Rating-downgrade collateral and deposit triggers by notch, MTM collateral calls, derivative deliverables."""

    name = "collateral_triggers"

    def items(self, multiplier: float = 1.0) -> pd.DataFrame:
        """One row per triggered item: table, record_id, product, item, amount_usd (scaled), start_day, days, reversal (day-0 reversal amount)."""
        prm = self.params
        n = int(prm["downgrade_notches"])
        d0, pdays = int(prm["downgrade_day"]), int(prm["posting_days"])
        c = self.inputs.contingent
        rows = []
        if n > 0:
            prods = [NOTCH_COLLATERAL[n]] + ([NOTCH_REHYP[n]] if prm["loss_of_rehypothecation"] else [])
            for r in c[c["product"].isin(prods)].itertuples(index=False):
                lab = f"{n}-notch collateral required" if r.product == NOTCH_COLLATERAL[n] else f"{n}-notch loss of rehypothecation rights"
                rows.append((r.table, r.record_id, r.product, lab, multiplier * r.amount_usd, d0, pdays, 0.0))
            p = self.inputs.pieces
            td = p[(p["owner"] == "deposit_decay") & p["trigger_deposit"].astype(bool)]
            share = min(1.0, multiplier * float(prm["trigger_deposit_runoff"]))
            for r in td.itertuples(index=False):
                rows.append((r.table, r.record_id, r.product, "trigger deposit run-off", share * r.amount_usd, d0, 1, r.amount_usd))
        mtm = float(prm["mtm_collateral_share"])
        for r in c[c["product"] == MTM_PRODUCT].itertuples(index=False):
            rows.append((r.table, r.record_id, r.product, "MTM collateral calls (O.O.8)", multiplier * mtm * r.amount_usd, 1, 30, 0.0))
        dl = float(prm["required_deliverables_share"])
        for r in c[c["product"].isin(SDC_DELIVERABLES)].itertuples(index=False):
            rows.append((r.table, r.record_id, r.product, "derivative collateral deliverables", multiplier * dl * r.amount_usd, 1, 1, 0.0))
        return pd.DataFrame(rows, columns=["table", "record_id", "product", "segment", "amount_usd", "start_day", "days", "reversal"])

    def run(self, multiplier: float = 1.0, horizons: tuple[int, ...] = (), extra: Mapping[str, Any] | None = None) -> ModuleOutput:
        """Spread each triggered item (see :meth:`items`) evenly over its posting days from its start day and add the results day by day."""
        if not self.enabled:
            return self._zero(horizons)
        it = self.items(multiplier)
        cum = np.zeros(NDAYS)
        per = []
        for r in it.itertuples(index=False):
            frac = np.clip((DAYS - r.start_day + 1) / r.days, 0.0, 1.0)
            c = -r.amount_usd * frac + r.reversal
            cum += c
            per.append(c)
        det = None
        if horizons:
            d = it[["table", "record_id", "product", "segment"]].copy()
            d.insert(0, "module", self.name)
            for h in horizons:
                d[f"cum_{h}"] = [x[h] for x in per]
            det = d
        return ModuleOutput(self.name, cum, det)


#: Registry of shock modules (pluggable: :func:`register_module` adds one; the engine runs them in this order).
# Registry: module name (as used under ``modules:`` in the scenario YAML) -> class.
# The order here is the order in which modules are applied and reported.
MODULES: dict[str, type[ShockModule]] = {
    "deposit_decay": DepositDecay,
    "wholesale_rollover": WholesaleRollover,
    "collateral_triggers": CollateralTriggers,
    "facility_drawdown": FacilityDrawdown,
    "inflow_rollover": InflowRollover,
}


def register_module(cls: type[ShockModule]) -> type[ShockModule]:
    """Add a module class (its ``name`` must also be a key under ``modules:`` of the scenario files)."""
    MODULES[cls.name] = cls
    return cls
