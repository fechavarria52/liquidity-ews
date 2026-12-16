"""Reverse stress test: find how much stronger a scenario's behavioral shocks must be before the firm breaks.

Plain-English summary:
    A normal stress test asks "what happens under this scenario?". A reverse
    stress test asks "how bad would it have to get before we fail?". Here
    every behavioral shock of a scenario is scaled by a multiplier m (m = 1
    is the scenario as configured, m = 2 doubles the shocks), and the module
    searches for the smallest m at which (a) survival falls below the target
    or (b) the 30-day need uses up the buffer. It also names the module
    (deposit decay, rollover failure, ...) that contributes most at that point.

    What goes in: ILST inputs and configuration (search range, tolerance and
    target in ``config/ilst/settings.yaml``, illustrative, Decision D-80).
    What comes out: one ``Breakpoint`` row per scenario, layer and target.

Regulatory basis:
    Decision D-89 (reverse stress). The survival target and buffer test
    follow 12 CFR 252.35 as implemented in engine.py and buffer.py.

How it fits:
    Called by ilst/run.py with ``--reverse-stress``.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ilst --reverse-stress``

Method:

The multiplier m scales every behavioral shock module of the scenario (see
:mod:`.modules`: rates ``min(1, m x rate)``, collateral amounts ``m x amount``);
contractual flows, opening liquidity and the HQLA monetization parameters are
not scaled (they are the counterbalancing side, not the shock). Two breaking
points per scenario and layer:

* **survival**: the smallest m at which the survival horizon falls below the
  target (default 30 days, settings ``survival_target_days``);
* **buffer**: the m at which the 30-day net stressed need equals the buffer
  (PRE layer only - the buffer test excludes management actions).

Both functions of m are monotone (more shock -> earlier wall, larger need), so a
bisection on [0, ``multiplier_max``] is robust. The solver first checks the
bracket: if the target is already breached at m = 0 it reports 0 ("breaks with
no behavioral shock"); if it holds at ``multiplier_max`` it reports
``> multiplier_max``. It then bisects to ``tolerance`` and verifies both ends.
The **binding driver** is the module whose shock adds the largest cumulative
outflow at the breaking point (module flows at m minus module flows at m = 0,
through the wall day, or through day 30 for the buffer).

Vocabulary: bisection (a search that halves the interval each step: try the
middle, keep the half where the answer lies); monotone (only ever moves in
one direction as m grows).
Worked example (survival search, target 30 days, range [0, 20]): m = 10
breaks, search [0, 10]; m = 5 breaks, [0, 5]; m = 2.5 breaks, [0, 2.5];
m = 1.25 holds (survival 40 days), [1.25, 2.5]; m = 1.875 breaks, [1.25,
1.875]; ... until the interval is narrower than the tolerance (1e-4,
Decision D-89), e.g. answer m = 1.53.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from . import concentration as CONC
from .buffer import buffer_assets, governing_buffer
from .engine import POST, PRE, ScenarioRun, run_scenario
from .inputs import IlstInputs
from .schema import IlstConfig


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behavior) that makes the class a dataclass (a simple named container for related fields).
@dataclass
class Breakpoint:
    """One reverse-stress result: scenario, layer (PRE / POST), target, multiplier found, status, bracket and drivers."""

    scenario: str
    layer: str
    target: str
    multiplier: float | None  # None = not reached up to multiplier_max
    status: str  # FOUND | BREAKS_AT_ZERO | NOT_REACHED
    lower: float
    upper: float
    iterations: int
    driver: str
    driver_amount: float
    drivers: dict[str, float]
    detail: str

    def to_dict(self) -> dict[str, object]:
        """Flat dictionary for one output row; drivers become one readable text field."""
        d = self.__dict__.copy()
        d["drivers"] = "; ".join(f"{k} {v:,.0f}" for k, v in self.drivers.items())
        d["multiplier_label"] = (f"{self.multiplier:.4f}" if self.multiplier is not None else f">{self.upper:g}")
        return d


def bisect(pred: Callable[[float], bool], lo: float, hi: float, tol: float, max_iter: int) -> tuple[float, float, int]:
    """Smallest m in (lo, hi] with pred(m) True, given pred(lo) False and pred(hi) True (monotone).

    ``pred`` is a function passed in as an argument ("does the firm break at m?").
    Stops when the interval is narrower than ``tol`` or after ``max_iter`` steps.
    Returns (last m that held, first m that broke, iterations).
    """
    it = 0
    while hi - lo > tol and it < max_iter:
        mid = 0.5 * (lo + hi)
        if pred(mid):
            hi = mid
        else:
            lo = mid
        it += 1
    return lo, hi, it


def _drivers(run: ScenarioRun, through: int, inputs: IlstInputs | None = None, cfg: IlstConfig | None = None) -> dict[str, float]:
    """Outflow caused by each module's shock through ``through``: module(m) - module(0) (m = 0: no behavioral shock)."""
    base = run_scenario(inputs, cfg, run.scenario_id, run.layer, 0.0).modules if inputs is not None else {k: np.zeros_like(v) for k, v in run.modules.items()}
    d = {k: float(-(v[through] - base[k][through])) for k, v in run.modules.items()}
    return dict(sorted(d.items(), key=lambda kv: -kv[1]))


def solve_survival(inputs: IlstInputs, cfg: IlstConfig, scenario_id: str, layer: str = PRE, target_days: int | None = None) -> Breakpoint:
    """Smallest multiplier at which the survival horizon falls below the target (``survival_target_days``)."""
    st = cfg.settings.data
    target = int(target_days if target_days is not None else st["survival_target_days"])
    rs = st["reverse_stress"]
    mmax, tol, mi = float(rs["multiplier_max"]), float(rs["tolerance"]), int(rs["max_iter"])

    def breaks(m: float) -> bool:
        """True if, with shocks scaled by m, the liquidity wall comes before the target day."""
        w = run_scenario(inputs, cfg, scenario_id, layer, m).wall_day
        return w is not None and w < target

    name = f"survival < {target} days"
    # Step 1: check the bracket: already broken with no behavioral shock, or never broken up to the maximum.
    if breaks(0.0):
        r = run_scenario(inputs, cfg, scenario_id, layer, 0.0)
        return Breakpoint(scenario_id, layer, name, 0.0, "BREAKS_AT_ZERO", 0.0, 0.0, 0, "contractual", 0.0, {}, f"wall on day {r.wall_day} with no behavioral shock")
    if not breaks(mmax):
        r = run_scenario(inputs, cfg, scenario_id, layer, mmax)
        return Breakpoint(scenario_id, layer, name, None, "NOT_REACHED", mmax, mmax, 0, "", 0.0, _drivers(r, 30, inputs, cfg), f"survival {r.survival} at m = {mmax:g}")
    # Step 2: bisect, then verify both ends, then find the main driver at the breaking point.
    lo, hi, it = bisect(breaks, 0.0, mmax, tol, mi)
    assert not breaks(lo) and breaks(hi)
    r = run_scenario(inputs, cfg, scenario_id, layer, hi)
    drv = _drivers(r, int(r.wall_day), inputs, cfg)
    k = next(iter(drv))
    return Breakpoint(scenario_id, layer, name, hi, "FOUND", lo, hi, it, k, drv[k], drv, f"wall on day {r.wall_day} at m = {hi:.4f} (survival {run_scenario(inputs, cfg, scenario_id, layer, lo).survival} at m = {lo:.4f})")


def solve_buffer(inputs: IlstInputs, cfg: IlstConfig, scenario_id: str) -> Breakpoint:
    """m at which the 30-day net stressed need (settings need_measure) equals the buffer (PRE layer)."""
    st = cfg.settings.data
    rs = st["reverse_stress"]
    mmax, tol, mi = float(rs["multiplier_max"]), float(rs["tolerance"]), int(rs["max_iter"])
    measure = st["buffer"]["need_measure"]
    ba = buffer_assets(inputs, cfg, cfg.scenario(scenario_id).data)
    # The governing buffer (lower of discounted value and 30-day monetizable amount, Decision D-141).
    buf = governing_buffer(float(ba["buffer_value"].sum()), float(ba["monetizable_30d"].sum()), st["buffer"])[0]
    # Less any concentration excess the treatment excludes, approved limit or not (Decisions D-159, D-139), as in buffer_requirement.
    excl = float(CONC.for_scenario(inputs, cfg.scenario(scenario_id).data)["excluded_total"])
    if excl > 0:
        buf -= excl

    def need(m: float) -> float:
        """30-day net stressed need with shocks scaled by m (PRE layer)."""
        cum = run_scenario(inputs, cfg, scenario_id, PRE, m).stressed_cum[:31]
        return max(0.0, -float(cum[30])) if measure == "day30" else max(0.0, -float(cum.min()))

    name = "buffer exhausted (need = buffer)"
    if need(0.0) >= buf:
        return Breakpoint(scenario_id, PRE, name, 0.0, "BREAKS_AT_ZERO", 0.0, 0.0, 0, "contractual", 0.0, {}, f"need {need(0.0):,.1f} >= buffer {buf:,.1f} with no behavioral shock")
    if need(mmax) < buf:
        r = run_scenario(inputs, cfg, scenario_id, PRE, mmax)
        return Breakpoint(scenario_id, PRE, name, None, "NOT_REACHED", mmax, mmax, 0, "", 0.0, _drivers(r, 30, inputs, cfg), f"need {need(mmax):,.1f} < buffer {buf:,.1f} at m = {mmax:g}")
    lo, hi, it = bisect(lambda m: need(m) >= buf, 0.0, mmax, tol, mi)
    r = run_scenario(inputs, cfg, scenario_id, PRE, hi)
    drv = _drivers(r, 30, inputs, cfg)
    k = next(iter(drv))
    return Breakpoint(scenario_id, PRE, name, hi, "FOUND", lo, hi, it, k, drv[k], drv, f"need {need(lo):,.1f} at m = {lo:.4f}, {need(hi):,.1f} at m = {hi:.4f}; buffer {buf:,.1f}")


def reverse_stress(inputs: IlstInputs, cfg: IlstConfig, scenarios: list[str] | None = None, layers: tuple[str, ...] = (PRE, POST),
                   target_days: int | None = None) -> pd.DataFrame:
    """All breaking points: survival for each scenario and layer (PRE and POST), buffer for each scenario (PRE)."""
    rows = []
    for sid in scenarios or cfg.scenario_ids():
        for lay in layers:
            rows.append(solve_survival(inputs, cfg, sid, lay, target_days).to_dict())
        rows.append(solve_buffer(inputs, cfg, sid).to_dict())
    return pd.DataFrame(rows)
