"""Hold the governance registers (step 4): model inventory, risk issue register (incl. the open internal findings) and interim compensating controls.

Plain-English summary:
    The registers are tables of governance facts (which components are
    models, which issues are open, which interim controls apply). They are
    kept here, in one place, and written out to ``docs/`` and the workbook,
    so the wording is identical everywhere. FND = internal finding (an issue
    the firm identified itself; MRA and MRIA are examiner terms and are not
    used for it, Decision D-155); IC = interim (compensating) control.

How it fits:
    Read by the validation report, the workbook tables and the ``registers``
    output; ``write_csvs`` produces the CSV copies in ``docs/``.

Background: model inventory, risk issue register (incl. the open internal findings) and interim
compensating controls - one source for docs/model_inventory.{md,csv}, docs/findings_and_limitations.{md,csv} (D-188), the
validation report and the workbook tables, so the statements are worded identically everywhere.

Regulatory statements are limited to what spec 04 (A.2.1 SR 10-6, A.4.1 SR 26-2) records; anything else is
marked UNVERIFIED. Owners and dates are PLACEHOLDERS for the firm to fill in. The validator and the
independent 252.34(d) reviewer are named as roles only (owner decision 3a of 2026-12-16, Decision D-174):
Model Risk Management (second line) validates and Internal Audit (third line) reviews; no person is named."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..forecast.band_calibration import INTERIM_CONTROL_LABEL

#: Required AI scope caveat (owner's wording requirement) - used verbatim in the docs and the validation report.
AI_SCOPE_CAVEAT = (
    "Footnote 3 of SR 26-2 carves generative AI and agentic AI out of its scope (the guidance applies to \"traditional statistical and "
    "quantitative models and non-generative, non-agentic AI models\"; spec 04 A.4.1). The AI explanation layer (liquidity_ews.explain) is "
    "therefore governed under the firm's internal AI / end-user-computing (EUC) risk controls rather than SR 26-2. Controls implemented here: "
    "(1) no write path - the drafter receives a JSON string and returns text that is stored only in an explanation text field; no code path "
    "leads from a draft to any number, status, threshold or assumption; (2) automated C3 checks on every draft (numbers match the payload "
    "within rounding, status words equal the stored status, only listed drivers are named, mandatory label, no CFP / approval "
    "recommendation); (3) human approval of every output - each draft is labeled \"AI-drafted; not reviewed\" until a reviewer acknowledges "
    "or edits it, and RED / BREACH items also need 2nd-line approval; (4) logging - model id, prompt template version, payload hash, output "
    "hash and check results go to the hash-chained audit log; (5) template fallback - a failed draft is marked \"explanation unavailable\" "
    "and the deterministic template / manual path is used; (6) input minimization - an allow-listed payload with no record-level or "
    "counterparty-level data."
)

# Internal finding FND-01 (formerly "MRI-01"; renamed by Decision D-155 because MRA and MRIA
# are examiner terms, not labels for an issue the firm raised itself).
FINDING_ID = "FND-01"
FINDING_TYPE = "Internal finding"
FINDING_TITLE = "Shared 1LoD / 2LoD code base"
FINDING_TEXT = ("The validation module (2nd line) and the first-line engines share one repository, one code base and one author; this "
                "requires structural separation before production sign-off.")

# Internal finding FND-02: reporting-entity scope (counsel register Q-001, owner option 1,
# Decision D-156). A standing finding: it stays OPEN until the reporting-entity dimension
# (Q-001 option 3) is built.
ENTITY_FINDING_ID = "FND-02"
ENTITY_FINDING_TITLE = "Consolidated-only dataset: subsidiary HQLA / ASF limits assumed non-binding; not a filing"
ENTITY_FINDING_TEXT = (
    "Policy position (D-156): HQLA and ASF that a consolidated subsidiary holds above its own needs are treated as nil unless "
    "transferability to the top-tier entity is evidenced. The engine cannot apply this yet, because the data has one consolidated "
    "reporting entity and no subsidiary net cash outflows or RSF, so the consolidated LCR and NSFR assume that the HQLA limit of "
    "12 CFR 249.22(b)(3) and the ASF limit of 249.109(a) do not bind; the foreign-subsidiary HQLA limit of 249.22(b)(4) is not applied "
    "either (2LOD audit finding F-A-09, open). The FR 2052a dataset is an internal early-warning dataset, not a filing: no parent-only "
    "or material-entity submission is produced.")

INTERIM_CONTROL_ID = "IC-01"
INTERIM_CONTROL_TEXT = (f"Deposit-baseline band widening (forecast.yaml baseline.band_inflation = 1.25, parameterization BL-2026.12-v2-conservative): "
                        f"{INTERIM_CONTROL_LABEL}.")

# Interim control IC-02: the deposit-baseline use limit (counsel register Q-067, owner option 3,
# Decision D-158), a limit on model use while the backtest fails, beside the IC-01 band widening.
USE_LIMIT_CONTROL_ID = "IC-02"
USE_LIMIT_CONTROL_TEXT = ("Deposit-baseline use limit (config/thresholds.yaml settings.baseline_use_limit, user setting, default enabled, cap AMBER): "
                          "a status driven only by the baseline band rules of EWI-09 / EWI-11 is capped and excluded from CFP-trigger logic while "
                          "the Kupiec backtest rejects; raw and capped statuses are both shown and logged (USE_LIMIT_APPLIED).")

OWNER = "[owner - to be assigned]"
# Owner decision 3a of 2026-12-16 (docs/counsel/open_list_decisions_2026-12-16.md, Decision D-174):
# roles only, no people. Model Risk Management validates (second line); Internal Audit is the
# independent reviewer named by 252.34(d) (third line). Naming the roles does not close FND-01:
# the separation work in its remediation plan is still to be done.
VALIDATOR = "Model Risk Management (second line)"
REVIEWER_252_34D = "Internal Audit (third line)"

SR26_MODEL = "Meets the SR 26-2 model definition (Sec. II: complex quantitative method applying statistical / economic / financial theories)"
SR26_EXCL = ("Deterministic rule-based calculation - excluded from the SR 26-2 model definition (Sec. II exclusion: deterministic rule-based "
             "processes and software with no underlying statistical, economic or financial theory); still subject to reconciliation, change "
             "control and independent review (252.35(a)(7)(iii); SR 10-6 para 41-42)")
SR26_GENAI = "Out of SR 26-2 scope: generative / agentic AI (footnote 3) - governed under internal AI / EUC controls"
SR26_TOOL = "Not a model (tool / control / orchestration); internal controls apply"

INVENTORY_COLUMNS = ["inventory_id", "component", "module", "classification", "sr26_2_mapping", "sr10_6_anchor", "owner", "validator", "status",
                     "limitations", "compensating_controls", "linked_issues"]

INVENTORY: list[dict[str, str]] = [
    {"inventory_id": "MI-01", "component": "LCR calculation engine (12 CFR 249 Subparts C-D)", "module": "liquidity_ews.lcr", "classification": "deterministic calculation",
     "sr26_2_mapping": SR26_EXCL, "sr10_6_anchor": "para 12 (liquid asset coverage ratios, target unencumbered liquid asset reserves); para 41-42 (internal controls, independent review)",
     "status": "IN USE (prototype, synthetic data)", "limitations": "Reported S.L.6 comparison not possible (not generated); App VI/VIII judgments in decisions.md",
     "compensating_controls": "Reconciliation control ($0.01, blocks publication); lineage trace; unit tests with hand-computed values", "linked_issues": "ISS-08; " + ENTITY_FINDING_ID},
    {"inventory_id": "MI-02", "component": "NSFR calculation engine (12 CFR 249 Subparts K-L)", "module": "liquidity_ews.nsfr", "classification": "deterministic calculation",
     "sr26_2_mapping": SR26_EXCL, "sr10_6_anchor": "para 12 (funding concentrations, unstable-liability measures); para 41-42", "status": "IN USE (prototype, synthetic data)",
     "limitations": "Reported S.L.10 comparison not possible (not generated)", "compensating_controls": "Reconciliation control; lineage trace; unit tests", "linked_issues": "ISS-08; " + ENTITY_FINDING_ID},
    {"inventory_id": "MI-03", "component": "wSTWF engine (FR Y-15) and category determination", "module": "liquidity_ews.stwf", "classification": "deterministic calculation",
     "sr26_2_mapping": SR26_EXCL, "sr10_6_anchor": "para 25-28 (funding diversification)", "status": "IN USE (prototype)", "limitations": "Daily proxy of a quarterly average",
     "compensating_controls": "EWI-14 monitors the proxy against the next category threshold", "linked_issues": ""},
    {"inventory_id": "MI-04", "component": "Mapping-rule evaluator and contractual cash-flow ladder", "module": "liquidity_ews.rules; liquidity_ews.forecast.ladder",
     "classification": "deterministic calculation", "sr26_2_mapping": SR26_EXCL, "sr10_6_anchor": "para 12 (cash-flow projections, mismatches / gaps); para 15 (time buckets)",
     "status": "IN USE (prototype)", "limitations": "Range buckets spread evenly (convention)", "compensating_controls": "Ladder-vs-table reconciliation; rule tests", "linked_issues": ""},
    {"inventory_id": "MI-05", "component": "Behavioral run-off assumptions and roll-forward projection (BAU, REG_STRESS)", "module": "liquidity_ews.forecast.projection / assumptions",
     "classification": "model", "sr26_2_mapping": SR26_MODEL,
     "sr10_6_anchor": "para 15 (behavioral assumptions, e.g. for retail and brokered deposits, reasonable, documented and periodically approved); para 12 (cash-flow projections)",
     "status": "IN USE - illustrative, uncalibrated", "limitations": "Run-off rates are assumptions, not estimated from deposit outflow history; BAU roll-forward is flat by construction (D-75)",
     "compensating_controls": "Assumption files hashed and change-logged (ASSUMPTION_CHANGE); sensitivity analysis in the validation report", "linked_issues": "ISS-03; ISS-04"},
    {"inventory_id": "MI-06", "component": "Deposit baseline forecast (median + EWMA drift, empirical bands)", "module": "liquidity_ews.forecast.baseline / band_calibration",
     "classification": "model", "sr26_2_mapping": SR26_MODEL,
     "sr10_6_anchor": "para 15 (behavioral deposit assumptions documented and periodically approved); para 35 (early-warning indicators)",
     "status": "IN USE with interim compensating control IC-01", "limitations": "Bands fitted in-sample on synthetic history; Kupiec still rejects at 1/5/20 days, now in the conservative direction (too few exceedances)",
     "compensating_controls": f"{INTERIM_CONTROL_ID}: {INTERIM_CONTROL_TEXT} {USE_LIMIT_CONTROL_ID}: {USE_LIMIT_CONTROL_TEXT}", "linked_issues": "ISS-04"},
    {"inventory_id": "MI-07", "component": "ILST behavioral shock modules, monetization and management actions (Reg YY 252.35)", "module": "liquidity_ews.ilst",
     "classification": "model", "sr26_2_mapping": SR26_MODEL,
     "sr10_6_anchor": "para 12 (target amounts of unencumbered liquid asset reserves); para 17 (horizons intraday to beyond one year); stress-testing paragraphs of SR 10-6 not recorded in spec 04 - UNVERIFIED",
     "status": "IN USE - illustrative, uncalibrated", "limitations": "No empirical calibration or outcomes analysis possible (no observed stress outflows)",
     "compensating_controls": "Illustrative label on every output; reverse stress; sensitivities; CRO approval required before use (252.35(a)(7)(ii)) - not yet obtained",
     "linked_issues": "ISS-02; ISS-03"},
    {"inventory_id": "MI-08", "component": "Reg YY liquidity buffer requirement and surplus", "module": "liquidity_ews.ilst.buffer", "classification": "model", "sr26_2_mapping": SR26_MODEL,
     "sr10_6_anchor": "para 12 (target amounts of unencumbered liquid asset reserves)", "status": "IN USE - illustrative",
     "limitations": "Inherits ILST assumptions; one sensitivity (deposit run-off +10%) removes 90% of the surplus", "compensating_controls": "EWI-07 / EWI-20 monitor buffer coverage and survival daily",
     "linked_issues": "ISS-02; ISS-03"},
    {"inventory_id": "MI-09", "component": "Early-warning indicators, thresholds and status logic", "module": "liquidity_ews.ews", "classification": "deterministic calculation",
     "sr26_2_mapping": SR26_EXCL + "; the threshold values are judgments (illustrative, uncalibrated) needing approval",
     "sr10_6_anchor": "para 35 (early-warning indicators and event triggers; CFP stages); para 20 (reports include early-warning indicators)",
     "status": "IN USE - thresholds ILLUSTRATIVE - UNCALIBRATED", "limitations": "Thresholds fitted to the synthetic BAU distribution (D-103); market indicators manual input only",
     "compensating_controls": "Threshold set versioned and hashed; BREACH state hard-wired for LCR / NSFR < 100%; 2nd-line approval of all reds", "linked_issues": "ISS-09"},
    {"inventory_id": "MI-10", "component": "Driver attribution", "module": "liquidity_ews.ews.attribution", "classification": "deterministic calculation", "sr26_2_mapping": SR26_EXCL,
     "sr10_6_anchor": "para 20 (reporting of key assumptions and indicators)", "status": "IN USE", "limitations": "First-order ratio decomposition with explicit residual",
     "compensating_controls": "Attribution gate in the daily run (contributions + residual = change)", "linked_issues": ""},
    {"inventory_id": "MI-11", "component": "Reconciliation, audit log, lineage, overrides", "module": "liquidity_ews.controls", "classification": "tool (control)", "sr26_2_mapping": SR26_TOOL,
     "sr10_6_anchor": "para 41-42 (procedures, approval processes, reconciliations, reviews)", "status": "IN USE", "limitations": "Audit log tamper-evident, not tamper-proof (D-90)",
     "compensating_controls": "verify_chain; head anchor", "linked_issues": "ISS-05"},
    {"inventory_id": "MI-12", "component": "Reviewer workflow and sign-off log", "module": "liquidity_ews.review", "classification": "tool (control)", "sr26_2_mapping": SR26_TOOL,
     "sr10_6_anchor": "para 35 (communication and escalation as stress intensifies); para 41-42", "status": "IN USE (prototype)",
     "limitations": "Identities self-declared from config/review.yaml; no entitlement system", "compensating_controls": "Separation of duties checks (reviewer != approver; role checks)",
     "linked_issues": "ISS-06"},
    {"inventory_id": "MI-13", "component": "AI explanation layer (LLM drafter, optional) and template drafter", "module": "liquidity_ews.explain", "classification": "tool (generative AI / EUC)",
     "sr26_2_mapping": SR26_GENAI, "sr10_6_anchor": "-", "status": "IN USE - template drafter default; Anthropic drafter optional, not exercised here (no SDK / API key)",
     "limitations": "Draft quality depends on the model; template drafter is formulaic", "compensating_controls": AI_SCOPE_CAVEAT, "linked_issues": "ISS-10"},
    {"inventory_id": "MI-14", "component": "Daily-run orchestration, CLI, report tables", "module": "liquidity_ews.daily; cli; report_tables", "classification": "tool", "sr26_2_mapping": SR26_TOOL,
     "sr10_6_anchor": "para 13 (reporting frequency)", "status": "IN USE", "limitations": "No scheduler", "compensating_controls": "Gates stop the run; gate report logged", "linked_issues": ""},
    {"inventory_id": "MI-15", "component": "Model validation module (2LoD challenge)", "module": "liquidity_ews.validation", "classification": "tool (validation)", "sr26_2_mapping": SR26_TOOL,
     "sr10_6_anchor": "para 42 (independent party regularly reviews)", "status": "IN USE - NOT INDEPENDENT", "limitations": FINDING_TEXT,
     "compensating_controls": "Separate Decimal re-aggregation path; reads no first-line outputs", "linked_issues": FINDING_ID},
    {"inventory_id": "MI-16", "component": "Synthetic data generator", "module": "liquidity_ews.synth", "classification": "tool", "sr26_2_mapping": SR26_TOOL, "sr10_6_anchor": "-",
     "status": "TEST ONLY", "limitations": "All evidence is synthetic", "compensating_controls": "-", "linked_issues": "ISS-08"},
]
for _r in INVENTORY:
    _r.setdefault("owner", OWNER)
    _r.setdefault("validator", VALIDATOR if _r["classification"] == "model" else "-")

ISSUE_COLUMNS = ["issue_id", "category", "closes_when", "type", "severity", "title", "description", "source", "status", "owner", "remediation_plan", "target_date", "compensating_controls",
                 "linked_inventory"]

ISSUES: list[dict[str, str]] = [
    {"issue_id": FINDING_ID, "type": FINDING_TYPE, "severity": "HIGH", "title": FINDING_TITLE, "description": FINDING_TEXT,
     "source": "Validation finding F-INDEP / limitation V-LIM-01; owner requirement (step 4)", "status": "OPEN",
     "remediation_plan": ("0) Organizational step for the firm (counsel register Q-067, D-158): roles named by the owner on 2026-12-16 (D-174): "
                          f"validator = {VALIDATOR}, independent 252.34(d) reviewer = {REVIEWER_252_34D}, both outside the development line "
                          "and the funding-execution functions; no people are named yet; still to do: name the people and document the review "
                          "scope under 252.34(d)(2); "
                          "1) Move the validation module to a separate repository owned by Model Risk / 2nd line with its own access rights; "
                          "2) independent re-implementation of the benchmark and backtest code by a validator who did not write the engines; "
                          "3) independent code and design review of the first-line engines; 4) close only on 2nd-line evidence."),
     "target_date": "before production sign-off (placeholder: 2027-03-31)", "compensating_controls": "Validation uses a separate Decimal re-aggregation path and reads no first-line outputs (partial mitigation only)",
     "linked_inventory": "MI-15"},
    {"issue_id": ENTITY_FINDING_ID, "type": FINDING_TYPE, "severity": "HIGH", "title": ENTITY_FINDING_TITLE, "description": ENTITY_FINDING_TEXT,
     "source": "Counsel register Q-001 (CHANGE, materiality High; audit finding F-A-09 open); owner decision option 1 (D-156)", "status": "OPEN (standing)",
     "remediation_plan": ("Planned later step (Q-001 option 3): add a reporting-entity dimension (consolidated, parent-only, each material entity), "
                          "subsidiary net cash outflows and RSF for every consolidated subsidiary holding HQLA or ASF (incl. foreign subsidiaries "
                          "for 249.22(b)(4) and 249.109(a)), and derive S.L.1 / S.L.2 / S.L.7 / S.L.8; the firm confirms the material-entity "
                          "list, each bank subsidiary's charter and the transferability evidence."),
     "target_date": "placeholder: after the reporting-entity dimension is built (Q-001 option 3)",
     "compensating_controls": "Policy position recorded (D-156); the finding is shown in the issues log, the validation report and the report tables",
     "linked_inventory": "MI-01; MI-02"},
    {"issue_id": "ISS-02", "type": "Validation finding", "severity": "HIGH", "title": "ILST parameters uncalibrated",
     "description": "ILST shock parameters, haircuts, daily caps and action capacities are illustrative and uncalibrated (F-ILST-CAL). Why this is still open: calibration needs the bank's own history of behavior under stress (deposit outflows by segment, realized haircuts and sale capacity). This dataset is synthetic, and fitting the parameters to it would only reproduce the generator's own assumptions. The engine is ready: every parameter is a setting in config/ilst/*.yaml, so calibrated values replace the placeholders without code changes, followed by CRO approval under 252.35(a)(7)(ii) (D-80, D-182). "
                    "The method has been shown working end to end on the synthetic history (a demonstration calibration of the deposit run-off curves, "
                    "D-185); it is waiting for real data.", "source": "F-ILST-CAL",
     "status": "OPEN", "remediation_plan": "Calibrate to firm data and approved stress scenarios; CRO approval (252.35(a)(7)(ii)); re-validate.", "target_date": "placeholder: 2027-06-30",
     "compensating_controls": "Illustrative label on every ILST output; not used for buffer decisions", "linked_inventory": "MI-07; MI-08"},
    {"issue_id": "ISS-03", "type": "Validation finding", "severity": "HIGH", "title": "Buffer sensitivity to deposit run-off",
     "description": "A +10% deposit run-off sensitivity turns the binding Reg YY buffer surplus into a shortfall and takes the LCR and the NSFR below 100% (validation of 2026-12-10: surplus 3,995 to -9 USD mn, LCR 96.4%, NSFR 99.4%; F-SENS-BUFFER-FLIP, F-SENS-LCR-100, F-SENS-NSFR-100). "
                    "Why this is still open: there are two ways to fix it. We can gain confidence in the deposit run-off rates by testing them "
                    "against the bank's real deposit history, or we can hold more liquid assets than the minimum so there is room to spare. "
                    "Holding more is a business decision for Treasury and ALCO (the asset-liability committee) (D-183).",
     "source": "F-SENS-BUFFER-FLIP; F-SENS-LCR-100; F-SENS-NSFR-100", "status": "OPEN",
     "remediation_plan": "Calibrate run-off assumptions on actual deposit outflow data; set buffer management target with headroom; add the sensitivity to the monthly pack.",
     "target_date": "placeholder: 2027-06-30", "compensating_controls": "EWI-07 / EWI-20 daily monitoring of buffer coverage and survival", "linked_inventory": "MI-05; MI-07; MI-08"},
    {"issue_id": "ISS-04", "type": "Validation finding", "severity": "MEDIUM", "title": "Deposit baseline bands too narrow (pre-stress coverage below target)",
     "description": "Step-3 backtest: pre-stress 5-95% band coverage 84-88% vs 90% target; Kupiec lower-tail test rejects (F-OA-pre-stress).",
     "source": "F-OA-pre-stress; F-OA-all", "status": "OPEN - interim compensating control in place",
     "remediation_plan": "Empirical backtesting against actual deposit outflow data; re-estimate quantiles / window; remove the inflation multiplier when outcomes support it.",
     "target_date": "placeholder: 2027-03-31", "compensating_controls": f"{INTERIM_CONTROL_ID}: {INTERIM_CONTROL_TEXT} {USE_LIMIT_CONTROL_ID}: {USE_LIMIT_CONTROL_TEXT}", "linked_inventory": "MI-06"},
    {"issue_id": "ISS-05", "type": "Validation finding / control gap", "severity": "MEDIUM", "title": "Audit log tamper-evident, not tamper-proof",
     "description": "A user able to rewrite the whole log file and the head anchor together is not detected (D-90).", "source": "D-90; control matrix gap 4",
     "status": "OPEN", "remediation_plan": "WORM storage or database without UPDATE / DELETE grants; publish the head hash outside the system daily.",
     "target_date": "placeholder: before production", "compensating_controls": "verify_chain on every run; head hash shown in the report tables (run_info.audit_head)", "linked_inventory": "MI-11"},
    {"issue_id": "ISS-06", "type": "Control gap", "severity": "MEDIUM", "title": "Self-declared identities",
     "description": "Actors, reviewers and approvers are self-declared strings (config/review.yaml placeholders); maker-checker is enforced only as reviewer != approver plus role lookup.",
     "source": "Control matrix gap 1", "status": "OPEN", "remediation_plan": "Integrate the firm identity provider and entitlement reports (B.3.7 C4).",
     "target_date": "placeholder: before production", "compensating_controls": "Role checks and separation-of-duties checks in liquidity_ews.review", "linked_inventory": "MI-12"},
    {"issue_id": "ISS-07", "type": "Limitation", "severity": "LOW", "title": "Deposit baseline stress-window misses",
     "description": "Stress-window coverage 52-88% even after widening (F-OA-stress-window): expected for a BAU baseline; it is the EWS signal.",
     "source": "F-OA-stress-window", "status": "ACCEPTED (by design)", "remediation_plan": "Do not use the bands as stress estimates; documented in methodology.",
     "target_date": "-", "compensating_controls": "EWI-09 / EWI-11 baseline-band rules flag the misses", "linked_inventory": "MI-06"},
    {"issue_id": "ISS-08", "type": "Limitation", "severity": "LOW", "title": "All evidence on synthetic data; no reported-ratio comparison",
     "description": "Outcomes and stability results describe the generator; S.L.6 / S.L.10 reported-ratio comparisons not possible (F-SYNTH).", "source": "F-SYNTH",
     "status": "OPEN", "remediation_plan": "Re-run validation and threshold calibration on firm data.", "target_date": "placeholder: production onboarding",
     "compensating_controls": "-", "linked_inventory": "MI-01; MI-02; MI-16"},
    {"issue_id": "ISS-09", "type": "Limitation", "severity": "MEDIUM", "title": "EWS thresholds illustrative and uncalibrated",
     "description": "Thresholds are catalog placeholders, some tuned to the synthetic BAU distribution (D-103); not approved risk tolerances (252.34(a)(1)(i)).",
     "source": "step 4 (D-103)", "status": "OPEN", "remediation_plan": "Calibrate to the firm's risk tolerance; ALCO / risk committee approval; annual recalibration (B.3.7 C9).",
     "target_date": "placeholder: 2027-03-31", "compensating_controls": "Threshold set versioned and hashed; calibration label on every output", "linked_inventory": "MI-09"},
    {"issue_id": "ISS-10", "type": "Limitation", "severity": "LOW", "title": "LLM drafter not exercised in this environment",
     "description": "The Anthropic API drafter was tested only with a stub client (no SDK / API key here); live output quality and C3 pass rates are unknown.",
     "source": "step 4", "status": "OPEN", "remediation_plan": "Pilot on the approved endpoint with C3 monitoring before enabling; template drafter remains the default.",
     "target_date": "placeholder", "compensating_controls": AI_SCOPE_CAVEAT, "linked_inventory": "MI-13"},
    # Owner decision 4c of 2026-12-16 (Decision D-174): the Controller owns the open accounting
    # confirmation of D-152 refinement (2); the engine is unchanged.
    {"issue_id": "ISS-11", "type": "Open confirmation", "severity": "LOW", "title": "Excess cash variation margin provided: accounting confirmation",
     "description": ("Counsel's premise that excess cash variation margin posted is carried as a receivable from the counterparty (then 15% or 50% RSF) "
                     "is tagged UNVERIFIED in the register (Q-052 refinement (2), D-152). Until it is confirmed, cash (A-0-Q) stays at the level 1 "
                     "factor of 0%. The engine's excess_vm_provided is 0 on 2026-12-10, so the open point has no effect on that date."),
     "source": "Counsel register Q-052 refinement (2); D-152; owner decision 4c (D-174)", "status": "OPEN", "owner": "Controller",
     "remediation_plan": "The Controller confirms the accounting of excess cash variation margin posted; if it is a receivable, apply counsel's factors under a new decision.",
     "target_date": "placeholder", "compensating_controls": "excess_vm_provided is reported every day in the NSFR derivatives table; 0 on 2026-12-10",
     "linked_inventory": "MI-02"},
    # Owner decision 3b of 2026-12-16 (Decision D-174): CB-1-Q stays non-exempt; the counsel
    # confirmation named in register Q-058 stays open.
    {"issue_id": "ISS-12", "type": "Open confirmation", "severity": "LOW", "title": "CB-1-Q treated as non-exempt in the buffer concentration tests",
     "description": ("CB-1-Q securities stay non-exempt in the 252.35(b)(3)(v) concentration tests pending counsel's confirmation (register Q-058 open item, "
                     "D-159). No CB-1-Q asset is held on 2026-12-10 (none in any FR 2052a snapshot of the history), so the choice has no effect today."),
     "source": "Counsel register Q-058 open item; D-159; owner decision 3b (D-174)", "status": "OPEN",
     "remediation_plan": "Ask liquidity counsel and the auditor to confirm the treatment; reopen the question at once if any CB-1-Q asset is acquired.",
     "target_date": "placeholder; at once if a CB-1-Q asset is acquired", "compensating_controls": "Standing info finding BUFFER_CB1Q_NON_EXEMPT on every ILST run",
     "linked_inventory": "MI-08"},
]
# Decision D-181 (Felix, 2026-12-17, "accurate for now"): he is the interim owner of these issues until
# roles are assigned. Status, target dates and every other field are unchanged. ISS-11 keeps its own owner
# (Controller, D-174). ISS-12 was added on 2026-12-17 at his request (D-182).
INTERIM_ISSUE_OWNER = "Felix Echavarria"
INTERIM_OWNED_ISSUES = ("FND-01", "FND-02", "ISS-02", "ISS-03", "ISS-04", "ISS-05", "ISS-06", "ISS-07", "ISS-08", "ISS-09", "ISS-10", "ISS-12")
for _r in ISSUES:
    _r.setdefault("owner", INTERIM_ISSUE_OWNER if _r["issue_id"] in INTERIM_OWNED_ISSUES else OWNER)

# Decision D-184 (Felix, 2026-12-17: "please add an explanation like this to all issues"): every issue says, in plain
# US English, why it is still open (ISS-07: why it is accepted). ISS-02 and ISS-03 carry theirs in the description
# above (D-182, D-183); the rest are added here so the wording sits in one place.
WHY_OPEN = {
    "FND-01": "Why this is still open: the checks that act as the independent reviewer were written by the same person, in the same code, as the "
              "calculations they check. They are real checks, but not independent ones. The roles are named (Model Risk Management validates, "
              "Internal Audit reviews, D-174), but no person outside the build has taken over that code and reviewed it yet. The bank has to make "
              "that appointment; no code change can close this.",
    "FND-02": "Why this is still open: the numbers are for the whole group as one, and they assume that liquid assets a subsidiary holds above "
              "its own needs can count for the group. In practice they often cannot be moved. The fix is to calculate each main legal entity "
              "separately, which is planned as a later step (Q-001 option 3; policy in D-156). Until then the assumption stays on record.",
    "ISS-04": "Why this is still open: the deposit forecast ranges were widened as a stopgap (interim control IC-01). To remove it we have to "
              "show the forecast works on the bank's real deposit history, and this data is synthetic. A test on a held-back part of the "
              "synthetic history also failed (D-173), so the stopgap stays.",
    "ISS-05": "Why this is still open: the audit log shows if anyone changes a record, but someone with full access could still replace the "
              "whole file unnoticed. Fixing that needs write-once storage, or a copy of the log's fingerprint kept outside the system each "
              "day. Those are choices for a production setup.",
    "ISS-06": "Why this is still open: reviewer and approver names are typed in, so the system trusts whoever says who they are. It does "
              "check that the reviewer and the approver are different people. Closing it needs the bank's own sign-in system, so each name "
              "is tied to a real login.",
    "ISS-07": "Why this is accepted: the deposit forecast is built for normal times, so it is expected to miss during a stress. That is what "
              "the stress test is for. The misses show the early-warning rules working, not a fault.",
    "ISS-08": "Why this is still open: every result is based on made-up data, so it shows how the tool works, not how a real bank behaves, "
              "and we cannot compare our ratios with ones a bank actually reported. Closing it means rerunning the validation and the "
              "thresholds on real data.",
    "ISS-09": "Why this is still open: the levels that turn an indicator amber or red are placeholders, some adjusted to suit the synthetic "
              "data. Real ones must match the bank's risk appetite, be approved by ALCO or the risk committee, and be reviewed each year.",
    "ISS-10": "Why this is still open: the option to have AI write the explanations has never been switched on. There is no API key here, "
              "and Felix decided to keep it off until the system is live (D-180). Before use it should run alongside the template for a "
              "trial period, with every draft checked.",
    "ISS-11": "Why this is still open: we have not yet confirmed how the bank books extra cash margin it posts on derivatives. If it is "
              "booked as money the counterparty owes back, it needs more stable funding than cash does. The Controller has to confirm the "
              "booking. Today the bank has posted no extra margin, so nothing changes until it does.",
    "ISS-12": "Why this is still open: the buffer concentration test treats CB-1-Q securities as not exempt, which is the cautious choice. "
              "Whether they should be exempt is a legal reading that counsel has not confirmed. The bank holds none today. Once counsel "
              "confirms, the setting is kept or changed and the reason recorded.",
}
for _r in ISSUES:
    if _r["issue_id"] in WHY_OPEN:
        _r["description"] = f'{_r["description"]} {WHY_OPEN[_r["issue_id"]]}'


# Decision D-188 (Felix, 2026-12-18: "I agree with all three suggestions and I would like you label these 13
# items according to your split"): most items are not defects in the build but cautions that the model runs on
# synthetic data before go-live. Each item now carries a category (what kind of item it is and so what closes
# it) and a closes_when line, placed first so the register reads as a work list. The "type" column is kept: it
# says who raised the item (internal finding, validation finding, control gap). Severity is unchanged on
# purpose: it describes the impact if the bank went live as it stands.
CAT_SYNTHETIC = "Pre-production limitation (synthetic data)"
CAT_MIXED = "Pre-production limitation, action needed"
CAT_GAP = "Build or governance gap"
CAT_CONFIRM = "Open confirmation"
CAT_ACCEPTED = "Accepted limitation"
CATEGORY_ORDER = (CAT_GAP, CAT_MIXED, CAT_CONFIRM, CAT_SYNTHETIC, CAT_ACCEPTED)
CLOSES_WHEN = {
    CAT_SYNTHETIC: "At go-live: real bank data loaded and the approvals obtained. Not a defect in the build.",
    CAT_MIXED: "Partly at go-live (real data), partly by a decision that can be taken now; see why it is still open.",
    CAT_GAP: "Work on the build or its governance before production; real data alone does not close it.",
    CAT_CONFIRM: "When the named party confirms the treatment; no effect on today's figures.",
    CAT_ACCEPTED: "Nothing to close: accepted by design.",
}
CATEGORY = {
    "FND-01": CAT_GAP, "ISS-05": CAT_GAP, "ISS-06": CAT_GAP,
    "ISS-03": CAT_MIXED, "ISS-04": CAT_MIXED,
    "FND-02": CAT_SYNTHETIC, "ISS-02": CAT_SYNTHETIC, "ISS-08": CAT_SYNTHETIC, "ISS-09": CAT_SYNTHETIC, "ISS-10": CAT_SYNTHETIC,
    "ISS-11": CAT_CONFIRM, "ISS-12": CAT_CONFIRM,
    "ISS-07": CAT_ACCEPTED,
}
for _r in ISSUES:
    # Reading tip: ``d[key]`` (not ``d.get(key)``) on purpose, so an issue added later without a
    # category stops the import with a KeyError instead of slipping through unlabeled.
    _r["category"] = CATEGORY[_r["issue_id"]]
    _r["closes_when"] = CLOSES_WHEN[_r["category"]]


INTERIM_CONTROLS = pd.DataFrame([{
    "control_id": INTERIM_CONTROL_ID, "label": INTERIM_CONTROL_LABEL, "description": INTERIM_CONTROL_TEXT, "linked_issue": "ISS-04", "linked_inventory": "MI-06",
    "parameter": "baseline.band_inflation = 1.25 (extreme_q 0.01)", "evidence": "results/backtest/band_comparison.csv; audit ASSUMPTION_CHANGE (control_id IC-01) and reviewer sign-off: both to be recorded (D-129)",
    "sr26_2_basis": "SR 26-2: where a model is used before validation is complete, \"placing limits on model use or more closely monitoring its performance\" (spec 04 A.4.1)",
    "exit_criterion": "empirical backtesting against actual deposit outflow data", "status": "IN FORCE (interim)"}, {
    "control_id": USE_LIMIT_CONTROL_ID, "label": "limit on model use pending a passing backtest on actual deposit outflow data", "description": USE_LIMIT_CONTROL_TEXT,
    "linked_issue": "ISS-04", "linked_inventory": "MI-06", "parameter": "thresholds.yaml settings.baseline_use_limit (enabled true, cap AMBER, corroboration off)",
    "evidence": "results/ews/ews_status.csv (status_raw beside status); audit USE_LIMIT_APPLIED records; docs/evidence/use_limit_status_changes.csv",
    "sr26_2_basis": "SR 26-2: where a model is used before validation is complete, \"placing limits on model use or more closely monitoring its performance\" (spec 04 A.4.1); counsel register Q-067",
    "exit_criterion": "baseline-recalibrate on actual deposit data says MAY BE LIFTED, and a human LIFT decision is recorded (MODEL_USE_DECISION)",
    "status": "IN FORCE (interim)"}])


def inventory() -> pd.DataFrame:
    """The model inventory as a table (``docs/model_inventory.*``)."""
    return pd.DataFrame(INVENTORY, columns=INVENTORY_COLUMNS)


def issues() -> pd.DataFrame:
    """The findings and limitations register as a table (``docs/findings_and_limitations.*``, D-188)."""
    return pd.DataFrame(ISSUES, columns=ISSUE_COLUMNS)


def write_csvs(docs_dir: str | Path) -> list[Path]:
    """Write the register CSVs into ``docs_dir``; returns the paths written."""
    d = Path(docs_dir)
    out = []
    for name, df in (("model_inventory.csv", inventory()), ("findings_and_limitations.csv", issues()), ("interim_controls.csv", INTERIM_CONTROLS)):
        p = d / name
        df.to_csv(p, index=False)
        out.append(p)
    return out
