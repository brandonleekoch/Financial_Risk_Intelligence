# Data quality

Use `fri validate SNAPSHOT` to validate the synthetic snapshot in a temporary in-memory catalog, or `fri load SNAPSHOT` to apply it. Both audit all manifest checksums and declared row counts. An invalid load fails the transaction and emits the failing invariant names and counts. Public adapters verify file hashes, validate source parsing and apply typed table checks within a transaction.

| Area | Controls |
| --- | --- |
| Identification and lineage | Unique compound and surrogate keys, non-null fields, declared snapshot class, file location, checksums and expected counts |
| Credit lifecycle | Borrower linkage, loan and maturity ordering, continuous monthly rows, no activity after closure, eligible DPD/default transitions |
| Monetary integrity | Exact cent representation, nonnegative principal, payment allocation, charge-off, matching exposure, bounded and subsequently dated recoveries |
| Transaction integrity | Matched account and scenario keys, simulated account opening, signed running balances, positive amounts |
| Macroeconomic observations | Native daily/weekly/monthly/quarterly frequency codes, valid vintage intervals, explicit missing markers, no observation-date release imputation |
| Markets | Monthly portfolio or factor sections only, missing sentinels, percent-to-decimal scaling, portfolio return floor and unique series-month keys |
| Company facts | Original concept and USD unit, supported forms, unique accession grains, typed values, reporting-period and availability checks |

Fixture tests intentionally corrupt payments, status, loan references, recovery amounts, balances, keys and checksums. External adapter integration tests use controlled JSON and ZIP responses. Source reversals or conflicting values under the same normalized key fail with a diagnostic. Equivalent normalized public rows can collapse to one fact while the source payload is preserved. Source missing observations persist as null values and are available for coverage auditing.
