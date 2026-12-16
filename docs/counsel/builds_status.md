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
| B. NSFR flags (O.D.15 identified payee, one-to-four-family) | not started | | | | |
| C. Held-out recalibration of the deposit baseline bands | not started | | | | |
| D. Documents (roles, CB-1-Q, excess VM, calibration plan, decision) | not started | | | | |
| Handoff file | not started | | | | |
