# liquidity-ews

A liquidity early-warning engine that runs on **synthetic** FR 2052a data. The firm ("Lakeshore Example Bancorp", a fictional Category III U.S. BHC with about $300bn of assets), its counterparties and every balance are invented.

This repository is **step 2**, the data foundation. It contains:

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

Out of scope here:
- **Step 3:** LCR/NSFR assembly (caps, add-on, unwind, derivatives netting) and forecasts.
- **Step 4:** indicator scoring and the Excel workbook.

## Quick start

```bash
pip install -e '.[dev]'            # or run with PYTHONPATH=src, see the note below
python -m liquidity_ews generate --overwrite      # 250 business days -> data/ (about 35 s, 76 MB)
python -m liquidity_ews validate --all           # schema checks on every snapshot + manifest hash check
python -m liquidity_ews coverage                 # latest date: LCR/NSFR/STWF coverage, overlaps, rough ratios
python -m pytest                                 # about 70 tests, about 35 s (uses a 40-day history)
```

Options:
- `generate`: `--seed`, `--days`, `--severity` (0 to 3), `--no-stress`, `--stress-days`, `--out`, `--overwrite`.
- `validate`: `--date`, `--all`, `--out findings.csv`.
- `coverage`: `--date`, `--all-dates`, `--framework LCR|NSFR|STWF|all`, `--detail` (one row per unmatched record), `--out-dir` (writes `coverage.csv`, `overlaps.csv`, `rough_ratios.csv`).

Exit codes:
- `0`: success.
- `1`: validation errors or integrity problems.
- `2`: configuration or usage error.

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
