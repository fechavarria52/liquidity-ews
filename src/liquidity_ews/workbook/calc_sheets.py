"""Calculation tabs: Config, Rules, FR2052a, the match-row data tabs, LCR, NSFR, wSTWF.

Plain-English summary:
    Writes the spreadsheet tabs that recompute the ratios with live Excel
    formulas. Inputs a reviewer may change (category, rates, FX) sit on Config and
    Rules; every amount on the LCR, NSFR and wSTWF tabs is a formula over the data
    tabs, laid out in the order of the rule (§249.20 to §249.30 for the LCR,
    §249.100 to §249.107 for the NSFR, FR Y-15 Schedule G for wSTWF).

Regulatory basis:
    The cites shown on each line (``c.line(..., cite, ...)``) are the same as the
    engine's. Only the assignment of a record to a rule is taken from the engine
    (Decision D-109); rates come from the Rules tab, which is built from the
    reference CSVs. Rate keys: Decision D-110.

How it fits:
    Called by build.py; each line registers its engine value with ``ctx.rec`` for
    the Reconciliation tab (recon_sheet.py).

Details:

Every number on the LCR / NSFR / wSTWF tabs is a live formula over the data tabs
and the Rules / Config inputs. Data tabs hold the FR 2052a records and the
engine's match rows (rule id, component, amount the rule weights); their
USD amounts, rates and weighted amounts are formulas (FX from Config, rate from
Rules). Each calculation line registers its engine counterpart for the
Reconciliation tab (``ctx.recon``).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink

from .. import lcr as lcr_mod
from .. import limits as LIM
from ..ilst import concentration as CONC
from ..config import (ADJ_PCT_CAT1_2, ADJ_PCT_CAT3_GE75, ADJ_PCT_CAT3_LT75, ADJ_PCT_CAT4_GE50, WSTWF_CAT4_THRESHOLD_BN,
                      WSTWF_DAILY_THRESHOLD_BN)
from ..stwf import CATEGORY_OF_ITEM, COLUMNS, WEIGHTS
from .inputs import WorkbookInputs
from .styles import (FONT, F_INT, F_NUM4, F_PCT, F_RATE, F_USD, Writer, cf_fill, get_column_letter, pass_fail, print_setup, protect, word_fills)


@dataclass
class ReconRow:
    """One line of the Reconciliation tab: area, item, cite, the Excel cell reference and the engine value to compare."""
    area: str
    item: str
    cite: str
    excel: str  # formula reference, e.g. "LCR!$D$10"
    engine: Any
    kind: str  # usd | ratio | count | text | rate


@dataclass
class Ctx:
    """Build context shared by all tab writers: the workbook, the inputs, cell references and named ranges, and the reconciliation lines collected so far."""
    wb: Workbook
    inp: WorkbookInputs
    refs: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    recon: list[ReconRow] = field(default_factory=list)
    ranges: dict[str, str] = field(default_factory=dict)
    #: Front-office source rows (from :func:`liquidity_ews.source_codes.front_office_frame`), None without sources.
    fo: Any = None
    #: Source_Rows columns: (kind, key, header, column letter); set by trace_sheets.plan_source_ranges.
    src_layout: list = field(default_factory=list)
    #: The stored FR 2052a records indexed by record id (built on first use by _desc_cells).
    rec_by_id: Any = None

    def rec(self, area: str, item: str, cite: str, ref: str, engine: Any, kind: str = "usd") -> None:
        """Register one Excel result cell against its Python engine value for the Reconciliation tab."""
        self.recon.append(ReconRow(area, item, cite, ref, engine, kind))


def A(sheet: str, col: str, row: int) -> str:
    """Absolute cell reference text. Example: ``A("LCR", "D", 10)`` gives ``LCR!$D$10``."""
    return f"{sheet}!${col}${row}"


def rng(sheet: str, col: str, r0: int, r1: int) -> str:
    """Absolute single-column range text. Example: ``rng("Rules", "B", 6, 300)`` gives ``Rules!$B$6:$B$300``."""
    return f"{sheet}!${col}${r0}:${col}${r1}"


def _fx_cur(c: Any) -> str:
    """Currency code of a record, USD when blank."""
    return c if isinstance(c, str) and c else "USD"


# ============================================================================ Config
# Category lookup on the Config tab: OAP (outflow adjustment percentage,
# §249.30(c)) and RSF adjustment (§249.105(b)) by firm category and average wSTWF.
# The Table 1 percentages and the $75bn / $50bn thresholds are read from
# ``reference/regulatory_parameters.csv`` through the same constants the engine
# uses (config.py), so the workbook and the engine cannot drift apart. Reviewers
# may change them on the Config tab only as a what-if. The 1.00 in the last row is
# not a Table 1 value: it is the internal LCR / NSFR-equivalent of Decision D-45,
# the same 1.0 that lcr.py and nsfr.py use for a firm that is not subject.
CATEGORY_TABLE = [
    # key, description, OAP (249.30(c)), RSF adj (249.105(b)), subject
    ("I", "Category I (U.S. G-SIB BHC)", ADJ_PCT_CAT1_2, ADJ_PCT_CAT1_2, "Y"),
    ("II", "Category II", ADJ_PCT_CAT1_2, ADJ_PCT_CAT1_2, "Y"),
    ("III>=75", f"Category III, average wSTWF >= ${WSTWF_DAILY_THRESHOLD_BN:g}bn (or consolidated subsidiary of such a firm)",
     ADJ_PCT_CAT3_GE75, ADJ_PCT_CAT3_GE75, "Y"),
    ("III<75", f"Category III, average wSTWF < ${WSTWF_DAILY_THRESHOLD_BN:g}bn", ADJ_PCT_CAT3_LT75, ADJ_PCT_CAT3_LT75, "Y"),
    ("IV>=50", f"Category IV, average wSTWF >= ${WSTWF_CAT4_THRESHOLD_BN:g}bn", ADJ_PCT_CAT4_GE50, ADJ_PCT_CAT4_GE50, "Y"),
    ("IV<50", f"Category IV, average wSTWF < ${WSTWF_CAT4_THRESHOLD_BN:g}bn: not subject (§249.1(b)(1)(i)(E)); "
              "internal LCR/NSFR-equivalent at 100% (D-45)", 1.00, 1.00, "N"),
]


def sheet_config(ctx: Ctx) -> None:
    """Write the Config tab: firm category, OAP and RSF adjustment lookup (inputs a reviewer may change for a what-if), FX rates and tolerances."""
    inp = ctx.inp
    f = inp.firm
    ws = ctx.wb.create_sheet("Config")
    w = Writer(ws)
    w.title("Config - firm parameters and category lookups", f"As of {inp.as_of} - {f.name}",
            "Yellow cells are inputs. Changing the category, average wSTWF or reserve requirement flows through the LCR / NSFR formulas. "
            "The engine's config/firm.yaml stays the system of record; edits here are what-ifs.")
    w.header(5, 2, ["Parameter", "Value", "Unit / note", "Cite"])
    rows = [
        ("name", "Firm", f.name, "engine", None, "synthetic firm", ""),
        ("category", "Category", f.category, "input", None, "I, II, III or IV", "12 CFR 252.5 / 238.10"),
        ("entity", "Entity type", f.entity_type, "input", None, "BHC or IHC (ILST: 252.35 / 252.157)", ""),
        ("wstwf", "Average weighted short-term wholesale funding", f.avg_wstwf_bn, "input", "#,##0.0", "USD billions (four-quarter average, FR Y-15)", "§249.3"),
        ("sub75", "Consolidated subsidiary of a Category III firm with wSTWF >= $75bn", "Y" if f.is_consolidated_sub_of_cat3_ge75 else "N", "input", None, "Y / N", "§249.30(c); §249.105(b)"),
        ("rbr", "Reserve balance requirement", f.reserve_balance_requirement_mn, "input", F_USD, "USD millions; deducted from Level 1 only when the flag below is TRUE", "§249.21(b)(1); Reg D §204.5"),
        # Q-014 (Decision D-144): FR 2052a I.A.3 is reported net of the requirement, so the engine deducts it
        # only when the firm says its I.A.3 input is gross. The flag comes from config/firm.yaml.
        ("ia3gross", "FR 2052a I.A.3 reported gross of the reserve requirement", bool(f.ia3_reported_gross_of_reserve_requirement), "input", None,
         "TRUE or FALSE (config/firm.yaml ia3_reported_gross_of_reserve_requirement); FR 2052a defines I.A.3 net, so FALSE; Y counts as TRUE", "§249.21(b)(1), (f)(1); D-144"),
        ("rbr_ded", "Reserve balance requirement deducted from Level 1", None, "formula", F_USD, "formula IF(flag above, requirement, 0); feeds LCR line lcr.rbr", "§249.21(b)(1), (f)(1); D-144, D-139"),
        ("lcr_target", "Internal LCR target", inp.targets["lcr"], "input", F_PCT, "config/forecast.yaml internal_targets (illustrative)", "internal"),
        ("nsfr_target", "Internal NSFR target", inp.targets["nsfr"], "input", F_PCT, "illustrative", "internal"),
    ]
    r = 6
    pos: dict[str, int] = {}
    for key, label, val, kind, fmt, note, cite in rows:
        w.put(r, 2, label)
        w.put(r, 3, val, kind, fmt)
        w.put(r, 4, note, "note")
        w.put(r, 5, cite)
        pos[key] = r
        r += 1
    # Step: the deduction row is a formula over the two rows above it, written once their rows are known (D-133).
    # The flag is read as TRUE when it holds TRUE (or the text TRUE or Y), else as FALSE, so a typed "Y" cannot give
    # #VALUE! in the LCR; a blank is FALSE, as the engine's bool() of a blank YAML key (Decision D-139).
    flag = f"$C${pos['ia3gross']}"
    w.put(pos["rbr_ded"], 3, f'=IF(OR({flag}=TRUE,UPPER(TRIM({flag}&""))="TRUE",UPPER(TRIM({flag}&""))="Y"),$C${pos["rbr"]},0)', "formula", F_USD)
    t0 = r + 10  # category table start (header)
    tk, td, toap, trsf, tsub = (rng("Config", c, t0 + 1, t0 + len(CATEGORY_TABLE)) for c in "BCDEF")
    for j, k in enumerate(("key", "oap", "rsfadj", "subject", "label", "freq")):
        pos[k] = r + 2 + j
    # Reading tip: ``lambda k: ...`` is a one-line function without a name; here C("category")
    # gives the absolute cell address of the category input, for example "$C$7".
    C = lambda k: f"$C${pos[k]}"  # noqa: E731
    derived = [
        ("key", "Category lookup key", f'=IF(OR({C("category")}="I",{C("category")}="II"),{C("category")},IF({C("category")}="III",'
                                         f'IF(OR({C("wstwf")}>={WSTWF_DAILY_THRESHOLD_BN:g},{C("sub75")}="Y"),"III>=75","III<75"),'
                                         f'IF({C("wstwf")}>={WSTWF_CAT4_THRESHOLD_BN:g},"IV>=50","IV<50")))', None,
         f"thresholds: >= ${WSTWF_DAILY_THRESHOLD_BN:g}bn / >= ${WSTWF_CAT4_THRESHOLD_BN:g}bn (D-11)", "§249.30(c); §249.105(b)"),
        ("oap", "LCR outflow adjustment percentage (OAP)", f"=INDEX({toap},MATCH({C('key')},{tk},0))", F_PCT, "from the lookup table below", "§249.30(c) Table 1"),
        ("rsfadj", "NSFR RSF adjustment percentage", f"=INDEX({trsf},MATCH({C('key')},{tk},0))", F_PCT, "from the lookup table below", "§249.105(b) Table 1"),
        ("subject", "Subject to the LCR / NSFR (Y/N)", f"=INDEX({tsub},MATCH({C('key')},{tk},0))", None, "N: internal LCR/NSFR-equivalent at 100% (D-45)", "§249.1(b)(1)(i)"),
        ("label", "Ratio label", f'=IF({C("subject")}="Y","Regulatory LCR / NSFR","Internal LCR-/NSFR-equivalent (firm not subject)")', None, "", ""),
        ("freq", "LCR calculation frequency", f'=IF({C("subject")}="N","n/a",IF({C("category")}="IV","last business day of each month","each business day"))', None, "", "§249.10(a)"),
    ]
    w.section(r + 1, "Derived from the category (formulas)", 4, 2)
    r += 2
    for key, label, formula, fmt, note, cite in derived:
        w.put(r, 2, label)
        w.put(r, 3, formula, "formula", fmt)
        w.put(r, 4, note, "note")
        w.put(r, 5, cite)
        assert pos[key] == r
        r += 1
    assert r <= t0 - 1, (r, t0)
    w.section(t0 - 1, "Adjustment percentage lookup (12 CFR 249.30(c) Table 1 and 249.105(b) Table 1)", 5, 2)
    w.header(t0, 2, ["Key", "Description", "LCR OAP", "NSFR RSF adjustment", "Subject (Y/N)"])
    for i, (k, d, o, s, sub) in enumerate(CATEGORY_TABLE, start=1):
        w.put(t0 + i, 2, k)
        w.put(t0 + i, 3, d, wrap=True)
        w.put(t0 + i, 4, o, "input", F_PCT)
        w.put(t0 + i, 5, s, "input", F_PCT)
        w.put(t0 + i, 6, sub, "input")
    fx0 = t0 + len(CATEGORY_TABLE) + 3
    w.section(fx0 - 1, "FX rates to USD (synthetic fixed rates, synth.FX_RATES_USD; D-29 / D-41)", 4, 2)
    w.header(fx0, 2, ["Currency", "USD per unit", "Note"])
    for i, (cur, rate) in enumerate(sorted(inp.fx_rates.items()), start=1):
        w.put(fx0 + i, 2, cur)
        w.put(fx0 + i, 3, rate, "input", "0.0000")
        w.put(fx0 + i, 4, "used for LCR / NSFR / derivatives rows (wSTWF rows carry engine USD amounts)", "note")
    nfx = len(inp.fx_rates)
    ctx.ranges["fx_cur"] = rng("Config", "B", fx0 + 1, fx0 + nfx)
    ctx.ranges["fx_rate"] = rng("Config", "C", fx0 + 1, fx0 + nfx)
    op0 = fx0 + nfx + 3
    w.section(op0 - 1, "Engine options (fixed; the workbook formulas implement these defaults)", 4, 2)
    for i, (k, v) in enumerate(asdict(inp.nsfr.options).items()):
        w.put(op0 + i, 2, f"NsfrOptions.{k}")
        w.put(op0 + i, 3, str(v), "engine")
    w.put(op0 + 5, 2, "LcrOptions.route_unsecured_excess")
    w.put(op0 + 6 - 1, 3, "True", "engine")
    dv = DataValidation(type="list", formula1='"I,II,III,IV"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"C{pos['category']}")
    dv2 = DataValidation(type="list", formula1='"BHC,IHC"', allow_blank=False)
    ws.add_data_validation(dv2)
    dv2.add(f"C{pos['entity']}")
    dv3 = DataValidation(type="list", formula1='"Y,N"', allow_blank=False)
    ws.add_data_validation(dv3)
    dv3.add(f"C{pos['sub75']}")
    # The Q-014 flag takes TRUE or FALSE only, like the other inputs with a fixed set of values (Decision D-139).
    dv4 = DataValidation(type="list", formula1='"TRUE,FALSE"', allow_blank=False)
    ws.add_data_validation(dv4)
    dv4.add(f"C{pos['ia3gross']}")
    for k, nm in (("oap", "OAP"), ("rsfadj", "RSF_ADJ"), ("rbr", "RBR"), ("rbr_ded", "RBR_DED"), ("category", "CATEGORY"), ("lcr_target", "LCR_TARGET"), ("nsfr_target", "NSFR_TARGET"),
                  ("label", "RATIO_LABEL"), ("wstwf", "AVG_WSTWF_BN")):
        ctx.names[nm] = A("Config", "C", pos[k])
        ctx.refs[f"config.{k}"] = A("Config", "C", pos[k])
    ctx.rec("Config", "LCR outflow adjustment percentage", "§249.30(c)", ctx.names["OAP"], inp.lcr.oap, "rate")
    ctx.rec("Config", "NSFR RSF adjustment percentage", "§249.105(b)", ctx.names["RSF_ADJ"], inp.nsfr.rsf_adjustment, "rate")
    # The user-entered limit and use-limit fields (counsel handoff docs/counsel/config_tab_handoff.md sections 1 to 3).
    r = _config_user_fields(ctx, w, op0 + 8)
    w.widths({"A": 2, "B": 52, "C": 34, "D": 44, "E": 26, "F": 14})
    for col in "GHIJKLMNOPQRSTUVW":
        ws.column_dimensions[col].width = 18
    ws.freeze_panes = "A6"
    print_setup(ws, landscape=False)
    protect(ws)


# ============================================================================ Config: user-entered limit fields
# The counsel handoff (docs/counsel/config_tab_handoff.md sections 1 to 3) lists the fields
# users enter for the 252.34(g) limits, the buffer concentration limits and the deposit-baseline
# use limit. The engine reads only config/limits.yaml and config/thresholds.yaml, so the yellow
# cells here are pre-filled with the file values and anything typed is a what-if (Decision D-133).

#: Colors of the limit status words (fill, font), so that a status that is not a pass never looks
#: like one (Decision D-134). NOT TESTED is a finding (red fill); PLACEHOLDER and NOT APPROVED are
#: amber; NOT AVAILABLE is gray like N/A.
LIMIT_WORDS = {
    LIM.WITHIN: ("C6EFCE", "006100"), LIM.BREACH: ("7F0000", "FFFFFF"), LIM.PLACEHOLDER: ("FFEB9C", "9C5700"),
    LIM.NOT_AVAILABLE: ("D9D9D9", "404040"), CONC.NOT_TESTED: ("FFC7CE", "9C0006"), LIM.APPROVED: ("C6EFCE", "006100"),
    LIM.NOT_APPROVED: ("FFEB9C", "9C5700"),
}

#: Status shown when a typed limit value is not a number; the engine refuses such a file
#: (limits.check_entry raises LimitError), so the sheet must not evaluate it either (D-134).
REFUSED_VALUE = "REFUSED: value is not a number (the engine would stop: limits.check_entry)"

#: Approval state shown when an approval date is filled but is not YYYY-MM-DD; the engine refuses
#: such a file (limits._check_date raises LimitError), so the sheet must not call it APPROVED (D-139).
REFUSED_DATE = "REFUSED: approval date is not YYYY-MM-DD (the engine would stop: limits._check_date)"

# Both REFUSED words are findings, so they get the red NOT TESTED colors (Decision D-139).
LIMIT_WORDS[REFUSED_VALUE] = LIMIT_WORDS[REFUSED_DATE] = LIMIT_WORDS[CONC.NOT_TESTED]

#: Note on section B and the ILST tab: the sheet's exclusion column is per group, the engine's is per holding (D-139).
BCL_EXCLUSION_NOTE = ("Typed BCL values and the treatment change the statuses and the exclusion column on the Config tab only; they do not move the "
                      "ILST buffer, whose exclusion column is the engine total (ilst_buffer.concentration_excluded), pasted. The engine takes, for each "
                      "holding, the largest excess allocated to it across all the limits that cover it (issuer group, sector, home or outside-home "
                      "region, home or outside-home currency; a holding in an over-limit issuer group and an over-limit region is taken off once), so the Config exclusion column must not be summed: its sum can exceed what the engine took off.")


def _q(text: str) -> str:
    """Text as an Excel string literal: in double quotes, with any quote inside doubled.

    Example: the text NOT APPROVED becomes "NOT APPROVED" (with the quotes), ready to go into a formula.
    """
    return '"' + str(text).replace('"', '""') + '"'


def _blank(cell: str) -> str:
    """Excel test that a cell is blank as limits.is_blank reads it: empty, or only spaces.

    Example: ``_blank("J70")`` gives ``TRIM(J70&"")=""``; a cell holding "  " is blank, "Treasurer" is not.
    """
    return f'TRIM({cell}&"")=""'


def _date_ok(cell: str) -> str:
    """Excel test that a filled approval date is one the engine accepts: text YYYY-MM-DD that is a real date, or an Excel date.

    Why: control. limits._check_date stops the run on an approval date that is not
    YYYY-MM-DD, so the sheet must not show APPROVED for one (Decision D-139).
    Example: "2026-12-01" passes; "2026-13-01", "1 Dec 2026" and "2026-12-1" fail; a
    date that Excel turned into a date number (a whole number of 1 or more) passes.
    """
    t = f'TRIM({cell}&"")'
    # Step 1: the shape: ten characters, dashes in places 5 and 8, a digit everywhere else.
    digits = ",".join(f'ISNUMBER(FIND(MID({t},{i},1),"0123456789"))' for i in (1, 2, 3, 4, 6, 7, 9, 10))
    y, m, d = (f"VALUE(MID({t},{a},{n}))" for a, n in ((1, 4), (6, 2), (9, 2)))
    # Step 2: a real calendar date (month 1 to 12, day within the month; DATE(y, m + 1, 0) is the month's last day).
    real = f"AND({y}>=1,{m}>=1,{m}<=12,{d}>=1,{d}<=DAY(DATE({y},{m}+1,0)))"
    shape = f'AND(LEN({t})=10,MID({t},5,1)="-",MID({t},8,1)="-",{digits})'
    # INT of a text gives #VALUE!, so the number test runs only on a number.
    serial = f"IF(ISNUMBER({cell}),AND({cell}>=1,{cell}=INT({cell})),FALSE)"
    # Reading tip: IF(shape, real, FALSE) checks the calendar only once the shape is right, so VALUE never sees a letter.
    return f"OR({serial},IF({shape},{real},FALSE))"


def _approval(owner: str, date: str) -> str:
    """Excel formula for the approval state, as limits.approval_state after limits._check_date.

    Why: 252.34(c)(5) (Decision D-157): APPROVED needs an owner and an approval date;
    a filled date that is not YYYY-MM-DD makes the engine refuse the file (D-139).
    Example: owner "Treasurer" and date "2026-12-01" give APPROVED; owner "  " gives
    NOT APPROVED; date "01/12/2026" gives REFUSED whatever the owner.
    """
    return (f'=IF(AND(NOT({_blank(date)}),NOT({_date_ok(date)})),{_q(REFUSED_DATE)},'
            f'IF(AND(NOT({_blank(owner)}),NOT({_blank(date)})),{_q(LIM.APPROVED)},{_q(LIM.NOT_APPROVED)}))')


def _user(v: Any) -> Any:
    """A user-entered YAML value as it goes into a yellow cell: blank stays blank (never 0 or a default).

    Why: the handoff rule "the engine never fills a blank field" (D-157); a
    blank limit read as 0 would turn every metric into a BREACH.
    Example: ``None`` or ``""`` gives None (an empty cell); ``0.2`` stays 0.2;
    a YAML date such as 2026-12-01 becomes the text "2026-12-01".
    """
    if LIM.is_blank(v):
        return None
    return v.isoformat() if hasattr(v, "isoformat") else v


def _config_user_fields(ctx: "Ctx", w: Writer, r: int) -> int:
    """Write the three user-entered sections of the Config tab and return the next free row.

    Why: counsel register Q-064, Q-058 and Q-067 (Decisions D-157 to D-159) put these
    fields on the workbook Config sheet; the workbook shows them, tests them by
    formula and ties the formula statuses to the engine (Decision D-133).
    """
    ws = w.ws
    w.section(r, "User-entered limit fields (counsel handoff docs/counsel/config_tab_handoff.md; Decisions D-133 to D-135)", 8, 2)
    r += 1
    # The banner says which yellow cells move a formula on this sheet and which only show a "differs" note (D-139).
    w.put(r, 2, ("WHAT-IF ONLY: the engine reads config/limits.yaml and config/thresholds.yaml, never this sheet. The yellow cells below start with "
                 "the values in those files; the engine, the audit log and every report keep the file value until someone copies a change into the "
                 "file and the next run logs it. There is no tool that writes this sheet back to the files. What a typed value moves: in sections A "
                 "and B, the limit value, owner, approval date, escalation route and treatment change the statuses on this sheet (not the ILST "
                 "buffer). In section C, 'Use limit on' changes only the what-if state line; the other section C settings and the two override "
                 "paths in section B drive nothing: they are compared with the file and nothing else."), "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 84
    r += 2
    r = _config_limits(ctx, w, r)
    r = _config_buffer_concentration(ctx, w, r)
    r = _config_use_limit(ctx, w, r)
    return r


def _config_limits(ctx: "Ctx", w: Writer, r: int) -> int:
    """Section A: the eight 252.34(g) limits with formula approval state, status, utilization, headroom and a tie to the engine.

    Why: 12 CFR 252.34(g)(2) and (c)(5) as recorded in counsel register Q-064
    (Decision D-157): senior management sets the limits; a blank value is a
    placeholder, never a pass.
    Worked example: a ceiling of 0.20 typed in "Limit value" and a metric of
    0.15 give utilization 75%, headroom 0.05 and WITHIN LIMIT, as limits.evaluate_value.
    """
    inp = ctx.inp
    ws = w.ws
    cfg = inp.limits_cfg
    la = inp.tables.get("limits_asof")
    eng = {str(e["limit_id"]): e for e in la.to_dict("records")} if la is not None and not la.empty else {}
    w.section(r, "A. Liquidity risk limits, 12 CFR 252.34(g) (config/limits.yaml; Decision D-157)", 8, 2)
    r += 1
    # Step 1: the framework fields (one cell each).
    fw = {}
    for key, label, val, kind, note in (
            ("owner", "Framework owner (senior management, 252.34(c)(5))", _user(cfg.get("framework_owner")), "input", "user-entered: framework_owner"),
            ("date", "Framework approval date", _user(cfg.get("framework_approval_date")), "input", "user-entered: framework_approval_date, YYYY-MM-DD"),
            ("status_text", "File approval status (config/limits.yaml approval_status)", cfg.get("approval_status"), "engine", "engine-owned text"),
            ("version", "Limit file version", cfg.get("version"), "engine", "engine-owned")):
        w.put(r, 2, label)
        # A date cell is formatted as text ("@"), so a typed 2026-12-01 stays the text the YAML file needs.
        w.put(r, 3, val, kind, "@" if key == "date" else None, wrap=True)
        w.put(r, 4, note, "note")
        fw[key] = r
        r += 1
    w.put(r, 2, "Framework approval state", "label_b")
    w.put(r, 3, _approval(f'$C${fw["owner"]}', f'$C${fw["date"]}'), "formula", wrap=True)
    w.put(r, 4, "APPROVED only when owner and date are both filled (spaces count as blank); REFUSED when the date is not YYYY-MM-DD", "note", wrap=True)
    word_fills(ws, f"C{r}", LIMIT_WORDS)
    r += 2
    hdr = ["Limit id", "Label", "252.34(g)(2) dimension", "Metric", "Direction", "Unit", "Metric value for the date (engine)", "Limit value (user)",
           "Owner (user)", "Approval date (user)", "Escalation route (user)", "Approval state (formula)", "Status (formula)", "Utilization (formula)",
           "Headroom (formula)", "Escalation shown (formula)", "Engine status (limits_asof)", "Engine approval state", "Check: formula = engine",
           "Citation", "Monitoring indicators", "Metric definition"]
    w.header(r, 2, hdr)
    ws.row_dimensions[r].height = 42
    r0 = r + 1
    for i, e in enumerate(cfg.get("limits") or []):
        rr = r0 + i
        g = eng.get(str(e["id"]), {})
        fmt = F_PCT if e.get("unit") == "share" else F_USD
        w.put(rr, 2, e["id"])
        w.put(rr, 3, e["label"], wrap=True)
        w.put(rr, 4, e["dimension"], wrap=True)
        w.put(rr, 5, e["metric"])
        w.put(rr, 6, e.get("direction", "max"))
        w.put(rr, 7, e["unit"])
        w.put(rr, 8, g.get("metric_value"), "engine", fmt)
        w.put(rr, 9, _user(e.get("value")), "input", fmt)
        w.put(rr, 10, _user(e.get("owner")), "input")
        w.put(rr, 11, _user(e.get("approval_date")), "input", "@")
        w.put(rr, 12, _user(e.get("escalation")), "input", wrap=True)
        # Step 2: approval state, as limits.approval_state: both owner and approval date filled (spaces are blank);
        # REFUSED first when the date is filled but not YYYY-MM-DD (limits._check_date, D-139).
        w.put(rr, 13, _approval(f"J{rr}", f"K{rr}"), "formula", wrap=True)
        # Step 3: status in the engine's order (limits.evaluate_value): blank value first, then a missing metric,
        # then the test in the limit's direction (max = ceiling, min = floor).
        w.put(rr, 14, f'=IF(I{rr}="",{_q(LIM.PLACEHOLDER)},IF(NOT(ISNUMBER(I{rr})),{_q(REFUSED_VALUE)},IF(NOT(ISNUMBER(H{rr})),{_q(LIM.NOT_AVAILABLE)},'
                      f'IF(F{rr}="max",IF(H{rr}>I{rr},{_q(LIM.BREACH)},{_q(LIM.WITHIN)}),IF(H{rr}<I{rr},{_q(LIM.BREACH)},{_q(LIM.WITHIN)})))))', "formula")
        tested = f'OR(N{rr}={_q(LIM.BREACH)},N{rr}={_q(LIM.WITHIN)})'
        # Step 4: utilization (metric / limit for a ceiling, limit / metric for a floor) and headroom; blank
        # when there is nothing to measure. A zero divisor is left blank where the engine reports infinity;
        # a zero ceiling with a zero metric gives 0, as limits.evaluate_value (D-139).
        w.put(rr, 15, f'=IF({tested},IF(F{rr}="max",IF(I{rr}=0,IF(H{rr}>0,"",0),H{rr}/I{rr}),IF(H{rr}=0,"",I{rr}/H{rr})),"")', "formula", F_PCT)
        w.put(rr, 16, f'=IF({tested},IF(F{rr}="max",I{rr}-H{rr},H{rr}-I{rr}),"")', "formula", fmt)
        w.put(rr, 17, f'=IF(L{rr}="",{_q(LIM.ESCALATION_NOT_SET)},L{rr})', "formula", wrap=True)
        w.put(rr, 18, g.get("status"), "engine")
        w.put(rr, 19, g.get("approval_state"), "engine")
        w.put(rr, 20, f'=IF(R{rr}="","NOT RUN",IF(AND(N{rr}=R{rr},M{rr}=S{rr}),"PASS","FAIL"))', "check")
        w.put(rr, 21, e["citation"], "note", wrap=True)
        w.put(rr, 22, ", ".join(e.get("related_ewis") or []))
        w.put(rr, 23, e.get("metric_definition"), "note", wrap=True)
        ws.row_dimensions[rr].height = 40
        ctx.refs[f"limit.{e['id']}.status"] = A("Config", "N", rr)
        if g:
            # Step 5: tie the formula results to the engine (limits_asof) on the Reconciliation tab.
            ctx.rec("Limits 252.34(g)", f"{e['id']} status", "252.34(g)", A("Config", "N", rr), str(g["status"]), "text")
            ctx.rec("Limits 252.34(g)", f"{e['id']} approval state", "252.34(c)(5)", A("Config", "M", rr), str(g["approval_state"]), "text")
            ctx.rec("Limits 252.34(g)", f"{e['id']} escalation route", "252.34(g)", A("Config", "Q", rr), str(g["escalation"]), "text")
            for col, key in (("O", "utilization"), ("P", "headroom")):
                v = g.get(key)
                if v is not None and v == v and np.isfinite(float(v)):
                    kind = "ratio" if key == "utilization" or e.get("unit") == "share" else "usd"
                    ctx.rec("Limits 252.34(g)", f"{e['id']} {'utilization' if key == 'utilization' else key}", "252.34(g)", A("Config", col, rr), float(v), kind)
    r1 = r0 + max(len(cfg.get("limits") or []), 1) - 1
    word_fills(ws, f"M{r0}:N{r1} R{r0}:S{r1}", LIMIT_WORDS)
    pass_fail(ws, f"T{r0}:T{r1}")
    if not eng:
        w.put(r1 + 1, 2, "No engine evaluation (limits_asof) for this date: run the daily run or `limits` command; the check column shows NOT RUN.", "note")
    return r1 + 3


def _config_buffer_concentration(ctx: "Ctx", w: Writer, r: int) -> int:
    """Section B: the buffer concentration limits BCL-01 to BCL-06, their settings and the per-scenario statuses.

    Why: 12 CFR 252.35(b)(3)(v) as recorded in counsel register Q-058 (Decisions
    D-159, D-160). BCL-03 and BCL-04 test only the home region and currency; BCL-05
    and BCL-06 test every other region and currency, each on its own (D-170). "NOT TESTED: no issuer data" is a finding, never a pass.
    Worked example (concentration.assess): issuer group worth 300 in a buffer of
    1,000 with a 25% limit: share 30%, excess 300 - 0.25 x 1,000 = 50, BREACH.
    """
    inp = ctx.inp
    ws = w.ws
    sec = dict(inp.limits_cfg.get("buffer_concentration") or {})
    w.section(r, "B. Buffer concentration limits, 12 CFR 252.35(b)(3)(v) (config/limits.yaml buffer_concentration; Decisions D-159, D-160)", 8, 2)
    r += 1
    # Step 1: the settings (treatment and the two optional file paths).
    pos = {}
    for key, label, val, note in (
            ("treatment", "Treatment of an amount above a limit", sec.get("treatment") or "exclude_excess",
             "exclude_excess (the excess is taken off the buffer) or flag_only (reported, buffer unchanged); a missing key means exclude_excess"),
            ("attr", "Security attribute file (override)", _user(sec.get("security_attributes_file")), "path; blank = the date's front-office securities master (D-160)"),
            ("link", "Holding link file (override)", _user(sec.get("holding_link_file")), "path; blank = the date's front-office securities master (D-160)"),
            ("home_region", "Home region", _user(sec.get("home_region")),
             "region tested by a limit with scope home; every other region is tested by a limit with scope outside_home (D-170)"),
            ("home_currency", "Home currency", _user(sec.get("home_currency")),
             "currency tested by a limit with scope home; every other currency is tested by a limit with scope outside_home (D-170)")):
        w.put(r, 2, label)
        w.put(r, 3, val, "input")
        w.put(r, 4, note, "note", wrap=True)
        # Column E says what the setting means on this sheet, one formula per row (D-139). The two paths are
        # what-if only: the engine reads the files they name; this sheet only shows the path in use.
        if key == "treatment":
            w.put(r, 5, f'=IF(C{r}="exclude_excess","excess taken off (column O below)","excess reported, nothing taken off")', "formula", wrap=True)
        elif key.startswith("home_"):
            w.put(r, 5, f'=IF(C{r}="","not set: a scoped limit has no home market to test","limits with scope home test only "&C{r})', "formula", wrap=True)
        else:
            w.put(r, 5, f'=IF(C{r}="","securities master of the date (D-160)",C{r}&" (what-if only)")', "formula", wrap=True)
        pos[key] = r
        r += 1
    dv = DataValidation(type="list", formula1=f'"{",".join(CONC.TREATMENTS)}"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"C{pos['treatment']}")
    r += 1
    w.header(r, 2, ["Limit id", "Label", "Dimension", "Unit", "Limit value (user; share of the discounted buffer)", "Owner (user)", "Approval date (user)",
                    "Escalation route (user)", "Approval state (formula)", "Escalation shown (formula)", "Citation",
                    "Scope (home, outside_home, or blank = every group; D-170)"])
    ws.row_dimensions[r].height = 42
    l0 = r + 1
    lims = sec.get("limits") or []
    for i, e in enumerate(lims):
        rr = l0 + i
        w.put(rr, 2, e["id"])
        w.put(rr, 3, e["label"], wrap=True)
        w.put(rr, 4, e["dimension"])
        w.put(rr, 5, e["unit"])
        w.put(rr, 6, _user(e.get("value")), "input", F_PCT)
        w.put(rr, 7, _user(e.get("owner")), "input")
        w.put(rr, 8, _user(e.get("approval_date")), "input", "@")
        w.put(rr, 9, _user(e.get("escalation")), "input", wrap=True)
        w.put(rr, 10, _approval(f"G{rr}", f"H{rr}"), "formula", wrap=True)
        w.put(rr, 11, f'=IF(I{rr}="",{_q(LIM.ESCALATION_NOT_SET)},I{rr})', "formula", wrap=True)
        w.put(rr, 12, e.get("citation"), "note", wrap=True)
        # The scope sits last so the value column (F) that the status table reads stays where it was.
        w.put(rr, 13, _user(e.get("scope")), "input")
        ws.row_dimensions[rr].height = 30
    l1 = l0 + max(len(lims), 1) - 1
    word_fills(ws, f"J{l0}:J{l1}", LIMIT_WORDS)
    ids, vals = rng("Config", "B", l0, l1), rng("Config", "F", l0, l1)
    r = l1 + 2
    # Step 2: one row per scenario, dimension and group from the engine (ilst_buffer_concentration).
    bc = inp.tables.get("ilst_buffer_concentration")
    w.put(r, 2, "Statuses per scenario, dimension and group (engine values purple; status, share, excess and exclusion by formula)", "label_b")
    r += 1
    w.put(r, 2, BCL_EXCLUSION_NOTE, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 54
    r += 1
    if bc is None or bc.empty:
        w.put(r, 2, f"No buffer concentration results for {inp.as_of}: run the ILST for the date, then rebuild the workbook.", "warn")
        return r + 3
    w.header(r, 2, ["Scenario", "Limit id", "Dimension", "Group", "Non-exempt value (engine)", "Discounted buffer (engine)", "Issuer data linked (engine)",
                    "Share of buffer (formula)", "Limit value (from the table above)", "Excess over the limit (formula)", "Status (formula)",
                    "Engine status", "Check: formula = engine", "Excluded from the buffer (formula)", "Attribute source (engine)"])
    ws.row_dimensions[r].height = 42
    b0 = r + 1
    for i, e in enumerate(bc.to_dict("records")):
        rr = b0 + i
        w.put(rr, 2, e["scenario"])
        w.put(rr, 3, _user(e.get("limit_id")))
        w.put(rr, 4, e["dimension"])
        w.put(rr, 5, e["group"])
        w.put(rr, 6, e["non_exempt_value"], "engine", F_USD)
        w.put(rr, 7, e["buffer_total"], "engine", F_USD)
        # The engine says NOT TESTED when no attribute data cover the holdings; that fact is pasted as Y / N.
        w.put(rr, 8, "N" if e["status"] == CONC.NOT_TESTED else "Y", "engine")
        w.put(rr, 9, f'=IF(G{rr}>0,F{rr}/G{rr},"")', "formula", F_PCT)
        # Reading tip: INDEX(range, MATCH(key, keys, 0)) is a lookup (find the key's row, take that row's value).
        # A blank limit must stay blank, so the lookup is tested for "" before it is used (never read as 0).
        w.put(rr, 10, f'=IF(COUNTIF({ids},C{rr})=0,"",IF(INDEX({vals},MATCH(C{rr},{ids},0))="","",INDEX({vals},MATCH(C{rr},{ids},0))))', "formula", F_PCT)
        w.put(rr, 11, f'=IF(OR(H{rr}="N",J{rr}=""),0,MAX(0,F{rr}-J{rr}*G{rr}))', "formula", F_USD)
        w.put(rr, 12, f'=IF(H{rr}="N",{_q(CONC.NOT_TESTED)},IF(J{rr}="",{_q(LIM.PLACEHOLDER)},IF(K{rr}>0,{_q(LIM.BREACH)},{_q(LIM.WITHIN)})))', "formula")
        w.put(rr, 13, e["status"], "engine")
        w.put(rr, 14, f'=IF(L{rr}=M{rr},"PASS","FAIL")', "check")
        w.put(rr, 15, f'=IF(AND(L{rr}={_q(LIM.BREACH)},$C${pos["treatment"]}="exclude_excess"),K{rr},0)', "formula", F_USD)
        w.put(rr, 16, _user(e.get("attribute_source")), "engine")
        item = f"{e['scenario']} {_user(e.get('limit_id')) or e['dimension']} {e['group']}"
        ctx.rec("Buffer concentration", f"{item}: status", "252.35(b)(3)(v)", A("Config", "L", rr), str(e["status"]), "text")
        ctx.rec("Buffer concentration", f"{item}: excess", "252.35(b)(3)(v)", A("Config", "K", rr), float(e["excess"]))
        ctx.rec("Buffer concentration", f"{item}: excluded", "252.35(b)(3)(v)", A("Config", "O", rr), float(e["excluded"]))
        if e["buffer_total"] > 0:
            ctx.rec("Buffer concentration", f"{item}: share of buffer", "252.35(b)(3)(v)", A("Config", "I", rr), float(e["share_of_buffer"]), "ratio")
    b1 = b0 + len(bc) - 1
    word_fills(ws, f"L{b0}:M{b1}", LIMIT_WORDS)
    pass_fail(ws, f"N{b0}:N{b1}")
    ws.auto_filter.ref = f"B{b0 - 1}:P{b1}"
    return b1 + 3


def _config_use_limit(ctx: "Ctx", w: Writer, r: int) -> int:
    """Section C: the deposit-baseline use-limit settings, each beside the file value, and a flag for an unapproved switch-off.

    Why: counsel register Q-067, owner option 3 (Decision D-158): the use limit is
    lifted only by a human LIFT decision in the audit chain (MODEL_USE_DECISION);
    switching it off without that record is an unapproved configuration change.
    Layout: Decision D-135.
    """
    inp = ctx.inp
    ws = w.ws
    ul = inp.use_limit
    dec = inp.use_limit_decision
    w.section(r, "C. Deposit-baseline use limit (config/thresholds.yaml settings.baseline_use_limit; Decision D-158)", 8, 2)
    r += 1
    w.header(r, 2, ["Setting", "Value on this sheet (what-if)", "Value in config/thresholds.yaml (engine)", "Allowed values",
                    "This sheet vs the file (formula; a setting typed here drives nothing else)"])
    r += 1
    join = lambda v: ", ".join(v) if isinstance(v, (list, tuple)) else v  # noqa: E731 - a list shown as one text cell
    rows = [
        ("enabled", "Use limit on", "input", "TRUE or FALSE (type it; other values are refused)"),
        ("cap", "Cap (highest status the baseline band rules alone may give)", "input", "AMBER or RED"),
        ("require_corroboration_for_red", "Needs a second indicator before RED", "input", "TRUE or FALSE"),
        ("corroborating_indicators", "Corroborating indicators", "input", "indicator ids, comma separated"),
        ("corroboration_min_status", "Minimum status of the second indicator", "input", "AMBER or RED"),
        ("exclude_from_cfp_trigger", "Excluded from CFP-trigger logic while on", "input", "TRUE or FALSE"),
        ("indicators", "Indicators covered", "label", "engine-owned (read-only)"),
        ("rule_metrics", "Band rule metrics", "label", "engine-owned (read-only)"),
        ("remediation_date", "Remediation date", "input", "text or YYYY-MM-DD"),
    ]
    pos = {}
    for key, label, kind, allowed in rows:
        v = join(ul.get(key))
        w.put(r, 2, label)
        w.put(r, 3, _user(v) if kind == "input" else v, kind)
        w.put(r, 4, v, "engine")
        w.put(r, 5, allowed, "note")
        # Text comparison (&"") so that TRUE and "TRUE" or 1 and "1" compare the same way in both programs.
        # An engine-owned label is the file value itself, so it is not compared with itself (D-139).
        if kind == "input":
            w.put(r, 6, f'=IF(C{r}&""=D{r}&"","same as the file","WHAT-IF: differs from config/thresholds.yaml")', "formula")
        else:
            w.put(r, 6, "engine-owned: not compared", "note")
        pos[key] = r
        r += 1
    for key in ("cap", "corroboration_min_status"):
        dv = DataValidation(type="list", formula1='"AMBER,RED"', allow_blank=False)
        ws.add_data_validation(dv)
        dv.add(f"C{pos[key]}")
    r += 1
    last = (f"{dec.get('decision')} by {dec.get('actor')} on {dec.get('timestamp_utc')} (audit seq {dec.get('seq')})" if dec else "none recorded")
    w.put(r, 2, "Last use-limit decision (audit log, MODEL_USE_DECISION)")
    w.put(r, 3, last, "engine", wrap=True)
    pos["last"] = r
    r += 1
    w.put(r, 2, "LIFT decision recorded (Y / N)")
    w.put(r, 3, "Y" if dec and dec.get("decision") == "LIFT" else "N", "engine")
    pos["lift"] = r
    r += 1
    lift = f'$C${pos["lift"]}="Y"'
    off = "UNAPPROVED CONFIGURATION CHANGE: use limit off without a LIFT decision (D-158)"
    # Step: the state the engine runs under keys on the file value (column D), so a FALSE typed in column C
    # never shows an unapproved change that no file holds (D-139). The engine's loader turns the file value
    # into TRUE or FALSE (ews.status.use_limit_settings), so column D is never blank.
    fe = f"$D${pos['enabled']}"
    w.put(r, 2, "Use-limit state (config/thresholds.yaml, what the engine runs)", "label_b")
    w.put(r, 3, f'=IF({fe}=TRUE,"ON",IF({fe}=FALSE,IF({lift},"OFF: LIFT decision recorded",{_q(off)}),"REFUSED: enabled must be TRUE or FALSE"))', "formula", wrap=True)
    w.put(r, 4, "Lifting needs `baseline-use-limit decide --decision LIFT` (refused unless the recalibration report says it may be lifted)", "note", wrap=True)
    pos["state"] = r
    r += 1
    # Step: the what-if state, from the value typed in column C. A blank is tested first, because Excel reads a
    # blank cell as equal to FALSE; the engine's bool() also reads a blank enabled as FALSE (off), so the
    # line says so in words rather than showing it as a plain switch-off.
    en = f"$C${pos['enabled']}"
    wi = f'IF({lift},"OFF: LIFT decision recorded",{_q("WOULD BE AN " + off)})'
    w.put(r, 2, "What-if state (if the value typed above were in the file)", "label_b")
    w.put(r, 3, f'=IF({_blank(en)},"BLANK: the engine reads a blank enabled as FALSE: "&{wi},IF({en}=TRUE,"ON",IF({en}=FALSE,{wi},'
                f'"REFUSED: enabled must be TRUE or FALSE")))', "formula", wrap=True)
    w.put(r, 4, "what-if only: changes nothing in the engine or the reports", "note", wrap=True)
    pos["whatif"] = r
    ctx.refs["config.use_limit_state"] = A("Config", "C", pos["state"])
    ctx.refs["config.use_limit_whatif"] = A("Config", "C", pos["whatif"])
    ctx.refs["config.use_limit_enabled"] = A("Config", "C", pos["enabled"])
    for rr in (pos["state"], pos["whatif"]):
        ws.conditional_formatting.add(f"C{rr}", FormulaRule(formula=[f'LEFT(C{rr},3)<>"ON"'], fill=cf_fill("FFC7CE"), font=Font(name=FONT, bold=True, color="9C0006")))
    ws.conditional_formatting.add(f"F{pos['enabled']}:F{pos['remediation_date']}",
                                  FormulaRule(formula=[f'LEFT(F{pos["enabled"]},7)="WHAT-IF"'], fill=cf_fill("FFEB9C"), font=Font(name=FONT, bold=True, color="9C5700")))
    return r + 2


# ============================================================================ Rules
RULE_HDR = ["Rate key", "Framework", "Source", "Rule id", "Component", "Rate / factor / weight", "CFR cite", "§249.32/.33 paragraph",
            "Description", "MMA tag (§249.30(b))", "STWF item", "STWF column", "Amount field", "Note"]


def sheet_rules(ctx: Ctx) -> None:
    """Write the Rules tab: one row per mapping rule with its rate or factor and cite (the inputs the formulas look up)."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("Rules")
    w = Writer(ws)
    w.title("Rules - LCR, NSFR, wSTWF and supplementary rules: the single source of every rate the formulas use",
            "Rates / factors (column F) and the constants / weights to the right are inputs: shock one and the ratios move.",
            "Sources: App VI / VII / VIII mapping CSVs (Fed-derived), supplementary_rules.csv (explicit treatment of unmapped records), ENGINE = lines the engine "
            "derives (unsecured-excess routing D-44, interest rule text D-64). INFO rules carry no rate (informational, not an LCR/NSFR item).")
    hr = 5
    w.header(hr, 1, RULE_HDR)
    rules_ = inp.rules
    r0 = hr + 1
    r1 = r0 + len(rules_) - 1
    # right-hand blocks
    P, Q, R_, S_, T_ = 16, 17, 18, 19, 20  # columns P..T
    w.section(hr - 1, "Regulatory constants (rule text)", 3, P)
    w.header(hr, P, ["Constant", "Value", "Cite"])
    consts = [
        ("L2_CAP", "Level 2 cap factor", lcr_mod.L2_CAP_FACTOR, "§249.21(d)"),
        ("L2B_CAP", "Level 2B cap factor", lcr_mod.L2B_CAP_FACTOR, "§249.21(e)"),
        ("INFLOW_CAP", "Inflow cap (share of outflows)", lcr_mod.INFLOW_CAP, "§249.30(a)(2)"),
        ("DERIV_PVC", "Derivatives: potential valuation changes", 0.05, "§249.107(b)(5)"),
        ("DERIV_DFC_IM", "Derivatives: DFC and IM provided", 0.85, "§249.107(b)(6)-(7)"),
        ("DERIV_TOPUP", "Derivatives: top-up on 100%-RSF assets pledged as IM", 0.15, "§249.107(b)(7)"),
        ("ILST_EPS", "ILST wall tolerance (USD mn; one dollar)", 1e-6, "ilst.funding.EPS"),
    ]
    for i, (nm, label, v, cite) in enumerate(consts, start=1):
        w.put(hr + i, P, label)
        w.put(hr + i, Q, v, "input", "0.0000" if v >= 1e-4 else "0.0E+00")
        w.put(hr + i, R_, cite)
        ctx.names[nm] = A("Rules", "Q", hr + i)
    # Two more constants for the linked LCR_Data amounts (Decision D-121), read from lcr_mapping.csv.
    # Imported here, not at the top, because trace_sheets imports this module (a circular import).
    from .trace_sheets import add_link_constants

    add_link_constants(ctx, ws, hr + len(consts) + 1, P)
    g0 = hr + len(consts) + 2 + 3
    w.section(g0 - 1, "wSTWF weights (§217.406 Table 1 / FR Y-15 Schedule G)", 5, P)
    w.header(g0, P, ["Key (item|column)", "Weight", "Item", "Column", "Category"])
    grid = [(i, c, WEIGHTS[CATEGORY_OF_ITEM[i]][k]) for i in CATEGORY_OF_ITEM for k, c in enumerate(COLUMNS)] + [("1.d", "GT1Y", 0.0)]
    for j, (item, col, wt) in enumerate(grid, start=1):
        w.put(g0 + j, P, f"{item}|{col}")
        w.put(g0 + j, Q, wt, "input", F_RATE)
        w.put(g0 + j, R_, item)
        w.put(g0 + j, S_, col)
        w.put(g0 + j, T_, CATEGORY_OF_ITEM[item] if col != "GT1Y" else "beyond one year: no weight (§217.406(a))")
    ctx.ranges["stwf_key"] = rng("Rules", "P", g0 + 1, g0 + len(grid))
    ctx.ranges["stwf_w"] = rng("Rules", "Q", g0 + 1, g0 + len(grid))
    ctx.refs["stwf_grid_row0"] = str(g0 + 1)
    a0 = g0 + len(grid) + 3
    w.section(a0 - 1, "Asset RSF factor by collateral class (excess VM provided, §249.107(b)(3); D-61)", 3, P)
    w.header(a0, P, ["Collateral class", "RSF factor", "Cite"])
    for j, rr in enumerate(inp.asset_rsf.itertuples(index=False), start=1):
        w.put(a0 + j, P, rr.collateral_class)
        w.put(a0 + j, Q, rr.factor, "input", F_RATE)
        w.put(a0 + j, R_, "§249.106 by collateral class (nsfr.asset_rsf_factor)")
    ctx.ranges["asset_cc"] = rng("Rules", "P", a0 + 1, a0 + len(inp.asset_rsf))
    ctx.ranges["asset_f"] = rng("Rules", "Q", a0 + 1, a0 + len(inp.asset_rsf))
    # main rule table
    for i, rr in enumerate(rules_):
        r = r0 + i
        w.put(r, 1, rr.key)
        w.put(r, 2, rr.framework)
        w.put(r, 3, rr.source)
        w.put(r, 4, rr.rule_id)
        w.put(r, 5, rr.component)
        if rr.framework == "STWF" and rr.component == "STWF" and rr.stwf_column:
            w.put(r, 6, f'=INDEX({ctx.ranges["stwf_w"]},MATCH(K{r}&"|"&L{r},{ctx.ranges["stwf_key"]},0))', "formula", F_RATE)
        elif rr.rate is not None and rr.component not in ("INFO",):
            w.put(r, 6, float(rr.rate), "input", F_RATE)
        else:
            w.put(r, 6, None, "label")
        w.put(r, 7, rr.cite)
        w.put(r, 8, rr.paragraph)
        w.put(r, 9, rr.description)
        w.put(r, 10, rr.mma)
        w.put(r, 11, rr.stwf_item)
        w.put(r, 12, rr.stwf_column)
        w.put(r, 13, rr.amount_field)
        w.put(r, 14, rr.note, "note")
    ctx.ranges["rule_key"] = rng("Rules", "A", r0, r1)
    ctx.ranges["rule_rate"] = rng("Rules", "F", r0, r1)
    ctx.ranges["rule_cite"] = rng("Rules", "G", r0, r1)
    ws.auto_filter.ref = f"A{hr}:N{r1}"
    w.widths({"A": 16, "B": 9, "C": 14, "D": 14, "E": 14, "F": 11, "G": 28, "H": 12, "I": 60, "J": 16, "K": 8, "L": 8, "M": 28, "N": 50, "O": 3,
              "P": 44, "Q": 11, "R": 40, "S": 8, "T": 12})
    ws.freeze_panes = "B6"
    print_setup(ws)
    protect(ws)


# ============================================================================ FR2052a records
REC_FIRST = ["table", "record_id", "product"]


def sheet_records(ctx: Ctx) -> None:
    """Write the FR2052a tab: every record of the snapshot, with counts of how many data-tab rows use each record."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("FR2052a")
    w = Writer(ws)
    recs = inp.records.sort_values(["table", "record_id"]).reset_index(drop=True)
    raw_cols = [c for c in recs.columns if c not in REC_FIRST + ["other_treatment"]]
    w.title(f"FR2052a - every FR 2052a record of {inp.as_of} (synthetic; Comments table not shown)",
            "USD / native-currency millions. record_id and counterparty_id are synthetic extensions, not FR 2052a fields.",
            "Columns D-F count the engine match rows of each record on the data tabs (formulas); G is the engine's other treatment "
            "(INFO rules, derivatives inputs, routed S.B adjustments, intragroup exclusions); H flags a record with no treatment at all. "
            "Every field is a formula over Source_Rows: amounts = the sum of the record's rows rounded to 0.01 (D-120); descriptive fields = the "
            "record's mapped fields (Source_Mappings, D-122); a field the table does not have is blank by formula (D-123).")
    hr = 5
    hdr = ["Table", "Record id", "Product", "# LCR rows", "# NSFR rows (incl. derivatives)", "# wSTWF rows", "Other treatment (engine)", "Unexplained (1 = no treatment)"] + raw_cols
    w.header(hr, 1, hdr)
    n = len(recs)
    r0, r1 = hr + 1, hr + n
    ctx.ranges["rec_table"] = rng("FR2052a", "A", r0, r1)
    ctx.ranges["rec_id"] = rng("FR2052a", "B", r0, r1)
    ctx.refs["rec_r0"] = str(r0)
    # The block of FR 2052a field columns and its header row, so a data tab can find a field by name (D-126).
    last = get_column_letter(8 + len(raw_cols))
    ctx.ranges["rec_block"] = f"FR2052a!$I${r0}:${last}${r1}"
    ctx.ranges["rec_hdr"] = f"FR2052a!$I${hr}:${last}${hr}"
    # Column letter of every FR 2052a field on this tab, for the Record_Checks tab (Decision D-117).
    for j, c in enumerate(raw_cols):
        ctx.refs[f"rec_col:{c}"] = get_column_letter(9 + j)
    lr, nr, dr, sr = (ctx.ranges[k] for k in ("lcr_id", "nsfr_id", "deriv_id", "stwf_id"))
    # Imported here, not at the top: trace_sheets imports this module (a circular import otherwise).
    from .. import schema, source_codes, vocab
    from .trace_sheets import record_field_formula, source_amount_formula

    linked = ctx.fo is not None
    # Two helper columns after the fields (Decision D-122): the position of the record's first
    # source row, and all its FR 2052a fields joined, which Source_Rows compares row by row.
    hc = 9 + len(raw_cols)
    first_col, key_col = get_column_letter(hc), get_column_letter(hc + 1)
    ctx.refs["rec_col:_fields_key"] = key_col
    if linked:
        w.header(hr, hc, ["First source row (MATCH on Source_Rows)", "FR 2052a fields (joined, for Source_Rows check)"])
    amount_cols_of = {t: {c for c in schema.numeric_columns(t) if c != "risk_weight"} for t in vocab.tables()}
    all_amount_cols = set().union(*amount_cols_of.values())
    for i, rec in enumerate(recs.itertuples(index=False)):
        r = r0 + i
        d = rec._asdict()
        t = d["table"]
        fr = f"${first_col}{r}"
        if linked:
            # Table and product come from the record's source rows through the product mapping (D-122).
            w.put(r, 1, record_field_formula(ctx, "table", r, fr), "formula")
            w.put(r, 3, record_field_formula(ctx, "product", r, fr), "formula")
        else:
            w.put(r, 1, t)
            w.put(r, 3, d["product"])
        w.put(r, 2, d["record_id"])
        w.put(r, 4, f"=COUNTIF({lr},B{r})", "formula", F_INT)
        w.put(r, 5, f"=COUNTIF({nr},B{r})+COUNTIF({dr},B{r})", "formula", F_INT)
        w.put(r, 6, f"=COUNTIF({sr},B{r})", "formula", F_INT)
        _eng(w, r, 7, d["other_treatment"])  # engine column: a value, empty when the engine has none (D-126)
        w.put(r, 8, f'=IF(AND(D{r}+E{r}+F{r}=0,G{r}=""),1,0)', "formula", F_INT)
        for j, c in enumerate(raw_cols):
            v = d[c]
            if not linked:
                w.put(r, 9 + j, v, "label", F_USD if isinstance(v, float) and c not in ("risk_weight",) else None)
            elif c in all_amount_cols:
                # One formula for the whole column (D-126): blank when the record's table lacks the field
                # or no source row has a value, else the sum of the record's source rows (D-120).
                # Amount: the sum of the record's source rows rounded to 0.01 (Appendix I aggregation; D-120).
                w.put(r, 9 + j, source_amount_formula(ctx, c, r), "formula", F_USD)
            else:
                # Descriptive field: mapped from the record's source rows on Source_Rows (D-122).
                f = record_field_formula(ctx, c, r, fr)
                w.put(r, 9 + j, f if f is not None else v, "formula" if f is not None else "label")
        if linked:
            w.put(r, hc, f"=MATCH($B{r},{ctx.ranges['src_rid']},0)", "formula", F_INT)
            parts = []
            for f in source_codes.DERIVED_ORDER:
                if f == "table":
                    parts.append(f"$A{r}")
                elif f == "product":
                    parts.append(f"$C{r}")
                else:
                    parts.append(f"${ctx.refs['rec_col:' + f]}{r}" if f"rec_col:{f}" in ctx.refs else '""')
            w.put(r, hc + 1, "=" + '&"|"&'.join(parts), "formula")
    ctx.refs["rec_unexplained"] = f"SUM({rng('FR2052a', 'H', r0, r1)})"
    ctx.refs["rec_r1"] = str(r1)
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(len(hdr) + (2 if linked else 0))}{r1}"
    w.widths([9, 14, 9, 8, 10, 8, 40, 11] + [13] * len(raw_cols) + [10, 30])
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)


def _record_rows(inp: WorkbookInputs) -> dict[str, int]:
    """Row number of each record id on the FR2052a tab (data start at row 6)."""
    recs = inp.records.sort_values(["table", "record_id"]).reset_index(drop=True)
    return {rid: 6 + i for i, rid in enumerate(recs["record_id"])}


def _link(ws, r: int, c: int, rid: str, rows: dict[str, int]) -> None:
    """Add a hyperlink from a data-tab row to its FR 2052a record (Decision D-114 explains why the link sits on the row-number column)."""
    rr = rows.get(rid)
    if rr is not None:
        cell = ws.cell(row=r, column=c)
        # the link sits on the row-number column, not on the record id: LibreOffice turns linked cells into rich-text
        # cells, which makes COUNTIF over the record-id column very slow
        cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"FR2052a!B{rr}", tooltip=f"go to {rid} on FR2052a")


# ============================================================================ data tabs
def _plan_data_ranges(ctx: Ctx) -> None:
    """Record-id ranges of the data tabs (needed by FR2052a before the data tabs are written)."""
    inp = ctx.inp
    for key, sheet, n in (("lcr", "LCR_Data", len(inp.lcr_rows)), ("nsfr", "NSFR_Data", len(inp.nsfr_rows)),
                          ("deriv", "Deriv_Data", len(inp.deriv_rows)), ("stwf", "STWF_Data", len(inp.stwf_rows))):
        r0, r1 = 6, 6 + max(n, 1) - 1
        ctx.ranges[f"{key}_id"] = rng(sheet, "C", r0, r1)
        ctx.refs[f"{key}_r1"] = str(r1)


def _fx_formula(ctx: Ctx, cur_cell: str) -> str:
    """Excel formula text that looks up the FX rate of a currency cell on the Config tab (INDEX / MATCH, Excel's lookup pair)."""
    return f"INDEX({ctx.ranges['fx_rate']},MATCH({cur_cell},{ctx.ranges['fx_cur']},0))"


def _rate_formula(ctx: Ctx, key_cell: str) -> str:
    """Excel formula text that looks up a rule's rate on the Rules tab by its rate key (Decision D-110)."""
    return f"INDEX({ctx.ranges['rule_rate']},MATCH({key_cell},{ctx.ranges['rule_key']},0))"


#: Helper columns at the end of each data tab (Decision D-126): the record's position on FR2052a
#: and the rule's amount expression split into a kind and up to two field names.
HELPER_HEADERS = ["FR2052a position (MATCH on record id)", "Amount kind (rule)", "Amount field 1 (rule)", "Amount field 2 (rule)"]


def _amount_spec(amount_field: str) -> tuple[str, str | None, str | None] | None:
    """The rule's amount expression as (kind, field 1, field 2), read with the engine's own parser; None if it cannot be read.

    Example: "MIN(Maturity Amount, Collateral Value)" gives ("min", "maturity_amount", "collateral_value").
    """
    from .. import rules as rules_mod

    try:
        spec = rules_mod._parse_amount("workbook", amount_field)  # noqa: SLF001 - the engine's own parser
    except rules_mod.RuleParseError:
        return None
    cols = [c for c in spec.columns if c != "collateral_class"]
    return spec.kind, (cols[0] if cols else None), (cols[1] if len(cols) > 1 else None)


def _uniform_amount(ctx: Ctx, r: int, h: int) -> str:
    """One amount formula for every row of a data tab (D-121, D-126), driven by the helper columns from column ``h``.

    It finds the record's row on FR2052a (helper ``h``), then each amount field
    by its name in the FR2052a header row, and applies the rule's kind:
    field = the field; min = the smaller of two fields; first_nonnull = the
    first field if filled, else the second; commitment_net = the committed
    amount less the HQLA securing it at the Level 1 / Level 2A weights.
    """
    pos, kind, f1, f2 = (f"${get_column_letter(h + i)}{r}" for i in range(4))
    blk, hdr = ctx.ranges["rec_block"], ctx.ranges["rec_hdr"]
    x1 = f"INDEX({blk},{pos},MATCH({f1},{hdr},0))"
    x2 = f"INDEX({blk},{pos},MATCH({f2},{hdr},0))"
    cc = f"INDEX({rng('FR2052a', ctx.refs['rec_col:collateral_class'], int(ctx.refs['rec_r0']), int(ctx.refs['rec_r1']))},{pos})"
    grp = f'IFERROR(INDEX({ctx.ranges["ac_grp"]},MATCH({cc},{ctx.ranges["ac_code"]},0)),"")'
    return (f'IF({kind}="field",N({x1}),IF({kind}="min",MIN({x1},{x2}),IF({kind}="first_nonnull",IF({x1}="",N({x2}),{x1}),'
            f'IF({kind}="commitment_net",MAX(0,N({x1})-N({x2})*IF({grp}="L1",COMMIT_L1,IF({grp}="L2A",COMMIT_L2A,0))),NA()))))')


def _helpers(ctx: Ctx, w: Writer, r: int, h: int, amount_field: str) -> bool:
    """Write the helper columns of one data row; False if the amount expression cannot be read (the engine value then stays)."""
    spec = _amount_spec(amount_field)
    w.put(r, h, f"=MATCH($C{r},{ctx.ranges['rec_id']},0)", "formula", F_INT)
    if spec is None:
        for i in range(1, 4):
            w.put(r, h + i, None, "engine")
        return False
    for i, v in enumerate(spec, start=1):
        w.put(r, h + i, v, "engine")
    return True


def _linked_amount(ctx: Ctx, w: Writer, r: int, c: int, d: dict, rows: dict[str, int], check_col: int, h: int, fx_cell: str | None = None,
                   engine_value: float | None = None, amount_field: str | None = None) -> None:
    """Write a data row's amount as the column's one formula over the record's FR2052a cells, with the engine value beside it (D-121, D-126).

    Why: the chain from source rows to ratio must be live end to end so a
    person can audit it, and every row of the column carries the same formula.
    The engine's own amount is kept in ``check_col`` (purple) and the next
    column checks the two agree to 1E-08. ``fx_cell`` multiplies by the FX rate
    (wSTWF keeps USD amounts only).
    """
    eng = float(d["amount"] if engine_value is None else engine_value)
    ok = ctx.fo is not None and _helpers(ctx, w, r, h, str(amount_field if amount_field is not None else d.get("amount_field") or ""))
    if ok:
        f = _uniform_amount(ctx, r, h)
        w.put(r, c, f"=({f})*{_fx_formula(ctx, fx_cell)}" if fx_cell else f"={f}", "formula", F_USD)
    else:
        w.put(r, c, eng, "engine", F_USD)
    w.put(r, check_col, eng, "engine", F_USD)
    col = get_column_letter(c)
    w.put(r, check_col + 1, f'=IF(ABS({col}{r}-{get_column_letter(check_col)}{r})<=1E-8,"PASS","FAIL")', "check")


def _link_checks(ctx: Ctx, ws, sheet: str, check_col: int, r1: int, amount_col: str) -> None:
    """Head the engine-value and check columns of a data tab, color them, and register the check with the Reconciliation."""
    from .styles import pass_fail

    w = Writer(ws)
    w.header(5, check_col, ["Engine amount (check)", "Linked = engine"] + HELPER_HEADERS)
    res = get_column_letter(check_col + 1)
    if r1 >= 6:
        pass_fail(ws, f"{res}6:{res}{r1}")
    n = max(r1 - 5, 0)
    ctx.rec("Traceability", f"{sheet} amounts linked to FR2052a that agree with the engine (D-121)", "D-121",
            f'COUNTIF({rng(sheet, res, 6, max(r1, 6))},"PASS")', n, "count")
    ctx.ranges[f"{sheet}:link_amount"] = rng(sheet, amount_col, 6, max(r1, 6))


def _eng(w: Writer, r: int, c: int, v: Any, fmt: str | None = None) -> None:
    """Write an engine-assigned value (purple); a blank value is an empty purple cell.

    Why: a column is either all values or all the same formula (Felix,
    2026-12-15; Decision D-126), so an engine column never holds ``=""``.
    """
    blank = v is None or (isinstance(v, float) and np.isnan(v)) or v == ""
    w.put(r, c, None if blank else v, "engine", fmt)


def _desc_cells(ctx: Ctx, w: Writer, r: int, c0: int, d: dict, keys: list[str], rows: dict[str, int], h: int) -> None:
    """Write a data row's descriptive columns: the same lookup formula in every row, reading the record's FR2052a cell (D-122, D-126).

    Why: every data element must be traceable (Felix, 2026-12-14) and every
    row of a column must carry the same formula (Felix, 2026-12-15). The
    record's position on FR2052a is in helper column ``h``. ``currency`` falls
    back to USD when the record has none, like the engine.
    Example: Counterparty is ``=IF(INDEX(FR2052a!$U$6:$U$1857,$AA6)="","",INDEX(...))``.
    """
    pos = f"${get_column_letter(h)}{r}"
    r0, r1 = int(ctx.refs["rec_r0"]), int(ctx.refs["rec_r1"])
    for j, k in enumerate(keys):
        c = c0 + j
        letter = {"table": "A", "record_id": "B", "product": "C"}.get(k) or ctx.refs.get(f"rec_col:{k}")
        if k == "record_id":
            w.put(r, c, d[k])
            continue
        if letter is None or ctx.fo is None:
            v = d.get(k)
            w.put(r, c, _fx_cur(v) if k == "currency" else (None if v is None or (isinstance(v, float) and np.isnan(v)) else v), "engine")
            continue
        v = f"INDEX({rng('FR2052a', letter, r0, r1)},{pos})"
        w.put(r, c, f'=IF({v}="",{chr(34) + "USD" + chr(34) if k == "currency" else chr(34) * 2},{v})', "link")


def sheet_lcr_data(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write LCR_Data: one row per engine match (record, rule, amount) with live formulas for USD amount, rate and weighted amount."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("LCR_Data")
    w = Writer(ws)
    df = inp.lcr_rows.sort_values(["component", "line_id", "table", "record_id"]).reset_index(drop=True)
    w.title(f"LCR_Data - LCR match rows of {inp.as_of}: one row per record x LCR rule line",
            "Column A links to the FR 2052a record. Purple = engine-assigned (matched rule line, rate key, component, paragraph, cite, amount field, MMA day). "
            "Black = formulas: the amount from the record's FR2052a cells by the rule's amount field (D-121), FX from Config, rate from Rules, weighted = USD amount x rate. "
            "Columns Y-Z: the engine's amount and the check that the linked amount agrees.",
            "Amount = the rule's amount field in native millions (e.g. MIN(Maturity Amount, Collateral Value)); intragroup rows (§249.32(m)) are excluded by the engine. "
            "MMA day = maturity day used in the §249.30(b) add-on (blank = outside the add-on).")
    hdr = ["#", "Table", "Record id", "Product", "Sub-product", "Counterparty", "Collateral class", "Maturity bucket", "Effective maturity bucket", "Insured",
           "Currency", "Rule line (engine)", "Rate key (engine)", "Component (engine)", "Paragraph (engine)", "CFR cite (engine)", "Amount field (engine)",
           "Amount, native mn (engine)", "FX to USD", "Amount USD mn", "Rate (Rules)", "Weighted USD mn", "MMA tag (engine)", "MMA day (engine)"]
    w.header(5, 1, hdr)
    for i, d in enumerate(df.to_dict("records")):
        r = 6 + i
        w.put(r, 1, i + 1, "label", F_INT)
        _desc_cells(ctx, w, r, 2, d, ["table", "record_id", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket",
                                      "effective_maturity_bucket", "insured", "currency"], rows, 27)
        w.put(r, 12, d["line_id"], "engine")
        w.put(r, 13, d["rate_key"], "engine")
        w.put(r, 14, d["component"], "engine")
        _eng(w, r, 15, d["paragraph"])
        w.put(r, 16, d["cfr_cite"], "engine")
        w.put(r, 17, d["amount_field"], "engine")
        _linked_amount(ctx, w, r, 18, d, rows, 25, 27)
        w.put(r, 19, f"={_fx_formula(ctx, f'K{r}')}", "formula", "0.0000")
        w.put(r, 20, f"=R{r}*S{r}", "formula", F_USD)
        w.put(r, 21, f"={_rate_formula(ctx, f'M{r}')}", "formula", F_RATE)
        w.put(r, 22, f"=T{r}*U{r}", "formula", F_USD)
        _eng(w, r, 23, d["mma"])
        md = d["mma_day"]
        _eng(w, r, 24, None if md is None or (isinstance(md, float) and np.isnan(md)) else int(md), F_INT)
        _link(ws, r, 1, d["record_id"], rows)
    n = len(df)
    r1 = 5 + n
    for k, col in (("line", "L"), ("comp", "N"), ("para", "O"), ("usd", "T"), ("rate", "U"), ("w", "V"), ("day", "X")):
        ctx.ranges[f"lcr_{k}"] = rng("LCR_Data", col, 6, r1)
    _link_checks(ctx, ws, "LCR_Data", 25, r1, "R")
    ws.auto_filter.ref = f"A5:AD{r1}"
    w.widths([6, 7, 13, 9, 26, 22, 11, 14, 12, 10, 8, 16, 11, 13, 12, 26, 26, 14, 8, 14, 9, 14, 16, 8, 14, 9])
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)


def sheet_nsfr_data(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write NSFR_Data: one row per NSFR match with live formulas for USD amount, factor and weighted amount."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("NSFR_Data")
    w = Writer(ws)
    df = inp.nsfr_rows.sort_values(["component", "rule_id", "table", "record_id"]).reset_index(drop=True)
    w.title(f"NSFR_Data - NSFR ASF / RSF match rows of {inp.as_of}: one row per record x NSFR rule line",
            "Purple = engine-assigned (rule line, rate key, component, encumbrance class, cite). Black = formulas: amount from the record's FR2052a cell (D-121), FX, factor from Rules, weighted. "
            "Column V: the engine's split share (1 unless a flag split the record, D-171, D-172). Columns W-X: the engine's amount before the split and the check.",
            "Segregation-only encumbrance treated as unencumbered (§249.106(c)(3), D-63); S.B.5 / S.B.6 adjustments routed via their reference fields (§249.102) "
            "carry the referenced line's factor; unroutable adjustments take the conservative fallback of D-148; interest rows follow the rule text (D-64, key *RT). "
            "Derivatives inputs are on Deriv_Data.")
    hdr = ["#", "Table", "Record id", "Product", "Sub-product", "Counterparty", "Collateral class", "Maturity bucket", "Effective maturity bucket", "Currency",
           "Rule line (engine)", "Rate key (engine)", "Component (engine)", "Encumbrance class (engine)", "CFR cite (engine)", "Amount field (engine)",
           "Amount, native mn (engine)", "FX to USD", "Amount USD mn", "Factor (Rules)", "Weighted USD mn", "Split share (engine)"]
    w.header(5, 1, hdr)
    for i, d in enumerate(df.to_dict("records")):
        r = 6 + i
        # Split share (Decisions D-171, D-172; column V per D-175): a record whose source rows carry different front-office flags is
        # split by amount, and each part is one NSFR_Data row with its share; the USD amount is the record's
        # amount times that share. The engine amount kept for the check is the record's amount before the split.
        share = float(d.get("split_share", 1.0) if d.get("split_share") == d.get("split_share") else 1.0)
        w.put(r, 1, i + 1, "label", F_INT)
        _desc_cells(ctx, w, r, 2, d, ["table", "record_id", "product", "sub_product", "counterparty", "collateral_class", "maturity_bucket",
                                      "effective_maturity_bucket", "currency"], rows, 25)  # the record's position column (Y), after the split share (V)
        w.put(r, 11, d["rule_id"], "engine")
        w.put(r, 12, d["rate_key"], "engine")
        w.put(r, 13, d["component"], "engine")
        _eng(w, r, 14, d["encumbrance_class"])
        w.put(r, 15, d["cfr_cite"], "engine")
        w.put(r, 16, d["amount_field"], "engine")
        _linked_amount(ctx, w, r, 17, d, rows, 23, 25, engine_value=float(d["amount"]) / share if share else float(d["amount"]))
        w.put(r, 18, f"={_fx_formula(ctx, f'J{r}')}", "formula", "0.0000")
        w.put(r, 19, f"=Q{r}*R{r}*V{r}", "formula", F_USD)
        w.put(r, 20, f"={_rate_formula(ctx, f'L{r}')}", "formula", F_RATE)
        w.put(r, 21, f"=S{r}*T{r}", "formula", F_USD)
        w.put(r, 22, share, "engine", "0.000000")
        _link(ws, r, 1, d["record_id"], rows)
    r1 = 5 + len(df)
    for k, col in (("line", "K"), ("comp", "M"), ("usd", "S"), ("f", "T"), ("w", "U")):
        ctx.ranges[f"nsfr_{k}"] = rng("NSFR_Data", col, 6, r1)
    _link_checks(ctx, ws, "NSFR_Data", 23, r1, "Q")
    ws.auto_filter.ref = f"A5:AB{r1}"
    w.widths([6, 7, 13, 9, 22, 22, 11, 14, 12, 8, 18, 14, 11, 30, 30, 26, 14, 8, 14, 9, 14, 10, 14, 9, 9])
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)


def sheet_deriv_data(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write Deriv_Data: the derivative records behind the §249.107 NSFR derivatives terms."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("Deriv_Data")
    w = Writer(ws)
    df = inp.deriv_rows.sort_values(["key", "table", "record_id"]).reset_index(drop=True)
    w.title(f"Deriv_Data - inputs of the NSFR derivatives formula (§249.107) on {inp.as_of}",
            "App VIII derivatives rows NSFR-102..113 (S.DC) and, when present, VM provided in excess of the liability (EXCESS-VM, §249.107(b)(3)).",
            "Purple = engine-assigned; black = formulas. The asset RSF factor (EXCESS-VM rows only) comes from the collateral-class table on Rules.")
    hdr = ["#", "Table", "Record id", "Product", "Collateral class", "Currency", "Rule id (engine)", "Formula input key (engine)", "Amount field (engine)",
           "Amount, native mn (engine)", "FX to USD", "Amount USD mn", "Asset RSF factor (Rules)", "RSF USD mn (excess VM)"]
    w.header(5, 1, hdr)
    for i, d in enumerate(df.to_dict("records")):
        r = 6 + i
        w.put(r, 1, i + 1, "label", F_INT)
        _desc_cells(ctx, w, r, 2, d, ["table", "record_id", "product", "collateral_class", "currency"], rows, 17)
        w.put(r, 7, d["rule_id"], "engine")
        w.put(r, 8, d["key"], "engine")
        w.put(r, 9, d["amount_field"], "engine")
        _linked_amount(ctx, w, r, 10, d, rows, 15, 17)
        w.put(r, 11, f"={_fx_formula(ctx, f'F{r}')}", "formula", "0.0000")
        w.put(r, 12, f"=J{r}*K{r}", "formula", F_USD)
        # Asset RSF factor and excess-VM RSF: one formula per column (D-126). It returns "" except on
        # excess-VM rows; a blank collateral class is looked up as "(none)" on Rules.
        w.put(r, 13, f'=IF($H{r}<>"EXCESS-VM","",INDEX({ctx.ranges['asset_f']},MATCH(IF(E{r}="","(none)",E{r}),{ctx.ranges['asset_cc']},0)))', "formula", F_RATE)
        w.put(r, 14, f'=IF($H{r}<>"EXCESS-VM","",L{r}*M{r})', "formula", F_USD)
        _link(ws, r, 1, d["record_id"], rows)
    r1 = 5 + max(len(df), 1)
    for k, col in (("key", "H"), ("usd", "L"), ("w", "N")):
        ctx.ranges[f"deriv_{k}"] = rng("Deriv_Data", col, 6, r1)
    _link_checks(ctx, ws, "Deriv_Data", 15, r1, "J")
    ws.auto_filter.ref = f"A5:T{r1}"
    w.widths([6, 7, 13, 9, 12, 8, 12, 12, 20, 14, 8, 14, 12, 14, 14, 9])
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)


def sheet_stwf_data(ctx: Ctx, rows: dict[str, int]) -> None:
    """Write STWF_Data: one row per wSTWF match with the FR Y-15 weight lookup."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("STWF_Data")
    w = Writer(ws)
    df = inp.stwf_rows.sort_values(["stwf_item", "stwf_column", "rule_id", "record_id"]).reset_index(drop=True)
    from .. import rules as rules_mod
    from .trace_sheets import record_amount_formula

    # Amount field of each wSTWF rule (App. VII and supplementary), for the linked amounts.
    stwf_fields = {r.rule_id: r.amount.expr for r in (*rules_mod.load_rules("STWF"), *rules_mod.load_supplementary_rules("STWF"))}
    w.title(f"STWF_Data - weighted short-term wholesale funding match rows of {inp.as_of}",
            "Purple = engine-assigned (rule, Y-15 item and column). Black = formulas: USD amount = the record's FR2052a field x FX from Config (D-121), weight from the Rules grid. "
            "Columns P-Q: the engine's USD amount and the check that the linked amount agrees.",
            "Item 1.d (firm short positions) takes the column of the record's own maturity (D-58); 'GT1Y' = beyond one year, no weight. Intragroup funding excluded.")
    hdr = ["#", "Table", "Record id", "Product", "Counterparty", "Collateral class", "Maturity bucket", "Currency", "Rule id (engine)", "Y-15 item (engine)",
           "Y-15 column (engine)", "Amount USD mn (engine)", "Weight key", "Weight (Rules)", "Weighted USD mn"]
    w.header(5, 1, hdr)
    for i, d in enumerate(df.to_dict("records")):
        r = 6 + i
        w.put(r, 1, i + 1, "label", F_INT)
        _desc_cells(ctx, w, r, 2, d, ["table", "record_id", "product", "counterparty", "collateral_class", "maturity_bucket", "currency"], rows, 18)
        w.put(r, 9, d["rule_id"], "engine")
        w.put(r, 10, d["stwf_item"], "engine")
        w.put(r, 11, d["stwf_column"], "engine")
        # Linked amount (D-121): the record's FR2052a field named by the rule, times the FX rate from Config.
        _linked_amount(ctx, w, r, 12, d, rows, 16, 18, fx_cell=f"H{r}", engine_value=float(d["amount_usd"]),
                       amount_field=stwf_fields.get(d["rule_id"]) or "")
        w.put(r, 13, f'=J{r}&"|"&K{r}', "formula")
        w.put(r, 14, f"=INDEX({ctx.ranges['stwf_w']},MATCH(M{r},{ctx.ranges['stwf_key']},0))", "formula", F_RATE)
        w.put(r, 15, f"=L{r}*N{r}", "formula", F_USD)
        _link(ws, r, 1, d["record_id"], rows)
    r1 = 5 + len(df)
    for k, col in (("item", "J"), ("col", "K"), ("usd", "L"), ("dw", "O")):
        ctx.ranges[f"stwf_{k}"] = rng("STWF_Data", col, 6, r1)
    _link_checks(ctx, ws, "STWF_Data", 16, r1, "L")
    ws.auto_filter.ref = f"A5:U{r1}"
    w.widths([6, 7, 13, 9, 22, 11, 14, 8, 12, 8, 8, 14, 9, 9, 14, 14, 9])
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)


# ============================================================================ LCR
class Calc:
    """Row-by-row writer for a formula tab: A ref | B item | C cite | D value | E basis."""

    def __init__(self, ctx: Ctx, ws, sheet: str):
        """Start a calculation tab at its first free row."""
        self.ctx, self.ws, self.sheet, self.w = ctx, ws, sheet, Writer(ws)
        self.r = 6
        self.n = 0

    def section(self, text: str) -> None:
        """Write a numbered section heading (for example "4. Inflow cap (§249.30(a)(2))")."""
        self.r += 1
        self.w.section(self.r, text, 5)
        self.r += 1

    def line(self, key: str, item: str, cite: str, formula: str, fmt: str = F_USD, basis: str = "", engine: Any = None, kind: str = "usd",
             recon_item: str | None = None, style: str = "formula") -> str:
        """Write one calculation line (label, cite, live formula, basis note) and register it for reconciliation when an engine value is given."""
        self.n += 1
        r = self.r
        self.w.put(r, 1, f"{self.sheet}-{self.n:02d}", "label")
        self.w.put(r, 2, item, "total" if style == "total" else "label")
        self.w.put(r, 3, cite, "label")
        self.w.put(r, 4, formula, "total" if style == "total" else ("link" if style == "link" else "formula"), fmt)
        if style == "total":
            self.ws.cell(row=r, column=4).number_format = fmt
        self.w.put(r, 5, basis, "note")
        ref = A(self.sheet, "D", r)
        self.ctx.refs[key] = ref
        if engine is not None:
            self.ctx.rec(self.sheet, recon_item or item, cite, ref, engine, kind)
        self.r += 1
        return f"$D${r}"


def sheet_lcr(ctx: Ctx) -> None:
    """Write the LCR tab: every step of §249.20 to §249.30 as live formulas over LCR_Data and Config, in rule order.

    Sections: 1 HQLA and Level 2 caps (§249.20-.22), 2-3 outflows and inflows by paragraph, 4 inflow cap (§249.30(a)(2)), 5 maturity mismatch add-on (§249.30(b)), 6 TNCO and LCR (§249.30, §249.10), 7 detail by rule line.
    """
    inp = ctx.inp
    L = inp.lcr
    h = L.hqla
    ws = ctx.wb.create_sheet("LCR")
    c = Calc(ctx, ws, "LCR")
    w = c.w
    w.title(f"LCR - liquidity coverage ratio, 12 CFR part 249 subparts B-D, as of {inp.as_of} (formulas only)",
            f"{inp.firm.name} - USD millions - Data: synthetic (fictional bank)",
            "Every value is a live formula over LCR_Data (record match rows) x Rules (rates) x Config (OAP, reserve requirement). "
            "Click a cell and follow its references down to the FR 2052a record (LCR_Data column A links to the record on FR2052a).")
    w.header(5, 1, ["Ref", "Item", "CFR cite", "USD mn / ratio", "Basis"])
    R = ctx.ranges
    comp, wcol, usd, rate, para, day, line = R["lcr_comp"], R["lcr_w"], R["lcr_usd"], R["lcr_rate"], R["lcr_para"], R["lcr_day"], R["lcr_line"]
    S = lambda cmp: f'SUMIFS({wcol},{comp},"{cmp}")'  # noqa: E731
    FV = lambda cmp: f'SUMPRODUCT(({comp}="{cmp}")*{usd}*SIGN({rate}))'  # noqa: E731
    # headline (filled after the ratio row is known)
    hl = c.r
    c.r += 5
    c.section("1. High-quality liquid assets (§249.20-.22)")
    c.line("lcr.l1_fv", "Level 1 eligible HQLA fair value (incl. subtractive items)", "§249.21(b)(1)", f"={FV('HQLA_L1')}", basis="sum of USD amount x sign(rate) of HQLA_L1 rows", engine=h["L1_fair_value"])
    l1g = c.line("lcr.l1_gross", "Level 1 weighted amount before the reserve requirement", "§249.21(b)(1)", f"={S('HQLA_L1')}", basis="SUMIFS weighted, component HQLA_L1")
    # Q-014 (Decision D-144): the amount deducted is the requirement only when I.A.3 is reported gross, else 0 (Config, D-133).
    rbr = c.line("lcr.rbr", "Reserve balance requirement deducted (0 unless I.A.3 is reported gross)", "§249.21(b)(1); Reg D §204.5",
                 f"={ctx.names['RBR_DED']}", basis="Config: =IF(I.A.3 gross flag, requirement, 0) (D-144)", style="link", engine=h["reserve_balance_requirement"])
    l1 = c.line("lcr.l1", "Level 1 liquid asset amount", "§249.21(b)(1)", f"={l1g}-{rbr}", engine=h["L1"])
    c.line("lcr.l2a_fv", "Level 2A fair value", "§249.21(b)(2)", f"={FV('HQLA_L2A')}", engine=h["L2A_fair_value"])
    l2a = c.line("lcr.l2a", "Level 2A liquid asset amount (85%)", "§249.21(b)(2)", f"={S('HQLA_L2A')}", basis="rates in Rules carry the 15% haircut", engine=h["L2A"])
    c.line("lcr.l2b_fv", "Level 2B fair value", "§249.21(b)(3)", f"={FV('HQLA_L2B')}", engine=h["L2B_fair_value"])
    l2b = c.line("lcr.l2b", "Level 2B liquid asset amount (50%)", "§249.21(b)(3)", f"={S('HQLA_L2B')}", engine=h["L2B"])
    n = ctx.names
    l2c = c.line("lcr.l2_cap", "Level 2 cap excess amount", "§249.21(d)", f"=MAX(0,{l2a}+{l2b}-{n['L2_CAP']}*{l1})", basis="MAX(0, L2A + L2B - 0.6667 x L1)", engine=h["l2_cap_excess"])
    l2bc = c.line("lcr.l2b_cap", "Level 2B cap excess amount", "§249.21(e)", f"=MAX(0,{l2b}-{l2c}-{n['L2B_CAP']}*({l1}+{l2a}))", basis="MAX(0, L2B - L2 cap excess - 0.1765 x (L1 + L2A))", engine=h["l2b_cap_excess"])
    unadj = c.line("lcr.unadj", "Unadjusted excess HQLA amount", "§249.21(c)", f"={l2c}+{l2bc}", engine=h["unadjusted_excess"])
    u1 = c.line("lcr.u1", "Unwind adjustment to level 1", "§249.21(f)(1)", f"={S('HQLA_ADJ_L1')}", basis="secured funding / lending / asset exchanges maturing within 30 days (App VI tables 7-9)", engine=h["unwind_L1"])
    u2a = c.line("lcr.u2a", "Unwind adjustment to level 2A", "§249.21(f)(2)", f"={S('HQLA_ADJ_L2A')}", engine=h["unwind_L2A"])
    u2b = c.line("lcr.u2b", "Unwind adjustment to level 2B", "§249.21(f)(3)", f"={S('HQLA_ADJ_L2B')}", engine=h["unwind_L2B"])
    al1 = c.line("lcr.al1", "Adjusted level 1 liquid asset amount", "§249.21(f)(1)", f"={l1}+{u1}", engine=h["adj_L1"])
    al2a = c.line("lcr.al2a", "Adjusted level 2A liquid asset amount", "§249.21(f)(2)", f"={l2a}+{u2a}", engine=h["adj_L2A"])
    al2b = c.line("lcr.al2b", "Adjusted level 2B liquid asset amount", "§249.21(f)(3)", f"={l2b}+{u2b}", engine=h["adj_L2B"])
    al2c = c.line("lcr.al2_cap", "Adjusted level 2 cap excess amount", "§249.21(h)", f"=MAX(0,{al2a}+{al2b}-{n['L2_CAP']}*{al1})", engine=h["adj_l2_cap_excess"])
    al2bc = c.line("lcr.al2b_cap", "Adjusted level 2B cap excess amount", "§249.21(i)", f"=MAX(0,{al2b}-{al2c}-{n['L2B_CAP']}*({al1}+{al2a}))", engine=h["adj_l2b_cap_excess"])
    adj = c.line("lcr.adj", "Adjusted excess HQLA amount", "§249.21(g)", f"={al2c}+{al2bc}", engine=h["adjusted_excess"])
    exc = c.line("lcr.excess", "Greater of unadjusted and adjusted excess HQLA", "§249.21(a)(4)", f"=MAX({unadj},{adj})", engine=h["excess_deducted"])
    hqla = c.line("lcr.hqla", "HQLA amount", "§249.21(a)", f"={l1}+{l2a}+{l2b}-{exc}", style="total", engine=h["hqla"])
    cats = L.by_category()
    known = list(lcr_mod.PARAGRAPH_LABELS)
    extra = [p for p in cats["paragraph"] if p not in known]
    for title, compname, prefix, total_engine in (("2. Outflow amounts by category (§249.32)", "OUTFLOW", "§249.32", L.outflows),
                                                   ("3. Inflow amounts by category (§249.33)", "INFLOW", "§249.33", L.inflows)):
        c.section(title)
        first = c.r
        eng = cats[cats["component"] == compname].set_index("paragraph")["weighted_usd"].to_dict()
        for p in [k for k in known if k.startswith(prefix)] + [p for p in extra if p.startswith(prefix) or p == ""]:
            c.line(f"lcr.cat.{compname}.{p}", f"{lcr_mod.PARAGRAPH_LABELS.get(p, 'other / unclassified')}", p,
                   f'=SUMIFS({wcol},{comp},"{compname}",{para},"{p}")', engine=float(eng.get(p, 0.0)), recon_item=f"{compname.title()}s {p}")
        last = c.r - 1
        tot = c.line(f"lcr.{compname.lower()}s", f"Total {compname.lower()} amount (all {compname} rows)", prefix, f'={S(compname)}', style="total", engine=total_engine,
                     basis="SUMIFS over all rows, independent of the category split")
        c.line(f"lcr.{compname.lower()}s.unalloc", "Check: total less the categories above (expect 0)", "", f"={tot}-SUM($D${first}:$D${last})", engine=0.0, recon_item=f"{compname.title()}s not allocated to a category")
        if compname == "OUTFLOW":
            out = tot
        else:
            inn = tot
    c.section("4. Inflow cap (§249.30(a)(2))")
    capamt = c.line("lcr.cap", "75% of total outflow amount", "§249.30(a)(2)", f"={n['INFLOW_CAP']}*{out}")
    capped = c.line("lcr.inflows_capped", "Inflows counted: MIN(inflows, 75% of outflows)", "§249.30(a)(2)", f"=MIN({inn},{capamt})", engine=L.inflows_capped)
    c.line("lcr.cap_binding", "Inflow cap binding?", "§249.30(a)(2)", f'=IF({inn}>{capamt},"YES","NO")', fmt="@", engine="YES" if L.inflow_cap_binding else "NO", kind="text")
    # --- maturity mismatch add-on table
    c.section("5. Maturity mismatch add-on (§249.30(b)): day-by-day net cumulative maturity outflow, days 1-30")
    r = c.r
    w.header(r, 1, ["Day", "Outflows maturing (in-scope categories)", "Inflows maturing (in-scope categories)", "Cumulative outflows", "Cumulative inflows", "Net cumulative maturity outflow"])
    ws.row_dimensions[r].height = 42
    t0 = r + 1
    mma = L.mma_table.set_index("day")
    for d in range(1, 31):
        rr = t0 + d - 1
        w.put(rr, 1, d, "label", F_INT)
        w.put(rr, 2, f'=SUMIFS({wcol},{comp},"OUTFLOW",{day},$A{rr})', "formula", F_USD)
        w.put(rr, 3, f'=SUMIFS({wcol},{comp},"INFLOW",{day},$A{rr})', "formula", F_USD)
        w.put(rr, 4, f"=B{rr}" if d == 1 else f"=D{rr - 1}+B{rr}", "formula", F_USD)
        w.put(rr, 5, f"=C{rr}" if d == 1 else f"=E{rr - 1}+C{rr}", "formula", F_USD)
        w.put(rr, 6, f"=D{rr}-E{rr}", "formula", F_USD)
        ctx.rec("LCR", f"Add-on table day {d}: net cumulative maturity outflow", "§249.30(b)", A("LCR", "F", rr), float(mma.loc[d, "net_cumulative_outflow"]))
    t1 = t0 + 29
    ctx.refs["lcr.mma_rows"] = f"{t0}:{t1}"
    c.r = t1 + 2
    peak = c.line("lcr.mma_peak", "Peak net cumulative maturity outflow (days 1-30)", "§249.30(b)", f"=MAX($F${t0}:$F${t1})", engine=float(L.mma_table["net_cumulative_outflow"].max()))
    c.line("lcr.mma_peak_day", "Day of the peak", "§249.30(b)", f"=INDEX($A${t0}:$A${t1},MATCH({peak},$F${t0}:$F${t1},0))", fmt=F_INT)
    d30 = c.line("lcr.mma_d30", "Net cumulative maturity outflow on day 30", "§249.30(b)", f"=$F${t1}", engine=float(L.mma_table["net_cumulative_outflow"].iloc[-1]))
    addon = c.line("lcr.addon", "Maturity mismatch add-on: MAX(0, peak) - MAX(0, day 30)", "§249.30(b)", f"=MAX(0,{peak})-MAX(0,{d30})", style="total", engine=L.addon)
    c.section("6. Total net cash outflow and LCR (§249.30, §249.10)")
    net = c.line("lcr.net", "Outflows - inflows counted + add-on (before the OAP)", "§249.30(a)", f"={out}-{capped}+{addon}", engine=L.net_before_oap)
    oap = c.line("lcr.oap", "Outflow adjustment percentage (Config)", "§249.30(c)", f"={n['OAP']}", fmt=F_PCT, style="link", engine=L.oap, kind="rate")
    tnco = c.line("lcr.tnco", "Total net cash outflow amount", "§249.30(a)", f"={oap}*{net}", style="total", engine=L.tnco)
    ratio = c.line("lcr.ratio", "Liquidity coverage ratio = HQLA / TNCO", "§249.10(b)", f'=IF({tnco}>0,{hqla}/{tnco},"n/a")', fmt=F_PCT, style="total", engine=L.ratio, kind="ratio")
    c.line("lcr.label", "Ratio label", "§249.1(b)(1)(i)", f"={ctx.names['RATIO_LABEL']}", fmt="@", style="link")
    ctx.names.update({"LCR": A("LCR", "D", int(ratio.split("$")[-1])), "HQLA": A("LCR", "D", int(hqla.split("$")[-1])), "TNCO": A("LCR", "D", int(tnco.split("$")[-1]))})
    # headline
    w.put(hl, 2, "LCR", "label_b")
    w.put(hl, 4, f"={ratio}", "link", F_PCT)
    w.put(hl + 1, 2, "HQLA amount", "label_b")
    w.put(hl + 1, 4, f"={hqla}", "link", F_USD)
    w.put(hl + 2, 2, "Total net cash outflow amount", "label_b")
    w.put(hl + 2, 4, f"={tnco}", "link", F_USD)
    w.put(hl + 3, 2, "Ratio label", "label_b")
    w.put(hl + 3, 4, f"={ctx.names['RATIO_LABEL']}", "link")
    # --- detail by rule line
    c.section("7. Detail by rule line (every LCR line: SUMIFS over LCR_Data by line id)")
    r = c.r
    w.header(r, 1, ["Line", "Description", "CFR cite", "Weighted USD mn", "Component", "Rate (Rules)", "USD amount", "# rows"])
    lines = L.lines.sort_values(["component", "line_id"]).reset_index(drop=True)
    for i, ln in enumerate(lines.to_dict("records")):
        rr = r + 1 + i
        w.put(rr, 1, ln["line_id"])
        w.put(rr, 2, ln["description"])
        w.put(rr, 3, ln["cfr_cite"])
        w.put(rr, 4, f"=SUMIFS({wcol},{line},$A{rr})", "formula", F_USD)
        w.put(rr, 5, ln["component"])
        key = ln["line_id"].split("+", 1)[1] if "+" in ln["line_id"] else ln["line_id"]
        key = inp.lcr_rows.loc[inp.lcr_rows["line_id"] == ln["line_id"], "rate_key"].iloc[0] if (inp.lcr_rows["line_id"] == ln["line_id"]).any() else key
        w.put(rr, 6, f'={_rate_formula(ctx, chr(34) + key + chr(34))}', "link", F_RATE)
        w.put(rr, 7, f"=SUMIFS({usd},{line},$A{rr})", "formula", F_USD)
        w.put(rr, 8, f"=COUNTIF({line},$A{rr})", "formula", F_INT)
        ctx.rec("LCR lines", f"{ln['line_id']} weighted", ln["cfr_cite"], A("LCR", "D", rr), float(ln["weighted_usd"]))
        ctx.rec("LCR lines", f"{ln['line_id']} USD amount", ln["cfr_cite"], A("LCR", "G", rr), float(ln["amount_usd"]))
        ctx.rec("LCR lines", f"{ln['line_id']} record rows", ln["cfr_cite"], A("LCR", "H", rr), int(ln["n_records"]), "count")
    w.widths({"A": 16, "B": 58, "C": 30, "D": 20, "E": 44, "F": 22, "G": 16, "H": 9})
    ws.freeze_panes = "A6"
    print_setup(ws, title_rows="5:5")
    protect(ws)


# ============================================================================ NSFR
def sheet_nsfr(ctx: Ctx) -> None:
    """Write the NSFR tab: ASF and RSF by factor, the §249.107 derivatives terms, the RSF adjustment and the ratio, as live formulas."""
    inp = ctx.inp
    N = inp.nsfr
    D = N.derivatives
    ws = ctx.wb.create_sheet("NSFR")
    c = Calc(ctx, ws, "NSFR")
    w = c.w
    w.title(f"NSFR - net stable funding ratio, 12 CFR part 249 subpart K, as of {inp.as_of} (formulas only)",
            f"{inp.firm.name} - USD millions - Data: synthetic (fictional bank)",
            "ASF / RSF are SUMIFS over NSFR_Data (factor from Rules); the derivatives RSF is built step by step from Deriv_Data per §249.107; RSF adjustment from Config.")
    w.header(5, 1, ["Ref", "Item", "CFR cite", "USD mn / ratio", "Basis"])
    R = ctx.ranges
    comp, f_, wcol, usd, line = R["nsfr_comp"], R["nsfr_f"], R["nsfr_w"], R["nsfr_usd"], R["nsfr_line"]
    dk, du, dw = R["deriv_key"], R["deriv_usd"], R["deriv_w"]
    n = ctx.names
    hl = c.r
    c.r += 4
    bf = N.by_factor()
    rule_factors = {"ASF": set(), "RSF": set()}
    for rr in inp.rules:
        if rr.framework == "NSFR" and rr.component in rule_factors and rr.rate is not None:
            rule_factors[rr.component].add(float(rr.rate))
    totals = {}
    for compname, title, cite, eng_total in (("ASF", "1. Available stable funding by factor (§249.103-.104)", "§249.103-.104", N.asf),
                                             ("RSF", "2. Required stable funding by factor, before derivatives and adjustment (§249.105-.106)", "§249.105-.106", N.rsf_lines_total)):
        c.section(title)
        first = c.r
        eng = bf[bf["component"] == compname].set_index("factor")["weighted_usd"].to_dict()
        for fac in sorted(rule_factors[compname] | set(eng)):
            r = c.r
            c.line(f"nsfr.{compname}.{fac:g}", f"{compname} at factor", cite, f'=SUMIFS({wcol},{comp},"{compname}",{f_},$F${r})',
                   engine=float(eng.get(fac, 0.0)), recon_item=f"{compname} at factor {fac:g}", basis="factor bucket in column F")
            w.put(r, 6, fac, "label", F_PCT)
        last = c.r - 1
        tot = c.line(f"nsfr.{compname.lower()}", f"Total {compname} ({'all ASF rows' if compname == 'ASF' else 'all RSF rows'})", cite, f'=SUMIFS({wcol},{comp},"{compname}")',
                     style="total", engine=eng_total, basis="SUMIFS over all rows, independent of the factor split")
        c.line(f"nsfr.{compname.lower()}.unalloc", "Check: total less the factor rows above (expect 0)", "", f"={tot}-SUM($D${first}:$D${last})", engine=0.0,
               recon_item=f"{compname} not allocated to a listed factor")
        totals[compname] = tot
    c.section("3. Derivatives RSF (§249.107), step by step from Deriv_Data")
    DS = lambda *keys: "+".join(f'SUMIFS({du},{dk},"{k}")' for k in keys)  # noqa: E731
    t110 = c.line("nsfr.t110", "Gross derivative asset values (T110)", "§249.107(f)(1)", f"={DS('NSFR-110')}", engine=D["T110_gross_asset"])
    t111 = c.line("nsfr.t111", "Eligible variation margin received (T111)", "§249.107(f)(1)(i)-(ii)", f"={DS('NSFR-111')}", engine=D["T111_vm_received_eligible"])
    t112 = c.line("nsfr.t112", "Gross derivative liability values (T112)", "§249.107(f)(2)", f"={DS('NSFR-112')}", engine=D["T112_gross_liability"])
    t113 = c.line("nsfr.t113", "Variation margin provided (T113)", "§249.107(f)(2)", f"={DS('NSFR-113')}", engine=D["T113_vm_provided"])
    tda = c.line("nsfr.tda", "Total derivative asset amount = T110 - T111", "§249.107(e)(1)", f"={t110}-{t111}", engine=D["total_derivative_asset"])
    tdl = c.line("nsfr.tdl", "Total derivative liability amount = T112 - T113", "§249.107(e)(2)", f"={t112}-{t113}", engine=D["total_derivative_liability"])
    cur = c.line("nsfr.current", "NSFR derivatives asset amount = MAX(0, asset - liability), RSF 100%", "§249.107(b)(1), (d)(1)", f"=MAX(0,{tda}-{tdl})", engine=D["current_rsf"])
    c.line("nsfr.dliab", "NSFR derivatives liability amount = MAX(0, liability - asset) (ASF 0%)", "§249.107(c), (d)(2)", f"=MAX(0,{tdl}-{tda})", engine=D["nsfr_derivatives_liability_amount"])
    t102 = c.line("nsfr.t102", "Gross derivative liabilities incl. settlements (T102 + T103)", "§249.107(b)(5)", f"={DS('NSFR-102', 'NSFR-103')}", engine=D["T102_T103_gross_liability_plus_settlements"])
    pvc = c.line("nsfr.pvc", "Potential valuation changes: 5% x (T102 + T103)", "§249.107(b)(5)", f"={n['DERIV_PVC']}*{t102}", engine=D["potential_valuation_rsf"])
    t104 = c.line("nsfr.t104", "CCP default fund contributions (T104)", "§249.107(b)(6)", f"={DS('NSFR-104')}", engine=D["T104_dfc"])
    t105 = c.line("nsfr.t105", "Initial margin provided (T105)", "§249.107(b)(7)", f"={DS('NSFR-105')}", engine=D["T105_im_provided"])
    dfc = c.line("nsfr.dfcim", "DFC and IM: 85% x (T104 + T105)", "§249.107(b)(6)-(7)", f"={n['DERIV_DFC_IM']}*({t104}+{t105})", engine=D["dfc_im_rsf"])
    t106 = c.line("nsfr.t106", "100%-RSF assets pledged as IM / DFC (T106-T109)", "§249.107(b)(7)", f"={DS('NSFR-106', 'NSFR-107', 'NSFR-108', 'NSFR-109')}", engine=D["T106_T109_100pct_assets_pledged"])
    share = c.line("nsfr.share", "IM share of T104 + T105 (top-up applies to IM only, D-60)", "§249.107(b)(6)-(7); D-60", f"=IF(({t104}+{t105})>0,{t105}/({t104}+{t105}),1)", fmt=F_PCT,
                   engine=D["topup_share"], kind="rate")
    top = c.line("nsfr.topup", "Top-up: 15% x T106-T109 x IM share", "§249.107(b)(7)", f"={n['DERIV_TOPUP']}*{t106}*{share}", engine=D["topup_rsf"])
    c.line("nsfr.exvm", "Variation margin provided in excess of the liability", "§249.107(b)(3); D-61", f'=SUMIFS({du},{dk},"EXCESS-VM")', engine=D["excess_vm_provided"])
    exr = c.line("nsfr.exvm_rsf", "RSF of excess VM at the asset's §249.106 factor", "§249.107(b)(3); D-61", f'=SUMIFS({dw},{dk},"EXCESS-VM")', engine=D["excess_vm_rsf"])
    agr = c.line("nsfr.agent", "IM for unguaranteed agent-cleared trades (switch off: no rows)", "§249.107(b)(7); D-62", f'=SUMIFS({dw},{dk},"AGENT-IM")', engine=D["agent_im_rsf"])
    drsf = c.line("nsfr.deriv", "Derivatives RSF", "§249.107(b)", f"={cur}+{pvc}+{dfc}+{top}+{exr}+{agr}", style="total", engine=D["derivatives_rsf"])
    c.section("4. RSF adjustment and NSFR (§249.100, §249.105(b))")
    before = c.line("nsfr.rsf_before", "RSF before adjustment = RSF lines + derivatives RSF", "§249.105(a)", f"={totals['RSF']}+{drsf}", engine=N.rsf_before_adjustment)
    adjp = c.line("nsfr.adj", "RSF adjustment percentage (Config)", "§249.105(b)", f"={n['RSF_ADJ']}", fmt=F_PCT, style="link", engine=N.rsf_adjustment, kind="rate")
    rsf = c.line("nsfr.rsf", "Required stable funding amount", "§249.105", f"={adjp}*{before}", style="total", engine=N.rsf)
    asf = totals["ASF"]
    ratio = c.line("nsfr.ratio", "Net stable funding ratio = ASF / RSF", "§249.100(b)", f'=IF({rsf}>0,{asf}/{rsf},"n/a")', fmt=F_PCT, style="total", engine=N.ratio, kind="ratio")
    ctx.names.update({"NSFR": A("NSFR", "D", int(ratio.split("$")[-1])), "ASF": A("NSFR", "D", int(asf.split("$")[-1])), "RSF": A("NSFR", "D", int(rsf.split("$")[-1]))})
    w.put(hl, 2, "NSFR", "label_b")
    w.put(hl, 4, f"={ratio}", "link", F_PCT)
    w.put(hl + 1, 2, "Available stable funding", "label_b")
    w.put(hl + 1, 4, f"={asf}", "link", F_USD)
    w.put(hl + 2, 2, "Required stable funding", "label_b")
    w.put(hl + 2, 4, f"={rsf}", "link", F_USD)
    c.section("5. Detail by rule line (every ASF / RSF line: SUMIFS over NSFR_Data by line id)")
    r = c.r
    w.header(r, 1, ["Line", "Description", "CFR cite", "Weighted USD mn", "Component", "Factor (Rules)", "USD amount", "# rows"])
    lines = N.lines[N.lines["component"].isin(["ASF", "RSF"])].sort_values(["component", "rule_id"]).reset_index(drop=True)
    for i, ln in enumerate(lines.to_dict("records")):
        rr = r + 1 + i
        w.put(rr, 1, ln["rule_id"])
        w.put(rr, 2, ln["description"])
        w.put(rr, 3, ln["cfr_cite"])
        w.put(rr, 4, f"=SUMIFS({wcol},{line},$A{rr})", "formula", F_USD)
        w.put(rr, 5, ln["component"])
        key = inp.nsfr_rows.loc[inp.nsfr_rows["rule_id"] == ln["rule_id"], "rate_key"].iloc[0]
        w.put(rr, 6, f'={_rate_formula(ctx, chr(34) + key + chr(34))}', "link", F_RATE)
        w.put(rr, 7, f"=SUMIFS({usd},{line},$A{rr})", "formula", F_USD)
        w.put(rr, 8, f"=COUNTIF({line},$A{rr})", "formula", F_INT)
        ctx.rec("NSFR lines", f"{ln['rule_id']} weighted", ln["cfr_cite"], A("NSFR", "D", rr), float(ln["weighted_usd"]))
        ctx.rec("NSFR lines", f"{ln['rule_id']} USD amount", ln["cfr_cite"], A("NSFR", "G", rr), float(ln["amount_usd"]))
        ctx.rec("NSFR lines", f"{ln['rule_id']} record rows", ln["cfr_cite"], A("NSFR", "H", rr), int(ln["n_records"]), "count")
    w.widths({"A": 16, "B": 58, "C": 30, "D": 20, "E": 44, "F": 14, "G": 16, "H": 9})
    ws.freeze_panes = "A6"
    print_setup(ws, title_rows="5:5")
    protect(ws)


# ============================================================================ wSTWF
def sheet_stwf(ctx: Ctx) -> None:
    """Write the wSTWF tab: weighted short-term wholesale funding by FR Y-15 item and category, as live formulas."""
    inp = ctx.inp
    S = inp.stwf
    ws = ctx.wb.create_sheet("wSTWF")
    w = Writer(ws)
    w.title(f"wSTWF - weighted short-term wholesale funding (FR Y-15 Schedule G, §217.406) on {inp.as_of} (formulas only)",
            "USD millions. Daily early-warning estimate; the binding figure is the four-quarter average of filed FR Y-15 values (Config C9, D-59).",
            "Amounts: SUMIFS over STWF_Data by item and column; weights: Rules grid; weighted = amount x weight.")
    R = ctx.ranges
    items = list(CATEGORY_OF_ITEM)
    cols = list(COLUMNS)
    hr = 6
    w.header(hr, 1, ["Item", "Category", "A: <= 30 days", "B: 31-90 days", "C: 91-180 days", "D: 181-365 days", "Total"])
    w.put(hr - 1, 1, "1. Amount by item and remaining maturity (USD mn)", "label_b")
    tab = S.table.set_index(["item", "column"])
    for i, it in enumerate(items):
        r = hr + 1 + i
        w.put(r, 1, it)
        w.put(r, 2, CATEGORY_OF_ITEM[it], "label", F_INT)
        for j, col in enumerate(cols):
            w.put(r, 3 + j, f'=SUMIFS({R["stwf_usd"]},{R["stwf_item"]},$A{r},{R["stwf_col"]},"{col}")', "formula", F_USD)
            ctx.rec("wSTWF", f"Item {it} column {col} amount", "§217.406", A("wSTWF", get_column_letter(3 + j), r), float(tab.loc[(it, col), "amount_usd"]))
        w.put(r, 7, f"=SUM(C{r}:F{r})", "formula", F_USD)
    a1 = hr + len(items)
    r = a1 + 1
    w.put(r, 1, "Total", "label_b")
    for j in range(5):
        cl = get_column_letter(3 + j)
        w.put(r, 3 + j, f"=SUM({cl}{hr + 1}:{cl}{a1})", "total", F_USD)
    r += 1
    w.put(r, 1, "Item 1.d beyond one year (no weight)", "label")
    w.put(r, 7, f'=SUMIFS({R["stwf_usd"]},{R["stwf_item"]},"1.d",{R["stwf_col"]},"GT1Y")', "formula", F_USD)
    hr2 = r + 3
    w.put(hr2 - 1, 1, "2. Weights (§217.406 Table 1, from Rules)", "label_b")
    w.header(hr2, 1, ["Item", "Category", "A", "B", "C", "D", ""])
    for i, it in enumerate(items):
        rr = hr2 + 1 + i
        w.put(rr, 1, it)
        w.put(rr, 2, CATEGORY_OF_ITEM[it], "label", F_INT)
        for j, col in enumerate(cols):
            w.put(rr, 3 + j, f'=INDEX({R["stwf_w"]},MATCH($A{rr}&"|{col}",{R["stwf_key"]},0))', "link", F_RATE)
    hr3 = hr2 + len(items) + 3
    w.put(hr3 - 1, 1, "3. Weighted amount = amount x weight (USD mn)", "label_b")
    w.header(hr3, 1, ["Item", "Category", "A", "B", "C", "D", "Total weighted"])
    for i, it in enumerate(items):
        rr = hr3 + 1 + i
        w.put(rr, 1, it)
        w.put(rr, 2, CATEGORY_OF_ITEM[it], "label", F_INT)
        for j in range(4):
            cl = get_column_letter(3 + j)
            w.put(rr, 3 + j, f"={cl}{hr + 1 + i}*{cl}{hr2 + 1 + i}", "formula", F_USD)
        w.put(rr, 7, f"=SUM(C{rr}:F{rr})", "formula", F_USD)
        ctx.rec("wSTWF", f"Item {it} weighted", "§217.406", A("wSTWF", "G", rr), float(S.table.loc[S.table["item"] == it, "weighted_usd"].sum()))
    b1 = hr3 + len(items)
    r = b1 + 1
    w.put(r, 1, "wSTWF (daily)", "label_b")
    w.put(r, 7, f"=SUM(G{hr3 + 1}:G{b1})", "total", F_USD)
    ctx.names["WSTWF"] = A("wSTWF", "G", r)
    ctx.rec("wSTWF", "Weighted short-term wholesale funding (daily)", "§217.406", ctx.names["WSTWF"], S.total)
    ctx.rec("wSTWF", "Unweighted short-term wholesale funding", "FR Y-15 G", A("wSTWF", "G", a1 + 1), float(S.table["amount_usd"].sum()))
    r += 1
    w.put(r, 1, "wSTWF in USD bn vs Config average (category threshold test uses the four-quarter average)", "label")
    w.put(r, 7, f"=G{r - 1}/1000", "formula", "#,##0.00")
    w.put(r + 1, 1, "Config average wSTWF (USD bn)", "label")
    w.put(r + 1, 7, f"={ctx.names['AVG_WSTWF_BN']}", "link", "#,##0.00")
    w.widths([44, 9, 16, 16, 16, 16, 18])
    ws.freeze_panes = "A6"
    print_setup(ws)
    protect(ws)


__all__ = ["Ctx", "ReconRow", "sheet_config", "sheet_rules", "sheet_records", "sheet_lcr_data", "sheet_nsfr_data", "sheet_deriv_data",
           "sheet_stwf_data", "sheet_lcr", "sheet_nsfr", "sheet_stwf", "_plan_data_ranges", "_record_rows", "A", "rng", "F_NUM4"]
