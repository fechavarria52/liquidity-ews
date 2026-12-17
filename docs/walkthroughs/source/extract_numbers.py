"""Run the engines in memory on one stored date and save the figures the walkthrough pages quote.

Plain-English summary:
    Reads the stored synthetic snapshot for one date from data/, runs the
    LCR, NSFR, rule evaluation, ILST and reconciliation exactly as the CLI
    does, and writes a JSON file (a text file of named values) of headline
    figures. Nothing is written to data/ and nothing goes to the audit log.

Run it (from the repository root, after ``generate``):
    PYTHONPATH=src python docs/walkthroughs/source/extract_numbers.py 2026-12-10 /tmp/wt_numbers.json
"""
import json
import sys
from collections import Counter
from pathlib import Path

from liquidity_ews import history, lcr, nsfr, rules, storage
from liquidity_ews.config import load_firm_config
from liquidity_ews.controls import reconciliation as rc
from liquidity_ews.ilst import schema as ischema
from liquidity_ews.ilst.engine import POST, PRE
from liquidity_ews.ilst.run import run_ilst

date, out_path = sys.argv[1], Path(sys.argv[2])
root = Path.cwd()
data = root / "data"
firm = load_firm_config(root / "config" / "firm.yaml")
f = history.firm_for_date(firm, date)
snap = storage.read_snapshot(data, date)
ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
dr = history.compute_date(data, firm, date)  # LCR, NSFR (with the front-office flags) and wSTWF, as the CLI runs them
L, N = dr.lcr, dr.nsfr
out = {"date": date}

# ---- rules
out["rules"] = {fw: len(rules.load_rules(fw)) for fw in rules.FRAMEWORKS}
out["supp"] = {fw: len(rules.load_supplementary_rules(fw)) for fw in rules.FRAMEWORKS}
out["n_records"] = int(len(ev.records))
out["n_matches"] = int(len(ev.matches))
out["n_matches_active"] = int(ev.matches["active"].sum())
out["matches_by_fw"] = {k: int(v) for k, v in ev.matches[ev.matches["active"]].groupby("framework").size().items()}
out["inactive"] = ev.matches.loc[~ev.matches["active"], ["rule_id", "superseded_by"]].astype(str).value_counts().reset_index().astype(str).values.tolist()
cov = {}
for fw in rules.FRAMEWORKS:
    c = rules.coverage_report(ev, fw)
    cov[fw] = {r: int(n) for r, n in c.groupby("reason")["n_records"].sum().items()} if not c.empty else {}
out["coverage"] = cov
# Funnel for one rule: records left after the product filter and after each condition (same steps as evaluate_rules).
r101 = next(r for r in rules.load_rules("LCR") if r.rule_id == "LCR101")
fr = rules._Frame("O.D", snap["O.D"])
mask = fr.values("product").isin(r101.pids).to_numpy().copy()
funnel = [["table O.D", int(len(fr.df))], ["product O.D.5 or O.D.6", int(mask.sum())]]
for c in r101.conditions:
    mask &= rules._cond_mask(c, fr, rules.RuleContext.from_config(f))
    funnel.append([f"{c.source} = {c.expr}", int(mask.sum())])
out["funnel_lcr101"] = funnel
rs = ev.rule_summary("LCR")
out["lcr_rules_hit"] = int((rs["n_records"] > 0).sum())

# ---- LCR
s = L.summary()
out["lcr"] = {k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for k, v in s.items()}
out["lcr"]["oap_cite"] = L.oap_cite
bc = L.by_category()
out["lcr_cat"] = [[r.component, r.paragraph, r.label, round(r.weighted_usd, 1), round(r.amount_usd, 1), int(r.n_records)] for r in bc.itertuples()]
mt = L.mma_table
out["mma"] = [round(x, 1) for x in mt["net_cumulative_outflow"]]
out["mma_peak_day"] = int(mt.loc[mt["is_peak"], "day"].iloc[0])
out["lcr_findings"] = Counter(f"{x.severity}:{x.code}" for x in L.findings)
out["lcr_lines"] = int(len(L.lines))
out["lcr_records"] = int(len(L.records))
out["xs_lines"] = int(L.lines["line_id"].str.contains(r"\+XS-").sum())
out["xs_amount"] = round(float(L.records.loc[L.records["line_id"].str.contains(r"\+XS-"), "amount_usd"].sum()), 1)
top = L.lines[L.lines["component"] == "OUTFLOW"].sort_values("weighted_usd", ascending=False).head(6)
out["lcr_top_out"] = [[r.line_id, r.cfr_cite, r.description, int(r.n_records), round(r.amount_usd, 1), r.rate, round(r.weighted_usd, 1)] for r in top.itertuples()]

# ---- NSFR
ns = N.summary()
out["nsfr"] = {k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v) for k, v in ns.items()}
bf = N.by_factor()
out["nsfr_factor"] = [[r.component, float(r.factor), round(r.weighted_usd, 1), round(r.amount_usd, 1), int(r.n_records)] for r in bf.itertuples()]
out["nsfr_deriv"] = {k: round(float(v), 3) for k, v in N.derivatives.items()}
out["nsfr_findings"] = Counter(f"{x.severity}:{x.code}" for x in N.findings)
out["nsfr_findings_list"] = [[x.severity, x.code, x.message, x.amount] for x in N.findings]
out["lcr_findings_list"] = [[x.severity, x.code, x.message, x.amount] for x in L.findings]
out["nsfr_lines"] = int(len(N.lines))
out["nsfr_records"] = int(len(N.records))
sfx = N.records["rule_id"].str.extract(r"(\*[A-Z]+(?:-[A-Z0-9]+)?|\+S\.B\.[56]|^ADJ-FB)")[0].fillna("")
sb = N.records[N.records["source"] == "ADJUSTMENT"]
out["nsfr_sb"] = [[r.rule_id, r.product, round(float(r.amount_usd), 1), float(r.factor), r.cfr_cite] for r in sb.itertuples()]
neg = N.records[N.records["factor"] < 0]
out["nsfr_neg"] = [[r.rule_id, r.product, round(float(r.amount_usd), 1), r.cfr_cite] for r in neg.itertuples()]
out["nsfr_override_counts"] = {k: int(v) for k, v in sfx.value_counts().items() if k}

# ---- reconciliation
recon = rc.reconcile_date(data, firm, date, dr)
out["recon"] = recon.summary()
out["recon"]["by_level_raw"] = recon.by_level

# ---- ILST
cfg = ischema.load_config(None)
res = run_ilst(snap, f, cfg, None, (PRE, POST), reverse=True, detail=False, as_of=date, data_dir=data)
out["ilst_head"] = res.headline().astype(object).where(res.headline().notna(), None).values.tolist()
out["ilst_head_cols"] = list(res.headline().columns)
out["ilst_binding"] = res.buffer["binding_scenario"]
out["ilst_regime"] = res.regime
out["ilst_cash0"] = float(res.inputs.cash0)
wf = res.frames()["ilst_waterfall"]
out["ilst_wf"] = {f"{s}|{l}|{h}": [[r.line, r.description, r.line_type, round(r.amount_usd, 1)] for r in g.itertuples()]
                  for (s, l, h), g in wf.groupby(["scenario", "layer", "horizon"])}
out["ilst_scen"] = cfg.scenario_ids()
out["ilst_horizons"] = cfg.settings.data["horizons"]
out["ilst_target"] = cfg.settings.data["survival_target_days"]
out["ilst_breaches"] = res.breaches
if res.reverse is not None:
    out["ilst_reverse"] = res.reverse.astype(object).where(res.reverse.notna(), None).values.tolist()
    out["ilst_reverse_cols"] = list(res.reverse.columns)
daily = {}
for (s, l), r in res.runs.items():
    d = r.daily()
    daily[f"{s}|{l}"] = {"pre_mon": [round(x, 1) for x in d["position_before_monetization"][:121]], "closing": [round(x, 1) for x in d["closing_position"][:121]], "wall": r.wall_day}
out["ilst_daily"] = daily
out["ilst_owner"] = {k: int(v) for k, v in res.inputs.records["owner"].value_counts().items()}
out_path.write_text(json.dumps(out, default=str, indent=1))
print("ok", out["lcr"]["lcr"], out["nsfr"]["nsfr"], out["recon"]["status"])
