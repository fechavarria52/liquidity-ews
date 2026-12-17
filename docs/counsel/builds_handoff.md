# Handoff to the workbook and front-office session: owner's builds of 2026-12-16

Plain-English summary: branch `engine-builds-dec16` (cut from 89f2ada) builds the owner's
decisions of 2026-12-16 in the engine (`docs/counsel/builds_status.md`, Decisions D-170 to
D-174). The files this note is about are owned by the other session and were not edited here:
`src/liquidity_ews/workbook/`, `tests/test_workbook.py`, `tests/test_traceability.py`,
`src/liquidity_ews/synth.py`, `sources.py`, `source_codes.py`, `README.md`,
`docs/workbook_guide.md`. This note says what the engine now expects from them and what they
need to change so the workbook keeps reconciling. The bank and its data are synthetic.

## 1. Front-office columns the NSFR engine expects (D-171, D-172)

Read by `src/liquidity_ews/nsfr_flags.py` through the D-160 route
(`ilst.concentration.rebuilt_front_office(as_of, data_dir)`, which rebuilds
`source_codes.FrontOffice` and checks the I.A hash against the manifest). The engine works
unchanged when the columns appear; until then it uses the fallbacks below.

| Column (exact name) | Table | Values | Meaning | When absent |
|---|---|---|---|---|
| `identified_retail_payee` | `FrontOffice.rows` (one row per source row; set it at least on the source rows of O.D.15 records) | `Y` or `N` (read case-blind, spaces trimmed; blank, NaN or any other text reads as not identified) | `Y`: the payee or purchaser of the "other accounts" balance (official check, money order, merchant credit, lock box) is an identified retail customer (register Q-039 (i)) | the whole retail O.D.15 balance takes 50% ASF, warning `OD15_PAYEE_NOT_IDENTIFIED` |
| `one_to_four_family` | `FrontOffice.collateral` (collateral master), reached from each source row by `collateral_id` | `Y` or `N` (same reading; blank is "no flag") | `Y`: the residential property (class P-1) is one-to-four family (12 CFR 249.3 "retail mortgage"); `N`: multifamily (5 units or more, register Q-047 (i)) | today's treatment kept, finding `ONE_TO_FOUR_FAMILY_NOT_TESTED` ("NOT TESTED: no one-to-four-family flag") |

Requirements on the data:

- `FrontOffice.rows` must keep `record_id` and `maturity_amount` (the split uses the absolute
  Maturity Amount of each source row; if all amounts of a record are zero it splits by row count).
- `collateral_id` must be unique in `FrontOffice.collateral` (it is used as a lookup key).
- A record whose source rows disagree is split by amount; nothing is guessed.
- The columns must be added in the front-office layer only, so the stored FR 2052a snapshots and
  the manifest hash are not remade (owner item 4b).

## 2. Config rows for the buffer concentration limits (D-170)

`config/limits.yaml` is now version `LIM-2026.12-v2`. In `buffer_concentration`:

- New keys: `home_region: "North America"` and `home_currency: "USD"` (spelled as the securities
  master spells them).
- New key on a limit: `scope` (`home`, `outside_home`, or absent = every group against one limit,
  the D-159 behavior). Only region and currency limits may carry a scope.
- BCL-03 label "Buffer concentration in the home region", `scope: home`, 0.25.
- BCL-04 label "Buffer concentration in the home currency", `scope: home`, 0.25.
- BCL-05 "Buffer concentration by region outside the home market", dimension region,
  `scope: outside_home`, value 0.10, owner "Felix Echavarria", approval_date "2026-12-16",
  escalation blank, citation in the file.
- BCL-06 "Buffer concentration by currency other than the home currency", dimension currency,
  same settings.

Workbook Config tab, section B (`calc_sheets._config_buffer_concentration`): the limit loop
already writes every limit, so BCL-05 and BCL-06 appear; suggested changes:

- add a "Scope" column and two rows for `home_region` and `home_currency` beside the treatment;
- the docstring says "BCL-01 to BCL-04": now BCL-01 to BCL-06;
- `BCL_EXCLUSION_NOTE` (calc_sheets.py line 270) says "across the four dimensions": the
  exclusion is now the largest excess across all limits that cover the holding (issuer group,
  sector, home or outside-home region, home or outside-home currency), still once per holding;
- the statuses table reads `ilst_buffer_concentration`, which now has one row per limit: for
  BCL-05 / BCL-06 with nothing held, one row with group "(none outside North America)" or
  "(none outside USD)", value 0, status WITHIN LIMIT; the lookup by `limit_id` works as is;
- the stored `data/results/ilst/...` tables predate D-170, so the workbook built from them
  shows no BCL-05 / BCL-06 rows until the ILST results are refreshed.

## 3. New result columns and line ids

- `nsfr_records` (and `NsfrResult.records`): new column `split_share` (1.0 unless a record was
  split by a flag); `amount` and `weighted_amount` of a split part are already multiplied by it.
- New NSFR line ids: `SUPP-NSFR-001*UNID` (retail O.D.15 not identified, factor
  `nsfr_od15_unidentified_payee_asf` = 0.50, `reference/regulatory_parameters.csv`, cite
  §249.104(d)(1)); `NSFR-072*MF-073`, `NSFR-077*MF-073` (65%, the factor of App VIII row
  NSFR-073) and `NSFR-072*MF-078`, `NSFR-077*MF-078` (85%, the factor of NSFR-078), chosen by
  Risk Weight against `nsfr_multifamily_risk_weight_cutoff` = 0.20.
- New findings: `OD15_PAYEE_NOT_IDENTIFIED`, `OD15_PAYEE_SPLIT`, `OD15_ALL_RETAIL`,
  `ONE_TO_FOUR_FAMILY_NOT_TESTED`, `MULTIFAMILY_RETAIL_LOANS`.
- New NSFR option: `NsfrOptions.od15_unidentified_payee_is_wholesale` (default True; False
  restores 90% for all retail O.D.15). It is in `APPENDIX_VIII_SWITCHES`.
- Issues log: new rows ISS-11 (excess cash variation margin, owner Controller) and ISS-12
  (CB-1-Q); model inventory: validator column now "Model Risk Management (second line)" for
  every model (D-174). The Issues and Model_Inventory tabs read the CSVs, so they pick this up;
  the `SIGN_OFF_BANNER` text in `report_sheets.py` (line 864) says "every owner, validator and
  target date is a placeholder", which is no longer true of the validator role (people are still
  not named), and the Model_Inventory note (line 1071) says "Owners, validators and dates are
  placeholders". `README.md` and `docs/workbook_guide.md` do not name the validator role (checked); no change needed there for D-174.

## 4. Workbook formulas that must change for the workbook NSFR to keep reconciling

The O.D.15 rule changes the engine NSFR now, on this branch, with the columns absent: on
2026-12-10 the one retail O.D.15 record (547.77 USD mn) moves from `SUPP-NSFR-001` (90%) to
`SUPP-NSFR-001*UNID` (50%): ASF 168,079.47 to 167,860.37, NSFR 102.19% to 102.06%.

1. `workbook/inputs.py` line 343 (`collect`) and `workbook/whatif.py` line 68
   (`engine_ratios`) call `nsfr.compute_nsfr(snap, f, ev, as_of=as_of)` without
   `front_office`. Today that gives the same 50% as the engine history (columns absent). Once the
   columns exist, pass `front_office=nsfr_flags.load(data, as_of)` (inputs.py) and
   `front_office=nsfr_flags.load(data_dir or ROOT / "data", as_of)` (whatif.py), or the
   workbook will keep 50% where the engine gives 90%. The forecast projection
   (`forecast/projection.py` line 423) and the validation sensitivities
   (`validation/sensitivity.py` line 303) also use the fallback; they are engine files and can be
   changed on this side when the columns arrive.
2. Rules tab keys: `_nsfr_key("SUPP-NSFR-001*UNID")` returns `SUPP-NSFR-001*UNID`, which is not a
   Rules key, so `_resolve_keys` (inputs.py line 196) adds an engine-resolved row
   `SUPP-NSFR-001*UNID@0.5` (source ENGINE) and the factor ties. That is enough for the totals,
   but the row's description and note ("jurisdiction rate") are misleading; better: add Rules
   rows for `SUPP-NSFR-001*UNID` (from `regulatory_parameters.csv`) and for the four `*MF-07x`
   keys (from App VIII rows NSFR-073 / NSFR-078), as `build_rule_rows` already does for `*RT`
   (inputs.py line 176), and teach `_nsfr_key` to keep these suffixes.
3. NSFR_Data amount column Q (`calc_sheets.sheet_nsfr_data`, the `_linked_amount` call at
   line 1087): the formula sums the record's FR2052a cells, but a split part's engine amount is
   that sum times `split_share`. For split rows the formula must be `=(<sum>)*<split_share>`,
   with `split_share` pasted as an engine (purple) column; otherwise column W shows FAIL and the
   ASF / RSF SUMIFS double-count the record. On this branch no record is split (share 1.0 on
   every row), so this bites only when the columns arrive with mixed flags.
4. NSFR tab section 5 (detail by rule line) lists lines from `nsfr.lines`: the new `*UNID`
   line appears there with its own SUMIFS and reconciles; no formula change needed.

## 5. Tests in protected files that may need new expected values

- `tests/test_workbook.py`: the shipped-data tests read `data/results`, which predates this
  branch; any test that compares the built workbook with stored results (ratio history, NSFR)
  or with the ILST buffer concentration rows will differ until the results are refreshed.
  `test_live_formula_proof` shocks the largest RSF line, not the O.D.15 ASF line, so it should
  still pass. The test results of this branch are in `docs/counsel/builds_status.md`.
- `tests/test_traceability.py`: builds from a short generated history through `collect`, which
  calls the engine, so the O.D.15 move is on both sides; expected to pass. Any test that asserts
  every NSFR rate key is an APPENDIX key would now see `SUPP-NSFR-001*UNID@0.5` (ENGINE).
- When the front-office columns arrive: tests with mixed flags should check the NSFR_Data split
  formula of item 4.3.
