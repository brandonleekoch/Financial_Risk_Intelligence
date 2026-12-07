# Hands-on learning

1. Run the offline small workflow in the [setup guide](../local_setup.md). Open `artifacts/small/summary.json` and the portfolio, payments, recovery and transaction figures.
2. Use a read-only DuckDB connection from `uv run --offline --locked python`:

   ```python
   import duckdb

   with duckdb.connect("data/warehouse.duckdb", read_only=True) as db:
       print(db.sql("select product, count(*) from dim_loan group by product").df())
       print(
           db.sql("""
           select max(abs(beginning_principal_cents - ending_principal_cents
                          - principal_paid_cents - chargeoff_cents)) as largest_break
           from fact_loan_performance
       """).fetchone()
       )
   ```

3. Read the [simulation methodology](../synthetic_generation_methodology.md). Trace one loan's balances from origination to the last observed performance record, then look for a recovery in the cash-flow fact.
4. Construct a historical cohort and inspect eligibility and censoring in Python.

   ```python
   from datetime import date

   import duckdb

   from financial_risk_intelligence.research import default_labels, loan_features_asof

   with duckdb.connect("data/warehouse.duckdb", read_only=True) as db:
       cutoff = date(2017, 1, 1)
       print(loan_features_asof(db, cutoff).head())
       print(default_labels(db, cutoff, 12, date(2017, 12, 31)).head())
   ```

5. Run `uv run --offline --locked pytest tests/test_public.py -q` and read the fixture vintages. Check which release became visible at each date. Review the [public source registry](../data_sources.md) before enabling downloads.

6. Run `uv run --offline --locked pytest tests/test_freddie.py -q` and trace when the fixture loan first shows distress. Compare its REO disposition with the voluntary payoff-or-maturity and censored rows. See the [mortgage methodology](../freddie_mac_integration.md) for limitations on historical application.
