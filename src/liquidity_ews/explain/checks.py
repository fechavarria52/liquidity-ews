"""Automated checks C3 on a drafted explanation (spec 04 B.3.3).

Plain-English summary:
    Before any drafted explanation reaches a reviewer, these automatic checks
    confirm it says nothing the data does not support. A draft fails if it quotes a
    number not in its input, states a different status, names a driver that is not
    in the attribution, lacks its "not reviewed" label, or recommends invoking the
    CFP (contingency funding plan), approving, overriding or changing a threshold.
    Input: the draft text and its payload. Output: a :class:`CheckResult`.

Regulatory basis:
    Spec 04 B.3.3 control C3; Decision D-106 (explanation layer) in
    docs/decisions.md.

How it fits:
    Called by :mod:`liquidity_ews.explain.run` on every draft; a failed draft is
    replaced by the template text or marked failed.

The five checks:

* ``numbers``  - every number in the draft matches a payload value within display rounding
  (a value may be quoted as a ratio, in percent / percentage points (x100), or in absolute terms);
* ``status``   - the stored status word is present and no other status word is used except the stored
  prior status;
* ``drivers``  - every driver-like token (FR 2052a table / product code, counterparty type, currency,
  maturity bucket) is one of the drivers listed in the payload attribution;
* ``label``    - the mandatory label (``AI-drafted; not reviewed`` for model drafts) is present;
* ``forbidden`` - no recommendation to invoke the CFP, approve, override or change a threshold.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from . import payload as P

# The mandatory labels (Decision D-106): added by the system, checked here.
AI_LABEL = "AI-drafted; not reviewed"
TEMPLATE_LABEL = "System-drafted (template); not reviewed"
STATUS_WORDS = ("GREEN", "AMBER", "RED", "BREACH")
# Regex (a text pattern) that finds status words, including "breached" / "breaches".
STATUS_RX = re.compile(r"\b(GREEN|AMBER|RED|BREACH(?:ED|ES)?)\b", re.IGNORECASE)
# Regex for forbidden recommendations, four alternatives joined by "|" (or):
#   1. "invoke / activate / trigger / declare ... CFP" within 40 characters;
#   2. "CFP ... should / must / recommend" within 40 characters;
#   3. "recommend ... approve / override / invoke" within 60 characters;
#   4. "change / raise / lower / relax ... threshold" within 30 characters.
# ``[^.]{0,40}`` means "up to 40 characters that are not a full stop", so the words
# must be in the same sentence.
FORBIDDEN_RX = re.compile(r"\b(invok\w*|activat\w*|trigger\w*|declar\w*)\b[^.]{0,40}\b(CFP|contingency funding)\b|"
                          r"\b(CFP|contingency funding plan)\b[^.]{0,40}\b(should|must|recommend\w*)\b|"
                          r"\brecommend\w*\b[^.]{0,60}\b(approv\w*|overrid\w*|invok\w*)\b|"
                          r"\b(change|raise|lower|relax)\w*\b[^.]{0,30}\bthreshold", re.IGNORECASE)


def driver_vocabulary() -> set[str]:
    """Counterparty types, currencies and maturity buckets known to the schema (FR 2052a codes are matched by
    :data:`payload.CODE_RX`). ``Open`` / ``Other`` are left out (ordinary words)."""
    from importlib import resources

    import pandas as pd

    from .. import vocab

    terms = set(vocab.CURRENCIES)
    ref = resources.files("liquidity_ews.reference")
    with ref.joinpath("counterparty_types.csv").open() as f:
        terms |= set(pd.read_csv(f)["value"].astype(str))
    with ref.joinpath("maturity_buckets.csv").open() as f:
        terms |= set(pd.read_csv(f)["bucket_value"].astype(str))
    return {t for t in terms if t and t not in {"Open", "Other"}}


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour to what follows); it makes a dataclass (a simple named container for
# related fields).
@dataclass
class CheckResult:
    """Outcome of the C3 checks: overall pass, pass / fail per check, and the problems found."""
    passed: bool
    checks: dict[str, bool]
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """The result as a plain dict, for storing in the explanation record."""
        return {"passed": self.passed, "checks": dict(self.checks), "problems": list(self.problems)}


def _number_ok(x: float, decimals: int, cands: list[float]) -> bool:
    """True when ``x`` matches a payload number as written, or x100 (percent), within half a unit of its last digit.

    Example: the draft says "112.4" (1 decimal); the payload has 1.1237. As a
    percent that is 112.37, within 0.05 of 112.4, so it passes. "113" would fail.
    The sign is ignored ("fell by 3" may quote a change of -3).
    """
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    for c in cands:
        for v in (c, c * 100.0):
            if abs(abs(x) - abs(v)) <= tol:
                return True
    return False


def check(text: str, p: Mapping[str, Any], required_label: str | None = AI_LABEL, vocabulary: set[str] | None = None) -> CheckResult:
    """Run the five C3 checks on one draft.

    Why: spec 04 B.3.3 control C3 and Decision D-106; an AI draft is only a draft,
    and nothing it says may go beyond the stored, computed facts.
    Inputs: the draft text, its payload, the label it must carry (None to skip)
    and optionally the list of driver words. Output: a :class:`CheckResult`.
    """
    problems: list[str] = []
    cands = P.numbers(p) + [float(x) for x in P.LAGS]
    # Step 1 (numbers): remove the label, dates, ids, FR 2052a codes and CFR cites,
    # then every remaining number must match a payload value (the lags 1 and 5 are
    # allowed too, for "over 5 days").
    body = P.strip_tokens(text.replace(required_label or "\x00", " "))
    nums_ok = True
    for m in P.NUM_RX.finditer(body):
        tok = m.group(0).replace(",", "")
        dec = len(tok.split(".")[1]) if "." in tok else 0
        if not _number_ok(float(tok), dec, cands):
            nums_ok = False
            problems.append(f"number {m.group(0)!r} does not match any payload value")
    # Step 2 (status): the stored status must be stated; no other status word may
    # appear except the stored prior status ("moved from AMBER to RED").
    stored, prior = p["current"]["status"], p["current"].get("prior_status")
    used = {re.sub(r"(ED|ES)$", "", w.upper()) if w.upper().startswith("BREACH") else w.upper() for w in STATUS_RX.findall(text)}
    used = {"BREACH" if u.startswith("BREACH") else u for u in used}
    status_ok = True
    if stored in STATUS_WORDS and stored not in used:
        status_ok = False
        problems.append(f"stored status {stored} not stated")
    extra = used - {stored} - ({prior} if prior else set())
    if extra:
        status_ok = False
        problems.append(f"status word(s) {sorted(extra)} differ from the stored status {stored}")
    # Step 3 (drivers): every FR 2052a code, counterparty type, currency or maturity
    # bucket named must appear among the attribution groups (or in the indicator
    # name / attribution base).
    listed = P.drivers(p) | {str(p["indicator"].get(k) or "") for k in ("name", "attribution_base")}
    vocab = vocabulary if vocabulary is not None else driver_vocabulary()
    mentioned = set(P.CODE_RX.findall(text))
    for t in vocab:
        if re.search(rf"(?<![\w.]){re.escape(t)}(?![\w])", text):
            mentioned.add(t)
    unlisted = {m for m in mentioned if m not in listed and not any(m in d for d in listed)}
    drivers_ok = not unlisted
    if unlisted:
        problems.append(f"driver(s) not in the payload attribution: {sorted(unlisted)}")
    # Step 4 (label): the mandatory "not reviewed" label is present.
    label_ok = required_label is None or required_label in text
    if not label_ok:
        problems.append(f"mandatory label {required_label!r} missing")
    # Step 5 (forbidden): no CFP, approval, override or threshold-change recommendation.
    forb = FORBIDDEN_RX.search(text)
    if forb:
        problems.append(f"forbidden recommendation: {forb.group(0)!r}")
    checks = {"numbers": nums_ok, "status": status_ok, "drivers": drivers_ok, "label": label_ok, "forbidden": forb is None}
    return CheckResult(all(checks.values()), checks, problems)
