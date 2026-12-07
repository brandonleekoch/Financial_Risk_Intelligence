# Milestone 3 validation

Measured December 6, 2026. The market workflow completed the normal small scenario and the clustered development and research scenarios. Research used 5,040 simulated weekdays and 12 assets. At 99% confidence, the research equal-weight GJR-t model recorded 13 exceptions against 12.6 expected, and normal rolling VaR recorded 25. The same broad model ranking did not hold on the normal small scenario. A separate monthly French archive run measured retrospective results in the existing private descriptive scope.

## Architecture and source decisions

`market-generate` produces seeded multi-asset returns and factors in Parquet, with simulation states and loadings in an isolated schema. `market-risk` checks and loads the snapshot into DuckDB, computes daily financial and factor diagnostics, applies pre-origin expanding or rolling models and writes forecasts, exceptions, variance attribution and explanatory artifacts. The separate `market-archive` command reads the existing public-loader contract. Milestones 1 and 2 were present at the initial main commit `03662d13441e61ca5b73fc7b206eb7e829943179`.

No French observations were available in the starting credit catalogs. The bounded monthly adapter fetched the same four official series families. The archive reported **14,940** rows for 60 series of **249** observations from January 2006 through September 2026, and the local workflow ran **196** retrospective factor fits. Historical release times remain unknown. The archive's return values, derived statistics, charts and regression coefficients stay local. The official library notice does not establish daily predictive or public redistribution rights. Treasury yield observations require a pricing convention to become portfolio returns. Daily adjusted Alpha Vantage is premium, and academic security databases require appropriate entitlements. [Provider assessment](../docs/market_data_integration.md)

## Data, boundaries and resources

Returns are decimals on a USD basis. Synthetic weekdays do not omit exchange holidays. Simple returns compound, fixed target weights apply at each horizon's start, and the default one-day horizon avoids overlaps. Annualized volatility reports the conventional square-root-of-periods measure. All profiles use seed 127 and the same prespecified model menu. The normal scenario and the heavy-tailed regime-changing scenario use distinct generation assumptions. The expanded two-day run compounds each asset within disjoint blocks and forecasts the resulting two-day portfolio return directly.

| Profile | Days | Assets | Asset-return rows | Factors including RF | Train / validation / test | Test start | Last date | Market runtime | Peak RSS MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | 1260 | 4 | 5,040 | 7 | 693 / 252 / 315 | 2003-08-18 | 2004-10-29 | 19.40 s | 369.4 |
| development | 2520 | 8 | 20,160 | 7 | 1386 / 504 / 630 | 2007-04-02 | 2009-08-28 | 32.06 s | 388.3 |
| research | 5040 | 12 | 60,480 | 7 | 2772 / 1008 / 1260 | 2014-06-30 | 2019-04-26 | 34.95 s | 424.8 |

The two-day expanding development run produced 315 nonoverlapping test horizons in 12.60 s at 359.8 MiB peak RSS. The monthly descriptive command took 5.50 s including startup. The Cloud container provided two cgroup CPU cores, 8 GiB of memory and about 5.2 GiB free workspace disk at inspection. Some checks ran concurrently with the small and development executions. The measurements are observed wall times and process resident high-water marks.

Measured code `d7ded5b11478ea3cfe0b191180e67e1d902a065d`, Python 3.12.14, arch 8.0.0, statsmodels 0.15.0, numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, scikit-learn 1.9.1, duckdb 1.5.6, pyarrow 25.0.1.

- Small synthetic fingerprint `54450e2df106b4697e28923475f582c4679d904d0cd1e209a621a577270cef6f`.
- Development synthetic fingerprint `6d0990459e70fc98fcb8adcc8dc4954d48847f390d79d94c156a61d0830d2fa4`.
- Research synthetic fingerprint `415c37af413b6f30a727d5d4303496e7dc36c54c9dc84dd9580594cfcc9aa082`.

## Return distributions and drawdowns

| Profile | Equal daily mean | Daily volatility | Annualized return | Skew | Excess kurtosis | Squared-return lag-1 ACF | Worst drawdown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | 0.02% | 1.15% | 3.96% | -0.1181 | 0.0823 | 0.0001 | -27.78% |
| development | 0.05% | 1.44% | 10.03% | -0.6062 | 6.1900 | 0.1839 | -43.00% |
| research | 0.03% | 1.40% | 6.19% | 0.0158 | 5.0079 | 0.1309 | -70.16% |

The deepest research equal-weight episode peaked on 2014-06-16, reached its trough on 2016-09-07 and had recovery status unresolved at sample end. It included 1,269 underwater periods. Calendar years refer to the simulated weekday index.

## Variance models and standardized residuals

Each selected model uses a trailing 750-observation maximum window in the daily experiment. GARCH-family models refit every 126 test periods and update states between refits. The EWMA parameter was chosen once on chronological validation. Lower QLIKE is better. Squared returns are a noisy variance proxy, so the run also reports squared and absolute forecast error.

| Equal-weight model | Small QLIKE | Development QLIKE | Research QLIKE | Research variance MSE | Research variance MAE |
| --- | --- | --- | --- | --- | --- |
| constant | -7.96097 | -7.45443 | -7.42287 | 3.330e-07 | 2.365e-04 |
| rolling | -7.95914 | -7.44896 | -7.41515 | 3.335e-07 | 2.470e-04 |
| ewma | -7.95129 | -7.49927 | -7.44152 | 3.313e-07 | 2.499e-04 |
| arch | -7.96036 | -7.47717 | -7.41865 | 3.404e-07 | 2.507e-04 |
| garch | -7.95975 | -7.56058 | -7.49421 | 3.380e-07 | 2.595e-04 |
| garch_t | -7.95979 | -7.55931 | -7.49924 | 3.316e-07 | 2.554e-04 |
| gjr_t | -7.95182 | -7.55541 | -7.49638 | 3.341e-07 | 2.569e-04 |

| Profile | Valid fits | Failed fits | Equal EWMA decay |
| --- | --- | --- | --- |
| small | 36 | 0 | 0.99 |
| development | 60 | 0 | 0.94 |
| research | 120 | 0 | 0.94 |

| First research equal-weight refit | Omega (decimal²) | Alpha | Gamma | Beta | Student df | Persistence | Residual ARCH LM p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| arch | 1.102e-04 | 0.3144 | 0.0000 | 0.0000 | — | 0.3144 | 0.0000 |
| garch | 7.460e-06 | 0.1900 | 0.0000 | 0.7738 | — | 0.9639 | 0.1686 |
| garch_t | 6.301e-06 | 0.1774 | 0.0000 | 0.7942 | 7.4289 | 0.9716 | 0.1109 |
| gjr_t | 5.575e-06 | 0.1468 | 0.0581 | 0.8049 | 7.3319 | 0.9807 | 0.0493 |

| Research test residuals | Std | Excess kurtosis | JB p | Ljung–Box p | ARCH LM p |
| --- | --- | --- | --- | --- | --- |
| arch | 1.0512 | 6.6592 | 0 | 0.2443 | 0.0226 |
| garch | 1.0329 | 4.6388 | 1.4e-256 | 0.6031 | 0.8611 |
| garch_t | 1.0191 | 4.5216 | 6.8e-246 | 0.5807 | 0.9428 |
| gjr_t | 1.0179 | 4.3796 | 3.6e-231 | 0.5359 | 0.9439 |

The constant forecast led the small normal benchmark by QLIKE. GARCH led the development equal-weight benchmark, and GARCH-t led in research. Heavy-tailed standardized residuals can remain even after volatility feedback reduces dependence.

## Factor and covariance results

| Profile | Market loading RMSE | Six-factor loading RMSE | Median adjusted R² |
| --- | --- | --- | --- |
| small | 0.0333 | 0.0777 | 0.6343 |
| development | 0.0535 | 0.1106 | 0.4838 |
| research | 0.0260 | 0.0795 | 0.4979 |

Factor accuracy compares training regressions to simulator coefficients after estimation, never as inputs. Monthly retrospective results use each factor dataset's own RF column and contemporaneous monthly alignment, with HAC uncertainty and VIF. Industry and factor coefficients are associations.

| Research covariance method | Initial smallest eigenvalue | Condition | Equal-weight variance MSE |
| --- | --- | --- | --- |
| sample | 5.038e-05 | 37.88 | 3.335e-07 |
| ewma | 2.138e-05 | 56.22 | 3.328e-07 |
| ledoit_wolf | 5.357e-05 | 35.14 | 3.336e-07 |

| Research portfolio | Initial portfolio volatility | Sum of components | Diversification ratio |
| --- | --- | --- | --- |
| concentrated | 1.28% | 1.28% | 1.175 |
| equal | 1.23% | 1.23% | 1.334 |
| single | 1.43% | 1.43% | 1.000 |

Eigenvalues were positive for the reported matrices. Independent checks reconciled all nine Euler totals per profile. These are volatility contributions in one-day units.

## VaR exceptions and Expected Shortfall

### Development equal-weight 99%

Forecast count 630. Expected exceptions 6.3. The table uses loss-positive decimal forecasts expressed as percentages. The dollar amounts multiply by the configured $1M notional.

| Method | Exceptions | Mean VaR | Mean ES | Loss on exceptions | Kupiec p | Independence p | Conditional p | FZ0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| historical | 3 | 4.18% | 5.80% | 6.43% | 0.1411 | 0.8653 | 0.3338 | -2.9423 |
| mc_normal | 6 | 3.40% | 3.89% | 5.06% | 0.9036 | 0.0415 | 0.1244 | -2.9573 |
| mc_t | 5 | 3.71% | 4.64% | 5.42% | 0.5892 | 0.0264 | 0.0735 | -3.0069 |
| normal_arch | 6 | 3.41% | 3.91% | 5.04% | 0.9036 | 0.7339 | 0.9370 | -2.9383 |
| normal_constant | 7 | 3.25% | 3.72% | 4.86% | 0.7830 | 0.0607 | 0.1657 | -2.9373 |
| normal_ewma | 8 | 3.26% | 3.73% | 4.18% | 0.5135 | 0.6498 | 0.7287 | -2.8719 |
| normal_garch | 7 | 3.35% | 3.83% | 4.76% | 0.7830 | 0.6914 | 0.8899 | -2.9278 |
| normal_rolling | 6 | 3.44% | 3.94% | 5.13% | 0.9036 | 0.0415 | 0.1244 | -2.9569 |
| t_garch | 5 | 3.68% | 4.77% | 5.40% | 0.5892 | 0.7771 | 0.8304 | -2.9761 |
| t_gjr | 5 | 3.69% | 4.78% | 5.40% | 0.5892 | 0.7771 | 0.8304 | -2.9680 |
| t_rolling | 4 | 3.75% | 4.71% | 5.83% | 0.3236 | 0.8210 | 0.5988 | -2.9728 |

### Research equal-weight 99%

Forecast count 1,260. Expected exceptions 12.6. The table uses loss-positive decimal forecasts expressed as percentages. The dollar amounts multiply by the configured $1M notional.

| Method | Exceptions | Mean VaR | Mean ES | Loss on exceptions | Kupiec p | Independence p | Conditional p | FZ0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| historical | 16 | 4.38% | 5.70% | 5.72% | 0.3555 | 0.1956 | 0.2824 | -2.6205 |
| mc_normal | 25 | 3.32% | 3.79% | 5.06% | 0.0020 | 0.5197 | 0.0067 | -2.3451 |
| mc_t | 20 | 3.62% | 4.54% | 5.44% | 0.0536 | 0.3230 | 0.0953 | -2.5631 |
| normal_arch | 26 | 3.33% | 3.82% | 4.85% | 0.0009 | 0.5629 | 0.0034 | -2.5636 |
| normal_constant | 30 | 3.19% | 3.66% | 4.78% | 0.0000 | 0.7439 | 0.0002 | -2.3999 |
| normal_ewma | 30 | 3.29% | 3.77% | 4.25% | 0.0000 | 0.7439 | 0.0002 | -2.3676 |
| normal_garch | 27 | 3.37% | 3.86% | 4.41% | 0.0004 | 0.2766 | 0.0011 | -2.6457 |
| normal_rolling | 25 | 3.35% | 3.84% | 5.07% | 0.0020 | 0.5197 | 0.0067 | -2.4402 |
| t_garch | 15 | 3.81% | 5.17% | 5.59% | 0.5094 | 0.5475 | 0.6713 | -2.7835 |
| t_gjr | 13 | 3.82% | 5.18% | 5.80% | 0.9103 | 0.6025 | 0.8676 | -2.7833 |
| t_rolling | 21 | 3.65% | 4.59% | 5.37% | 0.0300 | 0.3593 | 0.0623 | -2.6141 |

### Coverage, dependence and tail severity

| Research method | Confidence | Exceptions | Exact binomial p | Exact exception-rate interval | Quantile loss | ES moment | 95% ES moment block interval |
| --- | --- | --- | --- | --- | --- | --- | --- |
| historical | 95.00% | 64 | 0.8970 | 3.93% to 6.44% | 1.836e-03 | 1.079e-04 | -1.775e-04 to 4.438e-04 |
| historical | 99.00% | 16 | 0.3194 | 0.73% to 2.05% | 6.626e-04 | 9.569e-05 | -5.057e-05 to 2.535e-04 |
| mc_t | 95.00% | 66 | 0.6979 | 4.07% to 6.62% | 1.832e-03 | 2.850e-04 | 8.898e-07 to 6.213e-04 |
| mc_t | 99.00% | 20 | 0.0456 | 0.97% to 2.44% | 6.695e-04 | 2.194e-04 | 4.795e-05 to 4.101e-04 |
| normal_rolling | 95.00% | 60 | 0.7467 | 3.65% to 6.09% | 1.828e-03 | 3.613e-04 | 9.129e-05 to 6.850e-04 |
| normal_rolling | 99.00% | 25 | 0.0015 | 1.29% to 2.92% | 6.834e-04 | 3.032e-04 | 1.192e-04 to 5.006e-04 |
| t_gjr | 95.00% | 70 | 0.3651 | 4.36% to 6.97% | 1.783e-03 | 1.644e-04 | -5.191e-05 to 3.986e-04 |
| t_gjr | 99.00% | 13 | 0.8868 | 0.55% to 1.76% | 5.959e-04 | 8.101e-05 | -4.220e-05 to 2.233e-04 |

The research 99% historical method observed 16 exceptions, normal rolling and Monte Carlo normal both observed 25, Student-t Monte Carlo observed 20, and GJR-t observed 13. The 99% GJR-t mean forecast ES was 5.18%, while actual exception losses averaged 5.80%. Average exception severity and unconditional joint diagnostics answer different questions. For an illustrative contrast, the development Monte Carlo t independence p-value was 0.0264 despite the coverage p-value of 0.5892. Sparse transitions limit interpretation. Full output retains exception dates, transition counts, exact tests, score comparisons, ES diagnostics, and low/elevated regime breakdowns.

### Monte Carlo convergence

| Research simulation | Draws | Mean VaR | VaR SD | Mean ES | ES SD | Analytical ES | Mean generation s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| normal | 512 | 2.96% | 0.14% | 3.50% | 0.12% | 3.29% | 0.00026 |
| normal | 2048 | 2.90% | 0.07% | 3.35% | 0.04% | 3.29% | 0.00053 |
| normal | 8192 | 2.88% | 0.08% | 3.29% | 0.03% | 3.29% | 0.00376 |
| student_t | 512 | 3.30% | 0.47% | 4.02% | 0.73% | 3.93% | 0.00033 |
| student_t | 2048 | 3.08% | 0.16% | 3.75% | 0.18% | 3.93% | 0.00070 |
| student_t | 8192 | 3.09% | 0.08% | 3.90% | 0.16% | 3.93% | 0.00239 |

Each size used four seeds against the same initial covariance. Normal and Student simulations used the same covariance parameterization. Larger samples usually reduce simulation noise, while individual four-seed estimates need not improve monotonically.

## Verification

- All **51 tests passed** in 58.34 seconds, including the 35 tests carried from Milestone 2.
- Ruff lint, Ruff formatting, uv lock consistency and Git whitespace checks passed.
- Independent checks reconciled 20,790, 41,580 and 83,160 tail rows across the small, development and research runs. They verified strict exception flags, USD conversion, fractional empirical ES, a likelihood-ratio coverage example, Euler risk totals and deterministic rerun agreement.
- Future-return perturbation verified unchanged eligible VaR, ES and covariance forecasts through the first changed outcome date. The separately measured two-day workflow used 315 disjoint horizon outcomes.
- An end-to-end small credit regression passed all 20 foundation controls and matched every held-out credit score's PD, LGD, EAD and ECL across 1,193 origination and 21,870 behavioral rows.
- Representative charts use synthetic data. [Research conditional volatility](milestone_3_figures/research_volatility.png) · [Research tail forecasts](milestone_3_figures/research_var_es.png) · [Research correlation](milestone_3_figures/research_correlation.png)

## Reproduce

Use fresh output and snapshot directories. The example catalogs are local DuckDB files.

```sh
uv sync --locked
uv run --locked fri market-generate --profile small --snapshot data/market-small
uv run --locked fri --database data/market-small.duckdb market-risk --snapshot data/market-small --report artifacts/market-small --draws 1024
uv run --locked fri market-generate --profile development --snapshot data/market-development
uv run --locked fri --database data/market-development.duckdb market-risk --snapshot data/market-development --report artifacts/market-development
uv run --locked fri market-generate --profile research --snapshot data/market-research
uv run --locked fri --database data/market-research.duckdb market-risk --snapshot data/market-research --report artifacts/market-research
uv run --locked fri --database data/market-development.duckdb market-risk --snapshot data/market-development --report artifacts/market-two-day --horizon 2 --window 0 --draws 1024

uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
git diff origin/main --check
```

For an existing authorized snapshot, the private monthly run uses the existing `load-public` command followed by `uv run --locked fri --database data/french-local.duckdb market-archive --report artifacts/french-private`. Keep the archive's payload and outputs local.

## Completion and limitations

The milestone's quantitative workflow completed on all three synthetic data sizes and the private monthly descriptive track. The measured differences show model and scenario dependence. Strict-daily evidence comes from a single synthetic path per profile, and the monthly archive has unknown publication dates. The research scope uses static prescribed weights, no execution costs, simple covariance models, linear Gaussian/t simulation, a small number of extreme losses and diagnostic ES evaluation. Authorized real-daily forecasts, formal regulatory ES certification, portfolio optimization and economic stress modeling remain deferred. [Methodology](../docs/market_risk_methodology.md) · [Hands-on curriculum](../docs/learning/market_risk.md)
