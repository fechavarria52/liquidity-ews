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

## After (all fifteen changes and the parameter move, commit range a6f5029 to 5db5474)

Produced the same way, after the last change (`ratios --all`, `ratios --date 2026-12-10`,
`ilst --date 2026-12-10`).

| Figure | As-of before | As-of after | BAU mean before | BAU mean after | Changed by |
|---|---|---|---|---|---|
| LCR | 1.0059 | 1.0059 | 1.1552 | 1.1552 | none |
| HQLA | 57,183.9 | 57,183.9 | 74,045.2 | 74,045.2 | none |
| Net outflows (TNCO) | 56,849.9 | 56,849.9 | 64,144.7 | 64,144.7 | none |
| LCR maturity mismatch add-on | 0.0 | 0.0 | 137.0 | 137.0 | none |
| NSFR | 1.0219 | 1.0219 | 1.1177 | 1.1177 | none |
| ASF | 168,079.5 | 168,079.5 | 176,221.9 | 176,221.9 | none |
| RSF | 164,479.2 | 164,479.2 | 157,661.7 | 157,661.7 | none |
| wSTWF (point-in-time) | 61,389.4 | 62,633.3 | 67,514.3 | 70,141.9 | Q-011 (D-153) |
| Average wSTWF estimate | 67,998.7 | 70,651.6 | 68,299.1 | 70,801.5 | Q-011 (D-153) |

The LCR, HQLA, TNCO, outflows, inflows, add-on, NSFR, ASF and RSF columns of the ratio
time series are identical on all 250 dates before and after (checked column by column).
The configured average wSTWF ($60bn, `config/firm.yaml`) still sets the category and the
85% OAP / RSF adjustment, so the higher wSTWF estimate does not move the LCR or NSFR (D-59).

ILST, as-of 2026-12-10, after:

| Scenario | Survival PRE (days) | Survival POST | Need measure | Need | Buffer (governing) | Buffer discounted value | Buffer monetisable in 30 days | Surplus | Status |
|---|---|---|---|---|---|---|---|---|---|
| COMBINED (binding) | 42 | >365 | peak | 44,948.5 | 48,943.5 | 49,418.8 | 48,943.5 | 3,995.0 | SURPLUS |
| IDIOSYNCRATIC | 98 | >365 | peak | 33,653.6 | 52,471.4 | 52,471.4 | 52,471.4 | 18,817.8 | SURPLUS |
| MARKET_WIDE | >365 | >365 | peak | 18,439.1 | 48,943.5 | 49,418.8 | 48,943.5 | 30,504.4 | SURPLUS |

Reconciliation after: 250 dates pass, 0 fail, 2,327,840 checks, max variance $0.000057.

## Attribution by change

| Change | Effect on the headline figures |
|---|---|
| Q-055 (D-140) need measured at the peak | none: the peak need equals the day-30 need in every scenario (peak on day 30) |
| Q-057 (D-141) governing buffer = lower of discounted and 30-day monetisable | COMBINED and MARKET_WIDE buffer 49,418.8 to 48,943.5 (-475.3); COMBINED surplus 4,470.3 to 3,995.0; MARKET_WIDE surplus 30,979.7 to 30,504.4; IDIOSYNCRATIC unchanged |
| Q-061 (D-142) buffer shortfall as BREACH, no downgrade by override | none on the figures (no shortfall) |
| Q-062 (D-143) actual versus projected breach types | none on the figures |
| Q-014 (D-144) reserve requirement not deducted twice | none (requirement is 0.0) |
| Q-020 (D-145) routed excess scope and brokered rate | none (no routed excess on any date) |
| Q-022 (D-146) coverage-gap fallbacks, free credits beyond 30 days | none on any date (no such records) |
| Q-035 (D-147) OAP / RSF transitions | none (no transition configured) |
| Q-007 (D-148) S.B.6 amount field, unroutable fallback | none on any date |
| Q-038 (D-149) aged-fail receivables | none on any date (no failed O.S.8 receivables) |
| Q-039 (D-150) Open brokered retail at 0% | none on any date (no Open retail O.D.8) |
| Q-047 (D-151) Open fund shares at 85% | none on any date (no E-5 to E-10) |
| Q-052 (D-152) margin asset factors from the CSV | none (behaviour unchanged) |
| Q-011 (D-153) 180 - 270 Days in column C | wSTWF +1,243.9 on 2026-12-10 (3 records); BAU mean +2,627.7; max +4,019.1 on one date; EWI-14 AMBER more often |
| Q-013 (D-154) non-HQLA dollar rolls in item 4 | none (no such records) |
| Step 2 parameter move | none: time series identical on all 250 dates |

