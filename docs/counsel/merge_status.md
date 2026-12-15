# Merge status: counsel-owner-items + EUC workbook branch

Plain-English summary: notes kept while combining branch `counsel-owner-items` (head
2704e7a) with the EUC workbook branch `origin/claude/project-thread-a4hkpo` (head
54e27f3) on branch `combined-counsel-euc`. Updated after each step.

## Step 1: merge (done)

`git merge --no-ff origin/claude/project-thread-a4hkpo`. Four conflicts, resolved:

| File | Resolution |
|---|---|
| `docs/decisions.md` | Both sides kept, in number order: EUC D-128 to D-130 follow D-127 in the Step 4 section, then the counsel sections D-140 to D-159 (gap D-131 to D-139). D-58 was corrected on both sides; the merged entry keeps the EUC wording (fuller) and adds that the same correction is recorded under register Q-011 (D-153). |
| `docs/interim_controls.csv` | EUC IC-01 row (comma fix "sign-off: both to be recorded (D-129)") plus our IC-02 row. Parses with 10 columns on all 3 rows. |
| `docs/reading_the_code.md` section 6 | Our text (parameters moved to `reference/regulatory_parameters.csv`) kept, since the EUC text described the state before the move; the D-58 note now names both corrections. |
| `src/liquidity_ews/config.py` | Our logic (Table 1 percentages from `regulatory_parameters.csv`) with the EUC comments ("Row 4", "Category IV below $50bn ..."). Diff against `counsel-owner-items` is comment lines only. |
