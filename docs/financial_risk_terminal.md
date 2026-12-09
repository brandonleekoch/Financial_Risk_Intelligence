# Financial Risk Terminal

The terminal is a read-only application for the six earlier financial research milestones. It runs locally with precomputed evidence and an integrated React/TypeScript interface. Educational figures describe simulated portfolios and controlled experiments. The separately identified Treasury series is an actual descriptive history.

## Run the portable demonstration

From the repository root, use Python 3.12, uv, and Node.js 22.12 or later.

```bash
uv sync --locked --extra terminal
npm --prefix terminal-web ci
npm --prefix terminal-web run build
uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/overview`. Refreshing a named page loads the same route. The profile and theme remain in browser local storage. No provider credentials or model fitting are required. For UI development, leave the API on port 3000, run `npm --prefix terminal-web run dev`, and open the Vite address printed in the console. The dev proxy keeps browser requests same-origin.

## Architecture

Vite compiles the frontend and ECharts visualizations. The page-level controls query a typed FastAPI API backed by short-lived, single-threaded DuckDB connections. Each query reads a selected Parquet file. The prepared bundle is immutable during a server run. Uvicorn serves the API and compiled frontend from one origin. App startup imports the query runtime and checks the manifest and projected file digests. It does not start MLflow, CVXPY, or the econometric workflow.

| Browser route | Main inputs |
| --- | --- |
| `/overview` | Mature credit book, historical market tail summary, strategy wealth, scenario credit loss, anomaly test and registry snapshot |
| `/economic` | First simulated releases, held-out forecast intervals, recession estimates, synthetic curve, actual Treasury history |
| `/credit` | Origination and behavioral PD results, calibration, scoring summaries, loss and migration |
| `/market` | Returns, conditional volatility, loss-positive tail forecasts, risk contributions, correlations and factor coefficients |
| `/portfolio` | Realized strategy paths, estimated frontier, frozen weights, cost sensitivity and portfolio calculator |
| `/stress` | Economic paths, separate credit and investment books, Monte Carlo risk and bond repricing |
| `/anomaly` | Test evaluation, score quantiles, review capacity, label-free alerts and held-out families |
| `/operations` | Detector runs, model approval and rollback receipts, verified replay and labeled monitoring |
| `/research` | Profile coverage, source fingerprints, data publication scope and research documentation |

## API and response contract

- `GET /health` and `GET /ready` cover liveness and completed verification. Verification failure prevents successful startup.
- `GET /api/v1/metadata` returns the bundle mode, available profiles, source identity, table inventory and sanitized operations. Each source retains its historical model version and relevant run scope.
- `GET /api/v1/{profile}/catalog/{name}` returns fields, the date filter field and bounded distinct filter values.
- `GET /api/v1/{profile}/data/{name}` returns typed rows, source metadata, table scope, `total`, `limit` and `offset`. Pass repeated `filter=field=value` parameters, `start` and/or `end`, and `sort` with optional `descending`. Date bounds are inclusive. The catalog defines which filters a resource accepts. Pages allow at most 5,100 summary rows and 100 alert rows.
- `GET /api/v1/{profile}/export/{name}` provides up to 1,000 rows for eligible portfolio, scenario credit, market backtest, anomaly evaluation or economic error summaries.
- `POST /api/v1/{profile}/calculate/portfolio` accepts a complete asset-to-weight mapping in decimal fractions for the first held-out estimation snapshot. The weights must be long-only and sum to one. It returns expected daily return and daily and annualized volatility.
- `POST /api/v1/calculate/bond` accepts bounded cash-flow assumptions and a basis-point shock and calls the same pricing routine as the research engine.

See `/docs` and `/openapi.json` in the local server. Use the profile's table inventory for the full resource list. Availability depends on the bundle, and unsupported filters are rejected. Filters operate on precomputed outputs and never refit a model.

## Prepare a local research bundle

Start with `configs/terminal_sources.json` and update its location references to match your local runs. Each named profile requires seven report roots and the matching raw snapshot directories. Optional Treasury, model approval, replay and monitoring inputs may be omitted. The output directory must be new so a failed build can leave the current bundle intact.

```bash
uv run --locked fri terminal-build-data --sources configs/terminal_sources.json --mode local --output data/terminal-local
FRI_TERMINAL_DATA=data/terminal-local uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --host 127.0.0.1 --port 3000
```

Use `--mode demo` to rebuild a portable projection in another directory. Preparation verifies raw snapshot checksums and connects their manifest hash to each run, including separate stress sources and the anomaly replay's feature fingerprint. Output digests attach the trusted local report files to their projected tables. Report formats from earlier milestones do not all provide file-level report checksums, so run directories remain trusted operator input. The builder atomically publishes a complete Parquet bundle and records source filenames and digests. Local mode retains the complete inference alert output for each supplied profile. Both modes thin PR and ROC trace points for display, retaining endpoints and the peak ordinate. This does not alter numeric evaluation metrics. Local mode still uses prepared projections and never links the API to raw data or model artifacts.

When prior artifacts are missing, run the source reproduction sections of [Milestone 2](../reports/milestone_2_validation.md#reproduce), [Milestone 3](../reports/milestone_3_validation.md#reproduce), [Milestone 4](../reports/milestone_4_validation.md#reproduce), [Milestone 5](../reports/milestone_5_validation.md#reproduce) and [Milestone 6](../reports/milestone_6_validation.md#reproduce). Point each mapping entry at the generated locations. For stress, select the exact macro, loan and market snapshots identified by its manifest. For anomalies, score with the registry produced by that profile's training run. Do not reacquire any optional provider data to start the committed demonstration. The supplied reference mapping gives the exact retained paths used for this release.

## Interpretation and publication

Cent-valued report fields become explicitly named USD fields. Returns, probabilities and volatilities are decimal fractions in the API and formatted as percentages in financial charts. Actual Treasury par yields retain native percent units. Market VaR and ES are loss-positive. Forecast dates distinguish the target from the forecast origin and first release. ECL and realized loss remain distinct, and missing maturities remain unavailable. Credit ECL, investment VaR, investment ES and path losses stay separated.

The committed bundle contains synthetic project outputs and the U.S. Treasury's public government par-yield statistics from 2022–2025. Treasury rows carry their original publisher and retrieval metadata and are eligible for descriptive use only in the terminal. They do not enter synthetic forecast evaluation. SEC, BLS, Federal Reserve Board, French Library, FRED/ALFRED, Freddie Mac, Alpha Vantage and BEA values are outside this bundle. The research page documents the source classifications. [Economic methodology](economic_forecasting_methodology.md) · [Data licensing](data_licensing.md)

Registry versions and approvals are sanitized receipts. The API has no lifecycle mutation and never opens serialized model artifacts. Alert projections omit evaluation truth and limit exports. Filters use parameters, and projections, file names and sort identifiers are allowlisted. Use operator-approved data and frontend roots. Keep them read-only while serving. The default same-origin setup enables no cross-origin access.

## Tests and serving configuration

```bash
uv run --locked --extra terminal pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
npm --prefix terminal-web run build
npm --prefix terminal-web exec -- playwright install chromium
npm --prefix terminal-web test
```

Run the application before Playwright. Set `FRI_CHROMIUM` to a compatible installed Chromium executable to use it. Set `FRI_TEST_URL` for a different loopback base URL, or `FRI_SCREENSHOTS` to an absolute writable directory for screenshot capture.

| Setting | Default |
| --- | --- |
| `FRI_TERMINAL_DATA` | `terminal-demo` relative to the server working directory |
| `FRI_TERMINAL_WEB` | `terminal-web/dist` relative to the server working directory |
| Uvicorn host and port | Loopback and port 3000 in the documented command |

The bundle and compiled frontend can both be moved. Use a single Uvicorn worker and an explicit concurrency limit when evaluating a small host. The measured memory and request latencies are local integration results. Public hosting, runtime dependency stripping, production traffic capacity, empirical fraud validation, unrestricted optimization, and full registry exercises for all profiles remain outside this release. The fixed market forecast horizon is reported by profile because the published runs each have one horizon. Lifecycle and paired drift receipts are available under Small. [Validation and screenshots](../reports/milestone_7_validation.md)
