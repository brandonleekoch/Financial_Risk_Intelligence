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

## Research model lifecycle

```mermaid
flowchart LR
    F["Cutoff-aware features"] --> T["Temporal fit and evaluation"]
    T --> L["Local MLflow tracking"]
    L --> R["Versioned registry and validation gate"]
    R --> I["Declarative, hash-checked inference"]
    I --> M["Feature, score and matured-label monitoring"]
    R --> K["Recorded approval and rollback"]
```

Model output is evaluated against label availability and reference scope before it enters a report. Model selection and thresholds rely on the training and validation windows. Synthetic records make known failure modes and temporal controls testable without using private customer histories. Hashes check artifact integrity within the trusted local workflow. They do not identify an external publisher. The registry approves explicit candidates and retains history. The terminal displays sanitized receipts.

## Terminal and proposed deployment

```mermaid
flowchart LR
    A["Research artifacts and source manifests"] --> B["Allowlisted portable preparation"]
    B --> C["Checksummed analytical Parquet"]
    C --> D["Bounded DuckDB queries"]
    D --> E["FastAPI contracts"]
    E --> F["React and ECharts"]
```

```mermaid
flowchart LR
    G["Reviewed GitHub main"] --> L["Pinned bases and locked builds"]
    L --> I["Non-root container"]
    I --> R["Proposed Render free web service"]
    R --> H["HTTPS after owner deploys and verifies"]
```

Parquet keeps typed analytical columns compact and interoperable. DuckDB pushes projections and filters into columnar scans while requiring no database server. Preparing outputs in advance separates expensive fitting from request traffic. Source classification and table allowlists control publication, with directly published Treasury yields kept distinct from synthetic forecasts. Credit cents become explicitly named USD fields, portfolio accounting stays tied to the originating strategy ledger, and stress risks retain separate books and units. [Terminal architecture and contracts](financial_risk_terminal.md) · [Render deployment](deployment.md)
