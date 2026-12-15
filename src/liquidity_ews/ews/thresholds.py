"""Versioned, hashed EWS threshold set (``config/thresholds.yaml``) - spec 04 B.1, B.3.7 C5.

Plain-English summary:
    Loads the early-warning threshold rules from config/thresholds.yaml (YAML, a
    plain-text format for settings), checks that every rule is well formed, and
    records the file's version and SHA-256 hash (a short fingerprint of the file's
    contents; any change to the file changes it). Every status shown later can then
    be traced to the exact threshold file used. No threshold value is written in
    this code; they all come from the YAML file.

Regulatory basis:
    Spec 04 B.1 and B.3.7 control C5 (versioned, hashed thresholds); Decision D-99
    (status logic) and D-103 (threshold tuning on synthetic data, not calibration).

How it fits:
    :mod:`liquidity_ews.ews.status` applies the rules; :mod:`liquidity_ews.ews.run`
    writes the applied set as the ``ews_thresholds`` table.

Details:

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

# Allowed statuses, mildest first. SEVERITY ranks them so the worst can be picked;
# the two "not computed" states rank below GREEN.
STATUSES = ("GREEN", "AMBER", "RED", "BREACH")
#: Non-computed states: market inputs not supplied, or not enough history for any rule.
NOT_PROVIDED, NOT_AVAILABLE = "NOT_PROVIDED", "N/A"
SEVERITY = {NOT_PROVIDED: -1, NOT_AVAILABLE: -1, "GREEN": 0, "AMBER": 1, "RED": 2, "BREACH": 3}
# The comparison operators a rule may use, mapped to Python's comparison functions.
OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "==": operator.eq}
RULE_KINDS = ("level", "trend")


class ThresholdError(ValueError):
    """Raised when the threshold file is malformed or not labelled as uncalibrated."""
    pass


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) whose fields cannot be changed after creation, so a
# loaded rule cannot be altered by accident.
@dataclass(frozen=True)
class Rule:
    """One threshold rule: "status if metric op value", for example "AMBER if lcr < 1.10".

    ``kind`` is level or trend; ``requires`` names a metric that must be 1 for a
    BREACH rule to apply (the firm is subject to the ratio).
    """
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
        """True when the metric value meets the rule; a missing value (None or NaN) never fires.

        Example: rule "lcr < 1.10" with x = 1.05 fires; with x = NaN it does not.
        """
        if x is None or x != x:  # NaN
            return False
        return bool(OPS[self.op](float(x), self.value))

    def describe(self) -> str:
        """Readable text of the rule, for the status table, for example "R1: LCR below target (lcr < 1.1)"."""
        return f"{self.rule_id}: {self.text} ({self.metric} {self.op} {self.value:g})"


@dataclass(frozen=True)
class ThresholdSet:
    """The loaded threshold file: path, SHA-256 hash, version, the raw content and the parsed rules."""
    path: str
    sha256: str
    version: str
    data: dict[str, Any]
    rules: tuple[Rule, ...]

    # Reading tip: ``@property`` lets ``ts.settings`` be read like a field although it
    # is computed by a method.
    @property
    def settings(self) -> dict[str, Any]:
        """The ``settings`` section (windows, significance levels, projection options)."""
        return dict(self.data.get("settings", {}))

    def for_indicator(self, ind: str) -> list[Rule]:
        """All rules of one indicator."""
        return [r for r in self.rules if r.indicator_id == ind]

    def indicator(self, ind: str) -> dict[str, Any]:
        """The YAML entry of one indicator (primary metric, display, available metrics, rules)."""
        return dict(self.data["indicators"][ind])

    def indicator_ids(self) -> list[str]:
        """Ids of every indicator in the file, in file order."""
        return list(self.data["indicators"])

    def applied(self, ind: str) -> dict[str, str]:
        """The rules of one indicator as text, stored with every status row so the thresholds used are visible."""
        return {r.rule_id: f"{r.status} if {r.metric} {r.op} {r.value:g}" for r in self.for_indicator(ind)}

    def table(self):
        """All rules as one table, with the set's version, hash and calibration status on each row."""
        import pandas as pd

        return pd.DataFrame([{"threshold_set_version": self.version, "threshold_set_sha256": self.sha256, "indicator_id": r.indicator_id,
                              "rule_id": r.rule_id, "status": r.status, "kind": r.kind, "metric": r.metric, "op": r.op, "value": r.value,
                              "requires": r.requires or "", "text": r.text,
                              "calibration_status": self.data["calibration_status"]} for r in self.rules])


def load(path: str | Path | None = None) -> ThresholdSet:
    """Load and check the threshold file (default config/thresholds.yaml).

    Why: control C5 (spec 04 B.3.7). The loader refuses a file that lacks the
    required top-level keys, that is not approved and not labelled UNCALIBRATED,
    or that has a rule with an unknown status, kind or operator, a duplicate id or
    a non-numeric value. All problems are reported together.
    Output: a :class:`ThresholdSet`.
    """
    # Step 1: read the raw bytes (hashed exactly as stored) and parse the YAML.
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
    # Step 1a: the deposit-baseline use limit is a user setting (Decision D-158); refuse
    # values the status logic does not know, so a typo cannot switch the limit off.
    ul = (doc.get("settings") or {}).get("baseline_use_limit")
    if ul is not None:
        if not isinstance(ul, dict):
            probs.append("settings.baseline_use_limit must be a mapping")
        else:
            for k in ("enabled", "require_corroboration_for_red", "exclude_from_cfp_trigger"):
                if k in ul and not isinstance(ul[k], bool):
                    probs.append(f"settings.baseline_use_limit.{k} must be true or false")
            for k in ("cap", "corroboration_min_status"):
                if k in ul and ul[k] not in ("AMBER", "RED"):
                    probs.append(f"settings.baseline_use_limit.{k} {ul[k]!r} not in AMBER/RED")
    # Step 2: check each rule. Rules under "breach" get status BREACH; rules under
    # "rules" carry their own AMBER / RED status.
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
