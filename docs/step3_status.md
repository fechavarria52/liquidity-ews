# Step 3 status (running log for successors)

Branch `step-3-ratios-forecast`. Base: `main` @ c07256d (step 2). Run everything with `PYTHONPATH=src python -m ...`.

## Done
- WIP checkpoint 429313c (previous worker): drafts of `lcr`, `nsfr`, `stwf`, `common`, `history`, `forecast/*`,
  `supplementary_rules.csv`, `config/assumptions/`, `config/forecast.yaml`, CLI `ratios|forecast|backtest`.
- Smoke check of the drafts (this worker): all 250 dates of ratios run in ~55 s on 4 cores, 0 unexplained records;
  BAU LCR mean 115.5% (min 106.7%), BAU NSFR mean 111.8%; stress LCR min 99.0%, NSFR 102.2% on the as-of date.

## In progress
- Review of every draft against the rule text, hand-built tests per engine.

## Known issues / to check
- (none recorded yet)
