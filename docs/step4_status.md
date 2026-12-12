# Step 4 status (EWS, explanations, review workflow, governance docs)

Branch `step-4-ews-workbook` (from main 7eb4d5e). The Excel workbook itself is built by a separate worker; this step
exposes its tables through `liquidity_ews.report_tables.build_report_tables(as_of)`.

## Plan / progress
- [x] 1. `ews`: 25 catalogue indicators + EWI-X1..X4 manual market inputs, `config/thresholds.yaml`, status incl. BREACH,
      attribution, overall state / escalation tier, 250-date history, audit events
- [x] 2. Deposit baseline band widening (interim compensating control) + before/after backtest + audit event
- [ ] 3. `explain`: payload, template + Anthropic drafters, C3 checks, audit logging
- [ ] 4. `review`: queue, decisions, approvals, SLA, sign-off log; CLI `ews`, `explain`, `review`, `daily-run`; synthetic seeds
- [ ] 5. Governance docs: model inventory, issues log (MRI), control matrix, methodology, README, validation report
- [ ] 6. Tests; `build_report_tables`; docs of the tables

## Log
- 2026-12-12: started; read README, methodology, decisions, control matrix, spec 04, indicators.csv and the code.
- EWS history (250 dates, no projection in history runs, ~145 s on 4 workers) written to `data/results/ews/`.
  Catalogue thresholds gave overall RED on 144/225 pre-stress days -> placeholders retuned (D-103; evidence in
  `docs/evidence/ews_*_catalogue_thresholds.csv` vs `ews_*_tuned.csv`). Tuned: pre-stress GREEN 182 / AMBER 35 / RED 8;
  stress window AMBER 3 / RED 20 / BREACH 2 (2026-12-07, 2026-12-09; LCR < 100%).
- Band widening: `baseline.band_inflation` 1.25 (smallest grid value meeting 90% pre-stress coverage at h=1/5/20/30);
  before/after in `docs/evidence/band_comparison.csv`; ASSUMPTION_CHANGE audit record (seq 24) with the interim-control label.
- Existing 203 tests pass after the audit.py (`append_many`) and baseline (`band_inflation`, `extreme_q`) changes.
- Next: explain package (written, untested), review, CLI, report tables, governance docs, tests.
