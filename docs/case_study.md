# Case study · Financial Risk Intelligence

Financial risk research spans multiple estimands, data frequencies and validation designs. A credible interface must preserve those differences all the way from source files to dashboard labels. I independently directed this educational project and used AI-assisted implementation and validation. It was developed as a portfolio project.

## Research design

The pipeline separates seeded simulation from source-specific acquisition. Deterministic borrower batches generate typed loan and transaction Parquet. DuckDB validates arithmetic, referential integrity and eligibility and builds as-of features. Observable data, latent states and future labels have separate contracts. Direct government observations retain source, retrieval date and availability limitations. In particular, actual Treasury yields are useful for descriptive curve analysis even when they cannot reconstruct information sets at past forecast origins.

| Domain | Implementation | Interpretation |
| --- | --- | --- |
| Credit | Chronological origination and behavioral PD, scorecards and logistic baselines, competing default/prepayment/payoff hazards, conditional LGD and EAD, ECL | Ranking and calibration answer different questions. Mature-cutoff loss overestimation remains visible. PD, conditional exposures and recovery assumptions are separate. |
| Market | Loss-positive historical and parametric VaR, ES, ARCH/GARCH and Student-t volatility, factor regressions and walk-forward exception tests | An exception count tests coverage only indirectly. Conditional dependence, severity and multiple confidence levels matter. |
| Portfolio | CVXPY-based long-only optimization, constrained frontiers, risk parity and scenario CVaR, realized rebalances and costs | Scenario inputs give estimated risk. The out-of-time ledger measures wealth after realized movement and trading costs. |
| Macroeconomics | First-release and revision-aware ARIMA, SARIMA, VAR and baseline comparisons, recession classifiers and scenarios | Forecast uncertainty reflects model and sampling assumptions. Few eligible recessions and weak discrimination limit interpretation. |
| Transaction anomalies | Strictly prior behavioral windows, robust statistics, Isolation Forest, LOF, PCA, logistic and boosting, chronological family holdout | Average precision depends on injected prevalence. At a fixed review budget, false alerts and missed examples remain visible. |
| MLOps | Local MLflow experiments, simple hashed coefficient and rule artifacts, parity and schema gates, approved aliases and rollback | A research registry records reproducible versions and approvals. Drift detects distribution change. Mature outcome labels are needed to assess performance. |

## Engineering tradeoffs

Columnar scans, key-partitioned windows and bounded comparison samples made five million transaction rows tractable without redundant model fitting. The full research ridge replay processed about 250,927 rows/s in the documented local run. A smaller set of exact aggregates and display points is consumed by the same-origin FastAPI/React terminal. Time-series risk charts retain observed tail events. PR and ROC display sampling retains endpoints and a peak without altering reported statistics.

The stress explorer transmits hypothetical paths to independent credit and investment books. Portfolio wealth is reconciled to the self-financing ledger and repricing reuses the bond routine from the research engine. Keeping the scientific environment separate from the serving runtime reduces dependencies, startup work and the surface exposed to the public.

## Results and lessons

A mature Small credit snapshot showed USD 160.88M in fictional exposure, USD 6.78M expected loss and USD 2.43M realized loss. Development ridge flagged 83 of the 292 injected test cases in a 300-alert retrospective review set. At the frozen threshold, it detected none of 55 coordinated clusters in the evaluated comparison sample. When duplicates were withheld during supervised development, recall for that family fell from 63.64% to 22.73%. The useful lesson is that the aggregate ranking metric hides which behaviors a reviewer misses.

Friction matters as much as the model objective. Portfolio estimates need aligned calendars, forecasts need vintage controls, probabilities need calibration, and financial risk measures need explicit scope. The stress parameters are hypothetical, the credit exposure is fictional, and the experiment cannot establish commercial fraud detection, reliable recession forecasts or real-money strategy benefit. [Measured validation and source links](../reports/milestone_8_validation.md)
