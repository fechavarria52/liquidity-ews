"""Model Validation Summary Report (2LoD independent challenge).

Plain-English summary:
    ``run_validation`` executes the whole validation suite against one as-of date:
    sensitivities, benchmark / challenger checks, outcomes analysis (backtest) and
    stability checks. It grades every failure into a finding (HIGH / MEDIUM / LOW /
    INFO), lists the component inventory (what is a model, what is a deterministic
    calculation, what is a tool) and pulls the limitations from docs/decisions.md.
    It returns one structured dict (a set of named entries; the step-4 workbook
    reads it). ``write_report`` writes it as Markdown, CSV and JSON files under
    ``data/reports/validation/<date>/``.

    Independence: the validation does not read first-line result files. It re-runs
    the engines through their public API with its own perturbations, re-aggregates
    from the raw snapshot CSVs (:mod:`liquidity_ews.controls.reconciliation`, a
    separate Decimal code path) and recomputes the backtest. It shares the code base
    with the first line, which is a stated limitation (V-LIM-01): a validator in a
    real firm would also review the code itself.

    It does not sign anything off: the sign-off block is left blank for a human
    validator.

Regulatory basis:
    Grading and component classification follow Decision D-97 (the project's reading
    of the SR 26-2 model definition, spec 04 A.4.1). Illustrative ILST parameters are
    finding F-ILST-CAL per Decision D-80. Cites attached to findings: 12 CFR
    252.35(b) (Reg YY liquidity buffer), §249.10 (LCR minimum), §249.100 (NSFR
    minimum).

How it fits:
    Uses :mod:`.sensitivity`, :mod:`.checks` and :mod:`.limitations`; the registers in
    :mod:`liquidity_ews.controls.registers` supply the internal findings (FND-01 and on,
    issues the firm raised itself; Decision D-155) and the interim control text. The CLI command ``validate-model`` and the workbook builder
    call it.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews validate-model --date 2026-12-10``
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pandas as pd

from .. import history, storage
from ..config import FirmConfig
from ..controls.audit import code_version
from ..ilst import schema
from ..ilst.inputs import build_inputs, payment_services_exclusions
from ..controls import registers as REG
from . import checks as C, limitations as LIM, sensitivity as S

# The stated tolerance of each check family, printed in the report. These are
# validation tolerances set in this code (not supervisory parameters). The backtest
# bounds [0.80, 0.98] repeat config/forecast.yaml backtest.coverage_escalate_below /
# coverage_escalate_above as text; the checks themselves read the YAML values.
TOLERANCES = {
    "reconciliation": "every check <= $0.01 (USD, absolute)",
    "projection_day0": "relative difference <= 1e-9",
    "ilst_identity": "<= 1e-6 USD mn",
    "reverse_stress": "breaking point bracketed within +/-0.1% of the multiplier",
    "sensitivity_direction": "adverse shock never improves LCR / NSFR / survival / surplus; favorable never worsens",
    "backtest": "band coverage in [0.80, 0.98] and Kupiec p >= 0.05",
    "stability": "LCR / NSFR pre-stress step change <= 10pp; ILST surplus relative step change <= 50%; deterministic; 1% shock < 1pp",
}

# Component inventory: each piece of the tool, and whether it is a "model" (uses
# estimated or assumed behavior), a "deterministic calculation" (a fixed formula on
# reported data) or a "tool". The classification is the project's reading of the
# SR 26-2 model definition (Decision D-97).
INVENTORY = [
    # component, module, classification, rationale
    ("ILST behavioral shock modules (deposit decay, wholesale rollover, inflow rollover, facility drawdown, collateral triggers)", "liquidity_ews.ilst.modules",
     "model", "quantitative estimates of behavior under stress from assumed parameters; outputs drive the Reg YY buffer"),
    ("ILST HQLA monetization and management-action funding", "liquidity_ews.ilst.funding / engine", "model", "assumed haircuts, daily caps, capacities and timing"),
    ("ILST reverse-stress solver", "liquidity_ews.ilst.reverse", "model", "search over the model's multiplier; inherits the model's assumptions"),
    ("Reg YY liquidity buffer requirement", "liquidity_ews.ilst.buffer", "model", "arithmetic on model outputs (need) plus haircut assumptions"),
    ("Behavioral assumptions / roll-forward projection (BAU, REG_STRESS)", "liquidity_ews.forecast.projection / assumptions", "model", "assumption-driven projection of balances and ratios"),
    ("Deposit baseline forecast (median + EWMA drift, empirical bands)", "liquidity_ews.forecast.baseline", "model", "statistical forecast with estimated parameters; backtested"),
    ("LCR engine (12 CFR 249 Subparts C-D)", "liquidity_ews.lcr", "deterministic calculation", "regulatory formula on reported data; no estimation"),
    ("NSFR engine (12 CFR 249 Subparts K-L)", "liquidity_ews.nsfr", "deterministic calculation", "regulatory formula; App VIII divergences are switches"),
    ("wSTWF engine (FR Y-15)", "liquidity_ews.stwf", "deterministic calculation", "regulatory weights"),
    ("Mapping-rule evaluator (App VI-VIII + supplementary rules)", "liquidity_ews.rules", "deterministic calculation", "rule matching; judgments recorded in decisions.md"),
    ("Contractual cash-flow ladder", "liquidity_ews.forecast.ladder", "deterministic calculation", "contractual maturities only (range buckets spread evenly - a convention)"),
    ("Reconciliation control", "liquidity_ews.controls.reconciliation", "tool (control)", "independent re-aggregation; blocks publication"),
    ("Audit log, overrides, lineage", "liquidity_ews.controls.audit / lineage / governance", "tool (control)", "record keeping; no estimation"),
    ("FR 2052a schema validation", "liquidity_ews.schema", "tool", "data quality checks"),
    ("Early-warning indicators, thresholds, attribution (step 4)", "liquidity_ews.ews", "deterministic calculation", "rule-based status logic; thresholds are uncalibrated judgments"),
    ("Reviewer workflow and sign-off log (step 4)", "liquidity_ews.review", "tool (control)", "record keeping, separation of duties"),
    ("AI explanation layer (step 4)", "liquidity_ews.explain", "generative AI tool - out of SR 26-2 scope (footnote 3)",
     "governed under internal AI / EUC controls: no write path, C3 checks, human approval, logging, template fallback, input minimization"),
    ("Synthetic data generator", "liquidity_ews.synth", "tool", "test data only; not used in production"),
    ("CLI and history runner", "liquidity_ews.cli / history", "tool", "orchestration"),
]

# Sort order for the findings table: most severe first.
SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}


def _findings(chk: pd.DataFrame, sens: pd.DataFrame, base: dict[str, Any], lims: pd.DataFrame,
              conc: dict[str, Any] | None = None) -> pd.DataFrame:
    """Turn failed checks and sensitivity results into graded findings.

    Why: the grading rules are fixed in Decision D-97, for example a failed benchmark
    is HIGH, a failed stability check MEDIUM, a backtest miss inside the stress window
    LOW, and a single sensitivity turning the Reg YY buffer surplus into a shortfall
    HIGH (12 CFR 252.35(b)).

    Inputs: the checks table, the sensitivities table, the base metrics and the
    limitations table, each a DataFrame (a table of rows and columns, from the
    pandas library) except ``base`` (a dict), and ``conc``, the buffer
    concentration result of :func:`_concentration_summary` (None = not run).
    Output: one row per finding, sorted most severe first.
    Example: the buffer surplus is 1,000 and the worst adverse sensitivity lowers it
    by 600, so ``share`` = 0.6, above 0.5, giving finding F-SENS-BUFFER (MEDIUM).
    """
    f: list[dict[str, Any]] = []

    # Reading tip: a function defined inside another one (a nested function) can use
    # the outer function's variables; ``add`` appends one finding to the list ``f``.
    def add(sev: str, fid: str, title: str, detail: str, ref: str = "") -> None:
        """Append one finding (status OPEN, owner and due date blank) to the list."""
        f.append({"finding_id": fid, "severity": sev, "title": title, "detail": detail, "reference": ref, "status": "OPEN", "owner": "", "due_date": ""})

    # Step 1: failed benchmark / challenger checks are HIGH, failed stability MEDIUM,
    # other failures (sensitivity direction rows) LOW here; wrong-direction
    # sensitivities are raised HIGH separately in Step 3.
    # Reading tip: ``chk[chk["result"] == "FAIL"]`` is a boolean mask, it keeps only
    # the rows where the condition is True.
    failed = chk[chk["result"] == "FAIL"]
    for r in failed[failed["category"] != "outcomes"].itertuples(index=False):
        sev = "HIGH" if r.category in ("benchmark", "challenger") else ("MEDIUM" if r.category == "stability" else "LOW")
        add(sev, f"F-{r.check_id}", f"Check failed: {r.description}", f"{r.metric} = {r.value}; tolerance {r.tolerance}. {r.evidence}", r.check_id)
    # Step 2: failed backtest rows, grouped by sample (all / pre-stress / stress
    # window). The sample name is pulled out of the check id with a regex (a text
    # pattern; ``^OA-(.+)-\d+$`` captures the part between "OA-" and the horizon).
    # The explanation depends on whether misses are below or above the nominal 5%.
    # Reading tip: ``groupby`` splits a table into groups that share a value; the
    # loop then receives each group name and its rows.
    oa = failed[failed["category"] == "outcomes"]
    for sample, g in oa.groupby(oa["check_id"].str.extract(r"^OA-(.+)-\d+$")[0], sort=False):
        sev = "LOW" if sample == "stress window" else "MEDIUM"  # the baseline is a BAU model; a miss in the stress window is expected, but must trigger the EWS
        rates = [float(str(v).split(" / ")[1]) for v in g["value"]]
        if sample == "stress window":
            why = "Expected for a BAU baseline under stress; it is the EWS signal, not a model defect, but bands should not be used as stress estimates."
        elif all(r < 0.05 for r in rates):
            why = (f"Lower-tail exceedances below the nominal 5%: bands conservative (wide) - Kupiec rejects in the conservative direction. Bands are widened by "
                   f"interim compensating control {REG.INTERIM_CONTROL_ID} ({REG.INTERIM_CONTROL_LABEL}); the check criterion is unchanged.")
        elif all(r > 0.05 for r in rates):
            why = "Lower-tail exceedances above the nominal 5%: bands too narrow."
        else:
            why = "Lower-tail exceedances on both sides of the nominal 5% across horizons: band width mis-sized at some horizons."
        add(sev, f"F-OA-{sample.replace(' ', '-')}", f"Deposit baseline backtest ({sample}): band coverage / Kupiec lower-tail test outside tolerance",
            "; ".join(f"{cid.rsplit('-', 1)[1]}d: {v}" for cid, v in zip(g["check_id"], g["value"])) + " (coverage / lower-tail exceedance rate / Kupiec p). " + why,
            ", ".join(g["check_id"]))
    # Step 3: any sensitivity that moved a metric the wrong way is HIGH.
    # Reading tip: ``~`` in front of a boolean mask means "not".
    bad = sens[~sens["direction_ok"]]
    for r in bad.itertuples(index=False):
        add("HIGH", f"F-SENS-{r.sensitivity}", f"Sensitivity moves in the wrong direction: {r.sensitivity}", f"metrics: {r.direction_violations}", r.sensitivity)
    # Step 4: materiality of sensitivities. A shortfall under one adverse shock is
    # HIGH; losing more than 50% of the surplus is MEDIUM (50% is the D-97 grading
    # threshold). The cite 252.35(b) is the Reg YY liquidity buffer.
    surplus = base.get("buffer_surplus_binding")
    if surplus is not None and "d_buffer_surplus_binding" in sens:
        flips = sens[(sens["expected"] == S.ADVERSE) & (sens["buffer_surplus_binding"] < 0)]
        if len(flips):
            add("HIGH", "F-SENS-BUFFER-FLIP", "Reg YY buffer surplus turns into a shortfall under a single plausible sensitivity",
                f"{', '.join(flips['sensitivity'])}: binding surplus {surplus:,.0f} -> {flips['buffer_surplus_binding'].min():,.0f} USD mn", "252.35(b)")
        else:
            worst = sens.loc[sens["d_buffer_surplus_binding"].idxmin()]
            share = -worst["d_buffer_surplus_binding"] / surplus if surplus else float("nan")
            if share > 0.5:
                add("MEDIUM", "F-SENS-BUFFER", "Reg YY buffer surplus is highly sensitive to one assumption family",
                    f"{worst['sensitivity']} removes {share:.0%} of the binding surplus ({surplus:,.0f} USD mn)", "252.35(b)")
    # Step 5: any non-favorable sensitivity taking the LCR (§249.10) or NSFR
    # (§249.100) below the 100% minimum is MEDIUM. The 1.0 is that regulatory
    # minimum, as also checked in controls/governance.py.
    lc = base.get("lcr")
    if lc is not None:
        lcr_breach = sens[(sens["expected"] != S.FAVORABLE) & (sens["lcr"] < 1.0)]
        if len(lcr_breach):
            add("MEDIUM", "F-SENS-LCR-100", "LCR falls below 100% under single sensitivities", ", ".join(f"{a} {b:.1%}" for a, b in zip(lcr_breach["sensitivity"], lcr_breach["lcr"])), "§249.10")
    nsf = sens[(sens["expected"] != S.FAVORABLE) & (sens["nsfr"] < 1.0)]
    if len(nsf):
        add("MEDIUM", "F-SENS-NSFR-100", "NSFR falls below 100% under single sensitivities", ", ".join(f"{a} {b:.1%}" for a, b in zip(nsf["sensitivity"], nsf["nsfr"])), "§249.100")
    # Step 6: standing findings that always apply: uncalibrated ILST parameters
    # (Decision D-80), the shared code base (V-LIM-01, raised as internal finding FND-01), the
    # reporting-entity scope (FND-02), synthetic data (Decisions D-20 to D-29) and a pointer to the limitations table.
    add("HIGH", "F-ILST-CAL", "ILST shock parameters, haircuts, daily caps and action capacities are illustrative and uncalibrated",
        "No empirical calibration or outcomes analysis exists for the behavioral modules; results are not fit for a buffer decision until the firm calibrates and approves them.", "D-80")
    add("MEDIUM", "F-INDEP", "Validation shares the code base and data pipeline with the first line",
        "Independent re-aggregation is a separate code path but written by the same developer; a code review by an independent validator is still required. "
        f"Raised as internal finding {REG.FINDING_ID} (OPEN): {REG.FINDING_TEXT}", "V-LIM-01; " + REG.FINDING_ID)
    # Standing finding on the reporting-entity scope (counsel register Q-001, owner option 1,
    # Decision D-156): the subsidiary limits of 249.22(b)(3) / 249.109(a) are assumed not to bind.
    add("HIGH", "F-ENTITY-SCOPE", REG.ENTITY_FINDING_TITLE, f"Raised as internal finding {REG.ENTITY_FINDING_ID} (OPEN): {REG.ENTITY_FINDING_TEXT}",
        "Q-001; D-156; " + REG.ENTITY_FINDING_ID)
    # Buffer concentration by issuer, sector, region and currency (counsel register Q-058, option 3,
    # Decisions D-159, D-160). NOT TESTED is a finding, not a pass; a tested result stays a finding while
    # the limits are not approved, any part of the buffer is not linked or a limit is breached.
    from .. import limits as RL  # the limit statuses; ``LIM`` in this module is the limitations table
    from ..ilst import concentration as CONC
    if conc is None or not conc["tested"]:
        src = conc["source"] if conc else "not run"
        add("MEDIUM", "F-BUFFER-CONC", f"Buffer concentration by issuer, sector, region and currency: {CONC.NOT_TESTED}",
            f"FR 2052a has no issuer field and no attribute data were available (attribute source: {src}), so the "
            "252.35(b)(3)(v) test on non-exempt buffer assets cannot run; CB-1-Q is treated as non-exempt pending counsel's confirmation.",
            "Q-058; D-159; D-160; D-170")
    else:
        rows = conc["rows"]
        linked = rows[rows["status"] != CONC.NOT_TESTED]
        top = "; ".join(f"{d}: {g.loc[g['share_of_buffer'].idxmax(), 'group']} {g['share_of_buffer'].max():.1%}"
                        for d, g in linked.groupby("dimension", sort=False)) if not linked.empty else "none"
        n_ph, n_br = int((rows["status"] == RL.PLACEHOLDER).sum()), int((rows["status"] == RL.BREACH).sum())
        state = "limits not approved (PLACEHOLDER)" if n_ph else (f"{n_br} limit breach(es)" if n_br else "within the approved limits")
        if n_ph or n_br or conc["unlinked_value"] > 0:
            add("MEDIUM", "F-BUFFER-CONC", f"Buffer concentration by issuer, sector, region and currency: tested on the securities master; {state}",
                f"Attribute source: {conc['source']}. Largest share of the discounted buffer per dimension (any scenario): {top}. "
                f"Not linked to a security (largest over scenarios): {conc['unlinked_value']:,.1f} USD mn. "
                f"Excluded from the buffer: {conc['excluded_value']:,.1f} USD mn. The issuer, issuer group, sector, region and currency data are "
                "synthetic (D-130), so the shares describe the generator, not a real portfolio; limits BCL-01 to BCL-06 in "
                "config/limits.yaml are the owner's illustrative values of 2026-12-16 (D-165, D-170), set by no rule or standard. CB-1-Q is treated as non-exempt pending counsel's confirmation.",
                "Q-058; D-159; D-160")
    add("LOW", "F-SYNTH", "All evidence is on synthetic data", "Outcomes and stability results describe the generator, not a real balance sheet.", "D-20..D-29")
    if not lims.empty:
        add("INFO", "F-LIMITS", f"{len(lims)} documented limitations / open assumptions in decisions.md", "See the limitations table.", "decisions.md")
    # Step 7: sort by severity, then id, using a temporary helper column "_o".
    out = pd.DataFrame(f)
    out["_o"] = out["severity"].map(SEVERITY_ORDER)
    return out.sort_values(["_o", "finding_id"]).drop(columns="_o").reset_index(drop=True)


def _concentration_summary(inputs: Any, cfg: Any) -> dict[str, Any]:
    """The buffer concentration tests of every ILST scenario on the report date, summed up for the findings.

    Why: finding F-BUFFER-CONC must say what the test found, not only whether a
    file is configured (Decisions D-159, D-160). The tests run on the same
    inputs as the ILST, through :func:`liquidity_ews.ilst.concentration.for_scenario`.
    Output: a dict with ``tested`` (every scenario tested), ``source`` (where
    the attributes came from), ``rows`` (all result rows), ``unlinked_value``
    (largest over scenarios) and ``excluded_value`` (largest over scenarios).
    """
    from ..ilst import concentration as CONC

    res = [CONC.for_scenario(inputs, cfg.scenario(sid).data, None, sid) for sid in cfg.scenario_ids()]
    return {"tested": all(r["tested"] for r in res), "source": res[0]["attribute_source"] if res else "not run",
            "rows": pd.concat([r["rows"] for r in res], ignore_index=True) if res else pd.DataFrame(columns=CONC.COLUMNS),
            "unlinked_value": max((r["unlinked_value"] for r in res), default=0.0),
            "excluded_value": max((r["excluded_total"] for r in res), default=0.0)}


def _band_comparison(data_dir: Path) -> pd.DataFrame:
    """Before (band_inflation 1.0) / after (configured) backtest, recomputed by the validator (pre-stress and stress window)."""
    from ..forecast import assumptions as fa, band_calibration as bc, baseline

    st = storage.load_manifest(data_dir).get("stress", {})
    start = st.get("start") if st.get("enabled") else None
    cmp_ = bc.comparison(baseline.deposit_panel(data_dir), fa.load_settings(), start)
    return cmp_[cmp_["sample"] != "all"].reset_index(drop=True)


def run_validation(data_dir: str | Path, firm: FirmConfig, date: str | None = None, ilst_settings: str | Path | None = None,
                   stability_step: int = 5, workers: int | None = None, validator: str = "") -> dict[str, Any]:
    """Run the full validation suite for one date and return the report as a dict.

    Inputs: the data folder, the firm configuration, the as-of date (default: the
    latest snapshot), an optional ILST settings file, the stability sampling step,
    the number of parallel workers and an optional validator name for the sign-off
    block. Output: a dict holding the scope, tolerances, base metrics, inventory,
    checks, sensitivities, outcomes, stability series, findings, limitations, internal
    findings, interim controls and a blank sign-off block.

    Reading tip: in the signature, ``str | Path | None`` is a type hint (a label for
    the expected kind of value) meaning "a string, a Path, or nothing".
    """
    # Step 1: load the snapshot for the date and build the ILST inputs once.
    data_dir = Path(data_dir)
    dates = storage.list_dates(data_dir)
    date = date or dates[-1]
    f = history.firm_for_date(firm, date)
    snap = storage.read_snapshot(data_dir, date)
    cfg = schema.load_config(ilst_settings)
    st = cfg.settings.data
    inputs = build_inputs(snap, f, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], date,
                          payment_services_sub_products=payment_services_exclusions(st["buffer"]), data_dir=data_dir)
    # Step 2: run the four test families (sensitivities, benchmarks, outcomes,
    # stability) and the before / after band comparison.
    base, sens = S.run_sensitivities(snap, f, cfg, date, data_dir=data_dir)
    bm = C.benchmark_checks(data_dir, firm, date, cfg, inputs)
    oa, oa_tab = C.outcomes_analysis(data_dir)
    band_cmp = _band_comparison(data_dir)
    stab, series = C.stability_checks(data_dir, firm, date, cfg, inputs, step=stability_step, workers=workers)
    # Step 3: turn each directional sensitivity into a check row (switch-type
    # sensitivities have no expected sign and are left out), then combine all
    # checks and grade them into findings.
    # Reading tip: ``[... for r in ... if ...]`` is a list comprehension, a compact
    # loop that builds a list, keeping only items that pass the ``if``.
    srows = [C._row(f"SE-{r.sensitivity}", "sensitivity", f"{r.sensitivity}: {r.description}", "direction", r.direction_violations or "as expected",
                    TOLERANCES["sensitivity_direction"], bool(r.direction_ok)) for r in sens.itertuples(index=False) if r.expected != S.NEUTRAL]
    chk = pd.DataFrame(bm + srows + oa + stab)
    lims = LIM.load()
    fnd = _findings(chk, sens, base, lims, _concentration_summary(inputs, cfg))
    inv = pd.DataFrame(INVENTORY, columns=["component", "module", "classification", "rationale"])
    sens_cols = ["sensitivity", "family", "expected", "lcr", "d_lcr", "nsfr", "d_nsfr",
                 *[c for c in sens.columns if c.startswith(("survival_pre_", "d_survival_pre_"))], "buffer_surplus_binding", "d_buffer_surplus_binding",
                 "binding_scenario", "direction_ok", "description"]
    sens_out = sens[[c for c in sens_cols if c in sens.columns]]
    # Step 4: count results and assemble the report dict.
    n_pass = int((chk["result"] == "PASS").sum())
    n_fail = int((chk["result"] == "FAIL").sum())
    return {
        "title": "Model Validation Summary Report - liquidity EWS (LCR / NSFR / ILST / forecast)",
        "as_of": date, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "code_version": code_version(),
        "ilst_config_hash": cfg.config_hash(), "snapshot_sha256": next((s["snapshot_sha256"] for s in storage.load_manifest(data_dir)["snapshots"] if s["date"] == date), None),
        "scope": ("Independent (2LoD) challenge of the first-line liquidity tool on synthetic FR 2052a data: LCR and NSFR engines, "
                  "the Reg YY internal liquidity stress test (ILST) with buffer, reverse stress and management actions, "
                  "the behavioral projection and deposit baseline. Out of scope: data sourcing from real systems, FR 2052a "
                  "submission, the step-4 workbook, intraday liquidity, and any calibration of ILST parameters."),
        "tolerances": TOLERANCES,
        "base_metrics": base,
        "inventory": inv,
        "checks": chk,
        "sensitivities": sens_out,
        "outcomes": oa_tab,
        "stability_series": series,
        "findings": fnd,
        "limitations": lims,
        "summary": {"checks": len(chk), "passed": n_pass, "failed": n_fail, "info": int((chk["result"] == "INFO").sum()),
                    "findings_by_severity": fnd["severity"].value_counts().to_dict()},
        "sign_off": {"validator_name": validator or "", "validator_role": "", "date": "", "opinion": "", "conditions": "", "signature": ""},
        "band_comparison": band_cmp,
        "internal_findings": REG.issues()[REG.issues()["type"].str.startswith(REG.FINDING_TYPE)].reset_index(drop=True),
        "interim_controls": REG.INTERIM_CONTROLS.copy(),
        "issues_log": REG.issues(),
        "ai_scope_caveat": REG.AI_SCOPE_CAVEAT,
        "illustrative_note": "All ILST shock parameters, haircuts, caps, action capacities and thresholds are illustrative; they need calibration and approval by the firm.",
    }


def _md_table(df: pd.DataFrame, cols: list[str] | None = None, floatfmt: str = "{:,.4f}") -> str:
    """Render a DataFrame as a Markdown table (pipes and dashes), optionally only some columns.

    Example: a table with columns a, b and one row (1.5, "x") becomes
    ``| a | b |``, ``| --- | --- |``, ``| 1.5000 | x |``.
    """
    d = df[cols] if cols else df
    if d.empty:
        return "_none_\n"

    def fmt(v: Any) -> str:
        """Format one cell: floats with ``floatfmt``, blanks for missing values, no pipes or line breaks."""
        if isinstance(v, float):
            return floatfmt.format(v) if pd.notna(v) else ""
        return str(v).replace("|", "/").replace("\n", " ") if v is not None else ""

    head = "| " + " | ".join(d.columns) + " |\n| " + " | ".join("---" for _ in d.columns) + " |\n"
    return head + "".join("| " + " | ".join(fmt(v) for v in row) + " |\n" for row in d.itertuples(index=False))


def to_markdown(rep: dict[str, Any]) -> str:
    """Write the report dict as one Markdown document (sections 1 to 8, sign-off last).

    Reading tip: ``f"{v:.2%}"`` is an f-string (text with values filled in between
    curly brackets); ``:.2%`` shows 0.1234 as "12.34%".
    """
    s = rep["summary"]
    b = rep["base_metrics"]
    sens = rep["sensitivities"].copy()
    for c in [c for c in sens.columns if c in ("lcr", "d_lcr", "nsfr", "d_nsfr")]:
        sens[c] = sens[c].map(lambda v: f"{v * 100:+.2f}pp" if c.startswith("d_") and pd.notna(v) else (f"{v:.2%}" if pd.notna(v) else ""))
    scols = [c for c in ("sensitivity", "expected", "lcr", "d_lcr", "nsfr", "d_nsfr", *[c for c in sens.columns if c.startswith("survival_pre_")],
                         "buffer_surplus_binding", "d_buffer_surplus_binding", "direction_ok") if c in sens.columns]
    lines = [
        f"# {rep['title']}", "",
        f"- As-of date: **{rep['as_of']}**; generated {rep['generated_at']}; code version `{rep['code_version']}`",
        f"- Snapshot SHA-256 `{rep['snapshot_sha256']}`; ILST configuration hash `{rep['ilst_config_hash']}`",
        f"- **{rep['illustrative_note']}**", "",
        "## 1. Scope", "", rep["scope"], "",
        "## 2. Component inventory", "", "Classification is the project's interpretation (model / deterministic calculation / tool).", "",
        _md_table(rep["inventory"]),
        "## 3. Tests run and results", "",
        f"{s['checks']} checks: **{s['passed']} pass, {s['failed']} fail**, {s['info']} informational. Tolerances:", "",
        *[f"- {k}: {v}" for k, v in rep["tolerances"].items()], "",
        _md_table(rep["checks"], ["check_id", "category", "description", "metric", "value", "tolerance", "result", "evidence"]),
        "## 4. Sensitivities", "",
        f"Base: LCR {b['lcr']:.2%}, NSFR {b['nsfr']:.2%}, binding scenario {b.get('binding_scenario')}, buffer surplus {b.get('buffer_surplus_binding', float('nan')):,.0f} USD mn; "
        "survival in days (366 = beyond 365). Changes are vs base.", "",
        _md_table(sens, scols, "{:,.1f}"),
        "## 5. Findings", "", _md_table(rep["findings"], ["finding_id", "severity", "title", "detail", "reference", "status"]),
        "## 5a. Internal findings and interim compensating controls", "",
        "Open internal findings (from docs/findings_and_limitations.csv):", "",
        _md_table(rep["internal_findings"], ["issue_id", "severity", "title", "description", "status", "owner", "remediation_plan", "target_date"]),
        "Interim compensating controls (from docs/findings_and_limitations.md):", "",
        _md_table(rep["interim_controls"], ["control_id", "description", "linked_issue", "parameter", "sr26_2_basis", "exit_criterion", "status"]),
        "Before / after band widening (recomputed by the validator; validation criteria unchanged):", "",
        _md_table(rep["band_comparison"], ["parameterization", "sample", "horizon", "coverage", "exceed_rate", "kupiec_pvalue", "median_rel_band_width_pre_stress"])
        if "band_comparison" in rep else "_not available_\n",
        "**AI explanation layer - scope caveat.** " + rep["ai_scope_caveat"], "",
        "## 6. Outcomes analysis (deposit baseline backtest, all segments)", "",
        _md_table(rep["outcomes"][rep["outcomes"]["segment"] == "ALL"], ["sample", "horizon", "n_banded", "mape", "bias", "coverage", "exceed_rate", "kupiec_pvalue", "escalate"]),
        "## 7. Limitations and open assumptions (from docs/decisions.md)", "",
        _md_table(rep["limitations"]),
        "- V-LIM-01: the validation runs in the same code base as the first line (see F-INDEP).", "",
        "## 8. Sign-off (to be completed by the validator)", "",
        "| Field | Entry |", "| --- | --- |",
        *[f"| {k.replace('_', ' ')} | {v} |" for k, v in rep["sign_off"].items()], "",
    ]
    return "\n".join(lines)


def write_report(rep: dict[str, Any], out_dir: str | Path) -> list[Path]:
    """Write the report as CSV tables, a Markdown report and a JSON copy; return the file paths.

    Output files: ``validation_<table>.csv`` per table, ``model_validation_report.md``
    and ``model_validation_report.json`` (JSON, a plain-text format for structured
    data) in ``out_dir``.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for k in ("inventory", "checks", "sensitivities", "outcomes", "stability_series", "findings", "limitations", "internal_findings", "interim_controls", "band_comparison"):
        if k not in rep:
            continue
        p = out / f"validation_{k}.csv"
        rep[k].to_csv(p, index=False)
        paths.append(p)
    p = out / "model_validation_report.md"
    p.write_text(to_markdown(rep), encoding="utf-8")
    paths.append(p)
    js = {k: (v.to_dict("records") if isinstance(v, pd.DataFrame) else v) for k, v in rep.items()}
    p = out / "model_validation_report.json"
    p.write_text(json.dumps(js, indent=1, default=str), encoding="utf-8")
    paths.append(p)
    return paths
