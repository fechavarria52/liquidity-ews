# 02 — LCR Rules Map (12 CFR part 249, Regulation WW) and FR 2052a Appendix VI

Sources: 12 CFR part 249 (current as of 2026-12-09), subparts A–F; FR 2052a instructions (2025-02-26), Appendix VI "LCR to FR 2052a Mapping" plus Appendices I–IV for field and product meanings. "§" means 12 CFR part 249 (for example §249.32(a)(1)). "App VI (n)" means mapping table *n* of Appendix VI. The machine-readable companion is `lcr_mapping.csv` (§14 below).

Appendix VI is staff guidance. It says it "is not a part of the LCR Rule nor a component of the FR 2052a report" and that it may be updated. Where it and the rule text differ, the rule controls. Section 15 lists those places.

---

## 1. Applicability and categories (§249.1, §249.3)

**Who is subject (§249.1(b)(1)).** A Board-regulated institution is subject if it is (i)(A) a global systemically important BHC; (i)(B) a GSIB depository institution; (i)(C) a Category II Board-regulated institution; (i)(D) a Category III Board-regulated institution; or (i)(E) a Category IV Board-regulated institution with **$50 billion or more** in average weighted short-term wholesale funding (wSTWF). Also covered: (ii) covered nonbank companies, and (iii) institutions the Board designates. Excluded (§249.1(b)(2)): bridge financial companies and their subsidiaries, and new or bridge depository institutions.

**Category inputs (configuration, not computed here).** These definitions are in §249.3:
- *Global systemically important BHC*: identified under 12 CFR 217.402. *GSIB depository institution*: a DI that is a consolidated subsidiary of a GSIB BHC and has at least $10bn in total consolidated assets (four-quarter average Call Report). This is "Category I". The rule never defines that term, although §249.10(b) uses it.
- *Category II / III / IV Board-regulated institution*: a holding company or IHC so identified under 12 CFR 252.5 or 238.10. A state member bank qualifies as a ≥$10bn consolidated subsidiary of such a company, or on its own size tests: Cat II is ≥$700bn assets, or ≥$100bn assets with ≥$75bn cross-jurisdictional activity. Cat III is ≥$250bn assets, or ≥$100bn assets with ≥$75bn in any of nonbank assets, off-balance-sheet exposure or wSTWF. Each has the four-quarter persistence rules set out in the definitions.
- *Average weighted short-term wholesale funding*: the average of the four most recent quarterly FR Y-15 values, or fewer quarters if fewer have been filed (§249.3).

**Outflow adjustment percentage (OAP), §249.30(c) Table 1.**

| Institution | OAP |
|---|---|
| Global systemically important BHC or GSIB depository institution | **100%** |
| Category II Board-regulated institution | **100%** |
| Category III with **≥ $75bn** average wSTWF, and any Category III that is a consolidated subsidiary of such a Category III | **100%** |
| Category III with **< $75bn** average wSTWF, and any Category III that is a consolidated subsidiary of such a Category III | **85%** |
| Category IV with **≥ $50bn** average wSTWF | **70%** |
| Category IV with < $50bn average wSTWF | not subject (§249.1(b)(1)(i)(E)) |

The App VI "Outflow Adjustment Percentage Example" reproduces this table exactly.

**OAP transitions (§249.30(d); §249.50(d)(1)).** If the OAP rises, the firm may keep the lower OAP until the first day of the **third** calendar quarter after the increase (§249.30(d)(1)). If the OAP falls, the firm must keep the higher OAP until the first day of the **first** calendar quarter after the decrease (§249.30(d)(2)). The engine needs the date of the category change and the prior OAP as inputs.

---

## 2. LCR formula and calculation frequency (§249.10)

- **LCR = HQLA amount ÷ total net cash outflow amount**, both as of the calculation date (§249.10(c)(1)–(2)). The minimum is **≥ 1.0** (§249.10(a)).
- **Frequency (§249.10(a)).** Cat I–III calculate on **each business day**. Cat IV calculates on the **last business day of the applicable month**. The calculation is made at the same elected time on each calculation date. That time was elected by written notice before 31-Dec-2019 and can be changed only with prior Board approval.
- **Monthly to daily (§249.10(b)).** A former Cat IV firm that moves to Cat I, II or III calculates daily from the first day of the **fifth quarter** after the change.
- **Initial application (§249.50(c)).** A newly covered firm (§249.1(b)(1)(i)/(ii)) complies from the first day of the **third** calendar quarter after it becomes subject. A non-Cat IV firm calculates monthly (last business day) for the first two quarters of compliance and daily from the first day of the fifth quarter after becoming subject (§249.50(c)(1)(i)–(ii)). A Board-designated firm follows the transition the Board specifies (§249.50(c)(2)). A firm that falls out of scope may stop complying from the first day of the next quarter (§249.50(d)(2)). The Board may extend or accelerate compliance dates (§249.50(e)). §249.50(a)–(b) set historical 2019–2020 dates.
- "Calculation date" is any date on which the firm calculates its LCR under §249.10 (§249.3).

---

## 3. HQLA (subpart C, §§249.20–249.22)

### 3.1 Criteria (§249.20)
**Level 1 (§249.20(a)).** These are:
- (1) Reserve Bank balances. The §249.3 definition covers the master account net of respondent pass-through balances, the respondent's share of a correspondent's balances, excess balance accounts, and term deposits that are withdrawable on demand or pledgeable for Reserve Bank advances.
- (2) Foreign withdrawable reserves.
- (3) U.S. Treasury securities.
- (4) Securities of U.S. agencies with a full-faith-and-credit guarantee, if liquid and readily-marketable.
- (5) Securities issued or guaranteed by a sovereign, BIS, IMF, ECB, European Community or MDB that are 0% risk-weighted under Reg Q subpart D, liquid and readily-marketable, have a proven record as a reliable source of liquidity under stress, and are not obligations of a financial sector entity or its consolidated subsidiary.
- (6) Securities of a non-0% risk-weighted sovereign issued in its own currency, held to meet net cash outflows in that jurisdiction.

**Level 2A (§249.20(b)).** These must be liquid and readily-marketable:
- (1) Investment-grade U.S. GSE securities that are senior to preferred stock.
- (2) Sovereign or MDB securities that are not Level 1, are ≤20% risk-weighted, show a stressed 30-day price decline of ≤10% or a haircut increase of ≤10 percentage points, and are not obligations of a financial sector entity.

**Level 2B (§249.20(c)).** These must be liquid and readily-marketable:
- (1) Investment-grade corporate debt with a stressed price decline or haircut increase of ≤20%, not issued by a financial sector entity.
- (2) Publicly traded common equity in the Russell 1000, or in a foreign index the foreign supervisor recognizes if held in that jurisdiction. The equity must be issued in USD or in the currency of a jurisdiction whose outflows it covers, show a stressed decline of ≤40%, and not be issued by a financial sector entity. It may not be DPC stock if held by a DI. If held by a DI subsidiary, it counts only to cover that subsidiary's outflows.
- (3) Investment-grade municipal obligations.

"Liquid and readily-marketable" means an active secondary market with more than two committed market makers, many non-market-maker participants on both sides, timely and observable prices, and high volume (§249.3).

**2052a mapping (Appendix III).** A "-Q" suffix means the asset passes all the §249.20 tests. The engine's collateral-class sets are:

| Set | Collateral classes |
|---|---|
| `{L1}` | A-0-Q, A-1-Q, A-2-Q, A-3-Q, A-4-Q, A-5-Q, S-1-Q, S-2-Q, S-3-Q, S-4-Q, CB-1-Q, CB-2-Q |
| `{L2A}` | G-1-Q, G-2-Q, G-3-Q, S-5-Q, S-6-Q, S-7-Q, CB-3-Q |
| `{L2B}` | E-1-Q, E-2-Q, IG-1-Q, IG-2-Q |
| `{HQLA}` | `{L1}` ∪ `{L2A}` ∪ `{L2B}` (all "-Q") |
| `{OTHER}` | C-1, P-1, P-2, LC-1, LC-2, Z-1 (App VI definition of "Other") |
| `{NON_HQLA}` | every other Appendix III class (A-2..A-5, S-1..S-8, CB-1..CB-4, G-1..G-4, E-1..E-10, IG-1..IG-8, N-1..N-8, L-1..L-12, Y-1..Y-4) |
| `{NON_HQLA_LOANS}` | L-1..L-12. This is an interpretation, used for App VI's "Non-HQLA loans" and "Non-HQLA securities". |

### 3.2 Haircuts and level amounts (§249.21(b))
- **Level 1 liquid asset amount** = fair value of eligible L1 HQLA **minus the Regulation D §204.5 reserve balance requirement** (§249.21(b)(1)).
- **Level 2A amount** = **85%** of the fair value of eligible L2A (§249.21(b)(2)).
- **Level 2B amount** = **50%** of the fair value of eligible L2B (§249.21(b)(3)).

### 3.3 HQLA amount with caps (§249.21(a), (c)–(i))
Let L1, L2A, L2B be the haircut level amounts from §3.2, and aL1, aL2A, aL2B the *adjusted* amounts from §3.4.

```
L2_cap_excess        = max(0, L2A + L2B − 0.6667 · L1)                         §249.21(d)
L2B_cap_excess       = max(0, L2B − L2_cap_excess − 0.1765 · (L1 + L2A))       §249.21(e)
unadjusted_excess    = L2_cap_excess + L2B_cap_excess                         §249.21(c)

adj_L2_cap_excess    = max(0, aL2A + aL2B − 0.6667 · aL1)                      §249.21(h)
adj_L2B_cap_excess   = max(0, aL2B − adj_L2_cap_excess − 0.1765 · (aL1 + aL2A)) §249.21(i)
adjusted_excess      = adj_L2_cap_excess + adj_L2B_cap_excess                  §249.21(g)

HQLA_amount = L1 + L2A + L2B − max(unadjusted_excess, adjusted_excess)        §249.21(a)
```
0.6667 = 40/60, which caps Level 2 at 40% of HQLA. 0.1765 = 15/85, which caps Level 2B at 15% of HQLA. Use the constants exactly as the rule states them; do not use the fractions.

### 3.4 Adjusted level amounts — the unwind (§249.21(f))
The adjusted L1, L2A and L2B amounts are the fair values (with haircuts of 100%/85%/50%) of eligible HQLA the firm **would hold after unwinding** every secured funding transaction (other than collateralized deposits), secured lending transaction, asset exchange and collateralized derivative transaction that matures within 30 calendar days, where both legs are or will be eligible HQLA. The aL1 amount is also net of the reserve balance requirement.

App VI implements this as follows:
```
aL1_values  = L1 additive − L1 subtractive
            + SecLending unwind Maturity Amount − SecLending unwind Collateral Value (L1 collateral)
            − SecFunding unwind Maturity Amount + SecFunding unwind Collateral Value (L1 collateral)
            + AssetExch unwind Maturity Amount (L1 pledged) − AssetExch unwind Collateral Value (L1 received)
aL2A_values = L2A additive − L2A subtractive − SecLending CV(L2A) + SecFunding CV(L2A)
            + AssetExch MA(L2A pledged) − AssetExch CV(L2A received)
aL2B_values = same pattern for L2B
```
The 0.85 and 0.5 factors are applied afterwards. App VI tables (7)–(9) supply the unwind records. In the CSV they appear as `HQLA_ADJ_L1/L2A/L2B` rows whose signed rates already include the haircut, so `aLx = Σ HQLA_Lx rows + Σ HQLA_ADJ_Lx rows`.

### 3.5 Eligible HQLA — operational requirements (§249.22(a))
1. Demonstrated capability to monetize: procedures and systems in place, plus periodic test monetization of a representative sample (§249.22(a)(1)(i)–(ii)).
2. The assets are under the control of the liquidity risk management function. This is shown either by segregating them solely as a liquidity source or by being able to monetize them and make the proceeds available without conflicting with a business or risk strategy (§249.22(a)(2)). In 2052a this is **Treasury Control = Y**.
3. Fair value is reduced by the outflow from terminating any specific hedge of the HQLA (§249.22(a)(3)). This is App VI (5), S.L.3.
4. Policies identify eligible HQLA by legal entity, location, currency and account, confirm the criteria are met, and ensure diversification (§249.22(a)(4)).
5. A documented methodology gives consistent treatment (§249.22(a)(5)).

**Generally applicable criteria (§249.22(b)):**
- (1) Not encumbered.
- (2) Not a client pool security in a segregated account, and not received from a secured funding transaction involving such securities.
- (3) For a U.S. consolidated subsidiary, the subsidiary's HQLA is included only up to (A) the subsidiary's own net cash outflows (where it is itself subject to part 249/50/329), or its outflows as of day 30 calculated by the parent (where it is not), plus (B) amounts transferable to the top-tier entity in stress without restriction, including 23A/23B and Reg W.
- (4) The same limit applies to foreign-law subsidiaries, using day-30 outflows plus freely transferable amounts.
- (5) Excludes assets, or HQLA from transactions involving assets, received with rehypothecation rights where the provider can withdraw them within 30 days without more than de minimis remuneration.
- (6) Excludes assets designated to cover operational costs.

§249.22(c) carries an *expectation* that U.S. HQLA is sufficient for U.S. net cash outflows. That is informational and not part of the ratio.

In App VI, (b)(3)–(4) map to the subtractive table (4) S.L.1, and (b)(5) maps to (6) S.DC.15 with Treasury Control = Y.

### 3.6 Reserve balance treatment
- Reserve Bank balances are Level 1 (§249.20(a)(1)). In 2052a they are **I.A.3 Unrestricted Reserve Balances** with Maturity Bucket **Open** (App VI (1)).
- Term reserve deposits maturing within 30 days, which are I.A.3 not Open with A-0-Q, are mapped by App VI (109) as **inflows** under §249.33(d)(1) at 100%, not as HQLA.
- I.A.4 Restricted Reserve Balances is not mapped. It is excluded.
- Currency and coin is a sub-product of I.A.3/I.A.4 and is not Level 1. App VI (1) excludes it.
- The Reg D reserve balance requirement is subtracted from L1 and aL1 (§249.21(b)(1), (f)(1)). The App VI formula has no explicit term for it, so the engine takes it as a configuration input (§15).

---

## 4. Total net cash outflow (§249.30)

```
TNCO = OAP × [ Σ outflows §249.32(a)–(l)
               − min( Σ inflows §249.33(b)–(g), 0.75 × Σ outflows )
               + maturity_mismatch_add_on ]                       §249.30(a)(1)–(3)
```
The OAP multiplies the whole bracket, including the add-on. That follows from the rule's grammar ("multiplied by (1) minus (2) plus (3)") and from the App VI formula brackets. The inflow cap is **75%** of gross outflows (§249.30(a)(2)(ii)). §249.33(h) "other cash inflows" are weighted at 0% and are outside the capped sum.

**Global exclusions.** Apply these before any table is weighted:
- Intragroup transactions between the reporting firm and its consolidated subsidiaries, or between two of its consolidated subsidiaries, are excluded from outflows (§249.32(m)) and inflows (§249.33(i)).
- Outflows and inflows related to Covered Federal Reserve Facility Funding (CFRFF), and the assets securing it, are excluded (§249.34(a)).
- The §249.34(a) exclusion does not apply to CFRFF secured by securities or other instruments the firm or its consolidated subsidiaries issued. That outflow stays in TNCO (§249.34(b)). App VI (72) captures this with O.S.6 Sub-Product = CFRFF and Collateral Class Y-1/Y-2/Y-3. App VI enforces the rest of §249.34 with "Encumbrance Type ≠ CFRFF" and "Sub-Product ≠ CFRFF" filters.
- Inflows excluded by §249.33(a): (1) operational deposits the firm holds at other regulated financial companies (I.U.3 is unmapped); (2) forward sales of mortgage loans and mortgage-commitment derivatives; (3) credit or liquidity facilities extended *to* the firm; (4) eligible HQLA and the amounts payable on it; (5) nonperforming obligations, or those expected to become nonperforming within 30 days; (6) amounts with no contractual maturity or maturing after 30 days.

---

## 5. Determining maturity (§249.31)

**Outflows (§249.32 items), §249.31(a)(1).** Use the **earliest** possible maturity, ignoring contingent options triggered only by regulatory action or a change in law:
- (i) If the investor or funds provider has an option that shortens maturity, assume it is exercised at the earliest date.
- (ii) If the investor has an option to extend, assume it is not exercised.
- (iii) If the firm has an option to shorten, assume it is exercised. The exceptions are an obligation with original maturity over one year whose option is not effective for 180 days after issuance, or a counterparty that is a sovereign, GSE or PSE. In those cases use the original maturity.
- (iv) If the firm has an option to extend its own issued obligation, assume it is not exercised.
- (v) Determine the earliest date regardless of any notice period.

**Inflows (§249.33 items), §249.31(a)(2).** Use the **latest** possible maturity:
- (i) Assume the borrower extends to the latest date.
- (ii) Assume the borrower does not shorten.
- (iii) Assume the firm does not shorten.
- (iv) Assume the firm extends to the latest date.
- (v) Assume the borrower uses the entire notice period.

**Collateral that has been re-used (§249.31(a)(3)).** For secured lending under §249.33(f)(1)(iii)–(vii) and asset exchanges under (f)(2)(ii)–(x), where the collateral is pledged in a secured funding or asset exchange with ≤30 days remaining, the maturity is the *later* of the inflow-rule maturity and the outflow-rule maturity of the onward transaction. In 2052a, use the later of [Maturity Bucket] and [Effective Maturity Bucket].

**Open maturity (§249.31(a)(4)).** An open-maturity transaction that is not an operational deposit and falls under §249.32(h)(2), (h)(5), (j) or (k), or §249.33(d) or (f), matures on **day 1**. Any other open §249.32 item is deemed to mature within 30 days, with no specific day. App VI footnote 2 says firms still report "Open" and the LCR calculation converts it to day 1.

**Broker-dealer segregated accounts (§249.31(a)(5)).** For §249.33(g), the maturity is the next scheduled recalculation of the segregation requirement.

**Bucket mapping.** "≤ 30 calendar days" in App VI is the set `{LE30}` = {Open, Day 1 … Day 30}. Open is included because of §249.31(a)(4) and fn2. App VI says "but not Open" where Open is excluded. `{GT30}` is Day 31 through Perpetual, including the weekly, monthly and yearly buckets of Appendix IV-a and IV-b.

---

## 6. Outflow categories and rates (§249.32)

| Cite | Category | Rate | App VI tables |
|---|---|---|---|
| (a)(1) | Stable retail deposits | 3% | 10 |
| (a)(2) | Other retail deposits | 10% | 11 |
| (a)(3) | Third-party-placed retail deposits (non-brokered), fully insured | 20% | 12 |
| (a)(4) | Same, not fully insured | 40% | 13 |
| (a)(5) | Other retail funding (not a retail deposit, retail brokered deposit or own debt) | 40% | 14–17 |
| (b) | Structured transactions sponsored by the firm with an unconsolidated issuer: greater of (1) 100% of issuer debt maturing ≤30d plus asset-purchase commitments, and (2) the maximum contractual funding the firm may be required to provide ≤30d | 100% | 18 (plus related commitment tables) |
| (c) | Net derivative cash outflow: for each counterparty, the QMNA-netted payments and collateral ≤30d (if >0), plus FX same-day full principal exchange netted (if >0). Excludes mortgage commitments under (d) | 100% | 19 |
| (d) | Retail mortgage origination commitments drawable ≤30d | 10% | 20 |
| (e)(1)(i) | Committed facilities from a DI to an affiliated DI subject to the LCR | 0% | 21 |
| (e)(1)(ii) | Credit and liquidity facilities to retail | 5% | 22 |
| (e)(1)(iii) | Credit facilities to non-financial wholesale, including their non-(viii) SPEs | 10% | 23 |
| (e)(1)(iv) | Liquidity facilities to non-financial wholesale | 30% | 24 |
| (e)(1)(v) | Facilities to DIs, DI holding companies and foreign banks, other than (i) | 50% | 25, 26 |
| (e)(1)(vi) | Credit facilities to financial sector entities, other than (i) and (v) | 40% | 27 |
| (e)(1)(vii) | Liquidity facilities to financial sector entities, other than (i), (v) and (b)(2) | 100% | 28 |
| (e)(1)(viii) | Facilities to SPEs that issue CP or securities, other than (b)(2) | 100% | 29 |
| (e)(1)(ix) | All other committed facilities | 100% | 30 |
| (f)(1) | Additional collateral required on a change in the firm's financial condition | 100% | 31, 32 |
| (f)(2) | Fair value of non-L1 collateral posted on derivatives | 20% | 33 |
| (f)(3) | Largest absolute 30-consecutive-day net MTM collateral flow in the past 24 months | 100% | 34 |
| (f)(4) | Excess collateral returnable on demand, not segregated, and not already excluded under §249.22(b)(5) | 100% | 35, 36 |
| (f)(5) | Contractually required collateral not yet posted | 100% | 37 |
| (f)(6) | Collateral substitution (matrix in §8.3) | 0–100% | 38 |
| (g)(1) | Retail brokered deposits (not (g)(5)–(9)) maturing ≤30d | 100% | 39 |
| (g)(2) | Same, maturing >30d | 10% | 40 |
| (g)(3) | Same, transactional with no maturity, fully insured | 20% | 41 |
| (g)(4) | Same, transactional with no maturity, not fully insured | 40% | 42 |
| (g)(5) | Retail brokered reciprocal deposits, fully insured | 10% | 43 |
| (g)(6) | Same, not fully insured | 25% | 44 |
| (g)(7) | Retail affiliated sweep deposits, fully insured | 10% | 45 |
| (g)(8) | Retail non-affiliated sweep deposits, fully insured | 25% | 46 |
| (g)(9) | Retail sweep deposits, not fully insured | 40% | 47 |
| (h)(1)(i) | Unsecured wholesale, non-operational, non-financial, fully insured, not brokered (≤30d) | 20% | 48 |
| (h)(1)(ii) | Same, but (A) not fully insured or (B) brokered | 40% | 49–52 |
| (h)(2) | All other non-operational unsecured wholesale (financial sector), including (i) affiliates outside consolidation and (ii) own debt incl. retail-held | 100% | 53–56 |
| (h)(3) | Operational deposits (not escrow), fully insured | 5% | 57 |
| (h)(4) | Other operational deposits | 25% | 58, 59 |
| (h)(5) | Other unsecured wholesale | 100% | 60–62 |
| (i)(1) | Own non-structured debt maturing >30d where the firm or a subsidiary is primary market maker | 3% | 63 |
| (i)(2) | Same, structured securities | 5% | 64 |
| (j)(1) | Secured funding (matrix in §8.1) | 0–100% | 65–81 |
| (j)(2) | Lower unsecured rate election | (h) rate | 82–85 |
| (j)(3) | Asset exchange outflows (matrix in §8.2) | 0–100% | 86–98 |
| (k) | Foreign central bank borrowing: the foreign jurisdiction's own rate, otherwise (j) | jurisdiction | 99–101 |
| (l) | Other contractual outflows, excluding operating expenses | 100% | 102, 103 |

"Deposit insurance" means FDIC insurance only (§249.3). In 2052a this is [Insured] = FDIC. The values "Other" (foreign scheme) and "Uninsured" both count as "not fully insured".

**Commitments (§249.32(e)(2)–(3)).** The undrawn amount is the full unused amount drawable within 30 days, *minus* the fair value of L1 and 85% of the fair value of L2A that the counterparty must pledge. This applies only if those assets would be eligible HQLA on a draw and are not already counted in HQLA. App VI footnotes 3–4 say [Collateral Class] and [Collateral Value] on the O.O.4/5/18 records carry this collateral.

---

## 7. Inflow categories and rates (§249.33)

| Cite | Category | Rate | App VI tables |
|---|---|---|---|
| (b) | Net derivative cash inflow, per counterparty, QMNA-netted plus FX same-day principal (mirror of (c)) | 100% | 104 |
| (c) | Contractual payments from retail | 50% | 105–107 |
| (d)(1) | Payments from financial sector entities (and their subsidiaries) or central banks | 100% | 108–111 |
| (d)(2) | Payments from non-financial wholesale. Revolving facilities: the existing loan is excluded, and the undrawn balance is in (e)(1) outflows | 50% | 112–114 |
| (e) | Contractual payments on securities owned that are not eligible HQLA | 100% | 115, 116 |
| (f)(1)(i) | Secured lending, including margin loans, where the collateral is rehypothecated and not returned within 30d | 0% | 117 |
| (f)(1)(ii) | Secured lending (not (vii)) secured by non-eligible-HQLA assets still held and available for immediate return | 100% | 118–120 |
| (f)(1)(iii) | Secured lending secured by L1 | 0% | 121, 122 |
| (f)(1)(iv) | … by L2A | 15% | 123, 124 |
| (f)(1)(v) | … by L2B | 50% | 125, 126 |
| (f)(1)(vi) | … by non-HQLA (not (i), (ii) or (vii)) | 100% | 127 |
| (f)(1)(vii) | Collateralized margin loans secured by non-HQLA | 50% | 128 |
| (f)(2) | Asset exchange inflows (matrix in §8.2) | 0–100% | 129–138 |
| (g) | Broker-dealer segregated account release: required reserve at day 30 (flows consistent with §§.32/.33) versus today; the decrease is the inflow, otherwise 0 | computed | 139 |
| (h) | Other cash inflows | 0% | 140 |

---

## 8. Secured funding/lending and asset exchange rate tables

### 8.1 Secured funding outflows, §249.32(j)(1) (maturing ≤30d) and secured lending inflows, §249.33(f)(1)
| Collateral securing the transaction | Outflow (j)(1) | Inflow (f)(1) |
|---|---|---|
| Level 1 | 0% (i) | 0% (iii) |
| Level 2A | 15% (ii) | 15% (iv) |
| Not L1/L2A, with a sovereign/MDB/GSE counterparty at 20% risk weight | 25% (iii) | — |
| Level 2B | 50% (iv) | 50% (v) |
| Customer shorts covered by other customers' non-HQLA collateral | 50% (v) | — |
| Non-HQLA | 100% (vi) | 100% (vi); margin loans 50% (vii) |
| Collateral rehypothecated and not returned within 30d | — | 0% (i) |
| Non-eligible-HQLA collateral still held and available for return | — | 100% (ii) |

Rates apply "to the extent" the funds are secured. App VI says that where Collateral Value < Maturity Amount, the shortfall is unsecured wholesale funding (§249.32(h)) or lending (§249.33(d)). The CSV therefore weights `MIN(Maturity Amount, Collateral Value)`, and the engine must route the excess (§15).

**Lower unsecured rate (§249.32(j)(2)).** If the (j)(1) rate exceeds the (h) non-operational unsecured rate for the same counterparty, the firm may use the (h) rate. There are two exceptions. (i) Funding secured by collateral the firm received in secured lending or asset exchanges must use (j)(1); App VI encodes this as Rehypothecated = N. (ii) Collateralized deposits that are operational deposits may use the (h)(3)/(h)(4) rate on the §249.4(b) operational amount if that rate is lower.

### 8.2 Asset exchanges
Outflows, §249.32(j)(3): the rate applies to the FV of the asset the firm **must post** (at unwind, this is the asset it received). Inflows, §249.33(f)(2): the rate applies to the FV of the asset the firm **will receive**.

| Firm posts \ Firm receives | L1 | L2A | L2B | Non-HQLA |
|---|---|---|---|---|
| **L1** (out) | 0% (i) | 15% (ii) | 50% (iii) | 100% (iv) |
| **L2A** (out) | 0% (v) | 0% (v) | 35% (vi) | 85% (vii) |
| **L2B** (out) | 0% (viii) | 0% (viii) | 0% (viii) | 50% (ix) |

Outflows where the firm has rehypothecated the counterparty's asset and it will not come back within 30d, rated on the FV of what the firm will receive: L1 0% (x), L2A 15% (xi), L2B 50% (xii), non-HQLA 100% (xiii).

Inflows (FV of the asset the firm will receive):

| Firm receives \ Firm posts | L1 | L2A | L2B | Non-HQLA |
|---|---|---|---|---|
| **L1** | 0% (ii) | 15% (iii) | 50% (iv) | 100% (v) |
| **L2A** | 0% (vi) | 0% (vi) | 35% (vii) | 85% (viii) |
| **L2B** | 0% (ix) | 0% (ix) | 0% (ix) | 50% (x) |

Inflows where the received asset has been rehypothecated and will not return within 30d: 0% (f)(2)(i).

2052a encoding (I.S.4 instructions): [Collateral Class] and [Collateral Value] are the asset *received*. [Maturity Amount] is the FV of the asset *pledged*. [Sub-Product] is "Level 1 / Level 2a / Level 2b / Non-HQLA / No Collateral Pledged". App VI writes these as "Level 1 HQLA" and so on; the CSV normalizes them to the Appendix II-a values.

### 8.3 Collateral substitution, §249.32(f)(6)
The rate applies to the FV of collateral received that is eligible HQLA, where the counterparty may substitute without the firm's consent:

| Collateral held \ may be replaced with | L1 | L2A | L2B | Non-HQLA |
|---|---|---|---|---|
| **L1** | 0% (i) | 15% (ii) | 50% (iii) | 100% (iv) |
| **L2A** | 0% (v) | 0% (v) | 35% (vi) | 85% (vii) |
| **L2B** | 0% (viii) | 0% (viii) | 0% (viii) | 50% (ix) |

2052a S.DC.18/S.DC.20 report a single post-haircut value, so App VI (38) weights it at 100%.

---

## 9. Derivatives, commitments, collateral — engine notes
- **Derivatives.** §249.32(c) and §249.33(b) are computed by counterparty with QMNA netting (§249.4(a) governs QMNA recognition). The FR 2052a products O.O.20 and I.O.7 already carry the per-counterparty net 30-day figures, so the engine uses them at 100%. The engine must not re-net O.O.1 or I.O.1.
- **Derivative collateral.** Covered by (f)(2) at 20% on non-L1 posted margin (S.DC.5/6/8/9, excluding agency-cleared customer sub-product 2), (f)(3) look-back (O.O.8), and (f)(4)–(6) on S.DC.15/16/18/20. The collateralized-derivative leg of the HQLA unwind in §249.21(f) has **no App VI table** (§15).
- **Commitments.** The engine needs counterparty-type routing (tables 21–30). [Internal]/[Internal Counterparty] are used to separate affiliated DIs subject to the LCR (0%) from other affiliated banks (50%). O.O.18 Unfunded Term Margin is treated as a commitment.

---

## 10. Maturity mismatch add-on (§249.30(b)) — algorithm

**Scope.** Outflows in §249.32 **(g), (h)(1), (h)(2), (h)(5), (j), (k), (l)** and inflows in §249.33 **(c), (d), (e), (f)**. This includes the unsecured excess portions of secured transactions, routed under (h)/(d). It **excludes** (a), (b), (c), (d), (e), (f), (h)(3), (h)(4) and (i) outflows, and (b), (g), (h) inflows. The CSV `notes` field starts with an `MMA=` tag on every row.

```
Input: weighted amount w_r (rate × amount) for every CSV row r in scope, each record
       assigned a maturity day m ∈ {1..30} or excluded:
  - Day k bucket → m = k (k ≤ 30); buckets > Day 30 → not in add-on
  - §249.31(a)(3): for secured lending (f)(1)(iii)-(vii) and asset exchanges (f)(2)(ii)-(x),
    m = later of Maturity Bucket and Effective Maturity Bucket
  - Open:
      outflows (h)(2), (h)(5), (j) and inflows (d), (f), not operational deposits → m = 1
      (§249.30(b)(3), §249.31(a)(4); App VI fn2)
      all other open items → excluded from the add-on
for d in 1..30:
    NCMO[d] = Σ_{outflow rows in scope, m ≤ d} w  −  Σ_{inflow rows in scope, m ≤ d} w   §249.30(b)(1)(i)
NCMO_30 = NCMO[30]                                                                    §249.30(b)(1)(ii)
MMA = max(0, max_{d=1..30} NCMO[d]) − max(0, NCMO_30)                                  §249.30(b)(2)
```
The add-on is ≥ 0 by construction. The 75% inflow cap is **not** applied inside the add-on: the rule uses "inflow amounts" uncapped. The add-on enters TNCO before the OAP is applied. App VI expresses the same thing as `MAX[0, Largest net cumulative maturity outflow amount] − MAX[0, Net day 30 cumulative maturity outflow amount]`.

---

## 11. §249.34 — Covered Federal Reserve Facility Funding
CFRFF means non-recourse loans under the MMLF (authorized 18-Mar-2020) or the PPPLF (authorized 6-Apr-2020) (§249.3).
- §249.34(a) excludes the outflows and inflows related to CFRFF, and the assets securing it, from TNCO.
- §249.34(b) keeps in TNCO the outflow on CFRFF secured by the firm's own (or its consolidated subsidiaries') securities or debt.

In 2052a, CFRFF is O.S.6 Sub-Product "Covered Federal Reserve Facility Funding", and the pledged assets carry Encumbrance Type "Covered Federal Reserve Facility Funding".

---

## 12. Calculation date and frequency — summary
See §2. Engine configuration: `category`, `avg_wstwf`, `is_consolidated_sub_of_cat3_ge75`, `oap_effective_dates`, `calc_frequency` (daily or month-end), `elected_calc_time`, `reserve_balance_requirement`, `foreign_cb_outflow_rate[jurisdiction]`, `cb_jurisdictions_with_own_rate`.

## 13. Shortfall framework (§249.40)
- The firm must notify the Board on any business day its LCR is below 1.0 (§249.40(a)).
- Daily calculators must promptly file a remediation plan after **three consecutive business days** below 1.0, or on material noncompliance (§249.40(b)(2)). Monthly calculators must consult the Board on whether a plan is needed (§249.40(b)(1)).
- The plan covers the liquidity assessment, actions taken and planned, a timeline, and at least weekly progress reports (§249.40(b)(3)). The Board may take further action (§249.40(c)).

---

## 14. How Appendix VI is structured and how to apply it

**Layout.** The appendix contains:
- A key: `*` means the value is relevant, `#` means not relevant, and `NULL` means the field must have no value.
- The LCR and HQLA formula page (§3–§4 above).
- The OAP table.
- The definitions of the HQLA, Non-HQLA and Other collateral groups (§3.1).
- **140 numbered mapping tables** grouped as HQLA Additive (1–3), HQLA Subtractive (4–6), Unwind Transactions (7–9), OUTFLOW VALUES (10–103) and INFLOW VALUES (104–140).

Each table has a title with the rule cite and a two-column "Field / Value" grid over the fields of one or more 2052a tables. In the grid:
- A literal value is a filter.
- `#` means any value.
- `NULL` means the field must be empty.
- `*` on a numeric field (Maturity Amount, Market Value, Collateral Value) marks the amount being weighted.
- `*` on a text field marks a field used in the calculation that is not a filter, for example the commitment collateral.
- "Matches PID" means [Product] equals the product named by the PID.

Four footnotes apply across tables:
- fn3 and fn4: collateral on commitments.
- fn5: central bank jurisdiction is determined by currency, and non-major currencies get 0%.
- fn6: O.S.6 with "Other Central Bank" gets 0%.
- fn7: collateralized-deposit eligibility for O.D.4 and O.D.7.

A note before table 65 says the central-bank footnotes apply to all secured funding tables. App VI gives **no rates**; the rates in the CSV come from the rule text. All 140 tables were parsed and are covered by the 212 CSV rows. **NEEDS_REVIEW = 0**: every garbled or conditional cell was resolved into explicit split rows, and an automated check confirmed every non-`#` token in the Appendix text appears in the parsed tables.

**CSV conventions (`lcr_mapping.csv`).**
- One row per Appendix table, or per alternative filter set where a table carries conditional values. Examples: "Open for I.A.3, # otherwise"; "For O.S.7 cannot be Unsettled…"; "Y for NFC…, # for Pension Fund…"; "if FDIC insured … if not …". HQLA, subtractive and unwind tables are also split by HQLA level so that each row has one component and one rate.
- Filter grammar: `A|B` means any of; `X EXCEPT Y` means in X and not in Y; `{ANY}` means any value including NULL; `NULL` means empty; blank means no filter. Set tokens are `{L1} {L2A} {L2B} {HQLA} {NON_HQLA} {NON_HQLA_LOANS} {OTHER} {LE30} {GT30}`. Config tokens are `{AFFIL_US_DI_SUBJECT_TO_LCR}` and `{AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR}`, which classify [Internal Counterparty] against the reporting firm's legal-entity master.
- `other_field_filters` holds `key=value;…` over these 2052a fields: forward_start_amount, forward_start_bucket, treasury_control, encumbrance_type, unencumbered, effective_maturity_bucket, insured, internal, internal_counterparty, rehypothecated, sub_product2 and collateral_value, plus `reporting_entity_type`.
- `lcr_component` takes the values `HQLA_L1/L2A/L2B` (additive rows have a positive rate, subtractive rows negative), `HQLA_ADJ_L1/L2A/L2B` (unwind rows used only for the adjusted amounts), `OUTFLOW` and `INFLOW`. No App VI table maps to ADDON or EXCLUDED. The add-on is derived from OUTFLOW/INFLOW rows through the `MMA=` tag, and exclusions are global pre-filters (§4).
- `rate_or_haircut` is blank only for §249.32(k) (rows LCR171–173), where the rate depends on the jurisdiction.
- `amount_field` may be an expression: `MIN(Maturity Amount,Collateral Value)` for secured rows, or the commitment net-of-HQLA formula.

**Application algorithm.**
1. Load the 2052a records for the reporting entity scope. Convert currencies and choose the [Converted] values.
2. Apply the global pre-filters:
   - Intragroup exclusion (§249.32(m), §249.33(i)): drop records with Internal = Y whose Internal Counterparty is inside the firm's consolidation scope, except where a row explicitly targets Internal = Y (tables 21, 25).
   - The §249.34 CFRFF exclusions.
3. For each CSV row, select the records that match **all** of its filters. Compute `rate × amount_field` and add the result to `lcr_component`. For secured rows, also generate the unsecured-excess amount and weight it under the matching (h) or (d) rule.
4. Run a coverage check (every in-scope record matches at least one OUTFLOW/INFLOW row, or is explicitly out of scope) and an overlap check (no record matches two rows of the same component). Report both lists, because App VI has gaps (§15).
5. Aggregate: HQLA per §3.3, inflow cap per §4, add-on per §10, then OAP, then LCR.

---

## 15. Ambiguities, judgment calls and App VI vs rule divergences

1. **Reserve balance requirement.** The rule deducts it from L1 and aL1 (§249.21(b)(1), (f)(1)). The App VI formula omits it. It is taken as config (currently zero under Reg D).
2. **OAP and the add-on.** The OAP multiplies the add-on too (§249.30(a) grammar and the App VI brackets). Engines that apply the OAP only to net outflows will understate TNCO.
3. **Unwind scope.** The rule covers transactions where both legs are or will be "eligible HQLA". App VI treats cash returned in secured lending as L1. It also has **no table for collateralized derivative unwinds** that the rule includes, and it applies Treasury Control = Y on secured funding unwinds. The CSV follows App VI.
4. **Unsecured excess of secured transactions.** App VI only says to treat it as (h) or (d), with no table. Judgment: route the excess by counterparty. Non-financial wholesale goes to (h)(1)(ii) 40% (secured funding is not "insured"), financial to (h)(2) 100%, collateralized deposits to the deposit's (h) rate, inflow excess to (d)(1) 100% or (d)(2) 50%. All of it is in scope for the add-on.
5. **§249.32(j)(1)(iii) 20% risk-weight condition.** App VI (71)–(72) apply 25% to all Sovereign, Central Bank, GSE and MDB counterparties without a risk-weight test. O.D and O.S carry no Risk Weight field. Flag non-20% risk-weighted counterparties for manual handling.
6. **Foreign central banks (§249.32(k)).** The rate is the foreign jurisdiction's own LCR rate (config). App VI fn5 and fn6 assume 0% for non-major currencies and for O.S.6 "Other Central Bank". The rule says to fall back to (j), so these assumptions are App VI's, not the rule's. "Specific central bank" in table 101 is read as the named foreign central bank sub-products.
7. **Add-on open-maturity treatment for (k).** §249.31(a)(4) gives open (k) items day 1, but the §249.30(b)(3) list of open items that count in the add-on omits (k). The CSV follows §249.30(b)(3) and excludes them. Collateralized operational deposits under (j)(2)(ii) (tables 84–85) are in the add-on, but their open maturities are excluded, because operational deposits are carved out of §249.31(a)(4).
8. **"≤ 30 calendar days" includes Open.** This follows App VI's explicit "but not Open" variants elsewhere, fn2 and §249.31(a)(4).
9. **Retail "regardless of maturity" (§249.32(a)) versus table 17,** which filters O.W.18 free credits to ≤30 days.
10. **Table 62.** Securities borrowed with no collateral pledged (I.S.4 "No Collateral Pledged") are mapped to (h)(5) at 100% of Collateral Value. The rule's asset exchange definition requires an exchange, so this is App VI's classification.
11. **S.DC.15 split.** Treasury-controlled HQLA excess collateral is deducted from HQLA under §249.22(b)(5) (table 6). Other excess collateral is a (f)(4) outflow (tables 35–36). This is consistent with (f)(4)(iii). S.DC.16/18/20 are taken at 100% because they are reported pre-measured.
12. **Naming mismatches.** App VI uses wording that differs from the Appendix II-a values. Normalized pairs: "Unsettled (Regular Way)" → "Unsettled - Regular Way"; "Customer Long" → "Customer Longs"; "firm long" → "Firm Longs"; "Rehypothecatable - Unencumbered" → "Rehypothecateable Collateral Unencumbered"; "Level 1 HQLA" on I.S.4 → "Level 1 Pledged".
13. **Interpreted collateral sets.** "Non-HQLA loans" is read as L-1..L-12, and "Non-HQLA securities" as Non-HQLA classes other than L-1..L-12, which keeps Y-x (own debt) and Y-4 (affiliate equity). App VI does not define either term.
14. **Commitment collateral netting.** The CSV computes `MAX(0, MA − CV×{1.00 L1, 0.85 L2A})`. Flooring at 0 is a judgment call. The condition "not already counted in HQLA" cannot be observed from 2052a fields and needs a data-quality assertion.
15. **Intragroup.** Most App VI tables mark Internal "#". The engine must still apply §249.32(m)/§249.33(i) using consolidation scope. Tables 21 and 25 use Internal = Y because they are meant for DI-level LCRs.
16. **Coverage gaps observed in App VI.** Two examples:
    - FDIC-insured O.D.4 collateralized deposits secured by L2A with Rehypothecated = Y. Table 68 excludes FDIC-insured O.D.4, and table 84 requires Rehypothecated = N.
    - FDIC-insured O.D.5/O.D.6 from Sovereign, GSE or MDB counterparties secured by L2B or non-HQLA. Table 71 requires not-FDIC, and tables 74 and 82 omit those counterparties.

    The engine's coverage check (step 4 of §14) must report such records rather than drop them silently.
17. **Table 51 versus table 55.** Table 51 (non-financial, Other collateral) includes O.S.5, O.S.6 and O.S.7 with no sub-product exclusions. Table 55 (financial) omits O.S.5 and O.S.6. Taken literally, a financial counterparty's O.S.5/6 funding against "Other" collateral is unmapped.
18. **§249.33(g).** I.O.5 Lock-up Balance is assumed to already embody the (g)(1)–(3) day-30 recomputation.
19. **Category IV frequency and bucket tailoring.** Cat IV firms with ≥$50bn wSTWF report daily buckets to Day 60 (Appendix IV-b(2)), which is enough for the add-on. Firms with less than $50bn wSTWF have aggregated buckets but are not LCR firms.
20. **Appendix VI's status.** It is non-binding and may be updated, so pin the version (2025-02-26) in engine metadata.
