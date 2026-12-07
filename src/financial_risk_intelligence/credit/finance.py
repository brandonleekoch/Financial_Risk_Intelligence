"""Competing risks, migration, exposure and portfolio accounting."""

import numpy as np
import pandas as pd

EVENTS = ("defaulted", "prepaid", "paid")
STATES = ("current", "30_dpd", "60_dpd", "severe_dpd", *EVENTS)


def risk_sets(rows, horizon):
    """Grouped person-period counts with censoring after the last observed month."""
    months = np.arange(1, horizon + 1)
    duration = rows.observed_months.to_numpy()
    at_risk = np.array([(duration >= month).sum() for month in months])
    result = pd.DataFrame({"month": months, "at_risk": at_risk})
    for event in EVENTS:
        result[event] = (
            rows.loc[rows.event.eq(event), "observed_months"]
            .value_counts()
            .reindex(months, fill_value=0)
            .to_numpy()
        )
    result["censored"] = (
        rows.loc[rows.censored, "observed_months"]
        .value_counts()
        .reindex(months, fill_value=0)
        .to_numpy()
    )
    return result


def incidence(counts, prior=None, strength=25):
    """Aalen–Johansen and cause-specific KM. Optional pooled hazard shrinkage."""
    denom = counts.at_risk.to_numpy()
    observed = counts[list(EVENTS)].to_numpy(float)
    if (
        (observed.sum(axis=1) > denom).any()
        or (observed < 0).any()
        or (denom < 0).any()
    ):
        raise ValueError("invalid competing event risk sets")
    if prior is not None:
        observed += strength * prior
        denom = denom + strength
    hazards = np.divide(
        observed, denom[:, None], out=np.zeros_like(observed), where=denom[:, None] > 0
    )
    survival = np.cumprod(1 - hazards.sum(axis=1))
    marginal = np.r_[1, survival[:-1]][:, None] * hazards
    result = counts.copy()
    result["event_free_survival"] = survival
    result["default_km_competitors_censored"] = np.cumprod(1 - hazards[:, 0])
    for i, event in enumerate(EVENTS):
        result[f"hazard_{event}"] = hazards[:, i]
        result[f"marginal_{event}"] = marginal[:, i]
        result[f"cif_{event}"] = np.cumsum(marginal[:, i])
    return result


def hazard_model(train, horizon):
    """Pooled and product-stratified discrete-time multinomial hazard estimates."""
    all_curve = incidence(risk_sets(train, horizon))
    prior = all_curve[[f"hazard_{event}" for event in EVENTS]].to_numpy()
    curves = {"all": all_curve}
    for product, group in train.groupby("product", observed=True):
        curves[product] = incidence(risk_sets(group, horizon), prior)
    return curves


def hazard_backtest(test, curves, horizon):
    """IPCW default-incidence Brier with KM estimated from test censoring times."""
    counts = risk_sets(test, horizon)
    events = counts[list(EVENTS)].sum(axis=1).to_numpy()
    available = counts.at_risk.to_numpy() - events
    failures = counts.censored.to_numpy()
    g_after = np.cumprod(
        1
        - np.divide(
            failures,
            available,
            out=np.zeros(horizon),
            where=available > 0,
        )
    )
    initially_observable = counts.at_risk.iloc[0] / len(test) if len(test) else 0
    g_before = initially_observable * np.r_[1, g_after[:-1]]
    observed_curve = incidence(counts).cif_defaulted
    duration = test.observed_months.to_numpy(int)
    defaulted = test.event.eq("defaulted").to_numpy()
    terminal = test.event.notna().to_numpy()
    result = []
    for month in range(1, horizon + 1):
        p = (
            test["product"]
            .map({k: v.cif_defaulted.iloc[month - 1] for k, v in curves.items()})
            .fillna(curves["all"].cif_defaulted.iloc[month - 1])
            .to_numpy()
        )
        event = terminal & (duration <= month)
        known = ~event & (duration >= month)
        weight = np.zeros(len(test))
        weight[event] = 1 / np.maximum(g_before[duration[event] - 1], 1e-12)
        if g_before[month - 1] > 0:
            weight[known] = 1 / g_before[month - 1]
        outcome = defaulted & event
        result.append(
            {
                "month": month,
                "n": len(test),
                "ipcw_brier": (
                    float(np.mean(weight * (outcome - p) ** 2))
                    if len(test) and g_before[month - 1] > 0
                    else None
                ),
                "mean_predicted_cif": float(p.mean()) if len(test) else None,
                "observed_cif": observed_curve.iloc[month - 1],
                "censor_survival_before": g_before[month - 1],
            }
        )
    return pd.DataFrame(result)


def amortized_openings(rows, horizon):
    """Opening balances conditional on scheduled paydown through preceding month."""
    balance = rows.balance_cents.to_numpy(dtype=np.int64).copy()
    rate = rows.annual_rate_decimal.to_numpy() / 12
    payment = rows.scheduled_payment_cents.to_numpy(dtype=np.int64)
    term = rows.remaining_term.to_numpy()
    if (
        (balance < 0).any()
        or (term <= 0).any()
        or (payment < 0).any()
        or (rate < 0).any()
    ):
        raise ValueError("invalid amortization inputs")
    for month in range(1, horizon + 1):
        yield np.where(month <= term, balance, 0)
        interest = np.rint(balance * rate).astype(np.int64)
        principal = np.minimum(balance, np.maximum(payment - interest, 0))
        balance = np.where(month >= term, 0, balance - principal)


def exposure_predictions(train, rows, curves, horizon):
    """Integrate balances over ex-ante default month probabilities before maturity."""
    term = rows.remaining_term.to_numpy()
    weighted = np.zeros(len(rows))
    mass = np.zeros(len(rows))
    for month, opening in enumerate(amortized_openings(rows, horizon), start=1):
        probabilities = {
            k: v.marginal_defaulted.iloc[month - 1] for k, v in curves.items()
        }
        p = rows["product"].map(probabilities).fillna(probabilities["all"]).to_numpy()
        p = p * (month <= term)
        weighted += p * opening
        mass += p
    balance = rows.balance_cents.to_numpy(float)
    defaults = train[train.ead_cents.notna()].copy()
    ratio = defaults.ead_cents / defaults.balance_cents
    by_product = ratio.groupby(defaults["product"], observed=True).mean()
    fallback = float(ratio.mean()) if len(ratio) else 1.0
    return {
        "balance": balance,
        "amortized": np.divide(weighted, mass, out=balance.copy(), where=mass > 0),
        "product": rows["product"].map(by_product).fillna(fallback).to_numpy()
        * balance,
    }


def errors(actual, predicted, weights=None):
    if len(actual) == 0:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    error = np.asarray(predicted) - np.asarray(actual)
    return {
        "n": len(error),
        "mae": float(np.average(abs(error), weights=weights)),
        "rmse": float(np.sqrt(np.average(error**2, weights=weights))),
        "bias": float(np.average(error, weights=weights)),
    }


def expected_cents(pd_values, lgd, ead):
    probability, severity, exposure = map(np.asarray, (pd_values, lgd, ead))
    if (
        not all(np.isfinite(x).all() for x in (probability, severity, exposure))
        or ((probability < 0) | (probability > 1)).any()
        or ((severity < 0) | (severity > 1)).any()
        or (exposure < 0).any()
    ):
        raise ValueError("invalid expected-loss inputs")
    return np.rint(probability * severity * exposure).astype(np.int64)


def portfolio(rows):
    if (
        rows.duplicated(["cutoff", "loan_id"]).any()
        or not rows.currency.eq("USD").all()
    ):
        raise ValueError("portfolio requires unique USD loan and cutoff records")
    rows = rows.copy()
    rows["ecl_cents"] = expected_cents(rows.pd, rows.lgd, rows.ead_cents)
    for name in ("pd", "lgd", "ead_cents"):
        stressed = rows[name] * 1.1
        if name != "ead_cents":
            stressed = stressed.clip(upper=1)
        args = {key: rows[key] for key in ("pd", "lgd", "ead_cents")}
        args[name] = stressed
        rows[f"ecl_{name}_up10_cents"] = expected_cents(*args.values())
    rows["risk_band"] = pd.cut(
        rows.pd,
        [-np.inf, 0.02, 0.05, 0.10, np.inf],
        labels=["≤2%", "2–5%", "5–10%", ">10%"],
    )
    rows["pd_balance"] = rows.pd * rows.balance_cents
    sums = [
        "balance_cents",
        "ecl_cents",
        "pd_balance",
        "direct_ecl_cents",
        "ecl_pd_up10_cents",
        "ecl_lgd_up10_cents",
        "ecl_ead_cents_up10_cents",
    ]
    results = []
    for segment in (None, "product", "risk_band"):
        keys = ["cutoff"] + ([segment] if segment else [])
        grouped = rows.groupby(keys, observed=True)
        summary = grouped[sums].sum()
        summary["realized_loss_cents"] = grouped.realized_loss_cents.sum(min_count=1)
        summary["loans"] = grouped.size()
        summary["mean_pd"] = grouped.pd.mean()
        summary["weighted_pd"] = summary.pop("pd_balance") / summary.balance_cents
        summary["loss_rate"] = summary.ecl_cents / summary.balance_cents
        summary["segment"] = segment or "all"
        summary["group"] = summary.index.get_level_values(segment) if segment else "all"
        results.append(summary.reset_index().drop(columns=[segment] if segment else []))
    return pd.concat(results, ignore_index=True)


def migration(db):
    counts = db.execute("""
        with panel as (
            select p.loan_id, performance_date, l.product,
                case when closed then status when days_past_due = 0 then 'current'
                     when days_past_due = 30 then '30_dpd' when days_past_due = 60 then '60_dpd'
                     else 'severe_dpd' end as state,
                date_diff('month', date '2015-01-01', origination_date) // 24 as vintage
            from research.loan_performance p join research.loans l using (loan_id)
        ), pairs as (
            select *, lag(state) over w as from_state, lag(performance_date) over w as previous
            from panel window w as (partition by loan_id order by performance_date)
        )
        select coalesce(product, 'all') product, coalesce(vintage::varchar, 'all') vintage,
               from_state, state as to_state, count(*) as transitions
        from pairs where date_diff('month', previous, performance_date) = 1
        group by grouping sets ((from_state, state), (product, from_state, state),
                                (vintage, from_state, state))
        order by all
    """).df()
    pieces = []
    for (product, vintage), group in counts.groupby(["product", "vintage"]):
        grid = pd.MultiIndex.from_product(
            [STATES, STATES], names=["from_state", "to_state"]
        )
        square = group.set_index(["from_state", "to_state"]).transitions.reindex(
            grid, fill_value=0
        )
        pieces.append(square.reset_index().assign(product=product, vintage=vintage))
    if not pieces:
        return pd.DataFrame(
            columns=[
                "from_state",
                "to_state",
                "transitions",
                "product",
                "vintage",
                "denominator",
                "probability",
                "constructed",
            ]
        )
    result = pd.concat(pieces, ignore_index=True)
    result["denominator"] = result.groupby(
        ["product", "vintage", "from_state"]
    ).transitions.transform("sum")
    result["probability"] = result.transitions / result.denominator.replace(0, np.nan)
    result["constructed"] = False
    return result
