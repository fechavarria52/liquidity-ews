# Counsel changes: headline figures before and after

Plain-English summary: this file records the engine's headline figures before any
counsel change was made (the baseline), so that the effect of each change can be seen.
All data is synthetic. Amounts are USD millions.

How the figures were produced (branch `counsel-changes`, base commit b6626aa):

- As-of 2026-12-10: `PYTHONPATH=src python -m liquidity_ews ratios --date 2026-12-10`.
- BAU mean: `PYTHONPATH=src python -m liquidity_ews ratios --all`, then the mean over the
  225 business-as-usual dates 2025-12-12 to 2026-11-03 (the dates before the synthetic
  stress window, as split by `history.series_summary`).
- ILST: `PYTHONPATH=src python -m liquidity_ews ilst --date 2026-12-10`, COMBINED scenario
  (the binding scenario), from `ilst_headline.csv` and `ilst_buffer.csv`.

## Baseline (before any change)

| Figure | As-of 2026-12-10 | BAU mean |
|---|---|---|
| LCR | 1.0059 | 1.1552 |
| HQLA | 57,183.9 | 74,045.2 |
| Net outflows (total net cash outflows, TNCO) | 56,849.9 | 64,144.7 |
| LCR maturity mismatch add-on | 0.0 | 137.0 |
| NSFR | 1.0219 | 1.1177 |
| ASF | 168,079.5 | 176,221.9 |
| RSF | 164,479.2 | 157,661.7 |
| wSTWF (point-in-time) | 61,389.4 | 67,514.3 |
| Average wSTWF estimate | 67,998.7 | 68,299.1 |

ILST, as-of 2026-12-10:

| Scenario | Survival PRE (days) | Survival POST | Need measure | Need | Buffer | Buffer monetisable in 30 days | Surplus | Status |
|---|---|---|---|---|---|---|---|---|
| COMBINED (binding) | 42 | >365 | day30 | 44,948.5 | 49,418.8 | 48,943.5 | 4,470.3 | SURPLUS |
| IDIOSYNCRATIC | 98 | >365 | day30 | 33,653.6 | 52,471.4 | 52,471.4 | 18,817.8 | SURPLUS |
| MARKET_WIDE | >365 | >365 | day30 | 18,439.1 | 49,418.8 | 48,943.5 | 30,979.7 | SURPLUS |

Reconciliation at baseline: 250 dates pass, 0 fail, max variance $0.000057.

## After

To be completed at the end of the work.
