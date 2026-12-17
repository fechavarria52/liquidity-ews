"""The allowed input payload of an explanation (input minimization, spec 04 B.3.3).

Plain-English summary:
    Builds the only data a drafter (template or AI) ever sees for one indicator on
    one date, and checks it. "Input minimization" means sending as little as
    needed: aggregated figures only, never single records or named counterparties.
    The payload is a dict (a set of named entries) turned into a JSON string (a
    plain-text format for structured data). This module also formats numbers for
    display and extracts every number in a payload for the C3 number check.

Regulatory basis:
    Spec 04 B.3.3 (input minimization, no counterparty-level data); Decision D-106.

How it fits:
    :mod:`liquidity_ews.explain.run` calls :func:`build`; the drafters receive
    :func:`canonical` (the JSON string); :mod:`.checks` uses :func:`numbers`,
    :func:`drivers` and the regexes below.

Details:

Allowed: indicator definition, current / prior values, status and rule fired, thresholds, aggregated
attribution (table / product / counterparty *type* / currency / maturity bucket), a forecast / ILST summary,
the previous explanation and reviewer comments. Forbidden: any record-level or counterparty-level data
(record ids, counterparty ids, names, accounts, CUSIPs ...). :func:`validate` enforces both an allow-list of
keys and a deny-list scan of every key and string value."""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Mapping

import pandas as pd

# v2 (Decision D-180): plain names of the attribution groups, the total change per lag and an indicator caveat.
PAYLOAD_VERSION = "EXP-PAYLOAD-v2"

# The allow-list: the only keys permitted in each section of the payload. Any other
# key makes :func:`validate` refuse the payload.

TOP_KEYS = ("payload_version", "as_of_date", "indicator", "current", "thresholds", "attribution", "context", "history")
INDICATOR_KEYS = ("indicator_id", "name", "category", "formula", "regulatory_hook", "calibration_status", "threshold_set_version", "attribution_base", "caveat")
CURRENT_KEYS = ("status", "prior_status", "status_changed", "rule_fired", "rules_fired", "primary_metric", "display", "value", "prior_value",
                "change", "value_text", "prior_value_text", "change_text", "compare_date")
ATTRIB_KEYS = ("lag", "compare_date", "dimension", "group", "group_name", "rank", "contribution", "share_of_change", "contribution_text",
               "total_change", "total_change_text")
CONTEXT_KEYS = ("lcr", "nsfr", "lcr_text", "nsfr_text", "lcr_projected_min", "hqla_surplus_usd_mn", "ilst_min_survival_days",
                "ilst_survival_days_by_scenario", "ilst_buffer_surplus_usd_mn", "overall_state", "escalation_tier")
HISTORY_KEYS = ("previous_explanation", "previous_explanation_date", "reviewer_comments")
ATTRIB_DIMS = ("table", "product", "counterparty", "currency", "maturity_bucket")
# Attribution lags sent (1 and 5 business days, as computed by the EWS run) and the
# number of top drivers per dimension.
LAGS = (1, 5)
TOP_N = 5

#: substrings that must never appear in a payload key (record / counterparty level)
FORBIDDEN_KEY_PARTS = ("record_id", "counterparty_id", "counterparty_name", "customer", "account", "cusip", "isin", "loan_id",
                       "lei", "name_of", "single_name", "collateral_id", "trade_id", "internal_id")
#: value patterns that look like record- or single-name identifiers of the synthetic data
FORBIDDEN_VALUE_PATTERNS = (
    re.compile(r"\b[IOS]\.[A-Z]{1,3}-\d{4,}\b"),          # FR 2052a record ids of the synthetic data (e.g. O.D-000123)
    re.compile(r"\b[A-Z]{2,5}-\d{4}\b(?![.\d])"),         # synthetic single-name counterparty ids (e.g. INV-0001)
    re.compile(r"\bREC-?\d+\b"),
    re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b"),              # ISIN-like
)


class PayloadError(ValueError):
    """Raised when a payload contains a key that is not allowed or something that looks like record-level data."""
    pass


def _f(x: Any) -> float | None:
    """Convert to a float (a decimal number), or None if missing or not a number."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def fmt(value: float | None, display: str) -> str | None:
    """Display text used by both drafters and by the C3 number check.

    Examples: ``fmt(1.1237, "pct")`` gives "112.37%"; ``fmt(-0.031, "pp")`` gives
    "-3.10pp"; ``fmt(-2500, "usd_mn")`` gives "-$2,500mn"; ``fmt(42, "days")`` gives
    "42 days"; ``fmt(0.0039, "index")`` gives "0.0039".
    """
    if value is None:
        return None
    if display == "pct":
        return f"{value * 100:.2f}%"
    if display == "pp":
        return f"{value * 100:.2f}pp"
    if display == "usd_mn":
        return f"-${-value:,.0f}mn" if value < 0 else f"${value:,.0f}mn"
    if display == "days":
        return f"{value:.0f} days"
    if display == "index":
        return f"{value:.4f}"
    return f"{value:.4g}"


def _change_display(display: str) -> str:
    """How a change is shown: a change in a percentage is in percentage points (pp); others keep their unit."""
    return {"pct": "pp", "pp": "pp"}.get(display, display)


def _base(ind: str) -> str | None:
    """Plain-text attribution base of an indicator (from ews/metrics.py BASES), for example "LCR = HQLA amount / ..."."""
    from ..ews.metrics import BASES

    b = BASES.get(ind)
    return b.get("base") if b else None


def _unit(ind: str) -> str:
    """Display unit of an additive attribution: the base's "unit" in ews/metrics.py BASES, else USD mn (D-180). Example: EWI-15 gives "index"."""
    from ..ews.metrics import BASES

    return (BASES.get(ind) or {}).get("unit") or "usd_mn"


def group_names() -> dict[str, str]:
    """Plain names of FR 2052a codes from the reference CSVs: products by pid, tables by their mapping label.

    Why: a reviewer reads "O.D.6 (Non-Operational Account Balances)" faster than
    "O.D.6" (Decision D-180). Products come from products.csv (product_name); a
    table's name comes from the "Name (code)" labels in the LCR and NSFR mappings.
    Example: group_names()["I.A.1"] is "Unencumbered Assets"; ["I.A"] is "Inflows-Assets".
    """
    from .. import reference_data

    names = dict(zip(reference_data.load("products")["pid"].astype(str), reference_data.load("products")["product_name"].astype(str)))
    rx = re.compile(r"^(.+?) \(([IOS]\.[A-Z]{1,3})\)$")
    for m in ("lcr_mapping", "nsfr_mapping"):
        df = reference_data.load(m)
        for v in df["fr2052a_table"].dropna().astype(str):
            for part in v.split("|"):
                hit = rx.match(part.strip())
                if hit:
                    names.setdefault(hit.group(2), hit.group(1))
    return names


def caveats() -> dict[str, str]:
    """Indicator caveats for the explanation drafts, from reference/explanation_caveats.csv (Decision D-180)."""
    from .. import reference_data

    df = reference_data.load("explanation_caveats")
    return dict(zip(df["indicator_id"].astype(str), df["caveat"].astype(str)))


def build(status_row: Mapping[str, Any], attribution: pd.DataFrame | None, indicator_def: Mapping[str, Any], thresholds_applied: Mapping[str, str] | str,
          threshold_set_version: str, calibration_status: str, context: Mapping[str, Any] | None = None,
          previous_explanation: str | None = None, previous_explanation_date: str | None = None,
          reviewer_comments: list[str] | None = None) -> dict[str, Any]:
    """Assemble and validate the payload of one indicator-date.

    Inputs: the status row, the attribution table, the indicator definition from
    the catalog, the thresholds applied, the threshold set version and
    calibration status, a context summary (LCR, NSFR, ILST), the previous
    explanation and reviewer comments. Output: the payload dict, already checked
    by :func:`validate`. Only the top 5 attribution groups per dimension plus
    "(other groups)" and "(residual)" are included, and the free-text "detail"
    dimension is never sent.
    """
    r = dict(status_row)
    disp = str(r.get("display") or "")
    v, pv = _f(r.get("value")), _f(r.get("prior_value"))
    ch = None if v is None or pv is None else v - pv
    if isinstance(thresholds_applied, str):
        thresholds_applied = json.loads(thresholds_applied) if thresholds_applied else {}
    att = []
    names = group_names()
    if attribution is not None and not attribution.empty:
        a = attribution[(attribution["indicator_id"] == r["indicator_id"]) & (attribution["date"] == r["date"]) & attribution["lag"].isin(LAGS)]
        a = a[a["dimension"].isin(ATTRIB_DIMS)]  # the free-text "detail" dimension is never sent
        for x in a.itertuples(index=False):
            if str(x.group) not in ("(residual)", "(other groups)") and int(x.rank) > TOP_N:
                continue
            c = _f(x.contribution)
            tc = _f(getattr(x, "total_change", None))
            unit = "pp" if x.kind == "ratio" else _unit(r["indicator_id"])
            att.append({"lag": int(x.lag), "compare_date": str(x.compare_date), "dimension": str(x.dimension), "group": str(x.group),
                        "group_name": names.get(str(x.group)), "rank": int(x.rank), "contribution": c, "share_of_change": _f(x.share_of_change),
                        "contribution_text": fmt(c, unit), "total_change": tc, "total_change_text": fmt(tc, unit)})
    p = {
        "payload_version": PAYLOAD_VERSION,
        "as_of_date": str(r["date"]),
        "indicator": {"indicator_id": r["indicator_id"], "name": indicator_def.get("name", r.get("name")), "category": indicator_def.get("category", r.get("category")),
                      "formula": indicator_def.get("formula"), "regulatory_hook": indicator_def.get("regulatory_hook"),
                      "calibration_status": calibration_status, "threshold_set_version": threshold_set_version,
                      "attribution_base": _base(r["indicator_id"]), "caveat": caveats().get(str(r["indicator_id"]))},
        "current": {"status": r["status"], "prior_status": r.get("prior_status") if isinstance(r.get("prior_status"), str) else None,
                    "status_changed": bool(r.get("status_changed")), "rule_fired": r.get("rule_fired"), "rules_fired": r.get("rules_fired") if isinstance(r.get("rules_fired"), str) else None,
                    "primary_metric": r.get("primary_metric"), "display": disp, "value": v, "prior_value": pv, "change": ch,
                    "value_text": fmt(v, disp), "prior_value_text": fmt(pv, disp), "change_text": fmt(ch, _change_display(disp)),
                    "compare_date": None},
        "thresholds": dict(thresholds_applied),
        "attribution": att,
        "context": {k: v2 for k, v2 in (context or {}).items() if k in CONTEXT_KEYS},
        "history": {"previous_explanation": previous_explanation, "previous_explanation_date": previous_explanation_date,
                    "reviewer_comments": list(reviewer_comments or [])},
    }
    validate(p)
    return p


def _walk(obj: Any, path: str = ""):
    """Visit every key and value at every depth of the payload, giving (path, key, value).

    Reading tip: a function that uses ``yield`` is a generator (it produces values
    one at a time as the caller loops over it, instead of building a full list).
    ``yield from`` passes on everything another generator produces; here the
    function calls itself (recursion) to go into nested dicts and lists.
    """
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            yield f"{path}.{k}" if path else str(k), k, v
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            yield f"{path}[{i}]", "", v
            yield from _walk(v, f"{path}[{i}]")


def validate(p: Mapping[str, Any]) -> None:
    """Allow-list of keys at every level plus a deny-list scan of keys and string values.

    Why: spec 04 B.3.3 forbids record- or counterparty-level data in the
    explanation input. Two layers: (1) only listed keys may appear; (2) every key
    and text value is scanned for forbidden words (FORBIDDEN_KEY_PARTS) and
    identifier-like patterns (FORBIDDEN_VALUE_PATTERNS). Raises
    :class:`PayloadError` on the first problem.
    """
    allowed = {"": TOP_KEYS, "indicator": INDICATOR_KEYS, "current": CURRENT_KEYS, "context": CONTEXT_KEYS, "history": HISTORY_KEYS}
    for sect, keys in allowed.items():
        obj = p if sect == "" else p.get(sect, {})
        bad = set(obj) - set(keys)
        if bad:
            raise PayloadError(f"payload section {sect or '<top>'!r}: keys not allowed {sorted(bad)}")
    for a in p.get("attribution", []):
        bad = set(a) - set(ATTRIB_KEYS)
        if bad:
            raise PayloadError(f"payload attribution: keys not allowed {sorted(bad)}")
        if a["dimension"] not in ATTRIB_DIMS:
            raise PayloadError(f"payload attribution: dimension {a['dimension']!r} not allowed")
    # Note for reviewers: the ``if ...: pass`` below does nothing (no path is
    # exempted); every key and value is scanned.
    for path, k, v in _walk(p):
        if path.startswith("context.ilst_survival_days_by_scenario.") or path.startswith("thresholds."):
            pass
        kl = str(k).lower()
        if any(f in kl for f in FORBIDDEN_KEY_PARTS):
            raise PayloadError(f"payload key {path!r} is record- or counterparty-level")
        if isinstance(v, str) and any(rx.search(v) for rx in FORBIDDEN_VALUE_PATTERNS):
            raise PayloadError(f"payload value at {path!r} looks like a record / single-name identifier")


def canonical(p: Mapping[str, Any]) -> str:
    """The payload as one JSON string with sorted keys and no spaces, so the same payload always gives the same text."""
    return json.dumps(p, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def payload_hash(p: Mapping[str, Any]) -> str:
    """SHA-256 hash (a short fingerprint; any change gives a different value) of the canonical payload, stored with each explanation."""
    return hashlib.sha256(canonical(p).encode("utf-8")).hexdigest()


def numbers(p: Mapping[str, Any]) -> list[float]:
    """Every number in the payload (numeric values and numbers inside strings), used by the C3 number check."""
    out: list[float] = []
    for _, _, v in _walk(p):
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v)):
            out.append(float(v))
        elif isinstance(v, str):
            out.extend(float(x.replace(",", "")) for x in NUM_RX.findall(strip_tokens(v)))
    return out


# Regexes (text patterns) for tokens that are not "numbers" in the C3 sense:
# dates (2026-12-10), indicator ids (EWI-07), FR 2052a codes (O.D.6) and 12 CFR
# section cites (249.30(b)). NUM_RX then finds the numbers left over.
DATE_RX = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
ID_RX = re.compile(r"\bEWI-[A-Z]?\d{1,2}(?:\.[A-Z]\d)?\b")
CODE_RX = re.compile(r"\b[IOS]\.[A-Z]{1,3}(?:\.\d{1,2})?\b")
REF_RX = re.compile(r"\b(?:249|252|217|225)\.\d{1,3}(?:\([a-z0-9]+\))*(?![\d%])")  # 12 CFR section references, e.g. 249.30(b)
NUM_RX = re.compile(r"(?<![A-Za-z])-?\d[\d,]*(?:\.\d+)?")


def strip_tokens(s: str) -> str:
    """Remove dates, indicator / rule ids, FR 2052a codes and CFR references before number extraction."""
    for rx in (DATE_RX, ID_RX, CODE_RX, REF_RX):
        s = rx.sub(" ", s)
    return s


def drivers(p: Mapping[str, Any]) -> set[str]:
    """The attribution group names in the payload (for example "O.D.6", "EUR"), excluding "(residual)"."""
    out = {a["group"] for a in p.get("attribution", []) if a["group"] != "(residual)"}
    # The plain names (D-180) are payload text too, so a word inside a name is not an unlisted driver.
    return out | {a["group_name"] for a in p.get("attribution", []) if a.get("group_name")}
