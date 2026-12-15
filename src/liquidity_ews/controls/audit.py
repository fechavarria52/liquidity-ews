"""Keep an append-only, hash-chained audit log of runs, assumption changes, overrides, breaches and sign-offs (2nd line of defence evidence).

Plain-English summary:
    Every important event (an engine run, a change to an assumptions file, a
    manual override, a threshold breach, a reviewer decision) is written as
    one record to a log file that is only ever added to, never edited. Each
    record carries a hash (a short fingerprint of its contents; any change
    changes it) and the hash of the record before it, forming a chain.
    :meth:`AuditLog.verify_chain` re-computes every hash, so an edit, a
    deletion or a reordering shows up.

    Worked example (the hash chain): record 1 has prev_hash = 64 zeros and
    record_hash H1 = SHA-256(record 1). Record 2 stores prev_hash = H1 and its
    own H2. If someone changes one number in record 1, its recomputed hash is
    no longer H1, and record 2's link no longer matches: verify reports
    "record_hash mismatch - record edited".

    Vocabulary: JSON (a plain-text format for structured data); JSONL (one
    JSON object per line); idempotent (safe to run twice with the same
    result, as ``put_blob`` is); lock (only one process may write at a time).

Regulatory basis:
    Spec 04 B.3.4 / B.3.5 (reviewer sign-off and record schema); Decisions
    D-90 (design and its limit), D-93 (overrides, maker-checker), D-94
    (events logged automatically). ``docs/control_matrix.md`` maps these to
    the standards.

How it fits:
    Written by the CLI commands (``ratios``, ``ilst``, ``reconcile``,
    ``validate-model``), the review workflow and the explanation layer.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews audit verify``

Details:

Storage: one JSON object per line in ``<data>/audit/audit_log.jsonl`` (default),
plus a head anchor ``audit_head.json`` (sequence number and hash of the last
record) and a content-addressed blob store ``blobs/<sha256>`` for documents a
record refers to (assumption files, diffs, outputs). There is no update or
delete API: records are only appended, under an exclusive file lock.

Each record carries ``seq`` (1, 2, ...), ``prev_hash`` (the previous record's
``record_hash``; 64 zeros for the first) and ``record_hash`` = SHA-256 of the
canonical JSON of the record without ``record_hash`` (sorted keys, no
whitespace, UTF-8). :func:`verify_chain` recomputes every hash and checks the
links, the sequence and the head anchor, so it detects an **edit** (hash
mismatch), a **deletion** (broken link / sequence gap, or a head anchor ahead of
the file for a deleted tail) and a **reordering** (broken links). Limitation
(documented, D-90): someone able to rewrite the whole file *and* the anchor can
forge a consistent chain; production storage must be WORM / a database without
UPDATE / DELETE grants, with the head hash also published outside the system
(e.g. in the daily report).

Record schema (:data:`FIELDS`) - designed for the step-4 reviewer sign-off of
spec 04 B.3.5: the reviewer / approver / decision / governed-status / escalation
/ SLA fields exist on every record (``None`` until used) so that step 4 adds
sign-off events without changing the schema version.

Event types (:data:`EVENT_TYPES`) and when they are written automatically:

* ``ENGINE_RUN`` - every ``ratios`` / ``ilst`` / ``reconcile`` / ``validate-model``
  run: input snapshot hash, code version (git SHA, dirty flag), config and
  assumption hashes, outputs hash;
* ``ASSUMPTION_CHANGE`` - a governed assumption / configuration file
  (behavioural assumptions, forecast settings, ILST configs) has a hash
  different from the last registered one: diff of old vs new, who, why,
  version (``ASSUMPTION_REGISTERED`` the first time a file is seen);
* ``OVERRIDE`` - a manual override: reason code, justification, expiry,
  requester and approver (maker-checker); the computed value is recorded and
  never altered, the governed value is recorded beside it;
* ``THRESHOLD_BREACH`` - LCR / NSFR below 100% or the internal target, survival
  horizon below target, buffer shortfall, reconciliation failure;
* ``RECONCILIATION`` / ``PUBLICATION`` - reconciliation result and whether the
  ratios were published, blocked or published under an override;
* ``VALIDATION_RUN`` - an independent validation report was produced;
* ``REVIEW_DECISION`` / ``REVIEW_APPROVAL`` - step 4 reviewer sign-off (spec 04 B.3.4 / B.3.5):
  a 1LoD decision (acknowledge / edit / escalate / override / rerun) and the 2LoD approval or
  rejection of an override or a red flag (:mod:`liquidity_ews.review`);
* ``EXPLANATION_DRAFT`` - an explanation draft (AI or template) with model id, prompt template
  version, payload and output hashes and the C3 check results (:mod:`liquidity_ews.explain`);
* ``LIMIT_BREACH`` - a 252.34(g) limit of ``config/limits.yaml`` is breached (value, limit, escalation route;
  :mod:`liquidity_ews.limits`, Decision D-157);
* ``USE_LIMIT_APPLIED`` / ``MODEL_USE_DECISION`` - a status capped by the deposit-baseline use limit, with
  the raw and the capped status, and the human decision to keep or lift that limit (Decision D-158);
* ``EWS_RUN`` is not a separate type: an EWS run is an ``ENGINE_RUN`` with engine ``ews``.

:meth:`AuditLog.append_many` appends a batch under one lock (one chain, same record format).
"""

from __future__ import annotations

import datetime as dt
import difflib
import fcntl
import hashlib
import json
import os
import subprocess
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

SCHEMA_VERSION = 1
# The "previous hash" of the very first record: 64 zeros.
GENESIS = "0" * 64
LOG_NAME = "audit_log.jsonl"
HEAD_NAME = "audit_head.json"

EVENT_TYPES = ("ENGINE_RUN", "ASSUMPTION_REGISTERED", "ASSUMPTION_CHANGE", "OVERRIDE", "OVERRIDE_REVOKED", "THRESHOLD_BREACH",
               "RECONCILIATION", "PUBLICATION", "VALIDATION_RUN", "REVIEW_DECISION", "REVIEW_APPROVAL", "EXPLANATION_DRAFT",
               # Owner decisions on the counsel items: a 252.34(g) limit breach (D-157), a status capped by the
               # deposit-baseline use limit (D-158) and the human decision to keep or lift that limit (D-158).
               "LIMIT_BREACH", "USE_LIMIT_APPLIED", "MODEL_USE_DECISION")
REASON_CODES = ("DATA_ERROR", "TIMING_ONE_OFF", "KNOWN_EVENT", "THRESHOLD_CALIBRATION", "OTHER")  # spec 04 B.3.4

#: Every record has all of these keys (``None`` when not applicable). Spec 04 B.3.5 fields included for step 4.
FIELDS = (
    "schema_version", "seq", "log_id", "timestamp_utc", "event_type", "actor", "actor_role", "summary",
    # run identity / lineage (B.3.5: run_id ... firm_category_config)
    "run_id", "as_of_date", "snapshot_hash", "code_version", "assumptions_version", "threshold_set_version", "firm_category_config",
    "config_hashes", "inputs_hash", "outputs_hash",
    # indicator / metric (B.3.5: indicator_id ... thresholds_applied, attribution_ref)
    "indicator_id", "entity_scope", "value", "prior_value", "computed_status", "rule_fired", "thresholds_applied", "attribution_ref",
    # AI draft (B.3.5, step 4)
    "ai_draft_ref", "final_explanation_text", "explanation_version", "edited_by_human",
    # reviewer decision (B.3.4 / B.3.5, step 4)
    "reviewer_id", "reviewer_role", "decision", "reason_code", "comment", "decision_timestamp_utc",
    # override / approval (B.3.4 / B.3.5)
    "governed_status", "governed_value", "override_target", "override_expiry", "justification", "approver_id", "approval_timestamp_utc",
    # escalation and SLA (B.3.5, step 4)
    "escalation_tier", "escalated_to", "cfp_stage_recommended", "cfp_stage_declared", "notification_refs", "sla_due", "sla_met",
    # free payload (event-specific structured details) and chain
    "details", "prev_hash", "record_hash",
)


class AuditError(RuntimeError):
    """The audit log refused a write (unknown event or field) or found tampering."""

    pass


def canonical(obj: Any) -> bytes:
    """One fixed text form of a record (sorted keys, no spaces, UTF-8), so the same content always hashes the same."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def record_hash(rec: Mapping[str, Any]) -> str:
    """SHA-256 of the record's canonical form, leaving out the ``record_hash`` field itself."""
    return hashlib.sha256(canonical({k: v for k, v in rec.items() if k != "record_hash"})).hexdigest()


def sha256_text(s: str | bytes) -> str:
    """SHA-256 of text or bytes, as 64 hexadecimal characters."""
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def hash_frames(frames: Mapping[str, Any]) -> str:
    """Hash of a set of output DataFrames (CSV text in name order) - the ``outputs_hash`` of a run."""
    h = hashlib.sha256()
    for k in sorted(frames):
        v = frames[k]
        h.update(k.encode())
        h.update(v.to_csv(index=False).encode() if hasattr(v, "to_csv") else canonical(v))
    return h.hexdigest()


def code_version() -> str:
    """git SHA of the working tree (``+dirty`` when there are uncommitted changes); ``unknown`` outside git."""
    here = Path(__file__).resolve().parent
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=here).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=True, cwd=here).stdout.strip()
        return sha + ("+dirty" if dirty else "")
    except Exception:  # noqa: BLE001
        return "unknown"


#: Actor recorded for a run that names nobody (no --actor, no LIQUIDITY_EWS_ACTOR,
#: no operating-system user): a named system account rather than "unknown", so
#: every record says who or what wrote it (Decision D-129).
SYSTEM_ACTOR = "system:liquidity_ews"


def default_actor() -> str:
    """Who is running: $LIQUIDITY_EWS_ACTOR, else the operating-system user name, else the system account.

    Why: an audit record must name its actor (D-129). Scheduled and scripted
    runs should set LIQUIDITY_EWS_ACTOR to their service account.
    """
    return os.environ.get("LIQUIDITY_EWS_ACTOR") or os.environ.get("USER") or SYSTEM_ACTOR


@dataclass
class VerifyResult:
    """Result of :meth:`AuditLog.verify_chain`: ok flag, record count, problems found, head hash."""

    ok: bool
    n_records: int
    problems: list[str]
    head_hash: str

    def __str__(self) -> str:
        """One-line text form for printing."""
        return f"{'OK' if self.ok else 'FAILED'}: {self.n_records} records, head {self.head_hash[:16]}" + ("" if self.ok else "; " + "; ".join(self.problems[:10]))


class AuditLog:
    """Append-only, hash-chained audit log in a directory."""

    def __init__(self, directory: str | Path) -> None:
        """Point the log at a folder: the log file, the head file (latest hash) and the blobs folder (stored file copies)."""
        self.dir = Path(directory)
        self.path = self.dir / LOG_NAME
        self.head_path = self.dir / HEAD_NAME
        self.blob_dir = self.dir / "blobs"

    @classmethod
    def for_data(cls, data_dir: str | Path) -> "AuditLog":
        """The audit log kept under ``<data_dir>/audit``."""
        return cls(Path(data_dir) / "audit")

    # ------------------------------------------------------------------ write
    # Reading tip: ``@contextmanager`` turns this generator (a function that pauses at
    # ``yield``) into a context manager: ``with self._locked():`` takes an exclusive file
    # lock, runs the indented block at the ``yield``, and always releases the lock afterwards.
    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Hold an exclusive lock on the log directory for the duration of a ``with`` block."""
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / ".lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lk, fcntl.LOCK_UN)

    def _tail(self) -> tuple[int, str]:
        """(sequence number, record hash) of the last record, or (0, GENESIS) for an empty log."""
        if not self.path.exists():
            return 0, GENESIS
        last = None
        with open(self.path, "rb") as fh:
            for line in fh:
                if line.strip():
                    last = line
        if last is None:
            return 0, GENESIS
        r = json.loads(last)
        return int(r["seq"]), str(r["record_hash"])

    def append(self, event_type: str, summary: str, **fields: Any) -> dict[str, Any]:
        """Append one record (unknown field names are an error; event-specific data go in ``details``)."""
        return self.append_many([(event_type, summary, fields)])[0]

    def append_many(self, items: list[tuple[str, str, Mapping[str, Any]]]) -> list[dict[str, Any]]:
        """Append ``(event_type, summary, fields)`` records in order under one lock (same chain and checks as :meth:`append`)."""
        # Step 1: reject unknown event types and field names before touching the file.
        for event_type, _, fields in items:
            if event_type not in EVENT_TYPES:
                raise AuditError(f"unknown event type {event_type!r}")
            bad = set(fields) - set(FIELDS)
            if bad:
                raise AuditError(f"unknown audit fields {sorted(bad)} (put event-specific data in details=...)")
        if not items:
            return []
        with self._locked():
            # Step 2: the file's last record must agree with the head anchor (else the log was truncated or edited).
            seq, prev = self._tail()
            if self.head_path.exists():
                head = json.loads(self.head_path.read_text())
                if int(head["seq"]) != seq or head["record_hash"] != prev:
                    raise AuditError(f"audit log tail (seq {seq}) does not match the head anchor (seq {head['seq']}): log truncated or edited; run `audit verify`")
            # Step 3: build each record (every schema field present), link it to the previous hash, hash it.
            out, lines = [], []
            for event_type, summary, fields in items:
                rec: dict[str, Any] = {k: None for k in FIELDS}
                rec.update(fields)
                rec.update(schema_version=SCHEMA_VERSION, seq=seq + 1, log_id=str(uuid.uuid4()),
                           timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds"), event_type=event_type,
                           summary=summary, prev_hash=prev)
                if rec["actor"] is None:
                    rec["actor"] = default_actor()
                rec = json.loads(canonical(rec))  # normalise types (dates, numpy) exactly as hashed
                rec["record_hash"] = record_hash(rec)
                seq, prev = rec["seq"], rec["record_hash"]
                out.append(rec)
                lines.append(canonical(rec) + b"\n")
            # Step 4: append to the file ("ab" = append, bytes), force it to disk, then move the head anchor
            # (written to a temporary file and renamed, so the anchor is never half-written).
            with open(self.path, "ab") as fh:
                fh.write(b"".join(lines))
                fh.flush()
                os.fsync(fh.fileno())
            tmp = self.head_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"seq": seq, "record_hash": prev}))
            os.replace(tmp, self.head_path)
            return out

    def put_blob(self, content: str | bytes) -> str:
        """Store a document under its own hash (content-addressed) and return the hash; idempotent."""
        b = content.encode() if isinstance(content, str) else content
        h = sha256_text(b)
        self.blob_dir.mkdir(parents=True, exist_ok=True)
        p = self.blob_dir / h
        if not p.exists():
            p.write_bytes(b)
        return h

    def get_blob(self, h: str) -> bytes:
        """Read a stored document back, checking its content still matches its hash."""
        p = self.blob_dir / h
        if not p.exists():
            raise AuditError(f"blob {h} not found")
        b = p.read_bytes()
        if sha256_text(b) != h:
            raise AuditError(f"blob {h} content does not match its hash")
        return b

    # ------------------------------------------------------------------ read / verify
    def records(self) -> list[dict[str, Any]]:
        """All records, oldest first."""
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def verify_chain(self) -> VerifyResult:
        """Recompute every hash and link; report edits, deletions, reordering and a mismatched head anchor (Decision D-90)."""
        probs: list[str] = []
        recs: list[dict[str, Any]] = []
        if self.path.exists():
            with open(self.path, encoding="utf-8") as fh:
                for i, line in enumerate(fh, 1):
                    if not line.strip():
                        continue
                    try:
                        recs.append(json.loads(line))
                    except json.JSONDecodeError:
                        probs.append(f"line {i}: not valid JSON")
        prev = GENESIS
        for i, r in enumerate(recs, 1):
            if r.get("seq") != i:
                probs.append(f"record {i}: seq {r.get('seq')} (expected {i}) - deletion or reordering")
            if r.get("prev_hash") != prev:
                probs.append(f"record {i} (seq {r.get('seq')}): prev_hash does not link to the previous record - deletion or reordering")
            if record_hash(r) != r.get("record_hash"):
                probs.append(f"record {i} (seq {r.get('seq')}): record_hash mismatch - record edited")
            if set(r) != set(FIELDS):
                probs.append(f"record {i}: fields differ from the schema")
            prev = r.get("record_hash", "")
        head = prev if recs else GENESIS
        if self.head_path.exists():
            a = json.loads(self.head_path.read_text())
            if int(a["seq"]) != len(recs) or a["record_hash"] != head:
                probs.append(f"head anchor (seq {a['seq']}, {str(a['record_hash'])[:16]}) does not match the log tail (seq {len(recs)}, {head[:16]}) - truncation or edit")
        elif recs:
            probs.append("head anchor missing")
        return VerifyResult(not probs, len(recs), probs, head)

    def last(self, event_type: str, **match: Any) -> dict[str, Any] | None:
        """Most recent record of a type whose fields (or details) match the given values."""
        for r in reversed(self.records()):
            if r["event_type"] == event_type and all((r.get("details") or {}).get(k, r.get(k)) == v for k, v in match.items()):
                return r
        return None

    # ------------------------------------------------------------------ typed events
    def record_engine_run(self, engine: str, as_of: str | None, snapshot_hash: str | None, config_hashes: Mapping[str, str],
                          outputs_hash: str | None, run_id: str | None = None, assumptions_version: str | None = None,
                          firm_category_config: Mapping[str, Any] | None = None, details: Mapping[str, Any] | None = None,
                          actor: str | None = None) -> dict[str, Any]:
        """ENGINE_RUN record: which engine ran on which snapshot with which config hashes, and the outputs hash."""
        return self.append("ENGINE_RUN", f"{engine} run for {as_of}", run_id=run_id or str(uuid.uuid4()), as_of_date=as_of, snapshot_hash=snapshot_hash,
                           code_version=code_version(), config_hashes=dict(config_hashes), outputs_hash=outputs_hash, assumptions_version=assumptions_version,
                           firm_category_config=dict(firm_category_config) if firm_category_config else None, actor=actor,
                           inputs_hash=sha256_text(canonical({"snapshot": snapshot_hash, "configs": dict(config_hashes)})),
                           details={"engine": engine, **(dict(details) if details else {})})

    def record_breach(self, indicator_id: str, value: float | None, threshold: float | str, rule: str, as_of: str | None, run_id: str | None = None,
                      severity: str = "BREACH", details: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """THRESHOLD_BREACH record: indicator, value, threshold and the rule that fired."""
        return self.append("THRESHOLD_BREACH", rule if rule.startswith(indicator_id.split(".")[0]) else f"{indicator_id}: {rule}", indicator_id=indicator_id, value=value, computed_status=severity, rule_fired=rule,
                           thresholds_applied={"threshold": threshold}, as_of_date=as_of, run_id=run_id, details=dict(details) if details else None)

    def register_file(self, path: str | Path, kind: str, version: str | None = None, actor: str | None = None, reason: str | None = None) -> dict[str, Any] | None:
        """Register a governed assumption / config file; logs ASSUMPTION_CHANGE (with diff) when its content changed.

        Returns the new record, or None when the file is unchanged since its last registration."""
        p = Path(path)
        content = p.read_bytes()
        h = sha256_text(content)
        key = str(p.resolve())
        prev = None
        for r in reversed(self.records()):
            if r["event_type"] in ("ASSUMPTION_REGISTERED", "ASSUMPTION_CHANGE") and (r.get("details") or {}).get("path") == key:
                prev = r
                break
        if prev is not None and prev["details"]["sha256"] == h:
            return None
        blob = self.put_blob(content)
        if prev is None:
            return self.append("ASSUMPTION_REGISTERED", f"{kind} registered: {p.name} {version or ''}".strip(), assumptions_version=version, actor=actor,
                               details={"path": key, "kind": kind, "sha256": h, "blob": blob, "version": version, "reason": reason})
        old = self.get_blob(prev["details"]["blob"]).decode("utf-8", "replace").splitlines()
        new = content.decode("utf-8", "replace").splitlines()
        diff = "\n".join(difflib.unified_diff(old, new, fromfile=f"{p.name}@{prev['details']['sha256'][:12]}", tofile=f"{p.name}@{h[:12]}", lineterm=""))
        unattributed = actor is None and reason is None
        return self.append("ASSUMPTION_CHANGE", f"{kind} changed: {p.name} {prev['details'].get('version')} -> {version}", assumptions_version=version,
                           actor=actor, justification=reason,
                           details={"path": key, "kind": kind, "sha256": h, "previous_sha256": prev["details"]["sha256"], "blob": blob,
                                    "previous_blob": prev["details"]["blob"], "version": version, "previous_version": prev["details"].get("version"),
                                    "diff": diff, "diff_blob": self.put_blob(diff), "reason": reason,
                                    "unattributed": unattributed, "version_unchanged": version is not None and version == prev["details"].get("version")})

    # ------------------------------------------------------------------ overrides
    def record_override(self, target: str, computed_value: Any, governed_value: Any, reason_code: str, justification: str,
                        expiry: str, requested_by: str, approver_id: str, as_of: str | None = None) -> dict[str, Any]:
        """Manual override (spec 04 B.3.4): the computed value is recorded and never changed; the governed value sits beside it."""
        if reason_code not in REASON_CODES:
            raise AuditError(f"reason_code must be one of {REASON_CODES}")
        if not justification or not justification.strip():
            raise AuditError("an override needs a written justification")
        if not approver_id or approver_id == requested_by:
            raise AuditError("an override needs an approver different from the requester (maker-checker, spec 04 B.3.4 / C4)")
        exp = dt.date.fromisoformat(expiry)
        if exp < dt.date.today():
            raise AuditError(f"override expiry {expiry} is in the past")
        return self.append("OVERRIDE", f"override of {target}: {reason_code}", override_target=target, value=computed_value, governed_value=governed_value,
                           governed_status=str(governed_value), reason_code=reason_code, justification=justification, override_expiry=expiry,
                           actor=requested_by, approver_id=approver_id, approval_timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(), as_of_date=as_of)

    def revoke_override(self, target: str, actor: str, comment: str) -> dict[str, Any]:
        """OVERRIDE_REVOKED record: the override stops applying (the original record stays in the log)."""
        return self.append("OVERRIDE_REVOKED", f"override of {target} revoked", override_target=target, actor=actor, comment=comment)

    def active_override(self, target: str, on: dt.date | None = None) -> dict[str, Any] | None:
        """The latest unexpired, unrevoked override of ``target`` (None if there is none)."""
        on = on or dt.date.today()
        for r in reversed(self.records()):
            if r.get("override_target") != target:
                continue
            if r["event_type"] == "OVERRIDE_REVOKED":
                return None
            if r["event_type"] == "OVERRIDE":
                return r if dt.date.fromisoformat(r["override_expiry"]) >= on else None
        return None
