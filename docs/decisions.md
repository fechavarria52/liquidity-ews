# Decisions

Where the spec (`docs/spec/`) or the regulation leaves a point open, this file records the choice made in step 2 and the reason. Code refers to these entries by number.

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
