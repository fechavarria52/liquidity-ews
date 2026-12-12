"""Connect the engines to the audit log: register governed input files, check ratio breaches, and log a ratios run.

Plain-English summary:
    "Glue" code: small functions the CLI calls so every run leaves an audit
    trail without each command repeating the steps. Governed files are the
    inputs whose changes must be logged (firm config, mapping CSVs,
    assumption and ILST files).

Regulatory basis:
    Spec 04 B.2.6 / B.3.7 controls C1, C5, C6; breach cites 12 CFR 249.40
    (LCR) and 12 CFR 249.110 (NSFR) as written below; Decision D-94.

How it fits:
    Called by cli.py after ``ratios`` and other engine runs.

Details:

Used by the CLI so that every run is logged automatically (spec 04 B.2.6 / B.3.7 C1, C5, C6):

* :func:`register_governed_files` - registers (and, on change, logs the diff of)
  every governed input file of a run;
* :func:`ratio_breaches` - LCR / NSFR below 100% or below the internal target;
* :func:`log_ratio_run` - ENGINE_RUN, RECONCILIATION, PUBLICATION and THRESHOLD_BREACH
  records of a ``ratios`` run.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any, Iterable, Mapping

from .audit import AuditLog, sha256_text

REFERENCE_FILES = ("lcr_mapping.csv", "nsfr_mapping.csv", "stwf_mapping.csv", "supplementary_rules.csv")


def reference_paths() -> list[Path]:
    """File paths of the four mapping CSVs shipped with the package (``reference/``)."""
    ref = resources.files("liquidity_ews") / "reference"
    return [Path(str(ref / f)) for f in REFERENCE_FILES]


def register_governed_files(audit: AuditLog, files: Iterable[tuple[Path, str, str | None]], actor: str | None = None,
                            reason: str | None = None) -> dict[str, str]:
    """Register ``(path, kind, version)`` files; returns ``{kind:name: sha256}`` for the run record."""
    out = {}
    for p, kind, version in files:
        p = Path(p)
        audit.register_file(p, kind, version, actor, reason)
        out[f"{kind}:{p.name}"] = sha256_text(p.read_bytes())
    return out


def ratio_files(config_path: Path) -> list[tuple[Path, str, str | None]]:
    """The governed inputs of a ratios run: the firm config and the mapping CSVs."""
    return [(Path(config_path), "firm_config", None), *[(p, "mapping_rules", None) for p in reference_paths()]]


def ratio_breaches(date: str, lcr: float | None, nsfr: float | None, lcr_target: float, nsfr_target: float) -> list[dict[str, Any]]:
    """LCR / NSFR below 100% (BREACH) or below the internal target (TARGET).

    The 100% is the regulatory minimum; the targets come from
    ``config/forecast.yaml`` (illustrative, Decision D-80).
    Example: LCR 0.99 -> BREACH; LCR 1.05 with target 1.10 -> TARGET; 1.12 -> nothing.
    """
    out = []
    for name, v, tgt, cite in (("LCR", lcr, lcr_target, "12 CFR 249.40"), ("NSFR", nsfr, nsfr_target, "12 CFR 249.110")):
        if v is None:
            continue
        if v < 1.0:
            out.append({"indicator_id": name, "value": v, "threshold": 1.0, "rule": f"{name} {v:.2%} below 100% regulatory minimum ({cite})", "severity": "BREACH"})
        elif v < tgt:
            out.append({"indicator_id": name, "value": v, "threshold": tgt, "rule": f"{name} {v:.2%} below internal target {tgt:.0%}", "severity": "TARGET"})
    return out


def log_ratio_run(audit: AuditLog, date: str, snapshot_hash: str | None, config_hashes: Mapping[str, str], outputs_hash: str | None,
                  recon_summary: Mapping[str, Any], decision: Mapping[str, Any], breaches: list[dict[str, Any]], firm_summary: Mapping[str, Any],
                  headline: Mapping[str, Any], actor: str | None = None) -> str:
    """Write ENGINE_RUN, RECONCILIATION, PUBLICATION and one THRESHOLD_BREACH per breach; return the run id."""
    run = audit.record_engine_run("ratios", date, snapshot_hash, config_hashes, outputs_hash, firm_category_config=firm_summary, actor=actor,
                                  details={"headline": dict(headline), "publication": decision["status"]})
    rid = run["run_id"]
    audit.append("RECONCILIATION", f"reconciliation {recon_summary['status']} for {date}", run_id=rid, as_of_date=date,
                 computed_status=recon_summary["status"], value=recon_summary["max_abs_variance_usd"], thresholds_applied={"tolerance_usd": 0.01},
                 details={k: v for k, v in recon_summary.items()})
    if recon_summary["status"] != "PASS":
        audit.record_breach("RECONCILIATION", recon_summary["max_abs_variance_usd"], 0.01, f"reconciliation failed: {recon_summary['n_failed']} checks above $0.01", date, rid)
    audit.append("PUBLICATION", f"ratios {decision['status']} for {date}", run_id=rid, as_of_date=date, computed_status=decision["status"],
                 governed_status=decision["status"], details=dict(decision))
    for b in breaches:
        audit.record_breach(b["indicator_id"], b["value"], b["threshold"], b["rule"], date, rid, b["severity"])
    return rid
