"""Model Validation Summary Report (2LoD independent challenge).

``run_validation`` executes the validation suite against one as-of date and returns a
structured dict (the step-4 workbook reads it); ``write_report`` writes Markdown + CSV
tables under ``data/reports/validation/<date>/``.

Independence: the validation does not read first-line result files. It re-runs the
engines through their public API with its own perturbations, re-aggregates from the raw
snapshot CSVs (:mod:`liquidity_ews.controls.reconciliation`, a separate Decimal code path)
and recomputes the backtest. It shares the code base with the first line, which is a
stated limitation (V-LIM-01): a validator in a real firm would also review the code itself.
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
from ..ilst.inputs import build_inputs
from ..controls import registers as REG
from . import checks as C, limitations as LIM, sensitivity as S

TOLERANCES = {
    "reconciliation": "every check <= $0.01 (USD, absolute)",
    "projection_day0": "relative difference <= 1e-9",
    "ilst_identity": "<= 1e-6 USD mn",
    "reverse_stress": "breaking point bracketed within +/-0.1% of the multiplier",
    "sensitivity_direction": "adverse shock never improves LCR / NSFR / survival / surplus; favourable never worsens",
    "backtest": "band coverage in [0.80, 0.98] and Kupiec p >= 0.05",
    "stability": "LCR / NSFR pre-stress step change <= 10pp; ILST surplus relative step change <= 50%; deterministic; 1% shock < 1pp",
}

INVENTORY = [
    # component, module, classification, rationale
    ("ILST behavioural shock modules (deposit decay, wholesale rollover, inflow rollover, facility drawdown, collateral triggers)", "liquidity_ews.ilst.modules",
     "model", "quantitative estimates of behaviour under stress from assumed parameters; outputs drive the Reg YY buffer"),
    ("ILST HQLA monetisation and management-action funding", "liquidity_ews.ilst.funding / engine", "model", "assumed haircuts, daily caps, capacities and timing"),
    ("ILST reverse-stress solver", "liquidity_ews.ilst.reverse", "model", "search over the model's multiplier; inherits the model's assumptions"),
    ("Reg YY liquidity buffer requirement", "liquidity_ews.ilst.buffer", "model", "arithmetic on model outputs (need) plus haircut assumptions"),
    ("Behavioural assumptions / roll-forward projection (BAU, REG_STRESS)", "liquidity_ews.forecast.projection / assumptions", "model", "assumption-driven projection of balances and ratios"),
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
     "governed under internal AI / EUC controls: no write path, C3 checks, human approval, logging, template fallback, input minimisation"),
    ("Synthetic data generator", "liquidity_ews.synth", "tool", "test data only; not used in production"),
    ("CLI and history runner", "liquidity_ews.cli / history", "tool", "orchestration"),
]

SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}


def _findings(chk: pd.DataFrame, sens: pd.DataFrame, base: dict[str, Any], lims: pd.DataFrame) -> pd.DataFrame:
    f: list[dict[str, Any]] = []

    def add(sev: str, fid: str, title: str, detail: str, ref: str = "") -> None:
        f.append({"finding_id": fid, "severity": sev, "title": title, "detail": detail, "reference": ref, "status": "OPEN", "owner": "", "due_date": ""})

    failed = chk[chk["result"] == "FAIL"]
    for r in failed[failed["category"] != "outcomes"].itertuples(index=False):
        sev = "HIGH" if r.category in ("benchmark", "challenger") else ("MEDIUM" if r.category == "stability" else "LOW")
        add(sev, f"F-{r.check_id}", f"Check failed: {r.description}", f"{r.metric} = {r.value}; tolerance {r.tolerance}. {r.evidence}", r.check_id)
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
    bad = sens[~sens["direction_ok"]]
    for r in bad.itertuples(index=False):
        add("HIGH", f"F-SENS-{r.sensitivity}", f"Sensitivity moves in the wrong direction: {r.sensitivity}", f"metrics: {r.direction_violations}", r.sensitivity)
    # materiality of sensitivities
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
    lc = base.get("lcr")
    if lc is not None:
        lcr_breach = sens[(sens["expected"] != S.FAVOURABLE) & (sens["lcr"] < 1.0)]
        if len(lcr_breach):
            add("MEDIUM", "F-SENS-LCR-100", "LCR falls below 100% under single sensitivities", ", ".join(f"{a} {b:.1%}" for a, b in zip(lcr_breach["sensitivity"], lcr_breach["lcr"])), "§249.10")
    nsf = sens[(sens["expected"] != S.FAVOURABLE) & (sens["nsfr"] < 1.0)]
    if len(nsf):
        add("MEDIUM", "F-SENS-NSFR-100", "NSFR falls below 100% under single sensitivities", ", ".join(f"{a} {b:.1%}" for a, b in zip(nsf["sensitivity"], nsf["nsfr"])), "§249.100")
    add("HIGH", "F-ILST-CAL", "ILST shock parameters, haircuts, daily caps and action capacities are illustrative and uncalibrated",
        "No empirical calibration or outcomes analysis exists for the behavioural modules; results are not fit for a buffer decision until the firm calibrates and approves them.", "D-80")
    add("MEDIUM", "F-INDEP", "Validation shares the code base and data pipeline with the first line",
        "Independent re-aggregation is a separate code path but written by the same developer; a code review by an independent validator is still required. "
        f"Raised as Material Risk Issue {REG.MRI_ID} (OPEN): {REG.MRI_TEXT}", "V-LIM-01; " + REG.MRI_ID)
    add("LOW", "F-SYNTH", "All evidence is on synthetic data", "Outcomes and stability results describe the generator, not a real balance sheet.", "D-20..D-29")
    if not lims.empty:
        add("INFO", "F-LIMITS", f"{len(lims)} documented limitations / open assumptions in decisions.md", "See the limitations table.", "decisions.md")
    out = pd.DataFrame(f)
    out["_o"] = out["severity"].map(SEVERITY_ORDER)
    return out.sort_values(["_o", "finding_id"]).drop(columns="_o").reset_index(drop=True)


def _band_comparison(data_dir: Path) -> pd.DataFrame:
    """Before (band_inflation 1.0) / after (configured) backtest, recomputed by the validator (pre-stress and stress window)."""
    from ..forecast import assumptions as fa, band_calibration as bc, baseline

    st = storage.load_manifest(data_dir).get("stress", {})
    start = st.get("start") if st.get("enabled") else None
    cmp_ = bc.comparison(baseline.deposit_panel(data_dir), fa.load_settings(), start)
    return cmp_[cmp_["sample"] != "all"].reset_index(drop=True)


def run_validation(data_dir: str | Path, firm: FirmConfig, date: str | None = None, ilst_settings: str | Path | None = None,
                   stability_step: int = 5, workers: int | None = None, validator: str = "") -> dict[str, Any]:
    data_dir = Path(data_dir)
    dates = storage.list_dates(data_dir)
    date = date or dates[-1]
    f = history.firm_for_date(firm, date)
    snap = storage.read_snapshot(data_dir, date)
    cfg = schema.load_config(ilst_settings)
    st = cfg.settings.data
    inputs = build_inputs(snap, f, st["asset_classes"], st["buffer"]["include_pledged_undrawn_hqla"], date)
    base, sens = S.run_sensitivities(snap, f, cfg, date)
    bm = C.benchmark_checks(data_dir, firm, date, cfg, inputs)
    oa, oa_tab = C.outcomes_analysis(data_dir)
    band_cmp = _band_comparison(data_dir)
    stab, series = C.stability_checks(data_dir, firm, date, cfg, inputs, step=stability_step, workers=workers)
    srows = [C._row(f"SE-{r.sensitivity}", "sensitivity", f"{r.sensitivity}: {r.description}", "direction", r.direction_violations or "as expected",
                    TOLERANCES["sensitivity_direction"], bool(r.direction_ok)) for r in sens.itertuples(index=False) if r.expected != S.NEUTRAL]
    chk = pd.DataFrame(bm + srows + oa + stab)
    lims = LIM.load()
    fnd = _findings(chk, sens, base, lims)
    inv = pd.DataFrame(INVENTORY, columns=["component", "module", "classification", "rationale"])
    sens_cols = ["sensitivity", "family", "expected", "lcr", "d_lcr", "nsfr", "d_nsfr",
                 *[c for c in sens.columns if c.startswith(("survival_pre_", "d_survival_pre_"))], "buffer_surplus_binding", "d_buffer_surplus_binding",
                 "binding_scenario", "direction_ok", "description"]
    sens_out = sens[[c for c in sens_cols if c in sens.columns]]
    n_pass = int((chk["result"] == "PASS").sum())
    n_fail = int((chk["result"] == "FAIL").sum())
    return {
        "title": "Model Validation Summary Report - liquidity EWS (LCR / NSFR / ILST / forecast)",
        "as_of": date, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "code_version": code_version(),
        "ilst_config_hash": cfg.config_hash(), "snapshot_sha256": next((s["snapshot_sha256"] for s in storage.load_manifest(data_dir)["snapshots"] if s["date"] == date), None),
        "scope": ("Independent (2LoD) challenge of the first-line liquidity tool on synthetic FR 2052a data: LCR and NSFR engines, "
                  "the Reg YY internal liquidity stress test (ILST) with buffer, reverse stress and management actions, "
                  "the behavioural projection and deposit baseline. Out of scope: data sourcing from real systems, FR 2052a "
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
        "mri": REG.issues()[REG.issues()["type"].str.startswith("Material Risk Issue")].reset_index(drop=True),
        "interim_controls": REG.INTERIM_CONTROLS.copy(),
        "issues_log": REG.issues(),
        "ai_scope_caveat": REG.AI_SCOPE_CAVEAT,
        "illustrative_note": "All ILST shock parameters, haircuts, caps, action capacities and thresholds are illustrative; they need calibration and approval by the firm.",
    }


def _md_table(df: pd.DataFrame, cols: list[str] | None = None, floatfmt: str = "{:,.4f}") -> str:
    d = df[cols] if cols else df
    if d.empty:
        return "_none_\n"

    def fmt(v: Any) -> str:
        if isinstance(v, float):
            return floatfmt.format(v) if pd.notna(v) else ""
        return str(v).replace("|", "/").replace("\n", " ") if v is not None else ""

    head = "| " + " | ".join(d.columns) + " |\n| " + " | ".join("---" for _ in d.columns) + " |\n"
    return head + "".join("| " + " | ".join(fmt(v) for v in row) + " |\n" for row in d.itertuples(index=False))


def to_markdown(rep: dict[str, Any]) -> str:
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
        "## 5a. Material Risk Issues (MRI) and interim compensating controls", "",
        "Open MRIs (from docs/issues_log.csv):", "",
        _md_table(rep["mri"], ["issue_id", "severity", "title", "description", "status", "owner", "remediation_plan", "target_date"]),
        "Interim compensating controls (from docs/issues_log.md):", "",
        _md_table(rep["interim_controls"], ["control_id", "description", "linked_issue", "parameter", "sr26_2_basis", "exit_criterion", "status"]),
        "Before / after band widening (recomputed by the validator; validation criteria unchanged):", "",
        _md_table(rep["band_comparison"], ["parameterisation", "sample", "horizon", "coverage", "exceed_rate", "kupiec_pvalue", "median_rel_band_width_pre_stress"])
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
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for k in ("inventory", "checks", "sensitivities", "outcomes", "stability_series", "findings", "limitations", "mri", "interim_controls", "band_comparison"):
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
