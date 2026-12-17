# Owner's builds of 2026-12-16: status

Plain-English summary: one row per item built on branch `engine-builds-dec16` (cut from
89f2ada) from the owner's decisions of 2026-12-16
(`docs/counsel/open_list_decisions_2026-12-16.md`, `docs/counsel/config_values_2026-12-16.md`).
Updated after every commit. Decisions start at D-170 (D-164 to D-169 belong to another
branch), section "Owner's builds of 2026-12-16" of `docs/decisions.md`. All runs used scratch
copies under `/tmp`; nothing in `data/` was written. The bank and its data are synthetic.

| Item | Status | Decision | Files | Tests added | Effect |
|---|---|---|---|---|---|
| A. 10% buffer concentration limits outside the home market | done | D-170 | config/limits.yaml (LIM-2026.12-v2: home_region, home_currency, scope on BCL-03 / BCL-04, new BCL-05 / BCL-06), ilst/concentration.py, validation/report.py, docs/decisions.md | test_concentration.py: 6 new tests, shipped-settings test updated | 2026-12-10: BCL-05 / BCL-06 tested with nothing held (0%, WITHIN LIMIT) in every scenario; nothing excluded; ILST buffer, surplus, headline, findings and reverse stress byte-identical to the branch start |
| B. NSFR flags (O.D.15 identified payee, one-to-four-family) | done, built against the interface (the two front-office columns are not yet in this branch) | D-171, D-172 | nsfr_flags.py (new), nsfr.py (Steps 6e, 6f, `split_share`, switch `od15_unidentified_payee_is_wholesale`), reference/regulatory_parameters.csv (2 rows), controls/reconciliation.py (UNID_FACTOR, MF_FACTORS, MF_RISK_WEIGHT_CUTOFF, split checks), history.py, ews/metrics.py, ilst/concentration.py (`rebuilt_front_office`), docs | test_nsfr.py: 6 new; test_reconciliation.py: 2 new | 2026-12-10: ASF 168,079.47 to 167,860.37 (-219.11 = 547.77 x 40%), NSFR 102.1889% to 102.0557%. 250 dates: NSFR change min -0.158, mean -0.150, max -0.133 points; ASF -250.4 to -219.1; lowest NSFR 102.06% (2026-12-10); days below the 105% internal target 7 to 8. LCR and wSTWF columns identical on all 250 dates; `lcr_categories.csv` identical; ILST 2026-12-10 outputs identical except buffer concentration (item A). Mortgage flag: no effect on any of the 250 dates (no retail P-1 record reaches NSFR-072 / NSFR-077: the P-1 book is encumbered beyond one year, NSFR-099 100%). Reconcile 250 / 250 pass. EWS over 250 dates: only EWI-03 moves (2026-11-10 GREEN to AMBER, 2026-12-08 AMBER to RED); overall state unchanged on every date |
| C. Held-out recalibration of the deposit baseline bands | done; the held-out backtest FAILS | D-173 | forecast/recalibration.py (`holdout`, `write_holdout_report`, Kupiec acceptance and power), forecast/baseline.py (`calibration_end`, default off), cli_owner.py (`--holdout`, `--estimation-days`), docs/evidence/baseline_holdout_synthetic/ (report, tables, evaluation) | test_recalibration.py: 5 new | Estimated multiplier 1.65 on 2025-12-12 to 2026-07-17; held-out 2026-07-20 to 2026-12-10 fails at 1, 20, 30 days (whole window), every horizon in the calm part (too few misses) and in the stress part (too many). MAY NOT BE LIFTED; does not support closing ISS-04. config/forecast.yaml and the use limit unchanged |
| D. Documents (roles, CB-1-Q, excess VM, calibration plan, decision) | done (documents only; engine unchanged) | D-174 (and a follow-up sentence in D-152) | controls/registers.py (VALIDATOR, REVIEWER_252_34D, FND-01 step 0, new ISS-11 and ISS-12), docs/model_inventory.csv / .md, docs/issues_log.csv / .md (regenerated from registers.py, tables checked row by row), docs/methodology.md, docs/decisions.md, docs/calibration_plan.md (new); the owner's two decision files of 2026-12-16 committed as received | none (existing register tests pass) | Roles recorded, no people named, FND-01 OPEN. CB-1-Q: none held on 2026-12-10 or any date (checked). excess_vm_provided 0 on 2026-12-10 (engine). Design note (item 5) not written: recorded as planned |
| Handoff file | done | D-170 to D-174 | docs/counsel/builds_handoff.md | none | Lists the two front-office columns, the BCL-05 / BCL-06 rows and home keys, new result columns and line ids, the workbook lines to change (inputs.py 343, whatif.py 68, Rules keys, NSFR_Data split formula) and the protected tests to watch |

## Final checks (2026-12-16, at commit 3e397ad)

- Tests without `tests/test_workbook.py` and `tests/test_traceability.py`: 353 passed, 0 failed (24 files, 6 min).
- `tests/test_traceability.py`: 10 passed (builds from a generated short history, so the engine change is on both sides).
- `tests/test_workbook.py`: 13 tests, 3 passed, 2 failed, 8 errors, all with the same cause:
  `KeyError: 'behavioral_adj_inflows'` in `workbook/report_sheets.py` line 223, reading the stored
  `data/results/forecast/<date>/ladder.csv`, whose header still has the old spelling
  `behavioural_adj_inflows`. The stored results in this container predate the US-spelling change
  (stale `data/results`, as the task said); no file of this branch touches the ladder or the
  workbook. Not caused by the NSFR move; not fixed (protected files, and `data/` must not be written).
  The workbook NSFR therefore could not be checked against the engine here.
- `reconcile --all` on a scratch copy (`/tmp/ews/data_final`): 250 pass, 0 fail, 2,327,840 checks,
  max variance $0.000057 (tolerance $0.01).
- `audit verify` on the scratch log: OK, 910 records (908 copied plus 2 from the reconcile run).
- `data/` not written (checked by file times).
