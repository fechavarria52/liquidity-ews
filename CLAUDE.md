# CLAUDE.md: standing rules for this repository

## The project

`liquidity-ews` is a liquidity early-warning engine for a fictional Category III US bank,
run on synthetic FR 2052a data. It computes the LCR (12 CFR 249 subparts B to D), the
NSFR (subpart K) and weighted short-term wholesale funding (FR Y-15), forecasts them,
runs a Reg YY internal liquidity stress test with buffer and reverse stress, raises
early-warning indicators with driver attribution, drafts explanations for human review,
and controls all of it with an independent Decimal reconciliation, a hash-chained audit
log, lineage tracing, an independent validation report and an Excel workbook that
recomputes the ratios with live formulas. All data is synthetic.

## Standing rules

1. **The Python engine is the system of record.** The Excel workbook is the independent
   check: it recomputes the ratios with live formulas and its Reconciliation tab must tie
   to the engine (Decision D-109). Do not make the engine depend on the workbook.
2. **AI never produces a regulatory number.** The explanation layer receives a minimized
   JSON payload and returns text only; it has no path to any number, status, threshold
   or assumption, and every draft passes the C3 checks before a human sees it
   (Decision D-106). Do not add such a path. Any figure in a report must come from the
   engines.
3. **Supervisory parameters are never hardcoded.** Rates, factors, weights, caps and
   thresholds live in the reference CSVs (`src/liquidity_ews/reference/`) or the
   `config/` files, each with its citation. When a number has to appear in code, the
   comment says where it comes from and cites the rule. Existing hardcoded copies are
   listed in `docs/reading_the_code.md` section 6; do not add new ones.
4. **Cite only what the repository already records.** Citations in code and docs come
   from the rule text, the spec in `docs/spec/`, `docs/methodology.md` or
   `docs/decisions.md`. Do not add a citation from memory. Record every judgment call in
   `docs/decisions.md` with a new D-number and reference it in the code.
5. **Comments follow the learning style.** The code is read by a regulation expert who
   is learning Python. Every module starts with a docstring: a first line saying what it
   does, then `Plain-English summary:`, and where relevant `Regulatory basis:`,
   `How it fits:` and `Run it:`. Explain each technical term in plain-English brackets
   the first time it appears in a module, for example "DataFrame (a table of rows and
   columns, like a spreadsheet tab, from the pandas library)". Function docstrings give
   one plain sentence, `Why:` with the cite when the reason is regulatory or a control,
   inputs and outputs, and a small worked example with numbers where it helps. Inline
   comments explain the why and the regulatory step (`Step n:` in rule order), not the
   line. Add a `Reading tip:` the first time a Python idiom appears in a module. Each
   test has a one-line "Proves that ..." docstring. `docs/reading_the_code.md` is the
   guided tour and glossary.
6. **No em dashes in prose.** Use commas, colons, brackets or "to". Plain words, short
   sentences, no filler.
7. **Ask before anything that cannot be undone.** That includes pushing, force-pushing,
   rewriting history, deleting branches, files or the audit log, regenerating `data/`
   over existing results, and anything that touches `main`. Never edit or delete audit
   records; the log is append-only and its hash chain must verify.
8. **Comment-only changes stay comment-only.** When a task is to change comments or
   docstrings, the code must be unchanged: compare `ast.dump` of each file with
   docstrings stripped before and after, and check that no code line was reformatted.

## Run commands

Run everything from the repository root with `PYTHONPATH=src`.

- Tests: `PYTHONPATH=src python -m pytest -q` (357 tests, about 18 minutes, of which the workbook and traceability tests take about 14). The workbook
  tests in `tests/test_workbook.py` need LibreOffice and are the slow ones; run them
  last, or run one file at a time, for example
  `PYTHONPATH=src python -m pytest -q tests/test_lcr.py`.
- All commands: `PYTHONPATH=src python -m liquidity_ews --help`.
- Data: `PYTHONPATH=src python -m liquidity_ews generate` (`--overwrite` to replace).
- One date's ratios: `PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10`.
- Trace a number: `PYTHONPATH=src python -m liquidity_ews trace --date 2026-12-10 --metric lcr.outflows`.
- Daily gated run: `PYTHONPATH=src python -m liquidity_ews daily-run --date 2026-12-10`.
- Workbook: `PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10`.
- Audit chain check: `PYTHONPATH=src python -m liquidity_ews audit verify`.
- Commits: work on a branch, never directly on `main`; do not push unless asked.
