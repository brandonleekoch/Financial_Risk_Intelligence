# Milestone 6 validation

Measured December 7, 2026. The enhanced transaction workflow built all five million research features and scored all five million with a verified portable ridge model. The common model comparison used bounded held-out samples. Development ridge achieved AP of 0.2882 at 0.973% sample prevalence. Performance weakened when duplicate-payment examples were withheld. The monitoring intervention raised alert volume from 1.09% to 7.40%. Mature precision improved as the injected prevalence rose, while the false-positive rate and Brier score worsened.

## Architecture and measured data

This implementation starts from the verified Milestone 5 merge `122694019a7ae38eb92680517063753579b9ba23`. Feature generation reads the same observable Parquet contract as the warehouse's `research.transactions` view without loading credit performance or market inputs. Borrower-sharded DuckDB windows preserve chronological history. The evaluator separately joins truth. MLflow stores local experiments and portable model versions, and the scorer consumes verified Parquet and declarative artifact data. Separate lifecycle receipts track human-directed synthetic approvals, rollback and negative gates.

| Profile | Borrowers | Legacy events | Legacy injected | Enhanced events | Enhanced injected | Enhanced feature columns | Feature storage |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | 2,000 | 25,000 | 250 | 25,000 | 250 | 30 | 1.9 MiB |
| development | 20,000 | 500,000 | 5,000 | 500,000 | 5,000 | 30 | 37.6 MiB |
| research | 100,000 | 5,000,000 | 50,000 | 5,000,000 | 50,000 | 30 | 382.9 MiB |

All regenerated legacy checksums matched the preserved snapshots, and each enhanced seed-127 repeat matched its raw source fingerprint. Below, the feature snapshot checksums include sorted Parquet partitions and exclude elapsed runtime.

- Small raw `86d0a3815821be40f2ecd29ead672b4daba5bdc9167e910f148420c0b046437d`. Feature snapshot `12c3c0d65d5e041edf545415182d35e8043c3e4188570f99a58d05aa6a4d018f`.
- Development raw `f98cf6c32c92774bbe729f9f1a2ed356de266a7d4353fa71cdde13e44fa0c9f6`. Feature snapshot `49e0f2cbd4abf41d511fb76820e2c24f2850ebfe9c1d7f6bb1e72260a396ace0`.
- Research raw `7cc48d3e9539d8be7ae0ca3057dd3820dfe6615f915227b4300597a38c802b5d`. Feature snapshot `ef6aa2e5b63d2fdf1edf5778e2e338524d75b10327a33e348d4cac0f4448a4e2`.

## Original simulation audit

| Research legacy family | Rows | Borrowers | First event | Last event | Median amount cents | Same-timestamp matches | At 97,500 cents |
| --- | --- | --- | --- | --- | --- | --- | --- |
| balance_movement | 8,300 | 7,951 | 2015-02-07 07:40:20 | 2024-12-31 19:53:48 | 358,890 | 13 | 1 |
| coordinated_cluster | 8,300 | 7,980 | 2024-12-31 23:59:00 | 2024-12-31 23:59:29 | 97,500 | 4 | 8,300 |
| duplicate_payment | 8,350 | 8,022 | 2015-02-16 09:42:32 | 2024-12-31 22:20:12 | 6,132 | 8,303 | 0 |
| frequency_burst | 8,350 | 50 | 2024-12-31 23:45:00 | 2024-12-31 23:45:59 | 6,127 | 0 | 0 |
| large_amount | 8,350 | 8,010 | 2015-01-06 18:25:02 | 2024-12-31 23:26:34 | 204,225 | 7 | 0 |
| ordinary | 4,950,000 | 100,000 | 2015-01-01 03:39:27 | 2024-12-31 23:59:44 | 6,027 | 8,269 | 0 |
| rare_category | 8,350 | 8,040 | 2015-02-16 12:22:21 | 2024-12-31 20:32:44 | 6,067 | 14 | 0 |

The legacy generator selects cases inside each borrower batch. A burst picks one borrower in a batch and schedules all injected burst rows in the final 15-minute window. The final 60 seconds contain the synchronized cluster groups, all with fixed amount and online channel. Rare category uses a value absent from the base category draw. A copied payment can leave a nominally ordinary counterpart and may be overwritten by another injection. The full same-timestamp match audit measures that relationship, while prediction histories explicitly exclude peers at the timestamp. Legacy test statistics therefore cannot be compared with independently collected outcomes.

The enhanced generator distributes cases through the calendar and includes benign spending with similar signals. It varies spending scale, account frequency, preferences, timing, recurring payments and legitimate repeats. Some shortcuts remain in how cases are constructed. No latent fields or IDs enter the model matrix. Long tail, posting tie-break, cold starts and cross-account lookback definitions are in the exported feature registry. Future-transaction perturbation preserved earlier entries exactly.

## Chronological forecast cohorts

| Profile | Validation begins | Test begins | Train population / sample | Validation population / sample | Test population / sample | Test sample anomalies |
| --- | --- | --- | --- | --- | --- | --- |
| small | 2016-08-25 | 2017-04-12 | 11,287 / 11,287 | 5,695 / 5,695 | 8,018 / 8,018 | 88 |
| development | 2017-10-01 | 2018-10-19 | 226,490 / 50,000 | 115,446 / 30,000 | 158,064 / 30,000 | 292 |
| research | 2020-07-02 | 2022-08-08 | 2,273,393 / 50,000 | 1,154,107 / 30,000 | 1,572,500 / 30,000 | 323 |

Isolation Forest uses up to 20,000 training sample rows and LOF uses at most 2,500 reference rows. Models evaluate natural-prevalence hash samples above the eligible cohort limits. LOF skips reference-set metrics. Train-only preprocessing is reused for validation and inference. The first validation block calibrates supervised scores and the later block sets the review threshold. The final test does not select the threshold. Final test score distributions, ROC, PR, calibration and confusion outputs are local artifacts. Statistical scores and raw novelty scores do not represent probabilities.

## Test model results

### Small

| Model | AP | ROC-AUC | Fixed precision | Fixed recall | Alerts / 1,000 | Brier | Log loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| stat_context | 0.0139 | 0.5739 | 0.00% | 0.00% | 7.1 | — | — |
| isolation_forest | 0.0248 | 0.6672 | 6.67% | 5.68% | 9.4 | — | — |
| lof | 0.0229 | 0.6578 | 1.40% | 2.27% | 17.8 | — | — |
| pca | 0.0963 | 0.6402 | 7.20% | 10.23% | 15.6 | — | — |
| mahalanobis | 0.0375 | 0.6925 | 6.12% | 10.23% | 18.3 | — | — |
| logistic | 0.2385 | 0.7147 | 18.70% | 26.14% | 15.3 | 0.0094 | 0.0551 |
| ridge | 0.2293 | 0.7170 | 22.99% | 22.73% | 10.9 | 0.0095 | 0.0521 |
| boosted | 0.2043 | 0.7684 | 30.00% | 23.86% | 8.7 | 0.0096 | 0.0513 |
| heldout_ridge | 0.1439 | 0.6991 | 14.69% | 23.86% | 17.8 | 0.0102 | 0.0552 |

The ridge AP borrower-cluster bootstrap interval was 0.1374 to 0.3331. Portable maximum absolute score error was 0.

### Development

| Model | AP | ROC-AUC | Fixed precision | Fixed recall | Alerts / 1,000 | Brier | Log loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| stat_context | 0.0174 | 0.6175 | 1.84% | 1.03% | 5.4 | — | — |
| isolation_forest | 0.0199 | 0.6627 | 1.97% | 2.74% | 13.6 | — | — |
| lof | 0.0244 | 0.6667 | 4.43% | 9.59% | 21.1 | — | — |
| pca | 0.1033 | 0.6613 | 8.67% | 14.04% | 15.8 | — | — |
| mahalanobis | 0.0399 | 0.6937 | 8.58% | 13.70% | 15.5 | — | — |
| logistic | 0.2864 | 0.7855 | 25.59% | 29.79% | 11.3 | 0.0078 | 0.0426 |
| ridge | 0.2882 | 0.7727 | 26.42% | 28.77% | 10.6 | 0.0078 | 0.0428 |
| boosted | 0.2656 | 0.8043 | 28.44% | 31.16% | 10.7 | 0.0081 | 0.0427 |
| heldout_ridge | 0.2157 | 0.7530 | 20.79% | 25.34% | 11.9 | 0.0084 | 0.0461 |

The ridge AP borrower-cluster bootstrap interval was 0.2398 to 0.3366. Portable maximum absolute score error was 0.

### Research

| Model | AP | ROC-AUC | Fixed precision | Fixed recall | Alerts / 1,000 | Brier | Log loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| stat_context | 0.0180 | 0.5887 | 5.20% | 4.02% | 8.3 | — | — |
| isolation_forest | 0.0198 | 0.6472 | 2.51% | 3.10% | 13.3 | — | — |
| lof | 0.0833 | 0.6657 | 9.22% | 18.27% | 21.3 | — | — |
| pca | 0.0961 | 0.6524 | 7.87% | 12.38% | 16.9 | — | — |
| mahalanobis | 0.0629 | 0.6980 | 12.64% | 17.65% | 15.0 | — | — |
| logistic | 0.2608 | 0.8134 | 23.76% | 26.63% | 12.1 | 0.0089 | 0.0463 |
| ridge | 0.2626 | 0.8066 | 25.34% | 28.48% | 12.1 | 0.0089 | 0.0466 |
| boosted | 0.2540 | 0.8218 | 30.53% | 30.34% | 10.7 | 0.0091 | 0.0464 |
| heldout_ridge | 0.1846 | 0.7897 | 20.16% | 22.91% | 12.2 | 0.0097 | 0.0499 |

The ridge AP borrower-cluster bootstrap interval was 0.2203 to 0.3109. Portable maximum absolute score error was 0.

An independent post-inference join evaluated the ridge model on the full chronological test slice. It did not change thresholds or model weights.

| Profile | Full test rows | Positives | Fixed alerts | Detected | AP | ROC-AUC | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| development | 158,064 | 1,548 | 1,627 | 420 | 0.2674 | 0.7652 | 25.81% | 27.13% |
| research | 1,572,500 | 16,192 | 18,788 | 4,449 | 0.2613 | 0.7986 | 23.68% | 27.48% |

Legacy small ridge AP was 0.4378 versus 0.2293 on enhanced small. The alternate small run used seed 311, 2% target prevalence, 0.7 severity, 6,000 training sample rows and a 1,000-row LOF reference. Ridge AP there was 0.2745 at 2.12% prevalence. Changes were intentionally combined in this sensitivity run, so their individual effects remain unidentified.

| Development prior-history count | Full test n | Anomalies | Alerts | Detected | Recall |
| --- | --- | --- | --- | --- | --- |
| 0 | 585 | 9 | 11 | 0 | 0.00% |
| 1–5 | 7,178 | 62 | 71 | 17 | 27.42% |
| 21+ | 92,540 | 910 | 1,028 | 260 | 28.57% |
| 6–20 | 57,761 | 567 | 517 | 143 | 25.22% |

## Detection families and review budget

| Detector | Injected family | Test n | Flagged | Fixed-threshold detection |
| --- | --- | --- | --- | --- |
| isolation_forest | balance_movement | 55 | 1 | 1.82% |
| isolation_forest | coordinated_cluster | 55 | 0 | 0.00% |
| isolation_forest | duplicate_payment | 44 | 6 | 13.64% |
| isolation_forest | frequency_burst | 56 | 1 | 1.79% |
| isolation_forest | large_amount | 39 | 0 | 0.00% |
| isolation_forest | rare_category | 43 | 0 | 0.00% |
| ridge | balance_movement | 55 | 3 | 5.45% |
| ridge | coordinated_cluster | 55 | 0 | 0.00% |
| ridge | duplicate_payment | 44 | 28 | 63.64% |
| ridge | frequency_burst | 56 | 44 | 78.57% |
| ridge | large_amount | 39 | 2 | 5.13% |
| ridge | rare_category | 43 | 7 | 16.28% |
| heldout_ridge | balance_movement | 55 | 5 | 9.09% |
| heldout_ridge | coordinated_cluster | 55 | 0 | 0.00% |
| heldout_ridge | duplicate_payment | 44 | 10 | 22.73% |
| heldout_ridge | frequency_burst | 56 | 44 | 78.57% |
| heldout_ridge | large_amount | 39 | 2 | 5.13% |
| heldout_ridge | rare_category | 43 | 13 | 30.23% |

| Model | Duplicate cases | AP against ordinary | Fixed recall |
| --- | --- | --- | --- |
| isolation_forest | 44 | 0.0129 | 13.64% |
| lof | 44 | 0.0084 | 2.27% |
| pca | 44 | 0.0402 | 6.82% |
| ridge | 44 | 0.5167 | 63.64% |
| heldout_ridge | 44 | 0.0542 | 22.73% |

Only held-out ridge removes duplicates from supervised fitting, calibration and threshold search. Isolation Forest, LOF and PCA fit without labels while retaining those events in their unlabeled training populations. They are useful comparison ranks rather than strictly held-out-family estimators.

| Scope | Review share | Alerts | Detection | False alerts | Precision | Recall | Lift |
| --- | --- | --- | --- | --- | --- | --- | --- |
| overall | 0.10% | 30 | 30 | 0 | 100.00% | 10.27% | 102.7 |
| overall | 0.50% | 150 | 77 | 73 | 51.33% | 26.37% | 52.7 |
| overall | 1.00% | 300 | 83 | 217 | 27.67% | 28.42% | 28.4 |
| overall | 2.00% | 600 | 99 | 501 | 16.50% | 33.90% | 17.0 |
| overall | 5.00% | 1500 | 122 | 1378 | 8.13% | 41.78% | 8.4 |
| monthly | 0.10% | 27 | 24 | 3 | 88.89% | 8.22% | 91.3 |
| monthly | 0.50% | 141 | 73 | 68 | 51.77% | 25.00% | 53.2 |
| monthly | 1.00% | 292 | 83 | 209 | 28.42% | 28.42% | 29.2 |
| monthly | 2.00% | 593 | 97 | 496 | 16.36% | 33.22% | 16.8 |
| monthly | 5.00% | 1492 | 123 | 1369 | 8.24% | 42.12% | 8.5 |

| Hypothetical review USD | Penalty per miss USD | Review cost | Review + missed case costs | Associated flagged anomaly amounts |
| --- | --- | --- | --- | --- |
| $2.00 | $25.00 | $636.00 | $5,836.00 | $71,449.36 |
| $2.00 | $100.00 | $636.00 | $21,436.00 | $71,449.36 |
| $8.00 | $25.00 | $2,544.00 | $7,744.00 | $71,449.36 |
| $8.00 | $100.00 | $2,544.00 | $23,344.00 | $71,449.36 |
| $20.00 | $25.00 | $6,360.00 | $11,560.00 | $71,449.36 |
| $20.00 | $100.00 | $6,360.00 | $27,160.00 | $71,449.36 |

Review amounts are transaction amounts, and miss penalties are educational assumptions. Reasons come from observed amount deviation, recent frequency, matching payments, category rarity and reconstructed balance behavior. Training output also includes ridge contributions, PCA reconstruction residuals and permutation importance. A fixed threshold and retrospective top-K answer different capacity questions.

## Local MLflow, risk governance and replay

| Profile | Completed runs | Failed fits | Statistical / logistic / ridge versions | Passing candidates |
| --- | --- | --- | --- | --- |
| small | 16 | 0 | 1 / 2 / 3 | 3 |
| development | 16 | 0 | 1 / 2 / 3 | 3 |
| research | 16 | 0 | 1 / 2 / 3 | 3 |

Each local store has independent version numbering. The development research runs and exact replay record can be inspected via their MLflow run IDs. The sample below gives the final verified candidate runs. Registered hashes and fitted encoders are checked before scoring.

- stat_context, version 1, run `1ef5f9c8052e4e608914bb58b106dc49`.
- logistic, version 2, run `3b614bef88e346d8a395667cc41180e3`.
- ridge, version 3, run `f48e9a83612e4a20849ad5c12b4fc404`.

The controlled lifecycle approved version 1, set ridge version 3 as challenger and temporary champion, and rolled champion from 3 back to 1. Candidate 4 failed the parity gate negative control and champion remained 1. The actor was codex-synthetic-research and each decision recorded an explicit purpose. Earlier credit PD lineage run `5e8a10cd59d04f8ca66dfe3fb62595e1` logged the data fingerprint, original chronology, model choice and metrics without altering prior scores.

Two development version-3 replay jobs on the same feature snapshot produced identical prediction hashes. Scoring timestamps differ by design. The portable scoring format executes only fixed project operations from coefficient or rule data, with no pickle or joblib deserialization. Monitoring cannot promote a model.

## Drift and delayed performance

| Arm | Comparison population | Sample rows | Drift flags | Alert rate | Mature labels | Mature precision | Mature AP | Model disagreement |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | 8,319 | 8,000 | 12 | 1.09% | 6572 | 26.03% | 0.2700 | 1.79% |
| shift | 10,624 | 8,000 | 18 | 7.40% | 6599 | 40.17% | 0.4482 | 8.00% |

The unchanged arm retains ordinary temporal shift and is compared with an earlier training reference. The shifted arm intervenes on the same small source after April 1, 2017. It includes changed spending, volume, category, channel and missingness, stronger amounts on existing cases and a new rapid reversal family. Mature labels require at least 30 days at the December 15, 2017 as-of. The malformed arm failed the input contract. PSI, KS, Wasserstein, Jensen–Shannon, missing rates, score drift and alert disagreement describe effects. The change in mature precision is observed label-aware evidence in the simulation. Neither drift nor p-values identify real concept drift.

## Resource and reproducibility checks

| Profile | Generation seconds incl. checksums | Feature seconds / RSS | Training seconds / RSS | Scoring seconds / RSS | Scored rows / s | Score and alert storage |
| --- | --- | --- | --- | --- | --- | --- |
| small | 3.09 | 0.89 / 213 MiB | 93.37 / 504 MiB | 1.24 / 414 MiB | 20,215 | 0.6 MiB |
| development | 8.41 | 39.96 / 283 MiB | 137.46 / 636 MiB | 8.30 / 494 MiB | 60,265 | 13.1 MiB |
| research | 82.89 | 130.00 / 459 MiB | 68.62 / 1435 MiB | 19.93 / 646 MiB | 250,927 | 124.6 MiB |

Measured model code `5d7bab6975146683a55deb2b1be18863a82ba5f0`. Dependencies include mlflow 3.18.0, numpy 2.5.5, scipy 1.18.1, scikit-learn 1.9.1, pandas 3.1.2, duckdb 1.5.6, pyarrow 25.0.1. Available resources were two CPU cores, 8 GiB RAM and about 4.4 GiB free disk before the experiment. Wall times overlap other verification. Research scoring covers every feature row across train, validation and test dates as a throughput exercise. The independent comparison evaluates the final test dates only.

- All 92 tests passed, including all 82 existing milestone tests. Ruff lint and formatting, uv lock consistency and Git whitespace checks passed.
- Original legacy snapshots reproduced 25,000, 500,000 and 5,000,000 events and their 250, 5,000 and 50,000 labels. The rerun of the small foundation validated all 20 controls.
- Earlier small credit reproduced 1,193 origination and 21,870 behavioral scores. Market reproduced 20,790 forecasts, portfolio reproduced 3,780 daily observations, macro reproduced 2,262 forecast rows, and stress reproduced the credit and market tables exactly.
- Independent math checks covered bound timestamps, reconstructed balances, repeat matching, concentration, alert capacity ties, Brier and PSI. Separate registry tests checked path restrictions, tampering, promotion denial, rollback, model equivalence and delayed labels.
- Representative charts use synthetic outputs. [Development precision–recall](milestone_6_figures/precision_recall.png) · [Review capacity](milestone_6_figures/alert_capacity.png) · [Scenario detection](milestone_6_figures/family_detection.png) · [Monitoring drift](milestone_6_figures/monitoring_drift.png) · [Registry decisions](milestone_6_figures/model_lifecycle.png)

## Reproduce

Use fresh output paths. The registry commands assume a fresh store and the default detector order.

```sh
uv sync --locked
for profile in small development research; do
  uv run --locked fri generate --profile "$profile" --snapshot "data/legacy-$profile"
  uv run --locked fri anomaly-generate --profile "$profile" --snapshot "data/anomaly-$profile"
  uv run --locked fri anomaly-features --snapshot "data/anomaly-$profile" --output "data/anomaly-features-$profile"
  uv run --locked fri anomaly-train --snapshot "data/anomaly-$profile" --features "data/anomaly-features-$profile" --output "artifacts/anomaly-$profile" --store "artifacts/mlops-$profile"
done
uv run --locked fri anomaly-score --features data/anomaly-features-research --model 3 --output artifacts/research-replay --store artifacts/mlops-research

store=artifacts/mlops-small
uv run --locked fri model-lifecycle validate --model 1 --store "$store"
uv run --locked fri model-lifecycle promote --model 1 --actor researcher --reason "Approve synthetic baseline" --store "$store"
uv run --locked fri model-lifecycle challenge --model 3 --actor researcher --reason "Compare synthetic ridge" --store "$store"
uv run --locked fri model-lifecycle promote --model 3 --actor researcher --reason "Temporary research validation" --store "$store"
uv run --locked fri model-lifecycle rollback --actor researcher --reason "Restore approved baseline" --store "$store"
uv run --locked fri anomaly-drift --snapshot data/anomaly-small --model 3 --since 2017-04-01 --as-of 2017-12-15 --output artifacts/anomaly-drift --store "$store"

uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
git diff origin/main --check
```

## Completion and limits

The software, research workflows, full-scale feature/scoring paths and locally governed lifecycle completed. Inputs and labels are synthetic, with generator-specific patterns, imperfect matching proxies, deterministic interventions and short low-count subgroups. The large comparative fits and LOF evaluation are bounded samples. Only the declared rule/linear formats are approved for deterministic reload here. Production scoring, confirmed loss outcomes, empirical fraud validation, AML decisions and the interactive terminal remain outside the milestone. [Methodology](../docs/anomaly_detection_methodology.md) · [Model cards](../docs/anomaly_model_cards.md) · [Learning curriculum](../docs/learning/anomaly_detection_mlops.md)
