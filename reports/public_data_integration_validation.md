# Milestone 1 public-data integration validation

Executed December 6, 2026 in Codex Cloud with Python 3.12 and the locked dependencies. Cloud reported unrestricted egress. The provider host probes established CONNECT 200, followed by HTTP 200 on the public roots for FRED web, ALFRED web, both SEC domains, Dartmouth, both Freddie Mac domains, and FHFA. The FRED API root redirected and both credentialed API tests returned HTTP 200. The Alpha Vantage documentation endpoint returned HTTP 200. The Freddie Mac Clarity download endpoint returned HTTP 401 without an account. The prior proxy CONNECT 403 issue did not recur.

| Provider | Status | Auth and acquisition | Actual series or companies | Acquired and loaded records | Coverage, time, and storage |
| --- | --- | --- | ---: | ---: | --- |
| FRED | BLOCKED BY LICENSING OR TERMS | The configured key authenticated an observations request limited to one row. The probe only recorded status and response structure. Persistent series acquisition was withheld under FRED's software development and machine learning restrictions. | 0 | 0 retained, 0 loaded | No historical coverage measured. No payload saved. Probe time was unmeasured. |
| ALFRED | BLOCKED BY LICENSING OR TERMS | The same key authenticated a vintage-date request limited to one date. Vintage observations were not downloaded or persisted. | 0 | 0 retained, 0 loaded | No vintage coverage measured. No payload saved. Probe time was unmeasured. |
| SEC EDGAR | OWNER ACTION REQUIRED | Both domains reachable. No API key required. A legitimate `SEC_USER_AGENT` was missing, so company data acquisition was not attempted. | 0 | 0 acquired, 0 loaded | No live coverage, storage, or elapsed ingestion time. |
| Kenneth French | LIVE VERIFIED | No credential needed. The authors' four designated research downloads were acquired for local descriptive research and loaded. | 60 dataset-series pairs | 14,940 acquired, 14,940 loaded | Jan 2006–Sep 2026. Acquisition 3.35 s, load 0.78 s. 520,513 ZIP bytes, 521,981 snapshot bytes including manifest. |
| Freddie Mac | IMPLEMENTED AND FIXTURE VALIDATED. BLOCKED BY AUTHENTICATION. OWNER ACTION REQUIRED. | Public documentation accessible. Clarity requires account access and agreement to terms. No authorized files were available to download or load. | 0 actual loans | 0 actual originations, 0 actual performance records | No actual coverage or resource usage measured. Controlled run described below. |
| Alpha Vantage | IMPLEMENTED AND FIXTURE VALIDATED. OWNER ACTION REQUIRED. | Documentation reachable. No personal API key or agreement to the applicable private-use terms was available. Live requests were not attempted. | 0 | 0 acquired, 0 loaded | No live price coverage, storage, or elapsed ingestion time. |

The FRED and ALFRED statuses refer to the project's intended use. Request the provider's written authorization and independently confirm series rights before running the stored-data workflows. FRED latest observations have unknown historical availability. ALFRED fixtures validate native units, missing values, revision preservation, and next-day cutoff logic. Coverage remains unmeasured by series. [FRED integration](../docs/fred_integration.md), [ALFRED integration](../docs/alfred_integration.md)

For SEC, the owner needs to set an application identifier and legitimate contact email in the runtime variable. The pilot then exercises Apple, Microsoft and Alphabet, followed by the configured 50 CIKs after validation. Fixtures validate period alignment, accession-specific amendments, cutoff eligibility, and null ratio inputs. [SEC steps](../docs/sec_edgar_integration.md)

## Live French data checks

| Dataset | Series in the download | Monthly records | First and last month-end |
| --- | ---: | ---: | --- |
| Fama–French three factors, including the risk-free series | 4 | 996 | 2006-01-31 to 2026-09-30 |
| Fama–French five factors, including the risk-free series | 6 | 1,494 | 2006-01-31 to 2026-09-30 |
| Momentum | 1 | 249 | 2006-01-31 to 2026-09-30 |
| Value-weighted industry portfolios | 49 | 12,201 | 2006-01-31 to 2026-09-30 |

Each dataset-series pair contains 249 unique month-end observations, with zero missing-code values over this measured window. The loader normalized percentages to decimals and retained dataset-level return classifications and source lineage. There are 0 populated availability dates. Do not pool duplicated labels across factor downloads or use these returns as direct instrument price histories. Keep raw and normalized French data local and confirm additional permission before redistribution. [French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

A repeat load kept 14,940 return rows and two total ingestion runs in the combined catalog. The synthetic snapshot still exposed 5,000 loans and 76,379 loan-months. The combined database measured 4,993,024 bytes after checkpoint. The small synthetic workflow passed all 20 quality checks in 3.86 s and retained its expected 2,000 borrowers, 25,000 transactions, 543 defaults, 494 recoveries, and 250 anomalies.

## Mortgage fixture and next validation

The controlled CLI run staged 3 origination and 5 performance records, using 16,109 Parquet bytes plus a 1,184-byte manifest, in 0.77 s end to end. Fixture rows remained outside real and strict historical mortgage views. Tests also exercised a ZIP, status and missing codes, adjacent delinquency transitions, source join keys, REO, voluntary payoff or maturity, censoring, checksum rejection, idempotency and transaction rollback. Actual loan counts remain zero.

Register or sign in to Clarity, review and accept applicable terms if eligible, and download one sample vintage, preferably 2010, from Data Download. Only release 47 and later files using the July 2026 layout have an implemented mapping. The documented CLI then imports the authorized ZIP or extracted pair. Measure sample bytes, runtime and peak memory before increasing scope. A proposed later cohort design uses 2007 and 2010 samples for training, 2014 for validation, and 2019 for out-of-time testing, conditional on sample validation and observed event counts. Dataset and model publication require a rights review. [Mortgage instructions](../docs/freddie_mac_integration.md)

## Market data and readiness

The Alpha Vantage monthly adapter validates an authorized four-symbol USD pilot subject to the owner's eligibility and acceptance. Controlled tests cover gaps, an incomplete month, idempotency, and availability isolation. The owner's free key and applicable private-use permission are prerequisites for a local live run. Alternatively, choose a separately licensed source when the research requires survivorship-adjusted prices or verified total returns. [Market instructions](../docs/market_data_integration.md)

The synthetic foundation and descriptive factor data are ready for authorized local research. The public integration completion gate remains open for permission-dependent macro data, three-company SEC validation and expansion, licensed market instruments, and an authorized real mortgage sample. Use the provider guides as the exact local workflow after each dependency is satisfied. Live mortgage readiness and strict historical public-data feature coverage remain unverified.

The final locked suite passed 26 tests in 8.60 s. Ruff lint and format checks passed. The public repository review covered the staged paths and reachable history for configured credential values, obvious hardcoded credential assignments, and generated or restricted artifact types. Provider payloads, databases, Parquet and logs were kept under the git-ignored data directory or outside the repository. The SEC contact was absent from the runtime and the repository changes.
