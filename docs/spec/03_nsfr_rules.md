# 03 — NSFR rules map (12 CFR 249 subpart K) and STWF mapping summary

Status: draft design spec. Sources, read in full for this section:

- `part249.txt`: 12 CFR part 249, current as of 2026-12-09. Cited as "§249.x".
- `fr2052a.txt`: FR 2052a instructions dated 2025-02-26. Cited as "2052a p./line" or "App. VIII T<n>" (Appendix VIII table n) and "App. VII T<n>".

Companion files: `nsfr_mapping.csv` (121 rows: all 114 Appendix VIII tables plus 2 rules-of-construction rows) and `stwf_mapping.csv` (125 rows: all 24 Appendix VII tables). Section 12 defines the filter grammar both files use.

Every rule below comes from the source text. Where this spec adds an engine decision that the text does not settle, it is marked **[JUDGMENT]** and listed again in section 14.

---

## 1. Applicability and required stable funding (RSF) adjustment percentage

### 1.1 Who is subject (§249.1(b))

A Board-regulated institution is subject to the minimum stable funding standard if it is one of the following:

- a global systemically important BHC;
- a GSIB depository institution;
- a Category II Board-regulated institution;
- a Category III Board-regulated institution;
- a Category IV Board-regulated institution with **$50 billion or more** in average weighted short-term wholesale funding (§249.1(b)(1)(i)(A)–(E));
- a covered nonbank company (§249.1(b)(1)(ii)), with standards set by rule or order (§249.1(c));
- a firm the Board designates (§249.1(b)(1)(iii)), with a transition period set by the Board (§249.120(a)(2)).

Exclusions: a bridge financial company or its subsidiary, and a new or bridge depository institution (§249.1(b)(2)).

**Category definitions** are in §249.3:

- Category II, III and IV holding companies are those identified under 12 CFR 252.5 or 238.10. That text was not provided.
- Category II and III also cover state member banks with ≥ $10 billion total consolidated assets that are consolidated subsidiaries of such holding companies, and standalone state member banks that meet the size and risk-indicator tests. For example, a standalone Category III state member bank has $100–250 billion in total consolidated assets plus one of: ≥ $75 billion nonbank assets, ≥ $75 billion off-balance-sheet exposure, or ≥ $75 billion weighted STWF (§249.3 "Category III", para. (4)(ii)(B)).
- "Category IV Board-regulated institution" covers only holding companies and U.S. IHCs (§249.3). A depository subsidiary of a Category IV firm is therefore not itself subject.

**Average weighted short-term wholesale funding** is the average of weighted STWF over the four most recent calendar quarters as reported quarterly on the FR Y-15. If fewer quarters have been filed, use the most recent quarter or the average of the quarters filed (§249.3). The FR 2052a instructions point to 12 CFR 252.2 for the same term (2052a line 316).

### 1.2 RSF adjustment percentage (§249.105(b), Table 1)

| Institution | RSF adjustment % |
|---|---|
| Global systemically important BHC or GSIB depository institution | 100 |
| Category II Board-regulated institution | 100 |
| Category III with ≥ $75 bn average wSTWF, and any Category III that is a consolidated subsidiary of such an institution | 100 |
| Category III with < $75 bn average wSTWF, and any Category III that is a consolidated subsidiary of such an institution | 85 |
| Category IV with ≥ $50 bn average wSTWF | 70 |
| Category IV with < $50 bn average wSTWF | not subject (no row in Table 1; outside §249.1(b)(1)(i)) |

The percentage multiplies the **whole** RSF amount, including the derivatives RSF amount (§249.105(a)). It does not touch ASF.

**Transitions (§249.105(c); §249.120(b)(1)):**

- When the percentage increases, the firm may keep the lower percentage until the first day of the **third** calendar quarter after the increase.
- When it decreases, the firm must keep the higher percentage until the first day of the **first** calendar quarter after the decrease.

**Initial application (§249.120(a)(1)):** a firm that becomes subject after July 1, 2021 under §249.1(b)(1)(i) or (ii) must comply from the first day of the third calendar quarter after it becomes subject.

**Exit (§249.120(b)(2)):** a firm that falls out of scope on the four-most-recent-quarters tests may stop complying from the first day of the next calendar quarter.

Engine configuration: `category ∈ {GSIB, II, III, IV}`, `avg_wstwf` (from FR Y-15, or from the STWF engine as an estimate, see section 13), `is_consolidated_sub_of`, and `effective_pct_history` so the transition rules can be applied.

---

## 2. NSFR formula (§249.100)

NSFR = ASF amount / RSF amount, both as of the calculation date. The ratio must be **≥ 1.0 on an ongoing basis** (§249.100(a)–(b)).

- ASF amount (§249.103) = Σ carrying value × ASF factor, using §249.104 or §249.107(c), with consolidation per §249.109.
- RSF amount (§249.105(a)) = adjustment% × [Σ carrying value of assets × RSF factor (§249.106) + Σ undrawn credit and liquidity facilities × RSF factor + derivatives RSF amount (§249.107(b))]. Assets already counted in the derivatives RSF amount are excluded from the first term.

**App. VIII summary formulas** (visually verified against PDF pages 195–196, App. VIII pp.1–2):

- NSFR = ASF amount / RSF amount.
- ASF amount = Σ_a ASF Amount Values_a × ASF factor_a − Deduction of non-transferrable excess subsidiary stable funding (§.109). In the CSV this is T114, with factor −1.
- RSF amount = Non-derivative RSF amount + Derivative RSF amount, where Non-derivative RSF amount = Σ_r RSF Amount Values_r × RSF factor_r over all RSF tables except the §.107 subsection (T102–T113).

**Divergence:** the App. VIII RSF formula has **no RSF adjustment percentage**. §249.105(a) multiplies the whole sum, derivatives RSF included, by the §249.105(b) percentage. The engine follows the rule: RSF = adjustment% × (Non-derivative RSF + Derivative RSF) (section 12.3 step 7). For GSIB, Category II and Category III ≥ $75bn firms the adjustment is 100%, so the two agree.

FR 2052a stores some NSFR results directly: S.L.10 reports the NSFR as a decimal with four decimal places (e.g., 1.0525). Engine output should follow the same convention.

---

## 3. Maturity rules (§249.101; §249.31(a))

- **NSFR liabilities** mature per §249.31(a)(1), whether or not §249.32 applies. Use the earliest possible date, as follows:
  - Assume an investor or funds-provider option that shortens maturity is exercised at the earliest date.
  - Assume an investor or funds-provider option to extend is not exercised.
  - Assume a firm option that shortens maturity is exercised, unless the original maturity is > 1 year and the option is not effective for 180 days after issuance, or the counterparty is a sovereign, GSE or PSE. In those cases use the original maturity.
  - Assume a firm option to extend is not exercised.
  - Disregard notice periods.
  - Contingent options triggered only by regulatory action or changes in law are excluded (§249.101(a), §249.31(a)(1)(i)–(v)).
- **Assets** mature per §249.31(a)(2), whether or not §249.33 applies. Use the latest possible date; for example, assume a borrower option to extend is exercised (§249.101(b)).
- **Perpetual** items mature ≥ 1 year after the calculation date (§249.101(c)).
- **Open maturity** items mature on the first calendar day after the calculation date. A deferred tax liability instead matures on the first day it could be realized (§249.101(d)).
- **Principal payments due before final maturity**, such as amortization, mature on their contractual due date (§249.101(e)).

FR 2052a carries these conventions. [Maturity Bucket] must follow §31(a)(1)/(2), and deferred tax liabilities must follow §101(d) (2052a p.22). The engine therefore reads maturity from the bucket and does not recompute it.

**Maturity tokens used in the CSVs.** Bucket values are from App. IV-a.

| Token | FR 2052a Maturity Bucket values |
|---|---|
| `OPEN` | Open |
| `LT_6M` | Open, Day 1…Day 60, 61-67, 68-74, 75-82, 83-90, 91-120, 121-150, 151-179 Days |
| `LT_6M_EXCL_OPEN` | LT_6M without Open |
| `GE_6M_LT_1Y` | 180-270 Days, 271-364 Days |
| `LT_1Y` | LT_6M + GE_6M_LT_1Y |
| `GE_6M` | GE_6M_LT_1Y + GE_1Y |
| `GE_1Y` | >= 1 Yr <= 2 Yr, >2 Yr <= 3 Yr, >3 Yr <= 4 Yr, >4 Yr <= 5 Yr, >5 Yr, Perpetual |

- **Open is inside "less than".** App. VIII footnote 2 says a "less than" condition with no explicit lower bound includes the Open bucket unless the table says "but not Open". `LT_*` tokens therefore include Open.
- **Collapsed buckets for smaller firms.** Category III and IV firms may report ≥ 1-year flows in one aggregate bucket (App. IV-b): "≥ 1 Yr ≤ 2 Yr" for outflows, "> 5 Yr" for inflows. A Category IV firm with wSTWF < $50 bn may also report I.A.1/2/7 in Open, 271-364 Days and > 5 Years. Both are compatible with the tokens.
- **Day 180 [JUDGMENT].** The rule's "six months" is mapped to the 2052a boundary at Day 180, so 180-270 Days counts as ≥ 6 months. Calendar six months can be 181–184 days.

---

## 4. Rules of construction (§249.102) and carrying value

- **Balance-sheet metric.** Only on-balance-sheet items get an ASF or RSF factor, unless subpart K says otherwise (§249.102(a)). The off-balance-sheet exceptions are:
  - undrawn committed facilities (§249.106(a)(2));
  - CCP default fund contributions and initial margin, whether or not on balance sheet (§249.107(b)(6)–(7));
  - off-balance-sheet rehypothecated assets (§249.106(d)).
- **Carrying value** is the GAAP balance-sheet value (§249.3).
- **Netting (§249.102(b)).** SFT and asset-exchange receivables and payables with the same counterparty that were offset on balance sheet are treated as if on balance sheet at carrying value, unless 12 CFR 217.10(c)(2)(v)(A)–(C) are met. App. VIII implements this through **S.B.5 Counterparty Netting**: negative Maturity Amount values, reported twice, once against the asset side and once against the liability side.
- **Securities received in an asset exchange (§249.102(c)).** If the firm is the securities lender, carries the received security on its balance sheet, and has not rehypothecated it, the received security gets no RSF factor and the return obligation gets no ASF factor.
- **S.B.6 Carrying Value Adjustment.** Positive or negative Market Value or Maturity Amount adjustments that bring 2052a balances to carrying value. Examples: HTM book value, accrued interest, fair-value loans (App. VIII "Rules of construction").
- **Engine:** the two adjustment products (CSV rows `NSFR-ADJ-1/2`) carry no factor of their own. Each S.B.5/S.B.6 record is routed through its reference fields (Product Reference, Sub-Product Reference, Counterparty, Maturity Bucket, Collateral Class, etc.) to the ASF or RSF table its referenced product would hit, and takes that table's factor.

---

## 5. ASF amount and ASF factors (§249.103–104)

ASF = Σ (carrying value × factor) over NSFR regulatory capital elements and NSFR liabilities.

- An **NSFR regulatory capital element** is a CET1, AT1 or Tier 2 element before §217.22 adjustments and deductions. Non-qualifying instruments being phased out are excluded (§249.3).
- An **NSFR liability** is any balance-sheet liability or equity that is not a capital element.

In the tables below, "FSE" means financial sector entity (investment adviser, investment company, pension fund, non-regulated fund, regulated financial company, identified company, §249.3) and "CB" means central bank.

### 100% ASF (§249.104(a))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (a)(1) | NSFR regulatory capital element | T1 (S.B.1), T2 (O.W.11/12 with Loss Absorbency = Capital) |
| (a)(2) | NSFR liability with maturity ≥ 1 year that is not (d)(9) (a retail non-deposit, non-security liability) and not a retail deposit or brokered deposit from retail | T3–T7 |

### 95% ASF (§249.104(b))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (b)(1) | Stable retail deposit, regardless of maturity or collateral. "Stable" means entirely covered by deposit insurance and either held in a transactional account or backed by another established relationship (§249.3). | T8 |
| (b)(2) | Affiliated sweep deposit from a retail customer that is entirely insured and that the firm demonstrates to the Board is highly unlikely to be withdrawn in stress | T9 |

### 90% ASF (§249.104(c)): retail-provided funding

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (c)(1) | Retail deposit other than a stable retail deposit or brokered deposit | T10, T11 |
| (c)(2) | Brokered reciprocal deposit, fully insured | T12 |
| (c)(3) | Affiliated sweep deposit not meeting (b)(2) | T13, T14 |
| (c)(4) | Non-reciprocal, non-sweep brokered deposit, not in a transactional account, maturing ≥ 1 year | T15 |

### 50% ASF (§249.104(d))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (d)(1) | Unsecured wholesale funding from non-FSE, non-CB, maturing < 1 year; not a security issued and not an operational deposit | T16, T17 |
| (d)(2) | Secured funding from non-FSE, non-CB, maturing < 1 year; not an operational collateralized deposit | T18, T19 |
| (d)(3) | Unsecured wholesale funding from FSE or CB maturing ≥ 6 months and < 1 year; not a security and not an operational deposit | T20, T21 |
| (d)(4) | Secured funding from FSE or CB maturing ≥ 6 months and < 1 year | T22, T23 |
| (d)(5) | Security issued maturing ≥ 6 months and < 1 year | T24 |
| (d)(6) | Operational deposit | T25 |
| (d)(7) | Retail brokered deposit not covered by (c) or (e)(2) | T26 |
| (d)(8) | Retail sweep deposit not covered by (b) or (c) | T27 |
| (d)(9) | Retail non-deposit, non-security liability | T28–T31 |
| (d)(10) | Any other liability maturing ≥ 6 months and < 1 year | T32, T33 |

### 0% ASF (§249.104(e))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (e)(1) | Trade date payable that settles within the lesser of the market standard and 5 business days | T34 |
| (e)(2) | Retail non-reciprocal, non-sweep brokered deposit, not in a transactional account, maturing < 6 months | T35 |
| (e)(3) | Security issued maturing < 6 months | T36 |
| (e)(4) | Liability to FSE or CB maturing < 6 months or open; not a security and not an operational deposit | T37–T41 |
| (e)(5) | Any other liability maturing < 6 months | T42–T44 |
| §249.107(c) | NSFR derivatives liability amount, and obligations to return initial or variation margin received | no table; contributes 0 |

---

## 6. RSF amount and RSF factors (§249.105–106)

Unencumbered assets and commitments get the §249.106(a) factor, unless §249.107(b) (derivatives) or §249.106(b)–(d) applies.

### 0% RSF (§249.106(a)(1))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (i) | Currency and coin | T45 |
| (ii) | Cash items in process of collection | T46 |
| (iii) | Reserve Bank balance or other Reserve Bank claim maturing < 6 months | T47–T51 |
| (iv) | Foreign central bank claim maturing < 6 months | T47–T51 |
| (v) | Trade date receivable that settles at market standard and is not more than 5 business days past the scheduled settlement date | T53 |
| (vi) | Any other level 1 liquid asset | T52, T54 |
| (vii) | Secured lending < 6 months, secured by level 1, borrower is FSE or its consolidated subsidiary, and the firm keeps the right to rehypothecate for the life of the trade | T55 |

### 5% RSF (§249.106(a)(2))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (a)(2) | Undrawn amount of a committed credit or liquidity facility extended by the firm. Measured as the entire unused amount drawable within one year. | T56 |

### 15% RSF (§249.106(a)(3))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (i) | Level 2A liquid asset | T57, T58 |
| (ii) | Secured lending or unsecured wholesale lending < 6 months to FSE or its subsidiary, other than (a)(1)(vii) items and operational deposits | T59–T61 |

### 50% RSF (§249.106(a)(4))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (i) | Level 2B liquid asset | T62 |
| (ii) | Secured or unsecured lending to FSE or CB maturing ≥ 6 months and < 1 year, other than operational deposits | T63, T64 |
| (iii) | Operational deposit placed at an FSE | T65 |
| (iv) | Any other asset maturing < 1 year, e.g. wholesale non-FSE lending or retail lending | T66–T71 |

### 65% RSF (§249.106(a)(5))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (i) | Retail mortgage maturing ≥ 1 year with risk weight ≤ 50% (Reg Q subpart D) | T72 |
| (ii) | Other secured, unsecured or retail lending to non-FSE maturing ≥ 1 year with risk weight ≤ 20% | T73–T76 |

### 85% RSF (§249.106(a)(6))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (i) | Retail mortgage maturing ≥ 1 year with risk weight > 50% | T77 |
| (ii) | Other lending to non-FSE maturing ≥ 1 year with risk weight > 20% | T78–T81 |
| (iii) | Publicly traded common equity that is not HQLA | T82 |
| (iv) | Other non-HQLA security maturing ≥ 1 year | T83 |
| (v) | Exchange-traded commodity (DCM, SEF or other exchange) | T84 |

### 100% RSF (§249.106(a)(7), (b))

| Para. | What qualifies | App. VIII tables |
|---|---|---|
| (a)(7) | Everything else, including lending to FSE maturing ≥ 1 year | T85–T88 |
| (b) | Nonperforming asset (past due > 90 days or nonaccrual), regardless of anything else | T89 (S.B.3) |

### 6.1 Encumbrance (§249.106(c))

"Encumbered" (§249.3) means either:

- subject to a legal, regulatory, contractual or other restriction on monetization; or
- pledged, explicitly or implicitly, to secure or credit-enhance a transaction.

Exception: a pledge to a central bank or GSE is not encumbrance if no credit is currently extended against it and it is not needed for payment-services access. FR 2052a reports such assets as I.A.2 Capacity, which App. VIII treats as unencumbered.

The RSF factor depends on the remaining encumbrance period:

| Remaining encumbrance | RSF factor |
|---|---|
| < 6 months | same as unencumbered (§249.106(c)(1)(i)) |
| ≥ 6 months and < 1 year, unencumbered factor ≤ 50% | 50% (§249.106(c)(1)(ii)(A)) |
| ≥ 6 months and < 1 year, unencumbered factor > 50% | unencumbered factor (§249.106(c)(1)(ii)(B)) |
| ≥ 1 year | 100% (§249.106(c)(1)(iii)) |

- If the encumbrance period is longer than the asset's maturity, use the encumbrance period (§249.106(c)(2)).
- An asset in a segregated customer-protection account is **not** encumbered solely because of the segregation (§249.106(c)(3)).
- Derivative-related encumbrance is carved out to §249.107(b).

**FR 2052a implementation:**

- The encumbrance period is the [Effective Maturity Bucket]. For collateral swaps and rehypothecated collateral it takes the longer of the two encumbrances (2052a p.23).
- The encumbrance reason is the [Encumbrance Type] (2052a p.28).
- Unencumbered tables require Effective Maturity "< 6 Months or NULL" for assets whose unencumbered RSF is ≤ 50%, and "< 1 Year or NULL" for assets whose unencumbered RSF is > 50%.
- Encumbered 6–12-month tables (T90–T96) carry only assets whose unencumbered RSF is ≤ 50% (App. VIII footnote 3). Encumbered ≥ 1-year tables are T97–T100.
- Every asset table excludes Encumbrance Type ∈ {Derivative VM, Derivative IM and DFC, Covered Federal Reserve Facility Funding}. Those assets are handled by §249.107 or excluded by §249.108.

### 6.2 Off-balance-sheet rehypothecated assets (§249.106(d))

This applies when an NSFR liability is secured by, or arises from selling (e.g., a short sale), an off-balance-sheet asset, other than variation margin received. The firm assigns an RSF factor as if encumbered for the longer of the liability's remaining maturity and any other applicable encumbrance:

- **(d)(1)** asset received under a lending transaction → apply to the **lending transaction**. In App. VIII this is the I.S Effective Maturity Bucket (T95, T99).
- **(d)(2)** asset received under an asset exchange → apply to the **asset provided** in the exchange. In App. VIII this is I.A.7 with Effective Maturity Bucket (T90, T91, T96, T97).
- **(d)(3)** asset received otherwise → apply to the **on-balance-sheet asset resulting** from the rehypothecation. App. VIII T101 takes the firm-computed amount from **S.L.9**, which "refers to a reporting entity's required stable funding amount under section 106(d)(3)" (2052a p.72). The engine therefore uses factor 1.0.

Firm short positions: when collateral received is delivered into a firm short, Effective Maturity = "Open" (2052a p.23).

---

## 7. NSFR derivatives amounts (§249.107): algorithm

Scope (§249.107(a)): all derivative transactions, including cleared customer derivatives where the firm acts as agent, to the extent they are on balance sheet under GAAP.

Work per **unit** u, where a unit is either a QMNA netting set or a single derivative not subject to a QMNA.

1. **Derivatives asset value** (§249.107(f)(1)). AV_u is the asset value after netting VM received that meets **all** of the following conditions:
   - cash VM: not segregated; under a QMNA or a contract that requires net settlement of payments including VM; calculated and transferred daily on mark-to-fair-value; in a currency acceptable under the contract;
   - level 1 securities VM: the same conditions, and the firm keeps the right to rehypothecate for as long as the asset is posted.

   **Derivatives liability value** (§249.107(f)(2)). LV_u is the liability value after **any** VM provided.
2. **Totals** (§249.107(e)). TDA = Σ AV_u over asset units; TDL = Σ LV_u over liability units.
3. **NSFR derivatives asset amount** = max(0, TDA − TDL). **NSFR derivatives liability amount** = max(0, TDL − TDA) (§249.107(d)).
4. **Derivatives RSF amount** (§249.107(b)) is the sum of:
   - (b)(1) NSFR derivatives asset amount × 100%;
   - (b)(2) VM provided, to the extent it reduces LV_u, × 0%;
   - (b)(3) VM provided in excess of (b)(2) × the §249.106 RSF of each asset provided;
   - (b)(4) VM received (carrying value) × the §249.106 RSF of each asset received;
   - (b)(5) 5% × Σ gross derivative liability values. "Gross" means the value as if no VM had been exchanged and no settlement payments had been made, per unit. Multiply by 100%.
   - (b)(6) CCP mutualized loss-sharing (default fund) contribution, at fair value, on or off balance sheet, × **85%**;
   - (b)(7) initial margin provided for derivatives, at fair value, on or off balance sheet × **max(85%, §249.106 RSF of each asset)**. Exclude IM posted for agent-cleared customer trades where the firm does not guarantee the CCP's performance; that IM gets its §249.106 RSF if on balance sheet.
5. **ASF (§249.107(c)).** 0% on the NSFR derivatives liability amount and on obligations to return IM or VM received.
6. The derivatives RSF amount goes into the RSF amount **before** the adjustment percentage is applied (§249.105(a)(2)).

**App. VIII implementation.** The source formulas use a math font and come out as mojibake in pdftotext. They were first reconstructed from the readable fragments. On 2026-12-11 they were **visually verified against PDF page 196** (App. VIII p.2, "NSFR Calculation"). The rendered page reads:

- Derivative RSF amount = Current transaction RSF amount × 1 + Potential valuation changes × 0.05 + (Contributions to CCP mutualized loss sharing arrangements + Initial margin provided) × 0.85 + Additional RSF for 100% RSF assets pledged for IM and DFC × 0.15
- Current transaction RSF amount = MAX[0, (i110 − i111) − (i112 − i113)]
- Potential valuation changes = i102 + i103
- Contributions to CCP mutualized loss sharing arrangements + Initial margin provided = i104 + i105
- Additional RSF for 100% RSF assets pledged for IM and DFC = Σ_{d=106}^{109} i_d

The reconstruction below agrees term for term. Table contents T102–T114 were also visually verified, against PDF pages 247–253 (App. VIII pp.53–59).

```
CurrentDerivRSF        = MAX(0, (T110 − T111) − (T112 − T113)) × 1
   T110 = S.DC.1 gross derivative asset values (QMNA net, before VM), Market Value
   T111 = S.DC.10 VM received, Netting Eligible = Y, Level 1 HQLA, sub-product in
          {Rehypothecatable – Unencumbered, Rehypothecatable – Encumbered, Non-Segregated Cash},
          Collateral Level ≠ Overcollateralized
   T112 = S.DC.2 gross derivative liability values
   T113 = S.DC.8/9 VM posted, Collateral Level ≠ Overcollateralized
PotentialValuationChg  = (T102 + T103) × 0.05     (S.DC.2 + S.DC.3 settlement payments delivered)
CCP_DFC_and_IM         = (T104 + T105) × 0.85     (S.DC.11 + S.DC.5/6)
AddlRSF_100pct_IM_DFC  = (T106 + T107 + T108 + T109) × 0.15
DerivativesRSF         = CurrentDerivRSF + PotentialValuationChg + CCP_DFC_and_IM + AddlRSF_100pct_IM_DFC
```

Notes on the reconstruction:

- All S.DC tables exclude Sub-Product2 ∈ {OTC – Centralized (Agent), Exchange-traded (Agent)}.
- T106–T109 pick up 100%-RSF assets that carry Encumbrance Type "Derivative IM and DFC": I.S or I.U lending to FSE ≥ 1 year, I.A P-1/P-2/Z-1, and S.B.4. The 15% tops the 85% up to the assets' 100% RSF.
- Aggregate netting of (asset − eligible VM) against (liability − VM) works only because overcollateralized VM is flagged and excluded (App. VIII footnotes 4–5). The result then equals the unit-level computation.
- Assets pledged as derivative VM or IM are excluded from every §249.106 table through the Encumbrance Type filter. Derivative-related RSF therefore lives only in the formula above.
- **Gap.** The formula has no term for **excess VM provided** (§249.107(b)(3)), and no term for on-balance-sheet IM posted for agent-cleared trades without a guarantee. See section 14.
- **VM received (§249.107(b)(4))** has no explicit term in the App. VIII formula either. The received cash or securities are picked up where they sit in the §106 asset tables (for example I.A for unencumbered securities, or reserve balances). The engine therefore adds no separate term **[JUDGMENT]**. Confirm that VM received is not tagged out of the asset tables.
- **Comparison with §249.107 (part249.txt).** Visually verified on PDF page 196:
  - The coefficients 1 / 0.05 / 0.85 / 0.15 match (b)(1), (b)(5)(i), (b)(6)–(7), and the 85% → 100% top-up.
  - MAX[0, …] matches (d)(1).
  - The netting of eligible VM received (T111) and VM provided (T113) matches (f)(1)–(f)(2).
  - The divergences already listed in section 14.A items 1–3 remain.

---

## 8. Covered Federal Reserve Facility Funding (§249.108)

CFRFF is non-recourse MMLF or PPPLF funding (§249.3). Its ASF and RSF, and the RSF of the assets securing it, are excluded from the NSFR (§249.108(a)).

Exception: when CFRFF is secured by securities or debt issued by the firm or its consolidated subsidiaries, it is included (§249.108(b)).

App. VIII implementation:

- O.S tables carry Sub-Product "Not FRFF". O.S.6 sub-product FRFF is Covered Federal Reserve Facility Funding (2052a p.50).
- Asset tables exclude Encumbrance Type "Covered Federal Reserve Facility Funding".
- The §249.108(b) exception is **not** mapped.

---

## 9. Consolidation (§249.109)

A consolidated subsidiary's ASF counts only up to:

- (a)(1) the subsidiary's RSF amount, as computed for the parent's NSFR; plus
- (a)(2) any excess that the subsidiary may transfer to the top-tier institution, given statutory, regulatory, contractual and supervisory restrictions such as FRA 23A/23B and Reg W.

If any excess over the subsidiary's RSF is counted, written procedures must identify and monitor transfer restrictions and document the transfer mechanisms (§249.109(b)).

App. VIII T114 deducts **S.L.7 "Subsidiary Funding That Cannot Be Transferred"** from ASF. S.L.7 is the subsidiary's stable funding above its own RSF that cannot be transferred (2052a p.71). S.L.8 reports the transferable excess and is informational. Both are reported only by entities subject to the NSFR on a standalone basis.

Engine: `ASF_consolidated = Σ ASF_table − Σ S.L.7`. Alternatively, compute per-subsidiary NSFR and derive the deduction when the engine has subsidiary-level data: `max(0, ASF_sub − RSF_sub − transferable_sub)`.

---

## 10. Calculation date and frequency

- The NSFR must be maintained "on an ongoing basis" (§249.100(a)). A calculation date is any date on which the firm calculates the NSFR (§249.3).
- **Public disclosure** (subpart N) applies to holding companies and IHCs. They disclose in every 2nd and 4th calendar quarter, covering the two preceding quarters (§249.130(b)(1)). Disclosed amounts are **simple averages of daily amounts** per quarter, consolidated, in USD millions (§249.131(b)(1)). This implicitly requires a daily-capable calculation.
- **FR 2052a cadence:**
  - Daily (T+2) for GSIBs, Category II, and Category III with wSTWF ≥ $75 bn. Monthly for others (2052a p.11).
  - NSFR supplemental products (S.L.7–S.L.10) and S.B.1–S.B.6 are as-of the last business day of the month, T+15. Exception: S.B.5 for Category I firms follows the general frequency.
  - Category IV with wSTWF < $50 bn: S.B is quarterly (2052a p.71–73).
- Engine default: compute on every 2052a as-of date. Flag outputs that depend on month-end-only S.B or S.L data being stale.

## 11. Shortfall (§249.110)

- If an event has caused, or would cause, NSFR < 1.0, notify the Board within 10 business days.
- Within 10 business days (on notice, report, or Board request), submit a remediation plan: liquidity profile assessment, actions taken and planned, and a timeline.
- Report progress at least monthly. The Board may take further action.

---

## 12. Appendix VIII: structure and how to apply it

### 12.1 Structure

1. **Reference key.**
   - `*` marks the amount field to aggregate. `#` means not relevant (no filter). `NULL` means the field must be empty.
   - Level 1, 2A and 2B HQLA are defined by collateral-class lists.
   - "Financial Sector Entity" = {Pension Fund, Bank, Broker-Dealer, Investment Company or Advisor, Financial Market Utility, Other Supervised Non-Bank Financial Entity, Non-Regulated Fund}.
   - "Non-Financial Wholesale Entity" = {Non-Financial Corporate, Sovereign, GSE, PSE, MDB, Other Supranational, Debt Issuing SPE, Other}.
   - Central Bank is listed separately wherever it applies.
2. **NSFR calculation formulas.** ASF = Σ_a value_a × factor_a − §109 deduction. RSF = non-derivatives RSF + derivatives RSF (section 7).
3. **Rules of construction.** S.B.5 and S.B.6 (section 4).
4. **ASF Amount Values.** T1–T44, grouped under headings "…assigned a 100/95/90/50/zero percent ASF factor". **The factor comes from the heading, not from the table.**
5. **RSF Amount Values.**
   - T45–T88 under 0/5/15/50/65/85/100% headings;
   - T89 nonperforming (100%);
   - T90–T96 "encumbered ≥ 6 months, < 1 year" (50%);
   - T97–T101 "encumbered ≥ 1 year" (100%; T101 is an already-computed RSF amount).
6. **Derivatives (§.107).** T102–T113 (formula roles in section 7).
7. **Consolidation (§.109).** T114.
8. **Footnotes.** 2: Open is included in "less than". 3: encumbered tables carry only ≤ 50% assets. 4–5: meaning of "Overcollateralized".

Each table is a field/value grid over one FR 2052a table. "Reporting Entity = NSFR Entity" means the entity whose NSFR is being computed.

### 12.2 CSV columns and filter grammar

`nsfr_mapping.csv` and `stwf_mapping.csv` share 16 columns:

`rule_id, appendix_table_no_or_title, nsfr_component, cfr_cite, description, factor, fr2052a_table, pid_filter, product_filter, sub_product_filter, counterparty_filter, collateral_class_filter, maturity_bucket_filter, other_field_filters, amount_field, notes`

**rule_id.**

- `NSFR-nnn` maps one-to-one to App. VIII table nnn.
- `NSFR-nnna/b` marks a table split into alternative rows. T48, T52, T57, T69 and T83 are split because I.A.3/I.A.4 must also have Sub-Product ≠ "Currency and Coin".
- `NSFR-ADJ-1/2` are the S.B.5/S.B.6 rules of construction.
- `STWF-nn[a|b]-{A..D}` maps to App. VII table nn, alternative a/b, FR Y-15 column A–D.

**nsfr_component.** One of `ASF`, `RSF`, `DERIVATIVES`, `ADJUSTMENT`, `STWF`. T114 is `ASF` with factor −1.

**factor.** Decimal. It is blank for T110–T113, where the role is given in notes, and for the adjustment rows. STWF rows carry the §217.406 Table 1 weight (see section 13).

**pid_filter.** Explicit PIDs separated by `|`. Ranges are expanded.

**product_filter.** `MATCHES_PID` in every row; App. VIII says "Matches PID" everywhere.

**Filter expressions** (sub_product, counterparty, collateral_class, maturity_bucket, and each `key=value` in other_field_filters, separated by `;`):

| Expression | Meaning |
|---|---|
| blank | no constraint (`#`) |
| `IS_NULL` / `NOT_NULL` | the field must be empty / must be populated |
| `IN:a\|b\|NULL` | the value is in the list; the literal `NULL` allows empty |
| `NOT_IN:a\|b` | the value is not in the list; empty passes **[JUDGMENT]** |
| `LE:x` / `GT:x` | numeric comparison (Risk Weight) |
| maturity tokens (section 3) joined by `\|`, optionally `NULL` | used in maturity_bucket_filter and for Effective Maturity Bucket |
| `NSFR_ENTITY` / `FR_Y15_FIRM` | reporting-entity scope, resolved by the engine |
| `MATCHES_COUNTERPARTY` | consistency check (App. VII CID), not a filter |

Collateral lists are fully expanded to Appendix III codes. Non-HQLA and Other in App. VII follow the App. VI definitions:

- Other = {C-1, P-1, P-2, LC-1, LC-2, Z-1};
- Non-HQLA = every App. III code that is neither "-Q" nor Other.

**amount_field.** The `*` field: Maturity Amount, Market Value, Forward Start Amount, or Collateral Value.

**Reference evaluator.** A reference implementation of this grammar was used to check coverage: `/tmp/nsfr/engine.py`, a scratch file in the working container. It is not in `spec/`. Copy it in if it should be kept.

### 12.3 Applying the mapping (engine algorithm)

1. Select the 2052a records for the NSFR entity on the as-of date. Use consolidated scope, and eliminate intra-group records flagged [Internal] where the Internal Counterparty is inside the consolidation scope **[JUDGMENT; App. VIII marks Internal `#`]**.
2. Normalize: empty string → NULL, and canonical maturity bucket labels.
3. For each CSV row with component ASF or RSF, pick the matching records and sum `amount_field × factor`. A record may legitimately hit one ASF row and one RSF row, using different amount fields. Example: I.A.5 Forward Start Amount goes to T34 (ASF), and its Market Value goes to an asset table.
4. Precedence for real same-component overlaps: T2 (capital) before T24/T36. A record already matched by T2 is removed from T24/T36.
5. Route S.B.5/S.B.6 adjustments (section 4).
6. Compute the derivatives RSF (section 7) and the §109 deduction (T114).
7. RSF = adjustment% × (Σ RSF rows + derivatives RSF). NSFR = ASF / RSF. The adjustment% comes from §249.105(a); the App. VIII summary formula omits it (section 2).
8. **Diagnostics.** Report every record that matches **no** row, by PID, so carrying value can be reconciled to the balance sheet. The coverage gaps found in section 14 will show up here.

---

## 13. Appendix VII: STWF summary (one page)

**What it is.** App. VII maps FR Y-15 Schedule G or N ("STWF indicator") line items to 2052a identifiers. It is staff guidance, not regulation (2052a line 8312).

**Short-term wholesale funding** is wholesale funding with residual maturity ≤ 1 year, split into four Y-15 maturity columns:

| Column | Residual maturity |
|---|---|
| A | ≤ 30 days |
| B | 31–90 days |
| C | 91–180 days |
| D | 181 days to 1 year |

**Weighted STWF** applies weights by component and column. **Average wSTWF** is the four-quarter average of the Y-15 values (§249.3).

**Why it matters.** wSTWF sets the thresholds in this spec:

- RSF adjustment: Category III ≥ $75 bn → 100% vs 85%; Category IV ≥ $50 bn → in scope at 70%.
- Category III status of standalone state member banks: ≥ $75 bn.
- FR 2052a daily vs monthly reporting: ≥ $75 bn for Category III (2052a p.11).
- 2052a maturity-bucket tailoring and S.B frequency: $50 bn (App. IV-b; p.72).
- Category II/III/IV designation of holding companies under 12 CFR 252.5 (not provided).

As an early-warning indicator, the engine should compute wSTWF daily from 2052a and keep a rolling four-quarter estimate. The binding figure remains the filed FR Y-15.

**Components** (items, with App. VII table numbers):

| Y-15 item | Component | App. VII tables / 2052a products |
|---|---|---|
| 1.a | Funding secured by level 1 liquid assets | T1 O.D.5,6,8–11,13–15 (not retail/SB, collateral L1); T2 O.S.1,2,3,5,6,7,11 (O.S.7 excluding unsettled); T3 O.W.1–7, 9–19 (collateral L1) |
| 1.b | Retail brokered deposits and sweeps | T4 O.D.8, 9, 10, 11, 13 with Counterparty Retail or Small Business |
| 1.c | Unsecured wholesale funding obtained outside the financial sector | T5 O.D (non-financial list incl. Central Bank; collateral NULL or Other); T6 O.W.9, 10, 17–19; T7 O.S (collateral Other); T8 I.S.4 "No Collateral Pledged" (Collateral Value) |
| 1.d | Firm short positions involving L2B or non-HQLA | T9 O.S.8 (External Cash/Non-Cash Transaction, Customer Longs); all maturities |
| 2.a | Funding secured by level 2A | T10–T12 (O.D / O.S / O.W with L2A collateral) |
| 2.b | Covered asset exchanges, level 1 to level 2A | T13 O.S.4 "Level 1 Received", collateral L2A |
| 3.a | Funding secured by level 2B | T14–T16 |
| 3.b | Other covered asset exchanges | T17 I.S.4: "Level 2b Pledged" with L1/L2A received, or "Non-HQLA Pledged" with any HQLA received (Collateral Value) |
| 3.c | Unsecured wholesale funding within the financial sector | T18 O.D (FSE list); T19 O.W.1–19 (O.W.9, 10, 17–19 limited to FSE or NULL); T20 O.S.1,2,3,7,11 (collateral Other); T21 I.S.4 "No Collateral Pledged" |
| 4 | All other STWF | T22 O.D (non-HQLA collateral); T23 O.S.1,2,5,6,7,11 (non-HQLA); T24 O.W.1–7 (non-HQLA) |

Every App. VII table also requires Forward Start Amount/Bucket NULL where those fields exist. Internal, G-SIB, Business Line and similar fields are `#`.

**Weights (verified).** Neither App. VII nor part 249 states the weights. They come from 12 CFR 217.406(b)(1), "Table 1 to § 217.406—Short-Term Wholesale Funding Components and Weights". Source: eCFR, https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-217/subpart-G/section-217.406, "up to date as of 12/09/2026", checked 2026-12-11. The eCFR timeline shows no changes to the section after 1/03/2017. (The rule numbers this table "Table 1", not "Table 2".)

| Table 1 category (Y-15 items) | A: ≤ 30 days or no maturity | B: 31–90 days | C: 91–180 days | D: 181–365 days |
|---|---|---|---|---|
| Category 1 (1.a–1.d) | 25% | 10% | 0% | 0% |
| Category 2 (2.a–2.b) | 50% | 25% | 10% | 0% |
| Category 3 (3.a–3.c) | 75% | 50% | 25% | 10% |
| Category 4 (4) | 100% | 75% | 50% | 25% |

How the Table 1 categories line up with the Y-15 items (wording from §217.406):

- **Category 1:** secured funding secured by level 1 liquid assets; unsecured wholesale funding from non-financial-sector counterparties; retail brokered deposits; and "Short positions where the borrowed asset does not qualify as either a level 1 liquid asset or level 2A liquid asset" (item 1.d).
- **Category 2:** level 2A-secured funding, and covered asset exchanges of level 1 for level 2A.
- **Category 3:** level 2B-secured funding, other covered asset exchanges, and unsecured wholesale funding not in Category 1.
- **Category 4:** all other components.

Under §217.406(b)(3), components are assumed to mature under 12 CFR 249.31.

The CSV `factor` column now holds the decimal weight in all 125 rows, and each row's notes cite the source. STWF-09 (item 1.d) has no column split in App. VII, so it carries the Column A weight (0.25). For a record with remaining maturity over 30 days, the engine applies that record's Category 1 column weight **[JUDGMENT]**.

Load the weights from configuration, not code.

**STWF mapping caveats:**

- **Bucket boundary.** The 2052a bucket "180 - 270 Days" straddles Y-15 columns C (91–180) and D (181–365). The token map assigns it wholly to D **[JUDGMENT]**.
- **Open bucket.** Open is assigned to column A.
- **Item 1.d** has Maturity Bucket `#`, so no column is given.
- **App. VII T22** has an empty Collateral Value cell. Visually verified against PDF page 193 (App. VII p.14): the cell really is blank in the source, not lost in extraction. It is treated as `#`, like the sibling O.D. tables **[JUDGMENT]**. Resolved.
- **App. VII T5** has a row "CID | Matches Counterparty". Visually verified against PDF page 182 (App. VII p.3). CID is not a field in any 2052a data table, so the row is treated as a consistency check and not a filter **[JUDGMENT]**. Resolved.
- **Item 4 O.S** omits O.S.3 (dollar rolls), which items 1–3 include.
- **O.W.8 (CP)** is absent from 1.a/2.a/3.a. O.W.8 appears only in 3.c via O.W.1–19.

---

## 14. Ambiguities, judgment calls and divergences

These were found by reading the text and by running every CSV row through the reference evaluator over about 225k synthetic 2052a records (PID × counterparty × maturity × collateral × encumbrance). That check confirmed the CSV is machine-applicable.

### A. Divergences between App. VIII and the rule text

1. **DFC 15% add-on.** T106–T109 apply the 15% top-up to assets pledged as "IM **and DFC**". §249.107(b)(6) gives DFC a flat 85%; "higher of 85% or asset RSF" appears only in (b)(7) for IM. Engine default follows App. VIII, with a configuration switch to exclude DFC-pledged assets from the add-on.
2. **Excess VM provided (§249.107(b)(3)) has no mapping.** Assets with Encumbrance Type "Derivative VM" are excluded from every §106 table, and no table uses the overcollateralized portion of S.DC.8/9. Excess VM therefore gets 0% instead of its asset RSF. Proposed fix: add the RSF of the overcollateralized VM posted.
3. **Agent-cleared derivatives.** All S.DC tables exclude Sub-Product2 Agent. §249.107(a) includes agent-cleared customer derivatives that are on balance sheet. Also, IM posted for unguaranteed agent trades should get its §106 RSF if on balance sheet (§249.107(b)(7)), but the asset side drops it through the Encumbrance Type filter.
4. **§249.108(b) exception not mapped.** CFRFF secured by own-issued instruments should stay in; App. VIII excludes all FRFF.
5. **Segregated accounts.** §249.106(c)(3) says segregation alone is not encumbrance. App. VIII does not exclude Encumbrance Type "Segregated for Customer Protection" from the encumbered tables. Engine **[JUDGMENT]**: treat it as unencumbered (Effective Maturity → NULL).
6. **Trade-date items.** The 5-business-day limits in §249.104(e)(1) and §249.106(a)(1)(v) are not filtered. Failed trades with Forward Start Bucket "Open" still map to T34/T53.
7. **Interest payable and receivable.** The App. VIII factors differ from the obvious rule paragraphs:
   - interest payable to non-financial wholesale < 6 months: 0% (T43, §104(e)(5)) rather than 50% under §104(d)(1);
   - interest receivable from FSE < 6 months: 50% (T71) rather than 15% under §106(a)(3)(ii).

   The engine follows App. VIII and flags it.
8. **Rehypothecation right (§106(a)(1)(vii)(D))** is inferred from the product (I.S.1, 2, 3, 5, 6) instead of a record flag.
9. **Numbering.** The S.L.7/S.L.8 definitions cite "section 108(a)(2)" and "108(a)(1)". The rule numbers these §249.109(a)(2) and (a)(1), because §249.108 is now CFRFF.
10. **Brokered retail "transactional account"** is proxied by Maturity Bucket = Open (T26 vs T35).

### B. Coverage gaps: record types matching no App. VIII table

The reasonable default factor from the rule text is in brackets. Each gap is flagged in the notes of the closest related CSV row.

- **O.D.12 Other Product Sweep Accounts:** no table at all [retail: §104(d)(8) 50%; wholesale: by counterparty and maturity].
- **O.D.9 with wholesale counterparties:** no table [§104(a)(2), (d) or (e) by counterparty and maturity].
- **O.D.13 retail, not FDIC-insured:** no table [§104(d)(7) 50%].
- **O.D.15 retail:** no table [§104(c)(1) 90%, as a retail deposit].
- **"Municipalities for VRDN Structures" counterparty:** in neither the FSE nor the NFWE list [treat as NFWE].
- **O.W.1–13/16 with Counterparty Retail and maturity ≥ 1 year:** no table [§104(a)(2) 100%, since securities are excluded from (d)(9)].
- **O.W.18 ≥ 1 year, wholesale:** no table [100%].
- **O.S.7 customer shorts:** no table for FSE/CB 6–12 months or wholesale ≥ 1 year [§104(d)(4) 50% / §104(a)(2) 100%].
- **O.S.8 firm shorts ≥ 6 months:** no table [§104(d)(10) 50% / (a)(2) 100%].
- **O.S.4 / I.S.4 collateral swaps:** absent by design (§102(c); the provided asset is in I.A.7).
- **Reserve balances (I.A.3/4, A-0-Q) maturing ≥ 6 months:** no table [§106(a)(1)(vi) 0%].
- **Encumbered cash (I.A.7, A-0-Q) with effective maturity < 6 months or NULL:** no table [0%].
- **Y-4 equity investment in affiliates with Open or < 1-year maturity:** no table [85% or 100%; usually eliminated on consolidation].
- **I.U.3 to non-FSE or CB ≥ 6 months; I.U.4 and I.U.8 to non-financial wholesale (any maturity) or CB ≥ 1 year:** no table [§106(a)(4)(iv) 50% if < 1 year; (a)(5)/(6) by risk weight if ≥ 1 year].
- **I.O.6 interest receivable maturing ≥ 1 year:** no table [§106(a)(5)–(7)].
- **O.O.4–6 with earliest draw ≥ 1 year:** no table. This matches the rule (§106(a)(2) counts only amounts drawable within one year), so it is not a defect.
- **Obligations to return IM/VM received (0% ASF, §107(c)(2)):** if a firm reports them in S.B.2, T7/T31/T33 would wrongly assign 50–100%. Require them to be tagged out.

### C. Overlaps within one component

- **T2 vs T24/T36.** O.W.11/12 with Loss Absorbency = Capital maturing < 1 year match both, because T24/T36 have no Loss Absorbency filter. That would double count. Resolution: T2 takes precedence (section 12.3).
- **Cross-component pairs, not double counts:**
  - I.A.5: T34 Forward Start Amount (ASF) with an asset table on Market Value (RSF);
  - O.S.8 Unsettled (Regular Way): T42 Maturity Amount (ASF) with T53 Forward Start Amount (RSF).

### D. Other judgment calls

- `NOT_IN:` filters let NULL through. This matters for "Not Retail or Small Business" on O.W.1–8/11–16, where counterparty is not required. NULL is therefore treated as wholesale.
- "Six months" = the Day 180 bucket boundary (section 3).
- Counterparty Retail/Small Business is taken to mean "retail customer or counterparty" (§249.3, including the < $1.5 mn small-business test). The firm's 2052a classification is relied on.
- Collateral class P-1 ("Residential property") is used for the retail-mortgage test (T72/T77). P-1 may include multifamily, while the rule is limited to 1–4 family.
- E-5…E-10 (ETFs, mutual funds, preferred shares, warrants) with < 1-year or Open maturity get 50% (T70) rather than 85%.
- O.W.14 and O.W.15 (original maturity < 1 year) are not in T3. This is consistent, since they cannot have residual maturity ≥ 1 year.
- T101 (S.L.9) is printed under the "encumbered ≥ 1 year" heading, but its value is already an RSF amount. The engine uses factor 1.0 and does not apply the heading's 100% again.
- The NSFR calculation formulas in App. VIII are garbled by pdftotext (math font). Section 7's reconstruction was **visually verified against PDF page 196** on 2026-12-11 and agrees. One divergence was found: the App. VIII RSF summary formula omits the §249.105(a) adjustment percentage (section 2). The engine applies it.

---

## 15. Coverage counts

| Source | Tables present in text | Tables in CSV | CSV rows | NEEDS_REVIEW rows |
|---|---|---|---|---|
| App. VIII (NSFR) | 114 (T1–T114, contiguous) | 114 + 2 rules-of-construction rows | 121 | 0 |
| App. VII (STWF) | 24 (T1–T24, items 1.a–4) | 24 | 125 | 0. The 8 former rows (T5 ×4: CID; T22 ×4: blank cell) were resolved by visual check, PDF pp.182/193 |

Both CSVs parse with `python3 -I` (`csv` module). Every row has 16 fields.

**Why the row counts exceed the table counts:**

- NSFR: five tables split for the I.A.3/I.A.4 sub-product condition, plus two adjustment rows.
- STWF: each table with maturity columns A–D becomes 4 rows. Tables with per-PID or per-sub-product conditions become 2 × 4 rows: T2, T7, T11, T15, T20, T23 (O.S.7 exception), T17 (collateral by sub-product), and T19 (counterparty by PID group).
