# Consent rules in Kyrgyzstan's Digital Code, and where the consent draft falls short

**Status:** research for the owner to confirm with a lawyer or the State Agency for Personal Data Protection.
This is not legal advice. Read on 2026-12-22. It closes the reading that KNOWN_ISSUES P8-13 asked for; P8-13
stays open until someone qualified confirms the points below.

## What was read, and what was not

- The Digital Code of the Kyrgyz Republic, Law No. 178 of 31 July 2025, in force since 5 February 2026 [C1].
  It replaced the 2008 personal data law.
- **The official text was not read.** The Ministry of Justice database [C1] returned only the document's
  title and data to the tool used here. The articles were read in Russian from an unofficial copy (edition of
  31 July 2025) [C2], through a fetch tool that summarises, and compared with a guidance note by ICNL, a
  non-profit law centre [C3]. **Every article number and phrase must be checked in the official text.**
- Whether the personal data articles were amended after February 2026 is not known. A July 2026 law changed
  several acts in connection with the Code [C5]; its text was not read.
- Order No. 27 of 15 April 2025 on obtaining consent predates the Code. Its text and present status were not found.
- Cabinet Resolution No. 384 of 2 June 2026 sets protection requirements for systems that hold personal data
  [C4]. Its text was not read.

## What the Code asks of a pilot like this one

| Subject | Rule as read | Article |
| --- | --- | --- |
| Scope | All processing of personal data. The only exemption relevant here is a person's own private or family matters; a study with growers is not one | 77 |
| Principles | Lawful, for a stated purpose, no more than needed, accurate, not kept longer than needed, secure, and the holder must be able to show it | 78 |
| Grounds | Consent is needed only when none of five other grounds applies: a contract with the person, a legal duty, protecting vital interests, a public or socially useful task, or legitimate interests that do not override the person's rights | 79 (1), (2) |
| Form of consent | Any form that lets the holder **confirm that it was received**, unless a law asks for more | 79 (4) |
| Quality of consent | Voluntary, specific, informed, conscious; the request kept apart from other requests and clear, and not sent when one of the other grounds already applies. Otherwise the consent is void | 79 (3), (4) |
| Withdrawal | Must be no harder than giving consent | 79 (5) |
| Children | A legal representative consents; from 14 within the child's legal capacity | 81 |
| Sensitive data | Health, ethnicity, religion and similar: generally prohibited | 80 |
| Impact assessment | Needed in listed high-risk cases; the pilot matches none of the three found | 82 |
| Deletion | When the purpose is met or consent is withdrawn, with exceptions that include research | 83 |
| Objection | A reasoned answer within 7 working days; then the agency or a court | 84 |
| Others who process the data | A contract with listed terms | 86 |
| Security | Protection measures and a record of what is done with the data | 88 |
| Sending data abroad | Only to countries with adequate protection, or on another listed ground such as consent. ICNL knew of no published list in February 2026 | 89 |

**Correction to P8-13 and the pilot plan.** They assumed that consent must be written or electronically signed, as
in the 2008 law. As read, the Code does not require writing. It requires proof. A spoken yes that leaves nothing
behind fails; a signature is the simplest proof, and a recording might also do.

## Where draft v0.1 fell short

| # | Gap in v0.1 | Rule | In draft v0.2 | Still needed |
| --- | --- | --- | --- | --- |
| 1 | "Agreed verbally" was allowed with nothing to prove it | 79 (4) | Signature and date; "agreed verbally" removed | Lawyer: is a signature enough, and is a recording acceptable for a grower who cannot sign? |
| 2 | Nobody was named as responsible | 78, 79 | A line for name, address and phone | Owner: who is it, a person or the school? |
| 3 | The contact was blank, and withdrawal had no simple route | 79 (5) | A call or message is enough, also for a single point | Owner: the number |
| 4 | No time limit | 78, 83 | A line for the end date and what happens then | Owner: the date |
| 5 | "Shared with reviewers" and "a school report" were vague | 79 (4) | Lines for the names and the country | Owner: who exactly |
| 6 | Nothing about sending data abroad | 89 | A choice between "stays in Kyrgyzstan" and a named country | Lawyer: what else is needed to use a school, reviewer, laptop or cloud storage abroad |
| 7 | Records were called "anonymised" while the contacts list could still identify the grower | 78; ICNL's reading of the anonymisation order [C3] | Says that they are not anonymous while the list exists | Lawyer: when are they anonymous? A 1 km location may still point to one farm (KNOWN_ISSUES P8-04) |
| 8 | "We do not keep the outline; it stays on your phone" left out that the web page sends the outline to DALA's server for the analysis | 79 (4), informed | Says what the page sends and to whom | Lawyer: Render, Vercel and other hosts are outside Kyrgyzstan (Articles 86, 89). This concerns the website too, not only the pilot |
| 9 | No right to see or correct records, and no complaint route | 84 and the articles on rights | Added | |
| 10 | No check of age or of who decides about the field | 81 | One tick | Owner: adults only, as drafted? |
| 11 | The records did not mention planting date, soil, weather and forecast data | 79 (4) | Added | |

What v0.1 already did well: a separate tick for each use, voluntary, no reason needed to stop, a code instead of
the name, a rounded location, no sensitive data, and contacts kept apart.

The software has one related limit: a withdrawal applies to a participant's whole record, so a grower who stops
one point only (allowed by the draft) needs a manual note until the store can record it (KNOWN_ISSUES P8-14).
The export also does not leave out growers who said no to point 4, so it must not be used for a report yet (P8-15).

## Questions for the lawyer or the agency

1. Is consent the right ground for this pilot? If another ground in Article 79 (1) applied, such as a socially useful
   task, a consent request could itself be void under 79 (3). The draft assumes that none does.
2. Does a student project collecting data from 2–3 growers have to do anything beyond consent and safe storage,
   such as a registration, a record of processing or a published policy? ICNL says holder registration is no longer
   required [C3].
3. Is a signed paper sheet, kept apart from the records, sufficient proof?
4. What is needed if the organiser, the report's readers or the laptop are outside Kyrgyzstan?
5. Does the research exception to deletion (Article 83) apply to a school report?
6. Is Order No. 27 of 15 April 2025 on obtaining consent still in force, and does it set a form?
7. Have Articles 77–90 changed since February 2026?

## Sources (read 2026-12-22)

- [C1] Ministry of Justice database, the official page: https://cbd.minjust.gov.kg/3-48/edition/35412/ru (only
  title and data could be read)
- [C2] Unofficial copy, one page per article: https://zakon.kg/law/digital-codex-kr/st-79/ (Articles 77–90)
- [C3] ICNL, guidance note, 10 February 2026:
  https://www.icnl.org/wp-content/uploads/KG-Personal-Data-Guidance-Note_Digital-Code_February-10-2026.pdf
- [C4] ICNL information bulletin No. 85, August 2026:
  https://www.icnl.org/wp-content/uploads/85-2026.08-Информационный-бюллетень.pdf
- [C5] 24.kg, 7 July 2026:
  https://24.kg/vlast/380931_vlasti_krrazreshili_otklyuchat_mobilnuyu_svyaz_otdelnyih_ustroystv_vperiodchp/amp/
