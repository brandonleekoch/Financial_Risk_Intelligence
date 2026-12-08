# Milestone 7 validation

The Financial Risk Terminal provides nine same-origin pages from the Milestones 1–6 research chain. The base was verified at `7f0fc3c18f450ca7ad3d03428e01402e94031d63`. The portable application was built, exercised in Chromium, and reconciled against the retained reports. A separate local bundle was generated and queried with uncapped alert projections. No application hosting was provisioned.

## Architecture and delivered pages

React 19, TypeScript 5.9, Vite 7.3 and modular ECharts render the dashboards. Python 3.12, FastAPI 0.165.2, Pydantic 2.14.4, DuckDB 1.5.6 and Uvicorn 0.56.0 validate and serve Parquet projections and the compiled frontend. No model fitting is performed on startup. The launch command uses one process.

| Page | Tested evidence |
| --- | --- |
| [Executive Overview](milestone_7_figures/overview.png) | Scoped credit and market KPIs, strategy wealth, scenario ECL and registry readout |
| [Economic Intelligence](milestone_7_figures/economic.png) | First releases, out-of-time predictions and intervals, synthetic recession series, yield and bond analytics |
| [Credit Risk](milestone_7_figures/credit.png) | Expected and realized losses, migration heatmap, PD comparisons, calibration and competing risks |
| [Market Risk](milestone_7_figures/market.png) | Actual simulated returns, loss and VaR exceptions, covariance and factor evidence |
| [Portfolio Intelligence](milestone_7_figures/portfolio.png) | Realized comparison, estimated frontier, risk contributions, allocation and cost controls |
| [Stress Testing](milestone_7_figures/stress.png) | Scenario and strategy selection, separate credit and investment books, bounded bond calculator |
| [Anomaly Detection](milestone_7_figures/anomaly.png) | PR and ROC, held-out families, measured review capacity and paginated scored alerts |
| [Model Operations](milestone_7_figures/operations.png) | Detector runs, sanitized registry and approval history, controlled monitoring and credit PD lineage |
| [Data & Research](milestone_7_figures/research.png) | Publication policy, source model identities and observed coverage |

Additional viewport captures are available for [tablet at 820×1024](milestone_7_figures/overview-tablet.png) and [mobile at 390×844](milestone_7_figures/overview-mobile.png). Desktop captures use 1440×960. Captures were inspected for navigation, readable axes, layouts, and mobile overflow.

## Actual inputs and scope

The source map names the previously verified credit, market, portfolio, macro forecast, integrated stress, anomaly fit, and registered inference report directories used for each profile. It also names their underlying raw snapshots. The builder verifies source classification, raw checksums, report-to-snapshot identifiers, and anomaly feature fingerprint agreement. Each bundle manifest records the source artifact name, original file digest and projection digest. The API verifies all projected file digests at startup.

| Domain | Small | Development | Research |
| --- | --- | --- | --- |
| Original synthetic loans | 5,000 | 50,000 | 250,000 |
| Behavioral loss report dates | Dec 2016–Jun 2017 | Apr–Oct 2018 | Jul 2022–Jul 2023 |
| Synthetic daily asset rows | 5,040 | 20,160 | 60,480 |
| Market history ends | Oct 2004 | Aug 2009 | Apr 2019 |
| Portfolio strategy-day rows | 3,780 | 7,560 | 15,120 |
| Synthetic macro first-release start and end | Jan 1965–Dec 1999 | Jan 1965–Dec 2014 | Jan 1965–Dec 2024 |
| Central stress path coordinates | 432 | 432 | 432 |
| Registered anomaly input rows scored | 25,000 | 500,000 | 5,000,000 |
| Alert rows in portable bundle | 190 | 1,000 | 1,000 |
| Alert rows in local mode | 190 | 4,933 | 50,600 |
| Analytical tables | 53 | 53 | 53 |

The same bounded latest Treasury snapshot supplies **7,984 maturity-date observations** across eight maturities from January 3, 2022 through December 31, 2025. Published yields retain native percent. Source dates and retrieval times are carried with publisher identity. Historical availability is unknown and this snapshot never enters the forecasting or stress experiments. Other real-source data stays outside the bundle under the established licensing decisions. The source credit, market, macro, and anomaly clocks are independent. Counts describe originating reports and observed scope.

Registry receipts came from the measured Small local exercise. Replayed development predictions use the matching registered fit in the terminal anomaly page. The independent Milestone 6 repeat receipt records a separate, matching pair of development jobs. Scores are synthetic research alerts. The portable bundle selects the first 1,000 ranked alerts when a profile exceeds that count. Test metric calculations are untouched. Both modes keep roughly 200 points per model and PR/ROC trace, preserving endpoints and peak. Daily series preserve every row within the supported resource limits, including VaR exceptions.

## Financial and integration checks

- At the Small mature behavioral cutoff of December 1, 2016, the terminal reconciled **2,713 loans**, **USD 160,883,844.09** outstanding, **USD 6,779,871.44** expected loss and **USD 2,427,813.15** realized loss. An immature cutoff keeps realized loss missing.
- Independent loss-versus-VaR comparisons reconciled 315 held-out Small equal-portfolio observations and the exception total to the original market backtest. End-of-test portfolio wealth reconciled to strategy performance and its net return.
- The Small baseline stress credit book reconciled **USD 8,942,938.69** expected loss. Scenario increments used the same eligible credit cohort. The separate investment notional was **USD 1,000,000**.
- The Small equal-weight calculator gave daily expected return **0.02574%**, daily volatility **1.14372%**, and annualized volatility **18.15603%** from the first test-origin market inputs. Invalid weights were rejected.
- The bounded bond calculator repriced the standard USD 1,000 bond to **USD 922.05** after a 100-bp hike.
- Development ridge evaluation retained **292 anomalies** and **0.2882 average precision** in the common test sample. At the 1% review budget, 300 alerts contained 83 injected anomalies and 217 false alerts. The browser changed the hypothetical per-review cost and verified the computed total.
- Registry metadata retained champion 1, challenger 3, and blocked candidate 4 without exposing stored artifact locations. Monitoring kept reference and comparison scope, divergence and matured performance. No public mutation, training, model load, or registry server exists.
- Tests exercised malformed input and manifests, path and sort traversal attempts, parameter-bound filter injection, alert pagination, date filtering, export restrictions, and read-only behavior.

## API inventory

The [terminal guide](../docs/financial_risk_terminal.md#api-and-response-contract) provides the request and response format. Routes include `GET /health`, `GET /ready`, `GET /api/v1/metadata`, `GET /api/v1/{profile}/catalog/{name}`, `GET /api/v1/{profile}/data/{name}`, `GET /api/v1/{profile}/export/{name}`, `POST /api/v1/{profile}/calculate/portfolio` and `POST /api/v1/calculate/bond`. The profile catalog lists all 53 resource names. The application serves OpenAPI and built assets on the same origin.

## Tests and resource measurements

- **99 Python tests passed** in 64.83 seconds, including all 92 existing tests and seven terminal integration tests. The run emitted Starlette and MLflow dependency deprecation warnings. Ruff lint, format, uv lock and Git whitespace checks passed.
- **15 Playwright tests passed** in 39.7 seconds using installed Chromium 156. The suite checked all nine routes, direct refresh, controls, profile switching, keyboard focus, API error recovery, and tablet and mobile layouts. TypeScript and the production frontend build passed.
- The portable bundle was **6,117,915 bytes**. The local bundle with all alert rows was **7,362,537 bytes**. The production frontend was **882,995 bytes** uncompressed and about **291 KB** gzip as reported by Vite. Vite flagged the chart vendor chunk size.
- Cold server startup to first ready response was **964 ms**. Idle RSS was **72.8 MiB** and peak RSS **171.2 MiB** during the loopback workload. The measurements apply to one process on the test machine.
- A new desktop Chromium tab displayed its first overview chart in **1.12 s**, with DOM content loaded in **397 ms**. Subsequent same-origin Market and Research navigations showed their first chart or table in **494 ms** and **359 ms**. These were local samples with warm browser resources after Overview.

Twenty-five sequential HTTP requests per resource followed one warm-up request. Latencies include loopback transfer and JSON serialization. A separate 24-request mix with four concurrent clients had **197.6 ms p95**.

| Query | p50 | p95 | Response bytes |
| --- | ---: | ---: | ---: |
| Bundle metadata | 2.5 ms | 8.9 ms | 106,457 |
| Research equal-weight history | 60.6 ms | 202.6 ms | 229,574 |
| Research 95% historical tail | 55.7 ms | 181.3 ms | 288,748 |
| Research stress credit comparison | 26.7 ms | 111.0 ms | 3,673 |
| Research top 15 alerts | 26.0 ms | 47.2 ms | 5,489 |
| Actual 10-year Treasury yields | 49.1 ms | 179.5 ms | 71,641 |

## Reproduce and limits

```sh
uv sync --locked --extra terminal
npm --prefix terminal-web ci
npm --prefix terminal-web run build
uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --host 127.0.0.1 --port 3000
```

Run `uv run --locked --extra terminal pytest -q`. With the API running, install Playwright Chromium if needed and run `npm --prefix terminal-web test`. The [terminal guide](../docs/financial_risk_terminal.md#prepare-a-local-research-bundle) includes artifact regeneration, data preparation, environment variables, and screenshot commands. The [curriculum](../docs/learning/financial_risk_terminal.md) includes independent financial reconciliation and interface exercises.

The implementation is ready for local research and deployment evaluation. The approximately 512 MiB comparison pertains to the measured representative API workload. Multi-tenant traffic capacity, a lightweight separate distribution, large local export, provider integration beyond the Treasury history, and public hosting remain outside the validated scope. Source-specific limits, including synthetic generalization, credit calibration weakness, descriptive Treasury provenance, and weak recession predictions, remain visible.
