# Decisions

Where the spec (`docs/spec/`) or the regulation leaves a point open, this file records the choice made (steps 2 and 3) and the reason. Code refers to these entries by number.

## Canonical vocabulary (`vocab.py`)

The FR 2052a instructions give no single literal encoding for enumerated values (spec 01 §7 item 2). The same value is spelt differently in the body text, in Appendix II and in Appendices VI–VIII.

- **D-01 Product.** The full PID, e.g. `I.A.1`. It is unambiguous across tables, and all three mapping tables use it.
- **D-02 Sub-Product.** The Appendix II-a spelling as given in `products.csv`, including the source typo "Rehypothecateable". Variants such as "Unsettled (Forward)", "Rehypothecatable – Unencumbered", "FRFF" and "External Cash Transaction" are aliases, handled in `SUB_PRODUCT_ALIASES`. II-a is the normative list.
- **D-03 Counterparty.** The short forms in `counterparty_types.csv` (`GSE`, `PSE`, `MDB`, `Debt Issuing SPE`). These are what Appendix VI and II-b's own table use. The long forms used in the NSFR/STWF CSVs ("Government Sponsored Entity" …) are aliases, so a NSFR rule and a LCR rule compare the same stored value.
- **D-04 Collateral class / maturity buckets.** The Appendix III codes and the Appendix IV-a labels as given in the reference CSVs.
- **D-05 Flags.** `Y` / `N` for Treasury Control, Internal, Unencumbered, Rehypothecated, Trigger and Netting Eligible. All three mapping tables use this form. "Yes", "True" and "1" are aliases. `Converted` is `True`/`False`, following `field_values.csv`.
- **D-06 Risk Weight** is stored as a decimal fraction (0.2 = 20%), because NSFR filters are written as `LE:0.2` / `GT:0.5`.
- **D-07 NULL** is an empty cell. There are no sentinel strings.
- **D-08 Dashes and whitespace.** En and em dashes are normalised to `-` before alias lookup. LCR product names in `lcr_mapping.csv` differ from `products.csv` only by en dashes (S.L.3–S.L.5).
- **D-09 Validation never rewrites data.** A non-canonical alias is reported as `E_NOT_CANONICAL` with the canonical value. `schema.normalize_frame` is the explicit opt-in that rewrites aliases, and it emits `W_NORMALIZED` for each change.

## Buckets and thresholds

- **D-10 Bucket day bounds.** "Day N" is T+N calendar days. Yearly buckets use the 365-day convention of `maturity_buckets.csv`: `>= 1 Yr <= 2 Yr` is 365–730, `>5 Yr` starts at 1826, and there is no leap-day adjustment. `Open` is (0, 0), counts as ≤ 30 days (§249.31(a)(4), App VI fn2) and is `OPEN` for NSFR/STWF. `Perpetual` has no day range and is never ≤ 30 days. "Six months" is the Day 180 boundary (spec 03 §14.D). STWF buckets: `LE_30D` includes Open, `D181_365` includes the 180–270 day buckets, and `Perpetual`/≥ 1 year are outside the STWF horizon.
- **D-11 Threshold edges.** Average wSTWF is compared in USD billions. "$75bn" tests are `>= 75` and "$50bn" tests are `>= 50`, following the rule text ("$75 billion or more", "$50 billion or more"; 12 CFR 249.1(b)(1), 249.30(c), 249.105(b)). So **exactly $50bn** makes a Category IV firm subject to LCR/NSFR at 70% and puts it in Appendix IV-b group 2. IV-b itself is silent on the equality case. Below $50bn, Category IV is "not subject": the adjustment percentages are `None`, never 0.
- **D-12 Category III consolidated subsidiaries.** A Category III depository-institution subsidiary of a Category III firm with ≥ $75bn wSTWF gets 100% (249.30(c)(2)). This is expressed through `is_consolidated_sub_of_cat3_ge75`.
- **D-13 Reporting frequency** follows the FR 2052a Submission Summary:
  - Cat I/II and Cat III ≥ $75bn: daily T+2.
  - Cat III < $75bn: monthly T+2.
  - Cat IV: monthly T+10 calendar days.
  
  The LCR calculation frequency is separate: daily for I–III, month-end for IV (249.10(a)).
- **D-14 Bucket tailoring** is enforced only when the firm *elects* to aggregate ≥ 1 year maturities (`aggregate_long_buckets`). Granular reporting is always permitted, so a firm that does not elect is not in error.

## Schema and validation (`schema.py`)

- **D-15 Mandatory fields** follow `fields.csv` `required`. Product-level reliefs written in the field definitions are applied:
  - Unencumbered on unsettled I.S.
  - Rehypothecated on unsettled O.S.
  - Collateral fields on products where collateral is not applicable.
  
  O.S.8 is in no II-b list (spec 01 §8 item 6), so the Counterparty field stays mandatory there. The generator reports the securities lender's type.
- **D-16 Duplicate rows.** Rows identical in every non-numeric field must be aggregated (Appendix I). Risk Weight is treated as a key, not an amount. Duplicates are a warning (`W_DUPLICATE_ELEMENT`), not an error, because the data are still usable.
- **D-17 Extensions.** `record_id` (`<table>-<6 digits>`, unique per snapshot) and `counterparty_id` are **not FR 2052a fields**. `schema.to_fr2052a_shape` drops them. `counterparty_id` exists only on tables with a Counterparty field. It must be NULL when Counterparty is NULL and on Retail / Small Business rows, which are aggregated, so a single-name id is meaningless there.

## Generator (`synth.py`, `storage.py`)

- **D-20 Position book, not redraws.** Positions persist between days:
  - Term items roll down the ladder and are re-issued at maturity with a fresh tenor drawn from the segment's tenor range.
  - Open balances follow a log random walk with drift, weekday and month-end seasonality and idiosyncratic noise.
  - All balances mean-revert to a drifting trend (speed 0.02/day, half-life about 35 business days). Without this, frequently rolled items such as 1–7-day interbank funding behave as unbounded random walks.
  
  Initial residual maturities are drawn from the *stationary* distribution of a roll ladder (a size-biased tenor, then a uniform residual). Without that, the first months drift as the ladder converges.
- **D-21 Cash is explicit.** Every flow moves the Federal Reserve balance (I.A.3), and a treasury rule closes the loop:
  - BAU: reserves stay within 85–120% of target by buying or selling AFS Treasuries.
  - Stress: reserves may fall to 55% of target. The rest of the shortfall is met 80% by selling AFS HQLA (Treasuries, then agency MBS) and 20% by borrowing. Borrowing is FHLB 14–60d, discount window O.S.6 1–28d, and triparty repo of agency MBS 7–30d.
  
  If discount-window capacity is exceeded, the run fails loudly rather than producing an inconsistent balance sheet. A severity of about 3 or more may do this.
- **D-22 Encumbrance is derived** from claims on owned securities: own-asset repo, securities lent, collateral swaps, derivative VM and IM. Encumbered amounts appear in I.A.7 with type and effective maturity, and I.A.1 is reported net of them. Loans pledged to FHLB / discount window carry Encumbrance Type and Effective Maturity Bucket on their I.U/I.S rows, and I.A.2 capacity is net of what has been drawn. Re-used reverse repo collateral is reported `Unencumbered = N` with the effective maturity of the matched repo.
- **D-23 Stress episode.** The episode occupies the last `window_business_days`, ramping to full intensity over 5 days. Severity scales everything and 0 disables the episode. It includes:
  - cumulative deposit run-off: FSE 25%, non-financial non-operational 16%, operational 6%, uninsured retail 8%, small business 6%;
  - wholesale funding non-roll of 30–60% at maturity (by segment), with new tenors shortened by 50–80%;
  - commitment draws;
  - derivative payables ×(1+2s) and collateral calls ×(1+4s);
  - higher VM posted, downgrade-trigger amounts and disputes;
  - a 0.15%/day fall in securities prices;
  - the borrowing and encumbrance response of D-21.
  
  Run-off persists after the shock because it is applied to the trend.
- **D-24 counterparty_id.** Synthetic ids come from per-type pools (e.g. `NFC-0001`) with Zipf-like weights, so that single-name concentration (EWI-15) is measurable. The ids are NULL for Retail/Small Business. They are NOT FR 2052a fields.
- **D-25 One reporting entity.** The consolidated BHC is the only reporting entity. Internal = N on every record. The products that require an internal counterparty (S.L.1/2/7/8 and S.I.5) name the bank subsidiary in Internal Counterparty. The legal-entity master in `firm.yaml` drives the affiliate tokens of the mapping tables.
- **D-26 Monthly-only items daily.** S.B, S.L.7–9 and the FX table are generated **every day**, although a Category III < $75bn firm files monthly and is relieved from S.FX. The data serve daily internal monitoring, so step 3 and step 4 need them daily. Treat this as an internal dataset that is a superset of the filing.
- **D-27 Storage.** Snapshots are written as CSV, because Parquet would need pyarrow, a new dependency. Columns are in fixed order with `\n` line endings, and amounts are rounded to cents before writing. Same seed means byte-identical files. The manifest stores the SHA-256 of each file plus a per-snapshot hash over the ordered `table:hash` lines. `generate` refuses to overwrite existing snapshots unless asked.
- **D-28 Products not generated** (the manifest lists them with reasons):
  - O.W.5 Covered Bonds: U.S. BHCs have no covered-bond framework.
  - O.W.13 Government Supported Debt: TLGP has expired.
  - S.L.6 LCR and S.L.10 NSFR: reported results that step 3 computes.
  - S.I.6: Category IV only.
  - O.S.6 appears only when the stress needs discount-window funding.
  - Sub-product "Covered Federal Reserve Facility Funding" (CFRFF) is not generated, because those facilities are closed.
- **D-29 Amount units.** Amounts are USD millions, or millions of the native currency for the few EUR/GBP/JPY items. The FX rates used for diagnostics are fixed constants (`synth.FX_RATES_USD`).

## Rule evaluator (`rules.py`)

- **D-30 Fail loudly.** Every one of the 458 rules is parsed when first used. Unknown named sets, tokens, columns, products, counterparty or collateral literals, and sub-product literals invalid for every product of the rule all raise `RuleParseError`. The one exception is `EXCEPT` literals that cannot occur: LCR001 excludes "Currency and Coin" from I.A.1, which has no sub-products, and that is accepted as harmless. A blank factor is allowed only where the spec defines it: LCR171–173 and NSFR DERIVATIVES/ADJUSTMENT rows. Their weighted amount is NaN and they are counted, not dropped.
- **D-31 NULL semantics.** LCR dialect (spec 02 §14): `{ANY}` includes NULL, and `{ANY} EXCEPT X` keeps NULL. NSFR/STWF dialect (spec 03 §12.2): `NOT_IN:` lets NULL through, so NULL counterparty on O.W is treated as wholesale; `IN:` does not. Numeric `LE:`/`GT:` never match NULL.
- **D-32 Config-dependent tokens.**
  - `NSFR_ENTITY` and `FR_Y15_FIRM` resolve to the configured reporting entity.
  - `{AFFIL_US_DI_SUBJECT_TO_LCR}` and `{AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR}` resolve from the legal-entity master.
  - `reporting_entity_type=DEPOSITORY_INSTITUTION` resolves from entity types.
  - `CID=MATCHES_COUNTERPARTY` is a consistency note, not a filter.
- **D-33 Output shape.** One row per (rule, matched record) with:
  - the record attributes;
  - the amount field and amount;
  - factor and weighted amount;
  - an `unsecured_excess` for `MIN(Maturity Amount, Collateral Value)` rules, which step 3 routes per spec 02 §15.4;
  - MMA treatment, NSFR derivative role/sign, and STWF item/column;
  - `active` / `superseded_by`.
  
  Caps, add-on, unwind netting, derivative netting and ratio assembly are left to step 3.
- **D-34 Precedence.** The only within-component precedence in the spec is NSFR-002 (capital-eligible O.W.11/12) over NSFR-024/NSFR-036 (spec 03 §14.C). The losing match is kept with `active = False`. Overlap resolutions:
  - `precedence`;
  - `distinct_amount_fields`, for the LCR unwind tables (App VI (7)–(9)), which read Maturity Amount and Collateral Value of the same record;
  - `distinct_roles`, for NSFR DERIVATIVES rows that feed different §249.107 inputs, e.g. NSFR-102 and NSFR-112 on S.DC.2;
  - `unresolved`, a potential double count, which the tests require to be absent in generated data.
- **D-35 Coverage reasons.** Unmatched records are never dropped. Each is assigned exactly one reason:
  - `table_not_mapped` or `product_not_mapped`;
  - `outside_horizon`: LCR > 30 days on flow tables, STWF ≥ 1 year;
  - `not_wholesale_funding`: STWF retail;
  - `appendix_v_double_count`: I.A.2 loans pledged as capacity, mapped via I.U/I.S;
  - `not_hqla`: owned non-HQLA securities in LCR;
  - `open_maturity_no_inflow`: open-maturity assets in LCR;
  - `derivative_collateral_via_sdc`: NSFR I.A.7 VM/IM, captured by S.DC rules;
  - `unmatched`: everything else, which is a mapping gap to review.

## Diagnostics

- **D-40 Rough ratios** (`diagnostics.py`, calibration only):
  - rough LCR = (HQLA_L1 + HQLA_L2A + HQLA_L2B weighted) / (OAP × (outflows − min(inflows, 75% outflows)));
  - rough NSFR = ASF / (RSF adjustment × RSF).
  
  There are no Level 2 caps, no unwind adjustment, no maturity-mismatch add-on, no excess-collateral routing and no derivatives (§249.107). Non-USD amounts use the fixed synthetic FX rates. The 75% inflow cap is kept because without it the measure is meaningless.

## Step 3: shared conventions (`common.py`)

- **D-41 FX.** Non-USD amounts are converted with the fixed synthetic rates of `synth.FX_RATES_USD` (D-29), in every engine, the ladder and the projection. A production run would take the calculation-date rates; the rates are one dictionary so that the change is one line. Reason: the data are synthetic and reproducibility (same inputs, same ratio) matters more than market realism.
- **D-42 Intragroup.** Records with Internal = Y whose Internal Counterparty is a consolidated entity of the reporting group are excluded from LCR outflows and inflows (§249.32(m), §249.33(i)) and reported as an info finding; the generated firm has none at the consolidated level (D-25). In the projection they are held static (no consolidated cash).
- **D-43 Municipalities for VRDN structures** are treated as non-financial wholesale entities when a rule asks for "non-financial wholesale". They are not financial sector entities under §249.3, and App VIII lists them with the non-financial counterparties.

## Step 3: LCR (`lcr.py`)

- **D-44 Under-collateralised secured transactions.** App VI rules of the form `MIN(Maturity Amount, Collateral Value)` give the secured part. The uncovered excess (`Maturity Amount − Collateral Value`) is routed by counterparty to the unsecured category the rule text would use for the same counterparty: funding → §249.32(h) (FSE (h)(2) 100%; non-financial wholesale (h)(1)(ii)(A) 40%; retail §249.32(a)), operational deposits (h)(3)/(h)(4); lending → §249.33(c)/(d). Basis: §249.32(j)(2) and §249.33(f)(2) treat only the collateralised amount as secured; spec 02 §15.4. Switch `LcrOptions.route_unsecured_excess` (default on); when off, a warning reports the amount left out.
- **D-45 Firms not subject to the LCR** (Category IV below $50bn wSTWF, §249.1(b)(1)) get `regulatory = False`, OAP `None` in the config and an *internal LCR-equivalent* computed at 100% so that monitoring still works; every output carries the flag and an info finding. Reason: the EWS needs a ratio, but presenting it as the regulatory LCR would be wrong.
- **D-46 Open collateralised operational deposits.** App VI (j)(1) rows include O.D.4/O.D.7 and carry the generic "open = day 1" add-on tag. §249.31(a)(4) excludes operational deposits from the open-maturity-is-day-1 rule, so the engine overrides the tag for those products (spec 02 §15.7). Draft code had applied day 1; fixed and tested.
- **D-47 Unwind (§249.21(f)) scope.** The adjusted excess HQLA unwinds secured funding, secured lending and asset exchanges maturing within 30 days through App VI tables 7–9 (Maturity Amount and Collateral Value of the same record). Collateralised derivative transactions are **not** unwound: S.DC has no maturity field, so "matures within 30 days" cannot be tested. Reported every day as `UNWIND_NO_DERIVATIVES`. Effect: on the generated data the 40%/15% caps do not bind with or without derivatives (L2 share ~33% of HQLA), so the approximation does not change the ratio.
- **D-48 Later-of maturity for re-used collateral (§249.31(a)(3)).** For secured lending whose collateral has been re-used (Effective Maturity Bucket filled), the add-on day is the later of the lending's own day and the onward pledge's day; if the onward pledge ends beyond day 30, the record leaves the 30-day window. The draft kept such records on the lending's own day and also applied the rule to unsecured-excess lines via their bracketed origin cite; both fixed and tested.
- **D-49 Maturity mismatch add-on (§249.30(b)).** Computed as written: for each day k = 1..30, the cumulative weighted outflows minus the cumulative weighted (uncapped) inflows of the categories listed in §249.30(b)(1)–(2) (App VI rows carry the add-on tag `Y` / `Y_OPEN_DAY1` / `N`); add-on = max(0, largest net cumulative maturity outflow) − max(0, net cumulative maturity outflow on day 30). FR 2052a buckets within 30 days are single days, so each record sits on its own day; open maturities count on day 1 (§249.31(a)(4)) except operational deposits (D-46); re-used collateral uses the later-of day (D-48). The day-by-day table is output as `lcr_mma`.
- **D-51 Cash items in process of collection (I.U.7)** have no App VI table. They are payable on presentation, not contractual lending payments, so the supplementary rule SUPP-LCR-018 assigns §249.33(h) "other inflows" at **0%** (flagged JUDGMENT). The alternative (§249.33(d), 50%/100%) would raise inflows by a few hundred million.
- **D-52 Unsettled and forward asset purchases** are not counted as HQLA before settlement (§249.21(b) "held … as of the calculation date"); SUPP-LCR-020 records them as informational.
- **D-53 OAP.** Read from `FirmConfig` (Table 1 of §249.30: 100% Cat I/II and Cat III ≥ $75bn or consolidated sub, 85% Cat III < $75bn, 70% Cat IV ≥ $50bn, not subject below). The transition period of §249.30(c)(5) after a category change is **not** implemented; a change takes effect on the next calculation.
- **D-54 Foreign central bank borrowing (§249.32(k)).** The jurisdiction's own LCR rate is a config map (`LcrOptions.foreign_central_bank_rates`); when absent, the §249.32(j)(1) rate for the collateral is used with an assumption finding. The generated firm has none.

## Step 3: unmapped records (`reference/supplementary_rules.csv`)

- **D-50 Supplementary rules.** Every record that matches no Fed mapping row gets one row in `supplementary_rules.csv` (same columns as the mapping CSVs plus `rationale`). The Fed-derived CSVs are never edited. 59 rows: 52 are `INFO` (informational, not an LCR/NSFR/STWF item; e.g. gross derivative values captured through the net 30-day derivative lines, Appendix V double counts, collateral disputes, encumbered-asset analytics), 8 are scored: SUPP-LCR-018 (D-51), SUPP-NSFR-001 retail O.D.15 90% (§249.104(c)(1)), -002 retail reciprocal not fully insured 50% (§249.104(d)(7)), -003 unfunded term margin 5% (§249.106(a)(2)), -004 firm shorts 6–12 months 50% (§249.104(d)(10)), -005 firm shorts ≥ 1 year 100% (§249.104(a)(2)), -006 reserve balances ≥ 6 months 0% (§249.106(a)(1)(vi)), -007 encumbered cash < 6 months 0% (§249.106(c)(1)(i)). The evaluator raises `INFO_RULE_CONFLICT` if an INFO row matches a record that a scored rule also matches. Result on all 250 generated dates: **0 unexplained records**.

## Step 3: wSTWF (`stwf.py`)

- **D-58 STWF item 1.d** (brokered sweep deposits; §217.406 Table 1) has no maturity column in the FR Y-15 weights; all its amounts get the Category 1 weight 0.25 (spec 03 §13 [JUDGMENT]), and amounts beyond 1 year are reported (`STWF_1D_BEYOND_1Y`).
- **D-59 Average wSTWF.** §249.3 / FR Y-15 use the average of four quarter-end values. The engine computes the daily wSTWF and provides `rolling_average` over the history as a proxy; the *category thresholds* still use the configured `avg_wstwf_bn` in `firm.yaml`, not the proxy, so the OAP/RSF adjustment never flips on daily noise.

## Step 3: NSFR (`nsfr.py`)

All divergences between the rule text and FR 2052a Appendix VIII are switches in `NsfrOptions`; the **default follows the rule text** and every active switch is reported as a finding (`APPENDIX_VIII_SWITCHES`).

- **D-60 DFC top-up.** §249.107(b)(6) gives default-fund contributions a flat 85% RSF; the "higher of 85% or the asset's RSF" applies to IM ((b)(7)). App VIII T106–T109 apply the 15% top-up to IM and DFC together. Encumbrance Type "Derivative IM and DFC" does not separate the two, so the rule-text default applies the top-up to the IM share of T104+T105 (`DFC_TOPUP_IM_SHARE`). `dfc_topup="appendix"` gives App VIII.
- **D-61 Excess VM provided** (§249.107(b)(3)): VM posted beyond the derivative liability keeps the RSF factor of the asset provided; App VIII has no term. The factor is taken from the collateral class (an approximation: maturity of the posted security is not on S.DC).
- **D-62 Agent-cleared customer derivatives** count only to the extent on balance sheet (§249.107(a)); `agent_cleared_on_balance_sheet` (default False, a firm fact).
- **D-63 Segregation** alone is not encumbrance (§249.106(c)(3)); App VIII does not exclude it. Default treats segregation-only encumbrance as unencumbered.
- **D-64 Interest payable / receivable** follow §249.104(d)(1)/(e) and §249.106(a)(3)(ii) (payable re-weighted at 50% where the rule text gives it) instead of App VIII T43 0% / T71 50% (`INTEREST_RULE_TEXT`, 12 records on the as-of date).
- **D-65 CFRFF secured by own-issued securities** should stay in the NSFR (§249.108(b)); App VIII excludes all CFRFF and no rule-text mapping exists, so such records raise a warning. The generated firm has none (D-28).
- **D-66 Failed settlements** (Forward Start Bucket = Open on trade-date items) remain weighted as trade-date items; the 5-business-day limit of §249.104(e)(1)/§249.106(a)(1)(v) cannot be tested from FR 2052a (warning `FAILED_TRADES_AS_TRADE_DATE`).
- **D-67 S.B.5 / S.B.6 balance-sheet adjustments** are routed to the NSFR line of their Product Reference / Collection Reference; S.B.5 uses Maturity Amount, S.B.6 Market Value (carrying value) when reported. An adjustment that cannot be routed is excluded with an error finding (§249.102).

## Step 3: forecast (`forecast/`)

- **D-70 Ladder.** Contractual cash flows by calendar day 0..H (H ≤ 365, default 90). Range buckets that start within the horizon are spread evenly over their days and flagged (`spread = True`); exact-day buckets are placed on their day; the part beyond the horizon is one "beyond" row. Forward-starting items are placed at the forward-start bucket. Stocks (I.A), contingent items without a contractual date and gross derivative / collateral analytics are excluded and listed with the reason (`ladder_excluded`). The **behavioural adjustment** is a separate component (`demand_reversal`, `open_runoff`, `rollover`, `commitment_draw`) so that contractual + behavioural = the projection's cash, and the follow-on stress-testing engine can replace the behavioural part without touching the contractual one.
- **D-71 Assumptions table** (`config/assumptions/behavioural_assumptions.csv`, version `2026.12-v1`, owner/approval columns). Two scenarios: **BAU** (illustrative run-off/rollover rates, flagged DESIGN CHOICE pending owner review) and **REG_STRESS**, whose `LCR_RATE` rows reuse each record's own Part 249 rate from the as-of LCR (the 90-day value = min(1, multiplier × rate)). The table is validated on load (version match, rates in [0,1], one matching row per record).
- **D-72 Committed facilities purchased (I.O.4)** give **no inflow** within 30 days in REG_STRESS (§249.33(a)(3); 12 CFR 252.35(a)(5)(iii)); the loader rejects a stress row that would.
- **D-73 Cash and survival.** Net cash goes to reserves. A reserve deficit is covered by selling unencumbered Level 1, then 2A, then 2B pro rata at the regulatory haircut; if those are exhausted reserves go negative (`shortfall_usd`), the projected LCR can become negative, and the first such day is reported as the survival horizon (`RESERVES_NEGATIVE`). The ratio after that day is mechanical, not meaningful.
- **D-74 Static items.** Intragroup records, forward-starting records, stock tables other than cash/sold/released collateral, and supplemental tables are held constant (like-for-like).
- **D-75 Maturity profile.** Default `stationary`: each balance keeps its bucket (maturing business is replaced like-for-like), which is the "flat balance sheet" of spec 04 B.2.3 and keeps the BAU projected LCR equal to the actual. `ageing` lets buckets roll down and is information only.
- **D-76 Deposit baseline.** Same-weekday median of the last 4 log balances + EWMA drift (α 0.10), empirical 5–95% residual bands from a rolling 250-day window, no look-ahead; < 60 observations → assumptions-table fallback flagged `insufficient_history`; monitoring flag after 2 consecutive business days below the 1-day 5% band. All of it reproducible with MEDIAN / PERCENTILE.INC / EXP in Excel.
- **D-77 Backtest.** Vintages are stored per origin, segment and horizon (1, 5, 20, 30 business days). Reported: MAPE, bias, two-sided coverage of the 5–95% band, and a Kupiec proportion-of-failures likelihood-ratio test of the **lower-tail** exceedances (actual below the 5% band) against the nominal 5% — the lower tail is the one that matters for a deposit outflow warning. Escalation when coverage < 80% or > 98%.
- **D-78 Calibration.** With caps, add-on and unwind the full history gives BAU LCR mean 115.5% (range 106.7–122.8%) and BAU NSFR mean 111.8%; stress LCR minimum 99.0%. These are inside the target ranges, so the generator was **not** retuned (determinism unchanged).
