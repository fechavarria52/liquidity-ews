"""Business-day calendar (Federal Reserve holidays).

Plain-English summary:
    Answers "is this date a business day?", "what is the next business day?" and
    "what date is n business days later?". Used to lay out the daily snapshot
    history and to roll maturities that fall on a weekend or holiday.

Regulatory basis:
    Spec 01 §1.3 (no FR 2052a submission on U.S. bank holidays or weekends) and
    §2.2 (Maturity Bucket: settlement on the next good business day). The holiday
    list is the Federal Reserve System schedule, written in code below (calendar
    facts, not supervisory parameters).

Details:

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
    """The n-th given weekday of a month (weekday 0 = Monday). Example: 3rd Monday of January 2026 is 2026-01-19.

    Reading tip: ``%`` is the remainder after division (``(0 - 3) % 7`` is 4), used
    here to count days forward to the wanted weekday.
    """
    d = dt.date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + dt.timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    """The last given weekday of a month. Example: last Monday of May 2026 (Memorial Day) is 2026-05-25."""
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


# Reading tip: ``@lru_cache`` is a decorator that remembers each result, so the
# holidays of a year are worked out once and then reused.
@lru_cache(maxsize=None)
def fed_holidays(year: int) -> frozenset[dt.date]:
    """Federal Reserve holidays observed in ``year``.

    Example: 4 July 2026 is a Saturday, so it is not moved (no holiday that year
    for Independence Day); 25 December 2022 was a Sunday, observed Monday 26th.
    """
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
    """True for Monday to Friday unless the date is a Federal Reserve holiday."""
    return d.weekday() < 5 and d not in fed_holidays(d.year)


def next_business_day(d: dt.date) -> dt.date:
    """``d`` itself if it is a business day, else the next business day (settlement roll)."""
    while not is_business_day(d):
        d += dt.timedelta(days=1)
    return d


def add_business_days(d: dt.date, n: int) -> dt.date:
    """Move ``n`` business days forward (or backward if ``n`` is negative). Example: Friday 2026-12-04 + 1 = Monday 2026-12-07."""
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
