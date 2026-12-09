# Milestone 8 · portfolio publication validation

The release preparation started at verified `main` commit `c24f583ad1a95189889a7eabe5f8302d8199d12d`. The nine-page terminal retained its analytics and passed its complete API and browser checks in public mode. A 16-dependency runtime was installed from the hash-locked export and exercised inside the pinned Python base container. The final packaged image and hosted endpoint have separate validation status below.

## Architecture and public runtime

The full Python research project retains its modeling, optimization and MLflow dependencies. The serving image uses the same bond and portfolio routines alongside the terminal API. The frontend stage checks TypeScript and builds React, Vite and ECharts from npm’s lock. The serving stage copies approved Python modules, static assets and prepared data into a non-root Python 3.12 image. Both upstream bases are pinned by digest. The verified allowlist reduced Docker build context to approximately 6.3 MB from an earlier 167.5 MB attempt.

| Dependency role | Locked runtime versions |
| --- | --- |
| Primary | AnyIO 4.16.0, DuckDB 1.5.6, FastAPI 0.165.2, NumPy 2.5.5, Pydantic 2.14.4, Uvicorn 0.56.0 |
| Transitive | annotated-doc 0.0.7, annotated-types 0.8.0, Click 8.5.1, h11 0.16.0, idna 3.21, OpenTelemetry API 1.46.1, pydantic-core 2.50.5, Starlette 1.10.0, typing-extensions 4.16.0, typing-inspection 0.4.5 |

DuckDB reads Parquet directly. The serving smoke test found no MLflow, CVXPY, ARCH, statsmodels, pandas, PyArrow or scikit-learn. Python dependency notices remain in installed wheel metadata. Frontend dependency notices are served with the compiled assets. [Architecture](../docs/architecture.md) · [Runtime lock](../deploy/runtime.lock) · [Frontend notices](../terminal-web/public/assets/third-party-notices.txt)

## Security and supply chain

- The API uses allowlisted resource names and sort identifiers, bound SQL parameters, path containment, and verified bundle digests. Public startup rejects local-mode, missing, malformed or incomplete bundles and missing frontend builds. Digests verify local artifact bytes against the trusted manifest.
- The public mode disables OpenAPI and documentation endpoints. Registry operations, arbitrary SQL, model loading and training have no HTTP routes. The application uses same-origin requests without cross-origin grants.
- The public boundary rejects POST bodies above 8 KiB, including chunked bodies, and query strings above 2 KiB. It limits result pages to 5,100 rows, alert pages to 100 and approved CSV reports to 1,000. Uvicorn uses a single worker, a concurrency ceiling of 24 and a three-second keep-alive. At most four synchronous handlers run at once. DuckDB uses one thread and a 64 MB setting per connection.
- Responses carry CSP, nosniff, frame denial and no-referrer. Built asset names can be cached immutably. API and HTML responses use no-store. CSV protects against formula interpretation of leading control characters. Input validation returns controlled public errors. Browser testing included charts and control flows with CSP enabled.
- `npm audit` found zero advisories in the resolved lock, including development packages. `pip-audit` reported zero advisories for the 16 installed runtime requirements and zero for 111 indexed research-environment dependencies. It skipped the local project distribution because it is not on PyPI. The tracked file signature scan returned no matches for common private-key and token patterns. Separate container OS/CVE scanning was unavailable. These audits cover known advisories and scanned patterns.

## Publication audit and source scope

All 159 projected tables and their associated source-file hashes matched the retained research outputs. The repository’s portable bundle is **6,117,915 bytes**, with 53 tables per profile and a metadata manifest. It holds 190 Small alerts and up to 1,000 ranked alerts in each larger profile, sourced from registered replays of 25,000, 500,000 and 5,000,000 synthetic transactions. Case identifiers are synthetic. The schemas contain no borrower or loan identifiers, credentials, names, contact information or employer records. The public build context omits acquisition payloads, research databases, private model artifacts and local configuration.

The one actual dataset contains **7,984 U.S. Department of the Treasury par-yield rows**, eight maturities, January 2022 through December 2025, in native percent. It remains descriptive, with unknown historical availability. FRED/ALFRED, Kenneth French, Freddie Mac, Alpha Vantage, BEA and other external source values are outside the portable release. SEC, BLS and Federal Reserve Board acquisition history remains documented. Coincident calendar dates and exposures in different research books do not imply linked real-world portfolios. [Licensing](../docs/data_licensing.md)

## Financial reconciliation

These release checks read the prepared tables with independent SQL and matched their source digests to the originating runs.

| Check | Matched result |
| --- | --- |
| Small behavioral December 2016 | 2,713 loans, USD 160,883,844.09 exposure, mean PD 7.6854%, USD 6,779,871.44 ECL and USD 2,427,813.15 realized loss. January 2017 realized loss stays missing. |
| Small baseline stress credit | Mean PD 10.1178%, exposure-weighted LGD 44.1651%, conditional EAD USD 48,955.56 and ECL USD 8,942,938.69. |
| Small historical 95% Equal | 15 positive-loss exceptions in 315 rows, mean VaR 1.9459% and mean ES 2.3901%. The threshold count and averages reconcile to backtest totals. |
| Small Equal portfolio | USD 1,230,803.98 ending wealth and USD 1,414.46 trading costs, matching day-level values and aggregate report. |
| Small estimated GMV frontier | 0.02926% expected daily return and 0.97051% daily volatility. |
| Small one-month ARIMA growth | Eight first-release test observations, RMSE 0.0046193 in research return units, and 100% nominal 90% interval coverage in that small test. Small three-month recession ROC-AUC is unavailable for the relevant one-class sample. |
| Small severe investment scenario | USD 1M separate notional, USD 259,834.22 central path loss, USD 555,417.35 Monte Carlo VaR and USD 605,050.54 Monte Carlo ES. |
| Bond repricing | The research bond reprices from USD 993.15 to USD 915.83 at +100 bp. The calculator’s separate 4% baseline reprices from USD 1,000.00 to USD 922.05. |
| Development anomaly test | Ridge AP 0.288168 and ROC-AUC 0.772696 with 292 positives in 30,000 rows. The 1% retrospective budget had 300 reviews, 83 detections and 217 false alerts. |
| Registry and drift | Small champion 1, challenger 3, blocked version 4. Paired monitoring alert rates 1.0875% and 7.40%, with malformed input rejected. |

Currency conversions divide cents by 100 once. API decimal rates use percentage formatting where declared, while Treasury observations retain their published scale. Incompatible loss measures remain separate.

## Tests, container limits and measurements

- **103 Python tests passed** in 98.03 s, including the 99 previous tests. Two dependency deprecation warnings were reported. Ruff lint and format, uv lock consistency, runtime export equality, Git whitespace, TypeScript and Vite build passed.
- **15 Chromium Playwright tests passed** against the lightweight container in 36.5 s. A separate public-mode run with the research environment also passed all 15 and recaptured the desktop, tablet and mobile views. The application covers all nine pages, direct routes, profile switching, calculators, scenario selection, review budgets, alert pagination and error recovery.
- The canonical Docker build reached the dependency-install step. Inside the managed Docker network, the npm registry connection returned `ECONNREFUSED`. An offline retry with identical locked dependency bytes built both stages and tagged a **273,498,187-byte** intermediate image. BuildKit subsequently reported `no space left on device` during descriptor export. Starting that image also failed during writable-layer setup with the same disk error. The intermediate size precedes the final asset notice and read-permission updates. The exact final image still needs a fresh build on a machine with registry access and disk space.
- For runtime validation, a separate read-only container used the pinned Python base with a bind-mounted, hash-verified 16-dependency install, the production entrypoint, and equivalent app, bundle and frontend layout. The non-root process reached readiness **2.40 s after container start** and **8.26 s after issuing the container launch command**. The final build explicitly grants its non-root user read access even when local inputs have restrictive permissions.
- The launch requested **512 MiB** and one CPU in Docker. The managed guest exposed an 8 GiB cgroup mount, so per-container enforcement could not be independently verified. The service process used **92.5 MiB idle RSS** and peaked at **113.0 MiB RSS** in the measured workload. This establishes observed local process memory, with hosted and guaranteed resource envelopes still unverified.
- The final frontend was **904,007 bytes** including the third-party notices. A cold desktop browser showed the first overview canvas in **1.21 s**, with DOM ready in **318 ms**.

The latency sample used 25 loopback HTTP requests per route after a warm-up, including serialization and transfer. The 25-request mix with four concurrent clients measured **616.6 ms p95**. These are local constrained-configuration measurements and may vary with the test environment.

| Query | p50 | p95 | Response bytes |
| --- | ---: | ---: | ---: |
| Metadata | 6.18 ms | 12.52 ms | 106,457 |
| Research portfolio history | 47.51 ms | 102.70 ms | 229,574 |
| Research historical tail | 46.06 ms | 171.91 ms | 288,748 |
| Research stress credit | 19.02 ms | 27.52 ms | 3,673 |
| Research 15 alerts | 34.41 ms | 261.04 ms | 5,489 |

## Screenshots

The final browser recaptures confirmed the existing visual layout. The unchanged repository screenshots remain the canonical gallery to avoid duplicates.

[Executive Overview](milestone_7_figures/overview.png) · [Economic Intelligence](milestone_7_figures/economic.png) · [Credit Risk](milestone_7_figures/credit.png) · [Market Risk](milestone_7_figures/market.png) · [Portfolio Intelligence](milestone_7_figures/portfolio.png) · [Stress Testing](milestone_7_figures/stress.png) · [Anomaly Detection](milestone_7_figures/anomaly.png) · [Model Operations](milestone_7_figures/operations.png) · [Data & Research](milestone_7_figures/research.png) · [Tablet](milestone_7_figures/overview-tablet.png) · [Mobile](milestone_7_figures/overview-mobile.png)

## Reproduce and release status

```sh
uv sync --locked --extra terminal
npm --prefix terminal-web ci
npm --prefix terminal-web run build
uv run --locked --extra terminal pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
git diff origin/main --check
FRI_TERMINAL_PUBLIC=1 uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --port 3000
```

In another shell use `npm --prefix terminal-web test` after installing Playwright Chromium, or pass `FRI_CHROMIUM` for installed Chromium. For a fresh packaged smoke test, follow the [deployment guide](../docs/deployment.md#local-container-verification).

The repository is prepared as v1.0.0 across Python, API and frontend metadata. There is no final tag or hosted instance. The proposed Blueprint specifies one Free Docker service from reviewed `main`, no persistent disk and manual deploys. The owner should run the final packaged build, review existing Render quota and cost, create the approved Blueprint after merge, and verify the actual HTTPS endpoint before publishing its address. Public engineering and lightweight runtime checks passed. Final image startup, container OS scanning, Render performance and hosted availability remain unverified.

[README](../README.md) · [Case study](../docs/case_study.md) · [Walkthrough](../docs/application_walkthrough.md) · [Mastery curriculum](../docs/learning/project_mastery.md) · [Interview guide](../docs/interview_guide.md) · [Resume and portfolio](../docs/portfolio_summary.md) · [Release notes](../docs/releases/v1.0.0.md)
