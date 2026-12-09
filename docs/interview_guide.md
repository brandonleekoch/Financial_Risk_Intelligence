# Technical interview guide

Use examples you can reproduce. Describe the project as independently directed and AI-assisted. Explain your reasoning, what you reviewed, and what tests or source evidence support a claim.

## Data engineering and BI

**Why DuckDB and Parquet?** Column-oriented scans and local joins match analytical workloads. DuckDB queries projected columns without a managed server. Parquet preserves types, compresses repeated fields and can be audited separately from the query layer.

**How did five million events remain manageable?** The generator uses deterministic borrower batches. Features use borrower shards and DuckDB windows. Full replay uses bounded prediction batches. Resource-heavy comparisons use declared subsets. Dashboard requests read precomputed projections.

**Where could temporal leakage occur?** A borrower aggregate could include the event being scored or a later same-timestamp event. The historical windows use strictly prior timestamps. Economic inputs honor release and vintage dates, and supervised evaluation uses chronological splits. Separate synthetic truth prevents injection labels from becoming predictors.

## Financial risk and quantitative analytics

**How did you evaluate PD?** Compare chronological out-of-time discrimination, calibration and cohort outcomes. An AUC can be high when rankings are good and probabilities are systematically excessive. Calibration curves, Brier scores and loss differences test different aspects.

**How do PD, LGD and EAD enter expected loss?** At a simple conditional horizon, (0.03 \times 0.4 \times \$10{,}000 = \$120). A competing-risk model weights period-specific exposure and severity by marginal default incidence. Keep currency and timing conventions aligned.

**VaR versus ES?** For a loss-positive distribution, VaR is a loss threshold at a given quantile. ES summarizes tail severity beyond that threshold. The Small Equal strategy observed 15 exceedances in 315 forecasts at 95%, which is a coverage check. Check dependence and severity separately.

**Why Student-t and GARCH?** Conditional volatility adapts to clustering. A t distribution permits heavier standardized residual tails. That can improve extreme-loss modeling when supported by the held-out process, while sparse tail outcomes make model rankings unstable.

**How do you validate optimization?** Verify feasible bounds, budget residuals and the covariance-based objective. Distinguish estimated efficient points from realized wealth. Noisy returns and covariance estimates, regime shifts and turnover can make an optimizer underperform equal weighting. Reconcile trading fees against the realized position and cash ledger.

**Why track economic revisions?** A later revision can improve an observation using information unavailable at the forecast origin. The synthetic release-aware benchmark tracks first releases explicitly. Descriptive Treasury history carries unknown historical availability. Simpler forecasts can beat complex ones when the sample is small or overfit, and sparse recession events can make classification comparisons unreliable or undefined.

## Machine learning and deployment

**Why average precision and review capacity?** ROC-AUC can mask false positives in rare-event data. On the development test sample, 300 reviews caught 83 injected cases. Precision is (83/300=27.67\%), and recall is (83/292=28.42\%).

**Why might supervised ridge beat Isolation Forest?** Known injected examples provide a discriminative signal. An unsupervised detector looks for unusual observations, which can also be benign. Withheld duplicate recall fell to 22.73% from 63.64%, showing label coverage mattered. Claims stop at that synthetic population.

**Why declarative artifacts and MLflow?** The workflow tracks fit metadata and approval, checks schema and parity, then loads known coefficient or rule data. This supports replay and rollback without accepting arbitrary serialized objects. A digest verifies the trusted artifact contents. It cannot authenticate an outside source.

**Drift versus degradation?** Shift in features or detector scores signals a changed input or output distribution. Degradation requires outcome evidence after maturation. Monitor alert disagreement and severity as well as volume.

**Why does startup stay small?** The container loads a verified manifest and checks a 6.12 MB bundle. It runs query and financial-calculator dependencies only. Models are trained earlier in a separate local environment. Static assets and analytical routes share an origin.

**Principal limitations?** Fictional cohorts, simplified accounting and stress assumptions, sparse macro events, chronological rather than real-world detector validation, and a local deployment workload. Say which release steps have been verified and which require owner action. [Case study](case_study.md) · [Validation evidence](../reports/milestone_8_validation.md)
