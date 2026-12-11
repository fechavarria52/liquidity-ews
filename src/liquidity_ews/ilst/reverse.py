"""Reverse stress: the breaking-point multiplier of a scenario's behavioural shocks.

The multiplier m scales every behavioural shock module of the scenario (see
:mod:`.modules`: rates ``min(1, m x rate)``, collateral amounts ``m x amount``);
contractual flows, opening liquidity and the HQLA monetisation parameters are
not scaled (they are the counterbalancing side, not the shock). Two breaking
points per scenario and layer:

* **survival**: the smallest m at which the survival horizon falls below the
  target (default 30 days, settings ``survival_target_days``);
* **buffer**: the m at which the 30-day net stressed need equals the buffer
  (PRE layer only - the buffer test excludes management actions).

Both functions of m are monotone (more shock -> earlier wall, larger need), so a
bisection on [0, ``multiplier_max``] is robust. The solver first checks the
bracket: if the target is already breached at m = 0 it reports 0 ("breaks with
no behavioural shock"); if it holds at ``multiplier_max`` it reports
``> multiplier_max``. It then bisects to ``tolerance`` and verifies both ends.
The **binding driver** is the module whose shock adds the largest cumulative
outflow at the breaking point (module flows at m minus module flows at m = 0,
through the wall day, or through day 30 for the buffer).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from .buffer import buffer_assets
from .engine import POST, PRE, ScenarioRun, run_scenario
from .inputs import IlstInputs
from .schema import IlstConfig


@dataclass
class Breakpoint:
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
        d = self.__dict__.copy()
        d["drivers"] = "; ".join(f"{k} {v:,.0f}" for k, v in self.drivers.items())
        d["multiplier_label"] = (f"{self.multiplier:.4f}" if self.multiplier is not None else f">{self.upper:g}")
        return d


def bisect(pred: Callable[[float], bool], lo: float, hi: float, tol: float, max_iter: int) -> tuple[float, float, int]:
    """Smallest m in (lo, hi] with pred(m) True, given pred(lo) False and pred(hi) True (monotone)."""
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
    """Outflow caused by each module's shock through ``through``: module(m) - module(0) (m = 0: no behavioural shock)."""
    base = run_scenario(inputs, cfg, run.scenario_id, run.layer, 0.0).modules if inputs is not None else {k: np.zeros_like(v) for k, v in run.modules.items()}
    d = {k: float(-(v[through] - base[k][through])) for k, v in run.modules.items()}
    return dict(sorted(d.items(), key=lambda kv: -kv[1]))


def solve_survival(inputs: IlstInputs, cfg: IlstConfig, scenario_id: str, layer: str = PRE, target_days: int | None = None) -> Breakpoint:
    st = cfg.settings.data
    target = int(target_days if target_days is not None else st["survival_target_days"])
    rs = st["reverse_stress"]
    mmax, tol, mi = float(rs["multiplier_max"]), float(rs["tolerance"]), int(rs["max_iter"])

    def breaks(m: float) -> bool:
        w = run_scenario(inputs, cfg, scenario_id, layer, m).wall_day
        return w is not None and w < target

    name = f"survival < {target} days"
    if breaks(0.0):
        r = run_scenario(inputs, cfg, scenario_id, layer, 0.0)
        return Breakpoint(scenario_id, layer, name, 0.0, "BREAKS_AT_ZERO", 0.0, 0.0, 0, "contractual", 0.0, {}, f"wall on day {r.wall_day} with no behavioural shock")
    if not breaks(mmax):
        r = run_scenario(inputs, cfg, scenario_id, layer, mmax)
        return Breakpoint(scenario_id, layer, name, None, "NOT_REACHED", mmax, mmax, 0, "", 0.0, _drivers(r, 30, inputs, cfg), f"survival {r.survival} at m = {mmax:g}")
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
    buf = float(buffer_assets(inputs, cfg, cfg.scenario(scenario_id).data)["buffer_value"].sum())

    def need(m: float) -> float:
        cum = run_scenario(inputs, cfg, scenario_id, PRE, m).stressed_cum[:31]
        return max(0.0, -float(cum[30])) if measure == "day30" else max(0.0, -float(cum.min()))

    name = "buffer exhausted (need = buffer)"
    if need(0.0) >= buf:
        return Breakpoint(scenario_id, PRE, name, 0.0, "BREAKS_AT_ZERO", 0.0, 0.0, 0, "contractual", 0.0, {}, f"need {need(0.0):,.1f} >= buffer {buf:,.1f} with no behavioural shock")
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
    rows = []
    for sid in scenarios or cfg.scenario_ids():
        for lay in layers:
            rows.append(solve_survival(inputs, cfg, sid, lay, target_days).to_dict())
        rows.append(solve_buffer(inputs, cfg, sid).to_dict())
    return pd.DataFrame(rows)
