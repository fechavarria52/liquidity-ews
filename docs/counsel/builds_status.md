# Owner's builds of 2026-12-16: status

Plain-English summary: one row per item built on branch `engine-builds-dec16` (cut from
89f2ada) from the owner's decisions of 2026-12-16
(`docs/counsel/open_list_decisions_2026-12-16.md`, `docs/counsel/config_values_2026-12-16.md`).
Updated after every commit. Decisions start at D-170 (D-164 to D-169 belong to another
branch), section "Owner's builds of 2026-12-16" of `docs/decisions.md`. All runs used scratch
copies under `/tmp`; nothing in `data/` was written. The bank and its data are synthetic.

| Item | Status | Decision | Files | Tests added | Effect |
|---|---|---|---|---|---|
| A. 10% buffer concentration limits outside the home market | done | D-170 | config/limits.yaml (LIM-2026.12-v2: home_region, home_currency, scope on BCL-03 / BCL-04, new BCL-05 / BCL-06), ilst/concentration.py, validation/report.py, docs/decisions.md | test_concentration.py: 6 new tests, shipped-settings test updated | 2026-12-10: BCL-05 / BCL-06 tested with nothing held (0%, WITHIN LIMIT) in every scenario; nothing excluded; ILST buffer, surplus, headline, findings and reverse stress byte-identical to the branch start |
| B. NSFR flags (O.D.15 identified payee, one-to-four-family) | done, built against the interface (the two front-office columns are not yet in this branch) | D-171, D-172 | nsfr_flags.py (new), nsfr.py (Steps 6e, 6f, `split_share`, switch `od15_unidentified_payee_is_wholesale`), reference/regulatory_parameters.csv (2 rows), controls/reconciliation.py (UNID_FACTOR, MF_FACTORS, MF_RISK_WEIGHT_CUTOFF, split checks), history.py, ews/metrics.py, ilst/concentration.py (`rebuilt_front_office`), docs | test_nsfr.py: 6 new; test_reconciliation.py: 2 new | 2026-12-10: ASF 168,079.47 to 167,860.37 (-219.11 = 547.77 x 40%), NSFR 102.1889% to 102.0557%. 250 dates: NSFR change min -0.158, mean -0.150, max -0.133 points; ASF -250.4 to -219.1; lowest NSFR 102.06% (2026-12-10); days below the 105% internal target 7 to 8. LCR and wSTWF columns identical on all 250 dates; `lcr_categories.csv` identical; ILST 2026-12-10 outputs identical except buffer concentration (item A). Mortgage flag: no effect on any of the 250 dates (no retail P-1 record reaches NSFR-072 / NSFR-077: the P-1 book is encumbered beyond one year, NSFR-099 100%). Reconcile 250 / 250 pass |
| C. Held-out recalibration of the deposit baseline bands | not started | | | | |
| D. Documents (roles, CB-1-Q, excess VM, calibration plan, decision) | not started | | | | |
| Handoff file | not started | | | | |
