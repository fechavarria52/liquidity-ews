"""Versioned, hashed EWS threshold set (``config/thresholds.yaml``) - spec 04 B.1, B.3.7 C5.

The file holds, per indicator, *level* and *trend* rules (status AMBER / RED) and, for the
regulatory ratios, separate *breach* rules (status BREACH). Every rule names a metric computed by
:mod:`liquidity_ews.ews.metrics` / :mod:`liquidity_ews.ews.trend`, an operator and a value. The
whole set is **illustrative and uncalibrated**: the loader refuses a file whose
``calibration_status`` is missing, so that no output can present the thresholds as approved.
"""

from __future__ import annotations

import hashlib
import operator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_THRESHOLDS = ROOT / "config" / "thresholds.yaml"

STATUSES = ("GREEN", "AMBER", "RED", "BREACH")
#: Non-computed states: market inputs not supplied, or not enough history for any rule.
NOT_PROVIDED, NOT_AVAILABLE = "NOT_PROVIDED", "N/A"
SEVERITY = {NOT_PROVIDED: -1, NOT_AVAILABLE: -1, "GREEN": 0, "AMBER": 1, "RED": 2, "BREACH": 3}
OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq}
RULE_KINDS = ("level", "trend")


class ThresholdError(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    rule_id: str
    indicator_id: str
    status: str
    kind: str
    metric: str
    op: str
    value: float
    text: str
    requires: str | None = None  # metric that must equal 1 for a BREACH rule to apply (firm subject to the rule)

    def fires(self, x: float | None) -> bool:
        if x is None or x != x:  # NaN
            return False
        return bool(OPS[self.op](float(x), self.value))

    def describe(self) -> str:
        return f"{self.rule_id}: {self.text} ({self.metric} {self.op} {self.value:g})"


@dataclass(frozen=True)
class ThresholdSet:
    path: str
    sha256: str
    version: str
    data: dict[str, Any]
    rules: tuple[Rule, ...]

    @property
    def settings(self) -> dict[str, Any]:
        return dict(self.data.get("settings", {}))

    def for_indicator(self, ind: str) -> list[Rule]:
        return [r for r in self.rules if r.indicator_id == ind]

    def indicator(self, ind: str) -> dict[str, Any]:
        return dict(self.data["indicators"][ind])

    def indicator_ids(self) -> list[str]:
        return list(self.data["indicators"])

    def applied(self, ind: str) -> dict[str, str]:
        return {r.rule_id: f"{r.status} if {r.metric} {r.op} {r.value:g}" for r in self.for_indicator(ind)}

    def table(self):
        import pandas as pd

        return pd.DataFrame([{"threshold_set_version": self.version, "threshold_set_sha256": self.sha256, "indicator_id": r.indicator_id,
                              "rule_id": r.rule_id, "status": r.status, "kind": r.kind, "metric": r.metric, "op": r.op, "value": r.value,
                              "requires": r.requires or "", "text": r.text,
                              "calibration_status": self.data["calibration_status"]} for r in self.rules])


def load(path: str | Path | None = None) -> ThresholdSet:
    p = Path(path or DEFAULT_THRESHOLDS)
    raw = p.read_bytes()
    doc = yaml.safe_load(raw)
    probs: list[str] = []
    for k in ("version", "owner", "approval_status", "calibration_status", "indicators", "settings"):
        if k not in doc:
            probs.append(f"missing top-level key {k!r}")
    if probs:
        raise ThresholdError(f"{p}: " + "; ".join(probs))
    if "UNCALIBRATED" not in str(doc["calibration_status"]).upper() and "APPROVED" not in str(doc["approval_status"]).upper():
        raise ThresholdError(f"{p}: a threshold set that is not approved must be labelled UNCALIBRATED (calibration_status)")
    rules: list[Rule] = []
    seen: set[str] = set()
    for ind, spec in doc["indicators"].items():
        for grp, status_default in (("rules", None), ("breach", "BREACH")):
            for r in spec.get(grp, []) or []:
                st = status_default or r.get("status")
                if st not in STATUSES[1:]:
                    probs.append(f"{ind}: rule {r.get('id')} status {st!r} not in AMBER/RED/BREACH")
                kind = r.get("kind", "level")
                if kind not in RULE_KINDS:
                    probs.append(f"{ind}: rule {r.get('id')} kind {kind!r}")
                if r.get("op") not in OPS:
                    probs.append(f"{ind}: rule {r.get('id')} op {r.get('op')!r}")
                rid = str(r.get("id"))
                if rid in seen:
                    probs.append(f"duplicate rule id {rid}")
                seen.add(rid)
                try:
                    val = float(r["value"])
                except (KeyError, TypeError, ValueError):
                    probs.append(f"{ind}: rule {rid} value missing or not numeric")
                    continue
                rules.append(Rule(rid, ind, st, kind, str(r["metric"]), str(r["op"]), val, str(r.get("text", "")), r.get("requires")))
    if probs:
        raise ThresholdError(f"{p}: " + "; ".join(probs))
    return ThresholdSet(str(p.resolve()), hashlib.sha256(raw).hexdigest(), str(doc["version"]), doc, tuple(rules))
