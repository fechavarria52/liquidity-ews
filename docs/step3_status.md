# Step 3 status (running log for successors)

Branch `step-3-ratios-forecast`. Base: `main` @ c07256d (step 2). Run everything with `PYTHONPATH=src python -m ...`.

## Done
- WIP checkpoint 429313c (previous worker): drafts of `lcr`, `nsfr`, `stwf`, `common`, `history`, `forecast/*`,
  `supplementary_rules.csv`, `config/assumptions/`, `config/forecast.yaml`, CLI `ratios|forecast|backtest`.
- Smoke check of the drafts (this worker): all 250 dates of ratios run in ~55 s on 4 cores, 0 unexplained records;
  BAU LCR mean 115.5% (min 106.7%), BAU NSFR mean 111.8%; stress LCR min 99.0%, NSFR 102.2% on the as-of date.

- LCR: `tests/test_lcr.py` (29 hand-built tests: caps, unwind/adjusted excess, reserve requirement, inflow cap, add-on
  incl. mid-window peak and re-used collateral, all OAP categories, under-collateralised secured funding/lending/operational
  deposits, property tests). Fixes to the draft: §249.31(a)(3) later-of maturity now drops records whose onward pledge is
  beyond day 30 (was silently kept on the lending's own day) and ignores the bracketed origin cite of unsecured-excess lines;
  open collateralised operational deposits (O.D.4/O.D.7 under App VI (j)(1) rows) no longer get day 1 in the add-on
  (§249.31(a)(4) carve-out, D-46).

- NSFR: `tests/test_nsfr.py` (23 tests: ASF/RSF factor buckets, encumbered securities and loans by encumbrance term,
  segregation switch, §249.107 derivatives incl. excess VM, DFC/IM top-up, liability position, agent-cleared switch,
  RSF adjustment by category, S.B.5/S.B.6 routing, interest switch, §249.109 deduction). No engine bug found.
- wSTWF + coverage: `tests/test_stwf_coverage.py` (weights = §217.406 Table 1, bucket columns, hand-built items, rolling
  average proxy, supplementary rules documented, zero unexplained records / no unresolved overlaps / no INFO-vs-scored
  conflicts on a BAU and a stress date of the generated test history).

## In progress
- Review of every draft against the rule text, hand-built tests per engine.

## Known issues / to check
- (none recorded yet)
