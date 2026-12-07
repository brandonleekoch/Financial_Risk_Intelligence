"""Prior-only estimation, daily self-financing accounting and benchmark metrics."""

from dataclasses import asdict, dataclass, replace
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from ..market_risk.data import annualized_return, performance
from ..market_risk.econometrics import factor_regression
from ..market_risk.risk import attribution, covariance, empirical_tail, weights_array
from .optimize import Allocation, Market


@dataclass(frozen=True)
class Design:
    mean: str = "shrinkage"
    covariance: str = "ledoit_wolf"
    window: int = 504
    frequency: str = "monthly"
    decay: float = 0.97
    shrinkage: float = 0.75
    aversion: float = 8.0


def expected_returns(history, method, *, expanding=None, decay=0.97, shrinkage=0.75):
    x = np.asarray(history, dtype=float)
    if x.ndim != 2 or not len(x) or not np.isfinite(x).all():
        raise ValueError("expected finite aligned return history")
    if not 0 < decay < 1 or not 0 <= shrinkage <= 1:
        raise ValueError("invalid decay or shrinkage")
    means = x.mean(axis=0)
    if method == "historical":
        return np.mean(x if expanding is None else expanding, axis=0)
    if method == "rolling":
        return means
    if method == "ewma":
        w = decay ** np.arange(len(x) - 1, -1, -1)
        return np.average(x, axis=0, weights=w)
    if method == "shrinkage":
        return (1 - shrinkage) * means + shrinkage * means.mean()
    raise ValueError(f"unknown expected return estimator: {method}")


class Estimator:
    def __init__(self, returns, factors):
        if not returns.index.equals(factors.index):
            raise ValueError("factor dates must align exactly")
        self.returns, self.factors = returns, factors
        self._fits = lru_cache(maxsize=512)(self._fit)

    def _fit(self, start, stop):
        y, x = self.returns.iloc[start:stop], self.factors.iloc[start:stop]
        return pd.DataFrame(
            {
                asset: factor_regression(y[asset], x, "ff5_momentum", "B")
                .set_index("term")
                .estimate
                for asset in y
            }
        )

    def estimate(self, origin, design, *, exposure=False):
        if not 24 <= origin <= len(self.returns) or (
            design.window and design.window < 24
        ):
            raise ValueError("estimation requires at least 24 prior periods")
        start = max(0, origin - design.window) if design.window else 0
        panel = self.returns.iloc[start:origin]
        x = self.factors.iloc[start:origin]
        values = panel.to_numpy()
        exposures = {}
        if exposure or design.mean == "factor" or design.covariance == "factor":
            fit = self._fits(start, origin)
            beta = fit.drop(index="const")
            exposures = {name: row.to_numpy() for name, row in beta.iterrows()}
        rf = float(x.RF.mean())
        if design.mean == "factor":
            # Exclude fitted alpha and shrink pooled factor premia toward zero.
            mean = (
                rf + (1 - design.shrinkage) * (x[beta.index].mean() @ beta).to_numpy()
            )
        else:
            mean = expected_returns(
                values,
                design.mean,
                expanding=self.returns.iloc[:origin].to_numpy(),
                decay=design.decay,
                shrinkage=design.shrinkage,
            )
        if design.covariance == "factor":
            factors = x[beta.index].to_numpy()
            fitted = (
                factors @ beta.to_numpy()
                + fit.loc["const"].to_numpy()
                + x.RF.to_numpy()[:, None]
            )
            cov = beta.to_numpy().T @ covariance(factors) @ beta.to_numpy()
            cov += np.diag(np.var(values - fitted, axis=0, ddof=1))
        else:
            cov = covariance(values, design.covariance, design.decay)
        return Market(tuple(panel.columns), mean, cov, rf, values, exposures)


def rebalance(positions, target, rate, *, cash=0.0):
    """Solve post-cost investable wealth from the executed dollar trade."""
    positions = np.asarray(positions, dtype=float)
    target = weights_array(target, len(positions))
    if (
        not np.isfinite(positions).all()
        or (positions < 0).any()
        or not 0 <= rate < 1
        or not np.isfinite(cash)
        or cash < 0
    ):
        raise ValueError("invalid positions, cash or trading rate")
    nav = float(positions.sum() + cash)
    if nav <= 0:
        raise ValueError("rebalance requires positive capital")

    def traded(value):
        return np.abs(value * target - positions).sum()

    if rate and traded(nav) > 0:
        investable = brentq(
            lambda value: value + rate * traded(value) - nav,
            0,
            nav,
            xtol=1e-10,
            rtol=1e-14,
        )
    else:
        investable = nav
    trade = investable * target - positions
    gross = float(np.abs(trade).sum())
    return investable * target, gross, rate * gross


def schedule(index, frequency):
    n = len(index)
    if not n:
        raise ValueError("empty rebalance schedule")
    if frequency in {"monthly", "quarterly"}:
        period = index.to_period("M" if frequency == "monthly" else "Q")
        return np.r_[True, period[1:] != period[:-1]]
    if frequency == "initial":
        return np.arange(n) == 0
    if frequency.isdigit() and 1 <= int(frequency) <= 252:
        return np.arange(n) % int(frequency) == 0
    raise ValueError("rebalance frequency must be monthly, quarterly or 1–252 periods")


STRATEGIES = {
    "buy_hold": "equal",
    "equal": "equal",
    "concentrated": "concentrated",
    "diversified": "diversified",
    "gmv": "gmv",
    "markowitz": "markowitz",
    "sharpe": "sharpe",
    "risk_parity": "risk_parity",
    "diversification": "diversification",
    "cvar": "cvar",
    "robust": "robust",
    "factor_constrained": "markowitz",
}


@dataclass(frozen=True)
class Execution:
    capital: float = 1_000_000.0
    cost_bps: float = 10.0
    confidence: float = 0.95
    fallback: str = "hold"
    regularization: float = 0.00004
    turnover_penalty: float = 0.00001
    budgets: tuple | None = None


def run_path(
    estimator, start, stop, strategy, design, limits, execution, *, details=True
):
    if (
        not 24 <= start < stop <= len(estimator.returns)
        or not np.isfinite(execution.capital)
        or execution.capital <= 0
        or not 0 <= execution.cost_bps < 10_000
        or execution.fallback not in {"hold", "raise"}
    ):
        raise ValueError("invalid backtest or execution configuration")
    returns, factors = estimator.returns, estimator.factors
    dates = returns.index[start:stop]
    should_trade = schedule(
        dates, "initial" if strategy == "buy_hold" else design.frequency
    )
    n = len(returns.columns)
    equal = np.full(n, 1 / n)
    benchmarks = {
        "equal": equal,
        "concentrated": np.r_[0.7, np.full(n - 1, 0.3 / (n - 1))],
        "diversified": np.arange(n, 0, -1) / (n * (n + 1) / 2),
    }
    method = STRATEGIES[strategy]
    positions = np.zeros(n)
    rate = execution.cost_bps / 10_000
    forecasts, trades, daily, holdings = [], [], [], []
    cash = execution.capital
    estimate = None
    for i, day in enumerate(dates):
        nav = float(positions.sum() + cash)
        previous = positions / nav
        invested = cash == 0.0
        gross = cost = 0.0
        if should_trade[i]:
            origin = start + i
            target = benchmarks.get(method)
            result = None
            if target is None or details:
                estimate = estimator.estimate(
                    origin, design, exposure=details or bool(limits.factors)
                )
            if target is None:
                problem = Allocation(estimate, limits, previous if invested else None)
                result = problem.solve(
                    method,
                    aversion=design.aversion,
                    regularization=execution.regularization,
                    turnover_penalty=execution.turnover_penalty,
                    confidence=execution.confidence,
                    budgets=execution.budgets,
                )
                target = result.weights
            fallback = target is None
            if fallback and execution.fallback == "raise":
                raise ValueError(
                    f"{strategy} cannot allocate on {day.date()}: {result.status} {result.message}"
                )
            if not fallback:
                positions, gross, cost = rebalance(positions, target, rate, cash=cash)
                cash = 0.0
            after_trade = float(positions.sum() + cash)
            executed = positions / after_trade
            item = {
                "date": day,
                "strategy": strategy,
                "fallback": fallback,
                "gross_traded_usd": gross,
                "cost_usd": cost,
                "gross_turnover": gross / nav,
                "one_way_turnover": 0.5 * gross / nav if invested else None,
                "target_one_way_turnover": 0.5 * np.abs(target - previous).sum()
                if invested and not fallback
                else None,
                "portfolio_before_trade": nav,
                "portfolio_after_trade": after_trade,
                "cash_after_trade": cash,
                "history_through": returns.index[origin - 1],
            }
            if result is not None:
                item.update(
                    {
                        key: val
                        for key, val in asdict(result).items()
                        if key not in {"weights", "residuals", "risk_budgets"}
                    }
                )
                item["max_residual"] = max(result.residuals.values(), default=np.nan)
                item["violations"] = result.residuals
            else:
                item["status"] = "benchmark"
            trades.append(item)
            if details:
                risk = (
                    attribution(estimate.covariance, executed)
                    if cash == 0
                    else {
                        "individual_volatility": np.sqrt(np.diag(estimate.covariance)),
                        "portfolio_volatility": 0.0,
                        "component": np.zeros(n),
                        "risk_share": np.full(n, np.nan),
                    }
                )
                for j, asset in enumerate(returns.columns):
                    forecasts.append(
                        {
                            "date": day,
                            "strategy": strategy,
                            "asset": asset,
                            "target_weight": None if fallback else target[j],
                            "executed_weight": executed[j],
                            "pre_trade_weight": previous[j],
                            "mean": estimate.mean[j],
                            "asset_volatility": risk["individual_volatility"][j],
                            "variance_forecast": risk["portfolio_volatility"] ** 2,
                            "risk_component": risk["component"][j],
                            "risk_share": risk["risk_share"][j],
                            "target_risk_budget": result.risk_budgets[j]
                            if result and result.risk_budgets is not None
                            else None,
                            **{
                                f"factor_{key}": val[j]
                                for key, val in estimate.exposures.items()
                            },
                        }
                    )
        execution_weights = positions / (positions.sum() + cash)
        realized = returns.iloc[start + i].to_numpy()
        gross_return = float(execution_weights @ realized)
        predicted_variance = (
            float(execution_weights @ estimate.covariance @ execution_weights)
            if estimate
            else None
        )
        positions = positions * (1 + realized)
        ending = float(positions.sum() + cash)
        if not np.isfinite(ending) or ending <= 0:
            raise ValueError("portfolio NAV became nonpositive or nonfinite")
        closing = positions / ending
        daily.append(
            {
                "date": day,
                "strategy": strategy,
                "value": ending,
                "cash_usd": cash,
                "gross_return": gross_return,
                "net_return": ending / nav - 1,
                "risk_free": factors.RF.iloc[start + i],
                "cost_usd": cost,
                "gross_traded_usd": gross,
                "variance_forecast": predicted_variance,
                "hhi": float(closing @ closing),
            }
        )
        if details:
            holdings.extend(
                {
                    "date": day,
                    "strategy": strategy,
                    "asset": asset,
                    "position_usd": positions[j],
                    "closing_weight": closing[j],
                }
                for j, asset in enumerate(returns.columns)
            )
    return (
        pd.DataFrame(daily).set_index("date"),
        pd.DataFrame(trades),
        pd.DataFrame(forecasts),
        pd.DataFrame(holdings),
    )


def metrics(path, trades, capital, benchmark=None):
    returns = path.net_return
    excess = returns - path.risk_free
    volatility = returns.std(ddof=1)
    downside = float(np.sqrt(np.mean(np.minimum(excess, 0) ** 2)))
    sharpe_sd = excess.std(ddof=1)
    drawdown = float(performance(returns, "B").drawdown.min())
    annual = annualized_return(returns, "B")
    var, es = empirical_tail(-returns, 0.95)
    result = {
        "days": len(path),
        "initial_capital": capital,
        "ending_value": path.value.iloc[-1],
        "gross_return": float(np.prod(1 + path.gross_return) - 1),
        "net_return": float(path.value.iloc[-1] / capital - 1),
        "annualized_return": annual,
        "annualized_volatility": volatility * np.sqrt(252),
        "gross_annualized_volatility": path.gross_return.std(ddof=1) * np.sqrt(252),
        "gross_annualized_return": annualized_return(path.gross_return, "B"),
        "gross_max_drawdown": performance(path.gross_return, "B").drawdown.min(),
        "sharpe": excess.mean() / sharpe_sd * np.sqrt(252)
        if sharpe_sd > 1e-12
        else None,
        "sortino": excess.mean() / downside * np.sqrt(252)
        if downside > 1e-12
        else None,
        "annualized_downside": downside * np.sqrt(252),
        "max_drawdown": drawdown,
        "calmar": annual / abs(drawdown) if drawdown < -1e-12 else None,
        "var_95": var,
        "es_95": es,
        "trading_cost": path.cost_usd.sum(),
        "gross_traded": path.gross_traded_usd.sum(),
        "annualized_one_way_turnover": trades.one_way_turnover.sum() * 252 / len(path),
        "annualized_gross_turnover": trades.gross_turnover.sum() * 252 / len(path),
        "fallbacks": int(trades.fallback.sum()),
        "mean_hhi": path.hhi.mean(),
        "mean_effective_assets": (1 / path.hhi).mean(),
        "mean_estimated_variance": path.variance_forecast.mean()
        if path.variance_forecast.notna().any()
        else None,
        "realized_gross_variance": path.gross_return.var(ddof=1),
    }
    if benchmark is not None:
        if not returns.index.equals(benchmark.index):
            raise ValueError("benchmark dates must match")
        active = returns - benchmark
        error = active.std(ddof=1)
        result.update(
            annualized_active_return=252 * active.mean(),
            tracking_error=np.sqrt(252) * error,
            information_ratio=np.sqrt(252) * active.mean() / error
            if error > 1e-12
            else None,
            relative_wealth=float(np.prod(1 + returns) / np.prod(1 + benchmark)),
        )
    return result


def select_design(estimator, first, last, limits, execution, base=Design()):
    # A bounded coordinate screen. Each family is changed once from the declared baseline.
    candidates = {
        "base": base,
        "historical": replace(base, mean="historical"),
        "rolling": replace(base, mean="rolling"),
        "ewma_mean": replace(base, mean="ewma"),
        "factor": replace(base, mean="factor", covariance="factor"),
        "sample": replace(base, covariance="sample"),
        "ewma_cov": replace(base, covariance="ewma"),
        "less_shrinkage": replace(base, shrinkage=0.35),
        "aversion_low": replace(base, aversion=4.0),
        "aversion_high": replace(base, aversion=18.0),
        "quarterly": replace(base, frequency="quarterly"),
        "expanding": replace(base, window=0),
        "short_rolling": replace(base, window=252),
    }
    rows, best, best_score = [], None, -np.inf
    for name, design in candidates.items():
        path, trades, _, _ = run_path(
            estimator, first, last, "robust", design, limits, execution, details=False
        )
        result = metrics(path, trades, execution.capital)
        score = result["sharpe"] if trades.cash_after_trade.iloc[0] == 0 else None
        rows.append({"candidate": name, **asdict(design), **result})
        if score is not None and score > best_score:
            best, best_score = name, score
    if best is None:
        best = "base"
    return candidates[best], pd.DataFrame(rows).assign(
        selected=lambda x: x.candidate.eq(best)
    )
