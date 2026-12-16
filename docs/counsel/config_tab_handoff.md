# Config sheet handoff: user-entered fields, MRI leftovers, securities master columns, EWI-14 proposal

For the branch that builds the workbook (`origin/claude/project-thread-a4hkpo`, the EUC
branch). This branch (`counsel-owner-items`) owns the engine side of the counsel items
Q-001, Q-058, Q-064 and Q-067 (Decisions D-155 to D-159). It does not edit
`src/liquidity_ews/workbook/`, `tests/test_workbook.py`, `synth.py`, `README.md` or
`docs/workbook_guide.md`; everything below is for the EUC branch to do after the
branches are combined.

The engine is the system of record (CLAUDE.md rule 1). The Config sheet is where users
enter the fields below; the workbook must write them back to the YAML keys named here
(or show the YAML values), and the engine reads only the YAML. The engine never fills a
blank field.

## 1. 252.34(g) liquidity risk limits (`config/limits.yaml`, Decision D-157)

One row per limit. The engine-owned columns are shown read-only; the user-entered ones
are editable.

| Config sheet column | YAML key (`limits[i].`) | Who sets it | Allowed values | Shown when blank |
|---|---|---|---|---|
| Limit id | `id` | engine (read-only) | LIM-01 to LIM-08 | never blank |
| Label | `label` | engine (read-only) | text | never blank |
| 252.34(g)(2) dimension | `dimension` | engine (read-only) | text | never blank |
| Metric | `metric`, `metric_definition` | engine (read-only) | `EWI-nn|metric` | never blank |
| Direction | `direction` | engine (read-only) | `max` (ceiling) or `min` (floor) | never blank |
| Unit | `unit` | engine (read-only) | `share` (decimal, 0.25 = 25%) or `usd_mn` (USD millions) | never blank |
| **Value** | `value` | **user** | a number in the unit; blank allowed | `PLACEHOLDER: not approved` (status column) and an empty limit cell; never 0, never a default |
| **Owner** | `owner` | **user** | text (a role or name) | `NOT APPROVED` in the approval state column |
| **Approval date** | `approval_date` | **user** | ISO date `YYYY-MM-DD`; anything else is refused by `limits.check_entry` | `NOT APPROVED` in the approval state column |
| **Escalation route** | `escalation` | **user** | text (who is told, who decides) | `ESCALATION ROUTE NOT SET (user-entered on the workbook Config sheet)` |
| Citation | `citation` | engine (read-only) | text | never blank |
| Monitoring indicators | `related_ewis` | engine (read-only) | list of EWI ids | never blank |

The eight limits as shipped:

| id | Label | Unit | Direction | Metric |
|---|---|---|---|---|
| LIM-01 | Funding concentration by instrument type | share | max | `EWI-15|max_instrument_type_share` |
| LIM-02 | Funding concentration by single counterparty | share | max | `EWI-15|top1_share` |
| LIM-03 | Funding concentration by counterparty type | share | max | `EWI-15|max_counterparty_type_share` |
| LIM-04 | Secured versus unsecured funding | share | max | `EWI-15|secured_share` |
| LIM-05 | Wholesale liabilities maturing within 7 days | usd_mn | max | `EWI-16|m7_usd` |
| LIM-06 | Wholesale liabilities maturing within 30 days | usd_mn | max | `EWI-16|m30_usd` |
| LIM-07 | Off-balance-sheet exposure: undrawn committed facilities | usd_mn | max | `EWI-24|undrawn` |
| LIM-08 | Other exposure: contingent derivatives collateral | usd_mn | max | `EWI-23|contingent_collateral_usd` |

Framework fields (one cell each): `framework_owner` (text) and `framework_approval_date`
(`YYYY-MM-DD`). Blank is shown as blank with the file's `approval_status` text beside it.

Engine statuses the sheet must show as they are (`limits.py`): `PLACEHOLDER: not approved`
(value blank), `WITHIN LIMIT`, `BREACH`, `NOT AVAILABLE` (metric missing for the date);
approval state `APPROVED` only when both owner and approval date are filled, else
`NOT APPROVED`. A value without owner and date is evaluated but stays `NOT APPROVED`.
Illustrative values for a demonstration: `docs/counsel/examples/limits_example.yaml`
(not limits; do not load them into the shipped file).

## 2. Buffer concentration limits (`config/limits.yaml` section `buffer_concentration`, Decision D-159)

| Config sheet field | YAML key | Who sets it | Allowed values | Shown when blank |
|---|---|---|---|---|
| Treatment of an amount above a limit | `buffer_concentration.treatment` | user (default shipped) | `exclude_excess` (default: excess taken off the buffer) or `flag_only` (reported, buffer unchanged) | never blank; a missing key means `exclude_excess` |
| Security attribute file | `buffer_concentration.security_attributes_file` | user | path, relative to the repository root or absolute | the date's front-office securities master is used (override only; D-160) |
| Holding link file | `buffer_concentration.holding_link_file` | user | path, as above | the date's front-office securities master is used (override only; D-160) |
| BCL-01 to BCL-04 limit id, label, dimension, unit, citation | `buffer_concentration.limits[i].id / label / dimension / unit / citation` | engine (read-only) | dimension `issuer_group`, `sector`, `region`, `currency`; unit `share` | never blank |
| **Value** | `buffer_concentration.limits[i].value` | **user** | decimal share of the scenario's discounted buffer (0.10 = 10%) | `PLACEHOLDER: not approved`, share still shown; never the illustrative 25% |
| **Owner** | `...limits[i].owner` | **user** | text | `NOT APPROVED` |
| **Approval date** | `...limits[i].approval_date` | **user** | `YYYY-MM-DD` | `NOT APPROVED` |
| **Escalation route** | `...limits[i].escalation` | **user** | text | `ESCALATION ROUTE NOT SET (user-entered on the workbook Config sheet)` |

Statuses per scenario, dimension and group (output `ilst_buffer_concentration`):
`NOT TESTED: no issuer data`, `PLACEHOLDER: not approved`, `WITHIN LIMIT`, `BREACH`.
`NOT TESTED` must be shown as a finding (amber or red fill), never as a pass. The 25%
asset-class `concentration_limit` in `config/ilst/settings.yaml` is a different,
illustrative test and is not one of these fields.

## 3. Deposit-baseline use limit (`config/thresholds.yaml` `settings.baseline_use_limit`, Decision D-158)

| Config sheet field | YAML key (`settings.baseline_use_limit.`) | Allowed values | Shipped default |
|---|---|---|---|
| Use limit on | `enabled` | `true` or `false` (booleans; other values are refused) | `true` |
| Cap | `cap` | `AMBER` or `RED` | `AMBER` |
| Needs a second indicator before RED | `require_corroboration_for_red` | `true` or `false` | `false` |
| Corroborating indicators | `corroborating_indicators` | list of indicator ids | `[EWI-09, EWI-10, EWI-11, EWI-12]` |
| Minimum status of the second indicator | `corroboration_min_status` | `AMBER` or `RED` | `AMBER` |
| Excluded from CFP-trigger logic while on | `exclude_from_cfp_trigger` | `true` or `false` | `true` |
| Indicators covered (read-only) | `indicators` | engine | `[EWI-09, EWI-11]` |
| Band rule metrics (read-only) | `rule_metrics` | engine | `[band_flag, band_breach_low, band_breach_extreme]` |
| Remediation date | `remediation_date` | text or `YYYY-MM-DD` | `placeholder: 2027-03-31` |

Display: when the cap changes a status the sheet shows both `status_raw` and `status`
and the flag `use_limit_applied` (each change is logged as `USE_LIMIT_APPLIED`). The use
limit is lifted only by a human decision (`baseline-use-limit decide --decision LIFT`,
logged as `MODEL_USE_DECISION`, refused unless the recalibration report says it may be
lifted); switching `enabled` to `false` on the sheet without that record should be shown
as an unapproved configuration change.

## 4. "MRI" left in files this branch may not edit (Decision D-155)

Rename to "internal finding FND-01" (the owner: "there is no such thing as an MRI, its
either a MRA or MRIA"; MRA and MRIA are examiner terms and are not used for our own issue).

| File | Line (at `c7f2a39`) | Text |
|---|---|---|
| `README.md` | 60 | "Open Material Risk Issue MRI-01: ..." |
| `README.md` | 156 | "risk issue register with the open MRI" |
| `docs/workbook_guide.md` | 58 | "The open Material Risk Issue MRI-01 (shared 1LoD / 2LoD code base)" |
| `src/liquidity_ews/workbook/report_sheets.py` | 65 | tab description "incl. the open Material Risk Issue MRI-01" |
| `src/liquidity_ews/workbook/report_sheets.py` | 850 | docstring "the open MRI" |
| `src/liquidity_ews/workbook/report_sheets.py` | 857 | hardcoded "Material Risk Issue MRI-01 is OPEN ..." |
| `src/liquidity_ews/workbook/report_sheets.py` | 859 | "OPEN MATERIAL RISK ISSUE {registers.MRI_ID}" (now prints FND-01 through the alias) |
| `src/liquidity_ews/workbook/report_sheets.py` | 861 | `registers.MRI_TEXT` |
| `src/liquidity_ews/workbook/report_sheets.py` | 864 | `issues_mri` |
| `src/liquidity_ews/workbook/report_sheets.py` | 903 | "NOT INDEPENDENT: see MRI-01." |
| `src/liquidity_ews/workbook/inputs.py` | 368 | reads `validation_mri.csv`; the validation report now writes `validation_internal_findings.csv` (key `internal_findings`), so this read finds nothing |
| `tests/test_workbook.py` | 182 | asserts `"MRI-01" in issues`; it still passes only because report_sheets.py line 857 hardcodes the old id |

Status after the two branches were combined (branch `combined-counsel-euc`, see
`docs/counsel/merge_status.md`): the EUC branch had already renamed the README, the
workbook guide, the tab descriptions and the test. The merge then pointed
`report_sheets.py` at `registers.FINDING_ID / FINDING_TITLE / FINDING_TEXT` directly
(the EUC fallback read `FND_*` names that do not exist, so it was printing through the
legacy alias), renamed the reference key `issues_mri` to `issues_finding`, pointed
`workbook/inputs.py` at `validation_internal_findings.csv` and removed the legacy
aliases. FND-02 is shown on the Issues tab as a row of the issue register; a separate
FND-02 banner beside FND-01 is left for the EUC author (new tab content).

After the rename, remove the legacy aliases `MRI_ID, MRI_TITLE, MRI_TEXT` in
`src/liquidity_ews/controls/registers.py` (kept only so the workbook keeps working until
then) and show FND-02 (reporting-entity scope, D-156) on the Issues tab beside FND-01.
The counsel register (`docs/counsel/liquidity_counsel_register.md` / `.csv`) keeps
"MRI-01" on purpose: it is an issued, audited record; a note at the top of the .md maps
it to FND-01.

## 5. Securities master columns needed for the buffer concentration tests (Decision D-159)

Status after the merge: the EUC master now has `issuer_group`, `sector`, `region` and
`currency` (D-130), and the engine reads the master directly through the source rows
and the collateral master (D-160), so no export file is needed. The table below is kept
as the record of what was asked.

What the EUC branch's securities master has (`source_codes.py`, Step 4):
`security_id, security_name, asset_type, issuer, maturity_date, rating`. The issuer is
`Synthetic issuer <collateral class>-<n>`, and there is no grouping, sector, region or
currency. The link from an FR 2052a record to a security goes source row `record_id` to
`collateral_id` (source rows) to `security_id` (collateral master), per as-of date.

Columns to add or export, so the engine can read them through
`buffer_concentration.security_attributes_file` and `holding_link_file`:

| File | Column | Status in the EUC master | Notes |
|---|---|---|---|
| attributes | `security_id` | present | unique per row |
| attributes | `issuer` | present | |
| attributes | `issuer_group` | **add** | connected issuers share one value (grouping only; blank falls back to `issuer`) |
| attributes | `sector` | **add** | business sector of the issuer |
| attributes | `region` | **add** | issuer's region |
| attributes | `currency` | **add** | currency of the security (the FR 2052a I.A record also has a currency field; using the master keeps one source) |
| link | `record_id` | present on source rows | FR 2052a I.A record id of the holding |
| link | `security_id` | via `collateral_id` to the collateral master | |
| link | `as_of_date` | **add when one file covers several dates** | FR 2052a record ids are per snapshot |
| link | `market_value` | **add when one record stands for several securities** | the record's buffer value is split pro rata; without it such a record is refused |

Open counsel item kept: CB-1-Q is treated as non-exempt pending counsel's confirmation.

## 6. EWI-14 re-tune proposal (for the threshold owner; the threshold is NOT changed)

EWI-14 is the daily wSTWF as a share of the next category threshold ($75bn). Its AMBER
rule `EWI-14.A1` is `proxy_ratio >= 0.95` (TUNED, `config/thresholds.yaml`). Since D-153
put the 180 - 270 Days bucket in FR Y-15 column C, daily wSTWF is higher (+1,243.9 mn on
2026-12-10, about 1.7 points of the $75bn), and commit `b6c040e` loosened
`tests/test_ews.py::test_stress_timeline_green_amber_red_in_order` to treat days flagged
only by EWI-14 as calm.

Evidence: the stored synthetic history in `data/` (250 dates; calm period = the 225
dates before the stress start 2026-11-04; stress window 25 dates), metric
`EWI-14|proxy_ratio` from `ews --all` on this branch (identical to the branch start).
Calm-period range 0.895 to 0.978 (median 0.934, maximum on 2026-10-30); stress window
0.830 to 0.943. wSTWF falls in stress because short-term wholesale funding runs off, so
EWI-14 is a structural (category-threshold) indicator and flags no stress day at any
level tested. Overall-state counts were recomputed with `ews.status.overall` after
re-scoring EWI-14 alone (recomputing at 0.95 reproduces the stored statuses exactly).

| AMBER level | Calm days EWI-14 AMBER | of which EWI-14 is the only non-GREEN indicator | Stress days EWI-14 AMBER | Calm-period overall GREEN / AMBER / RED |
|---|---|---|---|---|
| 0.95 (current) | 60 of 225 | 36 | 0 of 25 | 146 / 72 / 7 |
| 0.96 | 28 | 13 | 0 | 169 / 49 / 7 |
| 0.97 | 4 | 1 | 0 | 181 / 37 / 7 |
| 0.975 | 1 | 0 | 0 | 182 / 36 / 7 |
| 0.98 | 0 | 0 | 0 | 182 / 36 / 7 |

The stress-window overall state is the same at every level (RED 20, AMBER 3, BREACH 2).
Counts include the deposit-baseline use limit of D-158 (shipped default).

Proposal: raise `EWI-14.A1` to **0.97** (97% of $75bn, about $72.75bn). It keeps a
warning in the 3 points below the category threshold, where a move into Category II is a
planning event, flags 4 calm days instead of 60 and halves the calm-period overall AMBER
days (72 to 37). 0.96 is the cautious alternative (28 days). 0.98 silences the indicator
on this history and is not proposed. If 0.97 is adopted, the loosening in `b6c040e`
should be re-checked on the short test history (not done here). The rule text
"the synthetic firm runs at 85-95% of $75bn" is out of date (now about 89.5% to 97.8%)
and should be corrected with the change. Not verified: the counts on the test fixture
history; behaviour on real data.
