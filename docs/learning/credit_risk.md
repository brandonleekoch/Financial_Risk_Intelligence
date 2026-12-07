# Learning credit risk with a simulated loan portfolio

Work through the sections in order. For each one, state the unit, timeline, target and population before reporting results. The project uses fictional loans and borrower records.

## 1. Read a credit file

An analyst considers repayment capacity, existing debt, prior repayment behavior, collateral and contract structure. Origination assessment uses the known application and loan terms. A servicing score also considers how the loan has performed. Distinguish a borrower's financial condition from the loan outcome. One person's mortgage may stay current while another account defaults.

An applicant with $60,000 income earns $5,000 monthly before tax. If existing obligations are $1,250 each month, DTI is 25%. A new $500 installment adds a 10% payment-to-income ratio. A $24,000 loan against $30,000 in collateral has 80% LTV. These ratios have different denominators and should be interpreted independently.

**SQL exercise.** In the generated DuckDB database, compute annualized loan payment divided by annual income and compare by product.

```sql
select l.product, count(*) loans,
       avg(12.0 * l.scheduled_payment_cents / b.annual_income_cents) payment_to_income
from research.loans l join research.borrowers b using (borrower_id)
group by l.product;
```

Then restrict `origination_date` to a predeclared cutoff and explain why later performance is unavailable.

## 2. Turn an association into a probability

Logistic regression models \(\log[p/(1-p)]=\beta_0+\beta^\top x\). The inverse logit maps this linear predictor to \(p=1/(1+e^{-z})\). A one-unit feature change multiplies default odds by \(e^{\beta_j}\) holding other inputs fixed. For a standardized feature that unit is one training standard deviation. If the initial PD is 10%, default odds are 1:9. A coefficient of \(\log 2\) doubles those odds to 2:9 and increases PD to \(2/11=18.18\%\). The probability increase depends on the starting odds.

**Python exercise.** Verify the calculation and reproduce the project’s out-of-time discrimination against a constant forecast.

```python
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

p = 0.10
odds_twice = 2 * p / (1 - p)
print(odds_twice / (1 + odds_twice))
s = pd.read_parquet("artifacts/credit-development/origination/scores.parquet")
for name in ["pd_overall", "pd_ridge_logistic", "pd_selected"]:
    print(
        name,
        average_precision_score(s["default"], s[name]),
        brier_score_loss(s["default"], s[name]),
    )
```

Interview prompt. Explain why changing the prevalence can change average precision even if ranking quality is similar.

## 3. Build a scorecard

Group feature values using training cutoffs. Suppose two bins have good/bad counts of 80/10 and 20/10. Their unsmoothed good shares are 0.80 and 0.20, and bad shares are 0.50 each. WOE values are \(\ln(1.6)=0.470\) and \(\ln(0.4)=-0.916\). IV is \(0.30(0.470)-0.30(-0.916)=0.416\). Adding half an observation per bin and class keeps the logs finite with zero events.

With 600 base points at 20:1 good-to-bad odds and 50 points per doubling, \(S=600+50\log_2(O/20)\), where \(O=(1-p)/p\). Score 650 means odds 40:1 and PD \(1/41\). The intercept gives base points, and each transformed feature supplies an additive point contribution.

**Python exercise.** Read `scorecard_points.parquet`, remove identifying, date and result columns, and sum the remaining point columns. Invert the score and check against `score_pd`. Use `scorecard_bins.csv` to explain a loan with low score and discuss sparse and missing bins.

## 4. Estimate survival, hazard and cumulative incidence

Let \(Y_t\) count observable loans still at risk at the start of period \(t\). If \(d_{kt}\) loans terminate for cause \(k\), the hazard is \(d_{kt}/Y_t\). Event-free survival is \(S(t)=\prod_{u\le t}(1-\sum_k h_k(u))\). The default cumulative incidence is \(F_D(t)=\sum_{u\le t}S(u-1)h_D(u)\). Censoring removes future exposure from the denominator. Prepayment and payoff remove exposure and contribute to competing event incidence.

Start with 100 loans. In month one, four default and six prepay. In month two, nine of the 90 survivors default. Default incidence is \(0.04+0.90(0.10)=13\%\). If prepayment were treated as censoring at month end, the corresponding cause-specific KM complement would be \(1-0.96(0.90)=13.6\%\).

**SQL exercise.** Group the panel by performance month and count `default_event`, `prepayment`, and `status = 'paid'`. Explain why this calendar summary has a different denominator from a landmark curve by months since scoring. Verify that summing the observed curve’s event-free survival and three cumulative incidences gives one.

## 5. Reconcile PD, LGD, EAD and ECL

A loan could default on $9,000 of opening principal, charge off that $9,000, and recover $3,000 within six months. Net loss is $6,000 and LGD is 66.67%. At scoring time, assume PD of 4%, conditional LGD of 60% and conditional EAD of $8,000. The model ECL is $192. Two loans with the same scoring balance can have different EAD because their repayment terms and default timing differ.

**SQL exercise.** Join each default to its dated recoveries and calculate matured losses in cents.

```sql
select p.loan_id, p.beginning_principal_cents ead,
       p.chargeoff_cents - coalesce(sum(r.recovery_cents), 0) realized_loss
from research.loan_performance p cross join research.snapshot_coverage c
left join fact_recovery r on r.loan_id = p.loan_id
  and r.recovery_date > p.performance_date
  and r.recovery_date <= p.performance_date + interval '6 months'
where p.default_event
  and p.performance_date + interval '6 months' < c.panel_end_exclusive
group by p.loan_id, p.beginning_principal_cents, p.chargeoff_cents;
```

**Python exercise.** Pick one `cutoff` in the behavioral score file. Multiply the three components, round to integer cents per loan and reconcile to the overall expected loss in `portfolio.csv`. Compare overall and by product. Explain how a 10% relative PD change affects aggregate ECL if none of the probabilities reach one, and why changing all of the inputs together can have a different impact.

## 6. Backtest and defend the result

A calibrated forecast of 5% should realize about five defaults per 100 comparable matured exposures. In a reliability diagram, compare mean PD and observed outcome within forecast bins. Brier score averages \((y-p)^2\), log loss penalizes confidently incorrect probabilities and AUC compares ranking. A low Brier score alone can result from a rare outcome. Compare against the empirical event-rate benchmark, check relative prevalence and assess exposure-weighted loss accuracy separately.

Draw the training, tuning, calibration and test calendar. Mark the end of each forward label window and the extra recovery period. Explain why an early default in an otherwise immature cohort is excluded from the primary benchmark along with its contemporaneous unresolved negatives. Compare the date-level and borrower-seen segments. Use the borrower bootstrap interval when explaining conditional precision. Explain why a single simulation with economic drift does not establish external validity.

**Practical assessment.** Reproduce the development experiment. Explain the selected PD model, one scorecard bin, the difference between default hazard and incidence, and one difference between predicted and observed losses. Ask what would change with shorter default horizons or lagged real servicing reports. Reserve the out-of-time data for the frozen comparison.

[Reproduction and results](../../reports/milestone_2_validation.md) · [Methodology and output contracts](../credit_risk_methodology.md)
