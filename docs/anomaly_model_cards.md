# Synthetic transaction anomaly model cards

| Item | Contextual statistical score | Ridge logistic score | Isolation Forest challenger |
| --- | --- | --- | --- |
| Method | Maximum of robust amount, borrower deviation, recent velocity and duplicate signals | Ridge-penalized log odds using coded transaction context, optionally sigmoid calibrated | 80 random isolation trees fitted to sampled prior observations |
| Intended use | Transparent research baseline and severity triage | Local research of synthetic injected-event ranking | Unsupervised research and robustness comparison |
| Fitted input | Prior training statistics and the released post-event feature registry | Training-only numeric scale/missingness and category encodings with observable histories | Same observable registry and fitted numeric/categorical encoding |
| Interpretation | Higher score is more unusual, with threshold set from the later validation block | Bounded model probability for a simulator label and exact raw-logit feature contributions | Negative score-samples is higher anomaly rank, and heuristic reasons would not be tree attributions |
| Local lifecycle | Declarative JSON and SHA-256 validation | Declarative JSON and SHA-256 validation | Experiment metrics and hyperparameters logged. No executable registry flavor is stored |
| Known weaknesses | Heavy-tailed genuine transactions can exceed amount rules, and cold accounts lack historical context | Injection shortcuts, concept changes, rare family limits, and unsuitable calibration outside the simulation | Mixed-type features and unusual legitimate transactions can dominate path scores |
| Monitoring | Amount, velocity, duplicates, alert volume and data coverage | Same checks plus score distribution, calibration and delayed precision, AP and recall | Drift and alert capacity comparison on bounded samples |

All three research designs use fictional account ledgers and independently held-out chronological periods. The validation report contains measured dataset sizes, prevalence, model performance and anomaly family rates. The registry inventory identifies concrete version IDs, hashes and runs for each portable candidate. The local demonstration approves the statistical version first, assigns ridge as challenger and temporarily as champion, then rolls back to the statistical version.

Any local promotion needs a validated artifact and an explicit approval record. Suspend use or review when verification fails, an unapproved schema arrives or volume exceeds analyst assumptions. A rollback must target a verified nonretired artifact. This workflow must not be used for account actions, payment denials, financial-crime determinations, employee assessments or production financial decisions.

[Validation report](../reports/milestone_6_validation.md) · [Methodology and lifecycle](anomaly_detection_methodology.md)
