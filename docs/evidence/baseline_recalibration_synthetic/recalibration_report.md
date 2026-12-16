# Deposit-baseline recalibration report (SYNTHETIC)

**SYNTHETIC DATA: this output proves that the routine works; it is not evidence about the model.**

History: 250 dates (2025-12-12 to 2026-12-10), 33 segments, label SYNTHETIC. Evaluation sample: pre-stress (stress window from 2026-11-04 left out).

Band multiplier: before 1.25 (config/forecast.yaml), after 1.25 (re-estimated on this history).

## Conclusion

MAY NOT BE LIFTED: the recalibrated baseline fails the backtest criterion at horizon(s) 1, 5, 20 business days (history is SYNTHETIC).

The routine never lifts the use limit and never changes a configuration file (Decision D-158).

## Criterion before (current parameters)

| horizon | n_banded | coverage | exceed_rate | kupiec_pvalue | passes |
| --- | --- | --- | --- | --- | --- |
| 1 | 4752 | 0.9444 | 0.0290 | 7.45e-13 | False |
| 5 | 4488 | 0.9311 | 0.0354 | 2.41e-06 | False |
| 20 | 3498 | 0.9151 | 0.0400 | 0.0051 | False |
| 30 | 2838 | 0.9098 | 0.0504 | 0.9246 | True |

## Criterion after (re-estimated multiplier)

| horizon | n_banded | coverage | exceed_rate | kupiec_pvalue | passes |
| --- | --- | --- | --- | --- | --- |
| 1 | 4752 | 0.9444 | 0.0290 | 7.45e-13 | False |
| 5 | 4488 | 0.9311 | 0.0354 | 2.41e-06 | False |
| 20 | 3498 | 0.9151 | 0.0400 | 0.0051 | False |
| 30 | 2838 | 0.9098 | 0.0504 | 0.9246 | True |

Criterion: coverage in [0.80, 0.98] and Kupiec p >= 0.05 at every horizon (Decision D-104), on ACTUAL data.
