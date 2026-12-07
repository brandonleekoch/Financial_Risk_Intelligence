"""Versioned portfolio experiments, robustness comparisons and reporting."""

import json
import resource
import subprocess
import sys
from dataclasses import asdict, replace
from importlib.metadata import version
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..market_risk.data import load, performance
from ..market_risk.econometrics import factor_regression
from ..market_risk.report import chart, covariance_summary, write
from ..market_risk.risk import covariance
from .optimize import BUDGET_TOL, SOLVER_TOL, TOL, Allocation, frontier
from .research import (
    STRATEGIES,
    Estimator,
    metrics,
    run_path,
    select_design,
)


def paired_interval(difference, seed):
    x = np.asarray(difference, dtype=float)
    block = 21
    rng = np.random.default_rng(seed)
    starts = rng.integers(len(x), size=(300, int(np.ceil(len(x) / block)), 1))
    sample = (starts + np.arange(block)) % len(x)
    estimates = x[sample.reshape(300, -1)[:, : len(x)]].mean(axis=1) * 252
    return np.quantile(estimates, [0.025, 0.975]).tolist()


def frontier_report(market, limits, root):
    scenario = Allocation(market, limits)
    rows, weights = [], []
    entries = [
        (f"frontier_{i:02d}", target, result)
        for i, (target, result) in enumerate(frontier(market, limits))
    ]
    entries.extend(
        (name, None, scenario.solve(name))
        for name in ("gmv", "sharpe", "diversification")
    )
    equal = np.full(len(market.assets), 1 / len(market.assets))
    for name, target, result in entries:
        rows.append(
            {
                "name": name,
                "target_return": target,
                **{
                    k: v
                    for k, v in asdict(result).items()
                    if k not in {"weights", "residuals"}
                },
                "max_residual": max(result.residuals.values(), default=None),
            }
        )
        if result.weights is not None:
            weights.extend(
                {"name": name, "asset": a, "weight": x}
                for a, x in zip(market.assets, result.weights, strict=True)
            )
    frame = pd.DataFrame(rows)
    write(frame, root, "efficient_frontier")
    write(pd.DataFrame(weights), root, "frontier_weights")
    cov = np.asarray(market.covariance)

    def draw(ax):
        frontier_rows = frame[frame.name.str.startswith("frontier")].dropna(
            subset=["estimated_return"]
        )
        ax.plot(
            frontier_rows.estimated_volatility,
            frontier_rows.estimated_return,
            label="Efficient frontier",
        )
        for name in ("gmv", "sharpe"):
            x = frame[frame.name.eq(name)].dropna(subset=["estimated_return"])
            if not x.empty:
                ax.scatter(x.estimated_volatility, x.estimated_return, label=name)
        ax.scatter(
            np.sqrt(equal @ cov @ equal),
            market.mean @ equal,
            marker="x",
            label="Equal weight reference",
        )
        ax.legend()

    chart(
        root,
        "efficient_frontier",
        draw,
        "First test origin estimates",
        "Daily volatility",
        "Expected daily return",
    )


def robustness(estimator, start, stop, limits, execution, design, equal):
    rows = []
    variants = [
        ("selected", design, limits, execution),
        ("sample_covariance", replace(design, covariance="sample"), limits, execution),
        ("ledoit_wolf", replace(design, covariance="ledoit_wolf"), limits, execution),
        ("ewma_covariance", replace(design, covariance="ewma"), limits, execution),
        ("raw_rolling_mean", replace(design, mean="rolling"), limits, execution),
        ("pooled_shrinkage", replace(design, mean="shrinkage"), limits, execution),
        ("quarterly", replace(design, frequency="quarterly"), limits, execution),
        ("rolling_252", replace(design, window=252), limits, execution),
        ("expanding", replace(design, window=0), limits, execution),
    ]
    if limits.maximum >= 0.35:
        variants.append(
            ("asset_cap_35pct", design, replace(limits, maximum=0.35), execution)
        )
    for name, config, bounds, cost in variants:
        path, trades, _, _ = run_path(
            estimator, start, stop, "robust", config, bounds, cost, details=False
        )
        rows.append(
            {
                "variant": name,
                "strategy": "robust",
                "cost_bps": cost.cost_bps,
                **asdict(config),
                **metrics(path, trades, cost.capital, equal),
            }
        )
    for bps in (0.0, 5.0, 10.0, 25.0):
        for strategy in ("equal", "gmv", "robust"):
            cost = replace(execution, cost_bps=bps)
            path, trades, _, _ = run_path(
                estimator, start, stop, strategy, design, limits, cost, details=False
            )
            rows.append(
                {
                    "variant": "cost_grid",
                    "strategy": strategy,
                    "cost_bps": bps,
                    **asdict(design),
                    **metrics(path, trades, cost.capital, equal),
                }
            )
    return pd.DataFrame(rows)


def sensitivity(market, design, limits, execution, seed):
    rng = np.random.default_rng(seed)
    rows = []
    mean_error = np.sqrt(np.diag(market.covariance) / len(market.scenarios))
    for name, reg in [("markowitz", 0.0), ("robust", execution.regularization)]:
        base = Allocation(market, limits).solve(
            name, aversion=design.aversion, regularization=reg
        )
        variants = [
            (
                "mean_noise",
                i,
                replace(
                    market,
                    mean=market.mean + rng.normal(size=len(mean_error)) * mean_error,
                ),
            )
            for i in range(12)
        ]
        variants += [
            (
                method,
                0,
                replace(market, covariance=covariance(market.scenarios, method)),
            )
            for method in ("sample", "ewma", "ledoit_wolf")
        ]
        for kind, draw, perturbed in variants:
            outcome = Allocation(perturbed, limits).solve(
                name, aversion=design.aversion, regularization=reg
            )
            distance = None
            if outcome.weights is not None and base.weights is not None:
                distance = float(0.5 * np.abs(base.weights - outcome.weights).sum())
            rows.append(
                {
                    "strategy": name,
                    "perturbation": kind,
                    "draw": draw,
                    "one_way_weight_change": distance,
                    "status": outcome.status,
                }
            )
        # Both methods receive exactly the same draws.
        rng = np.random.default_rng(seed)
    return pd.DataFrame(rows)


def experiment(
    db,
    snapshot,
    root,
    *,
    design,
    execution,
    limits,
    threads=2,
    seed=127,
    tune=True,
    stress=True,
    strategies=None,
    training=None,
    validation=None,
):
    if not 1 <= threads <= 8 or seed < 0:
        raise ValueError("invalid threads or experiment seed")
    started = perf_counter()
    returns, factors, data, fingerprint = load(db, snapshot)
    estimator = Estimator(returns, factors)
    train = len(returns) * 55 // 100 if training is None else training
    valid = len(returns) * 20 // 100 if validation is None else validation
    test = train + valid
    if train < 60 or valid < 24 or len(returns) - test < 24:
        raise ValueError("require 60 training, 24 validation and 24 test days")
    names = tuple(STRATEGIES) if strategies is None else tuple(strategies)
    if (
        len(set(names)) != len(names)
        or set(names) - set(STRATEGIES)
        or "equal" not in names
    ):
        raise ValueError("strategies must be unique and include equal")
    root.mkdir(parents=True, exist_ok=False)
    base = design
    with threadpool_limits(limits=threads):
        if tune:
            design, tuning = select_design(
                estimator, train, test, limits, execution, base
            )
            write(tuning, root, "validation_selection")
        paths, trade_rows, allocations, holdings = {}, [], [], []
        ex_post = []
        for name in names:
            strategy_limits = limits
            if name == "factor_constrained":
                # A declared market-beta ceiling, overridable through explicit factor limits.
                strategy_limits = replace(
                    limits, factors={"Mkt-RF": {"max": 1.05}, **limits.factors}
                )
            path, trades, forecasts, positions = run_path(
                estimator, test, len(returns), name, design, strategy_limits, execution
            )
            path["drawdown"] = performance(path.net_return, "B").drawdown
            paths[name] = path
            trade_rows.append(trades)
            allocations.append(forecasts)
            holdings.append(positions)
            ex_post.append(
                factor_regression(
                    path.gross_return, factors.loc[path.index], "ff5_momentum", "B"
                ).assign(strategy=name)
            )
        equal = paths["equal"].net_return
        results = []
        for name, trades in zip(names, trade_rows, strict=True):
            path = paths[name]
            lo, hi = paired_interval(path.net_return - equal, seed)
            results.append(
                {
                    "strategy": name,
                    **metrics(path, trades, execution.capital, equal),
                    "active_ci_low": lo,
                    "active_ci_high": hi,
                }
            )
        write(pd.DataFrame(results), root, "performance")
        daily = pd.concat(paths.values()).reset_index()
        daily.to_parquet(root / "daily_portfolios.parquet", index=False)
        pd.concat(holdings).to_parquet(root / "holdings.parquet", index=False)
        events = pd.concat(trade_rows, ignore_index=True)
        events["violations"] = events.get(
            "violations", pd.Series(None, index=events.index)
        ).map(lambda value: json.dumps(value) if isinstance(value, dict) else None)
        write(events, root, "optimization_events")
        write(events[events.fallback], root, "failures")
        weight_history = pd.concat(allocations, ignore_index=True)
        write(weight_history, root, "target_allocations")
        exposure_names = [
            col for col in weight_history.columns if col.startswith("factor_")
        ]
        for col in exposure_names:
            weight_history[col] *= weight_history.executed_weight
        write(
            weight_history.groupby(["date", "strategy"], as_index=False)[
                exposure_names
            ].sum(),
            root,
            "estimated_portfolio_exposures",
        )
        # Export each distinct estimation covariance once for the selected design.
        matrices, matrix_stats = [], []
        for day in sorted(events.date.unique()):
            m = estimator.estimate(returns.index.get_loc(day), design)
            frame = pd.DataFrame(m.covariance, index=m.assets, columns=m.assets)
            matrices.append(
                frame.rename_axis("asset")
                .reset_index()
                .melt("asset", var_name="other", value_name="covariance")
                .assign(date=day)
            )
            matrix_stats.append({"date": day, **covariance_summary(m.covariance)})
        write(pd.concat(matrices), root, "covariance_history")
        write(pd.DataFrame(matrix_stats), root, "matrix_diagnostics")
        write(pd.concat(ex_post), root, "ex_post_factor_exposures")
        market = estimator.estimate(test, design, exposure=bool(limits.factors))
        frontier_report(market, limits, root)
        if stress:
            write(
                robustness(
                    estimator, test, len(returns), limits, execution, design, equal
                ),
                root,
                "robustness",
            )
            write(
                sensitivity(market, design, limits, execution, seed),
                root,
                "allocation_sensitivity",
            )
        for key, label in [
            ("value", "Portfolio value (USD)"),
            ("drawdown", "Drawdown"),
        ]:
            chart(
                root,
                key,
                lambda ax: (
                    daily.pivot(index="date", columns="strategy", values=key)
                    .plot(ax=ax, linewidth=0.85)
                    .legend(fontsize=6, ncols=2)
                ),
                label,
                "Synthetic date",
                label,
            )
        for key, label in [
            ("executed_weight", "Executed weights"),
            ("risk_share", "Component risk share"),
        ]:
            focus = weight_history[
                weight_history.strategy.eq("robust" if "robust" in names else "equal")
            ]
            chart(
                root,
                key,
                lambda ax: (
                    focus.pivot(index="date", columns="asset", values=key)
                    .plot(ax=ax, linewidth=0.8)
                    .legend(fontsize=6, ncols=2)
                ),
                label,
                "Synthetic date",
                label,
            )
        for key, label in [
            ("cost_usd", "Cumulative trading costs"),
            ("gross_traded_usd", "Cumulative gross traded USD"),
        ]:
            chart(
                root,
                key,
                lambda ax: (
                    daily.pivot(index="date", columns="strategy", values=key)
                    .cumsum()
                    .plot(ax=ax, linewidth=0.8)
                    .legend(fontsize=6, ncols=2)
                ),
                label,
                "Synthetic date",
                "USD",
            )

        def scatter(ax):
            for result in results:
                ax.scatter(
                    result["annualized_volatility"],
                    result["annualized_return"],
                    label=result["strategy"],
                )
            ax.legend(fontsize=6, ncols=2)

        chart(
            root,
            "realized_risk_return",
            scatter,
            "Out-of-time net performance",
            "Annualized volatility",
            "Annualized geometric return",
        )
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    manifest = {
        "model_version": "portfolio-1",
        "code_sha": git.stdout.strip() or None,
        "python": sys.version.split()[0],
        "data": data,
        "data_fingerprint": fingerprint,
        "source": "synthetic_market",
        "seed": seed,
        "frequency": "synthetic weekdays",
        "currency": "USD",
        "return_units": "decimal daily arithmetic",
        "base_design": asdict(base),
        "selected_design": asdict(design),
        "validation_screen": tune,
        "robustness_screen": stress,
        "limits": asdict(limits),
        "execution": asdict(execution),
        "strategies": {name: STRATEGIES[name] for name in names},
        "default_factor_variant_ceiling": {"Mkt-RF": 1.05},
        "split": {
            "first": str(returns.index[0].date()),
            "validation_start": str(returns.index[train].date()),
            "test_start": str(returns.index[test].date()),
            "last": str(returns.index[-1].date()),
            "train_days": train,
            "validation_days": valid,
            "test_days": len(returns) - test,
        },
        "solver": "CLARABEL",
        "nonlinear_solver": "SLSQP",
        "solver_tolerance": SOLVER_TOL,
        "acceptance_tolerance": TOL,
        "risk_budget_tolerance": BUDGET_TOL,
        "threads": threads,
        "dependencies": {
            k: version(k)
            for k in (
                "cvxpy",
                "clarabel",
                "numpy",
                "pandas",
                "scipy",
                "duckdb",
                "statsmodels",
            )
        },
        "seconds": perf_counter() - started,
        "rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "files": sorted(p.name for p in root.iterdir()) + ["manifest.json"],
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n"
    )
    return {
        "output": str(root),
        "fingerprint": fingerprint,
        "test_days": len(returns) - test,
        "fallbacks": int(events.fallback.sum()),
    }
