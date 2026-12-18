"""Report tabs: README, Dashboard, Forecast, ILST (+ daily), Indicators, Indicator history, Ratio history, Review,
Model inventory, Issues, Validation, Audit, Metadata.

Plain-English summary:
    Writes the reader-facing tabs of the workbook from the logged results
    (report_tables.py) and the inputs. Engine output that cannot be recomputed in
    the sheet is pasted as a value and colored as engine output; anything that can
    be recomputed from logged inputs is a live formula reconciled to the engine
    (Decision D-115).

Headline ratios on the Dashboard are links to the formula tabs (named ranges LCR, NSFR, ...). Report content that
the engine logged (EWS statuses, review records, registers) is pasted as engine output; where a figure can be
recomputed from logged inputs (forecast ladder gaps, ILST waterfall, survival, buffer surplus) it is a formula and
is reconciled to the engine.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from typing import Any

import numpy as np
import pandas as pd
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment
from openpyxl.worksheet.hyperlink import Hyperlink

from .. import reference_data
from ..controls import registers
from .tab_names import DISPLAY_NAMES, SHEET_ORDER  # numbered tab names and tab order (D-128)
from .calc_sheets import BCL_EXCLUSION_NOTE, A, Ctx, rng
from .styles import (FONT, cf_fill, F_DATE, F_INT, F_PCT, F_SCI, F_USD, LEGEND, Writer, df_table, get_column_letter, pass_fail, print_setup, protect,
                     status_colors)

DISCLAIMERS = [
    # Felix, 2026-12-16 (Decision D-167): one neutral fact about the data, no cautionary wording; when real
    # data is loaded this line names the data source instead.
    "Data: synthetic (fictional bank). Every record describes a fictional Category III firm (Lakeshore Example Bancorp).",
    "ILLUSTRATIVE AND UNCALIBRATED: all EWS thresholds, ILST shock parameters, haircuts, daily caps, management-action capacities, "
    "behavioral run-off / rollover / draw rates and internal targets are placeholders that need calibration and approval by the firm.",
    "The system never declares a CFP stage; explanations are drafts until a reviewer acts and never change any number or status.",
]

DISPLAY_FMT = {"pct": "0.00%", "pp": '0.00%;-0.00%', "pct_change": "0.00%", "ratio": "0.000", "days": "0", "bp": "0", "count": "0"}


SHEET_GUIDE = [
    ("README", "This page: purpose, run identity, legend, disclaimers, tab guide."),
    ("Dashboard", "Overall EWS state and breach type, LCR / NSFR / wSTWF / ILST headline (links to the formula tabs), 29 indicators with the status before the use limit, "
                  "breach type, CFP trigger and override note, trend charts, reconciliation status."),
    ("Config", "Firm category, average wSTWF, reserve requirement and the I.A.3 gross flag, targets (inputs); OAP / RSF adjustment looked up from the §249.30(c) / "
               "§249.105(b) tables; the user-entered 252.34(g) limits, buffer concentration limits and deposit-baseline use-limit settings (what-if; the engine reads "
               "only the YAML files) with statuses by formula tied to the engine."),
    ("FR2052a", "Every FR 2052a record of the as-of date, with formula counts of its LCR / NSFR / wSTWF rows."),
    ("Product_Map", "How each FR 2052a product maps to the LCR, NSFR and wSTWF: products with their rules, and every Appendix VI / VII / VIII rule with its filters and counts."),
    ("Record_Checks", "Traceability of every record: Appendix I to IV checks of its fields (live formulas) and tie-out of its amounts to its source rows."),
    ("Source_Rows", "The front-office rows (synthetic positions and derived rows) behind each FR 2052a record: codes, dates and facts as booking and settlement "
                    "systems hold them, the FR 2052a fields mapped from them by formula, and the unrounded amounts, linked to the record."),
    ("Positions", "The booking and settlement system extract (raw input): one line per position with ids, codes, dates, trade facts and amounts."),
    ("Customer_Master", "Synthetic customer master: customers and retail pools with their front-office customer type (also a CSV file)."),
    ("Securities_Master", "Synthetic securities master: securities with their front-office asset type, issuer, maturity and rating (also a CSV file)."),
    ("Collateral_Master", "Synthetic collateral master: the collateral item behind each position, its security or asset type, pledge purpose and end date."),
    ("Source_Mappings", "The Liquidity Risk mapping tables: front-office product, security, customer, desk, book, settlement and other codes to FR 2052a "
                        "values, and the day-count table that turns maturity dates into Appendix IV-a buckets."),
    ("Appendix_Lists", "FR 2052a Appendix I to IV lists (products, sub-products, counterparties, collateral class, forward start, asset categories, buckets)."),
    ("LCR_Data", "LCR match rows (record x rule line): engine-assigned rule / component / amount; FX, rate and weighted amount by formula."),
    ("NSFR_Data", "NSFR ASF / RSF match rows, same layout."),
    ("Deriv_Data", "Inputs of the §249.107 derivatives formula."),
    ("STWF_Data", "wSTWF match rows with Y-15 item and column."),
    ("Rules", "Every LCR / NSFR / wSTWF / supplementary rule with its rate (the single source of rates), regulatory constants, Y-15 weights."),
    ("LCR", "LCR built line by line with formulas and cites: HQLA and caps, outflows, inflows, 75% cap, day-by-day add-on, OAP, TNCO, ratio; every rule line."),
    ("NSFR", "NSFR: ASF and RSF by factor, derivatives RSF step by step, RSF adjustment, ratio; every rule line."),
    ("wSTWF", "wSTWF by Y-15 item, maturity column and weight."),
    ("Forecast", "Cash-flow ladder (contractual and behavioral separately, cumulative gaps by formula), assumptions, projected LCR / NSFR, deposit-band comparison."),
    ("ILST", "Reg YY stress test per scenario: survival horizon, day-30 waterfall, PRE and POST actions side by side, governing buffer by formula (lower of discounted "
             "value and 30-day monetizable), surplus, binding scenario, reverse stress, shock parameters."),
    ("ILST_Daily", "Daily cumulative waterfall per scenario and layer (days 0-365); stressed net, monetization and closing position by formula."),
    ("Indicators", "Indicator catalog; every status recomputed by formula from the metrics and threshold rules and checked against the engine; threshold rules with a fires? formula; metrics (LCR / NSFR linked); full driver attribution with an add-up check."),
    ("Indicator_History", "Status heat-map, 250 dates x 29 indicators, and the overall state / escalation tier per date."),
    ("Ratio_History", "LCR / NSFR / wSTWF history (engine) with the 100% line and internal targets; feeds the Dashboard charts."),
    ("Review", "Review queue, status detail (breach type, status before the use limit, CFP trigger, override note), explanations (AI-drafted / template label state, "
               "checks), decisions, overrides, approvals, IC-01 sign-off, blank sign-off block."),
    ("Model_Inventory", "Model inventory: SR 26-2 / SR 10-6 mapping, AI scope (footnote 3), interim compensating control IC-01."),
    ("Issues", "Findings and limitations register (D-188): each item labeled by category and what closes it, the open internal findings FND-01 and FND-02 (banners), validation findings, interim controls."),
    ("Validation", "Model Validation Summary: checks, sensitivities, outcomes, findings, limitations."),
    ("Reconciliation", "Every Excel calculation line vs the Python engine at $0.01; record counts and completeness; overall PASS / FAIL."),
    ("Audit", "Audit-log extract, hash-chain verification and head hash."),
    ("Metadata", "Workbook version, code version, input / config hashes, named ranges, EUC controls."),
]


def _f(v: Any) -> Any:
    """A value ready for a cell (missing values become empty)."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _num(v: Any) -> float | None:
    """A value as a float, or None if missing or not a number."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def _chart_common(ch: LineChart) -> None:
    """Shared chart settings (size, axis titles, legend position)."""
    ch.roundedCorners = False
    if ch.legend is not None:
        ch.legend.position = "b"
        ch.legend.overlay = False
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    if ch.title is not None:
        try:
            ch.title.overlay = False
        except AttributeError:
            pass


def _style_series(ch: LineChart, styles: list[tuple[str, str, float]]) -> None:
    """Set color, dash style and width of each chart line."""
    for s, (color, dash, width) in zip(ch.series, styles):
        s.smooth = False
        s.marker.symbol = "none"
        s.graphicalProperties.line.solidFill = color
        s.graphicalProperties.line.width = int(width * 12700)
        if dash:
            s.graphicalProperties.line.dashStyle = dash


# ============================================================================ Ratio history
def sheet_ratio_history(ctx: Ctx) -> None:
    """Write Ratio_History: LCR, NSFR and wSTWF over time, with a chart."""
    inp = ctx.inp
    ts = inp.tables["ratios_timeseries"]
    ts = ts[ts["date"] <= inp.as_of].sort_values("date").reset_index(drop=True)
    ov = inp.tables["ews_overall_history"].set_index("date")
    ws = ctx.wb.create_sheet("Ratio_History")
    w = Writer(ws)
    w.title("Ratio_History - LCR / NSFR / wSTWF per business day (engine history run) with the 100% line and internal targets",
            "Engine output (results/ratios_timeseries.csv); the reference lines are formulas (targets from Config).",
            "The as-of row equals the LCR / NSFR tabs (see Reconciliation). Feeds the Dashboard charts.")
    hdr = ["Date", "LCR", "NSFR", "100% minimum", "Internal LCR target", "Internal NSFR target", "wSTWF (USD mn)", "HQLA (USD mn)", "TNCO (USD mn)",
           "Overall EWS state", "Escalation tier", "Chart axis label (first day of month)"]
    w.header(5, 1, hdr)
    prev_month = None
    for i, r in enumerate(ts.to_dict("records")):
        rr = 6 + i
        w.put(rr, 1, r["date"])
        w.put(rr, 2, _f(r.get("lcr")), "engine", F_PCT)
        w.put(rr, 3, _f(r.get("nsfr")), "engine", F_PCT)
        w.put(rr, 4, 1, "label", F_PCT)
        w.put(rr, 5, f"={ctx.names['LCR_TARGET']}", "link", F_PCT)
        w.put(rr, 6, f"={ctx.names['NSFR_TARGET']}", "link", F_PCT)
        w.put(rr, 7, _f(r.get("wstwf")), "engine", F_USD)
        w.put(rr, 8, _f(r.get("lcr_hqla")), "engine", F_USD)
        w.put(rr, 9, _f(r.get("lcr_tnco")), "engine", F_USD)
        o = ov.loc[r["date"]] if r["date"] in ov.index else None
        w.put(rr, 10, None if o is None else o["overall_state"], "engine")
        w.put(rr, 11, None if o is None else _f(o["escalation_tier"]), "engine", F_INT)
        mth = str(r["date"])[:7]
        w.put(rr, 12, mth if mth != prev_month else None)
        prev_month = mth
    last = 5 + len(ts)
    ctx.refs["hist_rows"] = f"6:{last}"
    status_colors(ws, f"J6:J{last}")
    if len(ts) and ts["date"].iloc[-1] == inp.as_of:
        ctx.rec("History", "LCR on the as-of date (history run vs LCR tab)", "", A("Ratio_History", "B", last), inp.lcr.ratio, "ratio")
        ctx.rec("History", "NSFR on the as-of date (history run vs NSFR tab)", "", A("Ratio_History", "C", last), inp.nsfr.ratio, "ratio")
        ctx.refs["hist_lcr_asof"] = A("Ratio_History", "B", last)
    w.widths([12, 10, 10, 10, 12, 12, 14, 14, 14, 14, 10, 14])
    ws.freeze_panes = "B6"
    print_setup(ws, landscape=False, title_rows="5:5")
    protect(ws)


# ============================================================================ Forecast
def sheet_forecast(ctx: Ctx) -> None:
    """Write the Forecast tab: contractual ladder gaps and projected ratios; recomputable figures are formulas reconciled to the engine."""
    inp = ctx.inp
    F = inp.forecast
    ws = ctx.wb.create_sheet("Forecast")
    w = Writer(ws)
    w.title(f"Forecast - cash-flow ladder, behavioral assumptions, projected LCR / NSFR and deposit-baseline bands, from {inp.as_of}",
            "Ladder flows are engine output by day; net, behavioral and cumulative gaps are formulas. Projection paths are engine output; summary statistics are formulas.",
            "Behavioral assumptions are ILLUSTRATIVE (version in Metadata); editing them here does not re-run the engine (config/assumptions is the system of record).")
    if "ladder_BAU" not in F:
        w.put(5, 1, f"Forecast results not available for {inp.as_of}: run `python -m liquidity_ews forecast --date {inp.as_of}`.", "warn")
        protect(ws)
        return
    r = 5
    # ---- projection summary (formulas over the path tables written further down)
    w.section(r, "1. Projected LCR / NSFR summary (formulas over the paths in section 3; target from Config)", 10)
    r += 1
    w.header(r, 1, ["Scenario", "Horizon (days)", "LCR day 0", "Minimum LCR", "Day of minimum", "First day below internal target", "First day below 100%",
                    "LCR at horizon end", "Minimum NSFR (weekly)", "First day NSFR below target"])
    sum_r0 = r + 1
    r = sum_r0 + 4 + 2
    # ---- ladder
    w.section(r, "2. Cash-flow ladder: contractual and behavioral (BAU, REG_STRESS) shown separately (USD mn; day 91 = beyond day 90)", 16)
    r += 1
    hdr = ["Day", "Bucket", "Contractual inflows", "Contractual outflows", "Contractual net", "Contractual cumulative gap",
           "BAU behavioral adj. inflows", "BAU behavioral adj. outflows", "BAU behavioral inflows", "BAU behavioral outflows", "BAU behavioral net", "BAU behavioral cumulative",
           "REG_STRESS adj. inflows", "REG_STRESS adj. outflows", "REG_STRESS behavioral net", "REG_STRESS behavioral cumulative"]
    w.header(r, 1, hdr)
    ws.row_dimensions[r].height = 40
    lb, ls = F["ladder_BAU"].reset_index(drop=True), F.get("ladder_REG_STRESS")
    ls = ls.reset_index(drop=True) if ls is not None else None
    l0 = r + 1
    for i, d in enumerate(lb.to_dict("records")):
        rr = l0 + i
        w.put(rr, 1, int(d["day"]), "label", F_INT)
        w.put(rr, 2, d["label"])
        w.put(rr, 3, d["contractual_inflows"], "engine", F_USD)
        w.put(rr, 4, d["contractual_outflows"], "engine", F_USD)
        w.put(rr, 5, f"=C{rr}-D{rr}", "formula", F_USD)
        w.put(rr, 6, f"=E{rr}" if i == 0 else f"=F{rr - 1}+E{rr}", "formula", F_USD)
        w.put(rr, 7, d["behavioral_adj_inflows"], "engine", F_USD)
        w.put(rr, 8, d["behavioral_adj_outflows"], "engine", F_USD)
        w.put(rr, 9, f"=C{rr}+G{rr}", "formula", F_USD)
        w.put(rr, 10, f"=D{rr}+H{rr}", "formula", F_USD)
        w.put(rr, 11, f"=I{rr}-J{rr}", "formula", F_USD)
        w.put(rr, 12, f"=K{rr}" if i == 0 else f"=L{rr - 1}+K{rr}", "formula", F_USD)
        if ls is not None:
            s = ls.iloc[i]
            w.put(rr, 13, s["behavioral_adj_inflows"], "engine", F_USD)
            w.put(rr, 14, s["behavioral_adj_outflows"], "engine", F_USD)
            w.put(rr, 15, f"=(C{rr}+M{rr})-(D{rr}+N{rr})", "formula", F_USD)
            w.put(rr, 16, f"=O{rr}" if i == 0 else f"=P{rr - 1}+O{rr}", "formula", F_USD)
        if int(d["day"]) in (1, 7, 30, 90):
            dd = int(d["day"])
            ctx.rec("Forecast", f"Contractual cumulative gap through day {dd}", "ladder", A("Forecast", "F", rr), float(d["contractual_cumulative"]))
            ctx.rec("Forecast", f"BAU behavioral cumulative gap through day {dd}", "ladder", A("Forecast", "L", rr), float(d["behavioral_cumulative"]))
            if ls is not None:
                ctx.rec("Forecast", f"REG_STRESS behavioral cumulative gap through day {dd}", "ladder", A("Forecast", "P", rr), float(ls.iloc[i]["behavioral_cumulative"]))
    r = l0 + len(lb) + 1
    # ---- projection paths
    w.section(r, "3. Projected LCR / NSFR paths (engine roll-forward; BAU and REG_STRESS)", 10)
    r += 1
    w.header(r, 1, ["Day", "Date", "BAU LCR", "REG_STRESS LCR", "Internal LCR target", "100% minimum", "BAU below target (1/0)", "REG_STRESS below target (1/0)",
                    "BAU below 100% (1/0)", "REG_STRESS below 100% (1/0)", "Chart axis label"])
    pb, pr = F.get("projection_lcr_path_BAU"), F.get("projection_lcr_path_REG_STRESS")
    p0 = r + 1
    n = len(pb)
    for i in range(n):
        rr = p0 + i
        w.put(rr, 1, int(pb.iloc[i]["day"]), "label", F_INT)
        w.put(rr, 2, pb.iloc[i]["date"])
        w.put(rr, 3, _f(pb.iloc[i]["lcr"]), "engine", F_PCT)
        w.put(rr, 4, _f(pr.iloc[i]["lcr"]) if pr is not None else None, "engine", F_PCT)
        w.put(rr, 5, f"={ctx.names['LCR_TARGET']}", "link", F_PCT)
        w.put(rr, 6, 1, "label", F_PCT)
        w.put(rr, 7, f"=IF(C{rr}<E{rr},1,0)", "formula", F_INT)
        w.put(rr, 8, f"=IF(D{rr}<E{rr},1,0)", "formula", F_INT)
        w.put(rr, 9, f"=IF(C{rr}<F{rr},1,0)", "formula", F_INT)
        w.put(rr, 10, f"=IF(D{rr}<F{rr},1,0)", "formula", F_INT)
        dd = int(pb.iloc[i]["day"])
        w.put(rr, 11, str(dd) if dd % 10 == 0 else None)
    p1 = p0 + n - 1
    ctx.refs["proj_rows"] = f"{p0}:{p1}"
    nb, nr_ = F.get("projection_nsfr_path_BAU"), F.get("projection_nsfr_path_REG_STRESS")
    r = p1 + 2
    w.header(r, 1, ["Day (NSFR, weekly)", "Date", "BAU NSFR", "REG_STRESS NSFR", "Internal NSFR target", "BAU below target (1/0)", "REG_STRESS below target (1/0)"])
    q0 = r + 1
    for i in range(len(nb)):
        rr = q0 + i
        w.put(rr, 1, int(nb.iloc[i]["day"]), "label", F_INT)
        w.put(rr, 2, nb.iloc[i]["date"])
        w.put(rr, 3, _f(nb.iloc[i]["nsfr"]), "engine", F_PCT)
        w.put(rr, 4, _f(nr_.iloc[i]["nsfr"]) if nr_ is not None else None, "engine", F_PCT)
        w.put(rr, 5, f"={ctx.names['NSFR_TARGET']}", "link", F_PCT)
        w.put(rr, 6, f"=IF(C{rr}<E{rr},1,0)", "formula", F_INT)
        w.put(rr, 7, f"=IF(D{rr}<E{rr},1,0)", "formula", F_INT)
    q1 = q0 + len(nb) - 1
    # ---- summary formulas
    ps = F.get("projection_summary")
    psi = ps.set_index(["scenario", "horizon_days"]) if ps is not None else None
    k = 0
    for scen, lcol, tcol, hcol, ncol, ntcol in (("BAU", "C", "G", "I", "C", "F"), ("REG_STRESS", "D", "H", "J", "D", "G")):
        for hz in (30, 90):
            rr = sum_r0 + k
            k += 1
            end = p0 + hz
            nend = q0 + int(nb.loc[nb["day"] <= hz].shape[0]) - 1
            L_ = f"${lcol}${p0}:${lcol}${end}"
            D_ = f"$A${p0}:$A${end}"
            w.put(rr, 1, scen)
            w.put(rr, 2, hz, "label", F_INT)
            w.put(rr, 3, f"=${lcol}${p0}", "formula", F_PCT)
            w.put(rr, 4, f"=MIN({L_})", "formula", F_PCT)
            w.put(rr, 5, f"=INDEX({D_},MATCH(D{rr},{L_},0))", "formula", F_INT)
            w.put(rr, 6, f'=IF(SUM(${tcol}${p0}:${tcol}${end})=0,"none",INDEX({D_},MATCH(1,${tcol}${p0}:${tcol}${end},0)))', "formula", F_INT)
            w.put(rr, 7, f'=IF(SUM(${hcol}${p0}:${hcol}${end})=0,"none",INDEX({D_},MATCH(1,${hcol}${p0}:${hcol}${end},0)))', "formula", F_INT)
            w.put(rr, 8, f"=${lcol}${end}", "formula", F_PCT)
            w.put(rr, 9, f"=MIN(${ncol}${q0}:${ncol}${nend})", "formula", F_PCT)
            w.put(rr, 10, f'=IF(SUM(${ntcol}${q0}:${ntcol}${nend})=0,"none",INDEX($A${q0}:$A${nend},MATCH(1,${ntcol}${q0}:${ntcol}${nend},0)))', "formula", F_INT)
            if psi is not None and (scen, hz) in psi.index:
                e = psi.loc[(scen, hz)]
                ctx.rec("Forecast", f"{scen} {hz}d minimum projected LCR", "projection", A("Forecast", "D", rr), float(e["min_lcr"]), "ratio")
                ctx.rec("Forecast", f"{scen} {hz}d day of minimum LCR", "projection", A("Forecast", "E", rr), int(e["day_of_min"]), "count")
                for col, key in (("F", "first_day_below_target"), ("G", "first_day_below_100pct")):
                    v = _num(e[key])
                    ctx.rec("Forecast", f"{scen} {hz}d {key.replace('_', ' ')}", "projection", A("Forecast", col, rr), "none" if v is None else str(int(v)), "text")
                ctx.rec("Forecast", f"{scen} {hz}d minimum projected NSFR", "projection", A("Forecast", "I", rr), float(e["min_nsfr"]), "ratio")
    ctx.refs["proj_summary_r0"] = str(sum_r0)
    # ---- assumptions and bands (section 3 placed after the paths to keep the ladder near the top)
    r = q1 + 3
    w.section(r, "4. Behavioral assumptions used (ILLUSTRATIVE; config/assumptions/behavioral_assumptions.csv is the system of record)", 12)
    r += 1
    au = F.get("assumptions_used")
    if au is not None:
        e0 = au.iloc[0]
        w.put(r, 1, f"Version {e0.get('version')}; source {e0.get('source')}; owner {e0.get('owner')}; approval {e0.get('approval_date')}", "note")
        r += 1
        cols = ["scenario", "product", "counterparty_group", "insured", "collateral", "behavior", "runoff_30d", "runoff_90d", "rollover_30d", "rollover_90d",
                "draw_30d", "draw_90d", "haircut", "cite", "notes"]
        cols = [c for c in cols if c in au.columns]
        fm = {c: F_PCT for c in ("runoff_30d", "runoff_90d", "rollover_30d", "rollover_90d", "draw_30d", "draw_90d", "haircut")}
        kinds = {c: "input" for c in fm}
        r = df_table(w, r, 1, au[cols], kind="label", formats=fm, kinds=kinds) + 2
    w.section(r, "5. Deposit-baseline bands: before / after the band widening (interim compensating control IC-01)", 12)
    r += 1
    w.put(r, 1, registers.INTERIM_CONTROL_TEXT, "warn")
    r += 1
    bc = F.get("band_comparison")
    if bc is not None:
        before = bc[bc["band_inflation"] == 1.0].set_index(["sample", "horizon"])
        after = bc[bc["band_inflation"] != 1.0].set_index(["sample", "horizon"])
        w.header(r, 1, ["Sample", "Horizon (business days)", "Coverage before (m=1.00)", "Coverage after", "Change (pp)", "Coverage target", "Meets target after?",
                        "Kupiec p-value before", "Kupiec p-value after", "Median relative band width before", "Median relative band width after", "Band inflation"])
        b0 = r + 1
        for i, key in enumerate(after.index):
            rr = b0 + i
            a, b = after.loc[key], before.loc[key] if key in before.index else None
            w.put(rr, 1, key[0])
            w.put(rr, 2, int(key[1]), "label", F_INT)
            w.put(rr, 3, None if b is None else b["coverage"], "engine", F_PCT)
            w.put(rr, 4, a["coverage"], "engine", F_PCT)
            w.put(rr, 5, f"=D{rr}-C{rr}", "formula", F_PCT)
            w.put(rr, 6, a["coverage_target"], "engine", F_PCT)
            w.put(rr, 7, f'=IF(D{rr}>=F{rr},"YES","NO")', "formula")
            w.put(rr, 8, None if b is None else b["kupiec_pvalue"], "engine", F_SCI)
            w.put(rr, 9, a["kupiec_pvalue"], "engine", F_SCI)
            w.put(rr, 10, None if b is None else b["median_rel_band_width_pre_stress"], "engine", F_PCT)
            w.put(rr, 11, a["median_rel_band_width_pre_stress"], "engine", F_PCT)
            w.put(rr, 12, a["band_inflation"], "engine", "0.00")
        r = b0 + len(after) + 1
        w.put(r, 1, "Coverage is measured in-sample on synthetic history; the widening is conservative parameterization pending empirical backtesting "
                    "against actual deposit outflow data (ISS-04, MI-06).", "note")
    w.widths([12, 14, 14, 14, 14, 16, 14, 14, 14, 14, 14, 14, 14, 14, 14, 16])
    ws.freeze_panes = "C5"
    print_setup(ws)
    ws.print_area = f"A1:P{ws.max_row}"
    protect(ws)


# ============================================================================ ILST
ILST_MODULES = ["deposit_decay", "wholesale_rollover", "collateral_triggers", "facility_drawdown", "inflow_rollover"]


def sheet_ilst_daily(ctx: Ctx) -> dict[tuple[str, str], tuple[int, int]]:
    """Write ILST_Daily: daily stressed flows per scenario and layer; return the row block of each (scenario, layer)."""
    inp = ctx.inp
    d = inp.ilst["ilst_daily"].copy()
    ws = ctx.wb.create_sheet("ILST_Daily")
    w = Writer(ws)
    w.title(f"ILST_Daily - daily cumulative stressed waterfall per scenario and layer, days 0-365, as of {inp.as_of}",
            "Engine output (purple): opening liquidity and the cumulative contractual / behavioral / action / funding-channel amounts. Formulas (black): stressed net, "
            "monetization, positions, wall flag.",
            "Sign: + = source of liquidity, - = use. Closing = opening + stressed net (contractual + shocks + fixed actions) + monetization / funding raised. "
            "Wall = closing below minus the ILST tolerance (Rules).")
    act = [c for c in d.columns if c.startswith("action_") and c.endswith("_cum")]
    chan = [c for c in d.columns if c.endswith("_cum") and c not in ["contractual_cum", "stressed_net_cum", "monetization_cum"] + [f"{m}_cum" for m in ILST_MODULES] + act]
    flows = ["contractual_cum"] + [f"{m}_cum" for m in ILST_MODULES] + act
    hdr = ["Scenario", "Layer", "Day", "Opening liquidity"] + [c[:-4].replace("_", " ") for c in flows] + ["Stressed net (cum)"] + \
          [c[:-4].replace("_", " ") for c in chan] + ["Monetization / funding raised (cum)", "Position before monetization", "Closing position", "Wall (1/0)"]
    w.header(5, 1, hdr)
    ws.row_dimensions[5].height = 54
    c_open = 4
    c_flow0 = 5
    c_net = c_flow0 + len(flows)
    c_ch0 = c_net + 1
    c_mon = c_ch0 + len(chan)
    c_pos, c_close, c_wall = c_mon + 1, c_mon + 2, c_mon + 3
    L = get_column_letter
    order = {"IDIOSYNCRATIC": 0, "MARKET_WIDE": 1, "COMBINED": 2}
    d["_o"] = d["scenario"].map(order).fillna(9)
    d["_l"] = d["layer"].map({"PRE": 0, "POST": 1})
    d = d.sort_values(["_o", "scenario", "_l", "day"]).reset_index(drop=True)
    blocks: dict[tuple[str, str], tuple[int, int]] = {}
    for i, rec in enumerate(d.to_dict("records")):
        r = 6 + i
        key = (rec["scenario"], rec["layer"])
        b = blocks.get(key)
        blocks[key] = (b[0] if b else r, r)
        w.put(r, 1, rec["scenario"])
        w.put(r, 2, rec["layer"])
        w.put(r, 3, int(rec["day"]), "label", F_INT)
        w.put(r, c_open, rec["opening_liquidity"], "engine", F_USD)
        for j, c in enumerate(flows):
            w.put(r, c_flow0 + j, _f(rec.get(c)), "engine", F_USD)
        w.put(r, c_net, f"=SUM({L(c_flow0)}{r}:{L(c_net - 1)}{r})", "formula", F_USD)
        for j, c in enumerate(chan):
            w.put(r, c_ch0 + j, _f(rec.get(c)), "engine", F_USD)
        w.put(r, c_mon, f"=SUM({L(c_ch0)}{r}:{L(c_mon - 1)}{r})" if chan else "=0", "formula", F_USD)
        w.put(r, c_pos, f"={L(c_open)}{r}+{L(c_net)}{r}", "formula", F_USD)
        w.put(r, c_close, f"={L(c_pos)}{r}+{L(c_mon)}{r}", "formula", F_USD)
        w.put(r, c_wall, f"=IF({L(c_close)}{r}<-{ctx.names['ILST_EPS']},1,0)", "formula", F_INT)
    ctx.refs["ilst_cols"] = json.dumps({"open": L(c_open), "net": L(c_net), "mon": L(c_mon), "pos": L(c_pos), "close": L(c_close), "wall": L(c_wall),
                                        "flows": {c: L(c_flow0 + j) for j, c in enumerate(flows)}, "chan": {c: L(c_ch0 + j) for j, c in enumerate(chan)}})
    ws.auto_filter.ref = f"A5:{L(c_wall)}{5 + len(d)}"
    w.widths([15, 7, 6] + [14] * (c_wall - 3))
    ws.freeze_panes = "D6"
    print_setup(ws)
    protect(ws)
    return blocks


def sheet_ilst(ctx: Ctx, blocks: dict[tuple[str, str], tuple[int, int]]) -> None:
    """Write the ILST tab: waterfall, survival horizon and Reg YY buffer surplus per scenario, as formulas over ILST_Daily where possible."""
    inp = ctx.inp
    I = inp.ilst
    ws = ctx.wb.create_sheet("ILST")
    w = Writer(ws)
    w.title(f"ILST - Reg YY internal liquidity stress test (12 CFR 252.35 / 252.157), as of {inp.as_of}",
            "Survival horizon, waterfall, net stressed need, buffer and surplus are formulas over ILST_Daily; the governing buffer is a formula, the lower of the discounted value and the 30-day monetizable amount (engine values, D-141, D-136); reverse-stress multipliers are engine output.",
            "ALL SHOCK PARAMETERS, HAIRCUTS, DAILY CAPS AND ACTION CAPACITIES ARE ILLUSTRATIVE AND UNCALIBRATED. PRE and POST management actions are reported side by side, never blended.")
    cols = json.loads(ctx.refs["ilst_cols"])
    S = "ILST_Daily"
    scen = [s for s in ("IDIOSYNCRATIC", "MARKET_WIDE", "COMBINED") if (s, "PRE") in blocks] + sorted({s for s, _ in blocks} - {"IDIOSYNCRATIC", "MARKET_WIDE", "COMBINED"})
    summ = I["ilst_summary"].set_index(["scenario", "layer"]) if "ilst_summary" in I else None
    r = 5
    w.section(r, "1. Survival horizon and headline per scenario: PRE and POST management actions side by side", 2 + 2 * len(scen))
    r += 1
    ws.row_dimensions[r].height = 30
    w.put(r, 1, "Item", "header")
    w.put(r, 2, "Basis", "header")
    for j, s in enumerate(scen):
        w.put(r, 3 + 2 * j, f"{s} PRE", "header", wrap=True, align="center")
        w.put(r, 4 + 2 * j, f"{s} POST", "header", wrap=True, align="center")
    r += 1
    items = [
        ("survival", "Survival horizon (days; first day the closing position is negative)", "first day with wall flag = 1; '>365' if none"),
        ("open", "Opening liquidity (unrestricted reserves)", "day 0"),
        ("net1", "Net stressed outflow through day 1 (overnight)", "- stressed net, day 1"),
        ("net30", "Net stressed outflow through day 30", "- stressed net, day 30"),
        ("mon30", "Monetization / funding raised through day 30", "day 30"),
        ("close30", "Closing position, day 30", "day 30"),
        ("net90", "Net stressed outflow through day 90", "- stressed net, day 90"),
        ("close365", "Closing position, day 365", "day 365"),
        ("peak", "Peak net stressed need, days 0-30", "MAX(0, -MIN(stressed net, days 0-30))"),
    ]
    pos = {}
    for k, (key, label, basis) in enumerate(items):
        rr = r + k
        pos[key] = rr
        w.put(rr, 1, label)
        w.put(rr, 2, basis, "note")
        for j, s in enumerate(scen):
            for li, lay in enumerate(("PRE", "POST")):
                if (s, lay) not in blocks:
                    continue
                b0, b1 = blocks[(s, lay)]
                col = 3 + 2 * j + li
                day = lambda dd: b0 + dd  # noqa: E731
                if key == "survival":
                    fr = f"{S}!${cols['wall']}${b0}:${cols['wall']}${b1}"
                    dr = f"{S}!$C${b0}:$C${b1}"
                    f = f'=IF(SUM({fr})=0,">365",INDEX({dr},MATCH(1,{fr},0)))'
                    fmt = F_INT
                elif key == "open":
                    f, fmt = f"={S}!${cols['open']}${day(0)}", F_USD
                elif key in ("net1", "net30", "net90"):
                    f, fmt = f"=-{S}!${cols['net']}${day(int(key[3:]))}", F_USD
                elif key == "mon30":
                    f, fmt = f"={S}!${cols['mon']}${day(30)}", F_USD
                elif key == "close30":
                    f, fmt = f"={S}!${cols['close']}${day(30)}", F_USD
                elif key == "close365":
                    f, fmt = f"={S}!${cols['close']}${b1}", F_USD
                else:
                    f, fmt = f"=MAX(0,-MIN({S}!${cols['net']}${day(0)}:${cols['net']}${day(30)}))", F_USD
                w.put(rr, col, f, "formula" if key in ("survival", "peak") else "link", fmt, align="right" if key == "survival" else None)
                ref = A("ILST", get_column_letter(col), rr)
                ctx.refs[f"ilst.{s}.{lay}.{key}"] = ref
                if summ is not None and (s, lay) in summ.index:
                    e = summ.loc[(s, lay)]
                    eng = {"survival": str(e["survival_horizon"]), "open": e["opening_liquidity"], "net1": e["net_stressed_outflow_overnight"],
                           "net30": e["net_stressed_outflow_30-day"], "mon30": e["monetized_30-day"], "close30": e["closing_30-day"], "net90": e["net_stressed_outflow_90-day"],
                           "close365": e["closing_1-year"], "peak": e["peak_need_30d"]}[key]
                    ctx.rec("ILST", f"{s} {lay}: {label}", "252.35(a)", ref, eng if key == "survival" else float(eng), "text" if key == "survival" else "usd")
    status_colors(ws, f"C{pos['survival']}:{get_column_letter(2 + 2 * len(scen))}{pos['survival']}")
    r = r + len(items) + 1
    # ---- day-30 waterfall
    w.section(r, "2. Waterfall through day 30 (cumulative, USD mn): contractual vs each behavioral shock vs actions vs monetization", 2 + 2 * len(scen))
    r += 1
    ws.row_dimensions[r].height = 30
    w.put(r, 1, "Line", "header")
    w.put(r, 2, "Type", "header")
    for j, s in enumerate(scen):
        w.put(r, 3 + 2 * j, f"{s} PRE", "header", wrap=True, align="center")
        w.put(r, 4 + 2 * j, f"{s} POST", "header", wrap=True, align="center")
    r += 1
    wf = [("open", "Opening liquidity", "stock", cols["open"])] + [(c, c[:-4].replace("_", " "), "contractual" if c == "contractual_cum" else
                                                                     ("management action (fixed)" if c.startswith("action_") else "behavioral shock"), L_)
                                                                    for c, L_ in cols["flows"].items()]
    wf += [("net", "Stressed net (sum of the above flows)", "subtotal", cols["net"])]
    wf += [(c, c[:-4].replace("_", " "), "monetization / funding channel", L_) for c, L_ in cols["chan"].items()]
    wf += [("close", "Closing position, day 30", "result", cols["close"])]
    for k, (key, label, typ, col_letter) in enumerate(wf):
        rr = r + k
        w.put(rr, 1, label, "label_b" if typ in ("subtotal", "result") else "label")
        w.put(rr, 2, typ, "note")
        for j, s in enumerate(scen):
            for li, lay in enumerate(("PRE", "POST")):
                if (s, lay) in blocks:
                    w.put(rr, 3 + 2 * j + li, f"={S}!${col_letter}${blocks[(s, lay)][0] + 30}", "link", F_USD)
    r = r + len(wf) + 1
    # ---- buffer
    w.section(r, "3. Reg YY liquidity buffer: net stressed need (PRE actions, as the rule requires; the need measure in column C, peak by default, D-140), buffer, surplus, binding scenario", 10)
    r += 1
    # Q-057 (Decision D-141): the governing buffer is recomputed here from the two engine values
    # (discounted value, 30-day monetizable amount) under the setting in force (Decision D-136).
    gov_setting = str(inp.ilst_buffer_settings.get("governing_value", "discounted_value"))
    w.put(r, 1, "Governing value setting (config/ilst/settings.yaml buffer.governing_value)", "label_b")
    w.put(r, 4, gov_setting, "engine")
    w.put(r, 6, "lower_of_discounted_and_monetizable_30d: the buffer is MIN(discounted, 30-day monetizable); discounted_value: the discounted value", "note")
    gov_ref = f"$D${r}"
    r += 2
    w.header(r, 1, ["Scenario", "Regime", "Need measure", "Net stressed need day 30", "Peak need days 0-30", "External need", "Internal need (IHC; engine)", "Need",
                    "Buffer, governing (formula: lower of discounted value and 30-day monetizable, less any concentration exclusion)", "Surplus", "Status", "Binding",
                    "Discounted value of buffer assets (engine)", "Monetizable within 30 days (engine)", "Excluded for buffer concentration (engine)",
                    "Governing basis (formula)", "Engine basis"])
    ws.row_dimensions[r].height = 56
    buf = I.get("ilst_buffer")
    b0r = r + 1
    if buf is not None:
        for k, e in enumerate(buf.to_dict("records")):
            rr = b0r + k
            s = e["scenario"]
            w.put(rr, 1, s)
            w.put(rr, 2, e["regime"])
            w.put(rr, 3, e["need_measure"], "engine")
            bb = blocks[(s, "PRE")][0]
            w.put(rr, 4, f"=MAX(0,-{S}!${cols['net']}${bb + 30})", "formula", F_USD)
            w.put(rr, 5, f"=MAX(0,-MIN({S}!${cols['net']}${bb}:${cols['net']}${bb + 30}))", "formula", F_USD)
            if str(e["regime"]).startswith("252.35"):
                w.put(rr, 6, f'=IF(C{rr}="day30",D{rr},E{rr})', "formula", F_USD)
            else:
                w.put(rr, 6, e["external_need"], "engine", F_USD)
            w.put(rr, 7, e["internal_need"], "engine", F_USD)
            w.put(rr, 8, f"=F{rr}+G{rr}", "formula", F_USD)
            # Step: governing buffer = MIN(discounted, monetizable in 30 days) under the "lower of" setting, else the
            # discounted value; less the amount excluded for buffer concentration (D-159), as ilst/buffer.py.
            low = "lower_of_discounted_and_monetizable_30d"
            w.put(rr, 9, f'=IF({gov_ref}="{low}",MIN(M{rr},N{rr}),M{rr})-O{rr}', "formula", F_USD)
            w.put(rr, 10, f"=I{rr}-H{rr}", "formula", F_USD)
            # Results written before D-141 lack the two columns: the logged buffer stands in for both, so the formula still ties.
            w.put(rr, 13, _f(e.get("buffer_discounted_value", e["buffer"])), "engine", F_USD)
            w.put(rr, 14, _f(e.get("buffer_monetizable_30d", e["buffer"])), "engine", F_USD)
            w.put(rr, 15, _f(e.get("concentration_excluded")) or 0.0, "engine", F_USD)
            w.put(rr, 16, f'=IF(AND({gov_ref}="{low}",N{rr}<M{rr}),"monetizable_30d","discounted_value")', "formula")
            w.put(rr, 17, _f(e.get("buffer_basis")), "engine")
            ctx.rec("ILST buffer", f"{s}: buffer, governing", "252.35(b)(3)", A("ILST", "I", rr), float(e["buffer"]))
            if _f(e.get("buffer_basis")) is not None:
                ctx.rec("ILST buffer", f"{s}: governing basis", "252.35(b)(3)", A("ILST", "P", rr), str(e["buffer_basis"]), "text")
            w.put(rr, 11, f'=IF(J{rr}>=0,"SURPLUS","SHORTFALL")', "formula")
            ctx.rec("ILST buffer", f"{s}: net stressed need", "252.35(b)", A("ILST", "H", rr), float(e["need"]))
            ctx.rec("ILST buffer", f"{s}: surplus", "252.35(b)", A("ILST", "J", rr), float(e["surplus"]))
            ctx.rec("ILST buffer", f"{s}: status", "252.35(b)", A("ILST", "K", rr), str(e["status"]), "text")
        b1r = b0r + len(buf) - 1
        for k in range(len(buf)):
            rr = b0r + k
            w.put(rr, 12, f'=IF(J{rr}=MIN($J${b0r}:$J${b1r}),"BINDING","")', "formula")
        rr = b1r + 2
        w.put(rr, 1, "Binding scenario (smallest surplus)", "label_b")
        w.put(rr, 4, f"=INDEX($A${b0r}:$A${b1r},MATCH(MIN($J${b0r}:$J${b1r}),$J${b0r}:$J${b1r},0))", "formula")
        w.put(rr + 1, 1, "Buffer surplus in the binding scenario", "label_b")
        w.put(rr + 1, 4, f"=MIN($J${b0r}:$J${b1r})", "formula", F_USD)
        ctx.names["ILST_BINDING"] = A("ILST", "D", rr)
        ctx.names["ILST_SURPLUS"] = A("ILST", "D", rr + 1)
        bind = buf.loc[buf["surplus"].idxmin()]
        ctx.rec("ILST buffer", "Binding scenario", "252.35(b)", ctx.names["ILST_BINDING"], str(bind["scenario"]), "text")
        ctx.rec("ILST buffer", "Surplus in the binding scenario", "252.35(b)", ctx.names["ILST_SURPLUS"], float(bind["surplus"]))
        status_colors(ws, f"K{b0r}:K{b1r}")
        # Column O is a pasted engine total, not a link to Config section B, and the two do not add up the
        # same way; the note says so in words (Decision D-139).
        w.put(rr + 2, 1, "Column O (excluded for buffer concentration): " + BCL_EXCLUSION_NOTE, "warn", wrap=True)
        ws.merge_cells(start_row=rr + 2, start_column=1, end_row=rr + 2, end_column=10)
        ws.row_dimensions[rr + 2].height = 56
        r = rr + 4
    # ---- reverse stress
    rv = I.get("ilst_reverse_stress")
    if rv is None:
        # Never skip a section silently: say that the solver was not run (D-129).
        w.section(r, "4. Reverse stress: shock multiplier that breaks the target (engine solver; PRE and POST)", 10)
        w.put(r + 1, 1, f"NOT RUN for {inp.as_of}: run `python -m liquidity_ews ilst --date {inp.as_of} --reverse-stress`, then rebuild the workbook.", "warn")
        r += 3
    else:
        w.section(r, "4. Reverse stress: shock multiplier that breaks the target (engine solver; PRE and POST)", 10)
        r += 1
        cols_rv = [c for c in ["scenario", "layer", "target", "multiplier", "status", "driver", "detail", "drivers"] if c in rv.columns]
        r = df_table(w, r, 1, rv[cols_rv], formats={"multiplier": "0.0000"}) + 2
    # ---- monetization channels
    mo = I.get("ilst_monetization")
    if mo is not None:
        w.section(r, "5. Monetization and funding channels used (engine; haircuts and daily caps ILLUSTRATIVE)", 10)
        r += 1
        r = df_table(w, r, 1, mo[[c for c in ["scenario", "layer", "channel", "pool", "priority", "haircut", "daily_cap_mv", "first_day", "mv_used", "proceeds", "pool_left_mv"] if c in mo.columns]],
                     formats={"haircut": F_PCT, "daily_cap_mv": F_USD, "mv_used": F_USD, "proceeds": F_USD, "pool_left_mv": F_USD}) + 2
    # ---- shock parameters
    w.section(r, "6. Shock parameters (ILLUSTRATIVE - UNCALIBRATED). config/ilst/*.yaml is the system of record: editing here does NOT re-run the ILST.", 10)
    r += 1
    pr = inp.ilst_params
    if not pr.empty:
        r = df_table(w, r, 1, pr, kind="label", kinds={"value": "input"}, formats={"value": "0.00##"}) + 2
    cfg = I.get("ilst_config")
    if cfg is not None:
        w.section(r, "7. Configuration versions and hashes", 10)
        r += 1
        cfg = cfg.copy()
        cfg["path"] = cfg["path"].astype(str).str.replace(r"^.*/config/", "config/", regex=True)
        r = df_table(w, r, 1, cfg)
    w.widths([52, 30, 18, 18, 18, 18, 18, 18, 22, 18, 14, 12, 18, 18, 18, 18, 18])
    ws.freeze_panes = "C5"
    print_setup(ws)
    ws.print_area = f"A1:Q{ws.max_row}"
    protect(ws)


# ============================================================================ Indicators
def sheet_indicators(ctx: Ctx) -> None:
    """Write the Indicators tab: every indicator's status recomputed by formula from its metrics and the threshold rules, checked against the engine.

    Why: Felix and the Fable 5.2 review (2026-12-15) found the tab had no
    formulas and nothing reconciled it (Decision D-129). The status logic is the
    engine's (Decision D-99): a rule fires when "metric op value" is true; the
    worst fired status wins (BREACH > RED > AMBER > GREEN); a BREACH rule that
    ``requires`` a subject flag (for example ``lcr_subject``) becomes RED when
    the flag is below 1; with no fired rule the status is GREEN if any metric is
    available, otherwise NOT_PROVIDED (manual input) or N/A.
    Layout: section 1 the indicators, 2 the threshold rules with a "fires?"
    formula each, 3 the metric values (LCR and NSFR linked to their formula
    tabs, the rest pasted engine values), 4 the full driver attribution,
    5 a check that each attribution adds up to its total change and 6 a driver
    summary of the flagged indicators, read by formula from section 4 (D-179).
    """
    from ..ews.thresholds import load as load_thresholds

    inp = ctx.inp
    T = inp.tables
    ws = ctx.wb.create_sheet("Indicators")
    w = Writer(ws)
    w.title(f"Indicators - early-warning catalog, thresholds, values and attribution, as of {inp.as_of}",
            f"Threshold set {inp.meta['threshold_set_version']} - ILLUSTRATIVE - UNCALIBRATED (sha256 {inp.meta['threshold_set_sha256'][:16]}...).",
            "Status by formula (column T) recomputes each status from the metrics (section 3) and the rules (section 2); column U checks it against the engine, "
            "and the Reconciliation tab repeats the check. Governed status is the engine's (an approved override can differ).")
    dash = T["ews_dashboard"]
    # The engine status before the deposit-baseline use limit (D-158). The formulas
    # rebuild the threshold logic only, so they are checked against this (D-161).
    sh_all = T.get("ews_status_history")
    raw_status: dict = {}
    if sh_all is not None and "status_raw" in sh_all.columns:
        today = sh_all[sh_all["date"].astype(str) == str(inp.as_of)]
        raw_status = {r.indicator_id: r.status_raw for r in today.itertuples() if isinstance(r.status_raw, str)}
    cat = inp.indicators.set_index("id")
    ts = load_thresholds()
    th = T["thresholds"].reset_index(drop=True)
    mh = T["ews_metrics_history"]
    met = mh[mh["date"] == inp.as_of][["indicator_id", "metric", "value"]].reset_index(drop=True)
    at = T["ews_attribution_asof"].reset_index(drop=True)
    # Plain-words explanation of each indicator's formula (Felix, 2026-12-16; D-131),
    # kept in the reference CSV so the CSV stays the single source of the text.
    pe = reference_data.load("indicator_plain_words")
    plain = dict(zip(pe["id"], pe["plain_words"]))
    S = "Indicators"
    # Step 1: fix every section's rows first, so formulas can point forward.
    r0 = 7
    r1 = r0 + len(dash) - 1
    th_h = r1 + 3
    th0, th1 = th_h + 1, th_h + len(th)
    m_h = th1 + 3
    m0, m1 = m_h + 1, m_h + len(met)
    a_h = m1 + 3
    a0, a1 = a_h + 1, a_h + max(len(at), 1)
    groups = at[["indicator_id", "lag", "dimension"]].drop_duplicates().reset_index(drop=True) if not at.empty else at
    c_h = a1 + 3
    c0, c1 = c_h + 1, c_h + max(len(groups), 1)
    # Section 6 (D-179): one row per flagged indicator (status not GREEN, N/A or NOT_PROVIDED) and lag.
    flagged = [x for x in dash["indicator_id"] if str(dash.set_index("indicator_id").loc[x, "computed_status"]) not in ("GREEN", "N/A", "NOT_PROVIDED", "nan")]
    pairs = (at[at["indicator_id"].isin(flagged)][["indicator_id", "lag"]].drop_duplicates()
             .assign(o=lambda x: x["indicator_id"].map({k: i for i, k in enumerate(flagged)})).sort_values(["o", "lag"]).reset_index(drop=True)
             if not at.empty else at)
    s_h = c1 + 5
    s0, s1 = s_h + 1, s_h + max(len(pairs), 1)
    m_ind, m_met, m_val, m_use = rng(S, "A", m0, m1), rng(S, "B", m0, m1), rng(S, "E", m0, m1), rng(S, "G", m0, m1)
    t_ind, t_met, t_sev = rng(S, "A", th0, th1), rng(S, "E", th0, th1), rng(S, "O", th0, th1)
    i_ind, i_avail = rng(S, "A", r0, r1), rng(S, "W", r0, r1)

    def metric_lookup(ind: str, metric: str, missing: str = '""') -> str:
        """Formula text: the section 3 value of one indicator metric, or ``missing`` when it has no number."""
        return (f'IF(COUNTIFS({m_ind}, {ind}, {m_met}, {metric}, {m_val}, ">-9.9E+307")=0, {missing}, '
                f'SUMIFS({m_val}, {m_ind}, {ind}, {m_met}, {metric}))')

    # ---- 1. indicators
    w.section(5, "1. Catalog and as-of status (status recomputed by formula in column T)", 24)
    hdr = ["Indicator", "Name", "Category", "Formula (catalog)", "Formula in plain words", "Primary metric", "Value", "Prior value", "Computed status (engine)", "Governed status",
           "Rule fired", "Top driver", "Green rule (catalog)", "Amber rule", "Red rule", "Regulatory hook", "Source", "Metrics available",
           "Worst fired severity", "Status by formula", "Status check", "Value (engine)", "Extra availability metrics (config)",
           "Status before use limit (engine)"]
    w.header(6, 1, hdr)
    for i, d in enumerate(dash.to_dict("records")):
        rr = r0 + i
        ind = d["indicator_id"]
        c = cat.loc[ind] if ind in cat.index else None
        spec = ts.indicator(ind) if ind in ts.indicator_ids() else {}
        fmt = DISPLAY_FMT.get(d.get("display"), "0.0000")
        for j, v in enumerate([ind, d["name"], d["category"], None if c is None else c["formula"]]):
            w.put(rr, 1 + j, v, wrap=j == 3)
        w.put(rr, 5, plain.get(ind, ""), wrap=True)
        w.put(rr, 6, spec.get("primary_metric") or "")
        w.put(rr, 7, f'=IF($F{rr}="", "", {metric_lookup(f"$A{rr}", f"$F{rr}")})', "formula", fmt)
        w.put(rr, 8, _f(d["prior_value"]), "engine", fmt)
        w.put(rr, 9, d["computed_status"], "engine")
        w.put(rr, 10, d["governed_status"], "engine")
        w.put(rr, 11, _f(d["rule_fired"]), "engine", wrap=True)
        w.put(rr, 12, _f(d["top_driver"]), "engine")
        for j, k in enumerate(["green_rule", "amber_rule", "red_rule", "regulatory_hook"]):
            w.put(rr, 13 + j, None if c is None else _f(c[k]), wrap=True)
        w.put(rr, 17, "manual" if spec.get("source") == "manual" else "computed")
        # Only metrics that a rule tests or that the threshold set lists as
        # available_metrics count (section 3 column G), as in the engine.
        w.put(rr, 18, f'=COUNTIFS({m_ind}, $A{rr}, {m_val}, ">-9.9E+307", {m_use}, "?*")', "formula", F_INT)
        # Reading tip: SUMPRODUCT(MAX(...)) takes the largest value of an array
        # calculation without Ctrl+Shift+Enter; rows of other indicators give 0.
        w.put(rr, 19, f"=SUMPRODUCT(MAX(({t_ind}=$A{rr})*({t_sev}+1)))-1", "formula", F_INT)
        w.put(rr, 20, f'=IF($S{rr}>=0, CHOOSE($S{rr}+1, "GREEN", "AMBER", "RED", "BREACH"), '
                      f'IF($R{rr}>0, "GREEN", IF($Q{rr}="manual", "NOT_PROVIDED", "N/A")))', "formula")
        # The formula recomputes the status from the threshold rules alone, so it is
        # checked against the engine status BEFORE the deposit-baseline use limit
        # (column X, D-158); the capped status stays in column I (Decision D-161).
        w.put(rr, 21, f'=IF($T{rr}=$X{rr}, "PASS", "FAIL")', "check")
        w.put(rr, 22, _f(d["value"]), "engine", fmt)
        w.put(rr, 23, "|".join(spec.get("available_metrics") or []))
        raw = raw_status.get(ind) or d["computed_status"]
        w.put(rr, 24, raw, "engine")
        ctx.rec("Indicators", f"{ind} status recomputed from its metrics and thresholds (before the use limit)", "D-99", A(S, "T", rr), raw, "text")
        if spec.get("primary_metric") in ("lcr", "nsfr"):
            ctx.rec("Indicators", f"{ind} value ({spec['primary_metric'].upper()}, linked to its formula tab)", "D-129", A(S, "G", rr), float(d["value"]), "ratio")
    status_colors(ws, f"I{r0}:J{r1}")
    status_colors(ws, f"T{r0}:T{r1}")
    status_colors(ws, f"X{r0}:X{r1}")
    pass_fail(ws, f"U{r0}:U{r1}")
    # ---- 2. threshold rules
    w.section(th_h - 1, "2. Threshold rules (ILLUSTRATIVE - UNCALIBRATED): metric value, fires?, status if fired", 15)
    w.header(th_h, 1, ["Indicator", "Rule", "Status", "Kind", "Metric", "Op", "Threshold", "Requires", "Text", "Calibration", "Metric value", "Requires value",
                       "Fires?", "Status if fired", "Severity if fired"])
    for i, t in enumerate(th.to_dict("records")):
        rr = th0 + i
        for j, k in enumerate(["indicator_id", "rule_id", "status", "kind", "metric", "op", "value", "requires", "text", "calibration_status"]):
            w.put(rr, 1 + j, _f(t.get(k)), "engine" if k == "value" else "label", "0.0000##" if k == "value" else None, wrap=k == "text")
        w.put(rr, 11, f"={metric_lookup(f'$A{rr}', f'$E{rr}')}", "formula", "0.0000")
        # As in the engine: a subject flag that is absent counts as subject (1);
        # one that is present but has no number counts as not subject (0).
        w.put(rr, 12, f'=IF($H{rr}="", "", IF(COUNTIFS({m_ind}, $A{rr}, {m_met}, $H{rr})=0, 1, {metric_lookup(f"$A{rr}", f"$H{rr}", "0")}))', "formula", "0")
        w.put(rr, 13, f'=IF($K{rr}="", FALSE, IF($F{rr}="<", $K{rr}<$G{rr}, IF($F{rr}="<=", $K{rr}<=$G{rr}, '
                      f'IF($F{rr}=">", $K{rr}>$G{rr}, IF($F{rr}=">=", $K{rr}>=$G{rr}, $K{rr}=$G{rr})))))', "formula")
        w.put(rr, 14, f'=IF(NOT($M{rr}), "", IF(AND($C{rr}="BREACH", $H{rr}<>""), IF($L{rr}>=1, "BREACH", "RED"), $C{rr}))', "formula")
        w.put(rr, 15, f'=IF($N{rr}="", -1, ($N{rr}="AMBER")*1+($N{rr}="RED")*2+($N{rr}="BREACH")*3)', "formula", F_INT)
    status_colors(ws, f"C{th0}:C{th1}")
    status_colors(ws, f"N{th0}:N{th1}")
    # ---- 3. metrics
    w.section(m_h - 1, "3. Level and trend metrics behind the indicators (as-of date): LCR and NSFR link to their formula tabs; the rest are engine values", 6)
    w.header(m_h, 1, ["Indicator", "Metric", "Engine value", "Source", "Value used", "Check", "Counts for availability"])
    links = {"lcr": "LCR", "nsfr": "NSFR"}
    for i, mrow in enumerate(met.to_dict("records")):
        rr = m0 + i
        w.put(rr, 1, mrow["indicator_id"])
        w.put(rr, 2, mrow["metric"])
        w.put(rr, 3, _f(mrow["value"]), "engine", "#,##0.0000")
        name = links.get(mrow["metric"])
        w.put(rr, 4, f"{name} tab (named range {name})" if name else "engine")
        # One formula for the whole column: LCR and NSFR come from their formula
        # tabs (named ranges), every other metric is the pasted engine value.
        w.put(rr, 5, f'=IF($B{rr}="lcr", LCR, IF($B{rr}="nsfr", NSFR, IF($C{rr}="", "", $C{rr})))', "formula", "#,##0.0000")
        w.put(rr, 6, f'=IF($C{rr}="", IF($E{rr}="", "PASS", "FAIL"), IF(ABS($E{rr}-$C{rr})<=TOL_RATIO, "PASS", "FAIL"))', "check")
        w.put(rr, 7, f'=IF(COUNTIFS({t_ind}, $A{rr}, {t_met}, $B{rr})>0, "rule", '
                     f'IF(ISNUMBER(SEARCH("|"&$B{rr}&"|", "|"&INDEX({i_avail}, MATCH($A{rr}, {i_ind}, 0))&"|")), "available_metrics", ""))', "formula")
    pass_fail(ws, f"F{m0}:F{m1}")
    # ---- 4. attribution, every row the engine produces (top 5, other groups, residual)
    w.section(a_h - 1, "4. Driver attribution (as-of vs t-1 and t-5): every group the engine reports, top 5 per dimension plus other groups and residual", 11)
    cols = ["indicator_id", "lag", "compare_date", "dimension", "group", "rank", "contribution", "share_of_change", "total_change", "base_value", "prior_base_value"]
    if not at.empty:
        df_table(w, a_h, 1, at[cols], formats={"contribution": "0.000000", "share_of_change": F_PCT, "total_change": "0.000000", "base_value": "0.0000", "prior_base_value": "0.0000"})
        # Column L: a lookup key (indicator|lag|dimension|rank) that the driver summary of section 6 matches on (D-179).
        w.header(a_h, 12, ["Key (formula)"])
        for rr in range(a0, a1 + 1):
            w.put(rr, 12, f'=$A{rr}&"|"&$B{rr}&"|"&$D{rr}&"|"&$F{rr}', "formula")
    # ---- 5. attribution check: contributions add up to the total change
    w.section(c_h - 1, "5. Attribution check: the contributions of each indicator, lag and dimension add up to its total change", 7)
    w.header(c_h, 1, ["Indicator", "Lag", "Dimension", "Sum of contributions", "Total change (engine)", "Difference", "Check", "Kind"])
    a_ind, a_lag, a_dim, a_con = rng(S, "A", a0, a1), rng(S, "B", a0, a1), rng(S, "D", a0, a1), rng(S, "G", a0, a1)
    for i, g in enumerate(groups.to_dict("records") if len(groups) else []):
        rr = c0 + i
        tot = at[(at["indicator_id"] == g["indicator_id"]) & (at["lag"] == g["lag"]) & (at["dimension"] == g["dimension"])]["total_change"].iloc[0]
        w.put(rr, 1, g["indicator_id"])
        w.put(rr, 2, int(g["lag"]), "label", F_INT)
        w.put(rr, 3, g["dimension"])
        w.put(rr, 4, f"=SUMIFS({a_con}, {a_ind}, $A{rr}, {a_lag}, $B{rr}, {a_dim}, $C{rr})", "formula", "0.000000")
        w.put(rr, 5, _f(float(tot)), "engine", "0.000000")
        w.put(rr, 6, f"=$D{rr}-$E{rr}", "formula", F_SCI)
        kind = str(at[(at["indicator_id"] == g["indicator_id"])]["kind"].iloc[0]) if "kind" in at.columns else "ratio"
        w.put(rr, 8, kind)
        # USD amounts use the USD tolerance, ratios the ratio tolerance (Reconciliation tab).
        w.put(rr, 7, f'=IF(ABS($F{rr})<=IF($H{rr}="ratio", TOL_RATIO, TOL_USD), "PASS", "FAIL")', "check")
    pass_fail(ws, f"G{c0}:G{c1}")
    if len(groups):
        ctx.rec("Indicators", "Attribution groups whose contributions do not add up to the total change", "D-129",
                f'COUNTIF({rng(S, "G", c0, c1)}, "FAIL")', 0, "count")
    # ---- 6. driver summary of the flagged indicators (D-179): every cell a lookup into sections 1 and 4
    w.section(s_h - 3, "6. Driver summary of the flagged indicators: the two largest contributions by table, product and counterparty (formulas over section 4)", 21)
    w.put(s_h - 2, 1, "Attribution compares the as-of date with 1 and 5 business days back only, so a longer trend (for example EWI-04's 20-day NSFR change) is not fully "
                      "explained here. For an additive indicator the attribution explains the change in its attributed value (columns F to H), which can differ from "
                      "the indicator's own value (EWI-20: the ILST buffer surplus in USD mn, not the survival days). Narrative text belongs in the reviewed "
                      "explanation drafts (Review tab, D-106).", "note", wrap=True)
    ws.merge_cells(start_row=s_h - 2, start_column=1, end_row=s_h - 2, end_column=14)
    ws.row_dimensions[s_h - 2].height = 45
    dims = ("table", "product", "counterparty")
    hdr6 = ["Indicator", "Lag (business days)", "Computed status", "Indicator value today", "Compare date", "Attributed value today", "Attributed value on compare date",
            "Total change"]
    for dname in dims:
        hdr6 += [f"{dname.capitalize()}: rank 1", "Contribution", f"{dname.capitalize()}: rank 2", "Contribution"]
    hdr6 += ["Check: total = today - compare date"]
    w.header(s_h, 1, hdr6)
    ws.row_dimensions[s_h].height = 42
    keys = rng(S, "L", a0, a1)
    i_stat, i_val = rng(S, "I", r0, r1), rng(S, "G", r0, r1)

    def att(col: str, rr: int, dim: str, rank: int, missing: str = '""') -> str:
        """Formula text: one section 4 value for this row's indicator and lag, a dimension and a rank; ``missing`` when absent."""
        return f'IFERROR(INDEX({rng(S, col, a0, a1)}, MATCH($A{rr}&"|"&$B{rr}&"|{dim}|{rank}", {keys}, 0)), {missing})'

    for i, p in enumerate(pairs.to_dict("records") if len(pairs) else []):
        rr = s0 + i
        sub = at[(at["indicator_id"] == p["indicator_id"]) & (at["lag"] == p["lag"])]
        kind = str(sub["kind"].iloc[0]) if "kind" in sub.columns else "ratio"
        nf = "#,##0.000000"  # ratios and USD mn alike; some additive indicators are small shares (EWI-15)
        w.put(rr, 1, p["indicator_id"])
        w.put(rr, 2, int(p["lag"]), "label", F_INT)
        w.put(rr, 3, f"=INDEX({i_stat}, MATCH($A{rr}, {i_ind}, 0))", "formula")
        w.put(rr, 4, f"=INDEX({i_val}, MATCH($A{rr}, {i_ind}, 0))", "formula", "0.0000")
        w.put(rr, 5, f"={att('C', rr, 'table', 1)}", "formula")
        w.put(rr, 6, f"={att('J', rr, 'table', 1)}", "formula", nf)
        w.put(rr, 7, f"={att('K', rr, 'table', 1)}", "formula", nf)
        w.put(rr, 8, f"={att('I', rr, 'table', 1)}", "formula", nf)
        c = 9
        for dname in dims:
            for rank in (1, 2):
                w.put(rr, c, f"={att('E', rr, dname, rank)}", "formula", wrap=True)
                w.put(rr, c + 1, f"={att('G', rr, dname, rank)}", "formula", nf)
                # Step: the largest table contribution is reconciled to the engine row it reads (D-179).
                if dname == "table" and rank == 1:
                    top = sub[(sub["dimension"] == "table") & (sub["rank"] == 1)]
                    if len(top):
                        ctx.rec("Indicators", f"{p['indicator_id']} lag {int(p['lag'])}: largest table contribution (driver summary)", "D-179",
                                A(S, get_column_letter(c + 1), rr), float(top["contribution"].iloc[0]), "ratio" if kind == "ratio" else "usd")
                c += 2
        # The total change is the attributed value today less the value on the compare date (engine identity).
        tol = "TOL_RATIO" if kind == "ratio" else "TOL_USD"
        w.put(rr, 21, f'=IF($H{rr}="", "", IF(ABS($F{rr}-$G{rr}-$H{rr})<={tol}, "PASS", "FAIL"))', "check")
    if len(pairs):
        status_colors(ws, f"C{s0}:C{s1}")
        pass_fail(ws, f"U{s0}:U{s1}")
        ctx.rec("Indicators", "Driver summary rows whose total change is not today less the compare date", "D-179",
                f'COUNTIF({rng(S, "U", s0, s1)}, "FAIL")', 0, "count")
    else:
        w.put(s0, 1, "No flagged indicator has an attribution on this date.", "note")
    ctx.rec("Indicators", "Indicator statuses that differ from the engine", "D-99", f'COUNTIF({rng(S, "T", r0, r1)}, "FAIL")', 0, "count")
    ctx.rec("Indicators", "Metric values that differ from the engine", "D-129", f'COUNTIF({rng(S, "F", m0, m1)}, "FAIL")', 0, "count")
    w.widths([10, 30, 18, 44, 50, 18, 12, 12, 13, 13, 36, 22, 26, 26, 26, 26, 11, 11, 11, 14, 10, 12, 24])
    ws.freeze_panes = "B7"
    print_setup(ws)
    ws.print_area = f"A1:W{ws.max_row}"
    protect(ws)


def sheet_indicator_history(ctx: Ctx) -> None:
    """Write Indicator_History: the status of every indicator on every date."""
    inp = ctx.inp
    T = inp.tables
    ws = ctx.wb.create_sheet("Indicator_History")
    w = Writer(ws)
    w.title("Indicator_History - status heat-map (dates x indicators) and overall EWS state per date",
            "Engine output (results/ews). Computed status per indicator; governed status differs only where an override was approved (see Review).",
            "Colors: conditional formatting on the status words. Thresholds ILLUSTRATIVE - UNCALIBRATED.")
    sh = T["ews_status_history"]
    sh = sh[sh["date"] <= inp.as_of]
    piv = sh.pivot_table(index="date", columns="indicator_id", values="status", aggfunc="first").sort_index()
    ids = list(T["ews_dashboard"]["indicator_id"])
    ids = [i for i in ids if i in piv.columns] + [i for i in piv.columns if i not in ids]
    piv = piv[ids]
    ov = T["ews_overall_history"].set_index("date")
    hdr = ["Date", "Overall state", "Tier"] + ids
    w.header(5, 1, hdr)
    for i, (d, row) in enumerate(piv.iterrows()):
        r = 6 + i
        w.put(r, 1, d)
        o = ov.loc[d] if d in ov.index else None
        w.put(r, 2, None if o is None else o["overall_state"], "engine")
        w.put(r, 3, None if o is None else _f(o["escalation_tier"]), "engine", F_INT)
        for j, v in enumerate(row):
            w.put(r, 4 + j, _f(v), "engine")
    last = 5 + len(piv)
    status_colors(ws, f"B6:{get_column_letter(3 + len(ids))}{last}")
    w.widths([11, 12, 5] + [9] * len(ids))
    ws.freeze_panes = "D6"
    print_setup(ws, title_rows="5:5")
    protect(ws)


# ============================================================================ Review
# The open internal finding FND-01 (shared 1LoD / 2LoD code base; Decision D-155).
# The registers module carries the id and the wording, so the workbook and the
# issues log can never disagree.
FINDING_ID = registers.FINDING_ID
FINDING_TITLE = registers.FINDING_TITLE
FINDING_TEXT = registers.FINDING_TEXT

SIGN_OFF_BANNER = ("NOT SIGNED OFF. Nothing on the governance tabs has a real sign-off. The validator role is Model Risk Management (second line) "
                   "and the independent reviewer is Internal Audit (third line), but no person is named; other owners and target dates are "
                   "placeholders, and the validation findings have no owner or due date. The firm must name them and record real decisions (D-129, D-174). "
                   "Any approval shown is a SYNTHETIC EXAMPLE.")


def ic01_evidence(inp) -> tuple[str, str]:
    """Whether the audit log of this build holds the IC-01 ASSUMPTION_CHANGE record the control cites, as (text, style).

    Why: the Review and Model_Inventory tabs cite that record as evidence; the
    Fable 5.2 review (2026-12-15) found the log held only ASSUMPTION_REGISTERED
    records, so the tab must say what the log really contains (D-129).
    """
    recs = [r for r in inp.audit_records if r.get("event_type") == "ASSUMPTION_CHANGE" and (r.get("details") or {}).get("control_id") == "IC-01"]
    if recs:
        ch = recs[-1]
        # The 2nd-line sign-off is a REVIEW_APPROVAL on the change's item id (workflow.sign_off_assumption_change).
        iid = "ASSUMPTION:" + str((ch.get("details") or {}).get("sha256", ""))[:16]
        signed = any(r.get("event_type") == "REVIEW_APPROVAL" and (r.get("details") or {}).get("item_id") == iid for r in inp.audit_records)
        if not signed:
            # Decision D-177: the owner logged the change himself; the independent sign-off is still open (FND-01).
            return (f"Change logged by owner {ch.get('actor')} (audit record seq {ch.get('seq')}, ASSUMPTION_CHANGE, control_id IC-01); "
                    "2nd-line sign-off pending until an independent reviewer is named (FND-01)."), "warn"
        return f"Found: audit record seq {ch.get('seq')} (ASSUMPTION_CHANGE, control_id IC-01, actor {ch.get('actor')}).", "engine"
    # Wording chosen by Felix on 2026-12-17 (Decision D-176); the check itself is unchanged.
    return ("Missing: no approved change or sign-off is logged for this control yet. To close it, log the band widening as an "
            "assumption change, then a named reviewer's sign-off (audit record ASSUMPTION_CHANGE)."), "warn"


def _true(v) -> bool:
    """Whether a cell from a results table means yes (True, "True", "TRUE", 1); blanks and NaN mean no."""
    if v is None or (isinstance(v, float) and v != v):
        return False
    return str(v).strip().upper() in ("TRUE", "1", "1.0", "Y", "YES")


def attention_rows(sd: pd.DataFrame) -> pd.DataFrame:
    """The status-detail rows a reviewer needs to look at: not GREEN, or a use limit, override note or CFP trigger.

    Why: the owner asked for the Review tab to show only these (Decision D-178); all
    indicators stay on the Indicators tab. A NOT_PROVIDED indicator is kept, so a
    missing market feed stays visible.
    Example: 29 indicators with 10 flagged and EWI-X1 to X4 NOT_PROVIDED give 14 rows.
    """
    if sd.empty:
        return sd
    keep = []
    for x in sd.to_dict("records"):
        not_green = any(str(x.get(k) or "").upper() not in ("", "GREEN", "NAN") for k in ("status", "governed_status"))
        note = str(x.get("override_note") or "").strip() not in ("", "nan", "None")
        keep.append(not_green or note or _true(x.get("use_limit_applied")) or _true(x.get("cfp_trigger")))
    return sd[keep].reset_index(drop=True)


def status_detail(T: dict[str, pd.DataFrame], as_of: str) -> pd.DataFrame:
    """One row per indicator for the as-of date: capped and raw status, use-limit flag, breach type, governed status, CFP trigger, override note.

    Why: counsel register Q-061 and Q-062 (Decisions D-142, D-143) and Q-067
    (D-158): a reader must see the breach type beside the state, whether a BREACH
    is a CFP trigger, any override note, and the status before the deposit-baseline
    use limit capped it (Decision D-137).
    Inputs: the report tables and the date. Output: a DataFrame (a table of rows
    and columns, from the pandas library); empty when the EWS history is missing.
    Example: EWI-11 on 2026-12-01 shows status AMBER, raw status RED, use limit applied True.
    """
    sh = T.get("ews_status_history")
    if sh is None or sh.empty:
        return pd.DataFrame()
    cols = [c for c in ["indicator_id", "name", "status", "status_raw", "use_limit_applied", "breach_type", "consecutive_actual_breach_days",
                        "cfp_trigger_excluded"] if c in sh.columns]
    d = sh[sh["date"] == as_of][cols].copy()
    gv = T.get("governed_status_history")
    if gv is not None and not gv.empty:
        g = gv[gv["date"] == as_of][[c for c in ["indicator_id", "governed_status", "cfp_trigger", "override_note"] if c in gv.columns]]
        d = d.merge(g, on="indicator_id", how="left")
    return d.reset_index(drop=True)


def sheet_review(ctx: Ctx) -> None:
    """Write the Review tab: queue for the as-of date and the sign-off log (synthetic examples labeled)."""
    inp = ctx.inp
    T = inp.tables
    ws = ctx.wb.create_sheet("Review")
    w = Writer(ws)
    w.title(f"Review & Sign-off - review queue, explanations, decisions, overrides and approvals, as of {inp.as_of}",
            "Engine / audit-log output. Decisions in the stress window are SYNTHETIC EXAMPLES. The system never declares a CFP stage.",
            "Explanations are drafts: label 'AI-drafted; not reviewed' (or template) until a reviewer acknowledges or edits them; RED / BREACH items also need 2nd-line approval.")
    r = 5
    w.put(r, 1, SIGN_OFF_BANNER, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
    ws.row_dimensions[r].height = 30
    r += 2
    # ---- IC-01 (owner requirement)
    w.section(r, "A. Interim compensating control IC-01: deposit-baseline band widening (sign-off status)", 10)
    r += 1
    ic = T["interim_controls"]
    w.put(r, 1, "Control", "label_b")
    w.put(r, 2, registers.INTERIM_CONTROL_TEXT, "engine", wrap=True)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 30
    r += 1
    w.put(r, 1, "Classification", "label_b")
    w.put(r, 2, "Interim control: deposit forecast ranges widened until we can test them on real deposit data", "warn")
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    r += 1
    if not ic.empty:
        e = ic.iloc[0]
        for k in ("control_id", "parameter", "linked_issue", "linked_inventory", "exit_criterion", "status", "sr26_2_basis", "evidence"):
            w.put(r, 1, k.replace("_", " ").capitalize(), "label_b")
            w.put(r, 2, _f(e.get(k)), "engine", wrap=True)
            ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
            r += 1
    text, style = ic01_evidence(inp)
    w.put(r, 1, "Evidence in this log", "label_b")
    w.put(r, 2, text, style, wrap=True)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 30
    r += 1
    rl = T["review_log"]
    ics = rl[rl["item_id"].astype(str).str.startswith("ASSUMPTION:")] if not rl.empty else rl
    dec = ics[ics["event_type"] == "REVIEW_DECISION"]
    app = ics[ics["event_type"] == "REVIEW_APPROVAL"]
    if not dec.empty and not app.empty and (app["decision"] == "APPROVE").any():
        a = app[app["decision"] == "APPROVE"].iloc[-1]
        d = dec.iloc[-1]
        status = (f"SIGNED OFF - 1LoD {d['decision']} by {d['reviewer_id']} ({d['timestamp_utc']}); 2LoD APPROVE by {a['approver_id']} ({a['timestamp_utc']})"
                  + (" - SYNTHETIC EXAMPLE" if bool(a.get("synthetic")) else ""))
    elif not dec.empty:
        status = f"AWAITING 2LoD APPROVAL - 1LoD {dec.iloc[-1]['decision']} by {dec.iloc[-1]['reviewer_id']}"
    else:
        status = "NOT YET REVIEWED"
    w.put(r, 1, "Sign-off status", "label_b")
    w.put(r, 2, status, "engine")
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
    ctx.refs["ic01_status"] = A("Review", "B", r)
    r += 2
    # ---- queue
    w.section(r, "B. Review queue for the as-of date", 14)
    r += 1
    q = T["review_queue_asof"]
    qcols = [c for c in ["item_id", "indicator_id", "name", "computed_status", "governed_status", "review_state", "value", "escalation_tier", "sla_due", "sla_met",
                         "requires_2lod_approval", "last_decision", "last_reviewer", "approval", "approver_id", "explanation_state", "top_driver", "rule_fired"] if c in q.columns]
    q0 = r + 1
    if q.empty:
        w.put(r, 1, "No review items for this date.", "note")
        r += 2
        q1 = q0
    else:
        r = df_table(w, r, 1, q[qcols], formats={"value": "0.0000"})
        q1 = r
        st_col = get_column_letter(qcols.index("review_state") + 1)
        ctx.ranges["review_state"] = rng("Review", st_col, q0, q1)
        status_colors(ws, f"D{q0}:F{q1}")
        r += 2
    w.put(r, 1, "Open review items (OPEN + AWAITING_2LOD)", "label_b")
    if "review_state" in ctx.ranges:
        w.put(r, 4, f'=COUNTIF({ctx.ranges["review_state"]},"OPEN")+COUNTIF({ctx.ranges["review_state"]},"AWAITING_2LOD")', "formula", F_INT)
    else:
        w.put(r, 4, "=0", "formula", F_INT)
    ctx.names["OPEN_REVIEW_ITEMS"] = A("Review", "D", r)
    r += 2
    # ---- status detail (Q-061, Q-062, Q-067; Decision D-137)
    w.section(r, "B2. Status detail for the as-of date: breach type beside the overall state; CFP trigger and override note beside the governed status; "
                 "status before the deposit-baseline use limit", 14)
    r += 1
    ov = T["ews_overall_history"]
    o = ov[ov["date"] == inp.as_of].iloc[0].to_dict() if not ov.empty and (ov["date"] == inp.as_of).any() else {}
    w.header(r, 1, ["Overall EWS state", "Breach type", "Escalation tier", "Notify (engine text)", "Authority"])
    r += 1
    for j, k in enumerate(("overall_state", "breach_type", "escalation_tier", "notify", "authority")):
        w.put(r, 1 + j, _f(o.get(k)), "engine", wrap=k in ("notify", "authority"))
    status_colors(ws, f"A{r}")
    ws.row_dimensions[r].height = 30
    r += 1
    w.put(r, 1, "Breach type blank: the overall state is not BREACH. Types (D-143): ACTUAL_BREACH carries the notification obligation; PROJECTED_BREACH and "
                "PROJECTED_BREACH_STRESS give no 249.40(a) notification. The notify text is the engine's, never a fixed label.", "note")
    r += 2
    sd_all = status_detail(T, inp.as_of)
    sd = attention_rows(sd_all)
    if sd_all.empty:
        w.put(r, 1, "No indicator status history for this date.", "note")
        r += 2
    else:
        # Decision D-178: only the rows that need a reviewer's attention; the full list is on the Indicators tab.
        w.put(r, 1, f"GREEN indicators with no override, use limit or CFP trigger are left out ({len(sd)} of {len(sd_all)} shown); "
                    f"all {len(sd_all)} are on the Indicators tab.", "note")
        r += 1
        hdr = {"indicator_id": "Indicator", "name": "Name", "status": "Computed status (after the use limit)", "status_raw": "Status before the use limit",
               "use_limit_applied": "Use limit applied", "breach_type": "Breach type", "consecutive_actual_breach_days": "Consecutive actual breach days",
               "cfp_trigger_excluded": "Excluded from CFP trigger (use limit)", "governed_status": "Governed status", "cfp_trigger": "CFP trigger",
               "override_note": "Override note"}
        s0 = r + 1
        r = df_table(w, r, 1, sd, headers=hdr, wrap_cols=("name", "override_note"))
        status_colors(ws, f"C{s0}:D{r}")
        if "governed_status" in sd.columns:
            gc = get_column_letter(list(sd.columns).index("governed_status") + 1)
            status_colors(ws, f"{gc}{s0}:{gc}{r}")
        r += 2
    # ---- explanations
    w.section(r, "C. Explanations for the as-of date (label state, drafter, C3 check results; drafts never change numbers or statuses)", 14)
    r += 1
    ex = T["explanations_asof"]
    if not ex.empty:
        ecols = [c for c in ["indicator_id", "computed_status", "label", "explanation_state", "reviewed", "drafter", "model_id", "prompt_template_version", "checks_passed",
                             "payload_hash", "output_hash", "explanation_text"] if c in ex.columns]
        e0 = r + 1
        r = df_table(w, r, 1, ex[ecols])
        status_colors(ws, f"B{e0}:B{r}")
        r += 1
        w.put(r, 1, "Full C3 check results per draft (checks_json) are in the audit log EXPLANATION_DRAFT records (Audit tab) and results/ews/explanations.csv.", "note")
        r += 2
    # ---- decisions / overrides / approvals
    w.section(r, "D. Decisions, overrides (governed status beside computed status) and 2nd-line approvals (audit-log records)", 14)
    r += 1
    if not rl.empty:
        lcols = [c for c in ["seq", "timestamp_utc", "event_type", "item_id", "as_of_date", "indicator_id", "decision", "reviewer_id", "reviewer_role", "computed_status",
                             "governed_status", "override_expiry", "reason_code", "approver_id", "approval_timestamp_utc", "cfp_stage_declared", "synthetic", "record_hash",
                             "comment"] if c in rl.columns]
        d0 = r + 1
        r = df_table(w, r, 1, rl[lcols])
        status_colors(ws, f"J{d0}:K{r}")
        r += 2
    # ---- sign-off block
    w.section(r, "E. Sign-off (to be completed by hand or electronically)", 8)
    r += 1
    w.header(r, 1, ["Role", "Name", "Date", "Decision (approve / reject / comments)", "Signature"])
    for role in ("Reviewer (1st line, Treasury / ALM)", "Approver (2nd line, Liquidity Risk Management)"):
        r += 1
        w.put(r, 1, role, "label_b")
        for c in range(2, 6):
            w.put(r, c, None, "input")
        ws.row_dimensions[r].height = 30
    w.widths([24, 22, 34, 16, 16, 16, 14, 12, 18, 14, 14, 14, 14, 14, 18, 16, 22, 30, 30])
    ws.freeze_panes = "B5"
    print_setup(ws)
    ws.print_area = f"A1:S{ws.max_row}"
    protect(ws)


# ============================================================================ Model inventory / issues / validation
def sheet_model_inventory(ctx: Ctx) -> None:
    """Write Model_Inventory from docs/model_inventory.csv."""
    inp = ctx.inp
    mi = inp.tables["model_inventory"]
    ws = ctx.wb.create_sheet("Model_Inventory")
    w = Writer(ws)
    w.title("Model_Inventory - SR 26-2 / SR 10-6 mapping, AI scope and interim compensating control",
            "Source: docs/model_inventory.csv (controls.registers). Validation by Model Risk Management (second line, D-174); no person is named, and owners and dates are placeholders. Classification is the project's reading of SR 26-2 (not a legal conclusion).",
            "SR 10-6 paragraphs as recorded in spec 04 A.2.1; anything not recorded there is marked UNVERIFIED.")
    r = 5
    w.put(r, 1, SIGN_OFF_BANNER, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 30
    r += 2
    w.section(r, "1. SR 26-2 mapping of the quantitative deposit / LCR / NSFR / ILST components, with the SR 10-6 pairing", 6)
    r += 1
    w.header(r, 1, ["Inventory id", "Component", "Module", "Classification", "SR 26-2", "SR 10-6 anchor (paired with SR 26-2)"])
    sel = mi[mi["inventory_id"].isin(["MI-06", "MI-05", "MI-07", "MI-08", "MI-01", "MI-02"])]
    for i, d in enumerate(sel.to_dict("records")):
        rr = r + 1 + i
        for j, k in enumerate(["inventory_id", "component", "module", "classification", "sr26_2_mapping", "sr10_6_anchor"]):
            w.put(rr, 1 + j, d[k], "engine", wrap=True)
        ws.row_dimensions[rr].height = 64
    r = r + len(sel) + 2
    w.put(r, 1, "SR 10-6 pairing: behavioral run-off assumptions (MI-05, MI-06) - para 15 (behavioral assumptions, e.g. retail and brokered deposits, reasonable, "
                "documented and periodically approved); buffer and stress assumptions (MI-07, MI-08) - para 12 (target amounts of unencumbered liquid asset reserves) "
                "and para 17 (horizons); SR 10-6 stress-testing paragraphs not recorded in spec 04 - UNVERIFIED.", "engine", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.row_dimensions[r].height = 48
    r += 2
    w.section(r, "2. AI scope (SR 26-2 footnote 3): the AI explanation layer is governed under internal AI / EUC risk controls, not SR 26-2", 6)
    r += 1
    w.put(r, 1, registers.AI_SCOPE_CAVEAT, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.row_dimensions[r].height = 150
    ctx.refs["mi_ai"] = A("Model_Inventory", "A", r)
    r += 2
    w.section(r, "3. Interim compensating control IC-01 (logged against MI-06)", 6)
    r += 1
    w.put(r, 1, registers.INTERIM_CONTROL_TEXT, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.row_dimensions[r].height = 36
    r += 1
    w.put(r, 1, "To be logged as interim compensating control: audit ASSUMPTION_CHANGE record (control_id IC-01) and reviewer sign-off on the Review tab (section A); issues log ISS-04.", "note")
    r += 1
    text, style = ic01_evidence(inp)
    w.put(r, 1, text, style, wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    ws.row_dimensions[r].height = 30
    r += 2
    w.section(r, "4. Full model inventory", 12)
    r += 1
    df_table(w, r, 1, mi, wrap_cols=tuple(mi.columns))
    w.widths([11, 34, 26, 18, 52, 44, 20, 20, 22, 40, 50, 12])
    ws.freeze_panes = "A5"
    print_setup(ws)
    protect(ws)


def sheet_issues(ctx: Ctx) -> None:
    """Write the Issues tab (shown as "30 Findings and limitations", D-188): the register, the open internal findings and the interim controls."""
    inp = ctx.inp
    il = inp.tables["issues_log"]
    ws = ctx.wb.create_sheet("Issues")
    w = Writer(ws)
    w.title("Findings and limitations - register, validation findings and interim controls",
            "Source: docs/findings_and_limitations.csv, the Model Validation Summary Report and docs/interim_controls.csv.",
            f"Internal finding {FINDING_ID} is OPEN and blocks production sign-off until the validation code base is structurally separated; "
            f"{registers.ENTITY_FINDING_ID} (consolidated-only dataset) is a standing OPEN finding.")
    r = 5
    w.put(r, 1, SIGN_OFF_BANNER, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 30
    r += 2
    w.section(r, f"OPEN INTERNAL FINDING {FINDING_ID}: {FINDING_TITLE}", 8)
    r += 1
    w.put(r, 1, FINDING_TEXT + " Status: OPEN - requires structural separation before production sign-off.", "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 36
    ctx.refs["issues_finding"] = A("Issues", "A", r)
    r += 2
    # FND-02 beside FND-01 (counsel register Q-001, owner option 1, Decision D-156; banner: D-138).
    w.section(r, f"OPEN INTERNAL FINDING {registers.ENTITY_FINDING_ID}: {registers.ENTITY_FINDING_TITLE}", 8)
    r += 1
    w.put(r, 1, registers.ENTITY_FINDING_TEXT + " Status: OPEN (standing) - until the reporting-entity dimension is built (Q-001 option 3).", "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 64
    ctx.refs["issues_entity_finding"] = A("Issues", "A", r)
    r += 2
    # Decision D-188: an at-a-glance summary first, so the tab reads as a work list. Most items are
    # cautions about running on synthetic data before go-live, not defects in the build; the category
    # says which, and what closes it. The categories needing work now come first (CATEGORY_ORDER).
    w.section(r, "At a glance: what kind of item each one is, and what closes it", 8)
    r += 1
    summary = pd.DataFrame([{"category": c, "items": ", ".join(il.loc[il["category"] == c, "issue_id"]),
                             "closes_when": registers.CLOSES_WHEN[c]} for c in registers.CATEGORY_ORDER])
    r = df_table(w, r, 1, summary, wrap_cols=tuple(summary.columns)) + 2
    w.section(r, "1. Findings and limitations register", 12)
    r += 1
    i0 = r + 1
    r = df_table(w, r, 1, il, wrap_cols=tuple(il.columns))
    st = get_column_letter(list(il.columns).index("status") + 1) if "status" in il.columns else "G"
    ws.conditional_formatting.add(f"{st}{i0}:{st}{r}", _open_rule())
    r += 2
    vf = inp.validation.get("findings")
    if vf is not None:
        w.section(r, f"2. Validation findings (Model Validation Summary Report {inp.validation_date})", 8)
        r += 1
        r = df_table(w, r, 1, vf, wrap_cols=tuple(vf.columns)) + 2
    ic = inp.tables["interim_controls"]
    w.section(r, "3. Interim compensating controls", 8)
    r += 1
    df_table(w, r, 1, ic, wrap_cols=tuple(ic.columns))
    # Column widths follow the register's columns (D-188 put category and closes_when second and third).
    w.widths([12, 26, 40, 18, 10, 30, 60, 22, 18, 22, 40, 14, 40, 14])
    ws.freeze_panes = "A5"
    print_setup(ws)
    protect(ws)


def _open_rule():
    """Conditional format that shows the word OPEN in red."""
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill

    return CellIsRule(operator="equal", formula=['"OPEN"'], fill=cf_fill("FFC7CE"), font=Font(name=FONT, bold=True, color="9C0006"))


def sheet_validation(ctx: Ctx) -> None:
    """Write the Validation tab: summary of the Model Validation Summary Report (checks, findings)."""
    inp = ctx.inp
    V = inp.validation
    ws = ctx.wb.create_sheet("Validation")
    w = Writer(ws)
    w.title(f"Validation - Model Validation Summary (report date {inp.validation_date or 'n/a'})",
            "Independent (2LoD) challenge produced by liquidity_ews.validation: checks, sensitivities, outcomes, findings, limitations. NOT INDEPENDENT: see internal finding FND-01.",
            "Engine output (data/reports/validation/<date>/). Sensitivities re-run the engines with shocked parameters.")
    r = 5
    w.put(r, 1, SIGN_OFF_BANNER, "warn", wrap=True)
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
    ws.row_dimensions[r].height = 30
    r += 2
    if not V:
        w.put(r, 1, "No validation report available: run `python -m liquidity_ews validate-model`.", "warn")
    for key, title, fm in (("checks", "1. Checks", {"value": "0.0000E+00"}), ("sensitivities", "2. Sensitivities", {"lcr": F_PCT, "d_lcr": F_PCT, "nsfr": F_PCT, "d_nsfr": F_PCT}),
                           ("outcomes", "3. Outcomes analysis", {}), ("findings", "4. Findings", {}), ("limitations", "5. Limitations (from decisions.md)", {})):
        df = V.get(key)
        if df is None:
            continue
        w.section(r, title, 10)
        r += 1
        r0 = r + 1
        r = df_table(w, r, 1, df, formats=fm, wrap_cols=("description", "detail", "summary", "evidence", "title"))
        if key == "checks" and "result" in df.columns:
            pass_fail(ws, f"{get_column_letter(list(df.columns).index('result') + 1)}{r0}:{get_column_letter(list(df.columns).index('result') + 1)}{r}")
        r += 2
    w.widths([16, 16, 50, 22, 16, 16, 14, 14, 30, 30, 14, 14, 14, 14, 14, 14, 14, 30])
    ws.freeze_panes = "A5"
    print_setup(ws)
    protect(ws)


# ============================================================================ Audit / Metadata / README / Dashboard
def sheet_audit(ctx: Ctx) -> None:
    """Write the Audit tab: record counts by event type and the hash-chain verification result."""
    inp = ctx.inp
    ws = ctx.wb.create_sheet("Audit")
    w = Writer(ws)
    w.title("Audit - hash-chained audit log extract",
            f"Chain verification: {inp.audit_verify}. Head hash: {inp.meta['audit_head']}",
            "Extract: every record except explanation drafts of other dates. The full log is data/audit/audit_log.jsonl; verify with `python -m liquidity_ews audit verify`.")
    w.put(5, 1, "Chain verification", "label_b")
    w.put(5, 3, "PASS" if inp.meta.get("audit_ok") else "FAIL", "engine")
    pass_fail(ws, "C5")
    w.put(6, 1, "Records", "label_b")
    w.put(6, 3, inp.meta.get("audit_n"), "engine", F_INT)
    w.put(7, 1, "Head hash", "label_b")
    w.put(7, 3, inp.meta["audit_head"], "engine")
    r = 9
    w.section(r, "1. Records by event type", 6)
    r += 1
    r = df_table(w, r, 1, inp.tables["audit_summary"]) + 2
    w.section(r, "2. Records", 10)
    r += 1
    rows = []
    for rec in inp.audit_records:
        if rec.get("event_type") == "EXPLANATION_DRAFT" and rec.get("as_of_date") != inp.as_of:
            continue
        # The record's own summary sentence first, then the key fields it carries
        # (an empty "{}" is never shown).
        keys = {k: rec.get(k) for k in ("metric", "value", "governed_value", "decision", "item_id", "indicator_id", "override_target", "computed_status") if rec.get(k) not in (None, "")}
        text = " | ".join(t for t in (str(rec.get("summary") or "").strip(), json.dumps(keys, default=str) if keys else "") if t)
        actor = rec.get("actor")
        rows.append({"seq": rec.get("seq"), "timestamp_utc": rec.get("timestamp_utc"), "event_type": rec.get("event_type"),
                     "actor": actor if actor not in (None, "", "unknown") else "unknown (system run, no actor set; D-129)",
                     "as_of_date": rec.get("as_of_date"), "summary": text[:500], "record_hash": rec.get("record_hash"), "prev_hash": rec.get("prev_hash")})
    n_unknown = sum(1 for x in rows if str(x["actor"]).startswith("unknown"))
    if n_unknown:
        # Records are never edited (the log is append-only and hash-chained), so
        # older system-run records keep their "unknown" actor; say so plainly.
        w.put(r, 1, f"{n_unknown} records were written by system runs before an actor was required (D-129). The log is append-only, so they keep "
                    "their original actor; new system runs record LIQUIDITY_EWS_ACTOR or 'system:liquidity_ews'.", "warn", wrap=True)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
        ws.row_dimensions[r].height = 30
        r += 1
    df_table(w, r, 1, pd.DataFrame(rows), wrap_cols=("summary",))
    w.widths([8, 26, 22, 30, 12, 70, 66, 66])
    ws.freeze_panes = "A5"
    print_setup(ws)
    protect(ws)


def sheet_metadata(ctx: Ctx) -> None:
    """Write the Metadata tab: as-of date, code version, file hashes, threshold set and disclaimers."""
    inp = ctx.inp
    m = inp.meta
    ws = ctx.wb.create_sheet("Metadata")
    w = Writer(ws)
    w.title("Metadata - versions, hashes, named ranges and EUC controls")
    rows = [("Workbook version", m["workbook_version"]), ("As-of date", inp.as_of), ("Generated (UTC)", m["generated_at_utc"]), ("Code version (git)", m["code_version"]),
            ("Firm", m["firm_name"]), ("Input snapshot SHA-256 (manifest)", m["snapshot_sha256"]), ("Manifest SHA-256", m["manifest_sha256"]), ("Synthetic seed", m["seed"]),
            ("EWS run id", m["ews_run_id"]), ("Threshold set version", m["threshold_set_version"]), ("Threshold set SHA-256", m["threshold_set_sha256"]),
            ("Behavioral assumptions version", m["assumptions_version"]), ("Deposit band parameterization", m["band_parameterization_version"]),
            ("Audit head hash", m["audit_head"]), ("Engine re-run vs logged ratios_timeseries", "; ".join(inp.notes) or "identical (LCR, NSFR, wSTWF)")]
    w.header(4, 1, ["Key", "Value"])
    r = 5
    for k, v in rows:
        w.put(r, 1, k, "label_b")
        w.put(r, 2, v, "engine")
        r += 1
    r += 1
    w.section(r, "Input file hashes (FR 2052a tables of the as-of date)", 2)
    r += 1
    for k, v in m["snapshot_file_hashes"].items():
        w.put(r, 1, k)
        w.put(r, 2, v, "engine")
        r += 1
    r += 1
    w.section(r, "Configuration and reference file hashes (SHA-256)", 2)
    r += 1
    for k, v in m["config_hashes"].items():
        w.put(r, 1, k)
        w.put(r, 2, v, "engine")
        r += 1
    r += 1
    w.section(r, "Named ranges", 2)
    r += 1
    for nm, ref in sorted(ctx.names.items()):
        w.put(r, 1, nm)
        w.put(r, 2, ref)
        r += 1
    r += 1
    w.section(r, "EUC controls", 2)
    r += 1
    for t in ["Cell styles distinguish inputs (yellow, unlocked), formulas (black), cross-tab links (green), engine output (purple) and checks (PASS / FAIL) - legend on README.",
              "Calculation and report tabs are protected (locked cells, no password): only input cells can be edited; unprotect via Review > Unprotect Sheet for investigation.",
              "No macros (xlsx), no external links, no hidden sheets, rows or columns; every formula is visible.",
              "Python (liquidity_ews) is the system of record; the Reconciliation tab must show PASS before figures are used; any FAIL is investigated, never overridden in the workbook.",
              "Recalculated and verified with LibreOffice headless at build time (zero error cells, reconciliation PASS); Excel recalculates on open (fullCalcOnLoad).",
              "Functions used: SUMIFS, SUMPRODUCT, COUNTIF(S), INDEX, MATCH, MIN, MAX, ABS, IF, AND, OR, SIGN, SUM, COUNTA (Excel 2007 or later; no dynamic arrays)."]:
        w.put(r, 1, t, wrap=True)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.row_dimensions[r].height = 28
        r += 1
    w.widths([44, 100])
    print_setup(ws, landscape=False)
    protect(ws)


def sheet_readme(ctx: Ctx) -> None:
    """Write the README tab: purpose, tab guide, color legend and disclaimers."""
    inp = ctx.inp
    m = inp.meta
    ws = ctx.wb.create_sheet("README")
    w = Writer(ws)
    w.title(f"Liquidity early-warning workbook - {m['firm_name']} - as of {inp.as_of}",
            "End-user-computing front end of the liquidity_ews engine: inputs, assumptions and live formulas that independently recompute the LCR, NSFR and wSTWF, "
            "reconciled to the Python engine (system of record).")
    r = 4
    for t in DISCLAIMERS:
        w.put(r, 1, t, "warn", wrap=True)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.row_dimensions[r].height = 30
        r += 1
    r += 1
    w.section(r, "Run identity", 4)
    r += 1
    ident = [("As-of date", inp.as_of), ("EWS run id", m["ews_run_id"]), ("Input snapshot SHA-256", m["snapshot_sha256"]), ("Code version (git)", m["code_version"]),
             ("Workbook version", m["workbook_version"]), ("Threshold set version", f"{m['threshold_set_version']} (ILLUSTRATIVE - UNCALIBRATED)"),
             ("Behavioral assumptions version", m["assumptions_version"]), ("Generated (UTC)", m["generated_at_utc"])]
    for k, v in ident:
        w.put(r, 1, k, "label_b")
        w.put(r, 2, v, "engine")
        r += 1
    w.put(r, 1, "Reconciliation status (live)", "label_b")
    w.put(r, 2, "=RECON_STATUS", "check")
    pass_fail(ws, f"B{r}")
    r += 2
    w.section(r, "Cell-style legend", 4)
    r += 1
    for kind, sample, meaning in LEGEND:
        w.put(r, 1, kind.capitalize(), "label_b")
        w.put(r, 2, sample, kind if kind != "check" else "check")
        if kind == "check":
            pass_fail(ws, f"B{r}")
        w.put(r, 3, meaning, wrap=True)
        ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
        r += 1
    r += 1
    w.section(r, "How to trace a number", 4)
    r += 1
    for t in ["1. Dashboard LCR -> named range LCR -> LCR tab (row 'Liquidity coverage ratio') -> HQLA and TNCO lines above it.",
              "2. Each LCR line is SUMIFS over LCR_Data (weighted = USD amount x rate). The rate comes from Rules by rate key; FX from Config.",
              "3. LCR_Data column A (row number) links to the FR 2052a record (column B) on the FR2052a tab. Section 7 of the LCR tab totals every rule line.",
              "4. Below the record: every FR2052a cell is a formula over Source_Rows (amounts by SUMIFS, fields from the record's first source row). "
              "On Source_Rows the FR 2052a fields are mapped from front-office codes on Source_Mappings, and buckets come from the dates. "
              "Record_Checks (same row as FR2052a) tests the fields against Appendix_Lists and against the stored file.",
              "5. Reconciliation shows each Excel line beside the engine value at $0.01. Use Formulas > Trace Precedents in Excel to walk the chain.",
              "What-if: change a yellow input (Config category, a Rules rate) and watch LCR / NSFR move; the engine is not changed. See docs/workbook_guide.md."]:
        w.put(r, 1, t, wrap=True)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.row_dimensions[r].height = 26
        r += 1
    r += 1
    w.section(r, "Tabs", 4)
    r += 1
    # The guide lists the tabs in the workbook's tab order under their numbered
    # display names (D-128); the hyperlink uses the internal name, which
    # tab_names.rename_tabs rewrites when the finished file is renamed.
    guide = dict(SHEET_GUIDE)
    for name in [n for n in SHEET_ORDER if n in guide]:
        desc = guide[name]
        shown = DISPLAY_NAMES.get(name, name)
        c = w.put(r, 1, shown, "label_b")
        c.hyperlink = Hyperlink(ref=c.coordinate, location=f"{name}!A1", display=shown)
        w.put(r, 2, desc, wrap=True)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        ws.row_dimensions[r].height = 26
        r += 1
    w.widths([30, 60, 40, 40])
    print_setup(ws, landscape=False)
    protect(ws)


def sheet_dashboard(ctx: Ctx) -> None:
    """Write the Dashboard: headline ratios linked to the formula tabs, overall EWS state and key flags."""
    inp = ctx.inp
    T = inp.tables
    ws = ctx.wb.create_sheet("Dashboard")
    w = Writer(ws)
    ov = T["ews_overall_history"]
    o = ov[ov["date"] == inp.as_of].iloc[0] if (ov["date"] == inp.as_of).any() else None
    w.title(f"Dashboard - liquidity early warning, as of {inp.as_of}", f"{inp.firm.name} - USD millions")
    w.put(3, 1, "Data: synthetic (fictional bank) - thresholds, shocks and behavioral rates ILLUSTRATIVE AND UNCALIBRATED", "warn")
    r = 5
    w.section(r, "Headline", 5)
    r += 1
    w.header(r, 1, ["Measure", "Value", "Reference / target", "Status", "Source"])
    head = [
        ("Overall EWS state", o["overall_state"] if o is not None else None, f"tier {int(o['escalation_tier'])}" if o is not None else None, None, "engine (ews_overall)", "engine"),
        ("Overall state: breach type", _f(o.get("breach_type")) if o is not None else None, None, None, "engine (ews_overall); blank = not BREACH (D-143)", "engine"),
        ("Escalation: notify", o["notify"] if o is not None else None, None, None, "engine", "engine"),
        ("LCR", "=LCR", "=LCR_TARGET", '=IF(ISNUMBER(B{r}),IF(B{r}<1,"BREACH",IF(B{r}<C{r},"BELOW TARGET","OK")),"n/a")', "LCR tab (formula)", "link"),
        ("NSFR", "=NSFR", "=NSFR_TARGET", '=IF(ISNUMBER(B{r}),IF(B{r}<1,"BREACH",IF(B{r}<C{r},"BELOW TARGET","OK")),"n/a")', "NSFR tab (formula)", "link"),
        ("HQLA amount (USD mn)", "=HQLA", None, None, "LCR tab", "link"),
        ("Total net cash outflow (USD mn)", "=TNCO", None, None, "LCR tab", "link"),
        ("Available stable funding (USD mn)", "=ASF", None, None, "NSFR tab", "link"),
        ("Required stable funding (USD mn)", "=RSF", None, None, "NSFR tab", "link"),
        ("wSTWF, daily (USD mn)", "=WSTWF", "=AVG_WSTWF_BN*1000", None, "wSTWF tab; reference = Config average", "link"),
    ]
    fmts = {"LCR": F_PCT, "NSFR": F_PCT}
    for k, (label, val, ref, stat, src, kind) in enumerate(head):
        rr = r + 1 + k
        fmt = fmts.get(label, F_USD if kind == "link" else None)
        w.put(rr, 1, label, "label_b", align="left" if label == "Escalation: notify" else None)
        w.put(rr, 2, val, kind, fmt)
        w.put(rr, 3, ref, ("link" if str(ref).startswith("=") else "engine") if ref is not None else "label", fmt)
        w.put(rr, 4, stat.format(r=rr) if stat else None, "formula")
        w.put(rr, 5, src, "note")
        if label == "Escalation: notify":
            ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=4)
            ws.cell(row=rr, column=2).alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[rr].height = 26
    r = r + 1 + len(head)
    scen = ["IDIOSYNCRATIC", "MARKET_WIDE", "COMBINED"]
    if "ILST_BINDING" in ctx.names:
        w.put(r, 1, "ILST binding scenario", "label_b")
        w.put(r, 2, "=ILST_BINDING", "link")
        w.put(r, 5, "ILST tab (smallest buffer surplus)", "note")
        r += 1
        w.put(r, 1, "ILST buffer surplus, binding scenario (USD mn)", "label_b")
        w.put(r, 2, "=ILST_SURPLUS", "link", F_USD)
        w.put(r, 4, f'=IF(B{r}>=0,"SURPLUS","SHORTFALL")', "formula")
        r += 1
        for s in scen:
            if f"ilst.{s}.PRE.survival" in ctx.refs:
                w.put(r, 1, f"ILST survival, {s.lower().replace('_', '-')}: PRE / POST (days)", "label_b")
                w.put(r, 2, f"={ctx.refs[f'ilst.{s}.PRE.survival']}", "link", F_INT, align="right")
                w.put(r, 3, f"={ctx.refs[f'ilst.{s}.POST.survival']}", "link", F_INT, align="right")
                w.put(r, 5, "ILST tab (B = PRE, C = POST)", "note")
                r += 1
    w.put(r, 1, "Open review items", "label_b")
    w.put(r, 2, "=OPEN_REVIEW_ITEMS", "link", F_INT)
    w.put(r, 5, "Review tab", "note")
    r += 1
    w.put(r, 1, "Excel vs engine reconciliation", "label_b")
    w.put(r, 2, "=RECON_STATUS", "check")
    w.put(r, 3, "=RECON_MAX_USD_DIFF", "link", F_SCI)
    w.put(r, 5, "Reconciliation tab (C = largest USD difference)", "note")
    status_colors(ws, f"B7:D{r}")
    ws.conditional_formatting.add(f"D7:D{r}", _word_rule("BELOW TARGET", "FFEB9C", "9C5700"))
    ws.conditional_formatting.add(f"D7:D{r}", _word_rule("OK", "C6EFCE", "006100"))
    # ---- charts (below the headline, side by side)
    hr0, hr1 = map(int, ctx.refs["hist_rows"].split(":"))
    hs = ctx.wb["Ratio_History"]
    ts = T["ratios_timeseries"]
    ts = ts[ts["date"] <= inp.as_of]
    vals = pd.concat([ts["lcr"], ts["nsfr"]]).dropna()
    lo = math.floor(min(vals.min(), 1.0) * 20 - 1) / 20 if len(vals) else 0.8
    hi = math.ceil(max(vals.max(), inp.targets["lcr"], inp.targets["nsfr"]) * 20 + 1) / 20 if len(vals) else 1.3
    chart_row = r + 3
    w.section(chart_row - 1, "Trends", 9)
    ch = LineChart()
    ch.title = "LCR and NSFR history vs 100% and internal targets"
    ch.y_axis.number_format = "0%"
    ch.y_axis.scaling.min = lo
    ch.y_axis.scaling.max = hi
    ch.y_axis.majorUnit = 0.05
    ch.add_data(Reference(hs, min_col=2, max_col=6, min_row=hr0 - 1, max_row=hr1), titles_from_data=True)
    ch.set_categories(Reference(hs, min_col=12, min_row=hr0, max_row=hr1))
    ch.height, ch.width = 9, 17
    _chart_common(ch)
    _style_series(ch, [("1F3864", None, 1.75), ("2E8B57", None, 1.75), ("C00000", "dash", 1.25), ("1F3864", "sysDot", 1.0), ("2E8B57", "sysDot", 1.0)])
    ws.add_chart(ch, f"A{chart_row}")
    if "proj_rows" in ctx.refs:
        p0, p1 = map(int, ctx.refs["proj_rows"].split(":"))
        fs = ctx.wb["Forecast"]
        ch2 = LineChart()
        ch2.title = "Projected LCR, next 90 days (engine roll-forward)"
        ch2.y_axis.number_format = "0%"
        ch2.add_data(Reference(fs, min_col=3, max_col=6, min_row=p0 - 1, max_row=p1), titles_from_data=True)
        ch2.set_categories(Reference(fs, min_col=11, min_row=p0, max_row=p1))
        ch2.x_axis.title = "days from the as-of date"
        ch2.x_axis.tickLblPos = "low"
        ch2.height, ch2.width = 9, 17
        _chart_common(ch2)
        _style_series(ch2, [("1F3864", None, 1.75), ("C00000", None, 1.75), ("7F7F7F", "sysDot", 1.0), ("C00000", "dash", 1.0)])
        ws.add_chart(ch2, f"D{chart_row}")
    r = chart_row + 19
    # ---- indicators
    w.section(r, "Early-warning indicators (thresholds ILLUSTRATIVE - UNCALIBRATED)", 9)
    r += 1
    w.header(r, 1, ["Indicator", "Name", "Value", "Computed status", "Governed status", "Rule fired", "Top driver", "Review state", "Category",
                    "Status before the use limit", "Use limit applied", "Breach type", "CFP trigger", "Override note"])
    dash = T["ews_dashboard"]
    # Q-061, Q-062, Q-067 (Decision D-137): breach type, CFP trigger, override note and the status before the use limit.
    sd = status_detail(T, inp.as_of)
    sdi = sd.set_index("indicator_id").to_dict("index") if not sd.empty else {}
    i0 = r + 1
    for i, d in enumerate(dash.to_dict("records")):
        rr = i0 + i
        w.put(rr, 1, d["indicator_id"])
        w.put(rr, 2, d["name"])
        w.put(rr, 3, _f(d["value"]), "engine", DISPLAY_FMT.get(d.get("display"), "0.0000"))
        w.put(rr, 4, d["computed_status"], "engine")
        w.put(rr, 5, d["governed_status"], "engine")
        w.put(rr, 6, _f(d["rule_fired"]), "engine")
        w.put(rr, 7, _f(d["top_driver"]), "engine")
        w.put(rr, 8, _f(d["review_state"]), "engine")
        w.put(rr, 9, d["category"])
        x = sdi.get(d["indicator_id"], {})
        w.put(rr, 10, _f(x.get("status_raw")), "engine")
        w.put(rr, 11, _f(x.get("use_limit_applied")), "engine")
        w.put(rr, 12, _f(x.get("breach_type")), "engine")
        w.put(rr, 13, _f(x.get("cfp_trigger")), "engine")
        w.put(rr, 14, _f(x.get("override_note")), "engine", wrap=True)
    i1 = i0 + len(dash) - 1
    status_colors(ws, f"D{i0}:E{i1} J{i0}:J{i1}")
    w.widths([44, 34, 16, 15, 15, 46, 26, 15, 22, 15, 12, 18, 12, 30])
    ws.freeze_panes = "A5"
    print_setup(ws)
    ws.print_area = f"A1:N{i1}"
    protect(ws)


def _word_rule(word: str, bg: str, fg: str):
    """Conditional format that colors cells equal to ``word`` (for example RED, AMBER)."""
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill

    return CellIsRule(operator="equal", formula=[f'"{word}"'], fill=cf_fill(bg), font=Font(name=FONT, bold=True, color=fg))


def sheet_ilst_calibration_demo(ctx: Ctx) -> None:
    """Write ILST_Calib: the demonstration calibration of three run-off curves, worked out by formula from the balance history.

    Why: Felix wants the calibration shown end to end inside the EUC, not in a
    separate report, for deposits, wholesale funding and committed facilities
    (Decision D-186, building on D-185). A reviewer can follow each step: daily
    balances (engine values), the share of each balance gone 1, 7, 30 and 90
    days later, the worst share in the first part of the history (the fitted
    curve), the test on the later part, and the effect on the stress test.
    Synthetic data only, labeled as a demonstration.
    Inputs: ``ctx.inp.calib_demo`` (the stored side report). Output: the tab,
    plus Reconciliation rows tying each formula result to the engine.
    Example: if the "financial" deposit balance falls from 22,000 to 16,298
    over 30 days, that start date's 30-day run-off is 1 - 16,298 / 22,000 = 25.9%.
    """
    cd = ctx.inp.calib_demo
    bals = cd.get("balances") or {}
    if not cd or not bals:
        return
    from ..ilst.calibration_demo import FIT_HORIZONS, MODULE_NAMES

    summ = cd["summary"]
    label = summ.get("label", "demonstration calibration on synthetic data")
    mods = [m for m in summ.get("modules", []) if m in bals]
    groups = {m: [c for c in bals[m].columns if c not in ("date", "label")] for m in mods}
    hz = list(FIT_HORIZONS)
    nh = len(hz)
    est = int(summ["estimation_days"])
    n = len(bals[mods[0]])
    ba = cd.get("before_after")
    S = "ILST_Calib"
    ws = ctx.wb.create_sheet(S)
    w = Writer(ws)
    L = get_column_letter
    names = {m: MODULE_NAMES.get(m, m) for m in mods}
    w.title(f"ILST Calibration Demo - run-off curves fitted on the history, as of {ctx.inp.as_of} ({label.upper()})",
            "How to read it: section 4 holds each group's daily balance (engine, purple; for committed lines the undrawn amount) and, by formula, the share gone "
            "1, 7, 30 and 90 days later. Section 2 takes the worst share in the first part of the history as the fitted curve and tests it on the later part. "
            "Section 3 shows what the curves fitted on all days would do to the stress test (engine values: Excel cannot rerun the stress test).",
            "This is a demonstration on synthetic data (Decisions D-185, D-186). It shows the method working end to end; it does not show that the curves fit a real bank. "
            "The stress-test settings are NOT changed: the ILST tabs still use today's curves. ISS-02 stays open until real data is loaded. For wholesale funding, a fall "
            "in the balance stands in for funding not rolled over; a real calibration would follow each maturing trade.")

    # Plan every row first, so sections 1 to 3 can point at the daily tables in section 4.
    r_set = 5
    r_fit = {}
    r = r_set + 5 + len(mods) + 1
    for m in mods:
        r_fit[m] = r
        r += 3 + len(groups[m]) + 2
    r_ba = r
    r += 3 + (len(ba) if ba is not None else 0) + 2
    r_day = {}
    for m in mods:
        r_day[m] = r
        r += 2 + n + 2
    span = {m: (r_day[m] + 2, r_day[m] + 1 + n) for m in mods}

    def c_end(m: str, k: int) -> int:
        """Column of the end-row helper for module m and horizon number k."""
        return 3 + len(groups[m]) + k * (len(groups[m]) + 1)

    def c_run(m: str, k: int, g: int) -> int:
        """Column of the run-off share for module m, horizon number k and group number g."""
        return c_end(m, k) + 1 + g

    def col(m: str, c: int) -> str:
        """Absolute range of one column of module m's daily table."""
        return rng(S, L(c), *span[m])

    # Section 1: the settings of the demonstration and the tie-out of the balances.
    w.section(r_set, "1. Settings of the demonstration", 4)
    w.put(r_set + 1, 1, "First part of the history used to fit (days)", "label")
    w.put(r_set + 1, 2, est, "engine", F_INT)
    w.put(r_set + 1, 3, "The same split as the held-out test of the deposit forecast (D-173).", "note")
    w.put(r_set + 2, 1, "Days in the history", "label")
    w.put(r_set + 2, 2, f"=COUNT({col(mods[0], 2)})", "formula", F_INT)
    w.put(r_set + 3, 1, "Scenario whose groups are fitted", "label")
    w.put(r_set + 3, 2, "IDIOSYNCRATIC", "engine")
    EST, N = A(S, "B", r_set + 1), A(S, "B", r_set + 2)
    ctx.rec("ILST calibration demo", "Days in the history", "D-186", N, int(summ["dates"]), "count")
    w.put(r_set + 4, 1, "Sum of all daily balances (tie-out to the engine, USD mn)", "label", bold=True)
    for i, m in enumerate(mods):
        rr = r_set + 5 + i
        g0, g1 = 3, 2 + len(groups[m])
        w.put(rr, 1, names[m], "label")
        # Step: round the tie-out to the cent on both sides. A sum of about 2,000 balances near 20 million
        # differs by a few hundred-millionths between Excel, LibreOffice and Python (adding order), which
        # is noise, not a break; the cent is the unit the engine reports in.
        w.put(rr, 2, f"=ROUND(SUM({S}!${L(g0)}${span[m][0]}:${L(g1)}${span[m][1]}),2)", "formula", F_USD)
        ctx.rec("ILST calibration demo", f"Sum of daily balances: {names[m]}", "D-186", A(S, "B", rr),
                round(float(bals[m][groups[m]].to_numpy(float).sum()), 2), "usd")

    cur = cd.get("current_curves")
    fitted = cd.get("fitted_curves")
    ho = cd.get("holdout_test")
    # Section 2: per module, today's curve, the fitted curve, the worst later run-off and the PASS / FAIL test.
    for mi, m in enumerate(mods):
        r0 = r_fit[m]
        G = groups[m]
        w.section(r0, f"2{'abc'[mi]}. {names[m]}: fitted curve (worst run-off in the first part), the test on the later part, "
                      f"and the curve fitted on all days (used in section 3)", 1 + 5 * nh)
        w.header(r0 + 1, 1, ["Group"] + [f"Today {h}d" for h in hz] + [f"Fitted first part {h}d" for h in hz] +
                 [f"Worst later {h}d" for h in hz] + [f"Test {h}d" for h in hz] + [f"Fitted all days {h}d" for h in hz])
        ws.row_dimensions[r0 + 1].height = 30
        cm = cur[(cur["scenario"] == "IDIOSYNCRATIC") & (cur["module"] == m)].set_index("segment") if cur is not None else None
        fm = fitted[fitted["module"] == m].set_index("segment") if fitted is not None else None
        hm = ho[ho["module"] == m].set_index(["segment", "horizon_days"]) if ho is not None else None
        rows_ = col(m, 1)
        for g, name in enumerate(G):
            r = r0 + 2 + g
            w.put(r, 1, name)
            for k, h in enumerate(hz):
                today = cm.loc[name, f"d{h}"] if cm is not None and name in cm.index else None
                w.put(r, 2 + k, float(today) if today is not None and pd.notna(today) else None, "engine", F_PCT)
                run, end = col(m, c_run(m, k, g)), col(m, c_end(m, k))
                # Step: the worst share gone whose end date is still inside the first part (the fit never sees later data).
                raw = f"SUMPRODUCT(MAX(({end}<={EST})*{run}))"
                # Step: a longer horizon can never lose less, so take the running maximum across horizons.
                w.put(r, 2 + nh + k, f"={raw}" if k == 0 else f"=MAX({raw},{L(1 + nh + k)}{r})", "formula", F_PCT)
                # Step: the worst share gone for start dates in the later part, which the fit never saw.
                w.put(r, 2 + 2 * nh + k, f"=SUMPRODUCT(MAX(({rows_}>{EST})*{run}))", "formula", F_PCT)
                # Step: PASS if no later drop beat the fitted curve (the engine allows 1E-12 for rounding).
                fc, wc = f"{L(2 + nh + k)}{r}", f"{L(2 + 2 * nh + k)}{r}"
                w.put(r, 2 + 3 * nh + k, f'=IF(COUNTIFS({rows_},">"&{EST},{end},"<="&{N})=0,"NOT TESTED",'
                                         f'IF({wc}<={fc}+1E-12,"PASS","FAIL"))', "formula")
                # Step: the same fit on every day of the history: the curve section 3 feeds to the stress test.
                full = f"SUMPRODUCT(MAX(({end}<={N})*{run}))"
                w.put(r, 2 + 4 * nh + k, f"={full}" if k == 0 else f"=MAX({full},{L(1 + 4 * nh + k)}{r})", "formula", F_PCT)
                if hm is not None and (name, h) in hm.index:
                    ctx.rec("ILST calibration demo", f"Fitted first part {names[m]}, {name}, {h}d", "D-186", A(S, L(2 + nh + k), r),
                            float(hm.loc[(name, h), "fitted_share"]), "ratio")
                if fm is not None and name in fm.index:
                    ctx.rec("ILST calibration demo", f"Fitted all days {names[m]}, {name}, {h}d", "D-186", A(S, L(2 + 4 * nh + k), r),
                            float(fm.loc[name, str(h)]), "ratio")
                if hm is not None and (name, h) in hm.index and pd.notna(hm.loc[(name, h), "worst_later_share"]):
                    ctx.rec("ILST calibration demo", f"Worst later {names[m]}, {name}, {h}d", "D-186", A(S, L(2 + 2 * nh + k), r),
                            float(hm.loc[(name, h), "worst_later_share"]), "ratio")
        t0, t1 = f"{L(2 + 3 * nh)}{r0 + 2}", f"{L(1 + 4 * nh)}{r0 + 1 + len(G)}"
        pass_fail(ws, f"{t0}:{t1}")
        r = r0 + 2 + len(G)
        w.put(r, 1, "Tests failed / tests run", "label", bold=True)
        w.put(r, 2, f'=COUNTIF({t0}:{t1},"FAIL")', "formula", F_INT)
        w.put(r, 3, f'=COUNTIF({t0}:{t1},"FAIL")+COUNTIF({t0}:{t1},"PASS")', "formula", F_INT)
        pm = (summ.get("per_module") or {}).get(m)
        if pm:
            ctx.rec("ILST calibration demo", f"Held-out tests failed: {names[m]}", "D-186", A(S, "B", r), int(pm["failures"]), "count")
            ctx.rec("ILST calibration demo", f"Held-out tests run: {names[m]}", "D-186", A(S, "C", r), int(pm["checks"]), "count")
    w.put(r + 1, 1, "Most tests fail: the stress episode sits in the later part, so curves fitted on the calm first part under-predict it. Reported as it is.", "note")

    # Section 3: what the fitted curves would do to the stress test (engine values; PRE management actions).
    w.section(r_ba, "3. Stress test with today's curves and with the fitted curves (before management actions; engine values, USD mn)", 7)
    w.header(r_ba + 1, 1, ["Curves used", "Scenario", "Survival days", "30-day need", "Buffer", "Surplus", "Change in surplus vs today"])
    ws.row_dimensions[r_ba + 1].height = 30
    if ba is not None:
        today_row = {}
        for i, rec in enumerate(ba.to_dict("records")):
            r = r_ba + 2 + i
            used = "today's curves" if rec["applied"] == "today" else ("all three fitted" if rec["applied"] == "all three"
                                                                        else f"fitted: {names.get(rec['applied'], rec['applied'])}")
            w.put(r, 1, used)
            w.put(r, 2, rec["scenario"])
            sv = str(rec["survival_pre"])
            sv = int(sv) if sv.isdigit() else sv
            w.put(r, 3, sv, "engine", F_INT)
            for j, key in enumerate(("net_stressed_need_30d", "buffer", "surplus")):
                w.put(r, 4 + j, float(rec[key]), "engine", F_USD)
                ctx.rec("ILST calibration demo", f"{used}, {rec['scenario']}: {key}", "D-186", A(S, L(4 + j), r), float(rec[key]), "usd")
            ctx.rec("ILST calibration demo", f"{used}, {rec['scenario']}: survival days", "D-186", A(S, "C", r), sv,
                    "text" if isinstance(sv, str) else "count")
            if rec["applied"] == "today":
                today_row[rec["scenario"]] = r
            base = today_row.get(rec["scenario"])
            w.put(r, 7, f"=F{r}-F{base}" if base else "=0", "formula", F_USD)

    # Section 4: the daily tables. Balances are engine values; every run-off share is a formula.
    for mi, m in enumerate(mods):
        G = groups[m]
        last = c_run(m, nh - 1, len(G) - 1)
        w.section(r_day[m], f"4{'abc'[mi]}. {names[m]}: daily balance of each group (engine, USD mn) and the share gone h days later (formula), {n} days", last)
        hdr = ["Row", "Date"] + [f"{g} balance" for g in G]
        for h in hz:
            hdr += [f"End row {h}d"] + [f"{g} gone {h}d" for g in G]
        w.header(r_day[m] + 1, 1, hdr)
        ws.row_dimensions[r_day[m] + 1].height = 54
        d0 = span[m][0]
        for i, rec in enumerate(bals[m].to_dict("records")):
            r = d0 + i
            w.put(r, 1, f"=ROW()-{d0 - 1}", "formula", F_INT)
            w.put(r, 2, dt.date.fromisoformat(str(rec["date"])), "engine", F_DATE)
            for g, name in enumerate(G):
                w.put(r, 3 + g, float(rec[name]), "engine", F_USD)
            for k, h in enumerate(hz):
                # Step: the first date at least h calendar days later (its row number); past the last date means "no end".
                w.put(r, c_end(m, k), f'=COUNTIF({col(m, 2)},"<"&(B{r}+{h}))+1', "formula", F_INT)
                e = f"{L(c_end(m, k))}{r}"
                for g in range(len(G)):
                    b = f"{L(3 + g)}{r}"
                    # Step: the share gone = 1 - balance at the end / balance at the start; a rise counts as zero.
                    w.put(r, c_run(m, k, g), f"=IF(OR({e}>{N},{b}=0),0,MAX(0,1-INDEX({col(m, 3 + g)},{e})/{b}))", "formula", F_PCT)
    widest = max(c_run(m, nh - 1, len(groups[m]) - 1) for m in mods)
    w.widths([34, 12] + [12] * (widest - 2))
    ws.freeze_panes = "C5"
    print_setup(ws)
    protect(ws)


def build_reports(ctx: Ctx) -> None:
    """Write all report tabs in order."""
    sheet_ratio_history(ctx)
    sheet_forecast(ctx)
    if "ilst_daily" in ctx.inp.ilst:
        blocks = sheet_ilst_daily(ctx)
        sheet_ilst(ctx, blocks)
    sheet_ilst_calibration_demo(ctx)
    sheet_indicators(ctx)
    sheet_indicator_history(ctx)
    sheet_review(ctx)
    sheet_model_inventory(ctx)
    sheet_issues(ctx)
    sheet_validation(ctx)
    sheet_audit(ctx)
    sheet_readme(ctx)
    sheet_dashboard(ctx)


def finish(ctx: Ctx) -> None:
    """After the Reconciliation tab exists: the Metadata tab (lists every named range)."""
    sheet_metadata(ctx)


__all__ = ["build_reports", "finish", "DISCLAIMERS", "np"]
