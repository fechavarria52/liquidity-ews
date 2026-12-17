"""Read two bank-internal NSFR flags from the front-office layer and split FR 2052a records by them.

Plain-English summary:
    FR 2052a cannot say two things the NSFR rule text needs:

    * whether the holder of a retail "other accounts" balance (O.D.15: official
      checks, money orders, merchant credits, lock box) is an identified retail
      customer. Only then is it a retail deposit at 90% ASF (12 CFR
      249.104(c)(1)); otherwise counsel treats it as wholesale, 50% (register
      Q-039 (i), Decision D-150, decided by the owner on 2026-12-16 as item 4a);
    * whether a retail loan secured by residential property (collateral class
      P-1) is on one-to-four family property. Only then is it a "retail
      mortgage" (12 CFR 249.3); a multifamily loan is other retail lending
      (register Q-047 (i), Decision D-151, owner item 4b).

    The bank keeps both facts in its own systems. Here they are two columns of
    the front-office layer (``source_codes.FrontOffice``):

    * ``identified_retail_payee`` (Y / N) on the source rows (``FrontOffice.rows``);
    * ``one_to_four_family`` (Y / N) on the collateral master (``FrontOffice.collateral``),
      reached from a source row through its ``collateral_id``.

    This module reads them and, for each FR 2052a record, works out which share
    of the record is flagged Y, N or not known. A record is an aggregate of
    source rows (FR 2052a Appendix I), so when the rows disagree the record is
    split in proportion to the source rows' amounts. The NSFR engine
    (:func:`liquidity_ews.nsfr.compute_nsfr`, Steps 6e and 6f) applies the
    treatment; this module only reads and splits.

Regulatory basis:
    12 CFR 249.104(c)(1) and (d)(1) as recorded in counsel register Q-039 (i);
    12 CFR 249.3 "Retail mortgage" and 249.106(a)(5)(ii) / (a)(6)(ii) as
    recorded in register Q-047 (i). Decisions D-171 (payee flag) and D-172
    (one-to-four-family flag).

How it fits:
    The front office of a date is rebuilt through the same route as the buffer
    concentration test (Decision D-160): ``ilst.concentration.rebuilt_front_office``
    re-runs the deterministic generator, checks the rebuilt I.A table against
    the manifest hash, and never writes to ``data/``. :func:`load` wraps that
    route; ``history.compute_date`` and the early-warning inputs call it and
    pass the result to the NSFR engine. A snapshot with no data folder, or a
    front office without the two columns, gives the conservative fallbacks of
    D-171 / D-172 with a finding.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10`` (the
    findings ``OD15_PAYEE_NOT_IDENTIFIED`` and ``ONE_TO_FOUR_FAMILY_NOT_TESTED``
    say which path was taken).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd

#: Column on the front-office source rows: Y when the payee or purchaser of an O.D.15 balance is an
#: identified retail customer (register Q-039 (i), Decision D-171).
PAYEE_COLUMN = "identified_retail_payee"
#: Column on the front-office collateral master: Y when the residential property (collateral class P-1)
#: is one-to-four family, N when it is multifamily (12 CFR 249.3; register Q-047 (i), Decision D-172).
FAMILY_COLUMN = "one_to_four_family"
#: The three flag outcomes. UNKNOWN covers a blank or unexpected value and a record with no source row.
YES, NO, UNKNOWN = "Y", "N", "UNKNOWN"
#: Source-row amount column used to split a record, by the FR 2052a amount field of its NSFR line.
AMOUNT_COLUMN = {"Maturity Amount": "maturity_amount", "Market Value": "market_value"}


# Reading tip: ``@dataclass(frozen=True)`` makes a small named container whose fields cannot be
# changed after it is created.
@dataclass(frozen=True)
class FrontOfficeInput:
    """The front-office tables the NSFR flags come from, or the reason they are not available.

    Fields: ``rows`` (source rows, or None), ``collateral`` (collateral master,
    or None) and ``source`` (plain words for the findings, for example
    "front office 2026-12-10 (rebuilt, D-160 route)").
    """

    rows: pd.DataFrame | None
    collateral: pd.DataFrame | None
    source: str

    @property
    def available(self) -> bool:
        """True when the source rows could be read."""
        return self.rows is not None

    def has(self, column: str) -> bool:
        """True when the named flag column exists where it is expected (source rows or collateral master)."""
        if not self.available:
            return False
        t = self.collateral if column == FAMILY_COLUMN else self.rows
        return t is not None and column in t.columns


def unavailable(reason: str) -> FrontOfficeInput:
    """A front-office input that carries only the reason no front office is available."""
    return FrontOfficeInput(None, None, f"none: {reason}")


def load(data_dir: str | Path | None, as_of: str) -> FrontOfficeInput:
    """The front office of ``as_of`` from the data folder, through the D-160 route, or the reason it is not available.

    Why: control. The flags are only evidence if the rebuilt records are the
    stored ones, so the same I.A hash check as the buffer concentration test
    applies (Decisions D-160, D-171). Nothing is written to ``data/``.
    Output: a :class:`FrontOfficeInput`. Never raises for a missing or
    mismatched history: the reason goes into ``source``.
    """
    if data_dir is None:
        return unavailable("snapshot without a data folder, so no front office")
    from . import storage
    from .ilst.concentration import rebuilt_front_office
    from .sources import SourceRowsError

    try:
        fo = rebuilt_front_office(str(as_of), data_dir)
    except (SourceRowsError, storage.StorageError, FileNotFoundError) as e:
        return unavailable(f"front office not available ({e})")
    return FrontOfficeInput(fo.rows, fo.collateral, f"front office {as_of} (rebuilt by the D-160 route)")


def _norm(v: object) -> str:
    """Y, N or UNKNOWN for one flag value (blank, NaN and any other text are UNKNOWN)."""
    s = str(v).strip().upper() if isinstance(v, str) else ""
    return s if s in (YES, NO) else UNKNOWN


def shares(fo: FrontOfficeInput, column: str, record_ids: Iterable[str], amount_field: str = "Maturity Amount") -> pd.DataFrame:
    """For each record, the share of its amount whose source rows carry each flag outcome (Y, N or UNKNOWN).

    Why: one FR 2052a record adds up several source rows (FR 2052a Appendix
    I), and the flag belongs to the source row (payee) or to its collateral
    item (property type). When the rows disagree, the record is split by the
    rows' amounts, so no part is guessed (Decisions D-171, D-172).
    Inputs: the front office, the flag column, the record ids and the FR 2052a
    amount field of the line (Maturity Amount for both flags). Output: a table
    with columns record_id, flag, share; the shares of one record add up to 1.
    A record with no source row in the front office, or a front office without
    the column, gets one row (UNKNOWN, 1.0).
    Worked example: record O.D-000409 with source rows of 300 (payee Y) and 100
    (payee blank) gives (Y, 0.75) and (UNKNOWN, 0.25).
    """
    ids = [str(r) for r in record_ids]
    if not ids:
        return pd.DataFrame(columns=["record_id", "flag", "share"])
    if not fo.has(column):
        return pd.DataFrame({"record_id": ids, "flag": UNKNOWN, "share": 1.0})
    rows = fo.rows[fo.rows["record_id"].astype(str).isin(ids)]
    # Step 1: the flag of each source row; the property-type flag is read through the collateral item.
    if column == FAMILY_COLUMN:
        flag_of = fo.collateral.set_index("collateral_id")[FAMILY_COLUMN]
        flags = rows["collateral_id"].map(flag_of)
    else:
        flags = rows[column]
    amt_col = AMOUNT_COLUMN.get(amount_field, "maturity_amount")
    amt = pd.to_numeric(rows[amt_col], errors="coerce").fillna(0.0) if amt_col in rows.columns else pd.Series(0.0, index=rows.index)
    t = pd.DataFrame({"record_id": rows["record_id"].astype(str).to_numpy(), "flag": [_norm(v) for v in flags],
                      "amount": amt.abs().to_numpy(), "n": 1})
    # Step 2: add up per record and outcome; split by amount, or by row count when the amounts are all zero.
    # Reading tip: ``groupby(...).transform("sum")`` gives every row the total of its group, so dividing by
    # it turns amounts into shares that add up to 1 within each record.
    g = t.groupby(["record_id", "flag"], as_index=False)[["amount", "n"]].sum()
    tot = g.groupby("record_id")["amount"].transform("sum")
    cnt = g.groupby("record_id")["n"].transform("sum")
    g["share"] = (g["amount"] / tot).where(tot > 0, g["n"] / cnt)
    # Step 3: records with no source row at all are UNKNOWN in full.
    missing = [r for r in ids if r not in set(g["record_id"])]
    out = pd.concat([g[["record_id", "flag", "share"]], pd.DataFrame({"record_id": missing, "flag": UNKNOWN, "share": 1.0})], ignore_index=True)
    return out.sort_values(["record_id", "flag"]).reset_index(drop=True)
