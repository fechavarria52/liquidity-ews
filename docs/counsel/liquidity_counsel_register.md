# Liquidity rules: open questions, counsel's suggestions and 2LOD audit

> **Note added 2026-12-15 (Decision D-155).** This register is an issued, audited record and its text is kept unchanged. Where it says "MRI-01" (Material Risk Issue), read **FND-01**, an internal finding. The owner pointed out that there is no such thing as an MRI: MRA and MRIA are examiner terms, so they are not used for an issue the firm identified itself. The engine, the issues log and the other documents now use FND-01.

Combined register of 69 regulatory questions that arose while building a prototype liquidity early-warning system on synthetic data for a fictional Category III U.S. bank holding company (Board-regulated, 12 CFR part 249, average weighted short-term wholesale funding about $60bn). Answers were drafted under a liquidity counsel protocol (every claim tied to retrieved official text; rule text kept separate from FR 2052a reporting treatment; recommended readings labelled as such), audited by separate agents that re-retrieved their own evidence (liquidity 2LOD auditor), revised once by counsel and re-checked by the auditor.

**As of:** sources as of 2026-12-12; 12 CFR part 249 text up to date as of 12/09/2026; FR 2052a instructions dated 2025-02-26.

*This is informational regulatory analysis, not legal advice. Confirm with qualified counsel and the primary federal regulator before relying on it.*

## Summary

- Questions: 69 (materiality: High 9, Medium 37, Low 23)
- Counsel engine assessment: Agree 24, Document 26, Change 19
- Counsel confidence: High 18, Medium 50, Low 1
- Audit claims tested 611, passed 559, not re-performed 18
- Findings raised in round 0: High 3, Medium 14, Low 17; new in the re-check: High 0, Medium 1, Low 1
- Status after re-check: Resolved 34, Open 2
- Question opinions after re-check: Pass with findings 28, Pass 41
- Overall opinion per batch: A FR 2052a and wSTWF: Pass with findings (round 0: Fail); B LCR: Pass with findings (round 0: Pass with findings); C NSFR: Pass with findings (round 0: Fail); D Reg YY and governance: Pass with findings (round 0: Fail)

### Recommended engine changes

| QID | Topic | Materiality | Change (one line) | Confidence | Audit opinion |
|---|---|---|---|---|---|
| Q-001 | FR 2052a reporting | High | add a reporting-entity dimension (consolidated, parent-only, each material entity). | High | Pass with findings |
| Q-020 | LCR - outflows | High | exclude excess routed to 249.32(a) and (h)(3)/(h)(4) from the add-on; route retail funding excess to (a)(5) 40% and retail lending excess to 249.33(c) 50%; fix the D-44 cite. | Medium | Pass |
| Q-055 | Reg YY - ILST and buffer | High | make need_measure default to peak (max of cumulative need over days 0-30, equal to or above day 30), keep the day-30 figure reported, and keep BUFFER_PEAK_ABOVE_DAY30. | Medium | Pass with findings |
| Q-061 | Reg YY - risk management and CFP | High | classify a Reg YY buffer shortfall (on approved parameters) as a regulatory-minimum BREACH / CFP-trigger state rather than THRESHOLD_BREACH. | Medium | Pass |
| Q-062 | Reg YY - risk management and CFP | High | split BREACH into ACTUAL_BREACH (notification obligation) and PROJECTED_BREACH (escalate for notification assessment if BAU / occurred-event driven; monitoring only if stress-scenario); remove the 249.40 notification wording from stress-projection breaches. | Medium | Pass |
| Q-067 | Model risk and governance | High | assign an independent validator and reviewer outside development and funding execution before production (close MRI-01), and add an explicit use limitation on baseline-driven statuses while Kupiec fails; keep IC-01 as monitoring. | Medium | Pass with findings |
| Q-007 | FR 2052a reporting | Medium | select the S.B.6 amount field per the referenced App VIII table, not Market Value by default. | Medium | Pass with findings |
| Q-011 | wSTWF | Medium | make D-58 and spec 03 §13 consistent (recommended: per-record column under 249.31, Open to column A, beyond 365 days unweighted), correct the D-58 item label, and either split the 180-270 bucket on exact dates or assign it to column C for the EWS estimate. | Medium | Pass |
| Q-022 | LCR - outflows | Medium | drop the 30-day filter for retail O.W.18; add rule-based fallback weights for the listed coverage gaps (keep the coverage finding). | Medium | Pass with findings |
| Q-035 | LCR - tailoring | Medium | implement the 249.30(d) and 249.105(c) transitions keyed to the filing quarter of the triggering report; correct the D-53 citation. | High | Pass |
| Q-039 | NSFR - ASF | Medium | (i) Keep SUPP-NSFR-001 for balances where a retail payee or purchaser is identified. Treat O.D.15 balances with no identifiable retail counterparty as wholesale (for example 50% under (d)(1) for non-financial counterparties), and record the basis. | Medium | Pass |
| Q-047 | NSFR - RSF | Medium | (i) add an internal one-to-four-family attribute and route other P-1 retail loans to T73/T78 logic. Or show that the P-1 retail book contains no multifamily loans and record that. | Medium | Pass with findings |
| Q-057 | Reg YY - ILST and buffer | Medium | publish the surplus on min(discounted value, 30-day monetisable amount) as the governing buffer figure (keep both reported and keep BUFFER_NOT_MONETISABLE_30D), and add an option to exclude collateral required for payment-services access. | Medium | Pass |
| Q-058 | Reg YY - ILST and buffer | Medium | add issuer-level (and sector / region / currency) concentration testing for non-exempt buffer assets from an internal issuer field; per-class exemption logic AGREE, provided CB-3-Q is in the non-exempt set. | High | Pass with findings |
| Q-064 | Reg YY - risk management and CFP | Medium | add a formal limits layer distinct from EWI thresholds (approved values, owners, breach escalation) for each (g)(2) dimension, the legal-entity dimension for significant entities, and intraday metrics from actual flow data. | High | Pass with findings |
| Q-013 | wSTWF | Low | map O.S.3 records with non-HQLA collateral and remaining maturity of 1 year or less into item 4 (Category 4), and record the policy position and the alternative reading; keep the O.W.8, CID and T22 treatments, documented. | Medium | Pass with findings |
| Q-014 | LCR - HQLA | Low | set the engine's Regulation D deduction to apply only when I.A.3 is supplied gross (default zero for FR 2052a input), and record why; keep the other treatments. No effect at current 0 percent ratios. | High | Pass |
| Q-038 | NSFR - ASF | Low | Payables: keep 0% (T34) for failed regular-way purchases. Receivables: source the fail age from the settlement or fails system and re-weight receivables more than five business days past settlement. | Medium | Pass |
| Q-052 | NSFR - derivatives | Low | Keep D-61, with two refinements: (1) non-HQLA collateral classes with no maturity take the ≥ 1 year factor. | Medium | Pass with findings |

### Open audit findings after re-check

- F-A-09 (Medium, Q-001, round 1): Revision says inputs are needed for every consolidated subsidiary holding eligible HQLA but enumerates only U.S. subs for the LCR cap (249.22(b)(3)(i)-(ii)), and the engine CHANGE limits foreign subsidiaries to the NSFR. 249.22(b)(4) separately caps HQLA held by a foreign-law consolidated subsidiary at its NCO as calculated by the BHC plus transferable assets. Omission could leave foreign-sub HQLA uncapped in the LCR. Required action: Add 249.22(b)(4) to the recommendation and engine CHANGE so foreign consolidated subsidiaries are covered for the LCR as well as the NSFR.
- F-D-12 (Low, Q-056, round 1): The revised analysis attributes the quoted phrase 'in its discretion, may' to 12 CFR 1266.4(a)(1). In the retrieved text the phrase is in the lead-in to 1266.4(a) ('A Bank, in its discretion, may:'); (a)(1) reads 'Limit or deny a member's application for an advance if, in the Bank's judgment, such member:'. Meaning unchanged. Required action: Cite 1266.4(a) (lead-in) and (a)(1).

## Register

### Q-001: FR 2052a reporting (materiality High)

**Question.** For a Category III BHC, must the FR 2052a (and therefore the data the engine is built on) be produced for the parent company only and for each material entity (every bank subsidiary with $10bn or more in total consolidated assets) in addition to the global consolidated entity, and do the LCR / NSFR standalone products (S.L.6, S.L.7 to S.L.10) then apply to any subsidiary that is itself subject to part 249?

**Why it matters.** Today only the consolidated BHC exists in the data (Internal = N everywhere), so no parent-only or material-entity report is produced and intragroup, S.L.1 / S.L.7 transferability and subsidiary-level ratios cannot be tested. If parent-only and material-entity reporting is required, the build is incomplete for filing purposes; the consolidated LCR / NSFR are unaffected.

**Provisions in tension.** FR 2052a General Instructions, Reporting entities; 12 CFR 249.22(b)(3); 249.109(a). | fr2052a.txt L344-347: "should submit data for the following entities: the global consolidated entity, the parent company only (ignoring consolidated subsidiaries), and, separately, each material entity" | fr2052a.txt L347-348: "all bank subsidiaries with total consolidated assets of $10 billion or more are considered material entities"

**Current engine treatment.** One reporting entity: the consolidated BHC. Internal = N on every record; products that require an internal counterparty name the bank subsidiary in Internal Counterparty (D-25). EWS legal-entity dimension not implemented (D-98).

**Alternatives.** (a) Consolidated-only is acceptable for an internal EWS / calculation build, with filing handled elsewhere. (b) The instructions require parent-only and material-entity submissions, so the engine must carry entity scope and compute subsidiary-level LCR / NSFR inputs (S.L.1, S.L.7) from its own data.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** High: the reporting-entity text and the S.L product scope are explicit. Which subsidiaries are subject on a standalone basis depends on charter (assumed, not given).

**Short answer.** Yes for the filing. The FR 2052a instructions say a Category III U.S. firm should report the global consolidated entity, the parent company only, and each material entity, and every bank subsidiary with $10 billion or more in total consolidated assets is a material entity. S.L.6 (LCR) and S.L.7 to S.L.10 (NSFR) are reported only by a reporting entity that is itself subject to the LCR or NSFR on a standalone basis. A bank subsidiary of $10 billion or more of a Category III BHC is normally such an entity. The consolidated ratios are not fully independent of subsidiary data either: the HQLA and ASF limits in 249.22(b)(3) and 249.109(a) need subsidiary-level net outflows and RSF.

**Recommended position.** Treat the consolidated-only build as an internal EWS/calculation dataset that does not by itself cover the FR 2052a filing. Add a reporting-entity dimension: consolidated, parent-only (stand-alone, due-to/due-from with subsidiaries plus direct third-party exposures, per footnote 1) and each material entity. So that the consolidated limits in 249.22(b)(3) and 249.109(a) come from data, not assumption, compute subsidiary inputs for every consolidated subsidiary that holds eligible HQLA or ASF, not only those subject to a standalone rule: (1) for a U.S. consolidated subsidiary subject to part 249, 50 or 329, the cap uses the net cash outflows the subsidiary calculates for its own standard (249.22(b)(3)(i)(A)); (2) for a U.S. consolidated subsidiary not subject to a minimum liquidity standard, the cap uses its net cash outflows as of the 30th calendar day after the calculation date, as calculated by the BHC for the BHC's own standard (249.22(b)(3)(ii)(A)); (3) for the NSFR, the cap for any consolidated subsidiary, including one organized under foreign law, uses the subsidiary's RSF amount as calculated by the BHC for the BHC's NSFR (249.109(a)(1)); in each case plus amounts transferable to the top-tier entity without restriction. Derive S.L.1/S.L.2 and S.L.7/S.L.8 from these inputs. Until that is built, record a policy position stating either that subsidiary HQLA/ASF in excess of its own needs is nil, or the evidence that it is transferable. Alternative reading (a) in the register is acceptable only for internal monitoring, not for filing.

**Engine assessment detail.** CHANGE: add a reporting-entity dimension (consolidated, parent-only, each material entity); generate subsidiary-level inputs for every consolidated subsidiary holding HQLA or ASF (own calculation for standalone-subject subsidiaries; the BHC's calculation for others, including foreign subsidiaries for the NSFR) and derive S.L.1/S.L.2/S.L.7/S.L.8 from them; until then, report a finding that the 249.22(b)(3)/249.109(a) limits are assumed non-binding.

**Rule text.** 12 CFR 249.22(b)(3)(i): "If the U.S. consolidated subsidiary is subject to a minimum liquidity standard under this part, 12 CFR part 50, or 12 CFR part 329, the Board-regulated institution may include the eligible HQLA of the U.S. consolidated subsidiary in its HQLA amount up to: (A) The amount of net cash outflows of the U.S. consolidated subsidiary calculated by the U.S. consolidated subsidiary for its own minimum liquidity standard..." (part249.txt L1476-1484). 12 CFR 249.109(a)(1): ASF of a consolidated subsidiary counts "up to: (1) The RSF amount of the consolidated subsidiary" plus transferable excess (L3613-3616). 12 CFR 249.3 'Category III Board-regulated institution' para (3)(i): a state member bank that is a consolidated subsidiary of a Category III holding company and has average total consolidated assets "equal to $10 billion or more" (L310-323). 249.22(b)(3)(ii): if the U.S. consolidated subsidiary "is not subject to a minimum liquidity standard under this part, or 12 CFR part 50, or 12 CFR part 329", HQLA counts up to "(A) The amount of the net cash outflows of the U.S. consolidated subsidiary as of the 30th calendar day after the calculation date, as calculated by the Board-regulated institution for the Board-regulated institution's minimum liquidity standard under this part" (L1490-1496). 249.109(a) applies to "a legal entity that is a consolidated subsidiary of a Board-regulated institution, including a consolidated subsidiary organized under the laws of a foreign jurisdiction", with RSF "as calculated by the Board-regulated institution for the Board-regulated institution's net stable funding ratio under this part" (L3610-3615).

**Agency reading.** None found specific to FR 2052a reporting entities. The Board's FR 2052a collection (90 FR 9159) lists Category I-IV holding companies as respondents and does not discuss entity scope.

**Reporting treatment.** FR 2052a Who Must Report (L344-348): Category II or III U.S. firms "should submit data for the following entities: the global consolidated entity, the parent company only (ignoring consolidated subsidiaries), and, separately, each material entity"; "all bank subsidiaries with total consolidated assets of $10 billion or more are considered material entities". S.L.6 (L3184): "Only reporting entities that are subject to the LCR on a standalone basis per section 1 of the LRM Standards are required to report this product." S.L.7 to S.L.10 carry the same NSFR wording (L3201, L3230, L3235). Appendix V item 1 expects subsidiary third-party exposures to appear in both the consolidated and the subsidiary submissions.

**Analysis.** Analysis. The instruction is framed as 'should submit', but it is the reporting requirement of a mandatory collection, so for filing purposes it should be treated as required. The register's premise that the consolidated LCR/NSFR are unaffected is only true if no subsidiary holds HQLA or ASF in excess of its own requirement that is not transferable; otherwise App VI (S.L.1) and App VIII T114 (S.L.7) reduce the consolidated amounts. For a national bank or state nonmember bank subsidiary the standalone rule is part 50 or part 329 (parallel definitions not retrieved here).

**Open items.** Confirm the material-entity list (bank subsidiaries of $10bn or more plus any others) and naming with the supervisory team. Confirm each bank subsidiary's charter and which of part 249/50/329 applies. Verify the parallel Category III definitions in 12 CFR 50.3 and 329.3. Inventory all consolidated subsidiaries (including non-bank and foreign) that hold eligible HQLA or ASF.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); 90 FR 9159 (Feb. 7, 2025), Board approval: FR 2052a extended for three years without revision (tier 3 (information-collection notice), 2025-02-07, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 13, passed 12, not re-performed 0

- **F-A-03** (Medium; status after re-check: Resolved). Issue: Recommendation computes subsidiary inputs only for subsidiaries subject to a standalone liquidity rule, yet presents this as what makes the 249.22(b)(3) and 249.109(a) limits 'come from data'. Both limits also apply to subsidiaries not subject to a standalone rule, computed by the parent. Required action: Extend the recommendation to all consolidated subsidiaries holding HQLA or ASF, distinguishing standalone-subject subs (own calculation) from others (parent's calculation). Counsel (Corrected): Recommendation extended to every consolidated subsidiary holding HQLA or ASF: standalone-subject U.S. subs use their own NCO (249.22(b)(3)(i)); other U.S. subs use NCO as calculated by the BHC (249.22(b)(3)(ii)); for NSFR any consolidated sub incl. foreign uses RSF as calculated by the BHC (249.109(a)). Rule text, engine CHANGE and open items updated. Re-check note: Recommendation now covers subs not subject to a standalone standard (249.22(b)(3)(ii)) and all consolidated subs incl. foreign for NSFR (249.109(a)(1)); quotes match part249.txt L1490-1496, L3610-3615. Foreign-subsidiary LCR cap omission raised separately as F-A-09.
- **F-A-09** (Medium, new in re-check; status after re-check: Open). Issue: Revision says inputs are needed for every consolidated subsidiary holding eligible HQLA but enumerates only U.S. subs for the LCR cap (249.22(b)(3)(i)-(ii)), and the engine CHANGE limits foreign subsidiaries to the NSFR. 249.22(b)(4) separately caps HQLA held by a foreign-law consolidated subsidiary at its NCO as calculated by the BHC plus transferable assets. Omission could leave foreign-sub HQLA uncapped in the LCR. Required action: Add 249.22(b)(4) to the recommendation and engine CHANGE so foreign consolidated subsidiaries are covered for the LCR as well as the NSFR. Counsel response: none (raised in re-check). Re-check note: New in round 1; arises from the F-A-03 correction.

### Q-002: FR 2052a reporting (materiality High)

**Question.** Where FR 2052a Appendices VI, VII and VIII (staff mapping documents) diverge from 12 CFR part 249 or 12 CFR 217.406, is a firm expected to follow the rule text, the Appendix, or either at its discretion; and is the instructions version associated with 2025-02-26 (OMB 7100-0361, approval to 2028-02-29) the operative version, with no pending revision?

**Why it matters.** Sets the default for every divergence switch in this register (NSFR DFC top-up, interest payable / receivable, segregation, excess VM, agent-cleared derivatives, CFRFF exception, RSF adjustment percentage; LCR unwind, (j)(1)(iii), (k)). Size depends on the item; collectively it decides whether results reproduce the Fed mapping or the rule.

**Provisions in tension.** FR 2052a Appendix VI preamble; Appendix VII preamble; Appendix VIII preamble. | fr2052a.txt L4899-4901: "This mapping document is not a part of the LCR Rule nor a component of the FR 2052a report. Firms may use this mapping document solely at their discretion." | fr2052a.txt L8315-8316: "This mapping document is not a part of any regulation nor a component of official guidance related to the FR 2052a" | fr2052a.txt L9015-9016: "This mapping document is not a part of the LRM Standards nor a component of the FR 2052a report."

**Current engine treatment.** NSFR: every App VIII vs rule divergence is a switch in NsfrOptions, default follows the rule text, each active switch reported (decisions.md NSFR preamble, D-60 to D-65). LCR: the CSV follows App VI where App VI is narrower (e.g. unwind, D-47) and the rule where App VI is silent. Version pinned to 2025-02-26 (spec 02 §15.20). Spec 04 A.3 records an UNCONFIRMED inference that the substantive content is the March 2023 revision.

**Alternatives.** (a) Rule text controls everywhere; App tables are a convenience. (b) Follow the Appendices for FR 2052a-derived ratios so the firm reconciles to the Fed's own calculation (S.L.6 / S.L.10), documenting departures. (c) Mixed: Appendix where it is more conservative.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** High: the appendix status language is explicit and the extension notice was verified; 'no pending revision' rests on searches and the forms page as of 2026-12-12.

**Short answer.** The rule text controls. Appendices VI, VII and VIII each say they are staff documents that are not part of the rule or of the report, and that firms may use them "solely at their discretion". So a firm is not required to follow an appendix where it diverges from 12 CFR part 249 or 217.406. The 2025-02-26 instructions under OMB 7100-0361 (approval to 2028-02-29) are the current version: the Board extended the FR 2052a for three years without revision (90 FR 9159). No pending FR 2052a revision was found.

**Recommended position.** Adopt one firm-wide policy: legal ratios follow the rule text. Each appendix divergence is either a documented switch with the rule as default, which the NSFR engine already does, or a documented approximation with a materiality test. Apply the same discipline to the LCR. Where the CSV follows App VI because App VI is narrower than the rule (for example D-47: 249.21(f) expressly lists "collateralized derivatives transaction" in the unwind, App VI does not), keep the reported finding, quantify it and record it as an approximation. Run an 'App mapping' variant in parallel so results can be reconciled to the Fed's own S.L.6/S.L.10 view. Alternative (b), Appendix-first, is defensible only for reconciliation, not as the legal answer.

**Engine assessment detail.** DOCUMENT: record the rule-controls policy, extend the switch/approximation register to the LCR (D-47 and any other App VI-follows items), and keep the version pin.

**Rule text.** 12 CFR 249.21(f)(1): unwind of "any secured funding transaction (other than a collateralized deposit), secured lending transaction, asset exchange, or collateralized derivatives transaction that matures within 30 calendar days of the calculation date" (part249.txt L1349-1353). The rule contains no reference to the FR 2052a mapping appendices.

**Agency reading.** 90 FR 9159 (Feb. 7, 2025): the Board adopted a proposal to "extend for three years, without revision" the FR 2052a. The Board reporting-forms page for FR 2052a was last updated February 26, 2025 and lists March 2023 as the latest historical version; no revision notice is listed. A Dec. 10, 2026 final GSIB surcharge/FR Y-15 rule (effective Jan. 1, 2028) was announced, but the release does not mention the FR 2052a.

**Reporting treatment.** App VI (L4899-4901): "This mapping document is not a part of the LCR Rule nor a component of the FR 2052a report. Firms may use this mapping document solely at their discretion." App VII (L8315-8317) and App VIII (L9015-9016) say the same for their scope. Each adds that an updated mapping document may be published and firms notified.

**Analysis.** Analysis. Under the hierarchy, Tier 5 cannot override Tier 2. Both the 2025-02-26 date and the forms-page history support spec 04 A.3's inference that the substantive content is the March 2023 revision with a 2025 renewal cover. That inference is plausible but still unconfirmed. Because the appendices may be updated by notice alone, version-pin them and monitor.

**Open items.** Confirm with the Reserve Bank that no updated mapping documents have been issued since 2025-02-26. Confirm the Fed's S.L.6/S.L.10 recomputation basis for reconciliation. Watch the FR Y-15 changes that follow the Dec. 10, 2026 final rule.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); 90 FR 9159 (Feb. 7, 2025), Board approval: FR 2052a extended for three years without revision (tier 3 (information-collection notice), 2025-02-07, verified Y); Federal Reserve reporting forms page, FR 2052a (current form; history incl. March 2023) (tier 5, page last updated 2025-02-26 (stored copy retrieved 2026-12-11), verified Y); Board/agency press release: final capital rules and final systemic risk (GSIB surcharge / FR Y-15) rule, effective 2028-01-01 (tier 4 (press release; final rule text not reviewed), 2026-12-10, verified Y (release only)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 13, passed 13, not re-performed 0

No findings.

### Q-003: FR 2052a reporting (materiality Low)

**Question.** Appendix IV-b assigns maturity-bucket tailoring to Category III / IV firms with wSTWF ">$50B" and to Category IV firms with "<$50B": which group does a firm with exactly $50bn fall into, and is the aggregation of maturities of one year or more into a single bucket optional ("may be reported in aggregate") rather than required?

**Why it matters.** Edge case only; this firm (wSTWF about $60bn, Category III) is in group (2) either way. Affects which bucket granularity is valid and whether granular reporting is an error.

**Provisions in tension.** FR 2052a Appendix IV-b (2) and (3); 12 CFR 249.1(b)(1)(i)(E) uses "$50 billion or more". | fr2052a.txt L4686: "Category III or Category IV banking organizations with wSTWF>$50B" | fr2052a.txt L4705: "Category IV banking organizations with wSTWF <$50B" | fr2052a.txt L4689: "may be reported in aggregate in the ≥ 1 Year and ≤ 2 Year bucket" | part249.txt L98: "Category IV Board-regulated institution with $50 billion or more in average weighted"

**Current engine treatment.** Thresholds tested as >= 50 and >= 75 following the rule text; exactly $50bn puts a Category IV firm in IV-b group 2 (D-11). Long-bucket tailoring is enforced only when the firm elects aggregation; granular reporting is never an error (D-14).

**Alternatives.** (a) Exactly $50bn is group (3) because IV-b (2) says ">". (b) Aggregation is mandatory for tailored firms.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: optionality is clear; the equality case is a gap in IV-b resolved by analogy.

**Short answer.** Exactly $50bn: Appendix IV-b is silent, because group (2) says ">$50B" and group (3) says "<$50B". The rule and the rest of the instructions use "$50 billion or more", so treating $50bn as group (2) is the better reading. Aggregation of maturities of one year or more is optional: IV-b says such products "may be reported in aggregate". Granular reporting is not an error. A Category III firm is in group (2) whatever its wSTWF, because group (3) covers only Category IV firms.

**Recommended position.** Keep D-11 (>= 50) and D-14 (aggregation elective). Record the equality case as a policy position citing 249.1(b)(1)(i)(E) and the S.B frequency text. Alternative (a), exactly $50bn falls in group (3), is weaker because group (3) is also strict ("<$50B") and does not cover equality either.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.1(b)(1)(i)(E): "Category IV Board-regulated institution with $50 billion or more in average weighted short-term wholesale funding" (part249.txt L98-99). 249.30(c) Table 1 and 249.105(b) Table 1 also use "$50 billion or more" for the 70% tier.

**Agency reading.** None found.

**Reporting treatment.** App IV-b(2) (L4686): "Category III or Category IV banking organizations with wSTWF>$50B"; (2)(a) (L4689): maturities of 1 year and beyond "may be reported in aggregate in the ≥ 1 Year and ≤ 2 Year bucket"; (2)(b) inflows "may be reported in aggregate in the > 5 Year bucket"; (3) (L4705): "Category IV banking organizations with wSTWF <$50B". S.B timing (L3248-3251) uses "$50 billion or more of average weighted short-term wholesale funding".

**Analysis.** Analysis. The grammar of IV-b(2) is also ambiguous about whether the wSTWF qualifier modifies Category III, but group (3) is limited to Category IV, so every Category III firm must fall in group (2). Reading IV-b consistently with the rule threshold avoids an unassigned equality case.

**Open items.** None material for this firm. Optionally confirm the equality reading with the supervisory team if a Category IV entity ever sits at the threshold.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-004: FR 2052a reporting (materiality Medium)

**Question.** When mapping rule time periods to FR 2052a buckets, is it acceptable to (i) treat the rule's "six months" as the Day 180 bucket boundary (so "180 - 270 Days" is six months or more), (ii) use a 365-day year for the yearly buckets with no leap-day adjustment, and (iii) count Day N as T+N calendar days without business-day rolling?

**Why it matters.** Affects every NSFR factor with a six-month or one-year cut-off (ASF 0% vs 50%, RSF 15% vs 50%, encumbrance tiers) and the STWF columns. A calendar six months is 181 to 184 days, so items at days 180 to 184 may be classified one tier more favourably or less favourably. Size not recorded.

**Provisions in tension.** 12 CFR 249.104(d)(3)-(5), (d)(10), (e)(2)-(5); 249.106(a)(1)(iii), (a)(3)(ii), (a)(4)(ii), (c)(1); FR 2052a Appendix IV-a / IV-b bucket labels. | part249.txt L3093: "Matures six months or more, but less than one year, from the calculation date" | part249.txt L3388-3390: "For an encumbered asset with less than six months remaining in the encumbrance period, the same RSF factor is assigned to the asset as would be assigned if the asset were not encumbered." | fr2052a.txt L4682: "Day 180"

**Current engine treatment.** "Six months" = Day 180 boundary [JUDGMENT]; yearly buckets on a 365-day convention (>= 1 Yr <= 2 Yr is 365 to 730, >5 Yr from 1826), no leap-day adjustment; Day N = T+N calendar days (D-10; spec 03 §3, §14.D).

**Alternatives.** (a) Six months = the calendar date six months after T (181 to 184 days), which needs the exact maturity date rather than the bucket. (b) Leap-year-aware year boundaries. (c) Roll to the next business day where settlement would fall on a holiday.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the rule's terms ("six months", "one year") are calendar concepts not defined in days, and no agency reading was found.

**Short answer.** (i) Day 180 as the six-month boundary is a defensible convention that the FR 2052a bucket structure forces, but it is not the rule's calendar measure. Six calendar months from T is 181 to 184 days, so the convention gives slightly favourable ASF for some liabilities and slightly conservative RSF for some assets. (ii) A 365-day year with no leap adjustment is a similar edge approximation. (iii) Day N = T+N calendar days is exactly what the instructions say. However, the instructions require the bucket to reflect the date the cash flow actually settles (rolled past weekends and holidays), and that is a data-production requirement.

**Recommended position.** Recommendation: keep the bucket-based conventions as a documented policy with a quantified edge test. Where exact maturity dates exist upstream, classify six-month and one-year tests on calendar dates. Otherwise, for liabilities in the 180-270 bucket maturing on days 180-184, take the conservative side (treat them as less than six months). Ensure the generator and source feeds bucket by actual settlement date as the Maturity Bucket instruction requires. The engine's reading of Day N as T+N then stays correct. Alternatives (a) and (b) are more precise but need data the FR 2052a does not carry.

**Engine assessment detail.** DOCUMENT: record the Day-180 and 365-day conventions with a one-off quantification and the conservative liability override; confirm the generator/source buckets by actual settlement date (a data fix if it does not).

**Rule text.** 12 CFR 249.104(d)(3): "Matures six months or more, but less than one year, from the calculation date" (part249.txt L3093). 249.106(c)(1)(i): "For an encumbered asset with less than six months remaining in the encumbrance period, the same RSF factor is assigned to the asset as would be assigned if the asset were not encumbered." (L3388-3390). 249.101(d): open maturity items mature "on the first calendar day after the calculation date" (L2968-2970).

**Agency reading.** None found. NSFR preamble (86 FR 9120, p. 9127) says the final rule generally applies LCR maturity assumptions (extract only); no day-count guidance was retrieved.

**Reporting treatment.** FR 2052a Maturity Bucket (L884-890): "report maturities based upon the actual settlement of cash flows"; if a payment is due on a weekend or holiday, "the maturity bucket must correspond to the date on which the payment will actually settle"; "'Day' buckets refer to the number of calendar days following the as-of date (T)." App IV-a buckets: "151 - 179 Days", "180 - 270 Days" (L4652-4653). App VIII uses labels "≥ 6 Months, < 1 Year" and "< 6 Months" without mapping them to bucket names.

**Analysis.** Analysis. Direction of error at Day 180-184: ASF for financial-sector funding (0% if less than six months vs 50%) is overstated; RSF (15% vs 50%) and encumbrance tiers are overstated, which is conservative. The net effect is small and mixed but should be measured once. Business-day rolling is not an engine choice: it belongs in how records are bucketed.

**Open items.** Quantify balances maturing on days 180-184 and 365-366 on a sample date. Confirm with the supervisory team that the Fed's own NSFR recomputation also uses Day 180.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); NSFR final rule preamble, 86 FR 9120 (Feb. 11, 2021) (tier 3, effective 2021-07-01, verified Y (partial; pp. 9121, 9124 only, rest not retrievable)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 10, passed 10, not re-performed 0

No findings.

### Q-005: FR 2052a reporting (materiality Medium)

**Question.** Appendix V items 17 and 18 say sleeper collateral receivables (S.DC.17) are included in collateral posted (S.DC.5/6/8/9) and sleeper deliverables (S.DC.15) in collateral received (S.DC.7/10): is that as intended or cross-wired, and may a calculation rely on Appendix V generally to treat the second report of a duplicated item (S.DC.13/14 with O.O.2/I.O.2, O.S.4 with I.S.4, O.D.12 with the swept-into product, I.O.8 with I.A.1/I.A.2) as informational?

**Why it matters.** If App V is not reliable as a de-duplication rule, items now excluded as duplicates could be outflows / inflows or ASF / RSF items; if items 17/18 are cross-wired, the S.DC stock tables feeding the LCR collateral tests and the NSFR derivatives formula may double count or omit sleeper amounts.

**Provisions in tension.** FR 2052a Appendix V items 2, 15, 16, 17, 18, 20, 21. | fr2052a.txt L4849-4852: "S.DC.17: Sleeper Collateral Receivables, as the amount due to a reporting entity but not yet called for will also be included in the total amount of S.DC.5: Initial Margin Posted" | fr2052a.txt L4854-4856: "S.DC.15: Sleeper Collateral Deliverables, as the amount due to a reporting firm’s counterparties that has not yet been called for should also be included in the total amount of S.DC.7: Initial Margin Received or S.DC.10: Variation Margin Received." | fr2052a.txt L4864-4868: "These balances should be reported in both the product that corresponds with the contractual liability into which the funds are swept as of close of business on the reporting date, as well as O.D.12."

**Current engine treatment.** Implemented as written. Duplicates classified INFO, not scored: S.DC.13/14 (SUPP-LCR-012), S.DC.17/19/21 (SUPP-LCR-013), O.S.4 (SUPP-LCR-024, SUPP-NSFR-017), O.D.12 (SUPP-LCR-029, SUPP-NSFR-008), I.O.8 (SUPP-NSFR-014).

**Alternatives.** (a) Items 17/18 are transposed and should read receivables-in-received / deliverables-in-posted. (b) Appendix V is indicative only ("may not be exhaustive") and each duplicate needs a product-level confirmation before it is excluded.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the reading of items 17/18 is clear from the product definitions; the general reliance on App V is a judgment because App V is indicative.

**Short answer.** Items 17 and 18 are not cross-wired. A sleeper collateral receivable (S.DC.17) is excess collateral the firm has posted and could reclaim, so it sits inside collateral posted (S.DC.5/6/8/9). A sleeper deliverable (S.DC.15) is excess collateral the firm holds and may have to return, so it sits inside collateral received (S.DC.7/10), which is the population behind 249.32(f)(4). Appendix V may be used to de-duplicate, but it calls itself "indicative" and "may not be exhaustive", so each exclusion should rest on the product definitions as well.

**Recommended position.** Keep the INFO classifications. For each SUPP rule, record the product-definition basis alongside the App V item, which the CSV rationales largely already do. Example: O.S.4 is the second report of a collateral swap (App V item 2), and I.S.4 and O.S.4 each carry both legs (Maturity Amount and Collateral Value). For the LCR, App VI maps the asset-exchange outflows (tables 86-98) and inflows (tables 129-138) from I.S.4 only. For the NSFR, App VIII contains no I.S.4 or O.S.4 table at all, so App VIII cannot be the basis for de-duplication: the NSFR treatment of asset exchanges rests on the rule text (249.102(a) balance-sheet metric; 249.102(c) for securities received by a securities lender; 249.106(d)(2) for an off-balance-sheet asset received in an asset exchange and rehypothecated), and the asset the firm provides is picked up through its I.A.7 encumbrance (App VIII tables 90, 91, 96, 97). Recommendation: process each swap once for the NSFR, from the balance-sheet and encumbrance records, and keep both S.4 reports INFO; amend the SUPP-NSFR-016/017 rationale to say App VIII is silent rather than that it maps from I.S.4. Note that S.DC.17 is optional for a Category III firm below $75bn wSTWF. Alternative (a), transposition, is not supported by the definitions.

**Engine assessment detail.** DOCUMENT: keep the INFO classifications (no calculation change), but correct the SUPP-NSFR-016/017 rationale so the NSFR O.S.4 exclusion rests on App V item 2 and 249.102 / 249.106(d)(2), noting App VIII has no S.4 table.

**Rule text.** 12 CFR 249.32(f)(4): 100 percent of the fair value of collateral that "(i) The Board-regulated institution could be required by contract to return to a counterparty because the collateral pledged to the Board-regulated institution exceeds the current collateral requirement of the counterparty under the governing contract" (part249.txt L1910-1913). 249.102(a): an asset "that is not included on a Board-regulated institution's balance sheet is not assigned an RSF factor or ASF factor" (L2979-2983). 249.102(c): where the institution "receives a security in an asset exchange, acts as a securities lender, includes the carrying value of the received security on its balance sheet, and has not rehypothecated the security received", the security received gets no RSF factor and the obligation to return it no ASF factor (L2993-3000). 249.106(d)(2): if an off-balance-sheet asset was received under an asset exchange, "an RSF factor is assigned to the asset provided by the Board-regulated institution in the asset exchange as if the provided asset were encumbered" (L3428-3430).

**Agency reading.** None found.

**Reporting treatment.** S.DC.15 (L3040-3042): "unsegregated collateral that the reporting entity may be required by contract to return to a counterparty because the collateral currently held by the reporting entity exceeds the counterparty's current collateral requirements". S.DC.17 (L3050-3051): "collateral that the reporting entity could call for or otherwise reclaim under legal documentation, but has not yet been called"; the product is optional for Category III firms with wSTWF below $75 billion (L3051-3056). App V preamble (L4751-4753): "indicative guidance"; "may not be exhaustive, and may have exceptions". App V item 2 (L4760-4761): collateral swaps are reported "in both the Inflows-Secured and Outflows-Secured tables (albeit from different perspectives)". I.S.4 (L1698-1702) and O.S.4 (L2169-2172) each report the assets received and pledged in Collateral Value and Maturity Amount. App VI maps asset exchanges from I.S.4 only (tables 86-98 and 129-138; L6963-7250, L8011-8247). App VIII has no table for I.S.4 or O.S.4 (no 'S.4' PID after L9010); its tables 90, 91, 96 and 97 map encumbered assets from I.A.7 (e.g. L11214-11217). App VI also and maps I.O.8 into securities inflows (table 115-116), so I.O.8 is a duplicate for the NSFR only.

**Analysis.** Analysis. The register's 'cross-wiring' concern comes from reading 'receivable' as collateral received. In both definitions the label is from the firm's claim or obligation, not the direction of the stock. Reading items 17/18 with the definitions gives a consistent picture and matches the LCR excess-collateral outflow. The draft's earlier statement that App VIII maps asset exchanges from I.S.4 was wrong and is withdrawn; App VIII is silent on collateral swaps, which is consistent with the NSFR being a balance-sheet metric in which the exchanged assets are captured through the balance sheet and encumbrance rather than through the swap record. The O.S.4 exclusion for the NSFR therefore rests on App V item 2 plus the rule text, not on App VIII.

**Open items.** Ask the supervisory team whether any further double-reported products (beyond App V) are expected in the firm's submission. Confirm with the supervisory team that the Fed's own NSFR recomputation also takes asset exchanges from the balance-sheet and I.A.7 records rather than from I.S.4/O.S.4.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Fail) | claims tested 10, passed 9, not re-performed 0

- **F-A-01** (High; status after re-check: Resolved). Issue: Draft says O.S.4 is excluded because App VI and App VIII map asset exchanges from I.S.4. App VIII contains no I.S.4 (or O.S.4) mapping at all; the App VIII part of the citation is unlocatable and is offered as a basis for the NSFR de-duplication (SUPP-NSFR-017). Required action: Delete the App VIII attribution. Rest the NSFR O.S.4 exclusion on App V item 2 and the rule text, and state how App VIII (which is silent on collateral swaps) is treated for asset exchanges. Counsel (Corrected): Deleted the App VIII attribution: App VIII has no I.S.4/O.S.4 table. The NSFR O.S.4 exclusion now rests on App V item 2 and the rule text (249.102(a), 249.102(c), 249.106(d)(2)), with the provided asset captured through I.A.7 encumbrance tables; engine assessment moved AGREE to DOCUMENT (fix SUPP-NSFR-016/017 rationale). Re-check note: App VIII attribution deleted. Re-verified: no 'S.4' PID after fr2052a.txt L9010 (App VIII); App V item 2 at L4760-4761; App VI tables 86-98 (L6963-7250) and 129-138 (L8011-8247) all PID I.S.4; App VIII T90/91/96/97 PID I.A.7 citing 106(d)(2) (L11214-11392). New rule quotes 249.102(a) L2979-2983, 249.102(c) L2993-3000, 249.106(d)(2) L3428-3430 match verbatim (part249.txt, as of 12/09/2026). Minor typo 'also and' in reporting_treatment, no effect.

### Q-006: FR 2052a reporting (materiality Low)

**Question.** Several FR 2052a field and product requirements are internally inconsistent: which reading governs for (i) the Counterparty field on O.W.17, I.O.6 and O.S.8 (absent from Appendix II-b), (ii) Sub-Product on S.DC.1/2 (II-a groups S.DC.1-10, text requires it only for S.DC.3-10), (iii) Appendix I versus field definitions (I.A Internal; S.B Business Line / Encumbrance Type; S.DC.21 bucketed values without a Maturity Bucket column), (iv) whether Risk Weight is a key or an amount when aggregating rows that share non-numeric values, (v) O.O.19 equity dividends reported with Collateral Class Y-4 ("Equity investment in affiliates") and the differing IG-2 descriptions, and (vi) products and the "Other" counterparty that require supervisory consultation (I.O.9, O.W.19, O.D.15)?

**Why it matters.** Reporting accuracy and validation only; no direct ratio effect except through counterparty-driven mapping of O.S.8 / O.W.17 and the treatment of catch-all products.

**Provisions in tension.** FR 2052a Appendix I, II-a, II-b, III; field definitions (Counterparty, Maturity Amount aggregation); product definitions O.O.19, O.D.15; counterparty "Other". | fr2052a.txt L965-966: "This amount represents the aggregate balance of trades, positions or accounts that share common data characteristics (i.e., common non-numerical field values)." | fr2052a.txt L2815: "For equity dividends, report a [Collateral Class] of “Y-4”." | fr2052a.txt L4609: "Equity investment in affiliates" | fr2052a.txt L842-843: "Consult with your supervisory team before reporting balances using this counterparty type."

**Current engine treatment.** Counterparty stays mandatory on O.S.8 (generator reports the lender's type) (D-15); S.DC.1/2 Sub-Product left empty (spec 01 §7 item 5); Risk Weight treated as a key, duplicates are a warning (D-16); O.O.19 dividends Y-4 implemented as written (spec 01 §7 item 8); consult-supervisor products treated as low-volume catch-alls (spec 01 §7 item 14).

**Alternatives.** (a) Counterparty not required where II-b is silent. (b) Risk Weight is a numeric field and rows differing only in Risk Weight must be aggregated. (c) Y-4 for dividends is an error and another Y code applies.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: these are internal inconsistencies in Tier 5 text with no agency resolution found; ratio effect is nil on the generated data.

**Short answer.** Where the instructions conflict internally, apply the more specific text: the product definition over the general appendix, and the field definition over the Appendix I layout. On that basis: (i) keep Counterparty on O.W.17, I.O.6 (the I.O.6 text requires it for loan interest) and O.S.8; (ii) leave S.DC.1/2 Sub-Product empty; (iii) the field definitions govern applicability; (iv) recommended reading: Risk Weight is a characteristic (an aggregation key), not an amount, though the text also supports the opposite reading; (v) report dividends with Y-4 as O.O.19 directs; (vi) the 'consult your supervisory team' products and the 'Other' counterparty need actual consultation and comments, not just engine handling.

**Recommended position.** Recommendation: keep D-15, D-16 and spec 01 items 5 and 8. For (iii), note that the Encumbrance Type field is defined only for I.A, I.U, I.S and S.DC, even though App I lists it in the Balance Sheet table, and that Business Line applies to all tables except S.L and Comments (required only for Category I), even though App I omits it from Balance Sheet. For (vi), add a control that any O.W.19, I.O.9, O.D.15 or 'Other' counterparty balance triggers the consultation/notification and a monthly comment. Record all of these as reporting interpretations to confirm with the supervisory team.

**Engine assessment detail.** DOCUMENT: record the interpretations and add the consult/notify control for catch-all products and 'Other' counterparties.

**Rule text.** No rule text governs these reporting fields.

**Agency reading.** None found.

**Reporting treatment.** Maturity Amount aggregation (L965-966): "aggregate balance of trades, positions or accounts that share common data characteristics (i.e., common non-numerical field values)". App I lists Risk Weight as type "percent" in the Balance Sheet table (L3852). I.O.6 (L1867-1868): "For interest on loans and leases, use the [Counterparty] field to designate the payer of the interest." O.O.19 (L2815): "For equity dividends, report a [Collateral Class] of 'Y-4'." App III Y-4 (L4609): "Equity investment in affiliates". Encumbrance Type (L1175-1176): "only applicable to the Inflows-Assets, Inflows-Unsecured, Inflows-Secured and Supplemental-Derivatives & Collateral tables". Business Line (L1057): "applicable to all tables except the Supplemental-LRM and Comments tables". Counterparty 'Other' (L842-843): "Consult with your supervisory team before reporting balances using this counterparty type." O.W.19 (L2085-2086): "Notify the supervisory team of products reported in this category."

**Analysis.** Analysis. On (iv) the Tier 5 text supports two readings. (a) Recommended: Risk Weight is a characteristic, so rows with different risk weights are not aggregated; a field that changes the risk profile of a row is a key in substance, and aggregating across risk weights would lose information the Board collects. (b) Alternative: App I types Risk Weight as "percent" (L3852) and the Maturity Amount definition aggregates by "common non-numerical field values" (L965-966); read literally, a numeric percent field is not an aggregation key, so rows could be aggregated across risk weights. Reading (b) is rejected because a percent cannot be meaningfully summed or averaged across aggregated rows without a weighting rule the instructions do not give, so the field would become unreportable; (a) keeps every row's Risk Weight accurate. Neither reading changes the LCR or NSFR. Y-4 for dividends is odd but explicit and product-specific; changing it would create a validation break. Counterparty on O.S.8 and O.W.17 feeds App VI/VIII counterparty filters, so keeping it is the safer choice.

**Open items.** Confirm (iii) to (v) with the supervisory team, including which reading of Risk Weight (key vs numeric) the Fed edit checks assume. Confirm the Fed edit checks for Risk Weight duplicates.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 11, passed 10, not re-performed 0

- **F-A-07** (Low; status after re-check: Resolved). Issue: Risk Weight 'is a characteristic, not an amount' is a recommended reading of internally inconsistent Tier 5 text, but the contrary textual reading is not addressed: App I types Risk Weight as 'percent' and aggregation is by 'common non-numerical field values'. Required action: State alternative (b) and why it is rejected, in the answer itself. Counsel (Corrected): Short answer relabels Risk Weight-as-key as a recommended reading; analysis now states alternative (b) (percent type plus 'common non-numerical field values' aggregation implies numeric, aggregable) and why it is rejected; open item added. Re-check note: Short answer labels Risk Weight-as-key a recommended reading; alternative (b) and reason for rejection stated; L965-966 and L3852 cites confirmed.

### Q-007: FR 2052a reporting (materiality Medium)

**Question.** For S.B.5 Counterparty Netting and S.B.6 Carrying Value Adjustment, which amount field carries the adjustment (Market Value, Maturity Amount or Collateral Value), and is it correct to route each adjustment through its Product Reference / Collection Reference to the ASF or RSF line that the referenced product would hit, excluding an adjustment that cannot be routed?

**Why it matters.** S.B.5 / S.B.6 move NSFR balances to carrying value under §249.102; an unroutable or wrongly fielded adjustment changes ASF / RSF directly. Size not recorded.

**Provisions in tension.** 12 CFR 249.102(a)-(b); FR 2052a S.B.5, S.B.6; Appendix VIII rules of construction. | fr2052a.txt L3288-3289: "This offsetting value must be represented as a negative number and reported twice to reflect the adjustments to both asset and liability values." | fr2052a.txt L3294-3295: "Refers to all other adjustments to the value of FR 2052a balance sheet products necessary to arrive at the carrying value consistent with section 102 of the LRM Standards." | part249.txt L2985-2991: "the receivables or payables associated with the offsetting transactions that are not included on the Board-regulated institution's balance sheet are treated as if they were included on the Board-regulated institution's balance sheet with carrying values, unless the criteria in 12 CFR 217.10(c)(2)(v)(A) through (C) are met."

**Current engine treatment.** S.B.5 uses Maturity Amount; S.B.6 uses Market Value when reported; each routed to the NSFR line of its referenced product and taking that line's factor; unroutable adjustments excluded with an error finding (D-67; spec 03 §4).

**Alternatives.** (a) Use whichever field is populated for both products. (b) Treat an unroutable adjustment at a default factor (e.g. 100% RSF / 0% ASF) rather than excluding it.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: the App VIII rules of construction are explicit on fields but are Tier 5; the fallback is a recommendation where the rule gives the residual factor but the routing failure is a data issue.

**Short answer.** Appendix VIII answers the field question. S.B.5 is reported as negative [Maturity Amount] for securities financing transactions that meet the §249.102(b) criteria. S.B.6 is reported as positive or negative [Market Value] or [Maturity Amount], whichever field the referenced balance uses. Routing each adjustment to the ASF/RSF line of its referenced product is right. Excluding an adjustment that cannot be routed is not conservative where the adjustment increases an asset: under §249.102(a) every on-balance-sheet asset gets an RSF factor, and the residual factor is 100% (§249.106(a)(7)).

**Recommended position.** Keep D-67 routing. Take S.B.5 from Maturity Amount. Take S.B.6 from the same amount field the referenced product's App VIII table aggregates: Market Value for securities, Maturity Amount for loans and interest. Do not use Market Value as a general default. For unroutable adjustments, recommended conservative fallback (a recommendation; the rule does not address unroutable data): a positive asset adjustment gets 100% RSF (249.106(a)(7)); a liability increase gets 0% ASF; an asset decrease is excluded (RSF stays at the gross, higher amount); a liability decrease is deducted from ASF at a 100% factor (the most conservative factor it could carry), so ASF is not left overstated. Alternative: exclude liability decreases but quantify and report the resulting ASF overstatement each month-end. Each case keeps the error finding. Alternative (a), 'whichever field is populated', risks double-applying when both fields are filled.

**Engine assessment detail.** CHANGE: select the S.B.6 amount field per the referenced App VIII table, not Market Value by default; replace blanket exclusion of unroutable adjustments with the conservative fallback (asset increase 100% RSF, liability increase 0% ASF, asset decrease excluded, liability decrease deducted from ASF at 100%), keeping the error finding.

**Rule text.** 12 CFR 249.102(a): an asset "that is included on a Board-regulated institution's balance sheet is assigned an RSF factor or ASF factor, as applicable" (part249.txt L2980-2982). 249.102(b): offset receivables/payables "are treated as if they were included on the Board-regulated institution's balance sheet with carrying values, unless the criteria in 12 CFR 217.10(c)(2)(v)(A) through (C) are met" (L2984-2991). 249.106(a)(7): an asset "is assigned a 100 percent RSF factor if it is not described in paragraphs (a)(1) through (a)(6) of this section" (L3365-3366).

**Agency reading.** None retrieved. The NSFR preamble (86 FR 9120, p. 9126) notes the metric uses GAAP carrying values (extract only).

**Reporting treatment.** App VIII Rules of construction (L9087-9101): "For securities financing transactions, negative [Maturity Amount] values should be reported using product S.B.5: Counterparty Netting"; "For all other components of the balance sheet, positive or negative [Market Value] or [Maturity Amount] values should be reported using product S.B.6", with examples: HTM book value (Market Value), accrued interest and fair-value loans (Maturity Amount). S.B.5 (L3288-3289): "must be represented as a negative number and reported twice". S.B.6 is reported as-of month-end, T+15 (L3247-3253). S.B.6 (L3294-3299): adjustments "may be represented as positive or negative numbers depending on whether they correspond to increases (positive) or decreases (negative) to the asset or liability balance sheet product values".

**Analysis.** Analysis. The field follows the balance it corrects, so an S.B.6 for a securities position adjusts Market Value and one for a loan or accrual adjusts Maturity Amount. On fallback: S.B.6 decreases can relate to asset or liability balances (L3294-3299). Excluding an asset decrease leaves RSF at the gross (higher) amount, which is conservative. Excluding a liability decrease leaves ASF at the gross (higher) amount, which is not conservative, so the fallback deducts it from ASF at 100%. Excluding a positive asset adjustment understates RSF, so it takes the 100% residual factor; a positive liability adjustment gets no ASF credit. Hence the fallback is conservative in all four cases.

**Open items.** Confirm with the supervisory team how S.B.6 should populate fields when the referenced product uses both. Quantify unroutable adjustments on month-end dates.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); NSFR final rule preamble, 86 FR 9120 (Feb. 11, 2021) (tier 3, effective 2021-07-01, verified Y (partial; pp. 9121, 9124 only, rest not retrievable)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 9, not re-performed 0

- **F-A-02** (Medium; status after re-check: Resolved). Issue: Recommended fallback excludes all unroutable decreases, but the draft's own analysis says excluding a negative adjustment 'is conservative for RSF but not for ASF'. Excluding a liability decrease leaves ASF overstated, so the fallback is not conservative as described. Required action: Reconcile the fallback with the analysis (e.g. apply unroutable liability decreases against ASF, or state the non-conservative effect and quantify it). Counsel (Corrected): Fallback reconciled with the analysis: unroutable liability decreases are now deducted from ASF at 100% (asset decreases still excluded, asset increases 100% RSF, liability increases 0% ASF); alternative (exclude and quantify) stated; CHANGE item updated. Re-check note: Fallback now deducts unroutable liability decreases from ASF at 100%; labeled as a recommendation with alternative stated. S.B.6 quote matches fr2052a.txt L3294-3299; 249.106(a)(7) residual 100% RSF at part249.txt L3365-3366. Analysis and recommendation now consistent.

### Q-008: FR 2052a reporting (materiality Medium)

**Question.** For encumbrance reporting, is it correct to (i) report I.A.1 net of encumbered securities shown in I.A.7, (ii) report re-used reverse repo collateral with Unencumbered = N and the effective maturity of the matched repo, (iii) report I.A.2 capacity net of drawn amounts with pledged loans carrying Encumbrance Type and Effective Maturity Bucket on their I.U/I.S rows, and (iv) for pooled pledges encumber the lowest-quality assets first?

**Why it matters.** Determines which assets are eligible HQLA (unencumbered) and the NSFR encumbrance tier; a different allocation within a pool changes HQLA and RSF. Size not recorded.

**Provisions in tension.** FR 2052a Effective Maturity Bucket definition; I.A.2 guidance; Appendix V item 5; 12 CFR 249.3 "Encumbered"; 249.22(b)(1); 249.106(c). | fr2052a.txt L931-932: "The effective maturity date must align with the remaining period of encumbrance, irrespective of the original maturity of the transaction or exposure." | fr2052a.txt L1389-1391: "assume that the lowest quality assets are encumbered first followed by higher quality assets" | part249.txt L571-572: "not including when the asset is pledged to a central bank or a U.S. government-sponsored enterprise"

**Current engine treatment.** Encumbrance derived from claims on owned securities (own-asset repo, securities lent, collateral swaps, derivative VM / IM); I.A.1 net of I.A.7; re-used reverse repo collateral Unencumbered = N with matched maturity; I.A.2 net of drawn (D-22).

**Alternatives.** (a) Report I.A.1 gross with encumbrance flagged on the same record. (b) Allocate pool draws pro rata rather than lowest quality first where the agreement does not specify.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: (i) to (iii) are directly supported; (iv) is explicit in Tier 5 but the rule is silent on allocation.

**Short answer.** Yes on all four, as reporting treatment consistent with the rule. (i) I.A.1 covers only assets that are not pledged; encumbered owned assets go to I.A.7. (ii) Re-used reverse-repo collateral is not unencumbered, and its Effective Maturity Bucket must track the remaining period of encumbrance. (iii) I.A.2 capacity is net of draws, and the pledged loans carry the encumbrance on their I.U/I.S rows. (iv) For pooled pledges where draws are not assessed against specific assets, the instructions themselves say to assume the lowest-quality assets are encumbered first.

**Recommended position.** Keep D-22. Record (iv) as following the Board's reporting convention, with the qualification that a pledge agreement allocating draws to specific assets overrides it. The rule's definition of 'encumbered' does not prescribe an allocation. Lowest-quality-first maximises HQLA, so for internal stress and EWS purposes consider a pro rata sensitivity. Alternative (a), I.A.1 gross with an encumbrance flag, conflicts with the I.A.1 definition.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.3 'Encumbered' (2): pledged "to secure or to provide credit enhancement to any transaction, not including when the asset is pledged to a central bank or a U.S. government-sponsored enterprise where: (i) Potential credit secured by the asset is not currently extended..." (part249.txt L571-576). 249.22(b)(1): "The assets are not encumbered." 249.106(c)(1): RSF by remaining encumbrance period; (c)(2): if encumbered longer than maturity, use the encumbrance period (L3388-3405).

**Agency reading.** None found.

**Reporting treatment.** I.A.1 (L1364-1367): assets "not pledged, explicitly or implicitly, to secure or to provide credit enhancement to any transaction". I.A.7 (L1507-1509): encumbered assets the firm beneficially owns "not otherwise captured". Unencumbered field: flag Yes only where collateral received is held unencumbered in inventory. Effective Maturity Bucket (L931-932): "The effective maturity date must align with the remaining period of encumbrance, irrespective of the original maturity of the transaction or exposure." I.A.2 (L1385-1391): capacity "should be reported net of any advances that have already been drawn upon"; for pooled collateral "assume that the lowest quality assets are encumbered first followed by higher quality assets". App V item 5 expects encumbered assets in I.A.7 and in the O.W/O.S/S.DC product they secure.

**Analysis.** Analysis. Within the 2052a scheme, each D-22 element matches an explicit instruction. The only policy choice is (iv), where the instructions fix the convention for reporting. The rule leaves allocation to the firm's facts, so the contract terms should govern where they exist.

**Open items.** Confirm FHLB/discount-window pledge agreements: whether draws are allocated to specific collateral. If so, report on that basis.

Sources: FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 10, passed 10, not re-performed 0

No findings.

### Q-009: FR 2052a reporting (materiality Low)

**Question.** For a Category III firm with average wSTWF below $75bn (monthly T+2 filer, relieved from S.FX, S.L.7 to S.L.10 and S.B at month-end T+15), is a daily LCR (required by §249.10(a)) and a daily NSFR that reuses the latest month-end S.B / S.L values consistent with the rules, and must the firm be able to produce daily FR 2052a-quality data for these items?

**Why it matters.** The engine generates S.B, S.L.7 to S.L.9 and S.FX every day as an internal superset; NSFR ongoing compliance and subpart N daily averages may rely on stale month-end adjustments. Size not recorded.

**Provisions in tension.** 12 CFR 249.10(a); 249.100; FR 2052a Submission Summary and NSFR supplemental products timing. | part249.txt L1104-1105: "on each business day (or, in the case of a Category IV Board-regulated institution, on the last business day of the applicable month)" | fr2052a.txt L3194-3195: "report these products as-of the last business day of each calendar month, T+15 calendar days after the as-of date."

**Current engine treatment.** Monthly-only items generated daily as an internal superset of the filing (D-26); reporting frequency per Submission Summary (D-13); NSFR computed on every as-of date with outputs depending on stale month-end S.B / S.L to be flagged (spec 03 §10).

**Alternatives.** (a) Daily NSFR must use daily carrying-value adjustments. (b) Month-end S.B / S.L values may be carried forward until the next month-end.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the LCR point is explicit; the NSFR daily-capability point is an inference from 249.100(a), 249.110(a) and 249.131(b); the NSFR preamble passage on calculation frequency could not be retrieved.

**Short answer.** A daily LCR is required: a Category III institution must calculate and maintain the LCR "on each business day". The NSFR must be maintained "on an ongoing basis". The rule does not prescribe daily calculation, but public disclosure requires quarterly simple averages of daily amounts, and a shortfall must be notified within 10 business days of any event that would cause it. In practice that requires a daily-capable NSFR. Monthly FR 2052a filing does not require daily FR 2052a-quality submissions, but the daily LCR needs daily data of calculation quality.

**Recommended position.** The engine's daily superset (D-26) is the right design. Where production S.B/S.L values exist only at month-end, carrying them forward between month-ends is a defensible approximation for daily NSFR monitoring only if (1) staleness is flagged, which spec 03 §10 already does, (2) the effect is tested at each month-end, and (3) the disclosure averages use daily carrying-value adjustments where these are material. Record this as a policy position. Alternative (a), daily adjustments everywhere, is the stricter reading.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.10(a): calculate and maintain an LCR "on each business day (or, in the case of a Category IV Board-regulated institution, on the last business day of the applicable month)" (part249.txt L1104-1105). 249.100(a): NSFR "equal to or greater than 1.0 on an ongoing basis" (L2940). 249.110(a): notify the Board within 10 business days "following the date that any event has occurred that would cause or has caused" the NSFR to be below 1.0 (L3649-3652). 249.131(b)(1)(i)(B): disclosed amounts "As simple averages of daily amounts for each calendar quarter" (L3817).

**Agency reading.** NSFR preamble 86 FR 9120 at 9124: firms must "maintain an NSFR equal to or greater than 1.0 on an ongoing basis" (extract); the passage on calculation frequency was not retrievable [UNVERIFIED - confirm at 86 FR 9120, section on ongoing compliance].

**Reporting treatment.** FR 2052a: Category III U.S. firms with wSTWF below $75bn file monthly, T+2 (Submission Summary, L529-536). NSFR supplemental products S.L.7 to S.L.10 (L3194-3195) and S.B (L3247-3253) are reported as of the last business day of the month, T+15. S.FX is not required for this firm (L3387-3392).

**Analysis.** Analysis. 'Calculation date' is any date on which the firm calculates the NSFR (249.3), so the rule allows calculating on any date but expects compliance at all times. The disclosure averaging and the notification trigger make a daily NSFR the practical standard. Month-end-only S.B data are an input gap, not a legal bar.

**Open items.** Confirm the Reserve Bank's expectation for NSFR calculation frequency at a monthly filer. Retrieve and cite the NSFR preamble passage on ongoing compliance.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); NSFR final rule preamble, 86 FR 9120 (Feb. 11, 2021) (tier 3, effective 2021-07-01, verified Y (partial; pp. 9121, 9124 only, rest not retrievable)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 10, passed 10, not re-performed 0

No findings.

### Q-010: wSTWF (materiality High)

**Question.** Which wSTWF figure decides the Category III OAP / RSF adjustment tier (85% vs 100%) and FR 2052a frequency: only the four-quarter average of filed FR Y-15 values, or may (must) a firm react to a daily FR 2052a-based estimate; and is FR Y-15 Schedule G the governing source for the 12 CFR 252.5 wSTWF indicator (marked UNVERIFIED in the repo)?

**Why it matters.** Largest single sensitivity in the repo: switching to the 100% tier takes the as-of LCR from 100.6% to 85.5% and NSFR from 102.2% to 86.9% (methodology §10). Daily wSTWF on 2026-12-10 is $61.4bn against the $75bn threshold.

**Provisions in tension.** 12 CFR 249.3 "Average weighted short-term wholesale funding"; 249.30(c) Table 1; 249.105(b) Table 1; 12 CFR 252.5 (not in local copies); 12 CFR 217.406. | part249.txt L176-177: "the average of the weighted short-term wholesale funding for each of the four most recent calendar quarters as reported quarterly on the FR Y-15" | part249.txt L1613: "Category III Board-regulated institution with less than $75 billion in average weighted"

**Current engine treatment.** Daily wSTWF computed and a rolling_average proxy provided; category thresholds use the configured avg_wstwf_bn from firm.yaml, not the proxy, so tiers never flip on daily noise (D-59). Spec 04 B.4.7 and A.1.1 mark the FR Y-15 basis of the 252.5 indicator UNVERIFIED.

**Alternatives.** (a) Only filed FR Y-15 quarter-end values count. (b) The firm must monitor and anticipate crossing using its own estimate, with the tier changing only on the filed average plus the transition rules.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: the part 249 definition and the FAQ are explicit; only the 252.2 wording could not be fetched.

**Short answer.** The filed FR Y-15 figures decide the tier. Average wSTWF is defined as the average of the four most recent quarters "as reported quarterly on the FR Y-15". The Board's tailoring FAQ says a new outflow adjustment percentage is recognised from the date the information is reported on the FR Y-15. The rule transitions then apply: an increase to 100% applies from the first day of the third calendar quarter after it occurs; a decrease applies from the first day of the next quarter. A daily FR 2052a estimate has no legal effect on the tier, but it should be monitored as an early warning.

**Recommended position.** Keep D-59. Drive the tier from filed FR Y-15 values plus their filing dates, implement the 249.30(d) and 249.105(c) transitions, and use the daily/rolling estimate only as an EWS trigger (for example an amber band well below $75bn). Treat alternative (b) as the recommended governance: monitor and anticipate crossing; the tier changes only on the filed average plus the transitions. Remove the UNVERIFIED flag on the FR Y-15 basis for part 249 purposes, because 249.3 itself names the FR Y-15. The 252.2 text itself still needs verifying.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.3: "Average weighted short-term wholesale funding means the average of the weighted short-term wholesale funding for each of the four most recent calendar quarters as reported quarterly on the FR Y-15" (part249.txt L176-177). 249.30(c) Table 1: "Category III Board-regulated institution with less than $75 billion in average weighted short-term wholesale funding" is 85 (L1613-1614); 249.105(b) Table 1 the same for RSF (L3186-3187). 249.30(d)(1): a firm whose percentage increases "may continue to use its previous lower outflow adjustment percentage until the first day of the third calendar quarter after the outflow adjustment percentage increases" (L1625-1627); 249.105(c)(1) is parallel (L3210-3212). 12 CFR 252.5(a)(1) (eCFR, up to date as of 12/09/2026; extract): a U.S. BHC with average total consolidated assets of $100 billion or more "must determine its category among the four categories described in paragraphs (b) through (e) of this section at least quarterly."

**Agency reading.** SR 20-2 Tailoring FAQs, Att. B Q1: indicators "are calculated as the average of the amounts reported" for the four most recent quarters; Q2.b: categories determined using indicators "as reported on Form FR Y-15"; Q9: a new outflow adjustment percentage applies from "the date on which the relevant information" is reported on the FR Y-15, not the as-of date, with worked transition examples. Tailoring preamble 84 FR 59032 at 59043, 59045 (paraphrase): the indicator follows the FR Y-15 method and measures average funding dependency over the prior 12 months.

**Reporting treatment.** FR 2052a (L316): "Average weighted short-term wholesale funding is defined in 12 CFR 252.2." Daily reporting starts for Category III at $75bn or more, and may stay monthly "until the first day of the second calendar quarter after" the crossing (L482-487); a decrease to monthly takes effect immediately on the first day of the quarter.

**Analysis.** Analysis. The tier is a legal status set by filed data, so a daily estimate cannot flip it. The firm should still see a crossing coming, given the roughly 15-point ratio sensitivity in methodology §10. Pending change: the Board's Dec. 10, 2026 final GSIB surcharge/FR Y-15 rule (effective Jan. 1, 2028; release says it is substantially similar to the March 2026 proposal, 91 FR 14908, which referred to aligning the STWF calculation with the tailoring indicator) may change FR Y-15 reporting. Its effect on Schedule G and the tailoring indicator is not yet verified.

**Open items.** Verify the 12 CFR 252.2 definition text (fetch failed). Review the Dec. 10, 2026 final rule text for changes to FR Y-15 Schedule G/N or the wSTWF averaging that feeds 249.3. Confirm the FR Y-15 filing dates used to time the transitions.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); SR 20-2, Frequently Asked Questions on the Tailoring Rules, Attachment B Q1, Q2.b, Q8, Q9 (tier 4, January 13, 2020, revised August 11, 2020, verified Y); Tailoring final rule preamble, 84 FR 59032 (Nov. 1, 2019), wSTWF discussion pp. 59043, 59045 (tier 3, effective 2019-12-31, verified Y (partial; paraphrase only)); 12 CFR 252.5 (eCFR; tool extract, verbatim phrases) (tier 2, up to date as of 12/09/2026 (retrieved 2026-12-12), verified Y (extract)); 12 CFR 252.2 definition of average weighted short-term wholesale funding (tier 2, n/a, verified N (fetch failed)); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); Board/agency press release: final capital rules and final systemic risk (GSIB surcharge / FR Y-15) rule, effective 2028-01-01 (tier 4 (press release; final rule text not reviewed), 2026-12-10, verified Y (release only)); Proposed rule, GSIB surcharge and FR Y-15 revisions, 91 FR 14908 (Mar. 27, 2026), Docket 1889 (tier 3 (proposed rule; not law), 2026-03-27, verified Y (partial)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 19, passed 14, not re-performed 3

- **F-A-06** (Low; status after re-check: Resolved). Issue: 91 FR 14908 is tagged 'Tier 6 (proposal)'; the permitted-evidence table has Tiers 1-5 and places proposed rules in Tier 3. Required action: Retag as Tier 3 (proposal). Counsel (Corrected): 91 FR 14908 retagged from Tier 6 to 'Tier 3 (proposed rule; not law)' in the entry and the consolidated sources table. Re-check note: 91 FR 14908 retagged Tier 3 (proposed rule; not law) in entry and sources table.
- **F-A-08** (Low; status after re-check: Resolved). Issue: 252.5 relied on via an eCFR extract up to date as of 10/23/2026, which predates later Title 12 amendments; the 'at least quarterly' words were not confirmed verbatim. Substance not contradicted. Required action: Re-check 252.5 against the current eCFR and give its as-of date; mark the quote as extract. Counsel (Corrected): Re-checked 252.5 on the current eCFR (up to date as of 12/09/2026) and replaced the paraphrase with a verbatim extract of 252.5(a)(1) including 'at least quarterly'; source as-of updated. Substance unchanged. Re-check note: Re-retrieved https://www.ecfr.gov/current/title-12/part-252/section-252.5 (up to date as of 12/09/2026): (a)(1) text 'A U.S. bank holding company with average total consolidated assets of $100 billion or more must determine its category' ... 'described in paragraphs (b) through (e) of this section at least quarterly.' Matches counsel's extract.

### Q-011: wSTWF (materiality Medium)

**Question.** How should FR Y-15 maturity columns be assigned where FR 2052a buckets do not line up: (i) item 1.d (firm short positions involving level 2B or non-HQLA) has no column split in Appendix VII; should each record take its own residual-maturity column weight or the Column A weight (25%) for all amounts, and are shorts maturing beyond one year in scope; (ii) the "180 - 270 Days" bucket straddles column C (91 to 180 days) and column D (181 to 365 days)?

**Why it matters.** Item 1.d at 25% for all amounts overstates wSTWF versus column weights of 10% / 0%; assigning 180-270 Days wholly to column D understates the day-180 slice (column C weights 0% to 50% versus column D 0% to 25%). Size not recorded; wSTWF $61.4bn.

**Provisions in tension.** 12 CFR 217.406(b)(1) Table 1 and (b)(3) (eCFR, verified per spec 03 §13); FR 2052a Appendix VII T9; Appendix IV-a. | fr2052a.txt L8312-8315: "Staff of the Board of Governors of the Federal Reserve System (Board) has developed this document to assist reporting firms that must file Schedule G or N (STWF Indicator) of the FR Y‐15"

**Current engine treatment.** D-58: all item 1.d amounts get the Category 1 weight 0.25 and amounts beyond one year are reported (STWF_1D_BEYOND_1Y). Spec 03 §13 instead says the engine applies each record's Category 1 column weight [JUDGMENT]; the two repo statements disagree, and D-58 labels item 1.d "brokered sweep deposits" whereas spec 03 maps 1.d to firm short positions. 180-270 Days assigned wholly to column D [JUDGMENT].

**Alternatives.** (a) Weight item 1.d by residual maturity column and exclude maturities over one year. (b) Split the 180-270 Days bucket pro rata or assign it to column C (conservative).

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: the rule weights and form layout were verified, but the FR Y-15 Schedule G line instructions for item 1.d could not be retrieved.

**Short answer.** (i) Weight item 1.d by each record's remaining-maturity column. §217.406 assumes maturity under 12 CFR 249.31, the Table 1 columns are by remaining maturity with column A including "no maturity", and the FR Y-15 form has item 1.d cells in all four columns. Shorts with no maturity therefore go to column A (25%). Short positions have no one-year qualifier in §217.406(b)(2)(iv), but Table 1 has no column beyond 365 days, so amounts maturing beyond one year carry no weight. (ii) Day 180 falls in column C (91 to 180 days), so assigning the whole "180 - 270 Days" bucket to column D understates the day-180 slice.

**Recommended position.** Recommendation: reconcile D-58 with spec 03 §13 by adopting column-by-remaining-maturity for item 1.d, with Open or no maturity in column A and beyond 365 days reported but unweighted. Fix the D-58 label: item 1.d is firm short positions; brokered retail deposits and sweeps are item 1.b. For the 180-270 bucket, use exact dates where the source has them. If not, for the EWS estimate assign the bucket to column C (conservative) or report a C-versus-D range. The filed FR Y-15 should be built from exact maturities. Alternative: D-58's all-column-A approach is conservative and acceptable for an EWS proxy if labelled as such.

**Engine assessment detail.** CHANGE: make D-58 and spec 03 §13 consistent (recommended: per-record column under 249.31, Open to column A, beyond 365 days unweighted), correct the D-58 item label, and either split the 180-270 bucket on exact dates or assign it to column C for the EWS estimate.

**Rule text.** 12 CFR 217.406(b)(2)(iv) (eCFR extract): "The fair value of an asset as determined under GAAP that the bank holding company must return under a short position" (to the extent not level 1 or 2A); no "remaining maturity of 1 year or less" qualifier, which appears only in (b)(2)(i) to (iii). (b)(3): firms "must assume that each asset or transaction described in paragraph (b)(2)" "matures in accordance with the criteria set forth in 12 CFR 249.31." Table 1 columns: "Remaining maturity of 30 days of less or no maturity" (sic), "31 to 90 days", "91 to 180 days", "181 to 365 days"; Category 1 weights 25%, 10%, 0%, 0%.

**Agency reading.** None found. The FR Y-15 Schedule G instructions were not retrievable [UNVERIFIED - confirm at FR Y-15 instructions, Schedule G item 1.d].

**Reporting treatment.** FR Y-15 form, Schedule G: columns A-D "Remaining Maturity of 30 Days or Less" to "181 to 365 Days"; item 1.d "Firm short positions involving level 2B liquid assets or non-HQLA" has cells in all four columns. App VII T9 for item 1.d (fr2052a.txt L8559-8570): PID O.S.8, "Maturity Bucket #", meaning no column split. Other App VII tables use "Column C: 91 to 180 days" and "Column D: 181 days to 1 yr" (L8345-8346). App IV-a bucket "180 - 270 Days" (L4652).

**Analysis.** Analysis. App VII's '#' means the bucket is not a filter; it does not direct column A. With weights of 25/10/0/0, all-column-A overstates wSTWF for shorts sourced with term. For (ii), the column C weight is 0 for Category 1 but 10-50% for Categories 2-4, so the understatement is concentrated in secured and financial-sector funding.

**Open items.** Retrieve the FR Y-15 Schedule G instructions for items 1.d and the column definitions. Quantify the 180-270 bucket by category. Check whether the Dec. 10, 2026 FR Y-15 final rule changes Schedule G. Confirm the current FR Y-15 form version (the copy located shows OMB expiry 12/31/2025).

Sources: 12 CFR 217.406 (eCFR; tool extract with short verbatim phrases) (tier 2, up to date as of 10/07/2026 (stored copy retrieved 2026-10-11); spec 03 records 12/09/2026 with no change since 2017, verified Y (extract; sub-paragraph pinpoints from extract)); FR Y-15 reporting form, Schedule G (OMB 7100-0352, approval expires 12/31/2025; Schedule G page edition 03/2017) (tier 5, form edition 12/2022, verified Y (form captions and cells only)); FR Y-15 instructions, Schedule G line items (tier 5, September 2021 version located; Schedule G text not reached, verified N (Schedule G not retrievable)); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); Board/agency press release: final capital rules and final systemic risk (GSIB surcharge / FR Y-15) rule, effective 2028-01-01 (tier 4 (press release; final rule text not reviewed), 2026-12-10, verified Y (release only)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 13, passed 12, not re-performed 1

No findings.

### Q-012: wSTWF (materiality Medium)

**Question.** For FR Y-15 items 2.b and 3.b (covered asset exchanges), is it correct to source covered asset exchanges only from I.S.4 (App VII T17) plus the O.S.4 "Level 1 Received" against level 2A case (T13), and to treat all other O.S.4 records and I.S.4 "Level 1 Pledged" / "Level 2a Pledged" records as Appendix V #2 duplicates or non-covered exchanges?

**Why it matters.** A collateral swap counted from both sides would double its wSTWF contribution; one omitted would understate it. Size not recorded.

**Provisions in tension.** FR Y-15 Schedule G items 2.b, 3.b; 12 CFR 217.406 Table 1 Category 2 and 3; FR 2052a Appendix V item 2; Appendix VII T13, T17. | fr2052a.txt L8315-8316: "This mapping document is not a part of any regulation nor a component of official guidance related to the FR 2052a"

**Current engine treatment.** SUPP-STWF-001 to -003: O.S.4 other than Level 1 Received against L2A is a duplicate of I.S.4; I.S.4 Level 1 Pledged is never covered; Level 2a Pledged receiving L1 is item 2.b via the O.S.4 report; Level 2a Pledged receiving L2A or lower is not covered.

**Alternatives.** (a) Source all covered asset exchanges from one table only (I.S.4) to avoid relying on the O.S.4 side. (b) Treat Level 2a Pledged receiving L1 from the I.S.4 record directly.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the logic follows the verified definition and product field rules; the 217.401 definition was retrieved as an extract (paragraph letter not verified) and App VII is discretionary.

**Short answer.** Yes. A covered asset exchange is one where the firm has provided a lower-category asset and received a higher-category asset. The weighted amount is the asset the firm must return. Sourcing item 2.b from O.S.4 "Level 1 Received" against level 2A collateral (App VII T13) and item 3.b from I.S.4 "Level 2b Pledged" or "Non-HQLA Pledged" (T17) counts each swap once. Treating the other O.S.4 records as the I.S.4 duplicates (App V item 2), and I.S.4 "Level 1 Pledged" and "Level 2a Pledged" receiving level 2A or lower as non-covered, matches the definition.

**Recommended position.** Keep SUPP-STWF-001 to 003. Add a reconciliation control: each I.S.4 swap should have a matching O.S.4 record, and the 2.b amount from O.S.4 Maturity Amount should equal the I.S.4 Collateral Value of the same swap. Alternative (b), sourcing 2.b from I.S.4 "Level 2a Pledged" receiving level 1, is equivalent in amount and would remove the dependence on the O.S.4 side. Either is acceptable if documented.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 217.401 'Covered asset exchange' (eCFR extract, paragraph (f) not verified): "a transaction in which a bank holding company has provided assets of a given liquidity category" in exchange for assets of a higher liquidity category (level 1, 2A, 2B, non-HQLA in descending order); "Covered asset exchanges do not include secured funding transactions." 217.406(b)(2)(iii): assets the firm must return under a covered asset exchange with remaining maturity of 1 year or less, at fair value (extract). Table 1: Category 2 includes covered asset exchanges of level 1 for level 2A; Category 3 includes other covered asset exchanges.

**Agency reading.** None found.

**Reporting treatment.** O.S.4 (L2169-2177): report "based on the collateral pledged"; Collateral Class per assets pledged; "Report the fair value of assets received in the [Maturity Amount] field"; Sub-Product identifies collateral received. I.S.4 (L1700-1708): Collateral Class per assets received; fair value of assets received in [Collateral Value]; Sub-Product identifies collateral pledged. App VII T13 (L8676-8690): O.S.4, Sub-Product "Level 1 Received", Collateral Class Level 2A. T17 (L8781-8800): I.S.4, "Level 2b Pledged, Non-HQLA Pledged", Collateral Value. App V item 2 (L4760-4761): collateral swaps reported in both tables.

**Analysis.** Analysis. In T13 the O.S.4 Maturity Amount and in T17 the I.S.4 Collateral Value both measure the received asset, which is what the firm must return. So the two sources are consistent, and the duplicate exclusions avoid double counting.

**Open items.** Confirm the 217.401 paragraph letter on eCFR. Confirm that remaining maturity of 1 year or less is applied to covered asset exchanges in the engine.

Sources: 12 CFR 217.401(f) 'Covered asset exchange' (eCFR; tool extract) (tier 2, up to date as of 12/09/2026, verified Y (extract; paragraph letter not verified)); 12 CFR 217.406 (eCFR; tool extract with short verbatim phrases) (tier 2, up to date as of 10/07/2026 (stored copy retrieved 2026-10-11); spec 03 records 12/09/2026 with no change since 2017, verified Y (extract; sub-paragraph pinpoints from extract)); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 10, passed 10, not re-performed 0

No findings.

### Q-013: wSTWF (materiality Low)

**Question.** Appendix VII appears incomplete or ambiguous in four places: item 4 omits O.S.3 (dollar rolls) for non-HQLA collateral; O.W.8 commercial paper is absent from items 1.a / 2.a / 3.a and appears only in 3.c; T5 carries a row "CID | Matches Counterparty" although CID is not an FR 2052a field; T22 has a blank Collateral Value cell. How should each be read for Schedule G?

**Why it matters.** Small classification effects on wSTWF (weights 25% to 100%). Size not recorded.

**Provisions in tension.** FR 2052a Appendix VII T5, T22, T23, T1 to T3, T19; FR Y-15 Schedule G. | fr2052a.txt L8446: "Matches Counterparty"

**Current engine treatment.** CID row treated as a consistency check, not a filter [JUDGMENT]; T22 blank cell treated as "#" like sibling O.D tables [JUDGMENT] (both visually verified against the PDF); O.S.3 and O.W.8 mapped as Appendix VII states (spec 03 §13).

**Alternatives.** (a) Map O.S.3 against non-HQLA into item 4 by analogy with items 1 to 3. (b) Map secured O.W.8 by collateral level. (c) Treat T22 as requiring a populated Collateral Value.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: the rule categories are verified; (a) is a recommended reading because the rule definition does not address dollar rolls, and the App VII omissions have no agency explanation.

**Short answer.** Read each gap against 217.406, because Appendix VII is discretionary. (a) Recommended reading: include an O.S.3 dollar roll secured by non-HQLA and maturing within one year in item 4 (Category 4); this is not settled by the rule, because the secured funding transaction definition (249.3, adopted by 217.401) requires a lien and lists repos, securities lending, other secured loans and FRB borrowings, and does not mention dollar rolls or TBA. The alternative is that a dollar roll is not a secured funding transaction and falls outside short-term wholesale funding. (b) O.W.8 commercial paper is unsecured wholesale funding; App VII places it in item 3.c (financial sector), which is conservative where holders are unknown, so mapping by collateral level does not arise. (c) Treating the T5 'CID' row as a consistency check and (d) the blank T22 cell as '#' are reasonable.

**Recommended position.** Recommendation (conservative reading, not settled law): add O.S.3 with non-HQLA collateral and remaining maturity of 1 year or less to item 4, by analogy with items 1.a to 3.a, which do list O.S.3, and on the basis that the FR 2052a classifies O.S.3 within secured outflows (expected population nil, because dollar rolls are typically agency MBS). Alternative reading: a dollar roll that does not create a cash obligation secured by a lien is not a 'secured funding transaction' under 249.3 / 217.401 and is excluded from short-term wholesale funding; this would also question O.S.3 in items 1.a to 3.a. Record the choice as a policy position and confirm it. Keep O.W.8 in 3.c unless the firm can evidence non-financial holders, in which case 1.c is the rule-consistent placement; document the choice. Keep the CID and T22 judgments, which were visually verified against the PDF.

**Engine assessment detail.** CHANGE (on a recommended, conservative reading): map O.S.3 records with non-HQLA collateral and remaining maturity of 1 year or less into item 4 (Category 4), and record the policy position and the alternative reading; keep the O.W.8, CID and T22 treatments, documented.

**Rule text.** 12 CFR 217.406(b)(2)(i) (eCFR, up to date as of 12/09/2026; extract): "each secured funding transaction, other than an operational deposit, with a remaining maturity of 1 year or less". Table 1 Category 4: "Any other component of short-term wholesale funding." (extract), 100/75/50/25%. Category 1 includes unsecured wholesale funding from non-financial-sector counterparties; Category 3 includes unsecured wholesale funding not in Category 1. 12 CFR 217.401: "Secured funding transaction has the meaning set forth in [12 CFR 249.3]" (extract). 12 CFR 249.3: "Secured funding transaction means any funding transaction that is subject to a legally binding agreement that gives rise to a cash obligation of the Board-regulated institution to a wholesale customer or counterparty that is secured under applicable law by a lien on securities or loans provided by the Board-regulated institution ... Secured funding transactions include repurchase transactions, securities lending transactions, other secured loans, and borrowings from a Federal Reserve Bank." (part249.txt L927-934).

**Agency reading.** None found.

**Reporting treatment.** App VII T23 item 4 O.S PIDs (fr2052a.txt L8960): "O.S.1, 2, 5, 6, 7 and 11" (O.S.3 absent), whereas items 1.a/2.a/3.a list "O.S.1, 2, 3, 5, 6, 7 and 11". T19 item 3.c (L8843-8850): PID "O.W.1-19"; Counterparty "For O.W.1 - 8, 11 - 16: #". T5 (L8445): "CID | Matches Counterparty". App VII preamble (L8315-8317): not part of any regulation or official guidance; use at discretion. O.S.3 (L2143-2146): "transactions using TBA contracts with the intent of financing a security or pool of collateral", where the firm "has agreed to sell the TBA contract and buy it back at a later date"; this is a reporting classification within the Outflows-Secured table, not a rule definition.

**Analysis.** Analysis. The omission of O.S.3 from item 4 looks like a drafting gap rather than an exclusion, because item 4 is the residual ('Any other component of short-term wholesale funding') and items 1.a to 3.a include O.S.3. Whether a dollar roll is secured funding at all is a separate question: 249.3 requires a lien-secured cash obligation and its list does not name dollar rolls; App VII's own inclusion of O.S.3 in items 1.a to 3.a suggests staff treat it as secured funding, but App VII is discretionary. Including it is the conservative choice. For CP, the issuer usually cannot see the end holders, so the financial-sector placement avoids understating.

**Open items.** Confirm with the supervisory team that dollar rolls (O.S.3) are treated as secured funding transactions for 217.406, that O.S.3 non-HQLA belongs in item 4, and whether an updated App VII is planned.

Sources: 12 CFR 217.406 (eCFR; tool extract with short verbatim phrases) (tier 2, up to date as of 12/09/2026 (re-retrieved 2026-12-12), verified Y (extract; sub-paragraph pinpoints from extract)); 12 CFR 217.401 (eCFR; tool extract): cross-reference of 'secured funding transaction' to 12 CFR 249.3 (tier 2, up to date as of 12/09/2026, verified Y (extract)); 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendices I-VIII (OMB 7100-0361, approval expires 2028-02-29) (tier 5, 2025-02-26, verified Y); FR Y-15 reporting form, Schedule G (OMB 7100-0352, approval expires 12/31/2025; Schedule G page edition 03/2017) (tier 5, form edition 12/2022, verified Y (form captions and cells only)); liquidity-ews docs/decisions.md and docs/spec/03_nsfr_rules.md (engine treatment, not authority) (tier n/a (engine record), 2026-12-12, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 12, passed 10, not re-performed 0

- **F-A-04** (Medium; status after re-check: Resolved). Issue: Summary says map O.S.3 non-HQLA into item 4 'per the rule' and short answer states 'A dollar roll is secured funding'. The rule definition of secured funding transaction requires a lien and lists repos, securities lending, other secured loans and FRB borrowings; it does not mention dollar rolls/TBA. The classification comes from the FR 2052a O.S table and App VII, so this is a recommended reading presented as rule-based. Required action: Label the O.S.3 to item 4 mapping as a recommended reading, state the alternative (not secured funding under the rule definition), and drop 'per the rule' unless 217.401 text is retrieved that supports it. Counsel (Corrected): O.S.3-to-item-4 mapping relabelled as a recommended conservative reading; dropped 'per the rule' and 'A dollar roll is secured funding'; stated the alternative (dollar roll not a lien-secured 'secured funding transaction', so outside wSTWF). Retrieved 217.401, which adopts the 249.3 definition and does not mention dollar rolls/TBA. Re-check note: O.S.3 to item 4 now labeled a recommended conservative reading with alternative stated; 'per the rule' removed. Re-retrieved eCFR 217.401 (up to date as of 12/09/2026): 'Secured funding transaction has the meaning set forth in 12 CFR 249.3'. 249.3 quote matches part249.txt L927-934. App VII items 1.a, 2.a, 3.a list O.S.3 (fr2052a.txt L8361, L8621, L8729); item 4 T23 omits it (L8960).
- **F-A-05** (Low; status after re-check: Resolved). Issue: Category 4 shown in quotation marks as 'any other short-term wholesale funding component'; eCFR reads 'Any other component of short-term wholesale funding.' Meaning unchanged. Required action: Quote verbatim or remove quotation marks. Counsel (Corrected): Category 4 now quoted verbatim as 'Any other component of short-term wholesale funding.' and 217.406 source re-dated to the 12/09/2026 eCFR. Re-check note: Category 4 now quoted 'Any other component of short-term wholesale funding.'; matches eCFR 217.406 Table 1 (up to date as of 12/09/2026, retrieved 2026-12-12). New 217.406(b)(2)(i) quote also confirmed verbatim.

### Q-014: LCR - HQLA (materiality Low)

**Question.** Is the Regulation D reserve balance requirement (currently configured as zero) correctly deducted from the level 1 and adjusted level 1 amounts even though the Appendix VI formula has no such term; and are I.A.4 restricted reserve balances and the "Currency and Coin" sub-product of I.A.3 / I.A.4 correctly excluded from level 1, with I.A.3 term deposits maturing within 30 days treated as §249.33(d)(1) inflows rather than HQLA?

**Why it matters.** A non-zero reserve requirement reduces L1 one-for-one; including restricted balances or currency and coin would raise HQLA. Size not recorded (requirement configured at zero).

**Provisions in tension.** 12 CFR 249.21(b)(1), (f)(1); 249.20(a)(1); 249.3 "Reserve Bank balances"; FR 2052a Appendix VI tables (1), (109). | part249.txt L1306-1308: "The level 1 liquid asset amount equals the fair value of all level 1 liquid assets held by the Board-regulated institution as of the calculation date that are eligible HQLA, less the amount of the reserve balance requirement under section 204.5 of Regulation D (12 CFR 204.5)." | part249.txt L1132: "(1) Reserve Bank balances;"

**Current engine treatment.** Reserve requirement taken from config (firm.yaml) and deducted from L1 and aL1 (spec 02 §3.6, §15.1; methodology §2). I.A.4 and Currency and Coin not level 1 (SUPP-LCR-019; App VI table 1 maps I.A.3 only); term reserve deposits within 30 days mapped as inflows per App VI (109).

**Alternatives.** (a) Follow App VI (no deduction). (b) Currency and coin held is level 1 cash. (c) Term deposits withdrawable on demand are level 1 HQLA rather than inflows.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** High: verified rule and instruction text; only the double-count point is analysis, and it follows directly from the I.A.3 definition.

**Short answer.** Partly. The rule does require the Regulation D reserve balance requirement to be subtracted from the level 1 and adjusted level 1 amounts, but the FR 2052a defines I.A.3 as already net of that requirement, so a second deduction in the engine would double count if the requirement were ever non-zero. Excluding I.A.4 restricted balances and Currency and Coin from level 1 is correct (neither is a 249.20(a) asset), and treating I.A.3 term deposits that are not withdrawable on demand or pledgeable as 249.33(d)(1) inflows is consistent with the 'Reserve Bank balances' definition.

**Recommended position.** Recommendation: keep the 249.21(b)(1)/(f)(1) deduction as a configurable input but apply it only if the I.A.3 input is gross; for standard FR 2052a input (I.A.3 net per its definition) set the engine deduction to zero and record that the deduction is embedded in I.A.3. Today the Regulation D ratios are 0 percent, so there is no ratio effect. Keep I.A.4 and Currency and Coin out of HQLA; keep non-withdrawable term deposits maturing within 30 days as (d)(1) inflows. Alternative reading (engine as is): deduct from config regardless; defensible only if config is documented as 'zero unless I.A.3 is reported gross'.

**Engine assessment detail.** CHANGE: set the engine's Regulation D deduction to apply only when I.A.3 is supplied gross (default zero for FR 2052a input), and record why; keep the other treatments. No effect at current 0 percent ratios.

**Rule text.** 12 CFR 249.21(b)(1) (part249.txt L1306-1308): "The level 1 liquid asset amount equals the fair value of all level 1 liquid assets held by the Board-regulated institution as of the calculation date that are eligible HQLA, less the amount of the reserve balance requirement under section 204.5 of Regulation D (12 CFR 204.5)." 249.21(f)(1) repeats the deduction for the adjusted level 1 amount. 249.3 'Reserve Bank balances' (L860-880) includes (4) term deposits only if they "Explicitly and contractually permit such term deposits to be withdrawn upon demand" or may be pledged for Reserve Bank advances. 249.20(a) lists Reserve Bank balances and foreign withdrawable reserves; it lists no currency or coin category. 12 CFR 204.4(f) (eCFR 2026-12-09): reserve requirement ratios are 0 percent for all categories.

**Agency reading.** None found that addresses the deduction mechanics. LCR FAQ 8 (rescinded 2026-02-10, still posted) addresses foreign withdrawable reserves only. LCR preamble (79 FR 61440) discussion of Reserve Bank balances not retrievable.

**Reporting treatment.** FR 2052a I.A.3 (L1415-1418): "reserve bank balances maintained at a Federal Reserve Bank, less the reserve balance requirement as defined in section 204.5(a)(1) of Regulation D"; withdrawable or pledgeable term deposits are reported Open. I.A.4 covers balances "not immediately withdrawable and currency and banknotes". App VI table (1) maps I.A.1-3 with Sub-Product "Not Currency and Coin" and Open for I.A.3; table (109) maps maturing I.A.3 to 249.33(d)(1).

**Analysis.** Analysis: App VI has no deduction term because the instruction builds the deduction into I.A.3. Applying the config deduction on top would subtract it twice. Under 204.5, vault cash counts toward reserve requirements, but the LCR level 1 list does not include currency, so its exclusion follows the rule text. Non-withdrawable term deposits fall outside the 'Reserve Bank balances' definition and are payments from a central bank, so (d)(1) 100% applies if they mature within 30 days.

**Open items.** Confirm the firm reports I.A.3 net as instructed. Monitor Regulation D (eCFR notes an amendment at 91 FR 74070, 2026-11-18; content not reviewed).

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); 12 CFR 204.4(f) reserve requirement ratios (eCFR) (tier 2, up to date as of 2026-12-09, verified Y); 12 CFR 204.5 maintenance of required reserves (eCFR) (tier 2, up to date as of 2026-12-09, verified Y); Federal Reserve, Liquidity Coverage Ratio FAQs (agencies rescinded the public LCR FAQs on 2026-02-10; page still posted; content read via fetch summary, short quotes only) (tier 4, page updated 2026-02-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 11, passed 10, not re-performed 1

No findings.

### Q-015: LCR - HQLA (materiality Medium)

**Question.** For the §249.21(f) unwind, (i) may collateralized derivative transactions be left out of the adjusted level amounts because S.DC carries no maturity field, (ii) is App VI right to treat cash returned under secured lending as level 1 and to apply Treasury Control = Y on secured funding unwinds, and (iii) does "will provide an asset that is eligible HQLA" require both legs to be eligible HQLA after unwind?

**Why it matters.** The adjusted excess feeds the Level 2 caps. On generated data the 40% / 15% caps do not bind with or without derivatives (L2 about 33% of HQLA), so no ratio effect today; a firm nearer the caps could be affected.

**Provisions in tension.** 12 CFR 249.21(f)(1)-(3), (g)-(i); FR 2052a Appendix VI tables (7)-(9). | part249.txt L1351-1355: "secured lending transaction, asset exchange, or collateralized derivatives transaction that matures within 30 calendar days of the calculation date where the Board-regulated institution will provide an asset that is eligible HQLA and the counterparty will provide an asset that will be eligible HQLA"

**Current engine treatment.** Unwind covers secured funding, secured lending and asset exchanges within 30 days via App VI tables 7 to 9; collateralized derivatives not unwound, reported daily as UNWIND_NO_DERIVATIVES (D-47; spec 02 §15.3). CSV follows App VI on cash and Treasury Control.

**Alternatives.** (a) Unwind derivative collateral using a proxy maturity (e.g. call-on-demand VM treated as within 30 days). (b) Apply the rule's both-legs-eligible test instead of App VI's Treasury Control filter.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: rule text is clear that derivatives are in scope; the proxy and materiality judgment are analysis.

**Short answer.** (i) Leaving collateralized derivative transactions out of the unwind is a departure from 249.21(f), which names them expressly; it is acceptable only as a documented approximation while the level 2 caps are far from binding. (ii) App VI's treatment of cash returned under secured lending as level 1 and its Treasury Control = Y filter are reasonable proxies for the rule's eligible-HQLA test. (iii) Yes: the rule requires that the institution's leg be eligible HQLA and the counterparty's leg be (or will be) eligible HQLA.

**Recommended position.** Recommendation: record a policy position that derivative-collateral unwinds are omitted because S.DC has no maturity field, with a quantified sensitivity (e.g. treat call-on-demand variation margin as maturing within 30 days) run whenever level 2 assets exceed a set trigger (for example 35 percent of HQLA) and reported to the liquidity function. If the caps approach binding, implement the proxy. Keep App VI's cash-as-level-1 and Treasury Control treatments.

**Engine assessment detail.** DOCUMENT: approximation defensible only with a recorded position, a cap-proximity trigger and a sensitivity run.

**Rule text.** 12 CFR 249.21(f)(1) (part249.txt L1356-1363): adjusted level 1 is level 1 assets that "would be held by the Board-regulated institution upon the unwind of any secured funding transaction (other than a collateralized deposit), secured lending transaction, asset exchange, or collateralized derivatives transaction that matures within 30 calendar days of the calculation date where the Board-regulated institution will provide an asset that is eligible HQLA and the counterparty will provide an asset that will be eligible HQLA". (f)(2)-(3) repeat this for level 2A (85%) and 2B (50%); (g)-(i) build the adjusted excess with the 0.6667 and 0.1765 factors.

**Agency reading.** None found (LCR preamble discussion of the unwind not retrievable; LCR FAQs do not address it).

**Reporting treatment.** App VI tables (7) secured lending unwind (I.S.1, 2, 3, 5, 6), (8) secured funding unwind (O.S.1, 2, 3, 5, 6, 7, 11) and (9) asset exchange unwind (I.S.4), each requiring Maturity Bucket <= 30 days, Collateral Class HQLA and Treasury Control Y. No App VI table covers collateralized derivative unwinds.

**Analysis.** Analysis: the both-legs test is explicit, and Treasury Control (which flags the 249.22 operational requirements other than unencumbrance) is the best available field to test 'eligible HQLA'. Cash returned at maturity of a reverse repo would sit in Reserve Bank balances, so treating it as level 1 is consistent. Derivative collateral is harder: variation margin is typically returnable on demand, so much of it arguably 'matures' within 30 days; omitting it can understate or overstate the adjusted excess depending on direction. With level 2 at about 33 percent of HQLA the 40 percent cap is not binding, so no ratio effect today.

**Open items.** Confirm with the Federal Reserve how firms are expected to unwind collateralized derivative transactions given the absence of an App VI table and a maturity field.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-016: LCR - HQLA (materiality Medium)

**Question.** Are securities bought but not yet settled (I.A.5) and forward purchases (I.A.6) correctly excluded from HQLA until settlement because they are not "held ... as of the calculation date", and is it correct not to treat the cash settlement leg of a regular-way purchase as a §249.32(l) other contractual outflow?

**Why it matters.** If the settlement cash leg were a §249.32(l) outflow at 100%, TNCO would rise by the unsettled purchase book; the repo flags that a material unsettled purchase book would warrant review. Size not recorded.

**Provisions in tension.** 12 CFR 249.21(b); 249.32(l); FR 2052a Appendix V item 9; I.A.5, I.A.6. | part249.txt L1306-1307: "the fair value of all level 1 liquid assets held by the Board-regulated institution as of the calculation date that are eligible HQLA" | part249.txt L2239-2243: "100 percent of funding or amounts, with the exception of operating expenses of the Board-regulated institution (such as rents, salaries, utilities, and other similar payments), payable by the Board-regulated institution to counterparties under legally binding agreements that are not otherwise specified in this section."

**Current engine treatment.** Not HQLA before settlement and settlement cash leg not a §249.32(l) outflow; forward purchases inside O.O.20 / I.O.7 (D-52; SUPP-LCR-020, flagged).

**Alternatives.** (a) Regular-way purchases count as HQLA on trade date with the cash leg as an outflow. (b) The cash leg is a §249.32(l) outflow even if the security is not HQLA.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: rule is silent on trade-date versus settlement-date; the non-HQLA case is interpretive.

**Short answer.** Excluding I.A.5 and I.A.6 securities from HQLA until settlement is a defensible reading of 'held ... as of the calculation date' and matches App VI, which maps neither product to HQLA. Not treating the regular-way settlement cash leg as a 249.32(l) outflow is consistent with App VI for HQLA purchases (cash leaves, HQLA arrives), but for purchases of non-HQLA securities the rule's (l) catch-all text arguably reaches the settlement payment, so this is not settled.

**Recommended position.** Recommendation: record a policy position that (a) unsettled purchases are not HQLA until settlement; (b) for unsettled regular-way purchases of HQLA, no (l) outflow (the cash still counted in HQLA is replaced by an HQLA asset); (c) for unsettled purchases of non-HQLA securities settling within 30 days, either apply (l) at 100% (more conservative, recommended) or monitor the amount daily and report it with the LCR. Forward purchases stay inside O.O.20 / I.O.7 per App V item 9. Alternative reading: the engine's current no-outflow treatment for all purchases, following App VI.

**Engine assessment detail.** DOCUMENT: record the position and quantify unsettled non-HQLA purchases; consider adding a (l) outflow for them.

**Rule text.** 12 CFR 249.21(b)(1) (L1306-1307): "the fair value of all level 1 liquid assets held by the Board-regulated institution as of the calculation date that are eligible HQLA". 249.32(l) (L2239-2243): "100 percent of funding or amounts, with the exception of operating expenses ... payable by the Board-regulated institution to counterparties under legally binding agreements that are not otherwise specified in this section." For comparison, the NSFR gives a zero percent ASF factor to "A trade date payable that results from a purchase by the Board-regulated institution of a financial instrument" (249.104(e)(1), L3127-3130), showing the rule elsewhere recognizes the trade-date payable.

**Agency reading.** None found (LCR preamble not retrievable on this point).

**Reporting treatment.** FR 2052a I.A.5 (regular-way unsettled purchases) and I.A.6 (forward purchases) report the settlement amount and date in Forward Start fields. App V item 9: forward purchases and sales within 30 days are reported under I.A.6 and O.S.8 "Unsettled (Forward)" and "both must be included in the calculation of" I.O.7 / O.O.20. App VI maps no HQLA or outflow table for I.A.5.

**Analysis.** Analysis: if the purchased security is HQLA, ignoring both the security and the cash leg leaves the HQLA stock unchanged in substance, so the omission is neutral. If the security is not HQLA, cash counted in HQLA today will leave within days with no offsetting HQLA, which is what (l) is designed to capture. The Board's own App VI omits the leg, which is evidence of reporting practice but not of the rule rate.

**Open items.** Size the unsettled non-HQLA purchase book; confirm treatment with the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 6, passed 6, not re-performed 0

No findings.

### Q-017: LCR - HQLA (materiality Medium)

**Question.** For derivative collateral received and excess / substitutable collateral: (i) is HQLA from S.DC.7/10 limited to rehypothecatable, unencumbered, Treasury Control = Y, non-cash HQLA (cash margin assumed already inside I.A.3), (ii) is S.DC.15 correctly split between a §249.22(b)(5) HQLA deduction (Treasury-controlled HQLA, App VI table 6) and a §249.32(f)(4) outflow (all other, tables 35-36), and (iii) may S.DC.16 / S.DC.18 / S.DC.20 be weighted at 100% because the firm reports them already measured (S.DC.18/20 as a single post-haircut value instead of the §249.32(f)(6) matrix)?

**Why it matters.** Getting the split wrong either double counts (deduction and outflow) or omits excess collateral; the (f)(6) matrix ranges 0% to 100%. Size not recorded.

**Provisions in tension.** 12 CFR 249.22(a)(2), (b)(1), (b)(5); 249.32(f)(4)-(6); FR 2052a Appendix VI tables (2), (6), (35)-(38). | part249.txt L1522-1526: "The Board-regulated institution must not include as eligible HQLA any assets, or HQLA resulting from transactions involving an asset that the Board-regulated institution received with rehypothecation rights, if the counterparty that provided the asset or the beneficial owner of the asset has a contractual right to withdraw the assets without an obligation to pay more than de minimis remuneration at any time during the 30 calendar days following the calculation date" | part249.txt L1918-1919: "Is not already excluded as eligible HQLA by the Board-regulated institution under § 249.22(b)(5);"

**Current engine treatment.** S.DC.7/10 non-rehypothecatable, Treasury Control = N, non-HQLA and A-0-Q cash are INFO (SUPP-LCR-006 to -009). S.DC.15 split per App VI tables 6 / 35-36; S.DC.16/18/20 at 100% (spec 02 §15.11).

**Alternatives.** (a) Cash margin received is a separate HQLA item if not swept into the reserve account. (b) Apply the §249.32(f)(6) matrix to S.DC.18/20 using collateral classes rather than the reported single value.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: verified rule text; the (f)(6) equivalence is arithmetic.

**Short answer.** Yes on all three. (i) Derivative collateral received can be HQLA only if unencumbered, rehypothecatable, meeting the operational requirements (Treasury Control Y) and not withdrawable by the counterparty, which matches App VI table (3); cash margin is captured where the cash sits (I.A.3). (ii) The S.DC.15 split follows 249.32(f)(4)(iii), which removes from the (f)(4) outflow collateral already excluded from HQLA under 249.22(b)(5). (iii) S.DC.16 is exactly the (f)(5) amount at 100%, and S.DC.18 / S.DC.20, as defined, equal the (f)(6) matrix result because each (f)(6) rate is the difference between the HQLA haircuts.

**Recommended position.** Recommendation: keep the treatment; add a data-quality control that S.DC.18 / S.DC.20 are computed with the 249.21 haircuts (L1 100%, L2A 85%, L2B 50%, non-HQLA 0%) and that S.DC.15 Treasury-controlled HQLA deducted under table (6) was in fact included in HQLA via table (3).

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.22(b)(5) (L1522-1526): no HQLA from assets received with rehypothecation rights "if the counterparty ... has a contractual right to withdraw the assets without an obligation to pay more than de minimis remuneration at any time during the 30 calendar days following the calculation date". 249.32(f)(4) (L1909-1919): 100% of excess collateral that is returnable, "Is not segregated" and "Is not already excluded as eligible HQLA by the Board-regulated institution under § 249.22(b)(5)". (f)(5) (L1921): 100% of collateral contractually required to be pledged and not yet pledged. (f)(6): e.g. (ii) 15 percent where L1 collateral may be replaced with L2A; (vi) 35 percent where L2A may be replaced with L2B; (vii) 85 percent where L2A may be replaced with non-HQLA.

**Agency reading.** None found.

**Reporting treatment.** S.DC.15 'Sleeper Collateral Deliverables' (L3039-3042): unsegregated collateral that may have to be returned because it exceeds requirements. S.DC.18 (L3058-3065): report "a single value ... representing the difference between the fair value of the collateral held and the fair value of collateral that could be received, after applying the haircut factors prescribed in the LRM Standards"; S.DC.20 same for non-derivatives. App VI: table (3) S.DC.7/10 Rehypothecatable - Unencumbered, Treasury Control Y, HQLA securities not A-0-Q; table (6) S.DC.15 HQLA, Treasury Control Y as a 249.22(b)(5) subtraction; tables (35)-(36) S.DC.15 non-HQLA/Other and HQLA with Treasury Control N under (f)(4); (37) S.DC.16 under (f)(5); (38) S.DC.18 and 20 under (f)(6).

**Analysis.** Analysis: each (f)(6) rate equals the haircut gap (1.00-0.85=15%, 1.00-0.50=50%, 0.85-0.50=35%, 0.85-0=85%, 0.50-0=50%), so a correctly computed post-haircut single value reproduces the matrix. The S.DC.15 split avoids both double counting and omission. Cash margin received is not a separate HQLA item; it is HQLA only as the Reserve Bank balance or other level 1 asset in which it is held.

**Open items.** Validate the firm's S.DC.18/20 calculation methodology against 249.32(f)(6).

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 9, passed 9, not re-performed 0

No findings.

### Q-018: LCR - HQLA (materiality Low)

**Question.** For subsidiary transferability, is it correct that only non-transferable amounts are deducted (S.L.1 from HQLA under §249.22(b)(3); S.L.7 from ASF under §249.109) while S.L.2 and S.L.8 (amounts available for transfer) are informational, and that the S.L.7 / S.L.8 definitions' references to "section 108(a)(2)" and "108(a)(1)" mean §249.109(a)(2) and (a)(1)?

**Why it matters.** Deducting the wrong product would misstate HQLA and ASF; the firm reports no subsidiaries separately (D-25), so the test is untested on data.

**Provisions in tension.** 12 CFR 249.22(b)(3)-(4); 249.109(a)-(b); FR 2052a S.L.1, S.L.2, S.L.7, S.L.8; Appendix VI table (4); Appendix VIII T114. | fr2052a.txt L3218-3220: "determined as transferrable as per section 108(a)(2) of the LRM Standards. Do not include stable funding that is determined transferrable based on the subsidiary’s own requirement (i.e., as per section 108(a)(1) of the LRM Standards)." | part249.txt L3618: "Any amount in excess of the RSF amount of the consolidated subsidiary" | part249.txt L3620: "the extent the consolidated subsidiary may transfer assets to the top-tier Board-regulated institution,"

**Current engine treatment.** S.L.1 deducted (App VI table 4); S.L.2 informational (SUPP-LCR-030); ASF = sum of tables minus S.L.7 (T114); S.L.8 informational (SUPP-NSFR-026); 108(a) read as 109(a) (spec 03 §9, §14.A.9).

**Alternatives.** (a) Compute the deduction from subsidiary-level data as max(0, ASF_sub - RSF_sub - transferable_sub) rather than relying on S.L.7. (b) The 108(a) references point to a superseded numbering that carries a different meaning.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: rule text is clear; the cross-reference reading is analysis because the NSFR preamble (to confirm the original numbering) was not retrieved.

**Short answer.** Yes. 249.22(b)(3)-(4) permit subsidiary HQLA up to the subsidiary's net cash outflows plus amounts transferable without restriction, so only the non-transferable excess (S.L.1) is deducted; S.L.2 is transferable and stays in HQLA. For the NSFR, 249.109(a) caps subsidiary ASF at its RSF plus transferable excess, so S.L.7 is deducted and S.L.8 is informational. The FR 2052a references to 'section 108(a)(1)/(a)(2)' can only sensibly mean the current 249.109(a)(1)/(a)(2), since 249.108 now deals with Covered Federal Reserve Facility Funding.

**Recommended position.** Recommendation: keep the treatment and record the 108-to-109 reading as a documented interpretation. If subsidiary-level data become available, reconcile S.L.1 / S.L.7 to max(0, sub HQLA - sub outflows - transferable) and max(0, sub ASF - sub RSF - transferable) as a control (alternative (a)), not as a replacement.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.22(b)(3)(i) (L1473-1486): eligible HQLA of a U.S. consolidated subsidiary may be included "up to: (A) The amount of net cash outflows of the U.S. consolidated subsidiary ... plus (B) Any additional amount of assets ... that would be available for transfer to the top-tier Board-regulated institution during times of stress without statutory, regulatory, contractual, or supervisory restrictions". 249.109(a) (L3609-3624): ASF of a consolidated subsidiary may be included up to "(1) The RSF amount of the consolidated subsidiary ... plus (2) Any amount in excess of the RSF amount ... to the extent the consolidated subsidiary may transfer assets to the top-tier Board-regulated institution". 249.108 (L3595) is headed "Funding related to Covered Federal Reserve Facility Funding."

**Agency reading.** None found (NSFR final rule preamble, Feb. 11, 2021, not retrieved).

**Reporting treatment.** S.L.1 (L3139-3144): subsidiary assets in excess of net outflows "not freely transferrable"; App VI table (4) subtracts S.L.1 from HQLA. S.L.2 (L3151-3156): excess HQLA transferable under 22(b)(3)(i)(B), (ii)(B) or (b)(4)(ii). S.L.7 / S.L.8 (L3197-3220) reference "section 108(a)(2)" and "108(a)(1)" of the LRM Standards.

**Analysis.** Analysis: the S.L.7/S.L.8 text describes exactly the two limbs now in 249.109(a)(1)-(2) (own RSF; transferable excess), so the references are stale numbering. Note also that the S.L.2 text lists 22(b)(3)(ii)(B) in both the included and the excluded lists, an apparent drafting slip; the rule text controls. The firm reports no subsidiaries separately (D-25), so the mechanism is untested.

**Open items.** Confirm the 108/109 cross-reference reading with the Federal Reserve reporting team; obtain subsidiary data before any subsidiary becomes a separate reporting entity.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); NSFR final rule, cited in the eCFR history of part 249 subpart K as 86 FR 9202, 9212 (Feb. 11, 2021); preamble not retrieved (tier 3, 2021-02-11, verified N); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-019: LCR - outflows (materiality Low)

**Question.** Under §249.32(f)(1)-(2) and §249.22(b)(1): is it correct that (i) only the "change in financial condition" products (O.O.12 / O.O.16) measure the (f)(1) outflow, with the notch-specific O.O.9 to O.O.11 and O.O.13 to O.O.15 informational; (ii) level 1 collateral posted on derivatives has no (f)(2) outflow; (iii) collateral posted as agent for customers' cleared trades is not "collateral ... pledged ... by the Board-regulated institution"; and (iv) CCP default fund contributions and other pledges (S.DC.11/12) and I.A.7 encumbered assets are simply not HQLA with no separate outflow?

**Why it matters.** Each classification removes an amount from outflows; a different reading would add 20% (f)(2) or 100% (f)(1) outflows. Size not recorded.

**Provisions in tension.** 12 CFR 249.32(f)(1), (f)(2); 249.22(b)(1); FR 2052a Appendix V items 11-12; Appendix VI tables (31)-(33). | part249.txt L1897-1899: "100 percent of all additional amounts of collateral the Board-regulated institution could be contractually required to pledge or to fund under the terms of any transaction as a result of a change in the Board-regulated institution's financial condition;" | part249.txt L1901-1903: "20 percent of the fair value of any collateral securing a derivative transaction pledged to a counterparty by the Board-regulated institution that is not a level 1 liquid asset;" | part249.txt L1464: "(1) The assets are not encumbered."

**Current engine treatment.** INFO rows: notch products (SUPP-LCR-027), L1 posted (SUPP-LCR-004), agent-posted (SUPP-LCR-005), CCP contributions / pledges (SUPP-LCR-011), I.A.7 (SUPP-LCR-021).

**Alternatives.** (a) Use the notch matching the firm's actual rating sensitivity for (f)(1). (b) Collateral posted as agent where the firm guarantees performance is collateral pledged by the firm.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: overall. (i), (ii) and (iv) are High on explicit rule text; (iii) is Medium, because 249.32(f)(2) does not address agency clearing and the exclusion rests on reading 'pledged ... by the Board-regulated institution' consistently with App VI (Tier 5).

**Short answer.** Yes on (i), (ii) and (iv); yes on (iii) as a recommended reading. (i) 249.32(f)(1) measures collateral due on a 'change in the institution's financial condition', which is what O.O.16 and O.O.12 report; the notch products are cumulative subsets of it. (ii) (f)(2) applies only to posted collateral 'that is not a level 1 liquid asset'. (iii) Recommended reading (Medium confidence): collateral posted as agent where the firm does not guarantee the performance of the counterparty to its customer is not collateral 'pledged ... by' the firm; (f)(2) itself does not address agency clearing, and the alternative reading brings all customer margin the firm posts into (f)(2). (iv) Default fund contributions, other CCP pledges and I.A.7 assets are encumbered and so not eligible HQLA; the rule gives them no separate outflow.

**Recommended position.** Keep the treatment, recording (iii) as a policy position. Record that collateral posted on behalf of customers is treated as pledged by the firm and in (f)(2) scope unless the firm is acting as agent and does not guarantee the performance of the counterparty to its customer (the S.DC.6 / S.DC.9 Sub-Product 2 definition), keying the exclusion to the Sub-Product 2 'Agent' flag only, as App VI table (33) does. Alternative reading: (f)(2) covers all derivative collateral the firm posts to a counterparty, whether for its own account or as agent, because the text has no agency carve-out; under that reading agent-posted non-level 1 collateral would also take 20%. The recommended reading follows the Board's App VI mapping but is not settled law; confirm with the Federal Reserve. The notch products remain inputs for internal stress testing only.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.32(f)(1) (L1897-1899): "100 percent of all additional amounts of collateral the Board-regulated institution could be contractually required to pledge or to fund under the terms of any transaction as a result of a change in the Board-regulated institution's financial condition". (f)(2) (L1901-1903): "20 percent of the fair value of any collateral securing a derivative transaction pledged to a counterparty by the Board-regulated institution that is not a level 1 liquid asset". 249.22(b)(1) (L1464): "The assets are not encumbered." 249.3 'Encumbered' (L566-575): pledged "to secure or to provide credit enhancement to any transaction".

**Agency reading.** None found.

**Reporting treatment.** App V items 11-12: O.O.13-O.O.16 and O.O.9-O.O.12 are cumulative (1 notch <= 2 notch <= 3 notch <= change in financial condition). App VI tables (31) O.O.16 and (32) O.O.12 under (f)(1); table (33) maps S.DC.5, 6, 8, 9 under (f)(2) for Collateral Class "Not level 1 HQLA" and Sub-Product2 "Not OTC - Centralized (Agent) or Exchange-traded (Agent)". S.DC.6/9 definitions (L2957-2962, L2987-2992) use Sub-Product 2 to distinguish margin posted "where the reporting entity is acting as agent and does not guarantee the performance of the counterparty to its customer" from all other margin posted on behalf of customers. No App VI table for S.DC.11, S.DC.12 or I.A.7.

**Analysis.** Analysis: using a notch product as the (f)(1) measure would understate the outflow because the rule uses the full change-in-condition amount. Encumbered assets already reduce HQLA by exclusion; adding an outflow would double count, and the rule contains no such outflow. On (iii): the (f)(2) text contains no agency language, so excluding agent-posted collateral is an interpretation consistent with the Board's App VI mapping, not an express rule exclusion.

**Open items.** Confirm with the Federal Reserve the treatment of agent-posted, non-guaranteed customer margin under 249.32(f)(2); confirm the firm's Sub-Product 2 flags correctly separate agency postings without a guarantee of the counterparty's performance to the customer from all other customer postings.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 8, not re-performed 0

- **F-B-01** (Medium; status after re-check: Resolved). Issue: Recommended policy says collateral is pledged by the firm 'where the firm guarantees the customer's performance'. FR 2052a S.DC.6/S.DC.9 Sub-Product 2 separates posting 'as agent and does not guarantee the performance of the counterparty to its customer': the guarantee runs to the customer, for the counterparty. The policy wording reverses it. Required action: Restate the policy to track the S.DC.6/9 Sub-Product 2 definition (firm guarantees the counterparty's performance to its customer), or key it to the Sub-Product 2 flag only. Counsel (Corrected): Recommended policy now tracks the S.DC.6/S.DC.9 Sub-Product 2 definition: customer margin is in (f)(2) scope unless the firm acts as agent and does not guarantee the performance of the counterparty to its customer, keyed to the Sub-Product 2 Agent flag; the reversed 'guarantees the customer's performance' wording is removed. Re-check note: Resolved. Revised recommended_position puts customer margin in (f)(2) scope 'unless the firm is acting as agent and does not guarantee the performance of the counterparty to its customer', keyed to the Sub-Product 2 'Agent' flag; reversed wording removed. Re-read fr2052a.txt L2957-2962 (S.DC.6) and L2987-2992 (S.DC.9) and table (33) L5686-5694 (Sub-Product2 'Not OTC - Centralized (Agent) or Exchange-traded (Agent)'), 2025-02-26: wording matches.
- **F-B-02** (Medium; status after re-check: Resolved). Issue: Point (iii) (agent-posted collateral is not collateral 'pledged ... by' the firm) rests on a reading: 249.32(f)(2) does not address agency clearing. The answer gives 'Yes on all four points' at High confidence and does not label (iii) as a recommended reading or state the alternative (alternative (b) in the question). Required action: Label (iii) as a recommended reading consistent with App VI, state the alternative, and give (iii) its own confidence (Medium). Counsel (Corrected): Point (iii) is relabelled a recommended reading with its own Medium confidence, the alternative (all posted derivative collateral, agent or not, in (f)(2)) is stated, and overall confidence lowered from High to Medium; a Federal Reserve confirmation item was added. Engine assessment stays AGREE. Re-check note: Resolved. (iii) is now 'a recommended reading (Medium confidence)', the alternative (all posted derivative collateral, agent or not, at 20%) is stated, overall confidence lowered to Medium, and Federal Reserve confirmation added as an open item. Re-read part249.txt L1901-1903 (eCFR 12/09/2026): (f)(2) has no agency language, consistent with the revised labeling.

### Q-020: LCR - outflows (materiality High)

**Question.** Where a secured funding or lending transaction is under-collateralised (Collateral Value < Maturity Amount), Appendix VI says to treat the excess as unsecured under §249.32(h) or §249.33(d) without a table: should the excess take the unsecured rate of the same counterparty (non-financial wholesale (h)(1)(ii)(A) 40% on the basis that secured funding is not "covered by deposit insurance"; financial (h)(2) 100%; collateralized operational deposits (h)(3)/(h)(4); retail §249.32(a); inflows (d)(1) 100% or (d)(2) 50%), and is the routed excess within the §249.30(b) maturity mismatch add-on?

**Why it matters.** Moves the uncovered part of every under-collateralised secured transaction from the secured rate (0% to 50%) to 40% to 100%; also enters the add-on. Size on the as-of date not recorded; can be switched off (route_unsecured_excess), in which case a warning reports the amount left out.

**Provisions in tension.** 12 CFR 249.32(j)(1) and (j)(2); 249.32(h)(1)-(5); 249.33(d), (f)(1); FR 2052a Appendix VI secured funding tables (65)-(81). | part249.txt L2098-2099: "Zero percent of all funds the Board-regulated institution must pay pursuant to secured funding transactions, to the extent that the funds are secured by level 1 liquid assets;" | fr2052a.txt L6375-6378: "To the extent the Collateral Value is less than the Maturity Amount, treat the Maturity Amount less the Collateral Value amount as unsecured wholesale funding under .32(h)" | part249.txt L2062-2066: "40 percent of all such funding, where: (A) Less than the entire amount is covered by deposit insurance; or (B) The funding is a brokered deposit;"

**Current engine treatment.** MIN(Maturity Amount, Collateral Value) weighted at the secured rate; excess routed by counterparty as described, all in add-on scope; switch LcrOptions.route_unsecured_excess default on (D-44; spec 02 §15.4; rate key XS-... D-110).

**Alternatives.** (a) Non-financial excess at (h)(1)(i) 20% where the counterparty's other funding is fully insured. (b) Excess of retail counterparties under §249.32(a)(5) 40% rather than the deposit rates. (c) Keep the whole transaction at the secured rate (App VI tables weight only the secured part, so this would understate).

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: rule text verified; it does not expressly address under-collateralisation, so the routing is interpretive (supported by App VI).

**Short answer.** Routing the under-collateralised excess to the unsecured category of the same counterparty is the right reading: the (j)(1) and (f)(1) rates apply only 'to the extent' the amount is secured by the stated collateral, and App VI says to treat the excess as (h) or (d). Non-financial wholesale excess at (h)(1)(ii)(A) 40% and financial excess at (h)(2) 100% are correct. But the engine puts all routed excess into the maturity mismatch add-on, and that is too broad: 249.30(b)(1) lists only (h)(1), (h)(2) and (h)(5) outflows and (c)-(f) inflows. Excess routed to 249.32(a) (retail) or to (h)(3)/(h)(4) (operational deposits) falls outside the add-on.

**Recommended position.** Recommendation: (1) Keep route_unsecured_excess on. (2) Restrict add-on inclusion of routed excess to lines routed to (h)(1), (h)(2), (h)(5), 249.33(c) or (d). (3) For retail counterparties, use 249.32(a)(5) 40% (a retail 'secured funding transaction' cannot exist, because that definition requires a wholesale counterparty, so the funding is 'funding from a retail customer' that is not a deposit), and use 249.33(c) 50% for retail lending excess. (4) Where a collateralized deposit's excess is fully insured and not brokered, (h)(1)(i) 20% may apply; otherwise 40%. (5) Correct the D-44 basis cite (249.33(f)(2) concerns asset exchanges; the basis is the 'to the extent' wording of 249.32(j)(1) and 249.33(f)(1)). Alternative reading: the excess stays part of a (j) transaction and so stays in the add-on via (j); defensible, but it does not fit the decision to apply (h) or (a) rates to it.

**Engine assessment detail.** CHANGE: exclude excess routed to 249.32(a) and (h)(3)/(h)(4) from the add-on; route retail funding excess to (a)(5) 40% and retail lending excess to 249.33(c) 50%; fix the D-44 cite.

**Rule text.** 12 CFR 249.32(j)(1)(i) (L2098-2099): "Zero percent of all funds the Board-regulated institution must pay pursuant to secured funding transactions, to the extent that the funds are secured by level 1 liquid assets"; (vi) 100 percent "to the extent that the funds are secured by assets that are not HQLA". 249.32(h)(1)(ii) (L2062-2066): "40 percent of all such funding, where: (A) Less than the entire amount is covered by deposit insurance; or (B) The funding is a brokered deposit". 249.32(a)(5): "40 percent of all funding from a retail customer or counterparty that is not: (i) A retail deposit". 249.3 'Secured funding transaction' (L927-934): a cash obligation "to a wholesale customer or counterparty". 249.32(j)(2) (L2128): the firm "may apply" a lower unsecured rate with the same counterparty, subject to exceptions. 249.30(b)(1)(i) (L1558-1562): add-on outflows are those in "§ 249.32(g), (h)(1), (h)(2), (h)(5), (j), (k), and (l)" and inflows in "§ 249.33(c), (d), (e), and (f)".

**Agency reading.** None found in retrievable sources (LCR preamble not retrievable on this point).

**Reporting treatment.** App VI secured funding tables, e.g. (66) (fr2052a.txt L6375-6378): "To the extent the Collateral Value is less than the Maturity Amount, treat the Maturity Amount less the Collateral Value amount as unsecured wholesale funding under .32(h)"; the same instruction appears in the secured lending inflow tables for (d). No table gives the unsecured rate.

**Analysis.** Analysis: the uncovered amount is not 'secured by' any collateral, so none of the (j)(1) rates reaches it; treating it as unsecured funding from the same counterparty is the most consistent answer. A secured funding transaction is not a deposit, so it is not 'covered by deposit insurance' and (h)(1)(ii)(A) 40% applies for non-financial wholesale counterparties. Because the engine applies the (a) or (h)(3)/(h)(4) rate to the excess, it should also apply the add-on scope that goes with those paragraphs. Otherwise the add-on is overstated for retail and operational excess.

**Open items.** Quantify routed excess by destination on the as-of date; confirm the routing and add-on scope with the Federal Reserve, since App VI gives no table.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 13, passed 13, not re-performed 0

No findings.

### Q-021: LCR - outflows (materiality Low)

**Question.** For secured funding from governmental counterparties and central banks: (i) may the §249.32(j)(1)(iii) 25% rate be applied to all Sovereign, Central Bank, GSE and MDB counterparties (App VI tables 71-72) when O.D / O.S carry no Risk Weight field to test "a risk weight of 20 percent"; and (ii) for §249.32(k), when no foreign jurisdiction rate is configured, is falling back to the §249.32(j) rate correct, rather than App VI footnotes 5 and 6 which assume 0% for non-major currencies and for O.S.6 "Other Central Bank"?

**Why it matters.** App VI's 0% assumption understates outflows compared with (j); the 25% rate applied without the risk-weight test may understate (50% / 100% for non-20% counterparties) or overstate (L2A / L1 rates). The generated firm has no foreign central bank borrowing.

**Provisions in tension.** 12 CFR 249.32(j)(1)(iii); 249.32(k); FR 2052a Appendix VI tables (71), (72), (101), footnotes 5-6. | part249.txt L2104-2105: "25 percent of all funds the Board-regulated institution must pay pursuant to secured funding transactions with sovereign entities, multilateral development banks" | part249.txt L2106-2107: "that are assigned a risk weight of 20 percent under subpart D of Regulation Q (12 CFR part 217), to the extent that the funds are not secured by level 1 or level" | part249.txt L2227-2229: "If the foreign jurisdiction has not specified a central bank borrowing outflow amount in a minimum liquidity standard, the foreign central bank borrowing outflow amount must be calculated in accordance with paragraph (j) of this section." | fr2052a.txt L6382-6383: "For central banks whose currencies are not included in the major currencies reported, the outflow rate will be assumed to be 0% because the jurisdiction cannot be determined."

**Current engine treatment.** (j)(1)(iii): CSV follows App VI, non-20% risk-weighted counterparties flagged for manual handling (spec 02 §15.5). (k): jurisdiction rate from LcrOptions.foreign_central_bank_rates, else the (j)(1) rate for the collateral with an assumption finding (D-54; spec 02 §15.6).

**Alternatives.** (a) Follow App VI fn5 / fn6 (0%). (b) Require a counterparty risk-weight attribute outside FR 2052a before applying 25%.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: rule text and risk weights verified; whether the agencies intended the 20% qualifier to exclude 0%-weighted entities is not confirmed (preamble not retrieved).

**Short answer.** (i) Not on the rule's literal terms. 249.32(j)(1)(iii) applies 25% only to sovereign entities, MDBs or GSEs 'that are assigned a risk weight of 20 percent' under Regulation Q. Under 12 CFR 217.32, the U.S. government, the Federal Reserve and MDBs are 0% risk weighted, GSEs are 20%, and foreign sovereigns are 20% only at CRC 2. App VI's application of 25% to every Sovereign, Central Bank (including FRB), GSE and MDB counterparty is broader than the text. (ii) Yes: 249.32(k) expressly falls back to paragraph (j), so App VI's 0% assumptions in footnotes 5-6 are not the rule.

**Recommended position.** Recommendation: record a policy position. The conservative literal reading applies 25% only to counterparties confirmed at a 20% risk weight (GSEs, including FHLBs; CRC-2 sovereigns) and the collateral-based (j)(1)(iv) 50% or (vi) 100% rate to others, with (j)(2) available where an unsecured rate with the same counterparty is lower. The alternative reading follows App VI, the Board's own mapping, which applies 25% to all governmental counterparties including Federal Reserve Bank borrowings. Because the two readings differ by 25 to 75 points on discount-window borrowings against L2B or non-HQLA collateral, seek Federal Reserve confirmation before any such borrowing becomes material. Keep the (k) fallback to (j).

**Engine assessment detail.** DOCUMENT: record the chosen reading; add a counterparty risk-weight attribute (outside FR 2052a) or default to the collateral rate pending regulator confirmation; keep the (k) fallback.

**Rule text.** 12 CFR 249.32(j)(1)(iii) (L2104-2108): "25 percent of all funds the Board-regulated institution must pay pursuant to secured funding transactions with sovereign entities, multilateral development banks, or U.S. government-sponsored enterprises that are assigned a risk weight of 20 percent under subpart D of Regulation Q (12 CFR part 217), to the extent that the funds are not secured by level 1 or level 2A liquid assets". 249.3 'Sovereign entity' (L947-948) includes a "central bank of a central government". 249.32(k) (L2227-2229): "If the foreign jurisdiction has not specified a central bank borrowing outflow amount in a minimum liquidity standard, the foreign central bank borrowing outflow amount must be calculated in accordance with paragraph (j) of this section." 12 CFR 217.32(a)(1)(i)(A) (eCFR): zero percent for "An exposure to the U.S. government, its central bank, or a U.S. government agency"; 217.32(b): MDBs zero percent; 217.32(c)(1): GSE exposures 20 percent; 217.32(a)(2) table: CRC 2 = 20 percent.

**Agency reading.** None found in retrievable sources (LCR preamble not retrievable on this point).

**Reporting treatment.** App VI tables (71)-(72) apply (j)(1)(iii) to Counterparty "Sovereign, Central Bank (FRB and other central banks where the sovereign has not established its own outflow rate), GSE, or MDB" with L2B or non-HQLA collateral; O.D and O.S carry no risk-weight field. App VI footnote 5 (L6381-6383) and footnote 6 assume 0% for non-major-currency central banks and for O.S.6 'Other Central Bank'.

**Analysis.** Analysis: grammatically, 'that are assigned a risk weight of 20 percent' most naturally qualifies all three listed counterparty types, and 'of 20 percent' is not 'of 20 percent or less'. The result looks odd (a 0%-weighted Federal Reserve Bank attracts a higher rate than a 20%-weighted GSE), and App VI's broader mapping suggests the Board may read it differently. That tension is why the point needs a documented position. The generated firm has no such borrowing.

**Open items.** Confirm with the Federal Reserve the intended scope of the 20 percent qualifier, especially for Federal Reserve Bank and 0%-weighted sovereign borrowings.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); 12 CFR 217.32 general risk weights (eCFR) (tier 2, up to date as of 2026-12-09, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 8, not re-performed 1

- **F-B-03** (Low; status after re-check: Resolved). Issue: Quoted phrase 'An exposure to the U.S. government, its central bank, or a U.S. government agency' is in 217.32(a)(1)(i)(A); cited as 217.32(a)(1). Required action: Cite 12 CFR 217.32(a)(1)(i)(A). Counsel (Corrected): Pinpoint changed from 217.32(a)(1) to 217.32(a)(1)(i)(A). Re-check note: Resolved. Cite changed to 217.32(a)(1)(i)(A). Re-fetched https://www.ecfr.gov/current/title-12/part-217/section-217.32 (up to date as of 12/09/2026): '(A) An exposure to the U.S. government, its central bank, or a U.S. government agency; and'.

### Q-022: LCR - outflows (materiality Medium)

**Question.** Appendix VI departs from the rule's categories in several tables: is the engine right to follow it where (i) table (17) limits O.W.18 free credits to 30 days although §249.32(a) applies "regardless of maturity"; (ii) table (62) maps I.S.4 "No Collateral Pledged" securities borrowings to §249.32(h)(5) at 100% of Collateral Value; (iii) "Non-HQLA loans" / "Non-HQLA securities" are read as L-1 to L-12 and the remaining non-HQLA classes (keeping Y codes in securities); and how should records that match no table be treated: financial-counterparty O.S.5 / O.S.6 against "Other" collateral (table 51 vs 55), FDIC-insured O.D.4 L2A with Rehypothecated = Y (tables 68, 84), and FDIC-insured O.D.5 / O.D.6 from Sovereign, GSE or MDB against L2B or non-HQLA (tables 71, 74, 82)?

**Why it matters.** Free credits beyond 30 days would add 40% outflow under (a)(5); unmapped records are currently reported by the coverage check rather than weighted, so they would add outflows if present. None occur in the generated data (0 unexplained records).

**Provisions in tension.** 12 CFR 249.32(a); 249.32(h)(5); 249.32(j)(1), (j)(2); 249.3 "Asset exchange"; FR 2052a Appendix VI tables (17), (51), (55), (62), (68), (71), (74), (82), (84). | part249.txt L1742-1743: "A Board-regulated institution's retail funding outflow amount as of the calculation date includes (regardless of maturity or collateralization):" | part249.txt L172-174: "the counterparties have previously exchanged non-cash assets, and have each agreed to return such assets to each other at a future date. Asset exchanges do not include secured funding and secured lending transactions." | fr2052a.txt L6280: "(62) Other Unsecured Wholesale (§.32(h)(5))"

**Current engine treatment.** CSV follows App VI for (17), (62) and the collateral-set reading; coverage gaps are reported, not dropped (spec 02 §14 step 4, §15.9, §15.10, §15.13, §15.16, §15.17).

**Alternatives.** (a) Apply §249.32(a)(5) to free credits of any maturity. (b) Treat no-collateral securities borrowings as asset exchanges or secured funding. (c) Map the gap records by analogy to the nearest rule paragraph (e.g. (j)(1)(ii)/(iv) by collateral level).

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: rule text verified; App VI departures and the fallback mappings are interpretive.

**Short answer.** Mostly no on (i), yes on (ii) and (iii), and the gaps should be weighted, not just reported. (i) 249.32(a) applies 'regardless of maturity', so retail free credits of any maturity are 249.32(a)(5) 40% outflows; table (17)'s 30-day filter understates. (ii) Table (62) is reasonable: an uncollateralised securities borrowing is neither an asset exchange (no exchange of non-cash assets) nor a secured funding transaction (no cash obligation secured by a lien), so it is unsecured wholesale funding. (iii) The collateral-set reading is reasonable, and records App VI does not map should be weighted by the rule paragraph they fall under.

**Recommended position.** Recommendation: (1) Remove the <= 30 day filter for retail O.W.18 so all retail free credits take (a)(5). (2) Keep table (62); (h)(5) at 100% equals the (h)(2) rate for financial lenders and is conservative for non-financial ones. (3) Keep the documented collateral-set reading. (4) Add rule-based fallbacks for coverage gaps, so that a gap is weighted and also flagged: financial O.S.5/O.S.6 against 'Other' collateral at 100% (not secured by securities or loans, so unsecured (h)(2)); FDIC-insured O.D.4 against L2A with Rehypothecated = Y at (j)(1)(ii) 15%, with no (j)(2) lower unsecured rate, because 249.32(j)(2)(i) requires the (j)(1) rate where the collateral was received under a secured lending transaction or asset exchange (the (j)(2) option could be reopened only on evidence that the rehypothecated collateral was not so received); FDIC-insured O.D.5/O.D.6 from Sovereign, GSE or MDB against L2B or non-HQLA at (j)(1)(iii) 25% if the counterparty is 20%-weighted, otherwise (j)(1)(iv) 50% or (vi) 100%, subject to (j)(2).

**Engine assessment detail.** CHANGE: drop the 30-day filter for retail O.W.18; add rule-based fallback weights for the listed coverage gaps (keep the coverage finding).

**Rule text.** 12 CFR 249.32(a) (L1742-1743): "A Board-regulated institution's retail funding outflow amount as of the calculation date includes (regardless of maturity or collateralization):"; (a)(5): "40 percent of all funding from a retail customer or counterparty that is not: (i) A retail deposit". 249.3 'Asset exchange' (L172-174): "the counterparties have previously exchanged non-cash assets ... Asset exchanges do not include secured funding and secured lending transactions." 249.3 'Unsecured wholesale funding' (L1009-1011): "a liability or general obligation ... to a wholesale customer or counterparty that is not a secured funding transaction". 249.32(j)(2)(i) (L2132-2135): the lower unsecured rate is not available for "Secured funding transactions that are secured by collateral that was received by the Board-regulated institution under a secured lending transaction or asset exchange, in which case the Board-regulated institution must apply the outflow rate specified in paragraph (j)(1)". 249.32(h)(5) (L2082): "100 percent of all unsecured wholesale funding that is not otherwise described in this paragraph (h)."

**Agency reading.** None found.

**Reporting treatment.** App VI table (17) maps O.W.18 Retail or Small Business with Maturity Bucket "<= 30 calendar days" to (a)(5). Table (62) (L6280) maps I.S.4 Sub-Product "No Collateral Pledged" to "Other Unsecured Wholesale (§.32(h)(5))" on Collateral Value. I.S.4 covers cases where "a non-cash asset is borrowed and no collateral is posted (i.e., an unsecured borrowing of collateral)" (L1695). The Rehypothecated field (L1087-1091) flags transactions "secured by collateral that has been rehypothecated", and App VI table (84) ((j)(2)) requires Rehypothecated = N (L6909-6935). App VI does not define 'Non-HQLA loans' or 'Non-HQLA securities'.

**Analysis.** Analysis: free credits are normally reported Open, so the filter rarely bites, but the rule text leaves no room for it. Records outside App VI are still governed by the rule. Reporting them without weighting leaves TNCO understated whenever such records appear, so the coverage report should be kept alongside a rule-based fallback weighting rather than replacing it. No gap records occur in the generated data, so there is no effect today.

**Open items.** Confirm with the Federal Reserve whether App VI table (17)'s filter is intentional; record the fallback mappings in the methodology.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 9, not re-performed 0

- **F-B-04** (Medium; status after re-check: Resolved). Issue: Fallback for FDIC-insured O.D.4 against L2A with Rehypothecated = Y offers '(j)(2)/(h) if lower'. 249.32(j)(2)(i) bars the lower unsecured rate where the collateral was received under a secured lending transaction or asset exchange; FR 2052a 'Rehypothecated' flags transactions secured by collateral that has been rehypothecated, and App VI table (84) ((j)(2)) requires Rehypothecated = N. As drafted the fallback could apply a rate the rule excludes (no such records in current data). Required action: Drop the (j)(2) option for Rehypothecated = Y records, or condition it on evidence that the collateral was not received under a secured lending transaction or asset exchange. Counsel (Corrected): The fallback for FDIC-insured O.D.4 against L2A with Rehypothecated = Y is now (j)(1)(ii) 15% with no (j)(2) lower unsecured rate, reopenable only on evidence the collateral was not received under a secured lending transaction or asset exchange; 249.32(j)(2)(i) and the Rehypothecated field / table (84) are now quoted. Engine assessment remains CHANGE (fallback weights), with this rate corrected. Re-check note: Resolved. Fallback is now (j)(1)(ii) 15% with no (j)(2) lower unsecured rate for Rehypothecated = Y, reopenable only on evidence the collateral was not received under a secured lending transaction or asset exchange. Re-read part249.txt L2125-2135 (eCFR 12/09/2026): counsel's 249.32(j)(2)(i) quote matches (line-break hyphen aside); fr2052a.txt L1087-1091 Rehypothecated quote matches; table (84) L6909-6935 Rehypothecated N confirmed.

### Q-023: LCR - outflows (materiality Medium)

**Question.** Under §249.32(e) ("committed" facilities only): (i) are O.O.7 trade finance instruments (documentary letters of credit, collections, shipping guarantees) correctly given no outflow, the rule having no trade-finance category and committed trade lending being reported in O.O.4 / O.O.5; (ii) is O.O.17 excess margin correctly excluded as uncommitted while O.O.18 unfunded term margin is a committed facility; and (iii) is the commitment collateral netting MAX(0, MA - CV x {1.00 L1, 0.85 L2A}) correct, including the floor at zero and the condition that the collateral is "not already counted in HQLA", which FR 2052a cannot evidence?

**Why it matters.** Trade finance and excess margin at any (e) or (l) rate would add outflows; the netting floor and the HQLA condition affect the undrawn amount. Size not recorded.

**Provisions in tension.** 12 CFR 249.3 "Committed"; 249.32(e)(1)-(3); 249.32(l); FR 2052a O.O.7, O.O.17, O.O.18; Appendix VI footnotes 3-4. | part249.txt L458-459: "under the terms of the facility, it is not unconditionally cancelable." | fr2052a.txt L2723-2724: "Lending commitments, such as direct import or export financing for non-financial firms, should be included in O.O.4: Credit Facilities and O.O.5: Liquidity Facilities, as appropriate." | fr2052a.txt L2804-2805: "This capacity can generally be revoked or reduced on demand (i.e., uncommitted)." | part249.txt L1892-1893: "The Board-regulated institution has not included the assets as eligible HQLA under subpart C of this part as of the calculation date."

**Current engine treatment.** O.O.7 INFO, flagged JUDGMENT (SUPP-LCR-026); O.O.17 INFO (SUPP-LCR-028); O.O.18 treated as a commitment (spec 02 §9); netting floored at 0, HQLA condition needs a data-quality assertion (spec 02 §15.14).

**Alternatives.** (a) Documentary letters of credit drawable within 30 days are §249.32(l) contractual outflows or (e)(1)(ix) other committed facilities. (b) Excess margin is committed where the customer agreement prevents revocation intraday.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: (ii)-(iii) are clear from text; (i) is interpretive and the preamble was not retrieved.

**Short answer.** (i) Giving O.O.7 trade finance instruments no outflow is defensible but not settled. The rule has no trade-finance category, App VI maps no O.O.7 outflow, and committed trade lending is reported in O.O.4 / O.O.5. But an issued irrevocable documentary letter of credit is arguably a legally binding obligation to pay within 30 days, which 249.32(e)(1)(ix) or (l) could reach. (ii) Yes: O.O.17 excess margin is uncommitted where it is unconditionally cancelable, and O.O.18 is a committed facility. (iii) Yes: netting L1 and 85% of L2A collateral, floored at zero, follows 249.32(e)(2)-(3), and the 'not already counted in HQLA' condition must be evidenced outside FR 2052a.

**Recommended position.** Recommendation: record a policy position for O.O.7 with a quantified sensitivity (e.g. drawable documentary credits at (e)(1)(ix) 100% or a lower internal rate) and confirm with the Federal Reserve. Confirm by legal review that customer margin agreements behind O.O.17 are unconditionally cancelable; any that are not belong in O.O.18 / (e). For netting, require a monthly attestation that collateral securing facilities is not in the firm's HQLA and would be eligible HQLA when pledged.

**Engine assessment detail.** DOCUMENT: record the O.O.7 position with a sensitivity; add the HQLA-not-counted attestation; confirm the O.O.17 contract terms.

**Rule text.** 12 CFR 249.3 'Committed' (L458-459): "under the terms of the facility, it is not unconditionally cancelable." 'Unconditionally cancelable' (L1005-1007): the institution "may, at any time, with or without cause, refuse to extend credit under the facility". 'Credit facility' (L515-516): "a legally binding agreement to extend funds if requested at a future date". 249.32(e)(2) (L1880-1883): the undrawn amount is "the entire unused amount of the facility that could be drawn upon within 30 calendar days ... less the amount of level 1 liquid assets and the amount of level 2A liquid assets securing the facility"; (e)(3) uses fair value of L1 and 85% of L2A, provided "(i) The assets pledged upon a draw on the facility would be eligible HQLA; and (ii) The Board-regulated institution has not included the assets as eligible HQLA" (L1890-1893). 249.32(e)(1)(ix): 100 percent of "all other committed credit or liquidity facilities".

**Agency reading.** None found.

**Reporting treatment.** O.O.7 (L2718-2724): documentary trade letters of credit, collections and trade guarantees; "Lending commitments, such as direct import or export financing for non-financial firms, should be included in O.O.4 ... and O.O.5". O.O.4 (L2632-2634) sends committed liquidity facilities to O.O.5 or O.O.18 and excess margin to O.O.17. O.O.17 (L2801-2805): "can generally be revoked or reduced on demand (i.e., uncommitted)". O.O.18: unfunded contractual commitment to lend on margin for more than one day. App VI tables (23)-(30) apply the collateral netting (footnotes 3-4); no table for O.O.7 or O.O.17.

**Analysis.** Analysis: a documentary LC is a conditional undertaking to pay a third party against documents, reimbursed by the applicant. Whether that is an 'agreement to extend funds' to the applicant is debatable, and the Board's mapping implies it is not an LCR outflow. The floor at zero simply reflects that an undrawn amount cannot be negative.

**Open items.** Size O.O.7 and O.O.17; confirm the trade-finance treatment with the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 12, passed 12, not re-performed 0

No findings.

### Q-024: LCR - outflows (materiality Medium)

**Question.** Is it correct that an O.S.8 firm short has no separate LCR outflow because its liquidity effect is on the sourcing transaction (I.S.2 / I.S.4 under §249.33(f) / §249.32(j)(3)) or, for "Unsettled (Forward)", inside O.O.20?

**Why it matters.** If firm shorts were secured funding or (l) outflows, TNCO would rise by the short book times the applicable rate. Size not recorded.

**Provisions in tension.** 12 CFR 249.32(j); 249.32(l); FR 2052a O.S.8; Appendix V item 9. | fr2052a.txt L2270-2272: "Refers to a transaction where the reporting entity sells a security it does not own, and the entity subsequently obtains the same security from an internal or external source to make delivery into the sale."

**Current engine treatment.** INFO, not a separate item (SUPP-LCR-025); App VI maps no O.S.8 outflow.

**Alternatives.** (a) Treat an externally sourced firm short as secured funding at the (j)(1) rate of the collateral. (b) Treat the delivery obligation as a §249.32(l) outflow.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the rule is silent on firm shorts; the conclusion follows from definitions and App V/VI.

**Short answer.** Yes. 249.32 has no outflow category for a short sale as such. A firm short creates an obligation to deliver securities, and the firm meets it through the sourcing transaction. When that source is external (a securities borrowing or reverse repo), it is a secured lending transaction or asset exchange and is weighted under 249.33(f) or 249.32(j)(3). When the source is internal, there is no external cash flow. For forward-settling sales, App V item 9 puts them in the O.O.20 / I.O.7 net derivative amounts.

**Recommended position.** Keep the treatment and record it as a policy position: firm shorts are not a separate LCR item. Their liquidity effect is captured on the sourcing leg (for example 249.33(f)(1)(i) at 0% where the borrowed collateral has been delivered into the short and will not come back within 30 days) and, for forwards, in the net derivative lines. Alternative readings ((j)(1) secured funding or (l) delivery outflow) are not supported. (j) needs a cash obligation secured by a lien, and (l) addresses 'funding or amounts payable', while a short delivers securities and then receives cash.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.3 'Secured funding transaction' (L927-934): "any funding transaction ... that gives rise to a cash obligation of the Board-regulated institution to a wholesale customer or counterparty that is secured under applicable law by a lien on securities or loans provided by the Board-regulated institution". 249.32(l) (L2239-2243): "100 percent of funding or amounts ... payable by the Board-regulated institution to counterparties under legally binding agreements that are not otherwise specified in this section." 249.33(f)(1)(i) (L2333-2337): zero percent of payments on secured lending "to the extent that the payments are secured by collateral that has been rehypothecated in a transaction and, as of the calculation date, will not be returned ... within 30 calendar days".

**Agency reading.** None found.

**Reporting treatment.** O.S.8 (L2269-2272): "a transaction where the reporting entity sells a security it does not own, and the entity subsequently obtains the same security from an internal or external source to make delivery into the sale", with Sub-Products for External Cash, External Non-Cash, Firm Longs, Customer Longs and Unsettled. App V item 9: forward sales are reported in O.S.8 "Unsettled (Forward)" and included in I.O.7 / O.O.20. App VI maps no O.S.8 outflow.

**Analysis.** Analysis: a completed short sale has already produced cash for the firm, and the remaining liquidity risk is that the sourcing transaction unwinds. The rule captures that risk on the secured lending or asset exchange leg, and the (f)(1)(i) and (j)(3)(x)-(xiii) rehypothecation provisions were written for it. Adding a separate outflow would double count.

**Open items.** None beyond recording the position; check that sourcing transactions for firm shorts carry correct Effective Maturity / rehypothecation data.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-025: LCR - outflows (materiality Medium)

**Question.** May the engine rely on the firm-reported per-counterparty net 30-day derivative amounts (O.O.20 / I.O.7) as the complete §249.32(c) / §249.33(b) measure, treating total return swaps reported as I.S.9 / I.S.10 / O.S.9 / O.S.10, gross fair values and settlement stocks (S.DC.1 to S.DC.4), derivative payables / receivables and collateral calls (O.O.1 to O.O.3, I.O.1 to I.O.3) and TBAs as captured only through the net lines (and, for NSFR, only through §249.107)?

**Why it matters.** If TRS were secured funding / lending, or gross items had to be added, outflows and inflows would change by the gross amounts; the engine does not re-net. Size not recorded.

**Provisions in tension.** 12 CFR 249.32(c); 249.33(b); 249.107; FR 2052a Appendix V items 6, 7, 9; Appendix VI tables (19), (104). | part249.txt L2288-2291: "less the contractual payments and collateral that the Board-regulated institution will make or deliver to the counterparty 30 calendar days or less from the calculation date under derivative transactions other than transactions described in paragraph (b)(2) of this section, provided that the derivative transactions are subject to a qualifying master netting agreement;"

**Current engine treatment.** O.O.20 / I.O.7 at 100%; gross and TRS products INFO (SUPP-LCR-010, -014, -015, -022, -023; SUPP-NSFR-011, -018, -019, -020); engine must not re-net O.O.1 / I.O.1 (spec 02 §9).

**Alternatives.** (a) TRS documented as repo-style financing are secured funding / lending. (b) Recompute the net from O.O.1 / I.O.1 by counterparty to validate O.O.20 / I.O.7.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the definitions align; reliance on firm-netted figures is a control question.

**Short answer.** Yes, provided the inputs are validated. O.O.20 and I.O.7 are defined in the FR 2052a as the 249.32(c) / 249.33(b) net amounts. The rule nets by counterparty only under a qualifying master netting agreement, and it nets only contractual payments and collateral within 30 days. Gross fair values, settlement stocks, the component payables/receivables and collateral calls (App V items 6-8), forwards and TBAs feed those net lines and must not be added again. TRS reported as synthetic positions are derivatives, not secured funding or lending, because there is no cash obligation secured by a lien on securities or loans.

**Recommended position.** Recommendation: keep O.O.20 / I.O.7 at 100% and do not re-net. Add an independent reconciliation control (alternative (b)) that rebuilds the counterparty net from O.O.1-O.O.3, I.O.1-I.O.3 and S.FX within 30 days, checks QMNA status against the firm's 249.4(a) documentation, and confirms that mortgage-commitment derivatives and forward sales of mortgage loans are excluded. Treat TRS documented as repo-style financing (cash against securities under a lien) as secured transactions only if so documented, and review that case by case.

**Engine assessment detail.** DOCUMENT: record reliance on the firm-reported net amounts and implement the reconciliation and QMNA checks.

**Rule text.** 12 CFR 249.32(c) (L1789-1800): the net derivative cash outflow for a counterparty is the amount, if greater than zero, of contractual payments and collateral the institution will make or deliver within 30 days "less the contractual payments and collateral that the Board-regulated institution will receive ... provided that the derivative transactions are subject to a qualifying master netting agreement"; it "does not include forward sales of mortgage loans and any derivatives that are mortgage commitments". 249.33(b) (L2278-2291) mirrors this for inflows.

**Agency reading.** None found.

**Reporting treatment.** O.O.20 (L2823-2824) and I.O.7 (L1874-1875): "Refers to the net derivative cash outflow [inflow] amount, as set forth in the LRM Standards." App V items 6-9: derivative payables/receivables, collateral calls, FX and forward securities transactions within 30 days are reported in their own products and "must be included in the calculation of" I.O.7 / O.O.20. I.S.9 / I.S.10 / O.S.9 / O.S.10 report total return swaps by reference asset. App VI tables (19) and (104) map only O.O.20 and I.O.7.

**Analysis.** Analysis: the engine's design is the one the report intends. The residual risk is input quality: a firm that nets across non-QMNA counterparties, or leaves out collateral flows, misstates a 100% category. The reconciliation control mitigates that. For the NSFR, derivatives go only through 249.107, consistent with the same products being informational there.

**Open items.** Obtain the firm's QMNA inventory and netting methodology; confirm TRS documentation types.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-026: LCR - outflows (materiality Low)

**Question.** Is the FR 2052a counterparty "Municipalities for VRDN Structures" a non-financial wholesale counterparty (not a financial sector entity) for the LCR rules that ask for non-financial wholesale and for NSFR purposes, given that it appears in neither the App VIII FSE nor the non-financial wholesale list?

**Why it matters.** Financial treatment would apply 100% instead of 40% / 50% LCR rates and 0% instead of 50% ASF. Size not recorded.

**Provisions in tension.** 12 CFR 249.3 "Financial sector entity"; 249.32(e)(1)(iii)-(iv), (h)(1); 249.33(d)(2); 249.104(d)(1); FR 2052a counterparty list; Appendix VIII reference key. | part249.txt L582-583: "Financial sector entity means an investment adviser, investment company, pension fund, non-regulated fund, regulated financial company, or identified company." | fr2052a.txt L679: "This listing does not include “Municipalities for VRDNs”, which is applicable only to O.O.5: Liquidity Facilities and"

**Current engine treatment.** Treated as non-financial wholesale (D-43; spec 03 §14.B).

**Alternatives.** (a) Treat as PSE. (b) Treat as financial where the VRDN structure is a conduit.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: definitions verified; supporting (rescinded) FAQ and App VI consistent.

**Short answer.** Yes. A municipality is a 'public sector entity' (a state or local governmental subdivision) and is not on the closed list in the 'financial sector entity' definition. So for rules keyed to non-financial wholesale counterparties it is a non-financial wholesale counterparty, for example 249.32(e)(1)(iv) 30% on committed VRDN liquidity facilities and 249.104(d)(1) 50% ASF. The Federal Reserve's LCR FAQ 1 took the same view (FAQs rescinded on 2026-02-10 but still posted), and App VI table (24) lists 'Municipalities for VRDN Structures' with the non-financial counterparties.

**Recommended position.** Keep the treatment. Record the basis (PSE definition, FSE definition, App VI table (24)) and add a look-through rule: where the facility is in fact extended to an SPE or conduit that is a consolidated subsidiary of a financial sector entity, apply the financial or SPE category (for example (e)(1)(vii) or (viii)) instead.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.3 'Public sector entity' (L743-744): "a state, local authority, or other governmental subdivision below the U.S. sovereign entity level." 'Financial sector entity' (L582-583): "an investment adviser, investment company, pension fund, non-regulated fund, regulated financial company, or identified company." 249.32(e)(1)(iv): 30 percent of committed liquidity facilities to "a wholesale customer or counterparty that is not a financial sector entity or a consolidated subsidiary thereof". 249.104(d)(1)(i): 50 percent ASF for unsecured wholesale funding that "Is not provided by a financial sector entity, a consolidated subsidiary of a financial sector entity, or a central bank".

**Agency reading.** Federal Reserve LCR FAQ 1 (page updated 2026-02-10 to state that the agencies are "rescinding the public FAQs with respect to the LCR rule"): the 30 percent rate under section 32(e)(1)(iv) applies to undrawn liquidity facilities extended to municipalities or other PSEs for VRDN programs, PSEs being wholesale customers that are not financial sector entities (read via fetch summary). Because the FAQs are rescinded, treat this as historical agency reading only.

**Reporting treatment.** FR 2052a counterparty list footnote 8 (L679-680): the list "does not include 'Municipalities for VRDNs', which is applicable only to O.O.5: Liquidity Facilities"; O.O.5 (L2706-2709) defines it to include SBPAs and direct-pay LOCs. App VI table (24) (Non-Financial Corporate Liquidity Facilities, 249.32(e)(1)(iv)) includes it with Non-Financial Corporate, Sovereign, PSE and others.

**Analysis.** Analysis: the counterparty label is a reporting device for the same PSE counterparty type, so the rule classification follows the PSE definition. The VRDN trust or remarketing structure does not by itself make the obligor a financial sector entity.

**Open items.** Confirm the effect, if any, of the 2026-02-10 FAQ rescission on supervisory expectations.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Federal Reserve, Liquidity Coverage Ratio FAQs (agencies rescinded the public LCR FAQs on 2026-02-10; page still posted; content read via fetch summary, short quotes only) (tier 4, page updated 2026-02-10, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-027: LCR - outflows (materiality Low)

**Question.** Since most App VI and all App VIII tables mark Internal "#", must the engine still exclude transactions between the firm and its consolidated subsidiaries under §249.32(m) / §249.33(i) (and eliminate them for the NSFR), using consolidation scope from the legal-entity master; and are tables 21 and 25 (Internal = Y, affiliated DIs) meant only for DI-level LCRs?

**Why it matters.** Without the exclusion, intragroup flows would gross up outflows and inflows; the generated consolidated firm has none, so no effect today.

**Provisions in tension.** 12 CFR 249.32(m); 249.33(i); 249.32(e)(1)(i), (v); FR 2052a Appendix VI tables (21), (25); Appendix VIII. | part249.txt L2245-2248: "The outflow amounts set forth in this section do not include amounts arising out of transactions between: (1) The Board-regulated institution and a consolidated subsidiary of the Board-regulated institution; or"

**Current engine treatment.** Excluded when Internal = Y and Internal Counterparty is a consolidated entity, info finding (D-42; spec 02 §14 step 2, §15.15); NSFR elimination applied [JUDGMENT; App VIII marks Internal #] (spec 03 §12.3).

**Alternatives.** (a) Rely on the App tables as written (no exclusion beyond what the firm's consolidated reporting already eliminates). (b) Apply tables 21 / 25 at the consolidated level for affiliates outside the consolidation scope.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: explicit text for the LCR exclusion and for the NSFR balance-sheet metric in 249.102(a).

**Short answer.** Yes. 249.32(m) and 249.33(i) exclude outflows and inflows between the institution and its consolidated subsidiaries (and between those subsidiaries) whatever the App VI tables say, so the engine should apply them using consolidation scope from the legal-entity master. Tables (21) and (25) (Internal = Y) apply to commitments to affiliates outside the reporting entity's consolidation scope: table (21) is limited to an LCR firm that is a depository institution, while table (25) can apply to any reporting entity (for example a DI-level or IHC submission) whose bank affiliates sit outside its consolidation.

**Recommended position.** Keep the treatment as a safety net and record it. In a consolidated top-tier submission, intragroup items within the scope of consolidation should not appear, because the FR 2052a 'Internal' flag covers entities external to the reporting entity. If any appear, exclude them, flag them, and investigate as a data-quality matter. Do not apply tables (21) / (25) at the consolidated level (alternative (b)) unless an affiliate is outside the consolidation scope. For the NSFR, intragroup balances eliminated in consolidation receive no ASF or RSF factor under the balance-sheet metric in 249.102(a), which assigns factors only to items 'included on a Board-regulated institution's balance sheet' (analysis applying that text to the consolidated balance sheet).

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.32(m) (L2245-2250): "The outflow amounts set forth in this section do not include amounts arising out of transactions between: (1) The Board-regulated institution and a consolidated subsidiary of the Board-regulated institution; or (2) A consolidated subsidiary of the Board-regulated institution and another consolidated subsidiary". 249.33(i) (L2460-2464) is identical for inflows. 249.102(a) (L2979-2983): an item "that is not included on a Board-regulated institution's balance sheet is not assigned an RSF factor or ASF factor". 249.32(e)(1)(i): zero percent for facilities "extended by a Board-regulated institution that is a depository institution to an affiliated depository institution that is subject to a minimum liquidity standard under this part".

**Agency reading.** None found.

**Reporting treatment.** FR 2052a 'Internal' field (L997-1011): flag transactions "between the reporting entity and any other entity external to the reporting entity that falls under the 'Scope of the Consolidated Entity'". App VI table (21) (Reporting Entity 'LCR Firm that is a depository institution') and table (25) (Reporting Entity 'LCR Firm', Internal Counterparty 'Bank not from the U.S. or Bank from the U.S. not subject to the LCR') use Internal = Y (L5447-5470, L5533-5550); most other App VI and all App VIII tables mark Internal "#".

**Analysis.** Analysis: the '#' in App VI means 'any value' for reporting-mapping purposes. It cannot override an express rule exclusion. The generated consolidated firm has no intragroup records, so there is no effect today.

**Open items.** None material; revisit if any subsidiary becomes a separate FR 2052a reporting entity.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 7, passed 5, not re-performed 0

- **F-B-05** (Low; status after re-check: Resolved). Issue: Short answer says tables (21)/(25) 'serve depository-institution-level calculations'. Table (25) maps (e)(1)(v) commitments with Internal = Y to an Internal Counterparty 'Bank not from the U.S. or Bank from the U.S. not' subject to the LCR, which can arise for any reporting entity whose affiliates sit outside its consolidation (not only DIs). No effect for this top-tier BHC; the recommended position already carries the caveat. Required action: Reword: tables (21)/(25) apply to affiliates outside the reporting entity's consolidation scope (e.g. DI-level or IHC submissions). Counsel (Corrected): Short answer now says tables (21)/(25) apply to affiliates outside the reporting entity's consolidation scope: table (21) only for an LCR firm that is a depository institution, table (25) for any reporting entity (e.g. DI-level or IHC submission); reporting treatment quotes both tables' Reporting Entity fields. Re-check note: Resolved. Short answer now says tables (21)/(25) apply to affiliates outside the consolidation scope, (21) only for an LCR firm that is a DI, (25) for any reporting entity. Re-read fr2052a.txt L5447-5470 (table 21: Reporting Entity 'LCR Firm that is a depository institution', Internal Y) and L5533-5550 (table 25: 'LCR Firm', Internal Y, Internal Counterparty quote matches), 2025-02-26.
- **F-B-06** (Low; status after re-check: Resolved). Issue: NSFR intragroup elimination is stated as analysis with 'no specific NSFR intragroup paragraph was reviewed'. 249.102(a) (balance-sheet metric) supports it and was not cited. Required action: Cite 249.102(a) as the textual basis. Counsel (Corrected): NSFR intragroup elimination now rests on the 249.102(a) balance-sheet metric, quoted in rule_text; the 'no NSFR paragraph reviewed' caveat is removed and confidence wording updated (still High). Re-check note: Resolved. 249.102(a) now cited and quoted; quote 'that is not included on a Board-regulated institution's balance sheet is not assigned an RSF factor or ASF factor' matches part249.txt L2979-2981 (eCFR 12/09/2026). Elimination of intragroup balances on the consolidated balance sheet remains labelled analysis; High confidence is supported.

### Q-028: LCR - inflows (materiality Medium)

**Question.** Are cash items in the process of collection (I.U.7), for which Appendix VI has no table, §249.33(h) "other cash inflow amounts" at 0%, or contractual payments from financial sector entities under §249.33(d)(1) at 100% (or (d)(2) 50% by drawee)?

**Why it matters.** The alternative raises inflows by a few hundred million (D-51); with the inflow cap not binding this would lower TNCO and raise the LCR (as-of LCR 100.6%).

**Provisions in tension.** 12 CFR 249.33(d)(1)-(2); 249.33(h); FR 2052a I.U.7; Appendix VI table (140). | part249.txt L2456-2458: "A Board-regulated institution's inflow amount as of the calculation date includes zero percent of other cash inflow amounts not included in paragraphs (b) through (g) of this section." | part249.txt L2315-2316: "100 percent of all payments contractually payable to the Board-regulated institution from financial sector entities, or from a consolidated subsidiary thereof, or central banks" | fr2052a.txt L1600-1602: "checks or drafts in process of collection that are drawn on another depository institution (or a Federal Reserve Bank) and that are payable immediately upon presentation"

**Current engine treatment.** SUPP-LCR-018: §249.33(h) at 0%, flagged JUDGMENT pending supervisory confirmation (D-51).

**Alternatives.** §249.33(d)(1) 100% from depository institutions (financial sector entities).

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: rule text verified; classification of payment items is not addressed by the rule or any retrieved guidance.

**Short answer.** The engine's 249.33(h) 0% treatment is defensible and is the conservative reading, but it is not compelled. Cash items in process of collection are payable on presentation by the drawee (usually a depository institution, which is a financial sector entity), so (d)(1) 100% is arguable. Against that: they are payment items, not contractual lending payments with a maturity date, and 249.33(a)(6) excludes amounts with no contractual maturity date. App VI's table (108), which maps I.U.1, 2, 4, 5, 6 and 8 to (d)(1), deliberately omits I.U.7.

**Recommended position.** Recommendation: keep 0% under 249.33(h) as a recorded policy position (D-51 / SUPP-LCR-018), with the amount reported daily and the (d)(1) alternative quantified (a few hundred million of inflows, which would raise the LCR). Seek Federal Reserve confirmation. Do not adopt (d)(2) 50% by drawee unless confirmed, since drawees of checks are predominantly depository institutions or governments.

**Engine assessment detail.** DOCUMENT: treatment defensible; record the policy position and obtain regulator confirmation.

**Rule text.** 12 CFR 249.33(h) (L2456-2458): "A Board-regulated institution's inflow amount as of the calculation date includes zero percent of other cash inflow amounts not included in paragraphs (b) through (g) of this section." 249.33(d)(1) (L2315-2316): "100 percent of all payments contractually payable to the Board-regulated institution from financial sector entities, or from a consolidated subsidiary thereof, or central banks". 249.33(a)(6): inflows exclude "Amounts payable ... with respect to any transaction that has no contractual maturity date or that matures after 30 calendar days".

**Agency reading.** None found.

**Reporting treatment.** FR 2052a I.U.7 (L1599-1613): "checks or drafts in process of collection that are drawn on another depository institution (or a Federal Reserve Bank) and that are payable immediately upon presentation", government checks and similar items. App VI table (108) maps I.U.1, 2, 4, 5, 6 and 8 to (d)(1) and omits I.U.7; table (140) maps only I.O.9 to (h). No App VI table for I.U.7.

**Analysis.** Analysis: the Board's App VI lists every other I.U product in the (d)(1) table except I.U.3 (which 249.33(a)(1) expressly excludes) but leaves I.U.7 out. That is reporting-level evidence that the Board did not intend an inflow. A check is an order to pay drawn by a third party, so the drawee's payment obligation runs to the holder, but describing it as a 'payment contractually payable' from the drawee institution under a lending relationship is a stretch. With the firm near 100% LCR, the choice affects the ratio's headroom, so documentation and confirmation matter.

**Open items.** Confirm with the Federal Reserve; size I.U.7 daily against LCR headroom.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); LCR final rule preamble, 79 FR 61440 (Oct. 10, 2014); only pp. 61440-61454 retrievable, relevant discussion not reached (tier 3, 2014-10-10, verified N)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 7, passed 6, not re-performed 0

- **F-B-07** (Low; status after re-check: Resolved). Issue: Analysis says App VI 'lists every other I.U product in the (d)(1) table but leaves I.U.7 out'. Table (108) lists I.U.1, 2, 4, 5, 6 and 8; I.U.3 is also absent (excluded under 249.33(a)(1)). Required action: Correct to 'every other I.U product except I.U.3 (an express exclusion)'. Counsel (Corrected): Analysis now says App VI table (108) lists every other I.U product except I.U.3 (expressly excluded by 249.33(a)(1)) and omits I.U.7. Re-check note: Resolved. Analysis now says table (108) lists every other I.U product except I.U.3, which 249.33(a)(1) excludes. Re-read fr2052a.txt L7469-7472 (table 108 PIDs 'I.U.1, 2, 4, 5, 6 and 8'), L1566-1570 (I.U.3 Required Operational Balances at other financial counterparties) and part249.txt L2258-2259 (249.33(a)(1) operational deposits at other regulated financial companies).

### Q-029: LCR - inflows (materiality Medium)

**Question.** For outstanding draws on revolving facilities from non-financial wholesale counterparties, is it correct to give no inflow both to unsecured draws (I.U.5) under the §249.33(d)(2) proviso and to secured draws against "Other" collateral (I.S.7), on the reading that a loan secured by collateral other than securities or loans is not a "secured lending transaction" and therefore falls under (d)(2)?

**Why it matters.** Recognising these draws at 50% (d)(2) or the (f) rates would raise inflows. Size not recorded.

**Provisions in tension.** 12 CFR 249.33(d)(2) proviso; 249.3 "Secured lending transaction"; FR 2052a Appendix VI tables (112)-(114). | part249.txt L2320-2322: "with respect to revolving credit facilities, the amount of the existing loan is not included in the unsecured wholesale cash inflow amount and the remaining undrawn balance is included in the outflow amount under § 249.32(e)(1)." | part249.txt L938: "secured under applicable law by a lien on securities or loans provided by the wholesale customer"

**Current engine treatment.** INFO, not an inflow (SUPP-LCR-001, SUPP-LCR-002); App VI table 114 omits I.S.7.

**Alternatives.** (a) Secured revolver draws are secured lending at the (f)(1)(vi) 100% non-HQLA rate. (b) The (d)(2) proviso applies only to unsecured facilities.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: verified definitions and proviso; consistent with App VI.

**Short answer.** Yes. Under the 249.33(d)(2) proviso, the existing loan on a revolving facility to a non-financial wholesale counterparty gives no inflow (the undrawn balance stays in 249.32(e)). A revolver secured by 'Other' collateral is not a 'secured lending transaction', because that definition requires a lien on securities or loans. By definition it is 'unsecured wholesale lending', so the (d)(2) proviso applies to it as well. Revolvers secured by securities or loans are secured lending and take the 249.33(f) rates, which App VI does map for I.S.7.

**Recommended position.** Keep the treatment and record the definitional basis. Alternative (a), treating secured revolver draws as (f)(1)(vi) 100%, is available only where the collateral is securities or loans. Alternative (b), limiting the proviso to unsecured facilities, conflicts with the definition of unsecured wholesale lending. Note that the proviso is in (d)(2) only: revolver draws from financial sector entities take (d)(1) 100%, which App VI table (108) reflects by including I.U.5.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.33(d)(2) (L2317-2322): 50 percent of payments from non-financial wholesale counterparties, "provided that, with respect to revolving credit facilities, the amount of the existing loan is not included in the unsecured wholesale cash inflow amount and the remaining undrawn balance is included in the outflow amount under § 249.32(e)(1)." 249.3 'Secured lending transaction' (L936-938): a cash obligation of a wholesale counterparty "secured under applicable law by a lien on securities or loans provided by the wholesale customer or counterparty". 'Unsecured wholesale lending' (L1013-1015): "a liability or general obligation of a wholesale customer or counterparty to the Board-regulated institution that is not a secured lending transaction or a security."

**Agency reading.** None found.

**Reporting treatment.** I.U.5 (L1578-1580) and I.S.7 (L1727-1729) report drawn revolver balances. App VI table (112) (249.33(d)(2)) maps I.U.1, 2 and 6, not I.U.5; table (113) maps I.S.1, 2, 3, 5, 6 and 8 with Collateral Class 'Other', not I.S.7; I.S.7 does appear in the (f) secured lending tables for HQLA and non-HQLA securities collateral. (The register's reference to table (114) should read (113); table (114) maps I.O.6.)

**Analysis.** Analysis: App VI and the rule align. Excluding I.S.7 from table (113) applies the revolver proviso to 'Other'-collateral revolvers, which by definition are unsecured lending for LCR purposes.

**Open items.** None; correct the table reference in the register.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-030: LCR - inflows (materiality Low)

**Question.** Applying the §249.33(a) exclusions to products Appendix VI does not map: (i) are interest, dividends and principal receivable on HQLA with Treasury Control = Y (I.O.6 / I.O.8) excluded as "amounts payable ... with respect to" eligible HQLA while the Treasury Control = N case is a §249.33(e) securities inflow; (ii) are undrawn committed facilities purchased (I.O.4) and required operational balances held at other banks (I.U.3) excluded?

**Why it matters.** Including (i) would add 100% inflows on HQLA coupons; (ii) follows explicit text. Size not recorded.

**Provisions in tension.** 12 CFR 249.33(a)(1), (a)(3), (a)(4); 249.33(e); 249.22(a)(2). | part249.txt L2268-2269: "The amount of any asset that is eligible HQLA and any amounts payable to the Board-regulated institution with respect to that asset;" | part249.txt L2324-2326: "The securities cash inflow amount as of the calculation date includes 100 percent of all contractual payments due to the Board-regulated institution on securities it owns that are not eligible HQLA." | part249.txt L2266: "The amount of any credit or liquidity facilities extended to the Board-regulated institution;"

**Current engine treatment.** INFO rows SUPP-LCR-003 (HQLA, TC = Y), SUPP-LCR-016 (I.O.4), SUPP-LCR-017 (I.U.3); App VI LCR188 maps the TC = N HQLA case under (e); ILST also gives I.O.4 no value (D-72).

**Alternatives.** HQLA without Treasury Control is not "eligible HQLA" for HQLA purposes but its coupons are still excluded as payments on an HQLA asset.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: explicit text.

**Short answer.** Yes. (i) Interest, dividends and principal receivable on assets that are eligible HQLA (Treasury Control = Y) are excluded by 249.33(a)(4). Where Treasury Control = N, the asset fails the 249.22(a) operational requirements, so it is not 'eligible HQLA', and its payments fall under 249.33(e) at 100%. (ii) I.O.4 undrawn committed facilities purchased are excluded by 249.33(a)(3), and I.U.3 required operational balances are excluded by 249.33(a)(1).

**Recommended position.** Keep the treatment. The alternative, excluding coupons on any HQLA-type asset whether or not eligible, is not supported: (a)(4) refers to an asset 'that is eligible HQLA', and (e) expressly covers securities 'that are not eligible HQLA'. Check that I.U.3 reflects balances that meet the operational deposit concept, since (a)(1) speaks of 'operational deposits at other regulated financial companies'.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.33(a)(4) (L2268-2269): "The amount of any asset that is eligible HQLA and any amounts payable to the Board-regulated institution with respect to that asset". 249.33(e) (L2324-2326): "100 percent of all contractual payments due to the Board-regulated institution on securities it owns that are not eligible HQLA." 249.33(a)(3) (L2266): "The amount of any credit or liquidity facilities extended to the Board-regulated institution". 249.33(a)(1) (L2259-2260): "Amounts the Board-regulated institution holds in operational deposits at other regulated financial companies". 249.22(a)(2): eligible HQLA must be under the control of the liquidity risk management function.

**Agency reading.** None found.

**Reporting treatment.** I.O.6 (L1860-1872) and I.O.8 (L1883-1897) use the Treasury Control field "to identify payments receivable related to securities that are similarly flagged in the Inflows-Assets table". The FR 2052a defines Treasury Control (L1015-1022) as meeting the eligible-HQLA operational requirements other than unencumbrance. App VI table (116) (L7650-7668) maps I.O.6 and I.O.8 with Collateral Class HQLA and Treasury Control N to 'Securities Cash Inflow Amount (§.33(e))'. I.O.4 (L1848-1851) reports committed facilities purchased.

**Analysis.** Analysis: the Treasury Control flag is the FR 2052a proxy for the 249.22(a) operational requirements, so it correctly separates (a)(4) from (e). In stress forecasting, the engine likewise gives I.O.4 no value (D-72), which is consistent.

**Open items.** None.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 8, passed 7, not re-performed 0

- **F-B-08** (Low; status after re-check: Resolved). Issue: The App VI mapping of the Treasury Control = N HQLA case to 249.33(e) is cited to the repo ('LCR188 in the repo mapping'), not to the FR 2052a. The substance is correct: App VI table (116) maps I.O.6 and I.O.8, Collateral Class HQLA, Treasury Control N, to 249.33(e). Required action: Cite App VI table (116). Counsel (Corrected): Repo citation 'LCR188' replaced with App VI table (116), which maps I.O.6 and I.O.8 with Collateral Class HQLA and Treasury Control N to 249.33(e). Re-check note: Resolved. Repo citation replaced with App VI table (116). Re-read fr2052a.txt L7650-7668 (2025-02-26): PID I.O.6 and I.O.8, Collateral Class HQLA, Treasury Control N, heading 'Securities Cash Inflow Amount (§.33(e))'.

### Q-031: LCR - inflows (materiality Low)

**Question.** May the engine take the I.O.5 Lock-up Balance as already embodying the §249.33(g)(1)-(3) day-30 recomputation of the broker-dealer segregated account requirement, rather than recomputing it from the underlying flows?

**Why it matters.** If the reported balance does not reflect the (g) method, the segregated-account inflow could be over- or understated. No broker-dealer material entity in the build.

**Provisions in tension.** 12 CFR 249.33(g); 249.31(a)(5); FR 2052a I.O.5; Appendix VI table (139). | part249.txt L2433-2436: "A Board-regulated institution's broker-dealer segregated account inflow amount is the fair value of all assets released from broker-dealer segregated accounts maintained in accordance with statutory or regulatory requirements for the protection of customer trading assets" | fr2052a.txt L1854-1856: "Refers to inflows related to broker-dealer segregated accounts, as set forth in the LRM Standards. The I.O.[Maturity Bucket] value must reflect the date of the next scheduled calculation"

**Current engine treatment.** Assumed to embody the recomputation (spec 02 §15.18).

**Alternatives.** Recompute the (g) amount from the day-30 projected flows consistent with §§249.32 / 249.33.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: instruction definition maps directly to the rule paragraph.

**Short answer.** Yes, with a control. The FR 2052a defines I.O.5 as the broker-dealer segregated account inflows 'as set forth in the LRM Standards', reported in the bucket of the next scheduled reserve computation. That is the 249.33(g) amount measured with the 249.31(a)(5) timing, so the engine may rely on it. The firm remains responsible for computing it by the (g)(1)-(3) method.

**Recommended position.** Keep the treatment. Record that the engine relies on the reported I.O.5 as the (g) amount, and require the reporting entity to attest that the day-30 customer reserve requirement is projected consistently with the 249.32 / 249.33 assumptions, with any decrease reported as the inflow and an increase floored at zero. Not relevant to the current synthetic firm (no broker-dealer material entity).

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.33(g) (L2433-2455): the inflow is "the fair value of all assets released from broker-dealer segregated accounts maintained in accordance with statutory or regulatory requirements for the protection of customer trading assets", computed by projecting the required customer reserve balance "as of 30 calendar days from the calculation date by assuming that customer cash and collateral positions have changed consistent with the outflow and inflow calculations required under §§ 249.32 and 249.33"; a decrease is the inflow amount, an increase gives zero. 249.31(a)(5): maturity is "the date of the next scheduled calculation of the amount required under applicable legal requirements".

**Agency reading.** None found.

**Reporting treatment.** I.O.5 (L1853-1858): "inflows related to broker-dealer segregated accounts, as set forth in the LRM Standards. The I.O.[Maturity Bucket] value must reflect the date of the next scheduled calculation". App VI table (139) maps I.O.5 to 249.33(g).

**Analysis.** Analysis: recomputing the amount from underlying flows would need customer-level data that the FR 2052a does not carry. Relying on the reported figure is the design of the report.

**Open items.** None for the current firm; add the attestation if a broker-dealer becomes material.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 5, passed 5, not re-performed 0

No findings.

### Q-032: LCR - maturity and add-on (materiality Medium)

**Question.** In §249.30(a), does the outflow adjustment percentage multiply the maturity mismatch add-on as well as net outflows, and in §249.30(b) are the "inflow amounts" used in the net cumulative maturity outflow uncapped (the 75% cap of (a)(2) not applied inside the add-on)?

**Why it matters.** Whether the 85% OAP also scales the add-on changes TNCO by 15% of any add-on (spec 02 §15.2 warns that engines applying the OAP differently misstate TNCO); capping inflows inside the add-on would raise the add-on. Add-on is 0 on 2026-12-10, so no effect on the as-of LCR.

**Provisions in tension.** 12 CFR 249.30(a)(1)-(3); 249.30(b)(1)-(2); FR 2052a Appendix VI TNCO formula. | part249.txt L1540-1542: "net cash outflow amount equals the Board-regulated institution's outflow adjustment percentage as determined under paragraph (c) of this section multiplied by:" | part249.txt L1552: "(3) The maturity mismatch add-on as calculated under paragraph (b) of this section." | part249.txt L1561-1562: "minus the sum of the inflow amounts for instruments or transactions identified in § 249.33(c), (d), (e), and (f)"

**Current engine treatment.** TNCO = OAP x (outflows - min(inflows, 75% outflows) + add-on); add-on from uncapped weighted inflows day by day (D-49; spec 02 §4, §10, §15.2).

**Alternatives.** (a) OAP applies to (1) minus (2) only. (b) Inflows inside the add-on are limited consistently with the 75% cap.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: the structure of the verified text is unambiguous.

**Short answer.** Yes on both. In 249.30(a), the outflow adjustment percentage multiplies the whole expression: outflows, minus capped inflows, plus the maturity mismatch add-on. In 249.30(b), the add-on uses 'inflow amounts' for the listed categories with no reference to the 75% cap of (a)(2), so the inflows inside the add-on are uncapped.

**Recommended position.** Keep the treatment: TNCO = OAP x (outflows - min(inflows, 75% x outflows) + add-on), with the add-on computed from uncapped (c)-(f) inflows. Record the textual basis. Alternative (a), OAP on (1) minus (2) only, conflicts with the paragraph structure: (a)(1)-(3) are all items 'multiplied by' the OAP. Alternative (b), capping inflows in the add-on, has no textual basis.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.30(a) (L1540-1552): "total net cash outflow amount equals the Board-regulated institution's outflow adjustment percentage as determined under paragraph (c) of this section multiplied by: (1) The sum of the outflow amounts calculated under § 249.32(a) through (l); minus (2) The lesser of: (i) The sum of the inflow amounts calculated under § 249.33(b) through (g); and (ii) 75 percent of the amount calculated under paragraph (a)(1) of this section; plus (3) The maturity mismatch add-on as calculated under paragraph (b) of this section." 249.30(b)(1)(i) (L1558-1563): "... minus the sum of the inflow amounts for instruments or transactions identified in § 249.33(c), (d), (e), and (f) that have a maturity date prior to or on that calendar day." 249.30(c) Table 1: 85 percent for a Category III institution with less than $75 billion average wSTWF.

**Agency reading.** None retrieved (tailoring rule preamble, 84 FR Nov. 1, 2019, not retrieved).

**Reporting treatment.** FR 2052a App VI, LCR calculation formulas (PDF page 109, Appendix VI page 2, rendered and read): "Total Net Cash Outflows = Outflow Adjustment Percentage * [ Outflow values * Respective outflow rates - MIN [ Inflow values * Respective inflow rates, .75(Outflow values * Respective outflow rates) ] + Maturity mismatch add on ]", and the add-on as MAX[0, largest net cumulative maturity outflow] - MAX[0, net day 30 cumulative maturity outflow] inside the OAP brackets.

**Analysis.** Analysis: the colon after 'multiplied by' introduces all three items, and the add-on is item (3). The cap in (a)(2) is defined by reference to (a)(1) only and is not carried into (b). The add-on is zero on 2026-12-10, so there is no effect on the as-of LCR.

**Open items.** None.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Tailoring final rule amending part 249, cited in the eCFR history of 249.30 as 84 FR 59275 (Nov. 1, 2019); preamble not retrieved (tier 3, 2019-11-01, verified N)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 5, passed 4, not re-performed 0

- **F-B-09** (Low; status after re-check: Resolved). Issue: Reporting treatment cites the App VI TNCO formula 'per spec 02 section 10' (engine documentation) rather than the FR 2052a. The App VI formula (structure legible in the extracted text) applies the outflow adjustment percentage over outflows, capped inflows and the maturity mismatch add-on, so the substance is right. Required action: Cite App VI directly (render the page if needed). Counsel (Corrected): The engine-spec citation is replaced by a direct quote of the App VI Total Net Cash Outflows formula, read from the rendered PDF page; substance unchanged. Re-check note: Resolved. Engine-spec cite replaced with a quote of the App VI TNCO formula. Auditor rendered PDF page 109 of 'FR_2052a as of 2025_02_26.pdf' (Appendix VI page 2) with pdftoppm: the quoted formula matches the page; the add-on (MAX[0, largest net cumulative maturity outflow amount] - MAX[0, net day 30 cumulative maturity outflow amount]) is paraphrased outside quotation marks, acceptable.

### Q-033: LCR - maturity and add-on (materiality Medium)

**Question.** For open-maturity items: (i) is "30 calendar days or less" in Appendix VI correctly read to include the Open bucket; (ii) are open collateralized operational deposits (O.D.4 / O.D.7, App VI (j)(1) and (j)(2)(ii) tables 84-85) excluded from the day-1 rule and therefore from the add-on even though App VI tags them "open = day 1"; and (iii) should open §249.32(k) foreign central bank borrowings be excluded from the add-on because §249.30(b)(3) omits (k) although §249.31(a)(4) assigns them day 1?

**Why it matters.** Including open operational deposits or (k) items on day 1 can create or raise the add-on; excluding Open from the 30-day window would remove large balances from TNCO. Add-on 0 on the as-of date.

**Provisions in tension.** 12 CFR 249.31(a)(4); 249.30(b)(3); FR 2052a Appendix VI footnote 2. | part249.txt L1725-1729: "With respect to a transaction that has an open maturity, is not an operational deposit, and is subject to the provisions of § 249.32(h)(2), (h)(5), (j), or (k) or § 249.33(d) or (f), the maturity date is the first calendar day after the calculation date." | part249.txt L1595-1597: "Other than the transactions identified in § 249.32(h)(2), (h)(5), or (j) or § 249.33(d) or (f), the maturity of which is determined under § 249.31(a), transactions that have an open maturity are not included in the calculation of the maturity mismatch add-on." | fr2052a.txt L4944-4945: "the LCR calculation will convert Open to day 1 pursuant to section 31(a)(4) of the LCR Rule."

**Current engine treatment.** {LE30} includes Open (spec 02 §5, §15.8; D-10); open operational deposits overridden to no day-1 tag (D-46; draft had applied day 1, fixed); open (k) items excluded from the add-on (spec 02 §15.7).

**Alternatives.** (a) Follow the App VI day-1 tag for collateralized operational deposits. (b) Include open (k) borrowings on day 1 per §249.31(a)(4).

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: (i) and (ii) follow from text; (iii) rests on reconciling two provisions.

**Short answer.** Yes on all three. (i) 249.31(a)(4) treats every open-maturity transaction under 249.32 as maturing within 30 days, so Open is inside the 30-day window. (ii) Open operational deposits are carved out of the day-1 rule in 249.31(a)(4). They therefore have no specific day and are left out of the add-on, despite App VI's generic day-1 tag. (iii) 249.30(b)(3) lists the open-maturity items that count in the add-on, (h)(2), (h)(5), (j) and 249.33(d), (f), and omits (k). Open (k) borrowings are excluded from the add-on even though 249.31(a)(4) gives them day 1 for other purposes.

**Recommended position.** Keep the treatment (D-10, D-46, spec 02 section 15.7) and record the reading. Alternative (a), App VI day-1 for collateralized operational deposits, conflicts with the operational-deposit carve-out. Alternative (b), including open (k) items on day 1, has some force because 249.31(a)(4) names (k), but it conflicts with the closed list in 249.30(b)(3), which controls the add-on. Seek confirmation if open foreign central bank borrowing becomes material.

**Engine assessment detail.** AGREE

**Rule text.** 12 CFR 249.31(a)(4) (L1725-1729): "With respect to a transaction that has an open maturity, is not an operational deposit, and is subject to the provisions of § 249.32(h)(2), (h)(5), (j), or (k) or § 249.33(d) or (f), the maturity date is the first calendar day after the calculation date. Any other transaction that has an open maturity and is subject to the provisions of § 249.32 shall be considered to mature within 30 calendar days of the calculation date." 249.30(b)(3) (L1595-1597): "Other than the transactions identified in § 249.32(h)(2), (h)(5), or (j) or § 249.33(d) or (f), the maturity of which is determined under § 249.31(a), transactions that have an open maturity are not included in the calculation of the maturity mismatch add-on."

**Agency reading.** None found.

**Reporting treatment.** FR 2052a Appendix VI introduction (L4944-4945): "the LCR calculation will convert Open to day 1 pursuant to section 31(a)(4) of the LCR Rule"; App VI tables (84)-(85) carry the generic open = day 1 add-on tag for collateralized operational deposits.

**Analysis.** Analysis: (b)(3) is the specific provision for the add-on and is a closed list. 249.31(a)(4) sets maturity dates for every purpose. The add-on uses a maturity date only for items (b)(3) lets in. An operational deposit's open maturity is not determined as a specific day under 249.31(a), so the (b)(3) proviso does not reach it. The add-on is zero on the as-of date.

**Open items.** Confirm the (k) add-on reading with the Federal Reserve if open foreign central bank borrowings arise.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 6, passed 6, not re-performed 0

No findings.

### Q-034: LCR - maturity and add-on (materiality Medium)

**Question.** Under §249.31(a)(3), when collateral received in secured lending has been re-pledged and the onward secured funding matures after day 30, does the later-of rule move the secured lending inflow outside the 30-day window entirely (no inflow), and does the rule apply to the routed unsecured-excess part of the same lending?

**Why it matters.** Removing such inflows lowers inflows and changes the add-on day profile. Size not recorded.

**Provisions in tension.** 12 CFR 249.31(a)(3); FR 2052a Effective Maturity Bucket. | part249.txt L1716-1723: "to the extent the transaction is secured by collateral that has been pledged in connection with either a secured funding transaction or asset exchange that has a remaining maturity of 30 calendar days or less as of the calculation date, the maturity date is the later of the maturity date determined under paragraph (a)(2) of this section for the secured lending transaction or asset exchange or the maturity date determined under paragraph (a)(1) of this section for the secured funding transaction or asset exchange for which the collateral has been pledged."

**Current engine treatment.** Add-on day = later of the lending's own day and the onward pledge's day; if the onward pledge ends beyond day 30 the record leaves the 30-day window; not applied to unsecured-excess lines (D-48; draft errors fixed and tested).

**Alternatives.** (a) The rule as written covers only onward transactions with 30 days or less remaining, so a longer onward pledge leaves the lending on its own maturity. (b) Apply the later-of date to the unsecured excess too.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: verified text; the interaction of (a)(3) and (f)(1)(i) is analysis.

**Short answer.** The engine reaches the right economic result through the wrong provision. Read literally, 249.31(a)(3) applies only where the onward secured funding or asset exchange has 30 calendar days or less remaining. If the onward pledge runs past day 30, (a)(3) does not apply, and the lending keeps its own maturity under (a)(2). However, 249.33(f)(1)(i) (and (f)(2)(i) for asset exchanges) then gives a 0% inflow 'to the extent' the payments are secured by collateral that has been rehypothecated and will not be returned within 30 days. So the inflow is nil either way. Neither provision reaches the routed unsecured excess, which is not secured by any collateral.

**Recommended position.** Recommendation: re-base D-48 on the rule text. (1) Apply 249.31(a)(3) (later-of date) only where the onward transaction matures within 30 days. (2) Where it matures after day 30, keep the lending on its own date but weight the re-used portion at 0% under (f)(1)(i) / (f)(2)(i), only to the extent of the re-used collateral (a partly re-used collateral pool leaves the rest at its normal (f) rate). (3) Keep the unsecured excess on its own maturity at its (d) rate. Alternative (b), applying the later-of date to the excess, has no textual basis.

**Engine assessment detail.** DOCUMENT: outcome largely correct; correct the stated basis to 249.33(f)(1)(i) / (f)(2)(i) and apply it pro rata to re-used collateral.

**Rule text.** 12 CFR 249.31(a)(3) (L1716-1723): for (f)(1)(iii)-(vii) secured lending or (f)(2)(ii)-(x) asset exchanges, "to the extent the transaction is secured by collateral that has been pledged in connection with either a secured funding transaction or asset exchange that has a remaining maturity of 30 calendar days or less as of the calculation date, the maturity date is the later of" the two dates. 249.33(f)(1)(i) (L2333-2337): "Zero percent of all contractual payments due to the Board-regulated institution pursuant to secured lending transactions, including margin loans extended to customers, to the extent that the payments are secured by collateral that has been rehypothecated in a transaction and, as of the calculation date, will not be returned to the Board-regulated institution within 30 calendar days". 249.33(f)(2)(i) is the asset exchange equivalent.

**Agency reading.** None found.

**Reporting treatment.** FR 2052a Effective Maturity Bucket identifies the maturity of the transaction in which received collateral has been re-used; App VI table (117) maps secured lending with collateral rehypothecated beyond 30 days to (f)(1)(i), and table (129) does the same for asset exchanges under (f)(2)(i).

**Analysis.** Analysis: (a)(3) and (f)(1)(i) cover the two halves of the same problem. (a)(3) covers onward pledges returning within the window; (f)(1)(i) covers those returning after it. The engine's 'leaves the 30-day window' result matches (f)(1)(i) in amount (no inflow), but it can mis-state the add-on day profile and over-exclude where only part of the collateral is re-used. Cite and apply (f)(1)(i) for the beyond-30-day case.

**Open items.** Test partially re-used collateral cases; confirm App VI tables (117) / (129) are applied before the maturity logic.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); FR 2052a Instructions incl. Appendix V and Appendix VI (Tier 5: reporting treatment only) (tier 5, 2025-02-26, verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Engine spec 02 LCR rules (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 5, passed 5, not re-performed 0

No findings.

### Q-035: LCR - tailoring (materiality Medium)

**Question.** When the outflow adjustment percentage or RSF adjustment percentage changes because the firm's category or wSTWF tier changes, must the engine apply the §249.30(d) / §249.105(c) transition (keep the lower percentage until the first day of the third calendar quarter after an increase; keep the higher until the first day of the next quarter after a decrease), and from which date does the change run (category determination date versus the FR Y-15 quarter)?

**Why it matters.** Without the transition, a move to the 100% tier would immediately take the LCR from 100.6% to about 85.5% and NSFR from 102.2% to about 86.9% (methodology §10); with it, the firm has until the third quarter.

**Provisions in tension.** 12 CFR 249.30(d)(1)-(2); 249.105(c)(1)-(2); FR 2052a Submission Summary transitions. | part249.txt L1624-1627: "may continue to use its previous lower outflow adjustment percentage until the first day of the third calendar quarter after the outflow adjustment percentage increases." | part249.txt L3214-3217: "must continue to use its previous higher required stable funding adjustment percentage until the first day of the first calendar quarter after the required stable funding adjustment percentage decreases."

**Current engine treatment.** Transition not implemented; a change takes effect on the next calculation (D-53, which cites "§249.30(c)(5)" whereas spec 02 cites §249.30(d)).

**Alternatives.** Implement the transitions with the change date and prior percentage as inputs (spec 02 §1 lists them as required engine inputs).

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** High: rule text verified; the FAQ confirms timing (its current status should be confirmed).

**Short answer.** Yes. 249.30(d) and 249.105(c) set the transitions. After an increase, the firm may keep the lower percentage until the first day of the third calendar quarter after the increase. After a decrease, it must keep the higher percentage until the first day of the first calendar quarter after the decrease. The Board's tailoring FAQ (Attachment B, Q9) says the change is deemed to occur in the quarter in which the FR Y-15 showing the new level is filed. Its example: an FR Y-15 for December 31 filed in the first quarter means 100% must apply no later than the first day of the fourth quarter. The engine implements neither transition, and D-53 cites a non-existent '249.30(c)(5)'.

**Recommended position.** Recommendation: implement the transitions with inputs (prior percentage, new percentage, and the quarter in which the triggering FR Y-15 (or other report) was filed), applying 249.30(d) to the OAP and 249.105(c) to the RSF adjustment percentage. Show the 'transition' and 'fully phased' ratios side by side in the EWS, since a move to 100% would take the LCR from 100.6% to about 85.5% (100.6 x 85/100) on the as-of data. Correct the D-53 citation to 249.30(d). Record that a voluntary earlier move to the higher percentage is permitted ('may continue').

**Engine assessment detail.** CHANGE: implement the 249.30(d) and 249.105(c) transitions keyed to the filing quarter of the triggering report; correct the D-53 citation.

**Rule text.** 12 CFR 249.30(d)(1) (L1622-1627): an institution whose OAP increases "may continue to use its previous lower outflow adjustment percentage until the first day of the third calendar quarter after the outflow adjustment percentage increases." 249.30(d)(2) (L1636-1641): after a decrease it "must continue to use its previous higher outflow adjustment percentage until the first day of the first calendar quarter after the outflow adjustment percentage decreases." 249.105(c)(1)-(2) (L3207-3217): the same for the required stable funding adjustment percentage. 249.3 'Average weighted short-term wholesale funding' (L176-178): the average of the four most recent quarters "as reported quarterly on the FR Y-15".

**Agency reading.** Federal Reserve, FAQs on the Tailoring Rules (SR 20-2), Attachment B A9: "average weighted short-term wholesale funding is deemed to change during the quarter in which" the FR Y-15 is filed; increase example: a Category III firm that "files an FR Y-15 during the first quarter of a calendar year (representing a December 31 as-of report date)" is "required to comply with a 100 percent outflow adjustment percentage no later than the first day of the fourth quarter"; decrease example: it must "continue using the 85 percent adjustment percentage until the first day of the second quarter". A8: a firm meets a new category "in the quarter in which" it files the report showing it. Tailoring rule preamble (Nov. 1, 2019) not retrieved.

**Reporting treatment.** FR 2052a submission frequency and bucket tailoring also change with category; transitions for reporting are set separately in the FR 2052a instructions (not analysed here).

**Analysis.** Analysis: without the transition, the engine would show an immediate breach on a tier change that the rule gives the firm until the third quarter to absorb. That would misstate compliance and could trigger a false BREACH status and notification workflow. The FAQ and the rule agree on the counting convention.

**Open items.** Confirm that the SR 20-2 tailoring FAQs remain in effect (the separate LCR FAQs were rescinded on 2026-02-10).

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); Federal Reserve, Frequently Asked Questions on the Tailoring Rules (SR 20-2 attachments), Attachment B Q1, Q8, Q9 (tier 4, 2020-01-13, rev. 2020-08-11 (current status not confirmed), verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y); Tailoring final rule amending part 249, cited in the eCFR history of 249.30 as 84 FR 59275 (Nov. 1, 2019); preamble not retrieved (tier 3, 2019-11-01, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 9, passed 9, not re-performed 0

No findings.

### Q-036: LCR - tailoring (materiality Low)

**Question.** On category determination and scope: (i) are the 12 CFR 252.5 indicators (wSTWF, nonbank assets, off-balance-sheet exposure, cross-jurisdictional activity) defined by reference to FR Y-15 (the repo marks this UNVERIFIED), and what does "Category I" mean in §249.10(b), which part 249 does not define; (ii) does a Category III depository-institution subsidiary of this firm calculate its own LCR / NSFR, and at which percentage; (iii) for a Category IV firm below $50bn (not subject), is it acceptable to present an internal "LCR-equivalent" at 100% and to downgrade a below-100% result from BREACH to RED?

**Why it matters.** Category drives OAP / RSF tier, FR 2052a frequency, limits under 252.34(g)(2) and stress-test frequency. Item (iii) does not apply to this Category III firm.

**Provisions in tension.** 12 CFR 249.1(b)(1)(i); 249.3 category definitions; 249.10(b); 249.30(c) Table 1; 12 CFR 252.5 (not in local copies). | part249.txt L423-424: "A covered depository institution holding company that is identified as a Category IV banking organization pursuant to 12 CFR 252.5 or 12 CFR 238.10, as applicable;" | part249.txt L1614-1615: "consolidated subsidiary of such a Category III Board-regulated institution"

**Current engine treatment.** Category and avg wSTWF are configuration inputs, not computed (spec 02 §1; spec 04 A.1.1 UNVERIFIED); is_consolidated_sub_of_cat3_ge75 expresses the subsidiary tier (D-12); not-subject firms get regulatory = False, an internal LCR-equivalent at 100%, BREACH downgraded to RED (D-45, D-99).

**Alternatives.** (a) 252.5 indicators include items beyond FR Y-15. (b) A not-subject firm's internal metric should use the 70% tier it would face on crossing $50bn.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: 252.2 and part 249 definitions verified; the 'Category I' reading is analysis.

**Short answer.** (i) Partly. Under 12 CFR 252.2, weighted short-term wholesale funding, cross-jurisdictional activity and off-balance sheet exposure are taken from the FR Y-15, but total nonbank assets come from the FR Y-9LP, so the repo's 'all FR Y-15' statement is inaccurate. Part 249 does not define 'Category I'; read in context, 249.10(b) refers to a global systemically important BHC or GSIB depository institution (the GSIB tier in 252.5(b), which part 249 refers to as Category I; this is a reading, since current 252.5 does not use the label 'Category I'). (ii) Yes: a state member bank subsidiary with $10bn or more in assets is a 'Category III Board-regulated institution' and calculates its own LCR and NSFR at 85% while the parent is below $75bn wSTWF. (iii) Not applicable to this Category III firm; an internal metric for a firm not subject to the LCR is acceptable if clearly labelled as non-regulatory.

**Recommended position.** Recommendation: (1) Correct spec 04 A.1.1 to cite 252.2 (FR Y-15 for wSTWF, cross-jurisdictional activity and total exposure; FR Y-9LP for nonbank assets) and remove the UNVERIFIED flag for those points. (2) Record the 'Category I' reading. (3) Confirm that the subsidiary flag gives 85% when the parent is below $75bn and 100% only for subsidiaries of a parent at or above $75bn (D-12). National bank or state nonmember bank subsidiaries fall under 12 CFR part 50 or 329 instead. (4) For D-45 / D-99, document that the internal LCR-equivalent is non-regulatory; the 100% figure is a reasonable conservative internal choice (alternative: the 70% Category IV tier).

**Engine assessment detail.** DOCUMENT: correct the indicator source citations, record the 'Category I' reading and the subsidiary-percentage logic; no calculation change for the consolidated firm.

**Rule text.** 12 CFR 249.10(b) (L1111-1115): a firm that was Category IV "must begin calculating ... each business day beginning on the first day of the fifth quarter after becoming a Category I Board-regulated institution, Category II Board-regulated institution, or Category III Board-regulated institution." 249.3 'Category III Board-regulated institution' (L302-321): (1) a covered depository institution holding company "identified as a Category III banking organization pursuant to 12 CFR 252.5 or 12 CFR 238.10"; (3) a state member bank that is a consolidated subsidiary of such a company and has average total consolidated assets "equal to $10 billion or more". 249.30(c) Table 1 (L1613-1615): 85 percent for a Category III institution with less than $75 billion average wSTWF "and any Category III Board-regulated institution that is a consolidated subsidiary of such a Category III Board-regulated institution". 249.1(b)(1)(i)(E): Category IV with $50 billion or more wSTWF is subject. 12 CFR 252.2 (eCFR 2026-12-09): weighted short-term wholesale funding is "as reported on the FR Y-15"; total nonbank assets of a U.S. BHC are "as reported on the FR Y-9LP"; off-balance sheet exposure uses total exposure "as reported ... on the FR Y-15". 12 CFR 252.5 (eCFR up to date as of 2026-12-09): paragraph (b) is headed "Global systemically important BHC." and paragraphs (c)-(e) define Category II, III and IV banking organizations; the section does not use the term 'Category I'.

**Agency reading.** Tailoring FAQs (SR 20-2), Attachment B Q1: indicators "are calculated as the average of the amounts reported" over the four most recent quarters; Attachment A Q2: a Category IV firm under $50bn wSTWF "will not be subject to the LCR rule". No retrieved guidance addresses depository-institution subsidiaries.

**Reporting treatment.** FR 2052a S.L.6 is reported only by entities subject to the LCR on a standalone basis; S.DC.17 and S.DC.19 are optional for Category III firms below $75bn.

**Analysis.** Analysis: Category is a configuration input for this firm and is not in doubt on the recorded facts. The corrections are about documentation accuracy. The subsidiary LCR depends on its charter: the Board's part 249 applies to state member banks.

**Open items.** Identify charter type and size of each depository subsidiary to confirm which of parts 249, 50 or 329 applies.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 2026-12-09, verified Y); 12 CFR 252.2 definitions (eCFR) (tier 2, up to date as of 2026-12-09, verified Y); 12 CFR 252.5 categorization (eCFR) (tier 2, up to date as of 2026-12-09, verified Y); Federal Reserve, Frequently Asked Questions on the Tailoring Rules (SR 20-2 attachments), Attachment B Q1, Q8, Q9 (tier 4, 2020-01-13, rev. 2020-08-11 (current status not confirmed), verified Y); Engine decisions log (engine documentation, not authority) (tier n/a, repo as-of 2026-12-10, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 9, passed 8, not re-performed 0

- **F-B-10** (Low; status after re-check: Resolved). Issue: Answer calls 252.5(b) 'the Category I tier'; current 252.5 does not use the label 'Category I' (it names the global systemically important BHC in (b) and Categories II-IV in (c)-(e)). Counsel's 252.5 source is dated 2026-10-23 (stored copy) rather than the current 12/09/2026 text. Result unchanged; the reading is labelled analysis. Required action: Rephrase as 'the GSIB tier in 252.5(b), which part 249 refers to as Category I (reading)'; update the as-of date. Counsel (Corrected): 252.5(b) is now described as the GSIB tier, which part 249 refers to as Category I (a reading, since 252.5 does not use that label); the 252.5 source is updated to the current eCFR text up to date as of 2026-12-09. Re-check note: Resolved. 252.5(b) now described as the GSIB tier, which part 249 refers to as Category I, labelled a reading; source updated to current eCFR. Re-fetched https://www.ecfr.gov/current/title-12/part-252/section-252.5 (up to date as of 12/09/2026): (b) 'Global systemically important BHC.', (c)-(e) 'Category II.', 'Category III.', 'Category IV.'; no 'Category I' label.

### Q-037: NSFR - ASF (materiality Low)

**Question.** For interest payable to non-financial wholesale counterparties maturing in less than six months and interest receivable from financial sector entities maturing in less than six months, should the NSFR use the rule-text paragraphs (§249.104(d)(1) 50% ASF; §249.106(a)(3)(ii) 15% RSF) or the App VIII factors (T43 0% ASF under §249.104(e)(5); T71 50% RSF under §249.106(a)(4)(iv))?

**Why it matters.** 12 records on the as-of date (D-64). The rule-text default gives more ASF on payables and less RSF on receivables than App VIII, i.e. a higher NSFR. Amount not recorded.

**Provisions in tension.** 12 CFR 249.104(d)(1), (e)(5); 249.106(a)(3)(ii), (a)(4)(iv); FR 2052a Appendix VIII T43, T71. | part249.txt L3157-3158: "Any other NSFR liability that matures less than six months from the calculation date and is not described in paragraphs (a) through (d) or (e)(1) through (4) of this section." | fr2052a.txt L10045: "(43) Interest payable to non-financial wholesale entities in < 6 months (§.104(e)(5))" | fr2052a.txt L10713: "(71) Other interest receivable in < 1 year (§.106(a)(4)(iv))"

**Current engine treatment.** Rule text by default, switch INTEREST_RULE_TEXT; payable re-weighted at 50% where the rule gives it (D-64). Note: spec 03 §14.A.7 says the engine follows App VIII and flags it; decisions.md D-64 (later) says the rule text is the default.

**Alternatives.** (a) Follow App VIII (interest payable is not "unsecured wholesale funding" but an "other liability"; receivable is "other asset"). (b) Rule text as implemented.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the definitions are verified and read literally, but no agency reading of accrued interest was retrieved, and App VIII points the other way.

**Short answer.** Follow the rule text, but split it by the instrument the interest is on. Interest payable to a non-financial wholesale counterparty on non-security funding (for example a deposit) is a liability to a wholesale counterparty that is not secured funding. That makes it unsecured wholesale funding at 50% ASF under §249.104(d)(1), and (e)(5) cannot reach it. Interest receivable from a financial sector entity on a loan is unsecured wholesale lending at 15% RSF under §249.106(a)(3)(ii). Interest on the firm's own securities, or on securities it holds, falls outside those definitions: 0% ASF and 50% RSF.

**Recommended position.** Recommendation: keep the INTEREST_RULE_TEXT default and record it as a policy position. Re-weight to 50% only interest payable on non-security wholesale funding from non-financials. Leave interest payable on own-issued securities, and records with a NULL counterparty, at 0% under (e)(3)/(e)(5). Apply 15% only to interest receivable on loans or placements to FSEs, and keep 50% for coupons receivable on securities held. Alternative reading: App VIII (0% / 50%), which treats all accrued interest as 'other' liabilities and assets. It is more conservative and is an acceptable fallback if the split cannot be evidenced.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.3 'Unsecured wholesale funding means a liability or general obligation of the Board-regulated institution to a wholesale customer or counterparty that is not a secured funding transaction.' §249.104(d)(1)(iii): 'Is not a security issued by the Board-regulated institution or an operational deposit placed at the Board-regulated institution'. §249.104(e)(5): 'Any other NSFR liability that matures less than six months ... and is not described in paragraphs (a) through (d) or (e)(1) through (4)'. §249.3 'Unsecured wholesale lending means a liability or general obligation of a wholesale customer or counterparty to the Board-regulated institution that is not a secured lending transaction or a security.' §249.106(a)(3)(ii)(A)-(B): matures less than six months; 'The borrower is a financial sector entity or a consolidated subsidiary thereof'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** FR 2052a App VIII T43 maps O.O.19 to non-financial wholesale 'or NULL' counterparties, < 6 months, under §.104(e)(5). T32 puts wholesale interest payable at 6 to 12 months under (d)(10), not (d)(1). T71 maps I.O.6 to 'Not Central Bank' counterparties, < 1 year, under §.106(a)(4)(iv). O.O.19 covers interest 'payable on the reporting entity's liabilities and equity'. I.O.6 covers interest 'receivable on securities and loans and leases'. The rules-of-construction note directs S.B.6 adjustments so that accrued interest agrees to the balance sheet.

**Analysis.** Analysis: (e)(5) is a residual paragraph, so it applies only where (a) to (d) do not. Accrued interest on a wholesale deposit is a general obligation to a wholesale counterparty, which fits (d)(1). Interest on an own-issued security is arguably part of the security, which (d)(1)(iii) excludes. In the same way, coupons on securities held fall outside 'unsecured wholesale lending', which excludes securities, and so default to (a)(4)(iv). The rule-text default raises the NSFR, so it needs a recorded basis. Separately, the conflict between spec 03 §14.A.7 and D-64 should be corrected in the spec.

**Open items.** 1. Confirm that the engine's re-weighting excludes interest on own-issued securities and NULL-counterparty O.O.19, and that the 15% applies only to loan interest receivable from FSEs. 2. Record a policy position and confirm it with the Federal Reserve. 3. Correct spec 03 §14.A.7 to match D-64. 4. Re-attempt the preamble (VII.C/VII.D) through another retrieval path.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 9, not re-performed 0

- **F-C-03** (Low; status after re-check: Resolved). Issue: Quotation truncated with no ellipsis; rule continues 'placed at the Board-regulated institution'. Meaning unchanged. Required action: Add the omitted words or an ellipsis. Counsel (Corrected): Completed the 249.104(d)(1)(iii) quotation with the omitted words 'placed at the Board-regulated institution'. No change to the answer or engine assessment. Re-check note: Q-037 rule_text now quotes 249.104(d)(1)(iii) in full: 'Is not a security issued by the Board-regulated institution or an operational deposit placed at the Board-regulated institution', matching part249.txt L3075-3076 (eCFR as of 12/09/2026).

### Q-038: NSFR - ASF (materiality Low)

**Question.** For trade-date payables and receivables, may FR 2052a-reported trade-date items be weighted at 0% (ASF T34 / RSF T53) without testing the five-business-day limits of §249.104(e)(1) and §249.106(a)(1)(v), given that FR 2052a cannot show how far past settlement a failed trade is (Forward Start Bucket = Open)?

**Why it matters.** Failed trades beyond the limit would move to a non-zero factor (other liability / other asset), lowering ASF or raising RSF. Size not recorded.

**Provisions in tension.** 12 CFR 249.104(e)(1); 249.106(a)(1)(v); FR 2052a Appendix VIII T34, T53. | part249.txt L3127-3130: "A trade date payable that results from a purchase by the Board-regulated institution of a financial instrument, foreign currency, or commodity that is contractually required to settle within the lesser of the market standard settlement period for the particular transaction and five business days from the date of the sale;" | part249.txt L3239-3240: "that has yet to settle but is not more than five business days past the scheduled settlement date;"

**Current engine treatment.** Failed settlements remain trade-date items; warning FAILED_TRADES_AS_TRADE_DATE (D-66; spec 03 §14.A.6).

**Alternatives.** Require an internal age-of-fail attribute and reclassify fails beyond five business days.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: the rule text is clear, but the residual factor for an aged fail depends on reading the receivable as unsecured wholesale lending.

**Short answer.** The two sides differ. On payables, §249.104(e)(1) tests only the contractual settlement period, so a failed regular-way purchase still qualifies for 0% ASF and needs no age-of-fail test. On receivables, §249.106(a)(1)(v) expressly requires that the receivable 'is not more than five business days past the scheduled settlement date'. A receivable that has failed for longer does not qualify for 0% and takes its residual factor: 15% for an FSE counterparty under (a)(3)(ii), or 50% under (a)(4)(iv).

**Recommended position.** Payables: keep 0% (T34) for failed regular-way purchases. Receivables: source the fail age from the settlement or fails system and re-weight receivables more than five business days past settlement. Until that is built, treat Forward Start Bucket = Open receivables as aged fails, or quantify them each month and record that they are immaterial. Alternative reading: proxying from the FR 2052a (the engine's current approach) is defensible only if aged fails are shown to be immaterial.

**Engine assessment detail.** CHANGE

**Rule text.** §249.104(e)(1): 'A trade date payable that results from a purchase ... that is contractually required to settle within the lesser of the market standard settlement period for the particular transaction and five business days from the date of the sale'. §249.106(a)(1)(v): 'A trade date receivable ... that is required to settle no later than the market standard, without extension, for the particular transaction, and that has yet to settle but is not more than five business days past the scheduled settlement date'. §249.101(d): open maturity matures 'on the first calendar day after the calculation date'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. FDIC staff memo (summary via fetch tool, not verbatim) describes 0% RSF for trade date receivables 'not more than five days past the scheduled settlement date'.

**Reporting treatment.** I.A.5 and O.S.8 Unsettled (Regular Way): 'Report failed settlements with a [Forward Start Bucket] value of "Open"'. App VIII T34 (I.A.5, Forward Start Amount) and T53 (O.S.8 Unsettled Regular Way) apply no Forward Start Bucket filter. FR 2052a therefore cannot show how long a trade has failed.

**Analysis.** Analysis: the payable test looks at the contract terms, which do not change when a trade fails. The receivable test looks at the actual position against the scheduled date. An aged-fail receivable is a claim on the buyer, matures on day 1 under §249.101(d), and falls to (a)(3)(ii) or (a)(4)(iv). The rule is explicit, so an unconditional 0% on receivables is not the recommended reading. Materiality is likely low.

**Open items.** 1. Engine change: add an age-of-fail input for T53 receivables. Records more than five business days past settlement go to 15% (FSE) or 50% (other). Pending that input, apply a conservative default for Open-bucket receivables or document why they are immaterial. 2. Narrow the FAILED_TRADES_AS_TRADE_DATE warning to receivables. 3. Confirm with the Federal Reserve that the payable side needs no age test.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); FDIC staff memorandum to Board on NSFR final rule (Oct. 20, 2020) (tier 4, 2020-10-20, verified N (summary via fetch tool, not verbatim)); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 6, not re-performed 1

No findings.

### Q-039: NSFR - ASF (materiality Medium)

**Question.** For retail deposits that App VIII does not map or maps by proxy: (i) is retail O.D.15 "Other Accounts" (official checks, merchant credits, lock box) a retail deposit other than stable or brokered at 90% under §249.104(c)(1); (ii) is a retail O.D.13 reciprocal deposit not fully insured a retail brokered deposit at 50% under §249.104(d)(7); and (iii) may "transactional account" for retail brokered deposits be proxied by Maturity Bucket = Open (App VIII T26 vs T35)?

**Why it matters.** (i) 90% vs a lower default; (ii) 50%; (iii) misclassification moves a brokered deposit between 50% and 0% ASF. Size not recorded.

**Provisions in tension.** 12 CFR 249.104(c)(1), (c)(2), (c)(4), (d)(7), (e)(2); FR 2052a O.D.13, O.D.15; Appendix VIII T12, T26, T35. | part249.txt L3045-3046: "A retail deposit (regardless of maturity or collateralization) other than a stable retail deposit or brokered deposit;" | part249.txt L3112-3113: "A brokered deposit provided by a retail customer or counterparty that is not described in paragraphs (c) or (e)(2) of this section;" | part249.txt L3139-3141: "A brokered deposit provided by a retail customer or counterparty that is not a brokered reciprocal deposit or sweep deposit, is not held in a transactional account, and matures less than six months from the calculation date;" | fr2052a.txt L2577-2579: "Refers to other deposit accounts that do not meet any of the definitions outlined above. Examples include but are not limited to cashier’s checks, money orders, other official checks, merchant credits, and lock box."

**Current engine treatment.** SUPP-NSFR-001 (O.D.15 retail 90%), SUPP-NSFR-002 (O.D.13 retail not FDIC 50%); transactional account proxied by Open per App VIII (spec 03 §14.A.10, §14.B).

**Alternatives.** (a) O.D.15 balances are not deposits of a retail customer (official checks are bank obligations) and fall under (d)(9) 50% or (e)(5) 0%. (b) Transactional status requires an account-level attribute, not the bucket.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: (ii) is clear rule text; (i) depends on deposit status and counterparty identification; (iii) is a reading of an undefined term.

**Short answer.** (i) Yes, conditionally. If an O.D.15 balance is a 'deposit' and the counterparty is a retail customer, it is a retail deposit and takes 90% ASF under §249.104(c)(1), or 95% only if it meets the stable retail deposit test. (ii) Yes. A reciprocal deposit from a retail customer that is not entirely insured fails (c)(2) and is excluded from (c)(4) and (e)(2), so it takes 50% under §249.104(d)(7). (iii) No. Maturity Bucket = Open shows only that there is no contractual maturity, not that the account is transactional. A non-transactional Open brokered retail deposit matures on day 1 and takes 0% under (e)(2), not 50%.

**Recommended position.** (i) Keep SUPP-NSFR-001 for balances where a retail payee or purchaser is identified. Treat O.D.15 balances with no identifiable retail counterparty as wholesale (for example 50% under (d)(1) for non-financial counterparties), and record the basis. (ii) Keep SUPP-NSFR-002. (iii) Recommendation: add an account-level transactional flag. Without it, assign Open non-reciprocal brokered retail deposits 0% under (e)(2), which is conservative. The alternative App VIII reading (Open = transactional, 50%) needs a documented basis and confirmation from the Federal Reserve.

**Engine assessment detail.** CHANGE

**Rule text.** §249.104(c)(1): 'A retail deposit (regardless of maturity or collateralization) other than a stable retail deposit or brokered deposit'. §249.104(c)(2): 'A brokered reciprocal deposit where the entire amount is covered by deposit insurance'. §249.104(d)(7): 'A brokered deposit provided by a retail customer or counterparty that is not described in paragraphs (c) or (e)(2) of this section'. §249.104(e)(2): '... is not a brokered reciprocal deposit or sweep deposit, is not held in a transactional account, and matures less than six months'. §249.3 'Retail deposit means a demand or term deposit that is placed with the Board-regulated institution by a retail customer or counterparty, other than a brokered deposit.' 'Deposit' means a deposit under FDI Act section 3(l). Whether official checks are 3(l) deposits: [UNVERIFIED - training knowledge; confirm at 12 U.S.C. 1813(l) on uscode.house.gov].

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. The LCR uses the same phrase as a separate condition: §249.32(g)(3)-(4) 'held in a transactional account with no contractual maturity date'. That suggests 'transactional' and 'no contractual maturity' are distinct conditions.

**Reporting treatment.** O.D.15 'Other Accounts' gives examples of 'cashier's checks, money orders, other official checks, merchant credits, and lock box' and requires supervisory notification of any balance. App VIII has no O.D.15 retail table and no O.D.13 'Not FDIC' retail table. T12 requires Insured = FDIC, which is defined as 'deposits fully insured'. T26 treats Maturity Bucket 'Open' as transactional (50%), and T35 is '< 6 Months, but not Open' (0%).

**Analysis.** Analysis: (ii) follows directly from the text, because 'entire amount' matches the 2052a 'fully insured' flag. On (iii), App VIII's proxy gives a higher ASF than the rule allows for non-transactional open-maturity brokered savings or money market products. On (i), official checks are bank obligations whose holder is often unknown. Where the holder is unknown, the retail classification cannot be evidenced.

**Open items.** 1. Engine change for (iii): add a transactional-account attribute. Without it, apply 0% to Open O.D.8 retail records instead of T26. 2. For (i), confirm 3(l) deposit status and how counterparty is identified for O.D.15 balances. 3. Confirm the treatment with the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 10, passed 9, not re-performed 1

No findings.

### Q-040: NSFR - ASF (materiality Medium)

**Question.** For liabilities that App VIII does not map, are the rule-text defaults right: O.S.8 firm shorts at 50% (six months to one year, §249.104(d)(10)) and 100% (one year or more, §249.104(a)(2)); and, by counterparty and maturity, O.D.9 from wholesale counterparties, O.W.1 to O.W.13 / O.W.16 held by retail with maturity one year or more (100%, as securities are excluded from (d)(9)), O.W.18 wholesale one year or more (100%), and O.S.7 customer shorts (FSE / central bank six to twelve months 50%; wholesale one year or more 100%)?

**Why it matters.** Gap records would otherwise get no ASF. Only the O.S.8 rows are implemented as scored rules; the others have no supplementary rule and none occur in the generated data.

**Provisions in tension.** 12 CFR 249.104(a)(2), (d)(4), (d)(9), (d)(10); FR 2052a Appendix VIII T3 to T7, T32, T33, T42. | part249.txt L3020-3022: "An NSFR liability that has a maturity of one year or more from the calculation date, is not described in paragraph (d)(9) of this section, and is not a retail deposit or brokered deposit provided by a retail customer or counterparty." | part249.txt L3121-3122: "Any other NSFR liability that matures six months or more, but less than one year, from the calculation date and is not described in paragraphs (a) through (c) or (d)(1) through (d)(9) of this section."

**Current engine treatment.** SUPP-NSFR-004 / -005 scored; other gaps documented with proposed defaults and would surface as unmatched records (spec 03 §14.B; D-35).

**Alternatives.** (a) Firm shorts are not NSFR liabilities in their own right (the short is covered under §249.106(d) on the asset side). (b) Retail-held long-term securities fall in (d)(9) or (c).

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the paragraphs are verified, but a short position's maturity and the GAAP presentation are firm facts.

**Short answer.** Yes, the rule-text defaults are right. A firm short is a balance-sheet liability under GAAP and therefore an NSFR liability. §249.102(a) requires it to get an ASF factor: (d)(10) 50% at six to twelve months and (a)(2) 100% at one year or more. §249.106(d) adds RSF on the asset side; it does not replace that ASF. The other proposed defaults follow the counterparty and maturity paragraphs. One caveat on firm shorts only: they normally have open maturity, so under §249.101(d) they mature on day 1 and fall in (e)(5) at 0%. Free credits do not follow that path: open-maturity free credits owed to retail customers take 50% under (d)(9) whatever their maturity, those from non-financial wholesale counterparties take 50% under (d)(1) (open maturity is less than one year), and only those from financial sector entities or central banks take 0% under (e)(4).

**Recommended position.** Keep SUPP-NSFR-004/-005. Add scored supplementary rules for the documented gaps so that they do not depend on unmatched-record handling: O.D.9 wholesale and O.W.18 wholesale by counterparty and maturity, and O.W securities held by retail at ≥ 1 year at 100%. Record that a Maturity Bucket other than Open on O.S.8 must be evidenced, because shorts normally have no contractual maturity. Alternative reading (a) in the register is rejected: §249.106(d) operates in addition to the ASF.

**Engine assessment detail.** AGREE

**Rule text.** §249.3 'NSFR liability means any liability or equity reported on a Board-regulated institution's balance sheet that is not an NSFR regulatory capital element.' §249.104(a)(2): 'An NSFR liability that has a maturity of one year or more ..., is not described in paragraph (d)(9) of this section, and is not a retail deposit or brokered deposit provided by a retail customer or counterparty.' §249.104(d)(9): 'An NSFR liability owed to a retail customer or counterparty that is not a deposit and is not a security issued by the Board-regulated institution'. §249.104(d)(1): 'Unsecured wholesale funding that: (i) Is not provided by a financial sector entity, a consolidated subsidiary of a financial sector entity, or a central bank; (ii) Matures less than one year from the calculation date; and (iii) Is not a security issued by the Board-regulated institution or an operational deposit placed at the Board-regulated institution'. §249.104(e)(4)(ii): 'The NSFR liability matures less than six months from the calculation date or has an open maturity'. §249.104(e)(5): 'Any other NSFR liability that matures less than six months ... and is not described in paragraphs (a) through (d) or (e)(1) through (4)'. §249.104(d)(10): 'Any other NSFR liability that matures six months or more, but less than one year ...'. §249.106(d): 'When an NSFR liability ... results from the Board-regulated institution selling an off-balance sheet asset (for instance, in the case of a short sale)'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** App VIII maps O.S.8 only at < 6 months (T42, (e)(5)). It maps O.S.7 in T18, T29 and T39 only. O.W.18 (Free Credits) appears in T16, T20, T28 and T37, with no wholesale ≥ 1 year table: T16 maps it for non-financial wholesale at '< 1 Year' (which includes Open, footnote 2) to §.104(d)(1), T28 for retail and small business with no maturity filter to §.104(d)(9), and T37 for financial sector entities and central banks at '< 6 Months' to §.104(e)(4). This agrees with the rule text. O.D.9 appears only with retail counterparties (T9, T13). T3 requires 'Not Retail or Small Business' for securities ≥ 1 year.

**Analysis.** Analysis: §249.106(d)(3) assigns RSF to the asset that results from a short sale, while the short liability is a separate balance-sheet item that §249.102(a) requires to carry an ASF factor. Securities are excluded from (d)(9), so a retail-held own security at ≥ 1 year is outside every carve-out in (a)(2) and takes 100%. A sweep deposit from a wholesale counterparty is a wholesale deposit, because (b)(2), (c)(3) and (d)(8) are retail-only. These gaps do not occur in the generated data. The open-maturity caveat applies to firm shorts (T42, (e)(5)) because no earlier paragraph captures them; free credits are captured earlier by (d)(1), (d)(9) or (e)(4), and (e)(5) is residual.

**Open items.** 1. Convert the documented gap defaults into scored supplementary rules. 2. Confirm how maturity is assigned to O.S.7/O.S.8 records reported outside the Open bucket.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Fail) | claims tested 8, passed 7, not re-performed 0

- **F-C-04** (High; status after re-check: Resolved). Issue: Wrong rate for free credits. 104(e)(5) applies only to liabilities 'not described in paragraphs (a) through (d)'. Retail free credits are NSFR liabilities owed to a retail customer that are not deposits or securities: 104(d)(9), 50%, regardless of maturity. Open-maturity free credits from non-financial wholesale counterparties are unsecured wholesale funding maturing in under one year: 104(d)(1), 50%. Only FSE / central bank free credits reach (e)(4) at 0%. App VIII agrees (T16 (d)(1), T28 (d)(9) for O.W.18). The statement holds for firm shorts (T42, (e)(5)), not for free credits. Required action: Restrict the caveat to firm shorts; state that open-maturity free credits take 50% under (d)(9) (retail) or (d)(1) (non-financial wholesale) and 0% only under (e)(4) (FSE/central bank). Counsel (Corrected): Restricted the open-maturity 0% caveat to firm shorts (e)(5); stated that open-maturity free credits take 50% under (d)(9) (retail) or (d)(1) (non-financial wholesale) and 0% only under (e)(4) (FSE/central bank), added the quotes and App VIII T16/T28/T37 mapping. Engine assessment stays AGREE (the defaults under review were not affected). Re-check note: Q-040 short answer restricts the open-maturity 0% caveat to firm shorts ((e)(5)) and states free credits take 50% under (d)(9) (retail, any maturity) or (d)(1) (non-financial wholesale, open maturity is under one year via 101(d)) and 0% only under (e)(4) (FSE/central bank). Re-verified against part249.txt: (d)(1)(i)-(iii) L3062-3076 (new quote matches verbatim), (d)(9) L3118-3119, (e)(4)(ii) 'matures less than six months from the calculation date or has an open maturity' L3151-3152 (new quote matches), (e)(5) residual L3157-3158; 101(d) L2969-2971 (eCFR as of 12/09/2026). App VIII statements re-verified: T16 O.W.18, Non-Financial Wholesale, '< 1 Year' fn 2 -> (d)(1) (fr2052a.txt L9443-9463); fn 2 includes Open (L9485-9487); T28 O.W.18-19, Retail/Small Business, maturity '#' -> (d)(9) (L9712-9733); T37 FSE/Central Bank '< 6 Months' -> (e)(4) (L9909-9931). Reporting treatment is described as agreeing with the rule, not as the rule. Engine assessment AGREE unaffected.

### Q-041: NSFR - ASF (materiality Low)

**Question.** In applying App VIII counterparty filters: (i) may a NULL Counterparty on O.W products (where Counterparty is not required) be treated as wholesale / not retail, so it passes "Not Retail or Small Business" filters; (ii) may the firm's FR 2052a Retail / Small Business classification be relied on as the §249.3 "retail customer or counterparty" test; and (iii) where capital-eligible O.W.11 / O.W.12 (Loss Absorbency = Capital) maturing within one year match both T2 (100% capital) and T24 / T36 (securities by maturity), should T2 prevail?

**Why it matters.** NULL treated as retail would raise ASF on short wholesale debt (to 90% / 50%); T24 / T36 instead of T2 would cut short-dated capital instruments to 50% / 0%. Size not recorded.

**Provisions in tension.** 12 CFR 249.3 "Retail customer or counterparty"; 249.104(a)(1), (d)(5), (e)(3); FR 2052a Appendix VIII T2, T24, T36. | part249.txt L890-894: "A business customer, but solely if and to the extent that: (i) The Board-regulated institution manages its transactions with the business customer, including deposits, unsecured funding, and credit facility and liquidity facility transactions, in the same way it manages its transactions with individuals;" | part249.txt L3018: "(1) An NSFR regulatory capital element; or"

**Current engine treatment.** NOT_IN lets NULL through, IN does not (D-31; spec 03 §12.2, §14.D); firm classification relied on (spec 03 §14.D); T2 precedence, losing match kept inactive (D-34; spec 03 §14.C).

**Alternatives.** (a) NULL counterparty must be rejected as a data error. (b) An NSFR regulatory capital element maturing within one year is no longer a capital element (phase-out) and should take T24 / T36.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the definitions are verified and line up; Tier 2 amortisation mechanics under Regulation Q were not re-verified.

**Short answer.** (i) Yes for securities issued: §249.104(a)(2), (d)(5) and (e)(3) give the same result whoever holds the security, so treating a NULL counterparty as wholesale changes nothing. For non-security O.W products, the counterparty decides the factor, so a NULL there should be an exception rather than a default. (ii) Yes. The FR 2052a Retail and Small Business definitions track the §249.3 test, including the $1.5 million limit, so the firm's classification may be relied on if it is controlled. (iii) Yes, T2 should prevail for the amount that counts as capital. An amortised or phased-out portion that does not count is an NSFR liability and goes to T24/T36.

**Recommended position.** Keep D-31 and D-34. Add a data-quality check that rejects NULL counterparties on O.W.9, 10, 17, 18 and 19. Document that Loss Absorbency = Capital is reported only for the qualifying amount ('the extent to which instruments ... qualify'), so any non-qualifying remainder sits in a separate record without that flag.

**Engine assessment detail.** AGREE

**Rule text.** §249.3 'Retail customer or counterparty' (individual; business customer managed like individuals, with similar liquidity risk characteristics and 'total aggregate funding raised from the business customer is less than $1.5 million'; qualifying trust). §249.104(a)(1) 'An NSFR regulatory capital element'. §249.3 'NSFR regulatory capital element means any capital element included in ... common equity tier 1 capital, additional tier 1 capital, and tier 2 capital ... excluding any debt or equity instrument that does not meet the criteria for additional tier 1 or tier 2 capital instruments ... and is being phased out'. §249.104(d)(9) excludes 'a security issued by the Board-regulated institution'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** FR 2052a Counterparty: Retail 'Refers to a counterparty who is a natural person' and qualifying trusts. Small Business 'Refers to entities managed as retail exposures that exhibit the same liquidity risk characteristics as retail customers. The total aggregate funding ... should not exceed $1.5 million'. Loss Absorbency: 'identify the extent to which instruments reported in the Outflows-Wholesale table qualify as capital'. T24/T36 have no Loss Absorbency filter, so they overlap with T2.

**Analysis.** Analysis: for securities, the holder matters only for retail deposits and brokered deposits, and securities are neither. NULL as non-retail therefore gives the outcome the rule requires. One small difference: the 2052a sets the threshold at 'not exceed $1.5 million', while the rule says 'less than $1.5 million'. That boundary is immaterial. Precedence for T2 prevents double counting and matches §249.104(a)(1).

**Open items.** 1. Add the NULL-counterparty data check for non-security O.W products. 2. Confirm that capital records flagged Capital carry only the Tier 2 amount that counts under Regulation Q (12 CFR 217.20(d)); [UNVERIFIED - confirm on eCFR].

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 6, not re-performed 1

No findings.

### Q-042: NSFR - RSF (materiality Medium)

**Question.** Should assets with Encumbrance Type "Segregated for Customer Protection" be treated as unencumbered (§249.106(c)(3)), although App VIII does not exclude that encumbrance type from its encumbered tables?

**Why it matters.** Following App VIII would place segregated assets in encumbered tiers (50% / 100% RSF) instead of their unencumbered factor, lowering the NSFR. Size not recorded.

**Provisions in tension.** 12 CFR 249.106(c)(3); FR 2052a Encumbrance Type definitions; Appendix VIII T90 to T100. | part249.txt L3412-3414: "An asset held in a segregated account maintained pursuant to statutory or regulatory requirements for the protection of customer assets is not considered encumbered for purposes of this paragraph solely because such asset is held in the segregated account." | fr2052a.txt L1207-1209: "Refers to encumbrances due to the segregation of assets held to satisfy customer protection requirements (e.g., 15c3-3, CFTC residual interest and other customer money protection requirements)."

**Current engine treatment.** Default treats segregation-only encumbrance as unencumbered, Effective Maturity to NULL [JUDGMENT] (D-63; spec 03 §14.A.5).

**Alternatives.** Follow App VIII: segregation as reported may combine with other restrictions and FR 2052a cannot isolate "solely".

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: explicit rule text; the only residual risk is classifying the data.

**Short answer.** Yes. §249.106(c)(3) expressly provides that an asset in a segregated account maintained under statutory or regulatory customer-protection requirements 'is not considered encumbered ... solely because' it is held there. That asset takes its unencumbered factor, not the 50% or 100% encumbered factor. App VIII's silence does not override the rule.

**Recommended position.** Keep the D-63 default. Limit it to segregation under a statute or regulation, such as SEC Rule 15c3-3 or CFTC customer-funds rules. Contractual or voluntary segregation, which the 2052a category 'other customer money protection requirements' may sweep in, does not get the treatment. Any further restriction or pledge should be reported under another Encumbrance Type. The alternative reading (follow App VIII) is not recommended because the rule text is explicit.

**Engine assessment detail.** AGREE

**Rule text.** §249.106(c)(3): 'An asset held in a segregated account maintained pursuant to statutory or regulatory requirements for the protection of customer assets is not considered encumbered for purposes of this paragraph solely because such asset is held in the segregated account.' §249.3 'Encumbered' (1): 'Is subject to legal, regulatory, contractual, or other restriction on the ability of the Board-regulated institution to monetize the asset'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** The Encumbrance Type 'Segregated for Customer Protection' is defined as 'encumbrances due to the segregation of assets held to satisfy customer protection requirements (e.g., 15c3-3, CFTC residual interest and other customer money protection requirements)'. The App VIII encumbered tables (T90 to T100) exclude only Derivative VM, Derivative IM and DFC, and CFRFF. By contrast, App VI (LCR) expressly excludes 'Segregated for Customer Protection' in some tables (e.g. L7483).

**Analysis.** Analysis: without (c)(3), segregated assets would meet limb (1) of 'encumbered'. (c)(3) removes segregation as a reason for encumbrance, so the asset's (a)(1) to (a)(7) factor applies. The FR 2052a allows one Encumbrance Type per record, so a record tagged 'Segregated' should be encumbered solely by segregation. Setting Effective Maturity to NULL routes it to the unencumbered tables. 'CFTC residual interest' is the firm's own funds placed in segregation; confirm it is held under a regulatory requirement.

**Open items.** 1. Confirm that every record tagged Segregated for Customer Protection reflects statutory or regulatory segregation (the broker-dealer and FCM entities). 2. Confirm no segregated asset is also pledged. 3. Note the treatment in the NSFR policy and inform the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-043: NSFR - RSF (materiality Low)

**Question.** Covered Federal Reserve Facility Funding secured by the firm's own or its consolidated subsidiaries' securities must stay in the NSFR under §249.108(b), but App VIII excludes all CFRFF and has no table for the exception: how should such funding and the assets securing it be weighted?

**Why it matters.** Without a mapping these records are excluded, overstating or understating the NSFR by their ASF / RSF. MMLF / PPPLF facilities are closed and the generated firm has none.

**Provisions in tension.** 12 CFR 249.108(a)-(b); 249.34(b) (LCR, mapped by App VI table 72); FR 2052a O.S.6 Sub-Product CFRFF. | part249.txt L3602-3607: "To the extent the Covered Federal Reserve Facility Funding is secured by securities, debt obligations, or other instruments issued by the Board-regulated institution or one of its consolidated subsidiaries, the Covered Federal Reserve Facility Funding and assets securing the Covered Federal Reserve Facility Funding are not subject to paragraph (a) of this section"

**Current engine treatment.** Records raise a warning; no rule-text mapping exists (D-65; spec 03 §14.A.4). CFRFF not generated (D-28).

**Alternatives.** Map by analogy: O.S.6 central bank secured funding factors and the encumbered-asset tables by Effective Maturity Bucket.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Low: the rule names no factor for this case, no agency guidance was found, and the facilities are closed.

**Short answer.** Under §249.108(b), CFRFF secured by the firm's own or its consolidated subsidiaries' instruments must stay in the NSFR, and the rule gives it no special factor. The funding is a borrowing from a Federal Reserve Bank, which §249.3 defines as a secured funding transaction. It takes the ordinary central-bank factors by maturity: 0% under (e)(4) if under six months, 50% under (d)(4) at six to twelve months, and 100% under (a)(2) at one year or more. Any securing asset that is on the consolidated balance sheet takes the encumbered-asset factor under §249.106(c) for its remaining encumbrance period.

**Recommended position.** Recommendation: keep the D-65 warning, since no positions exist (D-28). Record the by-analogy mapping above as the policy to apply if a record ever appears. Note that on a consolidated basis, instruments the firm or its consolidated subsidiaries issued are generally eliminated, so they are not assets with a carrying value. Usually only the liability side remains. The alternative of excluding such records follows App VIII but contradicts §249.108(b).

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.108(a): ASF and RSF amounts 'related to Covered Federal Reserve Facility Funding and the assets securing Covered Federal Reserve Facility Funding are excluded'. §249.108(b): 'To the extent the Covered Federal Reserve Facility Funding is secured by securities, debt obligations, or other instruments issued by the Board-regulated institution or one of its consolidated subsidiaries, ... the available stable funding amount and required stable funding amount must be included'. §249.3 'Secured funding transaction ... include[s] ... borrowings from a Federal Reserve Bank.' §249.104(e)(4), (d)(4), (a)(2); §249.106(c)(1).

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. No CFRFF-specific guidance was retrieved.

**Reporting treatment.** App VIII excludes Sub-Product FRFF from the secured funding tables (T5, T22, T39 'Not FRFF') and the CFRFF encumbrance from every asset table. It has no table for the §249.108(b) exception. O.O.19 and I.O.6 exclude interest on CFRFF and on CFRFF collateral.

**Analysis.** Analysis: (b) puts the excepted items back into the general calculation, and the general paragraphs then apply without modification. CFRFF is defined as a non-recourse loan under the MMLF or PPPLF, and the eCFR footnote records that those facilities were authorized in 2020. For a firm with no positions, a documented contingent mapping is enough.

**Open items.** 1. Record the contingent mapping in decisions.md. 2. Confirm that no legacy CFRFF exists at any consolidated subsidiary. 3. Confirm the facility status on federalreserve.gov if it is ever relevant.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-044: NSFR - RSF (materiality Medium)

**Question.** Is O.O.18 Unfunded Term Margin (a contractual commitment to lend to a brokerage customer on margin) an undrawn committed credit facility extended by the firm at 5% RSF under §249.106(a)(2), with no maturity filter because it can be drawn at any time, even though App VIII T56 lists only O.O.4 to O.O.6?

**Why it matters.** Adds 5% of the undrawn term margin to RSF. Size not recorded.

**Provisions in tension.** 12 CFR 249.106(a)(2); FR 2052a O.O.18; Appendix VIII T56. | part249.txt L3263-3267: "An undrawn amount of a committed credit facility or committed liquidity facility extended by a Board-regulated institution is assigned a 5 percent RSF factor. For the purposes of this paragraph (a)(2), the undrawn amount of a committed credit facility or committed liquidity facility is the entire unused amount of the facility that could be drawn upon within one year of the calculation date under the governing agreement." | fr2052a.txt L2808-2809: "Refers to any unfunded contractual commitment to lend to a brokerage customer on margin for a specified duration greater than one day."

**Current engine treatment.** SUPP-NSFR-003: 5% RSF, no maturity filter, forward-start fields NULL.

**Alternatives.** (a) Not mapped because App VIII omits it (0%). (b) Apply a drawable-within-one-year test using the Maturity Bucket.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the definitions fit well and the FR 2052a cross-reference supports this reading; whether each commitment is committed is a contract fact.

**Short answer.** Yes. A contractual commitment to lend to a brokerage customer on margin for a set term is a legally binding agreement to extend funds on request. That is a credit facility, or a liquidity facility depending on its purpose, and because it is not unconditionally cancelable it is committed. Its undrawn amount takes 5% RSF under §249.106(a)(2). The customer can draw at any time, so the whole unused amount 'could be drawn upon within one year' and no maturity filter is needed. The O.O.18 Maturity Bucket reports the committed term after a draw, not when a draw can occur.

**Recommended position.** Keep SUPP-NSFR-003 and record its basis. Check that the commitments are not unconditionally cancelable. A facility the firm can refuse at any time is uncommitted and gets no factor. That is the treatment the 2052a expects for O.O.17 Excess Margin. Alternative readings in the register: (a) 0% because App VIII omits O.O.18, which is rejected because App VIII is not part of the rule; (b) a Maturity Bucket filter, which is rejected because that field is not the draw date.

**Engine assessment detail.** AGREE

**Rule text.** §249.106(a)(2): 'An undrawn amount of a committed credit facility or committed liquidity facility extended by a Board-regulated institution is assigned a 5 percent RSF factor. ... the undrawn amount ... is the entire unused amount of the facility that could be drawn upon within one year of the calculation date under the governing agreement.' §249.3 'Credit facility means a legally binding agreement to extend funds if requested at a future date'. 'Committed means ... it is not unconditionally cancelable.'

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. FDIC staff memo (summary via fetch tool, not verbatim) says the 5% factor for undrawn committed facilities was finalized as proposed.

**Reporting treatment.** O.O.18: 'any unfunded contractual commitment to lend to a brokerage customer on margin for a specified duration greater than one day. Report the minimum contractually committed term that would be in effect upon a customer draw'. O.O.4 tells firms to report committed liquidity facilities 'using product O.O.5: Liquidity Facility or O.O.18: Unfunded Term Margin'. App VI (LCR) maps O.O.18 to the §.32(e) commitment outflows (e.g. table 22) with Maturity Bucket '#' for O.O.18. App VIII T56 lists only O.O.4 to O.O.6.

**Analysis.** Analysis: the instructions themselves classify O.O.18 as a committed facility, and the LCR mapping treats it as one with no maturity filter. Leaving it out of the NSFR would be inconsistent with the LCR and with the definitions.

**Open items.** 1. Confirm from the agreements that term-margin commitments are not unconditionally cancelable. 2. Confirm with the Federal Reserve that the App VIII omission is not intended to signal a different treatment.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); FDIC staff memorandum to Board on NSFR final rule (Oct. 20, 2020) (tier 4, 2020-10-20, verified N (summary via fetch tool, not verbatim)); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 7, not re-performed 1

No findings.

### Q-045: NSFR - RSF (materiality Low)

**Question.** For assets App VIII does not map, are the rule-text defaults right: Reserve Bank balances (I.A.3 / I.A.4, A-0-Q) maturing six months or more at 0% as "any other level 1 liquid asset" (§249.106(a)(1)(vi)); encumbered cash (I.A.7, A-0-Q) with less than six months or NULL effective maturity at 0% (§249.106(c)(1)(i)); and, without supplementary rules yet, I.U.3 to non-FSE or central banks six months or more, I.U.4 / I.U.8 to non-financial wholesale or central banks, I.O.6 interest receivable one year or more, and Y-4 equity investments in affiliates with Open or less-than-one-year maturity?

**Why it matters.** Unmapped assets otherwise get no RSF (overstating NSFR) or are reported as unmatched. Only the first two are implemented; others absent in data.

**Provisions in tension.** 12 CFR 249.106(a)(1)(iii), (a)(1)(vi), (a)(4)(iv), (a)(5)-(7), (c)(1)(i); 249.20(a)(1). | part249.txt L3242-3243: "Any other level 1 liquid asset not described in paragraphs (a)(1)(i) through (a)(1)(v) of this section; or" | part249.txt L3231-3232: "A Reserve Bank balance or other claim on a Reserve Bank that matures less than six months from the calculation date;"

**Current engine treatment.** SUPP-NSFR-006 (0%), SUPP-NSFR-007 (0%) scored; others documented with proposed defaults (spec 03 §14.B). O.O.4 to O.O.6 drawable beyond one year left unmapped as consistent with §249.106(a)(2).

**Alternatives.** (a) A Reserve Bank balance maturing six months or more is a "claim on a Reserve Bank" excluded from (a)(1)(iii) and should take (a)(4) / (a)(7). (b) Y-4 at 100% under (a)(7).

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the paragraphs are verified; the interaction of (a)(1)(iii) and (a)(1)(vi) for long-dated Reserve Bank claims is an interpretation.

**Short answer.** Mostly yes, with one change. Encumbered cash with less than six months, or NULL, remaining takes its unencumbered factor of 0% under §249.106(c)(1)(i). A Reserve Bank balance maturing in six months or more can take 0% under (a)(1)(vi) only if it still meets the 'Reserve Bank balances' definition, and so is a level 1 asset under §249.20(a)(1). Any other claim on a Reserve Bank takes (a)(4)(ii) 50% or the ≥ 1 year factors. The change is for Y-4 equity investments: §249.101(c) treats perpetual items as maturing in one year or more, so these take 85% if they are securities or publicly traded common shares (a)(6)(iii)-(iv), otherwise 100% under (a)(7). The 'Open or under one year' label should not change that.

**Recommended position.** Keep SUPP-NSFR-006/-007. For a Reserve Bank term deposit of six months or more, confirm it meets limb (4) of the definition (withdrawable on demand, or pledgeable for advances) before applying 0%. Otherwise apply 50% (6 to 12 months) or the (a)(5)-(7) factors. Score the remaining defaults: I.U.3/I.U.4/I.U.8 to non-FSEs or central banks at 50% (< 1 year) and by risk weight at ≥ 1 year; I.O.6 at ≥ 1 year by borrower and risk weight; Y-4 at 85% or 100% as above. Usually Y-4 is eliminated on consolidation.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.106(a)(1)(iii): 'A Reserve Bank balance or other claim on a Reserve Bank that matures less than six months'. (a)(1)(vi): 'Any other level 1 liquid asset not described in paragraphs (a)(1)(i) through (a)(1)(v)'. §249.20(a)(1): level 1 includes 'Reserve Bank balances'. §249.3 'Reserve Bank balances' (4): 'Term deposits' only if 'Explicitly and contractually permit such term deposits to be withdrawn upon demand' or 'Permit such term deposits to be pledged as collateral'. §249.106(c)(1)(i): 'the same RSF factor is assigned to the asset as would be assigned if the asset were not encumbered'. §249.101(c): 'perpetual ... matures one year or more after the calculation date'. §249.106(a)(6)(iii)-(iv); (a)(7).

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** T47 maps I.A.3/4 (A-0-Q) only at < 6 months. T83 covers Y-4 only at ≥ 1 year. T71 covers I.O.6 only at < 1 year. T65 covers I.U.3 only for FSEs. Y-4 is 'Equity investment in affiliates'.

**Analysis.** Analysis: (a)(1)(vi) is a residual paragraph that catches level 1 assets 'not described' in (i) to (v). A Reserve Bank balance that still meets the definition after six months is level 1 and is not described in (iii), so it falls to (vi). Reading (iii)'s six-month limit as applying to 'other claims' preserves its effect. An equity investment is perpetual, so a short maturity bucket must not pull it into 50%.

**Open items.** 1. Score the documented gap defaults, and set Y-4 to 85%/100% whatever the maturity bucket. 2. Confirm that any Reserve Bank term deposit of six months or more meets the definition. 3. Record the positions and confirm them with the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-046: NSFR - RSF (materiality Medium)

**Question.** For the 0% RSF on secured lending to financial sector entities secured by level 1 (§249.106(a)(1)(vii)), may the condition that the firm "retains the right to rehypothecate the collateral ... for the duration of the secured lending transaction" be inferred from the product (I.S.1, 2, 3, 5, 6) rather than from a record-level flag?

**Why it matters.** Lending that fails the condition moves from 0% to 15% RSF (§249.106(a)(3)(ii)). Size not recorded.

**Provisions in tension.** 12 CFR 249.106(a)(1)(vii)(D); FR 2052a Appendix VIII T55, T59 to T61. | part249.txt L3260-3261: "The Board-regulated institution retains the right to rehypothecate the collateral provided by the counterparty for the duration of the secured lending transaction."

**Current engine treatment.** Inferred from the product, as App VIII does (spec 03 §14.A.8).

**Alternatives.** Require evidence per agreement (an internal flag) and default to 15% without it.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the rule condition is clear; how far product types evidence it is a judgment.

**Short answer.** Partly. For products whose FR 2052a definition turns on rehypothecation, the product can stand in for the §249.106(a)(1)(vii)(D) condition: I.S.6 'Other Secured Loans - Rehypothecatable', as against I.S.8, is defined by whether the collateral 'is contractually rehypothecatable'. For I.S.1 to I.S.3 and especially I.S.5 margin loans, the product does not prove a right to rehypothecate for the full term. Tri-party arrangements, customer-protection limits on margin collateral, and negotiated restrictions can remove it. Those need evidence from the agreements.

**Recommended position.** Recommendation: keep inferring from the product for I.S.6 and for bilateral I.S.1/I.S.2 under standard master agreements. Back it with an annual legal-documentation review that confirms reuse rights. For I.S.5 margin loans to FSEs, and for any tri-party or restricted-reuse agreement, use a record-level flag and default to 15% under (a)(3)(ii) without one. The alternative, a flag on every record, is the most conservative and is acceptable.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.106(a)(1)(vii): secured lending '(A) ... matures less than six months ...; (B) ... is secured by level 1 liquid assets; (C) The borrower is a financial sector entity ...; and (D) The Board-regulated institution retains the right to rehypothecate the collateral provided by the counterparty for the duration of the secured lending transaction.' §249.106(a)(3)(ii): 15% for FSE secured lending under six months 'not described in paragraph (a)(1)(vii)'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. FDIC staff memo (summary via fetch tool, not verbatim) describes the 0% as applying to short-term secured lending 'backed by rehypothecatable level 1 liquid assets'.

**Reporting treatment.** T55 (0%) and T59 (15%) select I.S.1, 2, 3, 5 and 6 by collateral level. T60 (15%) takes I.S.7 and 8. I.S.6 is defined as collateral 'contractually rehypothecatable', and I.S.8 as collateral 'not contractually rehypothecatable'. I.S.5 Margin Loans are 'credit provided to a client to fund a trading position, collateralized by the client's cash or security holdings'.

**Analysis.** Analysis: the FR 2052a product set builds in a rehypothecation split only for 'other secured loans'. Applying 0% to margin loans assumes a reuse right that customer-protection rules or contracts may limit, so that is where the evidence gap lies. Short-dated FSE reverse repo books are large, so this is worth a control even though the expected answer is unchanged.

**Open items.** 1. Legal sign-off that standard GMRA/MRA/MSLA agreements give full-term reuse rights. 2. Identify tri-party or restricted agreements and FSE margin loans, and flag or default them to 15%. 3. Record the position.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); FDIC staff memorandum to Board on NSFR final rule (Oct. 20, 2020) (tier 4, 2020-10-20, verified N (summary via fetch tool, not verbatim)); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 6, not re-performed 1

No findings.

### Q-047: NSFR - RSF (materiality Medium)

**Question.** May App VIII collateral-class proxies stand in for the rule's categories where they do not match exactly: (i) collateral class P-1 ("Residential property", which may include multifamily) for the retail-mortgage test of §249.106(a)(5)(i) / (a)(6)(i), which is limited to one-to-four family; and (ii) E-5 to E-10 (ETFs, mutual funds, preferred shares, warrants) with less than one year or Open maturity at 50% (T70) rather than 85% for non-HQLA equity?

**Why it matters.** Multifamily loans could get 65% instead of the (a)(5)(ii) / (a)(6)(ii) factor; funds and preferreds at 50% instead of 85% understate RSF. Size not recorded.

**Provisions in tension.** 12 CFR 249.3 "Retail mortgage"; 249.106(a)(4)(iv), (a)(5)(i), (a)(6)(i), (a)(6)(iii)-(iv); FR 2052a Appendix VIII T70, T72, T77. | part249.txt L919: "Retail mortgage means a mortgage that is primarily secured by a first or subsequent lien on one-to-four family" | part249.txt L3354-3357: "(iii) A publicly traded common equity share that is not HQLA; (iv) A security, other than a publicly traded common equity share, that matures one year or more from the calculation date and is not HQLA; or"

**Current engine treatment.** Follows App VIII (spec 03 §14.D).

**Alternatives.** (a) Split P-1 by an internal 1-4 family attribute. (b) Treat fund shares / preferreds without maturity as 85% or 100% securities.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium for (i): the retail mortgage definition is verified. Low for (ii): §249.101(c) and (d) are verified, but Part 249 does not define 'perpetual' or 'open maturity', no agency reading was retrieved, and App VIII T70 supports the alternative.

**Short answer.** (i) No. 'Retail mortgage' is limited to one-to-four family residential property. A multifamily (5+ unit) loan to a retail borrower is other retail lending: (a)(5)(ii) at 65% only if risk-weighted 20% or less, otherwise 85% under (a)(6)(ii). P-1 is not a safe proxy. (ii) Recommended reading, not settled law: treat fund shares, ETFs and preferred shares with no stated maturity as perpetual, so that §249.101(c) treats them as maturing in one year or more and non-HQLA ones take 85% under (a)(6)(iv). Part 249 defines neither 'perpetual' nor 'open maturity', so the alternative reading is defensible: open-ended fund shares redeemable on demand have an open maturity, mature on the first calendar day under §249.101(d), and take 50% under (a)(4)(iv), which is App VIII T70's result. 50% is clearly right for a non-HQLA security with a contractual maturity under one year.

**Recommended position.** Recommendation: (i) add an internal one-to-four-family attribute and route other P-1 retail loans to T73/T78 logic. Or show that the P-1 retail book contains no multifamily loans and record that. (ii) as the more conservative choice, assign 85% to E-5 to E-10 reported in the Open bucket, and keep T70's 50% only for instruments with a contractual maturity under one year. Alternative: keep T70's 50% for fund shares redeemable on demand on the open-maturity reading, but only with a recorded policy position and confirmation from the Federal Reserve. The register's alternatives (a) and (b) are the recommended readings.

**Engine assessment detail.** CHANGE

**Rule text.** §249.3 'Retail mortgage means a mortgage that is primarily secured by a first or subsequent lien on one-to-four family residential property.' §249.106(a)(5)(i), (a)(6)(i) (retail mortgage ≥ 1 year, ≤ 50% / > 50% risk weight). (a)(5)(ii)/(a)(6)(ii) (other lending to non-FSEs ≥ 1 year by 20% risk weight). (a)(6)(iii): 'A publicly traded common equity share that is not HQLA'. (a)(6)(iv): 'A security, other than a publicly traded common equity share, that matures one year or more ... and is not HQLA'. §249.101(c): perpetual 'matures one year or more'. §249.101(d): open maturity matures the first calendar day.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** Collateral class P-1 is 'Residential property'. E-5 to E-10 cover ETFs, mutual fund shares and 'All other ... equity investments (including preferred shares, warrants and options)'. T72/T77 use P-1 with risk weight. T70 maps E-5 to E-10 at < 1 year (including Open, footnote 2) to 50%. T82 maps E-1 to E-4 with no maturity filter.

**Analysis.** Analysis: in our reading an equity security with no maturity date is better described as perpetual than as 'open', so (c) fits; App VIII's handling of E-1 to E-4 without a maturity filter is consistent with that. The rule does not say which label applies, and no source was retrieved on the purpose of §249.101(d). A fund share redeemable by the holder on demand can be read as having an open maturity, which gives 50%. If the perpetual reading is right, treating E-5 to E-10 as Open understates RSF by 35 points; the 85% choice is the conservative one. Mortgage books are large, so even a small multifamily share matters.

**Open items.** 1. Engine change (ii), recommended as the conservative reading: E-5 to E-10 in the Open bucket go to 85%; if the firm keeps 50% instead, record the open-maturity reading as a policy position and confirm it with the Federal Reserve. 2. Engine change or attestation (i): add a one-to-four-family split of P-1. 3. Confirm how the maturity bucket is populated for fund and preferred holdings. 4. Record the divergence from App VIII.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 7, passed 6, not re-performed 0

- **F-C-02** (Medium; status after re-check: Resolved). Issue: Part 249 does not define 'perpetual' or 'open maturity'; the stated purpose of 101(d) has no retrieved source. Open-ended fund shares redeemable on demand can be read as open maturity. The short answer gives 'No' as settled, without stating the alternative (App VIII T70 / open-maturity) reading, and drives a CHANGE. Required action: Label (ii) as a recommended reading, state the open-maturity alternative and its 50% result, and remove or source the statement about the purpose of 101(d). Counsel (Corrected): Relabelled (ii) as a recommended (conservative) reading, stated the open-maturity alternative (249.101(d), 50% under 106(a)(4)(iv), App VIII T70) as defensible with a recorded policy position, removed the unsourced statement about the purpose of 101(d), and lowered confidence for (ii) to Low. Engine assessment stays CHANGE (part (i) still requires a change or attestation; (ii) now framed as the recommended conservative change). Re-check note: Revised Q-047 (ii) is labelled 'Recommended reading, not settled law', states the open-maturity alternative (249.101(d), first calendar day, 50% under 106(a)(4)(iv), App VIII T70 result), drops the unsourced statement on the purpose of 101(d), and lowers confidence for (ii) to Low. Re-verified: 101(c) and (d) at part249.txt L2966-2972; 106(a)(4)(iv) 'matures less than one year' at L3302-3303; 106(a)(6)(iv) 'matures one year or more ... and is not HQLA' at L3356-3357; T70 maps E-5 to E-10 at '< 1 Year' to 106(a)(4)(iv) (fr2052a.txt L10690-10712); fn 2 at L9485-9487 (eCFR as of 12/09/2026; FR 2052a 2025-02-26). The alternative recommendation (keep 50% with recorded policy position and Federal Reserve confirmation) is labelled as a recommendation. No new unsupported claim.

### Q-048: NSFR - RSF (materiality Medium)

**Question.** Two App VIII formula points: (i) the App VIII RSF summary formula has no RSF adjustment percentage, whereas §249.105(a) multiplies the whole RSF amount (including the derivatives RSF amount) by it; and (ii) T101 (S.L.9, already an RSF amount under §249.106(d)(3)) is printed under the "encumbered one year or more" 100% heading. Is the engine right to apply the adjustment percentage to all RSF and to take T101 at factor 1.0 without re-applying the heading?

**Why it matters.** For this 85% firm, omitting the adjustment would raise RSF by about 29bn (193.5bn unadjusted vs 164.5bn adjusted) and take NSFR from 102.2% to about 86.9%.

**Provisions in tension.** 12 CFR 249.105(a)-(b); 249.106(d)(3); FR 2052a Appendix VIII NSFR calculation, T101; S.L.9. | part249.txt L3161-3163: "A Board-regulated institution's RSF amount equals the Board-regulated institution's required stable funding adjustment percentage as determined under paragraph (b) of this section multiplied by the sum of:" | fr2052a.txt L3228-3229: "Refers to a reporting entity’s required stable funding amount under section 106(d)(3) of the LRM Standards."

**Current engine treatment.** RSF = adjustment% x (non-derivative RSF + derivatives RSF); T101 factor 1.0 (spec 03 §2, §12.3 step 7, §14.D; methodology §3).

**Alternatives.** Follow App VIII literally (no adjustment; 100% of S.L.9 under the heading, which is the same number if S.L.9 is already RSF).

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: explicit rule text; the figures are arithmetic on the engine's own outputs.

**Short answer.** Yes on both points. §249.105(a) applies the RSF adjustment percentage to the whole sum, including the derivatives RSF amount under (a)(2). For a Category III firm below $75 billion in average wSTWF, Table 1 sets it at 85%. App VIII is not part of the rule and cannot override it. The FR 2052a defines S.L.9 as already being 'required stable funding amount under section 106(d)(3)', so taking it at 1.0 is correct. Applying the heading's 100% gives the same number anyway.

**Recommended position.** Keep the treatment. Document the App VIII omission as a mapping-document gap. Monitor the §249.105(c) transition rules if average wSTWF approaches $75 billion: an increase to 100% may be deferred until 'the first day of the third calendar quarter after' it occurs, while a decrease takes effect only from 'the first day of the first calendar quarter after'. Confirm that S.L.9 is reported as the incremental amount, so that the on-balance-sheet asset is not counted twice.

**Engine assessment detail.** AGREE

**Rule text.** §249.105(a): 'A Board-regulated institution's RSF amount equals the Board-regulated institution's required stable funding adjustment percentage ... multiplied by the sum of: (1) The carrying values of ... assets ... multiplied by the RSF factors applicable in § 249.106; and (2) The Board-regulated institution's derivatives RSF amount calculated pursuant to § 249.107(b).' §249.105(b) Table 1: 'Category III Board-regulated institution with less than $75 billion in average weighted short-term wholesale funding ... 85'. §249.105(c)(1)-(2) (transition).

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found. A partial read of the preamble (section V.E.3, footnote 54, via fetch-tool summary) states that 'a banking organization applies the appropriate adjustment factor to its calculated RSF amount'.

**Reporting treatment.** App VIII: 'RSF amount = Non derivative RSF amount + Derivative RSF amount' has no adjustment term (FR 2052a instructions PDF dated 2025-02-26, p. 195, App VIII p. 1, read from the rendered page; the formula is garbled in fr2052a.txt L9058). App VIII also states it 'is not a part of the LRM Standards'. S.L.9: 'Refers to a reporting entity's required stable funding amount under section 106(d)(3)'. S.L.10 reports the NSFR 'as specified in section 100(b)'.

**Analysis.** Analysis: the stated figures are consistent: 193.5bn x 0.85 = 164.5bn, and ASF of about 168.1bn / 193.5bn = 86.9%. The adjustment is a rule-level scalar applied to the RSF amount, and the mapping document does not purport to set it. Its omission most likely reflects that the appendix was written for full-NSFR firms.

**Open items.** 1. Confirm the S.L.9 reporting convention (incremental amount). 2. Monitor the wSTWF transition triggers under §249.105(c).

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); FR 2052a Instructions PDF, Appendix VIII p. 1 (PDF p. 195), rendered page (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 8, passed 6, not re-performed 1

- **F-C-01** (Medium; status after re-check: Resolved). Issue: Quotation inaccurate: the official PDF reads 'RSF amount = Non derivative RSF amount + Derivative RSF amount'. The point the draft draws from it (no adjustment term) is correct, but the quoted first term is wrong and the verification rests on a repo document, not the official PDF. Required action: Correct the quotation verbatim and cite the official PDF page, not spec 03. Counsel (Corrected): Corrected the quotation to 'RSF amount = Non derivative RSF amount + Derivative RSF amount' and cited the official PDF page (rendered) instead of spec 03; added the PDF as a source. Conclusion and AGREE unchanged. Re-check note: Revised Q-048 reporting_treatment quotes 'RSF amount = Non derivative RSF amount + Derivative RSF amount', which matches the rendered official PDF p.195 (App VIII p.1, FR 2052a instructions dated 2025-02-26) character for character; citation now points to the official PDF page (added to sources, tier 5) instead of spec 03. fr2052a.txt L9058 confirmed garbled. Conclusion (no adjustment term) unchanged and correct.

### Q-049: NSFR - RSF (materiality Low)

**Question.** Is it correct under §249.102(a) that the following get no NSFR factor because they are not on-balance-sheet carrying values or are flow / contingent measures: I.A.6 forward purchases; I.O.1 to I.O.3, I.O.7, I.O.9 and O.O.1 to O.O.3, O.O.20 (30-day cash-flow measures); I.O.4 facilities extended to the firm; I.O.5 lock-up flows; O.O.7 to O.O.17, O.O.21, O.O.22 (contingent or uncommitted); S.DC.13 to S.DC.21 collateral-flow measures; and S.DC.4 settlement payments received (no role in §249.107(b)(5))?

**Why it matters.** Any of these treated as carrying values would add ASF / RSF. Size not recorded.

**Provisions in tension.** 12 CFR 249.102(a); 249.106(a)(2); 249.107(b)(5); FR 2052a Appendix V items 9, 21. | part249.txt L2979-2983: "Unless otherwise provided in this subpart, an NSFR regulatory capital element, NSFR liability, or asset that is not included on a Board-regulated institution's balance sheet is not assigned an RSF factor or ASF factor" | part249.txt L3491-3495: "the gross derivative value of a derivative transaction not subject to a qualifying master netting agreement or of a QMNA netting set is equal to the value to the Board-regulated institution, calculated as if no variation margin had been exchanged and no settlement payments had been made"

**Current engine treatment.** INFO rows SUPP-NSFR-010, -011, -012, -013, -015, -020, -021, -022, -025.

**Alternatives.** (a) Committed trade-finance and term-margin items in O.O.7 to O.O.17 that are committed facilities take 5% (§249.106(a)(2)). (b) A receivable in I.O.9 that is on balance sheet but not in S.B.4 needs a factor.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: §249.102(a) is clear; the population checks are facts the firm must confirm.

**Short answer.** Yes, with two qualifications. §249.102(a) makes the NSFR a balance-sheet metric. The listed items are cash-flow, contingent, off-balance-sheet or collateral-flow measures, so they get no factor of their own. On-balance-sheet value tied to them is weighted elsewhere: forwards accounted as derivatives through §249.107, segregated assets behind I.O.5 through the asset tables. S.DC.4 has no role in §249.107(b)(5)(ii), which grosses up liabilities only, using settlement payments delivered (S.DC.3, T103). The qualifications are that any O.O.7 to O.O.17 item that is in fact a committed facility takes 5% under §249.106(a)(2), and any on-balance-sheet receivable behind I.O.9 must be in S.B.4.

**Recommended position.** Keep the INFO rows. Record two controls: (1) attest that excess margin (O.O.17) and trade-finance items (O.O.7) are uncommitted or contingent, and that any committed lending is reported in O.O.4/O.O.5; (2) reconcile S.B.4 to the general ledger so that on-balance-sheet receivables are not lost. The register's alternatives (a) and (b) become relevant only if these controls find exceptions.

**Engine assessment detail.** AGREE

**Rule text.** §249.102(a): 'an NSFR regulatory capital element, NSFR liability, or asset that is not included on a Board-regulated institution's balance sheet is not assigned an RSF factor or ASF factor'. §249.105(a)(1): RSF on assets 'and the undrawn amounts of ... credit and liquidity facilities'. §249.106(a)(2) (committed facilities, 5%). §249.107(b)(5)(ii): gross value 'calculated as if no variation margin had been exchanged and no settlement payments had been made'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** I.A.6 forward purchases 'must also be included in the calculation of products I.O.7 ... and O.O.20'. I.O.4 covers facilities purchased by the firm. I.O.5 is 'inflows related to broker-dealer segregated accounts'. O.O.7 covers documentary letters of credit and guarantees, and 'Lending commitments ... should be included in O.O.4 ... and O.O.5'. O.O.17 is capacity that 'can generally be revoked or reduced on demand (i.e., uncommitted)'. I.O.9 tells firms to 'Contact the supervisory team'. The S.B table is used 'to construct an accounting balance sheet'.

**Analysis.** Analysis: an RSF factor applies to off-balance-sheet items only where the rule says so: committed facilities, DFC, and IM regardless of balance-sheet status. None of the listed products fits those exceptions on its stated definition. Using S.DC.3 rather than S.DC.4 matches (b)(5), which measures gross liabilities only.

**Open items.** 1. Get the commitment-status attestation for O.O.7 and O.O.17. 2. Run the general-ledger-to-S.B.4 completeness reconciliation. 3. Confirm that forward purchases are accounted as derivatives and appear in S.DC.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-050: NSFR - RSF (materiality Medium)

**Question.** Does the absence of App VIII tables for collateral swaps (I.S.4 / O.S.4), with the provided asset carried in I.A.7 with its encumbrance, correctly implement §249.102(c) in all cases, including where the firm is not the securities lender, does not carry the received security on balance sheet, or has rehypothecated it (where §249.106(d)(2) applies)?

**Why it matters.** Where §249.102(c) does not apply, the received security would need an RSF factor and the return obligation an ASF factor; omitting them misstates both sides. Size not recorded.

**Provisions in tension.** 12 CFR 249.102(c); 249.106(d)(2); FR 2052a Appendix V item 2; Effective Maturity Bucket (collateral swaps). | part249.txt L2993-3000: "Where a Board-regulated institution receives a security in an asset exchange, acts as a securities lender, includes the carrying value of the received security on its balance sheet, and has not rehypothecated the security received: (1) The security received by the Board-regulated institution is not assigned an RSF factor; and (2) The obligation to return the security received by the Board-regulated institution is not assigned an ASF factor." | fr2052a.txt L936-937: "must align with the longer of the two encumbrances"

**Current engine treatment.** INFO rows SUPP-NSFR-016 / -017; App VIII deliberately has no I.S.4 / O.S.4 tables (spec 03 §14.B).

**Alternatives.** Map received securities and return obligations where §249.102(c) conditions fail, using an internal flag for balance-sheet recognition.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the rule conditions are clear; completeness depends on GAAP recognition facts not in the data.

**Short answer.** Not in every case. Leaving I.S.4/O.S.4 unmapped is correct in three cases. It is correct where §249.102(c) applies (the firm is the securities lender, carries the received security on balance sheet, and has not rehypothecated it). It is correct where the received security is not on the balance sheet, because §249.102(a) then gives no factor. It is also correct where an off-balance-sheet received security has been rehypothecated, because §249.106(d)(2) then works through the Effective Maturity of the provided asset. It fails where the received security is on the balance sheet and §249.102(c) does not apply. In that case the received security needs its §249.106 factor and the return obligation needs an ASF factor.

**Recommended position.** Recommendation: record a firm accounting fact, like D-62, on whether received securities in collateral swaps are ever recognised on the balance sheet, and in what role. If they are recognised only when the firm is the lender and not rehypothecated, the current treatment is complete; document that. If not, add rules that weight the received security under §249.106 (as encumbered if rehypothecated) and the return obligation by counterparty and maturity under §249.104.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.102(c): 'Where a Board-regulated institution receives a security in an asset exchange, acts as a securities lender, includes the carrying value of the received security on its balance sheet, and has not rehypothecated the security received: (1) The security received ... is not assigned an RSF factor; and (2) The obligation to return the security received ... is not assigned an ASF factor.' §249.106(d)(2): asset provided in an asset exchange is treated 'as if the provided asset were encumbered for the longer of' the NSFR liability's maturity and any other encumbrance. §249.3 'Asset exchange' excludes secured funding and lending.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** I.S.4/O.S.4: collateral swaps are split into borrowing and lending legs. Effective Maturity Bucket: the asset pledged to a collateral swap whose received asset has been rehypothecated 'must align with the longer of the two encumbrances'. App VIII has no I.S.4/O.S.4 table. The provided asset is weighted through I.A.7 / T90 to T97.

**Analysis.** Analysis: the design covers the common cases. The gap is narrow, since GAAP usually leaves securities received in non-cash exchanges off the balance sheet except for securities lenders, but the rule makes it a firm fact that must be established rather than assumed. One open question: an on-balance-sheet received security might already be reported in I.A as an owned asset and so weighted there.

**Open items.** 1. Obtain the Controller's confirmation of GAAP recognition for received securities by role. 2. Check whether any recognised received security appears in the I.A tables. 3. Record the position as a D-number.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-051: NSFR - derivatives (materiality Low)

**Question.** Should the 15% top-up for assets pledged as initial margin whose own RSF is 100% (App VIII T106 to T109, Encumbrance Type "Derivative IM and DFC") apply to default fund contributions, which §249.107(b)(6) assigns a flat 85%, or only to initial margin under §249.107(b)(7); and are non-derivative CCP pledges (S.DC.12, Encumbrance Type "Other IM and DFC") correctly outside §249.107 and weighted as encumbered assets under §249.106(c)?

**Why it matters.** Applying the top-up to DFC raises derivatives RSF (total derivatives RSF 2,355mn on the as-of date). Encumbrance Type does not separate IM from DFC, so the share is estimated.

**Provisions in tension.** 12 CFR 249.107(b)(6)-(7); 249.106(c); FR 2052a Appendix VIII T104 to T109. | part249.txt L3498-3500: "contribution to a central counterparty's mutualized loss sharing arrangement (regardless of whether the contribution is included on the Board-regulated institution's balance sheet), multiplied by an RSF factor of 85 percent; and" | part249.txt L3516-3518: "multiplied by an RSF factor equal to the higher of 85 percent or the RSF factor assigned to each asset comprising the initial margin pursuant to § 249.106."

**Current engine treatment.** Rule-text default applies the top-up to the IM share of T104 + T105 (DFC_TOPUP_IM_SHARE); dfc_topup="appendix" gives App VIII (D-60). S.DC.12 INFO, pledged assets in I.A.7 (SUPP-NSFR-024). Note: spec 03 §14.A.1 states the engine default follows App VIII; D-60 (later) says rule text.

**Alternatives.** Follow App VIII (top-up on IM and DFC together).

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** Medium: the DFC/IM split is explicit (High); the encumbered-or-unencumbered question for the IM top-up and the IM share estimate are judgments.

**Short answer.** Only to initial margin. §249.107(b)(6) assigns contributions to a CCP's mutualized loss-sharing arrangement a flat 85% RSF. The 'higher of 85 percent or the RSF factor assigned to each asset' applies only to initial margin under (b)(7). The engine's rule-text default (D-60) is correct, and App VIII T106 to T109 over-apply the top-up. Non-derivative CCP pledges (S.DC.12) fall outside §249.107, which covers derivative transactions, so they are encumbered assets weighted under §249.106(c) by their remaining encumbrance period.

**Recommended position.** Keep the D-60 default and SUPP-NSFR-024. Document how DFC_TOPUP_IM_SHARE is estimated, for example from S.DC.5/6 against S.DC.11 by collateral class. Correct spec 03 §14.A.1, which still says the engine follows App VIII. Open interpretive point: for IM, the 'RSF factor assigned to each asset ... pursuant to §249.106' could be read as the encumbered factor (often 100% for an open-ended pledge). App VIII applies it only to assets whose own RSF is 100%, which implies the unencumbered factor. Record which reading is used.

**Engine assessment detail.** AGREE

**Rule text.** §249.107(b)(6): 'The fair value of a Board-regulated institution's contribution to a central counterparty's mutualized loss sharing arrangement (regardless of whether the contribution is included on the Board-regulated institution's balance sheet), multiplied by an RSF factor of 85 percent'. (b)(7): initial margin provided 'multiplied by an RSF factor equal to the higher of 85 percent or the RSF factor assigned to each asset comprising the initial margin pursuant to § 249.106.' §249.107(a): applies to 'derivative transactions'. §249.105(a)(1) excludes from §249.106 'amounts included in the calculation of the derivatives RSF amount'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** App VIII formula: (T104 + T105) x 0.85 + (sum of T106 to T109) x 0.15. Encumbrance Type 'Derivative IM and DFC' covers 'initial margin, default fund contributions or other comparable requirements, where the activity ... includes derivatives'. 'Other IM and DFC' covers the same where it 'does not include derivatives'. S.DC.12 covers non-derivative CCP pledges and contributions.

**Analysis.** Analysis: the text treats DFC and IM separately, and App VIII merges them because the encumbrance field cannot separate them. The effect is small: derivatives RSF is about 2.4bn, roughly 1% of RSF. S.DC.12 assets pledged at a non-derivative CCP are 'pledged ... to secure' a transaction, so they are encumbered under §249.3.

**Open items.** 1. Fix the spec 03 §14.A.1 text. 2. Document the IM-share estimation method and test it for sensitivity. 3. Record the encumbered/unencumbered reading for the IM 'higher of' test and confirm it with the Federal Reserve.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-052: NSFR - derivatives (materiality Low)

**Question.** App VIII has no term for excess variation margin provided (§249.107(b)(3)), and assets pledged as "Derivative VM" are excluded from all §249.106 tables, so excess VM gets 0%: should excess VM provided instead take the §249.106 factor of the asset provided, and may that factor be estimated from the collateral class when S.DC carries no maturity for the posted security?

**Why it matters.** Adds RSF equal to excess VM x the asset's factor. Size not recorded.

**Provisions in tension.** 12 CFR 249.107(b)(2)-(3), (f)(2); FR 2052a Appendix VIII T113, footnote 5 (Overcollateralized). | part249.txt L3474-3477: "under each derivative transaction not subject to a qualifying master netting agreement and each QMNA netting set in excess of the amount described in paragraph (b)(2) of this section for each derivative transaction or QMNA netting set, multiplied by the RSF factor assigned to each asset comprising the variation margin pursuant to § 249.106;"

**Current engine treatment.** Excess VM keeps the RSF factor of the asset provided, taken from the collateral class (approximation) (D-61; spec 03 §14.A.2).

**Alternatives.** Follow App VIII (no term).

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: the paragraph is explicit; the receivable treatment of posted cash rests on a GAAP-presentation premise that is unverified and must be confirmed by the Controller.

**Short answer.** Yes. §249.107(b)(3) expressly weights excess variation margin provided 'by the RSF factor assigned to each asset comprising the variation margin pursuant to § 249.106'. The 0% that results from App VIII's exclusions is not the rule. Estimating the factor from collateral class is acceptable for HQLA, whose factor does not depend on maturity. It needs conservative defaults elsewhere: non-HQLA debt with unknown maturity should take 85% (the ≥ 1 year factor). For excess cash posted, the factor depends on which asset the firm carries for it, which the rule does not specify: if, as we expect, it is carried as a receivable from the counterparty [UNVERIFIED - firm accounting fact; confirm with the Controller], it takes 15% (FSE, under six months) or 50%, not the 0% for currency.

**Recommended position.** Keep D-61, with two refinements: (1) non-HQLA collateral classes with no maturity take the ≥ 1 year factor; (2) once the Controller confirms that excess cash VM posted is carried as a receivable from the counterparty, weight it under (a)(3)(ii) or (a)(4)(iv) by counterparty. Make refinement (2) only after that confirmation. Document both as approximations. The alternative reading (follow App VIII, no term) is not recommended.

**Engine assessment detail.** CHANGE

**Rule text.** §249.107(b)(3): 'The carrying value of variation margin provided ... in excess of the amount described in paragraph (b)(2) ... multiplied by the RSF factor assigned to each asset comprising the variation margin pursuant to § 249.106'. (b)(2): VM provided 'to the extent the variation margin reduces the ... derivatives liability value ... multiplied by an RSF factor of zero percent'. §249.106(a)(3)(ii), (a)(4)(iv), (a)(6)(iv).

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** T113 maps S.DC.8/9 'Not Overcollateralized'. Footnote 5: 'Overcollateralized should designate only the portion of variation margin pledged that exceeds the current liability value of a netting set.' Asset tables exclude Encumbrance Type 'Derivative VM'. S.DC.8/9 report 'total stock by applicable [Collateral Class]' with no maturity.

**Analysis.** Analysis: the S.DC.8/9 Overcollateralized portion gives the (b)(3) quantity directly. Any approximation of the factor should err upward. §249.107(b)(3) weights 'each asset comprising the variation margin' but does not say how posted cash is presented; the receivable premise is an unverified firm accounting fact, not a rule statement. The excess-VM term is a small fraction of VM, so this is low materiality.

**Open items.** 1. Engine change: set the default factor for non-HQLA with unknown maturity to 85%. 2. Conditional engine change: weight excess cash VM as a receivable by counterparty only after the Controller confirms how cash collateral posted is presented under GAAP. 3. Consider sourcing security maturities from the collateral system.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 6, passed 5, not re-performed 0

- **F-C-05** (Medium; status after re-check: Resolved). Issue: GAAP-presentation premise stated as fact from no cited or retrieved source and not marked [UNVERIFIED]; it drives a recommended engine change (CHANGE). Required action: Mark the GAAP premise [UNVERIFIED] / firm fact to be confirmed by the Controller before changing the engine, or cite a source. Counsel (Corrected): Marked the premise that excess cash VM posted is carried as a receivable [UNVERIFIED - firm accounting fact; confirm with the Controller] and made the cash-receivable engine refinement conditional on that confirmation. Engine assessment stays CHANGE for the unconditional 85% default for non-HQLA collateral of unknown maturity. Re-check note: Q-052 now marks the receivable premise '[UNVERIFIED - firm accounting fact; confirm with the Controller]', states the rule does not specify presentation (consistent with 249.107(b)(3), part249.txt L3473-3477, eCFR as of 12/09/2026), makes the cash-receivable refinement conditional on Controller confirmation, and adjusts confidence wording. The unconditional CHANGE now rests only on the 85% default for non-HQLA of unknown maturity, which passed in round 0.

### Q-053: NSFR - derivatives (materiality Medium)

**Question.** Cleared customer derivatives where the firm acts as agent are in scope of §249.107 only to the extent on the firm's balance sheet under GAAP, and IM posted for unguaranteed agent trades gets its §249.106 factor only if on balance sheet; App VIII excludes all agent records. Is it correct to treat agent-cleared customer margin as off balance sheet by default (a firm configuration fact), and if it is on balance sheet, to apply the §249.106 factors outside App VIII?

**Why it matters.** If on balance sheet, agent-cleared derivative values and margin would add derivatives RSF and §249.106 RSF. Size not recorded.

**Provisions in tension.** 12 CFR 249.107(a), (b)(7); 249.102(a); FR 2052a S.DC Sub-Product2 (Agent). | part249.txt L3455-3458: "(which includes cleared derivative transactions of a customer with respect to which the Board-regulated institution is acting as agent for the customer that are included on the Board-regulated institution's balance sheet under GAAP)" | part249.txt L3511-3516: "which does not include initial margin provided by the Board-regulated institution for cleared derivative transactions with respect to which the Board-regulated institution is acting as agent for a customer and the Board-regulated institution does not guarantee the obligations of the customer's counterparty to the customer under the derivative transaction (such initial margin would be assigned an RSF factor pursuant to § 249.106 to the extent the initial margin is included on the Board-regulated institution's balance sheet)"

**Current engine treatment.** agent_cleared_on_balance_sheet default False; switch assigns §249.106 factors (D-62; SUPP-NSFR-009; spec 03 §14.A.3).

**Alternatives.** Follow App VIII (exclude agent records regardless of balance-sheet treatment).

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: explicit rule text; the outcome depends entirely on a GAAP fact.

**Short answer.** Yes, as long as the off-balance-sheet default is an evidenced accounting fact and not an assumption. §249.107(a) brings agent-cleared customer derivatives into scope only 'that are included on the ... balance sheet under GAAP'. §249.107(b)(7) carves out IM for unguaranteed agent trades and sends it to §249.106 'to the extent the initial margin is included on the ... balance sheet'. Where such items are on the balance sheet, the rule's factors apply, even though App VIII drops all Agent records.

**Recommended position.** Keep D-62 (agent_cleared_on_balance_sheet = False). Support it with a Controller attestation, refreshed at least annually and whenever the clearing model or accounting policy changes, that agent-cleared customer derivatives and related IM are off balance sheet. If any are on balance sheet, set the switch so that §249.107 applies to the derivatives and §249.106 to the margin. Trades where the firm guarantees CCP performance are 'Principal' in the 2052a and stay in T105.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.107(a): 'derivative transactions (which includes cleared derivative transactions of a customer with respect to which the Board-regulated institution is acting as agent for the customer that are included on the Board-regulated institution's balance sheet under GAAP)'. §249.107(b)(7): IM 'does not include initial margin provided ... for cleared derivative transactions with respect to which the Board-regulated institution is acting as agent for a customer and the Board-regulated institution does not guarantee the obligations of the customer's counterparty ... (such initial margin would be assigned an RSF factor pursuant to § 249.106 to the extent the initial margin is included on the Board-regulated institution's balance sheet)'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** Sub-Product2 'OTC - Centralized (Agent)' and 'Exchange-traded (Agent)' cover cases where the firm 'acts as agent on behalf of clients and does not guarantee the performance of the centralized financial market utility to the client'. App VIII T102, T103, T105 and T110 to T113 exclude Agent records. S.DC.6 tells firms to use Sub-Product2 to separate unguaranteed agent IM.

**Analysis.** Analysis: the 2052a Agent flag matches the rule's 'does not guarantee' condition, so T105's exclusion of Agent IM is right for (b)(7). The open element is whether that IM is on balance sheet, which can happen when customer collateral is held in the firm's own name.

**Open items.** 1. Get the Controller's GAAP attestation on agent-cleared derivatives and IM. 2. Record it as the evidence behind D-62. 3. Confirm with the Federal Reserve if the clearing model changes.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 6, passed 6, not re-performed 0

No findings.

### Q-054: NSFR - derivatives (materiality Medium)

**Question.** Variation margin received (§249.107(b)(4)) has no explicit term in App VIII: is it sufficient that received cash or securities are picked up where they sit in the §249.106 asset tables (e.g. reserve balances, I.A), and must obligations to return IM / VM received (0% ASF, §249.107(c)(2)) be tagged out of S.B.2 / other liability tables so that T7 / T31 / T33 do not assign them 50% to 100% ASF?

**Why it matters.** Double counting or omission of received margin moves RSF; untagged return obligations would overstate ASF. Size not recorded.

**Provisions in tension.** 12 CFR 249.107(b)(4), (c)(2); FR 2052a S.DC.7, S.DC.10, S.B.2; Appendix VIII T7, T31, T33, T111. | part249.txt L3479-3481: "The carrying value of variation margin received by the Board-regulated institution, multiplied by the RSF factor assigned to each asset comprising the variation margin pursuant to § 249.106;" | part249.txt L3526-3527: "The carrying value of NSFR liabilities in the form of an obligation to return initial margin or variation margin received by the Board-regulated institution."

**Current engine treatment.** No separate (b)(4) term [JUDGMENT]; S.DC.7 obligation INFO (SUPP-NSFR-023); tagging out of S.B.2 required as a data condition (spec 03 §7, §14.B).

**Alternatives.** Add an explicit (b)(4) term from S.DC.7 / S.DC.10 and remove the received assets from the §249.106 tables.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: the rule is explicit; correctness depends on data tagging.

**Short answer.** Yes, provided each received asset is counted exactly once. §249.107(b)(4) weights the carrying value of VM received at the asset's own §249.106 factor, and §249.105(a)(1) removes amounts counted in (b) from the §249.106 sum. Picking the received asset up in the asset tables, and not again in (b)(4), gives the same RSF, because the adjustment percentage applies to both. Non-cash VM not recognised on balance sheet has no carrying value and adds nothing. Obligations to return IM or VM received take 0% ASF under §249.107(c)(2), so they must be kept out of S.B.2 and deposit tables, which would otherwise give 50% to 100%.

**Recommended position.** Keep the current design, and record as a policy position that (b)(4) is satisfied through the §249.106 asset tables. Turn 'tag out of S.B.2' from a data condition into a control: reconcile cash VM and IM received (S.DC.10, S.DC.7) to the collateral-payable ledger accounts each month, and route the matching liabilities to 0% ASF, for example with negative S.B.6 adjustments mapped to the affected tables. The alternative (an explicit (b)(4) term, removing the assets from the asset tables) is equivalent and acceptable if preferred for transparency.

**Engine assessment detail.** DOCUMENT

**Rule text.** §249.107(b)(4): 'The carrying value of variation margin received by the Board-regulated institution, multiplied by the RSF factor assigned to each asset comprising the variation margin pursuant to § 249.106'. §249.107(c)(2): 0% ASF for 'The carrying value of NSFR liabilities in the form of an obligation to return initial margin or variation margin received'. §249.105(a)(1): assets 'other than amounts included in the calculation of the derivatives RSF amount'. §249.106(d): excludes 'an off-balance sheet asset received ... as variation margin under a derivative transaction'.

**Agency reading.** None verified: 2021 NSFR preamble (86 FR 9120) sections VII.C to VII.E could not be retrieved (see register header); no FAQ or guidance found.

**Reporting treatment.** S.DC.10 reports VM received as 'total stock by applicable [Collateral Class]', with [Netting Eligible] for §107(f)(1). T111 uses netting-eligible level 1 VM only to reduce the derivative asset. S.B.2 is 'all other liabilities not otherwise captured'. T7/T31/T33 apply 100%/50%/50% to S.B.2 by maturity and counterparty. The rules-of-construction note uses S.B.6 to align products with carrying value.

**Analysis.** Analysis: the RSF side is a presentation choice with the same outcome. The ASF side is where the risk lies. Cash collateral received is often booked as a payable or deposit-like liability, and without tagging it would earn ASF the rule denies. This is a data-quality control area.

**Open items.** 1. Build the collateral-payable reconciliation and the tagging control. 2. Confirm that no received VM appears both in an asset table and in a (b)(4) term. 3. Record the position in decisions.md.

Sources: 12 CFR part 249 (Regulation WW), eCFR PDF supplied by owner (tier 2, up to date as of 12/09/2026, verified Y); FR 2052a Instructions incl. Appendix VIII (NSFR mapping) (tier 5, 2025-02-26, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), preamble sections VII.C-VII.E (tier 3, 2021-02-11, verified N (fetch truncated before sections VII.C-VII.E; not read)); Repo docs: decisions.md, docs/spec/03_nsfr_rules.md section 14 (engine treatment, not authority) (tier n/a, 2026-12-11, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-055: Reg YY - ILST and buffer (materiality High)

**Question.** Under 12 CFR 252.35(b)(2), is the net stressed cash-flow need measured as the cumulative net need on day 30 of the planning horizon, or as the largest cumulative net need on any day within the 30 days (peak)?

**Why it matters.** Sizes the liquidity buffer. Binding COMBINED scenario surplus is 4,470mn on 2026-12-10 (need 44,949mn); any peak above day 30 reduces it (finding BUFFER_PEAK_ABOVE_DAY30).

**Provisions in tension.** 12 CFR 252.35(b)(1)-(2) (eCFR text quoted in ilst/buffer.py, VERIFIED per D-84; not in local spec copies). | 252.35(b)(2) as recorded in the repo (ilst/buffer.py L7-8): the need is "the difference between the amount of its cash-flow need and the amount of its cash flow sources" over the 30-day horizon.

**Current engine treatment.** need_measure day30 by default (following the wording); peak always reported beside it (D-84).

**Alternatives.** Peak cumulative need within 30 days, so the buffer covers the worst intra-month point.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: text verified, but whether "over the 30-day planning horizon" permits a day-30 net figure when an earlier day is worse is an interpretation; preamble not retrieved.

**Short answer.** The rule text measures the need over the 30-day horizon as a single difference: "the difference between the amount of its cash-flow need and the amount of its cash flow sources" "over the 30-day planning horizon" (12 CFR 252.35(b)(2)). Read literally that is the cumulative net need at day 30; the rule does not say "peak". Because the Board used "greatest daily cumulative" wording for the IHC internal need in 252.157(c)(2)(iv)(A) but not here, day-30 is a defensible reading, but the conservative position is to size the buffer to the larger of day-30 and peak.

**Recommended position.** Recommendation (rule ambiguous on intra-horizon timing): size the buffer to the peak cumulative net stressed need within days 0-30 (which is never below the day-30 figure), report day-30 beside it as the literal rule measure, and record this as a board-level policy position. Alternative reading: day-30 cumulative need only, supported by the text and by contrast with 252.157(c)(2)(iv)(A). Given the thin COMBINED surplus (4,470mn on 2026-12-10) the choice is material and should be confirmed with the Federal Reserve.

**Engine assessment detail.** CHANGE: make need_measure default to peak (max of cumulative need over days 0-30, equal to or above day 30), keep the day-30 figure reported, and keep BUFFER_PEAK_ABOVE_DAY30; if the firm instead adopts day 30, record it as a DOCUMENT policy position: the measure is a stress-testing methodology choice approved by senior management under 252.34(c)(6)(i) (at least quarterly and whenever the methodology is materially revised), with the resulting buffer size approved under 252.34(c)(6)(iv).

**Rule text.** 12 CFR 252.35(b)(2): "The net stressed cash-flow need for a bank holding company is the difference" ... "is the difference between the amount of its cash-flow need and the amount of its cash flow sources" ... "over the 30-day planning horizon." 252.35(b)(1): buffer "sufficient to meet the projected net stressed cash-flow need" "over the 30-day planning horizon". 252.35(a)(4): the company "must use the results of the stress test over the 30-day planning horizon to calculate the size of the liquidity buffer". Contrast 252.157(c)(2)(iv)(A) (IHC internal need): the "greater of" zero and the "greatest daily cumulative net intragroup cash-flow need" over the 30 days, while the external need in (c)(2)(iii) is a simple difference.

**Agency reading.** None found in retrieved sources. The 2014 EPS final rule preamble (79 FR 17240, section III.C.9, liquidity buffer) could not be retrieved past about p. 17254 (fetch tool limit), so it was not checked. SR 10-6 (75 FR 13656) expects cash-flow projections showing "discrete and cumulative cash flow mismatches" (pinpoint not verified) but does not address buffer sizing under Reg YY.

**Reporting treatment.** Not applicable: Reg YY buffer is not reported on FR 2052a; FR 2052a gives day-level maturity buckets that support either measure.

**Analysis.** Analysis: (b)(2) defines one amount over the horizon; nothing requires daily testing for the BHC need, and the Board drafted daily-peak language elsewhere in the same part (252.157(c)(2)(iv)(A)), which supports the day-30 reading. Against it, (b)(1) requires the buffer to be "sufficient to meet" the need over the horizon, (b)(3)(iv) requires demonstrated monetisation under each scenario, and 252.35(a)(4) separately requires an overnight horizon; a buffer that covers day 30 but not an earlier trough would not meet stressed obligations when due. The peak measure is the safer compliance position and avoids reliance on late-horizon inflows.

**Open items.** Retrieve and read 79 FR 17240 section III.C.9 (liquidity buffer) for any statement on cumulative or peak need; confirm the measure with the Federal Reserve supervisory team; record the chosen measure in the ILST methodology approved by senior management (252.34(c)(6)(i)); a switch between day-30 and peak is a material methodology revision requiring that approval; approve the resulting buffer size under 252.34(c)(6)(iv).

Sources: 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR 252.157 (eCFR; short excerpts and tool summary) (tier 2, eCFR up to date as of 10/20/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y); EPS final rule preamble, 79 FR 17240 (Mar. 27, 2014): liquidity buffer discussion (III.C.9) NOT retrieved, fetch tool truncates at 120,000 characters (~p. 17254) (tier 3, 2014-03-27, verified N); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); 12 CFR 252.34 (eCFR; re-retrieved 2026-12-12 in revision, verbatim excerpts of at most 125 characters) (tier 2, eCFR up to date as of 10/07/2026 (stored copy 2026-10-09), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 11, passed 9, not re-performed 1

- **F-D-09** (Low; status after re-check: Resolved). Issue: Approval of the day-30 measure cited to 252.34(c)(6)(iv) (buffer size and composition); the measure is a methodology choice, which (c)(6)(i) covers (counsel cites (c)(6)(i) in Open items). Required action: Cite 252.34(c)(6)(i) (and (iv) for resulting buffer size). Counsel (Corrected): Engine assessment now cites 252.34(c)(6)(i) for approval of the need measure (a methodology choice, including on material revision) and (c)(6)(iv) only for the resulting buffer size; open items updated to match. Re-check note: Engine assessment now cites 252.34(c)(6)(i) for the measure (methodology) and (c)(6)(iv) for the resulting buffer size; open items match. Re-retrieved (c)(6)(i) incl. material-revision clause and (c)(6)(iv) 'Approve the size and composition of the liquidity buffer established under § 252.35(b) at least quarterly.' Counsel's added statement that a switch between day-30 and peak is a material revision is a judgment within the firm's own materiality assessment and is framed as an open item; not raised. https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)

### Q-056: Reg YY - ILST and buffer (materiality High)

**Question.** For the 252.35(b)(2) need, what counts as a "cash flow source": (i) is the need correctly measured on PRE-action stressed flows (contractual plus behavioural) before HQLA monetisation, with management actions (repo, FHLB and discount-window draws, asset sales, curtailed re-lending) excluded as not buffer assets; and (ii) do FHLB advances and discount-window borrowing against pledged collateral count as "lines of credit" that 252.35(a)(5)(iii) bars as sources for horizons of 30 days or less?

**Why it matters.** Counting management actions or secured contingent borrowing as sources would shrink the need and the required buffer; excluding them is conservative. POST-action survival is >365 days in all scenarios versus 42 to 98 days PRE (2026-12-10).

**Provisions in tension.** 12 CFR 252.35(a)(5)(iii); 252.35(b)(2) (eCFR, as recorded in ilst/buffer.py; not in local spec copies). | 252.35(a)(5)(iii) as recorded in the repo (ilst/buffer.py L9-11): "a line of credit is not a cash-flow source for horizons of 30 days or less" (repo paraphrase).

**Current engine treatment.** Need = PRE-action flows through day 30; management actions only in the POST layer; I.O.4 purchased lines give no value within 30 days in any scenario (schema rejects otherwise); FHLB / discount-window draws are POST management actions on non-HQLA capacity (D-72, D-83, D-84, D-88).

**Alternatives.** (a) Contractually committed secured facilities (FHLB) are not "lines of credit" and may be sources. (b) Management actions with demonstrated capacity may reduce the need.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: text verified; whether secured contingent borrowing is a "line of credit" is undefined in the rule and no agency reading was retrieved (lender-discretion premises now sourced to 12 CFR 201.3(b), 201.4(a), 1266.4(a)(1), 1266.7(c)).

**Short answer.** (i) Measuring the need on pre-action stressed flows, with buffer-asset monetisation excluded, is consistent with 252.35(b): the buffer is what meets the need, so monetising buffer assets cannot also reduce it. The rule does not, however, expressly bar non-buffer assets or other management actions as "cash-flow sources"; 252.35(a)(5) contemplates assets used as sources if discounted and diversified. (ii) 252.35 does not define "line of credit" and does not mention FHLB or the discount window; excluding them within 30 days is a conservative reading, not a stated rule.

**Recommended position.** Recommendation: keep the pre-action need (conservative) and document that (a) monetisation of buffer assets is excluded to avoid double counting, (b) management actions on non-buffer assets are excluded by policy although 252.35(a)(5)(i)-(ii) would permit discounted, diversified asset sources, and (c) FHLB advances and discount-window borrowing are treated as equivalent to lines of credit for horizons of 30 days or less. Alternative reading: committed secured borrowing against non-HQLA collateral, discounted under (a)(5)(i), may be a source; adopt only with Federal Reserve confirmation.

**Engine assessment detail.** DOCUMENT: treatment (pre-action need; FHLB and discount window only in the POST layer; I.O.4 zero within 30 days) is defensible and conservative; record it as a policy position with the alternative reading noted.

**Rule text.** 12 CFR 252.35(b)(2): need "is the difference between the amount of its cash-flow need and the amount of its cash flow sources" "over the 30-day planning horizon." 252.35(a)(5)(i): "the fair market value of the asset must be discounted to reflect any credit risk and market volatility of the asset." (a)(5)(ii): "Assets used as cash-flow sources during a planning horizon must be diversified by collateral, counterparty" ... (a)(5)(iii): "A line of credit does not qualify as a cash flow source for purposes of a stress test with a planning horizon of 30 days" "or less." No definition of "line of credit" and no reference to Federal Home Loan Banks or the discount window in 252.35 (fetch check).

**Agency reading.** None found in retrieved sources; 79 FR 17240 preamble on (a)(5) and (b) not retrieved (tool limit). The 2023 CFP addendum to SR 10-6 encourages incorporating the discount window in CFPs and regular testing of "contingency borrowing lines", which treats these as contingency (CFP) sources rather than addressing Reg YY buffer sizing.

**Reporting treatment.** FR 2052a I.O.4-type committed facilities purchased and pledged-collateral capacity are reported, but reporting treatment does not decide Reg YY source eligibility.

**Analysis.** Analysis: the text places "cash-flow sources" in the need calculation and regulates assets used as sources in (a)(5), so non-buffer assets could in principle offset the need; excluding them is conservative and avoids double counting. The lender-discretion premises are now sourced to the lenders' own regulations: Regulation A states that it "does not entitle any person or entity to obtain any credit" (12 CFR 201.3(b), "No obligation to make advances or discounts") and primary credit is available to institutions "in generally sound financial condition in the judgment of the Reserve Bank" (201.4(a)); for FHLB advances, a Bank "in its discretion, may" limit or deny an advance application on stated grounds (12 CFR 1266.4(a)(1), tool summary with excerpt) and "A Bank at its discretion may further restrict the types of eligible collateral" (1266.7(c)), and may require additional collateral (1266.7(d), tool summary). Neither regulation says whether such capacity is a "line of credit" under 252.35(a)(5)(iii); treating both as lines of credit for 30-day purposes is counsel's recommended reading, resting on the uncommitted, lender-discretionary nature of the credit and on conservatism, not on a stated rule.

**Open items.** Read 79 FR 17240 discussion of 252.35(a)(5)(iii) and (b)(2); confirm with the Federal Reserve whether committed secured facilities may be sources; document that the POST view (survival >365 days) is not used to size the buffer.

Sources: 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Addendum to the Interagency Policy Statement: Importance of Contingency Funding Plans (2023) (tier 4, July 2023, verified Y); EPS final rule preamble, 79 FR 17240 (Mar. 27, 2014): liquidity buffer discussion (III.C.9) NOT retrieved, fetch tool truncates at 120,000 characters (~p. 17254) (tier 3, 2014-03-27, verified N); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y); Regulation A, 12 CFR 201.3(b) and 201.4(a) (eCFR; verbatim excerpts) (tier 2, eCFR part 201 up to date as of 12/09/2026; 201.3 stored copy up to date as of 10/22/2026, verified Y); FHFA, Federal Home Loan Bank advances, 12 CFR 1266.4(a)(1), 1266.7(c)-(d) (eCFR; excerpts and tool summary) (tier 2, eCFR up to date as of 10/15/2026, verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 9, passed 7, not re-performed 1

- **F-D-04** (Medium; status after re-check: Resolved). Issue: Analysis states as fact that FHLB advances are 'typically at the lender's discretion' and discount-window credit 'is not a committed facility'; no retrieved source supports either and they are not marked unverified, yet they underpin treating both as lines of credit. Required action: Cite a primary source (e.g. FHLB or Regulation A terms) or mark the premises UNVERIFIED and rest the position on conservatism only. Counsel (Corrected): The lender-discretion premises are now cited to Regulation A and FHFA's FHLB advances rule; the 'line of credit' classification is stated as counsel's recommended reading resting on uncommitted credit and conservatism. Engine assessment unchanged (DOCUMENT). Re-check note: Premises now cited to primary text and the line-of-credit classification labelled counsel's recommended reading. Re-retrieved: 12 CFR 201.3(b) heading 'No obligation to make advances or discounts.', text 'This section does not entitle any person or entity to obtain any credit'; 201.4(a) 'in generally sound financial condition in the judgment of the Reserve Bank.' (eCFR part 201 up to date as of 12/09/2026, https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-201). 1266.7(c) 'A Bank at its discretion may further restrict the types of eligible collateral'; 1266.7(d) additional collateral confirmed (tool summary) (eCFR up to date as of 10/15/2026, https://www.ecfr.gov/current/title-12/chapter-XII/subchapter-D/part-1266). Pinpoint of 'in its discretion, may' to 1266.4(a)(1) is slightly off: see new finding F-D-12 (Low).
- **F-D-12** (Low, new in re-check; status after re-check: Open). Issue: The revised analysis attributes the quoted phrase 'in its discretion, may' to 12 CFR 1266.4(a)(1). In the retrieved text the phrase is in the lead-in to 1266.4(a) ('A Bank, in its discretion, may:'); (a)(1) reads 'Limit or deny a member's application for an advance if, in the Bank's judgment, such member:'. Meaning unchanged. Required action: Cite 1266.4(a) (lead-in) and (a)(1). Counsel response: none (raised in re-check). Re-check note: New in re-check; Low, does not affect opinion.

### Q-057: Reg YY - ILST and buffer (materiality Medium)

**Question.** For buffer asset eligibility and valuation under 252.35(b)(3): (i) may HQLA pledged to a central bank or FHLB with no credit extended count as unencumbered (with management-action FHLB / discount-window capacity limited to non-HQLA pledged collateral to avoid double counting); and (ii) is the buffer the haircut market value of eligible assets, or only the part demonstrably monetisable within 30 days under the scenario's daily caps and settlement lags?

**Why it matters.** Limiting the buffer to the 30-day monetisable amount could turn a surplus into a shortfall (finding BUFFER_NOT_MONETISABLE_30D). Size per date not recorded.

**Provisions in tension.** 12 CFR 252.35(b)(3)(ii)-(iv) (eCFR, as recorded in ilst/buffer.py; not in local spec copies); 12 CFR 249.3 "Encumbered". | part249.txt L571-576: "not including when the asset is pledged to a central bank or a U.S. government-sponsored enterprise where: (i) Potential credit secured by the asset is not currently extended to the Board-regulated institution or its consolidated subsidiaries; and" | 252.35(b)(3) as recorded in the repo (ilst/buffer.py L12-18): unencumbered (pledged to a central bank / GSE with no credit extended still counts, (b)(3)(ii)); fair value discounted for credit risk and price volatility ((b)(3)(iii)); under the control of the liquidity function and shown to be monetisable under each scenario ((b)(3)(iv)) (repo paraphrase).

**Current engine treatment.** Pledged-undrawn HQLA counts (include_pledged_undrawn_hqla); buffer = cash + sum MV x (1 - haircut); 30-day monetisable amount reported beside it with a finding when smaller (D-84; D-88).

**Alternatives.** (a) Buffer value capped at the amount monetisable within 30 days under the scenario. (b) Pledged-undrawn HQLA excluded where needed for payment-services access.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: (i) is High on verified text; (ii) is interpretation with no retrieved agency reading.

**Short answer.** (i) Yes. 252.35(b)(3)(ii) treats an asset as unencumbered where it is pledged to a central bank or a U.S. GSE and credit secured by it is not currently extended; unlike 12 CFR 249.3 it has no payment-services carve-out. (ii) The rule values buffer assets at discounted fair value ((b)(3)(iii)) and separately requires the firm to "[d]emonstrate the capability to monetize" each asset under each scenario ((b)(3)(iv)(B)); it does not state a 30-day cap, but an amount that cannot be shown to monetise in time to meet the 30-day need is weak support for compliance.

**Recommended position.** Recommendation: (i) keep counting pledged-undrawn HQLA, limit FHLB / discount-window management-action capacity to non-HQLA collateral (already done), and as a conservative policy exclude collateral needed for central-bank payment-services access (aligning with 249.3). (ii) Report the surplus on the lower of discounted value and the amount demonstrably monetisable within the 30-day horizon under the scenario's caps and lags as the governing figure, with the discounted-value surplus beside it. Alternative reading: buffer equals discounted fair value, with monetisability a qualitative operational test.

**Engine assessment detail.** CHANGE: publish the surplus on min(discounted value, 30-day monetisable amount) as the governing buffer figure (keep both reported and keep BUFFER_NOT_MONETISABLE_30D), and add an option to exclude collateral required for payment-services access; pledged-undrawn HQLA treatment otherwise AGREE.

**Rule text.** 12 CFR 252.35(b)(3)(ii)(B)(2): "Pledged to a central bank or a U.S. government-sponsored enterprise" ... "or any of its consolidated subsidiaries" (credit not currently extended; no payment-services condition, fetch check). (b)(3)(iii): "must discount the fair market value of the asset to reflect any credit risk" [and price volatility]. (b)(3)(iv)(B): "Demonstrate the capability to monetize a highly liquid asset under each scenario". 12 CFR 249.3 "Encumbered" (2): pledged to a central bank or GSE where "(ii) The pledged asset is not required to support access to the payment services of a central bank" (part249.txt L566-576).

**Agency reading.** None found in retrieved sources (79 FR 17240 buffer discussion not retrieved).

**Reporting treatment.** FR 2052a reports pledged collateral (I.A.2-type) and encumbrance fields; reporting does not determine Reg YY eligibility.

**Analysis.** Analysis: the Reg YY unencumbered test is narrower in conditions than 249.3, so the engine's inclusion is literally permitted; adding the payment-services exclusion is a prudent alignment, not a requirement. On valuation, (b)(3)(iii) fixes the amount and (b)(3)(iv)(B) is framed as an operational capability, so the text does not mandate a 30-day cap. But (b)(1) requires the buffer to meet the need over 30 days; assets that the firm's own scenario caps show cannot be converted by the time cash is needed are hard to defend as meeting that need.

**Open items.** Quantify the 30-day monetisable shortfall per date (not recorded); confirm valuation approach with the Federal Reserve; confirm whether any pledged HQLA supports payment-services access.

Sources: 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR part 249 (owner-supplied eCFR PDF, pdftotext) (tier 2, up to date as of 12/09/2026, verified Y); EPS final rule preamble, 79 FR 17240 (Mar. 27, 2014): liquidity buffer discussion (III.C.9) NOT retrieved, fetch tool truncates at 120,000 characters (~p. 17254) (tier 3, 2014-03-27, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-058: Reg YY - ILST and buffer (materiality Medium)

**Question.** For the buffer diversification requirement (252.35(b)(3)(v)), is the exemption for cash and securities issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE correctly limited to Appendix III classes A-1-Q to A-5-Q and G-1-Q to G-3-Q (excluding non-U.S. sovereign, MDB and central bank classes in level 1 / 2A), and is a test by asset class (25% illustrative limit) without single-issuer concentration acceptable when FR 2052a has no issuer field?

**Why it matters.** A broader exemption or no issuer test could overstate the usable buffer. No concentration finding on the generated data recorded.

**Provisions in tension.** 12 CFR 252.35(b)(3)(v) (eCFR, as recorded in ilst/buffer.py; not in local spec copies); FR 2052a Appendix III. | 252.35(b)(3)(v) as recorded in the repo (ilst/buffer.py L16-18): "no significant concentrations except cash and securities issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE" (repo paraphrase).

**Current engine treatment.** Exemption per collateral class (cash, A-1-Q to A-5-Q, G-1-Q to G-3-Q); non-exempt value above concentration_limit raises BUFFER_CONCENTRATION; no issuer test (D-84; first cut wrongly exempted L1_OTHER / L2A and was corrected).

**Alternatives.** (a) Concentration must be assessed by issuer and by other dimensions (currency, location). (b) A-2-Q to A-5-Q structured or agency-guaranteed classes may not all be "guaranteed by the U.S.".

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** High: High on exemption scope (verified text and Appendix III descriptions); Medium on the method for issuer testing.

**Short answer.** The exemption covers "cash and securities issued or guaranteed by the United States, a U.S. government agency" or a U.S. GSE (252.35(b)(3)(v)); limiting it to A-0-Q cash, A-1-Q to A-5-Q and G-1-Q to G-3-Q, and excluding non-U.S. sovereign, MDB and central-bank classes (S-1-Q to S-7-Q, CB-1-Q, CB-2-Q and CB-3-Q), matches that wording. But the rule bars significant concentrations by issuer, business sector, region or other factor, so an asset-class-only test is incomplete; the absence of an FR 2052a issuer field does not relieve the firm of an issuer test.

**Recommended position.** Recommendation: keep the per-class exemption; add issuer (and sector, region, currency) concentration tests for non-exempt buffer assets using the firm's security master (CUSIP / issuer), outside the FR 2052a dataset; document the limit calibration (25% is illustrative). Treat CB-1-Q securities (central banks, including the Federal Reserve where applicable) as non-exempt unless counsel confirms they are U.S. government or agency obligations.

**Engine assessment detail.** CHANGE: add issuer-level (and sector / region / currency) concentration testing for non-exempt buffer assets from an internal issuer field; per-class exemption logic AGREE, provided CB-3-Q is in the non-exempt set.

**Rule text.** 12 CFR 252.35(b)(3)(v) (tool summary of the full paragraph with verbatim excerpt): no significant concentrations of highly liquid assets by issuer, business sector, region, or other factor, "except with respect to cash and securities issued or guaranteed by the United States, a U.S. government agency" [or a U.S. government-sponsored enterprise].

**Agency reading.** None found in retrieved sources (79 FR 17240 buffer discussion not retrieved).

**Reporting treatment.** FR 2052a Appendix III (2025-02-26): A-0-Q "Cash"; A-1-Q "Debt issued by the U.S. Treasury"; A-2-Q to A-5-Q U.S. Government Agency debt with a U.S. Government guarantee or other debt with a U.S. Government guarantee; G-1-Q to G-3-Q debt issued or guaranteed by a U.S. GSE; S-1-Q to S-7-Q non-U.S. sovereign / MDB; CB-1-Q, CB-2-Q central-bank securities (fr2052a.txt L4471-4503); CB-3-Q "Securities issued or guaranteed by a non-U.S. central bank with a 20% RW, not otherwise included" (L4505; Level 2A per L9029). No issuer identifier field.

**Analysis.** Analysis: each exempt Appendix III class is described as U.S. Treasury, U.S. agency with full U.S. Government guarantee, other U.S.-guaranteed, or U.S. GSE issued / guaranteed debt, so all fall within the exemption; A-3-Q / A-4-Q structured or pass-through agency paper is still "guaranteed by" an agency. Non-U.S. sovereign, MDB and central-bank classes (including the Level 2A class CB-3-Q, non-U.S. central bank with a 20% RW) are outside the words. The rule lists issuer first among concentration dimensions; ILST data are not limited to FR 2052a, so a missing reporting field is a data gap to remediate, not a legal basis to skip the test.

**Open items.** Source issuer identifiers for buffer securities; calibrate and approve the concentration limit; confirm treatment of CB-1-Q holdings.

Sources: 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); FR 2052a Instructions, Appendix III Asset Category Table (tier 5, 2025-02-26, verified Y); EPS final rule preamble, 79 FR 17240 (Mar. 27, 2014): liquidity buffer discussion (III.C.9) NOT retrieved, fetch tool truncates at 120,000 characters (~p. 17254) (tier 3, 2014-03-27, verified N)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 7, passed 6, not re-performed 0

- **F-D-08** (Low; status after re-check: Resolved). Issue: List of non-exempt central-bank classes omits CB-3-Q (Level 2A, non-U.S. central bank 20% RW). Required action: Add CB-3-Q to the excluded classes. Counsel (Corrected): CB-3-Q added to the non-exempt central-bank classes in short answer, reporting treatment, analysis and engine assessment. Re-check note: CB-3-Q added in short answer, reporting treatment, analysis and engine assessment. Re-checked /mnt/project-files/spec/fr2052a.txt (2025-02-26): HQLA Level 2a list 'CB-3-Q Securities issued or guaranteed by a non-U.S. central bank with a 20% RW, not otherwise included'; reference key 'Level 2A HQLA ... G-1-Q, G-2-Q, G-3-Q, S-5-Q, S-6-Q, S-7-Q, CB-3-Q'. S-1-Q to S-4-Q, CB-1-Q, CB-2-Q confirmed in the Level 1 list.

### Q-059: Reg YY - ILST and buffer (materiality Medium)

**Question.** What approvals must exist before ILST and buffer outputs built on uncalibrated, illustrative parameters may be used, including for internal monitoring (EWI-07 / EWI-20 daily): does 252.35(a)(7)(ii) (CRO approval of stress-test assumptions; independent review under 252.34(d)) and 252.34(c)(6) (senior management approval of practices, methodologies and assumptions at least quarterly, and of buffer size and composition) apply to each parameter file and change, and is the required stress-test frequency (monthly for Category III) met by a daily run?

**Why it matters.** Every ILST parameter is DRAFT / illustrative (finding F-ILST-CAL, HIGH; ISS-02); deposit run-off +10% removes about 90% of the buffer surplus (ISS-03).

**Provisions in tension.** 12 CFR 252.35(a)(2), (a)(7)(ii); 252.34(c)(6), (d) (as summarised in spec 04 A.1.2-A.1.3; not in local spec copies). | Spec 04 A.1.3 records 252.35(a)(7)(ii) as requiring "controls and oversight that ensure conservative assumptions, with approval by the chief risk officer and independent review under 252.34(d)" (repo paraphrase).

**Current engine treatment.** All config/ilst and forecast parameters carry illustrative: true and approval_status: DRAFT; every output carries ILST_ILLUSTRATIVE; CRO approval not yet obtained (D-80; MI-07; ISS-02).

**Alternatives.** (a) Illustrative outputs may feed monitoring if clearly labelled pending approval. (b) No use, including monitoring, before CRO approval.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** High: High on the approval requirements (verified text); Medium on interim monitoring use (rule silent).

**Short answer.** Before ILST and buffer outputs can be the firm's 252.35 stress test and buffer, the assumptions must be approved by the CRO and subject to independent review under 252.34(d) (252.35(a)(7)(ii)), and senior management must approve the practices, methodologies and assumptions and the buffer size and composition at least quarterly (252.34(c)(6)(i), (iv)). Senior-management approval of practices, methodologies and assumptions is also required "whenever the bank holding company materially revises" them (252.34(c)(6)(i)); the rule does not require approval of each non-material change, so per-change approval is a recommended practice, not a rule requirement. A daily run exceeds the monthly minimum for a non-Category IV firm (252.35(a)(2)(i)). Using clearly labelled illustrative outputs for internal monitoring is not prohibited, but they cannot evidence compliance.

**Recommended position.** Recommendation: treat the ILST as a non-compliant prototype until CRO approval, senior-management approval and independent review are recorded; allow EWI-07 / EWI-20 to display ILST outputs only as "information, pending approval" and do not rely on them for buffer compliance or CFP decisions. Approve parameters as a versioned assumption set; material revisions require senior-management approval under 252.34(c)(6)(i) (rule). Recommendation (practice, not required by the text): also log every non-material parameter change with CRO or delegated sign-off and define a materiality threshold in the ILST policy so it is clear which changes trigger (c)(6)(i). Alternative reading: no use at all before approval (more conservative, loses monitoring value).

**Engine assessment detail.** DOCUMENT: current labelling (illustrative, DRAFT, ILST_ILLUSTRATIVE) is appropriate; record a written policy that ILST-driven statuses are informational until approval, and gate any compliance or CFP use on approval_status = APPROVED.

**Rule text.** 12 CFR 252.35(a)(2)(i): "If the bank holding company is not a Category IV bank holding company, at least monthly". (a)(7)(i): "must establish and maintain policies and procedures governing its liquidity stress testing practices". (a)(7)(ii): "The assumptions must be approved by the chief risk officer" "and be subject to the independent review under § 252.34(d) of this subpart." 252.34(c)(6)(i): "Approve the liquidity stress testing practices, methodologies, and assumptions required in § 252.35(a) at least quarterly," "and whenever the bank holding company materially revises its liquidity stress testing practices, methodologies or" "assumptions;" (re-retrieved 2026-12-12); (c)(6)(iv): "Approve the size and composition of the liquidity buffer established under § 252.35(b) at least quarterly".

**Agency reading.** SR 26-2 (Sec. V) allows model use before validation is complete in certain circumstances, with controls such as "placing limits on model use or more closely monitoring its performance"; it is non-binding guidance. No Reg YY-specific reading retrieved.

**Reporting treatment.** Not applicable.

**Analysis.** Analysis: the approval steps are conditions of a compliant stress test, not of running code. Monitoring use is outside the rule but inside SR 26-2's model-use principles; labelling, exclusion from compliance and CFP decisions, and tracked approval status are the appropriate limits. The +10% deposit run-off sensitivity (ISS-03) shows outputs are highly assumption-sensitive, reinforcing CRO sign-off before reliance.

**Open items.** Obtain CRO approval and independent review; schedule quarterly senior-management approvals; confirm with the Federal Reserve that the firm's monthly-minimum compliance test is identified.

Sources: 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); SR 26-2 attachment, Supervisory Guidance on Model Risk Management (interagency) (tier 4, 2026-04-17, verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y); 12 CFR 252.34 (eCFR; re-retrieved 2026-12-12 in revision, verbatim excerpts of at most 125 characters) (tier 2, eCFR up to date as of 10/07/2026 (stored copy 2026-10-09), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 9, passed 8, not re-performed 0

- **F-D-06** (Medium; status after re-check: Resolved). Issue: Short answer states the approvals 'apply to the assumption set and its changes' as the rule. The text requires CRO approval of assumptions and senior-management approval at least quarterly; it does not require approval of each change. Per-change approval is a recommended practice and should be labelled so. Required action: Relabel change-approval as a recommendation; keep the rule statement to what the text says. Counsel (Corrected): Removed 'apply to the assumption set and its changes'; the rule statement now says senior-management approval is required at least quarterly and whenever practices, methodologies or assumptions are materially revised, with per-change (non-material) approval labelled a recommended practice. Note: the auditor's quote of (c)(6)(i) omitted the material-revision clause, which the text does contain. Re-check note: Rule statement now limited to the text and per-change (non-material) approval labelled a recommended practice. Counsel's note is correct: the round-0 evidence quote of (c)(6)(i) omitted its second clause. Re-retrieved verbatim: 'and whenever the bank holding company materially revises its liquidity stress testing practices, methodologies or assumptions' (trimmed before the semicolon). The finding's substance (no per-change approval for non-material changes) stands and is now reflected. https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)

### Q-060: Reg YY - ILST and buffer (materiality Low)

**Question.** If the configuration is switched to a U.S. IHC, is the 252.157(c)(2) internal need correctly computed as the greater of zero and the largest daily cumulative net intragroup outflow over days 0 to 30, with intragroup flows secured by highly liquid assets excluded from both external and internal need, and may the 14-day branch / agency buffer of 252.157(c)(3) be out of scope when no branch data exist?

**Why it matters.** Not applicable to the BHC configuration; tested on hand-built data only.

**Provisions in tension.** 12 CFR 252.157(c)(2)(iv), (c)(3) (eCFR, as recorded in ilst/buffer.py; not in local spec copies). | 252.157(c)(2) as recorded in the repo (ilst/buffer.py L19-23): need = external need plus internal need (greater of zero and the greatest daily cumulative net intragroup cash-flow need over the 30 days); intragroup flows secured by highly liquid assets are excluded ((c)(2)(iv)(D)) (repo paraphrase).

**Current engine treatment.** IHC variant selected by entity_type; intragroup = Internal = Y outside consolidation scope; IHC_NO_INTRAGROUP_DATA on BHC data; branch buffer out of scope (D-85).

**Alternatives.** Branch / agency buffer must be modelled whenever the FBO has U.S. branches, even with proxy data.

#### Counsel's suggestion

**Engine assessment:** AGREE | **Confidence:** High: verified text, configuration not in use.

**Short answer.** Yes. For a U.S. IHC, the need is the sum of the net external need and the net internal need (252.157(c)(2)(ii)); the internal need is the greater of zero and the "greatest daily cumulative net intragroup cash-flow need" over the 30-day horizon ((c)(2)(iv)(A)), and intragroup amounts secured by highly liquid assets "must be excluded from the calculation" ((c)(2)(iv)(D)). The 14-day buffer in (c)(3) is a separate obligation of the foreign banking organization for its U.S. branches and agencies "if any", not of the IHC, so it may be out of scope for an IHC-level engine.

**Recommended position.** Recommendation: keep the IHC variant as built; correct the repo citation for the internal need to 252.157(c)(2)(iv)(A); document that (c)(3) is out of scope because it is an FBO-level obligation and applies only if U.S. branches or agencies exist; if the FBO has branches, the FBO's compliance needs a branch model even with proxy data.

**Engine assessment detail.** AGREE: correct the citation (c)(2)(iv)(A) in documentation; branch buffer out of scope documented as an FBO-level item.

**Rule text.** 12 CFR 252.157(c)(2)(ii): need "equal to the sum of its net external stressed cash-flow need" and its net internal need. (c)(2)(iv)(A): the "greater of" zero and the "greatest daily cumulative net intragroup cash-flow need" over the 30-day horizon. (c)(2)(iv)(D) "Amounts secured by highly liquid assets": such amounts "must be excluded from the calculation." (c)(1): "a separate liquidity buffer for its U.S. branches and agencies, if any"; (c)(3)(i): "the first 14 days of a stress test with a 30-day planning horizon."

**Agency reading.** None retrieved.

**Reporting treatment.** FR 2052a Internal = Y flag supports identifying affiliate flows; reporting does not define Reg YY intragroup scope.

**Analysis.** Analysis: the engine's max(0, largest cumulative net intragroup outflow on days 0..30) matches (c)(2)(iv)(A)-(C) (daily net intragroup flow accumulated day by day). Excluding secured-by-HQLA intragroup flows from both external and internal need follows (c)(2)(iv)(D), since external need is defined on non-affiliate transactions only. Note the contrast with the BHC need in 252.35(b)(2), relevant to Q-055.

**Open items.** If an IHC configuration is ever used, confirm the affiliate definition and the treatment of U.S. branch flows (affiliates for the IHC) with the Federal Reserve.

Sources: 12 CFR 252.157 (eCFR; short excerpts and tool summary) (tier 2, eCFR up to date as of 10/20/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 7, passed 7, not re-performed 0

No findings.

### Q-061: Reg YY - risk management and CFP (materiality High)

**Question.** Under 252.34(f)(2)(i)(C) the CFP triggers "must include failure to meet any minimum liquidity requirement imposed by the Board": does that requirement cover only LCR / NSFR below 100%, or also a Reg YY buffer shortfall under 252.35(b); and may a 2nd-line-approved override set a "governed status" below BREACH (or may a not-subject firm's below-100% LCR-equivalent be shown as RED) without affecting the CFP trigger?

**Why it matters.** The EWS hard-wires BREACH only for LCR / NSFR < 100% where subject; a buffer shortfall is logged as THRESHOLD_BREACH but is not a BREACH state; overrides never change computed status but publish a governed status.

**Provisions in tension.** 12 CFR 252.34(f)(2)(i)(C), (f)(2)(ii)(C); 252.35(b) (as summarised in spec 04 A.1.2; not in local spec copies); 12 CFR 249.10(a); 249.100. | part249.txt L2495-2496: "A Board-regulated institution must notify the Board on any business day when its liquidity coverage ratio is calculated to be less than the minimum requirement in § 249.10." | Spec 04 A.1.2 records 252.34(f)(2)(i)(C): the CFP must identify the circumstances that trigger the action plan, "which must include failure to meet any minimum liquidity requirement imposed by the Board" (repo wording).

**Current engine treatment.** BREACH = LCR or NSFR < 100% actual or projected where subject; not-subject downgraded to RED; buffer shortfall = THRESHOLD_BREACH; overrides by 2nd line with reason, justification, expiry; system never declares a CFP stage (D-99; D-94; D-107; spec 04 B.3.6).

**Alternatives.** (a) Buffer shortfall is a Board-imposed minimum and must be a CFP trigger state. (b) No override may suppress a regulatory-minimum BREACH.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: verified text; scope of "minimum liquidity requirement" is undefined and no agency reading was retrieved.

**Short answer.** The CFP triggers "must include failure to meet any minimum liquidity requirement imposed by the Board" (252.34(f)(2)(i)(C)). "Any" is broad and the rule does not define the term; the Reg YY buffer in 252.35(b) is a Board-imposed liquidity requirement, so the conservative reading includes a buffer shortfall alongside LCR and NSFR below 1.0. An override can change a displayed governed status, but it cannot remove a rule-mandated CFP trigger.

**Recommended position.** Recommendation: define the CFP trigger set as (a) LCR below 1.0 (249.10(a)), (b) NSFR below 1.0 (249.100), and (c) a Reg YY buffer shortfall under 252.35(b) on the approved stress test; key the CFP trigger to the computed status, not the governed status, and bar overrides from downgrading a regulatory-minimum BREACH. Alternative reading: "minimum liquidity requirement" means only quantitative ratio minimums (LCR / NSFR); if adopted, document why the buffer is excluded. The not-subject RED downgrade is moot for this Category III firm (subject to both ratios).

**Engine assessment detail.** CHANGE: classify a Reg YY buffer shortfall (on approved parameters) as a regulatory-minimum BREACH / CFP-trigger state rather than THRESHOLD_BREACH; prevent overrides from suppressing a regulatory-minimum BREACH for CFP-trigger purposes (governed status may annotate, not downgrade).

**Rule text.** 12 CFR 252.34(f)(2)(i)(C): triggering circumstances "must include failure to meet any minimum liquidity requirement imposed by the Board." (f)(2)(ii) does not mention minimum liquidity requirements (fetch check). 252.35(b)(1): the company must "maintain a liquidity buffer that is sufficient to meet the projected net stressed cash-flow need". 12 CFR 249.40(a): "A Board-regulated institution must notify the Board on any business day when its liquidity coverage ratio is calculated to be less than the minimum requirement in § 249.10." (part249.txt L2495-2496).

**Agency reading.** None found specific to this phrase. SR 10-6 ¶35 (75 FR 13656) describes monitoring "by using early-warning indicators and event triggers"; it does not define regulatory-minimum triggers.

**Reporting treatment.** Not applicable.

**Analysis.** Analysis: the buffer requirement is imposed by Board regulation, is quantitative, and is described in (b)(1) as a requirement to "maintain"; reading "any minimum liquidity requirement" to exclude it is possible but narrower than the words. Because the buffer currently rests on illustrative parameters (Q-059), a shortfall on DRAFT parameters should be flagged for assessment rather than automatically declared a trigger. Overrides that change displayed status are acceptable for judgmental EWIs only; a regulatory-minimum failure is a fact, not a judgment.

**Open items.** Confirm the trigger set in the board / risk-committee approved CFP (252.34(b)); confirm with the Federal Reserve whether the buffer is viewed as a "minimum liquidity requirement".

Sources: 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR part 249 (owner-supplied eCFR PDF, pdftotext) (tier 2, up to date as of 12/09/2026, verified Y); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-062: Reg YY - risk management and CFP (materiality High)

**Question.** Does a projected (forecast) LCR or NSFR below 1.0 within the 30 / 90-day horizon trigger notification obligations: for NSFR, is a projection an "event ... that would cause" the ratio to fall below 1.0 under §249.110(a) (10 business days), and for LCR does only a calculated ratio below the minimum on a business day trigger §249.40(a), with the three-consecutive-business-day plan rule of §249.40(b)(2) applying to a Category III daily calculator?

**Why it matters.** The EWS maps projected breaches to BREACH / Stage 3 with "§249.40 / §249.110 notification and plan obligations" (spec 04 B.3.6). Actual LCR was 99.0% on 2026-12-07 and below 100% again on 2026-12-09; REG_STRESS projected NSFR is 92.8% at day 30.

**Provisions in tension.** 12 CFR 249.40(a), (b)(1)-(2); 249.110(a)-(b); 249.10(a). | part249.txt L3649-3652: "A Board-regulated institution must notify the Board no later than 10 business days, or such other period as the Board may otherwise require by written notice, following the date that any event has occurred that would cause or has caused the Board-regulated institution's net stable funding ratio to be less than 1.0 as required under § 249.100." | part249.txt L2510-2514: "For the period during which a Board-regulated institution must calculate a liquidity coverage ratio each business day under subpart F of this part, if a Board-regulated institution's liquidity coverage ratio is below the minimum requirement in § 249.10 for three consecutive business days"

**Current engine treatment.** BREACH for actual or projected < 100%; notification_refs field records tickets; the system does not decide notification (D-99; spec 04 B.3.5, B.3.6).

**Alternatives.** (a) Only an occurred event triggers §249.110(a); projections are monitoring only. (b) A BAU projection below 1.0 is an event that "would cause" a shortfall.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: High for LCR (clear text); Medium for NSFR projections (interpretation of "event has occurred that would cause"; preamble not retrieved).

**Short answer.** LCR: 249.40(a) is triggered only when the LCR "is calculated to be less than the minimum" on a business day; a projection is not a calculated LCR, so it creates no 249.40 obligation. The plan rule applies when the LCR is below the minimum "for three consecutive business days" (249.40(b)(2)); 2026-12-07 (Mon) and 2026-12-09 (Wed) are not consecutive unless 2026-12-08 was also below. Each of those days required a notification. NSFR: 249.110(a) runs from the date "any event has occurred that would cause" the NSFR to fall below 1.0; a hypothetical stress projection (REG_STRESS) is not an occurred event, but a BAU projection driven by transactions already executed can be.

**Recommended position.** Recommendation: separate states. (1) Actual LCR or NSFR below 1.0: BREACH with notification obligation. (2) Projected NSFR below 1.0 under BAU driven by occurred events: escalate same day for a documented notification determination (10 business days run from the event date). (3) Projected breaches under stress scenarios: monitoring / CFP escalation only, no notification label. Alternative reading: any projection below 1.0 is an event that "would cause" a shortfall; overly broad and not supported by the word "occurred".

**Engine assessment detail.** CHANGE: split BREACH into ACTUAL_BREACH (notification obligation) and PROJECTED_BREACH (escalate for notification assessment if BAU / occurred-event driven; monitoring only if stress-scenario); remove the 249.40 notification wording from stress-projection breaches; confirm whether 2026-12-08 LCR was below 100% to test the three-day rule.

**Rule text.** 12 CFR 249.40(a) (part249.txt L2495-2496): "must notify the Board on any business day when its liquidity coverage ratio is calculated to be less than the minimum requirement in § 249.10." 249.40(b)(2) (L2510-2516): "For the period during which a Board-regulated institution must calculate a liquidity coverage ratio each business day under subpart F of this part, if a Board-regulated institution's liquidity coverage ratio is below the minimum requirement in § 249.10 for three consecutive business days ... must promptly provide to the Board a plan". 249.10(a) (L1102-1105): LCR "equal to or greater than 1.0 on each business day (or, in the case of a Category IV Board-regulated institution, on the last business day of the applicable month)". 249.110(a) (L3649-3652): "no later than 10 business days ... following the date that any event has occurred that would cause or has caused" the NSFR "to be less than 1.0". 249.110(b)(1)(i) (L3660-3662): a plan is due if the institution "has or should have provided notice" that its NSFR "is, or will become, less than 1.0".

**Agency reading.** None retrieved: the 2021 NSFR final rule preamble (86 FR 9120, section VIII, NSFR shortfall) and the 2014 LCR final rule preamble were beyond the fetch tool's 120,000-character limit.

**Reporting treatment.** FR 2052a reports actual positions; it does not trigger notifications. Not relied on.

**Analysis.** Analysis: 249.40(b)(2) refers to the daily-calculation period "under subpart F" (the Transitions subpart, 249.50); for a Category III firm calculating daily under 249.10(a) the sensible reading is that the three-day rule applies, which the engine assumes; record that reading. The NSFR words "would cause" plus "will become" in (b)(1)(i) show forward-looking notice is required once a causal event has occurred (for example an executed transaction), but a model scenario is not an event. Labelling stress projections with "249.40 / 249.110 notification" overstates the obligation and could mislead reviewers.

**Open items.** Verify that notifications were made for 2026-12-07 and 2026-12-09 (synthetic data); retrieve 86 FR 9120 section VIII and the 2014 LCR final rule preamble discussion of the shortfall framework; confirm the 'subpart F' reading with the Federal Reserve.

Sources: 12 CFR part 249 (owner-supplied eCFR PDF, pdftotext) (tier 2, up to date as of 12/09/2026, verified Y); NSFR final rule, 86 FR 9120 (Feb. 11, 2021), section VIII NSFR shortfall: NOT retrieved (tool truncation at ~p. 9130) (tier 3, 2021-02-11, verified N)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 11, passed 9, not re-performed 2

No findings.

### Q-063: Reg YY - risk management and CFP (materiality Medium)

**Question.** Do the cash-flow projections meet 252.34(e) (comprehensive projections, short-term updated daily, methodology including "new business, funding renewals, customer options" and reasonable behavioural assumptions) when (i) the default is a flat, like-for-like balance sheet so the BAU projected LCR equals the actual, (ii) non-maturity deposits sit on day 0 in the contractual ladder with behaviour in a separate component, and (iii) history runs skip the projection (computed only for the as-of date in the daily run)?

**Why it matters.** Compliance of the projection framework with Reg YY; no ratio effect.

**Provisions in tension.** 12 CFR 252.34(e)(1)-(3) (as summarised in spec 04 A.1.2; not in local spec copies); SR 10-6 ¶12, ¶15 (spec 04 A.2.1). | Spec 04 A.1.2 records 252.34(e)(1): "Short-term projections are updated daily. Longer-term projections are updated at least monthly." and (e)(2)(i): "include contractual maturities, intercompany transactions, new business, funding renewals, customer options and other potential events" (repo wording).

**Current engine treatment.** Contractual ladder 0..H with separate behavioural component; maturity profile stationary by default; open deposits day 0 reversed by deposit_decay; projection skipped in history runs (D-70; D-75; D-87; D-105).

**Alternatives.** (a) New business must be an explicit planned input, not like-for-like replacement. (b) Longer-term (monthly) projections must be produced and retained, including historically.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: verified text; adequacy of a static balance sheet for 'new business' is a judgment.

**Short answer.** Partly. 252.34(e) requires comprehensive projections over short- and long-term horizons, short-term projections updated daily and longer-term at least monthly, and a methodology that includes "new business, funding renewals, customer options" with reasonable behavioural assumptions and identifies discrete and cumulative mismatches. A like-for-like flat balance sheet is an assumption about new business and renewals; the text requires that new business be included and that assumptions be "reasonable" but does not prescribe plan-based input, so like-for-like is defensible if documented as reasonable, and plan-based input is counsel's recommendation. Day-0 placement of non-maturity deposits with a separate behavioural layer is a presentation choice and acceptable. Skipping projections in history runs is not a breach, because the rule requires current updates, not historical recomputation.

**Recommended position.** Recommendation (not a rule requirement): add an explicit new-business / funding-plan input (from the financial plan) alongside the like-for-like default. Alternative reading: retain like-for-like as the new-business assumption with a documented rationale that it is reasonable under 252.34(e)(2)(ii). In either case produce and retain a longer-term (out to at least one year) projection at least monthly; document the behavioural assumptions and submit the methodology documentation as (e)(3) requires. Keep the contractual / behavioural split but show the combined projected position as the primary view.

**Engine assessment detail.** DOCUMENT: record a policy position on the new-business assumption, either (recommended) add a plan-driven new-business / funding-renewal input, or keep like-for-like with a documented reasonableness rationale under 252.34(e)(2)(ii); confirm and document that a longer-term projection (e.g. 365-day) is updated at least monthly with retained outputs (252.34(e)(1)); contractual/behavioural split and history-run skip AGREE (document).

**Rule text.** 12 CFR 252.34(e)(1): "must produce comprehensive cash-flow projections that project cash flows arising from assets, liabilities" ...; "The bank holding company must update short-term cash-flow projections daily"; "must update longer-term cash-flow projections at least monthly." (e)(2)(i): "Include cash flows arising from contractual maturities, intercompany transactions, new business" "funding renewals, customer options, and other potential events that may impact liquidity". (e)(2)(ii): "Include reasonable assumptions regarding the future behavior of assets, liabilities" [and off-balance sheet exposures]. (e)(2)(iii): "Identify and quantify discrete and cumulative cash flow mismatches over these time periods". (e)(2)(iv): "include analyses by business line, currency, or legal entity as appropriate." (e)(3) (tool summary): document the methodology and assumptions and submit to the risk committee.

**Agency reading.** SR 10-6 (75 FR 13656) ¶15: "Pro forma cash flow statements are a critical tool for adequately managing liquidity risk" (paragraph number from tool summary, pinpoint not verified); ¶20 opens "Liquidity risk reports should provide aggregate information" (verified marker).

**Reporting treatment.** FR 2052a maturity buckets support the contractual ladder; reporting does not satisfy 252.34(e).

**Analysis.** Analysis: like-for-like replacement keeps the BAU projected LCR equal to actual, so the projection adds no forward information about planned growth or funding changes; counsel's view [UNVERIFIED: no source located; counsel's judgment] is that an explicit plan-based input more clearly evidences that "new business" is included, but the text does not require it. The engine's default horizon (90 days, up to 365) must be run at least monthly at a longer-term horizon. Business-line / legal-entity analysis is required only "as appropriate" (see Q-064).

**Open items.** Confirm with the risk committee the documentation required by 252.34(e)(3); decide business-line / currency / legal-entity breakdowns 'as appropriate'.

Sources: 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y); 12 CFR 252.34 (eCFR; re-retrieved 2026-12-12 in revision, verbatim excerpts of at most 125 characters) (tier 2, eCFR up to date as of 10/07/2026 (stored copy 2026-10-09), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 9, not re-performed 0

- **F-D-05** (Medium; status after re-check: Resolved). Issue: Engine assessment CHANGE (plan-based new business required) conflicts with the short answer that a like-for-like balance sheet is 'defensible only if documented as reasonable'; the CHANGE rests on an unsourced prediction that 'supervisors are likely to view an explicit plan-based input as needed'. Required action: Either present plan-based input as a recommendation (DOCUMENT with option) or cite a source; remove or mark the supervisory prediction UNVERIFIED. Counsel (Corrected): Engine assessment changed from CHANGE to DOCUMENT: plan-based new business is now a recommendation with like-for-like (documented as reasonable) as the stated alternative; the supervisory prediction is marked UNVERIFIED counsel's view; monthly longer-term projection kept as a confirm-and-document item. Re-check note: Engine assessment changed to DOCUMENT; plan-based input labelled 'Recommendation (not a rule requirement)' with like-for-like as alternative; supervisory prediction marked [UNVERIFIED ... counsel's judgment]. Re-retrieved (e)(2)(i) 'Include cash flows arising from contractual maturities, intercompany transactions, new business, funding renewals,'; (e)(2)(ii) 'Include reasonable assumptions regarding the future behavior of assets, liabilities, and off-balance sheet exposures;'; (e)(1) longer-term projections updated at least monthly (tool summary). https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)

### Q-064: Reg YY - risk management and CFP (materiality Medium)

**Question.** For a Category III firm, do daily early-warning indicators with illustrative thresholds satisfy 252.34(g)(2) (limits on funding concentrations by instrument, single counterparty and counterparty type, on liabilities maturing within time horizons, and on off-balance-sheet exposures), given that FR 2052a has no single-counterparty identifier (an internal counterparty_id is used); and are the legal-entity / currency monitoring of 252.34(h)(2) and the enumerated intraday elements of 252.34(h)(3) met by an intraday proxy and a consolidated-only build?

**Why it matters.** The EWS treats EWI-14 to EWI-17 and EWI-24 as mandatory limits for Category I to III, but thresholds are uncalibrated; legal-entity dimension and intraday liquidity are not implemented.

**Provisions in tension.** 12 CFR 252.34(g)(1)-(2), (h)(1)-(3) (as summarised in spec 04 A.1.2; not in local spec copies). | Spec 04 A.1.2 records 252.34(g)(2) as applying "only to GSIBs and Category II and III firms", requiring limits on (i) concentrations in funding sources by instrument type, single counterparty, counterparty type, secured versus unsecured funding; (ii) the amount of liabilities maturing within various time horizons; (iii) off-balance-sheet and other exposures (repo wording).

**Current engine treatment.** EWI-15 uses counterparty-type HHI plus top single name via non-FR 2052a counterparty_id (D-24; spec 04 B.1); EWI-25 intraday proxy and trapped legal-entity liquidity; legal-entity dimension not implemented (D-98); control matrix gap: no intraday or legal-entity ILST.

**Alternatives.** (a) Limits must be formally approved limits with breach consequences, separate from EWI monitoring thresholds. (b) Intraday requirements need actual intraday flow data, not a proxy.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** High: High on applicability and elements (verified text); Medium on what 'significant' legal entities requires for this firm.

**Short answer.** No, not as built. For a Category III firm 252.34(g)(2) requires limits (not just monitoring thresholds) on funding concentrations by instrument type, single counterparty, counterparty type and secured versus unsecured, on liabilities maturing within time horizons, and on off-balance-sheet exposures, set by senior management consistent with the board-approved tolerance. 252.34(h)(2) requires monitoring "within and across significant legal entities, currencies, and business lines", and the enumerated intraday elements of (h)(3) apply to Category III firms; an intraday proxy and a consolidated-only build do not meet them.

**Recommended position.** Recommendation: establish a separate, senior-management-approved limit framework (252.34(c)(5), (g)) with breach escalation, and map EWIs to it; use the internal counterparty_id for single-counterparty limits (FR 2052a lacks the field; the rule does not depend on it); implement the legal-entity dimension where there are significant legal entities; obtain actual intraday payment and settlement data for the (h)(3) elements. Until then record these as open gaps, not compliant controls.

**Engine assessment detail.** CHANGE: add a formal limits layer distinct from EWI thresholds (approved values, owners, breach escalation) for each (g)(2) dimension, the legal-entity dimension for significant entities, and intraday metrics from actual flow data; keep EWI-25 proxy as interim with a recorded gap.

**Rule text.** 12 CFR 252.34(g)(1): "establish limits on liquidity risk that are consistent with the company's established liquidity risk tolerance". (g)(2) applies to a "global systemically important BHC, Category II bank holding company, or Category III bank holding company"; (g)(2)(i): "Concentrations in sources of funding by instrument type, single counterparty, counterparty type" [secured and unsecured]; (g)(2)(ii): "The amount of liabilities that mature within various time horizons"; (g)(2)(iii): "Off-balance sheet exposures and other exposures that could create funding needs during liquidity stress events". (c)(5): "Senior management must establish liquidity risk limits as set forth in paragraph (g) of this section" and "review the company's compliance with those limits at least quarterly." (h)(2): "within and across significant legal entities, currencies, and business lines". (h)(3): procedures "for monitoring intraday liquidity risk exposures that are consistent with" the firm's profile; elements include "Monitor and measure expected daily gross liquidity inflows and outflows" and "Manage and transfer collateral to obtain intraday credit"; per the fetch, items (i)-(v) apply to GSIBs and Category II and III firms.

**Agency reading.** SR 10-6 ¶26 (diversified funding; limits on counterparties and instrument types; pinpoint from tool summary, not verified).

**Reporting treatment.** FR 2052a has no single-counterparty identifier; counterparty-type and maturity fields support (g)(2)(i)-(ii) partially. Not a source of the requirement.

**Analysis.** Analysis: EWI thresholds labelled ILLUSTRATIVE and DRAFT are monitoring triggers, not limits 'established' by senior management with quarterly compliance review. The rule's dimensions are explicit, so missing data (issuer, legal entity, intraday) are gaps to remediate. Whether the consolidated-only build suffices depends on whether the firm has significant legal entities; 252.34(h)(2) does not define the term (re-retrieved 2026-12-12). Assumption, to be confirmed by the firm: the fictional BHC has at least one significant legal entity (for example its bank subsidiary). If so, trapped-liquidity analysis does not substitute for entity-level monitoring.

**Open items.** Identify and document significant legal entities (the assumption that at least one exists must be confirmed by the firm); obtain intraday payment data; senior-management approval of limits; confirm with the Federal Reserve that the counterparty_id approach suffices for single-counterparty limits.

Sources: 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y); 12 CFR 252.34 (eCFR; re-retrieved 2026-12-12 in revision, verbatim excerpts of at most 125 characters) (tier 2, eCFR up to date as of 10/07/2026 (stored copy 2026-10-09), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 10, passed 8, not re-performed 1

- **F-D-11** (Low; status after re-check: Resolved). Issue: 'a BHC with a bank subsidiary normally does' have significant legal entities is an unsourced generalisation about the fictional institution. Required action: State as an assumption to be confirmed by the firm. Counsel (Corrected): The generalisation about BHCs with bank subsidiaries is replaced by an explicit assumption, to be confirmed by the firm, that the BHC has at least one significant legal entity; 252.34(h)(2) noted as not defining the term; open items updated. Re-check note: Generalisation replaced by an explicit assumption to be confirmed by the firm; open items updated. Re-retrieved: (h)(2) refers to 'significant legal entities, currencies, and business lines' without definition (tool confirms the section does not define the term). https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)

### Q-065: Model risk and governance (materiality Medium)

**Question.** Under SR 26-2 (which supersedes SR 11-7), do the LCR, NSFR, wSTWF and EWS status engines fall within the exclusion for "deterministic rule-based processes and software" and "simple arithmetic calculations", while the deposit baseline, behavioural projection, ILST and buffer are models; and does the classification change because the ratio engines embed regulatory judgment calls (the D-numbered decisions) rather than statistical theory?

**Why it matters.** Determines which components need full model validation, inventory tiering and outcomes analysis versus reconciliation and change control only.

**Provisions in tension.** SR 26-2 Sec. II model definition and footnote 3 (as recorded in spec 04 A.4.1); 12 CFR 252.35(a)(7)(iii). | Spec 04 A.4.1 records the SR 26-2 definition: "a complex quantitative method, system, or approach that applies statistical, economic, or financial theories", excluding "simple arithmetic calculations, such as those found within spreadsheets" and "deterministic rule-based processes and software" (repo quotation of the attachment).

**Current engine treatment.** Ratio engines, mapping evaluator, ladder, EWS and attribution classified as deterministic calculations; baseline, projection, ILST, buffer as models (D-97; model_inventory.md MI-01 to MI-10; spec 04 A.4.2 "interpretations, not legal conclusions").

**Alternatives.** Treat the ratio engines as models because judgment-laden mappings and approximations (e.g. D-44, D-47, D-61) are assumptions requiring validation.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: verified definition; application to judgment-laden deterministic mappings is interpretation.

**Short answer.** Largely yes. SR 26-2 defines a model as "a complex quantitative method, system, or approach" applying statistical, economic or financial theories, and excludes "simple arithmetic calculations, such as those found within spreadsheets" and "deterministic rulebased processes and software where there are no statistical, economic, or financial theories". The LCR, NSFR, wSTWF and EWS status engines apply fixed regulatory rates and rules, so they fit the exclusion; the deposit baseline, behavioural projection, ILST and buffer apply behavioural and statistical assumptions and are models. Regulatory interpretation choices (the D-decisions) are legal judgments, not statistical theory, and do not by themselves make the engines models.

**Recommended position.** Recommendation: keep the classification, but govern the ratio engines under a regulatory-interpretation control (counsel / 2nd-line sign-off on each D-decision, reconciliation, change control, tests against rule text). Inventory any approximation that estimates an amount with a statistical or behavioural method (review D-44, D-47, D-61) as a model component. Note SR 26-2 is non-binding and "expected to be most relevant" to firms over $30bn, so the firm's own MRM policy should state the classification. Alternative reading: treat the ratio engines as models because of judgment-laden mappings; more conservative but not required by the definition.

**Engine assessment detail.** DOCUMENT: classification (D-97) is defensible; record it in the MRM policy, add a regulatory-interpretation control for D-decisions, and re-check D-44 / D-47 / D-61 for estimation elements.

**Rule text.** No regulation; guidance only. 12 CFR 252.35(a)(7)(iii): "must maintain management information systems and data processes sufficient to enable it" [to effectively and reliably collect, sort and aggregate data for stress testing] (excerpt; remainder from tool summary).

**Agency reading.** SR 26-2 attachment (Apr. 17, 2026), Sec. II Purpose and Scope: model is "a complex quantitative method, system, or approach"; excludes "simple arithmetic calculations, such as those found within spreadsheets" and "deterministic rulebased processes and software where there are no statistical, economic, or financial theories". "This guidance does not set forth enforceable standards or prescriptive requirements." Letter: supersedes SR 11-7 and SR 21-8; "expected to be most relevant to banking organizations with over $30 billion in total assets"; issued jointly with OCC and FDIC.

**Reporting treatment.** Not applicable.

**Analysis.** Analysis: the exclusion turns on the absence of statistical, economic or financial theory, not on the absence of judgment. A rule engine that applies 12 CFR 249 rates to FR 2052a records is deterministic; the risk is misinterpretation, which is controlled by legal review and reconciliation, not by model validation techniques such as outcomes analysis. Where an engine embeds estimates (for example proxy allocations or behavioural splits), that piece meets the definition.

**Open items.** Confirm the firm's MRM policy adopts SR 26-2's definition; review the listed approximations; confirm supervisory expectations with the Federal Reserve.

Sources: SR 26-2, Revised Guidance on Model Risk Management (Apr. 17, 2026), letter (tier 4, 2026-04-17, verified Y); SR 26-2 attachment, Supervisory Guidance on Model Risk Management (interagency) (tier 4, 2026-04-17, verified Y); 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-066: Model risk and governance (materiality Medium)

**Question.** Generative AI is outside SR 26-2 (footnote 3) and no official end-user computing / spreadsheet guidance was found (UNVERIFIED): which supervisory standard governs (i) the optional LLM explanation drafter used in the EWS review workflow (supporting the 252.34(f)(2)(iii) monitoring function), and (ii) the Excel workbook that re-performs the LCR / NSFR / wSTWF aggregation with live formulas?

**Why it matters.** Governance basis for two components that touch regulatory reporting and CFP monitoring; no ratio effect.

**Provisions in tension.** SR 26-2 footnote 3 (spec 04 A.4.1); 12 CFR 252.34(f)(2)(iii); EUC guidance UNVERIFIED (spec 04 A.4.2). | Spec 04 A.4.1 records SR 26-2 as applying to "traditional statistical and quantitative models and non-generative, non-agentic AI models" (repo quotation).

**Current engine treatment.** LLM drafter governed under internal AI / EUC controls (no write path, C3 checks, human approval, logging, template fallback, minimised input); live drafter tested only with a stub (D-106; MI-13; ISS-10). Workbook treated as a generated report output, Python is system of record (D-109; spec 04 A.4.2).

**Alternatives.** (a) Apply SR 26-2 principles by analogy to the LLM component. (b) Treat the workbook as a model or EUC subject to formal EUC policy.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: SR 26-2 scope verified; absence of GenAI and EUC guidance is a negative search result, not a confirmed absence.

**Short answer.** (i) SR 26-2 footnote 3 places generative and agentic AI outside its scope and says "risk management and governance practices should guide the determination of appropriate governance and controls"; no specific Federal Reserve generative-AI guidance was found (2026 SR letter index), and the provider relationship falls under SR 23-4 third-party risk guidance. (ii) No official end-user-computing guidance was found; a workbook that re-performs deterministic aggregation is within SR 26-2's exclusion for spreadsheet arithmetic and deterministic processes, so internal EUC / reporting controls govern. Reg YY (252.34(f)(2)(iii)) requires the CFP monitoring procedures but does not regulate the tools used.

**Recommended position.** Recommendation: govern the LLM drafter under the firm's AI / technology risk policy, applying SR 26-2 principles by analogy (purpose, limitations, testing, monitoring, effective challenge) and SR 23-4 for the external provider; keep the controls in D-106 (no write path, numeric checks, human approval, logging, template fallback) and complete live testing beyond the stub before any production use. Govern the workbook under a formal EUC policy (inventory, version control, access, reconciliation to the Python system of record) and label it a re-performance aid, not a reporting source.

**Engine assessment detail.** DOCUMENT: treatment (D-106, D-109) is defensible; record the governing policies (AI policy plus SR 23-4 for the drafter; EUC policy for the workbook) and close ISS-10 (live drafter tested only with a stub).

**Rule text.** 12 CFR 252.34(f)(2)(iii): "The contingency funding plan must include procedures for monitoring emerging liquidity stress events. The procedures must identify early warning indicators" (tailored to the firm's profile).

**Agency reading.** SR 26-2 attachment fn. 3 (Sec. II): "Generative AI and agentic AI models are novel and rapidly evolving" and are outside scope; "risk management and governance practices should guide the determination of appropriate governance and controls". SR 26-2 also excludes "simple arithmetic calculations, such as those found within spreadsheets". SR 23-4 (June 7, 2023), interagency third-party guidance: "relevant for all third-party relationships." Context only, not relied on (speech; Tier 6 in the skill's source hierarchy, a policy signal and not guidance): Vice Chair for Supervision Bowman, "Artificial Intelligence in the Financial System", delivered Apr. 27, 2026 (published May 1, 2026), says the agencies amended model risk guidance "to clarify that it does not apply to generative or agentic AI" and "we expect other risk-management and governance practices to support adoption". No 2026 SR letter on AI or EUC (SR letters index, updated 2026-12-11).

**Reporting treatment.** The workbook re-performs LCR / NSFR / wSTWF aggregation; FR 2052a and FR Y-15 filings should be sourced from the system of record only.

**Analysis.** Analysis: the drafter produces narrative only, with no write path to calculations, so its risk is mis-explanation affecting human decisions in CFP monitoring; that is an operational and AI-governance risk, controlled by human approval and output checks. The workbook carries formula-error and version risk typical of EUC; because it duplicates a deterministic calculation, reconciliation is the primary control.

**Open items.** Confirm with the Federal Reserve whether any generative-AI guidance is forthcoming; confirm OCC / FDIC EUC material if relevant to bank subsidiaries; complete vendor due diligence for the AI provider.

Sources: SR 26-2 attachment, Supervisory Guidance on Model Risk Management (interagency) (tier 4, 2026-04-17, verified Y); SR 26-2, Revised Guidance on Model Risk Management (Apr. 17, 2026), letter (tier 4, 2026-04-17, verified Y); SR 23-4, Interagency Guidance on Third-Party Relationships: Risk Management (June 7, 2023) (tier 4, 2023-06-07, verified Y); Federal Reserve SR letters 2026 index (SR 26-2 to SR 26-11; none on AI, liquidity or EUC) (tier 4, last update 2026-12-11, verified Y); Speech, Vice Chair for Supervision Bowman, Artificial Intelligence in the Financial System (delivered Apr. 27, 2026; published May 1, 2026); context only (tier 6, delivered 2026-04-27; published 2026-05-01 (re-retrieved 2026-12-12), verified Y); 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 8, passed 7, not re-performed 0

- **F-D-10** (Low; status after re-check: Resolved). Issue: Speech dated 'May 1, 2026'; page shows delivered Apr. 27, 2026, published May 1, 2026. 'Tier 6' is not a tier in the permitted-evidence table (speech is context only; counsel does not rely on it). Required action: Give delivery date and label as context, not a tier of evidence. Counsel (Corrected): Speech now dated delivered Apr. 27, 2026 (published May 1, 2026) and labelled context only, not relied on. Partial rebuttal: 'Tier 6' is retained because the liquidity-counsel skill's source hierarchy defines Tier 6 as 'Proposed rules, requests for comment, speeches, testimony' (NOT law); the label now says so. Re-check note: Speech now dated delivered Apr. 27, 2026 (published May 1, 2026) and labelled 'Context only, not relied on'. Partial rebuttal on 'Tier 6' accepted: /mnt/project-files/skills/liquidity-counsel/SKILL.md line 36 defines Tier 6 as 'Proposed rules, requests for comment, speeches, testimony' with 'NOT law. Label as proposal or policy signal'; counsel's label follows its own hierarchy and the speech is not used as evidence. Re-retrieved speech page: title, delivery date and both quoted phrases confirmed. https://www.federalreserve.gov/newsevents/speech/bowman20260501a.htm (re-retrieved 2026-12-12)

### Q-067: Model risk and governance (materiality High)

**Question.** Does SR 26-2's separation of development from validation, and 252.34(d)(1)'s independent review "independent of the management functions that execute funding", require structural separation (separate code base, owner and author) before production use; and may a model whose backtest fails (deposit baseline) be used in the meantime with widened bands as an interim compensating control under SR 26-2's "placing limits on model use or more closely monitoring its performance"?

**Why it matters.** MRI-01 (OPEN, HIGH) blocks production sign-off; IC-01 band widening (m = 1.25) keeps the baseline in use while Kupiec still rejects at 1 / 5 / 20 days.

**Provisions in tension.** SR 26-2 governance and validation sections (spec 04 A.4.1); 12 CFR 252.34(d)(1)-(2) (spec 04 A.1.2; not in local spec copies). | Spec 04 A.4.1 records SR 26-2: where a model is used before validation is complete, "placing limits on model use or more closely monitoring its performance" (repo quotation).

**Current engine treatment.** Validation module shares repository and author with first line (MRI-01 OPEN; F-INDEP; V-LIM-01); IC-01 interim compensating control in force (D-97; D-104; ISS-04; MI-06; MI-15).

**Alternatives.** (a) Separate code path and Decimal re-aggregation suffice as partial independence for a prototype. (b) IC-01 is not a "limit on use" because the bands still drive RED statuses.

#### Counsel's suggestion

**Engine assessment:** CHANGE | **Confidence:** Medium: verified text; 252.34(d)(1) does not address developer self-review and SR 26-2 is non-binding, so the independence and use-limit positions are recommended readings, not settled law.

**Short answer.** Neither source requires a separate code base. 252.34(d)(1)'s binding test is a review function "independent of management functions that execute funding"; it does not in terms bar the stress-test developer from reviewing, so a self-review is not expressly prohibited. Counsel's recommended reading (not settled law) is that a review of ILST assumptions (252.35(a)(7)(ii), 252.34(d)(2)(i)) by their author would not deliver the evaluation (d) contemplates, and SR 26-2 (non-binding) points the same way ("sufficient independence to maintain objectivity"; conflicts between "model development and validation groups"). On IC-01, SR 26-2 ties "placing limits on model use" to use before validation is completed and names recalibration as a response to persistent deviations; counsel recommends treating band widening that still fails Kupiec and still drives RED statuses as an incomplete control that needs an explicit use limit.

**Recommended position.** Recommendation: treat MRI-01 as a production blocker; assign validation and the 252.34(d) review to persons outside both the development line and the funding-execution functions (separate repository optional, separate author and owner recommended). For the deposit baseline, keep IC-01 but add a real use limitation (for example, baseline band breaches cap at AMBER or require corroboration by another indicator before RED, and are excluded from CFP-trigger logic) with a remediation date. Alternative readings: (1) 252.34(d)(1) is met if the reviewer is outside the funding-execution functions even if they also built the model; counsel does not recommend relying on it because (d)(2)(i) requires evaluation of the stress-test assumptions the developer set, SR 26-2 expects objectivity, and the reading would be hard to defend to examiners; (2) shared repository plus independent Decimal re-aggregation is partial independence acceptable for a prototype only (Q-067 alternative (a)); (3) IC-01 is an acceptable SR 26-2 recalibration and interim control without a further use limit; counsel does not recommend it while Kupiec still rejects.

**Engine assessment detail.** CHANGE (recommended reading, not settled law): assign an independent validator and reviewer outside development and funding execution before production (close MRI-01), and add an explicit use limitation on baseline-driven statuses while Kupiec fails; keep IC-01 as monitoring. If the firm adopts alternative reading (1) or (3), record it as a DOCUMENT policy position and confirm with the Federal Reserve.

**Rule text.** 12 CFR 252.34(d)(1): "establish and maintain a review function that is independent of management functions" "that execute funding to evaluate its liquidity risk management." (d)(2)(i): "review and evaluate the adequacy and effectiveness of the company's liquidity risk-management processes"; (d)(2)(iii): "Report material liquidity risk-management issues to the board of directors or the risk committee in writing ..." (the sentence continues "for corrective action, to the extent permitted by applicable law."). Re-retrieved 2026-12-12: (d)(1) "A bank holding company subject to this subpart must establish and maintain a review function that is independent of" "management functions that execute funding to evaluate its liquidity risk management." No text in (d) addresses separation of developer and reviewer. 252.35(a)(7)(ii): "The assumptions must be approved by the chief risk officer" "and be subject to the independent review under § 252.34(d) of this subpart."

**Agency reading.** SR 26-2 attachment: Sec. III, effective challenge needs "sufficient independence to maintain objectivity"; Sec. VI, "misalignment of incentives between different reporting lines, such as model development and validation groups"; Sec. V, "certain circumstances (e.g., an urgent business need) may necessitate using the model before validation is completed", with controls such as "placing limits on model use or more closely monitoring its performance"; outcomes analysis "compares model outputs to corresponding real-world outcomes"; persistent deviations: "model adjustment, recalibration, or redevelopment may be warranted"; ongoing monitoring: a model not performing as expected "may warrant overlays, adjustment, or redevelopment". SR 26-2 contains no explicit statement that validators must not be developers (re-retrieved 2026-12-12); internal audit "would generally not duplicate model risk management activities such as model development or validation." Non-binding: "does not set forth enforceable standards or prescriptive requirements." SR 10-6 ¶41: internal controls (verified marker).

**Reporting treatment.** Not applicable.

**Analysis.** Analysis: 252.34(d) is binding and its stated criterion is independence from funding execution; it is silent on developer self-review. Counsel's recommended reading is that a reviewer who authored the ILST assumptions cannot provide the evaluation required by (d)(2)(i), because independence that excludes funding execution but permits self-review would empty the review of the objectivity the term implies; the alternative (only funding-execution separation required) is textually available and is set out above. SR 26-2's independence language concerns objectivity, which code separation alone does not deliver, but it is guidance, not an enforceable standard. On IC-01: SR 26-2 lists recalibration as a response to persistent deviations, so band widening is within what the guidance contemplates; but the recalibrated model still fails Kupiec and still drives RED statuses, so counsel recommends (as a reading of non-binding guidance) an explicit use limit until validation is complete, which is the pre-validation context in which SR 26-2 describes "placing limits on model use".

**Open items.** Identify the independent reviewer (2nd line or internal audit) and document scope under 252.34(d)(2); obtain actual deposit outflow data for backtesting; confirm with the Federal Reserve that interim use with limits is acceptable and whether it reads 252.34(d)(1) as excluding developer self-review.

Sources: SR 26-2 attachment, Supervisory Guidance on Model Risk Management (interagency) (tier 4, 2026-04-17 (re-retrieved 2026-12-12), verified Y); SR 26-2, Revised Guidance on Model Risk Management (Apr. 17, 2026), letter (tier 4, 2026-04-17, verified Y); 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); 12 CFR 252.35 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/19/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); 12 CFR 252.34 (eCFR; re-retrieved 2026-12-12 in revision, verbatim excerpts of at most 125 characters) (tier 2, eCFR up to date as of 10/07/2026 (stored copy 2026-10-09), verified Y)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Fail) | claims tested 11, passed 8, not re-performed 0

- **F-D-01** (High; status after re-check: Resolved). Issue: Short answer and analysis state that 252.34(d) 'is not satisfied by a self-review' and 'the same author cannot provide it' as binding law. The rule's independence test is independence 'of management functions that execute funding'; it does not in terms address separation of a developer from the reviewer. The conclusion may be a sound reading but is a recommended reading presented as settled law on a High-materiality gating question, with no alternative stated. Required action: Relabel as recommended reading; quote the actual independence criterion; state the alternative (author not in a funding-execution function) and why counsel rejects it. Counsel (Corrected): Short answer, analysis, confidence and engine assessment relabel developer/reviewer separation as counsel's recommended reading, quote the actual 252.34(d)(1) independence criterion, and state alternative reading (1) (reviewer outside funding execution suffices) with reasons for rejecting it; engine stays CHANGE, labelled as a recommendation. Re-check note: Revised short answer, analysis, confidence, engine assessment and recommended position now quote the actual 252.34(d)(1) criterion, state that (d) 'does not in terms bar the stress-test developer from reviewing', label developer/reviewer separation 'Counsel's recommended reading (not settled law)', and state alternative (1) (reviewer outside funding execution suffices) with reasons for rejecting it; open items add confirmation with the Federal Reserve. Re-retrieved: (d)(1) '... independent of' 'management functions that execute funding to evaluate its liquidity risk management.'; tool confirms (d) says nothing on developer separation or self-review; (d)(2)(i) covers stress test processes and assumptions. https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)
- **F-D-02** (Medium; status after re-check: Resolved). Issue: SR 26-2 is described as requiring independence of people, and IC-01 band widening is declared 'a recalibration, not a limit on use', without an alternative reading. SR 26-2 contains no explicit statement that validators must not be developers; its limits-on-use language appears only for use before validation is complete. Required action: Label both as recommended readings of non-binding guidance and state the alternative (Q-067 alternative (a)). Counsel (Corrected): SR 26-2 independence and the IC-01 limit-on-use point are now labelled recommended readings of non-binding guidance; the answer notes SR 26-2 has no explicit developer/validator bar, ties limits on use to pre-validation use, and itself names recalibration for persistent deviations; alternatives (2) and (3) are stated. Re-check note: SR 26-2 positions now labelled recommended readings of non-binding guidance, with alternatives (2) and (3). Re-retrieved SR 26-2 attachment: Sec. V Outcomes Analysis 'model adjustment, recalibration, or redevelopment may be warranted'; Sec. V Ongoing Model Monitoring 'may warrant overlays, adjustment, or redevelopment'; Sec. V Timing 'placing limits on model use' in pre-validation use; Sec. VI 'internal audit would generally not duplicate model risk management activities such as model development or validation'; Sec. I 'does not set forth enforceable standards or prescriptive requirements'; no explicit bar on developers validating. https://www.federalreserve.gov/supervisionreg/srletters/SR2602a1.pdf (Apr. 17, 2026; re-retrieved 2026-12-12)
- **F-D-03** (Low; status after re-check: Resolved). Issue: Quote of 252.34(d)(2)(iii) closes with 'in writing.' though the sentence continues ('... to the extent permitted by applicable law'); meaning unchanged. Required action: Add ellipsis. Counsel (Corrected): Quote of 252.34(d)(2)(iii) now ends with an ellipsis and gives the continuation verbatim. Re-check note: Quote now ends '... in writing ...' with continuation 'for corrective action, to the extent permitted by applicable law.' Re-retrieved (d)(2)(iii): 'Report material liquidity risk-management issues to the board of directors or the risk committee in writing for corrective' action, to the extent permitted by applicable law. https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34 (eCFR up to date as of 10/07/2026, stored copy 2026-10-09, re-retrieved 2026-12-12)

### Q-068: Model risk and governance (materiality Medium)

**Question.** Who must approve the EWS thresholds and the internal targets (LCR 110%, NSFR 105%), and how often: are they "liquidity risk limits" set by senior management under 252.34(c)(5), tolerance-linked levels approved by the board under 252.34(a)(1)(i), or CFP triggers approved by the risk committee under 252.34(b); and is tuning thresholds to just outside the observed BAU range acceptable as interim calibration?

**Why it matters.** Thresholds are ILLUSTRATIVE - UNCALIBRATED and some were tuned to the synthetic BAU distribution (D-103: pre-stress RED days fell from 144 to 8); approval authority determines governance validity.

**Provisions in tension.** 12 CFR 252.34(a)(1)(i), (b), (c)(5), (f)(2)(iii) (spec 04 A.1.2; not in local spec copies); SR 10-6 ¶35 (spec 04 A.2.1). | Spec 04 A.1.2 records 252.34(a)(1)(i): the board "approves the liquidity risk tolerance at least annually"; (c)(5): senior management "sets the liquidity risk limits and reviews compliance with them at least quarterly" (repo wording).

**Current engine treatment.** Thresholds versioned and hashed, labelled ILLUSTRATIVE - UNCALIBRATED, DRAFT; TUNED rules moved to just outside observed BAU (D-99; D-103; ISS-09; spec 04 B.1, B.4.1).

**Alternatives.** Calibrate to the board-approved risk tolerance and stress-test results before any use; annual recalibration (B.3.7 C9).

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: verified approval and frequency text; classification of specific numbers is the firm's choice.

**Short answer.** It depends on what each number is, and the rule assigns approval accordingly. The board approves the liquidity risk tolerance at least annually (252.34(a)(1)(i)); senior management establishes liquidity risk limits under (g) and reviews compliance at least quarterly (252.34(c)(5)); the risk committee approves the CFP, including its early-warning indicators, at least annually (252.34(b), (f)(2)(iii)). Internal targets of LCR 110% and NSFR 105% read as tolerance expressions (board) or limits (senior management); EWS thresholds that are CFP indicators belong in the risk-committee-approved CFP. Tuning to just outside observed BAU is a placeholder, not calibration.

**Recommended position.** Recommendation: classify each threshold in a register as tolerance metric (board, annual), limit (senior management, quarterly compliance review), or CFP early-warning indicator (risk committee via CFP, annual, recalibrated when conditions change); approve the LCR 110% / NSFR 105% targets as part of the board-approved tolerance. Accept BAU-tuned thresholds only as interim, labelled values with a calibration date, tied to the tolerance and stress-test results before reliance.

**Engine assessment detail.** DOCUMENT: versioning and DRAFT labelling are appropriate; record the classification and approval authority for each threshold and target, and a calibration plan (annual, plus event-driven).

**Rule text.** 12 CFR 252.34(a)(1)(i): "Approve the acceptable level of liquidity risk that the bank holding company may assume" ... "at least annually"; (a)(1)(ii): "Receive and review at least semi-annually information provided by senior management". 252.34(b): risk committee "must approve the contingency funding plan described in paragraph (f) of this section at least annually". (c)(5): "Senior management must establish liquidity risk limits as set forth in paragraph (g) of this section" and "review the company's compliance with those limits at least quarterly." (g)(1): limits "consistent with the company's established liquidity risk tolerance". (f)(2)(iii): "The procedures must identify early warning indicators" tailored to the firm's profile.

**Agency reading.** SR 10-6 ¶35 (75 FR 13656): monitoring "by using early-warning indicators and event triggers"; "The institution should tailor these indicators to its specific liquidity risk profile." (paragraph marker verified).

**Reporting treatment.** Not applicable.

**Analysis.** Analysis: thresholds fitted to synthetic BAU so that alerts are rare are calibrated to normal noise, not to risk tolerance; they may miss genuine deterioration and cannot evidence (g)(1) consistency with tolerance. Approval authority follows function, so one approval body for all thresholds is likely mis-mapped.

**Open items.** Board approval of risk tolerance including targets; risk-committee approval of the CFP indicator set; senior-management limit approval; calibration evidence.

Sources: 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); eCFR versioner API, title 12 part 252 versions (252.34, 252.35, 252.156, 252.157 last substantive change 2019-12-31) (tier 2, stored copy 2026-10-23, verified Y)

#### 2LOD audit

**Opinion:** Pass (round 0: Pass) | claims tested 8, passed 8, not re-performed 0

No findings.

### Q-069: Model risk and governance (materiality Low)

**Question.** Several guidance anchors are recorded as UNVERIFIED and are not cited: the SR 10-6 paragraphs on stress testing, the Basel 2008 Principles early-warning indicator list (Principle 11), and whether market-based indicators named in SR 10-6 ¶35 (CDS spreads, equity price, ratings, negative press) are expected to be part of a Category III firm's EWI set. What are the correct citations, and are market indicators required or optional?

**Why it matters.** Documentation and supervisory-expectation completeness; market indicators are manual inputs that show NOT_PROVIDED when absent.

**Provisions in tension.** SR 10-6 / Interagency Policy Statement ¶¶ (spec 04 A.2.1); Basel Principles (spec 04 A.2.3, UNVERIFIED); 12 CFR 252.34(f)(2)(iii). | Spec 04 A.2.1 records SR 10-6 ¶35 examples including "widening debt or credit default swap spreads" and "negative publicity concerning an asset class owned by the institution" (repo quotation).

**Current engine treatment.** SR 10-6 stress-testing paragraphs not cited (D-108; MI-07 UNVERIFIED); Basel list from memory only, not relied on (spec 04 A.2.3); EWI-X1 to X4 from optional manual CSV, NOT_PROVIDED never GREEN (D-98).

**Alternatives.** Market indicators are expected for a Category III firm and need an automated feed.

#### Counsel's suggestion

**Engine assessment:** DOCUMENT | **Confidence:** Medium: paragraph markers 18, 19, 20, 35 and 41 verified; ¶15, ¶26 and ¶42 contents from tool summary; Basel not retrieved.

**Short answer.** Correct SR 10-6 citations (Interagency Policy Statement, 75 FR 13656, Mar. 22, 2010, numbered paragraphs): ¶18 stress testing ("Institutions should conduct stress tests regularly"), ¶19 collateral positions, ¶20 liquidity risk reports, ¶35 contingent liquidity events with early-warning indicators, ¶41-42 internal controls / independent review. ¶35's indicator examples include negative publicity and widening debt or CDS spreads; per the retrieved text, declining equity prices and rating changes appear among stress events, not the indicator list. The indicators are examples to tailor, so market indicators are not mandated for a Category III firm. The institution profile does not state whether the BHC is listed; if it is, counsel's view [UNVERIFIED: no source located] is that market indicators are a natural part of a tailored indicator set. The Basel 2008 Principle 11 list was not retrievable from a permitted domain and should not be cited.

**Recommended position.** Recommendation: cite SR 10-6 by the paragraph numbers above (75 FR 13656); drop the Basel list or cite it only as Tier 7 context after retrieval from bis.org; treat market indicators (EWI-X1 to X4) as optional and recommended where market data exist (counsel's view, not a stated expectation), keep NOT_PROVIDED never GREEN, and record a decision on an automated feed in the CFP indicator set approved by the risk committee.

**Engine assessment detail.** DOCUMENT: record the verified SR 10-6 citations (replace the UNVERIFIED stress-testing anchors), remove reliance on the Basel list, and document the market-indicator decision; NOT_PROVIDED handling AGREE.

**Rule text.** 12 CFR 252.34(f)(2)(iii): "The procedures must identify early warning indicators" tailored to the firm's capital structure, risk profile, complexity, activities and size (excerpt plus tool summary). No rule lists specific market indicators.

**Agency reading.** 75 FR 13656 (govinfo HTML): "18. Institutions should conduct stress tests regularly"; "19. An institution should have the ability to calculate all of its collateral positions"; "20. Liquidity risk reports should provide aggregate information"; "35. Contingent liquidity events can range from high-probability/low-impact events", including monitoring "by using early-warning indicators and event triggers", examples "negative publicity concerning an asset class" and "widening debt or credit default swap spreads", and "The institution should tailor these indicators to its specific liquidity risk profile."; "41. An institution's internal controls consist of procedures, approval processes". SR 10-6 remains listed (revised Aug. 1, 2023, with the 2023 CFP addendum). Basel Principles (Tier 7): not retrieved.

**Reporting treatment.** Not applicable; FR 2052a has no market-indicator fields.

**Analysis.** Analysis: SR 10-6 frames indicators as illustrative and tailored; 252.34(f)(2)(iii) requires indicators but not specific ones. Assumption: the institution profile does not say whether the BHC is publicly traded. If it is, counsel's view [UNVERIFIED: no source located; 75 FR 13656 ¶35 frames indicators as examples to "tailor" and states no expectation for listed issuers (re-checked 2026-12-12)] is that market signals (CDS, equity, ratings) suit a tailored indicator set; a reliable feed is a recommended enhancement, not a legal requirement.

**Open items.** Retrieve the Basel 2008 Principles from bis.org if Tier 7 context is wanted; confirm ¶42 and ¶26 contents by direct reading; decide on an automated market-data feed.

Sources: Interagency Policy Statement on Funding and Liquidity Risk Management, 75 FR 13656 (Mar. 22, 2010), numbered paragraphs (tier 4, published 2010-03-22, verified Y); SR 10-6 letter page (revised Aug. 1, 2023) with links to policy statement and 2023 CFP addendum (tier 4, 2010-03-17, rev. 2023-08-01, verified Y); Addendum to the Interagency Policy Statement: Importance of Contingency Funding Plans (2023) (tier 4, July 2023, verified Y); 12 CFR 252.34 (eCFR; verbatim excerpts, fetch tool limited to 125 characters per quote) (tier 2, eCFR up to date as of 10/07/2026; section last amended 2019-12-31 (eCFR versioner), verified Y); Basel Committee, Principles for Sound Liquidity Risk Management and Supervision (2008): NOT retrieved (bis.org outside permitted official domains) (tier 7, n/a, verified N)

#### 2LOD audit

**Opinion:** Pass with findings (round 0: Pass with findings) | claims tested 9, passed 7, not re-performed 1

- **F-D-07** (Medium; status after re-check: Resolved). Issue: States that market indicators are 'expected in practice for a listed issuer' and their absence 'would likely draw supervisory comment'. No source; the institution profile (fictional Category III BHC) does not state that it is listed. Required action: State the listed-issuer assumption; mark the supervisory expectation as counsel's view (UNVERIFIED) or cite a source. Counsel (Corrected): Removed 'expected in practice for a listed issuer' and 'would likely draw supervisory comment'; the answer states that the profile does not say the BHC is listed and marks the market-indicator view as UNVERIFIED counsel's view. Re-check note: Listed-issuer expectation and supervisory-comment prediction removed; listing status stated as not given in the profile; market-indicator view marked UNVERIFIED counsel's view. Re-retrieved 75 FR 13656 para 35: indicators 'may include, but are not limited to'; 'The institution should tailor these indicators to its specific liquidity risk profile.'; no paragraph refers to publicly traded or listed institutions (para 37 refers to institutions that 'issue public debt'). https://www.govinfo.gov/content/pkg/FR-2010-03-22/html/2010-6137.htm (published 2010-03-22; re-checked 2026-12-12)

## Method and limitations

- Batch A (FR 2052a and wSTWF) auditor limitations: eCFR could not be reached from the shell (proxy 403); eCFR pages were read through a fetch tool that returns summaries plus short verbatim quotes (max ~125 characters), several from stored copies dated 2026-10-07 to 2026-12-11. 12 CFR 252.2 fetch failed. FR Y-15 Schedule G line instructions not retrieved. 84 FR 59032 page markers inferred by tool; long FR documents read only in part. Not re-performed: Q-010-c10 (SR 20-2 Q9 verbatim), Q-010-c11 (84 FR pinpoints), Q-010-c17 (252.2 text), Q-011-c11 (FR Y-15 Schedule G instructions). Part 50 and 329 parallel definitions (Q-001) not retrieved; counsel flagged them. Engine records (decisions.md, specs) were not read, per brief; engine-behaviour statements were not tested. No revision round has yet taken place, so the High finding is open. Round 1: eCFR still blocked from the shell (proxy 403); 252.5, 217.401 and 217.406 re-read through the fetch tool in short verbatim pieces. Re-check scope limited to findings and changed text; unchanged claims not retested.
- Batch B (LCR) auditor limitations: ecfr.gov is not reachable from the shell (proxy 403); eCFR pages were read through WebFetch, which returns summaries with short verbatim phrases (125-character limit), so table values in 217.32(a)(2) and 204.4 Table 1 are recorded as Not re-performed. The 2014 LCR, 2019 tailoring and 2021 NSFR preambles were not retrieved by the auditor; no counsel conclusion depends on them. The FR 2052a App VI formula is glyph-garbled in the text extraction; its structure was legible and the PDF page was not rendered. Claims about the engine (D-nn, SUPP-..., spec sections, repo as-of figures) were taken from the question register and not tested, since the repo is out of audit scope. Line pinpoints were checked against the pdftotext files with a tolerance of a few lines for page headers. The Federal Register search for later part 249 amendments was not exhaustive; none was found. Round 0 had no counsel revision. Re-check (round 1): limited to the findings and counsel's changed fields; unchanged answers were not retested. eCFR 217.32 and 252.5 again read via WebFetch (short verbatim phrases). The App VI formula page was rendered in this round, closing the round-0 rendering limitation for Q-032.
- Batch C (NSFR) auditor limitations: Audit performed by a separate agent on 2026-12-12 with no access to counsel's research. Revision rounds: 0 (findings Open pending counsel's revision). 2021 NSFR preamble (86 FR 9120) could not be read in full: federalregister.gov fetch truncated before section VII, so agency readings were not re-performed and no finding rests on the preamble. FDIC staff memorandum (2020-10-20), 12 U.S.C. 1813(l) and 12 CFR 217.20(d) not retrieved; the draft flags each as unverified and does not rely on it. Federal Register API query for documents affecting 12 CFR 249 since 2021-03-01 returned zero; eCFR page confirms up to date as of 12/09/2026 (Title 12 last amended 12/04/2026). App VIII formulas are garbled in pdftotext and were checked on rendered PDF pages 195-196. Engine outputs (RSF 193.5bn, derivatives RSF 2,355mn) were taken from the question register and re-performed arithmetically only. Repo files were not read, per the brief; statements about spec 03 and decisions.md are out of scope. Re-check (round 1, 2026-12-12): limited to the findings and counsel's changed fields; unchanged claims were not re-tested and keep their round-0 results. No web retrieval was needed for the re-check; currency of part 249 relies on the round-0 checks.
- Batch D (Reg YY and governance) auditor limitations: eCFR (ecfr.gov), govinfo.gov and federalreserve.gov were blocked for direct download (proxy 403); all web evidence came through WebFetch, which returns verbatim excerpts of at most 125 characters plus summaries. Quotations from 12 CFR 252.34, 252.35 and 252.157 were checked against those excerpts; longer passages were checked piecewise. SR 26-2 attachment, 2023 CFP addendum, SR 23-4, SR 10-6 page and the Bowman speech were checked by phrase-presence and section questions, not full verbatim text. eCFR copies of 252.34 and 252.35 are stored copies up to date as of 10/07/2026 and 10/19/2026; currency to 2026-12-12 was closed by the eCFR versioner (stored 2026-10-23) and a Federal Register search of documents affecting 12 CFR part 252 published since 2026-10-01 (two capital / stress-test rules only, none on liquidity). 252.157 was retrieved as of 12/09/2026. Not re-performed: EPS final rule preamble 79 FR 17240 liquidity-buffer discussion (fetch truncated at FR p. 17254), NSFR and LCR final-rule preambles, Basel 2008 Principles (bis.org outside permitted evidence), SR 10-6 para 26 detailed content, and repo-data facts (2026-12-08 LCR, notifications). Counsel's research was not consulted. No revision round has yet been performed; the opinion is pre-revision. Re-check (2026-12-12): see recheck_summary.limitations.

*This is informational regulatory analysis, not legal advice. Confirm with qualified counsel and the primary federal regulator before relying on it.*
