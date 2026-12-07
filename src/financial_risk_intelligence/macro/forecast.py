"""Rolling origin economic nowcasting and forward forecast evaluation."""

import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import norm
from statsmodels.tsa.api import VAR
from statsmodels.tsa.holtwinters import ExponentialSmoothing, Holt, SimpleExpSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.stattools import acf, adfuller, kpss, pacf

from ..market_risk.econometrics import diagnostics

MULTI = ["growth", "inflation", "unemployment"]
MODELS = (
    "last",
    "mean",
    "drift",
    "seasonal_naive",
    "ses",
    "holt",
    "holt_winters",
    "arima_100",
    "arima_101",
    "sarima",
    "distributed_lag",
    "var1",
    "var2",
)


def interval(mean, errors, steps):
    sigma = max(float(np.std(errors, ddof=1)), 1e-12)
    radius = norm.ppf(0.95) * sigma * np.sqrt(np.asarray(steps))
    return mean - radius, mean + radius


def fit_var(panel, lags):
    result = VAR(panel).fit(lags, trend="c")
    if not result.is_stable() or not np.linalg.eigvalsh(result.sigma_u).min() > 0:
        raise ValueError("unstable VAR or nonpositive innovation covariance")
    return result


def univariate(y, name, seasonal, steps):
    horizon = int(max(steps))
    n = len(y)
    x = np.arange(1, horizon + 1)
    metadata = {}
    if name == "last":
        mean, residual = np.full(horizon, y[-1]), np.diff(y)
    elif name == "mean":
        mean, residual = np.full(horizon, y.mean()), y - y.mean()
    elif name == "drift":
        slope = (y[-1] - y[0]) / (n - 1)
        mean, residual = y[-1] + slope * x, np.diff(y) - slope
    elif name == "seasonal_naive":
        mean, residual = np.resize(y[-seasonal:], horizon), y[seasonal:] - y[:-seasonal]
    elif name in {"ses", "holt", "holt_winters"}:
        if name == "ses":
            fit = SimpleExpSmoothing(y, initialization_method="estimated").fit()
        elif name == "holt":
            fit = Holt(y, damped_trend=True, initialization_method="estimated").fit()
        else:
            fit = ExponentialSmoothing(
                y,
                trend=None,
                seasonal="add",
                seasonal_periods=seasonal,
                initialization_method="estimated",
            ).fit()
        if fit.mle_retvals is not None and not fit.mle_retvals.get("success", True):
            raise ValueError("smoothing optimizer did not converge")
        mean, residual = np.asarray(fit.forecast(horizon)), fit.resid
        metadata.update(aic=fit.aic, bic=fit.bic)
    else:
        q = 1 if name == "arima_101" else 0
        order = (1, 0, q)
        seasonal_order = (1, 0, 0, seasonal) if name == "sarima" else (0, 0, 0, 0)
        # Optimize at percentage-point scale, then restore native target units.
        scale = max(float(np.std(y)), 1e-8)
        fit = SARIMAX(
            y / scale, order=order, seasonal_order=seasonal_order, trend="c"
        ).fit(disp=False, maxiter=65)
        if not fit.mle_retvals.get("converged", False):
            raise ValueError("ARIMA optimizer did not converge")
        fc = fit.get_forecast(horizon)
        ci = np.asarray(fc.conf_int(alpha=0.1)) * scale
        metadata.update(
            aic=fit.aic,
            bic=fit.bic,
            order=str(order),
            seasonal_order=str(seasonal_order),
            parameters=dict(zip(fit.param_names, fit.params.tolist(), strict=True)),
            **diagnostics(fit.resid),
        )
        return np.column_stack((fc.predicted_mean * scale, ci))[
            np.asarray(steps) - 1
        ], metadata
    lo, hi = interval(mean, residual, x)
    return np.column_stack((mean, lo, hi))[np.asarray(steps) - 1], {
        **metadata,
        **diagnostics(residual),
    }


def regression(panel, target, steps):
    values = panel.to_numpy()
    last = np.r_[1.0, values[-1], values[-2]]
    x = np.column_stack([values[1:], values[:-1]])
    records, coefficients = [], {}
    labels = [
        "intercept",
        *[f"current_{k}" for k in panel],
        *[f"previous_{k}" for k in panel],
    ]
    for step in steps:
        fit = sm.OLS(
            panel[target].iloc[1 + step :].to_numpy(), sm.add_constant(x[:-step])
        ).fit(cov_type="HAC", cov_kwds={"maxlags": min(step, 6)})
        prediction = fit.get_prediction(last).summary_frame(alpha=0.10).iloc[0]
        records.append(
            [prediction["mean"], prediction.obs_ci_lower, prediction.obs_ci_upper]
        )
        coefficients[str(step)] = {
            key: [float(v), float(lo), float(hi)]
            for key, v, (lo, hi) in zip(labels, fit.params, fit.conf_int(), strict=True)
        }
    return np.array(records), {"parameters": coefficients, **diagnostics(fit.resid)}


def stationarity(frame):
    records = []
    for name, x in frame.items():
        values = x.dropna().to_numpy()
        with warnings.catch_warnings(record=True) as messages:
            warnings.simplefilter("always")
            a = adfuller(values, autolag="AIC")
            k = kpss(values, regression="c", nlags="auto")
        lag = min(12, len(values) // 4)
        records.append(
            {
                "series": name,
                "adf_stat": a[0],
                "adf_p": a[1],
                "kpss_stat": k[0],
                "kpss_p": k[1],
                "kpss_bound_warning": bool(messages),
                "acf": acf(values, nlags=lag).tolist(),
                "pacf": pacf(values, nlags=lag, method="ywm").tolist(),
            }
        )
    return records


def observed_panel(snapshot, origin):
    vintage = snapshot.asof(origin)
    selected = vintage[vintage.series.isin(MULTI)]
    pivot = selected.pivot(
        index="observation", columns="series", values="value"
    ).asfreq("ME")
    return pivot[MULTI].dropna()


def evaluate(snapshot, *, stride=6, window=180, horizons=(1, 3, 6, 12)):
    if (
        not 1 <= stride <= 24
        or window < 60
        or not horizons
        or not 1 <= min(horizons) <= max(horizons) <= 12
    ):
        raise ValueError("invalid forecasting design")
    final = snapshot.targets("final").pivot(
        index="observation", columns="series", values="value"
    )
    first = snapshot.targets("first").pivot(
        index="observation", columns="series", values="value"
    )
    months = final.growth.dropna().index
    train, test = months[int(len(months) * 0.58)], months[int(len(months) * 0.78)]
    last = months[-1]
    rows, fits = [], []
    for origin in months[months >= train][::stride]:
        testing = origin >= test
        latest_target = last if testing else test - pd.offsets.MonthEnd()
        allowed = [
            h for h in horizons if origin + pd.offsets.MonthEnd(h) <= latest_target
        ]
        if not allowed:
            continue
        panel = observed_panel(snapshot, origin).iloc[-window:]
        if (
            panel.empty
            or panel.index.to_period("M").asi8[-1] - panel.index.to_period("M").asi8[0]
            != len(panel) - 1
        ):
            raise ValueError("missing monthly history at forecast origin")
        distance = (
            origin.to_period("M").ordinal - panel.index[-1].to_period("M").ordinal
        )
        steps = [h + distance for h in allowed]
        var_results = {}
        for lags in (1, 2):
            name = f"var{lags}"
            try:
                fit = fit_var(panel, lags)
                arrays = fit.forecast_interval(
                    panel.to_numpy()[-lags:], max(steps), alpha=0.10
                )
                positions = np.asarray(steps) - 1
                cov = fit.forecast_cov(max(steps))[positions]
                var_results[name] = [a[positions] for a in arrays]
                fits.append(
                    {
                        "origin": origin,
                        "model": name,
                        "series": "joint",
                        "status": "ok",
                        "aic": fit.aic,
                        "bic": fit.bic,
                        "lags": lags,
                        "stable": True,
                        "parameters": fit.params.to_dict(),
                        "forecast_error_covariance": cov.tolist(),
                        "residual_whiteness_p": fit.test_whiteness(nlags=8).pvalue,
                    }
                )
            except (ValueError, np.linalg.LinAlgError) as error:
                fits.append(
                    {
                        "origin": origin,
                        "model": name,
                        "series": "joint",
                        "status": str(error),
                    }
                )
        for j, target in enumerate(MULTI):
            values = panel[target].to_numpy()
            naive_scale = np.abs(np.diff(values)).mean()
            for name in MODELS:
                details = {}
                status = "ok"
                try:
                    with warnings.catch_warnings(record=True) as captured:
                        warnings.simplefilter("always")
                        if name.startswith("var"):
                            if name not in var_results:
                                raise ValueError("VAR fit unavailable")
                            forecasts = np.column_stack(
                                [a[:, j] for a in var_results[name]]
                            )
                        elif name == "distributed_lag":
                            forecasts, details = regression(panel, target, steps)
                        else:
                            forecasts, details = univariate(values, name, 12, steps)
                    if not np.isfinite(forecasts).all():
                        raise ValueError("nonfinite forecast")
                    details["warnings"] = [str(w.message) for w in captured][:4]
                except (ValueError, np.linalg.LinAlgError, FloatingPointError) as error:
                    forecasts = np.full((len(steps), 3), np.nan)
                    status = str(error)
                if not name.startswith("var"):
                    fits.append(
                        {
                            "origin": origin,
                            "model": name,
                            "series": target,
                            "status": status,
                            **details,
                        }
                    )
                for h, step, (mean, lo, hi) in zip(
                    allowed, steps, forecasts, strict=True
                ):
                    date = origin + pd.offsets.MonthEnd(h)
                    rows.append(
                        {
                            "origin": origin,
                            "target_date": date,
                            "predictor_through": panel.index[-1],
                            "horizon": h,
                            "steps_from_last_release": step,
                            "series": target,
                            "model": name,
                            "split": "test" if testing else "validation",
                            "status": status,
                            "mean": mean,
                            "lower90": lo,
                            "upper90": hi,
                            "first_release": first.loc[date, target],
                            "final_revision": final.loc[date, target],
                            "mase_scale": naive_scale,
                        }
                    )
    frame = pd.DataFrame(rows)
    summary = score(frame)
    selection = summary.query(
        "split == 'validation' and target_release == 'first_release'"
    ).copy()
    chosen = (
        selection[selection.availability.ge(0.8)]
        .sort_values("rmse")
        .drop_duplicates(["series", "horizon"])
    )
    flags = set(zip(chosen.series, chosen.horizon, chosen.model, strict=True))
    summary["selected_on_validation"] = [
        (a, h, m) in flags
        for a, h, m in zip(summary.series, summary.horizon, summary.model, strict=True)
    ]
    return (
        frame,
        summary,
        fits,
        {
            "validation_start": str(train.date()),
            "test_start": str(test.date()),
            "last": str(last.date()),
            "interval_level": 0.90,
            "origin_stride": stride,
            "rolling_window": window,
        },
    )


def score(frame):
    records = []
    for (split, target, model, horizon), group in frame.groupby(
        ["split", "series", "model", "horizon"]
    ):
        forecast = group.dropna(subset=["mean"])
        for vintage in ("first_release", "final_revision"):
            error = forecast["mean"] - forecast[vintage]
            records.append(
                {
                    "split": split,
                    "series": target,
                    "model": model,
                    "horizon": horizon,
                    "target_release": vintage,
                    "scheduled": len(group),
                    "forecasts": len(forecast),
                    "availability": len(forecast) / len(group),
                    "mae": error.abs().mean(),
                    "rmse": np.sqrt((error**2).mean()),
                    "bias": error.mean(),
                    "mase": (
                        error.abs() / forecast.mase_scale.replace(0, np.nan)
                    ).mean(),
                    "coverage90": forecast[vintage]
                    .between(forecast.lower90, forecast.upper90)
                    .mean(),
                    "mean_interval_width": (forecast.upper90 - forecast.lower90).mean(),
                }
            )
    return pd.DataFrame(records)


def quarterly(snapshot, stride=4):
    """Evaluate native quarterly GDP-index annualized growth on released histories."""
    first = (
        snapshot.targets("first")
        .query("series == 'gdp_quarterly'")
        .set_index("observation")
        .value
    )
    final = (
        snapshot.targets("final")
        .query("series == 'gdp_quarterly'")
        .set_index("observation")
        .value
    )
    from .data import transform

    dates = first.index
    train, test = dates[int(len(dates) * 0.58)], dates[int(len(dates) * 0.78)]
    rows = []
    for origin in dates[dates >= train][::stride]:
        split = "test" if origin >= test else "validation"
        limit = dates[-1] if split == "test" else test - pd.offsets.QuarterEnd()
        actual = (
            snapshot.asof(origin)
            .query("series == 'gdp_quarterly'")
            .set_index("observation")
            .value
        )
        y = transform(actual, "Q", "annualized_quarter").dropna().iloc[-60:]
        lag = origin.to_period("Q").ordinal - y.index[-1].to_period("Q").ordinal
        horizons = [h for h in (1, 2, 4) if origin + pd.offsets.QuarterEnd(h) <= limit]
        if not horizons:
            continue
        steps = [h + lag for h in horizons]
        for name in ("last", "seasonal_naive", "ses", "arima_100", "sarima"):
            try:
                with warnings.catch_warnings(record=True):
                    forecasts, _ = univariate(y.to_numpy(), name, 4, steps)
                status = "ok"
            except (ValueError, np.linalg.LinAlgError) as error:
                forecasts, status = np.full((len(steps), 3), np.nan), str(error)
            for h, (mean, lo, hi) in zip(horizons, forecasts, strict=True):
                date = origin + pd.offsets.QuarterEnd(h)
                rows.append(
                    {
                        "origin": origin,
                        "target_date": date,
                        "predictor_through": y.index[-1],
                        "horizon": h,
                        "series": "gdp_annualized_growth",
                        "model": name,
                        "split": split,
                        "mean": mean,
                        "lower90": lo,
                        "upper90": hi,
                        "status": status,
                        "first_release": (
                            first.loc[date] / first.loc[date - pd.offsets.QuarterEnd()]
                        )
                        ** 4
                        - 1,
                        "final_revision": (
                            final.loc[date] / final.loc[date - pd.offsets.QuarterEnd()]
                        )
                        ** 4
                        - 1,
                        "mase_scale": np.abs(np.diff(y)).mean(),
                    }
                )
    frame = pd.DataFrame(rows)
    return frame, score(frame)
