"""Evaluate the liquidity risk limits of 12 CFR 252.34(g) (``config/limits.yaml``), kept apart from the early-warning thresholds.

Plain-English summary:
    A limit is a ceiling (or floor) that senior management sets and must
    review at least quarterly; an early-warning threshold is only a
    monitoring trigger. This module reads the limit file, takes each limit's
    metric for a date from the early-warning metrics, and reports, per limit,
    the metric value, the limit, the utilisation (how much of the limit is
    used), the headroom (how far it is from the limit) and a status:

    * ``PLACEHOLDER: not approved`` when the limit value is blank (the shipped
      default: values, owners and approval dates are entered by users on the
      workbook Config sheet, never by this code);
    * ``WITHIN LIMIT`` or ``BREACH`` when a value is present;
    * ``NOT AVAILABLE`` when the metric could not be computed for the date.

    A limit with a value but no owner or approval date is still evaluated and
    is labelled ``NOT APPROVED``. Every breach is written to the audit chain as
    a ``LIMIT_BREACH`` record with the escalation route.

    Worked example: a ceiling of 0.20 on the single-counterparty share and a
    metric value of 0.15 give utilisation 0.75 (75%), headroom 0.05 and
    ``WITHIN LIMIT``; a value of 0.25 gives utilisation 1.25, headroom -0.05
    and ``BREACH``.

Regulatory basis:
    12 CFR 252.34(g)(1)-(2) and (c)(5), as recorded in counsel register Q-064
    (owner option 2, Decision D-157). The limit values are not regulatory
    parameters and are not in this code: they are firm limits, blank until
    entered.

How it fits:
    The metrics come from :mod:`liquidity_ews.ews.metrics` (the same numbers
    the early-warning indicators use), so a limit and its indicator never
    disagree on the measurement. Called by the ``limits`` command
    (:mod:`liquidity_ews.cli_owner`) and by the ``limits`` gate of the daily run;
    the result is in the report tables (``limits_asof``, ``limits_ewi_map``).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews limits --date 2026-12-10``
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIMITS = ROOT / "config" / "limits.yaml"

# Status words. PLACEHOLDER is used whenever a limit value is blank, so a blank
# limit can never read as "passed".
PLACEHOLDER = "PLACEHOLDER: not approved"
WITHIN = "WITHIN LIMIT"
BREACH = "BREACH"
NOT_AVAILABLE = "NOT AVAILABLE"
APPROVED, NOT_APPROVED = "APPROVED", "NOT APPROVED"
ESCALATION_NOT_SET = "ESCALATION ROUTE NOT SET (user-entered on the workbook Config sheet)"

UNITS = ("share", "usd_mn")
DIRECTIONS = ("max", "min")
REQUIRED_KEYS = ("id", "label", "dimension", "metric", "metric_definition", "direction", "unit", "citation")
#: Columns of the evaluated limits table.
COLUMNS = ["date", "limit_id", "label", "dimension", "metric", "metric_definition", "direction", "unit", "metric_value", "limit_value",
           "utilisation", "headroom", "status", "approval_state", "owner", "approval_date", "escalation", "citation", "related_ewis", "note"]


class LimitError(ValueError):
    """Raised when config/limits.yaml is malformed (unknown unit, duplicate id, non-numeric value, bad date)."""


def is_blank(v: Any) -> bool:
    """True for a value a user has not entered: None, an empty string or NaN.

    Reading tip: ``v != v`` is True only for NaN (not a number, the missing-value
    marker), because NaN is the one value not equal to itself.
    """
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, float) and v != v)


def _check_date(v: Any, where: str) -> None:
    """Refuse an approval date that is not blank and not YYYY-MM-DD."""
    if is_blank(v):
        return
    try:
        dt.date.fromisoformat(str(v))
    except ValueError as exc:
        raise LimitError(f"{where}: approval_date {v!r} is not YYYY-MM-DD") from exc


def check_entry(e: Mapping[str, Any], where: str, units: tuple[str, ...] = UNITS) -> None:
    """Check one limit entry: required keys, allowed unit and direction, numeric value when given, ISO approval date.

    Why: control. A malformed limit must stop the run rather than be read as a
    different limit (252.34(c)(5): senior management establishes the limits).
    Example: ``unit: percent`` is refused; ``value: "0.2x"`` is refused;
    ``value:`` (blank) is accepted and gives a PLACEHOLDER.
    """
    missing = [k for k in REQUIRED_KEYS if k != "metric" and is_blank(e.get(k))]
    if missing:
        raise LimitError(f"{where}: missing {missing}")
    if e.get("unit") not in units:
        raise LimitError(f"{where}: unit {e.get('unit')!r} not in {units}")
    if e.get("direction", "max") not in DIRECTIONS:
        raise LimitError(f"{where}: direction {e.get('direction')!r} not in {DIRECTIONS}")
    v = e.get("value")
    if not is_blank(v):
        try:
            float(v)
        except (TypeError, ValueError) as exc:
            raise LimitError(f"{where}: value {v!r} is not a number") from exc
    _check_date(e.get("approval_date"), where)


# Reading tip: ``@dataclass(frozen=True)`` makes a simple named container whose
# fields cannot be changed after creation.
@dataclass(frozen=True)
class LimitSet:
    """The loaded limit file: its path, parsed content, SHA-256 hash and version."""
    path: Path
    data: dict[str, Any]
    sha256: str

    @property
    def version(self) -> str:
        """The file's version label, for example ``LIM-2026.12-v0``."""
        return str(self.data.get("version", "unversioned"))

    @property
    def limits(self) -> list[dict[str, Any]]:
        """The funding and exposure limits (252.34(g)(2)), one dict per limit."""
        return list(self.data.get("limits") or [])

    def section(self, name: str) -> dict[str, Any]:
        """Another section of the file (for example ``buffer_concentration``), or an empty dict."""
        return dict(self.data.get(name) or {})


def load(path: str | Path | None = None) -> LimitSet:
    """Load and check ``config/limits.yaml`` (or ``path``).

    Output: a :class:`LimitSet`. Raises :class:`LimitError` on a malformed file.
    """
    p = Path(path) if path else DEFAULT_LIMITS
    raw = p.read_bytes()
    data = yaml.safe_load(raw) or {}
    ids = [str(e.get("id")) for e in data.get("limits") or []]
    if len(ids) != len(set(ids)):
        raise LimitError(f"{p.name}: duplicate limit ids {sorted({i for i in ids if ids.count(i) > 1})}")
    for e in data.get("limits") or []:
        check_entry(e, f"{p.name} {e.get('id')}")
    _check_date(data.get("framework_approval_date"), f"{p.name} framework")
    # The buffer concentration section (Decision D-159) is checked by its own module; imported here, not at
    # the top, because that module imports this one.
    from .ilst.concentration import check_section
    check_section(data.get("buffer_concentration") or {}, f"{p.name} buffer_concentration")
    return LimitSet(p, data, hashlib.sha256(raw).hexdigest())


def approval_state(e: Mapping[str, Any]) -> str:
    """APPROVED when the limit has an owner and an approval date, else NOT APPROVED.

    Why: 252.34(c)(5) has senior management establish the limits; a value
    without a named owner and an approval date is not evidence of that.
    """
    return APPROVED if not is_blank(e.get("owner")) and not is_blank(e.get("approval_date")) else NOT_APPROVED


def evaluate_value(metric_value: float | None, limit_value: Any, direction: str = "max") -> dict[str, Any]:
    """Status, utilisation and headroom of one metric value against one limit value.

    Why: the limit test itself. A blank limit gives PLACEHOLDER (never a pass);
    a missing metric gives NOT AVAILABLE (never a pass).
    Inputs: the metric value, the limit value (blank allowed) and the direction
    (``max`` = ceiling, ``min`` = floor). Output: a dict with status,
    utilisation and headroom.
    Example: ceiling 40,000, metric 30,000: utilisation 0.75, headroom 10,000,
    WITHIN LIMIT. Floor 270 days, metric 250 days: utilisation 1.08 (270 / 250),
    headroom -20, BREACH.
    """
    if is_blank(limit_value):
        return {"status": PLACEHOLDER, "utilisation": np.nan, "headroom": np.nan}
    lim = float(limit_value)
    if metric_value is None or metric_value != metric_value:
        return {"status": NOT_AVAILABLE, "utilisation": np.nan, "headroom": np.nan}
    x = float(metric_value)
    if direction == "max":
        util = x / lim if lim else (np.inf if x > 0 else 0.0)
        head = lim - x
        breach = x > lim
    else:
        util = lim / x if x else np.inf
        head = x - lim
        breach = x < lim
    return {"status": BREACH if breach else WITHIN, "utilisation": util, "headroom": head}


def evaluate(metrics: Mapping[str, float], ls: LimitSet, date: str) -> pd.DataFrame:
    """Evaluate every limit of ``ls`` on one date's metrics (``{"EWI-15|top1_share": 0.12, ...}``).

    Output: one row per limit (columns :data:`COLUMNS`). Nothing is logged here;
    see :func:`log_breaches`.
    """
    rows = []
    for e in ls.limits:
        mv = metrics.get(e["metric"], np.nan)
        mv = float(mv) if mv is not None and mv == mv else np.nan
        r = evaluate_value(mv, e.get("value"), e.get("direction", "max"))
        ap = approval_state(e)
        notes = []
        if r["status"] == PLACEHOLDER:
            notes.append("limit value blank: enter value, owner and approval date on the workbook Config sheet (252.34(c)(5))")
        elif ap == NOT_APPROVED:
            notes.append("value entered but owner or approval date missing: evaluated, limit not approved")
        rows.append({"date": date, "limit_id": e["id"], "label": e["label"], "dimension": e["dimension"], "metric": e["metric"],
                     "metric_definition": e["metric_definition"], "direction": e.get("direction", "max"), "unit": e["unit"], "metric_value": mv,
                     "limit_value": np.nan if is_blank(e.get("value")) else float(e["value"]), "utilisation": r["utilisation"], "headroom": r["headroom"],
                     "status": r["status"], "approval_state": ap, "owner": "" if is_blank(e.get("owner")) else str(e["owner"]),
                     "approval_date": "" if is_blank(e.get("approval_date")) else str(e["approval_date"]),
                     "escalation": ESCALATION_NOT_SET if is_blank(e.get("escalation")) else str(e["escalation"]),
                     "citation": e["citation"], "related_ewis": ", ".join(e.get("related_ewis") or []), "note": "; ".join(notes)})
    return pd.DataFrame(rows, columns=COLUMNS)


def evaluate_history(wide: pd.DataFrame, ls: LimitSet) -> pd.DataFrame:
    """Evaluate the limits on every date of a wide EWS metric table (one row per date, columns ``<indicator>|<metric>``)."""
    parts = [evaluate(r.to_dict(), ls, str(d)) for d, r in wide.sort_index().iterrows()]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLUMNS)


def ewi_map(ls: LimitSet) -> pd.DataFrame:
    """Which early-warning indicators monitor which limit (one row per indicator and limit).

    Why: counsel (register Q-064) recommends a limit framework that the EWIs map
    to; the indicator stays a monitoring trigger and the limit is the control.
    """
    rows = [{"indicator_id": ind, "limit_id": e["id"], "limit_label": e["label"], "dimension": e["dimension"], "metric": e["metric"]}
            for e in ls.limits for ind in (e.get("related_ewis") or [])]
    return pd.DataFrame(rows, columns=["indicator_id", "limit_id", "limit_label", "dimension", "metric"]).sort_values(["indicator_id", "limit_id"]).reset_index(drop=True)


def summary(df: pd.DataFrame) -> dict[str, int]:
    """Counts by status, for gate details and printing. Example: ``{"PLACEHOLDER: not approved": 8}``."""
    return {str(k): int(v) for k, v in df["status"].value_counts().items()} if len(df) else {}


def log_breaches(df: pd.DataFrame, audit: Any, ls: LimitSet, run_id: str | None = None, actor: str | None = None,
                 snapshot_hash: str | None = None) -> list[dict[str, Any]]:
    """Write one ``LIMIT_BREACH`` audit record per breached limit, with the escalation route.

    Why: control. A limit breach must escalate under the limit framework
    (252.34(c)(5), (g); counsel register Q-064). The record keeps the value, the
    limit, the approval state and who must be told.
    Output: the records written (an empty list when nothing is breached).
    """
    items = []
    for r in df[df["status"] == BREACH].itertuples(index=False):
        items.append(("LIMIT_BREACH", f"{r.limit_id} BREACH on {r.date}: {r.label} {r.metric_value:,.4g} vs limit {r.limit_value:,.4g} ({r.unit}); escalate: {r.escalation}"[:500],
                      {"indicator_id": r.limit_id, "value": float(r.metric_value), "computed_status": BREACH, "rule_fired": f"{r.metric} {'<=' if r.direction == 'max' else '>='} {r.limit_value}",
                       "thresholds_applied": {"limit": float(r.limit_value), "unit": r.unit, "direction": r.direction}, "as_of_date": r.date, "run_id": run_id,
                       "threshold_set_version": ls.version, "snapshot_hash": snapshot_hash, "entity_scope": "consolidated", "escalated_to": r.escalation,
                       "actor": actor, "details": {"source": "limits", "limit_id": r.limit_id, "approval_state": r.approval_state, "owner": r.owner,
                                                   "approval_date": r.approval_date, "utilisation": float(r.utilisation), "headroom": float(r.headroom),
                                                   "citation": r.citation, "limits_sha256": ls.sha256}}))
    return audit.append_many(items) if items else []


def metrics_for_date(data_dir: str | Path, firm: Any, date: str) -> dict[str, float]:
    """The early-warning level metrics of one date as ``{"<indicator>|<metric>": value}`` (no trends, no projection).

    Used by the ``limits`` command when no stored EWS history is at hand. It
    runs the same metric code as the indicators (:mod:`liquidity_ews.ews.metrics`).
    """
    from .ews import metrics as EM, thresholds as TH
    from .ilst import schema as IS

    ts = TH.load()
    inp = EM.build_inputs(Path(data_dir), firm, date, IS.load_config(), projection_days=[])
    M, _ = EM.compute_date_metrics(inp, ts.settings)
    return {f"{i}|{m}": v for (i, m), v in M.items()}
