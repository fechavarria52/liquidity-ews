"""Traceability below the FR 2052a record: source rows, Appendix I to IV checks and the Record_Checks tab.

Why it matters to a reviewer:
    Every data element of the EUC must be traceable (Decisions D-116 to D-118).
    These tests prove that each record's amounts can be rebuilt from the rows
    the generator added into it, that the rebuild is refused when it would not
    belong to the stored data, that the engine's Appendix checks catch a broken
    classification, and that the workbook's live formulas flag a record whose
    amount or counterparty no longer agrees with its sources or Appendix II-b.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from liquidity_ews import sources, storage, vocab
from liquidity_ews.workbook import build, recalc
from liquidity_ews.workbook.inputs import appendix_failures, collect

HAVE_SOFFICE = recalc.soffice_path() is not None


def _needs_cp(pid: str) -> bool:
    """True when Appendix II-b requires a Counterparty for the product."""
    return vocab.products_by_pid()[pid]["counterparty_required"] == "Y"


def _records(snap: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """All records of a snapshot in one frame with a ``table`` column (Comments excluded)."""
    return pd.concat([d.assign(table=t) for t, d in snap.items() if t != "Comments"], ignore_index=True)


def test_every_record_ties_out_to_its_source_rows(generated):
    """Proves that every record of the last test date equals the sum of its source rows, rounded to 0.01."""
    data, _ = generated
    d = storage.list_dates(data)[-1]
    src = sources.rebuild_source_rows(d, data_dir=data)
    recs = _records(storage.read_snapshot(data, d))
    tie = sources.tie_out(src, recs)
    assert len(tie) == len(recs)
    assert tie["ties"].all()
    assert (tie["n_sources"] >= 1).all()
    assert set(src["record_id"]) <= set(recs["record_id"]) | {"(below 0.01 floor, not reported)"}


def test_tie_out_flags_a_changed_amount(generated):
    """Proves that a record whose reported amount moved by more than 0.005 no longer ties out."""
    data, _ = generated
    d = storage.list_dates(data)[-1]
    src = sources.rebuild_source_rows(d, data_dir=data)
    recs = _records(storage.read_snapshot(data, d))
    i = recs.index[recs["table"] == "O.D"][0]
    recs.loc[i, "maturity_amount"] += 0.01
    tie = sources.tie_out(src, recs)
    assert not tie.loc[tie["record_id"] == recs.at[i, "record_id"], "ties"].item()
    assert tie["ties"].sum() == len(recs) - 1


def test_rebuild_refused_when_hash_differs(generated, tmp_path):
    """Proves that source rows are refused when the rebuilt snapshot does not match the manifest's hash."""
    data, manifest = generated
    d = storage.list_dates(data)[-1]
    fake = json.loads(json.dumps(manifest))
    for s in fake["snapshots"]:
        if s["date"] == d:
            s["snapshot_sha256"] = "0" * 64
    (tmp_path / "manifest.json").write_text(json.dumps(fake))
    with pytest.raises(sources.SourceRowsError):
        sources.rebuild_source_rows(d, data_dir=tmp_path)


def test_appendix_failures_clean_and_broken(generated, firm):
    """Proves that the engine's Appendix checks find nothing on clean data and catch a missing required counterparty (II-b)."""
    data, _ = generated
    d = storage.list_dates(data)[-1]
    snap = storage.read_snapshot(data, d)
    assert not set().union(*appendix_failures(snap, firm).values())
    t = next(t for t, df in snap.items() if t != "Comments" and "counterparty" in df.columns and df["product"].map(_needs_cp).any())
    df = snap[t].copy()
    j = df.index[df["product"].map(_needs_cp)][0]
    rid = df.at[j, "record_id"]
    df.loc[j, "counterparty"] = None
    snap[t] = df
    fails = appendix_failures(snap, firm)
    assert rid in fails["counterparty"]


@pytest.mark.skipif(not HAVE_SOFFICE, reason="LibreOffice (soffice) not installed: recalculation tests skipped")
def test_record_checks_tab_passes_and_flags_breaks(generated, tmp_path):
    """Proves that Record_Checks passes every record on clean data and flags a changed source amount and a removed counterparty."""
    data, _ = generated
    d = storage.list_dates(data)[-1]
    inp = collect(d, data_dir=data)
    path, ctx = build.write(inp, tmp_path / "clean.xlsx", with_reports=False)
    vals = recalc.read_values(recalc.recalculate(path, tmp_path / "rc"))
    res = build.verify_values(vals, ctx)
    assert res["n_errors"] == 0 and res["recon_status"] == "PASS", res["recon_fails"][:5]
    rc = vals["Record_Checks"]
    n = len(inp.records)
    assert all(rc[f"O{r}"] == "PASS" for r in range(6, 6 + n))
    # Every data-tab amount is a formula over the FR2052a cells and agrees with the engine (D-121).
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True)
    for sheet, amount_col, check_col in (("LCR_Data", 18, "Z"), ("NSFR_Data", 17, "W"), ("Deriv_Data", 10, "P"), ("STWF_Data", 12, "Q")):
        cells = [row[amount_col - 1] for row in wb[sheet].iter_rows(min_row=6, values_only=True) if row[2]]
        assert cells and all(isinstance(c, str) and "FR2052a!" in c for c in cells), sheet
        checks = [v for k, v in vals[sheet].items() if k.startswith(check_col) and k[len(check_col):].isdigit() and int(k[len(check_col):]) >= 6]
        assert checks and all(v == "PASS" for v in checks), sheet

    # Break one record two ways on the FR2052a tab input: amount +1.00 and its required counterparty removed.
    recs = inp.records.sort_values(["table", "record_id"]).reset_index(drop=True)
    i = int(recs.index[recs["product"].map(_needs_cp) & (recs["maturity_amount"].notna())][0])
    rid = recs.at[i, "record_id"]
    m = inp.records["record_id"] == rid
    inp.records.loc[m, "counterparty"] = None
    # The counterparty now comes from the front-office rows (D-122): remove it there as well.
    inp.sources.loc[inp.sources["record_id"] == rid, "key:counterparty"] = None
    # The FR2052a amounts are built from Source_Rows (D-120), so the amount break goes into a source row.
    j = inp.sources.index[inp.sources["record_id"] == rid][0]
    inp.sources.loc[j, "maturity_amount"] += 1.0
    path2, _ = build.write(inp, tmp_path / "broken.xlsx", with_reports=False)
    rc2 = recalc.read_values(recalc.recalculate(path2, tmp_path / "rc2"))["Record_Checks"]
    r = 6 + i
    assert rc2[f"B{r}"] == rid
    assert rc2[f"G{r}"] == "FAIL"  # counterparty (II-b)
    assert rc2[f"R{r}"] == "FAIL"  # source-built amount no longer matches the stored file
    assert rc2[f"O{r}"] == "FAIL"
    # Break the mapping inside the workbook: an unknown product code on one source row shows UNMAPPED,
    # its record's fields no longer match the stored file and the row no longer matches its record (D-122).
    wb3 = openpyxl.load_workbook(path)
    ws = wb3["Source_Rows"]
    pos = wb3["Positions"]  # the raw booking extract, in the same row order as Source_Rows (D-127)
    pcol = next(c.column_letter for c in pos[5] if c.value == "Product code (product catalog)")
    rid3 = ws["B6"].value
    pos[f"{pcol}6"] = "PRD-9999"  # the record's first source row: the record itself changes
    # A later row of a record with several rows: the record keeps its fields, the row no longer matches them.
    k = next(r for r in range(8, ws.max_row + 1) if ws[f"B{r}"].value == ws[f"B{r - 1}"].value)
    pos[f"{pcol}{k}"] = "PRD-9999"
    path3 = tmp_path / "unmapped.xlsx"
    wb3.save(path3)
    v3 = recalc.read_values(recalc.recalculate(path3, tmp_path / "rc3"))
    # The unknown code maps to no table, so the row's table shows UNMAPPED (its other fields then return blank).
    assert v3["Source_Rows"][f"{ctx.refs['srcf_col:table']}6"] == "UNMAPPED"
    r3 = 6 + int(recs.index[recs["record_id"] == rid3][0])
    assert v3["Record_Checks"][f"T{r3}"] == "FAIL"
    assert v3["Source_Rows"][f"{ctx.refs['srck_col:key_ok']}{k}"] == "FAIL"


def test_front_office_mappings_reproduce_every_stored_field(generated):
    """Proves that the front-office masters, codes and dates, put through the EUC mapping tables and bucket rule, give back every stored FR 2052a field."""
    from liquidity_ews import source_codes as sc

    data, _ = generated
    d = storage.list_dates(data)[-1]
    src = sources.rebuild_source_rows(d, data_dir=data)
    fo = sc.front_office_frame(src, d)
    # No liquidity classification in the source rows: no key fields, no table, no counterparty or collateral class.
    assert not any(c.startswith("key:") or c in ("table", "counterparty", "collateral_class", "product") for c in fo.rows.columns)
    # Many to one: some FR 2052a products have several front-office product codes, some classes several asset types.
    assert fo.products.groupby("pid").size().max() > 1
    assert fo.securities.groupby("asset_type").size().shape[0] > fo.securities["asset_type"].map(dict(zip(sc.asset_types()["asset_type"], sc.asset_types()["collateral_class"]))).nunique()
    der = sc.derive_fields(fo, d)
    for f in sc.DERIVED_ORDER:
        exp = src["table"] if f == "table" else src[f"key:{f}"]
        got = der[f]
        bad = [i for i, (a, b) in enumerate(zip(exp, got)) if (None if sc._blank(a) else a) != (None if sc._blank(b) else b)]
        assert not bad, (f, bad[:3])


@pytest.mark.skipif(not HAVE_SOFFICE, reason="LibreOffice (soffice) not installed: recalculation tests skipped")
def test_every_formula_column_holds_one_formula(generated, tmp_path):
    """Proves that in the record-level tabs each column is all values or one formula (row numbers aside), with no bare ="" cells (D-126)."""
    import re

    import openpyxl

    data, _ = generated
    d = storage.list_dates(data)[-1]
    path, _ = build.write(collect(d, data_dir=data), tmp_path / "cols.xlsx", with_reports=False)
    wb = openpyxl.load_workbook(path)
    for sheet in ("FR2052a", "Source_Rows", "Record_Checks", "LCR_Data", "NSFR_Data", "Deriv_Data", "STWF_Data", "Collateral_Master"):
        ws = wb[sheet]
        for c in range(1, ws.max_column + 1):
            forms, values = set(), 0
            for r in range(6, ws.max_row + 1):
                v = ws.cell(r, c).value
                if isinstance(v, str) and v.startswith("="):
                    assert v != '=""', (sheet, c, r)
                    # Row-relative references (A6 in row 6) become A#; the sheet name FR2052a is protected first.
                    forms.add(re.sub(rf"(?<![A-Za-z0-9_])(\$?[A-Z]{{1,3}}){r}(?!\d)", r"\1#", v.replace("FR2052a!", "FRTAB!")))
                elif v is not None:
                    values += 1
            assert not (forms and values) and len(forms) <= 1, (sheet, ws.cell(5, c).value, len(forms), values)


def test_tab_rename_rewrites_references_outside_text():
    """Proves that numbering the tabs rewrites tab references in formulas but not inside quoted text or longer names."""
    from liquidity_ews.workbook.tab_names import DISPLAY_NAMES, _rename_refs, _rename_text

    f = 'IF(Source_Rows!A1="LCR!x", SUM(\'Ratio_History\'!B5, LCR!D3), XLCR!A1)'
    assert _rename_refs(f, DISPLAY_NAMES) == "IF('17 Source Rows'!A1=\"LCR!x\", SUM('09 Ratios History'!B5, '11 LCR'!D3), XLCR!A1)"
    assert _rename_text("See Source_Rows and the LCR tab", DISPLAY_NAMES) == "See 17 Source Rows and the LCR tab"
    assert len(set(DISPLAY_NAMES.values())) == len(DISPLAY_NAMES) and all(len(v) <= 31 for v in DISPLAY_NAMES.values())


def _workbook_status(rules: pd.DataFrame, met: pd.DataFrame, ind: str, manual: bool, extra: list[str]) -> str:
    """Helper: the Indicators tab's status formulas (columns K to O and Q to S) replayed in Python for one indicator and date."""
    vals = dict(zip(met["metric"], met["value"]))
    present = set(met["metric"])
    worst = -1
    for t in rules.to_dict("records"):
        x = vals.get(t["metric"])
        if x is None or x != x:
            continue
        fires = {"<": x < t["value"], "<=": x <= t["value"], ">": x > t["value"], ">=": x >= t["value"]}.get(t["op"], x == t["value"])
        if not fires:
            continue
        st = t["status"]
        if st == "BREACH" and isinstance(t.get("requires"), str) and t["requires"]:
            flag = vals.get(t["requires"], 1.0) if t["requires"] in present else 1.0
            st = "BREACH" if flag == flag and flag >= 1 else "RED"
        worst = max(worst, ["GREEN", "AMBER", "RED", "BREACH"].index(st))
    if worst >= 0:
        return ["GREEN", "AMBER", "RED", "BREACH"][worst]
    used = set(rules["metric"]) | set(extra)
    if any(m in used and v == v for m, v in vals.items()):
        return "GREEN"
    return "NOT_PROVIDED" if manual else "N/A"


def test_indicator_formula_logic_matches_engine_on_every_date():
    """Proves that the Indicators tab's status logic gives the engine's status for every indicator on every date of the history."""
    from liquidity_ews.ews.thresholds import load

    try:
        from liquidity_ews.report_tables import ROOT

        inp = collect(storage.list_dates(ROOT / "data")[-1])
    except Exception as exc:  # noqa: BLE001 - shipped results are optional in a fresh clone
        pytest.skip(f"shipped results not available: {exc}")
    ts = load()
    th = inp.tables["thresholds"]
    mh = inp.tables["ews_metrics_history"]
    sh = inp.tables["ews_status_history"]
    metrics = {k: g for k, g in mh.groupby(["date", "indicator_id"])}
    bad = []
    for rec in sh.to_dict("records"):
        ind = rec["indicator_id"]
        if ind not in ts.indicator_ids():
            continue
        spec = ts.indicator(ind)
        met = metrics.get((rec["date"], ind), mh.iloc[0:0])
        got = _workbook_status(th[th["indicator_id"] == ind], met, ind, spec.get("source") == "manual", spec.get("available_metrics") or [])
        # The formulas rebuild the threshold logic only, so compare with the status
        # before the deposit-baseline use limit (D-158, D-161). pandas reads the
        # status word "N/A" from CSV as a missing value.
        raw = rec.get("status_raw")
        exp = raw if isinstance(raw, str) else (rec["status"] if isinstance(rec["status"], str) else "N/A")
        if got != exp:
            bad.append((rec["date"], ind, exp, got))
    assert not bad, bad[:10]


@pytest.mark.skipif(not HAVE_SOFFICE, reason="LibreOffice (soffice) not installed: recalculation tests skipped")
def test_config_limit_formulas_match_engine(generated, tmp_path):
    """Proves that the Config tab's limit, buffer concentration and use-limit formulas give the engine's statuses for blank, within, breach, floor, missing-metric, not-tested, zero-limit, spaces-only owner and bad-date cases (D-133, D-134, D-139)."""
    import copy
    from pathlib import Path

    import openpyxl

    from liquidity_ews import limits as LIM
    from liquidity_ews.ilst import concentration as CONC

    data, _ = generated
    d = storage.list_dates(data)[-1]
    inp = collect(d, data_dir=data)
    cfg = copy.deepcopy(inp.limits_cfg)
    lims = cfg["limits"]
    # Illustrative test values only (not limits): a ceiling breached, an approved ceiling met,
    # a floor breached, a limit whose metric is missing, and one limit set blank (the shipped file carries
    # the owner's values since D-165, so the blank case is made here).
    lims[0].update(value=0.01, escalation="Treasurer, then ALCO")
    lims[1].update(value=0.99, owner="Treasurer", approval_date="2026-12-01")
    lims[2].update(value=0.50, direction="min")
    lims[3].update(value=0.20)
    # An owner of spaces only is blank to the engine (NOT APPROVED); a zero ceiling with a zero metric has utilization 0.
    lims[4].update(owner="   ", approval_date="2026-12-01")
    lims[6].update(value=0.0, direction="max", owner="Treasurer", approval_date="2026-12-01")
    lims[5].update(value=None, owner="", approval_date="", escalation="")
    metrics = {lims[0]["metric"]: 0.30, lims[1]["metric"]: 0.20, lims[2]["metric"]: 0.30, lims[4]["metric"]: 1000.0, lims[6]["metric"]: 0.0}
    inp.limits_cfg = cfg
    asof = LIM.evaluate(metrics, LIM.LimitSet(Path("test.yaml"), cfg, ""), d)
    # A date that is not YYYY-MM-DD makes the engine refuse the file, so that limit has no engine row to tie to.
    lims[7].update(value=0.50, owner="Treasurer", approval_date="2026-13-01")
    with pytest.raises(LIM.LimitError):
        LIM.check_entry(lims[7], "test")
    inp.tables["limits_asof"] = asof[asof["limit_id"] != lims[7]["id"]].reset_index(drop=True)
    bcl = cfg["buffer_concentration"]["limits"]
    bcl[0]["value"] = 0.05
    st = {"treatment": "exclude_excess", "limits": bcl}
    h = pd.DataFrame({"record_id": ["R1", "R2", "R3"], "diversification_exempt": [False, False, True], "buffer_value": [300.0, 100.0, 600.0]})
    attrs = pd.DataFrame({"record_id": ["R1", "R2"], "security_id": ["S1", "S2"], "issuer": ["I1", "I2"], "issuer_group": ["G1", "G2"],
                          "sector": ["Corp", "Corp"], "region": ["NA", "NA"], "currency": ["USD", "USD"], "weight": [1.0, 1.0]})
    tested = CONC.assess(h, 1000.0, attrs, st, scenario="IDIOSYNCRATIC")["rows"]
    untested = CONC.assess(h, 1000.0, None, st, scenario="MARKET_WIDE")["rows"]
    inp.tables["ilst_buffer_concentration"] = pd.concat([tested, untested], ignore_index=True)
    path, ctx = build.write(inp, tmp_path / "limits.xlsx", with_reports=False)
    # Type FALSE into the use-limit "on" cell, as a reviewer would; the file still says TRUE.
    wb = openpyxl.load_workbook(path)
    wb["Config"][ctx.refs["config.use_limit_enabled"].split("!")[1].replace("$", "")] = False
    edited = tmp_path / "limits_whatif.xlsx"
    wb.save(edited)
    vals = recalc.read_values(recalc.recalculate(edited, tmp_path / "rc"))
    res = build.verify_values(vals, ctx)
    assert res["n_errors"] == 0, res["errors"][:5]
    assert res["recon_status"] == "PASS", res["recon_fails"][:5]
    got = set(vals["Config"].values())
    assert {LIM.BREACH, LIM.WITHIN, LIM.PLACEHOLDER, LIM.NOT_AVAILABLE, LIM.APPROVED, CONC.NOT_TESTED} <= got
    from liquidity_ews.workbook.calc_sheets import REFUSED_DATE

    def cell(ref):
        return vals["Config"].get(ref.split("!")[1].replace("$", ""))

    row = {k: int(ctx.refs[f"limit.{lims[k]['id']}.status"].split("$")[-1]) for k in (4, 6, 7)}
    assert vals["Config"][f"M{row[7]}"] == REFUSED_DATE
    assert vals["Config"][f"M{row[4]}"] == LIM.NOT_APPROVED
    assert vals["Config"][f"N{row[6]}"] == LIM.WITHIN and vals["Config"][f"O{row[6]}"] == 0
    # Section C: the state keys on the file value, so the typed FALSE shows only on the what-if line.
    if inp.use_limit.get("enabled") is True:
        assert cell(ctx.refs["config.use_limit_state"]) == "ON"
        assert "UNAPPROVED" not in cell(ctx.refs["config.use_limit_state"])
        assert cell(ctx.refs["config.use_limit_whatif"]) != "ON"
    # A blank limit value stays an empty, unlocked input cell (never 0).
    ws = openpyxl.load_workbook(path)["Config"]
    r = int(ctx.refs[f"limit.{lims[5]['id']}.status"].split("$")[-1])
    assert ws[f"I{r}"].value is None and ws[f"I{r}"].protection.locked is False
