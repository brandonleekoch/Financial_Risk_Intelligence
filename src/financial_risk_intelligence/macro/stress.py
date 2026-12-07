"""Shared monthly scenarios and explicit credit, market and bond transmission."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from sklearn.decomposition import PCA

from ..credit.cohorts import label, landmarks, terminal_outcomes
from ..credit.finance import amortized_openings, expected_cents, hazard_model
from ..market_risk.risk import covariance_root, empirical_tail, parametric_tail
from ..portfolio.optimize import Allocation, Limits
from ..portfolio.research import Design, Estimator
from ..research import loan_features_asof
from .data import VARS
from .forecast import fit_var

# Decimal shocks into the six macro series. Growth, inflation and housing are monthly log changes.
SCENARIOS = {
    "baseline": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    "recession": [-0.008, -0.001, 0.022, -0.008, 0.018, -0.009],
    "severe_adverse": [-0.016, -0.002, 0.045, -0.012, 0.035, -0.020],
    "stagflation": [-0.007, 0.005, 0.016, 0.018, 0.013, -0.009],
    "rate_up": [-0.002, -0.001, 0.004, 0.020, 0.004, -0.004],
    "spread_wide": [-0.002, 0.0, 0.006, 0.0, 0.025, -0.005],
}
TRANSMISSION = {
    "market_excess": {
        "growth": 1.4,
        "unemployment": -0.24,
        "policy": -0.65,
        "credit_spread": -0.65,
    },
    "credit_log_odds": {
        "growth": -29.0,
        "unemployment": 21.0,
        "credit_spread": 24.0,
        "policy": 6.0,
    },
    "credit_lgd": {"housing_growth": -4.0, "unemployment": 1.5, "credit_spread": 1.0},
    "credit_ead_retained_paydown": {"unemployment": 4.0, "credit_spread": 2.0},
}
PORTFOLIOS = (
    "equal",
    "gmv",
    "sharpe",
    "risk_parity",
    "diversification",
    "cvar",
    "robust",
)


def bond(face, coupon, maturity, frequency, annual_yield):
    """Regular coupon bullet bond, with nominal yield compounded per coupon period."""
    if (
        not np.isfinite([face, coupon, maturity, annual_yield]).all()
        or face <= 0
        or coupon < 0
    ):
        raise ValueError("invalid bond inputs")
    if (
        frequency not in (1, 2, 4, 12)
        or maturity <= 0
        or not float(maturity * frequency).is_integer()
        or annual_yield <= -frequency
    ):
        raise ValueError("invalid cash flow schedule or nominal yield")
    n = int(maturity * frequency)
    t = np.arange(1, n + 1)
    flows = np.full(n, face * coupon / frequency)
    flows[-1] += face
    base = 1 + annual_yield / frequency
    pv = flows * base ** (-t)
    price = float(pv.sum())
    macaulay = float((t / frequency) @ pv / price)
    modified = macaulay / base
    convexity = float((t * (t + 1)) @ pv / (frequency**2 * base**2 * price))
    return {
        "price": price,
        "macaulay": macaulay,
        "modified": modified,
        "convexity": convexity,
        "dv01": price * modified * 0.0001,
    }


def bond_shocks(yield_rate, shocks=(-100, 100, 200)):
    base = bond(1000, 0.04, 10, 2, yield_rate)
    rows = []
    for bp in shocks:
        delta = bp / 10000
        exact = bond(1000, 0.04, 10, 2, yield_rate + delta)["price"]
        approximate = base["price"] * (
            1 - base["modified"] * delta + 0.5 * base["convexity"] * delta**2
        )
        rows.append(
            {
                "shock_bp": bp,
                "yield": yield_rate,
                **base,
                "repriced": exact,
                "exact_change": exact / base["price"] - 1,
                "approximate_change": approximate / base["price"] - 1,
            }
        )
    return pd.DataFrame(rows)


def curve_analytics(yields, training_end):
    yields = yields.sort_index()
    yc = yields[["3m", "2y", "10y"]].copy()
    yc["10y_2y_bp"] = (yc["10y"] - yc["2y"]) * 10000
    yc["10y_3m_bp"] = (yc["10y"] - yc["3m"]) * 10000
    yc["level"] = yc[["3m", "2y", "10y"]].mean(axis=1, skipna=False)
    yc["curvature"] = 2 * yc["2y"] - yc["3m"] - yc["10y"]
    for spread in ("10y_2y_bp", "10y_3m_bp"):
        inverted = yc[spread].lt(0)
        yc[f"{spread}_inversion_streak"] = (
            inverted.groupby((~inverted).cumsum()).cumsum().where(yc[spread].notna())
        )
        yc[f"{spread}_rolling_change_vol"] = yc[spread].diff().rolling(20).std()
    members = [
        name for name in yields if yields.loc[:training_end, name].notna().sum() >= 30
    ]
    changes = yields[members].diff().dropna()
    train = changes.loc[:training_end]
    if len(train) < 30 or len(members) < 3:
        return yc, pd.DataFrame()
    pca = PCA(n_components=3).fit(train)
    output = pd.DataFrame(
        pca.components_.T, index=members, columns=["PC1", "PC2", "PC3"]
    )
    output.attrs["explained_variance"] = pca.explained_variance_ratio_.tolist()
    return yc, output


@dataclass(frozen=True)
class Paths:
    origin: pd.Timestamp
    dates: pd.DatetimeIndex
    initial: np.ndarray
    deterministic: dict
    draws: dict
    metadata: dict


def domains(x):
    bounded = x.copy()
    for k, low, high in [(2, 0.005, 0.40), (3, 0.0, 0.40), (4, 0.0001, 0.40)]:
        bounded[..., k] = np.clip(bounded[..., k], low, high)
    return bounded, int(np.count_nonzero(bounded != x))


def scenarios(history, origin, horizon, count, seed, magnitude=1.0):
    if (
        not 1 <= horizon <= 24
        or not 50 <= count <= 5000
        or not np.isfinite(magnitude)
        or magnitude < 0
    ):
        raise ValueError("invalid scenario workload")
    history = history[VARS].asfreq("ME")
    if history.index[-1] >= origin:
        raise ValueError("scenario history must precede origin")
    lag = origin.to_period("M").ordinal - history.index[-1].to_period("M").ordinal
    if not 1 <= lag <= 3:
        raise ValueError("unexpected scenario history lag")
    model = fit_var(history, 1)
    initial = history.iloc[-1].to_numpy()
    mu = model.forecast(initial[None, :], horizon + lag)[lag:]
    std = covariance_root(model.sigma_u.to_numpy())
    rng = np.random.default_rng(seed)
    innovations = rng.standard_normal((horizon + lag, count, len(VARS))) @ std
    x = np.tile(initial, (count, 1))
    simulations = []
    innovations_clipped = 0
    for shock in innovations:
        x, clipped = domains(model.intercept + x @ model.coefs[0].T + shock)
        innovations_clipped += clipped
        simulations.append(x.copy())
    paths = np.stack(simulations, axis=1)[:, lag:, :]
    shape = (1 - np.exp(-np.arange(1, horizon + 1) / 2.7)) * np.exp(
        -np.arange(horizon) / 22
    )
    deterministic, stochastic, clips = {}, {}, {}
    for name, shock in SCENARIOS.items():
        delta = magnitude * shape[:, None] * np.array(shock)
        deterministic[name], d = domains(mu + delta)
        stochastic[name], s = domains(paths + delta)
        clips[name] = {"central": d, "path_values": s}
    dates = pd.date_range(origin + pd.offsets.MonthEnd(), periods=horizon, freq="ME")
    response = model.irf(min(horizon, 12))
    return Paths(
        origin,
        dates,
        initial,
        deterministic,
        stochastic,
        {
            "shock_order": VARS,
            "raw_shocks": SCENARIOS,
            "random_seed": seed,
            "draws": count,
            "magnitude": magnitude,
            "training_n": len(history),
            "predictor_through": str(history.index[-1].date()),
            "var_coefficients": model.params.to_dict(),
            "innovation_covariance": model.sigma_u.to_numpy().tolist(),
            "companion_spectral_radius": float(
                np.max(abs(np.linalg.eigvals(model.coefs[0])))
            ),
            "clipped_recursion_values": innovations_clipped,
            "clipped_paths": clips,
            "orthogonalized_irf": response.orth_irfs.tolist(),
            "orthogonalization": "Cholesky in declared variable order",
        },
    )


def dot_shock(delta, coefficients):
    return delta @ np.array([coefficients.get(name, 0.0) for name in VARS])


def credit_book(db, horizon):
    end = pd.Timestamp(
        db.execute(
            "select panel_end_exclusive from research.snapshot_coverage"
        ).fetchone()[0]
    )
    cutoff = end - pd.DateOffset(months=1)
    rows = loan_features_asof(db, cutoff)
    payments = db.execute(
        "select loan_id, scheduled_payment_cents from research.loans"
    ).df()
    rows = rows.merge(payments, on="loan_id", validate="one_to_one")
    rows["remaining_term"] = (
        (rows.maturity_date.dt.year - cutoff.year) * 12
        + rows.maturity_date.dt.month
        - cutoff.month
    )
    samples = label(
        landmarks(db, "origination", cutoff), terminal_outcomes(db), horizon, end
    )
    mature = samples[samples.horizon_end.le(cutoff)]
    curves = hazard_model(mature, horizon)
    recovered = mature[mature.recovery_end.le(cutoff)].dropna(subset=["lgd"])
    if rows.empty or mature.empty or recovered.empty:
        raise ValueError("insufficient mature credit history or no open loans")
    fallback = recovered.lgd.mean()
    lgd = recovered.groupby("product").lgd.mean()
    return (
        rows,
        cutoff,
        curves,
        rows["product"].map(lgd).fillna(fallback).to_numpy(),
        len(mature),
    )


def credit_projection(
    rows,
    curves,
    lgd_base,
    path,
    reference,
    *,
    pd_multiplier=1.0,
    lgd_multiplier=1.0,
    ead_multiplier=1.0,
):
    if len(path) != len(reference) or (
        min(pd_multiplier, lgd_multiplier, ead_multiplier) < 0
    ):
        raise ValueError("inconsistent stress horizons or sensitivity scales")
    delta = path - reference
    survival = np.ones(len(rows))
    default_mass, prepay_mass, paid_mass, weighted_ead, loss = [
        np.zeros(len(rows)) for _ in range(5)
    ]
    balance = rows.balance_cents.to_numpy(float)
    term = rows.remaining_term.to_numpy()
    for t, opening in enumerate(amortized_openings(rows, len(delta))):
        eligible = (t < term) & (opening > 0)
        # Scheduled amortization can close a loan before legal maturity.
        paid_mass += survival * ~eligible
        survival *= eligible
        base = (
            rows["product"]
            .map({k: v.hazard_defaulted.iloc[t] for k, v in curves.items()})
            .fillna(curves["all"].hazard_defaulted.iloc[t])
            .to_numpy()
        )
        # DPD multiplier and macro transmission are explicitly hypothetical.
        adjustment = 0.018 * rows.days_past_due.to_numpy() + pd_multiplier * dot_shock(
            delta[t], TRANSMISSION["credit_log_odds"]
        )
        default = expit(logit(np.clip(base, 1e-8, 1 - 1e-8)) + adjustment)
        prepaid = (
            rows["product"]
            .map({k: v.hazard_prepaid.iloc[t] for k, v in curves.items()})
            .fillna(curves["all"].hazard_prepaid.iloc[t])
            .to_numpy()
        )
        prepay = (
            (1 - default)
            * prepaid
            * np.exp(-max(0.0, delta[t, 4]) * 15)
            * (t + 1 < term)
        )
        marginal = survival * default
        default_mass += marginal
        prepay_mass += survival * prepay
        paid = survival * (1 - default - prepay) * (t + 1 == term)
        paid_mass += paid
        survival = survival * (1 - default - prepay) - paid
        retained = np.clip(
            ead_multiplier
            * dot_shock(delta[t], TRANSMISSION["credit_ead_retained_paydown"]),
            0,
            1,
        )
        exposure = np.clip(opening + retained * (balance - opening), 0, balance)
        lgd = np.clip(
            lgd_base + lgd_multiplier * dot_shock(delta[t], TRANSMISSION["credit_lgd"]),
            0,
            1,
        )
        weighted_ead += marginal * exposure
        loss += marginal * exposure * lgd
    np.testing.assert_allclose(
        survival + default_mass + prepay_mass + paid_mass, 1.0, atol=1e-10
    )
    effective_lgd = np.divide(
        loss, weighted_ead, out=np.zeros_like(loss), where=weighted_ead > 0
    )
    effective_ead = np.divide(
        weighted_ead, default_mass, out=np.zeros_like(loss), where=default_mass > 0
    )
    return rows[["loan_id", "product", "balance_cents"]].assign(
        pd=default_mass,
        prepay_probability=prepay_mass,
        paid_probability=paid_mass,
        open_probability=survival,
        lgd=effective_lgd,
        ead_cents=effective_ead,
        ecl_cents=expected_cents(default_mass, effective_lgd, effective_ead),
    )


def market_weights(returns, factors):
    market = Estimator(returns, factors).estimate(len(returns), Design(), exposure=True)
    weights = {"equal": np.full(len(market.assets), 1 / len(market.assets))}
    statuses = [{"strategy": "equal", "status": "benchmark"}]
    allocation = Allocation(market, Limits(maximum=0.70))
    for name in PORTFOLIOS[1:]:
        result = allocation.solve(name, regularization=0.00004)
        statuses.append(
            {
                "strategy": name,
                "status": result.status,
                "solver": result.solver,
                "method": result.method,
                "message": result.message,
            }
        )
        if result.weights is not None:
            weights[name] = result.weights
    return market, weights, pd.DataFrame(statuses)


def factor_shocks(market, delta):
    factors = {
        "Mkt-RF": dot_shock(delta, TRANSMISSION["market_excess"]),
        "SMB": -0.15 * delta[..., 4],
        "HML": -0.20 * delta[..., 3],
        "RMW": 0.12 * delta[..., 4],
        "CMA": 0.17 * delta[..., 3],
        "Mom": -0.10 * delta[..., 2],
    }
    return {
        name: np.asarray(value)[..., None] * market.exposures[name]
        for name, value in factors.items()
    }


def stressed_moments(
    market, delta, volatility_sensitivity=1.0, correlation_sensitivity=1.0
):
    shocks = factor_shocks(market, delta)
    mean = 21 * market.mean + np.sum(list(shocks.values()), axis=0)
    vol = np.sqrt(np.diag(market.covariance) * 21)
    cor = market.covariance * 21 / np.outer(vol, vol)
    blend = np.clip(
        correlation_sensitivity * (5 * abs(delta[4]) + 3 * abs(delta[2])), 0, 0.75
    )
    vol_boost = 1 + volatility_sensitivity * (8 * abs(delta[4]) + 4 * abs(delta[2]))
    cov = ((1 - blend) * cor + blend) * np.outer(vol * vol_boost, vol * vol_boost)
    covariance_root(cov)
    return mean, cov, shocks


def market_projection(
    market,
    weights,
    path,
    reference,
    normals,
    notional,
    *,
    volatility_sensitivity=1.0,
    correlation_sensitivity=1.0,
    economic_draws=None,
):
    if len(path) != len(reference) or normals.shape[1:] != (
        len(path),
        len(market.assets),
    ):
        raise ValueError("inconsistent market forecast dimensions")
    if (
        not np.isfinite(notional)
        or notional <= 0
        or min(volatility_sensitivity, correlation_sensitivity) < 0
    ):
        raise ValueError("invalid financial scenario assumptions")
    if economic_draws is not None and economic_draws.shape != (
        len(normals),
        len(path),
        len(VARS),
    ):
        raise ValueError("inconsistent economic draw dimensions")
    data, attribution, monthly = [], [], []
    means, covs, shocks = [], [], []
    simulated = []
    for j, delta in enumerate(path - reference):
        mean, cov, factor = stressed_moments(
            market, delta, volatility_sensitivity, correlation_sensitivity
        )
        means.append(mean)
        covs.append(cov)
        shocks.append(factor)
        conditional = mean + normals[:, j, :] @ covariance_root(cov)
        if economic_draws is not None:
            innovations = factor_shocks(market, economic_draws[:, j, :] - path[j])
            conditional += np.sum(list(innovations.values()), axis=0)
        simulated.append(conditional)
    central_raw = np.asarray(means)
    raw = np.stack(simulated, axis=1)
    central, scenarios_ = np.maximum(central_raw, -0.99), np.maximum(raw, -0.99)
    for name, w in weights.items():
        monthly_returns = central @ w
        wealth = np.r_[1.0, np.cumprod(1 + monthly_returns)]
        losses = 1 - np.prod(1 + scenarios_ @ w, axis=1)
        var, es = empirical_tail(losses, 0.95)
        sigma = np.sqrt([w @ cov @ w for cov in covs])
        normal_var, normal_es = parametric_tail(
            float(central[0] @ w), float(sigma[0]), 0.95
        )
        data.append(
            {
                "strategy": name,
                "notional_usd": notional,
                "scenario_return": wealth[-1] - 1,
                "scenario_loss_usd": notional * (1 - wealth[-1]),
                "monthly_volatility_mean": sigma.mean(),
                "path_drawdown": (wealth / np.maximum.accumulate(wealth) - 1).min(),
                "first_month_normal_var95": normal_var,
                "first_month_normal_es95": normal_es,
                "horizon_mc_var95": var,
                "horizon_mc_es95": es,
                "horizon_mc_var95_usd": var * notional,
                "horizon_mc_es95_usd": es * notional,
                "market_clipped_draws": int(np.count_nonzero(raw != scenarios_)),
                "hhi": w @ w,
            }
        )
        for j, period_return in enumerate(monthly_returns):
            carry = notional * wealth[j]
            monthly.append(
                {
                    "strategy": name,
                    "month": j + 1,
                    "portfolio_value_usd": notional * wealth[j + 1],
                    "portfolio_return": period_return,
                    "monthly_volatility": sigma[j],
                }
            )
            for asset, amount in zip(
                market.assets, -carry * w * central[j], strict=True
            ):
                attribution.append(
                    {
                        "strategy": name,
                        "month": j + 1,
                        "kind": "asset",
                        "component": asset,
                        "contribution_usd": amount,
                    }
                )
            values = {key: -carry * (w @ value) for key, value in shocks[j].items()}
            values["baseline_and_floor"] = -carry * period_return - sum(values.values())
            attribution.extend(
                {
                    "strategy": name,
                    "month": j + 1,
                    "kind": "factor",
                    "component": key,
                    "contribution_usd": amount,
                }
                for key, amount in values.items()
            )
    return pd.DataFrame(data), pd.DataFrame(attribution), pd.DataFrame(monthly)
