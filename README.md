# Financial Risk Intelligence

An independently directed, AI-assisted financial research platform and nine-page analytics terminal. It connects reproducible credit, market, portfolio, macroeconomic, stress and anomaly research to an interactive, read-only application.

**[Open the public demo](https://financial-risk-intelligence-8eme.onrender.com)** on Render. The verified portable bundle runs locally with no credentials or research regeneration.

![Executive Overview showing synthetic credit exposure, market risk, and out-of-time portfolio wealth](reports/milestone_7_figures/overview.png)

## Measured scope

| Research workflow | Verified outcome |
| --- | --- |
| Synthetic credit foundation | 100,000 fictional borrowers, 250,000 loans and 8,281,523 loan-month observations |
| Synthetic market and macroeconomic research | 60,480 simulated asset-return observations and a separate 60-year monthly macro simulation |
| Transaction anomaly research | 5 million synthetic transactions, 50,000 injected cases and 1,572,500 chronological research test rows |
| Full research scoring replay | 250,927 transactions/s in the measured Milestone 6 local run |
| Portable terminal | Nine dashboards, three profiles, 53 analytical resources per profile and a 6.12 MB data bundle |

The credit, market, macro and anomaly results use separate experimental populations. The terminal serves projections of those results. [Final validation](reports/milestone_8_validation.md)

## What the results show

- **Credit.** Expected loss exceeded realized loss at a mature development cutoff. The terminal preserves the distinction and keeps immature realized outcomes unavailable.
- **Market and portfolio.** Compare loss-positive VaR and expected shortfall, model exceptions, efficient frontiers, and realized strategy wealth after trading costs. Estimated risk and realized returns have separate views.
- **Macro and stress.** Browse release-aware forecasts, weak recession predictions, six hypothetical stress scenarios and bounded bond repricing. Credit expected loss and investment tail risk remain separate.
- **Anomaly and governance.** Development ridge average precision was 0.2882 at 0.97% injected prevalence. At a retrospective 1% review budget, 83 of 300 alerts were injected anomalies. Coordinated examples and withheld duplicate families exposed weaknesses. The local registry exercise includes a blocked candidate and a verified rollback.

## Architecture

```mermaid
flowchart LR
  S["Synthetic data and approved snapshots"] --> P["Parquet + DuckDB"]
  P --> R["Python research and local MLflow"]
  R --> A["Validated artifacts and provenance"]
  A --> B["Portable projections"]
  B --> F["FastAPI + DuckDB"]
  F --> W["React + TypeScript + ECharts"]
```

[Architecture and publication controls](docs/architecture.md) · [Technical case study](docs/case_study.md)

## Try the terminal

With Docker and no provider credentials:

```sh
docker build -t financial-risk-intelligence:1.0.0 .
docker run --rm -p 127.0.0.1:10000:10000 financial-risk-intelligence:1.0.0
```

Open `http://127.0.0.1:10000/overview`. The navigation includes Executive Overview, Economic Intelligence, Credit Risk, Market Risk, Portfolio Intelligence, Stress Testing, Anomaly Detection, Model Operations and Data & Research.

For the full research environment, use Python 3.12, uv and Node.js 22.12 or newer.

```sh
uv sync --locked --extra terminal
npm --prefix terminal-web ci
npm --prefix terminal-web run build
uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --port 3000
```

[Five-minute walkthrough](docs/application_walkthrough.md) · [Local data preparation and API](docs/financial_risk_terminal.md) · [Testing and reproduction](reports/milestone_8_validation.md) · [Render deployment](docs/deployment.md)

## Data and limitations

The demonstration uses project-generated research results plus separately attributed U.S. Treasury par yields from 2022–2025. The Treasury archive is a descriptive latest snapshot with unknown historical availability. Restricted sources remain excluded. Research figures describe fictional exposures, injected anomalies and hypothetical stress coefficients. Local performance measurements describe the documented test workload. [Data licensing](docs/data_licensing.md) · [Research integrity](docs/research_integrity.md)

[Project mastery curriculum](docs/learning/project_mastery.md) · [Interview guide](docs/interview_guide.md) · [Portfolio summary](docs/portfolio_summary.md) · [v1.0.0 release notes](docs/releases/v1.0.0.md) · [MIT license](LICENSE)
