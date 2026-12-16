# Merge status: counsel-owner-items + EUC workbook branch

Plain-English summary: notes kept while combining branch `counsel-owner-items` (head
2704e7a) with the EUC workbook branch `origin/claude/project-thread-a4hkpo` (head
54e27f3) on branch `combined-counsel-euc`. Updated after each step.

## Step 1: merge (done)

`git merge --no-ff origin/claude/project-thread-a4hkpo`. Four conflicts, resolved:

| File | Resolution |
|---|---|
| `docs/decisions.md` | Both sides kept, in number order: EUC D-128 to D-130 follow D-127 in the Step 4 section, then the counsel sections D-140 to D-159 (gap D-131 to D-139). D-58 was corrected on both sides; the merged entry keeps the EUC wording (fuller) and adds that the same correction is recorded under register Q-011 (D-153). |
| `docs/interim_controls.csv` | EUC IC-01 row (comma fix "sign-off: both to be recorded (D-129)") plus our IC-02 row. Parses with 10 columns on all 3 rows. |
| `docs/reading_the_code.md` section 6 | Our text (parameters moved to `reference/regulatory_parameters.csv`) kept, since the EUC text described the state before the move; the D-58 note now names both corrections. |
| `src/liquidity_ews/config.py` | Our logic (Table 1 percentages from `regulatory_parameters.csv`) with the EUC comments ("Row 4", "Category IV below $50bn ..."). Diff against `counsel-owner-items` is comment lines only. |

## Step 2: consistency after the merge (done)

- MRI leftovers: `controls/registers.py` legacy aliases `MRI_ID, MRI_TITLE, MRI_TEXT`
  removed (nothing reads them now). `workbook/report_sheets.py` read
  `registers.FND_ID / FND_TITLE / FND_TEXT` with a fallback to the `MRI_` names; the
  `FND_` names never existed (the registers use `FINDING_ID / FINDING_TITLE /
  FINDING_TEXT`), so the workbook was printing through the alias. It now reads the
  `FINDING_` names directly. `docs/decisions.md` D-108 said "named FND-01 until
  Decision D-155" (a slip of the counsel rename); now "renamed by Decision D-155".
  "MRI" is still written, on purpose, only where the rename itself is described: the
  D-155 title, the comment above `FINDING_ID` in `registers.py`, the negative test
  assertions in `tests/test_band_governance.py`, `docs/counsel/changes_status.md` and
  section 4 of `docs/counsel/config_tab_handoff.md`, plus the issued counsel register
  and the audit records (not edited).
- Validation file name: `workbook/inputs.py` read `validation_mri.csv`; it now reads
  `validation_internal_findings.csv` (the name `validation/report.py` writes). No sheet
  read that table, so no tab changes.

### Workbook files touched and why

| File | Change | Why |
|---|---|---|
| `src/liquidity_ews/workbook/report_sheets.py` | `FINDING_*` read from `registers.FINDING_*` directly; ref key `issues_mri` renamed `issues_finding`; ILST buffer header "Buffer, governing (lower of discounted value and 30-day monetisable; engine)"; ILST tab note and buffer section title name the governing figure (D-141) and the need measure (D-140) | MRI leftovers (config_tab_handoff section 4); workbook_handoff Q-055 / Q-057 text fixes |
| `src/liquidity_ews/workbook/inputs.py` | `validation_mri.csv` read replaced by `validation_internal_findings.csv` | the validation report's new file name (D-155) |
| `src/liquidity_ews/workbook/calc_sheets.py` | `CATEGORY_TABLE` percentages and the $75bn / $50bn thresholds in the Config lookup formula now come from the `config.py` constants (read from `reference/regulatory_parameters.csv`); NSFR_Data note adds "unroutable adjustments take the conservative fallback of D-148" | CLAUDE.md rule 3 (contained change, same values); workbook_handoff Q-007 text fix |

Not done (for the EUC author, not small text fixes): Config sheet inputs for limits,
buffer concentration and the baseline use limit (config_tab_handoff sections 1 to 3);
the Q-014 reserve-deduction flag row; new columns for `buffer_discounted_value` /
`buffer_monetisable_30d` with `=MIN(...)`, `breach_type`, `cfp_trigger`,
`override_note`; a separate FND-02 banner on the Issues tab.

## Step 3: buffer concentration on the securities master (D-160, done)

`ilst/concentration.py` now takes issuer group, sector, region and currency from the
front-office securities master of the date by default (record -> source rows ->
collateral item -> security; split by source-row market value; unlinked part reported
as its own NOT TESTED row). The data folder reaches it through `IlstInputs.data_dir`.
The override files of D-159 still win when set. Control: the rebuilt I.A table must
have the manifest's hash. No `data/` file is written. Result on 2026-12-10 with the
shipped (blank) limits: every row `PLACEHOLDER: not approved`, 0.0 not linked, 0.0
excluded, buffer and surplus unchanged (COMBINED surplus 3,995.0).

| Scenario | Discounted buffer | Issuer group (top) | Sector (top) | Region (top) | Currency (top) |
|---|---|---|---|---|---|
| IDIOSYNCRATIC | 52,471.4 | Synthetic group I-1 5.27% | Corporate 5.27% | North America 8.83% | USD 8.83% |
| MARKET_WIDE | 49,418.8 | Synthetic group I-1 4.30% | Corporate 4.30% | North America 7.73% | USD 7.73% |
| COMBINED | 49,418.8 | Synthetic group I-1 4.30% | Corporate 4.30% | North America 7.73% | USD 7.73% |

Tests: `tests/test_concentration.py` (+5), `tests/test_validation.py` and
`tests/test_daily.py` expectations moved from NOT TESTED to tested / PLACEHOLDER.

## Step 4: checks that the merge did not move the numbers (done)

Method: `data/` was never written. Its snapshots, manifest and audit log were copied to
two scratch folders, `/tmp/dbase` and `/tmp/dmerged`. The same pipeline ran on each,
`counsel-owner-items` (2704e7a, a detached worktree) on one and this branch on the
other: `ratios --all`, `ilst --date 2026-12-10 --reverse-stress`, `forecast`,
`backtest`, `ews --all`, `explain`, `validate-model`. Then the outputs were compared
file by file.

- Ratio series, all 250 dates: `ratios_timeseries.csv`, `ratios_long.csv`,
  `lcr_categories.csv`, `findings.csv` and the reconciliation summary are byte-identical.
  2026-12-10: LCR 1.005876, NSFR 1.021889, wSTWF 62,633.349.
- ILST 2026-12-10: `ilst_buffer`, `ilst_headline`, `ilst_daily`, `ilst_reverse_stress`,
  `ilst_waterfall` and the other outputs are byte-identical. COMBINED surplus 3,994.98.
  Only `ilst_buffer_concentration` and `ilst_findings` differ (the D-160 change), plus
  the folder paths in `ilst_config` (same hashes).
- EWS over 250 dates: status, overall, metrics, attribution, timeline and thresholds are
  byte-identical (`ews_run.json` differs only in run id and folder path). Forecast is
  identical. Backtest vintages differ only in `code_version`.
- Validation report: differs only in F-BUFFER-CONC (D-160), the limitations table and
  F-LIMITS count (the EUC limitations parser, D-129) and the IC-01 comma fix.
- `reconcile --all` (merged, on `/tmp/dmerged`): 250 pass, 0 fail, 2,327,840 checks,
  max variance $0.000057.
- Workbook 2026-12-10 built from `/tmp/dmerged` to `/tmp/wb/merged_2026-12-10.xlsx`
  (34 tabs). LibreOffice reported 0 error cells, LCR and NSFR equal to the engine, and
  Reconciliation PASS (870 checks, 0 failed, largest difference 5.8E-11). The stored
  `data/workbook/` file was not overwritten.
- `audit verify`: `data/audit` OK (908 records, unchanged). The scratch logs are also OK.

## Step 5: US English (done, commit "US English spelling in the files added or changed by the counsel work")

Scope: the files in `git diff --name-only b6626aa..counsel-owner-items`, except the
issued counsel register (`docs/counsel/liquidity_counsel_register.md` / `.csv`).
Changed: comments, docstrings, string literals that are sentences (they contain a
space), markdown outside code spans, YAML comments, the EWI-18.A3 rule text and the CSV
free text. `docs/issues_log.csv`, `docs/model_inventory.csv` and
`docs/interim_controls.csv` were rewritten with `registers.write_csvs`, so they still
equal the generator byte for byte. Every changed literal was searched for in files
outside the scope. The only match a test uses was the AI scope caveat in `README.md`
line 58, which `tests/test_band_governance.py` checks word for word, so that line
changed too.

Left unchanged on purpose: these are identifiers, file names, config keys, column
names or values that code compares. The EUC author does the project-wide rename later.
- columns `utilisation` (limits, buffer concentration) and `parameterisation` (band
  comparison, evidence CSVs); `catalogue()` in `ews/status.py`;
- `FAVOURABLE = "favourable"` in `validation/sensitivity.py` (a value written to outputs
  and compared in code); the ladder component values `behavioural` and `monetisation` in
  `cli.py`;
- config keys and values `hqla_monetisation`, `monetisable_30d`,
  `buffer_monetisable_30d`, `lower_of_discounted_and_monetisable_30d`,
  `band_parameterisation_version`; finding codes `BUFFER_GOVERNED_BY_MONETISATION`,
  `BUFFER_NOT_MONETISABLE_30D`, `MONETISATION_LIMIT`; file names
  `behavioural_assumptions.csv`, `ilst_monetisation.csv`;
- test inputs `colour` in `tests/test_config.py` and `tests/test_ilst.py` (a deliberately
  unknown key);
- files outside the scope (for example the rest of `README.md`,
  `docs/workbook_guide.md`, the workbook modules) and `docs/evidence/` (it has only the
  column names above).

## Step 6: full test suite (done)

`PYTHONPATH=src python -m pytest -q` ran once on the final code, workbook tests
included: 356 tests, 355 passed, 1 failed, 0 skipped, 21 min 27 s. The failure was
`tests/test_band_governance.py::test_ai_caveat_finding_and_interim_control_text_present_in_docs`:
README did not repeat the converted caveat. After the README fix, that file passed
(8 of 8). The ratios and the ILST were then re-run for 2026-12-10 on the final code:
LCR 1.0059, NSFR 1.0219, wSTWF 62,633.3, COMBINED surplus 3,995.0.
