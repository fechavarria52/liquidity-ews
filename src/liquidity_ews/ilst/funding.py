"""Counterbalancing capacity: HQLA monetisation (haircuts + daily caps) and funding-type management actions.

A **channel** turns a pool into cash: an HQLA asset class sold outright
(``hqla_sale``, layer ``monetisation``) or repo'd, a secured-borrowing capacity
(FHLB / discount window) or a non-HQLA asset sale (layer ``action``). Channels
on the same pool share it (a security repo'd cannot also be sold).

Rules (D-83):

* proceeds = market value x (1 - haircut); for borrowing capacity the pool is
  already the lendable value (haircut 0);
* a channel can deliver proceeds from day ``start_day + settlement_lag_days``;
  its **daily cap** limits the *cumulative* market value used through day d to
  ``cap x (d - first_day + 1)`` - capacity not used on a day can be used later
  (the treasury may sell ahead of need and hold cash), but never faster;
* monetisation is **need-driven**: on each day the cumulative position
  ``opening liquidity + cumulative stressed net flows + cumulative proceeds`` is
  brought back to zero if negative, drawing channels in priority order. Nothing
  is raised on a day the position is non-negative, and proceeds are never
  reversed;
* the **survival horizon** ("time-to-wall") is the first day the position stays
  negative after every channel has given what its caps and pool allow
  (reported ``>365`` when there is none).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .inputs import NDAYS

EPS = 1e-6  # USD millions (one dollar): a closing position below -EPS is a wall


@dataclass(frozen=True)
class Channel:
    name: str
    layer: str  # monetisation | action
    pool: str
    priority: float
    haircut: float
    daily_cap_mv: float
    first_day: int  # first day proceeds are available (start + settlement lag)


@dataclass
class FundingResult:
    closing: np.ndarray  # closing liquidity position by day (cumulative)
    proceeds: pd.DataFrame  # day x channel daily proceeds
    usage: pd.DataFrame  # per channel: pool, mv used, proceeds, capacity left
    wall_day: int | None

    @property
    def survival_label(self) -> str:
        return ">365" if self.wall_day is None else str(self.wall_day)


def fund(cash0: float, cum_flows: np.ndarray, channels: list[Channel], pools: dict[str, float]) -> FundingResult:
    """Need-driven funding of the cumulative stressed position (see module docstring)."""
    order = sorted(channels, key=lambda c: (c.priority, c.name))
    used = {c.name: 0.0 for c in order}
    rem = dict(pools)
    daily = np.zeros((NDAYS, len(order)))
    closing = np.zeros(NDAYS)
    raised = 0.0
    wall = None
    for d in range(NDAYS):
        pos = cash0 + float(cum_flows[d]) + raised
        if pos < -EPS:
            deficit = -pos
            for j, c in enumerate(order):
                if deficit <= EPS:
                    break
                if d < c.first_day or c.haircut >= 1.0:
                    continue
                cap_cum = c.daily_cap_mv * (d - c.first_day + 1)
                avail = min(cap_cum - used[c.name], rem.get(c.pool, 0.0))
                if avail <= EPS:
                    continue
                unit = 1.0 - c.haircut
                take = min(avail, deficit / unit)
                used[c.name] += take
                rem[c.pool] -= take
                daily[d, j] += take * unit
                deficit -= take * unit
                raised += take * unit
            pos = cash0 + float(cum_flows[d]) + raised
        closing[d] = pos
        if wall is None and pos < -EPS:
            wall = d
    proceeds = pd.DataFrame(daily, columns=[c.name for c in order])
    usage = pd.DataFrame([{"channel": c.name, "layer": c.layer, "pool": c.pool, "priority": c.priority, "haircut": c.haircut,
                           "daily_cap_mv": c.daily_cap_mv, "first_day": c.first_day, "mv_used": used[c.name],
                           "proceeds": float(proceeds[c.name].sum()), "pool_left_mv": rem.get(c.pool, 0.0)} for c in order])
    return FundingResult(closing, proceeds, usage, wall)
