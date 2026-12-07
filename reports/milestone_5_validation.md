# Milestone 5 validation

Measured December 6, 2026. Three official government snapshots yielded 8,736 usable observations. Their historical availability is unknown, so strict forecast evaluation uses only dated synthetic releases. The monthly, quarterly, recession and integrated stress workflows completed at all three profiles. On the development path, the historical mean beat all candidate models on three-month growth RMSE. On the research path, macro inputs improved linked-credit Brier score while weakening ranking. Research severe adverse ECL rose to $915.43M from $185.84M on the same synthetic book. This is a hypothetical sensitivity result.

## Architecture and direct sources

The branch starts from verified Milestone 4 merge `108c6bc4deae1afd81c0b91f897cab790cefde41`. The new CLI stores observed source values, dated release versions and provenance in the existing local DuckDB/Parquet architecture. Synthetic truth is isolated. Rolling forecasts, recession alarms and linked-credit model comparisons use independent release/outcome definitions. Six monthly stress paths share one macro origin and relative month labels. Existing credit exposures and portfolio allocations are frozen independently with their own dates and fingerprints.

| Agency | Series | Coverage | Rows | Observed | Unknown values | Strict as-of rows |
| --- | --- | --- | --- | --- | --- | --- |
| BLS | 5 | 2017-01-31 to 2025-12-31 | 540 | 536 | 4 | 0 |
| U.S. Treasury | 8 | 2022-01-03 to 2025-12-31 | 7,984 | 7,984 | 0 | 0 |
| Federal Reserve Board | 2 | 2017-01-31 to 2025-12-31 | 216 | 216 | 0 | 0 |

The nonregistered BLS API supplied CPI-U, core CPI, unemployment and nonfarm payrolls. Four October 2025 values were explicitly missing; the loader retained those rows. Annual Treasury CSVs supplied eight par yield maturities across 998 published days. The Board's G.17 SDDS CSV supplied both SA and NSA total industrial production indexes with base year 2022. Source manifests retain retrieval method, dates, official URLs, hash, units, adjustment and source-specific use decision. Government data are used retrospectively and the snapshots disclose no verified release timestamps.

BEA's tested bulk URL candidates returned HTML instead of the indicated file type, and its documented API requires registration. No registration or credential use was attempted. FRED and ALFRED remain deferred under the established permissions decision. No actual Treasury or other agency observations were used in the predictive or financial sensitivity models. [Provider decisions](../docs/economic_forecasting_methodology.md)

## Datasets and resource use

| Profile | Synthetic months | Release rows | Linked credit origins | Open credit loans | Market assets | Forecast runtime / RSS | Stress runtime / RSS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | 420 | 15,120 | 24,120 | 4,088 | 4 | 61.47 s / 422 MiB | 2.15 s / 428 MiB |
| development | 600 | 21,600 | 34,920 | 34,293 | 8 | 33.48 s / 448 MiB | 13.06 s / 557 MiB |
| research | 720 | 25,920 | 42,120 | 93,829 | 12 | 75.57 s / 445 MiB | 53.46 s / 1204 MiB |

Measured implementation `4b0e2f52bad23338d24ac97ba588cde20225e04f`. Dependencies numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, statsmodels 0.15.0, scikit-learn 1.9.1, duckdb 1.5.6, pyarrow 25.0.1, cvxpy 1.9.4. The container provided two cgroup CPU cores, 8 GiB of memory and about 4.5 GiB of free disk before the work. Runtime measures elapsed workflow time and RSS is the process high-water mark. Some runs overlapped verification.

- Small synthetic macro fingerprint `b50c4ca62add25de64027d7785ed0488823a4a97cf67c7a680722b8fe532662c`.
- Development synthetic macro fingerprint `3cdd3aeae9a183eee358d0af6bf27dc43133076ca8f28f904532e08009296fd6`.
- Research synthetic macro fingerprint `98ee4de18a321713ea69afbbdbadff90ec057963f188d219b7ca97c29f7fb68c`.

## Release-aware financial econometrics

The synthetic generator models persistent output, prices, unemployment, policy and spreads with a regime process and dependent response equations. Quarterly output is derived from synthetic monthly levels. Unobserved first-release errors shrink through revisions on a declared calendar. Each forecast origin logs latest availability and respects the historical dates for every fitted input. No program backfills a quarterly GDP release. The audit verified forecast target dates strictly followed origins and every recorded availability date was eligible before scoring.

Forecast candidates include baseline, drift and seasonal naive, SES, Holt, Holt–Winters, ARIMA/SARIMA, direct lagged HAC regression and stable VAR. Apart from diagnostic model comparisons, the lowest validation first-release error with at least 80% availability determines the model by target and horizon. The default estimation window is 180 months. The measured 12-month origin cadence reduces overlapping horizon dependence. Figures below use first-release results unless stated otherwise.

| Profile | Validation begins | Test begins | Last observation | Monthly forecast rows | Failed fit records |
| --- | --- | --- | --- | --- | --- |
| small | 1985-04-30 | 1992-04-30 | 1999-12-31 | 2262 | 1 |
| development | 1994-01-31 | 2004-01-31 | 2014-12-31 | 3198 | 2 |
| research | 1999-10-31 | 2011-10-31 | 2024-12-31 | 3900 | 1 |

| Profile | Growth horizon | Validation-selected model | Test n | MAE | RMSE | Bias | MASE | 90% coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | 1 | distributed_lag | 8 | 0.00417 | 0.00483 | -0.00249 | 1.0858 | 100.00% |
| small | 12 | distributed_lag | 7 | 0.00682 | 0.00819 | -0.00430 | 1.7548 | 85.71% |
| small | 6 | holt_winters | 8 | 0.00507 | 0.00563 | 0.00421 | 1.3062 | 100.00% |
| small | 3 | var1 | 8 | 0.00282 | 0.00353 | -0.00003 | 0.7300 | 100.00% |
| development | 1 | last | 11 | 0.00420 | 0.00506 | -0.00010 | 1.0789 | 100.00% |
| development | 3 | mean | 11 | 0.00518 | 0.00748 | 0.00166 | 1.3762 | 90.91% |
| development | 12 | mean | 10 | 0.00503 | 0.00611 | -0.00224 | 1.2840 | 100.00% |
| development | 6 | var1 | 11 | 0.00616 | 0.00873 | 0.00226 | 1.5927 | 81.82% |
| research | 6 | arima_100 | 13 | 0.00329 | 0.00403 | 0.00132 | 0.7652 | 100.00% |
| research | 12 | arima_100 | 13 | 0.00622 | 0.00880 | 0.00113 | 1.4372 | 76.92% |
| research | 3 | distributed_lag | 13 | 0.00378 | 0.00479 | 0.00073 | 0.8747 | 92.31% |
| research | 1 | var1 | 14 | 0.00596 | 0.00749 | 0.00100 | 1.3844 | 85.71% |

| Development growth model | 3m RMSE first | 3m RMSE final | First release interval coverage |
| --- | --- | --- | --- |
| arima_100 | 0.00762 | 0.00781 | 81.82% |
| arima_101 | 0.00762 | 0.00781 | 81.82% |
| distributed_lag | 0.00792 | 0.00807 | 81.82% |
| drift | 0.00888 | 0.00918 | 90.91% |
| holt | 0.00912 | 0.00939 | 90.91% |
| holt_winters | 0.00966 | 0.00992 | 90.91% |
| last | 0.00880 | 0.00910 | 90.91% |
| mean | 0.00748 | 0.00762 | 90.91% |
| sarima | 0.00786 | 0.00804 | 81.82% |
| seasonal_naive | 0.00940 | 0.00953 | 90.91% |
| ses | 0.00909 | 0.00936 | 90.91% |
| var1 | 0.00789 | 0.00806 | 81.82% |
| var2 | 0.00792 | 0.00808 | 81.82% |

| Research quarterly model | 2q test n | RMSE annualized growth | 90% coverage |
| --- | --- | --- | --- |
| arima_100 | 13 | 0.23478 | 15.38% |
| last | 13 | 0.23805 | 46.15% |
| sarima | 13 | 0.23457 | 15.38% |
| seasonal_naive | 13 | 0.22872 | 61.54% |
| ses | 13 | 0.23019 | 30.77% |

The 120-month development sensitivity used the same origins and predictors. Three-month growth RMSE was arima_100 0.00776, mean 0.00767, var1 0.00806. The validation-selected 180-month design stayed frozen for the primary comparison.

Stationarity diagnostics use released histories and report complementary ADF and KPSS nulls, ACF, PACF and Ljung–Box. Results should be read alongside model failures, interval width and sample size. The finance simulator uses a stable six-variable VAR separately for economic paths and orthogonalized impulse responses. Those responses depend on the declared Cholesky order.

## Recession and macro-linked credit

The classification target is any new synthetic recession onset in the forward window. The measured six-month score below counts positive forecast windows, which can overlap the same onset. Unresolved labels and intervals that cross the next split are purged. Thresholds target validation F1. The small test had no six-month positive windows, so discrimination is undefined.

| Profile | Six-month model | Test months | Positive windows | ROC-AUC | AP | Brier | Log loss | False-alert months |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | prevalence | 85 | 0 | — | — | 0.0360 | 0.2103 | 85 |
| small | logistic | 85 | 0 | — | — | 0.0947 | 0.3543 | 6 |
| small | ridge | 85 | 0 | — | — | 0.0805 | 0.3242 | 10 |
| small | boosted | 85 | 0 | — | — | 0.1129 | 0.3708 | 41 |
| development | prevalence | 124 | 30 | 0.5000 | 0.2419 | 0.1855 | 0.5597 | 94 |
| development | logistic | 124 | 30 | 0.5479 | 0.2642 | 0.1938 | 0.5829 | 90 |
| development | ridge | 124 | 30 | 0.5273 | 0.2822 | 0.1883 | 0.5680 | 94 |
| development | boosted | 124 | 30 | 0.4197 | 0.2441 | 0.2160 | 0.7644 | 66 |
| research | prevalence | 151 | 33 | 0.5000 | 0.2185 | 0.1708 | 0.5251 | 118 |
| research | logistic | 151 | 33 | 0.4979 | 0.3171 | 0.1767 | 0.5445 | 117 |
| research | ridge | 151 | 33 | 0.4931 | 0.3147 | 0.1751 | 0.5394 | 116 |
| research | boosted | 151 | 33 | 0.4753 | 0.2166 | 0.1898 | 0.5852 | 107 |

| Research model | Observable test onsets | Detected | Median first lead, months |
| --- | --- | --- | --- |
| boosted | 6 | 6 | 6.0 |
| logistic | 6 | 6 | 6.0 |
| prevalence | 6 | 6 | 6.0 |
| ridge | 6 | 6 | 6.0 |

Borrower-only and macro-augmented models fit the separately simulated credit outcome panel. Latest eligible macro values precede underwriting, while macro dependence in event generation is declared. Baseline and adverse synthetic paths use the same borrower draws and uniforms. The test below uses mutually exclusive first terminal outcomes and matured outcome windows.

| Profile | Model | Test n | AUC | Brier | Calibration slope | Mature predicted loss | Mature realized loss |
| --- | --- | --- | --- | --- | --- | --- | --- |
| small | borrower | 4860 | 0.7256 | 0.1428 | 0.9168 | $8,512,077.43 | $5,792,563.75 |
| small | borrower_macro | 4860 | 0.7199 | 0.1466 | 0.8588 | $8,848,800.83 | $5,792,563.75 |
| development | borrower | 7200 | 0.7273 | 0.1893 | 1.0631 | $18,686,399.40 | $17,376,528.02 |
| development | borrower_macro | 7200 | 0.7196 | 0.1929 | 0.7555 | $17,945,865.42 | $17,376,528.02 |
| research | borrower | 8820 | 0.7593 | 0.1685 | 1.2361 | $22,964,957.53 | $16,487,751.94 |
| research | borrower_macro | 8820 | 0.7482 | 0.1657 | 1.0409 | $20,385,026.95 | $16,487,751.94 |

The paired research comparison used 8,460 loans with complete loss windows. Defaults changed from 2,250 to 4,276, with realized simulated loss changing from $16,487,751.94 to $35,071,727.50. These outcomes verify the declared linkage in the simulator.

## Yield curve, bond and standalone risk books

The actual Treasury latest-snapshot sample has 998 days. The 10y−3m spread was negative on 621 observed days. The longest uninterrupted observed inversion was 534 published observations. Treasury curves and same-snapshot PCA are descriptive. The fixed coupon bond below uses the separate research synthetic origin's reference yield.

| Yield shock | Base price per $1,000 | DV01 | Exact price | Exact return | Duration–convexity return |
| --- | --- | --- | --- | --- | --- |
| -100 bp | $1,029.91 | $0.85 | $1,118.80 | 8.63% | 8.62% |
| +100 bp | $1,029.91 | $0.85 | $949.21 | -7.83% | -7.82% |
| +200 bp | $1,029.91 | $0.85 | $875.91 | -14.95% | -14.85% |

Stochastic economic paths preserve reduced-form multivariate innovations. Hypothetical profiles ramp and decay against a common baseline, with domain limits recorded. The investment model uses separate economic innovations and conditional market residuals. The credit book uses central paths, with monthly default incidence, competing prepayment and payoff mass, and bounded LGD and exposure. The Treasury reference bond reprices under stated yield shifts and is separate from the investment strategies.
| Profile | Macro origin | Credit cutoff | Market history through | Open credit exposure | Investment notional | Months / draws |
| --- | --- | --- | --- | --- | --- | --- |
| small | 1999-12-31 | 2017-12-01 | 2004-10-29 | $247,508,647.43 | $1,000,000.00 | 12 / 300 |
| development | 2014-12-31 | 2019-12-01 | 2009-08-28 | $2,201,371,563.33 | $1,000,000.00 | 12 / 600 |
| research | 2024-12-31 | 2024-12-01 | 2019-04-26 | $7,928,261,655.80 | $1,000,000.00 | 12 / 600 |

| Research scenario | Credit mean PD | Credit ECL | Incremental ECL | Equal-weight path loss | Equal-weight MC VaR95 | Equal-weight MC ES95 |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 5.77% | $185,843,246.02 | $0.00 | -$151,718.46 | $243,415.29 | $317,444.46 |
| recession | 11.36% | $416,791,752.14 | $230,948,506.12 | $35,778.50 | $414,963.54 | $480,020.36 |
| severe_adverse | 21.87% | $915,434,208.34 | $729,590,962.32 | $207,361.36 | $562,893.20 | $615,321.40 |
| stagflation | 10.55% | $379,272,263.39 | $193,429,017.37 | $103,313.70 | $448,444.17 | $506,371.95 |
| rate_up | 7.24% | $242,716,998.88 | $56,873,752.86 | -$2,500.22 | $354,371.20 | $419,697.70 |
| spread_wide | 9.49% | $332,077,136.50 | $146,233,890.48 | $12,170.41 | $398,324.65 | $464,398.80 |

| Severe research strategy | Central return | Central loss | Max path drawdown | Mean conditional month vol | MC ES95 USD |
| --- | --- | --- | --- | --- | --- |
| equal | -20.74% | $207,361.36 | -20.74% | 8.19% | $615,321.40 |
| gmv | -9.12% | $91,167.45 | -9.37% | 6.61% | $477,682.14 |
| sharpe | -8.62% | $86,196.91 | -8.95% | 6.75% | $481,530.10 |
| risk_parity | -19.25% | $192,481.93 | -19.25% | 7.94% | $597,567.04 |
| diversification | -14.21% | $142,063.69 | -14.21% | 7.54% | $544,169.41 |
| cvar | -7.58% | $75,761.46 | -7.93% | 6.61% | $467,625.91 |
| robust | -8.27% | $82,668.83 | -8.59% | 6.64% | $473,936.20 |

| Research sensitivity | Standalone credit ECL | Standalone investment ES95 | Investment central loss |
| --- | --- | --- | --- |
| reference | $915,434,208.34 | $615,321.40 | $207,361.36 |
| half_macro | $421,799,570.39 | $483,819.01 | $43,108.94 |
| higher_pd_sensitivity | $1,661,308,459.53 | $615,321.40 | $207,361.36 |
| lower_lgd_sensitivity | $818,705,688.42 | $615,321.40 | $207,361.36 |
| no_ead_retention | $910,136,462.64 | $615,321.40 | $207,361.36 |
| higher_volatility | $915,434,208.34 | $644,366.09 | $207,361.36 |
| baseline_correlation | $915,434,208.34 | $597,183.07 | $207,361.36 |
| alternative_market_seed | $915,434,208.34 | $624,143.54 | $207,361.36 |

The separate risks above are never summed. A negative central path loss is a gain. The development severe central path still shows an investment gain despite higher tail risk and sharply higher credit ECL. This behavior reflects its prior-return estimate and declared overlays, so scenario names alone are not tests of monotonicity. Credit accounting uses undiscounted principal loss, and investment VaR and ES are distributional measures conditional on named paths.

## Verification and reproducibility

- All 82 tests passed, including all 68 existing foundation, credit, market and portfolio tests. Ruff lint and formatting, uv lock consistency and Git whitespace checks passed.
- Independent checks reconciled credit exposure and loss totals by product, competing probability mass, portfolio value paths, and asset and factor loss contributions separately. They verified market ES no lower than VaR and found no cross-book aggregate.
- The foundation rerun passed 20 controls. The credit rerun reproduced 1,193 origination and 21,870 behavioral scores, market reproduced 20,790 forecast rows, and portfolio optimization reproduced 3,780 daily rows exactly.
- Independent unit fixtures cover native BLS and Treasury units, Board data parsing, release lags and vintage perturbation, benchmark ARIMA and VAR, purged onset labels, duration and convexity, cash flow conservation, and paired scenarios.
- Representative figures are synthetic. [Forecast intervals](milestone_5_figures/forecast_interval.png) · [Recession probability](milestone_5_figures/recession_probability.png) · [Unemployment paths](milestone_5_figures/scenario_unemployment.png) · [Credit ECL](milestone_5_figures/credit_losses.png) · [Investment central losses](milestone_5_figures/investment_losses.png)

```sh
uv sync --locked
uv run --locked fri macro-acquire --snapshot data/gov-bls --providers BLS --start-year 2017 --end-year 2025
uv run --locked fri macro-acquire --snapshot data/gov-treasury --providers TREASURY --start-year 2022 --end-year 2025
uv run --locked fri macro-acquire --snapshot data/gov-board --providers FED_BOARD --start-year 2017 --end-year 2025
for source in bls treasury board; do
  uv run --locked fri --database data/government.duckdb macro-government --snapshot "data/gov-$source" --report "artifacts/gov-$source"
done

for profile in small development research; do
  uv run --locked fri generate --profile "$profile" --snapshot "data/credit-$profile"
  uv run --locked fri market-generate --profile "$profile" --snapshot "data/market-$profile"
  uv run --locked fri macro-generate --profile "$profile" --snapshot "data/macro-$profile"
  uv run --locked fri --database "data/macro-$profile.duckdb" macro-forecast --snapshot "data/macro-$profile" --report "artifacts/macro-$profile" --stride 12
  draws=600
  if [ "$profile" = small ]; then draws=300; fi
  uv run --locked fri --database "data/stress-$profile.duckdb" stress-test --macro-snapshot "data/macro-$profile" --credit-snapshot "data/credit-$profile" --market-snapshot "data/market-$profile" --report "artifacts/stress-$profile" --draws "$draws"
done

uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
git diff origin/main --check
```

## Completion and limits

Direct descriptive ingestion, versioned synthetic releases, chronological forecasting, recession modeling, fixed-income math and linked stress completed on the three research sizes. Results are conditional on synthetic parameters, relatively few forecast origins and recession events, clipped macro and return domains, and predeclared hypothetical sensitivities. No strict real-time forecast was evaluated on the government snapshots. BEA, verified historical government vintages and any real-world credit/market stress calibration remain deferred. The conditional monthly market residual model uses a square-root-of-21 approximation and frictionless resets. Credit stress is computed only on central scenario paths, with the separate linked experiment providing paired realized outcomes. [Methodology](../docs/economic_forecasting_methodology.md) · [Learning curriculum](../docs/learning/economic_forecasting.md)
