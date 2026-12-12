"""Automated checks C3 on a drafted explanation (spec 04 B.3.3).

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

AI_LABEL = "AI-drafted; not reviewed"
TEMPLATE_LABEL = "System-drafted (template); not reviewed"
STATUS_WORDS = ("GREEN", "AMBER", "RED", "BREACH")
STATUS_RX = re.compile(r"\b(GREEN|AMBER|RED|BREACH(?:ED|ES)?)\b", re.IGNORECASE)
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


@dataclass
class CheckResult:
    passed: bool
    checks: dict[str, bool]
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "checks": dict(self.checks), "problems": list(self.problems)}


def _number_ok(x: float, decimals: int, cands: list[float]) -> bool:
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    for c in cands:
        for v in (c, c * 100.0):
            if abs(abs(x) - abs(v)) <= tol:
                return True
    return False


def check(text: str, p: Mapping[str, Any], required_label: str | None = AI_LABEL, vocabulary: set[str] | None = None) -> CheckResult:
    problems: list[str] = []
    cands = P.numbers(p) + [float(x) for x in P.LAGS]
    # numbers
    body = P.strip_tokens(text.replace(required_label or "\x00", " "))
    nums_ok = True
    for m in P.NUM_RX.finditer(body):
        tok = m.group(0).replace(",", "")
        dec = len(tok.split(".")[1]) if "." in tok else 0
        if not _number_ok(float(tok), dec, cands):
            nums_ok = False
            problems.append(f"number {m.group(0)!r} does not match any payload value")
    # status words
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
    # drivers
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
    # label
    label_ok = required_label is None or required_label in text
    if not label_ok:
        problems.append(f"mandatory label {required_label!r} missing")
    # forbidden content
    forb = FORBIDDEN_RX.search(text)
    if forb:
        problems.append(f"forbidden recommendation: {forb.group(0)!r}")
    checks = {"numbers": nums_ok, "status": status_ok, "drivers": drivers_ok, "label": label_ok, "forbidden": forb is None}
    return CheckResult(all(checks.values()), checks, problems)
