# Learn transaction anomaly detection and MLOps

Use the [small synthetic reproduction](../../reports/milestone_6_validation.md) before moving to development or research. Track when each feature becomes observable and remember that the positive class is an injected scenario.

## 1. Build leakage-safe transaction features

For debit of 250 cents against a posted balance of 4,750 cents, reconstruct the prior balance as 5,000 cents. A credit has the opposite sign. A prior-five-minute count excludes an event with the same timestamp as the scored row, even where the synthetic ledger has a deterministic posting order.

**DuckDB exercise.** On a local raw Parquet shard, calculate a borrower-velocity signal independently.

```sql
select transaction_id, borrower_id, timestamp,
       count(*) over (
           partition by borrower_id order by epoch(timestamp)
           range between 300 preceding and 1 preceding
       ) as prior_5m
from read_parquet('data/anomaly-small/fact_financial_transaction/00000.parquet')
order by transaction_id;
```

Compare it to the feature export, perturb a future row and then verify earlier rows remain unchanged. Discuss the distinction between an observable post-event ledger and a pre-transaction request.

## 2. Measure univariate and multivariate extremeness

A standard score is \((x-\bar x)/s\). Median absolute deviation is \(\operatorname{median}|x-\operatorname{median}(x)|\). For a Gaussian reference, multiply it by about 1.4826 to estimate scale. For \([1,2,3,4,20]\), median and MAD are 3 and 1. The robust magnitude at 20 is about 11.47. IQR is \(Q_3-Q_1\), and a typical upper fence is \(Q_3+1.5\mathrm{IQR}\). Financial transaction amounts frequently violate normality and use a log transform here.

Isolation Forest splits randomly selected features at random cutoffs. Outliers tend to require fewer splits. Its path-score normalization uses the expected unsuccessful search length in a binary-search tree. LOF contrasts local neighbor density with neighboring densities. Reachability distance is the maximum of point distance and the neighbor's kth-distance. A ratio near one indicates comparable densities. Novelty inference keeps the training reference frozen.

PCA reconstruction score is \(\|x-\hat x\|^2/d\). A Mahalanobis score \((x-\mu)^\top\Sigma^{-1}(x-\mu)\) can flag unusual combinations with individually ordinary features. Shrinkage stabilizes inverse covariance under redundant features.

**Scikit-learn exercise.** Fit `IsolationForest` and `LocalOutlierFactor(novelty=True)` on training-only standardized data. Compare their rankings with PCA reconstruction. Inspect an example in `pca_reconstruction_examples.csv` and add its squared residuals for the top encoded variables.

## 3. Evaluate rare events and explicit alert budgets

If 20 of 10,000 transactions are injected and 10 are detected in 100 alerts, precision is 10%, recall is 50% and prevalence is 0.2%. At that review capacity precision lifts 50 times over random selection, while 90 alerts still need review without detecting a case. ROC-AUC measures pairwise ranking. AP integrates precision increments over recall and is sensitive to low prevalence. Compare AP with prevalence and inspect the operating threshold separately. Balanced classification weights can improve learning on rare cases but can distort probabilities, so evaluate calibration at natural prevalence.

**Python exercise.** From `metrics.csv`, calculate precision and recall manually from TP, FP and FN. Match the top-1% result in `review_capacity.csv` and compare it with the frozen threshold. Change review cost in `review_cost.csv` and check whether your preferred operating point changes. Explain why the amount associated with flagged cases cannot be treated as saved money.

## 4. Control experiments, versions and inference

An experiment run records parameters, inputs, metrics and artifacts. A registered version identifies a model artifact, while an alias points to a version. The model JSON declares exact fitted inference semantics. Serializing arbitrary executable Python poses different risks from reading a validated table of coefficients. A matching artifact hash helps check integrity but depends on the trustworthiness of the local registry.

```sh
uv run --locked fri model-lifecycle inventory --store artifacts/mlops
uv run --locked fri model-lifecycle validate --model 1 --store artifacts/mlops
```

**MLflow exercise.** Compare run IDs and version IDs, then inspect the CLI validation receipts and the separate lineage experiment. Replay a verified model by concrete version and compare its prediction hash across identical runs. Observe why scoring timestamps can differ even when the score Parquet matches. Try a deliberately mismatched feature schema and verify rejection. If a candidate is temporarily approved, use the documented roll-back command and check the previous alias.

## 5. Monitor distributions and matured outcomes

For two bins with expected proportions \((0.5,0.5)\) and current proportions \((0.25,0.75)\), PSI is \(\sum_i(q_i-p_i)\log(q_i/p_i)\), about 0.2747 before smoothing. Use fixed reference bins to compare dates consistently. KS reports the largest empirical CDF gap. Wasserstein describes movement in units of a feature. Jensen–Shannon divergence compares categorical distributions. A small p-value can accompany a small effect for large data.

Disentangle changed inputs and output distribution from a changing label relationship. Delay affects when performance can be measured. Start with the unchanged drift arm, then compare the shifted arm's alert rate, review burden, mature precision and sample prevalence. Explain why more alerts or higher AP can coexist with lower precision at the same threshold.

## Interview questions

- Which parts of a ledger transaction are available before authorization and after posting?
- Why do anomaly scores require a separate threshold policy from a top-K retrospective ranking?
- When do LOF's novelty and training-set APIs answer different questions?
- How could a model learn a snapshot-boundary shortcut without receiving a literal outcome label?
- How do you preserve reproducible behavior through a registry rollback?
- What evidence would distinguish input drift from a change in the relationship between features and outcomes?

[Methodology](../anomaly_detection_methodology.md) · [Reproduction](../../reports/milestone_6_validation.md)
