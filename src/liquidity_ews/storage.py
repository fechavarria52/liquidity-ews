"""Snapshot storage: ``<out>/snapshots/<YYYY-MM-DD>/<table>.csv`` plus ``<out>/manifest.json``.

Plain-English summary:
    Saves and loads the daily FR 2052a snapshots (one CSV file, a plain-text table,
    per FR 2052a table per date) and keeps a manifest (an index file) with a hash
    (a short fingerprint of a file's contents; any change to the file changes it)
    of every file. :func:`verify` re-hashes the files to prove nothing was edited
    after generation. It does not compute any ratio.

How it fits:
    :func:`generate` runs the synthetic generator (synth.py) and writes the data;
    every engine then reads snapshots through :func:`read_snapshot`. The snapshot
    hash is recorded in the audit log with every engine run.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews generate`` (write) and
    ``PYTHONPATH=src python -m liquidity_ews validate --all`` (check).

Details:

CSV is used because Parquet would need a new dependency (pyarrow); see
``docs/decisions.md`` D-27. Files are written deterministically (fixed column
order, ``\\n`` line endings, ``repr``-exact floats rounded to cents by the
generator) so that the same seed yields byte-identical files and hashes.

The manifest records, per date, the SHA-256 of every table file and a
snapshot hash (SHA-256 over the ordered ``table:filehash`` lines), together
with the generator version, seed, firm configuration and stress window.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import pandas as pd

from . import schema, synth, vocab
from .config import FirmConfig

# File and folder names, and the fixed order in which tables are written and hashed.
MANIFEST = "manifest.json"
SNAPSHOT_DIR = "snapshots"
TABLE_ORDER: tuple[str, ...] = tuple(vocab.tables()) + (schema.COMMENTS_TABLE,)


class StorageError(RuntimeError):
    """Missing, stale or corrupted snapshot data."""


def _file_name(table: str) -> str:
    """File name of one FR 2052a table, for example "O.D" gives "O.D.csv"."""
    return f"{table}.csv"


def sha256_file(path: Path) -> str:
    """SHA-256 hash of a file, read in 64 KB chunks so large files do not fill memory.

    Reading tip: ``with open(path, "rb") as fh:`` opens the file for reading bytes
    and closes it automatically at the end of the block (a context manager).
    ``1 << 16`` is 65,536 (2 to the power 16).
    """
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_hash(file_hashes: Mapping[str, str]) -> str:
    """Hash of a whole snapshot: SHA-256 over ``table:hash`` lines in table order.

    Example: lines "I.A:ab12...\nO.D:cd34...\n" are hashed together, so a change
    to any single table changes the snapshot hash.
    """
    lines = "".join(f"{t}:{file_hashes[t]}\n" for t in TABLE_ORDER if t in file_hashes)
    return hashlib.sha256(lines.encode()).hexdigest()


def write_snapshot(out_dir: Path, date: dt.date, tables: Mapping[str, pd.DataFrame]) -> dict[str, str]:
    """Write one snapshot and return ``{table: sha256}``."""
    d = Path(out_dir) / SNAPSHOT_DIR / date.isoformat()
    d.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for t in TABLE_ORDER:
        if t not in tables:
            raise StorageError(f"{date}: snapshot lacks table {t}")
        df = tables[t]
        cols = list(schema.table_columns(t)) if t != schema.COMMENTS_TABLE else list(df.columns)
        path = d / _file_name(t)
        df.reindex(columns=cols).to_csv(path, index=False, lineterminator="\n")
        hashes[t] = sha256_file(path)
    return hashes


def read_snapshot(out_dir: Path, date: dt.date | str, tables: Iterable[str] | None = None) -> dict[str, pd.DataFrame]:
    """Read a snapshot as typed frames (numeric fields float, text object/None)."""
    ds = date if isinstance(date, str) else date.isoformat()
    d = Path(out_dir) / SNAPSHOT_DIR / ds
    if not d.is_dir():
        raise StorageError(f"no snapshot for {ds} under {d.parent}")
    out: dict[str, pd.DataFrame] = {}
    for t in tables or TABLE_ORDER:
        path = d / _file_name(t)
        if not path.exists():
            raise StorageError(f"{ds}: missing file {path.name}")
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
        out[t] = schema.coerce_types(t, raw) if t != schema.COMMENTS_TABLE else raw.replace({"": None})
    return out


def read_raw_snapshot(out_dir: Path, date: dt.date | str) -> dict[str, pd.DataFrame]:
    """Read a snapshot as strings (for validation of the stored representation)."""
    ds = date if isinstance(date, str) else date.isoformat()
    d = Path(out_dir) / SNAPSHOT_DIR / ds
    return {t: pd.read_csv(d / _file_name(t), dtype=str, keep_default_na=False) for t in TABLE_ORDER}


def load_manifest(out_dir: Path) -> dict[str, Any]:
    """Read manifest.json (dates, file hashes, generator version, seed, firm, stress window)."""
    path = Path(out_dir) / MANIFEST
    if not path.exists():
        raise StorageError(f"no manifest at {path}; run `python -m liquidity_ews generate` first")
    return json.loads(path.read_text())


def list_dates(out_dir: Path) -> list[str]:
    """All snapshot dates in the manifest, as YYYY-MM-DD text, oldest first."""
    return [s["date"] for s in load_manifest(out_dir)["snapshots"]]


def verify(out_dir: Path) -> list[str]:
    """Re-hash every file listed in the manifest; return a list of problems (empty if intact)."""
    man = load_manifest(out_dir)
    problems: list[str] = []
    for snap in man["snapshots"]:
        d = Path(out_dir) / SNAPSHOT_DIR / snap["date"]
        for t, h in snap["files"].items():
            p = d / _file_name(t)
            if not p.exists():
                problems.append(f"{snap['date']}/{t}: missing")
            elif sha256_file(p) != h:
                problems.append(f"{snap['date']}/{t}: hash mismatch")
        if snapshot_hash(snap["files"]) != snap["snapshot_sha256"]:
            problems.append(f"{snap['date']}: snapshot hash mismatch")
    return problems


def generate(
    firm: FirmConfig,
    cfg: synth.SynthConfig,
    out_dir: Path | None = None,
    overwrite: bool = False,
    progress: Callable[[int, int, dt.date], None] | None = None,
) -> dict[str, Any]:
    """Run the generator and write all snapshots plus the manifest; returns the manifest.

    Refuses to overwrite existing snapshots unless ``overwrite`` is True. The
    manifest also lists FR 2052a products not generated and why (any gap without a
    documented reason becomes a warning).

    Reading tip: ``for k, (d, tables) in enumerate(bank.run()):`` loops over the
    generator's output (one date at a time) while ``enumerate`` counts 0, 1, 2...
    """
    out = Path(out_dir if out_dir is not None else cfg.output_dir)
    snap_root = out / SNAPSHOT_DIR
    if snap_root.exists() and any(snap_root.iterdir()):
        if not overwrite:
            raise StorageError(f"{snap_root} is not empty; pass overwrite=True (--overwrite) to replace it")
        shutil.rmtree(snap_root)
    (out / MANIFEST).unlink(missing_ok=True)
    bank = synth.SyntheticBank(firm, cfg)
    snaps: list[dict[str, Any]] = []
    products: set[str] = set()
    n = len(bank.dates)
    for k, (d, tables) in enumerate(bank.run()):
        hashes = write_snapshot(out, d, tables)
        for t in vocab.tables():
            products.update(tables[t]["product"].unique())
        snaps.append(
            {
                "date": d.isoformat(), "stress_intensity": round(bank.intensity(d), 6),
                "records": {t: int(len(tables[t])) for t in TABLE_ORDER}, "files": hashes, "snapshot_sha256": snapshot_hash(hashes),
            }
        )
        if progress:
            progress(k + 1, n, d)
    order = list(vocab.products_by_pid())
    generated = [p for p in order if p in products]
    missing = [p for p in order if p not in products]
    reasons = {**{p: f"stress-only and not triggered in this run: {w}" for p, w in synth.STRESS_ONLY.items()}, **synth.NOT_GENERATED}
    unexplained = [p for p in missing if p not in reasons]
    manifest = {
        "description": "SYNTHETIC FR 2052a-shaped data for a fictional bank. Not real data. counterparty_id and record_id are NOT FR 2052a fields.",
        "generator_version": synth.GENERATOR_VERSION,
        "seed": cfg.seed,
        "history_business_days": cfg.history_business_days,
        "stress": {
            "enabled": cfg.stress_enabled, "severity": cfg.effective_severity,
            "window_business_days": cfg.stress_window_business_days if cfg.effective_severity > 0 else 0,
            "start": bank.stress_dates[0].isoformat() if bank.stress_dates else None,
            "end": bank.stress_dates[-1].isoformat() if bank.stress_dates else None,
        },
        "firm": {k: (str(v) if not isinstance(v, (int, float, bool, type(None))) else v) for k, v in firm.summary().items()},
        "products_generated": generated,
        "products_not_generated": {p: reasons.get(p, "UNEXPLAINED - generator gap") for p in missing},
        "products_stress_only": synth.STRESS_ONLY,
        "treasury_events": bank.events,
        "snapshots": snaps,
    }
    if unexplained:
        manifest["warnings"] = [f"products not generated without a documented reason: {unexplained}"]
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=False) + "\n")
    return manifest
