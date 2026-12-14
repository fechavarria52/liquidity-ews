# Counsel changes: workbook handoff

Plain-English summary: the counsel changes on branch `counsel-changes` move some engine
outputs. The workbook (`src/liquidity_ews/workbook/`) is being rewritten on another
branch and was not edited here. This file lists, per change, what the workbook needs
so that its formulas and its Reconciliation tab still tie to the engine (Decision
D-109). Each entry names the sheet, the cells or formula and the exact change.

## Q-055 (D-140): need measure defaults to peak

- ILST sheet, buffer section, column F ("Need", BHC rows): the formula
  `=IF(C{r}="day30",D{r},E{r})` already follows the engine's `need_measure` (column C),
  so it picks the peak (column E) now. No formula change needed. Suggest relabelling
  the section note so it does not say "30-day need" as if it were the day-30 figure.

## Q-057 (D-141): governing buffer is min(discounted value, 30-day monetisable amount)

- ILST sheet, buffer section, column I: it holds the engine value `ilst_buffer.buffer`,
  which is now the governing figure, so column J (`=I{r}-H{r}`, surplus) still ties.
  The header "Buffer (HQLA after haircuts; engine)" is no longer accurate. Change it to
  "Buffer, governing (lower of discounted value and 30-day monetisable; engine)".
- Recommended addition (keeps the independent check meaningful): two more columns per
  scenario row from `ilst_buffer`: `buffer_discounted_value` and
  `buffer_monetisable_30d`, and make column I a formula `=MIN(Dv{r},Mv{r})` (where Dv
  and Mv are the new columns) when `buffer_basis` logic is
  `lower_of_discounted_and_monetisable_30d`, so the governing figure is recomputed
  rather than linked.
- `ilst_buffer.csv` has three new columns: `buffer_discounted_value`,
  `surplus_discounted_value`, `buffer_basis`. Any sheet that reads the CSV by position
  rather than by name needs checking.

## Q-061 (D-142): BREACH for a buffer shortfall; overrides cannot downgrade a BREACH

- `governed_status_history` (and any sheet built from `review.workflow.governed_status_table`)
  has two new columns: `override_note` and `cfp_trigger`. If the EWS / review sheet shows
  governed status, add `cfp_trigger` beside it and show `override_note` when not empty.
- EWI-07 has a new rule `EWI-07.B1` in `config/thresholds.yaml`; a sheet that lists the
  rules of each indicator from the threshold file picks it up by itself.

## Q-062 (D-143): breach types

- `ews_overall.csv` has a new column `breach_type` (after `overall_state`); `ews_status.csv`
  has `breach_type` and `consecutive_actual_breach_days`. The overall `notify` text for a
  BREACH now depends on the type. A sheet that shows the escalation tier should show
  `breach_type` beside the state and take `notify` from the engine, not from a fixed
  "249.40 / 249.110" label.

## Q-014 (D-144): reserve requirement deducted only from gross I.A.3

- Config sheet, row `rbr` (calc_sheets.py, "Reserve balance requirement", from
  `f.reserve_balance_requirement_mn`): the Level 1 formula should deduct
  `f.reserve_balance_deduction_mn` (the requirement if
  `ia3_reported_gross_of_reserve_requirement` is true, else 0), or add a Config row for
  the new flag and use `=IF(flag, RBR, 0)` in `lcr.rbr`. With the shipped zero
  requirement the two agree, so nothing breaks today.


## Q-035 (D-147): OAP / RSF adjustment transitions

No formula change is needed while no transition is configured (the shipped `config/firm.yaml` has `prior_pct` blank, so the applied OAP and RSF adjustment equal Table 1). If a transition is configured, the workbook's OAP and RSF adjustment inputs must take the applied percentage (`lcr oap`, `nsfr rsf_adjustment` in the engine summary), not a Table 1 lookup from category and wSTWF. Optional display: the engine summary now also has `oap_fully_phased`, `lcr_fully_phased`, `rsf_adjustment_fully_phased` and `nsfr_fully_phased`; a side-by-side cell would be `=HQLA / (oap_fully_phased * net_before_oap)`.

## Q-007 (D-148): S.B.6 amount field and unroutable adjustments

`workbook/calc_sheets.py` describes S.B.5 / S.B.6 as routed via their reference fields; no formula reads the S.B.6 field choice directly that I could find, and on the generated data the only S.B.6 reports Maturity Amount alone, so the tie is unaffected. If the workbook re-derives adjustment amounts, it should take S.B.6 from the referenced line's amount field (not Market Value by default) and include the new `ADJ-FB-*` fallback lines (RSF 100% for an asset increase, ASF 0% for a liability increase, ASF 100% on the negative amount for a liability decrease). The note text at calc_sheets.py line 439 could add: "unroutable adjustments take the conservative fallback of D-148".

## Q-011 (D-153): 180 - 270 Days bucket in FR Y-15 column C

The engine now assigns FR 2052a "180 - 270 Days" records to column C (91 to 180 days) instead of column D. The workbook's STWF_Data tab takes the column per record from the engine (purple, engine-assigned) and the weight from the Rules grid by rule, and the records now match the column C rules, so the wSTWF tab should still tie; this was not verified because the workbook tests were not changed. If any workbook formula or label maps buckets to columns itself, change "180 - 270 Days" from column D to column C. On 2026-12-10 the wSTWF moves from 61,389.4 to 62,633.3; any hardcoded expected value in workbook tests moves with it.

## Q-013 (D-154): dollar rolls secured by non-HQLA in item 4

Four supplementary STWF rules (`SUPP-STWF-004` to `-007`) are scored. If the workbook Rules grid lists only App VII rows, it needs these four rows (item 4, columns A to D, weights 1.00 / 0.75 / 0.50 / 0.25) so that a matched record finds its weight. No record matches them on the generated data, so the tie is unaffected today.

## Result of the final test run

The full suite, including `tests/test_workbook.py` (LibreOffice recalculation), passed
after all changes: 298 passed, 0 failed. So on the generated test history the workbook
still ties to the engine; the entries above are the formula changes needed only when the
new treatments meet data that triggers them (a configured OAP transition, unroutable
adjustments, failed receivables, Open brokered retail, Open fund shares, non-HQLA dollar
rolls). No workbook file was edited.

