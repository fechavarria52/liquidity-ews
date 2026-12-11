# 01 - FR 2052a Data Schema

Source: FR 2052a Instructions (Complex Institution Liquidity Monitoring Report, OMB 7100-0361), version dated 2025-02-26, extracted as `fr2052a.txt` (pdftotext -layout). This spec covers the General Instructions, Field Definitions, Product Definitions and Appendices I, II-a to II-d, III, IV-a, IV-b and V. Appendices VI-VIII (LCR, wSTWF and NSFR mappings) are covered in other spec documents.

Companion machine-readable files in this folder: `products.csv` (147 products), `fields.csv`, `field_values.csv` (enumerated field values), `asset_categories.csv` (91 codes), `maturity_buckets.csv` (76 values), `counterparty_types.csv` (19 values). If this document and the CSVs disagree, the CSVs were generated from the parsed appendices and are the better source for code.

Terms: "LRM Standards" means 12 CFR part 50 (OCC), Regulation WW / 12 CFR part 249 (Board), 12 CFR part 329 (FDIC). Firm categories follow 12 CFR 252.5 and 238.10. G-SIB BHCs are identified under 12 CFR 217.402. wSTWF = average weighted short-term wholesale funding (12 CFR 252.2). Undefined terms take their LRM Standards meaning.

---

## 1. Who reports, frequency and timing

### 1.1 Reporters
- **U.S. firms**: top-tier BHCs and top-tier covered SLHCs organized in the U.S. that are not subsidiaries of an FBO, with **>= $100bn total consolidated assets** (four-quarter average).
- **FBOs** (as defined in 12 CFR 252.2, including BHC subsidiaries of FBOs): **combined U.S. assets >= $100bn** (four-quarter average). FBOs are categorized on the risk profile of their combined U.S. operations.

### 1.2 Reporting entities (the `Reporting Entity` field)
| Firm type | Entities reported |
|---|---|
| U.S. G-SIB (Category I), Category II, Category III | Global consolidated entity; parent company only (stand-alone, ignoring consolidated subsidiaries: only due-to/due-from with subsidiaries plus direct third-party exposures); each material entity. Every bank subsidiary with >= $10bn total consolidated assets is a material entity; supervisors may name others. |
| U.S. Category IV | Global consolidated entity and parent company only. Supervisors may also require material entities. |
| FBO | Consolidated U.S. operations and each material entity, including those outside the U.S. managed from the U.S. Material entities include at least the entities subject to the LRM Standards. |

- **Material entity**: a consolidated bank, branch or non-bank entity that contributes materially to the firm's funding and liquidity operations (size, complexity, activities, risk profile).
- **Consolidation**: same basis as U.S. GAAP. Each reporting entity reports on a consolidated basis, line by line. Intracompany balances inside the entity's scope are eliminated. Positions can be classified differently at the consolidated level and at a subsidiary reporting entity. Example from footnote 2: an asset owned by sub A and pledged to sub B under internal repo is I.A.1 at the consolidated level, but encumbered at A and reported as I.S.1 with `Unencumbered`=Yes at B. Material conduits or SPEs that are not consolidated under GAAP must be discussed with supervisors.
- Exposures spanning entities are allocated consistently with internal risk management (pro-rata allocation is allowed).

### 1.3 Frequency and timing (Submission Summary)
| Reporter | Frequency | Timing |
|---|---|---|
| U.S. G-SIBs (Category I); U.S. Category II; U.S. Category III with wSTWF >= $75bn; FBO Category II; FBO Category III with wSTWF >= $75bn | Each business day | T+2 |
| U.S. Category III with wSTWF < $75bn; FBO Category III with wSTWF < $75bn | Monthly | T+2 |
| U.S. Category IV; FBO Category IV | Monthly | T+10 (calendar days) |

- Day T is the as-of date. Reports are due by **3:00 pm ET**. If the due date falls on a weekend or Federal Reserve holiday, it moves to the next business day.
- No report is submitted for U.S. bank holidays or weekends. If a non-U.S. location has a local holiday, report the previous good business day's data for those entities with updated `Maturity Bucket` values.
- In periods of stress the Federal Reserve may require more frequent reporting.
- **Transitions**: Monthly T+10 to monthly T+2: the firm may stay on T+10 until the first day of the 5th calendar quarter after the category change. T+2 to T+10: takes effect immediately, from the first day of the first quarter in which the change is effective. Monthly to daily: the firm may stay monthly until the first day of the 2nd calendar quarter after the category change or after wSTWF reaches $75bn. Daily to monthly: takes effect immediately, from the first day of the first quarter of the change.
- **Table and product exceptions**:
  - NSFR products S.L.7-S.L.10 are reported as of the last business day of each month, at T+15 calendar days.
  - The S.B table is monthly (as of the last business day, T+15) for U.S. Category I-III, U.S. Category IV with wSTWF >= $50bn, FBO Category II/III, and FBO Category IV with wSTWF >= $50bn. It is quarterly (as of the last business day of the quarter, T+15) for Category IV (U.S. or FBO) with wSTWF < $50bn. Exception: Category I firms report **S.B.5** on every as-of date.

### 1.4 Category-based reporting relief (a generator needs these to switch fields and products on or off)
| Item | Relief |
|---|---|
| Currency | U.S. Cat III wSTWF<$75bn, U.S. Cat IV, FBO Cat III wSTWF<$75bn and FBO Cat IV may report everything in USD millions. |
| `Business Line`, `G-SIB` fields | Required for U.S. **Category I** firms. Not stated as required for others. |
| `Risk Weight`, `Loss Absorbency` fields | Not required for Cat IV (U.S. and FBO) with wSTWF < $50bn. |
| S.DC table | Optional for Cat IV (U.S. and FBO) with wSTWF < $50bn. |
| S.DC.17, S.DC.19, S.DC.21 | Optional for Cat III wSTWF<$75bn and Cat IV (U.S. and FBO). |
| S.DC.13 / S.DC.14 | Need not be reported if distinct disputes over the previous year total < $500mm. |
| S.DC.5-S.DC.10 Sub-Product | May default to "Non-Rehypothecatable" if total collateral in S.DC.5-10 is < $2bn. |
| S.L table | Optional for U.S. Cat IV with wSTWF < $50bn and for FBOs with no IHC subject to the LRM Standards. S.L.6 applies only to entities subject to the LCR on a standalone basis. S.L.7-S.L.10 apply only to entities subject to the NSFR on a standalone basis. |
| S.FX table | Not required for Cat III wSTWF<$75bn and Cat IV (U.S. and FBO). |
| S.I.1-S.I.4 | Only when a broker-dealer is a material (reporting) entity. |
| S.I.6 | Category IV firms (U.S. and FBO) only. |
| Maturity buckets | Tailored by category (Section 5.2). |

---

## 2. Data model (Appendix I)

- There are **13 data tables plus a Comments table**. Each table is flat, with predefined columns and an unbounded number of rows.
- A **data element** (row) is a unique combination of non-numeric field values. Numeric fields are **aggregated** across rows that share all non-numeric values. Example: two USD bonds in the same `>4 Yr <= 5 Yr` bucket are summed into one row, while GBP bonds in different buckets stay as separate rows.
- All currency amounts are in **millions** of the native currency. A row whose aggregate amount rounds below 0.01 (10,000 currency units) is not reported.
- Reference syntax: `<Prefix>.<Table>.<Product#>`. Prefixes are I (Inflows), O (Outflows) and S (Supplemental). Tables are A, U, S, O (inflows); D, W, S, O (outflows); DC, L, B, I, FX (supplemental). Example: I.A.1.
- **Field types**: *Mandatory* fields (red in the source Table 4; may vary by product) and *Dependent* fields (blue; required only for certain transaction types or products). The legend defines only these two categories (PDF page 84, instructions p.83). The colours are lost in text extraction, so the data-table pages (PDF pages 85–86) were rendered and the cell colour of every field was read by pixel sampling, then spot-checked visually. `fields.csv` `required` now holds `mandatory` or `dependent` as coloured for every drawn field (192 fields). The former `firm_conditional` value has been folded into the colour value, with the firm-category condition kept in `notes`.
- Footnote 16: every numeric value carries a **Currency** attribute and a **Converted** attribute. These are omitted from the drawn tables but are required.
- Currency codes: USD, EUR, GBP, CHF, JPY, AUD, CAD. All other currencies are converted to USD at the closing rate (6:30pm EST) on T, with `Converted` = True.
- Sample tables 1, 2 and 4 in the PDF (aggregation and required-field examples) were images. Their contents are not in the text.

### 2.1 Fields by table (from Appendix I; `Currency`/`Converted` implied for all)
Data type is text unless marked (n) numeric or (%) percent.

- **I.A Inflows-Assets**: Reporting Entity [M]; Product [M]; Sub-Product [D]; Market Value (n) [M]; Lendable Value (n) [M]; Maturity Bucket [M]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Collateral Class [M]; Treasury Control [M]; Accounting Designation [M]; Effective Maturity Bucket [D]; Encumbrance Type [D]; Internal Counterparty [D]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **I.U Inflows-Unsecured**: Reporting Entity [M]; Product [M]; Counterparty [D]; G-SIB [D, firm-cat]; Maturity Amount (n) [M]; Maturity Bucket [M]; Maturity Optionality [D]; Effective Maturity Bucket [D]; Encumbrance Type [D]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Internal [M]; Internal Counterparty [D]; Risk Weight (%) [D, firm-cat]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **I.S Inflows-Secured**: Reporting Entity [M]; Product [M]; Sub-Product [D]; Maturity Amount (n) [M]; Maturity Bucket [M]; Maturity Optionality [D]; Effective Maturity Bucket [D]; Encumbrance Type [D]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Collateral Class [M]; Collateral Value (n) [M]; Unencumbered [M]; Treasury Control [M]; Internal [M]; Internal Counterparty [D]; Risk Weight (%) [D, firm-cat]; Business Line [M, firm-cat]; Settlement [M]; Counterparty [M]; G-SIB [D, firm-cat]; Currency [M]; Converted (bool) [M]
- **I.O Inflows-Other**: Reporting Entity [M]; Product [M]; Maturity Amount (n) [M]; Maturity Bucket [M]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Collateral Class [D]; Collateral Value (n) [D]; Treasury Control [M]; Counterparty [D]; G-SIB [D, firm-cat]; Internal [M]; Internal Counterparty [D]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **O.W Outflows-Wholesale**: Reporting Entity [M]; Product [M]; Counterparty [D]; G-SIB [D, firm-cat]; Maturity Amount (n) [M]; Maturity Bucket [M]; Maturity Optionality [D]; Collateral Class [D]; Collateral Value (n) [D]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Internal [M]; Internal Counterparty [D]; Loss Absorbency [D, firm-cat]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **O.S Outflows-Secured**: Reporting Entity [M]; Product [M]; Sub-Product [D]; Maturity Amount (n) [M]; Maturity Bucket [M]; Maturity Optionality [D]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Collateral Class [M]; Collateral Value (n) [M]; Treasury Control [M]; Internal [M]; Internal Counterparty [D]; Business Line [M, firm-cat]; Settlement [M]; Rehypothecated [M]; Counterparty [M]; G-SIB [D, firm-cat]; Currency [M]; Converted (bool) [M]
- **O.D Outflows-Deposits**: Reporting Entity [M]; Product [M]; Counterparty [M]; G-SIB [D, firm-cat]; Maturity Amount (n) [M]; Maturity Bucket [M]; Maturity Optionality [D]; Collateral Class [D]; Collateral Value (n) [D]; Insured [M]; Trigger [M]; Rehypothecated [D]; Business Line [M, firm-cat]; Internal [M]; Internal Counterparty [D]; Currency [M]; Converted (bool) [M]
- **O.O Outflows-Other**: Reporting Entity [M]; Product [M]; Counterparty [D]; G-SIB [D, firm-cat]; Maturity Amount (n) [M]; Maturity Bucket [M]; Forward Start Amount (n) [D]; Forward Start Bucket [D]; Collateral Class [D]; Collateral Value (n) [D]; Internal [M]; Internal Counterparty [D]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **S.DC Supplemental-Derivatives & Collateral**: Reporting Entity [M]; Product [M]; Sub-Product [D]; Sub-Product 2 [D]; Market Value (n) [M]; Collateral Class [D]; Collateral Level [D]; Counterparty [D]; G-SIB [D, firm-cat]; Effective Maturity Bucket [D]; Encumbrance Type [D]; Netting Eligible [D]; Treasury Control [D]; Internal [M]; Internal Counterparty [D]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **S.L Supplemental-Liquidity Risk Measurement (LRM)**: Reporting Entity [M]; Product [M]; Market Value (n) [M]; Collateral Class [D]; Internal [M]; Internal Counterparty [D]; Currency [M]; Converted (bool) [M]
- **S.B Supplemental-Balance Sheet**: Reporting Entity [M]; Collection Reference [D]; Product [M]; Product Reference [D]; Sub-Product Reference [D]; Collateral Class [D]; Maturity Bucket [M]; Effective Maturity Bucket [D]; Encumbrance Type [D]; Market Value (n) [D]; Maturity Amount (n) [D]; Collateral Value (n) [D]; Counterparty [D]; G-SIB [D, firm-cat]; Risk Weight (%) [D, firm-cat]; Internal [M]; Internal Counterparty [D]; Currency [M]; Converted (bool) [M]
- **S.I Supplemental-Informational**: Reporting Entity [M]; Product [M]; Market Value (n) [M]; Collateral Class [D]; Internal [M]; Internal Counterparty [D]; Business Line [M, firm-cat]; Currency [M]; Converted (bool) [M]
- **S.FX Supplemental-Foreign Exchange**: Reporting Entity [M]; Product [M]; Maturity Amount Currency 1 (n) [M]; Maturity Amount Currency 2 (n) [M]; Maturity Bucket [M]; Foreign Exchange Option Direction [D]; Forward Start Amount Currency 1 (n) [D]; Forward Start Amount Currency 2 (n) [D]; Forward Start Bucket [D]; Counterparty [M]; G-SIB [D, firm-cat]; Settlement [M]; Business Line [M, firm-cat]; Internal [M]; Internal Counterparty [D]; Currency 1 [M]; Currency 2 [M]; Converted (bool) [M]
- **Comments Comments**: Reporting Entity [M]; Collection [M]; Product [M]; Sub-Product [D]; Comments [M]

Legend: [M] mandatory (red cell in Appendix I), [D] dependent (blue cell: required only for certain products or transaction types). "firm-cat" marks a field whose requirement also depends on the firm's category (for example Business Line and G-SIB for Category I; Risk Weight and Loss Absorbency relief for Category IV with wSTWF < $50bn). The colours were visually verified against PDF pages 85–86 (instructions pp.84–85); see Section 7, item 1. `Currency`/`Converted` are not drawn and are mandatory under footnote 16.

### 2.2 Field definitions and value lists
| Field | Applies to | Values / rule |
|---|---|---|
| Reporting Entity | all | Entity name agreed with supervisors. |
| Currency / Converted | all numeric | See Section 2. |
| Product | all | Product number within the table (Appendix II). Literal encoding is not specified. |
| Sub-Product | I.A, I.S, O.S, S.DC, Comments | Appendix II-a (Section 4.1). Required only for listed products. |
| Sub-Product 2 | S.DC | OTC - Bilateral; OTC - Centralized (Principal); OTC - Centralized (Agent); Exchange-traded (Principal); Exchange-traded (Agent). For S.DC.1-10. |
| Counterparty | all except I.A, S.I, S.L, Comments | 18 types plus "Municipalities for VRDN Structures" (O.O.5 only). Section 3. Classify by the legal counterparty, not the ultimate parent, except for the Bank and Debt Issuing SPE rules for O.O.4/O.O.5. |
| G-SIB | wherever Counterparty is populated | G-SIB name exactly as on the latest FSB list. Required for Cat I. |
| Collateral Class | per Appendix II-c | Appendix III codes (Section 5.1). For multiple credit profiles, use the lowest quality. Use standardized risk weights from Reg Q subpart D. |
| Collateral Value | secured, deposits, other | GAAP fair value of collateral, gross of haircuts, at COB on T. |
| Maturity Bucket | most | Appendix IV-a. Contractual, not behavioral, based on the actual settlement date (a weekend payment rolls to the next business day). "Day N" = T+N calendar days. Open = no contractual maturity but realizable on demand. Perpetual = no maturity, not realizable on demand or notice, and not subject to LRM 31(a)(1)(i)/(iii) acceleration. Embedded options follow LRM 31(a)(1)/(a)(2). DTLs follow LRM 101(d). Affiliate trades where neither entity is subject to the LRM standalone use the earliest possible repayment date. Forward-starting open-maturity trades report Maturity Bucket = Forward Start Bucket until the start leg settles. Report all executed trades, including unsettled ones; never anticipated trades. |
| Effective Maturity Bucket | I.A, I.U, I.S, S.DC, S.B | Remaining period of encumbrance when collateral received is re-used. Collateral swap with rehypothecated received asset: use the longer of the two encumbrances (LRM 106(d)(2)). Re-used into a firm short: Open. Open-maturity into another open (not firm short), or intraday re-use for payment, clearing and settlement access: Day 1. |
| Maturity Amount | flows tables | Notional due at maturity. |
| Forward Start Bucket / Amount | forward-starting legs | Appendix IV-a bucket and amount of the opening settlement. Never for Appendix II-d products. |
| Internal / Internal Counterparty | affiliated transactions | Internal = Yes for trades with entities inside the consolidated scope but outside the reporting entity. Internal Counterparty names the affiliate. |
| Treasury Control | I.A, I.S, I.O, O.S, S.DC | Yes = meets LRM HQLA operational requirements (other than unencumbered). Do not set it on I.S where the received collateral is rehypothecated into a collateral swap whose returnable collateral is non-HQLA. |
| Market Value | I.A, S.DC, S.L, S.B, S.I | GAAP fair value at COB. Accrual loans: latest fair valuation. |
| Lendable Value | I.A | Value obtainable in secured funding after haircuts (for I.A.2, the residual capacity). |
| Business Line | all except S.L, Comments | Supervisor-agreed values. Required for Cat I. |
| Settlement | I.S, O.S, S.FX | Secured: FICC, Triparty, Other, Bilateral. FX: CLS, Other, Bilateral. |
| Rehypothecated | O.S, O.D | Yes if the collateral has been rehypothecated. Not set for unsettled trades. |
| Unencumbered | I.S | Yes if the collateral received is held unencumbered and free of restrictions. Not set if unsettled or pre-positioned at a central bank or FHLB (that collateral goes to I.A.2). |
| Insured | O.D | FDIC, Other (non-U.S. government scheme), Uninsured. |
| Trigger | O.D | Yes if the deposit must be segregated or withdrawn on a trigger such as a downgrade. |
| Risk Weight | I.U, I.S, S.B | Standardized RW (12 CFR 217 subpart D) plus adjustments needed for carrying value. |
| Collection Reference | S.B | I.A, I.S, I.U, I.O, O.D, O.S, O.W, O.O, S.DC. |
| Product Reference / Sub-Product Reference | S.B | Product or sub-product of the item being adjusted. |
| Netting Eligible | S.DC | VM in S.DC.8-10 eligible for netting under LRM 107(f)(1). |
| Encumbrance Type | I.A, I.U, I.S, S.DC (plus S.B in App. I) | Securities Financing Transaction (O.D/O.S/O.W encumbrances other than covered Fed facility); Derivative VM; Derivative IM and DFC; Other IM and DFC; Segregated for Customer Protection; Covered Federal Reserve Facility Funding (O.S.6 with that sub-product); Other (describe in comments). |
| Collateral Level | S.DC | Uncollateralized; Undercollateralized; Fully Collateralized (timing mismatches and de minimis MTAs such as $1mm allowed); Overcollateralized (for VM, only the excess portion). Applies to S.DC.1-2 and S.DC.8-10. |
| Accounting Designation | I.A | Available-for-Sale; Held-to-Maturity; Trading Asset; Not Applicable. For I.A.1 and I.A.2. |
| Loss Absorbency | O.W | Capital (12 CFR 217 subpart C); TLAC (12 CFR 252 subparts G and P). |
| Maturity Optionality | I.S, I.U, O.D, O.S, O.W | Evergreen; Extendible; Accelerated-Counterparty (includes mutual-consent cases); Accelerated-Firm; Not Accelerated. |
| Foreign Exchange Option Direction | S.FX | Sold (exercised at client's discretion); Purchased (exercised at entity's discretion). |
| Currency 1 / Currency 2 (S.FX) | S.FX | Currency 1 = currency receivable at final maturity. Currency 2 = currency payable at final maturity. Amount fields "Currency 1/2" follow these. |

---

## 3. Counterparty types (`counterparty_types.csv`)
Retail; Small Business (retail-managed, aggregate funding <= $1.5mm including affiliated group); Non-Financial Corporate; Sovereign; Central Bank; GSE; PSE; MDB (an enumerated list); Other Supranational (IMF, BIS, UN etc.); Pension Fund; Bank (for **O.O.4/O.O.5** this includes any non-bank company in a BHC/SLHC FR Y-6 org chart); Broker-Dealer; Investment Company or Advisor; Financial Market Utility; Other Supervised Non-Bank Financial Entity (includes insurers; excludes GSEs, CDFIs, central banks, BIS, IMF, MDBs); Debt Issuing SPE (stand-alone non-consolidated SPEs only, except that for **O.O.4/O.O.5** every debt-issuing SPE uses this type); Non-Regulated Fund (adviser files Form PF); Other (consult supervisors and describe in comments). Plus **Municipalities for VRDN Structures**, which is valid only for O.O.5.

Product sections use short forms (GSE, PSE, MDB, Debt Issuing SPE). Appendix II-b uses long forms (Government Sponsored Entity, etc.). Both are kept in the CSV.

**Appendix II-b counterparty requirement groups** (encoded per product in `products.csv`):
| Group | Products | Applicable | Not applicable |
|---|---|---|---|
| A | O.O.5 | all 18 plus Municipalities for VRDN | none |
| B | I.U.5-6; I.S.5-8; O.D.7-15; O.S.7; O.W.18; O.O.4; S.DC.1, 2, 5-10; S.B.5 | all 18 | Municipalities for VRDN |
| C | I.S.1-4, 9-10; I.U.1-4, 7-8; O.D.4-6; O.S.1-4, 9-11; O.W.9-10; S.FX.1-3 | Non-Financial Corporate through Other (16) | Retail, Small Business, Municipalities |
| D | O.D.1-3 | Retail, Small Business | all others |
| E | O.S.5 | GSE | all others |
| F | O.S.6 | Central Bank | all others |
| - | S.B.6 | needed when the adjusted product requires a counterparty | |

Products with a Counterparty field that are not listed in II-b (counterparty_required = N): I.O.*, O.W.1-8, 11-17, 19, O.S.8, O.O.1-3, 6-22, S.DC.3-4, 11-21, S.B.1-4. Exceptions in the text: I.O.6 uses Counterparty to designate the payer of loan interest, and the O.W general guidance names O.W.17 as a non-tradable product to be reported by counterparty.

---

## 4. Products by table

Column legend for the product tables: **CP** = counterparty required (Y/N; NA = table has no Counterparty field). **Coll** = Appendix II-c collateral class (Req = required; Dep = dependent, i.e. required when collateral is or would be posted or received; NA = not applicable). **FS** = forward start allowed (N = Appendix II-d exclusion or the table has no forward start fields; Req = intrinsic). Product counts match the instructions' table of contents: I.A 7, I.U 8, I.S 10, I.O 9, O.W 19, O.S 11, O.D 15, O.O 22, S.DC 21, S.L 10, S.B 6, S.I 6, S.FX 3, a total of **147**.

### I.A: Inflows-Assets (7 products)
Stock of assets: unencumbered and encumbered securities and loans, central bank and GSE capacity, reserve balances, and unsettled or forward purchases. Valued with Market Value (and Lendable Value). No counterparty.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| I.A.1 | Unencumbered Assets | Assets owned outright, free of restrictions on monetization and not pledged (explicitly or implicitly). | NA | Req | N | Exclude assets pledged to central bank/GSE (report in I.A.2) and unsettled purchases (I.A.5/I.A.6). Hedge amounts not added/subtracted. Include unencumbered loans and leases (also reported in I.U/I.S). Uses Market Value; Accounting Designation applies. |
| I.A.2 | Capacity | Available, undrawn credit from central banks or GSEs secured by pledged collateral. | NA | Req | N | Sub-product required (Section 4.1). Report net of advances drawn/other encumbrance (e.g. FHLB LOCs). Market Value = MV of collateral pledged; Lendable Value = residual capacity. If draws are against the pool, assume lowest-quality assets encumbered first. Sub-product required (source of capacity). Accounting Designation applies (Not Applicable for collateral received via secured lending). Body text uses abbreviations FRB, SNB, BOE, ECB, BOJ, RBA, BOC, OCB, FHLB, Other GSE; values here are the Appendix II-a spellings. |
| I.A.3 | Unrestricted Reserve Balances | Reserve balances at a Federal Reserve Bank less reserve balance requirement, foreign withdrawable reserves, and Fed term deposits not held for reserve requirements. | NA | Req | N | Sub-product required (Section 4.1). Maturity Bucket = Open if withdrawable on demand or pledgeable for advances; else contractual maturity. Sub-product required (central bank or Currency and Coin). Body text abbreviations FRB...OCB; II-a groups I.A.3 and I.A.4 with one list. |
| I.A.4 | Restricted Reserve Balances | Central bank balances not immediately withdrawable, plus currency and banknotes, incl. balances/term deposits held to meet reserve requirements. | NA | Req | N | Sub-product required (Section 4.1). Sub-product required (central bank or Currency and Coin). Body text abbreviations FRB...OCB; II-a groups I.A.3 and I.A.4 with one list. |
| I.A.5 | Unsettled Asset Purchases | Executed but unsettled regular-way securities purchases. | NA | Req | Required | Use Forward Start Amount/Bucket for settlement amount/date. Failed settlements: Forward Start Bucket = Open. |
| I.A.6 | Forward Asset Purchases | Executed but unsettled securities purchases settling outside regular-way convention. | NA | Req | Required | Use Forward Start Amount/Bucket. Also include in calculation of I.O.7/O.O.20. Failed settlements: Forward Start Bucket = Open. |
| I.A.7 | Encumbered Assets | Encumbered assets beneficially owned (on balance sheet) not captured in other I.A, I.U or I.S products. | NA | Req | N | Value also reported under the product to which they are encumbered (O.W/O.S/S.DC) - see Appendix V #5. Encumbrance Type applies. |

### I.U: Inflows-Unsecured (8 products)
Principal cash inflows from fully performing unsecured loans and placements, by borrower counterparty type.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| I.U.1 | Onshore Placements | Unsecured placements of domestic currency between eligible domestic institutions in the wholesale interbank/inter-dealer market (e.g., fed funds sold). | Y | NA | Y |  |
| I.U.2 | Offshore Placements | Unsecured placements of domestic currency outside the onshore market via interbank/inter-dealer market (e.g., Eurodollars). | Y | NA | Y |  |
| I.U.3 | Required Operational Balances | Minimum balances held at other financial counterparties needed for operational activities (clearing, settlement). | Y | NA | N | If excess cannot be reasonably identified, report entire balance here. |
| I.U.4 | Excess Operational Balances | Balances at other financial counterparties not reported in I.U.3. | Y | NA | N |  |
| I.U.5 | Outstanding Draws on Unsecured Revolving Facilities | Drawn portion of unsecured revolving facilities extended by the reporting entity. | Y | NA | Y |  |
| I.U.6 | Other Loans | All other unsecured loans not included in other I.U products. | Y | NA | Y | Include subordinated lending to affiliates outside scope of consolidation. Comments table description at least monthly and on material change. Cat IV <$50B wSTWF may use 2 buckets (Day 30, >5 Yr). |
| I.U.7 | Cash Items in the Process of Collection | Checks/drafts and government checks in process of collection payable immediately on presentation, and similar cash items. | Y | NA | N |  |
| I.U.8 | Short-Term Investments | Balances (e.g., time deposits) held as short-term investments at external financial counterparties (e.g., FR Y-9C HC-B). | Y | NA | N |  |

### I.S: Inflows-Secured (10 products)
Contractual principal inflows from secured lending (reverse repo, securities borrowing, margin loans, TRS longs), with collateral class and value, re-use (effective maturity) and unencumbered flags.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| I.S.1 | Reverse Repo | All reverse repurchase agreements (incl. MRA/GMRA). | Y | Req | Y |  |
| I.S.2 | Securities Borrowing | All securities borrowing transactions (incl. MSLA). | Y | Req | Y |  |
| I.S.3 | Dollar Rolls | TBA transactions providing financing where the entity buys the TBA and sells it back later. | Y | Req | Y |  |
| I.S.4 | Collateral Swaps | Borrowing leg of non-cash-for-non-cash exchanges, or unsecured borrowing of a non-cash asset. | Y | Req | Y | Sub-product required (Section 4.1). Split swap into I.S.4 and O.S.4. Collateral Class = assets received; Collateral Value = FV of assets received; Maturity Amount = FV of assets pledged. Sub-product = HQLA level of collateral pledged. Remargined-with-cash swaps stay here. |
| I.S.5 | Margin Loans | Credit to a client to fund a trading position, collateralized by client cash/securities. | Y | Req | Y | Report gross; do not net client debits and credits. |
| I.S.6 | Other Secured Loans - Rehypothecatable | Other secured lending (not revolving) where collateral received is contractually rehypothecatable. | Y | Req | Y | Comments table description at least monthly and on material change. |
| I.S.7 | Outstanding Draws on Secured Revolving Facilities | Drawn portion of a revolving facility extended by the entity and secured by a lien on assets. | Y | Req | Y | Cat IV <$50B wSTWF may use 2 buckets (Day 30, >5 Yr). |
| I.S.8 | Other Secured Loans - Non-Rehypothecatable | Other secured lending where collateral received is not contractually rehypothecatable. | Y | Req | Y | Comments table description at least monthly and on material change. |
| I.S.9 | Synthetic Customer Longs | TRS booked in client accounts where the entity is economically short and the client long. | Y | Req | Y | Sub-product required (Section 4.1). Maturity Bucket = latest date the trade could be unwound after clients' rights to delay termination. Collateral Class = reference asset. Sub-product = hedge type. For Physical Long Position hedges: Effective Maturity Bucket for encumbrance period; Unencumbered flag if held unencumbered. |
| I.S.10 | Synthetic Firm Sourcing | TRS not booked in client accounts where the entity is economically short and the counterparty long. | Y | Req | Y | Sub-product required (Section 4.1). Maturity Bucket = earliest unwind/termination date. Collateral Class = reference asset. Sub-product = hedge type. |

### I.O: Inflows-Other (9 products)
Other contractual inflows: derivative receivables, collateral calls, TBA sales, committed facilities purchased, lock-up, interest/dividends, net 30-day derivative receivables.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| I.O.1 | Derivative Receivables | Maturing cash inflows on uncollateralized derivatives (interest rate, equity, commodity, option premiums). | N | NA | N | Floating not set: undiscounted anticipated flow. Exclude fees and unexercised ITM options. Netting by counterparty and maturity date allowed with valid netting agreement. Exclude FX principal exchanges (S.FX). |
| I.O.2 | Collateral Called for Receipt | Fair value of collateral due to the entity as of T (the collateral flow, not stock). | N | Req | N | Maturity Bucket = expected settlement date; same-day = Open. Unknown settlement date: exclude. Unknown Currency/Collateral Class: default USD and Z-1. |
| I.O.3 | TBA Sales | Sales of TBA contracts for market making or liquidity providing. | N | Req | N | Exclude TBA sales that are part of a Dollar Roll. |
| I.O.4 | Undrawn Committed Facilities Purchased | Legally binding committed facilities giving the entity the ability to draw funds in the future. | N | Dep | N | Committed as defined in LRM Standards only. |
| I.O.5 | Lock-up Balance | Inflows related to broker-dealer segregated accounts (per LRM Standards). | N | NA | N | Maturity Bucket = date of next scheduled customer-protection requirement calculation. |
| I.O.6 | Interest and Dividends Receivable | Contractual interest and dividends receivable on securities and loans/leases owned. | N | Req | N | Exclude unsecured derivative receivables. Treasury Control mirrors I.A flag. Collateral Class required; Counterparty designates payer for loan interest. Uncertain amounts: forecast at least 30 calendar days. Exclude interest/dividends on assets securing Covered Federal Reserve Facility Funding. |
| I.O.7 | Net 30-Day Derivative Receivables | Net derivative cash inflow amount as set forth in the LRM Standards. | N | NA | N | Includes I.O.1, I.O.2 (30-day), S.FX, I.A.6/O.S.8 forward flows per Appendix V. |
| I.O.8 | Principal Payments Receivable on Unencumbered Investment Securities | Contractual principal receivable on entity-owned investment securities. | N | Req | N | Amortizing products where P&I inseparable: report aggregated P&I here (not in I.O.6). Exclude loans/leases and encumbered securities. Treasury Control mirrors I.A. Collateral Class required. Uncertain: forecast 30 calendar days. |
| I.O.9 | Other Cash Inflows | Other contractual cash inflows not meeting other product definitions. | N | Dep | N | Contact supervisory team; comments table description at least monthly and on material change. |

### O.W: Outflows-Wholesale (19 products)
Wholesale funding: conduit and asset-backed issuance (O.W.1-7) and unsecured funding (O.W.8-19), by remaining contractual maturity; loss absorbency flags capital/TLAC.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| O.W.1 | Asset-Backed Commercial Paper (ABCP) Single-Seller | ABCP issued via single-seller conduit (conduit/SPE funding). | N | Req | Y | Conduit liabilities by remaining maturity; Collateral Class/Value = underlying assets. Discount instruments: final maturity obligation in Maturity Amount (not O.O.19). |
| O.W.2 | Asset-Backed Commercial Paper (ABCP) Multi-Seller | ABCP issued via multi-seller conduit. | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.3 | Collateralized Commercial Paper | Collateralized CP issuance (conduit/asset-backed funding group). | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.4 | Asset-Backed Securities (ABS) | ABS issuance (conduit/asset-backed funding group). | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.5 | Covered Bonds | Covered bond issuance (conduit/asset-backed funding group). | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.6 | Tender Option Bonds | Tender option bond financing (conduit/asset-backed funding group). | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.7 | Other Asset-Backed Financing | Other conduit asset-backed financing, and other lien-backed issuances where investor gets no rehypothecation rights. | N | Req | Y | Conduit/SPE funding guidance as O.W.1. |
| O.W.8 | Commercial Paper | Unsecured commercial paper issuance. | N | NA | Y | Unsecured funding: contractual liability by remaining maturity, not book/fair value. |
| O.W.9 | Onshore Borrowing | Unsecured borrowing of domestic currency between eligible domestic institutions in interbank/inter-dealer market (e.g., fed funds purchased). | Y | NA | Y | Criteria: currency matches booking jurisdiction AND both legal entities domiciled in same jurisdiction. Counterparty required. |
| O.W.10 | Offshore Borrowing | Unsecured borrowing of domestic currency outside the onshore market via interbank/inter-dealer market (e.g., Eurodollars). | Y | NA | Y | Counterparty required. |
| O.W.11 | Unstructured Long Term Debt | Debt with original maturity > 1 year incl. plain vanilla FRNs and benchmark issues with standard call/put. | N | NA | Y | Include GAAP long-term debt and sub debt to affiliates outside consolidation. Exclude perpetual preferred. Loss Absorbency (Capital/TLAC) applies. |
| O.W.12 | Structured Long Term Debt | Debt with original maturity > 1 year whose principal/interest is linked to an underlying (e.g., equity/commodity linked). | N | NA | Y | Exclude perpetual preferred. Structured interest realized via principal is aggregated into Maturity Amount. |
| O.W.13 | Government Supported Debt | Debt with explicit guarantee from a sovereign or central bank (e.g., TLGP). | N | NA | Y |  |
| O.W.14 | Unsecured Notes | Unsecured debt with original maturity < 1 year (promissory notes, bank notes), excluding other defined forms and deposits. | N | NA | Y |  |
| O.W.15 | Structured Notes | Debt with original maturity < 1 year whose principal/interest is linked to an underlying. | N | NA | Y |  |
| O.W.16 | Wholesale CDs | Tradable, negotiable CDs > $250,000 issued to non-Retail/non-Small Business counterparties, typically settling at DTCC. | N | NA | Y |  |
| O.W.17 | Draws on Committed Lines | Outstanding amounts borrowed from committed facilities provided by another institution. | N | Dep | Y | General guidance lists O.W.17 as non-tradable (use Counterparty) but Appendix II-b does not list it as counterparty-required. Appendix II-c: collateral class Dependent. |
| O.W.18 | Free Credits | Broker-dealer liabilities to customers, excluding payables related to customer short positions. | Y | NA | N | Do not net against Lock-up Balances (I.O.5). Counterparty required. No forward start. |
| O.W.19 | Other Unsecured Financing | Other unsecured financing not captured above. | N | NA | Y | Notify supervisory team; comments table description at least monthly and on material change. |

### O.S: Outflows-Secured (11 products)
Contractual principal outflows on secured financing (repo, securities lending, FHLB, central bank), short positions and TRS shorts, with collateral pledged.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| O.S.1 | Repo | All repurchase agreements (incl. MRA/GMRA). | Y | Req | Y | Normal central bank OMOs reported here with Counterparty = Central Bank. |
| O.S.2 | Securities Lending | All securities lending transactions (incl. MSLA). | Y | Req | Y |  |
| O.S.3 | Dollar Rolls | TBA transactions financing a security where the entity sells the TBA and buys it back later. | Y | Req | Y |  |
| O.S.4 | Collateral Swaps | Lending leg of non-cash-for-non-cash exchanges, or unsecured loan of a non-cash asset. | Y | Req | Y | Sub-product required (Section 4.1). Collateral Class = assets pledged; Collateral Value = FV pledged; Maturity Amount = FV of assets received. Sub-product = HQLA level of collateral received. |
| O.S.5 | FHLB Advances | Outstanding secured funding from FHLBs. | Y | Req | Y | Counterparty = GSE only. Amount borrowed and collateral pledged must not be included in I.A.2 Capacity. |
| O.S.6 | Exceptional Central Bank Operations | Outstanding secured funding from central banks for exceptional operations (not normal OMOs). | Y | Req | Y | Sub-product required (Section 4.1). Counterparty = Central Bank only. Sub-product = central bank or Covered Federal Reserve Facility Funding. Not included in I.A.2. Body text abbreviation for last value: FRFF (Covered Federal Reserve Facility Funding). |
| O.S.7 | Customer Shorts | Customer sells a security it does not own; entity sources the security internally or externally to deliver. | Y | Req | Y | Sub-product required (Section 4.1). Sub-product = source of delivery. Unsettled sub-products use Forward Start Amount/Bucket; failed = Open. Affiliate-sourced collateral: External at subsidiary, Firm Longs at consolidated level. |
| O.S.8 | Firm Shorts | Entity sells a security it does not own and sources it for delivery. | N | Req | Y | Sub-product required (Section 4.1). Sub-product as O.S.7. Unsettled - Forward also included in I.O.7/O.O.20. Appendix II-b does not list a counterparty requirement for O.S.8. |
| O.S.9 | Synthetic Customer Shorts | TRS booked in client accounts where the entity is economically long and the client short. | Y | Req | Y | Sub-product required (Section 4.1). Maturity Bucket = earliest unwind date. Collateral Class = reference asset. Sub-product = hedge type. |
| O.S.10 | Synthetic Firm Financing | TRS not booked in client accounts where the entity is economically long and the counterparty short. | Y | Req | Y | Sub-product required (Section 4.1). Maturity Bucket = earliest unwind date. Collateral Class = reference asset. Sub-product = hedge type. |
| O.S.11 | Other Secured Financing Transactions | Other secured financing where rehypothecation rights over pledged collateral are conferred on the counterparty. | Y | Req | Y | Comments table description at least monthly and on material change. |

### O.D: Outflows-Deposits (15 products)
Deposit liabilities by depositor counterparty type, insurance status, operational status, brokered/sweep/reciprocal features.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| O.D.1 | Transactional Accounts | Demand deposits (Reg D) placed by Retail and Small Business customers. | Y | Dep | N | Counterparty: Retail or Small Business only. |
| O.D.2 | Non-Transactional Relationship Accounts | Retail/Small Business non-transactional deposits where depositor has other established relationships making withdrawal highly unlikely. | Y | Dep | N | Must be demonstrated to supervisory team. Exclude brokered, sweep, reciprocal (O.D.8-O.D.13). |
| O.D.3 | Non-Transactional Non-Relationship Accounts | Retail/Small Business non-transactional deposits without such established relationships. | Y | Dep | N | Exclude brokered, sweep, reciprocal (O.D.8-O.D.13). |
| O.D.4 | Operational Account Balances | Operational deposits (LRM Standards) from non-Retail/non-Small Business counterparties, excluding operational escrow. | Y | Dep | N |  |
| O.D.5 | Excess Balances in Operational Accounts | Non-retail balances excluded from operational amount under the entity's excess methodology (249.4(b)(5)). | Y | Dep | N | Accounts must meet all other provisions of 249.4(b). |
| O.D.6 | Non-Operational Account Balances | Non-retail deposits in accounts not meeting operational criteria. | Y | Dep | N | Exclude excess balances reported under O.D.5. |
| O.D.7 | Operational Escrow Accounts | Operational deposits in the form of escrow accounts controlled by a designated third party (e.g., mortgage servicer). | Y | Dep | N | Excludes accounts under the servicer's total control. |
| O.D.8 | Non-Reciprocal Brokered Accounts | Deposits obtained through a deposit broker (FDI Act s.29), excluding reciprocal and sweep deposits. | Y | Dep | N | Excludes wholesale negotiable CDs (O.W.16) and listing-service deposits unless from a deposit broker. Appendix II names it 'Non-Reciprocal Brokered Deposits'. |
| O.D.9 | Stable Affiliated Sweep Account Balances | Stable sweep balances automatically transferred daily from an affiliated financial company. | Y | Dep | N | Stable per LRM 104(b)(2)(iii). Includes primary-purpose-exemption sweeps not reported as brokered in Call Report. |
| O.D.10 | Less Stable Affiliated Sweep Account Balances | All other affiliated sweep balances not in O.D.9. | Y | Dep | N |  |
| O.D.11 | Non-Affiliated Sweep Accounts | Sweep deposits automatically transferred daily from an unaffiliated financial company. | Y | Dep | N |  |
| O.D.12 | Other Product Sweep Accounts | Balances swept from deposit accounts into other products (CP, Fed Funds, Repo) incl. other deposit products. | Y | Dep | N | Intentional double count: also report in product of close-of-business liability (Appendix V #20). |
| O.D.13 | Reciprocal Accounts | Brokered deposits received through a reciprocal deposit placement network. | Y | Dep | N |  |
| O.D.14 | Other Third-Party Deposits | Deposits placed by a third party on behalf of counterparties, not meeting O.D.8-O.D.12. | Y | Dep | N | Comments table description at least monthly and on material change. |
| O.D.15 | Other Accounts | Other deposit accounts (e.g., cashier's checks, money orders, official checks, merchant credits, lock box). | Y | Dep | N | Notify supervisory team; comments table description at least monthly and on material change. |

### O.O: Outflows-Other (22 products)
Contingent and other outflows: derivative payables, collateral calls, commitments, downgrade-triggered collateral and rehypothecation loss, excess margin, interest/dividends payable, net 30-day derivative payables.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| O.O.1 | Derivative Payables | Maturing cash outflows on uncollateralized derivatives. | N | NA | N | Mirror of I.O.1 rules (netting allowed with valid agreement; exclude FX principal). |
| O.O.2 | Collateral Called for Delivery | Fair value of collateral called by counterparties as of T (flow, not stock). | N | Req | N | Maturity Bucket = expected settlement; same-day = Open. |
| O.O.3 | TBA Purchases | Purchases of TBA contracts for market making or liquidity providing. | N | Req | N | Exclude TBA purchases that are part of a Dollar Roll. |
| O.O.4 | Credit Facilities | Committed credit facilities (LRM Standards) provided by the entity. | Y | Dep | N | Maturity Bucket = earliest date the commitment could be drawn. Excludes liquidity facilities, excess margin, retail mortgage commitments. Bank and Debt Issuing SPE counterparty special rules apply. |
| O.O.5 | Liquidity Facilities | Committed liquidity facilities (LRM Standards), excluding unfunded term margin. | Y | Dep | N | Mixed credit/liquidity facilities classed as liquidity. Maturity Bucket = earliest draw date. Only product allowing counterparty 'Municipalities for VRDN Structures'. |
| O.O.6 | Retail Mortgage Commitments | Contractual commitments to originate retail mortgages. | N | Dep | N | Maturity Bucket = earliest draw date. |
| O.O.7 | Trade Finance Instruments | Documentary trade LCs, documentary/clean collection, import/export bills, trade-related guarantees. | N | Dep | N | Trade lending commitments go to O.O.4/O.O.5. |
| O.O.8 | MTM Impact on Derivative Positions | Absolute value of largest 30-consecutive-day cumulative net MTM collateral flow over the prior 24 months. | N | NA | N | Portfolio basis; do not use Internal/Internal Counterparty flags; reported in USD across all currencies. |
| O.O.9 | Loss of Rehypothecation Rights Due to a 1 Notch Downgrade | FV of collateral over which rehypothecation rights would be lost on a 1-notch downgrade. | N | Req | N | Cumulative: O.O.9 <= O.O.10 <= O.O.11 <= O.O.12. |
| O.O.10 | Loss of Rehypothecation Rights Due to a 2 Notch Downgrade | As O.O.9 for a 2-notch downgrade. | N | Req | N | Cumulative. |
| O.O.11 | Loss of Rehypothecation Rights Due to a 3 Notch Downgrade | As O.O.9 for a 3-notch downgrade. | N | Req | N | Cumulative. |
| O.O.12 | Loss of Rehypothecation Rights Due to a Change in Financial Condition | As O.O.9 for a change in financial condition up to but not including default. | N | Req | N | Cumulative. |
| O.O.13 | Total Collateral Required Due to a 1 Notch Downgrade | Cumulative FV of additional collateral counterparties would require on a 1-notch downgrade. | N | Req | N | Contractual; include additional termination events; exclude inflows from net receivable netting sets; do not double count O.O.9. Cumulative O.O.13 <= O.O.14 <= O.O.15 <= O.O.16. |
| O.O.14 | Total Collateral Required Due to a 2 Notch Downgrade | As O.O.13 for a 2-notch downgrade. | N | Req | N | Do not double count O.O.10. |
| O.O.15 | Total Collateral Required Due to a 3 Notch Downgrade | As O.O.13 for a 3-notch downgrade. | N | Req | N | Do not double count O.O.11. |
| O.O.16 | Total Collateral Required Due to a Change in Financial Condition | As O.O.13 for a change in financial condition up to but not including default. | N | Req | N | Do not double count O.O.12. |
| O.O.17 | Excess Margin | Customers' capacity to generate funding for additional purchases/short sales next day based on net equity in margin accounts (uncommitted). | N | Dep | N |  |
| O.O.18 | Unfunded Term Margin | Unfunded contractual commitments to lend to brokerage customers on margin for a term > 1 day. | N | Dep | N | Maturity Bucket = minimum contractually committed term upon a draw. |
| O.O.19 | Interest & Dividends Payable | Interest and dividends contractually payable on the entity's liabilities and equity. | N | Dep | N | Equity dividends: Collateral Class = Y-4. Exclude unsecured derivative payables. Uncertain: forecast at least 30 calendar days. Exclude interest on Covered Federal Reserve Facility Funding. Appendix II names it 'Interest and Dividends Payable'. |
| O.O.20 | Net 30-Day Derivative Payables | Net derivative cash outflow amount as set forth in the LRM Standards. | N | NA | N |  |
| O.O.21 | Other Outflows Related to Structured Transactions | Incremental potential outflows under LRM 32(b) for sponsored, unconsolidated structured transactions not in O.O.4/O.O.5. | N | NA | N |  |
| O.O.22 | Other Cash Outflows | Other material cash outflows not reported elsewhere (excludes business-as-usual expenses). | N | Dep | N | Include extraordinary cash needs (e.g., legal settlement). Comments table description at least monthly and on material change. |

### S.DC: Supplemental-Derivatives & Collateral (21 products)
Derivative asset/liability values and stocks of collateral (IM, VM, settlement payments, CCP contributions, disputes, sleeper, substitution risk/capacity). Table optional for Cat IV wSTWF<$50bn.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| S.DC.1 | Gross Derivative Asset Values | Value of derivative assets (non-netted trades plus QMNA netting sets that are assets), as if no VM exchanged. | Y | NA | N | Sub-Product 2 required. Sub-Product 2 required; Collateral Level applies. Appendix II-a also groups S.DC.1-2 with the Sub-Product list although text says Sub-Product is for S.DC.3-10 only. II-a lists Sub-Product values against S.DC.1-10 jointly, but body text requires Sub-Product only for S.DC.3-10. |
| S.DC.2 | Gross Derivative Liability Values | Value of derivative liabilities (non-netted plus QMNA netting sets that are liabilities), as if no VM exchanged. | Y | NA | N | Sub-Product 2 required. As S.DC.1. II-a lists Sub-Product values against S.DC.1-10 jointly, but body text requires Sub-Product only for S.DC.3-10. |
| S.DC.3 | Derivative Settlement Payments Delivered | Cumulative VM payments delivered to settle MTM (settled-to-market derivatives). | N | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Sub-Product and Sub-Product 2 required. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.4 | Derivative Settlement Payments Received | Cumulative VM payments received to settle MTM. | N | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Sub-Product and Sub-Product 2 required. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.5 | Initial Margin Posted - House | FV of collateral posted as IM on proprietary derivatives (stock by Collateral Class). | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Include required independent amounts not serving as VM. Sub-Product (default Non-Rehypothecatable allowed if S.DC.5-10 total < $2bn). II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.6 | Initial Margin Posted - Customer | FV of collateral posted as IM on behalf of customers (principal or agent). | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Sub-Product 2 distinguishes agent/non-guaranteed. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.7 | Initial Margin Received | FV of collateral received as IM on house and customer positions. | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Include required independent amounts not serving as VM. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.8 | Variation Margin Posted - House | FV of collateral posted as VM on proprietary derivatives. | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Exclude settlement payments (S.DC.3). Collateral Level and Netting Eligible apply. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.9 | Variation Margin Posted - Customer | FV of collateral posted as VM on behalf of customers. | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Collateral Level and Netting Eligible apply. II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.10 | Variation Margin Received | FV of collateral received as VM on house and customer positions. | Y | Req | N | Sub-Product 2 required. Sub-product required (Section 4.1). Exclude settlement payments (S.DC.4). Netting Eligible flags collateral meeting LRM 107(f)(1). II-a spelling 'Rehypothecateable Collateral ...'; body text spells 'Rehypothecatable - Unencumbered', 'Rehypothecatable - Encumbered', 'Non-Rehypothecatable'. If S.DC.5-10 total collateral < $2bn, 'Non-Rehypothecatable' may be used as default. |
| S.DC.11 | Derivative CCP Default Fund Contribution | Contributions to a CCP mutualized loss-sharing arrangement where clearing includes derivatives. | N | Req | N | FV of assets contributed, whether on or off balance sheet. |
| S.DC.12 | Other CCP Pledges and Contributions | Asset pledges (e.g., IM) and default fund contributions to CCPs where activity excludes derivatives. | N | Req | N | FV of assets contributed. |
| S.DC.13 | Collateral Disputes Deliverables | FV of collateral called by counterparties not yet delivered due to dispute. | N | NA | N | Need not report if S.DC.13+S.DC.14 distinct disputes over previous year < $500mm. Also reflected in O.O.2. |
| S.DC.14 | Collateral Disputes Receivables | FV of collateral the entity called but not yet received due to dispute. | N | NA | N | Same $500mm threshold. Also reflected in I.O.2. |
| S.DC.15 | Sleeper Collateral Deliverables | FV of unsegregated collateral the entity may be required to return because it exceeds the counterparty's requirement. | N | Req | N |  |
| S.DC.16 | Required Collateral Deliverables | FV of collateral contractually owed to a counterparty but not yet called. | N | Req | N |  |
| S.DC.17 | Sleeper Collateral Receivables | FV of collateral the entity could call or reclaim but has not yet called. | N | Req | N | Optional for Cat III <$75B wSTWF and Cat IV (US and FBO). |
| S.DC.18 | Derivative Collateral Substitution Risk | Funding risk from derivative counterparties' right to substitute lower-liquidity collateral for collateral held. | N | NA | N | Single USD value per reporting entity, after LRM haircuts. |
| S.DC.19 | Derivative Collateral Substitution Capacity | Funding capacity from the entity's right to substitute lower-liquidity collateral into collateral posted to derivative counterparties. | N | NA | N | Single USD value per entity, after LRM haircuts. Optional for Cat III <$75B wSTWF and Cat IV. |
| S.DC.20 | Other Collateral Substitution Risk | Funding risk from non-derivative counterparties' right to substitute lower-liquidity collateral. | N | NA | N | Single USD value per entity, after LRM haircuts. |
| S.DC.21 | Other Collateral Substitution Capacity | Funding capacity from the entity's right to substitute collateral posted in settled non-derivative funding trades with residual maturity > 30 days. | N | NA | N | USD only. Open bucket = capacity limited by assets held unencumbered (I.A.1/I.A.2); assets becoming unencumbered next business day reported in the bucket of that day. Optional for Cat III <$75B wSTWF and Cat IV. Note S.DC field list in Appendix I has no Maturity Bucket. |

### S.L: Supplemental-Liquidity Risk Measurement (LRM) (10 products)
Inputs for the LRM Standards: subsidiary liquidity/funding transferability, hedge termination outflows, market-maker debt buybacks, and reported LCR and NSFR ratios (decimal, 4 places).

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| S.L.1 | Subsidiary Liquidity That Cannot Be Transferred | Assets at consolidated subsidiaries in excess of their LRM net outflows that are not freely transferable to affiliates. | NA | Req | N | Internal Counterparty = lowest-level subsidiary; do not set Internal = Y. Currency and Collateral Class must reflect trapped assets. |
| S.L.2 | Subsidiary Liquidity Available for Transfer | Excess eligible HQLA at a subsidiary determined transferable per LRM 22(b)(3)(i)(B), 22(b)(3)(ii)(B) or 22(b)(4)(ii). | NA | Req | N | Internal Counterparty = subsidiary holding assets; Internal not Y. |
| S.L.3 | Unencumbered Asset Hedges - Early Termination Outflows | Cash outflows from early termination of hedges of eligible HQLA reported in I.A. | NA | Req | N | Collateral Class = type of hedged asset. |
| S.L.4 | Non-Structured Debt Maturing in Greater than 30-days - Primary Market Maker | Debt buyback outflow amount (LRM) for non-structured debt where the entity is primary market maker. | NA | NA | N | Also reported in O.W (Appendix V #10). |
| S.L.5 | Structured Debt Maturing in Greater than 30-days - Primary Market Maker | Debt buyback outflow amount (LRM) for structured debt. | NA | NA | N | Also reported in O.W. |
| S.L.6 | Liquidity Coverage Ratio | Reporting entity's LCR per LRM 10(c). | NA | NA | N | Only entities subject to LCR standalone. Decimal with 4 places (105.25% = 1.0525). |
| S.L.7 | Subsidiary Funding That Cannot Be Transferred | Stable funding at a subsidiary in excess of its RSF that cannot be transferred. | NA | NA | N | NSFR product: as of last business day of month, T+15. Only entities subject to NSFR standalone. Internal Counterparty = subsidiary; Internal not Y. |
| S.L.8 | Subsidiary Funding Available for Transfer | Excess stable funding at a subsidiary transferable per LRM 108(a)(2). | NA | NA | N | NSFR product: monthly, T+15. Standalone NSFR entities only. |
| S.L.9 | Additional Funding Requirement for Off-Balance Sheet Rehypothecated Assets | RSF amount under LRM 106(d)(3). | NA | Req | N | NSFR product: monthly, T+15. Collateral Class = rehypothecated asset type. Standalone NSFR entities only. |
| S.L.10 | Net Stable Funding Ratio | Reporting entity's NSFR per LRM 100(b). | NA | NA | N | NSFR product: monthly, T+15. Standalone NSFR entities only. Decimal with 4 places. |

### S.B: Supplemental-Balance Sheet (6 products)
Items needed with other balance sheet products to rebuild the accounting balance sheet: regulatory capital, other assets/liabilities, NPAs, counterparty netting, carrying value adjustments. Monthly or quarterly, T+15.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| S.B.1 | Regulatory Capital Element | Carrying value of regulatory capital (LRM s.3) excluding capital instruments already in O.W. | N | NA | N |  |
| S.B.2 | Other Liabilities | All other liabilities not captured in other balance sheet products, incl. intangible liabilities. | N | Dep | N |  |
| S.B.3 | Non-Performing Assets | Assets past due > 90 days or non-accrual. | N | Req | N | Non-performing loans are excluded from I.U/I.S and reported here. |
| S.B.4 | Other Assets | All other assets not captured elsewhere, incl. intangibles, life insurance and DTAs. | N | Dep | N |  |
| S.B.5 | Counterparty Netting | Offsetting of payables/receivables with a single counterparty permissible under LRM s.102. | Y | Req | N | Negative number, reported twice (asset and liability adjustment). Category I: reported every as-of date per general frequency. |
| S.B.6 | Carrying Value Adjustment | Other adjustments to arrive at carrying value per LRM s.102. | Dependent | Dep | N | Positive or negative. Uses Collection/Product/Sub-Product Reference. Counterparty required if the referenced product requires it. |

### S.I: Supplemental-Informational (6 products)
Informational items: prime brokerage client assets and wires, FRB 23A capacity, Cat IV subsidiary liquidity not transferable. No counterparty.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| S.I.1 | Long Market Value Client Assets | FV of clients' long positions in margin accounts. | NA | Req | N | Only when a broker-dealer is a material (reporting) entity. |
| S.I.2 | Short Market Value Client Assets | FV of clients' short positions in margin accounts. | NA | Req | N | Only when a broker-dealer is a reporting entity. |
| S.I.3 | Gross Client Wires Received | All wires (cash and securities) received into prime brokerage client accounts on day T. | NA | Req | N | Broker-dealer reporting entity only. Collateral Class differentiates asset categories. |
| S.I.4 | Gross Client Wires Paid | All wires (cash and securities) paid from prime brokerage client accounts on day T. | NA | Req | N | Broker-dealer reporting entity only. Collateral Class differentiates. |
| S.I.5 | FRB 23A Capacity | Unused Section 23A covered-transaction capacity. | NA | NA | N | Banks: capacity with 23A affiliates. Non-banks: capacity with each affiliated depository institution (Internal Counterparty). |
| S.I.6 | Subsidiary Liquidity Not Transferrable | Cat IV only: highly liquid assets at subsidiaries above modeled 30-day net outflows that are not freely transferable to the parent. | NA | Req | N | Internal Counterparty = lowest-level subsidiary; Internal not Y. Currency and Collateral Class reflect trapped assets. |

### S.FX: Supplemental-Foreign Exchange (3 products)
Physically settled FX: spot, forwards/futures, swaps, with two currencies (receivable Currency 1, payable Currency 2), near leg (Forward Start) and far leg (Maturity). Not required for Cat III wSTWF<$75bn and Cat IV.

| PID | Product | Meaning | CP | Coll | FS | Notes |
|---|---|---|---|---|---|---|
| S.FX.1 | Spot | Single outright currency exchange with delivery per local market convention (usually T+2). | Y | NA | Y | Report both receivable (Currency 1) and payable (Currency 2) sides. |
| S.FX.2 | Forwards and Futures | Physical exchange of two currencies at an agreed rate for delivery at least two business days in the future (forwards and futures). | Y | NA | Y |  |
| S.FX.3 | Swaps | Near-leg exchange and reverse far-leg exchange of two currencies (FX swaps and cross-currency swaps). | Y | NA | Y | Near leg in Forward Start fields, far leg in Maturity fields. If near leg settled: no Forward Start Bucket but keep near amounts. Periodic interest on CCS reported in I.O.1/O.O.1, not here. |


### 4.1 Sub-product lists (Appendix II-a)
- **I.A.2 Capacity**: Federal Reserve Bank (FRB), Swiss National Bank (SNB), Bank of England (BOE), European Central Bank (ECB), Bank of Japan (BOJ), Reserve Bank of Australia (RBA), Bank of Canada (BOC), Other Central Bank (OCB), Federal Home Loan Bank (FHLB), Other Government Sponsored Entity (Other GSE).
- **I.A.3 / I.A.4**: the eight central banks above plus Currency and Coin.
- **I.S.4**: Level 1 / Level 2a / Level 2b / Non-HQLA Pledged; No Collateral Pledged. This is the HQLA level of the collateral the firm *pledged*.
- **O.S.4**: Level 1 / Level 2a / Level 2b / Non-HQLA Received; No Collateral Received.
- **O.S.6**: the eight central banks plus Covered Federal Reserve Facility Funding (FRFF).
- **O.S.7 / O.S.8**: External Cash Transactions; External Non-Cash Transactions; Firm Longs; Customer Longs; Unsettled - Regular Way; Unsettled - Forward. An affiliate-sourced short is "External" at the subsidiary and "Firm Longs" at the consolidated level.
- **O.S.9 / O.S.10**: Firm Short (O.S.8 hedges excluding the "Firm Longs" sub-product); Synthetic Customer Long; Synthetic Firm Sourcing; Futures; Other; Unhedged.
- **I.S.9 / I.S.10**: Physical Long Position; Synthetic Customer Short; Synthetic Firm Financing; Futures; Other; Unhedged.
- **S.DC.3-S.DC.10** (II-a lists them against S.DC.1-10): Rehypothecatable - Unencumbered; Rehypothecatable - Encumbered; Non-Rehypothecatable; Segregated Cash; Non-Segregated Cash. II-a spells the first three "Rehypothecateable Collateral Unencumbered/Encumbered" and "Non-Rehypothecateable Collateral". **Sub-Product 2** for S.DC.1-10 is listed in Section 2.2.

### 4.2 Table-level guidance an implementer must encode
- **I.A**: no Counterparty field. Unencumbered loans and leases appear in I.A **and** in I.U/I.S. For capacity drawn against a pool, encumber the lowest-quality assets first.
- **I.U / I.S**: fully performing loans only. Non-performing loans (90+ days past due or non-accrual) go to S.B.3. Make no amortization or prepayment assumptions. A forward-starting amortizing loan splits its Forward Start Amount across products to match each period's principal. Syndicated loans: report only the reporting entity's share. Overdrafts count as I.U. I.S is reported gross (FIN 41 does not apply), and its collateral class reflects the actual collateral held on T.
- **I.O**: has no Sub-Product field. All I.O products are forward-start excluded.
- **O.W**: conduit issuance is reported as if on-balance-sheet at the reporting entity that consolidates it. Repos used to move assets to or from the conduit are not reported. Lines of support are reported in O.O only when the issuance and the line sit in different legal entities, and never at the consolidated level. Discount instruments report the final obligation in Maturity Amount (not in O.O.19). Other periodic interest goes to O.O.19.
- **O.S**: principal only (interest goes to O.O.19). Collateral Value = fair value of collateral pledged. Reported gross. Collateral class reflects the collateral pledged on T.
- **O.D**: reported by depositor counterparty type. Collateralized deposits use Collateral Class and Collateral Value. No forward start fields.
- **O.O**: for O.O.4-O.O.7, report collateral the counterparty has posted (or must post on draw) only if the bank may legally and operationally re-use it. If a range of categories is acceptable, use the lowest. Commitments use the earliest possible draw date as Maturity Bucket.
- **S.DC**: S.DC.3-10 are **stocks** of collateral. The flows (calls) are I.O.2/O.O.2.
- **S.FX**: physically settled FX only (no NDFs or CFDs). Forward Start fields = near leg; Maturity fields = far or final leg. Spot, forwards and futures have a single settlement, which is reported as the maturity. Options: Maturity Bucket = expiry; Forward Start Bucket = first possible settlement date. European options on forwards use the same bucket in both fields. European swaptions: exercise date goes in Forward Start and final swap maturity in Maturity. Report sold options ignoring barriers or preconditions. Variable-rate options use a best-estimate rate. Decompose complex structures into legs. CCS periodic interest goes to I.O.1/O.O.1. Margin goes to I.O.2/O.O.2. Unlisted currencies are converted to USD with Converted = True.

---

## 5. Value lists

### 5.1 Asset categories (Appendix III; `asset_categories.csv`, 91 codes)
The "-Q" suffix means the asset meets every asset-specific test in Reg WW section 20. The same code without "-Q" is the non-HQLA version of that asset type.
- **HQLA Level 1 (12)**: A-0-Q Cash; A-1-Q U.S. Treasury; A-2-Q U.S. agency debt with USG guarantee; A-3-Q vanilla (incl. pass-through MBS) debt guaranteed by a fully-guaranteed U.S. agency; A-4-Q structured agency-guaranteed debt; A-5-Q other USG-guaranteed debt; S-1-Q non-U.S. sovereign 0% RW; S-2-Q MDB/supranational 0% RW; S-3-Q 0% RW sovereign/MDB/supranational guaranteed; S-4-Q non-0% RW sovereign supporting same-jurisdiction home-currency outflows; CB-1-Q central bank 0% RW; CB-2-Q non-0% RW non-U.S. central bank supporting home-currency outflows.
- **HQLA Level 2a (7)**: G-1-Q GSE senior to preferred debt; G-2-Q vanilla GSE-guaranteed (incl. pass-through MBS); G-3-Q structured GSE-guaranteed; S-5-Q sovereign 20% RW; S-6-Q MDB/supranational 20% RW; S-7-Q 20% RW guaranteed; CB-3-Q non-U.S. central bank 20% RW.
- **HQLA Level 2b (4)**: E-1-Q U.S. equities in the Russell 1000; E-2-Q non-U.S. equities on a supervisor-designated index in USD or the outflow currency; IG-1-Q IG corporate debt; IG-2-Q IG municipal obligations.
- **Non-HQLA, failing section 20 tests (21)**: A-2 to A-5, S-1 to S-7, CB-1 to CB-3, G-1 to G-3, E-1, E-2, IG-1, IG-2. There is no A-0 or A-1 without -Q.
- **Non-HQLA other (47)**: S-8 other sovereign/supranational; CB-4 other central bank; G-4 GSE debt other than senior/preferred; E-3 to E-10 (other U.S./non-U.S. equity, ETFs, mutual funds, preferred shares, warrants, options); IG-3 to IG-8 (IG ABS vanilla/structured, private-label pass-through and structured CMBS/RMBS, covered bonds, non-GO municipal/PSE); N-1 to N-8 (non-IG equivalents plus non-IG U.S. municipal GO and corporate debt); L-1 to L-12 loans (GSE-eligible conforming residential mortgages, other GSE-eligible, other 1-4 family, multifamily, home equity, credit card, auto, other consumer, CRE, C&I, all other, USG-agency-guaranteed); Y-1 to Y-4 (own debt of parent / bank / other incl. conduits; equity investment in affiliates); C-1 commodities; P-1 residential property; P-2 other physical property; LC-1 GSE letters of credit; LC-2 other LCs incl. bankers' acceptances; **Z-1 all other assets** (default for unknown class in I.O.2).

### 5.2 Maturity buckets (Appendix IV-a; `maturity_buckets.csv`, 76 values)
The values are: `Open`; `Day 1` to `Day 60` (calendar days after T); `61 - 67 Days`, `68 - 74 Days`, `75 - 82 Days`, `83 - 90 Days` (weekly: 7, 7, 8 and 8 days); `91 - 120 Days`, `121 - 150 Days`, `151 - 179 Days`; `180 - 270 Days`, `271 - 364 Days`; `>= 1 Yr <= 2 Yr`, `>2 Yr <= 3 Yr`, `>3 Yr <= 4 Yr`, `>4 Yr <= 5 Yr`, `>5 Yr`; `Perpetual`.

**Tailoring (Appendix IV-b)**:
| Firms | Rule |
|---|---|
| (1) U.S. Cat I and II; FBO Cat II | All products use all 76 buckets. |
| (2) U.S. and FBO Cat III, and Cat IV with wSTWF > $50bn | Within 1 year, use the 70 buckets Open to 271-364 Days, plus Perpetual. Non-perpetual maturities of 1 year or more may be aggregated: (a) **outflow and supplemental** products into `>= 1 Yr <= 2 Yr`; (b) **inflow** products into `>5 Yr`. |
| (3) U.S. and FBO Cat IV with wSTWF < $50bn | (a) I.A.1, I.A.2, I.A.7: `Open` if residual maturity < 6 months, `271 - 364 Days` if >= 6 months and < 1 year, `>5 Yr` if >= 1 year; Perpetual stays Perpetual. (b) I.U.6 and I.S.7 loan flows may be split into `Day 30` (<= 30 days) and `>5 Yr` (> 30 days). (c) Other inflows: as in (2)(b). (d) Outflows and supplemental: as in (2)(a). |

---

## 6. Double counting (Appendix V)
The general rule is that a transaction is reported once per reporting entity. The appendix lists indicative exceptions where reporting twice is expected (the list may not be exhaustive):
1. Third-party exposures at subsidiaries that are reporting entities appear both at the subsidiary and in the consolidated entity.
2. Collateral swaps appear in both I.S.4 and O.S.4.
3. Collateral received via secured lending and pre-positioned at a central bank or GSE appears in I.S (with `Unencumbered` = false) and in I.A.2.
4. Loans and leases appear in I.U/I.S by counterparty and in I.A at market value.
5. Encumbered assets appear in I.A.7 and, through Collateral Value or Market Value, in the O.W/O.S/S.DC product they secure.
6. Unsecured derivative cash flows in the next 30 days appear in I.O.1/O.O.1 and in I.O.7/O.O.20.
7. Derivative collateral flows in the next 30 days appear in I.O.2/O.O.2 and in I.O.7/O.O.20.
8. FX maturing within 30 days appears in S.FX.1-3 and in I.O.7/O.O.20.
9. Forward securities purchases (I.A.6) and sales (O.S.8, sub-product "Unsettled (Forward)") within 30 days are also included in I.O.7/O.O.20.
10. Debt maturing beyond 30 days where the firm is primary market maker appears in O.W and in S.L.4/S.L.5.
11. O.O.13-16 are cumulative: 1-notch <= 2-notch <= 3-notch <= change in financial condition.
12. O.O.9-12 are cumulative in the same way.
13. I.O.2 with Maturity Bucket = Open also appears in the stock in S.DC.7/S.DC.10.
14. O.O.2 with Maturity Bucket = Open also appears in S.DC.5/6/8/9.
15. S.DC.14 also appears in I.O.2.
16. S.DC.13 also appears in O.O.2.
17. S.DC.17 (sleeper receivables) is "also included in" S.DC.5/6/8/9 (posted).
18. S.DC.15 (sleeper deliverables) is "also included in" S.DC.7/10 (received).
19. S.L.1, S.L.2, S.L.7, S.L.8 and S.I.6 must correspond to amounts reported elsewhere.
20. O.D.12 balances also appear in the product of the close-of-business liability.
21. I.O.8 securities also appear at market value in I.A.1/I.A.2.

Other cross-reporting rules from the product text:
- I.A.6 and the O.S.8 "Unsettled - Forward" sub-product also feed I.O.7/O.O.20.
- O.S.5 and O.S.6 amounts and collateral are *not* included in I.A.2.
- Conduit repos are not reported.
- Consolidated reporting excludes lines of support.

---

## 7. Ambiguities and implementer decisions
1. **Required vs dependent fields (resolved 2026-12-11).** The red/blue colouring of Appendix I was read from the rendered PDF pages 85–86, and `fields.csv` `required` was corrected to match: 62 of 219 rows changed.
   - 33 rows that had been inferred as dependent are mandatory (red). Examples: `Internal` in every table that has it; I.S/O.S `Collateral Class`, `Collateral Value`, `Treasury Control`, `Settlement` and `Counterparty`; O.D `Counterparty` and `Trigger`; I.A `Lendable Value`, `Collateral Class`, `Treasury Control` and `Accounting Designation`; S.FX `Counterparty` and `Settlement`.
   - 4 S.B rows are dependent (blue), not mandatory: `Collection Reference`, `Product Reference`, `Market Value` and `Maturity Amount`. Only Reporting Entity, Product, Maturity Bucket and Internal are red in S.B.
   - The 25 former `firm_conditional` rows take their colour: Business Line is red; G-SIB, Risk Weight and Loss Absorbency are blue.
   - "Mandatory" means mandatory for the table, and the legend notes that it "may vary for each product". Product-level relief, such as Appendix II-c collateral class N/A and II-a sub-product lists, still applies, so validation should combine `fields.csv` with `products.csv`.
   - Appendix II-b (counterparty) and II-c (collateral class) were also checked visually for all 147 products (PDF pages 89–91 and 92–95). `products.csv` `counterparty_required` and `collateral_class_required` match the PDF in every row, and no change was needed.
2. **Literal encodings are not specified**:
   - The `Product` field could hold "1", "Unencumbered Assets" or "I.A.1".
   - Flags are written variously as "Yes", "Y", "True" and "false".
   - Sub-product spelling differs between body abbreviations (FRB, FRFF, "Rehypothecatable - Unencumbered") and the Appendix II-a long forms (including the typo "Rehypothecateable").
   - Counterparty short forms (GSE) differ from the long forms (Government Sponsored Entity).
   - Bucket labels differ: IV-a has `>5 Yr` and `>= 1 Yr <= 2 Yr`; IV-b has "> 5 Years" and "≥ 1 Year and ≤ 2 Years", and once "> 1 Year and ≤ 2 Years".
   - Pick one canonical vocabulary and an alias map.
3. **Product name variants**: O.D.8 (Accounts vs Deposits); O.O.19 ("&" vs "and"); O.W.1/2 naming; S.L.3-5 use en-dashes (the CSV uses ASCII hyphens).
4. **Inconsistencies between Appendix I and the field definitions**:
   - I.A lists `Internal Counterparty` but not `Internal`.
   - S.B has no `Business Line` (the definition says all tables except S.L and Comments).
   - S.B has `Encumbrance Type` (not in its definition).
   - I.O carries forward start fields, but every I.O product is excluded in II-d.
   - S.DC has no `Maturity Bucket`, yet S.DC.21 requires bucketed values.
   - S.L and S.I have no Maturity Bucket, Counterparty or Currency columns drawn, though Currency is implied.
   - S.FX text calls the field [Forward Start Maturity Bucket]; Appendix I calls it Forward Start Bucket.
5. **S.DC Sub-Product scope**: II-a groups S.DC.1-10, but the text requires Sub-Product only for S.DC.3-10. The CSV leaves S.DC.1-2 sub-product empty and notes this.
6. **Counterparty coverage gaps**: O.W.17 is named as non-tradable (reported by counterparty) but is missing from II-b. I.O.6 uses Counterparty for loan interest but is not in II-b. O.S.8 is in neither list.
7. **Appendix V items 17 and 18** appear cross-wired (sleeper *receivables* included in collateral *posted*, and vice versa). Implement as written or confirm.
8. **O.O.19 equity dividends -> Y-4**, which is described as "Equity investment in affiliates". This is odd but explicit.
9. **IG-2** is described as "IG municipal obligations" for -Q and "IG U.S. municipal general obligations" for non-Q.
10. **Day bounds for year buckets** (365/730/1095/1460/1825) are a convention. The text only gives year ranges. Leap-year handling and business-day rolling (settlement on the next good business day) must be decided.
11. **Category edge cases**: (2) in IV-b uses "> $50B" and (3) uses "< $50B", so exactly $50bn is unassigned. Relief elsewhere uses ">= $50bn" or "< $50bn".
12. **S.B amount field**: which of Market Value, Maturity Amount or Collateral Value carries the adjustment is not specified per product.
13. **Comments table**: the `Collection` value list is not given (assume the table codes). There is a frequent requirement to describe "Other" products and counterparties, at least monthly and on material change.
14. Products marked "consult supervisory team" (I.O.9, O.W.19, O.D.15, Counterparty "Other") have no deterministic rule. The generator should treat them as low-volume catch-alls.
