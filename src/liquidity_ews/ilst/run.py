"""Run the whole internal liquidity stress test: every scenario PRE and POST management actions, the buffer, reverse stress, outputs and audit records.

Plain-English summary:
    Orchestration (the code that calls the other ILST modules in the right
    order). For one as-of date it builds the inputs once, runs each
    scenario in both layers, computes the Reg YY buffer from the PRE runs,
    optionally runs the reverse stress, lists breaches (survival below
    target, buffer shortfall) and writes the audit records.

    What goes in: a snapshot, the firm configuration and the ILST
    configuration. What comes out: an ``IlstRunResult`` with output tables.

Regulatory basis:
    12 CFR 252.35 (BHC) / 252.157 (IHC); 12 CFR 252.34(c)(6) and
    252.35(a)(7)(ii) for the approval note on illustrative parameters
    (Decision D-80); Decisions D-81, D-82 (collateral release not modelled),
    D-88 (PRE / POST never blended).

How it fits:
    Called by the ``ilst`` CLI command and the daily run; feeds the
    early-warning indicators, the validation report and the workbook.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ilst --reverse-stress``

Outputs:

:func:`run_ilst` returns an :class:`IlstRunResult` whose :meth:`~IlstRunResult.frames`
are the CSV outputs (and step-4 workbook tables):

* ``ilst_summary`` - per scenario and layer: survival horizon, net stressed
  outflow / closing position / monetisation at each planning horizon;
* ``ilst_waterfall`` - per scenario, layer and horizon: opening liquidity ->
  contractual -> each behavioural shock -> [management actions] -> monetisation
  -> closing position (sums exactly to the closing position);
* ``ilst_daily`` - the daily cumulative waterfall, day 0..365;
* ``ilst_buffer`` / ``ilst_buffer_assets`` - Reg YY buffer requirement;
* ``ilst_buffer_concentration`` - issuer group, sector, region and currency concentration tests of the buffer (Decision D-159);
* ``ilst_reverse_stress`` - breaking-point multipliers (when requested);
* ``ilst_contributions`` - per record and module, cumulative flows through each
  horizon (lineage from a waterfall line back to records);
* ``ilst_record_map`` - every flow-table record and its owner (module,
  contractual only, or excluded with the reason);
* ``ilst_monetisation`` - channel usage; ``ilst_findings``; ``ilst_config`` (versions, hashes).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from ..common import Finding, findings_frame
from ..config import FirmConfig
from ..controls.audit import AuditLog, hash_frames
from . import buffer as B
from . import reverse as R
from .engine import POST, PRE, ScenarioRun, run_scenario
from .inputs import IlstInputs, build_inputs, payment_services_exclusions
from .schema import IlstConfig

ILLUSTRATIVE_NOTE = ("All ILST shock parameters, haircuts, daily caps, management-action capacities and thresholds are ILLUSTRATIVE "
                     "and require calibration and approval by the firm (12 CFR 252.34(c)(6); 252.35(a)(7)(ii)).")


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour) making the class a dataclass (a simple named container for related fields).
@dataclass
class IlstRunResult:
    """Everything one ILST run produced. ``runs`` is keyed by (scenario id, layer), e.g. ("COMBINED", "PRE")."""

    run_id: str
    as_of: str
    regime: str
    cfg: IlstConfig
    inputs: IlstInputs
    runs: dict[tuple[str, str], ScenarioRun]
    buffer: dict[str, Any]
    reverse: pd.DataFrame | None
    findings: list[Finding] = field(default_factory=list)
    breaches: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> pd.DataFrame:
        """One row per scenario and layer (see ScenarioRun.summary)."""
        rows = [r.summary() for r in self.runs.values()]
        df = pd.DataFrame(rows)
        df.insert(0, "as_of", self.as_of)
        return df

    def headline(self) -> pd.DataFrame:
        """One row per scenario: survival PRE / POST, 30-day need, buffer, surplus, binding flag."""
        bs = self.buffer["by_scenario"].set_index("scenario")
        rows = []
        for sid in self.cfg.scenario_ids():
            pre, post = self.runs.get((sid, PRE)), self.runs.get((sid, POST))
            b = bs.loc[sid]
            rows.append({"as_of": self.as_of, "scenario": sid, "survival_pre": pre.survival if pre else None, "survival_post": post.survival if post else None,
                         "net_stressed_need_30d": b["need"], "buffer": b["buffer"], "surplus": b["surplus"], "status": b["status"],
                         "binding": sid == self.buffer["binding_scenario"]})
        return pd.DataFrame(rows)

    def record_map(self) -> pd.DataFrame:
        """Every flow-table record and its owner module per scenario (Decision D-81); trigger deposits move to
        collateral_triggers in scenarios with a downgrade (Decision D-91)."""
        rec = self.inputs.records.copy()
        own = rec["owner"].copy()
        for sid in self.cfg.scenario_ids():
            ct = self.cfg.scenario(sid).data["modules"]["collateral_triggers"]
            if ct["enabled"] and ct["downgrade_notches"] > 0:
                rec[f"owner_{sid}"] = own.mask(rec["trigger_deposit"], "collateral_triggers")
            else:
                rec[f"owner_{sid}"] = own
        cols = ["table", "record_id", "product", "cp_group", "insured", "collateral", "maturity_bucket", "amount_usd", "owner", "reason",
                *[f"owner_{s}" for s in self.cfg.scenario_ids()]]
        return rec[cols]

    def frames(self) -> dict[str, pd.DataFrame]:
        """All result tables of the run, keyed by output name (headline, summary, waterfall, daily, detail, monetisation, configuration)."""
        wf = pd.concat([r.waterfall() for r in self.runs.values()], ignore_index=True)
        daily = pd.concat([r.daily() for r in self.runs.values()], ignore_index=True)
        det = [r.detail for r in self.runs.values() if r.detail is not None]
        mon = pd.concat([r.funding.usage.assign(scenario=r.scenario_id, layer=r.layer) for r in self.runs.values()], ignore_index=True)
        cfgf = pd.DataFrame(self.cfg.refs()).assign(config_hash=self.cfg.config_hash())
        out = {
            "ilst_headline": self.headline(),
            "ilst_summary": self.summary(),
            "ilst_waterfall": wf,
            "ilst_daily": daily,
            "ilst_buffer": self.buffer["by_scenario"].assign(as_of=self.as_of, binding=lambda d: d["scenario"] == self.buffer["binding_scenario"]),
            "ilst_buffer_assets": self.buffer["assets"],
            "ilst_buffer_concentration": self.buffer["concentration"],
            "ilst_monetisation": mon,
            "ilst_record_map": self.record_map(),
            "ilst_findings": findings_frame(self.findings),
            "ilst_config": cfgf,
        }
        if det:
            out["ilst_contributions"] = pd.concat(det, ignore_index=True)
        if self.reverse is not None:
            out["ilst_reverse_stress"] = self.reverse
        return out


def run_ilst(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, cfg: IlstConfig, scenarios: list[str] | None = None,
             layers: tuple[str, ...] = (PRE, POST), reverse: bool = False, detail: bool = True, as_of: str | None = None,
             snapshot_hash: str | None = None, target_days: int | None = None, inputs: IlstInputs | None = None,
             data_dir: Any = None) -> IlstRunResult:
    """Run the ILST for one date (see the module docstring).

    ``data_dir`` is the folder the snapshot was read from; the buffer
    concentration test uses it to find the date's securities master
    (Decision D-160). Without it that test reads NOT TESTED.
    """
    as_of = as_of or str(firm.as_of_date)
    st = cfg.settings.data
    inp = inputs or build_inputs(snapshot, firm, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], as_of, snapshot_hash,
                                 payment_services_exclusions(st["buffer"]), data_dir=data_dir)
    sids = scenarios or cfg.scenario_ids()
    # Step 1: fail early on an unknown scenario id (``cfg.scenario`` raises).
    for s in sids:
        cfg.scenario(s)
    # Step 2: every scenario in every layer.
    runs: dict[tuple[str, str], ScenarioRun] = {}
    for s in sids:
        for lay in layers:
            runs[(s, lay)] = run_scenario(inp, cfg, s, lay, 1.0, detail)
    # Step 3: buffer from the PRE runs only (management actions are not buffer assets), then reverse stress.
    pre_runs = {s: runs[(s, PRE)] for s in sids if (s, PRE) in runs}
    buf = B.buffer_requirement(inp, cfg, pre_runs)
    rev = R.reverse_stress(inp, cfg, sids, layers, target_days) if reverse else None
    # Step 4: standing findings: parameters illustrative, excluded records, collateral release (D-82).
    findings: list[Finding] = [Finding("info", "ILST_ILLUSTRATIVE", ILLUSTRATIVE_NOTE, None, "spec 04 Part B")]
    findings += [Finding("info", "ILST_INPUT", n, None, "") for n in inp.notes]
    exc = inp.excluded
    if not exc.empty:
        findings.append(Finding("info", "ILST_EXCLUDED_RECORDS", f"{len(exc)} flow-table records not on the ILST ladder (Appendix V double counts, non-cash exchanges, consolidated intragroup); see ilst_record_map",
                                float(exc["amount_usd"].sum()), "D-70; D-81"))
    findings.append(Finding("assumption", "ILST_COLLATERAL_RELEASE", "collateral released by secured funding that is not rolled is not added back to monetisable HQLA (conservative)", None, "D-82"))
    findings += buf["findings"]
    # Step 5: breaches for the audit log: survival below ``survival_target_days`` (settings.yaml) and any buffer shortfall.
    target = int(target_days if target_days is not None else st["survival_target_days"])
    breaches = []
    for (s, lay), r in runs.items():
        if r.wall_day is not None and r.wall_day < target:
            breaches.append({"indicator_id": f"ILST.{s}.{lay}.survival_horizon", "value": r.wall_day, "threshold": target,
                             "rule": f"survival horizon {r.wall_day} days < target {target} days ({lay}-action)"})
    # A buffer shortfall is a regulatory-minimum BREACH and CFP trigger on approved parameters;
    # on illustrative (DRAFT) parameters it is recorded as RED for assessment (Decision D-142).
    approved = cfg.parameters_approved()
    for row in buf["by_scenario"].itertuples(index=False):
        if row.surplus < 0:
            breaches.append({"indicator_id": f"ILST.{row.scenario}.buffer_surplus", "value": row.surplus, "threshold": 0.0,
                             "severity": "BREACH" if approved else "RED",
                             "rule": f"Reg YY buffer shortfall {row.surplus:,.1f} (need {row.need:,.1f} > buffer {row.buffer:,.1f}); "
                                     + ("regulatory minimum, CFP trigger (252.35(b)(1); 252.34(f)(2)(i)(C))" if approved
                                        else "ILST parameters illustrative: assess as a CFP trigger (252.34(f)(2)(i)(C); D-142)")})
    return IlstRunResult(str(uuid.uuid4()), as_of, buf["regime"], cfg, inp, runs, buf, rev, findings, breaches)


def log_run(res: IlstRunResult, audit: AuditLog, actor: str | None = None, reason: str | None = None) -> list[dict[str, Any]]:
    """Write the audit records of an ILST run: config registration / change, ENGINE_RUN, one THRESHOLD_BREACH per breach."""
    out = []
    for ref in res.cfg.refs():
        r = audit.register_file(ref["path"], f"ilst_{ref['kind']}", ref["version"], actor, reason)
        if r is not None:
            out.append(r)
    frames = res.frames()
    hl = res.headline()
    out.append(audit.record_engine_run(
        "ilst", res.as_of, res.inputs.snapshot_hash, {**{f"{r['kind']}:{Path(r['path']).name}": r["sha256"] for r in res.cfg.refs()}, "ilst_config": res.cfg.config_hash()},
        hash_frames(frames), run_id=res.run_id, assumptions_version=res.cfg.settings.version, firm_category_config=res.inputs.firm.summary(),
        actor=actor, details={"regime": res.regime, "headline": hl.to_dict("records"), "binding_scenario": res.buffer["binding_scenario"],
                              "buffer_surplus": res.buffer["surplus"], "reverse_stress": res.reverse is not None, "n_breaches": len(res.breaches)}))
    for b in res.breaches:
        out.append(audit.record_breach(b["indicator_id"], b["value"], b["threshold"], b["rule"], res.as_of, res.run_id, b.get("severity", "BREACH")))
    return out
