# Milestone 1 public-data integration validation

The final closeout ran December 6, 2026 in Codex Cloud with locked Python 3.12.14 dependencies. It verified that `SEC_USER_AGENT` was populated by printing a Boolean and then used the value in requests to official SEC endpoints. Logs and snapshot manifests contain source URLs and operational metadata. The contact value stayed out of command arguments, logs and repository files.

| Provider | Closeout status | Actual records in the combined DuckDB catalog |
| --- | --- | ---: |
| SEC EDGAR | All 50 Companyfacts files acquired. Forty-eight issuers supplied facts in the supported scope. | 100,426 filing facts |
| Kenneth French | Four official monthly downloads acquired for local descriptive use. | 14,940 returns across 60 dataset-series pairs |
| FRED and ALFRED | Deferred pending authorization for the intended use and review of series rights. Government alternatives may be evaluated during Milestone 5. Earlier bounded access probes succeeded. | 0 persisted |
| Freddie Mac | Adapter remains fixture-validated for the July 2026 Standard and sample layout. Actual acquisition is optional for Milestone 2, subject to authorized access and usage rights. | 0 actual loans |
| Alpha Vantage | Adapter remains fixture-validated. Live instrument acquisition is deferred until Milestone 4. | 0 actual prices |

## SEC acquisition and statement validation

The initial pilot returned HTTP 404 for the configured Alphabet identifier. The configuration now uses Alphabet Inc. CIK `0001652044` in both selections. The corrected pilot completed acquisition in 2.60 seconds and load in 1.39 seconds, including CLI startup. The successful pilot preceded the full run.

| Pilot issuer | Facts | Distinct filings | Amended facts | Report period-end range | Filing date range |
| --- | ---: | ---: | ---: | --- | --- |
| Apple | 2,480 | 71 | 28 | 2006-09-30 to 2026-09-26 | 2009-07-22 to 2026-11-03 |
| Microsoft | 2,785 | 69 | 43 | 2007-06-30 to 2026-09-30 | 2009-10-23 to 2026-10-28 |
| Alphabet | 1,560 | 45 | 0 | 2012-12-31 to 2026-09-30 | 2015-10-29 to 2026-10-29 |

SEC Submissions records independently confirmed the accession, filing date, form and reporting date for the latest 10-K and 10-Q for each pilot issuer. All six contained net income and balanced assets against liabilities plus stockholders' equity. All three annual filings contained operating cash flow. The extracted amounts are whole, unscaled USD.

The full acquisition took 16.51 seconds and stored 216,804,303 bytes of snapshot content including the manifest. The load took 7.08 seconds. The final catalog occupied 16,789,504 bytes. The current SEC ticker file mapped 49 of the 50 acquired CIKs and is dated at retrieval. The convenience universe is survivorship-prone and ticker mappings are unsuitable for historical identification without separate evidence.

SAP and TotalEnergies contributed company metadata with zero facts under the supported 10-K and 10-Q, USD and US-GAAP scope. Their IFRS reports are outside this adapter. Two source records had period ends after their filing dates. The loader excluded the Eli Lilly short-term borrowing fact in accession `0000059478-14-000078` and the Walmart cash fact in accession `0001193125-12-134679`, logging both exclusions. All raw files were preserved. Reversed periods, non-integral amounts and conflicting duplicate facts still fail validation.

All 100,426 loaded facts matched source values, accession, taxonomy, units, dates, forms and filing context after normalization. The check compared the full set of eligible fact keys to the loaded set and verified raw snapshot checksums. There were 18 concepts and 3,216 issuer-accession pairs. Filing dates spanned 2009-05-07 through 2026-12-03, with reporting period ends from 2006-09-24 through 2026-11-01. Earlier periods appear in later comparative filings.

| Form | Facts | Issuer-accession pairs |
| --- | ---: | ---: |
| 10-K | 29,432 | 785 |
| 10-Q | 70,426 | 2,412 |
| 10-K/A | 275 | 9 |
| 10-Q/A | 293 | 10 |

The period classifications comprised 46,447 instant, 25,446 quarter, 12,286 annual and 16,247 other-duration facts. Each issuer with observations had all four classifications. The loader retained every eligible accession, including the 568 facts from 19 amended filings.

## Point-in-time and derived financial measures

Each fact had a reporting period ending on or before filing and became eligible the next calendar day. An independent comparison grouped observations by issuer, concept, unit and period, selected the latest eligible filing date at each cutoff, and retained same-day ties. The amendments check compared January 24 and 25, 2024, the most recent amendment filing date in the snapshot and its next day. The number of amended facts returned rose from 236 to 239.

| Start-of-day cutoff | Latest eligible facts | Eligible filing-period rows for derived measures |
| --- | ---: | ---: |
| 2006-01-01 | 0 | 0 |
| 2010-01-01 | 1,992 | 165 |
| 2020-01-01 | 27,849 | 6,546 |
| 2024-01-24 | 38,402 | 8,780 |
| 2024-01-25 | 38,402 | 8,783 |
| 2026-12-06 | 45,707 | 10,167 |

An independent calculation reproduced values and nulls for every output row at those cutoffs. It paired flow inputs by exact period and stock inputs by matching period end within the same accession. The latest cutoff had the following availability across 10,167 filing-period rows.

| Measure | Non-null rows |
| --- | ---: |
| Debt to equity | 320 |
| Current ratio | 4,164 |
| Return on ending assets | 4,704 |
| Return on ending equity | 4,764 |
| Operating margin | 6,167 |
| Net profit margin | 7,993 |
| Interest coverage | 3,833 |
| Free cash flow in USD | 2,539 |

Missing exact tags, incompatible periods, or unusable denominators leave measures null. Coverage varies by concept and issuer. Quarter and annual results retain their native periods. Companyfacts is a currently retrieved archive with filing-date eligibility, so the checks establish the implemented cutoff behavior rather than historical API snapshot equivalence. [SEC reproduction commands](../docs/sec_edgar_integration.md)

## Preservation and reproducibility

Row counts and row-content hashes matched before and after loading SEC for all six synthetic datasets and both French tables. The small workflow took 6.76 seconds and passed 20 data quality checks. It retained 2,000 borrowers, 5,000 loans, 76,379 loan-months, 25,000 transactions, 543 defaults, 494 recoveries and 250 anomalies. The workflow wrote six Parquet datasets with a checksum manifest and local DuckDB catalog. Reloading the same SEC snapshot took 0.83 seconds and retained the same records and three ingestion entries.

| Actual French dataset | Series | Monthly records |
| --- | ---: | ---: |
| Three factors, including risk-free | 4 | 996 |
| Five factors, including risk-free | 6 | 1,494 |
| Momentum | 1 | 249 |
| Value-weighted industry portfolios | 49 | 12,201 |

Each French dataset-series pair had 249 unique month-ends between January 2006 and September 2026. The actual snapshot comprised 522,072 bytes including the manifest. The loader converted percentages to decimal returns and preserved classifications and lineage. There were zero missing codes and zero populated historical availability dates. Keep the datasets local and use the returns for descriptive factor and portfolio research. [French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

## Automated validation and repository review

The locked suite passed 26 tests in 8.01 seconds. Ruff lint and format checks and `git diff --check` passed. Controlled tests cover amendments, exclusion of future-period facts, missing ratio inputs, checksums, idempotency, rollback, provider response parsing and synthetic lifecycle controls. Freddie Mac's previous controlled CLI run loaded three fixture originations and five fixture performance records in an isolated catalog. Alpha Vantage and FRED/ALFRED checks used controlled data for the automated suite. [Mortgage fixture workflow](../docs/freddie_mac_integration.md) · [Market adapter](../docs/market_data_integration.md)

Repository review covered configured credential values and contact tokens, credential-like assignments, and generated or restricted financial artifacts. Raw downloads, Parquet, DuckDB files and generated profiles stayed in git-ignored local directories. Only code, configuration, documentation and controlled test definitions are included in the PR.

PR #1 is ready to merge under the revised milestone scope. The combined catalog supports reproducible synthetic credit and transaction research, descriptive research using actual French returns, and corporate research using actual SEC filing facts with validated filing-date cutoffs.
