# Synthetic generation methodology

The default seed is 127. NumPy spawns each batch from the configured seed and the deterministic batch index. Each batch owns a non-overlapping borrower range, associated loan IDs and transaction ID range. Equal code, locked dependencies and generation config reproduce Parquet contents, including partition checksums. Timestamps in manifests describe execution and vary across runs. Changing the batch size changes random streams. All data uses fictional identifiers and aggregate US regions.

Borrowers have lognormal incomes, recorded employment duration, clipped credit scores, beta-distributed utilization and DTI, and Poisson-distributed historical delinquencies linked to utilization. Their recorded attributes are static from account opening. The five products differ in principal scale, term, base APR, secured status and recovery distributions. The loan panel begins one month after origination and stops at zero principal, contractual maturity, or the snapshot boundary. Events at the boundary are outside the snapshot.

## Default and recovery

Borrower risk combines inverse credit score, DTI, utilization, prior delinquency and APR. A loan-specific distress term follows a persistent AR(1) process with coefficient 0.8 and Gaussian innovations of standard deviation 0.4. The monthly missed-payment probability is logistic in an intercept, borrower/loan risk, distress, a sinusoidal common cycle and prior DPD. A miss increases DPD by 30 and payment resets it. Default follows a missed installment at 90 DPD, a 15% conditional event at 60 DPD, or a missed final maturity payment. At default, exposure equals outstanding principal at the start of that period.

Current borrowers without a missed scheduled payment or prior arrears can prepay from a separate risk-linked logistic draw. A prepayment pays full principal and interest and closes the loan. Charge-off removes remaining principal on default. Recovery is a beta-drawn proportion of exposure with a one-to-six-month lag. Secured products draw from Beta(4,3) and other products from Beta(1.5,6). Recoveries beyond the snapshot boundary are censored. The simulation truth retains distress and miss probability separately from the feature projection.

## Transactions

Accounts start with a $5,000 balance, then accumulate signed debits and credits in timestamp and transaction-ID order. Categories, channels, timestamps and amounts come from stochastic draws. Approximately 1% within each partition receive scenario labels across oversized amounts, bursts, duplicates, rare categories, balance movements and synchronized clusters. Cases modify ordinary event fields. Scenario labels live in the simulation schema. Their counts measure injected synthetic behavior, with no claim about actual fraud or anomaly-detector accuracy.
