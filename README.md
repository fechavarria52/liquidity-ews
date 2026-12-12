# liquidity-ews

A liquidity early-warning engine that runs on **synthetic** FR 2052a data. The firm ("Lakeshore Example Bancorp", a fictional Category III U.S. BHC with about $300bn of assets), its counterparties and every balance are invented.

This repository contains **step 2** (the data foundation) and **step 3** (the regulatory ratios, the liquidity forecast, the Reg YY internal liquidity stress test and the control layer). Step 2 modules:

| Module | Purpose |
|---|---|
| `reference_data` | The ten spec CSVs, shipped as package data (`src/liquidity_ews/reference/`, loaded with `importlib.resources`) and checked against their expected row counts (147 products, 91 collateral classes, 76 buckets, 19 counterparty types, 212 / 121 / 125 LCR / NSFR / STWF rules, 25 indicators). |
| `vocab` | One canonical spelling for every enumerated value (products, sub-products, counterparty types, collateral classes, buckets, flags), plus the alias map. See `docs/decisions.md` D-01 to D-09. |
| `buckets` | Maturity-bucket helpers: day range, `is_le30`, ordering, `bucket_for_days`, NSFR/STWF token sets, Appendix IV-b tailoring. |
| `schema` | Table schemas and `validate(table, df, config) -> list[Finding]`. It checks columns, mandatory fields, allowed values, II-a sub-products, II-b counterparties, II-c collateral, II-d forward-start exclusions, IV-b tailoring, internal-counterparty consistency, encumbrance, S.B.5 sign and aggregation. |
| `config` | `FirmConfig` from `config/firm.yaml`, with the derived OAP (12 CFR 249.30), RSF adjustment (249.105), applicability, LCR calculation frequency, FR 2052a reporting frequency and bucket-tailoring group. |
| `synth`, `storage` | A deterministic, seeded position-book generator: 250 business days, all 13 tables plus Comments, and an optional stress episode. It writes `data/snapshots/<date>/<table>.csv` and `data/manifest.json` with SHA-256 hashes. |
| `rules` | Parser and evaluator for the LCR (App VI dialect) and NSFR/STWF (App VIII/VII dialect) mapping rules. It returns per-rule matched record ids, amounts and weighted amounts, and provides `coverage_report` and `overlap_report`. |
| `diagnostics` | Rough uncapped LCR/NSFR, for calibration only. Step 3 builds the regulatory ratios. |

Step 3 modules (method: `docs/methodology.md`; judgment calls D-41..D-78 in `docs/decisions.md`):

| Module | Purpose |
|---|---|
| `lcr` | 12 CFR 249 subparts B–D: Level 1/2A/2B (reserve requirement deducted), unadjusted and adjusted excess HQLA (40% / 15% caps, §249.21(f) unwind), outflows and inflows by rule and category, 75% inflow cap, maturity mismatch add-on (§249.30(b)), OAP (§249.30(c)), "not subject" firms, routing of under-collateralised secured transactions. Every line carries rule id and CFR cite. |
| `nsfr` | Subpart K: ASF/RSF by factor, encumbrance, off-balance-sheet, §249.107 derivatives, RSF adjustment (§249.105), with switches (`NsfrOptions`) where Appendix VIII departs from the rule text (rule text is the default). |
| `stwf` | Daily wSTWF (FR Y-15 Schedule G / §217.406 weights). |
| `common` | Findings, FX conversion, intragroup exclusion, counterparty groups. |
| `reference/supplementary_rules.csv` | An explicit, cited treatment for every record that matches no Fed mapping rule (mostly "informational, not an LCR/NSFR item"). Zero unexplained records on all generated dates. |
| `history` | All dates (parallel) -> tidy time series. |
| `forecast.ladder` | Contractual maturity ladder, day 0..90 (up to 365), discrete and cumulative, O/N / 7d / 30d / 90d, flagged spreading of range buckets; behavioural adjustment kept as a separate, labelled component. |
| `forecast.assumptions` | Versioned behavioural assumptions table (`config/assumptions/`, BAU and REG_STRESS) and settings (`config/forecast.yaml`). |
| `forecast.projection` | Roll-forward projection re-using the LCR/NSFR engines: daily LCR (30 / 90 days), weekly NSFR, min, day of min, first day below target / 100%, survival day. |
| `forecast.baseline`, `forecast.backtest` | Deposit baseline per segment (same-weekday median + EWMA drift, empirical 5–95% bands, 2-day flag) and its backtest (vintages, t+1/5/20/30, MAPE, bias, coverage, Kupiec). |

Step 3 extension: internal liquidity stress test (ILST), controls and independent challenge (method: `docs/methodology.md` §7–§11; judgment calls D-80..D-97; standards mapping: `docs/control_matrix.md`):

| Module | Purpose |
|---|---|
| `ilst` | Reg YY ILST (12 CFR 252.35 for a BHC, 252.157 for an IHC, chosen by `entity_type`). It uses YAML scenario configs validated against a schema, versioned and hashed (`config/ilst/`), across Idiosyncratic, Market-Wide and Combined scenarios and the overnight, 30-day, 90-day and 1-year horizons. Contractual flows stay separate from the pluggable behavioural modules: deposit decay, wholesale rollover failure, inflow rollover, facility drawdown, and downgrade triggers by notch. HQLA monetisation uses haircuts and daily caps by asset class. Outputs: a daily cumulative waterfall, the survival horizon, the Reg YY buffer (need, buffer, binding scenario, surplus), a reverse-stress solver, and management actions reported PRE and POST, never blended. |
| `controls.reconciliation` | Publication gate. It re-aggregates the LCR and NSFR independently in Decimal from the raw CSVs at record, rule, category and total level, and checks counts, completeness and ladder totals. Any variance above $0.01 fails, and `ratios` then exits with code 3 unless an approved override exists. |
| `controls.audit`, `controls.governance` | Append-only, SHA-256 hash-chained audit log with `verify_chain()`. It records engine runs, assumption and config changes (with diffs), overrides (maker-checker, expiry, governed value beside the computed one), threshold breaches, reconciliations, publications and validations. The record schema follows spec B.3.5, ready for step-4 sign-off. |
| `controls.lineage` | `trace`: traces a reported number back to its rule ids, snapshot record ids and file hashes. |
| `validation` | Independent (2LoD) challenge: sensitivities, benchmark and challenger checks, outcomes analysis, stability checks, and limitations taken from decisions.md. It produces the Model Validation Summary Report (Markdown, CSV and JSON). |

> **All ILST shock parameters, haircuts, daily caps, management-action capacities and thresholds (including the internal LCR/NSFR targets) are illustrative. They need calibration and approval by the firm before any use.**

Out of scope here: **step 4** (indicator scoring, reviewer sign-off and the Excel workbook).

## Quick start

```bash
pip install -e '.[dev]'            # or run with PYTHONPATH=src, see the note below
python -m liquidity_ews generate --overwrite      # 250 business days -> data/ (about 35 s, 76 MB)
python -m liquidity_ews validate --all           # schema checks on every snapshot + manifest hash check
python -m liquidity_ews coverage                 # latest date: LCR/NSFR/STWF coverage, overlaps, rough ratios
python -m liquidity_ews ratios                   # latest date: itemised LCR / NSFR / wSTWF (about 1 s)
python -m liquidity_ews ratios --all             # all 250 dates -> data/results/ratios_timeseries.csv (about 1 min, 4 cores)
python -m liquidity_ews forecast                 # ladder, BAU + REG_STRESS projection (90 days), deposit baseline (about 45 s)
python -m liquidity_ews backtest                 # baseline backtest over the history (about 7 s)
python -m liquidity_ews reconcile --all         # independent reconciliation of all 250 dates (about 90 s)
python -m liquidity_ews ilst --reverse-stress    # ILST, 3 scenarios x PRE/POST, buffer, reverse stress (about 17 s)
python -m liquidity_ews trace --metric lcr.outflows --out trace.csv   # lineage of a reported number
python -m liquidity_ews validate-model           # Model Validation Summary Report -> data/reports/validation/<date>/ (about 60 s)
python -m liquidity_ews audit verify             # verify the audit hash chain
python -m pytest                                 # 203 tests, about 2.5 min
```

Options:
- `generate`: `--seed`, `--days`, `--severity` (0 to 3), `--no-stress`, `--stress-days`, `--out`, `--overwrite`.
- `validate`: `--date`, `--all`, `--out findings.csv`.
- `coverage`: `--date`, `--all-dates`, `--framework LCR|NSFR|STWF|all`, `--detail` (one row per unmatched record), `--out-dir` (writes `coverage.csv`, `overlaps.csv`, `rough_ratios.csv`).
- `ratios`: `--date` or `--all`, `--workers`, `--out-dir` (default `data/results/`). One date writes `<date>/lcr_*.csv`, `nsfr_*.csv`, `stwf_*.csv` (summary, HQLA, lines with rule id and cite, categories, add-on table, findings, coverage); `--all` writes `ratios_timeseries.csv`, `ratios_long.csv`, `lcr_categories.csv` (outflow/inflow categories per date) and `findings.csv`.
- `forecast`: `--date`, `--scenario`, `--horizon` (projection days), `--ladder-horizon` (1..365), `--workers`, `--settings`, `--out-dir`. Writes `forecast/<date>/` (ladders contractual and per scenario, projection paths and summary, baseline, assumptions used).
- `backtest`: `--settings`, `--out-dir`. Writes `backtest/` (`forecast_vintages.csv`, `backtest_metrics.csv`, `baseline_monitor.csv`, `baseline_params.csv`).
- `ratios` also runs the reconciliation. It writes `reconciliation_checks.csv`, `reconciliation_summary.json` and `publication_status.json`, and writes the ratio files only when publication is allowed.
- `ilst`: `--date`, `--scenario` (repeatable), `--horizon overnight|30-day|90-day|1-year`, `--actions pre|post|both`, `--reverse-stress`, `--target-days`, `--ilst-settings`, `--out-dir` (default `data/results/ilst/<date>/`).
- `reconcile`: `--date` or `--all`, `--detail` (keep passing record-level checks), `--workers`, `--out-dir`.
- `trace`: `--date`, `--metric` (`lcr.hqla`, `lcr.outflows`, `lcr.inflows`, `lcr.line:<id>`, `lcr.paragraph:<cite>`, `nsfr.asf`, `nsfr.rsf`, `nsfr.rule:<id>`, `nsfr.derivatives`, `ilst:<SCENARIO>[:<module>[:<days>]]`), `--raw`, `--out`.
- `validate-model`: `--date`, `--stability-step`, `--validator`, `--out-dir`.
- `audit verify` / `audit show [--last N] [--event-type T] [--json]`; `override add|revoke|list` (maker-checker: `--approver` must differ from `--actor`).
- all: `--config` (firm YAML), `--data` (data directory), `--audit-dir` (default `<data>/audit/`), `--actor`, `--reason` (recorded with configuration or assumption changes).

Exit codes:
- `0`: success.
- `1`: validation errors or integrity problems.
- `2`: configuration or usage error.
- `3`: control failure. Publication is blocked by a failed reconciliation with no approved override.

Note: in some Debian-packaged Python environments, building the package with the system setuptools fails (`install_layout` error). If that happens, run with `PYTHONPATH=src python -m liquidity_ews ...`. Tests set `pythonpath = src` themselves.

## Data layout

```
data/
  manifest.json                    # seed, firm summary, stress window, products generated / not generated,
                                   # treasury actions in stress, per-date record counts and SHA-256 hashes
  snapshots/2026-12-10/I.A.csv ... S.FX.csv, Comments.csv
```

How the files are written:
- Columns follow `schema.table_columns(table)`. Field names are snake_case versions of the FR 2052a field names (`Maturity Amount` becomes `maturity_amount`).
- NULL is an empty cell. Amounts are in USD millions, or native-currency millions where Currency is not USD.
- `record_id` and `counterparty_id` are **synthetic extensions, not FR 2052a fields**. `schema.to_fr2052a_shape` removes them.

`storage.read_snapshot(dir, date)` returns typed DataFrames. `storage.verify(dir)` re-hashes everything listed in the manifest.

## The synthetic bank

These are business-as-usual levels and depend on the seed.

- **Size.** About $320bn of assets: about $223bn of loans, $85bn of securities and cash (of which $75bn is HQLA and about $16bn is reserves), and $91bn of undrawn commitments.
- **Funding.** About $205bn of deposits, of which about $84bn is FDIC-insured retail and small-business (including brokered). FHLB advances are about $45bn. There is long-term debt and capital of $26bn.
- **Regulatory parameters.** Category III, average wSTWF of $60bn, so the outflow adjustment percentage and RSF adjustment percentage are both 85% and the FR 2052a filing is monthly at T+2.
- **Rough ratios.** Over the 225 business-as-usual days of the default run, the rough LCR ranges 107–123% (mean 116%) and the rough NSFR 111–114%. The LCR has day-to-day noise from month-end corporate flows and ≤ 30-day maturities.
- **Stress.** The last 25 business days at severity 1 bring:
  - uninsured and wholesale deposit run-off;
  - lower rollover and shorter tenor of wholesale funding;
  - commitment draws;
  - higher derivative collateral calls and VM;
  - asset-price declines;
  - a treasury response that sells HQLA and borrows (FHLB, discount window, agency-MBS repo, which encumbers collateral).
  
  At severity 1 the rough LCR falls to about 100% and the NSFR to about 103% on the as-of date, with reserves down from $16bn to $9bn. Severity 2 gives roughly 93% / 98%.

Products not generated, with the reasons, are in `synth.NOT_GENERATED` and in the manifest: O.W.5, O.W.13, S.L.6, S.L.10 and S.I.6. O.S.6 appears only in stress.

## Documentation

- `docs/spec/`: the design spec (FR 2052a schema, LCR rules, NSFR/STWF rules, Reg YY EWS design).
- `docs/decisions.md`: every choice made where the spec leaves a point open.
- `docs/methodology.md`: plain-language, cited description of the LCR, NSFR, wSTWF and forecast methods, with the as-of figures.
- `docs/control_matrix.md` / `.csv`: BCBS 239 and SR 26-2 (with SR 11-7 correspondence) mapped to controls, tests and log events, with the gaps (the mapping is the project's interpretation).
- `docs/step3_status.md`: step-3 progress log and known issues.
