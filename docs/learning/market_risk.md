# Learn market risk with a reproducible experiment

Reproduce the development profile and work through the results in order. Use decimal returns throughout the calculations.

## 1. Prices, returns and compounding

An index rises from 100 to 110 and then falls to 99. Simple returns are +10% and −10%. Wealth is \(1.10\times0.90=0.99\), a 1% loss. Log return adds exactly across the two periods, giving \(\log(0.99)\). For 12 monthly returns, compound the twelve gross returns to obtain the annual result. Explain why a long-short factor spread needs a separate investment convention before it can be compounded.

**SQL exercise.** Use the synthetic market catalog to compare cross-sectional and time-series dispersion.

```sql
select asset, count(*) as n, avg(return_decimal) as mean_return,
       stddev_samp(return_decimal) as daily_vol,
       stddev_samp(return_decimal) * sqrt(252) as annualized_vol
from research.synthetic_market_returns
group by asset
order by asset;
```

Then independently compute rolling variance by date with a 63-row trailing SQL window. Explain when square-root-of-time scaling may be misleading.

## 2. Conditional variance and likelihood

With \(h_0=0.01\), \(\lambda=0.8\) and the latest return 0.2, EWMA gives \(h_1=0.8(0.01)+0.2(0.2^2)=0.016\). A Gaussian zero-mean model with variance \(h\) contributes \(-\frac12[\log(2\pi h)+r^2/h]\) to likelihood at each observation. Maximum likelihood adjusts the parameters to balance forecast sharpness and the cost of large residuals.

GARCH updates \(h_t=\omega+\alpha r_{t-1}^2+\beta h_{t-1}\). If \(\alpha=0.08\) and \(\beta=0.90\), the Gaussian/symmetric-model persistence is 0.98. For GJR, add \(\gamma r_{t-1}^2\) after a negative return. Student innovations put more probability in the tails and are standardized to variance one when degrees of freedom exceed two.

**Python exercise.** Read `volatility_parameters.csv`, `volatility_forecasts.csv` and `portfolio_history.csv`. Recompute a valid GARCH forecast between refits using the previous forecast variance and the return that arrived after it. Compute QLIKE on two forecast series and discuss the noise in squared returns as the target.

## 3. Explain factor exposures

CAPM models \(r_i-r_f=\alpha+\beta(r_m-r_f)+\epsilon\). If market excess return is 2% and beta is 1.2, its fitted contribution is 2.4 percentage points. FF3 adds SMB and HML. FF5 adds RMW and CMA. The momentum version adds the observed momentum spread. For a regression with an intercept, alpha is the predicted excess return at zero explanatory spreads. It is sample-dependent.

**Statistical exercise.** Compare `factor_coefficients.csv` with `factor_truth_diagnostic.csv`. Find an exposure whose synthetic loading is outside its nominal HAC confidence interval, or count how many are inside. Discuss sampling error, heteroskedasticity, overlapping model specifications and why multiple intervals can fail. Ask what omitted factors could do to the estimated intercept.

## 4. Matrix covariance and portfolio decomposition

Suppose two assets have variances 0.04 and 0.09 and covariance −0.02. Weights of 0.75 and 0.25 yield \(0.75^2(0.04)+0.25^2(0.09)+2(0.75)(0.25)(-0.02)=0.020625\). Portfolio volatility is about 14.36% in the same time units. To allocate volatility, compute \(\Sigma w\), divide by portfolio volatility and multiply each result by the corresponding weight. The components sum to portfolio volatility. Discuss why a negative covariance can make the marginal contribution negative.

A positive definite covariance has Cholesky decomposition \(\Sigma=LL^\top\). For \(z\sim N(0,I)\), \(Lz\) has covariance \(\Sigma\). The project uses an eigen square root that also handles singular positive-semidefinite inputs.

```python
import numpy as np

cov = np.array([[0.04, -0.02], [-0.02, 0.09]])
w = np.array([0.75, 0.25])
rng = np.random.default_rng(127)
scenarios = rng.normal(size=(50_000, 2)) @ np.linalg.cholesky(cov).T
print((scenarios @ w).std(), np.sqrt(w @ cov @ w))
```

Now compare the sample and Ledoit–Wolf covariance artifacts. Explain why shrinkage can improve numerical stability while worsening estimation in a particular period.

## 5. Tail risk and Monte Carlo

Historical losses of 1, 4, 7 and 10 have 62.5% empirical VaR of 7. The upper 1.5 observations of mass contribute \((10+0.5(7))/1.5=9\) to ES. For zero-mean normal loss with volatility 2%, 95% VaR is about 3.29% and ES is about 4.13%. Hence a $1M portfolio has approximately $32,897 VaR and $41,254 ES in that horizon. For Student t, degrees of freedom govern tail thickness and the scale differs from standard deviation.

**Python exercise.** Read `mc_convergence_summary.csv`. Compare simulation variability for 512 and 8,192 draws and against the analytical tail. Explain why the number of draws in the tail matters more than the nominal sample size. Reconcile decimal VaR times notional with `var_usd` in `tail_forecasts.parquet`.

## 6. Forecast coverage and severity

An exception occurs when observed loss exceeds forecast VaR. A 95% risk model expects 10 exceptions over 200 forecasts. Suppose there were 20. Kupiec compares the likelihood of those 20 exceptions under probabilities 0.05 and 0.10. The statistic is
\[
2[20\log(0.10/0.05)+180\log(0.90/0.95)]\approx 8.26.
\]
Christoffersen groups adjacent observations into 00, 01, 10 and 11 transitions. Compare a run of clustered exceptions with equally many spaced exceptions. The count-only likelihood is identical, while the transition likelihood changes.

**Interpretation exercise.** For each model, compare `kupiec_p`, `independence_p`, `conditional_p`, the exact rate interval, quantile loss, FZ0 and the ES moment. Check the tail count before interpreting p-values. Discuss why passing a coverage test leaves the possibility of wrong severity, and why post-hoc tuning to the test exceptions biases the comparison.

## Interview questions

- How do total returns, factor spreads, excess returns and yields differ?
- Where would a same-day return enter the update if the forecast is for tomorrow?
- Which moment does EWMA estimate, and why can a Student t scale differ from volatility?
- What does near-unit GARCH persistence imply? How do you handle a failed or unstable fit?
- Why does VaR tell you less than ES about the worst outcomes? How do you assign ties in an empirical sample?
- Why can a newer retrospective archive fail point-in-time validation even when observations are sorted?

[Reproduce the project and compare measured results](../../reports/milestone_3_validation.md)
