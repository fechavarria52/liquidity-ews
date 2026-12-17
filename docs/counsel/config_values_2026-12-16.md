# Config sheet values chosen by the owner on 2026-12-16

Plain-English summary: these are the values Felix chose, one question at a time, for the
user-entered fields of the Config sheet. They go into `config/limits.yaml` and
`config/thresholds.yaml` and show on the Config tab. The bank and its data are synthetic,
so every value is illustrative. No rule or published standard sets any of these numbers;
each is the owner's judgment, set just above the level seen in the synthetic history.
Nothing here is entered, committed or pushed until the owner says so.

## Framework header (`config/limits.yaml`)

| YAML key | Value |
|---|---|
| `framework_owner` | Felix Echavarria |
| `framework_approval_date` | 2026-12-16 |
| `approval_status` | reword: framework owner and date recorded; each limit below carries its own value, owner and approval date |

## Section A: funding limits (`limits:`)

Every limit: `owner` = Felix Echavarria, `approval_date` = 2026-12-16, and the same
`escalation` text:

> Notify the Treasurer and the Chief Risk Officer the same day; the Asset-Liability
> Committee (ALCO) decides the remedy within 2 business days; the board Risk Committee is
> informed of any breach lasting more than 5 business days.

| Id | What it caps | `value` | Unit | Level in the 250-day history | Peak use |
|---|---|---|---|---|---|
| LIM-01 | Largest instrument type, share of wholesale funding base | 0.3333 | share | 28.4% to 31.9% (normal days 30.8% to 31.9%) | 96% |
| LIM-02 | Largest single counterparty, share of wholesale funding base | 0.15 | share | 12.7% to 14.8% | 99% |
| LIM-03 | Largest counterparty type, share of wholesale funding base | 0.45 | share | 39.0% to 41.0% | 91% |
| LIM-04 | Secured funding, share of wholesale funding base | 0.40 | share | 31.4% to 35.7% | 89% |
| LIM-05 | Wholesale funding maturing within 7 days | 18000 | usd_mn | 7,967 to 16,394 | 91% |
| LIM-06 | Wholesale funding maturing within 30 days | 35000 | usd_mn | 17,958 to 31,343 | 90% |
| LIM-07 | Undrawn committed credit and liquidity facilities | 100000 | usd_mn | 82,608 to 91,576 | 92% |
| LIM-08 | Contingent derivatives collateral | 1000 | usd_mn | 783 to 844 on normal days; up to 2,602 in stress | breached |

Expected result: LIM-01 to LIM-07 are within limit on all 250 dates. LIM-08 is breached
from 2026-11-04 to 2026-12-10 (25 business days), by the owner's choice, so that the jump
in downgrade collateral is caught on its first day. Each breach day writes a LIMIT_BREACH
record to the audit log when the engine is run. Wholesale funding base = O.W + O.S +
non-retail O.D. LIM-05 and LIM-06 use O.W + O.S only.

Figures for LIM-01, LIM-03 and LIM-08 were computed from the 250 daily snapshots with the
engine's formula (the 2026-12-10 values match the engine). The others come from the
engine's `limits --all` run.

## Section B: buffer concentration (`buffer_concentration:`)

| YAML key | Value |
|---|---|
| `treatment` | exclude_excess (the part above a limit is left out of the buffer) |

Every limit: `owner` = Felix Echavarria, `approval_date` = 2026-12-16.

| Id | What it caps | `value` | Level on 2026-12-10 (the only date measured) |
|---|---|---|---|
| BCL-01 | Largest issuer group, share of the discounted buffer | 0.10 | 5.3% idiosyncratic, 4.3% market-wide and combined |
| BCL-02 | Largest business sector | 0.15 | 5.3%, 4.3% (corporates) |
| BCL-03 | Largest region | 0.25 | 8.8%, 7.7% (North America) |
| BCL-04 | Largest currency | 0.25 | 8.8%, 7.7% (USD) |

Expected result: nothing is excluded from the buffer; buffer and surplus do not change.

## Section C: deposit-baseline use limit (`settings.baseline_use_limit` in `config/thresholds.yaml`)

No change from the file today.

| YAML key | Value |
|---|---|
| `enabled` | true |
| `cap` | AMBER |
| `require_corroboration_for_red` | false |
| `exclude_from_cfp_trigger` | true |
| `remediation_date` | left as the placeholder 2027-03-31 (not asked) |

## Also in the same change

- Move the Config tab to sit right after the Readme tab; later numbered tabs shift by one.

## Approved follow-up, to build after these values are in

Owner's words: "build these after the Config values are in ... other countries should be
limited to 10%". Add separate limits of 10% for regions outside the home market and for
currencies other than the US dollar. The home region and the US dollar keep 25%. This needs
an engine change, new Config rows, tests and a decision record.

## Not chosen, noted for the walkthrough

- No limit covers retail deposits; they are watched through the deposit indicators.
- LIM-07 adds credit and liquidity facilities together; a tighter sub-limit on liquidity
  facilities is a possible refinement.
- LIM-01's largest "instrument" is a deposit product (O.D.6); whether deposits belong in
  an instrument limit is a design question left open.
