"""Market experiments, retrospective archive analysis and artifact contracts."""

import json
import resource
import subprocess
import sys
from importlib.metadata import version
from time import perf_counter

import matplotlib
import numpy as np
import pandas as pd
from scipy.stats import probplot
from threadpoolctl import threadpool_limits

from .backtest import summarize
from .data import (
    annualized_return,
    compound_blocks,
    episodes,
    load,
    performance,
    validate_series,
)
from .econometrics import (
    CONDITIONAL,
    FACTOR_MODELS,
    diagnostics,
    distribution,
    factor_regression,
    past,
    volatility_errors,
    volatility_path,
)
from .risk import (
    attribution,
    confidence_level,
    covariance,
    covariance_root,
    empirical_tail,
    parametric_tail,
    simulate_returns,
    weights_array,
)

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

MODEL_VERSION = "market-risk-1"
COVARIANCES = ("sample", "ewma", "ledoit_wolf")
DF = 7


def write(frame, root, file, *, index=False):
    frame.to_csv(root / f"{file}.csv", index=index)


def chart(root, name, draw, title, xlabel, ylabel):
    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    draw(ax)
    ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
    fig.savefig(root / f"{name}.png", dpi=130)
    plt.close(fig)


def heatmap(frame, root, name, correlation):
    def draw(ax):
        image = ax.imshow(
            frame,
            cmap="RdBu_r",
            vmin=-1 if correlation else None,
            vmax=1 if correlation else None,
        )
        index = range(len(frame))
        ax.set_xticks(index, frame.columns, rotation=45, ha="right")
        ax.set_yticks(index, frame.index)
        ax.figure.colorbar(image, ax=ax)

    chart(root, name, draw, name.replace("_", " ").title(), "Asset", "Asset")


def portfolios(assets, custom):
    n = len(assets)
    result = {
        "single": np.r_[1.0, np.zeros(n - 1)],
        "equal": np.full(n, 1 / n),
        "concentrated": np.r_[0.7, np.full(n - 1, 0.3 / (n - 1))],
    }
    if custom is not None:
        if not isinstance(custom, dict) or set(custom) - set(assets):
            raise ValueError(
                "custom weights must be a mapping keyed by synthetic asset"
            )
        result["custom"] = weights_array(
            [custom.get(asset, 0.0) for asset in assets], n
        )
    return result


def descriptive(returns, portfolio_returns, root):
    stats = []
    for data in (returns, portfolio_returns):
        for name, series in data.items():
            stats.append(
                {
                    "series": name,
                    **distribution(series, 252),
                    "annualized_return": annualized_return(series, "B"),
                }
            )
    write(pd.DataFrame(stats), root, "return_summary")
    paths = []
    all_episodes = []
    for name, series in portfolio_returns.items():
        p = performance(series, "B")
        paths.append(p.assign(portfolio=name))
        all_episodes.append(episodes(p.wealth).assign(portfolio=name))
    history = pd.concat(paths).reset_index()
    write(history, root, "portfolio_history")
    write(pd.concat(all_episodes), root, "drawdown_episodes")
    equal = portfolio_returns["equal"]
    chart(
        root,
        "return_distribution",
        lambda ax: ax.hist(equal, bins=65),
        "Equal-weight daily returns",
        "Decimal return",
        "Count",
    )
    theoretical, ordered = probplot(equal, fit=False)
    chart(
        root,
        "normal_qq",
        lambda ax: ax.scatter(theoretical, ordered, s=4),
        "Equal-weight normal Q–Q",
        "Normal quantile",
        "Observed decimal return",
    )
    acf = pd.DataFrame(
        {
            "lag": range(1, 21),
            "returns": [equal.autocorr(i) for i in range(1, 21)],
            "squared_returns": [equal.pow(2).autocorr(i) for i in range(1, 21)],
        }
    )
    write(acf, root, "autocorrelation")
    chart(
        root,
        "autocorrelation",
        lambda ax: acf.plot(x="lag", ax=ax),
        "Return dependence",
        "Lag",
        "Sample autocorrelation",
    )
    for column, label in [
        ("wealth", "Wealth index"),
        ("drawdown", "Drawdown"),
        ("rolling_volatility_annual", "Annualized volatility"),
    ]:
        chart(
            root,
            column,
            lambda ax: history.pivot(
                index="date", columns="portfolio", values=column
            ).plot(ax=ax),
            label,
            "Synthetic date",
            label,
        )


def factor_analysis(returns, factors, train_end, root):
    coefficients, rolling = [], []
    for asset in returns:
        for model in FACTOR_MODELS:
            coefficients.append(
                factor_regression(
                    returns[asset].iloc[:train_end],
                    factors.iloc[:train_end],
                    model,
                    "B",
                ).assign(asset=asset, model=model)
            )
        for end in range(252, len(returns) + 1, 63):
            start = end - 252
            output = factor_regression(
                returns[asset].iloc[start:end],
                factors.iloc[start:end],
                "ff5_momentum",
                "B",
            )
            rolling.append(
                output.assign(asset=asset, observed_through=returns.index[end - 1])
            )
    fitted = pd.concat(coefficients)
    write(fitted, root, "factor_coefficients")
    write(pd.concat(rolling), root, "rolling_factor_exposures")
    return fitted


def covariance_summary(matrix):
    values = np.linalg.eigvalsh(matrix)
    return {
        "min_eigenvalue": values[0],
        "max_eigenvalue": values[-1],
        "condition": values[-1] / values[0] if values[0] > 0 else np.nan,
        "symmetry_error": np.max(np.abs(matrix - matrix.T)),
    }


def forecast_risk(
    returns,
    portfolio_returns,
    weights,
    volatility,
    *,
    train_end,
    validation_end,
    window,
    draws,
    levels,
    seed,
    notional,
):
    names = list(weights)
    assets = returns.to_numpy()
    weight_matrix = np.column_stack(list(weights.values()))
    outcome = portfolio_returns.to_numpy()
    equal_vol = portfolio_returns["equal"].shift(1).rolling(21).std()
    threshold = equal_vol.iloc[:train_end].median()
    rng = np.random.default_rng(seed)
    forecast_rows, cov_rows = [], []
    for i in range(validation_end, len(returns)):
        day = returns.index[i]
        history = past(assets, i, window)
        regress = {name: covariance(history, name) for name in COVARIANCES}
        for name, cov in regress.items():
            predicted = (weight_matrix * (cov @ weight_matrix)).sum(axis=0)
            for j, portfolio in enumerate(names):
                cov_rows.append(
                    {
                        "date": day,
                        "portfolio": portfolio,
                        "method": name,
                        "variance": predicted[j],
                        "realized_squared": outcome[i, j] ** 2,
                        "history_n": len(history),
                    }
                )
        cov = regress["ledoit_wolf"]
        root = covariance_root(cov)
        random = rng.standard_normal((draws, len(cov))) @ root
        simulated = -(random @ weight_matrix)
        simulated_t = simulated * np.sqrt((DF - 2) / rng.chisquare(DF, draws))[:, None]
        realized = -outcome[i]
        historic = -(history @ weight_matrix)
        for j, portfolio in enumerate(names):
            row = volatility[portfolio].loc[day]
            empirical = {
                "historical": historic[:, j],
                "mc_normal": simulated[:, j],
                "mc_t": simulated_t[:, j],
            }
            normal = {
                name: (row[source], None)
                for name, source in [
                    ("normal_constant", "constant"),
                    ("normal_rolling", "rolling"),
                    ("normal_ewma", "ewma"),
                    ("normal_arch", "arch"),
                    ("normal_garch", "garch"),
                ]
            }
            parametric = {
                **normal,
                "t_rolling": (row["rolling"], DF),
                "t_garch": (row.garch_t, row.garch_t_df),
                "t_gjr": (row.gjr_t, row.gjr_t_df),
            }
            for level in levels:
                estimates = {
                    name: empirical_tail(x, level) for name, x in empirical.items()
                }
                estimates.update(
                    {
                        name: parametric_tail(0, np.sqrt(variance), level, df)
                        if np.isfinite(variance)
                        else (np.nan, np.nan)
                        for name, (variance, df) in parametric.items()
                    }
                )
                for name, (var, es) in estimates.items():
                    effective = (
                        draws
                        if name.startswith("mc_")
                        else (train_end if name == "normal_constant" else len(history))
                    )
                    if name in {"normal_arch", "normal_garch", "t_garch", "t_gjr"}:
                        effective = int(row.fit_history_n)
                    forecast_rows.append(
                        {
                            "date": day,
                            "portfolio": portfolio,
                            "model": name,
                            "confidence": level,
                            "loss": realized[j],
                            "var": var,
                            "es": es,
                            "loss_usd": realized[j] * notional,
                            "var_usd": var * notional,
                            "es_usd": es * notional,
                            "history_n": effective,
                            "tail_mass_n": effective * (1 - level)
                            if name in empirical
                            else np.nan,
                            "exception": bool(realized[j] > var)
                            if np.isfinite(var)
                            else None,
                            "regime": "elevated"
                            if equal_vol.iloc[i] > threshold
                            else "low",
                        }
                    )
    return pd.DataFrame(forecast_rows), pd.DataFrame(cov_rows), float(threshold)


def mc_convergence(matrix, weight, levels, draws, seed, root):
    records = []
    samples = []
    for mode, df in [("normal", None), ("student_t", DF)]:
        for size in sorted({max(250, draws // 4), draws, min(draws * 4, 250000)}):
            for replicate in range(4):
                start = perf_counter()
                losses = -simulate_returns(matrix, size, seed + replicate, df) @ weight
                elapsed = perf_counter() - start
                for confidence in levels:
                    var, es = empirical_tail(losses, confidence)
                    reference_var, reference_es = parametric_tail(
                        0, np.sqrt(weight @ matrix @ weight), confidence, df
                    )
                    records.append(
                        {
                            "distribution": mode,
                            "draws": size,
                            "seed": seed + replicate,
                            "confidence": confidence,
                            "var": var,
                            "es": es,
                            "analytical_var": reference_var,
                            "analytical_es": reference_es,
                            "generation_seconds": elapsed,
                        }
                    )
                if size == draws and replicate == 0:
                    samples.append(pd.DataFrame({"distribution": mode, "loss": losses}))
    table = pd.DataFrame(records)
    write(table, root, "mc_convergence")
    summary = table.groupby(
        ["distribution", "draws", "confidence"], as_index=False
    ).agg(
        var_mean=("var", "mean"),
        var_sd=("var", "std"),
        es_mean=("es", "mean"),
        es_sd=("es", "std"),
        analytical_var=("analytical_var", "first"),
        analytical_es=("analytical_es", "first"),
        seconds=("generation_seconds", "mean"),
    )
    write(summary, root, "mc_convergence_summary")
    pd.concat(samples).to_parquet(root / "mc_loss_samples.parquet", index=False)
    chart(
        root,
        "mc_losses",
        lambda ax: (
            [
                ax.hist(x.loss, bins=60, histtype="step", label=name)
                for name, x in pd.concat(samples).groupby("distribution")
            ]
            and ax.legend()
        ),
        "Simulated equal-weight loss",
        "Decimal loss",
        "Count",
    )


def experiment(
    db,
    snapshot,
    root,
    *,
    seed,
    levels,
    window,
    refit,
    draws,
    notional,
    custom,
    train_days,
    validation_days,
    threads,
    horizon=1,
):
    if (
        (not 250 <= window <= 10000 and window != 0)
        or not 1 <= refit <= 2520
        or not 250 <= draws <= 25000
    ):
        raise ValueError("window, refit or simulation workload out of bounds")
    if not np.isfinite(notional) or notional <= 0 or not 1 <= threads <= 8 or seed < 0:
        raise ValueError("invalid notional, threads or seed")
    if not levels or len(set(levels)) != len(levels):
        raise ValueError("confidence levels must be unique")
    for level in levels:
        confidence_level(level)
    started = perf_counter()
    returns, factors, manifest, fingerprint = load(db, snapshot)
    risk_returns = returns if horizon == 1 else compound_blocks(returns, horizon)
    train_end = train_days if train_days is not None else len(risk_returns) * 55 // 100
    validate_n = (
        validation_days
        if validation_days is not None
        else len(risk_returns) * 20 // 100
    )
    validation_end = train_end + validate_n
    if train_end < 250 or validate_n < 30 or len(risk_returns) - validation_end < 30:
        raise ValueError(
            "require at least 250 train, 30 validation and 30 test observations"
        )
    if (len(risk_returns) - validation_end) * draws * returns.shape[1] > 250_000_000:
        raise ValueError("simulation workload exceeds 250 million normal variates")
    weights = portfolios(returns.columns, custom)
    root.mkdir(parents=True, exist_ok=False)
    portfolio_returns = pd.DataFrame(
        {name: returns @ w for name, w in weights.items()}, index=returns.index
    )
    risk_portfolios = (
        portfolio_returns
        if horizon == 1
        else pd.DataFrame(
            {name: risk_returns @ w for name, w in weights.items()},
            index=risk_returns.index,
        )
    )
    origins = pd.Series(
        returns.index[: len(risk_returns) * horizon : horizon], index=risk_returns.index
    )
    volatility, losses, metadata, fit_tables = {}, [], {}, []
    with threadpool_limits(limits=threads):
        descriptive(returns, portfolio_returns, root)
        coefficients = factor_analysis(returns, factors, train_end * horizon, root)
        for name, series in risk_portfolios.items():
            forecasts, fits, decay, tuning = volatility_path(
                series, train_end, validation_end, window, refit
            )
            forecasts["fit_history_n"] = (
                fits[fits.model.eq("garch")]
                .set_index("date")
                .history_n.reindex(forecasts.index)
                .ffill()
            )
            volatility[name] = forecasts
            fit_tables.append(
                fits.assign(portfolio=name, forecast_origin=fits.date.map(origins))
            )
            losses.append(
                volatility_errors(forecasts, series**2).assign(portfolio=name)
            )
            metadata[name] = {"ewma_decay": decay, "validation_qlike": tuning}
        residuals = []
        for name, v in volatility.items():
            for model in CONDITIONAL:
                h = v[model].dropna()
                z = risk_portfolios[name].loc[h.index] / np.sqrt(h)
                residuals.append(
                    {
                        "portfolio": name,
                        "model": model,
                        "n": len(z),
                        "mean": z.mean(),
                        "std": z.std(),
                        "excess_kurtosis": z.kurt(),
                        **(
                            diagnostics(z)
                            if len(h) == len(v)
                            else dict.fromkeys(
                                [
                                    "jb_p",
                                    "ljung_box_p",
                                    "squared_ljung_box_p",
                                    "arch_lm_p",
                                ]
                            )
                        ),
                    }
                )
        write(pd.DataFrame(residuals), root, "test_standardized_residuals")
        write(pd.concat(fit_tables), root, "volatility_parameters")
        write(pd.concat(losses), root, "volatility_comparison")
        vol_output = pd.concat(
            [v.assign(portfolio=k) for k, v in volatility.items()]
        ).reset_index()
        vol_output["forecast_origin"] = vol_output.date.map(origins)
        write(vol_output, root, "volatility_forecasts")
        chart(
            root,
            "conditional_volatility",
            lambda ax: np.sqrt(
                volatility["equal"][["rolling", "ewma", "garch", "garch_t", "gjr_t"]]
                * (252 / horizon)
            ).plot(ax=ax),
            "Equal-weight conditional annualized volatility",
            "Synthetic date",
            "Volatility",
        )
        tail, cov_forecasts, regime_threshold = forecast_risk(
            risk_returns,
            risk_portfolios,
            weights,
            volatility,
            train_end=train_end,
            validation_end=validation_end,
            window=window,
            draws=draws,
            levels=levels,
            seed=seed,
            notional=notional,
        )
        tail["forecast_origin"] = tail.date.map(origins)
        cov_forecasts["forecast_origin"] = cov_forecasts.date.map(origins)
        tail.to_parquet(root / "tail_forecasts.parquet", index=False)
        write(tail[tail.exception.eq(True)], root, "exceptions")
        coverage = summarize(tail, seed)
        write(coverage, root, "tail_comparison")
        write(cov_forecasts, root, "covariance_forecasts")
        cov_forecasts["squared_error"] = (
            cov_forecasts.variance - cov_forecasts.realized_squared
        ) ** 2
        write(
            cov_forecasts.groupby(["portfolio", "method"], as_index=False).agg(
                mse=("squared_error", "mean"),
                n=("variance", "size"),
                mean_variance=("variance", "mean"),
                mean_proxy=("realized_squared", "mean"),
            ),
            root,
            "covariance_comparison",
        )
        records, matrices, rolling_matrices = [], [], []
        estimation = past(risk_returns.to_numpy(), validation_end, window)
        for method in COVARIANCES:
            matrix = covariance(estimation, method)
            pd_cov = pd.DataFrame(
                matrix, index=returns.columns, columns=returns.columns
            )
            write(pd_cov, root, f"covariance_{method}", index=True)
            vol = np.sqrt(np.diag(matrix))
            correlation = pd_cov / np.outer(vol, vol)
            write(correlation, root, f"correlation_{method}", index=True)
            matrices.append({"method": method, **covariance_summary(matrix)})
            for name, w in weights.items():
                attribution_values = attribution(matrix, w)
                records.append(
                    pd.DataFrame(attribution_values).assign(
                        asset=returns.columns, method=method, portfolio=name
                    )
                )
        for i in range(validation_end, len(risk_returns), 21):
            sample = past(risk_returns.to_numpy(), i, window)
            matrix = covariance(sample)
            sigma = np.sqrt(np.diag(matrix))
            left, right = np.meshgrid(returns.columns, returns.columns, indexing="ij")
            rolling_matrices.append(
                pd.DataFrame(
                    {
                        "forecast_date": origins.iloc[i],
                        "asset": left.ravel(),
                        "other": right.ravel(),
                        "covariance": matrix.ravel(),
                        "correlation": (matrix / np.outer(sigma, sigma)).ravel(),
                    }
                )
            )
        write(pd.concat(rolling_matrices), root, "rolling_matrices")
        write(pd.concat(records), root, "risk_attribution")
        write(pd.DataFrame(matrices), root, "matrix_diagnostics")
        shrinkage = covariance(estimation, "ledoit_wolf")
        shrinkage_frame = pd.DataFrame(
            shrinkage, index=returns.columns, columns=returns.columns
        )
        heatmap(shrinkage_frame, root, "covariance_heatmap", False)
        sigma = np.sqrt(np.diag(shrinkage))
        heatmap(
            shrinkage_frame / np.outer(sigma, sigma), root, "correlation_heatmap", True
        )
        mc_convergence(shrinkage, weights["equal"], levels, draws, seed, root)
        example = tail[
            (tail.portfolio == "equal")
            & (tail.confidence == max(levels))
            & (tail.model == "historical")
        ].set_index("date")
        chart(
            root,
            "var_es",
            lambda ax: example[["loss", "var", "es"]].plot(ax=ax, linewidth=0.8),
            "Equal-weight historical VaR and ES",
            "Synthetic date",
            "Decimal loss",
        )

    # Ground truth is read only after fitting, forecasting and validation are complete.
    truth = (
        db.execute("select * from market_simulation.exposures order by asset")
        .df()
        .melt("asset", var_name="term", value_name="simulated_beta")
    )
    estimates = coefficients[coefficients.model.eq("ff5_momentum")].merge(
        truth, on=["asset", "term"]
    )
    estimates["error"] = estimates.estimate - estimates.simulated_beta
    write(estimates, root, "factor_truth_diagnostic")
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    info = {
        "model_version": MODEL_VERSION,
        "code_sha": git.stdout.strip() or None,
        "seed": seed,
        "python": sys.version.split()[0],
        "classification": "synthetic_market",
        "fingerprint": fingerprint,
        "data": manifest,
        "currency": "USD",
        "frequency": "B",
        "unit": "decimal",
        "return_type": "synthetic_total_return",
        "horizon_trading_days": horizon,
        "within_horizon_rebalance": "none; reset target weights at each block start",
        "discarded_incomplete_days": len(returns) - len(risk_returns) * horizon,
        "window": window or "expanding",
        "refit_every_periods": refit,
        "minimum_estimation_history": min(train_end, window) if window else train_end,
        "confidence": levels,
        "portfolio_notional_usd": notional,
        "assets": returns.columns.tolist(),
        "portfolio_weights": {k: v.tolist() for k, v in weights.items()},
        "split": {
            "first": returns.index[0].date().isoformat(),
            "validation_start": origins.iloc[train_end].date().isoformat(),
            "test_start": origins.iloc[validation_end].date().isoformat(),
            "last": risk_returns.index[-1].date().isoformat(),
            "train_n": train_end,
            "validation_n": validate_n,
            "test_n": len(risk_returns) - validation_end,
        },
        "ewma": metadata,
        "conditional_models": CONDITIONAL,
        "mc_draws": draws,
        "fixed_t_df": DF,
        "mean_assumption": "zero for parametric and Monte Carlo",
        "regime_threshold_horizon_vol": regime_threshold,
        "threads": threads,
        "versions": {
            k: version(k)
            for k in (
                "arch",
                "statsmodels",
                "numpy",
                "scipy",
                "pandas",
                "scikit-learn",
                "duckdb",
                "pyarrow",
            )
        },
        "seconds": perf_counter() - started,
        "rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "files": sorted(p.name for p in root.iterdir()) + ["manifest.json"],
    }
    (root / "manifest.json").write_text(
        json.dumps(info, indent=2, allow_nan=False) + "\n"
    )
    return {
        "report": str(root),
        "fingerprint": fingerprint,
        "test_periods": info["split"]["test_n"],
    }


def contiguous(series):
    """Longest fully observed monthly run, preferring the latest in a tie."""
    monthly = series.asfreq("ME")
    valid = monthly.notna()
    if isinstance(monthly, pd.DataFrame):
        valid = valid.all(axis=1)
    runs = monthly[valid].groupby((~valid).cumsum()[valid])
    return max(
        (part for _, part in runs),
        key=lambda part: (len(part), part.index[-1]),
        default=monthly.iloc[:0],
    )


def archive_report(db, root, since, until):
    """Private local retrospective summaries of the authorized monthly archive."""
    rows = db.execute(
        """
        select f.dataset, f.series_id, f.period_end, f.return_decimal, d.return_type,
               f.available_on, f.retrieved_at
        from fact_factor_return f join dim_market_series d using (dataset, series_id)
        where f.classification = 'real' and d.frequency = 'M' and d.currency = 'USD'
          and f.period_end between ? and ?
        order by f.dataset, f.series_id, f.period_end
    """,
        [since, until],
    ).df()
    if rows.empty:
        raise ValueError("no authorized French monthly archive in the date range")
    root.mkdir(parents=True, exist_ok=False)
    summaries, factors, period_results, historic_tails = [], [], [], []
    for (dataset, series, kind), part in rows.groupby(
        ["dataset", "series_id", "return_type"]
    ):
        returns = contiguous(part.set_index("period_end").return_decimal)
        if returns.empty:
            continue
        validate_series(returns, "M", kind)
        if kind == "portfolio_total_return" and len(returns) >= 24:
            for confidence in (0.95, 0.99):
                var, es = empirical_tail(-returns, confidence)
                historic_tails.append(
                    {
                        "dataset": dataset,
                        "series": series,
                        "n": len(returns),
                        "confidence": confidence,
                        "var": var,
                        "es": es,
                        "tail_mass_n": len(returns) * (1 - confidence),
                    }
                )
        summaries.append(
            {
                "dataset": dataset,
                "series": series,
                "return_type": kind,
                "first": returns.index[0],
                "last": returns.index[-1],
                "archive_n": len(part),
                **distribution(returns, 12),
            }
        )
        for year, values in returns.groupby(returns.index.year):
            period_results.append(
                {
                    "dataset": dataset,
                    "series": series,
                    "year": year,
                    "months": len(values),
                    "mean_return": values.mean(),
                    "monthly_std": values.std(),
                }
            )
    wide = {
        name: group.pivot(
            index="period_end", columns="series_id", values="return_decimal"
        )
        for name, group in rows.groupby("dataset")
    }
    industries = wide.get("industry_49")
    if industries is not None:
        write(
            industries.corr(min_periods=24),
            root,
            "industry_pairwise_correlation",
            index=True,
        )
        for asset in industries:
            for model in FACTOR_MODELS:
                source = "three_factors" if model in {"capm", "ff3"} else "five_factors"
                if source not in wide or (
                    model == "ff5_momentum" and "momentum" not in wide
                ):
                    continue
                explanatory = wide[source]
                if model == "ff5_momentum":
                    explanatory = explanatory.join(wide["momentum"])
                aligned = contiguous(
                    industries[asset]
                    .rename("asset")
                    .to_frame()
                    .join(explanatory[["RF", *FACTOR_MODELS[model]]])
                )
                if len(aligned) >= 24:
                    factors.append(
                        factor_regression(
                            aligned.asset, aligned.drop(columns="asset"), model, "M"
                        ).assign(
                            asset=asset,
                            model=model,
                            factor_dataset=source,
                            momentum_dataset="momentum"
                            if model == "ff5_momentum"
                            else "",
                            first=aligned.index[0],
                            last=aligned.index[-1],
                        )
                    )
    if factors:
        write(pd.concat(factors), root, "retrospective_factors")
    write(pd.DataFrame(summaries), root, "monthly_descriptive")
    write(pd.DataFrame(period_results), root, "calendar_year_summary")
    write(pd.DataFrame(historic_tails), root, "monthly_retrospective_tail")
    local = {
        "classification": "real",
        "scope": "private retrospective descriptive research",
        "rows": len(rows),
        "first": str(rows.period_end.min().date()),
        "last": str(rows.period_end.max().date()),
        "models": len(factors),
        "availability": "publication dates unknown",
        "fingerprints": [
            r[0]
            for r in db.execute(
                "select fingerprint from dataset_manifest where json_extract_string(manifest, '$.provider') = 'FRENCH' order by fingerprint"
            ).fetchall()
        ],
        "frequency": "M",
        "currency": "USD",
        "unit": "decimal",
        "files": sorted(p.name for p in root.iterdir()) + ["manifest.json"],
    }
    (root / "manifest.json").write_text(json.dumps(local, indent=2) + "\n")
    return local
