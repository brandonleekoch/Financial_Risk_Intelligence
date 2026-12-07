# Milestone 1 validation

Executed December 6, 2026 on Python 3.12.14 with the locked environment. Each profile completed generation, Parquet registration, all 20 synthetic checks, and CSV/PNG profiling. Seed 127 and borrower batches of 2,000 were used for all runs.

| Metric | Small | Development | Research |
| --- | ---: | ---: | ---: |
| Profile month span | 36 | 60 | 120 |
| Borrowers | 2,000 | 20,000 | 100,000 |
| Originated loans | 5,000 | 50,000 | 250,000 |
| Loan-month performance observations | 76,379 | 1,197,106 | 8,281,523 |
| Transactions | 25,000 | 500,000 | 5,000,000 |
| Defaults | 543 | 4,757 | 43,219 |
| Defaults / originated loans | 10.860% | 9.514% | 17.288% |
| Delinquent loan-months including default months | 6,742 | 69,110 | 529,660 |
| Distinct ever-delinquent loans | 2,845 | 28,207 | 173,050 |
| Observed recovery events | 494 | 4,431 | 42,572 |
| Injected anomaly transactions | 250 | 5,000 | 50,000 |
| DuckDB tables and views | 30 | 30 | 30 |
| Persisted base tables | 10 | 10 | 10 |
| Parquet snapshot disk usage | 4.3 MiB | 68 MiB | 481 MiB |
| DuckDB catalog disk usage | 1.8 MiB | 2.1 MiB | 2.3 MiB |
| End-to-end wall time | 2.80 s | 6.92 s | 46.21 s |
| Peak process RSS | 285 MiB | 388 MiB | 1,089 MiB |
| Failed synthetic checks | 0 | 0 | 0 |

Targets for borrower, loan and transaction counts were generated, validated and loaded. The research profile reached the low end of the requested 5–10 million transactions. Each Parquet snapshot used six dataset partitions per borrower batch. Disk values are rounded `du -sh` measurements. Wall time includes command startup, generation, SQL gates and figure generation. RSS measures the highest resident size of the Python child process. Before scale testing the workspace had 7.5 GiB of free disk and an 8 GiB cgroup memory limit.

The measurement uses a single local run per profile and should not be interpreted as a benchmark distribution. Default rates vary with exposure length, the simulated economy and censoring. Delinquent loan-months count positive DPD and are distinct from unique delinquent loans. Recoveries count cash events observed by the panel close.

## External data in the initial run

Live acquisitions were zero economic series, zero market and factor series, zero SEC issuers and zero corporate financial facts. Endpoint probes to `api.stlouisfed.org`, `data.sec.gov` and `mba.tuck.dartmouth.edu` failed during proxy CONNECT with HTTP 403. The environment also lacked `FRED_API_KEY` and a declared `SEC_USER_AGENT`. Official documentation and source metadata were reviewed independently. Freddie Mac was evaluated for later authorized manual access through Clarity. No live payloads were substituted.

Controlled fixtures exercised FRED/ALFRED revision and missing-data parsing, SEC filings and amendments, French monthly factor ingestion, redacted retry errors, and public refresh and rollback. These rows existed only in test catalogs.

## Initial automated validation

All 17 pytest tests passed in 7.54 seconds on the final offline run. The suite covers deterministic fingerprints, accounting, lifecycle, identifier and manifest failures, warehouse reopens, CLI execution, public parser and load behavior, cutoff availability, anomaly separation and censored labels. Ruff lint and formatting were verified locally. No paid services or CI runners were used.

The offline data contracts support Milestone 2 cohort construction and synthetic model experimentation. Live source compatibility and coverage remain to be validated on a permitted network with the required credentials and rights. The project has no live market instrument universe or external credit benchmark. Simulation simplifications are documented in the [financial assumptions](../docs/financial_assumptions.md).

## Public-data follow-up

The proxy status above describes the initial run. On the follow-up environment, the small workflow again passed all 20 synthetic checks in 3.86 seconds end to end with the same row and event counts. The combined catalog preserved the 5,000 loans and 76,379 loan-months when the French snapshot added 14,940 factor and portfolio records. The acquisition report describes the live results, controlled fixture checks, and current owner dependencies. [Public-data acquisition report](public_data_integration_validation.md)

## Final closeout

The December 6, 2026 Cloud closeout reran the small workflow in 6.76 seconds, including Parquet generation, all 20 quality checks, DuckDB registration and profiling. It reproduced the small-profile counts above. Before and after the SEC load, row counts and row-content hashes matched across all six synthetic datasets and both French return tables.

The combined catalog contained 100,426 actual SEC filing facts across 48 of 50 acquired issuers and 14,940 actual French monthly factor and industry returns. SEC point-in-time eligibility and accession-specific formulas passed independent checks against the acquired records. The French snapshot has unknown historical release dates. Controlled provider fixtures remain test data. FRED and ALFRED, actual mortgage data, and instrument-level prices are deferred under the milestone scope. [Final provider validation](public_data_integration_validation.md)

The locked Python environment passed 26 tests in 8.01 seconds, along with Ruff lint and formatting. The reproducible synthetic Parquet and DuckDB workflows, actual French returns for descriptive research, and SEC observations with filing-date controls support subsequent milestones. PR #1 is ready for final review and merge under the revised scope.
