# Counsel changes: status

Plain-English summary: one row per counsel CHANGE item from
`docs/counsel/liquidity_counsel_register.md`, updated after every commit. "Effect on
ratios" is for the as-of date 2026-12-10 unless stated. Decisions are in
`docs/decisions.md` (section "Counsel changes").

| Id | Status | Decision | Files | Tests added | Effect on ratios |
|---|---|---|---|---|---|
| Q-055 | done | D-140 | config/ilst/settings.yaml, ilst/buffer.py, ews/metrics.py, docs/decisions.md | test_ilst.py: test_peak_need_measure_sizes_buffer_to_worst_day, test_shipped_settings_use_peak_need_measure | none on 2026-12-10 (peak need = day-30 need in every scenario) |
| Q-057 | done | D-141 | config/ilst/settings.yaml, ilst/schema.py, ilst/inputs.py, ilst/buffer.py, ilst/reverse.py, ilst/run.py, ews/metrics.py, validation/checks.py, validation/sensitivity.py, validation/report.py, controls/lineage.py, tests/ilst_helpers.py, docs | test_ilst.py: test_governing_buffer_is_lower_of_discounted_and_monetisable, test_payment_services_collateral_can_be_excluded | ILST COMBINED (binding) buffer 49,418.8 to 48,943.5, surplus 4,470.3 to 3,995.0; MARKET_WIDE surplus 30,979.7 to 30,504.4; ratios unchanged |
| Q-061 | done | D-142 | config/thresholds.yaml, ews/metrics.py, ews/status.py, ilst/schema.py, ilst/run.py, review/workflow.py, report_tables.py, docs | test_ews.py: test_buffer_shortfall_is_breach_only_on_approved_parameters; test_review.py: test_override_cannot_downgrade_a_regulatory_minimum_breach; test_ilst.py: test_buffer_shortfall_on_illustrative_parameters_is_logged_red | none (no buffer shortfall; parameters illustrative, so a shortfall would show RED) |
| Q-062 | done | D-143 | ews/status.py, config/thresholds.yaml, docs | test_ews.py: test_breach_types_split_actual_and_projected, test_three_consecutive_actual_lcr_breaches_flag_the_plan_rule | none (status and notify text only); 2026-12-08 LCR 100.08%, so no three-day run |
| Q-014 | done | D-144 | config.py, config/firm.yaml, lcr.py, ilst/inputs.py, docs | test_lcr.py: test_reserve_requirement_not_deducted_twice_from_net_ia3 (existing test_reserve_balance_requirement_deducted now sets the gross flag) | none (requirement is zero) |
| Q-020 | done (mostly already in the engine; see D-145) | D-145 | lcr.py, controls/reconciliation.py, docs | test_lcr.py: test_routed_excess_add_on_scope_follows_its_paragraph, test_insured_brokered_excess_is_not_at_20_percent; reconciliation adds an add-on scope check | none (no routed excess in the generated data) |
| Q-022 | done | D-146 | reference/supplementary_rules.csv (SUPP-LCR-031 to -035), lcr.py (COVERAGE_GAP_FALLBACK finding), docs/decisions.md (D-146, D-50 counts) | test_lcr.py: test_retail_free_credits_beyond_30_days_are_40_percent, test_coverage_gap_fallback_weights_and_flags_fdic_l2a_rehypothecated, test_coverage_gap_fallback_sovereign_deposit_uses_conservative_rate | none on 2026-12-10 (no gap records; counsel's financial O.S.5/O.S.6 gap not added: schema allows only GSE / central bank counterparties) |
| Q-035 | done | D-147 (D-53 cite corrected) | config.py (AdjustmentTransition, applied vs fully phased percentage), config/firm.yaml (adjustment_transition block), lcr.py, nsfr.py (fully phased figures, ADJUSTMENT_TRANSITION finding), docs/decisions.md, docs/counsel/workbook_handoff.md | test_config.py: test_oap_increase_transition_keeps_lower_pct_until_third_quarter, test_oap_decrease_transition_keeps_higher_pct_until_next_quarter; test_lcr.py: test_transition_ratio_shown_beside_fully_phased | none (no transition configured); new summary columns oap_fully_phased, lcr_fully_phased, rsf_adjustment_fully_phased, nsfr_fully_phased |
| Q-007 | done | D-148 (D-67 updated) | nsfr.py (S.B.6 field from the referenced line, unroutable fallback), reference/regulatory_parameters.csv (new), reference_data.py (loader), controls/reconciliation.py (independent ADJ_FALLBACK_FACTORS and amount logic), docs | test_nsfr.py: test_carrying_value_adjustment_uses_the_referenced_line_amount_field, test_unmatched_asset_increase_takes_100_percent_rsf, test_unroutable_adjustment_fallback_cases; test_reconciliation.py: test_unroutable_adjustment_fallback_reconciles_independently | none on 2026-12-10 (the one S.B.6 reports Maturity Amount only and routes) |
| Q-038 | done | D-149 (D-66 updated) | nsfr.py (aged-fail re-weighting, switch aged_fail_receivables, narrowed warning), reference/regulatory_parameters.csv, controls/reconciliation.py (AGED_FAIL_FACTORS), docs/decisions.md | test_nsfr.py: test_failed_trade_date_receivables_are_aged_fails; test_reconciliation.py: test_aged_fail_receivables_reconcile_independently (and a shared hand-built recon helper) | none (no failed O.S.8 receivables on any date) |
| Q-039 | done for (iii); (ii) already in place; (i) blocked (needs an identified-payee attribute on O.D.15 from synth.py) | D-150 | nsfr.py (Open O.D.8 retail at §249.104(e)(2) 0%, switch open_brokered_retail_is_transactional), reference/regulatory_parameters.csv, controls/reconciliation.py (NTX_FACTOR), docs/decisions.md | test_nsfr.py: test_open_brokered_retail_deposit_is_not_assumed_transactional; test_reconciliation.py: test_open_brokered_retail_reconciles_independently | none (no Open retail O.D.8 on any date) |
| Q-047 | done for (ii); (i) blocked (needs a one-to-four-family attribute on P-1 retail loans from synth.py, or an owner attestation) | D-151 | nsfr.py (Open E-5 to E-10 at §249.106(a)(6)(iv) 85%, switch open_fund_equity_is_perpetual), reference/regulatory_parameters.csv, controls/reconciliation.py (PERP_FACTOR), docs/decisions.md | test_nsfr.py: test_open_fund_shares_read_as_perpetual; test_reconciliation.py: test_open_fund_shares_reconcile_independently | none (no E-5 to E-10 holdings in the data) |
| Q-052 | done for refinement (1) (already the engine's treatment; factors moved to the reference CSV); refinement (2) deferred until the Controller confirms how excess cash VM is carried | D-152 | nsfr.py (asset_rsf_factor reads regulatory_parameters.csv), reference/regulatory_parameters.csv, docs/decisions.md | test_nsfr.py: test_margin_asset_factor_defaults_unknown_maturity_non_hqla_to_85_percent | none |
| Q-011 | done ((i) was already implemented, D-58 text corrected; (ii) implemented) | D-153 (D-58 corrected) | buckets.py (180 - 270 Days to column C), stwf.py (STWF_180_270_IN_COLUMN_C range finding), docs/decisions.md, docs/counsel/workbook_handoff.md | test_stwf_coverage.py: test_180_to_270_day_bucket_goes_to_column_c_with_range, test_item_1d_short_positions_weighted_by_own_column; test_column_of_bucket expectation for 180 - 270 Days moved from D to C | wSTWF 61,389.4 to 62,633.3 (+1,243.9) on 2026-12-10; LCR and NSFR unchanged |
| Q-013 | done | D-154 (D-50 counts updated) | reference/supplementary_rules.csv (SUPP-STWF-004 to -007), docs/decisions.md, docs/counsel/workbook_handoff.md | test_stwf_coverage.py: test_dollar_rolls_secured_by_non_hqla_are_item_4 | none (no non-HQLA dollar rolls in the data) |

Not implemented (owner input needed): Q-001, Q-058, Q-064, Q-067, see
`docs/counsel/owner_decisions_needed.md`.

## Step 2: hardcoded supervisory parameters moved to the reference CSV

Status: done. New file `src/liquidity_ews/reference/regulatory_parameters.csv` (loader
`reference_data.parameter`), each row with its cite and source. Moved: `lcr.py` cap
factors, inflow cap, haircut factors, `_REUSE_FALLBACK` (plus the 100% non-HQLA
fallback), the 13 unsecured-excess routing rates; `rules.py` commitment-net weights;
`nsfr.py` derivatives 5% / 85% / 15%, interest rule-text factors, margin-asset factors
(with Q-052); `stwf.py` `WEIGHTS`; `config.py` thresholds and Table 1 percentages;
`ews/metrics.py` and `diagnostics.py` second copies now use the same values. Kept: the
independent copies in `controls/reconciliation.py`; the category table in
`workbook/calc_sheets.py` (other branch). Check: `ratios --all` time series identical on
all 250 dates and 71 columns before and after the move; reconciliation 250 / 250 pass.
Test added: `test_reference.py::test_regulatory_parameters_are_cited_and_used_by_the_engines`.

## Final checks

- Full test suite: 298 passed, 0 failed (265 before the counsel changes; 33 tests added),
  322.8 s, including the workbook tests.
- `reconcile --all`: 250 dates pass, 0 fail, 2,327,840 checks, max variance $0.000057.
- `audit verify`: OK, 908 records.
- Headline figures before and after: `docs/counsel/before_after.md`.


## Owner decisions on Q-001, Q-058, Q-064, Q-067 and the MRI rename (branch `counsel-owner-items`)

Updated after every commit. Decisions D-155 onward, section "Owner decisions on the counsel
items" of `docs/decisions.md`. User-entered fields for the workbook Config sheet:
`docs/counsel/config_tab_handoff.md`.

| Item | Status | Decision | Files | Tests added | Effect on ratios |
|---|---|---|---|---|---|
| A. MRI-01 renamed to internal finding FND-01 | done | D-155 | controls/registers.py, validation/report.py, report_tables.py, docs (issues log, model inventory, control matrix, methodology, reading_the_code, report_tables, step4_status, decisions, owner_decisions_needed), counsel register note | test_band_governance.py: rename asserts (no MRI / MRA id, FND-01 OPEN, section 5a wording) | none |
| B. Q-001 option 1 (policy position, standing finding) | done | D-156 | controls/registers.py (FND-02, MI-01 / MI-02 links), validation/report.py (F-ENTITY-SCOPE), report_tables.py (run_info disclaimer), docs (issues log, model inventory, methodology section 12 / 15, report_tables shapes, decisions) | test_band_governance.py: test_entity_scope_finding_is_open_and_shown_everywhere; test_validation.py: F-ENTITY-SCOPE and internal findings table asserts | none (finding only); F-A-09 recorded in D-156; option 3 planned later |
| C. Q-064 option 2 (limits layer) | done (option 3, legal-entity and intraday, recorded as a planned later step) | D-157 | config/limits.yaml, limits.py, cli_owner.py (`limits`), cli.py (registration), daily.py (`limits` gate), ews/metrics.py (3 limit metrics), controls/audit.py (LIMIT_BREACH), report_tables.py (`limits_asof`, `limits_ewi_map`), docs/counsel/examples/limits_example.yaml, methodology section 16, report_tables.md | test_limits.py (12 tests incl. parametrised); test_daily.py limits gate asserts | none; all 8 limits PLACEHOLDER with the shipped file |
| D. Q-067 option 3 (use limit, recalibration, organisational step) | done | D-158 | config/thresholds.yaml (settings.baseline_use_limit, version EWS-2026.12-v2), ews/status.py (apply_use_limit, 3-amber exclusion), ews/thresholds.py (setting check), ews/run.py (USE_LIMIT_APPLIED), review/workflow.py (cfp_trigger), forecast/recalibration.py, cli_owner.py (`baseline-recalibrate`, `baseline-use-limit status / decide`), controls/audit.py (USE_LIMIT_APPLIED, MODEL_USE_DECISION), controls/registers.py (IC-02, FND-01 step 0), report_tables.py (status_raw columns, run_info), docs (methodology section 15, issues log, model inventory), docs/evidence/use_limit_status_changes.csv, docs/evidence/baseline_recalibration_synthetic/ | test_use_limit.py (11), test_recalibration.py (6) | ratios none; EWS: 3 indicator-days RED to AMBER (EWI-11 2026-09-01, EWI-09 2026-10-19, EWI-11 2026-12-01), 1 overall day RED to AMBER (2026-09-01); synthetic recalibration: MAY NOT BE LIFTED |
| E. Q-058 option 3 (buffer concentration) | done for the engine and interface; real issuer data blocked until the EUC securities master is combined (columns listed in config_tab_handoff.md) | D-159 | ilst/concentration.py (new), ilst/buffer.py (Step 2b, findings, new columns), ilst/reverse.py (same buffer), ilst/run.py (`ilst_buffer_concentration` frame), ews/metrics.py (attribution row), limits.py (section check), config/limits.yaml (`buffer_concentration`, BCL-01 to BCL-04 blank), daily.py (ILST gate detail), validation/report.py (F-BUFFER-CONC), report_tables.py and report_tables.md (`ilst_buffer_concentration`), methodology section 17, decisions | test_concentration.py (13); test_daily.py ILST gate assert; test_validation.py F-BUFFER-CONC assert | none: shipped default excludes 0 in every scenario; ILST 2026-12-10 headline, summary, buffer, buffer assets, daily and waterfall identical to the branch start |
| F. EWI-14 re-tune proposal | done (proposal only; threshold unchanged, owner's call) | none (no judgment applied to the engine) | docs/counsel/config_tab_handoff.md section 6 | none (no behaviour change) | none; proposal 0.97: calm days flagged 60 to 4, calm overall AMBER 72 to 37, stress window unchanged |
| G. Handoff file | done | D-155 to D-159 referenced | docs/counsel/config_tab_handoff.md (Config sheet fields and YAML keys, blank display, MRI leftovers in protected files, securities master columns, EWI-14 proposal) | none | none |

### Final checks on `counsel-owner-items` (2026-12-15)

- Full test suite: 342 passed, 0 failed (298 at the branch start plus 44 new), 343.5 s, workbook tests included.
- Headline identity with the shipped defaults (all limits blank, no issuer data), branch start `c7f2a39` against this branch, outputs written to `/tmp` (no `data/` file changed): `ratios --all` time series (250 dates x 71 columns, LCR, NSFR, wSTWF and all components), `ratios_long`, `lcr_categories` and the reconciliation summary identical; ILST 2026-12-10 headline, summary, buffer (old columns), buffer assets, daily, waterfall and reverse stress identical (`concentration_excluded` 0 in every scenario); `ews --all` metric values identical on every existing metric (30,371 values; 750 new values from the three limit metrics).
- Status changes, all from the deposit-baseline use limit (D-158): 3 indicator-days RED to AMBER (EWI-11 2026-09-01, EWI-09 2026-10-19, EWI-11 2026-12-01) and 1 overall day RED to AMBER (2026-09-01); `status_raw` equals the branch-start status on every row.
- `reconcile --all`: 250 pass, 0 fail, 2,327,840 checks, max variance $0.000057 (tolerance $0.01), run with a temporary audit directory.
- `audit verify` on `data/audit`: OK, 908 records, unchanged by this branch (no record appended or edited).
