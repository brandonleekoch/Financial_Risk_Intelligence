"""Financial diagnostics, HAC factor regressions and walk-forward variance models."""

import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm
from arch import arch_model
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch
from statsmodels.stats.outliers_influence import variance_inflation_factor

from .data import excess_returns
from .risk import ewma_variance

FACTOR_MODELS = {
    "capm": ["Mkt-RF"],
    "ff3": ["Mkt-RF", "SMB", "HML"],
    "ff5": ["Mkt-RF", "SMB", "HML", "RMW", "CMA"],
    "ff5_momentum": ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom"],
}
CONDITIONAL = {
    "arch": (1, 0, 0, "normal"),
    "garch": (1, 0, 1, "normal"),
    "garch_t": (1, 0, 1, "t"),
    "gjr_t": (1, 1, 1, "t"),
}


def distribution(values, annual_periods):
    x = pd.Series(values)
    autocorrelation = x.autocorr()
    squared = x.pow(2).autocorr()
    summary = {
        "n": len(x),
        "mean": x.mean(),
        "median": x.median(),
        "variance": x.var(),
        "std": x.std(),
        "annualized_volatility": x.std() * np.sqrt(annual_periods),
        "skew": x.skew(),
        "excess_kurtosis": x.kurt(),
        "min": x.min(),
        "max": x.max(),
        "p01": x.quantile(0.01),
        "p05": x.quantile(0.05),
        "p95": x.quantile(0.95),
        "p99": x.quantile(0.99),
        "acf_1": autocorrelation,
        "squared_acf_1": squared,
    }
    summary.update(diagnostics(x))
    return summary


def diagnostics(values):
    x = np.asarray(values, dtype=float)
    empty = dict.fromkeys(["jb_p", "ljung_box_p", "squared_ljung_box_p", "arch_lm_p"])
    if len(x) < 24 or not np.isfinite(x).all() or np.std(x) < 1e-14:
        return empty
    lag = min(10, len(x) // 5)
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="acorr_lm currently returns", category=FutureWarning
        )
        arch_p = het_arch(x, nlags=lag)[1]
    return {
        "jb_p": stats.jarque_bera(x).pvalue,
        "ljung_box_p": acorr_ljungbox(x, lags=[lag], return_df=True).lb_pvalue.iloc[0],
        "squared_ljung_box_p": acorr_ljungbox(
            x**2, lags=[lag], return_df=True
        ).lb_pvalue.iloc[0],
        "arch_lm_p": arch_p,
    }


def factor_regression(asset, factors, model, frequency):
    columns = FACTOR_MODELS[model]
    y = excess_returns(asset, factors.RF, frequency)
    x = sm.add_constant(factors[columns], has_constant="add")
    if (
        len(y) < 24
        or not np.isfinite(x.to_numpy()).all()
        or np.linalg.matrix_rank(x) != len(x.columns)
    ):
        raise ValueError("factor sample too short, incomplete or rank deficient")
    lags = min(5, int(len(y) ** 0.25))
    result = sm.OLS(y, x).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    ci = result.conf_int()
    return pd.DataFrame(
        {
            "term": x.columns,
            "estimate": result.params,
            "hac_se": result.bse,
            "p_value": result.pvalues,
            "ci_low": ci.iloc[:, 0],
            "ci_high": ci.iloc[:, 1],
            "vif": [
                variance_inflation_factor(x.to_numpy(), i) if i else np.nan
                for i in range(x.shape[1])
            ],
            "adjusted_r2": result.rsquared_adj,
            "n": int(result.nobs),
            "hac_lags": lags,
            "condition_number": result.condition_number,
            **diagnostics(result.resid),
        }
    ).reset_index(drop=True)


def variance_update(parameters, variance, last_return):
    """One-step ARCH/GARCH forecast in decimal-return variance units."""
    omega, alpha, gamma, beta = (
        parameters.get(name, 0.0) for name in ("omega", "alpha", "gamma", "beta")
    )
    return (
        omega + (alpha + gamma * (last_return < 0)) * last_return**2 + beta * variance
    )


def fit_volatility(history, model):
    p, o, q, dist = CONDITIONAL[model]
    base = {"status": "failed", "reason": "", "convergence": None}
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = arch_model(
                np.asarray(history) * 100,
                mean="Zero",
                vol="GARCH",
                p=p,
                o=o,
                q=q,
                dist=dist,
                rescale=False,
            ).fit(disp="off", show_warning=False, options={"maxiter": 400})
        pvalues = result.params
        params = {
            "omega": pvalues["omega"] / 10000,
            "alpha": pvalues.get("alpha[1]", 0.0),
            "gamma": pvalues.get("gamma[1]", 0.0),
            "beta": pvalues.get("beta[1]", 0.0),
        }
        nu = pvalues.get("nu")
        persistence = params["alpha"] + 0.5 * params["gamma"] + params["beta"]
        current = float(result.conditional_volatility[-1] ** 2 / 10000)
        check = float(
            result.forecast(horizon=1, reindex=False).variance.iloc[-1, 0] / 10000
        )
        expected = variance_update(params, current, history[-1])
        base.update(
            params,
            nu=nu,
            persistence=persistence,
            convergence=int(result.convergence_flag),
            log_likelihood=result.loglikelihood,
            warning="; ".join(str(w.message) for w in caught),
            **diagnostics(result.std_resid),
        )
        valid = (
            result.convergence_flag == 0
            and np.isfinite(list(params.values())).all()
            and params["omega"] > 0
            and params["alpha"] >= -1e-10
            and params["beta"] >= -1e-10
            and params["alpha"] + params["gamma"] >= -1e-10
            and persistence < 1
            and current > 0
            and expected > 0
            and (nu is None or (np.isfinite(nu) and nu > 2))
            and np.isclose(check, expected, rtol=1e-8, atol=1e-13)
        )
        if valid:
            base["status"] = "ok"
            return (params, expected, nu), base
        base["reason"] = (
            "convergence, admissibility, stationarity or forecast identity failed"
        )
    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as error:
        base["reason"] = str(error)
    return None, base


def past(values, origin, window):
    return values[max(0, origin - window) if window else 0 : origin]


def select_decay(values, train_end, validation_end, window):
    losses = {}
    for decay in (0.94, 0.97, 0.99):
        scored = []
        for i in range(train_end, validation_end):
            hist = past(values, i, window)
            initial = np.mean(hist[:20] ** 2)
            forecast = max(ewma_variance(hist[20:], initial, decay), 1e-12)
            scored.append(np.log(forecast) + values[i] ** 2 / forecast)
        losses[decay] = float(np.mean(scored))
    return min(losses, key=losses.get), losses


def volatility_path(returns, train_end, validation_end, window, refit):
    if (
        not 60 <= train_end < validation_end < len(returns)
        or refit < 1
        or (window and window < 60)
    ):
        raise ValueError("invalid volatility windows or refit interval")
    values = returns.to_numpy(float)
    decay, selection = select_decay(values, train_end, validation_end, window)
    forecasts, refits, active = [], [], {}
    constant = float(np.mean(values[:train_end] ** 2))
    for i in range(validation_end, len(values)):
        history = past(values, i, window)
        if (i - validation_end) % refit == 0:
            for name in CONDITIONAL:
                active[name], fit = fit_volatility(history, name)
                refits.append(
                    {
                        "date": returns.index[i],
                        "history_n": len(history),
                        "model": name,
                        **fit,
                    }
                )
        else:
            for name, fit in active.items():
                if fit is not None:
                    parameters, variance, df = fit
                    active[name] = (
                        parameters,
                        variance_update(parameters, variance, values[i - 1]),
                        df,
                    )
        row = {
            "date": returns.index[i],
            "constant": constant,
            "rolling": np.var(history, ddof=1),
            "ewma": ewma_variance(history[20:], np.mean(history[:20] ** 2), decay),
        }
        for name, fit in active.items():
            variance = (
                fit[1]
                if fit is not None and np.isfinite(fit[1]) and fit[1] > 0
                else np.nan
            )
            row[name] = variance
            row[f"{name}_df"] = (
                fit[2] if fit is not None and fit[2] is not None else np.nan
            )
        forecasts.append(row)
    return (
        pd.DataFrame(forecasts).set_index("date"),
        pd.DataFrame(refits),
        decay,
        selection,
    )


def volatility_errors(forecasts, proxy):
    records = []
    for model in ["constant", "rolling", "ewma", *CONDITIONAL]:
        h = forecasts[model].dropna().clip(lower=1e-12)
        y = proxy.loc[h.index]
        records.append(
            {
                "model": model,
                "n": len(h),
                "qlike": (np.log(h) + y / h).mean(),
                "mse": ((y - h) ** 2).mean(),
                "mae": (y - h).abs().mean(),
                "mean_variance": h.mean(),
                "mean_proxy": y.mean(),
            }
        )
    return pd.DataFrame(records)
