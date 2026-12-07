"""Point-in-time loan landmarks and separately joined observable outcomes."""

from dataclasses import dataclass

import pandas as pd

from ..research import chronological_split


@dataclass(frozen=True)
class Feature:
    source: str
    definition: str
    unit: str
    availability: str
    cohorts: tuple[str, ...]
    missing: str


def static(source, definition, unit, missing="Training median if missing"):
    return Feature(
        source, definition, unit, "Origination", ("origination", "behavioral"), missing
    )


def history(definition, unit):
    return Feature(
        "research.loan_performance",
        definition,
        unit,
        "Through scoring day, inclusive",
        ("behavioral",),
        "Training median if missing",
    )


B = "research.borrowers"
L = "research.loans"
FEATURES = {
    "product": static(
        L, "Contractual loan product", "category", "Unknown one-hot level"
    ),
    "credit_score": static(B, "Recorded synthetic borrower score", "integer points"),
    "annual_income_cents": static(B, "Recorded annual gross income", "USD cents"),
    "debt_to_income": static(
        B, "Existing monthly obligations / gross monthly income", "ratio"
    ),
    "employment_months": static(B, "Recorded employment duration", "integer months"),
    "historical_delinquencies": static(
        B, "Recorded prior delinquencies", "integer count"
    ),
    "credit_utilization": static(B, "Recorded borrower utilization", "ratio"),
    "original_principal_cents": static(L, "Contractual initial principal", "USD cents"),
    "annual_rate_decimal": static(L, "Nominal APR", "decimal"),
    "term_months": static(L, "Original repayment term", "integer months"),
    "scheduled_payment_cents": static(L, "Fixed contractual installment", "USD cents"),
    "loan_to_value": static(
        L,
        "Principal / collateral value",
        "ratio",
        "Structural missingness, median plus missing indicator",
    ),
    "payment_to_income": static(
        f"{B}, {L}", "Annualized installment / income", "ratio"
    ),
    "principal_to_income": static(
        f"{B}, {L}", "Initial principal / annual income", "ratio"
    ),
    "balance_cents": history("Closing principal at scoring", "USD cents"),
    "days_past_due": history(
        "Current DPD, equivalent to 30 times consecutive misses while open",
        "integer days",
    ),
    "age": history("Months from origination", "integer months"),
    "remaining_term": history("Months to contractual maturity", "integer months"),
    "max_dpd": history("Maximum observed DPD to date", "integer days"),
    "miss_frequency": history(
        "Share of observed installments with positive DPD", "ratio"
    ),
    "payment_ratio_3m": history(
        "Trailing three payments divided by scheduled principal plus interest", "ratio"
    ),
    "balance_change_3m": history(
        "Delta from balance three installments earlier or origination", "USD cents"
    ),
}


def feature_names(cohort):
    if cohort not in {"origination", "behavioral"}:
        raise ValueError("unknown credit cohort")
    return [name for name, spec in FEATURES.items() if cohort in spec.cohorts]


STATIC = """
select l.loan_id, l.borrower_id, l.currency, l.origination_date, l.maturity_date,
       l.product, l.original_principal_cents, l.annual_rate_decimal, l.term_months,
       l.scheduled_payment_cents, l.loan_to_value, b.annual_income_cents, b.credit_score,
       b.debt_to_income, b.credit_utilization, b.employment_months, b.historical_delinquencies,
       12.0 * l.scheduled_payment_cents / nullif(b.annual_income_cents, 0) payment_to_income,
       l.original_principal_cents / nullif(b.annual_income_cents, 0) principal_to_income
from research.loans l join research.borrowers b using (borrower_id)
where b.account_open_date <= l.origination_date
"""

BEHAVIOR = """
select loan_id, performance_date cutoff, closed,
       ending_principal_cents balance_cents, days_past_due,
       max(days_past_due) over lifetime max_dpd,
       avg((days_past_due > 0)::double) over lifetime miss_frequency,
       sum(actual_payment_cents) over recent_history /
          nullif(sum(scheduled_principal_cents + scheduled_interest_cents) over recent_history, 0)
          payment_ratio_3m,
       lag(ending_principal_cents, 3) over lifetime prior_balance
from research.loan_performance
where performance_date <= ?::date
window lifetime as (partition by loan_id order by performance_date rows unbounded preceding),
       recent_history as (partition by loan_id order by performance_date rows between 2 preceding and current row)
"""


def landmarks(db, cohort, through, stride=3):
    feature_names(cohort)
    if stride < 1:
        raise ValueError("behavioral stride must be positive")
    if cohort == "origination":
        sql = f"""
        select *, origination_date cutoff, original_principal_cents balance_cents,
               term_months remaining_term
        from ({STATIC}) where origination_date <= ?::date
        order by cutoff, loan_id
        """
        return db.execute(sql, [through]).df()
    return db.execute(
        f"""
        with history as ({BEHAVIOR}), terms as ({STATIC})
        select terms.*, cutoff, balance_cents, days_past_due, max_dpd, miss_frequency,
            payment_ratio_3m, balance_cents - coalesce(prior_balance, original_principal_cents)
                balance_change_3m,
            date_diff('month', origination_date, cutoff) age,
            date_diff('month', cutoff, maturity_date) remaining_term
        from history join terms using (loan_id)
        where not closed and cutoff < maturity_date and cutoff > origination_date
          and date_diff('month', date '2015-01-01', cutoff) % ? = 0
        order by cutoff, loan_id
        """,
        [through, stride],
    ).df()


def terminal_outcomes(db):
    return db.execute("""
        with defaults as (
            select loan_id, performance_date, beginning_principal_cents ead_cents, chargeoff_cents
            from research.loan_performance where default_event
        ), recovery as (
            select d.loan_id, coalesce(sum(r.recovery_cents), 0)::bigint recovery_cents
            from defaults d cross join research.snapshot_coverage c left join fact_recovery r
              on d.loan_id = r.loan_id and r.recovery_date > d.performance_date
              and r.recovery_date <= d.performance_date + interval '6 months'
              and r.recovery_date < c.panel_end_exclusive
            group by d.loan_id
        )
        select p.loan_id, p.performance_date event_date, p.status as "event",
               d.ead_cents, d.chargeoff_cents, r.recovery_cents
        from research.loan_performance p left join defaults d using (loan_id, performance_date)
        left join recovery r using (loan_id)
        where p.closed
        order by p.loan_id
    """).df()


def label(rows, terminals, months, panel_end):
    if not isinstance(months, int) or months < 1:
        raise ValueError("horizon must be a positive integer")
    rows = rows.merge(terminals, on="loan_id", how="left", validate="many_to_one")
    rows["horizon_end"] = rows.cutoff + pd.DateOffset(months=months)
    within = (
        rows.event_date.gt(rows.cutoff)
        & rows.event_date.le(rows.horizon_end)
        & rows.event_date.lt(panel_end)
    )
    rows["event"] = rows.event.where(within)
    observed_end = rows.event_date.where(
        within, rows.horizon_end.clip(upper=panel_end - pd.Timedelta(days=1))
    )
    rows["observed_months"] = (
        (observed_end.dt.year - rows.cutoff.dt.year) * 12
        + observed_end.dt.month
        - rows.cutoff.dt.month
    )
    rows["mature"] = rows.horizon_end.lt(panel_end)
    rows["censored"] = ~rows.mature & ~within
    rows["default"] = rows.event.eq("defaulted").astype("Int8").mask(rows.censored)
    rows["recovery_end"] = rows.event_date + pd.DateOffset(months=6)
    defaults = rows.event.eq("defaulted")
    complete = defaults & rows.recovery_end.lt(panel_end)
    invalid = defaults & (
        rows.ead_cents.le(0)
        | rows.chargeoff_cents.ne(rows.ead_cents)
        | rows.recovery_cents.lt(0)
        | rows.recovery_cents.gt(rows.ead_cents)
        | rows[["ead_cents", "chargeoff_cents", "recovery_cents"]].isna().any(axis=1)
    )
    if invalid.any():
        raise ValueError("invalid default accounting")
    rows["loss_cents"] = (rows.chargeoff_cents - rows.recovery_cents).where(complete)
    rows["lgd"] = rows.loss_cents / rows.ead_cents.where(complete)
    rows["ead_cents"] = rows.ead_cents.where(defaults)
    rows["loss_mature"] = (rows.horizon_end + pd.DateOffset(months=6)).lt(panel_end)
    return rows


def partition(rows, boundaries):
    train_end, validation_end, test_end = boundaries
    splits = chronological_split(
        rows[rows.mature], "cutoff", "horizon_end", train_end, validation_end, test_end
    )
    return splits


def describe(rows):
    return {
        "first": str(rows.cutoff.min()),
        "last": str(rows.cutoff.max()),
        "observations": len(rows),
        "loans": rows.loan_id.nunique(),
        "borrowers": rows.borrower_id.nunique(),
        "defaults": int(rows.default.sum()),
        "prepaid": int(rows.event.eq("prepaid").sum()),
        "paid": int(rows.event.eq("paid").sum()),
        "censored": int(rows.censored.sum()),
        "default_rate_resolved": float(rows.default.mean())
        if rows.default.notna().any()
        else None,
        "products": {str(k): int(v) for k, v in rows["product"].value_counts().items()},
    }
