# Reading the code: a guided tour for regulation reviewers

This guide is for a reader who knows US liquidity regulation (12 CFR 249, FR 2052a,
Reg YY) and is learning to read Python. It tells you where to start, where each rule
lives in the code, what the Python and data words mean, how to follow one number from
the report back to the records, and what to ask a developer in a code review.

Every module starts with a docstring (the text in triple quotes at the top of a file)
laid out the same way: what the module does, a `Plain-English summary:`, then
`Regulatory basis:` (the cites it implements), `How it fits:` (what calls it, what it
feeds) and `Run it:` (the command) where they apply. Inside functions, `Step n:`
comments follow the order of the rule, and `Reading tip:` notes explain a Python idiom
the first time it appears in a file. Judgment calls point to an entry in
`docs/decisions.md` ("Decision D-46").

## 1. Suggested reading order

1. `README.md`: what the project is and the commands.
2. `src/liquidity_ews/config.py`: the firm's category and how it sets the outflow
   adjustment percentage (OAP) and the RSF adjustment.
3. `src/liquidity_ews/reference_data.py` and the CSV files in
   `src/liquidity_ews/reference/`: where the Appendix VI, VII and VIII rates and
   factors live. No supervisory factor should be typed into code; it should come from
   these files or from `config/`.
4. `src/liquidity_ews/rules.py`: how each FR 2052a record is matched to a mapping rule
   (the step that decides "this deposit is a §249.32(a) stable retail deposit").
5. `src/liquidity_ews/lcr.py`: the LCR, step by step in rule order (HQLA and caps,
   outflows, inflows, inflow cap, maturity mismatch add-on, OAP, ratio).
6. `src/liquidity_ews/nsfr.py`, then `src/liquidity_ews/stwf.py`.
7. `src/liquidity_ews/controls/reconciliation.py`: the independent re-calculation that
   must agree with the engine to $0.01 before anything is published.
8. `src/liquidity_ews/ilst/` (internal liquidity stress test and Reg YY buffer), then
   `src/liquidity_ews/forecast/`.
9. `src/liquidity_ews/ews/`, `explain/`, `review/`: the early-warning indicators, the
   drafted explanations and the human review workflow.
10. `tests/test_lcr.py` and `tests/test_nsfr.py`: each test builds a tiny balance sheet
    and works out the expected number by hand, so you can check the arithmetic against
    the rule yourself.

## 2. Map from regulation to code

The cites below are those already recorded in the code and in `docs/`. "Function" is
the place to start reading; the docstring there gives the paragraph-level detail.

| Rule, appendix or guidance | File | Function or object |
| --- | --- | --- |
| §249.10 LCR minimum, calculation frequency | `src/liquidity_ews/lcr.py` | `compute_lcr`, `LcrResult` |
| §249.20 to §249.22 HQLA, Level 1 / 2A / 2B haircuts §249.21(b) | `src/liquidity_ews/lcr.py` | `hqla_amount`; rates in `reference/lcr_mapping.csv` |
| §249.21(c) to (i) Level 2 (40%) and Level 2B (15%) caps, unwind §249.21(f) | `src/liquidity_ews/lcr.py` | `hqla_amount`, constants `L2_CAP_FACTOR`, `L2B_CAP_FACTOR` |
| §249.32 outflows, §249.33 inflows (Appendix VI rates) | `src/liquidity_ews/rules.py`, `src/liquidity_ews/lcr.py` | `rules.evaluate`; `lcr.paragraph`, `lcr.route_unsecured_excess` |
| §249.30(a) 75% inflow cap | `src/liquidity_ews/lcr.py` | `compute_lcr` (constant `INFLOW_CAP`) |
| §249.30(b), §249.31(a) maturity mismatch add-on | `src/liquidity_ews/lcr.py` | `maturity_days`, `maturity_mismatch` |
| §249.30(c) Table 1 OAP by category | `src/liquidity_ews/config.py` | `FirmConfig.lcr_outflow_adjustment_pct` |
| §249.100 NSFR minimum, §249.103 to §249.104 ASF | `src/liquidity_ews/nsfr.py` | `compute_nsfr`; factors in `reference/nsfr_mapping.csv` |
| §249.105 to §249.106 RSF, encumbrance §249.106(c) | `src/liquidity_ews/nsfr.py` | `asset_rsf_factor`, `_encumbrance_class` |
| §249.105(b) RSF adjustment by category | `src/liquidity_ews/config.py` | `FirmConfig.nsfr_rsf_adjustment_pct` |
| §249.102 rules of construction (S.B.5 / S.B.6) | `src/liquidity_ews/nsfr.py` | `_route_adjustments` |
| §249.104(c)(1) / (d)(1) identified retail payee on O.D.15, §249.3 one-to-four family retail mortgage (D-171, D-172) | `src/liquidity_ews/nsfr_flags.py`, `src/liquidity_ews/nsfr.py` | `nsfr_flags.load`, `nsfr_flags.shares`, `_split_by_flag` (Steps 6e, 6f) |
| §249.107 derivatives RSF | `src/liquidity_ews/nsfr.py` | `_derivatives` |
| §249.3 average wSTWF; FR Y-15 Schedule G and §217.406 Table 1 weights (Appendix VII) | `src/liquidity_ews/stwf.py` | `compute_stwf`, `column_of_bucket`, `rolling_average` |
| FR 2052a Appendices I to V (fields, products, collateral classes, buckets) | `src/liquidity_ews/schema.py`, `vocab.py`, `buckets.py` | `schema.validate`, `vocab.canonical`, `buckets.is_le30` |
| 12 CFR 252.35(a) / 252.157 internal liquidity stress test | `src/liquidity_ews/ilst/engine.py` | `run_scenario` |
| 252.35(b) / 252.157(c) liquidity buffer | `src/liquidity_ews/ilst/buffer.py` | `buffer_requirement`, `buffer_assets` |
| Reverse stress (Decision D-89) | `src/liquidity_ews/ilst/reverse.py` | `solve_survival`, `solve_buffer`, `bisect` |
| 252.34(e)(2)(iii) cash-flow projections (spec 04 B.2.1) | `src/liquidity_ews/forecast/ladder.py` | `build_ladder` |
| Spec 04 B.2.3 behavioral projection | `src/liquidity_ews/forecast/projection.py` | `run_projection` |
| Spec 04 B.1 early-warning indicators | `src/liquidity_ews/ews/metrics.py` | `compute_date_metrics` |
| Spec 04 B.3.6 overall state and escalation tiers | `src/liquidity_ews/ews/status.py` | `overall`, `TIERS` |
| Spec 04 B.3.2 driver attribution (Decision D-100) | `src/liquidity_ews/ews/attribution.py` | `attribute` |
| Spec 04 B.3.3 explanation controls C3 (Decision D-106) | `src/liquidity_ews/explain/checks.py`, `payload.py` | `check`, `validate` |
| Spec 04 B.3.4 to B.3.7 review, maker-checker (Decision D-107) | `src/liquidity_ews/review/workflow.py` | `decide`, `approve` |
| Reconciliation and publication gate (Decisions D-92, D-93) | `src/liquidity_ews/controls/reconciliation.py` | `reconcile_date`, `publication_decision` |
| Audit trail (Decision D-90) | `src/liquidity_ews/controls/audit.py` | `AuditLog`, `record_hash` |
| Lineage (Decision D-95) | `src/liquidity_ews/controls/lineage.py` | `trace` |
| Independent validation, sensitivities (Decisions D-96, D-97) | `src/liquidity_ews/validation/` | `run_validation`, `run_sensitivities` |
| Workbook as independent check (Decisions D-109 to D-115) | `src/liquidity_ews/workbook/` | `build.generate`, `recon_sheet.sheet_reconciliation` |
| Traceability below the record: source rows and Appendix I to IV checks (Decisions D-116 to D-118) | `src/liquidity_ews/sources.py`, `src/liquidity_ews/workbook/trace_sheets.py` | `rebuild_source_rows`, `tie_out`, `sheet_record_checks` |
| Front-office masters, codes and the EUC mapping tables (Decisions D-122 to D-127) | `src/liquidity_ews/source_codes.py`, `src/liquidity_ews/workbook/trace_sheets.py` | `front_office_frame`, `derive_fields`, `sheet_source_mappings`, `sheet_source_rows` |

## 3. Glossary of Python and data terms

These are the terms explained in brackets in the code comments, collected in one place.

| Term | Meaning |
| --- | --- |
| module | One `.py` file of code. |
| package | A folder of related modules imported as one unit (for example `liquidity_ews.ilst`). |
| function | A named block of code that takes inputs and returns an output (`def name(...):`). |
| docstring | The text in triple quotes right under a module, class or function: its description. |
| comment | A line starting with `#`; ignored by Python, written for people. |
| class | A template for objects that hold data and the functions that act on it. |
| dataclass | A simple named container for related fields (`@dataclass`). `frozen=True` means the fields cannot be changed after creation. |
| decorator | A line starting with `@` above a function or class that adds behavior to it. |
| type hint | A label for the expected kind of value, such as `amount: float` or `-> str`. `A | None` means "an A, or nothing". |
| dict | A lookup table of key to value, written `{"key": value}`. |
| list, tuple | An ordered sequence; a tuple cannot be changed after creation. |
| list comprehension | A compact loop that builds a list: `[x * 2 for x in values if x > 0]`. |
| generator, `yield` | A function that hands back values one at a time as the caller loops, instead of building them all first. |
| lambda | A small unnamed one-line function, such as `lambda x: x * 0.85`. |
| f-string | Text with values filled in between curly brackets: `f"LCR {ratio:.2%}"`. |
| `*args`, `**kwargs` | Collect any number of extra positional or named arguments. |
| context manager, `with` | A block that sets something up and always cleans up afterwards (for example opens and closes a file). |
| exception, `try` / `except` | An error raised while running, and the block that catches and handles it. |
| `if __name__ == "__main__":` | Code that runs only when the file is run directly, not when it is imported. |
| DataFrame | A table of rows and columns, like a spreadsheet tab, from the pandas library. |
| Series | One column of a DataFrame. |
| boolean mask | A True / False value per row, used to keep only the rows where it is True: `df[df["amount"] > 0]`. |
| `groupby(...).agg(...)` / `.sum()` | Group rows that share values and total each group, like a pivot table. |
| vectorized | Applied to a whole column at once instead of row by row. |
| NaN | "Not a number": the marker for a missing value in pandas. |
| CSV | Comma-separated values: a plain-text table, one row per line. |
| YAML | A plain-text format for settings files (`config/*.yaml`). |
| JSON | A plain-text format for structured data, used for logs and payloads. |
| hash, SHA-256 | A short fingerprint of a file's contents; any change to the file changes it. |
| hash chain | Each audit record's hash includes the previous record's hash, so editing, deleting or reordering any record is detected. |
| Decimal | Exact decimal arithmetic (no binary rounding), used by the reconciliation. |
| idempotent | Safe to run twice with the same result. |
| deterministic | The same inputs always give the same outputs. |
| seed | The starting number of a random number generator; the same seed gives the same synthetic data. |
| regex | A text pattern used to find or check text, such as a CFR cite. |
| enum | A fixed list of allowed values. |
| CLI | Command-line interface: the commands typed in a terminal (`python -m liquidity_ews ...`). |
| exit code | The number a command returns: 0 is success; this project uses 1, 2 and 3 for specific failures. |
| parallel workers | Several processes computing different dates at the same time. |
| bisection | A search that repeatedly halves the range in which the answer lies (used by the reverse stress test). |
| unit test | A small automatic check that one piece of code gives the expected answer. |
| fixture | A ready-made input that pytest passes to any test that names it. |
| `pytest.approx` | Compares decimal numbers allowing for tiny rounding differences. |
| stub | A stand-in object used in a test instead of a real service. |
| system of record | The source whose numbers count (here the Python engine). |
| EUC | End-user computing: a tool such as a spreadsheet outside the main system, which needs its own controls. |
| 1LoD / 2LoD | First and second lines of defense. |

Regulatory shorthand used in code names: OAP (outflow adjustment percentage), TNCO (total
net cash outflows), MMA (maturity mismatch add-on), ASF / RSF (available / required stable
funding), L1 / L2A / L2B (HQLA Level 1, 2A, 2B), PID (FR 2052a product id, such as
`O.D.6`), wSTWF (weighted short-term wholesale funding), ILST (internal liquidity stress
test), ULA (unencumbered liquid assets), EWI (early-warning indicator), CFP (contingency
funding plan), FND (internal finding: an issue the firm raised itself; MRA and MRIA are examiner terms and are not used for it, Decision D-155).

## 4. Run one calculation and trace one number

All commands run from the repository root.

1. Make the synthetic data (skip if `data/` is already populated; add `--overwrite` to
   replace it):

   ```
   PYTHONPATH=src python -m liquidity_ews generate
   ```

2. Compute one date's LCR, NSFR and wSTWF. The ratios are published only if the
   reconciliation passes:

   ```
   PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10
   ```

   The output folder `data/results/2026-12-10/` holds the summary and the line-by-line
   tables, each line with its rule id and §249 cite.

3. Trace a reported number back to the records behind it (lineage, Decision D-95). For
   example total LCR outflows, or one paragraph:

   ```
   PYTHONPATH=src python -m liquidity_ews trace --date 2026-12-10 --metric lcr.outflows
   PYTHONPATH=src python -m liquidity_ews trace --date 2026-12-10 --metric "lcr.paragraph:§249.32(h)"
   ```

   The answer lists the rule ids, every snapshot record id with its amount, the steps
   applied after adding up (caps, OAP), and the file hashes. Add `--raw` to see each
   record's original CSV fields.

4. Check the same number independently in Excel:

   ```
   PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10
   ```

   Open the LCR tab, find the line, and follow its formula to `LCR_Data` and `Rules`.
   The Reconciliation tab shows the Excel value beside the engine value.

5. Run the tests for the calculation you are reviewing, for example:

   ```
   PYTHONPATH=src python -m pytest -q tests/test_lcr.py
   ```

## 5. Questions to ask a developer in code review

- Which rule paragraph does this change implement, and is the cite in the docstring or
  comment?
- Where does each number in this change come from: a reference CSV, a `config/` file or
  the code? If it is in the code, why, and where is it recorded?
- Does the change alter which records match a rule (`rules.py`, the mapping CSVs)? Which
  test shows a record landing in the right place?
- Is there a test with the expected value worked out by hand, and does it fail if the
  change is reverted?
- Does the reconciliation (`controls/reconciliation.py`) still re-perform this step
  independently, or does it now take something from the engine?
- Is this a judgment call? Is it in `docs/decisions.md` with a D-number?
- Does the Excel workbook still reconcile after the change?
- Does anything new get written without an audit-log record?
- Could this change let the AI explanation layer influence a number, status or
  threshold? (It must not.)
- Do the changed outputs still carry the illustrative / uncalibrated labels where they
  apply?

## 6. Points found while writing the comments

These were noticed during the commenting pass and left unchanged in the code for the
owner to decide.

- Supervisory parameters that the engines use outside the mapping tables are now read
  from `src/liquidity_ews/reference/regulatory_parameters.csv`, one row per parameter
  with its cite and source (loader `reference_data.parameter`). Moved there in the
  counsel changes (`docs/counsel/changes_status.md`): the Level 2 and 2B cap factors,
  the 75% inflow cap, the haircut factors, the foreign central bank fallback rates
  (`_REUSE_FALLBACK`) and the unsecured-excess routing rates in `lcr.py`; the
  commitment-net Level 1 / 2A weights in `rules.py`; the margin-asset RSF factors in
  `nsfr.asset_rsf_factor`, the derivatives percentages (5%, 85%, 15%) and the
  interest rule-text factors in `nsfr.py`; the wSTWF weight table in `stwf.py` (still a
  check copy of `stwf_mapping.csv`); the category thresholds and the OAP / RSF
  adjustment percentages in `config.py`. The second copies in `ews/metrics.py` (EWI-06
  cap factors, `WSTWF_THRESHOLDS_MN`) and `diagnostics.py` (inflow cap) now use the same
  values instead of their own literals. The counsel changes added further rows there
  (D-148 to D-152). Ratios on all 250 generated dates were identical before and after
  the move.
- Still written in code, on purpose or for another branch: the reconciliation in
  `controls/reconciliation.py` keeps deliberate independent copies (`L2_CAP`,
  `L2B_CAP`, `INFLOW_CAP`, `EXCESS_RATES`, `RT_FACTORS`, the new `AGED_FAIL_FACTORS`,
  `NTX_FACTOR`, `PERP_FACTOR`, `UNID_FACTOR`, `MF_FACTORS`, `MF_RISK_WEIGHT_CUTOFF` (D-171,
  D-172) and `ADJ_FALLBACK_FACTORS`, and the 1.00 / 0.85 weights in
  `independent_amount`), because an independent check must not read the engine's
  source. The category table in `workbook/calc_sheets.py` now takes the Table 1
  percentages and the $75bn / $50bn thresholds from the same `config.py` constants
  (read from `regulatory_parameters.csv`); only its D-45 internal 100% row stays a
  literal, as in `lcr.py` and `nsfr.py`. Collateral-class groupings (for example the "Other" set in `rules.py` and the
  E-5 to E-10 set in `nsfr.py`) are FR 2052a classifications, not rates, and stay in
  code with their cites.
- `docs/decisions.md` D-58 described STWF item 1.d as brokered sweep deposits, while
  `stwf.py`, `stwf_mapping.csv` (STWF-09) and spec 03 §13 describe it as firm short
  positions involving Level 2B or non-HQLA. Corrected in D-58 on both branches that were
  later combined (D-129 on the workbook branch; register Q-011, D-153 on the counsel
  branch); the merged entry keeps the workbook branch's wording.
- `validation/sensitivity.py` cited "D-95" for the sensitivity conventions; the
  conventions are D-96 (D-95 is lineage). The docstring now says so.
- The comment on `synth.FX_RATES_USD` says the rates are used for rough ratio checks
  only; Decision D-41 says every engine uses them.
