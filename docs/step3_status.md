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

- Ladder rewritten (`forecast/ladder.py`): horizon 1..365 days (default 90), `contractual` and `behavioural_adjustment`
  components kept separate and labelled in `ladder_detail` (adjustment types demand_reversal / open_runoff / rollover /
  commitment_draw), per-day columns for both, summary points O/N, 7d, 30d, 90d, 180d, 365d, currency view,
  reconciliation to table totals. `behavioural_parameters()` derives per-record v30/v90 exactly as the projection does;
  the behavioural cumulative cash equals the projection's booked cash (tested). CLI `forecast --ladder-horizon`.
- Forecast tests `tests/test_forecast.py` (13): ladder placement/spreading/forward start/totals, 365-day horizon,
  behavioural conservation, assumptions validation (252.35(a)(5)(iii) hard rule, version), matching, projection day 0 =
  actual, BAU flat, stress deteriorates, weekly NSFR, projection cash = behavioural ladder, summary logic, baseline
  (constant, trend formula, fallback, 2-day flag), Kupiec, metrics, vintage store.

- History/CLI tests `tests/test_history_cli.py` (run_history = single-date compute, worker-independent order, tidy long
  series, `ratios --date/--all`, `forecast` incl. 120-day ladders, `backtest` outputs).

- Full-history re-run after the LCR fixes (2026-12-11): 250 dates in 56 s on 4 cores; BAU LCR min/mean/max
  106.7/115.5/122.8%, BAU NSFR 110.2/111.8/113.6%, stress LCR min 99.0% (2026-12-07), stress NSFR min 102.2%;
  0 unexplained records; caps and inflow cap never bind on generated data (hand-built tests cover them). Calibration
  inside target (LCR mean at the low end) -> no generator retune. Forecast (90 d) 45 s; backtest 7 s. Suite 151 tests, 71 s.

## In progress (none)
- decisions.md: step-3 entries D-41..D-78 written.
- methodology.md (plain-language, cited, as-of figures) and README (step-3 modules, commands, outputs) written.
- Final check 2026-12-11: 151 tests pass in 71 s. Step 3 core complete; see Known issues.

## Known issues / to check
- REG_STRESS projection past the survival day (day 36 on 2026-12-10) leaves reserves negative (`shortfall_usd`), so the
  projected LCR goes negative (-77% at day 90). By design (spec 04 B.2.3); read `first_day_shortfall`, not the ratio.
- Caps / inflow cap never bind on the generated history; only the hand-built tests exercise them.

## Step 3 extension: ILST, controls, validation (2026-12-11/12, complete)
- [x] `ilst/`:
  - schema: YAML configs in `config/ilst/*.yaml`, validated, versioned, SHA-256;
  - inputs: baseline ladder to 365 days, exclusive record ownership;
  - pluggable shock modules;
  - monetisation with haircuts and daily caps;
  - PRE/POST management actions;
  - Reg YY buffer (BHC and IHC);
  - reverse stress;
  - run and audit logging.
  
  A first cut marked whole asset classes as diversification-exempt. This was corrected: exemption is now decided per collateral class (A-1..A-5-Q, G-1..G-3-Q only), and a wrong flag is rejected.
- [x] `controls/audit.py`: hash-chained, append-only log; `verify_chain`; overrides (maker-checker, expiry); assumption registration with diff; B.3.5 schema.
- [x] `controls/reconciliation.py`: independent Decimal re-aggregation at record, rule, category and total level, plus counts, completeness, phantom records and ladder; $0.01 tolerance. Wired into `ratios` as a publication gate (exit 3, override log). All 250 dates: 2,327,590 checks, 0 fail, max |variance| $0.000057, 87 s.
  - The 250-date run was made before the phantom-record check was added. That check was then verified on sampled dates.
- [x] `controls/governance.py`: ratio breach logging (BREACH below 100%, TARGET below 110% / 105%), governed-file registration, publication records.
- [x] `controls/lineage.py` with the `trace` CLI. Record sums equal the reported numbers (tested).
- [x] `validation/`:
  - sensitivities (19);
  - benchmarks: recon, projection day 0, ILST identity, ladder, severity ordering, reverse-stress bracket;
  - outcomes (backtest);
  - stability;
  - limitations from decisions.md;
  - report (Markdown, CSV, JSON) and the `validate-model` CLI.
  
  On 2026-12-10, 26 of 40 checks pass. The 12 failures are all deposit-baseline backtest checks (known: the bands are too narrow).
- [x] CLI: `ilst`, `reconcile`, `trace`, `validate-model`, `audit verify|show`, `override add|revoke|list`. `forecast`, `backtest` and `ratios` write audit records.
- [x] Docs: methodology.md §7–§12, decisions.md D-80..D-97, control_matrix.md/.csv, README.
- [x] Tests: test_ilst.py (28), test_audit.py (8), test_reconciliation.py (12), test_validation.py (4). Full suite: **203 tests, 136 s**.

Open / known issues of the extension:
- All ILST parameters are illustrative and uncalibrated (D-80). The ILST has no outcomes analysis.
- The IHC internal need is tested only on hand-built ladders, because the generated firm is a BHC with no affiliate flows. The 14-day branch buffer is out of scope.
- The audit log is tamper-evident, not tamper-proof (D-90). Actor and approver identities are self-declared strings.
- Validation and first line share one code base (F-INDEP).
