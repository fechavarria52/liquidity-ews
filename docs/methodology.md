# Methodology (steps 3-4): LCR, NSFR, wSTWF, the liquidity forecast, early-warning indicators and governance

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
- *Adjusted* excess = the same formula after **unwinding** every secured funding, secured lending and asset exchange that matures within 30 days (§249.21(f)): cash lent comes back, collateral goes back, etc. This stops a firm from window-dressing its Level 1 share with short repos. Collateralized derivatives are not unwound because FR 2052a gives them no maturity (D-47).
- HQLA amount = L1 + L2A + L2B − the larger of the two excesses.

**Outflows and inflows (§249.32, §249.33).** Each record's amount × its rate from App VI. The uncovered part of an under-collateralized secured transaction is treated as unsecured with the counterparty's own category (e.g. 100% to a financial firm, 40% to a non-financial corporate) rather than at the secured rate (D-44). Transactions between consolidated entities are excluded (§249.32(m), §249.33(i)).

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
- 5% of the gross derivative liabilities (before VM) as RSF (§249.107(b)(5)(i): "5 percent of the sum of the gross derivative values ... that are liabilities"; the text said 20% in error);
- initial margin posted and default-fund contributions at 85% (or the higher RSF of the asset posted for IM, D-60); VM posted beyond the liability at the factor of the asset posted (D-61).

**RSF adjustment (§249.105(b))**: RSF × 100% / 85% / 70% by category, the same tiers as the OAP.

**NSFR** = ASF / adjusted RSF. Where FR 2052a Appendix VIII differs from the rule text, the rule text is the default and the Appendix treatment is a documented switch (`NsfrOptions`, D-60..D-64).

**Bank-internal flags (D-171, D-172).** Two facts FR 2052a does not carry are read from the front-office layer by the D-160 route (`nsfr_flags.py`): `identified_retail_payee` on the O.D.15 source rows (a retail O.D.15 balance keeps 90% under §249.104(c)(1) only where the payee is an identified retail customer, otherwise 50% as wholesale, counsel's example of §249.104(d)(1), register Q-039 (i); switch `od15_unidentified_payee_is_wholesale`) and `one_to_four_family` on the collateral master (the multifamily part of a retail P-1 loan on NSFR-072 / NSFR-077 moves to §249.106(a)(5)(ii) 65% if risk-weighted 20% or less, else (a)(6)(ii) 85%, register Q-047 (i)). A record whose source rows disagree is split by their amounts. Without the columns: O.D.15 at 50% with a warning; P-1 loans unchanged with "NOT TESTED: no one-to-four-family flag".

As of 2026-12-10 before D-171: ASF 168,080; RSF 191,150 (lines) + 2,355 (derivatives) = 193,505 × 85% = 164,479; **NSFR 102.2%**. With D-171 (no payee flag yet, the 547.8 retail O.D.15 balance at 50%): ASF 167,860, **NSFR 102.06%**.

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

**Contractual ladder** (`ladder.py`). Every contractual cash flow by calendar day 0..90 (up to 365), discrete and cumulative, with summary points overnight / 7d / 30d / 90d (/ 180d / 365d). A flow reported in a range bucket (e.g. "61–67 days") is spread evenly over its days and flagged. Stocks and contingent items are listed separately with the reason they are not on the ladder. A **behavioral adjustment** component (deposits that stay, rollovers, run-off of open balances, commitment draws) is kept in separate, labeled columns, so the contractual view is never overwritten.

**Assumptions** (`config/assumptions/behavioral_assumptions.csv`, version `2026.12-v1`). BAU: illustrative run-off and rollover rates, flagged for owner approval. REG_STRESS: each record's own Part 249 rate over 30 days (i.e. "what if the LCR stress actually happened"), extended to 90 days by a multiplier; committed facilities purchased give no inflow (D-72).

**Projection** (`projection.py`). For each day the as-of snapshot is rolled forward with those assumptions, the net cash is booked to reserves (selling HQLA if reserves run out) and the **same LCR and NSFR engines** recompute the ratio: daily LCR to day 30 and 90, weekly NSFR. Reported: minimum, day of minimum, first day below the internal target (110% LCR / 105% NSFR) and below 100%, and the first day reserves and saleable HQLA are exhausted (survival horizon).

From 2026-12-10: BAU stays flat at 100.6% (by construction: a like-for-like book, D-75). REG_STRESS falls below 100% on day 1, reaches 12% on day 23 and HQLA is exhausted on **day 36**; NSFR 92.8% at day 30. Contractual cumulative gap + HQLA at 30 days is −79bn (non-maturity deposits are contractually callable on day 1); with the behavioral adjustment it is +54.9bn in BAU and +8.7bn in REG_STRESS (−11.4bn at 90 days).

**Deposit baseline** (`baseline.py`). Per deposit segment: median of the last four same-weekday balances, moved forward by an exponentially weighted average of daily changes, with bands from the 5th–95th percentile of past forecast errors. Short histories fall back to the assumptions table. A segment is flagged when the balance is below the lower band two business days running.

**Backtest** (`backtest.py`). Every day's forecast is stored (vintage) and compared with the outcome at 1, 5, 20 and 30 business days: MAPE, bias, band coverage, and a Kupiec test of lower-band breaches. Before the stress: MAPE 0.7–2.4%, coverage 84–88% (target 90%; the Kupiec test rejects — the bands are slightly too narrow). In the stress window coverage falls to 46–79% with a positive bias (forecasts too high), which is the intended early-warning signal; 47 segment-days are flagged, the first on 2026-04-30.

## 7. Internal liquidity stress test (12 CFR 252.35 / 252.157) — `liquidity_ews.ilst`

> **All shock parameters, haircuts, daily caps, settlement lags, management-action capacities, survival targets and thresholds in `config/ilst/` are illustrative.** None is calibrated. Each needs calibration and approval by the firm: CRO approval and independent review under 252.35(a)(7)(ii) and 252.34(d) (D-80). Every output carries this note.

**Configuration** (`config/ilst/*.yaml`).
- The files are: `settings.yaml` (horizons, survival target, HQLA asset classes, buffer options, reverse-stress options), one file per scenario, and `actions.yaml`.
- Every file is validated against a declarative schema when loaded (`ilst/schema.py`). Unknown keys, missing catch-all segments, non-monotone curves and unknown asset classes are errors, and so is any facility segment that gives I.O.4 purchased lines value. The schema also checks that the four planning horizons are present.
- Each file carries `version`, `owner` and `approval_status`. Its SHA-256 and the combined configuration hash are written to `ilst_config` and to the audit log.
- Scenarios follow 252.35(a)(3)(i): IDIOSYNCRATIC, MARKET_WIDE and COMBINED. Horizons follow (a)(4): overnight (day 1), 30, 90 and 365 days.
- The rule (252.35 for a BHC, 252.157 for an IHC) is chosen by `FirmConfig.entity_type`.

**Ladder and ownership.**
- The ILST starts from the contractual component of the FR 2052a ladder (`forecast.ladder`, days 0..365). Open maturities sit on day 0; range buckets are spread evenly.
- Each flow record belongs to exactly one behavioral module, or is contractual-only, or is excluded with a reason (D-81, `ilst_record_map`).
- Contractual flows are never changed. Each module adds its own signed adjustment, so the stressed flow is contractual + Σ module adjustments.

**Behavioral modules.** Each module is pluggable (`register_module`) and has its own parameters.

| Module | Records | Parameters | Closed form (cumulative, through day h) |
|---|---|---|---|
| `deposit_decay` | O.D | decay curve N(d) per segment (product × counterparty group × insured; most specific segment wins) | open balance B: +B − B·N(h) (reverses the day-0 contractual outflow, D-87); term piece a due T: a·[T≤h] − a·N(⌊h/T⌋·T) |
| `wholesale_rollover` | O.W, O.S | rollover-failure curve per counterparty group × collateral level | as above |
| `inflow_rollover` | I.U, I.S, I.O | share r of maturing loans re-lent | received a·(1 − r^K), K = ⌊h/T⌋ |
| `facility_drawdown` | O.O.4–7, 17–18 | draw curve D(d) per segment | −U·D(h); I.O.4 purchased lines give nothing within 30 days (252.35(a)(5)(iii)) |
| `collateral_triggers` | O.O.8–16, S.DC.13/15/16, O.D trigger deposits | notches (0–4), downgrade day, posting days, MTM share, deliverables share, trigger-deposit run-off | the configured notch picks one cumulative product (O.O.13–16 plus O.O.9–12), posted evenly (D-91) |

**Monetization and survival.**
- The HQLA inventory is unencumbered I.A.1 under treasury control. HQLA pledged to a central bank or FHLB with no credit drawn (I.A.2) is added, per 252.35(b)(3)(ii).
- The inventory is grouped into asset classes: L1_UST, L1_OTHER, L2A and L2B.
- Each scenario gives every class a haircut, a **daily cap** on market value and a settlement lag.
- Funding is need-driven. On each day a negative cumulative position is covered by the channels in priority order, each within its cumulative cap (D-83).
- The **survival horizon** is the first day the position stays negative after all channels are used, or `>365` if there is none.

**Outputs.**
- `ilst_daily`: daily cumulative waterfall, days 0..365.
- `ilst_waterfall`: per horizon. Lines run opening liquidity → contractual → each behavioral module → [management actions] → monetization by class → closing position, and sum exactly to the closing position.
- `ilst_summary`, `ilst_contributions` (per record and module, the lineage), `ilst_monetization` and `ilst_findings`.

### 7.1 Reg YY buffer (`ilst/buffer.py`)

The rule text was read on eCFR on 2026-12-11 and is VERIFIED (D-84).
- **Need.** Under 252.35(b)(2), the net stressed cash-flow need is cash-flow need minus cash-flow sources over the 30-day horizon. It uses the PRE-action stressed flows through day 30, before monetization, because monetization draws on the buffer and management actions are not buffer assets.
  - `peak` (the largest cumulative need on any day 0..30) is the default since D-140 (register Q-055), the conservative reading of (b)(1) "sufficient to meet" the need; `day30`, the literal (b)(2) figure, is reported beside it and can be selected in `config/ilst/settings.yaml`.
- **IHC need** (252.157(c)(2)). It is external need plus internal need. Internal need = max(0, the largest daily cumulative net intragroup outflow). Intragroup flows secured by highly liquid assets are left out (D-85).
- **Buffer.** Cash plus Σ market value × (1 − scenario haircut) of unencumbered highly liquid assets (the discounted value). Since D-141 (register Q-057) the governing buffer is the lower of that and the amount that can be monetized within 30 days under the scenario's caps and settlement lags; the discounted value is reported beside it. Pledged-undrawn HQLA at payment-services sub-products can be left out by a switch, off by default.
- **Constraints applied:**
  - no value from lines of credit within 30 days;
  - a diversification test by asset class on the non-exempt part (U.S. Treasury, agency and GSE are exempt, (b)(3)(v));
  - pledged-undrawn HQLA counts as unencumbered.
- **Result.** Surplus or shortfall per scenario. The **binding scenario** is the one with the smallest surplus. A shortfall is logged as a THRESHOLD_BREACH with severity BREACH when the ILST parameters are approved and RED while they are illustrative (D-142, register Q-061).

### 7.2 Reverse stress (`ilst/reverse.py`)

- A multiplier m scales every behavioral module of a scenario. Rates become min(1, m·rate) and collateral becomes m·amount. Contractual flows and monetization are not scaled.
- Bisection on [0, 20] to a tolerance of 1e-4 finds two values: m where survival first falls below the target (30 days, PRE and POST), and m where the need equals the buffer (PRE).
- The solver checks the bracket first. It reports 0 if the target is breached with no behavioral shock, and `>20` if it is not reached.
- The **binding driver** is the module whose shock adds the most outflow at the breaking point, measured as module(m) − module(0) (D-89).

### 7.3 Management actions (`config/ilst/actions.yaml`)

- **Actions:**
  - repo of L1 (all scenarios) and of L2A (idiosyncratic only);
  - FHLB and discount-window draws within the undrawn **non-HQLA** pledged capacity (I.A.2 lendable value, so no double count with the buffer);
  - curtailment of wholesale re-lending (D-88);
  - sale of non-HQLA securities with a 25% haircut and a 3-day lag.
- Each action has a haircut, a daily cap, a start day and a priority.
- Actions form a **separate layer**. Every scenario is run PRE (HQLA monetization only) and POST (with actions; HQLA sales rank after repo and FHLB). The two runs are reported side by side and never blended.

### 7.4 Results on the generated data (illustrative parameters)

| Date | Scenario | Survival PRE / POST (days) | 30-day net stressed need | Buffer | Surplus | Reverse stress m: survival PRE / POST / buffer |
|---|---|---|---|---|---|---|
| 2026-12-10 (stress) | IDIOSYNCRATIC | 98 / >365 | 33,654 | 52,471 | 18,818 | 1.397 / 2.197 / 1.372 |
| | MARKET_WIDE | >365 / >365 | 18,439 | 49,419 | 30,980 | 1.849 / 3.119 / 1.824 |
| | **COMBINED (binding)** | 42 / >365 | 44,949 | 49,419 | 4,470 | 1.081 / 1.643 / 1.071 |
| 2026-10-01 (pre-stress) | IDIOSYNCRATIC | 182 / >365 | 40,283 | 69,270 | 28,987 | 1.566 / 2.440 / 1.536 |
| | MARKET_WIDE | >365 / >365 | 23,243 | 65,970 | 42,727 | 2.113 / 3.486 / 2.074 |
| | **COMBINED (binding)** | 62 / >365 | 52,029 | 65,970 | 13,941 | 1.216 / 1.840 / 1.201 |

- USD millions throughout.
- The binding driver is `deposit_decay` in every case.
- The pre-stress need is *higher* than the as-of need, partly because the deposits that ran during the episode are no longer on the balance sheet to run again. The buffer has fallen by more (−16.6bn), so the surplus shrinks from 13.9bn to 4.5bn.

## 8. Reconciliation control — `liquidity_ews.controls.reconciliation`

- **How it works.**
  - Each run re-reads the raw snapshot CSVs with the standard-library `csv` module and parses every amount as an exact `Decimal`.
  - It re-aggregates independently of the engines: FX, factors from the mapping CSVs, weighting, sums by rule, by §249.32/33 paragraph or NSFR factor, and the totals including the Level 2 caps, unwind, add-on table, TNCO, ASF/RSF, §249.107 derivative terms and ratios.
  - It compares the result with the engine's itemized output at the record, rule, category and total levels.
  - It also checks:
    - row counts against the engine load and the manifest;
    - the completeness identity per table and product (scored + informational + reported unmapped = raw, by count and amount, with no engine record missing from the raw file);
    - ladder + excluded = raw maturity amount per flow table.
- **Tolerance (D-86).**
  - Data are USD millions. A check fails when |engine − independent| × 10⁶ > $0.01.
  - Both sides are exact Decimals: engine floats are converted exactly, so float noise (≈ $0.001 on the largest totals) can never mask or create a one-cent break.
- **Result.** Over all 250 dates: 2,327,590 checks, 0 failures, max |variance| $0.000057.
- **Publication gate (D-93).** `ratios` publishes only on PASS. On FAIL it writes `publication_status.json` = BLOCKED, logs the failure as a breach and exits with code 3. The exception is an unexpired, maker-checker-approved override of `RECONCILIATION:<date>`, which publishes with status PUBLISHED_UNDER_OVERRIDE.

## 9. Audit log and lineage — `liquidity_ews.controls.audit`, `controls.lineage`

- **The log.**
  - Append-only JSONL with one record per event, carrying `prev_hash` and `record_hash` = SHA-256 of the canonical JSON.
  - `audit_head.json` anchors the tail. `verify_chain()` recomputes every hash and detects any edit, deletion, reordering or truncation.
  - The record schema carries every spec B.3.5 field, including reviewer, approver and escalation fields for step 4.
- **Events written automatically:**
  - ENGINE_RUN: snapshot hash, git SHA, config and assumption hashes, outputs hash;
  - ASSUMPTION_REGISTERED / ASSUMPTION_CHANGE: unified diff, who, why, version, plus a flag when the version did not change;
  - OVERRIDE: reason code, justification, expiry and approver. The computed value is unchanged and the governed value sits beside it;
  - THRESHOLD_BREACH: LCR/NSFR < 100% or below the internal targets, survival below target, buffer shortfall, reconciliation failure;
  - RECONCILIATION, PUBLICATION and VALIDATION_RUN.
- **Limit.** The log is tamper-evident, not tamper-proof (D-90).
- **Lineage.** `trace --metric …` returns, for any reported LCR/NSFR total, line, paragraph or ILST scenario/module, the rule ids and snapshot record ids (optionally with raw fields) that produce it, together with the file hashes (D-95).

## 10. Independent challenge — `liquidity_ews.validation`

`validate-model` writes the **Model Validation Summary Report** (`data/reports/validation/<date>/`: Markdown, CSV tables and JSON for the step-4 workbook). It contains:
- scope;
- a component inventory classified as model, deterministic calculation or tool;
- checks with pass/fail against stated tolerances:
  - independent re-aggregation;
  - projection day 0 = actual;
  - ILST waterfall identity;
  - ILST vs ladder;
  - severity ordering;
  - reverse-stress bracket;
  - backtest coverage and Kupiec;
  - stability and determinism;
  - local continuity;
- sensitivities (D-96);
- severity-graded findings;
- limitations pulled from this repository's decisions.md;
- a blank sign-off block.

Headline on 2026-12-10:
- Deposit run-off +10% gives LCR −4.2pp (to 96.4%), NSFR −2.7pp (99.5%) and buffer surplus −4.0bn (−90%). −10% gives +8.3pp, +5.0pp and +4.0bn.
- L1 / L2A / L2B haircut +5pp gives LCR −3.4 / −1.7 / −0.5pp, with NSFR unchanged.
- The category switch to 100% OAP gives LCR 85.5% and NSFR 86.9%.
- 26 of 40 checks pass. The 12 failures are all deposit-baseline backtest checks: the bands are too narrow before the stress and are breached in the stress window.
- HIGH finding: uncalibrated ILST parameters.

## 11. Control matrix

`docs/control_matrix.md` / `.csv` map the BCBS 239 principles and the SR 26-2 elements (with their SR 11-7 counterparts) to the controls, tests and log events above, and state the gaps. The mapping is the project's interpretation.

## 12. Limits a reviewer should know

- Synthetic data, fixed FX rates (D-41); the 40% / 15% caps and the inflow cap never bind on this firm, so they are tested only on hand-built cases.
- Derivatives are not part of the §249.21(f) unwind (D-47); OAP transition periods are not modeled (D-53).
- I.U.7 cash items in process of collection are 0% inflows (judgment, D-51).
- The REG_STRESS projection past the survival day is mechanical (negative reserves, negative LCR) and should be read as "funding gap", not as a ratio (D-73).
- BAU behavioral rates are illustrative, not calibrated to the firm's history.
- ILST parameters, haircuts, caps and action capacities are illustrative (D-80); the ILST has no outcomes analysis. Collateral released by unrolled secured funding is not added back (D-82). The IHC internal need is tested only on hand-built data, and the 14-day branch buffer is out of scope (D-85).
- The audit log is tamper-evident, not tamper-proof (D-90). The validation shares the code base with the first line (D-97).
- Consolidated entity only (D-156, internal finding FND-02): subsidiary HQLA and ASF above the subsidiary's own needs is nil unless transferability is evidenced (policy position), but the engine has no subsidiary net cash outflows or RSF, so the 249.22(b)(3) and 249.109(a) limits are assumed not to bind and the 249.22(b)(4) foreign-subsidiary limit is not applied (audit finding F-A-09, open). The dataset is an internal early-warning dataset, not an FR 2052a filing. The reporting-entity dimension (counsel Q-001 option 3) is a planned later step.
- Step 4: thresholds are illustrative and uncalibrated (D-103); EWI-22 is vacuously green without a significant foreign currency (D-102); the LLM drafter was tested only with a stub client.

## 13. Early-warning indicators (step 4) — `liquidity_ews.ews`

- **Inputs.** For each date: the snapshot, the LCR / NSFR / wSTWF engines, the ILST (PRE actions; buffer coverage, survival horizon per scenario, buffer surplus), the contractual ladder and, in a daily run, the BAU roll-forward (projected LCR / NSFR / surplus at day 30; skipped in history runs because the BAU roll-forward is flat by construction, D-105). Market indicators (CDS, share price, ratings / outlook, negative press) come only from the optional manual CSV `data/inputs/market_indicators.csv` and are labeled "manual input"; absent means `NOT_PROVIDED`, never green.
- **Thresholds.** `config/thresholds.yaml` (version `EWS-2026.12-v2` since the deposit-baseline use limit, D-158; SHA-256 logged on every run) holds level and trend rules per indicator. They are **ILLUSTRATIVE - UNCALIBRATED**: catalog placeholders, some moved just outside the synthetic business-as-usual range (D-103). LCR: amber < 110% (the forecast internal target), red < 105%; NSFR: amber < 110%, red < 103%. **BREACH** whenever LCR or NSFR < 100% actual or projected where the firm is subject (otherwise RED, labeled internal LCR-equivalent).
- **Overall state and escalation (B.3.6).** BREACH (tier 3) if any BREACH; RED (tier 2) if any RED or 3+ AMBER in one category; AMBER (tier 1) if any AMBER; else GREEN. Notification, authority and SLA (8h / 2h / 1h) per tier. The system never declares a CFP stage.
- **Attribution (B.3.2).** Each flagged or changed indicator is decomposed versus t-1 and t-5 by table, product, counterparty type, currency and maturity bucket; additive metrics directly, ratios as dN/D0 - N0 dD/D0^2 per group with an explicit residual, so contributions + residual = change. Top 5 groups per dimension.
- **History (2025-12-12 .. 2026-12-10, 250 dates).** Pre-stress: GREEN 182, AMBER 35, RED 8 days (an LCR dip to 106.7% on 2026-10-30 and three single-day trend reds). Stress window (from 2026-11-04): AMBER 3, RED 20, BREACH 2 days. Order: LCR / surplus amber 11-04, LCR change and derivatives collateral amber 11-06, LCR red / ILST survival and buffer coverage amber 11-09, NSFR amber 11-12, OBS draws 11-13, concentration 11-16, uninsured deposits 11-17, NSFR change red 12-01, LCR BREACH 2026-12-07 (99.0%) and 2026-12-09.

## 14. Explanations and review (step 4) — `liquidity_ews.explain`, `liquidity_ews.review`

- **Explanations.** For each flagged indicator an allow-listed payload (definition, values, status, rule fired, thresholds, aggregated attribution, forecast / ILST summary, previous explanation, reviewer comments; no record- or counterparty-level data) goes to a drafter: the deterministic template drafter (default) or, only when the optional `anthropic` SDK and `ANTHROPIC_API_KEY` are present, the Anthropic API drafter (default model `claude-opus-5-5`). Automated checks C3 (numbers, status words, drivers, label, no CFP / approval recommendation); a failed draft shows "explanation unavailable" and the template / manual path. All 269 flagged indicator-dates of the history pass C3 with the template drafter.
- **AI scope caveat.** Footnote 3 of SR 26-2 carves generative AI and agentic AI out of its scope (the guidance applies to "traditional statistical and quantitative models and non-generative, non-agentic AI models"; spec 04 A.4.1). The AI explanation layer (liquidity_ews.explain) is therefore governed under the firm's internal AI / end-user-computing (EUC) risk controls rather than SR 26-2. Controls implemented here: (1) no write path - the drafter receives a JSON string and returns text that is stored only in an explanation text field; no code path leads from a draft to any number, status, threshold or assumption; (2) automated C3 checks on every draft (numbers match the payload within rounding, status words equal the stored status, only listed drivers are named, mandatory label, no CFP / approval recommendation); (3) human approval of every output - each draft is labeled "AI-drafted; not reviewed" until a reviewer acknowledges or edits it, and RED / BREACH items also need 2nd-line approval; (4) logging - model id, prompt template version, payload hash, output hash and check results go to the hash-chained audit log; (5) template fallback - a failed draft is marked "explanation unavailable" and the deterministic template / manual path is used; (6) input minimization - an allow-listed payload with no record-level or counterparty-level data.
- **Review.** 1LoD decisions (acknowledge, edit explanation, escalate, override status, rerun request) and 2LoD approvals by a different user; overrides need reason code, justification and expiry and set a governed status beside the unchanged computed status; sign-off records with the B.3.5 fields in the hash-chained audit log; SLA due / met. CFP stages are recorded only when a CFP_AUTHORITY user enters one. The stress-window decisions shipped with the data are synthetic examples.
- **Daily run.** `daily-run` gates: input (manifest hashes, schema) -> reconciliation -> ratios -> forecast -> ILST -> indicators -> limits -> attribution -> explanations -> review queue; it stops at the first failed gate and logs the gate report.

## 15. Deposit-baseline band widening and governance registers (step 4)

- **Interim compensating control IC-01.** The step-3 validation found the 5-95% bands too narrow (pre-stress coverage 84-88% vs 90%, Kupiec rejects). `baseline.band_inflation` = 1.25 widens both band offsets (in log space) by 25%: the smallest grid value giving pre-stress coverage >= 90% at every horizon. Pre-stress coverage moves from 87.6 / 86.3 / 84.9 / 83.7% to 94.4 / 93.1 / 91.5 / 91.0% at 1 / 5 / 20 / 30 days; Kupiec now rejects at 1 / 5 / 20 days in the conservative direction (lower-tail exceedances 2.9-4.0% vs 5%) and passes at 30 days (p = 0.92). The validation criterion is unchanged. Status: interim compensating control / conservative parameterization pending empirical backtesting against actual deposit outflow data. Logged as an ASSUMPTION_CHANGE audit record and in the reviewer sign-off data; recorded in the model inventory (MI-06) and the issues log (ISS-04).
- **Model inventory.** `docs/model_inventory.md` / `.csv`: deposit baseline, behavioral run-off / projection, ILST and the buffer meet the SR 26-2 model definition; the LCR and NSFR engines are deterministic rule-based calculations excluded from it; SR 10-6 is cited alongside (para 15 behavioral assumptions, para 12 liquid asset reserves / cash-flow projections, para 35 early-warning indicators, para 41-42 controls).
- **Internal finding FND-01 (OPEN).** The validation module (2nd line) and the first-line engines share one repository, one code base and one author; this requires structural separation before production sign-off. Remediation plan and target: `docs/issues_log.md`.
- **Interim control IC-02: deposit-baseline use limit (D-158, counsel register Q-067 option 3).** A user setting in `config/thresholds.yaml` (`settings.baseline_use_limit`; default enabled, cap AMBER, corroboration off, excluded from CFP-trigger logic). While it is on, a status that only the baseline band rules of EWI-09 / EWI-11 drive (rules on `band_flag`, `band_breach_low`, `band_breach_extreme`) is capped at the cap, never below what the indicator's other rules give; `status_raw` keeps the uncapped status beside `status`, and every capped status is logged (`USE_LIMIT_APPLIED`). Such a status does not count towards the "3 ambers make RED" rule or the `cfp_trigger` flag. Optional: `require_corroboration_for_red` keeps a RED when another listed deposit indicator is at least `corroboration_min_status` from its own rules. On the shipped history the cap changes 3 indicator-days from RED to AMBER (EWI-11 on 2026-09-01 and 2026-12-01, EWI-09 on 2026-10-19) and one overall day from RED to AMBER (2026-09-01); `docs/evidence/use_limit_status_changes.csv`.
- **Recalibration routine.** `baseline-recalibrate` takes a deposit history CSV (`date, segment, balance[, label]`), re-runs the baseline, re-estimates the band multiplier, re-runs the Kupiec backtest and writes a before / after report that states whether the use limit MAY or MAY NOT be lifted (criterion of D-104 at every horizon, on ACTUAL data only). It never lifts the limit; `baseline-use-limit decide --decision LIFT` records the human decision (`MODEL_USE_DECISION`), and a person then changes the setting. On the synthetic history (`docs/evidence/baseline_recalibration_synthetic/`, labeled SYNTHETIC) the re-estimated multiplier is again 1.25 and Kupiec still rejects at 1, 5 and 20 days: MAY NOT BE LIFTED.
- **Organizational step.** Naming an independent validator and a 252.34(d) reviewer outside both development and funding execution is a step the firm must take (counsel register Q-067). On 2026-12-16 the owner named the roles (D-174): Model Risk Management (second line) validates and Internal Audit (third line) is the independent 252.34(d) reviewer. No people are named and the review scope under 252.34(d)(2) is not yet documented, so FND-01 stays OPEN.
- **Internal finding FND-02 (OPEN, standing).** Reporting-entity scope: see section 12 and Decision D-156.

## 16. Liquidity risk limits (12 CFR 252.34(g)): `liquidity_ews.limits`

Counsel register Q-064, owner option 2, Decision D-157. Limits are a separate control from the early-warning thresholds: senior management establishes them within the board-approved tolerance and reviews compliance at least quarterly (252.34(c)(5), (g)(1)); the thresholds of `config/thresholds.yaml` stay monitoring triggers.

- **File.** `config/limits.yaml`, one entry per 252.34(g)(2) dimension recorded in the register: id, label, dimension, metric and its definition, direction (ceiling or floor), unit, value, owner, approval date, escalation route and citation. Every value, owner, approval date and escalation route ships **blank**: they are entered by users on the workbook Config sheet (`docs/counsel/config_tab_handoff.md`). A blank limit is reported as `PLACEHOLDER: not approved`, never as a pass. A value without an owner and approval date is evaluated and labeled `NOT APPROVED`. Illustrative values for tests and a demonstration are in `docs/counsel/examples/limits_example.yaml` (not limits).
- **Measurement.** Each limit uses an early-warning metric, so the limit and its indicator measure the same thing. Utilization = metric / limit (ceiling) or limit / metric (floor); headroom = limit - metric (ceiling) or metric - limit (floor). Every breach writes a `LIMIT_BREACH` audit record with the escalation route; the `limits` gate of the daily run evaluates the as-of date, and the result is in the report tables (`limits_asof`).
- **Which indicator monitors which limit.**

| Limit | 252.34(g)(2) dimension | Metric | Monitoring indicators |
| --- | --- | --- | --- |
| LIM-01 | (i) instrument type | largest FR 2052a product share of funding (`EWI-15|max_instrument_type_share`) | EWI-15 |
| LIM-02 | (i) single counterparty | largest single-name share by internal `counterparty_id` (`EWI-15|top1_share`) | EWI-15 |
| LIM-03 | (i) counterparty type | largest counterparty-type share (`EWI-15|max_counterparty_type_share`) | EWI-15, EWI-11 |
| LIM-04 | (i) secured and unsecured | secured share of funding (`EWI-15|secured_share`) | EWI-15, EWI-18 |
| LIM-05 | (ii) maturing within 7 days | O.W + O.S within 7 days incl. Open (`EWI-16|m7_usd`) | EWI-16, EWI-17 |
| LIM-06 | (ii) maturing within 30 days | O.W + O.S within 30 days (`EWI-16|m30_usd`) | EWI-16, EWI-17 |
| LIM-07 | (iii) off-balance sheet | undrawn committed facilities O.O.4 + O.O.5 (`EWI-24|undrawn`) | EWI-24 |
| LIM-08 | (iii) other exposures | contingent derivatives collateral (`EWI-23|contingent_collateral_usd`) | EWI-23 |

- **Planned later step (Q-064 option 3).** Monitoring within and across significant legal entities, currencies and business lines (252.34(h)(2)) and the enumerated intraday elements (252.34(h)(3)) need a legal-entity dimension and actual intraday payment and settlement data; EWI-25 stays an intraday proxy and these remain open gaps, not compliant controls.

## 17. Buffer concentration by issuer group, sector, region and currency (12 CFR 252.35(b)(3)(v)): `liquidity_ews.ilst.concentration`

Counsel register Q-058, owner option 3, Decisions D-159, D-160 and D-170.

- **Scope.** Non-exempt buffer assets only. Exempt: cash and Appendix III A-1-Q to A-5-Q, G-1-Q to G-3-Q. CB-1-Q is non-exempt pending counsel's confirmation. The owner kept it so on 2026-12-16 (D-174, issues log ISS-12): no CB-1-Q asset is held on 2026-12-10 or on any date of the synthetic history, and the question reopens if one is acquired.
- **Measure.** For each scenario and dimension: share = discounted value of the group's non-exempt holdings / whole discounted buffer (cash included). Issuer groups come from `issuer_group` (blank: `issuer`).
- **Inputs (D-160).** By default the front-office securities master of the as-of date (`source_codes.front_office_frame`, synthetic issuer data, D-130): each FR 2052a I.A record is traced to its source rows, each source row to its collateral item and each collateral item to a security. A record that stands for several securities is split by the market value of its source rows. A source row with no security keeps its part as `(not linked to the securities master)`, reported `NOT TESTED` with its amount (warning `BUFFER_CONCENTRATION_UNLINKED`). Control: the source rows are rebuilt by re-running the generator (nothing is written to `data/`) and the rebuilt I.A table must have the manifest's hash; otherwise, or for a snapshot with no data folder, every test reads `NOT TESTED: no issuer data` with the reason in `attribute_source`. Override: `config/limits.yaml` `buffer_concentration` `security_attributes_file` (`security_id, issuer, issuer_group, sector, region, currency`) and `holding_link_file` (`record_id, security_id[, as_of_date][, market_value]`), blank as shipped; when either is set the files are used instead of the master.
- **Limits.** BCL-01 issuer group (10%), BCL-02 sector (15%), BCL-03 home region (25%), BCL-04 home currency (25%), BCL-05 each region outside the home market (10%), BCL-06 each currency other than the home currency (10%): the owner's illustrative values of 2026-12-16 (D-165, D-170), set by no rule or standard. The home market is `home_region` / `home_currency` in the same section ("North America", "USD"); a limit's `scope` (`home`, `outside_home`, blank = every group) says which groups it tests.
- **Excess.** Excess = group value - limit x buffer. `treatment: exclude_excess` (default) takes it off the governing buffer, pro rata to the group's holdings and at most once per holding; `flag_only` reports it only. Example: buffer 1,000, issuer group 300, limit 25%: excess 50, buffer 950.
- **Result on 2026-12-10 (shipped configuration).** Tested on the master, 0.0 not linked, nothing excluded, buffer unchanged. Largest share of the discounted buffer per dimension: IDIOSYNCRATIC issuer group Synthetic group I-1 5.27%, sector Corporate 5.27%, region North America 8.83%, currency USD 8.83% (buffer 52,471.4); MARKET_WIDE and COMBINED 4.30%, 4.30%, 7.73%, 7.73% (buffer 49,418.8). With the owner's values (D-165, D-170) every row is `WITHIN LIMIT`; nothing is held outside North America / USD, so BCL-05 and BCL-06 show one row at 0%.
- **Outputs.** `ilst_buffer_concentration` (ILST output and report table, with `attribute_source`), `buffer_before_concentration` and `concentration_excluded` in `ilst_buffer`, findings `BUFFER_CONCENTRATION_NOT_TESTED`, `BUFFER_CONCENTRATION_UNLINKED`, `BUFFER_CONCENTRATION_LIMIT`, `BUFFER_CB1Q_NON_EXEMPT`, validation finding `F-BUFFER-CONC`, the daily-run ILST gate detail.
