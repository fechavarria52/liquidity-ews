# Report tables for the Excel workbook (`build_report_tables`)

`liquidity_ews.report_tables.build_report_tables(as_of, data_dir=None, audit_dir=None, docs_dir=None) -> dict[str, DataFrame]`
returns every table the workbook needs, as tidy DataFrames (snake_case columns, one row per grain, ISO-string dates).
`write_report_tables(tables, out_dir)` writes them as CSVs. Nothing is recomputed: the tables are read from the stored
results of the logged runs (`data/results/...`), the audit log and the governance CSVs in `docs/`, so the workbook
reproduces exactly what was logged. A missing source gives an empty table with `available = False` in `table_index`.

Prerequisites (in order): `ratios --all`, `backtest --compare-bands`, `forecast` and `ilst` for the as-of date, `ews --all`,
`explain --all`, `review seed` (synthetic examples only), `daily-run --date <as_of>`. The as-of EWS tables come from the
history run (`data/results/ews`); the daily run's own outputs are in `data/results/daily/<as_of>/` and its gates in `daily_run_gates`.

Conventions: `computed_status` is never changed; `governed_status` sits beside it (equal to the computed status unless an
approved, unexpired override is in force). Status values: GREEN, AMBER, RED, BREACH, N/A (insufficient history),
NOT_PROVIDED (manual market input absent - never green). Ratios are decimals (1.0059 = 100.59%); USD amounts in millions.
Synthetic review decisions carry `synthetic = True`. Thresholds are ILLUSTRATIVE - UNCALIBRATED.

Shapes below are for as-of 2026-12-10 on the shipped synthetic data (250 dates).

| Table | Grain | Rows x cols (2026-12-10) | Description | Source |
| --- | --- | --- | --- | --- |
| `table_index` | table | 31 x 7 | This index: every table, its grain, description, source and shape | - |
| `run_info` | key | 21 x 2 | Run identity for the as-of date: run ids, threshold-set version / hash / calibration status, band parameterization, audit head, disclaimers | results/ews/ews_run.json, config, audit log |
| `ews_dashboard` | indicator | 29 x 30 | As-of status per indicator: computed status, governed status (beside it), value, prior, rule fired, top driver, explanation and review state | results/ews + explanations + review |
| `ews_overall_history` | date | 250 x 17 | Overall EWS state, escalation tier, notification / authority (B.3.6), counts by status, reasons; CFP stage is never declared by the system | results/ews/ews_overall.csv |
| `ews_status_history` | date x indicator | 7250 x 22 | Tidy indicator status history (computed status, value, prior value, rule fired, top driver) | results/ews/ews_status.csv |
| `ews_metrics_history` | date x indicator x metric | 30121 x 4 | All level and trend metrics behind the indicators (long format) | results/ews/ews_metrics.csv |
| `ews_timeline` | indicator x window | 58 x 10 | First amber / red / breach dates and day counts, full history and stress window | results/ews/ews_timeline.csv |
| `ews_attribution_asof` | indicator x lag x dimension x group | 620 x 15 | Driver attribution for the as-of date vs t-1 and t-5 (top 5 per dimension, other groups, explicit residual) | results/ews/ews_attribution.csv |
| `ews_attribution_history` | date x indicator x lag x dimension x group | 20139 x 15 | Driver attribution for every flagged / changed indicator-date | results/ews/ews_attribution.csv |
| `thresholds` | rule | 107 x 12 | Threshold set (illustrative, uncalibrated): rule id, status, kind, metric, operator, value, text | results/ews/ews_thresholds.csv |
| `governed_status_history` | date x indicator | 7250 x 9 | Computed status (never changed) and governed status beside it; active override, expiry, reason code; override_note and cfp_trigger (a BREACH is never governed lower, D-142) | results/ews/ews_status.csv + audit OVERRIDE records |
| `explanations_asof` | indicator | 10 x 19 | Explanation drafts for the as-of date: text, label, state, drafter / model id, prompt template version, payload / output hashes, C3 results | results/ews/explanations.csv |
| `explanations_history` | date x indicator | 269 x 19 | Explanation drafts for every flagged indicator-date | results/ews/explanations.csv |
| `explanation_checks_summary` | check | 7 x 3 | C3 check failures by check over the explanation history | results/ews/explanations.csv |
| `review_queue_asof` | item | 10 x 35 | Review queue for the as-of date with state (OPEN / AWAITING_2LOD / CLOSED / REJECTED / RERUN_REQUESTED), SLA due / met, governed status | review queue from results/ews + audit log |
| `review_queue_history` | item | 269 x 35 | Review queue items of every date with their state | review queue from results/ews + audit log |
| `review_log` | audit record | 19 x 42 | Sign-off log (B.3.5 fields): REVIEW_DECISION / REVIEW_APPROVAL / OVERRIDE records; synthetic seeds flagged | audit log |
| `ratios_timeseries` | date | 250 x 67 | LCR / NSFR / wSTWF history from the ratio engines | results/ratios_timeseries.csv |
| `band_comparison` | parameterization x sample x horizon | 24 x 15 | Deposit-baseline band widening before (m=1.00) / after: coverage, exceedances, Kupiec, band width | results/backtest/band_comparison.csv |
| `backtest_metrics` | sample x segment x horizon | 408 x 15 | Deposit-baseline backtest metrics with the current (widened) bands | results/backtest/backtest_metrics.csv |
| `forecast_projection_summary` | scenario x day | 4 x 16 | Forecast roll-forward summary for the as-of date | results/forecast/2026-12-10/projection_summary.csv |
| `ilst_headline` | scenario x layer | 3 x 9 | ILST survival horizon / headline for the as-of date | results/ilst/2026-12-10/ilst_headline.csv |
| `ilst_buffer` | scenario | 3 x 15 | ILST liquidity buffer requirement and surplus for the as-of date | results/ilst/2026-12-10/ilst_buffer.csv |
| `ilst_buffer_concentration` | scenario x dimension x group | 24 x 18 on 2026-12-10 after the next `ilst` run (not in the stored results yet) | Reg YY buffer concentration by issuer group, sector, region and currency (from the date's securities master by default, NOT TESTED without issuer data, PLACEHOLDER when the limit is blank, D-159, D-160) | results/ilst/2026-12-10/ilst_buffer_concentration.csv |
| `daily_run_gates` | gate | 9 x 5 | Gate results of the daily run for the as-of date (input, reconciliation, ratios, forecast, ILST, indicators, attribution, explanations, review queue) | results/daily/2026-12-10/daily_run_gates.json |
| `limits_asof` | limit | 8 x 20 | 252.34(g) limits for the as-of date: metric, limit value, utilization, headroom, status (PLACEHOLDER when blank), approval state, escalation (D-157) | results/daily/<as_of>/limits.csv (else results/limits/<as_of>/limits.csv) |
| `limits_ewi_map` | indicator x limit | 12 x 5 | Which early-warning indicator monitors which 252.34(g) limit (config/limits.yaml, D-157) | config/limits.yaml |
| `audit_summary` | event type | 11 x 3 | Audit-log record counts by event type and the hash-chain verification result | audit log |
| `model_inventory` | component | 16 x 12 | Model inventory (docs/model_inventory.csv): classification, SR 26-2 mapping, owner / validator placeholders, limitations, compensating controls | docs/model_inventory.csv |
| `issues_log` | issue | 13 x 14 | Findings and limitations register (docs/findings_and_limitations.csv, D-188) incl. the open internal findings and interim compensating controls | docs/findings_and_limitations.csv |
| `interim_controls` | control | 1 x 10 | Interim compensating controls (docs/interim_controls.csv): IC-01 deposit-baseline band widening | docs/interim_controls.csv |
| `control_matrix` | control | 30 x 9 | Control matrix (docs/control_matrix.csv) | docs/control_matrix.csv |

## Columns

- `table_index`: `table`, `grain`, `description`, `source`, `available`, `rows`, `columns`
- `run_info`: `key`, `value`
- `ews_dashboard`: `date`, `indicator_id`, `name`, `category`, `main_category`, `source`, `computed_status`, `status_raw`, `use_limit_applied`, `cfp_trigger_excluded`, `governed_status`, `override_active`, `override_expiry`, `override_reason_code`, `prior_status`, `status_changed`, `primary_metric`, `display`, `value`, `prior_value`, `rule_fired`, `rules_fired`, `notes`, `breach_type`, `consecutive_actual_breach_days` (D-143), `top_driver`, `top_driver_contribution`, `attribution_ref`, `explanation_state`, `label`, `explanation_text`, `item_id`, `review_state`, `sla_due`, `sla_met`
- `ews_overall_history`: `date`, `overall_state`, `breach_type` (D-143), `escalation_tier`, `notify`, `authority`, `sla_hours`, `n_green`, `n_amber`, `n_red`, `n_breach`, `n_not_available`, `n_not_provided`, `not_green_not_computed`, `reasons`, `cfp_stage_declared`, `cfp_stage_note`
- `ews_status_history`: `date`, `indicator_id`, `name`, `category`, `main_category`, `source`, `status`, `prior_status`, `status_changed`, `flagged`, `primary_metric`, `display`, `value`, `prior_value`, `rule_fired`, `rules_fired`, `notes`, `status_raw`, `use_limit_applied`, `cfp_trigger_excluded`, `top_driver`, `top_driver_contribution`, `attribution_ref`
- `ews_metrics_history`: `date`, `indicator_id`, `metric`, `value`
- `ews_timeline`: `indicator_id`, `name`, `category`, `first_amber`, `first_red`, `first_breach`, `days_amber_or_worse`, `days_red_or_worse`, `status_last`, `window`
- `ews_attribution_asof`: `date`, `compare_date`, `lag`, `indicator_id`, `kind`, `dimension`, `group`, `rank`, `delta_numerator`, `delta_denominator`, `contribution`, `share_of_change`, `base_value`, `prior_base_value`, `total_change`
- `ews_attribution_history`: `date`, `compare_date`, `lag`, `indicator_id`, `kind`, `dimension`, `group`, `rank`, `delta_numerator`, `delta_denominator`, `contribution`, `share_of_change`, `base_value`, `prior_base_value`, `total_change`
- `thresholds`: `threshold_set_version`, `threshold_set_sha256`, `indicator_id`, `rule_id`, `status`, `kind`, `metric`, `op`, `value`, `requires`, `text`, `calibration_status`
- `governed_status_history`: `date`, `indicator_id`, `computed_status`, `governed_status`, `override_active`, `override_expiry`, `override_reason_code`, `override_note`, `cfp_trigger` (D-142)
- `explanations_asof`: `explanation_id`, `date`, `indicator_id`, `computed_status`, `explanation_text`, `label`, `explanation_state`, `drafter`, `model_id`, `prompt_template_version`, `payload_hash`, `output_hash`, `checks_passed`, `checks_json`, `fallback_text`, `rejected_draft`, `error`, `explanation_version`, `reviewed`
- `explanations_history`: `explanation_id`, `date`, `indicator_id`, `computed_status`, `explanation_text`, `label`, `explanation_state`, `drafter`, `model_id`, `prompt_template_version`, `payload_hash`, `output_hash`, `checks_passed`, `checks_json`, `fallback_text`, `rejected_draft`, `error`, `explanation_version`, `reviewed`
- `explanation_checks_summary`: `check`, `n`, `n_failed`
- `review_queue_asof`: `item_id`, `run_id`, `date`, `indicator_id`, `name`, `computed_status`, `prior_status`, `value`, `prior_value`, `rule_fired`, `thresholds_applied`, `top_driver`, `attribution_ref`, `overall_state`, `escalation_tier`, `sla_hours`, `sla_due`, `requires_2lod_approval`, `comment_required`, `explanation_id`, `explanation_state`, `explanation_text`, `explanation_label`, `ai_draft_hash`, `review_state`, `last_decision`, `last_reviewer`, `approval`, `approver_id`, `explanation_version`, `final_explanation_text`, `governed_status`, `override_expiry`, `sla_met`, `n_decisions`
- `review_queue_history`: `item_id`, `run_id`, `date`, `indicator_id`, `name`, `computed_status`, `prior_status`, `value`, `prior_value`, `rule_fired`, `thresholds_applied`, `top_driver`, `attribution_ref`, `overall_state`, `escalation_tier`, `sla_hours`, `sla_due`, `requires_2lod_approval`, `comment_required`, `explanation_id`, `explanation_state`, `explanation_text`, `explanation_label`, `ai_draft_hash`, `review_state`, `last_decision`, `last_reviewer`, `approval`, `approver_id`, `explanation_version`, `final_explanation_text`, `governed_status`, `override_expiry`, `sla_met`, `n_decisions`
- `review_log`: `seq`, `log_id`, `timestamp_utc`, `event_type`, `item_id`, `run_id`, `as_of_date`, `indicator_id`, `entity_scope`, `value`, `prior_value`, `computed_status`, `rule_fired`, `thresholds_applied`, `attribution_ref`, `threshold_set_version`, `assumptions_version`, `ai_draft_ref`, `final_explanation_text`, `explanation_version`, `edited_by_human`, `reviewer_id`, `reviewer_role`, `decision`, `reason_code`, `comment`, `decision_timestamp_utc`, `governed_status`, `override_expiry`, `justification`, `approver_id`, `approval_timestamp_utc`, `escalation_tier`, `escalated_to`, `cfp_stage_recommended`, `cfp_stage_declared`, `notification_refs`, `sla_due`, `sla_met`, `synthetic`, `record_hash`, `prev_hash`
- `ratios_timeseries`: `date`, `lcr_regulatory`, `lcr_oap`, `lcr_l1_fair_value`, `lcr_reserve_balance_requirement`, `lcr_l1`, `lcr_l2a`, `lcr_l2b`, `lcr_adj_l1`, `lcr_adj_l2a`, `lcr_adj_l2b`, `lcr_l2_cap_excess`, `lcr_l2b_cap_excess`, `lcr_unadjusted_excess`, `lcr_adj_l2_cap_excess`, `lcr_adj_l2b_cap_excess`, `lcr_adjusted_excess`, `lcr_excess_deducted`, `lcr_caps_binding`, `lcr_binding_excess`, `lcr_hqla`, `lcr_outflows`, `lcr_inflows`, `lcr_inflows_capped`, `lcr_inflow_cap_binding`, `lcr_addon`, `lcr_net_before_oap`, `lcr_tnco`, `lcr`, `lcr_n_findings`, `lcr_unexplained_records`, `nsfr_regulatory`, `nsfr_rsf_adjustment`, `nsfr_asf`, `nsfr_rsf_lines`, `nsfr_derivatives_rsf`, `nsfr_rsf_before_adjustment`, `nsfr_rsf`, `nsfr`, `nsfr_asf_-1`, `nsfr_asf_0`, `nsfr_asf_0.5`, `nsfr_asf_0.9`, `nsfr_asf_0.95`, `nsfr_asf_1`, `nsfr_rsf_0`, `nsfr_rsf_0.05`, `nsfr_rsf_0.15`, `nsfr_rsf_0.5`, `nsfr_rsf_0.65`, `nsfr_rsf_0.85`, `nsfr_rsf_1`, `nsfr_unexplained_records`, `wstwf`, `stwf_unweighted`, `wstwf_1.a`, `wstwf_1.b`, `wstwf_1.c`, `wstwf_1.d`, `wstwf_2.a`, `wstwf_2.b`, `wstwf_3.a`, `wstwf_3.b`, `wstwf_3.c`, `wstwf_4`, `avg_wstwf_estimate`, `avg_wstwf_quarters`
- `band_comparison`: `parameterization`, `band_inflation`, `sample`, `horizon`, `n_banded`, `coverage`, `coverage_target`, `exceed_below_lower`, `exceed_rate`, `kupiec_lr`, `kupiec_pvalue`, `kupiec_reject_5pct`, `mape`, `bias`, `median_rel_band_width_pre_stress`
- `backtest_metrics`: `segment`, `horizon`, `n_forecasts`, `mape`, `bias`, `n_banded`, `coverage`, `coverage_target`, `exceed_below_lower`, `exceed_rate`, `kupiec_lr`, `kupiec_pvalue`, `kupiec_reject_5pct`, `escalate`, `sample`
- `forecast_projection_summary`: `scenario`, `horizon_days`, `lcr_day0`, `min_lcr`, `day_of_min`, `date_of_min`, `internal_target`, `first_day_below_target`, `first_day_below_100pct`, `lcr_end`, `nsfr_end`, `nsfr_end_day`, `first_day_shortfall`, `min_nsfr`, `nsfr_target`, `first_day_nsfr_below_target`
- `ilst_headline`: `as_of`, `scenario`, `survival_pre`, `survival_post`, `net_stressed_need_30d`, `buffer`, `surplus`, `status`, `binding`
- `ilst_buffer`: `scenario`, `regime`, `need_measure`, `net_stressed_need_day30`, `net_stressed_need_peak`, `peak_day`, `external_need`, `internal_need`, `need`, `buffer` (governing figure, D-141), `buffer_monetizable_30d`, `surplus`, `status`, `buffer_discounted_value`, `surplus_discounted_value`, `buffer_basis`, `buffer_before_concentration`, `concentration_excluded` (D-159; these two appear after the next `ilst` run), `as_of`, `binding`
- `ilst_buffer_concentration`: `scenario`, `limit_id`, `dimension`, `group`, `non_exempt_value`, `buffer_total`, `share_of_buffer`, `limit_value`, `utilization`, `excess`, `excluded`, `status`, `approval_state`, `treatment`, `escalation`, `citation`, `attribute_source`, `as_of`
- `daily_run_gates`: `date`, `gate`, `status`, `seconds`, `detail`
- `limits_asof`: `date`, `limit_id`, `label`, `dimension`, `metric`, `metric_definition`, `direction`, `unit`, `metric_value`, `limit_value`, `utilization`, `headroom`, `status`, `approval_state`, `owner`, `approval_date`, `escalation`, `citation`, `related_ewis`, `note`
- `limits_ewi_map`: `indicator_id`, `limit_id`, `limit_label`, `dimension`, `metric`
- `audit_summary`: `event_type`, `n_records`, `chain_verification`
- `model_inventory`: `inventory_id`, `component`, `module`, `classification`, `sr26_2_mapping`, `sr10_6_anchor`, `owner`, `validator`, `status`, `limitations`, `compensating_controls`, `linked_issues`
- `issues_log`: `issue_id`, `category`, `closes_when`, `type`, `severity`, `title`, `description`, `source`, `status`, `owner`, `remediation_plan`, `target_date`, `compensating_controls`, `linked_inventory`
- `interim_controls`: `control_id`, `label`, `description`, `linked_issue`, `linked_inventory`, `parameter`, `evidence`, `sr26_2_basis`, `exit_criterion`, `status`
- `control_matrix`: `framework`, `reference`, `element`, `control_implemented`, `module`, `tests`, `log_events`, `status`, `gap`
