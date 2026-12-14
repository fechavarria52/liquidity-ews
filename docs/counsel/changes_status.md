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

Not implemented (owner input needed): Q-001, Q-058, Q-064, Q-067, see
`docs/counsel/owner_decisions_needed.md`.
