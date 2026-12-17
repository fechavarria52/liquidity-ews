"""Build the walkthrough pages from their templates, filling in line numbers and engine figures.

Plain-English summary:
    Each walkthrough page explains one source file. Its text lives in a
    template (``*.tpl.html`` in this folder). The template never types a line
    number or an engine figure by hand. Instead it holds markers that this
    script replaces:

    * ``{{R:name}}`` becomes "lines 590 to 823", the lines of the function or
      class ``name`` (``Class.method`` for a method), found by reading the
      source file with Python's own parser (``ast``, the abstract syntax tree:
      Python's structured view of a file).
    * ``{{L:text}}`` becomes the line number of the first line holding ``text``.
    * ``{{V:key}}`` becomes a formatted figure from the numbers file written by
      ``extract_numbers.py``.
    * ``/*DATA*/null`` becomes the chart data of the page, as JSON.
    * ``/*STYLE*/`` and ``/*HELPERS*/`` become the shared style and script, so
      each page stays a single file that opens without a server.

    When the code moves, re-run both scripts and the pages follow.

Run it (from the repository root):
    PYTHONPATH=src python docs/walkthroughs/source/extract_numbers.py 2026-12-10 /tmp/wt_numbers.json
    python docs/walkthroughs/source/build_pages.py /tmp/wt_numbers.json
"""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE.parent

# page file -> source file it explains
PAGES = {
    "lcr": "src/liquidity_ews/lcr.py",
    "nsfr": "src/liquidity_ews/nsfr.py",
    "rules": "src/liquidity_ews/rules.py",
    "ilst": "src/liquidity_ews/ilst/run.py",
    "reconciliation": "src/liquidity_ews/controls/reconciliation.py",
}
# Extra source files a page may refer to with {{R:file.py:name}} / {{L:file.py:text}}.
EXTRA = {"engine.py": "src/liquidity_ews/ilst/engine.py", "modules.py": "src/liquidity_ews/ilst/modules.py",
         "funding.py": "src/liquidity_ews/ilst/funding.py", "buffer.py": "src/liquidity_ews/ilst/buffer.py",
         "reverse.py": "src/liquidity_ews/ilst/reverse.py", "lcr.py": PAGES["lcr"], "nsfr.py": PAGES["nsfr"],
         "rules.py": PAGES["rules"], "run.py": PAGES["ilst"], "reconciliation.py": PAGES["reconciliation"]}


def spans(path: Path) -> dict[str, tuple[int, int]]:
    """Name -> (first line, last line) for every function and class, methods as Class.method."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: dict[str, tuple[int, int]] = {}

    def walk(node, prefix=""):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                first = min([n.lineno] + [d.lineno for d in n.decorator_list])
                out.setdefault(prefix + n.name, (first, n.end_lineno))
                if isinstance(n, ast.ClassDef):
                    walk(n, prefix + n.name + ".")
    walk(tree)
    return out


def fill(text: str, src: str, values: dict, data: dict) -> str:
    """Replace every marker in one template; an unknown marker stops the build (nothing is guessed)."""
    cache: dict[str, tuple[list[str], dict]] = {}

    def load(rel):
        if rel not in cache:
            p = ROOT / rel
            cache[rel] = (p.read_text(encoding="utf-8").splitlines(), spans(p))
        return cache[rel]

    def split(arg):
        if ":" in arg and arg.split(":", 1)[0] in EXTRA:
            f, rest = arg.split(":", 1)
            return EXTRA[f], rest
        return src, arg

    def rng(m):
        rel, name = split(m.group(1))
        sp = load(rel)[1]
        if name not in sp:
            raise SystemExit(f"{rel}: no function or class {name!r}")
        a, b = sp[name]
        return f"lines {a} to {b}"

    def line(m):
        rel, needle = split(m.group(1))
        for i, s in enumerate(load(rel)[0], 1):
            if needle in s:
                return str(i)
        raise SystemExit(f"{rel}: text not found {needle!r}")

    def val(m):
        k = m.group(1)
        if k not in values:
            raise SystemExit(f"unknown value {k!r}")
        return values[k]

    text = re.sub(r"\{\{R:([^}]+)\}\}", rng, text)
    text = re.sub(r"\{\{L:([^}]+)\}\}", line, text)
    text = re.sub(r"\{\{V:([^}]+)\}\}", val, text)
    text = text.replace("/*STYLE*/", (HERE / "style.css").read_text(encoding="utf-8"))
    text = text.replace("/*HELPERS*/", (HERE / "helpers.js").read_text(encoding="utf-8"))
    text = text.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    if "{{" in text:
        raise SystemExit("unreplaced marker: " + text[text.index("{{"):text.index("{{") + 60])
    return text


def money(x: float) -> str:
    """USD millions with a thousands comma, e.g. 57,184."""
    return f"{x:,.0f}"


def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def values_and_data(n: dict) -> tuple[dict, dict]:
    """Every formatted figure the templates quote, and the chart data per page."""
    L, N = n["lcr"], n["nsfr"]
    v = {
        "date": n["date"], "date_long": "10 December 2026" if n["date"] == "2026-12-10" else n["date"],
        "commit": subprocess.run(["git", "log", "-1", "--format=%h", "--", "src", "config"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
        "n_records": f"{n['n_records']:,}", "n_matches": f"{n['n_matches']:,}",
        "rules_lcr": str(n["rules"]["LCR"]), "rules_nsfr": str(n["rules"]["NSFR"]), "rules_stwf": str(n["rules"]["STWF"]),
        "rules_total": str(sum(n["rules"].values())),
        "supp_lcr": str(n["supp"]["LCR"]), "supp_nsfr": str(n["supp"]["NSFR"]), "supp_stwf": str(n["supp"]["STWF"]),
        "m_lcr": f"{n['matches_by_fw']['LCR']:,}", "m_nsfr": f"{n['matches_by_fw']['NSFR']:,}", "m_stwf": f"{n['matches_by_fw']['STWF']:,}",
        "lcr_rules_hit": str(n["lcr_rules_hit"]),
        "lcr": pct(L["lcr"]), "hqla": money(L["hqla"]), "tnco": money(L["tnco"]), "l1": money(L["l1"]), "l2a": money(L["l2a"]),
        "l2b": money(L["l2b"]), "adj_l1": money(L["adj_l1"]), "adj_l2a": money(L["adj_l2a"]), "adj_l2b": money(L["adj_l2b"]),
        "outflows": money(L["outflows"]), "inflows": money(L["inflows"]), "inflows_capped": money(L["inflows_capped"]),
        "inflow_cap_amt": money(0.75 * L["outflows"]), "addon": money(L["addon"]), "net": money(L["net_before_oap"]),
        "oap": pct(L["oap"], 0), "oap_cite": L["oap_cite"], "rbr": money(L["reserve_balance_requirement"]), "l2_share": pct((L["l2a"] + L["l2b"]) / L["hqla"]), "l2b_share": pct(L["l2b"] / L["hqla"]),
        "lcr_lines": str(n["lcr_lines"]), "lcr_records": f"{n['lcr_records']:,}",
        "mma_peak": money(max(n["mma"])), "mma_day30": money(n["mma"][-1]), "mma_peak_day": str(n["mma_peak_day"]),
        "mma_day1": money(n["mma"][0]),
        "nsfr": pct(N["nsfr"]), "asf": money(N["asf"]), "rsf": money(N["rsf"]), "rsf_lines": money(N["rsf_lines"]),
        "deriv_rsf": money(N["derivatives_rsf"]), "rsf_before": money(N["rsf_before_adjustment"]), "rsf_adj": pct(N["rsf_adjustment"], 0),
        "nsfr_lines": str(n["nsfr_lines"]), "nsfr_records": f"{n['nsfr_records']:,}",
        "rt_count": str(n["nsfr_override_counts"].get("*RT", 0)),
        "recon_checks": f"{n['recon']['n_checks']:,}", "recon_failed": str(n["recon"]["n_failed"]), "recon_status": n["recon"]["status"],
        "recon_maxvar": f"{n['recon']['max_abs_variance_usd']:.6f}",
        "ilst_cash0": money(n["ilst_cash0"]), "ilst_binding": n["ilst_binding"].replace("_", "-").lower(), "ilst_target": str(n["ilst_target"]),
        "ilst_regime": n["ilst_regime"],
    }
    fl = {c: (msg, amt) for _, c, msg, amt in n["nsfr_findings_list"]}
    if "OD15_PAYEE_SPLIT" in fl:
        v["od15_msg"] = (f"{fl['OD15_PAYEE_SPLIT'][1]:,.1f} of retail O.D.15 balances had no identified retail payee and were weighted at 50%; "
                         "the identified part stayed at 90%.")
    else:
        v["od15_msg"] = "no retail O.D.15 balance was split. " + "; ".join(m for c, (m, a) in fl.items() if c.startswith("OD15"))
    v["nsfr_findings_text"] = "; ".join(f"{c} ({s})" for s, c, _, _ in n["nsfr_findings_list"]) or "none"
    v["lcr_findings_text"] = "; ".join(f"{c} ({s})" for s, c, _, _ in n["lcr_findings_list"]) or "none"
    sb = n["nsfr_sb"]
    v["sb_text"] = ("; ".join(f"{p} of {a:,.1f} was routed to line {rid} at {f:.0%} ({c})" for rid, p, a, f, c in sb) + "."
                    if sb else "no S.B.5 or S.B.6 adjustment was reported.")
    neg = n["nsfr_neg"]
    v["neg_text"] = ("; ".join(f"line {rid}, {p} of {a:,.1f} ({c}), a deduction from ASF" for rid, p, a, c in neg)
                     if neg else "none")
    d = n["nsfr_deriv"]
    for k in ("T110_gross_asset", "T111_vm_received_eligible", "T112_gross_liability", "T113_vm_provided", "total_derivative_asset",
              "total_derivative_liability", "current_rsf", "T102_T103_gross_liability_plus_settlements", "potential_valuation_rsf",
              "T104_dfc", "T105_im_provided", "dfc_im_rsf", "topup_rsf"):
        v["d_" + k] = f"{d[k]:,.1f}"
    v["d_topup_share"] = pct(d["topup_share"], 0)
    for lvl, (bad, tot) in n["recon"]["by_level_raw"].items():
        v["rc_" + lvl.replace(":", "_")] = f"{tot:,}"
    hc = n["ilst_head_cols"]
    for row in n["ilst_head"]:
        r = dict(zip(hc, row))
        s = r["scenario"]
        v[f"il_{s}_pre"], v[f"il_{s}_post"] = r["survival_pre"], r["survival_post"]
        v[f"il_{s}_need"], v[f"il_{s}_buf"], v[f"il_{s}_surplus"] = money(r["net_stressed_need_30d"]), money(r["buffer"]), money(r["surplus"])
    rc = n["ilst_reverse_cols"]
    for row in n.get("ilst_reverse", []):
        r = dict(zip(rc, row))
        key = "surv" if r["target"].startswith("survival") else "buf"
        v[f"rv_{r['scenario']}_{r['layer']}_{key}"] = r["multiplier_label"]
        v[f"rv_{r['scenario']}_{r['layer']}_{key}_pct"] = f"{100 * (float(r['multiplier']) - 1):.0f}%"
    wf = {k: [x for x in rows] for k, rows in n["ilst_wf"].items()}
    for line in wf[f"{n['ilst_binding']}|PRE|30-day"]:
        v["wf_" + line[0].replace(":", "_")] = money(line[3])
    v["wall_combined_pre"] = str(n["ilst_daily"][f"{n['ilst_binding']}|PRE"]["wall"])
    cov = n["coverage"]["LCR"]
    for k, c in cov.items():
        v["cov_lcr_" + k] = f"{c:,}"
    v["cov_lcr_scored"] = f"{n['n_records'] - sum(cov.values()):,}"
    data = {
        "lcr": {"cat": n["lcr_cat"], "mma": n["mma"], "top": n["lcr_top_out"],
                "build": [["Outflows", L["outflows"]], ["Capped inflows", -L["inflows_capped"]], ["Add-on", L["addon"]],
                          ["Net before OAP", L["net_before_oap"]], ["TNCO (x OAP)", L["tnco"]], ["HQLA", L["hqla"]]],
                "hqla": [["Level 1", L["l1"]], ["Level 2A", L["l2a"]], ["Level 2B", L["l2b"]]]},
        "nsfr": {"factor": n["nsfr_factor"], "deriv": n["nsfr_deriv"], "suffix": n["nsfr_override_counts"]},
        "rules": {"cov": n["coverage"], "rules": n["rules"], "supp": n["supp"], "matches": n["matches_by_fw"], "funnel": n["funnel_lcr101"],
                  "n_records": n["n_records"]},
        "ilst": {"head": n["ilst_head"], "cols": hc, "daily": n["ilst_daily"], "wf": n["ilst_wf"], "binding": n["ilst_binding"],
                 "reverse": n.get("ilst_reverse", []), "rcols": rc, "owner": n["ilst_owner"]},
        "reconciliation": {"levels": n["recon"]["by_level_raw"]},
    }
    return v, data


def main() -> None:
    nums = json.loads(Path(sys.argv[1]).read_text())
    values, data = values_and_data(nums)
    for page, src in PAGES.items():
        tp = HERE / f"{page}.tpl.html"
        if not tp.exists():
            print(page, "no template, skipped")
            continue
        tpl = tp.read_text(encoding="utf-8")
        html = fill(tpl, src, values, data[page])
        for bad in ("\u2014", "\u2013"):
            if bad in html:
                raise SystemExit(f"{page}: dash character {bad!r} found (CLAUDE.md rule 6)")
        (OUT / f"{page}_walkthrough.html").write_text(html, encoding="utf-8")
        print(page, len(html))


if __name__ == "__main__":
    main()
