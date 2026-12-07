# Milestone 4 validation

Measured December 6, 2026. The implementation completed small, development and research portfolio optimization, a separate constrained 99% CVaR run, and six prespecified seed runs. The development equal-weight benchmark gained 104.90% net over 630 synthetic observations. Each optimizer gained less on that path. On the 1,260-observation research test all strategies lost money, and maximum diversification lost 31.62% versus 44.45% for equal weight. These differences illustrate scenario and estimation dependence.

## Architecture, inputs and rights

The branch starts from the verified Milestone 3 merge `278285107f67aaf74384d56eeb5d6ddd4604728c`. The CLI uses the existing synthetic generator and hashed Parquet registration through DuckDB. It preserves existing adapter and warehouse behavior. The workflow fits prior-only return, factor and covariance inputs, screens a bounded validation menu, solves long-only convex and nonlinear allocations, checks actual constraints, executes self-financing trades and tracks daily holdings and net wealth.

The main runs verified the seed-127 market snapshots from Milestone 3 without changing the generator. Fresh seed runs cover normal and clustered scenarios. No instrument data were acquired. The official monthly documentation describes adjusted prices and dividends. The provider's EULA ties access to key registration and restricts ordinary access to eligible private individual research. Owner entitlement, storage, intended modeling and publication rights remain unverified, and instrument returns would need corporate-action, delisting and survivorship checks. French observations were outside the predictive workflow. [Data rights and source review](../docs/market_data_integration.md)

## Data, calendar and resource use

| Profile | Simulated weekdays | Assets | Asset returns | Train / validation / test | Test start | Last | Runtime | Peak RSS MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | 1260 | 4 | 5,040 | 693 / 252 / 315 | 2003-08-18 | 2004-10-29 | 10.03 s | 355.2 |
| development | 2520 | 8 | 20,160 | 1,386 / 504 / 630 | 2007-04-02 | 2009-08-28 | 40.60 s | 375.9 |
| research | 5040 | 12 | 60,480 | 2,772 / 1,008 / 1,260 | 2014-06-30 | 2019-04-26 | 45.02 s | 426.5 |
| bounded | 2520 | 8 | 20,160 | 1,386 / 504 / 630 | 2007-04-02 | 2009-08-28 | 11.35 s | 363.3 |

Measured implementation `1c11d018502f10c05e12d9ca90b54ee121b45a6b`, Python 3.12.14, cvxpy 1.9.4, clarabel 0.11.1, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, duckdb 1.5.6, statsmodels 0.15.0. The Cloud container had two CPU cores by cgroup allowance, 8 GiB memory and about 5.1 GiB available workspace disk before execution. Measurements include local reports and plots. Some runs overlapped with other verification.

- Small fingerprint `54450e2df106b4697e28923475f582c4679d904d0cd1e209a621a577270cef6f`.
- Development fingerprint `6d0990459e70fc98fcb8adcc8dc4954d48847f390d79d94c156a61d0830d2fa4`.
- Research fingerprint `415c37af413b6f30a727d5d4303496e7dc36c54c9dc84dd9580594cfcc9aa082`.

## Estimation and optimization

Expected returns are daily arithmetic estimates. The screen compares historical expanding means, rolling means, EWMA, pooled shrinkage and factor-implied means. Sample, EWMA and Ledoit–Wolf reuse Milestone 3 calculations, and factor covariance uses observed factor dependence and diagonal residual variance. Covariance is checked before optimization and before Euler attribution. Benchmark-relative comparisons use aligned dates and actual prior-period information.

CVXPY with CLARABEL solves convex variance, linear tail and transformed positive-numerator ratio objectives. SciPy SLSQP handles nonpositive excess Sharpe and constrained approximate risk budgets. Maximum diversification replaces the excess return numerator with individual volatility. Risk budgets use a log-barrier formulation before checking any extra allocation limits. Convex feasibility and gap tolerances are 1e-9, independent candidate acceptance is 2e-7 and risk share matching tolerance is 2e-5. Nonlinear local outputs retain their method label. CVaR objectives are independently recomputed on the empirical scenario tail.

| Profile | Selected mean | Selected covariance | Window | Rebalance | Aversion | Accepted allocations | Fallbacks | Largest residual |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| small | shrinkage | ledoit_wolf | 252 | monthly | 8.0 | 120 | 0 | 7.267e-12 |
| development | factor | factor | 504 | monthly | 8.0 | 232 | 0 | 2.220e-16 |
| research | historical | ledoit_wolf | 504 | monthly | 8.0 | 472 | 0 | 3.331e-16 |
| bounded | shrinkage | ledoit_wolf | 504 | monthly | 8.0 | 145 | 0 | 2.345e-11 |

The constrained run fixed the design and used 2%–50% asset bounds, 18%–45% for the first two assets together, a market beta target of 1.00 with ±0.22 tolerance, 12% one-way target turnover, a daily expected return floor of −0.2%, and a 6% daily volatility cap. Independent measurement across optimized trades found a market beta range of 0.7800–1.0733 and maximum target turnover of 12.0000000023%. Matching risk budgets are verified by their reported maximum deviation. The bounded run accepted 29 99% CVaR allocations, each with 504 prior scenarios.

| Profile | GMV expected daily return | GMV daily volatility | Efficient endpoint return | Endpoint volatility | Accepted frontier solves / ratio and GMV reference points |
| --- | --- | --- | --- | --- | --- |
| small | 0.03% | 0.97% | 0.03% | 1.16% | 18/18 |
| development | 0.01% | 1.38% | 0.02% | 1.88% | 18/18 |
| research | 0.04% | 1.06% | 0.09% | 1.74% | 18/18 |
| bounded | 0.02% | 1.49% | 0.03% | 1.73% | 18/18 |

The range shown starts at the constrained GMV point and ends at the maximum attainable return. Forecast means and conditional risk support optimization at the first test origin. They are separate from realized performance.

### Research first-origin allocations

- gmv. Largest weights SYN11 48.61%, SYN01 19.41%, SYN04 13.87%. Daily estimated volatility 1.06%.
- sharpe. Largest weights SYN10 47.08%, SYN06 35.13%, SYN03 17.79%. Daily estimated volatility 1.49%.
- risk_parity. Largest weights SYN11 11.18%, SYN01 9.72%, SYN04 9.61%. Daily estimated volatility 1.21%.
- diversification. Largest weights SYN03 18.32%, SYN04 15.78%, SYN01 13.61%. Daily estimated volatility 1.16%.
- cvar. Largest weights SYN11 41.19%, SYN01 30.23%, SYN06 13.13%. Daily estimated volatility 1.11%.
- robust. Largest weights SYN11 39.62%, SYN01 19.23%, SYN06 16.10%. Daily estimated volatility 1.08%.

## Out-of-time portfolios

### Small

| Strategy | Gross return | Net return | Annual volatility | Sharpe | Maximum drawdown | Trading cost USD | Annualized one-way turnover |
| --- | --- | --- | --- | --- | --- | --- | --- |
| buy_hold | 23.69% | 23.57% | 18.05% | 0.917 | -18.54% | 999.00 | 0.00% |
| equal | 23.24% | 23.08% | 17.96% | 0.902 | -18.51% | 1,414.46 | 13.35% |
| concentrated | 21.04% | 20.89% | 21.84% | 0.712 | -26.41% | 1,307.90 | 9.80% |
| diversified | 25.39% | 25.22% | 19.71% | 0.909 | -20.81% | 1,427.62 | 13.51% |
| gmv | 21.57% | 21.39% | 14.94% | 0.978 | -12.19% | 1,612.05 | 20.56% |
| markowitz | 25.65% | 25.43% | 14.98% | 1.151 | -12.05% | 1,842.32 | 27.46% |
| sharpe | 29.96% | 29.63% | 15.29% | 1.303 | -11.98% | 2,943.46 | 62.71% |
| risk_parity | 23.18% | 23.01% | 17.25% | 0.930 | -17.26% | 1,412.35 | 13.48% |
| diversification | 23.94% | 23.74% | 16.99% | 0.969 | -16.70% | 1,740.69 | 24.05% |
| cvar | 23.09% | 22.84% | 15.02% | 1.036 | -11.99% | 2,270.78 | 41.85% |
| robust | 25.06% | 24.85% | 14.97% | 1.126 | -12.10% | 1,779.91 | 25.38% |
| factor_constrained | 25.65% | 25.43% | 14.98% | 1.151 | -12.05% | 1,842.32 | 27.46% |

### Development

| Strategy | Gross return | Net return | Annual volatility | Sharpe | Maximum drawdown | Trading cost USD | Annualized one-way turnover |
| --- | --- | --- | --- | --- | --- | --- | --- |
| buy_hold | 107.35% | 107.14% | 23.30% | 1.281 | -17.06% | 999.00 | 0.00% |
| equal | 105.37% | 104.90% | 23.07% | 1.273 | -18.21% | 2,666.78 | 25.43% |
| concentrated | 162.54% | 162.07% | 28.06% | 1.443 | -27.22% | 2,274.34 | 16.49% |
| diversified | 119.94% | 119.45% | 23.81% | 1.356 | -20.48% | 2,706.53 | 24.60% |
| gmv | 65.38% | 64.76% | 22.28% | 0.918 | -16.56% | 4,373.33 | 55.45% |
| markowitz | 65.72% | 65.08% | 22.29% | 0.921 | -16.35% | 4,506.17 | 57.60% |
| sharpe | 94.01% | 91.74% | 25.88% | 1.058 | -27.83% | 14,087.83 | 215.32% |
| risk_parity | 98.86% | 98.40% | 22.88% | 1.224 | -17.41% | 2,715.68 | 26.18% |
| diversification | 81.86% | 81.34% | 23.19% | 1.056 | -18.98% | 3,313.08 | 37.78% |
| cvar | 67.26% | 65.73% | 23.16% | 0.902 | -17.79% | 11,050.32 | 163.64% |
| robust | 66.41% | 65.88% | 22.27% | 0.930 | -16.25% | 3,713.89 | 44.58% |
| factor_constrained | 65.72% | 65.08% | 22.29% | 0.921 | -16.35% | 4,506.17 | 57.60% |

### Research

| Strategy | Gross return | Net return | Annual volatility | Sharpe | Maximum drawdown | Trading cost USD | Annualized one-way turnover |
| --- | --- | --- | --- | --- | --- | --- | --- |
| buy_hold | -41.61% | -41.67% | 23.10% | -0.438 | -69.39% | 999.00 | 0.00% |
| equal | -44.25% | -44.45% | 23.42% | -0.470 | -69.89% | 2,284.21 | 26.03% |
| concentrated | -61.44% | -61.53% | 24.95% | -0.721 | -74.19% | 1,678.23 | 14.88% |
| diversified | -47.09% | -47.29% | 23.61% | -0.509 | -69.16% | 2,309.85 | 26.45% |
| gmv | -36.61% | -36.99% | 19.93% | -0.465 | -65.70% | 3,642.85 | 49.08% |
| markowitz | -36.85% | -37.22% | 20.13% | -0.462 | -66.27% | 3,536.18 | 48.29% |
| sharpe | -52.32% | -52.59% | 27.24% | -0.484 | -74.60% | 3,022.51 | 46.77% |
| risk_parity | -42.34% | -42.55% | 22.88% | -0.458 | -68.99% | 2,334.39 | 26.54% |
| diversification | -31.20% | -31.62% | 22.60% | -0.312 | -67.31% | 3,737.55 | 51.36% |
| cvar | -36.98% | -37.61% | 20.20% | -0.465 | -69.00% | 5,732.32 | 90.92% |
| robust | -36.37% | -36.65% | 20.15% | -0.452 | -65.99% | 2,813.63 | 34.62% |
| factor_constrained | -36.85% | -37.22% | 20.13% | -0.462 | -66.27% | 3,536.18 | 48.29% |

Gross performance removes cost from returns at the actual executed weights. It differs from an independent zero-cost replay, where costs can affect drift and subsequent trades. One-way turnover excludes the initial purchase, while gross turnover and cost include it. Net wealth includes trade-level fees, with no forced terminal liquidation. The daily and trade reports expose expected-versus-realized variance, factor exposures, active-return intervals, tail risk and effective asset count.
## Robustness and costs

| Development strategy | bps | Net return | Trading cost USD | Annualized one-way turnover |
| --- | --- | --- | --- | --- |
| equal | 0 | 105.37% | 0.00 | 25.43% |
| gmv | 0 | 65.38% | 0.00 | 55.45% |
| robust | 0 | 66.41% | 0.00 | 44.58% |
| equal | 5 | 105.14% | 1,334.36 | 25.43% |
| gmv | 5 | 65.07% | 2,189.02 | 55.45% |
| robust | 5 | 66.14% | 1,858.65 | 44.58% |
| equal | 10 | 104.90% | 2,666.78 | 25.43% |
| gmv | 10 | 64.76% | 4,373.33 | 55.45% |
| robust | 10 | 65.88% | 3,713.89 | 44.58% |
| equal | 25 | 104.21% | 6,652.33 | 25.42% |
| gmv | 25 | 63.83% | 10,898.08 | 55.45% |
| robust | 25 | 65.08% | 9,259.24 | 44.58% |

| Research robust variant | Net return | Annualized volatility | Mean effective assets | Annualized one-way turnover |
| --- | --- | --- | --- | --- |
| selected | -36.65% | 20.15% | 3.118 | 34.62% |
| sample_covariance | -36.94% | 20.09% | 2.782 | 36.05% |
| ledoit_wolf | -36.65% | 20.15% | 3.118 | 34.62% |
| ewma_covariance | -43.69% | 21.46% | 3.105 | 304.32% |
| raw_rolling_mean | -20.42% | 21.49% | 3.065 | 90.45% |
| pooled_shrinkage | -31.26% | 20.02% | 2.748 | 40.27% |
| quarterly | -37.46% | 20.14% | 3.142 | 23.02% |
| rolling_252 | -39.21% | 20.54% | 3.416 | 81.32% |
| expanding | -36.43% | 19.86% | 2.805 | 4.40% |
| asset_cap_35pct | -36.56% | 20.63% | 4.676 | 35.93% |

| Research strategy | Median one-way change under mean perturbation | Max one-way change under covariance estimator switch |
| --- | --- | --- |
| markowitz | 66.72% | 33.03% |
| robust | 65.80% | 32.44% |


### Prespecified seed pairs

| Scenario | Strategy | Mean net return | Min–max net return | Median paired excess net return | Wins vs equal |
| --- | --- | --- | --- | --- | --- |
| clustered | cvar | -1.62% | -28.35% to 13.91% | -1.27% | 1/3 |
| clustered | equal | -1.10% | -29.76% to 15.18% | 0.00% | 0/3 |
| clustered | gmv | 1.74% | -28.46% to 24.88% | 1.30% | 2/3 |
| clustered | robust | 1.56% | -28.70% to 22.90% | 1.06% | 2/3 |
| clustered | sharpe | -1.75% | -24.73% to 17.71% | 5.03% | 2/3 |
| normal | cvar | 4.49% | -8.14% to 22.17% | 1.96% | 2/3 |
| normal | equal | 2.92% | -11.79% to 23.08% | 0.00% | 0/3 |
| normal | gmv | 4.02% | -8.72% to 20.28% | 3.02% | 2/3 |
| normal | robust | 4.36% | -8.09% to 20.87% | 2.82% | 2/3 |
| normal | sharpe | 3.60% | -13.04% to 26.30% | 3.22% | 2/3 |

All six paths use the same fixed 504-window, monthly, Ledoit–Wolf and pooled return shrinkage design. Each strategy is paired on the same seed and scenario. Three paths per scenario provide a sensitivity check with limited sampling power. [Seed-level results](milestone_4_seed_summary.csv)

## Financial and software validation

- The complete suite passed **68 tests** in 69.00 seconds, including all 51 foundation, credit and market tests. Ruff lint, Ruff formatting, uv lock consistency and Git whitespace checks passed.
- An independent audit reconciled all 30,240 portfolio-day records across the three profiles and the bounded experiment. Holdings summed to NAV, actual fees equaled proportional gross trades, and closing wealth equaled post-cost wealth times the realized gross return.
- The same audit reconciled every Euler volatility sum and all 132 executed CVaR objectives to an independently sorted fractional historical loss tail. It checked realized target exposures, group, asset and turnover limits for the constrained trades.
- The small optimizer rerun reproduced weights and daily accounting exactly. The separate small credit run passed the 20 foundation gates and reproduced 1,193 origination and 21,870 behavioral scores exactly. The market-risk regression reproduced 20,790 tail forecast rows exactly.
- The temporal perturbation fixture changed future returns and verified earlier factor-based targets and estimates remained unchanged. Other fixtures covered infeasibility and solver errors, both Sharpe branches, analytical GMV and diagonal risk budgets, explicit fee calculations, drift and fallback cash.

[Research frontier](milestone_4_figures/research_frontier.png) · [Research wealth](milestone_4_figures/research_wealth.png) · [Research executed allocation](milestone_4_figures/research_allocation.png)

## Reproduce

```sh
uv sync --locked
for profile in small development research; do
  uv run --locked fri market-generate --profile "$profile" --snapshot "data/market-$profile"
  uv run --locked fri --database "data/portfolio-$profile.duckdb" portfolio-optimize --snapshot "data/market-$profile" --report "artifacts/portfolio-$profile"
done

uv run --locked fri --database data/portfolio-bounded.duckdb portfolio-optimize --snapshot data/market-development --report artifacts/portfolio-bounded --config configs/portfolio_bounded.json --confidence .99 --fixed-design --skip-robustness --strategies equal gmv markowitz cvar risk_parity factor_constrained

for scenario in normal clustered; do
  for seed in 127 311 907; do
    name="portfolio-$scenario-$seed"
    uv run --locked fri market-generate --profile small --scenario "$scenario" --seed "$seed" --snapshot "data/$name"
    uv run --locked fri --database "data/$name.duckdb" portfolio-optimize --snapshot "data/$name" --report "artifacts/$name" --seed "$seed" --fixed-design --skip-robustness --strategies equal gmv sharpe robust cvar
  done
done

uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
git diff origin/main --check
```

## Completion and limitations

The portfolio framework, accounting, temporal and numerical validation, and all three synthetic sizes completed. The universe has fictional assets on a weekday calendar. Assumptions omit spreads, nonlinear market impact, taxes, whole-share constraints, financing and real execution timing. Constraint limits apply at trade time and can drift thereafter. Covariance and arithmetic means remain noisy, tail optimization uses finite historical scenarios, and nonpositive-Sharpe solutions and constrained risk budgets have local guarantees only. Real instrument acquisition and validation remain deferred. [Methodology](../docs/portfolio_optimization_methodology.md) · [Learning curriculum](../docs/learning/portfolio_optimization.md)
