"""Everything the workbook shows, collected once (nothing here writes Excel).

Plain-English summary:
    Gathers every input of the workbook for one date: the FR 2052a records, the
    engine's match rows (which rule each record fell under), the rules with their
    rates, the logged results, the ILST settings and the governance registers. It
    checks that re-running the engine gives the same ratios as the logged run, so
    the workbook shows what was logged.

How it fits:
    :func:`collect` is called by workbook/cli.py; the result feeds every tab
    writer.

Details:

The engine is re-run for the as-of date (one shared rule evaluation, exactly as
``history.compute_date``) so the workbook gets the record-level match rows that
the stored CSVs do not keep in full (rate keys, native amounts, FX). The engine
run is deterministic and is checked against the logged ``ratios_timeseries.csv``
row of the date (:func:`check_against_logged_run`). All other content is read
from the logged results via :func:`liquidity_ews.report_tables.build_report_tables`
and the result folders, so the workbook reproduces what was logged.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from .. import lcr, nsfr, nsfr_flags, reference_data, rules, storage, stwf
from ..config import FirmConfig, load_firm_config
from ..history import firm_for_date
from ..report_tables import ROOT, build_report_tables
from ..synth import FX_RATES_USD

#: Workbook layout / formula version (bumped whenever a formula or tab changes).
WORKBOOK_VERSION = "WB-2026.12-v3"

#: Supplementary-table key for routed unsecured excess lines (lcr.route_unsecured_excess).
XS_ROUTES: list[tuple[str, str, str, str, object, object]] = [
    # (key suffix, component, table, product, counterparty, insured) - one representative call per route
    ("XS-H3", "OUTFLOW", "O.D", "O.D.4", "Non-Financial Corporate", "FDIC"),
    ("XS-H4", "OUTFLOW", "O.D", "O.D.4", "Non-Financial Corporate", "Uninsured"),
    ("XS-A2", "OUTFLOW", "O.D", "O.D.1", "Retail", None),
    ("XS-A5", "OUTFLOW", "O.S", "O.S.1", "Retail", None),
    ("XS-H2", "OUTFLOW", "O.S", "O.S.1", "Bank", None),
    ("XS-H1I", "OUTFLOW", "O.D", "O.D.1", "Non-Financial Corporate", "FDIC"),
    ("XS-H1II", "OUTFLOW", "O.S", "O.S.1", "Non-Financial Corporate", None),
    ("XS-H5", "OUTFLOW", "O.S", "O.S.1", None, None),
    ("XS-C", "INFLOW", "I.S", "I.S.1", "Retail", None),
    ("XS-D1", "INFLOW", "I.S", "I.S.1", "Bank", None),
    ("XS-D2R", "INFLOW", "I.S", "I.S.7", "Non-Financial Corporate", None),
    ("XS-D2", "INFLOW", "I.S", "I.S.1", "Non-Financial Corporate", None),
    ("XS-H", "INFLOW", "I.S", "I.S.1", None, None),
]


def _git_sha() -> str:
    """The short git commit id of the code (shown on the Metadata tab), or "unknown"."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT).stdout.strip()
    except Exception:  # noqa: BLE001 - informational only
        return "unknown"


def _sha256_file(p: Path) -> str:
    """SHA-256 hash (a short fingerprint of the file's contents) of a file."""
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def _csv(p: Path, **kw: Any) -> pd.DataFrame | None:
    """Read a CSV if it exists, else None."""
    return pd.read_csv(p, **kw) if p.exists() else None


@dataclass
class RuleRow:
    """One row of the Rules tab: rate key, framework, component, rate or factor, cite and description."""
    key: str
    framework: str
    source: str
    rule_id: str
    component: str
    rate: float | None
    cite: str
    paragraph: str
    description: str
    mma: str = ""
    stwf_item: str = ""
    stwf_column: str = ""
    amount_field: str = ""
    note: str = ""


@dataclass
class WorkbookInputs:
    """Everything the workbook shows for one as-of date, collected before any Excel is written."""
    as_of: str
    firm: FirmConfig
    data_dir: Path
    snapshot: dict[str, pd.DataFrame]
    evaluation: rules.EvaluationResult
    lcr: lcr.LcrResult
    nsfr: nsfr.NsfrResult
    stwf: stwf.StwfResult
    rules: list[RuleRow]
    lcr_rows: pd.DataFrame
    nsfr_rows: pd.DataFrame
    deriv_rows: pd.DataFrame
    stwf_rows: pd.DataFrame
    records: pd.DataFrame
    tables: dict[str, pd.DataFrame]
    forecast: dict[str, pd.DataFrame]
    ilst: dict[str, pd.DataFrame]
    ilst_params: pd.DataFrame
    validation: dict[str, pd.DataFrame]
    validation_date: str | None
    indicators: pd.DataFrame
    audit_records: list[dict[str, Any]]
    audit_verify: str
    meta: dict[str, Any]
    targets: dict[str, float]
    fx_rates: dict[str, float]
    asset_rsf: pd.DataFrame
    manifest_counts: dict[str, int]
    sources: pd.DataFrame | None = None
    source_tie: pd.DataFrame | None = None
    appendix_fails: dict[str, set[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    #: config/limits.yaml as loaded by the engine (252.34(g) limits and buffer concentration limits; D-157, D-159).
    limits_cfg: dict[str, Any] = field(default_factory=dict)
    #: settings.baseline_use_limit of config/thresholds.yaml with the engine's defaults (D-158).
    use_limit: dict[str, Any] = field(default_factory=dict)
    #: The last MODEL_USE_DECISION audit record (a human KEEP or LIFT of the use limit), or None.
    use_limit_decision: dict[str, Any] | None = None
    #: The buffer section of config/ilst/settings.yaml (need measure, governing value; D-140, D-141).
    ilst_buffer_settings: dict[str, Any] = field(default_factory=dict)
    #: The demonstration calibration side report for the as-of date (balances, fitted curves, held-out test,
    #: before / after, summary), read from data/reports/calibration_demo/<as_of>/ when it exists (Decision D-186).
    calib_demo: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------------------- rules
def _paragraph(cite: str) -> str:
    """LCR paragraph of a cite (lcr.paragraph); for example "§249.32(h)(1)(ii)(A)" gives "§249.32(h)"."""
    return lcr.paragraph(cite)


def build_rule_rows() -> list[RuleRow]:
    """Every mapping / supplementary rule plus the engine-derived lines, keyed by rule id (keys are unique)."""
    out: list[RuleRow] = []
    for fw in ("LCR", "NSFR", "STWF"):
        for r in rules.load_rules(fw) + rules.load_supplementary_rules(fw):
            note = r.factor_note or ""
            if r.source == "SUPPLEMENTARY" and r.rationale:
                note = (note + " " if note else "") + r.rationale
            if fw == "STWF" and r.stwf_item == "1.d":
                note = (note + " " if note else "") + "Item 1.d: weight from the record's own maturity column (D-58)"
            out.append(RuleRow(
                key=r.rule_id, framework=fw, source=r.source, rule_id=r.rule_id, component=r.component, rate=r.factor,
                cite=r.cite, paragraph=_paragraph(r.cite) if fw == "LCR" else "", description=r.description or r.title,
                mma=r.mma or "", stwf_item=r.stwf_item or "", stwf_column=r.stwf_column or "", amount_field=r.amount.expr, note=note))
    for suffix, comp, table, product, cp, ins in XS_ROUTES:
        rt = lcr.route_unsecured_excess(comp, table, product, cp, ins)
        assert rt.line_suffix == suffix, (suffix, rt)
        out.append(RuleRow(key=suffix, framework="LCR", source="ENGINE", rule_id=suffix, component=comp, rate=rt.rate, cite=rt.cite,
                           paragraph=_paragraph(rt.cite), description=rt.description, mma=rt.mma,
                           amount_field="Maturity Amount - Collateral Value",
                           note="Routed unsecured excess of an under-collateralized secured transaction (spec 02 §15.4, D-44)"))
    for rid, (_cps, _mats, f, cite) in nsfr._INTEREST_OVERRIDES.items():  # noqa: SLF001 - documented engine constant
        out.append(RuleRow(key=f"{rid}*RT", framework="NSFR", source="ENGINE", rule_id=f"{rid}*RT", component="ASF" if rid == "NSFR-043" else "RSF",
                           rate=f, cite=cite, paragraph="", description=f"{rid} re-weighted per the rule text (D-64)",
                           note="NsfrOptions.interest_follows_rule_text (default)"))
    # Engine lines of the front-office flags (Decisions D-171, D-172; shown on the Rules tab per D-175): the factor comes from
    # reference/regulatory_parameters.csv (O.D.15) or from the App VIII row the line moves to (multifamily).
    out.append(RuleRow(key="SUPP-NSFR-001*UNID", framework="NSFR", source="ENGINE", rule_id="SUPP-NSFR-001*UNID", component="ASF",
                       rate=float(reference_data.parameter("nsfr_od15_unidentified_payee_asf")), cite="§249.104(d)(1)", paragraph="",
                       description="Retail O.D.15 'other accounts' balance with no identified retail payee (register Q-039 (i))",
                       note="nsfr_od15_unidentified_payee_asf (reference/regulatory_parameters.csv); D-150, D-171"))
    nsfr_rules = {r.rule_id: r for r in rules.load_rules("NSFR")}
    for rid in ("NSFR-072", "NSFR-077"):
        for tgt in ("NSFR-073", "NSFR-078"):
            t = nsfr_rules[tgt]
            out.append(RuleRow(key=f"{rid}*MF-{tgt[-3:]}", framework="NSFR", source="ENGINE", rule_id=f"{rid}*MF-{tgt[-3:]}", component=t.component,
                               rate=t.factor, cite=t.cite, paragraph="", description=f"{rid} multifamily part at the factor of {tgt} (register Q-047 (i))",
                               note="one_to_four_family = N; risk-weight cutoff nsfr_multifamily_risk_weight_cutoff; D-172"))
    keys = [r.key for r in out]
    if len(keys) != len(set(keys)):
        raise ValueError("rule keys are not unique")
    return out


def _nsfr_key(rule_id: str) -> str:
    """Rules-tab key of an NSFR rule id: the part before any "+", keeping an engine suffix.

    Suffixes: "*RT" (interest per the rule text, D-64), "*UNID" (retail O.D.15
    with no identified payee, D-171) and "*MF-073" / "*MF-078" (multifamily
    retail loans, D-172).
    Example: "SUPP-NSFR-001*UNID" stays "SUPP-NSFR-001*UNID"; "NSFR-010+S.B.6" gives "NSFR-010";
    "NSFR-043+S.B.6*RT" gives "NSFR-043*RT".
    Reading tip: ``re.findall`` returns every match of a pattern, in order.
    """
    suffixes = re.findall(_NSFR_SUFFIX, rule_id)
    return re.sub(_NSFR_SUFFIX, "", rule_id.split("+")[0]) + "".join(suffixes)


#: Engine suffixes of NSFR line ids that are Rules-tab keys of their own (D-64, D-171, D-172).
_NSFR_SUFFIX = r"\*(?:RT|UNID|MF-\d{3})"


def _lcr_key(line_id: str) -> str:
    """Rules-tab key of an LCR line id: the part after the first "+" (for routed lines), else the id itself."""
    return line_id.split("+", 1)[1] if "+" in line_id else line_id


def _resolve_keys(df: pd.DataFrame, rate_col: str, rule_rows: list[RuleRow], framework: str) -> pd.DataFrame:
    """Give every data row a rate key whose Rules-tab rate equals the engine rate; engine-resolved keys are added when needed."""
    idx = {r.key: r for r in rule_rows}
    df = df.copy()
    keys = []
    for k, rate, cite, sp in zip(df["rate_key"], df[rate_col], df["cfr_cite"], df.get("sub_product", pd.Series([None] * len(df)))):
        r = idx.get(k)
        if r is not None and r.rate is not None and np.isclose(r.rate, rate, rtol=0, atol=1e-15):
            keys.append(k)
            continue
        nk = f"{k}@{rate:g}"
        if nk not in idx:
            base = idx.get(k)
            rr = RuleRow(key=nk, framework=framework, source="ENGINE", rule_id=k, component=base.component if base else "",
                         rate=float(rate), cite=str(cite), paragraph=_paragraph(str(cite)) if framework == "LCR" else "",
                         description=(base.description if base else "") + " (rate resolved by the engine for this record)",
                         note=f"Engine-resolved rate (e.g. §249.32(k) jurisdiction rate for {sp})")
            rule_rows.append(rr)
            idx[nk] = rr
        keys.append(nk)
    df["rate_key"] = keys
    return df


# ----------------------------------------------------------------------------- data rows
def _lcr_rows(res: lcr.LcrResult) -> pd.DataFrame:
    """LCR match rows of the engine result, as LCR_Data rows."""
    r = res.records.copy()
    r["rate_key"] = r["line_id"].map(_lcr_key)
    return r


def _nsfr_rows(res: nsfr.NsfrResult) -> pd.DataFrame:
    """NSFR match rows of the engine result, as NSFR_Data rows."""
    r = res.records.copy()
    r["rate_key"] = r["rule_id"].map(_nsfr_key)
    return r


def _deriv_rows(res: nsfr.NsfrResult, snapshot: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """The derivative records behind the NSFR §249.107 terms, as Deriv_Data rows."""
    d = res.derivative_records.copy() if res.derivative_records is not None else pd.DataFrame()
    d["key"] = d["rule_id"]
    if res.options.excess_vm_provided:
        sdc = snapshot.get("S.DC")
        if sdc is not None and not sdc.empty:
            ov = sdc[sdc["product"].isin(["S.DC.8", "S.DC.9"]) & (sdc["collateral_level"] == "Overcollateralized")]
            if not res.options.agent_cleared_on_balance_sheet:
                ov = ov[~ov["sub_product2"].isin(nsfr.AGENT_SP2)]
            if not ov.empty:
                fx = ov["currency"].fillna("USD").map(lambda c: FX_RATES_USD[c])
                extra = pd.DataFrame({"rule_id": "DERIV-EXCESS-VM", "table": "S.DC", "record_id": ov["record_id"], "product": ov["product"],
                                      "collateral_class": ov["collateral_class"], "currency": ov["currency"].fillna("USD"), "amount_field": "Market Value",
                                      "amount": ov["market_value"].astype(float), "amount_usd": ov["market_value"].astype(float) * fx, "key": "EXCESS-VM"})
                d = pd.concat([d, extra], ignore_index=True)
    return d


def _records(snapshot: dict[str, pd.DataFrame], ev: rules.EvaluationResult, used: dict[str, set[tuple[str, str]]]) -> pd.DataFrame:
    """All FR 2052a records of the date (Comments excluded) with the engine's 'other treatment' text."""
    frames = []
    for t, df in snapshot.items():
        if t == "Comments" or df is None or df.empty:
            continue
        d = df.copy()
        d.insert(0, "table", t)
        frames.append(d)
    recs = pd.concat(frames, ignore_index=True, sort=False)
    m = ev.matches[ev.matches["active"]]
    other: dict[tuple[str, str], list[str]] = {}
    for fw, t, rid, rule_id, comp in zip(m["framework"], m["table"], m["record_id"], m["rule_id"], m["component"]):
        k = (t, rid)
        if k in used.get(fw, set()) and comp != "INFO":
            continue
        tag = f"{fw}:{rule_id}" + (" (INFO)" if comp == "INFO" else (" (derivatives input)" if comp == "DERIVATIVES" else
                                   (" (S.B adjustment, routed)" if comp == "ADJUSTMENT" else " (excluded: intragroup / no amount)")))
        other.setdefault(k, []).append(tag)
    # records with no row anywhere: the coverage reason, when it explains the record (reason not in UNEXPLAINED_REASONS)
    for fw in ("LCR", "NSFR", "STWF"):
        cov = rules.coverage_report(ev, fw, detail=True)
        for t, rid, reason, ids in zip(cov["table"], cov["record_id"], cov["reason"], cov["rule_ids"]):
            if reason in rules.UNEXPLAINED_REASONS or reason == "informational":
                continue
            if any((t, rid) in used.get(f, set()) for f in used):
                continue
            other.setdefault((t, rid), []).append(f"{fw}: {reason}")
    recs["other_treatment"] = ["; ".join(other.get((t, r), [])) for t, r in zip(recs["table"], recs["record_id"])]
    return recs


# ----------------------------------------------------------------------------- ILST parameters
def _flatten_ilst(cfg_dir: Path) -> pd.DataFrame:
    """All ILST scenario parameters from config/ilst/*.yaml as one long table (file, path, value) for the ILST tab."""
    rows = []
    for p in sorted(cfg_dir.glob("*.yaml")):
        y = yaml.safe_load(p.read_text())
        if y.get("kind") != "scenario":
            continue
        sid = y.get("scenario_id", p.stem)
        for mod, spec in (y.get("modules") or {}).items():
            if not isinstance(spec, dict):
                continue
            for k, v in spec.items():
                if k in ("segments",):
                    continue
                if isinstance(v, (int, float, bool)) and not isinstance(v, bool):
                    rows.append({"scenario": sid, "module": mod, "segment": "", "parameter": k, "day": None, "value": float(v), "version": y.get("version")})
                elif isinstance(v, bool):
                    rows.append({"scenario": sid, "module": mod, "segment": "", "parameter": k, "day": None, "value": str(v), "version": y.get("version")})
            for seg in spec.get("segments", []) or []:
                filt = ", ".join(f"{a}={seg[a]}" for a in seg if a not in ("label", "curve"))
                for day, val in (seg.get("curve") or {}).items():
                    rows.append({"scenario": sid, "module": mod, "segment": f"{seg.get('label', '')}" + (f" [{filt}]" if filt else ""),
                                 "parameter": "cumulative share", "day": int(day), "value": float(val), "version": y.get("version")})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- main
def check_against_logged_run(inp: "WorkbookInputs") -> list[str]:
    """The re-run engine must equal the logged ratios_timeseries row (deterministic engine)."""
    ts = inp.tables.get("ratios_timeseries")
    if ts is None or ts.empty or inp.as_of not in set(ts["date"]):
        return [f"no logged ratios_timeseries row for {inp.as_of}: engine values are from this build's run only"]
    row = ts[ts["date"] == inp.as_of].iloc[0]
    probs = []
    for col, val in (("lcr", inp.lcr.ratio), ("nsfr", inp.nsfr.ratio), ("wstwf", inp.stwf.total)):
        if col in row and val is not None and not np.isclose(float(row[col]), float(val), rtol=1e-12, atol=1e-9):
            probs.append(f"{col}: logged {row[col]} vs re-run {val}")
    return probs


def collect(as_of: str, config_path: Path | None = None, data_dir: Path | None = None, firm: FirmConfig | None = None,
            evaluation_hook=None, with_sources: bool = True) -> WorkbookInputs:
    """Collect the inputs for one as-of date. ``evaluation_hook(ev)`` may modify the rule evaluation (what-if proofs).

    ``with_sources`` re-runs the generator to rebuild the source rows behind each
    record (about 30 seconds; Decision D-116); the Source_Rows tab is left out without it.
    """
    data = Path(data_dir) if data_dir else ROOT / "data"
    if firm is None:
        firm = load_firm_config(config_path or ROOT / "config" / "firm.yaml")
    f = firm_for_date(firm, as_of)
    snap = storage.read_snapshot(data, as_of)
    ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
    if evaluation_hook is not None:
        evaluation_hook(ev)
    L = lcr.compute_lcr(snap, f, ev, as_of=as_of)
    # The NSFR reads the front-office flags as the engine history does (Decisions D-171, D-172).
    N = nsfr.compute_nsfr(snap, f, ev, as_of=as_of, front_office=nsfr_flags.load(data, as_of))
    S = stwf.compute_stwf(snap, f, ev, as_of=as_of)
    if N.options != nsfr.NsfrOptions() or not lcr.LcrOptions().route_unsecured_excess:
        raise ValueError("the workbook formulas implement the default engine options only")
    rule_rows = build_rule_rows()
    lrows = _resolve_keys(_lcr_rows(L), "rate", rule_rows, "LCR")
    nrows = _resolve_keys(_nsfr_rows(N), "factor", rule_rows, "NSFR")
    drows = _deriv_rows(N, snap)
    srows = S.records.copy()
    srows["stwf_column"] = srows["stwf_column"].fillna("GT1Y").replace("", "GT1Y")
    used = {"LCR": set(zip(lrows["table"], lrows["record_id"])), "NSFR": set(zip(nrows["table"], nrows["record_id"])) | set(zip(drows["table"], drows["record_id"])),
            "STWF": set(zip(srows["table"], srows["record_id"]))}
    recs = _records(snap, ev, used)

    tables = build_report_tables(as_of, data_dir=data)
    res = data / "results"
    fc_dir = res / "forecast" / as_of
    forecast = {}
    for name in ("ladder", "ladder_BAU", "ladder_REG_STRESS", "ladder_summary", "projection_lcr_path_BAU", "projection_lcr_path_REG_STRESS",
                 "projection_nsfr_path_BAU", "projection_nsfr_path_REG_STRESS", "projection_summary", "assumptions_used"):
        df = _csv(fc_dir / f"{name}.csv")
        if df is not None:
            forecast[name] = df
    for name in ("band_comparison", "backtest_metrics"):
        df = _csv(res / "backtest" / f"{name}.csv")
        if df is not None:
            forecast[name] = df
    il_dir = res / "ilst" / as_of
    ilst = {}
    for name in ("ilst_daily", "ilst_buffer", "ilst_headline", "ilst_reverse_stress", "ilst_summary", "ilst_config", "ilst_monetization"):
        df = _csv(il_dir / f"{name}.csv")
        if df is not None:
            ilst[name] = df
    vdir = data / "reports" / "validation"
    vdates = sorted(p.name for p in vdir.iterdir() if p.is_dir() and p.name <= as_of) if vdir.exists() else []
    if not vdates and vdir.exists():
        vdates = sorted(p.name for p in vdir.iterdir() if p.is_dir())
    vdate = vdates[-1] if vdates else None
    validation = {}
    if vdate:
        for name in ("checks", "sensitivities", "findings", "limitations", "outcomes", "band_comparison", "internal_findings", "interim_controls"):
            df = _csv(vdir / vdate / f"validation_{name}.csv")
            if df is not None:
                validation[name] = df
    if validation:
        # Limitations are text taken from docs/decisions.md, not engine numbers, so
        # they are re-read at build time: a corrected decision text (or a fix to
        # the summary parser) shows without re-running the validation (D-129).
        from ..validation import limitations as lim

        validation["limitations"] = lim.load()
    from ..controls.audit import AuditLog

    log = AuditLog.for_data(data)
    vr = log.verify_chain()
    audit_records = log.records()
    manifest = storage.load_manifest(data)
    snap_entry = next((s for s in manifest["snapshots"] if s["date"] == as_of), {})
    from ..forecast import assumptions as fa

    st = fa.load_settings()
    cfg_files = {"config/firm.yaml": ROOT / "config" / "firm.yaml", "config/forecast.yaml": ROOT / "config" / "forecast.yaml",
                 "config/thresholds.yaml": ROOT / "config" / "thresholds.yaml", "config/limits.yaml": ROOT / "config" / "limits.yaml",
                 "config/assumptions/behavioral_assumptions.csv": ROOT / "config" / "assumptions" / "behavioral_assumptions.csv"}
    for p in sorted((ROOT / "config" / "ilst").glob("*.yaml")):
        cfg_files[f"config/ilst/{p.name}"] = p
    ref_dir = Path(rules.__file__).parent / "reference"
    for n in ("lcr_mapping.csv", "nsfr_mapping.csv", "stwf_mapping.csv", "supplementary_rules.csv", "indicators.csv"):
        cfg_files[f"reference/{n}"] = ref_dir / n
    run_info = dict(zip(tables["run_info"]["key"], tables["run_info"]["value"])) if not tables["run_info"].empty else {}
    meta = {
        "workbook_version": WORKBOOK_VERSION, "as_of": as_of, "code_version": _git_sha(), "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "snapshot_sha256": snap_entry.get("snapshot_sha256", ""), "snapshot_file_hashes": snap_entry.get("files", {}),
        "manifest_sha256": _sha256_file(data / "manifest.json"), "config_hashes": {k: _sha256_file(v) for k, v in cfg_files.items()},
        "threshold_set_version": run_info.get("threshold_set_version", ""), "threshold_set_sha256": run_info.get("threshold_set_sha256", ""),
        "ews_run_id": run_info.get("ews_run_id", ""), "assumptions_version": st.raw.get("assumptions_version", ""),
        "band_parameterization_version": run_info.get("band_parameterization_version", ""),
        "ilst_config": ilst.get("ilst_config"), "run_info": run_info, "seed": manifest.get("seed"),
        "audit_head": vr.head_hash, "audit_ok": vr.ok, "audit_n": vr.n_records, "firm_name": f.name,
    }
    ind = pd.read_csv(ref_dir / "indicators.csv")
    from ..vocab import collateral_classes

    asset_rsf = pd.DataFrame([{"collateral_class": c, "factor": nsfr.asset_rsf_factor(c)} for c in collateral_classes()])
    asset_rsf = pd.concat([asset_rsf, pd.DataFrame([{"collateral_class": "(none)", "factor": nsfr.asset_rsf_factor(None)}])], ignore_index=True)
    inp = WorkbookInputs(
        as_of=as_of, firm=f, data_dir=data, snapshot=snap, evaluation=ev, lcr=L, nsfr=N, stwf=S, rules=rule_rows, lcr_rows=lrows, nsfr_rows=nrows,
        deriv_rows=drows, stwf_rows=srows, records=recs, tables=tables, forecast=forecast, ilst=ilst, ilst_params=_flatten_ilst(ROOT / "config" / "ilst"),
        validation=validation, validation_date=vdate, indicators=ind, audit_records=audit_records, audit_verify=str(vr), meta=meta,
        targets={"lcr": st.lcr_target, "nsfr": st.nsfr_target}, fx_rates=dict(FX_RATES_USD), asset_rsf=asset_rsf,
        manifest_counts={k: int(v) for k, v in snap_entry.get("records", {}).items() if k != "Comments"},
    )
    # The user-entered limit and use-limit settings shown on the Config tab (Decisions D-133 to D-135).
    # They are read through the engine's own loaders, so the tab shows exactly what the engine reads.
    from .. import limits as lim_mod
    from ..ews import status as ews_status, thresholds as ews_thresholds
    from ..ilst import schema as ilst_schema

    inp.limits_cfg = lim_mod.load().data
    inp.use_limit = ews_status.use_limit_settings(ews_thresholds.load().settings)
    inp.use_limit_decision = log.last("MODEL_USE_DECISION")
    inp.ilst_buffer_settings = dict(ilst_schema.load_config().settings.data.get("buffer") or {})
    # Step: the demonstration calibration (D-185) is shown inside the EUC (D-186). It is a stored engine
    # result like the ILST tables: written by `ilst-calibrate-demo`, read here, never computed by the workbook.
    cdir = data / "reports" / "calibration_demo" / as_of
    if (cdir / "summary.json").exists():
        inp.calib_demo = {"summary": json.loads((cdir / "summary.json").read_text())}
        for name in ("fitted_curves", "holdout_test", "before_after", "current_curves"):
            df = _csv(cdir / f"{name}.csv")
            if df is not None:
                inp.calib_demo[name] = df
        # One balance history per module (deposits, wholesale funding, committed facilities; D-186).
        inp.calib_demo["balances"] = {m: df for m in inp.calib_demo["summary"].get("modules", [])
                                      if (df := _csv(cdir / f"balances_{m}.csv")) is not None}
    if with_sources:
        # Traceability below the record (Decision D-116): the source rows and the Python tie-out.
        from .. import sources as src_mod

        inp.sources = src_mod.rebuild_source_rows(as_of, data_dir=data, config_path=config_path)
        inp.source_tie = src_mod.tie_out(inp.sources, recs)
    inp.appendix_fails = appendix_failures(snap, f)
    if evaluation_hook is None:
        inp.notes += check_against_logged_run(inp)
    return inp


#: Validation codes behind each Appendix check column of the Record_Checks tab (Decision D-117).
#: E_INVALID_VALUE is assigned by the column it was raised on (see APPENDIX_INVALID_COLUMN).
APPENDIX_CHECK_CODES: dict[str, tuple[str, ...]] = {
    "product": ("E_PRODUCT_TABLE",),
    "sub_product": ("E_SUBPRODUCT_REQUIRED", "E_SUBPRODUCT_NOT_ALLOWED", "E_SUBPRODUCT_NOT_APPLICABLE"),
    "sub_product2": ("E_SUBPRODUCT2_REQUIRED", "E_SUBPRODUCT2_NOT_APPLICABLE"),
    "counterparty": ("E_COUNTERPARTY_REQUIRED", "E_COUNTERPARTY_NOT_APPLICABLE"),
    "collateral_class": ("E_COLLATERAL_REQUIRED", "E_COLLATERAL_NOT_APPLICABLE", "E_COLLATERAL_VALUE_MISSING", "E_COLLATERAL_CLASS_MISSING"),
    "forward_start": ("E_FORWARD_START_NOT_ALLOWED", "E_FORWARD_START_REQUIRED", "E_FORWARD_START_INCOMPLETE"),
    "maturity_bucket": ("E_BUCKET_TAILORING",),
}
APPENDIX_INVALID_COLUMN = {"sub_product": "sub_product", "counterparty": "counterparty", "collateral_class": "collateral_class",
                           "forward_start_bucket": "forward_start", "maturity_bucket": "maturity_bucket"}


def appendix_failures(snapshot: dict[str, pd.DataFrame], firm: FirmConfig) -> dict[str, set[str]]:
    """Python side of the Record_Checks tab: the record ids failing each Appendix I to IV check.

    Why: the workbook's live Appendix checks are reconciled against the engine's
    own validation (schema.validate), check by check (Decision D-117).
    Inputs: the snapshot and the firm configuration of the date (needed for the
    Appendix IV-b tailoring). Output: check name -> set of failing record ids.
    Example: a record O.W-000007 with no Counterparty where II-b requires one
    gives {"counterparty": {"O.W-000007"}, ...}.
    """
    from .. import schema

    out: dict[str, set[str]] = {k: set() for k in APPENDIX_CHECK_CODES}
    code_to_check = {c: k for k, codes in APPENDIX_CHECK_CODES.items() for c in codes}
    for t, df in snapshot.items():
        if t == "Comments" or df is None or df.empty:
            continue
        for f in schema.validate(t, df, firm, max_per_check=10**9):
            if f.severity != "error" or not f.record_id:
                continue
            k = code_to_check.get(f.code)
            if k is None and f.code == "E_INVALID_VALUE":
                k = APPENDIX_INVALID_COLUMN.get(f.column or "")
            if k is not None:
                out[k].add(f.record_id)
    return out


__all__ = ["WorkbookInputs", "RuleRow", "collect", "build_rule_rows", "WORKBOOK_VERSION"]
