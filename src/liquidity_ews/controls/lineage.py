"""Trace a reported number back to its rule ids, FR 2052a record ids and input file hashes (data lineage).

Plain-English summary:
    Data lineage means being able to show where a number came from. Given a
    date and a metric (e.g. "lcr.paragraph:§249.32(h)"), this module re-runs
    the engine for that date and lists every record behind the number, with
    its rule id, amount, weighted amount and, optionally, the raw CSV values,
    plus the SHA-256 hash (a fingerprint of the file's contents) of each input
    file. Post-aggregation steps (caps, reserve balance requirement, OAP) are
    listed as text steps.

Regulatory basis:
    Decision D-95 (lineage). Cites are those carried by the engine lines.

How it fits:
    Called by the ``trace`` CLI command; uses history.compute_date, the ILST
    run and the reconciliation's raw-file reader.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews trace --date 2026-12-10 --metric lcr.outflows``

Details:

``trace(data_dir, firm, date, metric)`` recomputes the engine for ``date`` and returns the
records that make up ``metric`` with their rule ids, amounts and (optionally) raw CSV rows,
plus the snapshot file hashes, so a reviewer can tie the number to the exact input files.

Metric grammar (case-insensitive prefix, ``:`` separates the argument):

=========================  ==========================================================
``lcr.hqla``               HQLA records (L1/L2A/L2B and unwind adjustments) - the
                           record sum is HQLA *before* caps and reserve balance
                           requirement; the cap / RBR deductions are listed as steps
``lcr.outflows``           §249.32 outflow records (sum = total outflows)
``lcr.inflows``            §249.33 inflow records (sum = inflows before the 75% cap)
``lcr.line:<line_id>``     one LCR rule / routed line
``lcr.paragraph:<cite>``   one paragraph, e.g. ``§249.32(a)``
``nsfr.asf`` / ``nsfr.rsf``  ASF / RSF line records (RSF excludes derivatives, listed separately)
``nsfr.rule:<rule_id>``    one NSFR rule
``nsfr.derivatives``       derivative records feeding §249.107 T-values
``ilst:<SCENARIO>[:<module>[:<horizon days>]]``  ILST per-record contributions (PRE layer)
=========================  ==========================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .. import history, storage
from . import reconciliation as R


@dataclass
class Trace:
    """Result of a trace: the metric's value, the records behind it, a by-rule summary, the steps and the file hashes."""

    date: str
    metric: str
    value: float | None
    value_label: str
    records: pd.DataFrame
    by_rule: pd.DataFrame
    steps: list[str] = field(default_factory=list)
    snapshot_sha256: str | None = None
    file_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def records_total(self) -> float:
        """Sum of the traced records (weighted amounts, or ILST contributions); compare with ``value``."""
        col = "weighted_usd" if "weighted_usd" in self.records.columns else "contribution_usd"
        return float(self.records[col].sum()) if not self.records.empty else 0.0

    def summary(self) -> dict[str, Any]:
        """Short summary for printing, with the hashes of only the files the records come from."""
        return {"date": self.date, "metric": self.metric, "value": self.value, "value_label": self.value_label,
                "records_total": self.records_total, "n_records": len(self.records), "n_rules": len(self.by_rule),
                "steps": self.steps, "snapshot_sha256": self.snapshot_sha256,
                "file_hashes": {t: self.file_hashes[t] for t in sorted(set(self.records.get("table", pd.Series(dtype=str))) & set(self.file_hashes))}}


def _snap_meta(data_dir: Path, date: str) -> tuple[str | None, dict[str, str]]:
    """Snapshot hash and per-file hashes for a date, from the manifest."""
    s = next((s for s in storage.load_manifest(data_dir)["snapshots"] if s["date"] == date), {})
    return s.get("snapshot_sha256"), dict(s.get("file_sha256") or s.get("files") or {})


def _by_rule(rec: pd.DataFrame, rule_col: str) -> pd.DataFrame:
    """Records grouped by rule: count, amount and weighted amount."""
    if rec.empty:
        return pd.DataFrame(columns=[rule_col, "n_records", "amount_usd", "weighted_usd"])
    return rec.groupby(rule_col, as_index=False).agg(n_records=("record_id", "size"), amount_usd=("amount_usd", "sum"), weighted_usd=("weighted_usd", "sum"))


def _with_raw(rec: pd.DataFrame, data_dir: Path, date: str) -> pd.DataFrame:
    """Add the raw CSV text of key fields (``raw_<field>`` columns) to each traced record."""
    raw = R.read_raw(data_dir, date)
    idx = {(t, r["record_id"]): r for t, rows in raw.items() for r in rows}
    cols = ["maturity_amount", "market_value", "collateral_value", "currency", "maturity_bucket", "counterparty"]
    out = rec.copy()
    for c in cols:
        out[f"raw_{c}"] = [idx.get((t, r), {}).get(c, "") for t, r in zip(out["table"], out["record_id"])]
    return out


def trace(data_dir: str | Path, firm, date: str, metric: str, raw_rows: bool = False, ilst_settings: str | Path | None = None) -> Trace:
    """Trace one metric on one date (metric grammar in the module docstring)."""
    data_dir = Path(data_dir)
    m = metric.strip()
    ml = m.lower()
    sha, files = _snap_meta(data_dir, date)
    steps: list[str] = []
    if ml.startswith("ilst"):
        return _trace_ilst(data_dir, firm, date, m, sha, files)
    dr = history.compute_date(data_dir, firm, date)
    if ml.startswith("lcr"):
        rec, rc = dr.lcr.records, "line_id"
        if ml == "lcr.hqla":
            sel = rec[rec["component"].str.startswith("HQLA")]
            h = dr.lcr.hqla
            value, label = h["hqla"], "HQLA amount §249.21"
            steps = [f"record sum by component -> L1 {h['L1'] + h['reserve_balance_requirement']:,.2f} (before RBR), L2A {h['L2A']:,.2f}, L2B {h['L2B']:,.2f};"
                     f" unwind adjustments: L1 {h['unwind_L1']:,.2f}, L2A {h['unwind_L2A']:,.2f}, L2B {h['unwind_L2B']:,.2f}",
                     f"less reserve balance requirement {h['reserve_balance_requirement']:,.2f}",
                     f"less max(unadjusted excess {h['unadjusted_excess']:,.2f}, adjusted excess {h['adjusted_excess']:,.2f}) -> HQLA {h['hqla']:,.2f}"]
            sel = sel[~sel["component"].str.startswith("HQLA_ADJ")]
            steps.insert(0, "records listed: L1/L2A/L2B holdings (weighted = after haircut); unwind adjustment records only affect the cap test")
        elif ml == "lcr.outflows":
            sel, value, label = rec[rec["component"] == "OUTFLOW"], dr.lcr.outflows, "total outflow amount §249.32"
        elif ml == "lcr.inflows":
            sel, value, label = rec[rec["component"] == "INFLOW"], dr.lcr.inflows, "total inflow amount before 75% cap §249.33"
            steps = [f"capped at 75% of outflows -> {dr.lcr.inflows_capped:,.2f}"]
        elif ml.startswith("lcr.line:"):
            k = m.split(":", 1)[1]
            sel = rec[rec["line_id"] == k]
            ln = dr.lcr.lines[dr.lcr.lines["line_id"] == k]
            value, label = (float(ln["weighted_usd"].sum()) if not ln.empty else None), f"LCR line {k}"
        elif ml.startswith("lcr.paragraph:"):
            k = m.split(":", 1)[1]
            sel = rec[rec["paragraph"] == k]
            cat = dr.lcr.by_category()
            value, label = float(cat.loc[cat["paragraph"] == k, "weighted_usd"].sum()), f"LCR {k}"
        else:
            raise ValueError(f"unknown LCR metric {metric!r}")
    elif ml.startswith("nsfr"):
        rec, rc = dr.nsfr.records, "rule_id"
        if ml == "nsfr.asf":
            sel, value, label = rec[rec["component"] == "ASF"], dr.nsfr.asf, "ASF amount §249.103"
        elif ml == "nsfr.rsf":
            sel, value, label = rec[rec["component"] == "RSF"], dr.nsfr.rsf_lines_total, "RSF line items (excl. derivatives) §249.105-106"
            steps = [f"+ derivatives RSF {dr.nsfr.derivatives['derivatives_rsf']:,.2f} (see nsfr.derivatives)",
                     f"x RSF adjustment {dr.nsfr.rsf_adjustment} -> RSF {dr.nsfr.rsf:,.2f}"]
        elif ml.startswith("nsfr.rule:"):
            k = m.split(":", 1)[1]
            sel = rec[rec["rule_id"] == k]
            ln = dr.nsfr.lines[dr.nsfr.lines["rule_id"] == k]
            value, label = (float(ln["weighted_usd"].sum()) if not ln.empty else None), f"NSFR rule {k}"
        elif ml == "nsfr.derivatives":
            sel = dr.nsfr.derivative_records if dr.nsfr.derivative_records is not None else rec.iloc[0:0]
            sel = sel.assign(weighted_usd=sel["amount_usd"])
            value, label = dr.nsfr.derivatives["derivatives_rsf"], "derivatives RSF §249.107 (records = T-value inputs, not additive)"
        else:
            raise ValueError(f"unknown NSFR metric {metric!r}")
    else:
        raise ValueError(f"unknown metric {metric!r} (lcr.*, nsfr.*, ilst:*)")
    keep = [c for c in (rc, "component", "cfr_cite", "paragraph", "table", "record_id", "product", "currency", "amount_field", "amount", "amount_usd",
                        "rate", "factor", "weighted_usd") if c in sel.columns]
    out = sel[keep].reset_index(drop=True)
    if raw_rows:
        out = _with_raw(out, data_dir, date)
    return Trace(date, m, None if value is None else float(value), label, out, _by_rule(out, rc), steps, sha, files)


def _trace_ilst(data_dir: Path, firm, date: str, metric: str, sha: str | None, files: dict[str, str]) -> Trace:
    """ILST trace: per-record contributions of a scenario (optionally one module, one horizon), PRE layer."""
    from ..ilst import engine, inputs as II, schema

    parts = metric.split(":")
    if len(parts) < 2:
        raise ValueError("ilst metric is ilst:<SCENARIO>[:<module>[:<horizon days>]]")
    cfg = schema.load_config()
    sid = parts[1].upper()
    module = parts[2] if len(parts) > 2 and parts[2] else None
    h = int(parts[3]) if len(parts) > 3 else 30
    snap = storage.read_snapshot(data_dir, date)
    inp = II.build_inputs(snap, history.firm_for_date(firm, date), cfg.settings.data["asset_classes"],
                          cfg.settings.data["buffer"]["include_pledged_undrawn_hqla"], as_of=date, snapshot_hash=sha,
                          payment_services_sub_products=II.payment_services_exclusions(cfg.settings.data["buffer"]), data_dir=data_dir)
    run = engine.run_scenario(inp, cfg, sid, engine.PRE, detail=True)
    det = run.detail
    col = f"cum_{h}"
    if col not in det.columns:
        raise ValueError(f"horizon {h} not configured; use one of {sorted(int(c[4:]) for c in det.columns if c.startswith('cum_'))}")
    if module:
        det = det[det["module"] == module]
    out = det[["scenario", "layer", "module", "segment", "table", "record_id", "product", col]].rename(columns={col: "contribution_usd"})
    out = out[out["contribution_usd"].abs() > 0].reset_index(drop=True)
    if module in (None, "contractual"):
        value = float(run.contractual[h] + sum(v[h] for v in run.modules.values())) if module is None else float(run.contractual[h])
    else:
        value = float(run.modules[module][h]) if module in run.modules else None
    by = out.groupby(["module", "segment"], as_index=False).agg(n_records=("record_id", "size"), contribution_usd=("contribution_usd", "sum"))
    steps = [f"cumulative signed flow to day {h} (inflow +, outflow -), PRE management actions, multiplier 1; config {cfg.config_hash()[:12]}"]
    if module is None:
        steps.append("note: per-record detail covers contractual and record-level modules; facility / collateral-trigger amounts without a record id "
                     "are reported with their source product")
    return Trace(date, metric, value, f"ILST {sid} {module or 'all modules'} cumulative to day {h}", out, by.rename(columns={"module": "rule"}), steps, sha, files)
