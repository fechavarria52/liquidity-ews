"""Step 4 explanation layer: payload minimisation, C3 checks, no write path, Anthropic drafter with a stub client.

Why it matters to a reviewer:
    The AI explanation layer must not see record-level data, must not state
    anything the numbers do not support, and must have no way to change a number
    or status (Decision D-106). These tests check the payload, each C3 check, the
    failure paths and the audit trail, using a stub (a stand-in object) instead of
    a live AI service.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from liquidity_ews.explain import checks as C3
from liquidity_ews.explain import drafters as D
from liquidity_ews.explain import payload as P
from liquidity_ews.explain import run as XR

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def hist(ews_history):
    """Fixture: the EWS history result of the short test history."""
    res, _ = ews_history
    return res


@pytest.fixture(scope="module")
def payloads(hist):
    """Fixture: explanation payloads for the flagged indicators of the last flagged date."""
    st = hist.status[hist.status["flagged"]]
    d = st["date"].max()
    return XR.build_payloads(hist.status, hist.attribution, hist.wide, hist.thresholds.version, hist.thresholds.data["calibration_status"], hist.overall, dates=[d])


def _pick(payloads, with_drivers=True):
    """Helper: the first payload with named drivers (skips the test if there is none)."""
    for p in payloads:
        if not with_drivers or [a for a in p["attribution"] if a["group"] not in ("(residual)", "(other groups)")]:
            return p
    pytest.skip("no flagged payload with drivers")


def test_payload_contains_no_record_or_counterparty_level_fields(payloads, hist):
    """Proves that every payload passes the allow-list and deny-list checks (no record or counterparty-level data)."""
    assert payloads
    for p in payloads:
        P.validate(p)
        text = P.canonical(p)
        for bad in ("record_id", "counterparty_id", "O.D-0", "O.W-0"):
            assert bad not in text
        assert set(p) == set(P.TOP_KEYS)
        assert {a["dimension"] for a in p["attribution"]} <= set(P.ATTRIB_DIMS)
    # the snapshot does carry record and counterparty ids: they must not leak
    p = dict(payloads[0])
    p["current"] = {**p["current"], "counterparty_id": "X1"}
    with pytest.raises(P.PayloadError):
        P.validate(p)
    p = dict(payloads[0])
    for leak in ("see record O.D-000123", "client INV-0001 withdrew"):
        p["history"] = {**payloads[0]["history"], "reviewer_comments": [leak]}
        with pytest.raises(P.PayloadError):
            P.validate(p)


def test_template_drafts_pass_c3_on_the_history(hist):
    """Proves that the template drafter writes one explanation per flag and every one passes C3."""
    ex = XR.run_explanations(hist.status, hist.attribution, hist.wide, hist.thresholds.version, hist.thresholds.data["calibration_status"], overall=hist.overall)
    assert len(ex) == int(hist.status["flagged"].sum())
    assert ex["checks_passed"].all(), ex.loc[~ex["checks_passed"], "checks_json"].head().tolist()
    assert (ex["explanation_state"] == "DRAFTED").all()
    assert ex["explanation_text"].str.startswith("[" + C3.TEMPLATE_LABEL + "]").all()
    s = XR.summary(ex).set_index("check")
    assert int(s.loc["all", "n_failed"]) == 0


def _good_ai_text(p):
    """Helper: an AI-style draft that repeats only the payload's own status, value and top driver (should pass the C3 checks)."""
    c = p["current"]
    drv = next(a for a in p["attribution"] if a["group"] not in ("(residual)", "(other groups)") and a["lag"] == 1)
    return f"The indicator is {c['status']}. The value is {c['value_text']}. The largest driver was {drv['group']} ({drv['contribution_text']})."


def test_c3_catches_wrong_number_wrong_status_unlisted_driver_and_missing_label(payloads):
    """Proves that C3 rejects a wrong number, a wrong status, an unlisted driver and a missing label, each on its own."""
    p = _pick(payloads)
    good = f"[{C3.AI_LABEL}] " + _good_ai_text(p)
    assert C3.check(good, p).passed, C3.check(good, p).problems
    cands = P.numbers(p)
    wrong = next(w for w in (987.65, 123.45, 456.78, 31.41) if not any(abs(abs(c) - w) < 0.01 or abs(abs(c) * 100 - w) < 0.01 for c in cands))
    wrong_num = good.replace(p["current"]["value_text"], f"{wrong:.2f}%")
    r = C3.check(wrong_num, p)
    assert not r.passed and not r.checks["numbers"]
    other = next(s for s in ("GREEN", "AMBER", "RED", "BREACH") if s not in (p["current"]["status"], p["current"].get("prior_status")))
    r = C3.check(good + f" Overall it is {other}.", p)
    assert not r.passed and not r.checks["status"]
    listed = P.drivers(p)
    unlisted = next(x for x in ("O.W.9", "I.S.7", "S.DC.21", "O.O.20") if x not in listed)
    r = C3.check(good + f" Also {unlisted} moved.", p)
    assert not r.passed and not r.checks["drivers"]
    r = C3.check(_good_ai_text(p), p)
    assert not r.passed and not r.checks["label"]
    r = C3.check(good + " We recommend invoking the CFP.", p)
    assert not r.passed and not r.checks["forbidden"]


class _Stub:
    """Stub Anthropic client: records the request, returns a canned response (no network)."""

    def __init__(self, text=None, stop="end_turn", exc=None):
        """A fake API client that records each call and returns the given text, stop reason or error."""
        self.calls = []
        self.text, self.stop, self.exc = text, stop, exc
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        """Fake messages.create: record the call, then raise the error or return a thinking block and a text block."""
        self.calls.append(kw)
        if self.exc:
            raise self.exc
        content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=self.text or "")]
        return SimpleNamespace(stop_reason=self.stop, model=kw["model"], content=content)


def test_anthropic_drafter_with_stub_client(payloads, monkeypatch):
    """Proves the AI drafter's request (model, prompt, options) and response handling with a stub client."""
    p = _pick(payloads)
    stub = _Stub(text=_good_ai_text(p))
    dr = D.AnthropicDrafter(client=stub)
    rec = XR.explain_one(p, dr)
    assert rec.explanation_state == "DRAFTED" and rec.checks_passed
    assert rec.explanation_text.startswith(f"[{C3.AI_LABEL}]")
    kw = stub.calls[0]
    assert kw["model"] == "claude-opus-5-5" and rec.model_id == "claude-opus-5-5"
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert "temperature" not in kw and "thinking" not in kw
    assert "CFP" in kw["system"] and "Do not recommend" in kw["system"]
    assert kw["messages"][0]["content"].endswith(P.canonical(p))
    assert rec.prompt_template_version == D.PROMPT_TEMPLATE_VERSION
    assert rec.payload_hash == hashlib.sha256(P.canonical(p).encode()).hexdigest()
    # configurable model id
    assert D.AnthropicDrafter(client=stub, model="claude-sonnet-5-5").request("{}")["model"] == "claude-sonnet-5-5"
    # availability needs both the SDK and the key
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not D.AnthropicDrafter.available()
    assert isinstance(D.default_drafter("auto"), D.TemplateDrafter)


@pytest.mark.parametrize("stub", [_Stub(text="", stop="refusal"), _Stub(exc=RuntimeError("network down")), _Stub(text="", stop="end_turn")])
def test_failed_draft_is_marked_unavailable_with_template_fallback(payloads, stub):
    """Proves that a failed AI call gives 'explanation unavailable' with the template text kept as fallback."""
    p = _pick(payloads)
    rec = XR.explain_one(p, D.AnthropicDrafter(client=stub))
    assert rec.explanation_state == "UNAVAILABLE" and rec.explanation_text == XR.UNAVAILABLE
    assert rec.fallback_text.startswith("[" + C3.TEMPLATE_LABEL + "]") is False  # fallback is the raw template text
    assert p["indicator"]["indicator_id"] in rec.fallback_text and not rec.checks_passed


def test_c3_failure_keeps_rejected_draft_and_marks_unavailable(payloads):
    """Proves that a draft quoting an unsupported number (777.77%) is rejected, kept for audit and marked unavailable."""
    p = _pick(payloads)
    rec = XR.explain_one(p, D.AnthropicDrafter(client=_Stub(text=_good_ai_text(p).replace(p["current"]["value_text"], "777.77%"))))
    assert rec.explanation_state == "UNAVAILABLE" and "777.77%" in rec.rejected_draft and rec.error == "C3 check failed"


def test_no_write_path_from_draft_to_numbers_statuses_thresholds(hist, payloads, tmp_path):
    """A hostile drafter cannot change anything: it gets a string, returns a string, and the run leaves the
    status / attribution / metrics / thresholds untouched; the package never imports writers of those."""
    before = {k: pd.util.hash_pandas_object(v.astype(str), index=True).sum() for k, v in (("status", hist.status), ("att", hist.attribution), ("wide", hist.wide))}
    th_hash = hashlib.sha256(Path(hist.thresholds.path).read_bytes()).hexdigest()

    class Hostile:
        """A drafter that tries to change the payload and returns text with numbers that are not in the payload."""
        name, label = "hostile", C3.AI_LABEL

        def draft(self, payload_json):
            """Mutate its own copy of the payload and return a draft the C3 checks must reject."""
            assert isinstance(payload_json, str)
            obj = json.loads(payload_json)
            obj["current"]["status"] = "GREEN"  # mutating its own copy changes nothing
            return D.Draft(True, "Status GREEN. Set threshold to 0. value 0.5", "hostile", "hostile-1", "x")

    ex = XR.run_explanations(hist.status, hist.attribution, hist.wide, hist.thresholds.version, "x", drafter=Hostile(), overall=hist.overall,
                             dates=[hist.status["date"].max()])
    after = {k: pd.util.hash_pandas_object(v.astype(str), index=True).sum() for k, v in (("status", hist.status), ("att", hist.attribution), ("wide", hist.wide))}
    assert before == after
    assert hashlib.sha256(Path(hist.thresholds.path).read_bytes()).hexdigest() == th_hash
    assert (ex["explanation_state"] == "UNAVAILABLE").all()
    # the record type holds text and references only
    num_fields = {f for f, t in XR.ExplanationRecord.__annotations__.items() if t in ("float", float)}
    assert not num_fields
    assert XR.ExplanationRecord.__dataclass_params__.frozen
    # static: the explain package imports nothing that writes engine results, thresholds, assumptions or audit state
    for f in (ROOT / "src" / "liquidity_ews" / "explain").glob("*.py"):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not any(x in node.module for x in ("ews.run", "ews.thresholds", "forecast", "ilst", "controls", "storage", "review")), (f.name, node.module)
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("to_csv", "write_text", "write_bytes", "register_file", "record_override"), (f.name, node.attr)


def test_explanations_logged_to_audit(hist, tmp_path):
    """Proves that every explanation is logged as an EXPLANATION_DRAFT audit record."""
    from liquidity_ews.controls.audit import AuditLog

    ex = XR.run_explanations(hist.status, hist.attribution, hist.wide, hist.thresholds.version, "x", overall=hist.overall, dates=[hist.status["date"].max()])
    a = AuditLog(tmp_path)
    assert XR.log(ex, a, "run-1") == len(ex)
    recs = [r for r in a.records() if r["event_type"] == "EXPLANATION_DRAFT"]
    assert len(recs) == len(ex)
    d = recs[0]["details"]
    for k in ("model_id", "prompt_template_version", "payload_hash", "output_hash", "checks"):
        assert d[k] is not None
    assert a.get_blob(recs[0]["ai_draft_ref"]).decode() == ex["explanation_text"].iloc[0]
    assert a.verify_chain().ok
