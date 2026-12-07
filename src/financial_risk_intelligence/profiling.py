"""Reproducible descriptive tables and figures for locally loaded datasets."""

import json
from pathlib import Path

from .research import corporate_asof, economic_asof

QUERIES = {
    "portfolio": """
        select product, count(*) loans, sum(original_principal_cents)/100.0 principal_usd,
               avg(annual_rate_decimal) mean_apr
        from dim_loan group by product order by product
    """,
    "payments": """
        select performance_date, sum(ending_principal_cents)/100.0 balance_usd,
               sum(actual_payment_cents)/100.0 payment_usd,
               count(*) filter (where days_past_due > 0) past_due,
               count(*) filter (where default_event) default_count
        from fact_loan_performance group by performance_date order by performance_date
    """,
    "recoveries": """
        select l.product, count(*) default_count, sum(t.exposure_at_default_cents)/100.0 exposure_usd,
               sum(t.recovery_cents)/100.0 observed_recovery_usd,
               (sum(t.exposure_at_default_cents)-sum(t.recovery_cents))/100.0 observed_net_chargeoff_usd
        from simulation.credit_truth t join dim_loan l using (loan_id)
        where exposure_at_default_cents > 0 group by l.product order by l.product
    """,
    "transactions": """
        select scenario, count(*) transactions, median(amount_cents)/100.0 median_usd
        from fact_financial_transaction join simulation.transaction_truth using(transaction_id)
        group by scenario order by scenario
    """,
    "economic": """
        select o.provider, o.series_id, frequency, units, min(observation_date) first_period,
               max(observation_date) last_period, count(*) observation_count, count(*) filter (where is_missing) missing,
               count(available_on) with_availability
        from fact_economic_observation o join dim_economic_series using (provider, series_id)
        group by all order by o.provider, o.series_id
    """,
    "market": """
        select dataset, series_id, return_type, min(period_end) first_period, max(period_end) last_period,
               count(return_decimal) nonmissing, avg(return_decimal) mean_monthly,
               stddev_samp(return_decimal) sd_monthly
        from fact_factor_return join dim_market_series using (dataset, series_id)
        group by all order by dataset, series_id
    """,
    "corporate": """
        select cik, company, metric, concept, period_kind, count(*) facts,
               min(period_end) first_period, max(period_end) last_period, count(*) filter (where amended) amendments
        from fact_corporate_financial_statement join dim_company using (cik)
        group by all order by cik, metric, concept, period_kind
    """,
}

COUNTS = {
    "borrowers": "select count(*) from dim_borrower",
    "loans": "select count(*) from dim_loan",
    "performance_rows": "select count(*) from fact_loan_performance",
    "transactions": "select count(*) from fact_financial_transaction",
    "defaults": "select count(*) from fact_loan_performance where default_event",
    "delinquent_months": "select count(*) from fact_loan_performance where days_past_due > 0",
    "ever_delinquent_loans": "select count(distinct loan_id) from fact_loan_performance where days_past_due > 0",
    "recoveries": "select count(*) from fact_recovery",
    "anomalies": "select count(*) from simulation.transaction_truth where scenario <> 'ordinary'",
    "economic_series": "select count(*) from dim_economic_series",
    "market_series": "select count(*) from dim_market_series",
    "companies": "select count(*) from dim_company",
    "corporate_facts": "select count(*) from fact_corporate_financial_statement",
    "warehouse_objects": "select count(*) from information_schema.tables where table_schema in ('main','simulation','research')",
    "warehouse_tables": "select count(*) from information_schema.tables where table_type='BASE TABLE' and table_schema='main'",
}


def profile(db, out: Path, cutoff):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    out.mkdir(exist_ok=True, parents=True)
    objects = {
        name
        for (name,) in db.execute(
            "select table_name from information_schema.tables"
        ).fetchall()
    }
    synthetic = "dim_loan" in objects
    results = {}
    for name, sql in QUERIES.items():
        if synthetic or name in {"economic", "market", "corporate"}:
            results[name] = db.execute(sql).df()
            results[name].to_csv(out / f"{name}.csv", index=False)
    known_economic = economic_asof(db, cutoff)
    known_corporate = corporate_asof(db, cutoff)
    counts = {
        name: db.execute(sql).fetchone()[0]
        for name, sql in COUNTS.items()
        if synthetic
        or name
        in {
            "economic_series",
            "market_series",
            "companies",
            "corporate_facts",
            "warehouse_objects",
            "warehouse_tables",
        }
    }
    if synthetic:
        counts["default_rate_per_originated_loan"] = (
            counts["defaults"] / counts["loans"]
        )
    counts.update(
        cutoff=str(cutoff),
        economic_rows_known=len(known_economic),
        corporate_facts_known=len(known_corporate),
    )
    (out / "summary.json").write_text(json.dumps(counts, indent=2) + "\n")
    charts = [
        ("portfolio", "product", ["loans"], "Loan count by product"),
        (
            "payments",
            "performance_date",
            ["balance_usd", "payment_usd"],
            "Outstanding balance and payments (USD)",
        ),
        (
            "payments",
            "performance_date",
            ["past_due", "default_count"],
            "Monthly past-due and default observations",
        ),
        (
            "recoveries",
            "product",
            ["observed_recovery_usd", "observed_net_chargeoff_usd"],
            "Recoveries and net charge-offs (USD)",
        ),
        (
            "transactions",
            "scenario",
            ["transactions"],
            "Transactions by simulation scenario",
        ),
        ("market", "series_id", ["sd_monthly"], "Monthly return volatility (decimal)"),
    ]
    for i, (name, x, y, title) in enumerate(charts):
        frame = results.get(name)
        if frame is None or frame.empty:
            continue
        ax = frame.plot(
            x=x,
            y=y,
            kind="line" if name == "payments" else "bar",
            title=title,
            figsize=(10, 4),
            logy=name == "transactions",
        )
        ax.set_xlabel("")
        ax.figure.tight_layout()
        ax.figure.savefig(out / f"{i + 1}-{name}.png", dpi=130)
        plt.close(ax.figure)
    return counts
