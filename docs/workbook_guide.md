# Workbook guide for treasury reviewers

`2052a EUC <as_of>.xlsx` (the "2052a EUC") is the end-user-computing (EUC) front end of the `liquidity_ews` engine. Python is the
system of record: it writes the FR 2052a records, the engine's rule assignments, the rates and the assumptions into the
workbook, together with **live formulas that recompute the LCR, NSFR and wSTWF inside Excel**. The Reconciliation tab
proves that the Excel results equal the engine to the cent.

> **Synthetic data. All thresholds, shock parameters, haircuts, daily caps, behavioral rates and internal targets are
> illustrative and uncalibrated. Not for regulatory reporting.**

Build it with

```bash
PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10            # -> data/workbook/2052a EUC 2026-12-10.xlsx
PYTHONPATH=src python -m liquidity_ews workbook --date 2026-12-10 --proof    # plus the live-formula proof (about 1 min)
```

Prerequisites: the logged runs listed in `docs/report_tables.md` (ratios, backtest, forecast and ILST for the date,
ews, explain, review seed, daily-run). With LibreOffice installed the command recalculates the workbook headless,
checks for error cells, compares the Excel LCR / NSFR with the engine, requires Reconciliation = PASS (exit code 3
otherwise) and stores the computed values in the file, so the numbers also show in viewers without a calculation
engine and in Excel's Protected View. Excel recalculates on open in any case (`fullCalcOnLoad`).

## 1. Cell styles: input, formula, engine output

| Style | Looks like | Meaning |
| --- | --- | --- |
| Input | blue text on pale yellow | A value you may change for a what-if. The only unlocked cells. |
| Formula | black | Computed in this workbook. |
| Link | green | A formula that only pulls a result from another tab. |
| Engine output | purple on lavender | Written by the Python engine (system of record) as a value. Never edit. |
| Label | plain | Headings, cites, row keys (including numeric keys such as day numbers or NSFR factor buckets). |
| Check | PASS (green) / FAIL (red) | Control formula. |

The legend is repeated on the README tab.

## 2. The tabs

The tabs are numbered in the delivered file (Decisions D-128, D-164, D-168: Config is `02 Config`, right after README; Derivatives Data follows the NSFR tabs; Audit sits with the control tabs), for example `18 Source Rows`; the table below uses the short names the code uses. `src/liquidity_ews/workbook/tab_names.py` lists both.

| Tab | What it shows | How to read it |
| --- | --- | --- |
| README | Purpose, run identity (as-of date, EWS run id, input snapshot hash, code version, threshold-set version), legend, disclaimers, tab list with links. | Start here. The live reconciliation status is shown in the run-identity block. |
| Dashboard | Overall EWS state, its breach type (blank when not BREACH) and escalation tier; LCR, NSFR, HQLA, TNCO, ASF, RSF, wSTWF (links to the formula tabs through named ranges); ILST binding scenario, buffer surplus and survival horizons PRE / POST; open review items; reconciliation status; the 29 indicators with value, computed status, governed status, rule fired, top driver and review state, then the status before the deposit-baseline use limit, the use-limit flag, breach type, CFP trigger and override note (D-137); LCR / NSFR history chart with the 100% line and internal targets; projected LCR chart. | Status colors are conditional formats. "BELOW TARGET" compares with the Config targets. |
| Config | Category, entity type, average wSTWF, consolidated-subsidiary flag, reserve balance requirement, the flag "FR 2052a I.A.3 reported gross of the reserve requirement" and the deduction `=IF(flag, requirement, 0)` that the LCR Level 1 line uses (Q-014, D-144, D-133), internal targets (inputs); lookup key, OAP, RSF adjustment, applicability (formulas from the §249.30(c) / §249.105(b) table on the same tab); FX rates. At the foot, the user-entered limit fields (D-133 to D-135): A, the 252.34(g) limits LIM-01 to LIM-08 with framework owner and approval date; B, the buffer concentration limits BCL-01 to BCL-04, the treatment, the two override file paths and the statuses per scenario, dimension and group; C, the deposit-baseline use-limit settings beside the file values. Yellow cells start with the YAML values (blank stays blank); approval state, status, utilization, headroom, escalation shown, share, excess and exclusion are formulas; the check columns compare them with the engine (limits_asof, ilst_buffer_concentration), and the same results are on Reconciliation. | Change the category here to see the LCR / NSFR under another category. The engine reads only `config/limits.yaml` and `config/thresholds.yaml`: a limit typed here is a what-if until it is copied into the file (the check column then shows FAIL against the engine). NOT TESTED (no issuer data) is a finding, shown red, never a pass. |
| FR2052a | Every FR 2052a record of the as-of date (all 13 tables, Comments excluded). Columns D-F count the record's rows on the LCR / NSFR / wSTWF data tabs (formulas); G is the engine's other treatment (INFO rule, derivatives input, routed S.B adjustment, intragroup exclusion, coverage reason); H flags a record with no treatment at all. Every amount field is a formula: the record's rows on Source_Rows summed with SUMIFS and rounded to 0.01 (D-120); key fields are values. | The bottom of every trace. |
| Product_Map | How each FR 2052a product maps to the LCR, NSFR and wSTWF. A: per product, records on FR2052a and rows on each data tab (formulas) and the rules that can apply. B: every Appendix VI / VII / VIII and supplementary rule with its filters (product, sub-product, counterparty, collateral class, maturity, other fields), rate from Rules, records matched (engine) and data-tab rows (formula). | Start here to see why a product lands in a rule; filter section B by PID or rule id (D-119). |
| Record_Checks | One row per FR 2052a record, in the same row order as FR2052a. D-J: live Appendix checks of the record's fields (product in table, sub-product, Sub-Product 2, counterparty, collateral class, forward start, maturity bucket; OK / FAIL / n/a). K: Appendix result. L: number of source rows. M: largest gap between a reported amount and the `SUMIFS` of its source rows. N: tie-out (gap <= 0.005, D-118). O: overall. P-R: the record's amount total in the stored FR 2052a file vs the source-built amounts on FR2052a (D-120). | The bottom of the trace below the record. Every FAIL count is reconciled with the engine on Reconciliation (area "Traceability"). |
| Source_Rows | Every front-office row behind a record (synthetic position ids POS-..., derived rows CLAIM-...): blue inputs are codes, dates and facts as booking and settlement systems hold them (no liquidity classification); black formulas map them to the FR 2052a fields on Source_Mappings and compute the maturity buckets from the dates; then the unrounded amounts. "Same fields as its record" checks each row. Column A links to the record. | Filter by record id to see what a record is made of and how each field was derived (D-116, D-122). |
| Positions | The booking and settlement system extract: one line per position or derived row, with ids into the masters, product and desk codes, dates, trade facts and amounts. The raw input of the EUC (blue). | Source_Rows pulls every column from here by line id (D-127). |
| Customer_Master, Securities_Master, Collateral_Master | Synthetic front-office reference data: customers and retail pools with a customer type; securities with an asset type; collateral items behind positions (security or direct asset type, pledge purpose, encumbrance end date, flags). Also saved as CSV files in the folder next to the workbook. | Source_Rows points here by id; follow a collateral id to its security and asset type, then to Source_Mappings for the collateral class (D-124). |
| Source_Mappings | The Liquidity Risk mapping tables: product code to table, PID and sub-product; customer segment to counterparty; security type to collateral class; desk, accounting book, settlement, pledge purpose, insurance and other codes to their FR 2052a values; and the Appendix IV-a day table for buckets. | Change a mapping and watch the FR2052a field and the ratios move; Record_Checks column T then flags the records that no longer match the stored file (D-122). |
| Appendix_Lists | The FR 2052a Appendix I to IV lists the checks look up, with appendix and page: products by table and their requirements, sub-products, applicable counterparties, counterparty values, asset categories, maturity buckets, the firm's IV-b restricted buckets. | Labels copied from the reference CSVs; not inputs. |
| LCR_Data, NSFR_Data, Deriv_Data, STWF_Data | One row per record x rule line. Engine-assigned (purple): rule line, rate key, component, paragraph / encumbrance class, cite, amount field, MMA day. The amount the rule weights is a formula over the record's FR2052a cells (D-121), with the engine's amount and a PASS / FAIL check in the last two columns. Formulas: FX (Config), USD amount, rate (Rules, by rate key), weighted amount. | Column A links to the record on FR2052a. Filters are enabled. |
| Rules | All LCR, NSFR, wSTWF and supplementary rules (plus engine-derived lines: routed unsecured excess, interest rule text) with rate / factor, component, cite, paragraph, MMA tag; regulatory constants (0.6667, 0.1765, 75%, 5%, 85%, 15%); FR Y-15 weight grid; asset RSF factor by collateral class. | Column F is the single source of every rate the data tabs use. |
| LCR | HQLA (fair values, level amounts, reserve deduction, unwind, unadjusted and adjusted cap excess with MAX, HQLA), outflows and inflows by §249.32 / §249.33 paragraph, the 75% cap with MIN, the day-by-day §249.30(b) add-on table (days 1-30), OAP, TNCO and the ratio; then every rule line. | Every value is a formula; column C is the CFR cite. Category totals are checked against an independent total ("Check" rows, expect 0). |
| NSFR | ASF and RSF by factor (with independent totals), the §249.107 derivatives RSF step by step, RSF adjustment, ratio; every rule line. | Same layout. |
| wSTWF | Amount by FR Y-15 item and maturity column, weight grid, weighted amounts, total. | |
| Forecast | Projected LCR / NSFR summary (formulas over the paths), cash-flow ladder with contractual and BAU / REG_STRESS behavioral flows side by side (net and cumulative gaps are formulas), projected paths, the behavioral assumptions used (input-styled; the engine's assumptions file is the system of record), deposit-baseline bands before / after the widening. | |
| ILST | Per scenario, PRE and POST side by side: survival horizon (formula: first day with a negative closing position), net stressed outflows, monetization, closing positions; day-30 waterfall; Reg YY buffer section: need, the discounted value and the 30-day monetizable amount of the buffer assets (engine), the governing buffer `=MIN(discounted, monetizable)` under the setting `governing_value: lower_of_discounted_and_monetizable_30d` less any concentration exclusion, its basis, surplus, status and binding scenario (formulas; D-136); reverse-stress multipliers and monetization channels (engine); shock parameters (input-styled; `config/ilst/*.yaml` is the system of record). | |
| ILST_Daily | Daily cumulative waterfall, days 0-365, per scenario and layer. Engine: opening liquidity and the cumulative contractual / shock / action / channel amounts. Formulas: stressed net, monetization, position before monetization, closing position, wall flag. | |
| Indicators | Catalog (formula text, green / amber / red rules, regulatory hook); plain-words explanation of each formula (column E, from reference/indicator_plain_words.csv, D-131); value and status by formula (column T) from the metrics and the threshold rules, checked against the engine status before the deposit-baseline use limit (column X, D-161) in column U and on the Reconciliation tab; threshold rules with a fires? formula each; level and trend metrics (LCR and NSFR linked to their tabs, the rest engine values); every driver attribution row with a check that each attribution adds up to its total change (D-129). | |
| Indicator_History | Heat-map of statuses, 250 dates x 29 indicators, with the overall state and tier. | |
| Ratio_History | LCR / NSFR / wSTWF / HQLA / TNCO per date from the history run, the 100% line and the targets; chart source. | |
| Review | A: interim compensating control IC-01 (deposit band widening) with its sign-off status; B: review queue; B2: status detail, the overall state with its breach type and the engine's notify text, and per indicator the status before and after the deposit-baseline use limit, the use-limit flag, breach type, governed status, CFP trigger and override note (D-137); C: explanations with label state ("AI-drafted; not reviewed" / template), drafter, model id, check result, hashes; D: decisions, overrides (governed status beside computed status), approvals with timestamps and record hashes; E: blank sign-off block for the reviewer and the 2LoD approver. | Decisions in the stress window are synthetic examples. |
| Model_Inventory | SR 26-2 mapping of the quantitative components with the SR 10-6 pairing; the SR 26-2 footnote 3 AI scope statement; IC-01; the full inventory. | |
| Issues (shown as 30 Findings and limitations, D-188) | The open internal findings FND-01 (shared 1LoD / 2LoD code base) and FND-02 (consolidated-only dataset, standing; D-138) as banners; an at-a-glance table of the five categories (build or governance gap, pre-production limitation with action needed, open confirmation, pre-production limitation on synthetic data, accepted limitation) with what closes each; the register with each item's category and closes_when; validation findings; interim controls. | |
| Validation | Model Validation Summary: checks, sensitivities, outcomes, findings, limitations. | |
| Reconciliation | Every LCR / NSFR / wSTWF calculation line, every rule line, the add-on table, forecast and ILST figures, record counts and completeness: Excel vs engine, absolute difference, tolerance, PASS / FAIL; overall status at the top. | Must be PASS before any figure is used. |
| Audit | Hash-chain verification, head hash, record counts by event type, record extract. | |
| Metadata | Workbook version, code version, input and configuration hashes, named ranges, EUC controls. | |

## 3. Tracing a number

Example: the LCR on the Dashboard.

1. Dashboard `=LCR` is the named range `LCR` -> LCR tab, row "Liquidity coverage ratio = HQLA / TNCO".
2. HQLA is built in section 1 of the LCR tab (Level 1 = `SUMIFS` of LCR_Data weighted amounts with component
   `HQLA_L1`, minus the reserve requirement; caps written out with `MAX`). TNCO is section 6 (outflows - capped
   inflows + add-on, times the OAP from Config).
3. Each `SUMIFS` runs over LCR_Data. In a data row the weighted amount is `USD amount x rate`; the USD amount is the
   engine's amount times the FX rate from Config; the rate is `INDEX/MATCH` of the rate key on Rules.
4. Column A of the data row links to the FR 2052a record on the FR2052a tab.
   Below the record: every FR2052a cell is a formula over Source_Rows. Amounts are `SUMIFS` of the record's rows;
   descriptive fields are the record's first source row, where each FR 2052a field is mapped from a front-office
   code on Source_Mappings or computed from a date (D-122); a field that does not apply is `=""` (D-123).
   The same row on Record_Checks compares the fields and amounts with the stored file and tests its product, sub-product, counterparty, collateral class, forward start and
   maturity bucket against the FR 2052a Appendix I to IV lists on Appendix_Lists (Decisions D-116 to D-118).
5. In Excel, *Formulas > Trace Precedents* walks the same chain; section 7 of the LCR tab lists every rule line
   (SUMIFS by line id) and the Reconciliation tab compares each with the engine.

## 4. What-if analysis

Change a yellow cell; dependent formulas recalculate.

- **Category:** Config "Category" III -> I: the lookup key becomes `I`, OAP and RSF adjustment 85% -> 100%, LCR and
  NSFR fall (2026-12-10: LCR 100.59% -> 85.50%, NSFR 102.19% -> 86.86%).
- **A rate:** Rules column F, e.g. LCR101 (the largest outflow line) 40% -> 50% and NSFR-081 85% -> 95%
  (2026-12-10: LCR -> 95.93%, NSFR -> 98.98%).
- **A regulatory constant, an FX rate, the reserve requirement or a target.**

After a what-if the Reconciliation tab shows FAIL: the engine values are those of the logged run. That is expected
and is the signal that the workbook no longer shows the system-of-record figures. To make a change permanent,
change the engine configuration and re-run the engine. `--proof` (and the test suite) automates the two what-ifs
above: it edits a copy, recalculates it with LibreOffice and checks that Excel moves to exactly the value the Python
engine gives for the same change (category change via `FirmConfig.category`; rate change applied to the mapping rule
itself, so every engine path, including the S.B adjustment routing, sees it).

What the workbook does **not** recompute: the engine's rule matching (which rule a record hits, the amount field, the
unsecured-excess routing, the MMA maturity day, the wSTWF USD amounts, the ILST behavioral flows, the forecast flows
and paths, the EWS statuses). These are engine output and are styled as such. Editing the behavioral assumptions or
ILST shock parameters shown in the workbook does not re-run the forecast or the ILST.

## 5. Precision and tolerance

Amounts are USD millions, so one cent is 1E-08 in sheet units. Both Excel / LibreOffice and Python use IEEE double
precision; differences come only from summation order. The Reconciliation tab compares every amount without rounding
at 1E-08 (ratios and percentages at 1E-10, counts exactly, text exactly). On 2026-12-10 the largest amount difference
over 782 checks is 5.8E-11 (USD 0.000058) and on 2026-10-01 6.1E-11; no line needs a wider tolerance. LibreOffice
stores results with 15 significant digits in the file it writes, so values read back by other tools agree with the
engine to about 1E-15 relative.

## 6. EUC controls

- Distinct styles for inputs, formulas, links, engine output and checks, with a legend.
- Every tab is protected without a password: only input cells are unlocked. Column widths, row heights and filters stay
  usable. Unprotect (Review > Unprotect Sheet) only to investigate.
- Named ranges for key results: `LCR`, `NSFR`, `HQLA`, `TNCO`, `ASF`, `RSF`, `OAP` (and `RSF_ADJ`, `WSTWF`,
  `RECON_STATUS`, targets, tolerances; listed on Metadata).
- No macros (xlsx), no external links, no hidden sheets, rows or columns. Freeze panes, number formats, column widths
  and landscape fit-to-width print setup with a "synthetic data" footer on every tab.
- Functions: `SUMIFS`, `SUMPRODUCT`, `COUNTIF`, `COUNTA`, `INDEX`, `MATCH`, `MIN`, `MAX`, `ABS`, `SIGN`, `SUM`, `IF`,
  `AND`, `OR`, `ISNUMBER`. All exist since Excel 2007; no dynamic-array functions (no `XLOOKUP`, `FILTER`, `LET`).
- Metadata records the workbook version, code version, the SHA-256 of the input snapshot and of every configuration /
  reference file.

## 7. Limitations

- The workbook re-computes the **aggregation** (weights, caps, add-on, OAP, derivatives formula, ratios); it does not
  re-implement the rule matching. A wrong rule assignment would be carried into both sides; the engine's own
  independent Decimal reconciliation and the rule tests cover that.
- wSTWF data rows carry USD amounts (the wSTWF engine keeps only USD); a Config FX change does not move the wSTWF.
- The add-on maturity day is engine-assigned; a what-if that moves an amount between days is not possible in Excel.
- ILST, forecast and EWS figures are engine output; their formulas (cumulative gaps, survival, surplus) recompute only
  the last steps.
- Category I is valid only for a U.S. BHC (the engine rejects Category I for an IHC; the workbook does not check this).
- A what-if never changes the engine; the Reconciliation tab then reports FAIL by design.
