"""Excel workbook (EUC front end): structure, formulas, protection, owner-required texts and - where LibreOffice is
installed - recalculated values that must reconcile to the engine, plus the live-formula proof.

Two data sets are used:
* the short generated test history (``generated`` fixture): calculation tabs only, recalculated and reconciled;
* the shipped full data set (``data/``, 250 dates with every logged run) for the complete workbook on the as-of date
  2026-12-10 and the pre-stress date 2026-10-01. These tests skip with a message when ``data/`` is not populated.

Why it matters to a reviewer:
    The workbook is the independent check on the Python engine (Decision D-109).
    These tests prove the ratio tabs are live formulas (not pasted numbers), that
    rates are looked up from the Rules tab, that only input cells can be edited,
    that after LibreOffice recalculation every reconciliation line passes, and that
    changing an input moves Excel and Python identically (Decision D-113). These
    are the slow tests; run them last.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import openpyxl
import pytest

from liquidity_ews import storage
from liquidity_ews.workbook import build, recalc
from liquidity_ews.workbook.inputs import build_rule_rows, collect

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
AS_OF, PRE_STRESS = "2026-12-10", "2026-10-01"

HAVE_SOFFICE = recalc.soffice_path() is not None
needs_soffice = pytest.mark.skipif(not HAVE_SOFFICE, reason="LibreOffice (soffice) not installed: recalculation tests skipped")


def _shipped(date: str) -> bool:
    """Helper: True when data/ holds the full logged runs for the date."""
    return (DATA / "manifest.json").exists() and (DATA / "snapshots" / date).exists() and (DATA / "results" / "ews" / "ews_status.csv").exists() \
        and (DATA / "results" / "ilst" / date).exists()


needs_shipped = pytest.mark.skipif(not _shipped(AS_OF), reason="shipped data/ not populated (run generate, ratios --all, ews --all, ... see docs/report_tables.md)")

# Felix's tab order (D-128), written out here so the test checks it independently.
EXPECTED_SHEETS = ["README", "Config", "Dashboard", "Forecast", "ILST", "ILST_Daily", "Indicators", "Indicator_History", "Ratio_History", "FR2052a", "LCR", "LCR_Data", "NSFR",
                   "NSFR_Data", "wSTWF", "STWF_Data", "Source_Rows", "Source_Mappings", "Positions", "Customer_Master", "Securities_Master",
                   "Collateral_Master", "Deriv_Data", "Appendix_Lists", "Rules", "Product_Map", "Review", "Model_Inventory", "Issues", "Validation",
                   "Audit", "Record_Checks", "Reconciliation", "Metadata"]
KEY_NAMES = ("LCR", "NSFR", "HQLA", "TNCO", "ASF", "RSF", "OAP")


# ----------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def asof_book(tmp_path_factory):
    """Fixture: the full workbook for the as-of date, recalculated when LibreOffice is installed."""
    if not _shipped(AS_OF):
        pytest.skip("shipped data/ not populated")
    out = tmp_path_factory.mktemp("wb") / f"liquidity_ews_{AS_OF}.xlsx"
    rep = build.generate(AS_OF, out, recalculate=HAVE_SOFFICE)
    return rep


@pytest.fixture(scope="module")
def asof_formulas(asof_book):
    """Fixture: the full workbook opened with its formulas."""
    return openpyxl.load_workbook(asof_book["path"])


# ----------------------------------------------------------------------------- unit
def test_rule_keys_unique_and_cover_engine_lines():
    """Proves that every Rules-tab key is unique and every engine line has a key (Decision D-110)."""
    rows = build_rule_rows()
    keys = [r.key for r in rows]
    assert len(keys) == len(set(keys))
    assert {"XS-H2", "XS-D1", "NSFR-043*RT", "NSFR-071*RT"} <= set(keys)


def test_inject_cached_values_roundtrip(tmp_path):
    """Proves that recalculated values written back into the file can be read again unchanged."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = 2.5, "=A1*2", '=IF(A1>1,"PASS","FAIL")', "=1/0"
    p = tmp_path / "t.xlsx"
    wb.save(p)
    recalc.inject_cached_values(p, {"S": {"A2": 5.0, "A3": "PASS", "A4": "#DIV/0!"}})
    v = openpyxl.load_workbook(p, data_only=True)["S"]
    f = openpyxl.load_workbook(p)["S"]
    assert (v["A2"].value, v["A3"].value, v["A4"].value) == (5.0, "PASS", "#DIV/0!")
    assert f["A2"].value == "=A1*2"


# ----------------------------------------------------------------------------- generated (short) history: calculation tabs
@needs_soffice
def test_calc_tabs_reconcile_on_generated_history(generated, tmp_path):
    """Proves that the calculation tabs, recalculated, reconcile to the engine on the generated test history."""
    data, _ = generated
    d = storage.list_dates(data)[-1]
    inp = collect(d, data_dir=data)
    path, ctx = build.write(inp, tmp_path / "calc.xlsx", with_reports=False)
    vals = recalc.read_values(recalc.recalculate(path, tmp_path / "rc"))
    res = build.verify_values(vals, ctx)
    assert res["n_errors"] == 0, res["errors"][:10]
    assert res["recon_status"] == "PASS", res["recon_fails"][:10]
    assert res["lcr_diff"] < 1e-12 and res["nsfr_diff"] < 1e-12


# ----------------------------------------------------------------------------- shipped data: full workbook
@needs_shipped
def test_sheets_names_and_euc_controls(asof_book, asof_formulas):
    """Proves the tab order, the named ranges and the EUC controls (sheet protection) of the full workbook."""
    wb = asof_formulas
    assert wb.sheetnames == EXPECTED_SHEETS
    for n in KEY_NAMES + ("WSTWF", "RECON_STATUS", "RSF_ADJ"):
        assert n in wb.defined_names, n
    assert wb.defined_names["LCR"].attr_text.startswith("LCR!")
    assert all(ws.sheet_state == "visible" for ws in wb.worksheets)
    for ws in wb.worksheets:
        assert not any(d.hidden for d in ws.row_dimensions.values()), ws.title
        assert not any(d.hidden for d in ws.column_dimensions.values()), ws.title
        assert ws.protection.sheet, f"{ws.title} not protected"
        assert not ws.protection.password, f"{ws.title} protected with a password"
    with zipfile.ZipFile(asof_book["path"]) as z:
        names = z.namelist()
    assert not any("externalLink" in n or n.endswith(".bin") or "vbaProject" in n for n in names)
    assert any(n.startswith("xl/charts/chart") for n in names), "dashboard charts missing"
    # Size budget: about 9 MB since the Positions tab, the masters and the code-style formula layout (D-124 to D-127).
    assert asof_book["size_bytes"] < 12_000_000


@needs_shipped
def test_lcr_nsfr_tabs_are_formulas_only(asof_formulas):
    """Proves that the LCR, NSFR and wSTWF tabs hold formulas only, apart from label columns."""
    wb = asof_formulas
    for sheet, allowed_numeric_cols in (("LCR", {"A"}), ("NSFR", {"F"}), ("wSTWF", {"B"})):
        ws = wb[sheet]
        n_formula = 0
        for row in ws.iter_rows(min_row=5):
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    n_formula += 1
                elif isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                    assert c.column_letter in allowed_numeric_cols, f"pasted number {sheet}!{c.coordinate} = {c.value}"
        assert n_formula > (200 if sheet != "wSTWF" else 100), (sheet, n_formula)


@needs_shipped
def test_data_tabs_look_rates_up_from_rules(asof_formulas):
    """Proves that every rate on the data tabs is a lookup into the Rules tab, not a typed number."""
    wb = asof_formulas
    for sheet, col in (("LCR_Data", "U"), ("NSFR_Data", "T"), ("STWF_Data", "N")):
        ws = wb[sheet]
        vals = [c.value for c in ws[col][5:] if c.value is not None]
        # Formulas are laid out over several lines (D-125); compare them without the layout.
        assert vals and all(isinstance(v, str) and "".join(v.split()).startswith("=INDEX(Rules!") for v in vals), sheet
    lcr_w = [c.value for c in wb["LCR_Data"]["V"][5:] if c.value is not None]
    assert all(v.startswith("=T") and "*U" in v for v in lcr_w)


@needs_shipped
def test_input_cells_unlocked_formula_cells_locked(asof_formulas):
    """Proves that input cells (category, rates) are unlocked and formula cells are locked."""
    ws = asof_formulas["Config"]
    cat = asof_formulas.defined_names["CATEGORY"].attr_text.split("!")[1].replace("$", "")
    oap = asof_formulas.defined_names["OAP"].attr_text.split("!")[1].replace("$", "")
    assert ws[cat].protection.locked is False
    assert ws[oap].protection.locked is True and str(ws[oap].value).startswith("=INDEX(")
    lcr = asof_formulas["LCR"]
    assert all(c.protection.locked for row in lcr.iter_rows(min_row=5) for c in row if isinstance(c.value, str) and c.value.startswith("="))


@needs_shipped
def test_owner_required_texts(asof_formulas):
    """Proves that the texts the owner required (disclaimers, synthetic labels, CFP note) appear on the tabs."""
    def text(sheet):
        """Helper: all cell values of a tab joined into one text."""
        return " ".join(str(c.value) for row in asof_formulas[sheet].iter_rows() for c in row if c.value is not None)

    review = text("Review")
    assert "interim compensating control / conservative parameterization pending empirical backtesting against actual deposit outflow data" in review
    assert "Sign-off status" in review and ("SIGNED OFF - " in review or "NOT YET REVIEWED" in review)
    assert "NOT SIGNED OFF. Nothing on the governance tabs has a real sign-off" in review  # D-129 banner
    assert "Evidence in this log" in review
    mi = text("Model_Inventory")
    assert "Footnote 3 of SR 26-2 carves generative AI and agentic AI out of its scope" in mi
    assert "internal AI / end-user-computing (EUC) risk controls rather than SR 26-2" in mi
    assert "SR 10-6" in mi and "para 15" in mi and "Meets the SR 26-2 model definition" in mi
    assert "interim compensating control / conservative parameterization pending empirical backtesting" in mi
    issues = text("Issues")
    assert "FND-01" in issues and "structural separation before production sign-off" in issues and "OPEN" in issues
    readme = text("README")
    assert "Data: synthetic (fictional bank)" in readme and "UNCALIBRATED" in readme and "NOT FOR REGULATORY REPORTING" not in readme


@needs_shipped
def test_dashboard_ratios_reference_formula_tabs(asof_formulas):
    """Proves that the Dashboard headline ratios are links (=LCR, =NSFR, ...) to the formula tabs."""
    ws = asof_formulas["Dashboard"]
    vals = {str(c.value) for row in ws.iter_rows(max_col=3) for c in row}
    assert {"=LCR", "=NSFR", "=HQLA", "=TNCO", "=RECON_STATUS"} <= vals


@needs_shipped
@needs_soffice
def test_recalculated_asof_workbook_reconciles(asof_book):
    """Proves that the full as-of workbook recalculates with no Excel errors and every reconciliation line passes."""
    r = asof_book
    assert r["recalculated"]
    assert r["n_errors"] == 0, r["errors"][:10]
    assert r["recon_status"] == "PASS", r["recon_fails"][:10]
    assert r["lcr_diff"] < 1e-12 and r["nsfr_diff"] < 1e-12
    assert r["max_usd_diff"] <= 1e-8
    # cached values were written into the delivered file (Protected View / viewers without a calc engine)
    v = openpyxl.load_workbook(r["path"], data_only=True)
    assert abs(v["LCR"][v.defined_names["LCR"].attr_text.split("!")[1].replace("$", "")].value - r["lcr_engine"]) < 1e-12
    assert v["Reconciliation"]["D5"].value == "PASS"


@needs_shipped
@needs_soffice
def test_pre_stress_workbook_reconciles(tmp_path):
    """Proves the same for the pre-stress date 2026-10-01."""
    if not _shipped(PRE_STRESS):
        pytest.skip(f"no ILST results for {PRE_STRESS}")
    r = build.generate(PRE_STRESS, tmp_path / "pre.xlsx")
    assert r["n_errors"] == 0, r["errors"][:10]
    assert r["recon_status"] == "PASS", r["recon_fails"][:10]
    assert r["lcr_diff"] < 1e-12 and r["nsfr_diff"] < 1e-12


@needs_shipped
@needs_soffice
def test_live_formula_proof(asof_book):
    """Proves that changing the category to I and shocking two rates moves the Excel LCR and NSFR exactly as the Python engine."""
    from liquidity_ews.workbook.whatif import live_formula_proof

    pr = live_formula_proof(AS_OF, asof_book["path"], asof_book["ctx"], category="I")
    cat, rates = pr["category"], pr["rates"]
    assert cat["excel"]["oap"] == 1 and cat["excel"]["rsf_adjustment"] == 1
    assert cat["pass"], cat
    assert rates["pass"], rates
    # the change actually moved the ratios
    assert abs(cat["excel"]["lcr"] - pr["base"]["lcr"]) > 0.05
    assert abs(rates["excel"]["nsfr"] - pr["base"]["nsfr"]) > 0.001


@needs_shipped
def test_cli_no_recalc(tmp_path):
    """Proves that the workbook command writes a file with --no-recalc and returns success."""
    from liquidity_ews.cli import main

    out = tmp_path / "cli.xlsx"
    assert main(["workbook", "--date", AS_OF, "--out", str(out), "--no-recalc"]) == 0
    assert out.exists()
