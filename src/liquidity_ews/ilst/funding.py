"""Turn a stressed cash-flow path into a closing liquidity position by drawing on counterbalancing capacity (HQLA sales, repo, FHLB, asset sales).

Plain-English summary:
    Counterbalancing capacity is what the firm can turn into cash under
    stress. Each day, if the cumulative position is negative, this module
    draws cash from channels in priority order, respecting each channel's
    haircut, daily cap and settlement lag, until the position is back to zero
    or nothing is left. The first day it cannot is the wall.

    What goes in: opening cash, the cumulative stressed flows, the channels
    and the pools. What comes out: a ``FundingResult`` (closing position by
    day, proceeds by channel, usage, wall day). Parameters come from
    ``config/ilst/`` (illustrative, Decision D-80).

Regulatory basis:
    12 CFR 252.35(b)(3)(iii)-(iv) (haircuts, monetisable under the scenario)
    as applied in Decision D-83.

How it fits:
    Called by engine.run_scenario.

Worked example: opening cash 0; day 1 cumulative flows -10; Level 1 channel,
haircut 2%, daily cap 5 market value, available from day 1. Day 1: the cap
allows 5 MV -> 4.9 cash; position -5.1 < 0: wall on day 1 (if no other
channel). With a cap of 20, it sells 10.2 MV -> 10 cash and the position is 0.

Rules:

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


# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with @
# that adds behaviour) making the class a dataclass (a simple named container for
# related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class Channel:
    """One way of raising cash: its pool, priority (lower first), haircut, daily cap (market value) and first day."""

    name: str
    layer: str  # monetisation | action
    pool: str
    priority: float
    haircut: float
    daily_cap_mv: float
    first_day: int  # first day proceeds are available (start + settlement lag)


@dataclass
class FundingResult:
    """Output of :func:`fund`: closing position per day, proceeds per day and channel, usage per channel, wall day."""

    closing: np.ndarray  # closing liquidity position by day (cumulative)
    proceeds: pd.DataFrame  # day x channel daily proceeds
    usage: pd.DataFrame  # per channel: pool, mv used, proceeds, capacity left
    wall_day: int | None

    @property
    def survival_label(self) -> str:
        """Wall day as text, or ">365" when the position never stays negative within the year."""
        return ">365" if self.wall_day is None else str(self.wall_day)


def fund(cash0: float, cum_flows: np.ndarray, channels: list[Channel], pools: dict[str, float]) -> FundingResult:
    """Need-driven funding of the cumulative stressed position (see module docstring)."""
    # Channels in priority order (ties broken by name, so the result is reproducible).
    order = sorted(channels, key=lambda c: (c.priority, c.name))
    used = {c.name: 0.0 for c in order}
    rem = dict(pools)
    daily = np.zeros((NDAYS, len(order)))
    closing = np.zeros(NDAYS)
    raised = 0.0
    wall = None
    for d in range(NDAYS):
        # Step 1: position before raising anything today.
        pos = cash0 + float(cum_flows[d]) + raised
        # Step 2: if negative, draw channels in order until the deficit is covered or all are exhausted.
        if pos < -EPS:
            deficit = -pos
            for j, c in enumerate(order):
                if deficit <= EPS:
                    break
                if d < c.first_day or c.haircut >= 1.0:
                    continue
                # Cumulative cap: unused capacity from earlier days can be used later, never faster (D-83).
                cap_cum = c.daily_cap_mv * (d - c.first_day + 1)
                avail = min(cap_cum - used[c.name], rem.get(c.pool, 0.0))
                if avail <= EPS:
                    continue
                # Market value needed to raise the deficit after the haircut: deficit / (1 - haircut).
                unit = 1.0 - c.haircut
                take = min(avail, deficit / unit)
                used[c.name] += take
                rem[c.pool] -= take
                daily[d, j] += take * unit
                deficit -= take * unit
                raised += take * unit
            pos = cash0 + float(cum_flows[d]) + raised
        # Step 3: record the closing position; the first day it stays negative is the wall.
        closing[d] = pos
        if wall is None and pos < -EPS:
            wall = d
    proceeds = pd.DataFrame(daily, columns=[c.name for c in order])
    usage = pd.DataFrame([{"channel": c.name, "layer": c.layer, "pool": c.pool, "priority": c.priority, "haircut": c.haircut,
                           "daily_cap_mv": c.daily_cap_mv, "first_day": c.first_day, "mv_used": used[c.name],
                           "proceeds": float(proceeds[c.name].sum()), "pool_left_mv": rem.get(c.pool, 0.0)} for c in order])
    return FundingResult(closing, proceeds, usage, wall)
