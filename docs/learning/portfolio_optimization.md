# Learn portfolio optimization with synthetic returns

Follow the measured development example and work from the allocation mathematics through the actual trade ledger.

## 1. Translate financial positions into vectors and matrices

If weights are \(w=(0.6,0.4)\) and daily returns are \((0.02,-0.01)\), value rises by \(w^\top r=0.008\). A covariance matrix stores each asset variance on its diagonal and co-movement off diagonal. With \(\Sigma=\operatorname{diag}(0.04,0.09)\), portfolio variance is \(0.6^2(0.04)+0.4^2(0.09)=0.0288\). Volatility is about 16.97% in the units of the covariance estimate. A positive semidefinite matrix yields nonnegative variance for every weight vector. A negative eigenvalue supplies a direction with negative modeled variance.

**SQL exercise.** In the DuckDB catalog, estimate a variance and covariance using only dates before a rebalance.

```sql
with prior as (
    select date,
           max(return_decimal) filter (asset = 'SYN01') as a,
           max(return_decimal) filter (asset = 'SYN02') as b
    from research.synthetic_market_returns
    where date < date '2007-04-02'
    group by date
)
select var_samp(a), var_samp(b), covar_samp(a, b)
from prior;
```

Now require both values present before computing covariance and explain why listwise alignment matters for larger matrices.

## 2. Solve a convex allocation

Long-only fully invested weights form a simplex. Linear asset and group bounds intersect it with half-spaces. Minimize a linear objective over those restrictions for a linear program. Minimize a PSD quadratic there for a convex quadratic program. A portfolio volatility constraint introduces a second-order cone.

The GMV Lagrangian with budget constraint is \(\mathcal L=w^\top\Sigma w-\nu(\mathbf1^\top w-1)\). Stationarity gives \(2\Sigma w=\nu\mathbf1\), so normalized inverse-covariance direction solves the unrestricted budget-only problem. For variances 0.04 and 0.09 above, it gives weights \((9/13,4/13)\). A 60% individual cap changes the allocation to \((0.6,0.4)\).

**CVXPY exercise.** Compare calculated weights, solver status and constraint residuals.

```python
import cvxpy as cp
import numpy as np

w = cp.Variable(2)
cov = np.diag([0.04, 0.09])
limit = w <= 0.60
problem = cp.Problem(cp.Minimize(cp.quad_form(w, cov)), [cp.sum(w) == 1, w >= 0, limit])
problem.solve(solver="CLARABEL")
print(problem.status, w.value, limit.dual_value)
```

Set the cap to 0.49. Explain infeasibility before calling the solver. Restore it and test stationarity, primal feasibility, nonnegative inequality multipliers and complementary slackness. Those are the Karush–Kuhn–Tucker conditions for this convex program under suitable constraint qualifications. A positive cap multiplier quantifies marginal sensitivity of the optimized variance to tightening that limit.

## 3. From the frontier to a capital allocation

Set \(\min_w w^\top\Sigma w\) with \(\mu^\top w\ge m\). Sweep \(m\) from the GMV portfolio's return to the maximum feasible return. The efficient branch contains the minimum variance allocation for each feasible higher target. Maximum Sharpe selects a steep estimated excess-return-to-risk tradeoff. Its positive-excess transformation requires a feasible allocation above the risk-free return. Under classical unconstrained borrowing and lending assumptions, combining the tangency portfolio and the risk-free asset traces a capital allocation line. This experiment keeps assets long-only and uses no borrowing.

**Debugging exercise.** Read `efficient_frontier.csv`. Identify active constraints and compare the first row with the GMV marker. Add a target higher than the feasible maximum and inspect status. Then replace estimated asset means with nearly equal numbers and describe the frontier and sensitivity of estimated Sharpe.

## 4. Allocate volatility and tail losses

For \(\sigma_p=\sqrt{w^\top\Sigma w}\), component volatility is \(w_i(\Sigma w)_i/\sigma_p\). Equal risk contribution for two independent assets leads to inverse-volatility weights. With 20% and 30% stand-alone volatility, weights 60% and 40% equalize component volatilities. More generally choose target risk budgets and inspect their deviation after imposing allocation limits.

For loss scenarios \(-r_j^\top w\), CVaR minimizes \(z+\sum_j u_j/[N(1-c)]\) subject to \(u_j\ge-r_j^\top w-z\) and \(u_j\ge0\). In two equally frequent states, the first asset loses 12% in one and the second asset loses 12% in the other. At 95% confidence a 50/50 portfolio minimizes the worst loss at 6%. If expected returns are 1% and 4% and the target is 3.1%, the risk-minimizing eligible mix is 30/70 and ES is 8.4%.

**Python exercise.** Compare the optimizer objective with sorted simulated portfolio losses, giving fractional weight to the empirical quantile boundary. Contrast variance contribution with sensitivity of scenario ES. Use the constrained run's risk-budget deviation to explain when an exact allocation is infeasible.

## 5. Rebalance with a self-financing trade

Starting from $100 in the first asset, moving entirely to the second at 1% of gross trade costs means selling $100 and buying \(99/1.01\approx\$98.0198\). The fee is about $1.9802. A frictionless target-dollar trade would buy $100 and create a funding shortfall. If an existing 50/50 portfolio earns 20% on the first asset and zero on the second, closing weights are 6/11 and 5/11. An explicit trade is needed to restore the allocation.

**Ledger exercise.** Pick a row from `optimization_events.csv` and join it to `holdings.parquet` and `daily_portfolios.parquet`. Reconcile cost with gross traded USD, the pre- and post-trade wealth equation and the realized net return. Compare cost grids and explain why a holding-weight-based turnover limit differs slightly from executed turnover after fees.

## 6. Defend the out-of-sample result

Annotate training, validation and test dates. Explain why a return can inform tomorrow's allocation after it is observed, and how using it for today's trade would leak. Compare Sharpe, geometric growth, drawdown and cost at the same evaluation dates. Inspect robustness across seeds and whether paired differences change sign. Explain why means tend to be more difficult to estimate than covariance and how shrinkage can reduce sensitivity.

**Interview questions**

- What happens when a covariance matrix is singular or indefinite?
- How would you distinguish an infeasible portfolio from a feasible candidate with an unreliable optimum?
- How do a turnover penalty, a turnover constraint and incurred transaction costs differ?
- Why can higher realized Sharpe accompany lower cumulative compounded return?
- What practical market data rights and delisting evidence would you require before a real-security backtest?

[Measured report and reproduction commands](../../reports/milestone_4_validation.md) · [Methodology](../portfolio_optimization_methodology.md)
