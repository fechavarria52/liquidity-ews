"""Business-day calendar (Federal Reserve holidays).

FR 2052a is not submitted for U.S. bank holidays or weekends (spec 01 §1.3), and
maturities falling on a non-business day settle on the next good business day
(spec 01 §2.2 Maturity Bucket). The holiday set is the Federal Reserve System
schedule: New Year's Day, Martin Luther King Jr. Day, Washington's Birthday,
Memorial Day, Juneteenth (from 2022), Independence Day, Labor Day, Columbus
Day, Veterans Day, Thanksgiving and Christmas. A fixed-date holiday on a Sunday
is observed on the Monday; on a Saturday it is **not** moved (Federal Reserve
Banks stay open on the preceding Friday).
"""

from __future__ import annotations

import datetime as dt
from functools import lru_cache


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + dt.timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


@lru_cache(maxsize=None)
def fed_holidays(year: int) -> frozenset[dt.date]:
    """Federal Reserve holidays observed in ``year``."""
    fixed = [dt.date(year, 1, 1), dt.date(year, 7, 4), dt.date(year, 11, 11), dt.date(year, 12, 25)]
    if year >= 2022:
        fixed.append(dt.date(year, 6, 19))
    observed = set()
    for d in fixed:
        if d.weekday() == 6:  # Sunday -> Monday
            observed.add(d + dt.timedelta(days=1))
        elif d.weekday() == 5:  # Saturday: not observed by the Federal Reserve
            continue
        else:
            observed.add(d)
    observed.update(
        {
            _nth_weekday(year, 1, 0, 3),  # MLK Day
            _nth_weekday(year, 2, 0, 3),  # Washington's Birthday
            _last_weekday(year, 5, 0),  # Memorial Day
            _nth_weekday(year, 9, 0, 1),  # Labor Day
            _nth_weekday(year, 10, 0, 2),  # Columbus Day
            _nth_weekday(year, 11, 3, 4),  # Thanksgiving
        }
    )
    return frozenset(observed)


def is_business_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in fed_holidays(d.year)


def next_business_day(d: dt.date) -> dt.date:
    """``d`` itself if it is a business day, else the next business day (settlement roll)."""
    while not is_business_day(d):
        d += dt.timedelta(days=1)
    return d


def add_business_days(d: dt.date, n: int) -> dt.date:
    step = 1 if n >= 0 else -1
    remaining = abs(n)
    while remaining:
        d += dt.timedelta(days=step)
        if is_business_day(d):
            remaining -= 1
    return d


def business_days_ending(end: dt.date, count: int) -> list[dt.date]:
    """The ``count`` business days ending at ``end`` (inclusive), oldest first."""
    if not is_business_day(end):
        raise ValueError(f"{end} is not a business day")
    out = [end]
    d = end
    while len(out) < count:
        d -= dt.timedelta(days=1)
        if is_business_day(d):
            out.append(d)
    return out[::-1]


def is_month_end_business_day(d: dt.date) -> bool:
    """True if ``d`` is the last business day of its month."""
    return is_business_day(d) and add_business_days(d, 1).month != d.month
