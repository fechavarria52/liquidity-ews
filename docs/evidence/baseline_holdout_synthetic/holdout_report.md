# Deposit-baseline held-out backtest (SYNTHETIC)

**SYNTHETIC DATA: this output tests the method on the generator's history; it is not evidence about the model.**

History: 250 dates, 33 segments. Estimation window: 2025-12-12 to 2026-07-17 (150 business days). Held-out window: 2026-07-20 to 2026-12-10 (100 business days); stress start 2026-11-04.

Band multiplier estimated on the estimation window: 1.65 (configured today: 1.25, unchanged). Bands frozen at 2026-07-17.

## Conclusion

MAY NOT BE LIFTED: the band estimated on the estimation window FAILS the backtest criterion on the held-out window at horizon(s) 1, 20, 30 business days (history is SYNTHETIC).

This routine never changes the bands in config/forecast.yaml and never lifts the use limit (Decisions D-158, D-173).

## Band parameters used in the held-out window

| horizon | segments | median_lower_offset | median_upper_offset | residuals_per_band | band_inflation |
| --- | --- | --- | --- | --- | --- |
| 1.0000 | 33.0000 | -0.0220 | 0.0176 | 90.0000 | 1.6500 |
| 5.0000 | 33.0000 | -0.0242 | 0.0273 | 86.0000 | 1.6500 |
| 20.0000 | 33.0000 | -0.0617 | 0.0622 | 71.0000 | 1.6500 |
| 30.0000 | 33.0000 | -0.0770 | 0.0843 | 61.0000 | 1.6500 |

## Held-out backtest

| sample | horizon | n_banded | n_origin_dates | expected_misses | exceed_below_lower | coverage | kupiec_lr | kupiec_pvalue | passes | segments_kupiec_ok | segments_tested |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| held-out (whole window) | 1 | 3267 | 99 | 163.3500 | 77 | 0.9654 | 59.2586 | 1.38e-14 | False | 18 | 33 |
| held-out (whole window) | 5 | 3135 | 95 | 156.7500 | 170 | 0.9404 | 1.1488 | 0.2838 | True | 25 | 33 |
| held-out (whole window) | 20 | 2640 | 80 | 132.0000 | 354 | 0.8648 | 274.6961 | 1.08e-61 | False | 11 | 33 |
| held-out (whole window) | 30 | 2310 | 70 | 115.5000 | 246 | 0.8931 | 118.9010 | 1.10e-27 | False | 16 | 33 |
| held-out calm part (target before stress start) | 1 | 2442 | 74 | 122.1000 | 15 | 0.9803 | 156.1663 | 7.79e-36 | False | 14 | 33 |
| held-out calm part (target before stress start) | 5 | 2310 | 70 | 115.5000 | 11 | 0.9879 | 162.1688 | 3.80e-37 | False | 11 | 33 |
| held-out calm part (target before stress start) | 20 | 1815 | 55 | 90.7500 | 20 | 0.9873 | 83.8691 | 5.29e-20 | False | 14 | 33 |
| held-out calm part (target before stress start) | 30 | 1485 | 45 | 74.2500 | 18 | 0.9872 | 63.6992 | 1.45e-15 | False | 13 | 33 |
| held-out stress part (target on or after stress start) | 1 | 825 | 25 | 41.2500 | 62 | 0.9212 | 9.5822 | 0.0020 | False | 29 | 33 |
| held-out stress part (target on or after stress start) | 5 | 825 | 25 | 41.2500 | 159 | 0.8073 | 212.2123 | 4.52e-48 | False | 16 | 33 |
| held-out stress part (target on or after stress start) | 20 | 825 | 25 | 41.2500 | 334 | 0.5952 | 937.8869 | 5.70e-206 | False | 8 | 33 |
| held-out stress part (target on or after stress start) | 30 | 825 | 25 | 41.2500 | 228 | 0.7236 | 454.6462 | 7.03e-101 | False | 12 | 33 |

Criterion: coverage in [0.80, 0.98] and Kupiec p >= 0.05 at every horizon (Decision D-104).

## How much the test can see

| horizon | observations_per_segment | expected_misses | accepted_misses_from | accepted_misses_to | power_if_true_rate_2_5pct | power_if_true_rate_10pct |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0000 | 99.0000 | 4.9500 | 2.0000 | 9.0000 | 0.2888 | 0.5359 |
| 5.0000 | 95.0000 | 4.7500 | 2.0000 | 9.0000 | 0.3102 | 0.4821 |
| 20.0000 | 80.0000 | 4.0000 | 1.0000 | 8.0000 | 0.1321 | 0.4075 |
| 30.0000 | 70.0000 | 3.5000 | 1.0000 | 7.0000 | 0.1703 | 0.4018 |

## Diagnostic only: the same frozen bands with other multipliers (never used to choose)

| band_inflation | sample | horizon | coverage | exceed_rate | kupiec_pvalue | passes |
| --- | --- | --- | --- | --- | --- | --- |
| 1.0000 | held-out (whole window) | 1 | 0.8528 | 0.0940 | 4.78e-25 | False |
| 1.0000 | held-out (whole window) | 5 | 0.7965 | 0.1522 | 2.26e-101 | False |
| 1.0000 | held-out (whole window) | 20 | 0.7523 | 0.1992 | 3.62e-161 | False |
| 1.0000 | held-out (whole window) | 30 | 0.7481 | 0.1892 | 6.91e-126 | False |
| 1.0000 | held-out calm part (target before stress start) | 1 | 0.8812 | 0.0577 | 0.0864 | True |
| 1.0000 | held-out calm part (target before stress start) | 5 | 0.8844 | 0.0511 | 0.8120 | True |
| 1.0000 | held-out calm part (target before stress start) | 20 | 0.8860 | 0.0496 | 0.9355 | True |
| 1.0000 | held-out calm part (target before stress start) | 30 | 0.8653 | 0.0397 | 0.0600 | True |
| 1.0000 | held-out stress part (target on or after stress start) | 1 | 0.7685 | 0.2012 | 9.03e-53 | False |
| 1.0000 | held-out stress part (target on or after stress start) | 5 | 0.5503 | 0.4352 | 1.84e-234 | False |
| 1.0000 | held-out stress part (target on or after stress start) | 20 | 0.4582 | 0.5285 | 0.0000 | False |
| 1.0000 | held-out stress part (target on or after stress start) | 30 | 0.5370 | 0.4582 | 5.19e-257 | False |
| 1.2500 | held-out (whole window) | 1 | 0.9232 | 0.0496 | 0.9136 | True |
| 1.2500 | held-out (whole window) | 5 | 0.8756 | 0.0998 | 7.67e-30 | False |
| 1.2500 | held-out (whole window) | 20 | 0.8076 | 0.1727 | 1.73e-116 | False |
| 1.2500 | held-out (whole window) | 30 | 0.8286 | 0.1459 | 1.28e-67 | False |
| 1.2500 | held-out calm part (target before stress start) | 1 | 0.9419 | 0.0258 | 1.68e-09 | False |
| 1.2500 | held-out calm part (target before stress start) | 5 | 0.9459 | 0.0225 | 1.29e-11 | False |
| 1.2500 | held-out calm part (target before stress start) | 20 | 0.9433 | 0.0287 | 6.12e-06 | False |
| 1.2500 | held-out calm part (target before stress start) | 30 | 0.9407 | 0.0209 | 6.57e-09 | False |
| 1.2500 | held-out stress part (target on or after stress start) | 1 | 0.8679 | 0.1200 | 3.09e-15 | False |
| 1.2500 | held-out stress part (target on or after stress start) | 5 | 0.6788 | 0.3164 | 9.82e-131 | False |
| 1.2500 | held-out stress part (target on or after stress start) | 20 | 0.5091 | 0.4897 | 4.17e-289 | False |
| 1.2500 | held-out stress part (target on or after stress start) | 30 | 0.6267 | 0.3709 | 1.11e-175 | False |
