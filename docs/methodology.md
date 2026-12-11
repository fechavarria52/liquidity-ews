# Methodology (step 3): LCR, NSFR, wSTWF and the liquidity forecast

For a treasury or liquidity-risk reviewer. Every number is computed from a daily FR 2052a-shaped snapshot of a **synthetic** firm ("Lakeshore Example Bancorp", Category III, average wSTWF ~$60bn, so the outflow adjustment percentage and the RSF adjustment percentage are both 85%). Regulation: 12 CFR Part 249 (Regulation WW) as of 2026-12-09; mapping: FR 2052a Appendices VI (LCR), VII (wSTWF) and VIII (NSFR). Judgment calls are numbered `D-nn` in `docs/decisions.md`. Amounts are USD millions.

## 1. How a snapshot becomes a ratio

1. **Mapping.** Each record is matched against the Fed-derived mapping rules (`reference/lcr_mapping.csv`, `nsfr_mapping.csv`, `stwf_mapping.csv`; never edited). A match gives the rule id, the CFR cite, the amount field used and the factor (haircut, run-off or inflow rate, ASF/RSF factor or wSTWF weight).
2. **Nothing is dropped silently.** A record no Fed rule matches gets either a coverage reason (e.g. "beyond 30 days" for the LCR) or a row of `reference/supplementary_rules.csv` that says what it is and why, with a cite: most are *informational, not an LCR/NSFR item* (e.g. gross derivative values, which enter through the net derivative lines); eight are scored items the Appendices omit (D-50). On all 250 generated days **no record is unexplained**.
3. **Assembly.** The engines below apply the parts of the rule that the mapping tables cannot express (caps, add-on, netting, adjustment percentages).
4. **Output.** Every line keeps its rule id and cite (`lcr_lines.csv`, `nsfr_lines.csv`, `stwf_table.csv`), so any total can be traced to records and checked with a SUMIF in Excel.

## 2. LCR (12 CFR 249 subparts B–D) — `liquidity_ews.lcr`

**HQLA (§249.20–22).** Level 1, 2A and 2B amounts are fair values of unencumbered eligible assets after the haircuts (0% / 15% / 50%). Reserve balances count net of the reserve balance requirement (§249.3 "Reserve Bank balances"; amount in `config/firm.yaml`).

**Caps (§249.21).**
- Level 2 cap excess = max(0, L2A + L2B − 0.6667 × L1).
- Level 2B cap excess = max(0, L2B − Level 2 cap excess − 0.1765 × (L1 + L2A)).
- *Unadjusted* excess = the two cap excesses on the actual holdings.
- *Adjusted* excess = the same formula after **unwinding** every secured funding, secured lending and asset exchange that matures within 30 days (§249.21(f)): cash lent comes back, collateral goes back, etc. This stops a firm from window-dressing its Level 1 share with short repos. Collateralised derivatives are not unwound because FR 2052a gives them no maturity (D-47).
- HQLA amount = L1 + L2A + L2B − the larger of the two excesses.

**Outflows and inflows (§249.32, §249.33).** Each record's amount × its rate from App VI. The uncovered part of an under-collateralised secured transaction is treated as unsecured with the counterparty's own category (e.g. 100% to a financial firm, 40% to a non-financial corporate) rather than at the secured rate (D-44). Transactions between consolidated entities are excluded (§249.32(m), §249.33(i)).

**Inflow cap (§249.30(a)).** Inflows count up to 75% of outflows.

**Maturity mismatch add-on (§249.30(b)).** For each day of the next 30, cumulative outflows minus cumulative inflows of the categories named in the rule. If that net amount peaks *inside* the window above its day-30 value, the difference is added: add-on = max(0, peak) − max(0, day-30 value). Open maturities count on day 1, except operational deposits (§249.31(a)(4), D-46); when collateral received has been re-used, the later of the two maturities counts (§249.31(a)(3), D-48). The day-by-day table is `lcr_mma.csv`.

**Total net cash outflow.** TNCO = OAP × (outflows − min(inflows, 75% × outflows) + add-on). OAP (§249.30(c), Table 1): 100% Category I/II and Category III ≥ $75bn wSTWF, 85% Category III < $75bn, 70% Category IV ≥ $50bn; below that the firm is not subject and the engine produces an internal LCR-equivalent at 100%, flagged `regulatory = False` (D-45).

**LCR** = HQLA amount / TNCO.

### As-of example (2026-12-10, last day of the stress episode)

| Item | Amount |
|---|---|
| Level 1 / 2A / 2B (after haircuts) | 38,120 / 16,268 / 2,795 |
| Adjusted (after unwind) L1 / L2A / L2B | 35,767 / 18,003 / 2,924 |
| Cap excess (unadjusted, adjusted) | 0, 0 — caps not binding (Level 2 ≈ 33% of HQLA) |
| HQLA amount | 57,184 |
| Outflows (weighted) | 76,436 |
| Inflows (weighted; cap 57,327 not binding) | 9,554 |
| Add-on | 0 |
| OAP | 85% |
| TNCO | 56,850 |
| **LCR** | **100.6%** |

Largest outflow categories: unsecured wholesale funding §249.32(h) 41,070; credit and liquidity facilities (e) 9,796; brokered deposits (g) 8,343; retail (a) 4,234.

## 3. NSFR (subpart K) — `liquidity_ews.nsfr`

**ASF (§249.103–104)** = Σ carrying value × ASF factor by liability type, counterparty and maturity (100% capital and ≥ 1 year funding; 95% stable retail; 90% other retail; 50% wholesale < 1 year from non-financials and 6–12 months from financials; 0% short-term financial funding).

**RSF (§249.105–106)** = Σ carrying value × RSF factor by asset type, maturity and HQLA level, plus 5% of undrawn committed facilities. **Encumbrance (§249.106(c))**: an asset encumbered for < 6 months keeps its unencumbered factor, 6–12 months takes the higher of 50% and its factor, ≥ 1 year 100%. Segregation alone is not encumbrance (D-63).

**Derivatives (§249.107)**, computed separately from the gross netting-set data on S.DC:
- derivative assets and liabilities net of eligible variation margin; the current net derivative asset gets 100% RSF, a net liability gets no ASF;
- 20% of the gross derivative liabilities (before VM) as RSF;
- initial margin posted and default-fund contributions at 85% (or the higher RSF of the asset posted for IM, D-60); VM posted beyond the liability at the factor of the asset posted (D-61).

**RSF adjustment (§249.105(b))**: RSF × 100% / 85% / 70% by category, the same tiers as the OAP.

**NSFR** = ASF / adjusted RSF. Where FR 2052a Appendix VIII differs from the rule text, the rule text is the default and the Appendix treatment is a documented switch (`NsfrOptions`, D-60..D-64).

As of 2026-12-10: ASF 168,080; RSF 191,150 (lines) + 2,355 (derivatives) = 193,505 × 85% = 164,479; **NSFR 102.2%**.

## 4. wSTWF (FR Y-15 Schedule G; 12 CFR 217.406) — `liquidity_ews.stwf`

Short-term wholesale funding by item and residual-maturity column, weighted from 100% down to 0% by item category (four categories, from secured funding against Level 1 to unsecured funding from financial firms) and residual maturity (≤ 30 days, 31–90, 91–180, 181–365 days; Table 1 of §217.406). The daily figure is a monitoring measure; the category thresholds keep using the configured four-quarter average (D-59). As of 2026-12-10: **wSTWF $61.4bn** (unweighted $151.3bn).

## 5. History

`python -m liquidity_ews ratios --all` computes every date (250 days in about 1 minute on 4 cores) and writes `data/results/ratios_timeseries.csv` (one row per date, all headline items) and `ratios_long.csv` (tidy date / framework / measure / value).

| 2025-12-12 .. 2026-12-10 | LCR min / mean / max | NSFR min / mean / max |
|---|---|---|
| BAU (225 days) | 106.7% / 115.5% / 122.8% | 110.2% / 111.8% / 113.6% |
| Stress (last 25 days) | 99.0% / 102.8% / 110.0% | 102.2% / 107.0% / 111.5% |

The stress episode takes the LCR below the 110% internal target and briefly below 100% (2026-12-07).

## 6. Forecast (spec 04 Part B.2) — `liquidity_ews.forecast`

**Contractual ladder** (`ladder.py`). Every contractual cash flow by calendar day 0..90 (up to 365), discrete and cumulative, with summary points overnight / 7d / 30d / 90d (/ 180d / 365d). A flow reported in a range bucket (e.g. "61–67 days") is spread evenly over its days and flagged. Stocks and contingent items are listed separately with the reason they are not on the ladder. A **behavioural adjustment** component (deposits that stay, rollovers, run-off of open balances, commitment draws) is kept in separate, labelled columns, so the contractual view is never overwritten.

**Assumptions** (`config/assumptions/behavioural_assumptions.csv`, version `2026.12-v1`). BAU: illustrative run-off and rollover rates, flagged for owner approval. REG_STRESS: each record's own Part 249 rate over 30 days (i.e. "what if the LCR stress actually happened"), extended to 90 days by a multiplier; committed facilities purchased give no inflow (D-72).

**Projection** (`projection.py`). For each day the as-of snapshot is rolled forward with those assumptions, the net cash is booked to reserves (selling HQLA if reserves run out) and the **same LCR and NSFR engines** recompute the ratio: daily LCR to day 30 and 90, weekly NSFR. Reported: minimum, day of minimum, first day below the internal target (110% LCR / 105% NSFR) and below 100%, and the first day reserves and saleable HQLA are exhausted (survival horizon).

From 2026-12-10: BAU stays flat at 100.6% (by construction: a like-for-like book, D-75). REG_STRESS falls below 100% on day 1, reaches 12% on day 23 and HQLA is exhausted on **day 36**; NSFR 92.8% at day 30. Contractual cumulative gap + HQLA at 30 days is −79bn (non-maturity deposits are contractually callable on day 1); with the behavioural adjustment it is +54.9bn in BAU and +8.7bn in REG_STRESS (−11.4bn at 90 days).

**Deposit baseline** (`baseline.py`). Per deposit segment: median of the last four same-weekday balances, moved forward by an exponentially weighted average of daily changes, with bands from the 5th–95th percentile of past forecast errors. Short histories fall back to the assumptions table. A segment is flagged when the balance is below the lower band two business days running.

**Backtest** (`backtest.py`). Every day's forecast is stored (vintage) and compared with the outcome at 1, 5, 20 and 30 business days: MAPE, bias, band coverage, and a Kupiec test of lower-band breaches. Before the stress: MAPE 0.7–2.4%, coverage 84–88% (target 90%; the Kupiec test rejects — the bands are slightly too narrow). In the stress window coverage falls to 46–79% with a positive bias (forecasts too high), which is the intended early-warning signal; 47 segment-days are flagged, the first on 2026-04-30.

## 7. Limits a reviewer should know

- Synthetic data, fixed FX rates (D-41); the 40% / 15% caps and the inflow cap never bind on this firm, so they are tested only on hand-built cases.
- Derivatives are not part of the §249.21(f) unwind (D-47); OAP transition periods are not modelled (D-53).
- I.U.7 cash items in process of collection are 0% inflows (judgment, D-51).
- The REG_STRESS projection past the survival day is mechanical (negative reserves, negative LCR) and should be read as "funding gap", not as a ratio (D-73).
- BAU behavioural rates are illustrative, not calibrated to the firm's history.
