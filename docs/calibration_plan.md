# Calibration plan for the illustrative settings

Plain-English summary: many settings in this repository are illustrative. They were chosen to
make the engine run on synthetic data, not calibrated to a bank's own experience or approved
by the bodies the rule names. On 2026-12-16 the owner decided to keep them as they are, labeled
illustrative, and to write this plan instead of re-tuning them on synthetic data (decision 6a in
`docs/counsel/open_list_decisions_2026-12-16.md`, Decision D-174). For each group of settings the
plan says what data is needed, how the calibration would be done, who approves it and what
evidence closes the open item. Nothing in this note changes a setting.

Regulatory basis: the approval bodies follow counsel register Q-068 (the board approves the
liquidity risk tolerance at least annually, 252.34(a)(1)(i); senior management sets the
liquidity risk limits under 252.34(g) and reviews compliance at least quarterly, 252.34(c)(5);
the risk committee approves the contingency funding plan (CFP, the plan for funding the bank in
a liquidity stress), including its early-warning indicators, at least annually, 252.34(b) and
(f)(2)(iii)). ILST parameters need CRO approval and independent review under 252.35(a)(7)(ii)
and 252.34(d), as recorded in `docs/methodology.md` (D-80). Model validation follows SR 26-2 as
recorded in spec 04 A.4.1. No other source is cited here.

How it fits: the open items this plan serves are ISS-02 (ILST parameters), ISS-04 with IC-01
and IC-02 (deposit baseline bands), ISS-08 (synthetic data) and ISS-09 (EWS thresholds) in
`docs/findings_and_limitations.md`. Roles: Model Risk Management (second line) validates the models and
Internal Audit (third line) is the independent 252.34(d) reviewer (owner decision 3a, D-174).
No people are named. Everything below waits for firm data: on synthetic data a calibration
would only describe the generator (ISS-08).

## Common rules for every group

- **One change, one record.** Each new value gets a decision in `docs/decisions.md`, an
  `ASSUMPTION_CHANGE` record in the audit log and a new version of its configuration file, so
  the hash in every output changes with it.
- **Estimation data and test data stay apart.** Where a value is fitted to history, it is fitted
  on an earlier window and checked on a later one that the fit never saw, as the held-out mode of
  `baseline-recalibrate` does (D-173).
- **Labels come off last.** The "ILLUSTRATIVE" label on a group comes off only after the approval
  named below is recorded, never on the strength of a test alone.
- **Annual, and when conditions change.** Each group is reviewed at least once a year and again
  after a material change in the balance sheet, the funding mix or the market (counsel register
  Q-068: "annual, plus event-driven").

## 1. Early-warning thresholds (`config/thresholds.yaml`, ISS-09)

What is illustrative: every threshold is a catalog placeholder. Twelve changes in D-103 moved
some of them to just outside the synthetic business-as-usual range, so that the synthetic firm
was not AMBER or RED on most normal days. Those twelve fitted changes are:

| # | Indicator and rule ids | Fitted change (D-103) |
|---|---|---|
| 1 | EWI-01 (EWI-01.A1) | LCR amber 115% to 110%, equal to the internal target in `config/forecast.yaml` |
| 2 | EWI-02 (EWI-02.R2, EWI-02.A3) | LCR robust z-score -2 / -3 to -3 / -4 |
| 3 | EWI-05 (EWI-05.A1, EWI-05.A2) | HQLA surplus target 15% to 10% of total net cash outflows |
| 4 | EWI-14 (EWI-14.A1) | wSTWF amber 85% to 95% of the next category threshold (kept at 95% by D-163) |
| 5 | EWI-15 (EWI-15.R1, EWI-15.A1) | Funding HHI (a concentration index, the sum of squared shares) 0.20 / 0.25 to 0.245 / 0.27 |
| 6 | EWI-16 (EWI-16.R1, EWI-16.A1) | Wholesale funding maturing within 30 days 25% / 35% to 35% / 40% |
| 7 | EWI-18 (EWI-18.R1, EWI-18.A1) | Short-term secured funding against non-HQLA 20% / 30% to 48% / 55% |
| 8 | EWI-18 (EWI-18.R2) | Rollover failure 15% to 30% red, 15% kept as amber |
| 9 | EWI-20 (EWI-20.A1) | ILST survival amber 90 to 50 days |
| 10 | EWI-21 (`peak_doubling_min_ratio`) | Doubling rule counts only above 1% of HQLA |
| 11 | EWI-23 (EWI-23.R3, `disputes_materiality_ratio`) | Rising disputes count only above 0.1% of HQLA; VM amount USD 1bn to 500mn |
| 12 | EWI-25 (EWI-25.R2, EWI-25.A2) | Trapped legal-entity liquidity 20% / 30% to 30% / 40% |

`config/thresholds.yaml` marks each of these rules TUNED. It also marks EWI-18.A2 (non-HQLA share
up 15 points in 5 days, from 5 points) TUNED, which D-103 does not name; the calibration should
treat it as fitted too, and the decision for the calibration should settle the record.

- **Data needed.** The board-approved liquidity risk tolerance, including the LCR 110% and NSFR
  105% internal targets of `config/forecast.yaml`; at least one year of the firm's own daily
  indicator values; the firm's stress-test results (ILST, section 2); the firm's record of past
  stress events, if any.
- **Method.** First classify each threshold as a tolerance metric, a limit or a CFP
  early-warning indicator (counsel register Q-068). Then tie each one to the tolerance and the
  stress-test results: a threshold should fire early enough to leave time for the CFP actions it
  triggers, not merely sit outside normal noise. Check each set of values on history it was not
  fitted to: count how often each rule would have fired in normal times and how early it would
  have fired before each stress.
- **Who approves.** By class (Q-068): tolerance metrics by the board, at least annually; limits
  by senior management, compliance reviewed at least quarterly; CFP early-warning indicators by
  the risk committee with the CFP, at least annually. Model Risk Management reviews the method;
  Internal Audit reviews the process under 252.34(d).
- **Evidence that closes it.** A threshold register with class, value, rationale and approver
  for every rule; the approval minutes; the out-of-sample firing counts; a new version of
  `config/thresholds.yaml` with the TUNED notes replaced by the calibration reference. ISS-09
  closes when every rule is covered.

## 2. ILST scenario parameters (`config/ilst/`, ISS-02)

What is illustrative: shock parameters, haircuts, daily caps, settlement lags,
management-action capacities, survival targets and thresholds in the three scenario files
(IDIOSYNCRATIC, MARKET_WIDE, COMBINED), `actions.yaml` and `settings.yaml` (methodology note
at the top of the ILST section). The asset-class `concentration_limit` of 0.25 in
`settings.yaml` is illustrative too (D-159). Each file says "DRAFT - illustrative".

- **Data needed.** The firm's deposit and wholesale funding outflow history by segment,
  including any stressed periods; collateral price and haircut history for the classes held;
  operational evidence of how fast each asset can be sold or pledged (settlement lags, daily
  capacity); the CFP's management actions with their tested capacity and timing.
- **Method.** Set each shock from observed stressed outflows where the firm has them, and from
  documented expert judgment where it has none, stating which. Check the combined effect with the
  reverse stress test (how much stronger the shocks must be before the survival target fails) and
  the sensitivities already in the validation report. Since no stress outflows are observed
  (MI-07 limitation), outcome testing is replaced by documented judgment and challenge.
- **Who approves.** The CRO, with independent review under 252.35(a)(7)(ii) and 252.34(d)
  (D-80); management actions by the CFP owner with the CFP. Model Risk Management validates MI-07
  and MI-08; Internal Audit reviews.
- **Evidence that closes it.** A parameter document with a source or a judgment rationale for
  each value; the reverse-stress and sensitivity results on the new values; the CRO approval and
  the independent review report; new versions of the `config/ilst/` files with the
  `illustrative` flag set to false. ISS-02 closes on these.

## 3. Deposit baseline bands (`config/forecast.yaml` `baseline`, ISS-04, IC-01, IC-02)

What is illustrative: the band quantiles (5% and 95%), the residual window (250 business days),
the EWMA weight and the band multiplier 1.25 of the interim control IC-01, all chosen on
synthetic data. The held-out test of 2026-12-16 failed (D-173): the multiplier estimated on the
first 150 days is 1.65 and the held-out Kupiec test (a check that the share of misses matches
the band's design) rejects. The use limit IC-02 stays in force.

- **Data needed.** The firm's actual daily deposit balances by segment, at least the 250
  business days of the residual window plus a held-out window; the dates of any stress episodes,
  so that calm and stressed periods can be scored apart.
- **Method.** Run `baseline-recalibrate --holdout` (D-173) on the actual data: estimate the band
  on the earlier window, score the later window only, by the D-104 test (coverage within the
  escalation bounds and Kupiec p at or above `backtest.kupiec_p` at every horizon). Report the
  per-segment counts and the power table, because about 100 held-out days give about 5 expected
  misses per segment at one day, too few for a strong test. Any choice between multipliers is
  made on the estimation window only.
- **Who approves.** Model Risk Management validates MI-06 and the result. Changing the live
  bands and lifting the IC-02 use limit are separate human decisions, logged as
  `ASSUMPTION_CHANGE` and `MODEL_USE_DECISION` records (D-158).
- **Evidence that closes it.** A held-out report on actual data that says MAY BE LIFTED; the
  validation sign-off; the logged human decisions. ISS-04, IC-01 and IC-02 close only on these.

## 4. Limit values (`config/limits.yaml`)

What is illustrative: the 252.34(g) limits LIM-01 to LIM-08 and the buffer concentration
limits BCL-01 to BCL-06 carry the owner's values of 2026-12-16 (D-165, D-170). The owner chose
them on synthetic data; no rule or standard sets them (12 CFR 252.35(b)(3)(v) requires no
significant concentrations and sets no number, register Q-058).

- **Data needed.** The board-approved liquidity risk tolerance; the firm's funding and buffer
  composition over time (the daily limit usage the engine already reports); the stress-test
  results of section 2, to see which concentrations would hurt under stress; for BCL-01 to
  BCL-06, the firm's own securities master with issuers, sectors, regions and currencies.
- **Method.** Set each limit so that it is consistent with the risk tolerance (252.34(g)(1), as
  recorded in register Q-068) and leaves headroom above normal usage; test each value on
  history (how often usage would have come close) and under the ILST scenarios.
- **Who approves.** Senior management sets the limits and reviews compliance at least quarterly
  (252.34(c)(5)); buffer composition is approved under 252.34(c)(6)(iv) (D-159). Internal Audit
  reviews the process.
- **Evidence that closes it.** A limit register with rationale, usage history and stress
  results for each limit; the senior-management approval; a new version of
  `config/limits.yaml` with each owner and approval date filled from that approval.

## What this plan does not do

It sets no value and re-tunes nothing. It does not decide the classification of any threshold;
that is the firm's choice (counsel register Q-068, confidence Medium). It names no person.
