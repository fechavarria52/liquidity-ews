"""Pluggable explanation drafters.

Plain-English summary:
    A drafter turns one payload (the JSON text built by :mod:`.payload`) into a
    short explanation. "Pluggable" means any object with the same ``draft`` method
    can be swapped in. Two exist: a fixed template (the default, no AI) and an
    Anthropic (Claude) drafter that is used only when its software and key are
    installed. Neither can read or write any engine result, file or log: text in,
    text out.

Regulatory basis:
    Spec 04 B.3.3; Decision D-106 (explanation layer). The model id and request
    options below are recorded there.

How it fits:
    :mod:`liquidity_ews.explain.run` calls ``draft`` and then the C3 checks in
    :mod:`.checks` on the result.

Details:

Every drafter implements ``draft(payload_json: str) -> Draft``: it receives the payload as a JSON *string*
and returns text. It has no handle on any engine, frame, file or audit log (no write path).

* :class:`TemplateDrafter` - deterministic, always available, the default and the one used in tests.
* :class:`AnthropicDrafter` - used only when the optional ``anthropic`` SDK is importable **and**
  ``ANTHROPIC_API_KEY`` is set (or a client is injected, e.g. a stub in tests). Default model
  ``claude-opus-5-5`` (configurable). Requests enable the server-side refusal fallback
  (``fallbacks="default"``, beta ``server-side-fallback-2026-07-01``); a ``refusal`` stop reason, an API
  error or an empty answer is a failed draft.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import payload as P
from .checks import AI_LABEL, TEMPLATE_LABEL

# Version labels stored with every explanation so a reviewer knows which prompt or
# template produced it. The default model can be changed by the
# LIQUIDITY_EWS_EXPLAIN_MODEL environment variable or the --model option (D-106).
PROMPT_TEMPLATE_VERSION = "EXP-PROMPT-v1"
TEMPLATE_VERSION = "EXP-TEMPLATE-v1"
DEFAULT_MODEL = "claude-opus-5-5"

# The fixed instructions sent to the AI model with every request. They repeat the
# C3 rules (numbers, status, drivers, no CFP or approval recommendations) so the
# model is told the rules that :mod:`.checks` will enforce afterwards.
SYSTEM_PROMPT = f"""You draft short, plain-language explanations of liquidity early-warning indicators for a bank's
treasury and liquidity-risk reviewers. You receive one indicator's data as JSON. Rules:
1. Use plain language; at most 120 words; no headings or lists.
2. Use only numbers that appear in the JSON, exactly as given (prefer the *_text fields). Do not calculate new numbers.
3. State the status exactly as the JSON "current.status" field (GREEN, AMBER, RED or BREACH). You may mention
   "current.prior_status". Never use any other status word, and never say the status should be different.
4. When you name drivers, name only "group" values listed in "attribution". Do not name any table, product,
   counterparty type, currency or maturity bucket that is not listed there.
5. Do not recommend invoking, activating or declaring the contingency funding plan (CFP) or any CFP stage; do not
   recommend approving, overriding or changing anything (statuses, thresholds, assumptions, numbers). Humans decide.
6. If a previous explanation or reviewer comments are given, take account of them, but the JSON numbers prevail.
7. Do not add a label; the system adds the label "{AI_LABEL}" itself.
Output only the explanation text."""


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) whose fields cannot be changed after creation.
@dataclass(frozen=True)
class Draft:
    """One drafting attempt: whether it worked, the text, which drafter and model, the prompt version, any error and metadata."""
    ok: bool
    text: str
    drafter: str
    model_id: str
    prompt_template_version: str
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


class Drafter(Protocol):
    """What every drafter must look like: a ``name``, a ``label`` and a ``draft(payload_json)`` method.

    Reading tip: a ``Protocol`` describes the shape an object must have, without
    sharing code; any class with these members counts as a Drafter.
    """
    name: str
    label: str

    # Every drafter returns a Draft for one payload JSON string. The ``...`` body
    # means "no code here": a Protocol only states the method's shape.
    def draft(self, payload_json: str) -> Draft: ...


def _drivers_text(p: dict[str, Any]) -> str:
    """Sentence naming the top 3 one-day drivers by product (or by table if none), plus the residual.

    Example: "Largest contributions to the change in LCR = ... since 2026-12-09:
    O.D.6 (-1.20pp), O.W.9 (-0.40pp); the unexplained residual is 0.01pp."
    """
    rows = [a for a in p["attribution"] if a["lag"] == 1 and a["dimension"] == "product" and a["group"] not in ("(residual)", "(other groups)", "NA")]
    if not rows:
        rows = [a for a in p["attribution"] if a["lag"] == 1 and a["dimension"] == "table" and a["group"] not in ("(residual)", "(other groups)", "NA")]
    rows = sorted(rows, key=lambda a: a["rank"])[:3]
    if not rows:
        return ""
    parts = [f"{a['group']} ({a['contribution_text']})" for a in rows if a["contribution_text"]]
    res = next((a for a in p["attribution"] if a["lag"] == 1 and a["group"] == "(residual)"), None)
    base = p["indicator"].get("attribution_base") or "the indicator"
    s = f"Largest contributions to the change in {base} since {rows[0]['compare_date']}: " + ", ".join(parts)
    if res and res.get("contribution_text"):
        s += f"; the unexplained residual is {res['contribution_text']}"
    return s + "."


class TemplateDrafter:
    """Deterministic text from the payload's *_text fields (no model)."""

    name = "template"
    label = TEMPLATE_LABEL

    def draft(self, payload_json: str) -> Draft:
        """Build the explanation from fixed sentences: status, value against the prior day, rule fired, drivers, context."""
        p = json.loads(payload_json)
        c, ind = p["current"], p["indicator"]
        s = [f"{ind['indicator_id']} ({ind['name']}) is {c['status']} on {p['as_of_date']}"]
        if c.get("prior_status") and c["prior_status"] != c["status"]:
            s[0] += f", previously {c['prior_status']}"
        s[0] += "."
        if c.get("value_text"):
            t = f"The {c.get('primary_metric') or 'value'} is {c['value_text']}"
            if c.get("prior_value_text"):
                t += f" against {c['prior_value_text']} on the previous business day"
            s.append(t + ".")
        if c.get("rule_fired") and c["rule_fired"] != "no rule fired":
            s.append(f"Rule fired: {c['rule_fired']}.")
        d = _drivers_text(p)
        if d:
            s.append(d)
        ctx = p.get("context") or {}
        if ctx.get("ilst_min_survival_days") is not None:
            s.append(f"Context: the shortest internal stress-test survival horizon is {ctx['ilst_min_survival_days']:.0f} days.")
        s.append(f"Thresholds are illustrative ({ind['calibration_status']}).")
        return Draft(True, " ".join(s), self.name, f"template:{TEMPLATE_VERSION}", TEMPLATE_VERSION)


class AnthropicDrafter:
    """Claude via the Anthropic Messages API (optional extra ``anthropic``)."""

    name = "anthropic"
    label = AI_LABEL

    def __init__(self, client: Any = None, model: str | None = None, max_tokens: int = 16000, effort: str = "medium", use_fallbacks: bool = True):
        """Set the model (argument, then environment variable, then default), limits and options.

        ``client`` lets tests pass a stub (a stand-in object) instead of a live API
        client.
        """
        self.model = model or os.environ.get("LIQUIDITY_EWS_EXPLAIN_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens
        self.effort = effort
        self.use_fallbacks = use_fallbacks
        self._client = client

    # Reading tip: ``@staticmethod`` marks a method that does not need an object;
    # it can be called as ``AnthropicDrafter.available()``.
    @staticmethod
    def available() -> bool:
        """True only when the SDK is importable and ``ANTHROPIC_API_KEY`` is set."""
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    def _get_client(self) -> Any:
        """Return the API client, creating it on first use."""
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    @staticmethod
    def _api_errors() -> tuple[type[BaseException], ...]:
        """The SDK's error types (empty if the SDK is not installed), so they can be caught as failed drafts."""
        try:
            import anthropic
        except ImportError:
            return ()
        return (anthropic.APIStatusError, anthropic.APIConnectionError, anthropic.APIError)

    def request(self, payload_json: str) -> dict[str, Any]:
        """The request body (kwargs) - exposed for tests and for the audit of the prompt."""
        kw: dict[str, Any] = {
            "model": self.model, "max_tokens": self.max_tokens, "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": "Indicator data (JSON):\n" + payload_json}],
            "output_config": {"effort": self.effort},
        }
        if self.use_fallbacks:
            kw["betas"] = ["server-side-fallback-2026-07-01"]
            kw["fallbacks"] = "default"
        return kw

    def draft(self, payload_json: str) -> Draft:
        """Send one request and return the text; any error, refusal or empty answer is a failed draft, never a crash.

        A hash of the full prompt is kept in ``meta`` for the audit log.
        Reading tip: ``try: ... except ...:`` runs the code and, if an error of the
        listed type happens, runs the ``except`` block instead of stopping.
        """
        kw = self.request(payload_json)
        meta = {"prompt_sha256": P.hashlib.sha256((SYSTEM_PROMPT + kw["messages"][0]["content"]).encode()).hexdigest()}
        try:
            client = self._get_client()
            api = client.beta.messages if self.use_fallbacks else client.messages
            resp = api.create(**kw)
        except self._api_errors() + (ImportError,) as e:  # specific SDK errors
            return Draft(False, "", self.name, self.model, PROMPT_TEMPLATE_VERSION, f"{type(e).__name__}: {e}", meta)
        except Exception as e:  # noqa: BLE001 - any other failure is a failed draft, never a crash of the run
            return Draft(False, "", self.name, self.model, PROMPT_TEMPLATE_VERSION, f"{type(e).__name__}: {e}", meta)
        stop = getattr(resp, "stop_reason", None)
        used_model = getattr(resp, "model", None) or self.model
        meta.update({"stop_reason": stop, "response_model": used_model})
        if stop == "refusal":
            return Draft(False, "", self.name, used_model, PROMPT_TEMPLATE_VERSION, "refusal", meta)
        text = "".join(getattr(b, "text", "") for b in (getattr(resp, "content", None) or []) if getattr(b, "type", None) == "text").strip()
        if not text:
            return Draft(False, "", self.name, used_model, PROMPT_TEMPLATE_VERSION, f"empty response (stop_reason={stop})", meta)
        return Draft(True, text, self.name, used_model, PROMPT_TEMPLATE_VERSION, None, meta)


def default_drafter(prefer: str = "auto", model: str | None = None) -> Drafter:
    """``auto``: Anthropic when available, otherwise template; ``template``: always the template."""
    if prefer in ("auto", "anthropic") and AnthropicDrafter.available():
        return AnthropicDrafter(model=model)
    if prefer == "anthropic":
        raise RuntimeError("Anthropic drafter requested but the optional 'anthropic' SDK or ANTHROPIC_API_KEY is missing")
    return TemplateDrafter()
