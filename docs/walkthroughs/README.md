# Walkthrough pages

Pages that explain one source file at a time for a reader who knows the regulation and is
learning Python. Open a page in a web browser. Each page is a single file and needs no server.
The fonts load from Google Fonts when online; offline the page uses the browser's default fonts.

## synth_walkthrough.html

Explains `src/liquidity_ews/synth.py`, the synthetic data generator, section by section, with a
chart of real generator output at stress severities 0, 0.5, 1, 1.5 and 2 (run in memory, nothing
written to `data/`). All data is synthetic.

**Version described.** The page was written against the version of `synth.py` on `main` at commit
`b6626aa` (12 December 2026, 1,229 lines). The file has since grown to 1,313 lines. Read the page
with these known gaps in mind:

- **Source rows are not covered.** Decisions D-116 and D-122 added the source rows that let the
  workbook rebuild each FR 2052a record from the positions behind it. The page does not explain
  `mat_src` and `srcs` inside `snapshot`, `self.last_sources`, `_row_key`, `BELOW_FLOOR` or
  `_source_frame`.
- **Line numbers have moved.** References up to about line 980 are within three lines of the
  current file. After that they are up to 84 lines too low. For example, the page gives
  `_finalize` near line 1169; it is now near line 1236.
- **Small helpers are not named.** `_usd`, `_mat`, `_longest_bucket` and `RETAIL_TYPES`.

The figures on the page were checked against the current code and the stored data for
2026-12-10 on 17 December 2026: the run-off and non-renewal rates, the reserve target and floor,
the pledge pool sizes, the stress funding split, the 11 built-in checks and the record count
(1,898 records plus 9 comments) all agree.

## Engine walkthroughs (built from templates)

Five more pages, written the same way, one per part of the engine. Read them in this order:

| Page | Explains | What you will learn |
|---|---|---|
| `rules_walkthrough.html` | `src/liquidity_ews/rules.py` | How one row of the Fed's Appendix VI, VII or VIII mapping (a CSV row) becomes a filter, how blanks are treated, precedence and coverage reasons |
| `lcr_walkthrough.html` | `src/liquidity_ews/lcr.py` | The LCR in rule order: HQLA and the caps, unsecured-excess routing, outflows and inflows, the inflow cap, the maturity mismatch add-on, the OAP |
| `nsfr_walkthrough.html` | `src/liquidity_ews/nsfr.py` | ASF and RSF, the rule-text switches and line-id suffixes, S.B.5 / S.B.6 routing, the front-office flags, the §249.107 derivatives formula |
| `ilst_walkthrough.html` | `src/liquidity_ews/ilst/run.py`, `engine.py`, `modules.py`, `funding.py` | The Reg YY stress test: shock modules, PRE and POST layers, HQLA monetization, the survival horizon, the buffer and reverse stress (interactive chart) |
| `reconciliation_walkthrough.html` | `src/liquidity_ews/controls/reconciliation.py` | The independent Decimal re-performance at record, rule, category and total level, and the publication gate |

Each page has a table of the Python ideas used in that file, with the line where each first
appears, so the pages also work as a Python primer in the context of the regulation.

**How the pages are kept current.** The text lives in templates in `source/`. Line numbers and
figures are never typed by hand: `source/build_pages.py` finds each function's lines with Python's
own parser and fills in the figures from an in-memory engine run on the stored snapshot. When the
code moves, rebuild (from the repository root, after `generate`):

```
PYTHONPATH=src python docs/walkthroughs/source/extract_numbers.py 2026-12-10 /tmp/wt_numbers.json
python docs/walkthroughs/source/build_pages.py /tmp/wt_numbers.json
```

The build stops if a function or a quoted line of code can no longer be found, or if a dash
character slips into the text. `extract_numbers.py` writes nothing to `data/` and nothing to the
audit log. The figures on the current pages are from the snapshot for 2026-12-10 generated with
the default seed.
