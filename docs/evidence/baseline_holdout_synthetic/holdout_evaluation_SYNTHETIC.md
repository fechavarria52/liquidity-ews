# Deposit-baseline bands: held-out backtest, evaluation (SYNTHETIC)

**SYNTHETIC DATA. Every number below comes from the generator's history, not from a bank's
deposits. It tests the method; it is not evidence about the model, and it cannot close the
finding.**

Plain-English summary: on 2026-12-16 the owner asked for the deposit baseline bands to be
recalibrated "the sound way" (decision 6b, `docs/counsel/open_list_decisions_2026-12-16.md`):
estimate the bands on the earlier part of the history and run the Kupiec backtest only on the
later part, held out. This note reads the result. The tables are in the files beside it
(`holdout_report.md` and the `holdout_*.csv` files), written by
`baseline-recalibrate --from-snapshots --holdout` (Decision D-173) on a scratch copy of the
stored snapshots. Nothing in `config/` was changed and the use limit was not touched.

## What was run

- History: 250 business days, 2025-12-12 to 2026-12-10, 33 deposit segments.
- Estimation window: the first 150 business days, 2025-12-12 to 2026-07-17.
- Held-out window: the last 100 business days, 2026-07-20 to 2026-12-10. It contains the
  synthetic stress episode, which starts on 2026-11-04 (manifest), so results are shown for the
  whole held-out window, for its calm part (target date before 2026-11-04) and for its stress
  part.
- Calibration: the band multiplier was chosen on the estimation window alone, with the rule
  already in use (Decision D-104: the smallest multiplier on a 0.05 grid whose coverage reaches
  90% at every horizon). The residual pools behind the bands were frozen on 2026-07-17, so every
  band in the held-out window uses only forecast errors realized in the estimation window. The
  point forecasts still move with the balances known at each forecast date, as in production.
- Pass test: the one already used (Decision D-104): coverage between 80% and 98% and a Kupiec
  p-value of at least 0.05, at every horizon (1, 5, 20 and 30 business days).

## Parameters estimated on the estimation window

- Band multiplier: **1.65** (the configured value today is 1.25 and stays 1.25). The choice is
  driven by the 30-day horizon, which in the estimation window has only 11 forecast dates (363
  forecasts over 33 segments); at 1.65 the 1-day coverage in the estimation window is already
  98.5%.
- Band offsets used in the held-out window (median over segments, in log terms): 1 day -2.2% /
  +1.8%; 5 days -2.4% / +2.7%; 20 days -6.2% / +6.2%; 30 days -7.7% / +8.4%.

## Result on the held-out window

| Sample | Horizon (days) | Forecasts | Forecast dates | Expected misses (5%) | Actual misses | Coverage | Kupiec p-value | Pass |
|---|---|---|---|---|---|---|---|---|
| Whole held-out window | 1 | 3,267 | 99 | 163.4 | 77 | 96.5% | 1.4e-14 | FAIL |
| Whole held-out window | 5 | 3,135 | 95 | 156.8 | 170 | 94.0% | 0.28 | pass |
| Whole held-out window | 20 | 2,640 | 80 | 132.0 | 354 | 86.5% | 1.1e-61 | FAIL |
| Whole held-out window | 30 | 2,310 | 70 | 115.5 | 246 | 89.3% | 1.1e-27 | FAIL |
| Calm part | 1 | 2,442 | 74 | 122.1 | 15 | 98.0% | 7.8e-36 | FAIL |
| Calm part | 5 | 2,310 | 70 | 115.5 | 11 | 98.8% | 3.8e-37 | FAIL |
| Calm part | 20 | 1,815 | 55 | 90.8 | 20 | 98.7% | 5.3e-20 | FAIL |
| Calm part | 30 | 1,485 | 45 | 74.3 | 18 | 98.7% | 1.4e-15 | FAIL |
| Stress part | 1 | 825 | 25 | 41.3 | 62 | 92.1% | 0.002 | FAIL |
| Stress part | 5 | 825 | 25 | 41.3 | 159 | 80.7% | 4.5e-48 | FAIL |
| Stress part | 20 | 825 | 25 | 41.3 | 334 | 59.5% | 5.7e-206 | FAIL |
| Stress part | 30 | 825 | 25 | 41.3 | 228 | 72.4% | 7.0e-101 | FAIL |

**The held-out backtest fails.** The band estimated on the estimation window fails the
criterion on the whole held-out window at 1, 20 and 30 days. In the calm part it fails at every
horizon with far too few misses (15 against 122 expected at 1 day): the band is too wide. In the
stress part it fails at every horizon with far too many misses: no band calibrated on calm data
is expected to hold through the synthetic run-off, and an early-warning band that is breached in
a stress episode is doing its job. The whole-window pass at 5 days is the two errors cancelling
out, not a sign of good calibration.

## Is the held-out sample big enough for the test to mean anything?

- Per segment there is about one forecast per held-out date: 99 at 1 day, 70 at 30 days. With
  100 observations and a 5% band, about 5 misses are expected, and the Kupiec test at the 5%
  level accepts anything from 2 to 9 misses. If the true miss rate were 2.5% (band too wide), the
  test would reject only 28% of the time; if it were 10% (band too narrow), 55% of the time
  (`holdout_power.csv`). On one segment, 100 days is too few to tell a good band from a
  moderately wrong one.
- The pooled test (all 33 segments together, about 3,300 forecasts at 1 day) looks powerful,
  but the segments move together on the same days and the multi-day forecasts overlap, so the
  observations are not independent. The pooled p-values therefore overstate the evidence; they
  should be read as indicative (as `forecast/backtest.py` already says for horizons beyond one
  day).
- The calm-part failure is large enough to survive that caveat (15 misses where about 122 are
  expected), and it matches the existing in-sample finding: too few misses after the 1.25
  multiplier of interim control IC-01. The per-segment view says the same: at 1 day only 14 of 33
  segments pass Kupiec in the calm part.
- The held-out window includes the synthetic stress episode from 2026-11-04 (25 of the 100
  days). It dominates the misses at 5 to 30 days. Only the calm part says anything about calm
  calibration, and it has 45 to 74 forecast dates per segment.

## Diagnostic only (not used for any choice)

The same frozen bands were also scored with the multiplier 1.00 (the empirical 5% / 95%
quantiles of Decision D-76, no widening) and 1.25 (configured today). With 1.00 the calm part
passes at every horizon (coverage 86.5% to 88.6%, Kupiec p 0.09, 0.81, 0.94 and 0.06); with 1.25 it
fails at every horizon (too few misses). Both fail the whole window and the stress part. This
points at the multiplier rule, not the quantiles, as the source of "too few misses": choosing the
smallest multiplier that reaches 90% coverage at every horizon is driven by the thinnest horizon
and widens the short horizons too much. This reading uses the held-out data, so it must not be
used to set a parameter; it says what to test next on a fresh sample.

## Recommended parameters and what this supports

- The method's estimate on the estimation window (multiplier 1.65 with the 5% / 95% empirical
  quantiles) fails the held-out test and is **not recommended**.
- No change to the bands the engine uses (`config/forecast.yaml` `baseline.band_inflation`
  stays 1.25) and no change to the use limit (`config/thresholds.yaml`
  `settings.baseline_use_limit` stays enabled, cap AMBER). Changing the live bands and lifting
  the amber cap are separate human decisions.
- Candidate for the next test, on actual deposit data with its own held-out period: the
  multiplier 1.00, or a multiplier chosen per horizon, with the calm and stress parts scored
  apart.
- **The result does not support closing the finding** (issue ISS-04, interim controls IC-01 and
  IC-02, use limit of Decision D-158): the backtest fails, and the data are synthetic, while the
  exit criterion of IC-01 is empirical backtesting against actual deposit outflow data. The
  routine's conclusion is MAY NOT BE LIFTED.

Reproduce (on a scratch copy of the data folder, never `data/`):

    PYTHONPATH=src python -m liquidity_ews baseline-recalibrate --from-snapshots --holdout \
        --data /tmp/scratch --audit-dir /tmp/scratch/audit --out-dir /tmp/scratch/holdout
