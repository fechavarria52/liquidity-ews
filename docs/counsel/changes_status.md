# Counsel changes: status

Plain-English summary: one row per counsel CHANGE item from
`docs/counsel/liquidity_counsel_register.md`, updated after every commit. "Effect on
ratios" is for the as-of date 2026-12-10 unless stated. Decisions are in
`docs/decisions.md` (section "Counsel changes").

| Id | Status | Decision | Files | Tests added | Effect on ratios |
|---|---|---|---|---|---|
| Q-055 | done | D-140 | config/ilst/settings.yaml, ilst/buffer.py, ews/metrics.py, docs/decisions.md | test_ilst.py: test_peak_need_measure_sizes_buffer_to_worst_day, test_shipped_settings_use_peak_need_measure | none on 2026-12-10 (peak need = day-30 need in every scenario) |

Not implemented (owner input needed): Q-001, Q-058, Q-064, Q-067, see
`docs/counsel/owner_decisions_needed.md`.
