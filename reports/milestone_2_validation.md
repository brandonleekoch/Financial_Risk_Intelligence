# Milestone 2 validation

Measured December 6, 2026. The implementation was rerun on all three profiles from the Milestone 1 merge foundation. Development and research used the 12-month target. Small used six months with monthly behavioral landmarks as a functional check, because three strictly purged 12-month windows do not fit the 36-month panel.

Development selected sigmoid-calibrated logistic regression for both cohorts. Test ranking exceeded the empirical baselines. Model PDs remained too high relative to defaults, which contributed to overprediction of fully matured expected losses. Research also completed at 250,000 loans. Its behavioral selection changed to seven-leaf gradient boosting. These are synthetic loan-level measurements from one simulator configuration.

## Architecture and data

The credit CLI validates and registers the existing Parquet snapshot. DuckDB extracts the contractual and borrower features plus backward-looking monthly servicing features. A separate outcome join assembles terminal events, opening EAD and dated recoveries. The Python pipeline purges split-crossing labels, fits training-only transforms and model candidates, selects on early validation, calibrates on the later validation period and evaluates on frozen test windows. No external acquisition was required. The existing generator, warehouse controls and public adapters were retained.

The run used the locked Python environment. There were two cgroup CPU cores, 8 GiB of configured memory and 7.5 GiB of free workspace disk at the start. Runtime is wall time from the measured runs in seconds, and peak RSS is process high-water resident memory in MiB. The credit command rechecks the data quality gates. Concurrent local checks and filesystem cache can affect runtime.

| Profile | Borrowers | Loans | Loan-month rows | Transactions | Generation s | Load s | Credit s | Credit RSS MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | 2,000 | 5,000 | 76,379 | 25,000 | 2.682 | 0.926 | 12.50 | 490.4 |
| development | 20,000 | 50,000 | 1,197,106 | 500,000 | 4.597 | 2.651 | 29.12 | 1,002.9 |
| research | 100,000 | 250,000 | 8,281,523 | 5,000,000 | 38.997 | 18.214 | 120.52 | 2,523.3 |

Code measured at `3d41d3d34f57a7476ac4bc99570feacedd75be32`. Generation seed 127 and batch size 2,000. Python 3.12.14. numpy 2.5.5, pandas 3.1.2, duckdb 1.5.6, scikit-learn 1.9.1, pyarrow 25.0.1, scipy 1.18.1.

- Small fingerprint `b6f2d969ead1a7b982931240df644da1ec8c7f6387280177ab1a992bdcc80aaf`.
- Development fingerprint `b0fb869c475690ca4823785465f5874d4dd6394959658a2121f1f08a62ba96bb`.
- Research fingerprint `6ecf3b7f191feae602c6ff2aa7e3a5ddc16ffae1ce295db2b65d82b789bece2e`.

## Cohorts and feature availability

| Profile | Horizon | Behavioral stride | Train end | Validation end | Test end |
| --- | --- | --- | --- | --- | --- |
| small | 6 | 1 | 2016-02-01 | 2016-12-01 | 2018-01-01 |
| development | 12 | 3 | 2016-09-01 | 2018-04-01 | 2020-01-01 |
| research | 12 | 6 | 2019-01-01 | 2022-05-01 | 2025-01-01 |

| Profile | Cohort | Split | First to last cutoff | Landmarks | Loans | Borrowers | Defaults | Prepaid | Paid | PD rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | origination | train | 2015-01-01 to 2015-07-01 | 806 | 806 | 361 | 24 | 30 | 0 | 2.98% |
| small | origination | validation | 2016-02-01 to 2016-05-01 | 610 | 610 | 339 | 48 | 17 | 0 | 7.87% |
| small | origination | test | 2016-12-01 to 2017-06-01 | 1,193 | 1,193 | 566 | 29 | 33 | 0 | 2.43% |
| small | behavioral | train | 2015-02-01 to 2015-07-01 | 1,912 | 664 | 305 | 86 | 51 | 0 | 4.50% |
| small | behavioral | validation | 2016-02-01 to 2016-05-01 | 7,242 | 2,094 | 928 | 547 | 196 | 0 | 7.55% |
| small | behavioral | test | 2016-12-01 to 2017-06-01 | 21,870 | 3,753 | 1,718 | 594 | 633 | 0 | 2.72% |
| development | origination | train | 2015-01-01 to 2015-08-01 | 5,790 | 5,790 | 2,592 | 613 | 273 | 0 | 10.59% |
| development | origination | validation | 2016-09-01 to 2017-03-01 | 6,204 | 6,204 | 3,062 | 405 | 307 | 0 | 6.53% |
| development | origination | test | 2018-04-01 to 2018-12-01 | 8,235 | 8,235 | 3,852 | 111 | 488 | 0 | 1.35% |
| development | behavioral | train | 2015-04-01 to 2015-07-01 | 5,339 | 4,027 | 1,891 | 698 | 232 | 0 | 13.07% |
| development | behavioral | validation | 2016-10-01 to 2017-01-01 | 32,055 | 17,650 | 8,121 | 2,242 | 1,615 | 41 | 6.99% |
| development | behavioral | test | 2018-04-01 to 2018-10-01 | 85,059 | 32,099 | 15,053 | 1,542 | 4,556 | 8,724 | 1.81% |
| research | origination | train | 2015-01-01 to 2017-12-01 | 74,267 | 74,267 | 30,351 | 5,972 | 3,697 | 0 | 8.04% |
| research | origination | validation | 2019-01-01 to 2021-04-01 | 59,917 | 59,917 | 25,333 | 4,803 | 2,897 | 0 | 8.02% |
| research | origination | test | 2022-05-01 to 2023-12-01 | 43,660 | 43,660 | 18,799 | 1,044 | 2,302 | 0 | 2.39% |
| research | behavioral | train | 2015-07-01 to 2017-07-01 | 153,093 | 59,084 | 25,155 | 10,894 | 7,793 | 2,664 | 7.12% |
| research | behavioral | validation | 2019-01-01 to 2021-01-01 | 418,731 | 126,211 | 58,080 | 33,226 | 19,155 | 57,614 | 7.93% |
| research | behavioral | test | 2022-07-01 to 2023-07-01 | 257,989 | 109,179 | 58,046 | 7,014 | 13,041 | 36,979 | 2.72% |

| Profile | Cohort | Immature excluded | Of those, unresolved/censored | Other purged or outside split |
| --- | --- | --- | --- | --- |
| small | origination | 596 | 582 | 1,795 |
| small | behavioral | 23,585 | 23,089 | 20,858 |
| development | origination | 8,553 | 8,197 | 21,218 |
| development | behavioral | 132,793 | 119,535 | 127,120 |
| research | origination | 20,187 | 19,391 | 51,969 |
| research | behavioral | 187,268 | 160,891 | 297,516 |

The fixed-horizon splits above contain zero censored records. Behavioral landmarks also exclude loans without an installment at that cutoff on the selected grid and closed loans. Borrower IDs are used for grouping and loan IDs are used for joining and aggregating.

The origination allowlist includes product, score, income, DTI, employment months, historical delinquencies, utilization, principal, APR, term, contractual installment, LTV and two income ratios. Behavioral features add loan age, remaining term, balance, DPD, maximum DPD, cumulative miss frequency and trailing payment and balance changes. The perturbation test modified all future balance, delinquency and payment values and verified the earlier features were identical. It also removed the latent-truth view from the session before recomputing predictors.

## Default models and scorecards

The candidate menu includes two empirical baselines, logistic regression with C of 100,000 and 0.1, quantile/WOE logistic scorecards, and 100-iteration histogram gradient boosting capped at seven or 15 leaves. Train-only thresholds for binning, median imputation, scaling and one-hot encodings are reused in later windows. Neither class reweighting nor resampling changes prevalence.

### Small

| Cohort | Model | ROC-AUC | Average precision | Brier | Log loss | Mean PD |
| --- | --- | --- | --- | --- | --- | --- |
| origination | overall | 0.5000 | 0.0243 | 0.0237 | 0.1149 | 0.0298 |
| origination | product | 0.6580 | 0.0387 | 0.0237 | 0.1135 | 0.0293 |
| origination | logistic | 0.8417 | 0.2774 | 0.0205 | 0.0923 | 0.0315 |
| origination | ridge_logistic | 0.8828 | 0.2620 | 0.0208 | 0.0868 | 0.0299 |
| origination | scorecard | 0.8496 | 0.1760 | 0.0223 | 0.0932 | 0.0299 |
| origination | boosted_7 | 0.7834 | 0.1694 | 0.0232 | 0.1067 | 0.0243 |
| origination | boosted_15 | 0.7955 | 0.1525 | 0.0235 | 0.1083 | 0.0212 |
| origination | selected | 0.8828 | 0.2620 | 0.0229 | 0.0994 | 0.0584 |
| behavioral | overall | 0.5000 | 0.0272 | 0.0267 | 0.1290 | 0.0450 |
| behavioral | product | 0.5334 | 0.0298 | 0.0268 | 0.1291 | 0.0448 |
| behavioral | logistic | 0.8083 | 0.1336 | 0.0319 | 0.1286 | 0.0676 |
| behavioral | ridge_logistic | 0.8424 | 0.1911 | 0.0270 | 0.1160 | 0.0640 |
| behavioral | scorecard | 0.7835 | 0.1133 | 0.0294 | 0.1223 | 0.0498 |
| behavioral | boosted_7 | 0.8026 | 0.1211 | 0.0262 | 0.1110 | 0.0302 |
| behavioral | boosted_15 | 0.7822 | 0.1198 | 0.0271 | 0.1197 | 0.0276 |
| behavioral | selected | 0.8424 | 0.1911 | 0.0287 | 0.1257 | 0.0770 |

- Origination selected `ridge_logistic` with sigmoid calibration. Last tuning and first calibration cutoffs were 2016-03-01 and 2016-04-01. Test calibration intercept and slope were -0.6377 and 1.2320. The borrower-clustered 95% Brier interval was 0.0192 to 0.0280. Confusion counts (TN, FP, FN, TP) were [872, 292, 5, 24] at the validation threshold 0.0627.
- Behavioral selected `ridge_logistic` with sigmoid calibration. Last tuning and first calibration cutoffs were 2016-03-01 and 2016-04-01. Test calibration intercept and slope were -0.9615 and 1.1515. The borrower-clustered 95% Brier interval was 0.0256 to 0.0323. Confusion counts (TN, FP, FN, TP) were [14744, 6532, 109, 485] at the validation threshold 0.0762.

### Development

| Cohort | Model | ROC-AUC | Average precision | Brier | Log loss | Mean PD |
| --- | --- | --- | --- | --- | --- | --- |
| origination | overall | 0.5000 | 0.0135 | 0.0218 | 0.1407 | 0.1059 |
| origination | product | 0.5325 | 0.0149 | 0.0222 | 0.1413 | 0.1064 |
| origination | logistic | 0.9080 | 0.1430 | 0.0272 | 0.1240 | 0.0977 |
| origination | ridge_logistic | 0.9084 | 0.1440 | 0.0267 | 0.1239 | 0.0981 |
| origination | scorecard | 0.8940 | 0.1287 | 0.0270 | 0.1262 | 0.0997 |
| origination | boosted_7 | 0.8908 | 0.1403 | 0.0266 | 0.1231 | 0.0965 |
| origination | boosted_15 | 0.8884 | 0.1192 | 0.0279 | 0.1226 | 0.0946 |
| origination | selected | 0.9080 | 0.1430 | 0.0162 | 0.0768 | 0.0513 |
| behavioral | overall | 0.5000 | 0.0181 | 0.0305 | 0.1745 | 0.1307 |
| behavioral | product | 0.5687 | 0.0215 | 0.0304 | 0.1736 | 0.1303 |
| behavioral | logistic | 0.8318 | 0.1307 | 0.0363 | 0.1563 | 0.1176 |
| behavioral | ridge_logistic | 0.8319 | 0.1313 | 0.0358 | 0.1561 | 0.1180 |
| behavioral | scorecard | 0.8176 | 0.0963 | 0.0366 | 0.1611 | 0.1221 |
| behavioral | boosted_7 | 0.8095 | 0.1034 | 0.0336 | 0.1461 | 0.1061 |
| behavioral | boosted_15 | 0.8010 | 0.0889 | 0.0362 | 0.1491 | 0.1056 |
| behavioral | selected | 0.8318 | 0.1307 | 0.0210 | 0.0968 | 0.0576 |

- Origination selected `logistic` with sigmoid calibration. Last tuning and first calibration cutoffs were 2016-11-01 and 2016-12-01. Test calibration intercept and slope were -1.1722 and 1.2059. The borrower-clustered 95% Brier interval was 0.0139 to 0.0178. Confusion counts (TN, FP, FN, TP) were [6331, 1793, 12, 99] at the validation threshold 0.0629.
- Behavioral selected `logistic` with sigmoid calibration. Last tuning and first calibration cutoffs were 2016-10-01 and 2017-01-01. Test calibration intercept and slope were -1.3484 and 0.9872. The borrower-clustered 95% Brier interval was 0.0196 to 0.0219. Confusion counts (TN, FP, FN, TP) were [59718, 23799, 304, 1238] at the validation threshold 0.0569.

### Research

| Cohort | Model | ROC-AUC | Average precision | Brier | Log loss | Mean PD |
| --- | --- | --- | --- | --- | --- | --- |
| origination | overall | 0.5000 | 0.0239 | 0.0265 | 0.1421 | 0.0804 |
| origination | product | 0.5288 | 0.0258 | 0.0266 | 0.1421 | 0.0804 |
| origination | logistic | 0.8560 | 0.1838 | 0.0284 | 0.1222 | 0.0797 |
| origination | ridge_logistic | 0.8558 | 0.1838 | 0.0283 | 0.1222 | 0.0797 |
| origination | scorecard | 0.8455 | 0.1206 | 0.0287 | 0.1248 | 0.0801 |
| origination | boosted_7 | 0.8539 | 0.1781 | 0.0283 | 0.1225 | 0.0798 |
| origination | boosted_15 | 0.8512 | 0.1740 | 0.0286 | 0.1230 | 0.0798 |
| origination | selected | 0.8560 | 0.1838 | 0.0380 | 0.1538 | 0.1108 |
| behavioral | overall | 0.5000 | 0.0272 | 0.0284 | 0.1437 | 0.0712 |
| behavioral | product | 0.5654 | 0.0319 | 0.0282 | 0.1417 | 0.0690 |
| behavioral | logistic | 0.7681 | 0.1526 | 0.0262 | 0.1146 | 0.0416 |
| behavioral | ridge_logistic | 0.7682 | 0.1527 | 0.0261 | 0.1146 | 0.0416 |
| behavioral | scorecard | 0.7963 | 0.1355 | 0.0264 | 0.1140 | 0.0486 |
| behavioral | boosted_7 | 0.8119 | 0.1657 | 0.0259 | 0.1112 | 0.0488 |
| behavioral | boosted_15 | 0.8121 | 0.1633 | 0.0260 | 0.1111 | 0.0483 |
| behavioral | selected | 0.8119 | 0.1657 | 0.0332 | 0.1445 | 0.0939 |

- Origination selected `logistic` with sigmoid calibration. Last tuning and first calibration cutoffs were 2020-02-01 and 2020-03-01. Test calibration intercept and slope were -1.8353 and 1.0529. The borrower-clustered 95% Brier interval was 0.0368 to 0.0392. Confusion counts (TN, FP, FN, TP) were [30428, 12188, 178, 866] at the validation threshold 0.1182.
- Behavioral selected `boosted_7` with sigmoid calibration. Last tuning and first calibration cutoffs were 2019-07-01 and 2020-01-01. Test calibration intercept and slope were -1.3730 and 1.0555. The borrower-clustered 95% Brier interval was 0.0327 to 0.0337. Confusion counts (TN, FP, FN, TP) were [176986, 73989, 1676, 5338] at the validation threshold 0.0952.

The scorecard uses positive WOE for higher good-to-bad odds. It uses a 600 base score, 20:1 base good-to-bad odds and 50 points per doubling of those odds. In development, scorecard AUC trails ordinary logistic by about 0.014 in both cohorts. Its associated PD is comparable to raw logistic in Brier and log loss. The sigmoid improves log loss in both development cohorts, yet observed default rates remain below mean PD. Research calibration degraded test log loss versus the corresponding raw models, from 0.1222 to 0.1538 for origination and from 0.1112 to 0.1445 for behavioral. This is evidence of temporal instability under the simulated chronology.

## Development product and borrower segments

| Cohort | Segment | Group | Landmarks | Defaults | Observed PD | Mean PD | AUC | Brier |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| origination | product | auto | 1,927 | 25 | 1.30% | 3.71% | 0.9199 | 0.0133 |
| origination | product | business | 641 | 8 | 1.25% | 4.71% | 0.8655 | 0.0152 |
| origination | product | mortgage | 1,527 | 16 | 1.05% | 4.58% | 0.9127 | 0.0134 |
| origination | product | personal | 2,891 | 40 | 1.38% | 6.04% | 0.9129 | 0.0182 |
| origination | product | revolving | 1,249 | 22 | 1.76% | 6.14% | 0.9063 | 0.0202 |
| origination | borrower_seen | False | 8,235 | 111 | 1.35% | 5.13% | 0.9080 | 0.0162 |
| behavioral | product | auto | 21,181 | 272 | 1.28% | 5.13% | 0.8559 | 0.0159 |
| behavioral | product | business | 6,982 | 106 | 1.52% | 6.38% | 0.8442 | 0.0201 |
| behavioral | product | mortgage | 16,113 | 212 | 1.32% | 4.82% | 0.8633 | 0.0153 |
| behavioral | product | personal | 27,535 | 664 | 2.41% | 6.29% | 0.8097 | 0.0261 |
| behavioral | product | revolving | 13,248 | 288 | 2.17% | 6.46% | 0.8060 | 0.0257 |
| behavioral | borrower_seen | False | 42,683 | 739 | 1.73% | 5.99% | 0.8688 | 0.0202 |
| behavioral | borrower_seen | True | 42,376 | 803 | 1.89% | 5.52% | 0.7980 | 0.0217 |

Unseen borrower rows are held out by the natural chronology and have no match to the train or validation ID sets. This does not replace cohort representativeness checks. Each run supplies product and cutoff metrics, thresholds, lift and gain. Model explanations include standardized logistic coefficients and odds ratios, exact scorecard bin points and bounded validation permutation importance. APR and credit score share signal by construction. Explanations describe predictive association within the simulation.

## Competing-risk survival and migration

The descriptive Kaplan–Meier and Aalen–Johansen curves separate default, prepaid and paid states. The pooled and product-shrunk landmark hazards use at-risk denominators. The test below includes administratively censored landmarks and treats competing events as observed zeros after termination.

| Profile | Cohort | Backtest landmarks | Horizon CIF observed | Horizon CIF predicted | IPCW Brier |
| --- | --- | --- | --- | --- | --- |
| small | origination | 1,789 | 0.0228 | 0.0295 | 0.0222 |
| small | behavioral | 45,455 | 0.0249 | 0.0448 | 0.0248 |
| development | origination | 16,788 | 0.0168 | 0.1065 | 0.0248 |
| development | behavioral | 217,852 | 0.0217 | 0.1298 | 0.0331 |
| research | origination | 63,847 | 0.0222 | 0.0805 | 0.0252 |
| research | behavioral | 445,257 | 0.0242 | 0.0690 | 0.0256 |

- Small had 71,379 consecutive observed transitions.
- Development had 1,147,106 consecutive observed transitions.
- Research had 8,031,523 consecutive observed transitions.

Migration reports overall, product and two-year vintage counts and row denominators. Empty rows have undefined probabilities. Terminal outgoing observations are absent and administrative censoring contributes no transition. The migration summary provides cure, deterioration and default transitions. The complementary Kaplan–Meier default curve is descriptive and differs from cumulative default incidence in the presence of competing closures.

## Conditional LGD and EAD

Only pre-default features enter conditional models. Charge-off equals default opening principal. LGD uses net charge-off after recoveries in the next six months and requires maturity at the evaluation cutoff. LGD ridge and histogram-boosted regression are clipped to [0, 1]. EAD uses opening principal at default. The amortization model averages scheduled exposure over ex-ante product hazard timing. Errors below are overall and loan-weighted. Full local tables also provide product errors and exposure-weighted LGD. EAD errors are shown in USD.

| Profile | Cohort | Target | Model | Test n | MAE | RMSE | Bias |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | origination | lgd | overall | 14 | 0.1711 | 0.2615 | 0.0940 |
| small | origination | lgd | product | 14 | 0.2267 | 0.2877 | 0.1835 |
| small | origination | lgd | ridge | 14 | 0.1513 | 0.2182 | 0.0662 |
| small | origination | lgd | boosted | 14 | 0.1711 | 0.2615 | 0.0940 |
| small | origination | EAD (USD) | balance | 29 | $254.49 | $396.96 | $254.49 |
| small | origination | EAD (USD) | amortized | 29 | $833.28 | $1,006.41 | -$833.28 |
| small | origination | EAD (USD) | product | 29 | $336.92 | $454.80 | -$283.20 |
| small | behavioral | lgd | overall | 334 | 0.1891 | 0.2483 | 0.1247 |
| small | behavioral | lgd | product | 334 | 0.1860 | 0.2407 | 0.1654 |
| small | behavioral | lgd | ridge | 334 | 0.1641 | 0.2134 | 0.1218 |
| small | behavioral | lgd | boosted | 334 | 0.1891 | 0.2483 | 0.1247 |
| small | behavioral | EAD (USD) | balance | 594 | $293.83 | $551.11 | $293.83 |
| small | behavioral | EAD (USD) | amortized | 594 | $599.22 | $738.93 | -$556.05 |
| small | behavioral | EAD (USD) | product | 594 | $344.30 | $457.61 | -$63.65 |
| development | origination | lgd | overall | 83 | 0.1962 | 0.2309 | 0.0265 |
| development | origination | lgd | product | 83 | 0.1343 | 0.1693 | 0.0001 |
| development | origination | lgd | ridge | 83 | 0.1348 | 0.1682 | 0.0098 |
| development | origination | lgd | boosted | 83 | 0.1456 | 0.1808 | -0.0017 |
| development | origination | EAD (USD) | balance | 111 | $1,087.60 | $1,486.59 | $1,087.60 |
| development | origination | EAD (USD) | amortized | 111 | $779.20 | $1,146.83 | -$549.16 |
| development | origination | EAD (USD) | product | 111 | $634.99 | $869.68 | $20.25 |
| development | behavioral | lgd | overall | 1,269 | 0.1955 | 0.2338 | 0.0016 |
| development | behavioral | lgd | product | 1,269 | 0.1183 | 0.1502 | 0.0139 |
| development | behavioral | lgd | ridge | 1,269 | 0.1248 | 0.1576 | 0.0328 |
| development | behavioral | lgd | boosted | 1,269 | 0.1245 | 0.1579 | 0.0119 |
| development | behavioral | EAD (USD) | balance | 1,542 | $1,462.08 | $2,289.05 | $1,462.08 |
| development | behavioral | EAD (USD) | amortized | 1,542 | $990.40 | $1,467.59 | -$310.72 |
| development | behavioral | EAD (USD) | product | 1,542 | $1,145.55 | $1,740.96 | $712.44 |
| research | origination | lgd | overall | 967 | 0.2003 | 0.2364 | -0.0067 |
| research | origination | lgd | product | 967 | 0.1183 | 0.1463 | -0.0106 |
| research | origination | lgd | ridge | 967 | 0.1189 | 0.1466 | -0.0092 |
| research | origination | lgd | boosted | 967 | 0.1189 | 0.1473 | -0.0094 |
| research | origination | EAD (USD) | balance | 1,044 | $992.56 | $1,614.09 | $992.56 |
| research | origination | EAD (USD) | amortized | 1,044 | $870.47 | $1,266.55 | -$618.68 |
| research | origination | EAD (USD) | product | 1,044 | $679.34 | $1,023.47 | -$12.44 |
| research | behavioral | lgd | overall | 6,899 | 0.2061 | 0.2430 | 0.0244 |
| research | behavioral | lgd | product | 6,899 | 0.1222 | 0.1515 | -0.0047 |
| research | behavioral | lgd | ridge | 6,899 | 0.1223 | 0.1519 | 0.0005 |
| research | behavioral | lgd | boosted | 6,899 | 0.1244 | 0.1540 | -0.0136 |
| research | behavioral | EAD (USD) | balance | 7,014 | $1,172.96 | $2,114.22 | $1,172.96 |
| research | behavioral | EAD (USD) | amortized | 7,014 | $1,033.71 | $1,514.40 | -$217.77 |
| research | behavioral | EAD (USD) | product | 7,014 | $1,051.96 | $1,782.31 | $533.28 |

Recovery-mature LGD training sizes were small origination 5, small behavioral 11, development origination 436, development behavioral 437, research origination 5,902, research behavioral 10,819. Late defaults retain observed EAD while unresolved final recovery can preclude realized LGD.

## Expected loss

The portfolio benchmark combines selected PD, training product-mean LGD and timing-weighted scheduled EAD. The alternative uses the same PD with a direct conditional net-loss model. The first fully mature cutoff for each run is shown below. Predicted and realized columns use the same eligible loans. Origination reports financing flows on the cutoff date. Behavioral reporting is a stock of eligible serviced loans, so summing across dates would double-count outstanding positions.

| Profile | Cohort | First mature cutoff | Loans | Cutoff balance | Component ECL | Direct ECL | Realized |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | origination | 2016-12-01 | 174 | $14,420,750.11 | $517,125.94 | $471,728.63 | $34,729.26 |
| small | behavioral | 2016-12-01 | 2,713 | $160,883,844.09 | $6,779,871.44 | $5,733,948.62 | $2,427,813.15 |
| development | origination | 2018-04-01 | 907 | $60,348,936.86 | $1,275,186.57 | $1,306,672.33 | $558,227.80 |
| development | behavioral | 2018-04-01 | 26,698 | $1,599,778,298.99 | $37,108,260.01 | $41,271,780.13 | $9,952,602.93 |
| research | origination | 2022-05-01 | 2,208 | $142,166,802.82 | $6,601,145.92 | $6,700,067.85 | $3,372,901.90 |
| research | behavioral | 2022-07-01 | 83,554 | $6,465,741,573.68 | $237,784,418.66 | $212,183,392.19 | $88,926,800.01 |

The development portfolios overestimate loss at the first fully mature cutoff. The higher modeled PD relative to the observed test prevalence is a material contributor. An ECL estimate that reproduces cent accounting can still be financially miscalibrated. Separate fitted conditional LGD and EAD means can omit their dependence. Per-cutoff CSV output includes ECL divided by cutoff balance, simple and balance-weighted PD, predicted and realized loss, and separate 10% relative shocks to PD, LGD and EAD. Later cutoffs without six months of recovery coverage retain predicted loss and leave realized loss blank.

## Verification

- Pytest passed all 35 tests, including 26 foundation tests and nine credit tests. The complete suite took 36.89 seconds in the measured run.
- Ruff lint, Ruff formatting, uv lock consistency and Git whitespace checks passed.
- Repeated development runs produced exactly the same selected PD, LGD, EAD and rounded ECL for all 93,294 held-out landmarks.
- All 20 existing synthetic quality gates passed for each loaded snapshot.
- Independent DuckDB and pandas checks reconciled loan-level default, opening EAD, mature net loss, round-half-even ECL and unique cutoff aggregation, and verified every populated migration probability row on all three completed runs.
- Independent fixtures cover window endpoints, late recoveries, censoring, competing events, amortization, ECL rounding, portfolio duplication, score-to-odds, and time-only split purging. The integration test checks generated artifacts through the ordinary CLI.
- Representative figures are linked below. The full run creates its own versioned manifest, CSVs and Parquet outputs. [Development calibration](milestone_2_figures/development_origination_calibration.png) · [Development behavioral incidence](milestone_2_figures/development_behavioral_incidence.png) · [Development migration](milestone_2_figures/development_migration.png)

## Reproduce

Run from the repository root. Choose fresh snapshot and report paths.

```sh
uv sync --locked
uv run --locked fri generate --profile small --snapshot data/small
uv run --locked fri --database data/small.duckdb credit --snapshot data/small \
  --report artifacts/credit-small --horizon 6 --stride 1 \
  --boundaries 2016-02-01 2016-12-01 2018-01-01

uv run --locked fri generate --profile development --snapshot data/development
uv run --locked fri --database data/development.duckdb credit --snapshot data/development \
  --report artifacts/credit-development --boundaries 2016-09-01 2018-04-01 2020-01-01

uv run --locked fri generate --profile research --snapshot data/research
uv run --locked fri --database data/research-credit.duckdb credit --snapshot data/research \
  --report artifacts/credit-research --stride 6 \
  --boundaries 2019-01-01 2022-05-01 2025-01-01

uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
git diff origin/main --check
```

The research run used every loan and servicing observation for feature extraction, terminal event construction and descriptive migration. Its behavioral comparison samples every six months to control repeated exposures and computational cost. The catalog is named `research-credit.duckdb` to avoid the DuckDB collision between an identically named `research` catalog and schema.

## Completion and limits

The requested research components were implemented and verified on small, development and research. The primary limitations are synthetic inputs, calendar drift, sparse segments, repeated behavioral observations, the product-only landmark hazard structure and fixed-paydown revolving exposures. The survival censoring adjustment uses pooled follow-up weights. Correlated borrowers and common calendar shocks limit uncertainty interpretation. The experiment provides aggregate reporting and local historical scoring. Live production scoring, real-data underwriting validation, regulatory accounting, advanced survival models, SHAP and forecast stress scenarios remain outside these measured experiments.

[Methodology and contracts](../docs/credit_risk_methodology.md) · [Learning curriculum](../docs/learning/credit_risk.md)
