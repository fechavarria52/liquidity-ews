# Commenting status (branch `learning-comments`)

Comments and docstrings only, written for a regulation SME learning to read Python.
House style: see `CLAUDE.md`. Each touched file is checked with an AST comparison against `main`
(docstrings stripped, comments ignored): the code must be identical.

## Done

Groups 1 to 4 (every module of src/liquidity_ews):

- src/liquidity_ews/lcr.py
- src/liquidity_ews/nsfr.py
- src/liquidity_ews/stwf.py
- src/liquidity_ews/common.py
- src/liquidity_ews/rules.py
- src/liquidity_ews/buckets.py
- src/liquidity_ews/config.py
- src/liquidity_ews/vocab.py
- src/liquidity_ews/schema.py
- src/liquidity_ews/forecast/ladder.py
- src/liquidity_ews/forecast/assumptions.py
- src/liquidity_ews/forecast/projection.py
- src/liquidity_ews/forecast/baseline.py
- src/liquidity_ews/forecast/backtest.py
- src/liquidity_ews/forecast/band_calibration.py
- src/liquidity_ews/forecast/__init__.py
- src/liquidity_ews/ilst/engine.py
- src/liquidity_ews/ilst/funding.py
- src/liquidity_ews/ilst/buffer.py
- src/liquidity_ews/ilst/reverse.py
- src/liquidity_ews/ilst/inputs.py
- src/liquidity_ews/ilst/modules.py
- src/liquidity_ews/ilst/schema.py
- src/liquidity_ews/ilst/run.py
- src/liquidity_ews/ilst/__init__.py
- src/liquidity_ews/controls/audit.py
- src/liquidity_ews/controls/reconciliation.py
- src/liquidity_ews/controls/lineage.py
- src/liquidity_ews/controls/governance.py
- src/liquidity_ews/controls/registers.py
- src/liquidity_ews/controls/__init__.py
- src/liquidity_ews/validation/__init__.py
- src/liquidity_ews/validation/checks.py
- src/liquidity_ews/validation/limitations.py
- src/liquidity_ews/validation/report.py
- src/liquidity_ews/validation/sensitivity.py
- src/liquidity_ews/ews/__init__.py
- src/liquidity_ews/ews/attribution.py
- src/liquidity_ews/ews/manual.py
- src/liquidity_ews/ews/metrics.py
- src/liquidity_ews/ews/run.py
- src/liquidity_ews/ews/status.py
- src/liquidity_ews/ews/thresholds.py
- src/liquidity_ews/ews/trend.py
- src/liquidity_ews/explain/__init__.py
- src/liquidity_ews/explain/checks.py
- src/liquidity_ews/explain/drafters.py
- src/liquidity_ews/explain/payload.py
- src/liquidity_ews/explain/run.py
- src/liquidity_ews/review/__init__.py
- src/liquidity_ews/review/seeds.py
- src/liquidity_ews/review/workflow.py
- src/liquidity_ews/__init__.py
- src/liquidity_ews/__main__.py
- src/liquidity_ews/storage.py
- src/liquidity_ews/history.py
- src/liquidity_ews/bizdays.py
- src/liquidity_ews/reference_data.py
- src/liquidity_ews/diagnostics.py
- src/liquidity_ews/daily.py
- src/liquidity_ews/report_tables.py
- src/liquidity_ews/cli.py
- src/liquidity_ews/cli_step4.py
- src/liquidity_ews/synth.py
- src/liquidity_ews/workbook/__init__.py
- src/liquidity_ews/workbook/build.py
- src/liquidity_ews/workbook/calc_sheets.py
- src/liquidity_ews/workbook/cli.py
- src/liquidity_ews/workbook/inputs.py
- src/liquidity_ews/workbook/recalc.py
- src/liquidity_ews/workbook/recon_sheet.py
- src/liquidity_ews/workbook/report_sheets.py
- src/liquidity_ews/workbook/styles.py
- src/liquidity_ews/workbook/whatif.py
- src/liquidity_ews/reference/__init__.py

Group 5 (tests):

- tests/test_lcr.py
- tests/test_nsfr.py
- tests/test_stwf_coverage.py
- tests/test_rules.py
- tests/test_schema.py
- tests/test_config.py
- tests/test_reference.py
- tests/test_forecast.py
- tests/test_ilst.py
- tests/test_audit.py
- tests/test_reconciliation.py
- tests/test_validation.py
- tests/test_ews.py
- tests/test_explain.py
- tests/test_review.py
- tests/test_band_governance.py
- tests/test_daily.py
- tests/test_cli.py
- tests/test_history_cli.py
- tests/test_synth.py
- tests/test_workbook.py
- tests/conftest.py
- tests/helpers.py
- tests/ilst_helpers.py

Group 6:

- docs/reading_the_code.md
- CLAUDE.md
- README.md (links)

## Remaining

Nothing. Final checks: AST comparison against main on all 99 changed Python files, 0 with code changes; full suite 265 passed (252 + 13 workbook tests).
