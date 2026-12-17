# Open list: the owner's decisions of 2026-12-16

Plain-English summary: on 2026-12-16 Felix worked through every open item, one question at
a time. This note records each decision and the work it creates. The Config sheet values
themselves are in `config_values_2026-12-16.md`. The bank and its data are synthetic.

## Decisions

| Item | Decision | Work it creates |
|---|---|---|
| 1. Merge to `main` | Merge the tested state now. Done: `main` fast-forwarded from b6626aa to 89b2523 on 2026-12-16. | None. |
| 2. Config sheet values | All fields answered. See `config_values_2026-12-16.md`. Config tab moves to sit right after Readme. | Enter the values and move the tab, as one change. |
| 3a. Validator and reviewer | Name roles only: Model Risk Management validates (second line); Internal Audit is the independent reviewer (third line). No people named. FND-01 stays open. | Documents only. |
| 3b. CB-1-Q | Keep non-exempt; record that none is held on 2026-12-10 and reopen if acquired. Then ask liquidity counsel and the auditor. | Documents; one counsel question. |
| 4a. Retail "other accounts" deposits (O.D.15, 548 USD mn) | Treat at 50% ASF until an identified-holder flag exists; a switch restores 90%. | Engine change, decision record, tests. Estimated NSFR effect about -0.13 points (not an engine run). |
| 4b. One-to-four-family flag on mortgages (retail I.S.8 P-1, 51,978 USD mn) | Add the flag to the data, in the front-office layer so the stored FR 2052a data is not remade. | New column on the collateral master, an identified-holder marker on the O.D.15 source rows, NSFR engine reads them, workbook column and formula, tests, refresh of saved results. |
| 4c. Excess variation margin | Assign the open confirmation to the Controller; note the amount is zero on 2026-12-10. Engine unchanged. | Documents only. |
| 5. Reporting entities, legal-entity and intraday monitoring | Write a design note this week; build after the 2026-12-20 presentation. | Design note. |
| 6a. Illustrative thresholds and stress settings | Keep as is, labelled illustrative; add a calibration plan. No re-tuning on synthetic data. | Calibration plan note. |
| 6b. Deposit backtest | Recalibrate the sound way: estimate the bands on the earlier part of the history, backtest on the later part held out. Report honestly if it still fails. Lifting the amber cap stays a separate, logged human decision. | Recalibration run, report, decision record. |
| 6c. Live AI drafter | Test it live. The owner adds an API key as an environment variable; the test runs in a new session. | Live run on the 2026-12-10 results; report drafts and check outcomes. |

## Also approved during the walkthrough

- Separate 10% limits for regions outside the home market and for currencies other than the
  US dollar; the home market stays at 25%. Build after the Config values are in.
- The wholesale funding indicator (EWI-14) stays at 95% (recorded earlier as D-163).

## Noted, not decided

- No limit covers retail deposits.
- A tighter sub-limit on liquidity facilities within LIM-07.
- Whether a deposit product belongs in the instrument-type limit (LIM-01).
- A rough sanity check of deposit movements against the Federal Reserve's weekly H.8 release.
- The findings deck of 2026-12-12 still says "MRI" and shows older wholesale funding and
  buffer figures.
