"""Rebuild the source rows behind each FR 2052a record of one date (amount lineage below the record).

Plain-English summary:
    Every FR 2052a record is a sum: the generator adds up all positions that
    share the same field values (Appendix I aggregation) and reports the total,
    rounded to 0.01. This module re-runs the deterministic generator to the
    as-of date and returns those underlying rows (one per position or derived
    row), each tagged with the record id it was added into. The workbook's
    Source tab sums them by record id with live formulas, so a reviewer can
    rebuild every reported amount from the rows behind it.

Regulatory basis:
    FR 2052a Appendix I (p. 80): each data element is a row at the level of
    aggregation set by the table's fields; rows with identical non-numeric values
    are reported once with summed amounts. Design: Decision D-116.

How it fits:
    Called by workbook/inputs.py (``collect``). It reads only the stored
    manifest and the firm configuration; it never writes to ``data/``.
    Control: the rebuilt snapshot is written to a temporary folder and its file
    hashes (SHA-256, a fingerprint of each file's contents) must equal the
    manifest's hashes for the date, so the source rows are proven to belong to
    the stored records and not to a different run.

Run it:
    ``PYTHONPATH=src python -c "from liquidity_ews.sources import rebuild_source_rows; print(rebuild_source_rows('2026-12-10'))"``
"""

from __future__ import annotations

import math
import tempfile
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import storage, synth
from .config import load_firm_config
from .report_tables import ROOT


#: Descriptive columns of a source row (everything that is not an amount or a ``key:`` field).
SOURCE_META_COLS = ("table", "record_id", "source_id", "source_kind", "segment", "maturity_type", "maturity_date", "forward_start_date")


class SourceRowsError(RuntimeError):
    """The rebuilt snapshot does not match the stored one, so its source rows cannot be trusted."""


def rebuild_source_rows(as_of: str, data_dir: Path | None = None, config_path: Path | None = None) -> pd.DataFrame:
    """Return the source rows of ``as_of``, after proving they rebuild the stored snapshot exactly.

    Why: traceability control (Decision D-116). The source rows are only
    evidence if the same run produced the stored records, so the hashes of the
    rebuilt files must equal the manifest's.
    Inputs: the as-of date (YYYY-MM-DD), the data folder (default ``data/``)
    and the firm configuration file (default ``config/firm.yaml``, whose
    ``synthetic:`` section holds the seed). Output: a DataFrame (a table of
    rows and columns, from the pandas library) with columns table, record_id,
    source_id, source_kind, segment and the numeric amount columns of all
    tables (blank where a table has no such column).
    Example: record O.D-000001 with maturity_amount 15.01 may have two source
    rows, POS-000412 = 10.004 and POS-000413 = 5.003; 10.004 + 5.003 = 15.007,
    which rounds to the reported 15.01.
    """
    data = Path(data_dir) if data_dir else ROOT / "data"
    cfg = Path(config_path) if config_path else ROOT / "config" / "firm.yaml"
    man = storage.load_manifest(data)
    entry = next((s for s in man["snapshots"] if s["date"] == as_of), None)
    if entry is None:
        raise SourceRowsError(f"{as_of} is not in the manifest of {data}")
    # Reading tip: lru_cache (below) remembers the answer for the same arguments, so
    # the what-if proof and the main build share one re-run of the generator.
    # Step 0: the generator settings come from the manifest (the run that wrote the data),
    # not from today's config file, so a short test history is rebuilt with its own settings.
    st = man.get("stress", {})
    settings = (int(man["seed"]), int(man["history_business_days"]), bool(st.get("enabled", True)), float(st.get("severity", 1.0)),
                int(st.get("window_business_days") or synth.SynthConfig.stress_window_business_days))
    return _rebuild(as_of, str(cfg), settings, entry["snapshot_sha256"]).copy()


@lru_cache(maxsize=4)
def _rebuild(as_of: str, cfg_path: str, settings: tuple[int, int, bool, float, int], expected_snapshot_sha: str) -> pd.DataFrame:
    """Re-run the generator to ``as_of`` and return its source rows (cached by date, config, settings and expected hash).

    ``settings`` is (seed, history business days, stress enabled, stress severity, stress window) from the manifest.
    """
    firm = load_firm_config(cfg_path)
    seed, days, enabled, severity, window = settings
    scfg = synth.SynthConfig(seed=seed, history_business_days=days, stress_enabled=enabled, stress_severity=severity,
                             stress_window_business_days=window)
    bank = synth.SyntheticBank(firm, scfg)
    # Step 1: run the deterministic generator day by day up to the as-of date
    # (each day's state depends on the previous days, so no day can be skipped).
    for d, tables in bank.run():
        if d.isoformat() == as_of:
            break
    else:
        raise SourceRowsError(f"the generator's history does not reach {as_of}")
    # Step 2: control. Write the rebuilt records the same way ``generate`` did and
    # compare the snapshot hash with the manifest.
    with tempfile.TemporaryDirectory() as tmp:
        hashes = storage.write_snapshot(Path(tmp), d, tables)
    got = storage.snapshot_hash(hashes)
    if got != expected_snapshot_sha:
        raise SourceRowsError(
            f"{as_of}: rebuilt snapshot hash {got[:12]} differs from the manifest's {expected_snapshot_sha[:12]}; "
            "the stored data come from a different seed or generator version, so the source rows would not tie out"
        )
    return bank.last_sources.reset_index(drop=True)


def tie_out(sources: pd.DataFrame, records: pd.DataFrame) -> pd.DataFrame:
    """Python side of the Source tab check: for each record and amount column, the source sum against the reported amount.

    Why: the reconciliation compares the workbook's live tie-out with this
    independent count (Decision D-116). A record ties out when, for every amount
    column, the unrounded source sum rounded to 0.01 equals the reported value.
    Inputs: the source rows and the FR 2052a records (with columns table and
    record_id). Output: one row per record with n_sources and ties (True/False).
    Example: sources 10.004 + 5.003 = 15.007 and reported 15.01 tie out.
    """
    amount_cols = [c for c in sources.columns if c not in SOURCE_META_COLS and not c.startswith("key:")]
    sums = sources.groupby("record_id")[amount_cols].sum(min_count=1)
    counts = sources.groupby("record_id").size()
    out = []
    for rid, rec in zip(records["record_id"], records.to_dict("records")):
        ok = rid in sums.index
        if ok:
            for c in amount_cols:
                rv = rec.get(c)
                sv = sums.at[rid, c]
                rv = 0.0 if rv is None or (isinstance(rv, float) and math.isnan(rv)) else float(rv)
                sv = 0.0 if sv is None or (isinstance(sv, float) and math.isnan(sv)) else float(sv)
                # Appendix I rounding: amounts are reported to 0.01, so the gap may be up to 0.005
                # (Decision D-118 sets the tolerance at 0.005 plus 1E-9 for floating-point noise).
                if abs(sv - rv) > 0.005 + 1e-9:
                    ok = False
                    break
        out.append({"record_id": rid, "n_sources": int(counts.get(rid, 0)), "ties": ok})
    return pd.DataFrame(out)


__all__ = ["rebuild_source_rows", "tie_out", "SourceRowsError"]
