# Learn economic forecasting and stress testing

Start with the small synthetic forecast and stress workflows in the [validation report](../../reports/milestone_5_validation.md). Keep observed data, model forecasts and hypothetical scenario outcomes distinct.

## 1. Read economic indicators in their native units

Real GDP tracks output after price adjustment. An index of consumer prices measures price levels, while CPI inflation is a change in that level. Unemployment is the share of the labor force without a job and actively seeking work. Payroll counts are establishment estimates of employment positions, and the two surveys need not move together. Policy rates can respond to inflation and labor conditions, while long rates reflect expectations and term premia.

If real output moves from 100 to 101 in a quarter, quarterly growth is 1% and annualized growth is \(1.01^4-1=4.06\%\). If unemployment moves from 4% to 4.5%, it rises by 0.5 percentage point or 50 basis points. The relative change is 12.5%. A yield curve is inverted at 10y−3m when the long yield minus the short yield is negative. That spread is a historical indicator and neither asserts a recession nor identifies a causal mechanism.

**SQL exercise.** Find the eligible synthetic inflation vintage at a historical origin.

```sql
select observation, value, vintage, available_on
from macro.observations
where series = 'inflation' and available_on <= date '1985-06-30'
qualify row_number() over (
    partition by fingerprint, series, observation order by vintage desc
) = 1
order by observation desc
limit 5;
```

Change the predicate to March 31. Explain why first-quarter GDP is absent until its release and why a final revised archive would give a different answer.

## 2. Recognize time-series structure

A weakly stationary process has constant mean and variance and autocovariance that depends on the lag. A random walk accumulates shocks and violates that property. ADF tests a unit-root null, while KPSS tests stationarity as its null. Short samples and structural shifts can leave either test inconclusive. ACF summarizes serial correlations, and PACF isolates linear dependence after intermediate lags. Seasonal naive repeats the corresponding prior-season observation. Holt and Holt–Winters model level, trend and potentially seasonality with smoothing updates.

For an ARIMA(1,1,1), \((1-\phi L)(1-L)y_t=c+(1+\theta L)\epsilon_t\). The difference operator removes one unit root under the model, and the moving average uses a lagged disturbance. A SARIMA can add a seasonal AR term on \(L^{12}\) for monthly observations. The project fits selected economic transformations rather than automatically differencing every series.

**Modeling exercise.** Read `monthly_forecasts.parquet`. For a three-month forecast, compute RMSE manually for last value, ARIMA and VAR on common test origins. Then compare first-release RMSE with final-revision RMSE. Read `steps_from_last_release` and explain why it can exceed the nominal horizon. Inspect interval coverage against the stated 90% level and examine the number of forecasts before interpreting the difference.

## 3. Model a multivariate economy and a recession target

A VAR(1) evolves \(x_t=c+Ax_{t-1}+u_t\), where \(E[u_tu_t^\top]=\Sigma\). It is stable when the eigenvalues of \(A\) lie inside the unit circle. With cholesky factor \(P\) of \(\Sigma\), an orthogonalized response at horizon \(h\) is \(A^hP\). Switching variables changes \(P\), so the response depends on ordering. A reduced-form innovation does not identify a causal policy intervention.

**Python exercise.** Read the scenario manifest and derive the one-step VAR estimate from the last eligible vector and exported coefficients. Inspect the signs of the ordered impulse responses and compare them with the imposed stagflation path. Write down what changes if the variables are reordered and what stays tied to the scenario assumptions.

A forecast of recessions within six months must define whether it predicts current state, onset or any future occupancy. This project predicts onset. A recession present today can still generate a negative label if no new onset occurs in the forward window. Compare the prevalence forecast with ridge and boosting, using average precision and Brier score as well as AUC. Inspect false alarm months and first lead times. Explain why a rich predictor model can discriminate above baseline yet yield worse calibration.

## 4. Price a bond and reconcile its interest rate exposure

For a two-year, $1,000 bullet paying 4% semiannually at a 4% nominal yield, discount $20 at periods 1–3 and $1,020 at period 4. The price is exactly $1,000. Macaulay duration is the cash-flow-weighted return of capital in years. Modify it by \(1/(1+y/f)\) to approximate price sensitivity. With modified duration 8 and convexity 75, a 100 bp upward yield move gives roughly \(-8(0.01)+0.5(75)(0.01)^2=-7.625\%\).

```python
from financial_risk_intelligence.macro.stress import bond

base = bond(1000, 0.04, 2, 2, 0.04)
up = bond(1000, 0.04, 2, 2, 0.0401)
down = bond(1000, 0.04, 2, 2, 0.0399)
print(base["price"], base["dv01"], (down["price"] - up["price"]) / 2)
```

Compare duration, convexity and exact repricing under 25, 100 and 200 bp moves. Explain why this valuation is not a historical Treasury total-return series and why par yields should not be substituted directly for spot discount rates.

## 5. Stress the fixed credit and investment books

Suppose month-one default and prepayment probabilities are 10% and 5%, and month-two default conditional on survival is 10%. Two-month cumulative default probability is \(0.10+0.85(0.10)=18.5\%\). For exposures of $1,000 and $900 and 40% severity, expected loss is \(0.10(1000)(0.40)+0.085(900)(0.40)=\$70.60\). Multiplying each month's cumulative probability by exposure would count some defaults twice.

**Stress exercise.** Use `credit_stress.csv` to reconcile the product contributions to the all-product total in cents. Compare severe adverse and spread-wide paths with equal loan counts and opening exposure. In `market_attribution.csv`, group asset contributions by scenario and portfolio, then repeat separately for factor contributions. Each sum equals the central loss. Compare the central loss with Monte Carlo ES, and explain why credit ECL and investment ES cannot be added to obtain total stress loss.

## Interview questions

- What is the difference between GDP levels, growth rates and annualized quarterly growth?
- How do you prevent vintage leakage when joining quarterly GDP with monthly unemployment?
- What does stationarity buy you, and which diagnostics are likely to mislead after a structural break?
- When do recursive VAR and direct horizon regressions answer different questions?
- Why are nominal scenario severities distinct from probabilistic VaR and ES?
- How would you test whether a macro driver improves credit calibration independently of the simulator that generated the outcomes?

[Methodology](../economic_forecasting_methodology.md) · [Measured results](../../reports/milestone_5_validation.md)
