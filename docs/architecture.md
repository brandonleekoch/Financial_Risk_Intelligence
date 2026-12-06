# Architecture

Synthetic generation writes compressed Parquet in deterministic borrower batches. Public acquisition writes separate source-aligned JSON or ZIP snapshots. Each run fingerprints its payloads and writes its completion manifest after the files are present.

```mermaid
flowchart LR
    A[Versioned profile and seed] --> C[Synthetic Parquet snapshot]
    B[Official provider APIs and downloads] --> D[Local source payloads]
    C --> E[Checksum and SQL validation]
    D --> F[Checksums and source-specific normalization]
    E --> G[DuckDB Parquet-backed views]
    F --> H[DuckDB typed tables]
    G --> I[Cutoff-aware features and profiling]
    H --> I
    G --> J[Simulation truth and forward labels]
```

SQL in the warehouse and research modules defines constraints, views, and financial gate queries. Keeping the SQL with the loaders lets all checks and catalog changes share one transaction. DuckDB stores the control catalog and public facts, while the larger synthetic panels stay in Parquet. Synthetic snapshots and external provider snapshots have independent refresh paths. Profiles write only local artifacts.

Milestone 2 can build a loan scoring cohort and forward default labels from the current data contracts. Later market and economic research can consume retained native units, revision intervals and filing history through their own cutoffs.
