"""Start-of-day availability and forward outcome windows."""

import pandas as pd


def economic_asof(db, cutoff):
    return (
        db.execute(
            """
        select * from research.economic_known
        where available_on <= ?::date and vintage_end >= ?::date - interval '1 day'
        qualify row_number() over (
            partition by provider, series_id, observation_date order by vintage_start desc
        ) = 1
        order by series_id, observation_date
    """,
            [cutoff, cutoff],
        )
        .to_arrow_table()
        .to_pandas()
    )


def corporate_asof(db, cutoff):
    return (
        db.execute(
            """
        select * from research.corporate_known where available_on <= ?::date
        qualify rank() over (
            partition by cik, taxonomy, concept, unit, period_start, period_end, period_kind
            order by filed desc
        ) = 1
        order by cik, concept, period_end, accession
    """,
            [cutoff],
        )
        .to_arrow_table()
        .to_pandas()
    )


def asof_join(events, observations, *, entity, cutoff, available):
    """Join on explicit availability. Reject ambiguous entity/availability rows."""
    eligible = observations.dropna(subset=[available])
    if eligible.duplicated([entity, available]).any():
        raise ValueError(
            "ambiguous right-side availability: resolve revision or concept first"
        )
    return pd.merge_asof(
        events.sort_values(cutoff),
        eligible.sort_values(available),
        left_on=cutoff,
        right_on=available,
        by=entity,
        direction="backward",
    )


def lagged_economic_features(db, cutoff, lags=1):
    """Lag by observed native-frequency records, preserving explicit missing rows."""
    if lags < 1:
        raise ValueError("lags must be positive")
    observations = economic_asof(db, cutoff)
    observations["lagged_value"] = observations.groupby(["provider", "series_id"])[
        "value"
    ].shift(lags)
    return observations


def default_labels(db, cutoff, months, observed_through):
    """Label open loans at cutoff with outcomes in (cutoff, cutoff + months]."""
    if not isinstance(months, int) or months < 1:
        raise ValueError("prediction horizon must be a positive number of months")
    return (
        db.execute(
            """
        with bounds as (
            select ?::date cutoff, least(?::date, panel_end_exclusive - 1) observed_through,
                   (?::date + ? * interval '1 month')::date horizon_end
            from research.snapshot_coverage
        ), last_known as (
            select p.* from research.loan_performance p cross join bounds
            where performance_date <= cutoff
            qualify row_number() over (partition by loan_id order by performance_date desc) = 1
        ), eligible as (
            select l.loan_id from research.loans l cross join bounds
            left join last_known p using (loan_id)
            where origination_date <= cutoff and cutoff <= observed_through
                and maturity_date > cutoff and not coalesce(p.closed, false)
        ), outcomes as (
            select p.loan_id, bool_or(p.default_event) as defaulted, bool_or(p.closed) as terminal
            from research.loan_performance p cross join bounds
            where p.performance_date > cutoff and p.performance_date <= least(observed_through, horizon_end)
            group by p.loan_id
        )
        select eligible.loan_id, cutoff, horizon_end,
            case when defaulted then true when terminal or observed_through >= horizon_end
                 then false else null end as default_within_horizon
        from eligible cross join bounds left join outcomes using (loan_id)
        order by eligible.loan_id
    """,
            [cutoff, observed_through, cutoff, months],
        )
        .to_arrow_table()
        .to_pandas()
    )


def chronological_split(
    rows, feature_date, horizon_end, train_end, validation_end, test_end
):
    """Use disjoint chronological windows and purge labels crossing a split boundary."""
    if not train_end < validation_end < test_end:
        raise ValueError("split boundaries must be strictly ordered")
    if (rows[horizon_end] < rows[feature_date]).any():
        raise ValueError("label horizon precedes feature availability")
    times, maturity = rows[feature_date], rows[horizon_end]
    return {
        "train": rows[(times < train_end) & (maturity < train_end)],
        "validation": rows[
            (times >= train_end)
            & (times < validation_end)
            & (maturity < validation_end)
        ],
        "test": rows[
            (times >= validation_end) & (times < test_end) & (maturity < test_end)
        ],
    }


def loan_features_asof(db, cutoff):
    """End-of-day synthetic features for loans still open at a scoring cutoff."""
    return (
        db.execute(
            """
        with latest as (
            select loan_id, ending_principal_cents, days_past_due, closed, performance_date
            from research.loan_performance where performance_date <= ?::date
            qualify row_number() over (partition by loan_id order by performance_date desc) = 1
        )
        select l.loan_id, l.borrower_id, l.product, l.origination_date, l.maturity_date,
               l.original_principal_cents, l.annual_rate_decimal, l.term_months,
               l.loan_to_value, b.annual_income_cents, b.credit_score, b.debt_to_income,
               b.credit_utilization, p.performance_date as last_observed_date,
               coalesce(p.ending_principal_cents, l.original_principal_cents) as balance_cents,
               coalesce(p.days_past_due, 0) as days_past_due
        from research.loans l join research.borrowers b using (borrower_id)
        cross join research.snapshot_coverage c left join latest p using (loan_id)
        where l.origination_date <= ?::date and l.maturity_date > ?::date
          and ?::date < c.panel_end_exclusive and not coalesce(p.closed, false)
        order by l.loan_id
        """,
            [cutoff] * 4,
        )
        .to_arrow_table()
        .to_pandas()
    )


def corporate_ratios_asof(db, cutoff):
    """Compute same-filing USD ratios for explicit annual or quarter flow periods.

    Each numerator and denominator must have an exact reporting-period match for flows
    or a matching balance-sheet date for stocks. Accession remains part of the output.
    """
    return (
        db.execute(
            """
        with facts as (
            select * from research.corporate_known
            where available_on <= ?::date and unit = 'USD' and taxonomy = 'us-gaap'
        ), periods as (
            select distinct cik, accession, filed, available_on, period_start, period_end, period_kind
            from facts where period_kind in ('quarter', 'annual')
        ), inputs as (
            select p.*,
                coalesce(
                    max(value) filter (concept = 'RevenueFromContractWithCustomerExcludingAssessedTax'),
                    max(value) filter (concept = 'SalesRevenueNet'),
                    max(value) filter (concept = 'Revenues')) as revenue,
                max(value) filter (concept = 'NetIncomeLoss') as earnings,
                max(value) filter (concept = 'OperatingIncomeLoss') as operating_income,
                max(value) filter (concept = 'Assets') as assets,
                max(value) filter (concept = 'StockholdersEquity') as equity,
                max(value) filter (concept = 'AssetsCurrent') as current_assets,
                max(value) filter (concept = 'LiabilitiesCurrent') as current_liabilities,
                max(value) filter (concept = 'LongTermDebtCurrent') as current_long_term_debt,
                max(value) filter (concept = 'LongTermDebtNoncurrent') as noncurrent_long_term_debt,
                max(value) filter (concept = 'ShortTermBorrowings') as short_term_borrowings,
                max(value) filter (concept = 'InterestExpense') as interest_expense,
                max(value) filter (concept = 'NetCashProvidedByUsedInOperatingActivities') as operating_cash_flow,
                max(value) filter (concept = 'PaymentsToAcquirePropertyPlantAndEquipment') as capital_expenditures
            from periods p join facts f
              on p.cik = f.cik and p.accession = f.accession and p.period_end = f.period_end
              and (f.period_kind = 'instant'
                   or (f.period_start = p.period_start and f.period_kind = p.period_kind))
            group by all
        )
        select cik, accession, filed, available_on, period_start, period_end, period_kind,
            (current_long_term_debt + noncurrent_long_term_debt + short_term_borrowings)
                / case when equity > 0 then equity end as debt_to_equity,
            current_assets / nullif(current_liabilities, 0) as current_ratio,
            earnings / nullif(assets, 0) as return_on_ending_assets,
            earnings / case when equity > 0 then equity end as return_on_ending_equity,
            operating_income / nullif(revenue, 0) as operating_margin,
            earnings / nullif(revenue, 0) as net_profit_margin,
            operating_income / case when interest_expense > 0 then interest_expense end as interest_coverage,
            operating_cash_flow - capital_expenditures as free_cash_flow_usd
        from inputs
        order by cik, period_end, period_start, filed, accession
        """,
            [cutoff],
        )
        .to_arrow_table()
        .to_pandas()
    )
