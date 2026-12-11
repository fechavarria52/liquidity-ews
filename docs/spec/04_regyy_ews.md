# 04 — Regulation YY basis and early-warning layer design

Part of the design spec for the AI-assisted treasury liquidity early-warning and governance control system.

Document status: draft for owner review. Research cut-off is 2026-12-11.

How to read this document:
- **Part A (Research)** records what the primary sources say. Each item gives its citation, URL and the source's "current as of" date. The quoted wording comes from text-extraction tools: short quotes are verbatim, and everything else is a close paraphrase. Before any external use, check exact wording against the official PDF or eCFR text.
- **Part B (Design)** contains the system designers' recommendations, labelled **DESIGN CHOICE**. They are not regulatory requirements. Every threshold is **illustrative**: the firm must calibrate it and the appropriate governance body must approve it before use.
- Anything not checked against a primary source is marked **UNVERIFIED**.

Local reference copies already in `spec/`:
- `fr2052a.txt`: FR 2052a instructions. The OMB approval on its cover expires 2028-02-29. The file was extracted from `FR_2052a as of 2025_02_26.pdf`.
- `part249.txt`: 12 CFR part 249, up to date as of 2026-12-09.

---

## Part A — Research

### A.1 Regulation YY liquidity risk management (12 CFR part 252)

#### A.1.0 Sources and currency

| Section | URL | eCFR "up to date as of" |
|---|---|---|
| 252.34 Liquidity risk-management requirements (BHCs, subpart D) | https://www.ecfr.gov/current/title-12/part-252/section-252.34 (same text as https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D/section-252.34) | 12/09/2026 (re-checked 2026-12-11). Source line: "Reg. YY, 79 FR 17317, Mar. 27, 2014, as amended at 84 FR 59103, Nov. 1, 2019". Timeline: 11/01/2019, 12/31/2019 only. |
| 252.35 Liquidity stress testing and buffer (BHCs) | https://www.ecfr.gov/current/title-12/part-252/section-252.35 (same text as the subpart-D URL form) | 12/09/2026 (re-checked 2026-12-11). Source line: "Reg. YY, 79 FR 17317, Mar. 27, 2014, as amended at 84 FR 59105, Nov. 1, 2019". Timeline: 11/01/2019, 12/31/2019 only. |
| 252.156 Liquidity risk management (FBOs with combined U.S. assets of $100bn or more, including the U.S. IHC, subpart N) | https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-N/section-252.156 | 12/09/2026 (re-checked 2026-12-11). Section source 79 FR 17326 (Mar. 27, 2014), amended 84 FR 59116 (Nov. 1, 2019). Timeline: 11/01/2019, 12/31/2019 only. |
| 252.157 Liquidity stress testing and buffer (FBOs / IHC) | https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-N/section-252.157 | 12/09/2026 (re-checked 2026-12-11). Title 12 was last amended 12/04/2026. Section source 79 FR 17326 (Mar. 27, 2014), amended 84 FR 59118 (Nov. 1, 2019). Timeline: 11/01/2019, 12/31/2019 only. |
| 252.5 Categorization of banking organizations | https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-A/section-252.5 | 10/23/2026 (not re-checked on 2026-12-11; outside the scope of this re-check) |

Notes on access and currency:
- Direct download from the eCFR API (`/api/versioner/...`) and federalregister.gov was blocked: the network proxy refused both on 2026-12-11. The text was therefore read from the eCFR HTML renderer pages listed above, using the web-fetch tool.
- **Re-check of 2026-12-11.** The subpart-D URLs for 252.34 and 252.35 still returned the fetch tool's stored October 2026 copies (dated 10/07/2026 and 10/19/2026). The equivalent short URLs (`/current/title-12/part-252/section-252.xx`) returned the live text, up to date as of 12/09/2026, with Title 12 last amended 12/04/2026.
- **No change found** in any paragraph cited in Part A for 252.34, 252.35, 252.156 or 252.157:
  - Each section's eCFR timeline lists only the 11/01/2019 and 12/31/2019 entries (the 2019 tailoring rule). No 2026 amendment touches these sections.
  - A paragraph-by-paragraph check found every paragraph cited below present, with the same numbering and substance. Checked: 252.34(a)–(h); 252.35(a)(1)–(7), (b)(1)–(3)(v); 252.156(a)–(g); 252.157(a)(1)–(7), (b), (c)(2)–(7).
- **Citation refinements** (numbering clarified, nothing moved):
  - 252.156 collateral frequency is at (g)(1)(i)(A) (weekly, non-Category IV) and (g)(1)(i)(B) (monthly, Category IV). Legal-entity monitoring is (g)(2) and intraday is (g)(3).
  - 252.35 lines-of-credit exclusion is (a)(5)(iii). 252.157's equivalent is also (a)(5)(iii).
  - 252.157 IHC internal need is defined in (c)(2)(iv).
  - 252.34(c)(6) also has a (iii): senior management periodically reviews the independent review under (d). This was missing from the summary below and has been added.
- eCFR is an authoritative but unofficial edition. Wording quoted in Part A was checked for substance, not character by character.

#### A.1.1 Tailoring categories (12 CFR 252.5)

- **Category I.** Under 252.5(b), these are U.S. global systemically important BHCs, as identified under 12 CFR 217.402.
- **Category II** (252.5(c)(1)) has two routes:
  - $700bn or more in average total consolidated assets (for an FBO, combined U.S. assets); or
  - $75bn or more in average cross-jurisdictional activity together with at least $100bn in assets.
- **Category III** (252.5(d)(1)) has two routes:
  - $250bn or more in assets; or
  - at least $100bn in assets plus at least one of the following, each at $75bn or more: average nonbank assets, average weighted short-term wholesale funding (wSTWF), or average off-balance-sheet exposure.
- **Category IV** (252.5(e)(1)) covers any other firm with $100bn or more in assets.
- **Timing.** Under 252.5(a), the category is determined at least quarterly. Leaving a category generally requires being below the threshold for each of the four most recent calendar quarters (252.5(c)(2), (d)(2) and (e)(2)).
- Section 252.5 itself does not define cross-jurisdictional activity, nonbank assets, wSTWF or off-balance-sheet exposure. **UNVERIFIED:** these are believed to be defined by reference to FR Y-15 reporting.

Related applicability under 12 CFR part 249 (local copy `part249.txt`, up to date as of 12/09/2026):
- LCR and NSFR apply to:
  - GSIBs;
  - Category II and Category III firms;
  - Category IV firms with $50bn or more in average wSTWF.

  (§249.1(b)(1)(i)(A)–(E).)
- **A Category IV firm with less than $50bn in wSTWF has no LCR or NSFR requirement**, but it remains subject to Reg YY 252.34 and 252.35.
- A Category IV firm calculates its LCR on the last business day of each month (§249.10(a)).
- **Shortfall notifications:**
  - **LCR.** Notify the Board on any business day the LCR is below 1.0 (§249.40(a)). For daily calculators, an LCR below 1.0 for three consecutive business days requires a remediation plan, with weekly progress reports (§249.40(b)(2) and (b)(3)(iv)).
  - **NSFR.** Notify within 10 business days of an event that has caused, or would cause, the NSFR to fall below 1.0. A plan is due within 10 business days (§249.110(a) and (b)).
- **Maturity mismatch add-on** (§249.30(b)). This is the largest net cumulative maturity outflow over days 1–30, minus the day-30 net cumulative outflow, with each term floored at zero. It is directly relevant to the peak-day gap indicator (EWI-21).

#### A.1.2 12 CFR 252.34 — requirements relevant to the early-warning layer (BHCs)

**Board of directors.**
- (a)(1)(i): approves the liquidity risk tolerance at least annually.
- (a)(1)(ii): receives and reviews information from senior management at least semi-annually, to confirm the firm is operating within that tolerance.
- (a)(2): approves, and periodically reviews, the liquidity risk strategies, policies and procedures.

**Risk committee.**
- (b): approves the contingency funding plan (CFP) at least annually, and approves any material revisions before they take effect.

**Senior management.**
- (c)(1)(i)–(iii):
  - establishes and implements the liquidity strategies, policies and procedures;
  - oversees the liquidity risk measurement and reporting systems;
  - determines at least quarterly (or more often if conditions warrant) whether the firm complies with 252.34 and 252.35.
- (c)(2): reports to the board or risk committee on the liquidity risk profile and tolerance at least quarterly.
- (c)(3): approves new products and business lines before launch, and reviews significant ones at least annually.
- (c)(4): reviews the cash-flow projections at least quarterly.
- (c)(5): sets the liquidity risk limits and reviews compliance with them at least quarterly.
- (c)(6) covers stress testing. Senior management:
  - approves the stress testing practices, methodologies and assumptions at least quarterly, and whenever they are materially revised;
  - reviews the results quarterly;
  - periodically reviews the independent review under (d) ((c)(6)(iii));
  - approves the size and composition of the liquidity buffer at least quarterly ((c)(6)(iv)).

**Independent review.**
- (d)(1): the review function must be independent of the management functions that execute funding.
- (d)(2)(i): it reviews the adequacy and effectiveness of liquidity risk management at least annually.
- (d)(2)(ii): it assesses compliance with laws, regulations and sound business practices.
- (d)(2)(iii): it reports material issues **in writing** to the board or risk committee.

**Cash-flow projections.**
- (e)(1): produce "comprehensive cash-flow projections" covering assets, liabilities and off-balance-sheet exposures over short-term and long-term horizons. **Short-term projections are updated daily. Longer-term projections are updated at least monthly.**
- (e)(2): the projection methodology must:
  - (i) include contractual maturities, intercompany transactions, new business, funding renewals, customer options and other potential events;
  - (ii) rest on "reasonable assumptions" about the behaviour of assets, liabilities and off-balance-sheet exposures;
  - (iii) identify and quantify discrete and cumulative cash-flow mismatches across time periods;
  - (iv) be sufficiently detailed, with analysis by business line, currency or legal entity "as appropriate".
- (e)(3): the methodology and its assumptions must be documented and submitted to the risk committee.

**Contingency funding plan.**
- (f)(1): the CFP must be commensurate with the firm's profile and risk tolerance. It is updated at least annually and whenever conditions warrant.
- (f)(2)(i), quantitative assessment. The CFP must:
  - (A) identify the stress events;
  - (B) assess the level and nature of their impact;
  - (C) identify the circumstances that trigger the action plan, which **must include failure to meet any minimum liquidity requirement imposed by the Board**;
  - (D) and (E) assess available and alternative funding sources;
  - (F) incorporate the results of the 252.35 stress tests.
- (f)(2)(ii), event management process. The CFP must include:
  - (A) an action plan;
  - (B) a liquidity stress event management team;
  - (C) the process, responsibilities and **triggers for invoking the CFP**, the decision-making process, and how contingency measures are executed;
  - (D) internal and external reporting and communication, including to the board, supervisors and counterparties.
- (f)(2)(iii), monitoring. The CFP must include procedures for monitoring emerging stress events, and must identify **"early warning indicators"** tailored to the firm's profile. **The rule does not name any specific indicators.**
- (f)(2)(iv), testing. The firm must periodically test:
  - the CFP components;
  - operational elements, including simulations;
  - access to alternative funding.

**Liquidity risk limits.**
- (g)(1): all covered BHCs set limits consistent with their tolerance.
- (g)(2) applies **only to GSIBs and Category II and III firms**. They must set limits on:
  - (i) **concentrations** in funding sources by instrument type, single counterparty, counterparty type, secured versus unsecured funding, and other forms of liquidity risk;
  - (ii) **the amount of liabilities maturing within various time horizons**;
  - (iii) **off-balance-sheet and other exposures** that could create funding needs under stress.

**Collateral, legal entity and intraday monitoring.**
- (h)(1), collateral:
  - (i) calculate collateral positions **weekly**, or **monthly for Category IV** firms (or as the Board directs), covering pledged assets against the security required and unencumbered assets available to pledge;
  - (ii) monitor unencumbered assets by legal entity, jurisdiction and currency;
  - (iii) monitor shifts in funding patterns, for example between intraday, overnight and term pledging;
  - (iv) track the operational and timing requirements for accessing collateral at its physical location.
- (h)(2), legal entities, currencies and business lines: monitor and control liquidity within and across significant entities, currencies and business lines. This includes taking account of legal and regulatory limits on transfers between entities.
- (h)(3), intraday: procedures must fit the firm's profile. For **GSIBs and Category II and III firms** they must address:
  - (i) daily gross inflows and outflows;
  - (ii) managing and transferring collateral for intraday credit;
  - (iii) identifying and prioritising time-specific obligations;
  - (iv) managing credit issued to customers;
  - (v) collateral and liquidity needed for payment systems.

#### A.1.3 12 CFR 252.35 — stress testing and buffer (BHCs)

- **(a)(1).** Stress tests assess the potential impact of the scenarios on cash flows, liquidity position, profitability and solvency.
- **(a)(2) Frequency.** At least **monthly**, or at least **quarterly for Category IV** firms (or as the Board directs).
- **(a)(3) Scenarios.** At least three are required:
  - (i)(A) adverse market conditions;
  - (i)(B) an idiosyncratic stress event;
  - (i)(C) combined market and idiosyncratic stress;
  - (ii) additional scenarios as appropriate.
- **(a)(4) Planning horizons.** **Overnight, 30-day, 90-day and 1-year**, plus any other relevant horizons. The 30-day results size the buffer.
- **(a)(5) Cash-flow sources.**
  - Asset values are discounted for credit risk and volatility.
  - Sources must be diversified.
  - **Lines of credit do not count as a cash-flow source for horizons of 30 days or less.**
- **(a)(6) Tailoring.** The tests reflect the firm's structure, risk, complexity, activities and size.
- **(a)(7) Governance.** Requires:
  - (i) policies and procedures for stress testing;
  - (ii) controls and oversight that ensure conservative assumptions, with approval by the chief risk officer and independent review under 252.34(d);
  - (iii) **management information systems and data processes** that collect and aggregate data reliably.
- **(b) Buffer.**
  - (b)(1) and (b)(2): the buffer must cover the 30-day net stressed cash-flow need under each scenario.
  - (b)(3): it must consist of highly liquid assets that are unencumbered. Qualifying assets are cash, HQLA under 12 CFR 249.20, or other assets the Board accepts.
  - Assets are haircut, held under the control of the liquidity function, shown to be monetisable, and diversified (cash and U.S. government, agency and GSE securities are exempt from the diversification requirement).

#### A.1.4 FBO / IHC equivalents (12 CFR 252.156 and 252.157)

**12 CFR 252.156** applies to FBOs with combined U.S. assets of $100bn or more. It mirrors 252.34 but is framed around the **U.S. risk committee**, the **U.S. chief risk officer** and **"combined U.S. operations"**:
- (a): the U.S. risk committee approves the tolerance (with the concurrence of the board) and the CFP at least annually, and reviews reports at least semi-annually.
- (b)(1)–(6): the U.S. CRO reviews strategies, products, cash-flow projections and limits, and the stress tests and buffer, at least quarterly. The U.S. CRO reports at least semi-annually to the U.S. and enterprise-wide risk committees.
- (c): independent review at least annually.
- (d): cash-flow projections for the combined U.S. operations. Short-term projections are updated daily and longer-term projections at least monthly. The required content mirrors 252.34(e).
- (e): CFP. Paragraph (e)(2)(iii) requires **early warning indicators** tailored to the U.S. operations' profile.
- (f)(2): the specific limits on concentrations, maturing liabilities and off-balance-sheet exposures apply to **non-Category IV** FBOs.
- (g): collateral positions are calculated weekly ((g)(1)(i)(A)), or **monthly for Category IV** ((g)(1)(i)(B)). Legal-entity monitoring is (g)(2) and intraday is (g)(3). Several of the intraday requirements apply only to non-Category IV firms.

**12 CFR 252.157** covers stress testing and buffers for FBOs:
- **(a)(1).** Separate stress tests for:
  - the combined U.S. operations;
  - the U.S. branch and agency network;
  - the U.S. IHC.
- **(a)(2).** Monthly, or quarterly for Category IV.
- **(a)(3) and (a)(4).** The same scenarios and horizons as for BHCs: overnight, 30 days, 90 days and 1 year.
- **(a)(5)(iii).** Lines of credit are excluded as a source for horizons of 30 days or less.
- **(a)(7).** Governance and MIS, with approval by the U.S. CRO.
- **(b).** Home-country stress test results are provided to the Board.
- **(c)(2) IHC buffer.**
  - It covers the 30-day net stressed cash-flow need, defined as **external need plus internal need**.
  - The internal need is the greater of zero and the largest cumulative daily net intragroup outflow over the 30 days ((c)(2)(iv)).
- **(c)(3) Branch and agency buffer.** It covers the **first 14 days** of the 30-day horizon.
- **(c)(4).** Both buffers must be held in U.S. accounts, and each must be held apart from the other entity.
- **(c)(7).** The highly liquid asset criteria match those for BHCs.

#### A.1.5 Tailoring summary for the engine configuration

| Requirement | Cat I / II | Cat III | Cat IV |
|---|---|---|---|
| Short-term cash-flow projections updated daily (252.34(e)(1) / 252.156(d)) | Yes | Yes | Yes |
| Stress tests (252.35(a)(2) / 252.157(a)(2)) | Monthly | Monthly | Quarterly |
| Collateral position calculation (252.34(h)(1)(i) / 252.156(g)(1)(i)) | Weekly | Weekly | Monthly |
| Specific limits on concentration, maturing liabilities and OBS (252.34(g)(2) / 252.156(f)(2)) | Required | Required | Not specifically required; general limits under (g)(1) apply |
| Enumerated intraday elements (252.34(h)(3)(i)–(v)) | Required | Required | Not enumerated; procedures must fit the firm's profile |
| LCR / NSFR (part 249) | Daily | Daily | Monthly if wSTWF is $50bn or more; not applicable if below $50bn |
| FR 2052a frequency (instructions, "Frequency and Timing of Data Submission") | Daily, T+2 | Daily T+2 if wSTWF is $75bn or more; otherwise monthly T+2 | Monthly, T+10 |
| FR 2052a maturity buckets (Appendix IV-b) | Full set | Reduced beyond 1 year | Reduced beyond 1 year if wSTWF > $50bn; further collapsed if wSTWF < $50bn |

The FR 2052a frequency row was read from the current instructions PDF and from the local copy `fr2052a.txt`.

### A.2 Supervisory guidance on early warning indicators

#### A.2.1 SR 10-6 / Interagency Policy Statement on Funding and Liquidity Risk Management (March 2010)

Sources:
- SR 10-6: https://www.federalreserve.gov/boarddocs/srletters/2010/sr1006.htm
- Federal Register text, 75 FR 13656 (Mar. 22, 2010): https://www.federalregister.gov/documents/2010/03/22/2010-6137/interagency-policy-statement-on-funding-and-liquidity-risk-management
- The Federal Register text was read on 2026-10-09 (cached copy). Paragraph numbers below follow the policy statement, which runs from ¶1 to ¶42.

| ¶ | Point relevant to the design |
|---|---|
| 12 | Policies should set quantitative targets and qualitative guidelines covering: "Cash flow projections that include discrete and cumulative cash flow mismatches or gaps"; "Target amounts of unencumbered liquid asset reserves"; liquid asset coverage ratios and unstable-liability measures; asset and funding concentrations (single providers, market segments, brokered deposits, maturities, currencies, geographies); and contingent liabilities such as unfunded commitments. |
| 13 | Reporting goes to senior management at least monthly and to the board at least quarterly. |
| 15 | Time buckets "may be daily for very short timeframes out to weekly, monthly, and quarterly". Behavioural assumptions, for example for retail and brokered deposits, should be reasonable, documented and periodically approved. |
| 17 | Vulnerabilities are assessed intraday, day-to-day, weekly, monthly, up to one year and beyond one year. |
| 19 | Collateral positions are calculated "in a timely manner" and monitored by legal entity, jurisdiction and currency. |
| 20 | Reports include cash-flow gaps, concentrations, key assumptions, **early-warning indicators**, funding availability and collateral usage. |
| 21–23 | Liquidity is monitored across currencies, legal entities and business lines. |
| 24 | Firms should "actively manage their intraday liquidity positions". |
| 25–28 | Funding should be diversified, with limits by counterparty, secured versus unsecured funding, instrument, securitisation vehicle and geographic market. |
| 35 | Management "should monitor for potential liquidity stress events by using early-warning indicators and event triggers". The CFP should "delineate the various levels of stress severity" and "identify the different stages for each type of event". Communication and reporting should become more frequent and detailed as stress intensifies. |
| 36–38 | Communication with stakeholders; contractual event triggers, including in brokered-deposit and derivatives documents; margin and collateral calls on secured funding. |
| 39–40 | CFP testing, including operational simulations. |
| 41–42 | Internal controls: "procedures, approval processes, reconciliations, reviews". An "independent party regularly reviews and evaluates" the liquidity risk process. |

**Indicator examples named in the policy statement:**
- In ¶35, the examples of early-warning indicators:
  - "negative publicity concerning an asset class owned by the institution";
  - "increased potential for deterioration in the institution's financial condition";
  - "widening debt or credit default swap spreads";
  - "increased concerns over the funding of off-balance-sheet items".
- In ¶35, the stress events to identify: "changes in agency credit ratings", "declining financial institution equity prices", "negative press coverage", "operating losses".
- Elsewhere:
  - ¶32: "Customers unexpectedly exercising options to withdraw deposits";
  - ¶38: "higher margin or collateral requirements".

#### A.2.2 2023 Addendum: Importance of Contingency Funding Plans (July 28, 2023)

Sources:
- Federal Reserve press release, 2023-07-28: https://www.federalreserve.gov/newsevents/pressreleases/bcreg20230728a.htm
- Addendum PDF: https://www.federalreserve.gov/newsevents/pressreleases/files/bcreg20230728a1.pdf (read on 2026-11-19, cached copy)
- OCC Bulletin 2023-25: https://www.occ.gov/news-issuances/bulletins/2023/bulletin-2023-25.html
- FDIC FIL-39-2023: https://www.fdic.gov/news/financial-institution-letters/2023/fil23039.html

Points relevant to the design:
- Firms should maintain "actionable contingency funding plans that consider a range of possible stress scenarios".
- The addendum notes that 2023 deposit outflows were "unprecedented" in "level and speed", and that depositor behaviour can change "sometimes without warning".
- Firms should "regularly test any contingency borrowing lines", and should know the counterparties, contacts and collateral needed for contingency funding, including the operational challenges of moving collateral.
- Contingency lines may become unavailable under stress, so firms should keep "a range of contingency funding sources".
- Plans should be reviewed more often when conditions or strategy change. A firm that shifts toward "less stable funding" should consider whether it needs more contingency capacity.
- **Discount window.** A firm that includes the discount window in its CFP should maintain operational readiness and know the pledging process for each collateral type. The addendum notes that "pre-pledging collateral can be useful". Firms should also conduct small test transactions periodically.
- **The extracted text did not mention uninsured-deposit concentration explicitly.**

Related: on 2025-07-28 the OCC published a Paperwork Reduction Act notice that revised the recordkeeping burden for the policy statement to reflect the 2023 Addendum (90 FR 35579, https://www.federalregister.gov/documents/2025/07/28/2025-14133/). **It made no change to the guidance itself.**

#### A.2.3 Basel "Principles for Sound Liquidity Risk Management and Supervision" (Sept 2008)

- SR 10-6 ¶1 and footnote 9 cite the Basel Principles. The policy statement says it is harmonised with them "where appropriate" (verified in the Federal Register text above).
- **UNVERIFIED:** the Basel early-warning indicator list itself (Principle 11 and its supporting paragraph). The source, bis.org, is outside the permitted official-source list and was not fetched.
- From memory only, and **not to be relied on**, the list is understood to include:
  - rapid asset growth funded by volatile liabilities;
  - growing concentrations;
  - currency mismatches;
  - falling weighted-average maturity of liabilities;
  - repeated breaches of limits;
  - negative publicity;
  - deterioration in asset quality or earnings;
  - credit rating downgrades;
  - falling stock price or rising debt costs;
  - widening CDS and wholesale funding spreads;
  - rising retail funding costs;
  - counterparties demanding collateral or refusing to roll term funding;
  - deposit outflows;
  - prepayment requests;
  - difficulty accessing long-term funding;
  - difficulty placing short-term liabilities.
- **The owner must verify this list against the BIS text before citing it.**

### A.3 FR 2052a: current version and pending changes

Sources (read on 2026-12-11):
- Reporting forms page: https://www.federalreserve.gov/apps/reportingforms/Report/Index/FR_2052a
- Current form and instructions PDF: https://www.federalreserve.gov/apps/reportingforms/Download/DownloadAttachment?guid=ec24a96e-e47b-490c-b4b0-cf88e22a9ee2

Findings:
1. The page shows **"Last Update: February 26, 2025"**. The "Current" form, with instructions included, carries **no separate version date**. Its cover gives OMB No. 7100-0361 with **approval expiring February 29, 2028**, and the instructions run to 106 pages.
   - The dated historical versions are March 2023, April 2022, June 2020, May 2020, March 2019, December 2016, December 2015 and September 2014.
   - **Conclusion: there is no newer version than the one associated with 2025-02-26.** The 2025-02-26 date reflects the page update and the reprint with the new OMB expiry, which followed the extension described in item 2.
   - **Inference:** the substantive content appears to be the March 2023 revision. This was not confirmed by a line-by-line comparison.
2. **2025 extension.** The Board approved a **three-year extension of FR 2052a without revision**:
   - published 2025-02-07 at 90 FR 9159: https://www.federalregister.gov/documents/2025/02/07/2025-02359/;
   - the proposal was published 2024-10-02 at 89 FR 80240, and **no comments were received**.
3. **No pending proposals.** No proposed revision to FR 2052a was found on the forms page ("Proposed revisions": none listed) or in a Federal Register search covering 2025–2026.
   - Search coverage is not exhaustive. Re-check the forms page and the Federal Register before build sign-off.
   - The last substantive revision cycle was 2021: 86 FR 16365 (Mar. 29, 2021) and the final notice of Dec. 1, 2021, aligned with NSFR.
4. **Structure the engine depends on**, confirmed in `fr2052a.txt`:
   - Tables: I.A, I.U, I.S, I.O, O.W, O.S, O.D, O.O, S.DC, S.L, S.B, S.I, S.FX.
   - Key fields: [Maturity Bucket] (Open, Day 1–Day 60, then weekly, monthly and yearly buckets to Perpetual, per Appendix IV-a); [Counterparty]; [Collateral Class] (for example A-0-Q cash, A-1-Q Treasuries); [Insured] (FDIC / Other / Uninsured, O.D only); [Trigger] (O.D only); [Encumbrance Type]; [Collateral Level] (S.DC); [Internal Counterparty]; [Business Line]; [Forward Start Bucket].
   - S.L.6 is the LCR and S.L.10 is the NSFR, as reported.
   - **There is no named single-counterparty identifier in FR 2052a.** Single-name concentration therefore needs an extra internal field (see Part B).

### A.4 Model risk, AI explanations and end-user computing

#### A.4.1 SR 11-7 superseded by SR 26-2 (April 17, 2026)

Sources:
- SR 26-2: https://www.federalreserve.gov/supervisionreg/srletters/SR2602.htm (read on 2026-12-10)
- Attachment: https://www.federalreserve.gov/supervisionreg/srletters/SR2602a1.pdf (read on 2026-12-11)
- FDIC FIL-15-2026: https://www.fdic.gov/news/financial-institution-letters/2026/agencies-revise-interagency-model-risk-management-guidance

Points:
- SR 26-2 is interagency guidance from the Board, the OCC and the FDIC. It **"supersedes and replaces SR letter 11-7"**, and also SR 21-8.
- It is "expected to be most relevant to banking organizations with over $30 billion in total assets". FIL-15-2026 adds that it **sets no enforceable standards**.
- **Model definition** (Sec. II): "a complex quantitative method, system, or approach that applies statistical, economic, or financial theories". **Excluded** from the definition:
  - "simple arithmetic calculations, such as those found within spreadsheets";
  - "deterministic rule-based processes and software" with no underlying statistical, economic or financial theory.
- **Generative and agentic AI are out of scope** (footnote 3: "novel and rapidly evolving"). The guidance applies to "traditional statistical and quantitative models and non-generative, non-agentic AI models".
  - In a speech on 2026-05-01, Vice Chair for Supervision Bowman said supervisors "expect other risk-management and governance practices to support adoption of generative and agentic AI". That is a speech, not guidance: https://www.federalreserve.gov/newsevents/speech/bowman20260501a.htm
- Other principles (Secs. IV–VII):
  - Validation covers conceptual soundness, outcomes analysis including "back-testing", and ongoing monitoring.
  - Model limitations should be communicated and complemented with other analysis.
  - Where a model is used before validation is complete, "placing limits on model use or more closely monitoring its performance".
  - Documentation and a model inventory.
  - Well-defined accountability, and separation of development from validation.
  - Internal audit evaluates the framework.
  - Vendor models remain in scope.

#### A.4.2 What the sources imply for this system

These are interpretations, not legal conclusions.
- The **deterministic ratio engine** (the 2052a build and the LCR/NSFR rule arithmetic) is arguably "deterministic rule-based" and so outside the model definition. It still needs the controls of 252.35(a)(7)(iii) and SR 10-6 ¶41–42: reconciliation, change control and independent review.
- The **statistical forecast** (the deposit baseline and behavioural overlays) is a model within SR 26-2. It needs an inventory entry, documentation, validation and backtesting.
- The **LLM explanation drafter** falls outside SR 26-2 because it is generative AI. Supervisors nonetheless expect governance, and the CFP monitoring and reporting function it supports is required by 252.34(f)(2)(iii).
  - Treat the LLM as a controlled tool: it has no authority over any number or status, and a human approves every output.
- **No current official end-user computing (EUC) or spreadsheet guidance was found** on the permitted sites in this search. **UNVERIFIED** whether any exists, for example in an examination manual.
  - The design therefore treats the Excel workbook as a generated, read-only report output (see B.3.6). It is not a calculation system of record.

---

## Part B — Design (DESIGN CHOICES: not regulation)

### B.1 Indicator catalogue

The full catalogue, 25 indicators, is in `indicators.csv`.

Conventions:
- **DESIGN CHOICE.** Indicators are computed from the engine's normalised 2052a tables for each as-of date `t`, plus the stored snapshot history.
- `Σ T[filter]` means the sum of the `Market Value` field (or `Maturity Amount`, where that is the relevant field) over table T with the filter applied.
- Buckets: `B(≤k)` is the set of buckets Open, Day 1 … Day k.
- `Δ1d`, `Δ5d` and `Δ20d` are changes against the snapshots at t−1, t−5 and t−20 business days.
- `z` is a robust z-score against a rolling 60-business-day window of the same metric: (x − median) / (1.4826 · MAD).
- Each indicator receives the **worst status** of its rules, evaluated in the order red, amber, green. Rules combine **level** and **trend** tests.
- **All thresholds are illustrative placeholders.** The firm must calibrate them, for example against its risk tolerance, its stress test results and the historical distribution, and the body named in the limit framework must approve them. Under 252.34(c)(5), senior management sets the limits. The ALCO or risk committee approves the tolerance-linked levels.
- Firm-category switches:
  - For a Category IV firm with wSTWF below $50bn, EWI-01 to EWI-04 run as **internal, non-regulatory** metrics, labelled "LCR-equivalent".
  - The specific concentration, maturity and OBS limit indicators (EWI-14 to EWI-17 and EWI-24) are **mandatory as limits** for Category I–III firms (252.34(g)(2)). For Category IV firms they are monitoring metrics.
- **Market-based indicators are out of scope for 2052a but recommended as manual or optional feeds:** CDS and debt spreads, equity price, rating outlook, negative press. These are the ones named in SR 10-6 ¶35. The catalogue reserves EWI-X1 to EWI-X4 for them in a later phase. They are not included in the CSV.

Summary of the catalogue:

| ID | Name | Category |
|---|---|---|
| EWI-01 | LCR level | Regulatory ratio |
| EWI-02 | LCR change (1-day and 5-day) | Regulatory ratio, trend |
| EWI-03 | NSFR level | Regulatory ratio |
| EWI-04 | NSFR change (20-day) | Regulatory ratio, trend |
| EWI-05 | HQLA surplus over net outflows | Liquidity buffer |
| EWI-06 | HQLA composition and Level 2 cap usage | Liquidity buffer |
| EWI-07 | Unencumbered liquid assets vs the internal buffer target | Liquidity buffer / collateral |
| EWI-08 | Encumbrance ratio | Collateral |
| EWI-09 | Retail and small business deposit run-off | Deposits |
| EWI-10 | Uninsured deposit share and run-off | Deposits |
| EWI-11 | Wholesale operational and non-operational deposit run-off | Deposits |
| EWI-12 | Brokered, sweep and third-party deposit change | Deposits |
| EWI-13 | Trigger-bearing deposits | Deposits / contingent |
| EWI-14 | wSTWF proxy | Wholesale funding |
| EWI-15 | Funding concentration by counterparty type (HHI) and top single name | Concentration |
| EWI-16 | Wholesale liabilities maturing within 30 days | Maturity concentration |
| EWI-17 | Weighted-average maturity of unsecured wholesale funding | Maturity concentration |
| EWI-18 | Secured funding against non-HQLA collateral | Wholesale funding |
| EWI-19 | Cumulative contractual net cash-flow gap by bucket (O/N, 7d, 30d, 90d) | Cash-flow gap |
| EWI-20 | Stressed survival horizon | Cash-flow gap |
| EWI-21 | Peak-day 30-day cumulative outflow (maturity mismatch add-on proxy) | Cash-flow gap |
| EWI-22 | FX mismatch by significant currency | Currency |
| EWI-23 | Derivatives collateral calls and contingent collateral | Derivatives / collateral |
| EWI-24 | Off-balance-sheet commitment drawdown | Contingent |
| EWI-25 | Intraday proxy and trapped legal-entity liquidity | Intraday / legal entity |

Data extension (**DESIGN CHOICE**):
- The synthetic position data carries an internal `counterparty_id` (anonymised). It is used only for EWI-15's top-single-name metric, which supports 252.34(g)(2)(i).
- `counterparty_id` is not a 2052a field. It is excluded from any 2052a-shaped export.

### B.2 Short-term forecast approach

**DESIGN CHOICE.** The forecast is transparent, deterministic where possible, and fully reproducible in Excel.

#### B.2.1 Contractual ladder

1. For each as-of date `t`, aggregate the inflows (I.U, I.S, I.O; I.A where it is monetisable) and outflows (O.W, O.S, O.D, O.O) by [Maturity Bucket] and currency. Forward starts are placed in their [Forward Start Bucket].
2. Map the buckets to forecast days:
   - Open = day 0, which is the overnight / demand position.
   - Day k = day k.
   - Bucketed ranges, such as 61–67 days, are spread evenly across their days, with a flag. Spreading is only needed beyond day 60.
   - For Category IV firms with collapsed buckets (Appendix IV-b(3)), only the reported granularity is shown. The ladder must not imply precision the data does not contain.
3. Produce the discrete and cumulative gaps for each day 0–90, as required by 252.34(e)(2)(iii). The summary buckets are O/N, 7d, 30d and 90d.

#### B.2.2 Behavioural overlays

Overlays are kept in a versioned, owner-approved **assumptions table** with one row per product × counterparty × insured flag × scenario. Each row holds:
- the run-off rate per day, or a cumulative curve;
- the rollover rate;
- the draw rate;
- the haircut;
- the source, owner, approval date and version.

Starting points:
- **BAU scenario.** Use empirical rates estimated from the snapshot history, as in B.2.4.
- **Stress scenarios.** Use the scenarios from the 252.35 framework: market, idiosyncratic and combined. As a documented, transparent anchor, the part 249 LCR outflow and inflow rates (§249.32 and §249.33) can serve as a "regulatory-rate scenario".
- **Hard rule from 252.35(a)(5)(iii):** committed lines of credit receive no value as an inflow source within 30 days, in any scenario.

#### B.2.3 Projected LCR and NSFR, 30 and 90 days

The 30-day and 90-day projections are roll-forward simulations:
- For each future day `d`, apply the overlays to the balances that have not yet matured. Then recompute the HQLA (after Level 2 caps) and the total net cash outflows (TNCO) with the same LCR engine that produces the actual ratio. Re-using the engine avoids two code paths.
- New business is entered as an explicit, owner-entered plan line. The default is a flat balance sheet with maturities replaced like-for-like.
- NSFR is projected weekly, because ASF and RSF move slowly. It is recomputed on the projected balance sheet using the part 249 factors.
- Outputs:
  - the projected LCR path;
  - the minimum projected LCR and the day it occurs;
  - the first day, if any, on which the projected LCR falls below the internal target or below 100%;
  - the projected NSFR at 30 and 90 days.

#### B.2.4 Statistical baseline for deposit balances

- Each deposit segment (O.D product × counterparty × insured) is modelled on log balances from the daily snapshots.
- Baseline: a median-of-same-weekday seasonal naive forecast, plus an exponentially weighted (EWMA) drift.
- Prediction intervals come from empirical residual quantiles (5% and 95%) over a rolling 250-day window.
- A deliberately simple, explainable model was chosen over ML. It can be implemented in Excel with `MEDIAN`, `PERCENTILE` and `EXP`.
- **Flag rule:** the actual balance falls below the 5% quantile for 2 consecutive days. This feeds EWI-09 to EWI-11.
- Minimum history is 60 business days. With less history, the segment falls back to the assumptions-table rates and is flagged "insufficient history".

#### B.2.5 Backtesting (SR 26-2 outcomes analysis)

- **Daily.** Store each forecast vintage (as-of date, horizon, segment, point estimate, quantiles and assumption version) and compare it with the realised balances at t+1, t+5, t+20 and t+30.
- **Metrics:**
  - mean absolute percentage error (MAPE) and bias by segment and horizon;
  - interval coverage (the share of outcomes inside the 5–95% band, against a target of 90%);
  - a Kupiec-style proportion test on exceedances below the 5% quantile.
- **Monthly report.** Escalate to the model owner and validator when coverage is below 80% or above 98%, or when absolute bias exceeds the tolerance, for 2 consecutive months. These limits are illustrative.
- Ladder realism check: compare the projected cumulative gap with the realised one for each bucket.

#### B.2.6 Reproducibility

- Every run records:
  - the input snapshot hash (SHA-256 of the normalised tables);
  - the assumptions version;
  - the code version (git SHA);
  - the configuration (firm category, entity scope);
  - the random seed, although none is expected because the process is deterministic.
- The Excel workbook includes the ladder, the assumptions table and the forecast arithmetic as **visible formulas** referencing the data tabs, so that a reviewer can re-perform the calculation. The Python engine is the system of record. A reconciliation check confirms that the Python and Excel results agree within a rounding tolerance of 0.01%, and logs the result.

### B.3 Governance workflow

**DESIGN CHOICE.** Every approval stays with named people.

#### B.3.1 Flow

```
Nightly run (t)
  → [C1] input completeness/reconciliation gate (row counts, totals vs GL/2052a control totals, snapshot hash)
  → EWI computation (deterministic) + status (green/amber/red) + driver attribution (deterministic)
  → [C2] status frozen: record written to the indicator results store (hash-chained)
  → For each amber/red (and any status change): AI-drafted explanation
  → [C3] automated explanation checks
  → Reviewer queue (1st line Treasury) → decision
  → [C4] escalation per tier → 2nd line (Liquidity Risk) concurrence for red / overrides
  → Sign-off log (append-only) → Excel/report publication
```

#### B.3.2 Driver attribution

Driver attribution is **deterministic** and is computed before the LLM is invoked:
- For each flagged indicator, decompose Δ (against t−1 and t−5) into contributions by table, product, counterparty type, currency, maturity bucket and legal entity.
- Additive metrics are decomposed directly. For ratios, use a two-factor numerator/denominator decomposition: ΔR ≈ ΔN/D₀ − N₀ΔD/D₀². The residual is shown explicitly.
- Keep the top 5 drivers, with their amounts and shares of the change.
- The attribution table is stored alongside the flag. It is the *only* quantitative material the LLM receives.

#### B.3.3 AI explanation: allowed inputs and restrictions

**Allowed inputs:**
- the indicator definition (from the catalogue);
- the current and prior values;
- the status and the rule that fired;
- the threshold values;
- the driver attribution table;
- the forecast summary;
- the previous explanation and reviewer comments for the same indicator, if any;
- the approved narrative style guide.

**Not allowed:**
- raw position data with counterparty identifiers;
- free web access;
- the CFP playbook's decision authority.

**Prohibitions,** enforced technically and not just through the prompt:
- The LLM output is stored in a text field only. It has **no write path** to numbers, statuses, thresholds or assumptions.
- The prompt states that it must not recommend invoking the CFP or approving anything. It may only suggest questions for the reviewer to consider.

**Automated checks [C3]:**
1. Every number in the draft must match a value in the input payload, allowing for rounding.
2. Any status word in the draft (green, amber, red, breach) must equal the stored status.
3. The draft must reference only drivers that appear in the attribution table.
4. Required disclaimer: "AI-drafted; not reviewed" until the reviewer acts.

A draft that fails a check is marked "explanation unavailable". It is not shown as authoritative, and the reviewer writes the explanation manually.

**Logging.** The model, version, prompt template version, the full input payload and the output are logged, with hashes.

#### B.3.4 Reviewer decision

The reviewer is 1st-line Treasury, under the separation-of-duties rules below. The decision options are:
- **Acknowledge.** The reviewer agrees that the flag and explanation are accurate. A written comment is required for red flags.
- **Edit explanation.** The edited text is stored as a new version. The AI draft is retained, and a diff is recorded.
- **Escalate.** The flag moves to the next tier: Liquidity Risk (2nd line), then the ALCO chair or Treasurer, then the liquidity stress event management team.
- **Override status.** For example, red to amber, because of a known data issue or a one-off settlement. This requires:
  - a reason code: data error, timing/one-off, known event, threshold calibration, or other;
  - free-text justification;
  - an expiry date;
  - **2nd-line approval.**

  The override never changes the computed status. It records a separate "governed status" next to it.
- **Data rerun request.** The run is invalidated and re-run. The original run is kept.

#### B.3.5 Sign-off log fields

The sign-off log is append-only, hash-chained, and has no update or delete operations at the database level. It holds:
- `log_id`, `prev_hash`, `record_hash`
- `run_id`, `as_of_date`, `snapshot_hash`, `code_version`, `assumptions_version`, `threshold_set_version`, `firm_category_config`
- `indicator_id`, `entity_scope`, `value`, `prior_value`, `computed_status`, `rule_fired`, `thresholds_applied`
- `attribution_ref` (a hash of the attribution table)
- `ai_draft_ref`: model ID and version, prompt template version, input payload hash, output hash, and check results
- `final_explanation_text`, `explanation_version`, `edited_by_human` (Y/N)
- `reviewer_id`, `reviewer_role`, `decision` (acknowledge / edit / escalate / override / rerun), `reason_code`, `comment`, `decision_timestamp_utc`
- `governed_status`, `override_expiry`, `approver_id` (2nd line, for overrides and red flags), `approval_timestamp_utc`
- `escalation_tier`, `escalated_to`, `cfp_stage_recommended` (human-entered), `cfp_stage_declared` (by the authorised body only), `notification_refs` (for example a regulatory notification ticket)
- `sla_due`, `sla_met` (Y/N)

#### B.3.6 Escalation tiers mapped to CFP stages

All mappings below are illustrative and must align with the firm's approved CFP, under 252.34(f)(2)(ii)(C).

| EWS state | Trigger (illustrative) | Who is notified | CFP stage | Authority |
|---|---|---|---|---|
| Green | All indicators green | Daily dashboard | Stage 0, BAU | None |
| Amber | Any amber indicator | Treasury and Liquidity Risk the same day; ALCO weekly summary | Stage 1, heightened monitoring: more frequent reporting (SR 10-6 ¶35) | Treasurer acknowledges |
| Red | Any red indicator, or 3 or more ambers in one category | Treasurer and Head of Liquidity Risk within 2 hours; CRO the same day | Stage 2, alert: liquidity stress event management team on standby; option to run an ad hoc stress test | CRO / ALCO decides whether to recommend CFP invocation |
| Breach / CFP | A regulatory minimum breached, or projected to breach within the horizon (LCR or NSFR < 100%); or a board-approved risk tolerance limit breached | Event management team, CEO/CFO, risk committee; regulatory notification process | Stage 3, CFP invocation per the approved plan; §249.40 / §249.110 notification and plan obligations | Decision-makers named in the CFP. The system only records the decision. |

- Under 252.34(f)(2)(i)(C), failure to meet a Board-imposed minimum must be among the CFP triggers. The system must therefore always raise a Breach state for LCR or NSFR below 1.0 where those rules apply.
- **The system never declares a CFP stage.** It records the stage a human declares.

#### B.3.7 Control points an auditor would expect

| # | Control | Evidence |
|---|---|---|
| C1 | Input completeness and accuracy: reconciliation to source and GL control totals, and validation of 2052a field values against the allowed lists | Reconciliation report per run; failed runs blocked |
| C2 | Deterministic calculation with a frozen status, and an independent re-performance in Excel | Snapshot hash, code SHA, Python-to-Excel recon log |
| C3 | Controls on the AI explanation (numeric and status consistency checks, logging) | Check results per draft; prompt and model inventory |
| C4 | Maker-checker: the reviewer is not the person who approves the threshold set or the assumptions; 2nd line approves overrides and all reds | Role matrix; entitlement reports |
| C5 | Change management for code, thresholds, assumptions and prompts: versioned, and approved before use | Change tickets; threshold-set approval minutes (ALCO / risk committee) |
| C6 | Immutable audit trail | Hash-chain verification job, run daily |
| C7 | Timeliness: SLA monitoring of review and escalation | SLA report, with breaches escalated |
| C8 | Model risk: the forecast is in the model inventory, validated and backtested monthly; the LLM is in the AI/tool inventory under a non-model governance standard | Validation report; backtest pack |
| C9 | Periodic review: thresholds recalibrated at least annually, in line with the tolerance approval (252.34(a)(1)(i)); independent review at least annually (252.34(d)) | Calibration memo; internal audit or independent review report |
| C10 | Excel output controls: the workbook is generated by code, with protected sheets, an embedded run_id and hash, no manual inputs except those on a designated, logged input sheet, and a published version that is read-only | Workbook metadata; file hash in the log |
| C11 | Access control and data minimisation for the LLM: no counterparty identifiers; approved endpoint only | Configuration review; data flow diagram |
| C12 | Reporting to senior management and the board at the required frequencies (252.34(a)(1)(ii) and (c)(2); SR 10-6 ¶13) | Report distribution log |

### B.4 Decisions needed from the owner

1. **Thresholds and the calibration method.** Confirm the internal LCR and NSFR targets and who approves the threshold set (ALCO or the risk committee).
2. **Firm category and entity scope** for the default configuration:
   - BHC or IHC;
   - for an IHC, whether the U.S. branch and agency network is in scope, with the 14-day branch buffer under 252.157(c)(3);
   - for Category IV, whether wSTWF is above or below $50bn, which decides whether LCR and NSFR are regulatory or internal.
3. **CFP stage names and mapping.** The tiers in B.3.6 must be aligned to the firm's actual CFP.
4. **Whether to add the internal `counterparty_id` field** for single-name concentration.
5. **Whether to add market-based EWIs** (EWI-X1 to X4: CDS spreads, equity price, ratings, news) as manual inputs.
6. **LLM deployment:**
   - which model and endpoint;
   - whether it may see any position-level data;
   - which inventory or governance standard applies, given that SR 26-2 excludes generative AI.
7. **The wSTWF proxy weights.** EWI-14 is a monitoring proxy only. The official measure comes from FR Y-15 (**UNVERIFIED** in this research).
