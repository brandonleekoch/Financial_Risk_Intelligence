# Portfolio optimization research methodology

The executable workflow uses the existing deterministic synthetic market generator and its Parquet/DuckDB contract. The normal and clustered configurations cover different distributions. All dates follow a synthetic weekday calendar. French monthly data remain in their existing private descriptive scope. The proposed four-instrument Alpha Vantage pilot requires owner access and a permitted research use. [Market data rights](market_data_integration.md)

## Estimation and selection

The target is one-day arithmetic return. Historical mean expands from inception and rolling mean uses the trailing estimation window. EWMA applies normalized geometric weights \(\lambda^{T-t}\) to that window, with no invented pre-sample observations. Pooled shrinkage estimates \((1-s)\bar r_i+s\bar r_{\rm pool}\). A separate factor model estimates \(r_f+(1-s)B\bar f\), with no fitted intercept in the expected return forecast and factor premia shrunk toward zero. \(B\) indexes assets by rows and factor terms by columns. Factor estimates are from the existing six-factor OLS routine. Fitted asset loadings, expected excess returns and horizons use observations through the prior period only.

Sample, EWMA and Ledoit–Wolf covariance use the existing market risk code on the same complete panel. A factor alternative uses \(B\Sigma_f B^\top+D\), with \(D\) the diagonal sample variance of residuals. Residual covariance outside the diagonal is assumed zero for that estimator. Asset order is carried from the validated panel through forecast, optimizer and accounting inputs. Matrices are checked for finite values, symmetry and positive semidefiniteness. Tiny negatives within the prior market risk tolerance are clipped in the eigen square root. Material negative eigenvalues reject the problem. Conditioning, eigenvalues, estimated hold-period risk and realized gross variance are reported.

Initial training occupies 55% of observations and validation the next 20% by default. A bounded one-coordinate screen on the robust strategy compares window size, periodicity, risk aversion, mean and covariance estimators. It selects validation net Sharpe, freezes that design before the final test, and applies the same design to the strategy comparison. Use `--fixed-design` for prespecified assumptions. Models update at scheduled rebalances using prior returns, including previous test outcomes once observed. Daily dates and capital are common across strategies. A bounded test sensitivity grid is descriptive and does not change the selected design.

## Mathematical programs

| Strategy | Optimization |
| --- | --- |
| GMV | Minimize \(w^\top\Sigma w\). The unrestricted analytical check solves \(\Sigma x=1\) and normalizes \(x\) under nonsingularity. |
| Markowitz | Minimize \(\lambda w^\top\Sigma w-\mu^\top w\), with positive \(\lambda\). |
| Robust | Add \(\gamma\lVert w\rVert_2^2+\eta\lVert w-w_{\rm pre}\rVert_1\) to Markowitz. The objective's turnover penalty is a daily regularizer distinct from the actual trade-level cost deducted in accounting. |
| Maximum Sharpe | If some feasible excess return is positive, set \(y=w/[a^\top w]\), \(k=1/[a^\top w]\), for \(a=\mu-r_f\mathbf 1\). Solve for minimum \(y^\top\Sigma y\) with the constraints homogenized and \(a^\top y=1\), then recover \(w=y/k\). If the maximum feasible excess return is nonpositive, use feasible-start multistart SLSQP and report local candidates. |
| Maximum diversification | Use the same positive-numerator transform with \(a_i=\sqrt{\Sigma_{ii}}\). Reject a zero-volatility ratio. |
| Risk budgeting | Minimize \(\tfrac12 x^\top\Sigma x-\sum_i b_i\log(x_i)\) with positive budgets and positive-definite covariance. Normalize the solution and test feasibility. If constraints prevent the exact allocation, solve for smaller squared risk-share errors from feasible starts and report actual deviation. |
| Minimum CVaR | Minimize \(z+\sum u_i/[N(1-c)]\) with \(u_i\ge-r_i^\top w-z\), \(u_i\ge0\), using prior scenarios. A target return can be added. Reconcile the optimized objective with the independently evaluated fractional mass of the empirical loss distribution. The auxiliary threshold may be nonunique. |

The frontier starts at constrained GMV return and ends at the maximum feasible return. Each point solves minimum variance at or above a target on that nondominated branch. Frontier estimates are daily input estimates at the first test origin. Benchmark points are actual computed reference weights.

Constraints cover full investment, long-only, asset and group bounds, factor lower or upper bounds including target bands, target expected return, maximum volatility and turnover. The one-way target cap is half the L1 weight distance from drifted pre-trade weights. Factor targets apply to \(B^\top w\). Estimated exposures and daily ex-post realized-return regressions are exported separately. Benchmarks retain their declared weights independently of optimizer constraints. The factor-constrained variant adds a default 1.05 market beta ceiling.

CVXPY uses the open-source CLARABEL conic solver. Requested primal and gap tolerances are \(10^{-9}\). Every returned solution is checked independently in weight space with acceptance tolerance \(2\times10^{-7}\), using scaled residuals for target return and volatility. Only accepted solutions trade. An inaccurate solver status remains a diagnostic. Convex objective values are recomputed after normalization, and CVaR must agree with the empirical ES calculation. SLSQP uses multiple feasible starts and records its status without assuming a global optimum. The exact risk-budget label requires a maximum share deviation within \(2\times10^{-5}\). Singular covariance can invalidate a risk-budget problem or ratio. Failed rebalances carry prior holdings, or initial non-interest-bearing cash if the strategy has never been invested. `fallback: raise` is available for fail-fast experiments.

## Cash and execution

Monthly and quarterly rebalances occur before the first observed return in the corresponding calendar period. An integer interval counts synthetic weekdays from the start of that split. Buy-and-hold buys once. Rebalanced equal weight, concentration at 70% in the first asset, and descending predetermined weights are distinct benchmarks. Starting holdings are zero and all portfolios have the same initial cash. The first purchase incurs cost. There is no forced terminal liquidation or return credited to uninvested fallback cash. Dollar amounts retain floating-point precision and are displayed with appropriate rounding.

Let \(p^-\) denote dollar holdings and \(V^-\) wealth including cash just before the trade. Executed positions are \(V^+ w\), with
\[
V^+=V^- - c\lVert V^+w-p^-\rVert_1.
\]
The rate \(c\) is a proportion of gross traded dollars. The equation is continuous and strictly increasing when rearranged for \(0\le c<1\), because the absolute trade term has Lipschitz constant one for nonnegative weights summing to one. A bracketed numerical root finds the unique investable amount. Holdings then receive the realized asset return. Fees apply to actual trades inferred from resulting positions. Execution turnover reports actual gross dollars divided by pre-trade wealth and half that ratio after initial funding. Initial purchases enter gross turnover and total cost. The zero-cost grid is a separately rerun strategy. Gross compounding within a cost-bearing run removes explicit fees from the return sequence while keeping its actual executed weights.

## Evaluation and outputs

Net wealth and annualized geometric return measure compounding. Sharpe uses mean arithmetic daily excess return divided by its sample standard deviation times \(\sqrt{252}\). Sortino uses the realized daily risk-free return as minimum acceptable return and mean squared negative excess across all days. Calmar divides annualized geometric growth by absolute peak-to-trough drawdown. Undefined zero denominators stay missing. ES and VaR use the existing 95% loss-positive empirical convention. Performance comparisons include annualized tracking error, information ratio and relative wealth against rebalanced equal weight, and a 21-day circular bootstrap interval of annualized mean paired return difference. Simple annualization and block resampling are descriptive in the presence of common regimes and changing volatility.

The output manifest records code, verified fingerprints, parameters, costs, bounds, dates, failures, versions and resources. Tables export daily wealth and returns, executed and target weights, position dollars, factor exposures, forecast covariance, estimated and realized risk, solver status and residuals. Frontier and strategy charts use calculated points. Local trajectories belong under ignored output paths. A compact six-path robustness study compares three prespecified seeds on each of the two scenarios. These paths illuminate sensitivity but are a small experiment on a single simulator.

[Reproduction and measured results](../reports/milestone_4_validation.md) · [Learning curriculum](learning/portfolio_optimization.md)
