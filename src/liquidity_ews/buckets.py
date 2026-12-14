"""Work with FR 2052a maturity buckets (Appendix IV-a) and the bucket tailoring rules of Appendix IV-b.

Plain-English summary:
    FR 2052a does not report exact maturity dates; it reports a maturity
    bucket per record ("Open", "Day 1" ... "Day 60", "61 - 67 Days", ...,
    ">5 Yr", "Perpetual": 76 labels). This module knows every label, its
    order and its calendar-day range, and groups labels into the sets the
    rules use (LCR "within 30 days", NSFR "less than six months", FR Y-15
    columns). It also says which buckets a firm may use after the Appendix
    IV-b tailoring.

    What goes in: bucket labels or day counts. What comes out: day ranges,
    labels, True/False tests and sets of labels. It does not read records.

Regulatory basis:
    Appendix IV-a (bucket list), Appendix IV-b (tailoring by category),
    §249.31(a)(4) and App VI fn2 (Open counts as within 30 days), App VIII
    fn2 (Open counts as "less than" six months / one year). Decisions D-10
    (day bounds) and D-14 (tailoring only on election).

How it fits:
    Used by validation (schema.py), the rule evaluator (rules.py), the data
    generator (synth.py), the LCR add-on (lcr.py) and the forecast ladder.

Helpers used by validation, the rule evaluator, the generator and (in step 3)
the LCR maturity-mismatch add-on and the cash-flow ladder:

* :func:`bucket_range` - calendar-day range of a bucket ("Day N" = T+N calendar days);
* :func:`bucket_for_days` - the bucket of a residual maturity in calendar days;
* :func:`is_le30` - the "<= 30 calendar days" test of Appendix VI (Open included,
  §249.31(a)(4) and App VI fn2);
* :func:`bucket_order` / :func:`sort_buckets` - the Appendix IV-a ordering;
* token sets used by the mapping tables: LCR ``{LE30}``/``{GT30}`` (spec 02 §5),
  NSFR ``LT_6M`` ... ``GE_1Y`` (spec 03 §3) and STWF ``LE_30D`` ... ``D181_365``
  (spec 03 §13).

Day bounds of the yearly buckets (365/730/1095/1460/1825) are the
``maturity_buckets.csv`` convention (365-day years, no leap-day adjustment);
see ``docs/decisions.md`` D-10.

Reading tip: a tuple such as ``("a", "b")`` is a fixed list; a frozenset is an
unchangeable set used for fast "is this label in the group?" tests;
``DAY_BUCKETS[:30]`` is slicing ("the first 30 items").
"""

from __future__ import annotations

from functools import lru_cache

from . import reference_data as ref

OPEN = "Open"
PERPETUAL = "Perpetual"


def _load() -> tuple[tuple[str, ...], dict[str, tuple[int | None, int | None]], dict[str, int]]:
    """Read ``reference/maturity_buckets.csv``: (labels in order, label -> (from day, to day), label -> position)."""
    df = ref.maturity_buckets()
    labels: list[str] = []
    ranges: dict[str, tuple[int | None, int | None]] = {}
    order: dict[str, int] = {}
    for _, r in df.iterrows():
        lab = r["bucket_value"]
        labels.append(lab)
        lo = int(r["days_from"]) if r["days_from"] != "" else None
        hi = int(r["days_to"]) if r["days_to"] != "" else None
        ranges[lab] = (lo, hi)
        order[lab] = int(r["order"])
    return tuple(labels), ranges, order


# Loaded once when the module is first imported. The groups below are spelled
# out so the assert can check that the reference CSV has exactly the Appendix
# IV-a order. ``assert condition, message`` stops the program if the condition is False.
BUCKETS, _RANGES, _ORDER = _load()
# Reading tip: ``tuple(f"Day {i}" for i in range(1, 61))`` builds "Day 1" ... "Day 60";
# f"..." is an f-string (text with a value inserted in {braces}), ``range(1, 61)`` is 1 to 60.
DAY_BUCKETS: tuple[str, ...] = tuple(f"Day {i}" for i in range(1, 61))
WEEKLY_BUCKETS: tuple[str, ...] = ("61 - 67 Days", "68 - 74 Days", "75 - 82 Days", "83 - 90 Days")
MONTHLY_BUCKETS: tuple[str, ...] = ("91 - 120 Days", "121 - 150 Days", "151 - 179 Days")
HALF_YEAR_BUCKETS: tuple[str, ...] = ("180 - 270 Days", "271 - 364 Days")
YEAR_BUCKETS: tuple[str, ...] = (">= 1 Yr <= 2 Yr", ">2 Yr <= 3 Yr", ">3 Yr <= 4 Yr", ">4 Yr <= 5 Yr", ">5 Yr")

assert BUCKETS == (OPEN,) + DAY_BUCKETS + WEEKLY_BUCKETS + MONTHLY_BUCKETS + HALF_YEAR_BUCKETS + YEAR_BUCKETS + (PERPETUAL,), (
    "maturity_buckets.csv order differs from Appendix IV-a"
)

# ---------------------------------------------------------------- token sets
#: LCR (Appendix VI): "<= 30 calendar days" includes Open (§249.31(a)(4), App VI fn2).
LE30: frozenset[str] = frozenset((OPEN,) + DAY_BUCKETS[:30])
#: LCR: Day 31 through Perpetual.
GT30: frozenset[str] = frozenset(BUCKETS) - LE30

#: NSFR maturity tokens (spec 03 §3). "Less than" includes Open (App VIII fn2);
#: six months = the Day 180 boundary (spec 03 §3 [JUDGMENT]).
_LT6M = (OPEN,) + DAY_BUCKETS + WEEKLY_BUCKETS + MONTHLY_BUCKETS
NSFR_TOKENS: dict[str, frozenset[str]] = {
    "OPEN": frozenset({OPEN}),
    "LT_6M": frozenset(_LT6M),
    "LT_6M_EXCL_OPEN": frozenset(_LT6M[1:]),
    "GE_6M_LT_1Y": frozenset(HALF_YEAR_BUCKETS),
    "LT_1Y": frozenset(_LT6M + HALF_YEAR_BUCKETS),
    "GE_6M": frozenset(HALF_YEAR_BUCKETS + YEAR_BUCKETS + (PERPETUAL,)),
    "GE_1Y": frozenset(YEAR_BUCKETS + (PERPETUAL,)),
}
#: FR Y-15 STWF maturity columns (spec 03 §13): Open -> A. "180 - 270 Days" straddles
#: column C (91 to 180 days) and column D (181 to 365 days); FR 2052a has no exact
#: date to split it, so the whole bucket goes to column C, the conservative choice
#: counsel recommends for the EWS estimate (register Q-011 (ii), Decision D-153;
#: formerly column D, spec 03 §13 [JUDGMENT]). stwf.py reports the column D figure beside it.
STRADDLE_BUCKET_C_D = HALF_YEAR_BUCKETS[0]
STWF_TOKENS: dict[str, frozenset[str]] = {
    "LE_30D": LE30,
    "D31_90": frozenset(DAY_BUCKETS[30:] + WEEKLY_BUCKETS),
    "D91_180": frozenset(MONTHLY_BUCKETS + (STRADDLE_BUCKET_C_D,)),
    "D181_365": frozenset(HALF_YEAR_BUCKETS[1:]),
}


class UnknownBucketError(ValueError):
    """Raised for a label that is not an Appendix IV-a bucket."""


def _check(label: str) -> None:
    """Raise ``UnknownBucketError`` if ``label`` is not one of the 76 Appendix IV-a labels."""
    if label not in _ORDER:
        raise UnknownBucketError(f"{label!r} is not an FR 2052a maturity bucket (Appendix IV-a)")


def bucket_order(label: str) -> int:
    """Position of ``label`` in Appendix IV-a (Open = 0 ... Perpetual = 75)."""
    _check(label)
    return _ORDER[label]


def sort_buckets(labels: list[str] | tuple[str, ...] | set[str]) -> list[str]:
    """Sort bucket labels in Appendix IV-a order (raises on unknown labels)."""
    return sorted(labels, key=bucket_order)


def bucket_range(label: str) -> tuple[int | None, int | None]:
    """Inclusive calendar-day range ``(from, to)`` of a bucket.

    ``Open`` -> (0, 0); ``Day N`` -> (N, N); ``>5 Yr`` -> (1826, None) (open ended);
    ``Perpetual`` -> (None, None) (no maturity).
    """
    _check(label)
    return _RANGES[label]


def is_le30(label: str) -> bool:
    """True if the bucket is in the LCR 30-day window ({LE30}, Open included)."""
    _check(label)
    return label in LE30


def is_open(label: str) -> bool:
    """True for the "Open" bucket (no contractual maturity, callable on demand)."""
    return label == OPEN


def bucket_for_days(days: int) -> str:
    """Bucket label for a residual maturity of ``days`` calendar days after T.

    ``days <= 0`` is not a valid residual maturity for a term item (it would be
    Open or matured) and raises ValueError; use :data:`OPEN` explicitly.

    Example: 12 -> "Day 12"; 65 -> "61 - 67 Days"; 400 -> ">= 1 Yr <= 2 Yr".
    """
    if days <= 0:
        raise ValueError(f"residual maturity must be >= 1 calendar day, got {days}")
    if days <= 60:
        return DAY_BUCKETS[days - 1]
    for lab in WEEKLY_BUCKETS + MONTHLY_BUCKETS + HALF_YEAR_BUCKETS + YEAR_BUCKETS:
        lo, hi = _RANGES[lab]
        if hi is None or days <= hi:
            return lab
    raise AssertionError("unreachable")  # pragma: no cover


# Reading tip: ``@lru_cache`` is a decorator that remembers a function's result
# after the first call, so this lookup table is built only once.
@lru_cache(maxsize=None)
def _days_lookup(max_days: int = 4000) -> tuple[str, ...]:
    """Precomputed table: position d holds the bucket for d days (position 0 = Open)."""
    return tuple([OPEN] + [bucket_for_days(d) for d in range(1, max_days + 1)])


def buckets_for_days_array(days: "list[int] | object") -> list[str]:
    """Vectorised :func:`bucket_for_days` for an iterable of positive ints (fast path).

    "Vectorised" here means "for a whole list at once"; it uses the lookup
    table above instead of searching the ranges for every value.
    "# type: ignore" below silences a type-checker warning; it changes nothing at run time.
    """
    table = _days_lookup()
    out = []
    for d in days:  # type: ignore[union-attr]
        d = int(d)
        if d <= 0:
            raise ValueError(f"residual maturity must be >= 1 calendar day, got {d}")
        out.append(table[d] if d < len(table) else ">5 Yr")
    return out


def bucket_midpoint_days(label: str) -> float | None:
    """Representative maturity in days (midpoint of the range); Open = 0.

    ``>5 Yr`` uses 7 years (2555 days) by convention; Perpetual returns None.
    Used for weighted-average-maturity indicators (EWI-17).

    Example: "61 - 67 Days" -> 64.0. The 2555-day figure is a modelling
    convention for an indicator, not a regulatory parameter.
    """
    lo, hi = bucket_range(label)
    if label == PERPETUAL:
        return None
    if hi is None:
        return 2555.0
    assert lo is not None
    return (lo + hi) / 2.0


# ---------------------------------------------------------------- tailoring
#: Products allowed to use the Cat IV (<$50bn) 2-bucket loan split (App IV-b(3)(b)).
CAT4_LOAN_SPLIT_PIDS = ("I.U.6", "I.S.7")
#: Products with the Cat IV (<$50bn) coarse asset buckets (App IV-b(3)(a)).
CAT4_ASSET_PIDS = ("I.A.1", "I.A.2", "I.A.7")
WITHIN_1Y: tuple[str, ...] = (OPEN,) + DAY_BUCKETS + WEEKLY_BUCKETS + MONTHLY_BUCKETS + HALF_YEAR_BUCKETS


def allowed_buckets(tailoring_group: int, pid: str, aggregate_long: bool) -> frozenset[str]:
    """Maturity-bucket labels a product may use under Appendix IV-b.

    ``tailoring_group`` is 1 (U.S. Cat I/II, FBO Cat II: all 76 buckets),
    2 (Cat III, and Cat IV with wSTWF >= $50bn) or 3 (Cat IV with wSTWF < $50bn);
    see :attr:`liquidity_ews.config.FirmConfig.bucket_tailoring_group`.

    ``aggregate_long`` states whether the firm *elected* the permitted
    aggregation of >= 1 year maturities. Without the election every Appendix
    IV-a label is valid (granular reporting is always allowed). With it:
    outflow and supplemental products must use ``>= 1 Yr <= 2 Yr`` and inflow
    products ``>5 Yr`` for every non-perpetual maturity of one year or more;
    in group 3, I.A.1/I.A.2/I.A.7 use only Open, 271 - 364 Days, >5 Yr and
    Perpetual, and I.U.6/I.S.7 may use only Day 30 and >5 Yr.

    Example: group 2 firm that elected aggregation, outflow product O.W.1: a
    3-year maturity must be reported as ">= 1 Yr <= 2 Yr". Without the election
    any label is allowed (Decision D-14).
    """
    if tailoring_group not in (1, 2, 3):
        raise ValueError(f"tailoring_group must be 1, 2 or 3, got {tailoring_group}")
    everything = frozenset(BUCKETS)
    if tailoring_group == 1 or not aggregate_long:
        return everything
    # Inflow products (PIDs starting "I.") aggregate into ">5 Yr"; outflow and supplemental into ">= 1 Yr <= 2 Yr".
    inflow = pid.startswith("I.")
    long_bucket = ">5 Yr" if inflow else ">= 1 Yr <= 2 Yr"
    allowed = frozenset(WITHIN_1Y + (long_bucket, PERPETUAL))
    if tailoring_group == 3:
        if pid in CAT4_ASSET_PIDS:
            return frozenset({OPEN, "271 - 364 Days", ">5 Yr", PERPETUAL})
        if pid in CAT4_LOAN_SPLIT_PIDS:
            return frozenset({"Day 30", ">5 Yr"})
    return allowed
