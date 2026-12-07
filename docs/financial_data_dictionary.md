# Financial data dictionary

The catalog uses UTC timestamps for retrieval, synthetic transaction time, and load time. Business dates retain the date supplied by the provider or simulation. Money in synthetic records is signed or unsigned `BIGINT` cents as indicated below. USD company facts use `DECIMAL(38,0)`. Ratios and rates use decimal fractions except where the provider uses retained native units.

| Relation | Grain and key | Fields and meaning |
| --- | --- | --- |
| `dim_borrower` | One row per borrower, `borrower_id` | Account opening, annual income, monthly existing obligations, employment months, score, DTI, utilization, delinquencies, broad region and USD |
| `dim_loan` / `fact_loan_origination` | One row per loan, `loan_id`; many loans may reference a borrower | Product, origination, contractual maturity, principal, APR, term, payment, nullable LTV and collateral |
| `dim_loan_product` | One distinct product | Personal, auto, mortgage, business and revolving |
| `dim_date` | One calendar day | Synthetic horizon from January 2015 to latest contractual maturity |
| `fact_loan_performance` | Loan and monthly performance date | Opening and closing principal, scheduled principal and interest, actual payment split, DPD, status, default, prepayment, charge-off and closure |
| `fact_loan_payment`, `fact_credit_event` | Subsets of loan and monthly date | Positive cash payments or delinquency and closure events respectively |
| `fact_recovery` | Loan and recovery date | Post-charge-off cash recovered in cents |
| `fact_financial_transaction` | Transaction ID, many events per borrower | Timestamp, positive amount, direction, category, merchant category, channel, region, signed resulting balance and USD |
| `simulation.credit_truth` | Loan and event date | Latent distress, missed-payment probability, exposure at default, optional recovery date and observed recovery |
| `simulation.transaction_truth` | Transaction ID | Ordinary or one injected scenario |
| `dim_economic_series` | Provider and series code | Native title, short frequency, units, seasonal adjustment, source coverage endpoints and link |
| `fact_economic_observation` | Provider, series code, observation date and vintage start | Inclusive vintage end, next-day availability where verified, native value, missing flag, retrieval and classification |
| `dim_market_series` | Dataset and series code | Return type, original percent unit, USD reference basis, monthly frequency, provider URL |
| `fact_factor_return` / `fact_market_observation` | Dataset, series and month-end date | Monthly decimal return, missing flag, unknown publication date, retrieval and classification. FRED-sourced yields and spreads live in the economic facts and retain native units. |
| `dim_company` | Ten-character CIK | Issuer name from Companyfacts |
| `fact_corporate_financial_statement` | CIK, accession, taxonomy, concept, unit and reporting start/end | USD value, metric family, filing and availability dates, form, source fiscal year/period and frame, period kind, amendment flag, retrieval and classification |
| `data_source_registry` | Provider | Source terms, lineage, data description and intended use |
| `dataset_manifest`, `ingestion_run` | Snapshot fingerprint | File manifest, source classification and successful first load timestamp |
| `data_quality_result` | Snapshot and check name | Failure count for each completed synthetic quality gate |

Instant SEC facts set reporting start equal to reporting end and retain the explicit instant type. Fiscal year and fiscal period are the source filing fields. A comparative observation can cover a different fiscal period than the filing frame. Use actual start, end, duration and original concept alongside those fields. Different original revenue or interest concepts remain separate even when grouped into a common coverage metric.

| Follow-up relation | Grain | Meaning |
| --- | --- | --- |
| `dim_company_ticker` | CIK, ticker, retrieval time | Current SEC ticker mapping with availability limited to the retrieved snapshot. |
| `fact_instrument_monthly` | Provider, symbol, observed trading date | USD OHLC, adjusted close, dividends and volume, with decimal adjusted-price change for adjacent months. Historical availability unknown. |
| `mortgage.origination_raw` | Release and loan | Exact layout fields with original missing sentinels. |
| `mortgage.performance_raw` | Release, loan and reporting month | Retrospective status, UPB, delinquency, termination, recovery and loss fields. |
| `mortgage.origination` and `mortgage.performance_features` | Release and loan or loan-month | Typed real mortgage descriptors. Availability is unknown. |
| `mortgage.lifecycle` | Release, loan and reporting month | Distress, termination, censoring, REO, exposure proxy, recoveries and signed loss. Outcome-only. |
