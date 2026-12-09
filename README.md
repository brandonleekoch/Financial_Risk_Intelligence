# Financial Risk Intelligence

A local Python, Parquet and DuckDB research project for quantitative financial risk. Milestone 1 builds an offline credit and transaction simulation, a validated analytical warehouse, and separate adapters for official public sources. The project is educational and supports reproducible research.

## Run the Financial Risk Terminal

Install Python 3.12, uv and Node.js 22.12 or newer. From the repository root:

```sh
uv sync --locked --extra terminal
npm --prefix terminal-web ci
npm --prefix terminal-web run build
uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/overview` to explore nine dashboards across Small, Development and Research. The committed bundle contains measured synthetic research projections and separately labeled descriptive Treasury statistics. [Terminal guide](docs/financial_risk_terminal.md) · [Validation and screenshots](reports/milestone_7_validation.md) · [Learning curriculum](docs/learning/financial_risk_terminal.md)

## Reproduce Milestone 1

Install [uv](https://docs.astral.sh/uv/) and Python 3.12, then run from the checkout.

```sh
uv sync --locked
uv run --offline --locked fri workflow --snapshot data/processed/small --report artifacts/small
uv run --offline --locked pytest -q
uv run --offline --locked ruff check .
uv run --offline --locked ruff format --check .
```

The first sync may download dependencies. The workflow then requires no network access or credentials. It writes six Parquet datasets, a checksum manifest, the DuckDB catalog, and CSV/PNG profiles. Use a fresh snapshot directory for another generation. The catalog refers to Parquet files by absolute path. Keep them in place or reload after moving them.

| Topic | Guide |
| --- | --- |
| Setup and CLI | [Local setup](docs/local_setup.md) |
| Data sources and acquisition status | [Source registry](docs/data_sources.md), [Live acquisition report](reports/public_data_integration_validation.md) |
| Schemas and accounting | [Financial data dictionary](docs/financial_data_dictionary.md), [Warehouse design](docs/warehouse_design.md) |
| Simulation | [Methodology](docs/synthetic_generation_methodology.md), [Financial assumptions](docs/financial_assumptions.md) |
| Historical research | [Point-in-time controls](docs/point_in_time_research.md), [Research integrity](docs/research_integrity.md) |
| Validation | [Quality controls](docs/data_quality.md), [Measured validation report](reports/milestone_1_validation.md) |
| Project direction | [Architecture](docs/architecture.md), [Roadmap](docs/project_roadmap.md), [Hands-on learning](docs/learning/README.md) |

The [MIT license](LICENSE) covers original code. See [Data licensing](docs/data_licensing.md) for external datasets and output handling.

## Reproduce Milestone 2

Run the credit workflow from a new snapshot and output directory. Development provides the 12-month benchmark.

```sh
uv sync --locked
uv run --locked fri generate --profile development --snapshot data/development
uv run --locked fri --database data/development.duckdb credit \
  --snapshot data/development --report artifacts/credit-development \
  --boundaries 2016-09-01 2018-04-01 2020-01-01
```

The experiment writes separate origination and behavioral results, scorecards, a competing-risk backtest, severity and exposure comparisons, expected-loss portfolios, and migration matrices. See the [methodology](docs/credit_risk_methodology.md), [learning curriculum](docs/learning/credit_risk.md) and [measured validation](reports/milestone_2_validation.md).

## Reproduce Milestone 3

The market workflow compares historical, volatility-based and Monte Carlo VaR and Expected Shortfall, factor models, covariance and drawdowns with strict walk-forward scoring on synthetic data.

```sh
uv sync --locked
uv run --locked fri market-generate --profile development --snapshot data/market-development
uv run --locked fri --database data/market-development.duckdb market-risk --snapshot data/market-development --report artifacts/market-development
```

The separate `market-archive` command profiles authorized local French monthly returns retrospectively. [Methodology](docs/market_risk_methodology.md) · [Learning curriculum](docs/learning/market_risk.md) · [Measured validation](reports/milestone_3_validation.md)

## Reproduce Milestone 4

The portfolio workflow evaluates constrained allocations, efficient frontiers and trading costs on the existing synthetic market snapshots.

```sh
uv sync --locked
uv run --locked fri market-generate --profile development --snapshot data/market-development
uv run --locked fri --database data/portfolio-development.duckdb portfolio-optimize --snapshot data/market-development --report artifacts/portfolio-development
```

[Methodology](docs/portfolio_optimization_methodology.md) · [Learning curriculum](docs/learning/portfolio_optimization.md) · [Measured validation](reports/milestone_4_validation.md)

## Reproduce Milestone 5

Generate a dated synthetic macro snapshot, then run the economic forecasts. The linked credit research experiment is generated within the forecast workflow.

```sh
uv sync --locked
uv run --locked fri macro-generate --profile small --snapshot data/macro-small
uv run --locked fri --database data/macro-small.duckdb macro-forecast --snapshot data/macro-small --report artifacts/macro-small --stride 12
```

Use `macro-acquire` and `macro-government` for direct agency snapshots. Use `stress-test` with existing synthetic credit and market snapshots to produce separate credit, investment and bond sensitivities on shared paths. [Methodology](docs/economic_forecasting_methodology.md) · [Learning curriculum](docs/learning/economic_forecasting.md) · [Validation and commands](reports/milestone_5_validation.md)

## Reproduce Milestone 6

```sh
uv sync --locked
uv run --locked fri anomaly-generate --snapshot data/anomaly-small
uv run --locked fri anomaly-features --snapshot data/anomaly-small --output data/anomaly-features-small
uv run --locked fri anomaly-train --snapshot data/anomaly-small --features data/anomaly-features-small --output artifacts/anomaly-small --store artifacts/mlops
```

The workflow logs local experiments and registers eligible portable models. Use the explicit lifecycle commands to approve versions, run label-free scoring and monitor distributions. [Methodology](docs/anomaly_detection_methodology.md) · [Model cards](docs/anomaly_model_cards.md) · [Learning curriculum](docs/learning/anomaly_detection_mlops.md) · [Validation](reports/milestone_6_validation.md)

## Milestone 1 closeout

The combined DuckDB catalog preserved the reproducible synthetic credit portfolio and transaction datasets and loaded two actual public datasets.

- SEC EDGAR Companyfacts returned all 50 configured issuers. The existing US-GAAP/USD scope loaded 100,426 filing facts from 48 issuers. The two IFRS filers contributed company metadata. Filing-date cutoffs, amendments, and eight derived measures were validated. [SEC acquisition](docs/sec_edgar_integration.md)
- The Kenneth French Data Library supplied 14,940 monthly factor and industry portfolio returns from January 2006 through September 2026. Historical availability is unknown, so these observations support descriptive research. [Public-data validation](reports/public_data_integration_validation.md)
- The small synthetic workflow passed all 20 quality checks. Its 5,000 loans, 76,379 loan-months, and 25,000 transactions remained unchanged after SEC loading. [Milestone validation](reports/milestone_1_validation.md)

FRED and ALFRED are deferred pending usage authorization. Freddie Mac remains fixture-validated, with actual mortgage acquisition optional for Milestone 2 and subject to authorized access and usage rights. The Alpha Vantage adapter remains in place and live instrument acquisition is deferred until Milestone 4.
