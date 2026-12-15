# Counsel items that need the owner's decision

Plain-English summary: four CHANGE items in `docs/counsel/liquidity_counsel_register.md`
were not implemented, because each needs new data or an organisational decision that the
engine cannot make for itself. For each one this note gives what counsel recommends, why
it cannot be done in code alone, and two or three options with their effort and effect.
Citations are as recorded in the register entry; nothing here is new law. Effort is a
rough size: small (days), medium (a few weeks), large (a quarter or more).

## Q-001: FR 2052a reporting entities and subsidiary inputs (materiality High)

**What counsel recommends.** For a Category III BHC the FR 2052a is filed for the global
consolidated entity, the parent company only and each material entity (every bank
subsidiary with $10bn or more in total consolidated assets). Counsel recommends treating
today's consolidated-only build as an internal EWS dataset, not a filing, and adding a
reporting-entity dimension (consolidated, parent-only, each material entity). Counsel also
points out that the consolidated ratios depend on subsidiary data: the HQLA limit of
249.22(b)(3) and the ASF limit of 249.109(a) need each consolidated subsidiary's own net
cash outflows and RSF. Until that is built, counsel asks for a recorded policy position
(either subsidiary HQLA / ASF above the subsidiary's own needs is nil, or the evidence that
it is transferable) and a finding that the limits are assumed non-binding.

**Why it cannot be done here.** The synthetic data has one consolidated reporting entity.
Parent-only and material-entity snapshots would need new fields and new generated data
from `synth.py`, which this branch must not change. The material-entity list, each bank
subsidiary's charter (part 249, 50 or 329) and the transferability evidence are facts the
firm must confirm with its supervisory team.

**Options.**

1. *Policy position only.* The owner records that subsidiary HQLA / ASF above own needs is
   treated as nil (or evidences transferability), and the engine adds a standing finding
   that the 249.22(b)(3) / 249.109(a) limits are assumed non-binding. Effort: small.
   Effect: the gap is visible and governed; the ratios do not change; the dataset is still
   not a filing.
2. *Subsidiary inputs for the consolidated limits.* Add a legal-entity input for every
   consolidated subsidiary that holds eligible HQLA or ASF, compute its net outflows and RSF
   as counsel describes (own standard where subject; the BHC's calculation otherwise), and
   derive S.L.1 / S.L.2 / S.L.7 / S.L.8. Effort: medium to large (needs synth.py fields
   and a legal-entity loop in the LCR and NSFR engines). Effect: the consolidated limits
   come from data; ratios can fall if a limit binds.
3. *Full reporting-entity dimension.* Option 2 plus parent-only and material-entity
   snapshots and the S.L.6 to S.L.10 standalone products. Effort: large. Effect: the
   dataset can support the filing as well as the EWS.

## Q-058: Reg YY buffer diversification by issuer (materiality Medium)

**What counsel recommends.** Keep the per-class exemption (cash and A-1-Q to A-5-Q,
G-1-Q to G-3-Q; non-U.S. sovereign, MDB and central-bank classes are not exempt). Add
issuer, sector, region and currency concentration tests for non-exempt buffer assets,
because 252.35(b)(3)(v) bars significant concentrations "by issuer, business sector,
region or other factor" and the lack of an FR 2052a issuer field does not remove that
duty. Document the limit calibration (25% is illustrative). Treat CB-1-Q securities as
non-exempt unless counsel confirms otherwise.

**Why it cannot be done here.** FR 2052a carries no issuer identifier, and neither does the
synthetic data. An issuer test needs the firm's security master (CUSIP, issuer, sector,
region) joined to the buffer holdings, and the concentration limits need senior management
approval.

**Options.**

1. *Document the gap.* Record that the engine tests concentration by asset class only and
   that issuer concentration is monitored outside the engine, with the owner of that
   control. Effort: small. Effect: no change in the buffer; the gap is governed.
2. *Issuer test from a security-master extract.* Add an input file mapping each buffer
   holding to issuer, sector, region and currency, and a test per dimension with approved
   limits; holdings above a limit are excluded from the buffer or flagged. Effort: medium.
   Effect: the buffer can fall when a non-exempt issuer is concentrated; on today's
   synthetic book the effect is unknown until issuer data exists.
3. *Option 2 plus CB-1-Q review.* Also confirm the CB-1-Q treatment with counsel and move it
   to the non-exempt set if confirmed. Effort: small on top of option 2. Effect: a few more
   holdings fall under the concentration test.

## Q-064: funding concentration limits, legal-entity and intraday monitoring (materiality Medium)

**What counsel recommends.** For a Category III firm, 252.34(g)(2) requires *limits* (not
only monitoring thresholds) on funding concentrations by instrument type, single
counterparty, counterparty type and secured versus unsecured, on liabilities maturing in
set horizons, and on off-balance-sheet exposures, set by senior management within the
board-approved tolerance. 252.34(h)(2) requires monitoring within and across significant
legal entities, currencies and business lines, and the enumerated intraday elements of
(h)(3) apply. Counsel recommends a separate, approved limit framework with breach
escalation that the EWIs map to, using the internal `counterparty_id` for single-name
limits, a legal-entity dimension where significant legal entities exist, and actual
intraday payment data. Until then these are open gaps, not compliant controls.

**Why it cannot be done here.** Limits must be approved by senior management, with named
owners; the engine can hold them but cannot set them. The significant legal entities must
be identified by the firm. Intraday elements need actual intraday payment and settlement
data, which the synthetic FR 2052a data does not contain.

**Options.**

1. *Record the gaps and keep the EWIs as monitoring.* Mark EWI-15 (concentration), the
   maturity and off-balance-sheet indicators and EWI-25 (intraday proxy) as interim
   monitoring, with the gaps recorded. Effort: small. Effect: no engine change; the
   compliance gap is visible.
2. *A limits layer.* Add a `config/limits.yaml` of approved limits (value, owner, approval
   date, escalation route) for each (g)(2) dimension, evaluated beside the EWIs and logged
   to the audit chain when breached. Effort: medium. Effect: limits and thresholds are
   distinct; breaches escalate under the limit framework; the numbers themselves must
   come from senior management.
3. *Limits layer plus legal-entity and intraday data.* Option 2 plus per-entity monitoring
   for significant legal entities and intraday metrics from real payment data. Effort:
   large (needs new data sources and synth.py fields). Effect: closes the (h)(2) and (h)(3)
   gaps as counsel describes.

## Q-067: independent validation and use limits on the deposit baseline (materiality High)

**What counsel recommends.** Counsel's recommended reading (not settled law): treat FND-01
(then named FND-01) as a production blocker and assign validation and the 252.34(d) review to people outside
both the development line and the funding-execution functions (a separate repository is
optional; a separate author and owner is recommended). For the deposit baseline, whose
backtest fails Kupiec, keep the widened bands (IC-01) but add a real use limitation, for
example baseline band breaches capped at AMBER or needing corroboration by another
indicator before RED, and excluded from CFP-trigger logic, with a remediation date.
The register records the alternative readings: a reviewer outside funding execution may
suffice even if they built the model; a shared repository with the independent Decimal
re-aggregation may be partial independence for a prototype; IC-01 may be an acceptable
recalibration without a further limit. Counsel does not recommend relying on them.

**Why it cannot be done here.** Who validates and who reviews is an organisational
decision, and the remediation date and the chosen use limit need the model owner's and the
validator's agreement. Better backtesting needs actual deposit outflow data.

**Options.**

1. *Organisational fix only.* Name an independent validator and 252.34(d) reviewer (second
   line or internal audit), document the scope under 252.34(d)(2), and keep the code as is.
   Effort: small for the engine, organisational for the firm. Effect: closes FND-01 on
   counsel's reading; the baseline still drives RED statuses.
2. *Option 1 plus a use limit in code.* Add a configurable cap so that a status driven only
   by the deposit-baseline band is at most AMBER (or needs a second indicator before RED)
   and is excluded from CFP-trigger logic while Kupiec rejects. Effort: small to medium
   (EWS status logic, thresholds, tests). Effect: fewer RED statuses from the baseline;
   CFP triggers rest on corroborated signals.
3. *Option 2 plus recalibration with real data.* Re-estimate the baseline on actual deposit
   outflows and lift the use limit once the backtest passes. Effort: medium to large (needs
   data). Effect: removes the interim limit on evidence.

## Also waiting on the owner (parts of implemented items)

These parts of the fifteen implemented items were recorded as blocked or deferred; the
details are in `docs/counsel/changes_status.md` and the decision records.

- Q-039 (i), D-150: whether each retail O.D.15 balance has an identified retail payee needs
  a new data attribute (synth.py) or a policy position.
- Q-047 (i), D-151: a one-to-four-family flag on P-1 retail loans, or an attestation that
  the P-1 retail book has no multifamily loans.
- Q-052 refinement (2), D-152: the Controller to confirm how excess cash variation margin
  posted is carried (counsel's premise is tagged UNVERIFIED).
- Q-038, D-149: an age-of-fail input from the settlement system would replace the
  conservative "every Open receivable is an aged fail" default.
- Q-011, D-153: EWI-14's AMBER level (95% of the $75bn threshold, TUNED) now fires more
  often, because daily wSTWF rose with the column C assignment; the threshold owner may
  wish to re-tune it.
- Q-035, D-147: if a category or wSTWF tier change is filed, enter the prior percentage and
  the filing quarter in `config/firm.yaml`.
