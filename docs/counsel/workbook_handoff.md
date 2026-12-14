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
