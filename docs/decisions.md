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

## Step 3 extension: ILST (`ilst/`)

- **D-80 Illustrative parameters.** Every shock parameter, haircut, daily cap, settlement lag, management-action capacity, survival target, concentration limit and internal ratio target in `config/ilst/*.yaml` and `config/forecast.yaml` is **illustrative**. None is calibrated to firm data, and every file carries `illustrative: true` and `approval_status: DRAFT`. Before use they need calibration and approval by the firm: CRO approval of the stress-test assumptions (12 CFR 252.35(a)(7)(ii)) and independent review (252.34(d)). Each ILST output repeats this note (`ILST_ILLUSTRATIVE`), and the validation report raises it as finding F-ILST-CAL (HIGH).
- **D-81 Exclusive record ownership.** Every flow-table record is owned by exactly one behavioural module, or is `contractual_only` or `excluded`, and the reason is recorded in `ilst_record_map`. A module changes only the records it owns, so "contractual + Σ modules = stressed flow" holds exactly and nothing is shocked twice (tested). Ownership is as follows:
  - O.D → deposit_decay;
  - O.W / O.S → wholesale_rollover;
  - I.U / I.S / I.O flows → inflow_rollover;
  - facility products → facility_drawdown;
  - downgrade / MTM / deliverable items → collateral_triggers;
  - consolidated intragroup → excluded, because it has no consolidated cash (D-42);
  - affiliates outside the consolidation scope and forward-starting items → contractual only.
  
  Reason: the owner asked for contractual run-off to stay separate from the behavioural shocks. Exclusive ownership is the simplest structure under which that separation can be checked.
- **D-82 Collateral release not modelled.** When secured funding is not rolled, the collateral it releases is **not** added back to the monetisable HQLA pool. Reason: this is conservative, and FR 2052a does not link the O.S record to the I.A security pledged. Reported as the assumption finding `ILST_COLLATERAL_RELEASE`.
- **D-83 Funding and monetisation rules.**
  - Funding is need-driven: the position is brought back to zero on any day it is negative, and nothing is raised ahead of need.
  - Each channel has a daily cap on *cumulative* market value from `start_day + settlement_lag_days`. Capacity not used on one day carries forward, but the cap is never exceeded.
  - Sale and repo of the same asset class share one pool.
  - Channels are drawn in priority order.
  - PRE = HQLA monetisation only. POST = HQLA monetisation plus the funding actions, with HQLA sales ranked at priority 50 (`hqla_sale_priority_post_action`), so that in the POST view repo and FHLB come before outright sales.
  - Survival horizon ("time-to-wall") = the first day 0..365 on which the cumulative position (opening liquidity + cumulative stressed flows + cumulative proceeds) stays negative after every channel has delivered what its cap and pool allow. If there is no such day it is reported as `>365`.
  
  Reason: this is the most common reading of a survival horizon, and it is reproducible day by day in Excel.
- **D-84 Reg YY buffer: text and need measure.** The rule text was fetched from eCFR on 2026-12-11 ("up to date as of 12/09/2026") and is quoted in `ilst/buffer.py`, so it is VERIFIED, not from memory. The need is "the difference between the amount of its cash-flow need and the amount of its cash flow sources" over 30 days (252.35(b)(2)).
  - Need and sources = the PRE-action stressed flows (contractual + behavioural) through day 30, before monetisation. Monetisation draws on the buffer itself, and management actions are not buffer assets.
  - `need_measure: day30` is the cumulative need on day 30, following the rule wording. `peak` is the largest cumulative need within the 30 days. Both are always reported, with the finding `BUFFER_PEAK_ABOVE_DAY30` when the peak is larger. The default was `day30` until D-140 made it `peak`.
  - Buffer = unrestricted cash + Σ market value × (1 − the scenario's monetisation haircut), per (b)(3)(iii). The part monetisable within 30 days under the scenario's caps is reported beside it (`BUFFER_NOT_MONETISABLE_30D` when smaller), per (b)(3)(iv). Since D-141 the surplus is measured on the lower of the two.
  - HQLA pledged to a central bank or FHLB with no credit extended counts as unencumbered ((b)(3)(ii); `include_pledged_undrawn_hqla`).
  - Committed lines purchased (I.O.4) give **no value within 30 days** in any scenario ((a)(5)(iii)). The schema rejects a configuration that would give them value.
  - Diversification ((b)(3)(v)): exemption is decided **per collateral class**. Only cash and Appendix III A-1-Q to A-5-Q (U.S. Treasury, U.S. agency, U.S. government guaranteed) and G-1-Q to G-3-Q (U.S. GSE) are exempt. Non-U.S. sovereign, MDB and central-bank classes in L1_OTHER / L2A are not exempt. The non-exempt buffer value of any asset class above `concentration_limit` (25%, illustrative) raises `BUFFER_CONCENTRATION`. The settings flag `diversification_exempt` may be true only for a class made up entirely of exempt collateral classes; otherwise the configuration is rejected. A first cut marked L1_OTHER / L2A exempt as a whole and was corrected. Single-issuer concentration inside a class is not tested, because FR 2052a has no issuer field.
  - Binding scenario = the one with the smallest surplus.
- **D-85 IHC variant (252.157(c)(2)).** Selected when `FirmConfig.entity_type` is an IHC.
  - Need = external need + internal need. Internal need = max(0, the largest cumulative net intragroup outflow on any day 0..30).
  - Intragroup = records with Internal = Y whose counterparty is outside the consolidation scope.
  - Intragroup flows secured by highly liquid assets (L1 / L2A / L2B collateral) count as neither external nor internal ((c)(2)(iv)(D)).
  - The generated BHC has no affiliate flows. An IHC run on such data reports `IHC_NO_INTRAGROUP_DATA`, and the variant is tested on a hand-built ladder.
  - The 14-day U.S. branch / agency buffer ((c)(3)) is out of scope because there are no branch data.
- **D-86 (see reconciliation below).**
- **D-87 Open deposits on day 0.** The contractual ladder places non-maturity deposits on day 0 (Open = demand, D-70). The deposit_decay module reverses that amount and replaces it with the decay curve. The 30-day waterfall therefore shows a large negative `contractual` line and a large positive `deposit_decay` line (e.g. −136bn / +112bn in COMBINED on 2026-12-10). Reason: it keeps the contractual view, which the owner asked to keep separate, identical to the forecast ladder. The behavioural line is then the deposits that stay.
- **D-88 Management actions** (`config/ilst/actions.yaml`, a separate layer).
  - Repo of L1 in all scenarios. Repo of L2A in IDIOSYNCRATIC only, because markets are assumed frozen in MARKET_WIDE and COMBINED.
  - FHLB and discount-window draws use the undrawn lendable value of **non-HQLA** collateral pledged (I.A.2). This avoids double counting with the buffer, which already includes pledged-undrawn HQLA.
  - Asset sales of non-HQLA securities: 25% haircut, 3-day lag.
  - "Wholesale issuance curtailment" is implemented as **curtailment of wholesale re-lending**: maturing non-financial wholesale loans are not re-lent from day 5. Curtailing the firm's *own* issuance would reduce cash, not raise it. The issuance side is already in wholesale_rollover (failure to roll).
  - Every action is its own waterfall line, in the POST layer only.
- **D-89 Reverse stress.**
  - The multiplier m scales every behavioural module of the scenario: rates become min(1, m × rate) and collateral amounts become m × amount. Contractual flows, opening cash and the monetisation parameters are not scaled.
  - Rates saturate at 100%, so a breaking point may not exist below `multiplier_max` (20). It is then reported as `>20` (`NOT_REACHED`).
  - Bisection runs to tolerance 1e-4, and both bracket ends are verified.
  - The binding driver is module(m) − module(0) through the wall day (or day 30 for the buffer). Raw module adjustments would make deposit_decay look like an inflow because of D-87.
- **D-90 (see audit log below).**
- **D-91 Downgrade triggers by notch.** O.O.13–O.O.16 (collateral required) and O.O.9–O.O.12 (loss of rehypothecation rights) are cumulative by notch in FR 2052a. The configured notch selects exactly one product (notch 4 = "change in financial condition"), so notches are never summed. Collateral is posted evenly over `posting_days` from `downgrade_day`. Open deposits flagged Trigger = Y run off at `trigger_deposit_runoff` on the downgrade day, and only when notches > 0. O.O.8 MTM collateral is spread over days 1–30 × `mtm_collateral_share`. S.DC.13/15/16 deliverables fall on day 1 × `required_deliverables_share`.

## Step 3 extension: controls (`controls/`)

- **D-86 Reconciliation units and tolerance.**
  - Data are USD millions with two decimals; non-USD amounts are converted at the fixed FX rates (D-41).
  - The tolerance is one **cent** in absolute US dollars: a check fails when |engine − independent| × 1,000,000 > 0.01, i.e. 1e-8 in data units.
  - The independent side reads the raw CSVs with the `csv` module and computes in `Decimal` (precision 50). Engine floats are converted exactly with `Decimal(float)`.
  - Float noise on the largest totals is about 1e-9 USD mn ($0.001). That is far below the tolerance, but close enough that a float-only comparison would not be safe.
  - Ratios are compared at 1e-9 absolute.
  - Result over all 250 dates: 2,327,590 checks, all pass, max |variance| $0.000057.
- **D-92 What the reconciliation takes from the engine.** Only the *assignment* of a record to a rule or line is taken from the engine (the mapping step, tested separately). Amounts, FX, factors (read from the mapping CSVs), weighting, aggregation, caps, unwind, add-on day table, TNCO, ASF / RSF, §249.107 T-values and ratios are all re-performed independently. Three NSFR derivative terms are taken from the engine: the IM / DFC top-up share, the excess-VM RSF and the agent-cleared IM RSF. Their inputs are classification-dependent (D-60 to D-62), and the T-value inputs behind them *are* re-aggregated. Also checked:
  - engine-scored records missing from the raw snapshot ("phantom" records);
  - completeness by count and amount per table and product;
  - row counts against the manifest;
  - ladder + excluded = raw maturity amount per flow table.
- **D-93 Publication gate and overrides.**
  - `ratios` writes LCR / NSFR outputs only when the reconciliation passes. Otherwise it writes `publication_status.json` = BLOCKED, logs RECONCILIATION + THRESHOLD_BREACH + PUBLICATION, and exits with code **3**.
  - An override (target `RECONCILIATION:<date>`) needs a reason code, a justification, an expiry not in the past, and an approver different from the actor (maker-checker). It changes the publication status to PUBLISHED_UNDER_OVERRIDE. The computed status stays FAIL in the log, and the governed value is recorded beside it.
  - Overrides can be revoked; the revocation is a new record, nothing is edited.
- **D-90 Audit log design and its limit.**
  - The log is a JSONL file under `<data>/audit/`. Each record has the B.3.5 fields (reviewer / approver / escalation fields are present and null, ready for step 4), plus `details`, `prev_hash` and `record_hash` = SHA-256 of the canonical JSON (sorted keys, compact separators) of every other field.
  - `audit_head.json` anchors the last seq and hash, so truncation of the tail is detected. Appends use an exclusive `fcntl` lock and refuse to write when the head anchor and the file disagree.
  - Large content (config files at registration, diffs) is stored by hash in `blobs/`.
  - **Limit:** the log is tamper-evident, not tamper-proof. Someone able to rewrite the whole file *and* the anchor consistently is not detected. Production needs WORM storage or external anchoring of the head hash (control-matrix gap 4).
- **D-94 Events logged automatically.**
  - ENGINE_RUN for ratios / forecast / backtest / ilst / reconcile, with snapshot hash, git SHA (+dirty), config and assumption hashes and an outputs hash.
  - ASSUMPTION_REGISTERED / ASSUMPTION_CHANGE (unified diff, actor, reason, version) whenever a governed file (mapping CSVs, firm.yaml, forecast.yaml, behavioural assumptions, ILST configs) differs from its last registration. A change without `--reason` is flagged `unattributed`, and a content change without a version bump is flagged `version_unchanged`.
  - THRESHOLD_BREACH for LCR / NSFR < 100% (BREACH), below the internal targets of `forecast.yaml` (TARGET: 110% / 105%), ILST survival below target, buffer shortfall, and reconciliation failure.
  - OVERRIDE / OVERRIDE_REVOKED, RECONCILIATION, PUBLICATION and VALIDATION_RUN.
- **D-95 Lineage** (`trace`). Lineage starts from a metric: `lcr.hqla | lcr.outflows | lcr.inflows | lcr.line:<id> | lcr.paragraph:<cite> | nsfr.asf | nsfr.rsf | nsfr.rule:<id> | nsfr.derivatives | ilst:<SCENARIO>[:<module>[:<days>]]`. It returns the rule ids, the snapshot record ids with amounts (optionally the raw CSV fields), the post-aggregation steps (caps, RBR, OAP) and the snapshot and file SHA-256s.
  - Record sums equal the reported number for additive metrics (tested).
  - HQLA lists holdings before caps, with the cap steps.
  - Derivative T-value inputs are not additive to the derivatives RSF, and the trace says so.

## Step 3 extension: independent challenge (`validation/`)

- **D-96 Sensitivity conventions.**
  - Rate shocks are relative and capped at 1: f′ = min(1, f(1 ± 10%)).
  - NSFR ASF moves through the *unstable share*: f′ = max(0, 1 − (1 − f)(1 ± 10%)). A run-off shock then moves LCR and NSFR consistently. The result is asymmetric: rates already at 100% cannot rise, and 0% ASF items gain ASF under the favourable shock (−10%: +8.3pp LCR versus −4.2pp for +10%).
  - HQLA haircut shifts move |factor| by ∓5pp within [0, 1] and keep the sign of deduction lines (HQLA pledged out). A first version shifted negative factors the wrong way and was fixed. Level 1 cannot go below a 0% haircut, so −5pp on L1 is a no-op for the LCR.
  - NSFR RSF factors are regulatory weights, not market haircuts, so haircut shifts leave them unchanged.
  - ILST haircuts shift by the same pp on the scenario's monetisation classes.
  - OAP / category switch = avg wSTWF $80bn (Cat III ≥ $75bn, OAP and RSF adjustment 85% → 100%).
  - The App VI / VIII switches are the existing `LcrOptions` / `NsfrOptions`.
  - Expected direction: an adverse shock never improves LCR, NSFR, survival or surplus, and a favourable shock never worsens them.
- **D-97 Validation independence and grading.**
  - The validator never reads first-line outputs or edits first-line configuration. It reruns the public engine API, uses the Decimal reconciliation path and recomputes the backtest. It does share the code base: limitation V-LIM-01, finding F-INDEP (MEDIUM).
  - Component classification (model / deterministic calculation / tool) is the project's reading of the SR 26-2 model definition recorded in spec 04 A.4.1. The ratio engines are deterministic calculations. The ILST behavioural modules, buffer, reverse stress, projection and deposit baseline are models.
  - Grading:
    - failed benchmark → HIGH;
    - failed stability → MEDIUM;
    - backtest failures outside the stress window → MEDIUM (the bands are too narrow);
    - backtest failures inside the stress window → LOW (expected for a BAU baseline; it is the EWS signal);
    - a single sensitivity turning the buffer surplus into a shortfall → HIGH, or removing > 50% of it → MEDIUM;
    - a single sensitivity taking LCR / NSFR below 100% → MEDIUM;
    - uncalibrated ILST parameters → HIGH.
  - Limitations are pulled from this file by keyword (approximation, not implemented, not testable, judgment, illustrative, proxy, scope, pending, ...).

## Step 4: early-warning indicators, explanations, review workflow, governance

- **D-98 Indicator set and inputs.** All 25 catalogue indicators (`reference/indicators.csv`) are computed per date from the snapshot and the engines (`liquidity_ews.ews.metrics`); EWI-X1..X4 (CDS spread, share price, ratings / outlook, negative press) come only from the optional manual CSV `data/inputs/market_indicators.csv`. Absent manual input gives status `NOT_PROVIDED`, never GREEN, and is listed in `ews_overall.not_green_not_computed`. EWI-07 / EWI-20 use the ILST (PRE actions): buffer coverage, survival horizon per scenario and the buffer surplus of the shortest-survival scenario. Legal-entity dimension not implemented (single consolidated entity in the synthetic data); S.L.6 / S.L.10 reported-ratio comparison not possible (not generated).
- **D-99 Status logic.** Rules per indicator are level or trend rules in `config/thresholds.yaml` (versioned, hashed, labelled ILLUSTRATIVE - UNCALIBRATED, DRAFT). Severity BREACH > RED > AMBER > GREEN; the worst fired rule wins; `N/A` when a needed metric is missing (insufficient history). BREACH is reserved for LCR / NSFR < 100% actual or projected where the firm is subject (lcr_subject / nsfr_subject); for a firm not subject it downgrades to RED with a note. Since D-142 a Reg YY buffer shortfall on approved ILST parameters is also a BREACH. Overall state per spec B.3.6: any BREACH -> BREACH (tier 3); any RED or 3+ AMBER in one main category -> RED (tier 2); any AMBER -> AMBER (tier 1); else GREEN. `cfp_stage_declared` is always empty: the system never declares a CFP stage.
- **D-100 Attribution.** Every flagged or status-changed indicator-date is decomposed versus t-1 and t-5 by table, product, counterparty type, currency and maturity bucket. Additive metrics: contribution = change of the group. Ratios N/D: first-order term dN_g/D0 - N0 dD_g/D0^2 per group, with the second-order remainder reported as an explicit `(residual)` row so contributions + residual = change exactly; top 5 groups per dimension plus `(other groups)`. Attribution is hashed (`attribution_ref`, B.3.5).
- **D-101 EWI-19 excludes non-maturity deposits** (Open-bucket O.D) from the contractual gap: otherwise demand deposits put the whole balance on day 1 and the indicator is permanently red. Setting `ewi19_exclude_non_maturity_deposits`.
- **D-102 EWI-22 significant currencies exclude the reporting currency** (setting `fx_include_reporting_currency: false`); USD coverage is kept as an informational metric. With no foreign currency above the 5% significance level the indicator is GREEN with `n_significant_currencies = 0` - vacuously; this is a known limitation of the synthetic book (EUR / GBP below 5%).
- **D-103 Threshold tuning (placeholders, not calibration).** A first full-history run at the catalogue values left the synthetic firm AMBER or RED on almost every business-as-usual day (overall RED on 144 of 225 pre-stress days; EWI-14/15/16/18/20/25 amber or red on 146-250 days because the synthetic BAU sits inside the catalogue bands; `docs/evidence/ews_*_catalogue_thresholds.csv`). Only the rules marked TUNED in `config/thresholds.yaml` were moved, each to just outside the observed BAU range (LCR amber 115% -> 110% = the forecast internal target; EWI-02 z-score -2/-3 -> -3/-4; EWI-05 15% -> 10%; EWI-14 85% -> 95%; EWI-15 HHI 0.20/0.25 -> 0.245/0.27; EWI-16 25%/35% -> 35%/40%; EWI-18 20%/30% -> 48%/55%, rollover 15% -> 30% red (15% kept as amber); EWI-20 amber 90 -> 50 days; EWI-21 doubling counts only above 1% of HQLA; EWI-23 disputes rising counts only above 0.1% of HQLA, VM USD 1bn -> 500mn; EWI-25 trapped 20%/30% -> 30%/40%). The data were not changed. After tuning: pre-stress GREEN 182 / AMBER 35 / RED 8 days; stress window AMBER 3 / RED 20 / BREACH 2 (`docs/evidence/ews_*_tuned.csv`). The pre-stress REDs are EWI-11 (2026-09-01), EWI-02 / EWI-09 (2026-10-19/20) and an LCR dip in 2026-10-26..30 (LCR 106.7-109.5%, z-score <= -4). These are fitted to synthetic data and are **not** a calibration to the firm's risk tolerance (ISS-09).
- **D-104 Deposit-baseline band widening (interim compensating control IC-01).** `baseline.band_inflation` m >= 1 multiplies both empirical band offsets away from the point forecast (lower' = lower - (m-1)|lower|, upper' = upper + (m-1)|upper|); m = 1.25 is the smallest value on a 0.05 grid for which pre-stress coverage >= 90% at every horizon (1.00-1.20 fail). An additional 1% lower quantile (`extreme_q`) feeds the RED band-breach rule of EWI-09 / EWI-11. The validation check criterion (coverage in [0.80, 0.98] and Kupiec p >= 0.05) was **not** changed: Kupiec still rejects at 1/5/20 days, now for too few exceedances. Logged as ASSUMPTION_CHANGE (control_id IC-01) with the label "interim compensating control / conservative parameterization pending empirical backtesting against actual deposit outflow data", acknowledged and approved in the reviewer sign-off data (synthetic), and recorded in the model inventory (MI-06) and issues log (ISS-04).
- **D-105 Projection in history runs.** The BAU roll-forward is flat by construction (D-75), so projected LCR / NSFR equal actual; recomputing it for 250 dates cost ~4 extra minutes. History runs therefore skip it (`projection.in_history: false`); `daily-run` and `ews --date` compute it for the as-of date (day 30). Projected-breach rules are evaluated wherever the projection exists.
- **D-106 Explanation layer.** The drafter sees only an allow-listed JSON string (indicator definition, current / prior value, status, rule fired, thresholds, aggregated attribution, forecast / ILST summary, previous explanation, reviewer comments); a deny-list scan rejects record- or counterparty-level keys and identifier-like values. Output is text in an `ExplanationRecord` (frozen dataclass of text and references); nothing reads it back into a calculation. C3: every number in the draft must match a payload number (as a ratio, x100 or absolute, within half a unit of the last quoted digit; dates, indicator / rule ids, FR 2052a codes and CFR references are stripped first); the stored status must be stated and no other status word used except the stored prior status; any FR 2052a code, counterparty type, currency or maturity bucket named must be among the attribution groups (or in the indicator name / attribution base); the label must be present; CFP / approval / threshold-change recommendations are rejected. The label is added by the system: "AI-drafted; not reviewed" for the API drafter, "System-drafted (template); not reviewed" for the template. The Anthropic drafter (optional `anthropic` extra, `ANTHROPIC_API_KEY`) uses model `claude-opus-5-5` (configurable via `--model` / `LIQUIDITY_EWS_EXPLAIN_MODEL`), effort medium, and the server-side refusal fallback (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`); a refusal, API error or empty answer is a failed draft. It was tested only with a stub client.
- **D-107 Review workflow.** Event-sourced from the audit log; no state file. Decisions by 1LoD only; approvals by a different 2LoD user; 2nd line approves overrides and every decision on a RED / BREACH item (B.3.7 C4); a written comment is required for RED / BREACH. An approved override writes an `OVERRIDE` record with target `EWS:<indicator>`, effective from the item date to the expiry; the computed status is never changed and the governed status is reported beside it. A rerun request invalidates that run's results for the as-of date (other items of the date show `RERUN_REQUESTED`); the original records stay. SLA clock: publication at 22:00 UTC on the as-of date (`config/review.yaml`), due after 8h / 2h / 1h for tiers 1 / 2 / 3. Identities are self-declared placeholders (ISS-06). The stress-window decisions in the shipped audit log are synthetic examples (`details.synthetic = true`).
- **D-108 Governance registers.** Model inventory, issues log (with MRI-01 OPEN) and interim controls live in `controls/registers.py` and are written to `docs/*.csv`; the validation report and workbook read the same objects, so the wording is identical everywhere. SR 10-6 paragraph references are limited to spec 04 A.2.1; the SR 10-6 stress-testing paragraphs are not recorded there and are not cited (UNVERIFIED).

## Step 4: Excel workbook (`workbook/`)

- **D-109 Workbook design: Python is the system of record.** The workbook holds the FR 2052a records, the engine's rule assignments per record (rule line, rate key, component, amount field, amount weighted, MMA day) and the rates, and recomputes the LCR, NSFR and wSTWF aggregation with live formulas (SUMIFS / SUMPRODUCT / INDEX-MATCH over the data tabs and the Rules / Config inputs). Rule matching itself is not re-implemented in Excel (it is not expressible cleanly in spreadsheet formulas); it is covered by the rule tests and the engine's independent Decimal reconciliation. The engine is re-run for the as-of date to obtain record-level rows (deterministic; checked against the logged `ratios_timeseries.csv` row, any difference is shown on Metadata).
- **D-110 Rate keys.** Every data row carries a rate key that resolves to one Rules row: the rule id; the route key (XS-...) for routed unsecured excess (D-44); `<rule>*RT` for the interest rule-text factors (D-64); the base rule for routed S.B.5 / S.B.6 adjustments (§249.102). The build fails unless every row's Rules rate equals the engine rate; a record-specific engine rate (e.g. §249.32(k)) would get an engine-resolved key `<rule>@<rate>`.
- **D-111 Reconciliation tolerance.** Amounts are USD millions; $0.01 = 1E-08 in sheet units; ratios / percentages 1E-10; counts exact; text exact. No rounding before comparison. Observed largest amount difference 5.8E-11 (2026-12-10) and 6.1E-11 (2026-10-01); no line needs a wider tolerance.
- **D-112 Recalculation and cached values.** LibreOffice headless (`soffice --convert-to xlsx`) recalculates a copy; results are read back, checked (zero error cells, LCR / NSFR vs engine, Reconciliation = PASS) and written into the original file as cached values (`<v>`), leaving styles, protection, charts and names untouched; `fullCalcOnLoad` makes Excel recalculate on open. Without LibreOffice the workbook is written without cached values and the recalculation tests skip.
- **D-113 Live-formula proof.** Two what-ifs on a copy: Config category III -> I, and +10 pp on the largest LCR outflow line and the largest NSFR RSF line. The engine side applies the same change at the source (`FirmConfig.category`; the mapping rule's factor via `rules.load_rules`), so every engine path (incl. S.B adjustment routing) sees it. A first attempt that patched only the evaluation matches missed the adjustment routing (NSFR 98.99% vs Excel 98.98%); the source-level patch matches exactly.
- **D-114 Record links on the row-number column.** LibreOffice turns hyperlinked cells into rich-text cells, which made COUNTIF over the record-id column ~8x slower (22 s vs 3 s recalculation); the link to the FR2052a record therefore sits on column A of the data tabs.
- **D-115 What the workbook shows as engine output.** wSTWF USD amounts (the wSTWF engine keeps no native amount), ILST daily flows, forecast flows and paths, EWS statuses and registers are engine output (styled purple); formulas recompute their last steps (cumulative gaps, survival horizon, need, surplus, binding scenario) and these are reconciled too. Behavioural assumptions and ILST shock parameters are shown input-styled with the note that the engine configuration is the system of record.

## Counsel changes (`docs/counsel/`)

Each entry implements one CHANGE item of the liquidity counsel register (`docs/counsel/liquidity_counsel_register.md`, entry named in brackets). Citations come from that register entry or from the rule text in `docs/spec/`. Counsel's confidence and any "recommended reading, not settled law" label are repeated here. Progress is in `docs/counsel/changes_status.md`.

- **D-140 Reg YY buffer need measure: peak by default (Q-055).** `config/ilst/settings.yaml` `buffer.need_measure` is now `peak`: the need is the largest cumulative net stressed need on any day 0..30, which is never below the day-30 figure. The day-30 figure stays reported (`net_stressed_need_day30`) as the literal rule measure, and `BUFFER_PEAK_ABOVE_DAY30` is kept. Counsel's basis: 252.35(b)(2) defines the need as "the difference between the amount of its cash-flow need and the amount of its cash flow sources" over the 30-day horizon, and does not say "peak"; day 30 is a defensible literal reading (the Board used "greatest daily cumulative" wording for the IHC internal need in 252.157(c)(2)(iv)(A) but not here), while (b)(1) requires the buffer to be "sufficient to meet" the need over the horizon, so peak is the conservative position. Counsel's confidence is Medium and the point is an interpretation: the 2014 preamble (79 FR 17240, III.C.9) was not retrieved. The choice is a stress-testing methodology choice for senior management approval under 252.34(c)(6)(i), with the resulting buffer size approved under 252.34(c)(6)(iv); both are open items for the firm and for confirmation with the Federal Reserve. The EWI-07 / EWI-20 need components are taken on the day the need is measured (the peak day under `peak`), so they still add up to the need. Effect on 2026-12-10: none, because the peak need equals the day-30 need in every scenario (peak day 30).
- **D-141 Reg YY buffer: governing figure and payment-services collateral (Q-057).** The surplus is now measured on the lower of the discounted value of buffer assets (252.35(b)(3)(iii)) and the part demonstrably monetisable within 30 days under the scenario's daily caps and settlement lags (252.35(b)(3)(iv)(B)): `buffer` in `ilst_buffer` is that governing figure, with `buffer_discounted_value`, `surplus_discounted_value` and `buffer_basis` beside it, and the finding `BUFFER_GOVERNED_BY_MONETISATION` when the 30-day amount governs. `BUFFER_NOT_MONETISABLE_30D` is kept. Setting `buffer.governing_value` (`config/ilst/settings.yaml`); `discounted_value` gives counsel's alternative reading (buffer = discounted fair value, monetisability a qualitative operational test). Counsel's confidence: High on the pledged-undrawn point (i), Medium on valuation (ii), which is an interpretation with no agency reading retrieved: the rule states no 30-day cap, but assets that the firm's own scenario caps show cannot be converted in time are hard to defend as meeting the need ((b)(1)). Also added, off by default: `exclude_payment_services_collateral` with `payment_services_sub_products` leaves out pledged-undrawn HQLA at the listed I.A.2 sub-products, as a conservative policy that aligns with the 12 CFR 249.3 "Encumbered" payment-services condition (not a Reg YY requirement: 252.35(b)(3)(ii) has no such carve-out). It stays off until the firm confirms which pledges support payment-services access (counsel's open item). The exclusion is applied when the ILST inputs are built, so the survival run and the buffer see the same inventory. The reverse-stress buffer solver and the validator's BM-07 check use the governing figure. Pledged-undrawn HQLA otherwise still counts (D-84). Effect on 2026-12-10: MARKET_WIDE and COMBINED buffers fall from 49,418.8 to 48,943.5 (the 30-day monetisable amount); COMBINED (binding) surplus 4,470.3 to 3,995.0; IDIOSYNCRATIC unchanged.
- **D-142 Reg YY buffer shortfall as a regulatory-minimum BREACH; overrides cannot downgrade a BREACH (Q-061).** The CFP triggers "must include failure to meet any minimum liquidity requirement imposed by the Board" (252.34(f)(2)(i)(C), as recorded in the register). Counsel's conservative reading is that the Reg YY buffer of 252.35(b) is such a requirement, alongside LCR below 1.0 (249.10(a)) and NSFR below 1.0 (249.100). Counsel's confidence is Medium: the term is undefined and no agency reading was retrieved; the alternative reading (only the quantitative ratio minimums) is recorded in the register. Implemented: (1) a new rule `EWI-07.B1` in `config/thresholds.yaml` makes a buffer shortfall (coverage below 100%) a BREACH, but only when the ILST parameters are approved (`ilst_parameters_approved` = 1, meaning no ILST file is marked `illustrative`); on the current DRAFT, illustrative parameters it is RED with the note that it must be assessed as a CFP trigger, as counsel advises for unapproved parameters. (2) The ILST run records a buffer shortfall with severity BREACH on approved parameters and RED otherwise, with the cites in the rule text. (3) The governed status can annotate but never downgrade a computed BREACH (`review.workflow.governed_value`); an override request is still recorded, and the governed-status table shows `override_note` and `cfp_trigger` (computed status = BREACH), so the CFP trigger is keyed to the computed, not the governed, status. The not-subject RED downgrade is unchanged (moot for this Category III firm). Open items for the firm: confirm the trigger set in the board-approved CFP (252.34(b)) and confirm with the Federal Reserve whether the buffer is a "minimum liquidity requirement". Effect: no ratio change; EWI-07 statuses unchanged while the parameters are illustrative.
- **D-143 Actual versus projected breaches (Q-062).** Every BREACH now carries a `breach_type` (indicator status and overall state): `ACTUAL_BREACH` (a calculated LCR or NSFR below 1.0, or a Reg YY buffer shortfall on approved parameters), `PROJECTED_BREACH` (only a projected ratio below 1.0, with the BAU roll-forward as the projection scenario) or `PROJECTED_BREACH_STRESS` (a projection under any other scenario). The severity stays BREACH (tier 3) for all three, so the status vocabulary of the review queue and the C3 explanation checks is unchanged: this is a field beside the status, a contained reading of counsel's "split BREACH into ACTUAL_BREACH and PROJECTED_BREACH". The overall `notify` text follows the type: actual = notification obligation (249.40(a): LCR "calculated to be less than the minimum" on a business day; 249.40(b)(2) plan after three consecutive business days; NSFR 249.110(a) within 10 business days); projected under BAU = escalate the same day for a documented notification determination (249.110(a) runs from the date "any event has occurred that would cause" the shortfall; a projected LCR is not a calculated LCR, so no 249.40(a) notification); stress projection = monitoring and CFP escalation only, no notification wording. The engine cannot tell whether a BAU projection is driven by events that have occurred; that determination stays with the reviewer. The status table also counts consecutive dates of actual breach per indicator (`consecutive_actual_breach_days`; snapshot dates are business days) and notes the 249.40(b)(2) plan from the third consecutive LCR day. Counsel's confidence: High for the LCR, Medium for NSFR projections (interpretation of "event has occurred that would cause"; preamble not retrieved). Counsel's reading that the 249.40(b)(2) three-day rule applies to a Category III daily calculator (the text refers to the period of daily calculation "under subpart F") is recorded as the engine's assumption. Counsel's open question on 2026-12-08: the engine's LCR that day is 100.08%, so 2026-12-07 (99.02%) and 2026-12-09 (99.96%) are not consecutive and the plan rule is not triggered in the synthetic history. Effect: no ratio change.
- **D-144 Regulation D reserve requirement deducted only from gross I.A.3 (Q-014).** §249.21(b)(1) and (f)(1) deduct "the amount of the reserve balance requirement under section 204.5 of Regulation D" from the level 1 and adjusted level 1 amounts, but FR 2052a I.A.3 is defined as Reserve Bank balances "less the reserve balance requirement as defined in section 204.5(a)(1) of Regulation D" (register Q-014, reporting treatment), so the engine deducting `reserve_balance_requirement_mn` again would count it twice. New firm setting `ia3_reported_gross_of_reserve_requirement` (default `false`): the engines (LCR level 1 and the ILST opening cash) deduct the configured requirement only when it is `true`; otherwise an info finding `RESERVE_REQUIREMENT_IN_IA3` says the requirement is embedded in I.A.3. `hqla["reserve_balance_requirement"]` is the amount actually deducted. I.A.4, Currency and Coin and non-withdrawable term deposits keep their treatment (counsel: AGREE). Counsel's confidence: High. Open item: confirm the firm reports I.A.3 net as instructed. Effect: none (the requirement is zero; 12 CFR 204.4(f) ratios are 0 percent per the register).
