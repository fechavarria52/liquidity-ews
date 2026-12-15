# Step 4 status (EWS, explanations, review workflow, governance docs)

Branch `step-4-ews-workbook` (from main 7eb4d5e). The Excel workbook itself is built by a separate worker; this step
exposes its tables through `liquidity_ews.report_tables.build_report_tables(as_of)`.

## Plan / progress
- [x] 1. `ews`: 25 catalogue indicators + EWI-X1..X4 manual market inputs, `config/thresholds.yaml`, status incl. BREACH,
      attribution, overall state / escalation tier, 250-date history, audit events
- [x] 2. Deposit baseline band widening (interim compensating control) + before/after backtest + audit event
- [x] 3. `explain`: payload, template + Anthropic drafters, C3 checks, audit logging
- [x] 4. `review`: queue, decisions, approvals, SLA, sign-off log; CLI `ews`, `explain`, `review`, `daily-run`; synthetic seeds
- [x] 5. Governance docs: model inventory, issues log (internal findings), control matrix, methodology, README, validation report
- [x] 6. Tests; `build_report_tables`; docs of the tables

## Log
- 2026-12-12: started; read README, methodology, decisions, control matrix, spec 04, indicators.csv and the code.
- EWS history (250 dates, no projection in history runs, ~145 s on 4 workers) written to `data/results/ews/`.
  Catalogue thresholds gave overall RED on 144/225 pre-stress days -> placeholders retuned (D-103; evidence in
  `docs/evidence/ews_*_catalogue_thresholds.csv` vs `ews_*_tuned.csv`). Tuned: pre-stress GREEN 182 / AMBER 35 / RED 8;
  stress window AMBER 3 / RED 20 / BREACH 2 (2026-12-07, 2026-12-09; LCR < 100%).
- Band widening: `baseline.band_inflation` 1.25 (smallest grid value meeting 90% pre-stress coverage at h=1/5/20/30);
  before/after in `docs/evidence/band_comparison.csv`; ASSUMPTION_CHANGE audit record (seq 24) with the interim-control label.
- Existing 203 tests pass after the audit.py (`append_many`) and baseline (`band_inflation`, `extreme_q`) changes.
- Explanation layer, review workflow, CLI (`ews`, `explain`, `review list|decide|approve|cfp-stage|seed`, `daily-run`), gated daily run,
  `build_report_tables` (28 tables, docs/report_tables.md), governance registers (model inventory, issues log with internal finding FND-01 OPEN,
  interim control IC-01), control matrix / methodology / README / decisions D-98..D-108, validation report section 5a.
- Shipped data refreshed: `ews --all` history, `explain --all` (269 flagged indicator-dates, C3 0 failures; run twice, so the audit
  log holds two EXPLANATION_DRAFT sets - the second matches the current payload code), synthetic review seeds (19 records incl. the
  band-widening sign-off), `daily-run --date 2026-12-10` (all gates PASS), `validate-model` (40 checks: 27 pass, 11 fail).
  Audit chain verifies (656 records).
- Tests: 252 passed in ~200 s (203 existing + 49 new).

## Known limitations / not done
- Thresholds are placeholders fitted to synthetic BAU (D-103), not a calibration.
- The Anthropic drafter was exercised only with a stub client (no SDK / key here).
- Indicator level metrics are tested on hand-built engine stubs and small hand-built tables, not on a full hand-built FR 2052a snapshot.
- SR 10-6 stress-testing paragraphs not recorded in spec 04: not cited (UNVERIFIED).
- Excel workbook: see the workbook section below.

## Workbook (EUC front end, `liquidity_ews.workbook`)
Design: Python is the system of record; it writes inputs, assumptions and live formulas that recompute LCR / NSFR /
wSTWF inside Excel; a Reconciliation tab proves the Excel results tie to the engine.
- [x] 1. Inputs collector (engine run for the date, report tables, registers, validation report, audit) + styles
- [x] 2. Calculation tabs: Config, Rules, FR2052a, LCR_Data / NSFR_Data / Deriv_Data / STWF_Data, LCR, NSFR, wSTWF, Reconciliation
- [x] 3. Report tabs: README, Dashboard (charts), Forecast, ILST (+ daily), Indicators, Review, Model inventory, Issues, Validation, Audit, Metadata
- [x] 4. LibreOffice recalculation, cached values, error scan, what-if proof; CLI `workbook`
- [x] 5. Tests; render check; docs (workbook_guide.md, README, decisions); copy to project files

### Workbook log
- 2026-12-12: started. `forecast --date 2026-10-01` run (logged ENGINE_RUN) so the pre-stress workbook has a forecast tab.
- 2026-12-12: complete. 25 tabs. Tests: 265 passed in ~277 s (252 existing + 13 workbook; LibreOffice tests skip without soffice).
  - 2026-12-10: 0 error cells after LibreOffice recalculation; LCR Excel 100.5875558112% = engine (diff 3e-15),
    NSFR 102.1888943746% = engine (diff 1e-15); Reconciliation PASS, 782 checks, max USD diff 5.8e-11 USD mn; 1.70 MB.
  - 2026-10-01: 0 error cells; LCR 119.7768271475%, NSFR 111.3163802324% = engine; PASS, 770 checks, max 6.1e-11; 1.63 MB.
  - Live-formula proof (both dates): category III(<$75bn) -> I, and rates LCR101 0.40->0.50 / NSFR-081 0.85->0.95;
    recalculated Excel LCR/NSFR equal the engine re-run with the same change.
  - Formula cells: LCR tab 599, NSFR tab 304, wSTWF 149 (2026-12-10); ~39k formulas in the workbook.
  - No reconciliation line needs a tolerance wider than one cent (1e-8 USD mn).
  - Copied to /mnt/project-files/workbook/ (workbook for 2026-12-10 and workbook_guide.md).
