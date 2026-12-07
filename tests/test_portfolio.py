import json
import os
import subprocess
import sys
from dataclasses import replace

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest

from financial_risk_intelligence.market_risk.data import FACTORS, generate, simulate
from financial_risk_intelligence.portfolio.optimize import (
    TOL,
    Allocation,
    Limits,
    Market,
    analytical_gmv,
    frontier,
)
from financial_risk_intelligence.portfolio.research import (
    Design,
    Estimator,
    Execution,
    expected_returns,
    metrics,
    rebalance,
    run_path,
    schedule,
)


@pytest.fixture
def market():
    return Market(
        ("A", "B"),
        np.array([0.01, 0.04]),
        np.diag([0.04, 0.09]),
        0.005,
        np.array([[-0.12, 0.0], [0.0, -0.12]] * 50),
        {"Mkt-RF": np.array([0.6, 1.6])},
    )


@pytest.mark.parametrize(
    "method,answer",
    [
        ("rolling", [2.0, 4.0]),
        ("historical", [1.0, 2.0]),
        ("ewma", [7 / 3, 14 / 3]),
        ("shrinkage", [2.75, 3.25]),
    ],
)
def test_expected_return_estimators(method, answer):
    values = np.array([[1.0, 2.0], [3.0, 6.0]])
    result = expected_returns(
        values, method, expanding=[[1.0, 2.0]], decay=0.5, shrinkage=0.75
    )
    np.testing.assert_allclose(result, answer)
    with pytest.raises(ValueError):
        expected_returns([[np.nan]], method)


def test_minimum_variance_and_mean_variance(market):
    gmv = Allocation(market).solve("gmv")
    assert gmv.status == "optimal"
    np.testing.assert_allclose(gmv.weights, [9 / 13, 4 / 13], atol=2e-6)
    np.testing.assert_allclose(analytical_gmv(market.covariance), [9 / 13, 4 / 13])
    assert gmv.objective == pytest.approx(0.04 * (9 / 13) ** 2 + 0.09 * (4 / 13) ** 2)
    result = Allocation(market).solve("markowitz", aversion=0.5)
    np.testing.assert_allclose(result.weights, [6 / 13, 7 / 13], atol=2e-6)
    assert result.objective == pytest.approx(
        0.5 * (0.04 * (6 / 13) ** 2 + 0.09 * (7 / 13) ** 2) - (0.01 * 6 + 0.04 * 7) / 13
    )
    bounded = Allocation(market, Limits(maximum=0.6)).solve("gmv")
    np.testing.assert_allclose(bounded.weights, [0.6, 0.4], atol=2e-6)


def test_frontier_target_and_maximum_risk(market):
    surface = frontier(market, Limits(maximum=0.8), points=7)
    assert all(r.weights is not None for _, r in surface)
    assert np.min(np.diff([r.estimated_variance for _, r in surface])) >= -1e-8
    assert surface[-1][1].estimated_return == pytest.approx(0.034, abs=2e-8)
    np.testing.assert_allclose(surface[-1][1].weights, [0.2, 0.8], atol=2e-6)
    result = Allocation(
        market, Limits(max_volatility=0.175, target_return=0.022)
    ).solve("sharpe")
    assert result.weights is not None
    assert result.estimated_volatility <= 0.175001
    assert result.estimated_return >= 0.021999


@pytest.mark.parametrize("mean", [[0.01, 0.04], [-0.02, -0.01]])
def test_sharpe_against_dense_grid(market, mean):
    m = replace(market, mean=np.array(mean))
    result = Allocation(m, Limits(maximum=0.85)).solve("sharpe")
    w = np.linspace(0.15, 0.85, 10001)
    grid = (w * (mean[0] - m.risk_free) + (1 - w) * (mean[1] - m.risk_free)) / np.sqrt(
        w**2 * 0.04 + (1 - w) ** 2 * 0.09
    )
    assert result.estimated_sharpe == pytest.approx(grid.max(), abs=1e-7)
    assert result.method == (
        "homogeneous_convex" if mean[0] > 0 else "nonpositive_excess_multiple_starts"
    )


def test_risk_budget_and_diversification(market):
    a = Allocation(market)
    for method in ("risk_parity", "diversification"):
        outcome = a.solve(method)
        np.testing.assert_allclose(outcome.weights, [0.6, 0.4], atol=2e-5)
    result = a.solve("risk_parity", budgets=[0.2, 0.8])
    np.testing.assert_allclose(result.weights, [3 / 7, 4 / 7], atol=2e-5)
    constrained = Allocation(market, Limits(asset_bounds={"A": (0.0, 0.4)})).solve(
        "risk_parity"
    )
    assert constrained.method == "constrained_risk_budget_local"
    np.testing.assert_allclose(constrained.weights, [0.4, 0.6], atol=2e-6)
    assert constrained.budget_deviation > 0.2


def test_cvar_scenario_objective(market):
    # In this fixture each outcome has 50% mass, so 95% ES is the worst loss.
    free = Allocation(market).solve("cvar")
    assert free.objective == pytest.approx(0.06, abs=1e-8)
    assert free.solver_objective_decimal == pytest.approx(0.06, abs=1e-8)
    targeted = Allocation(market, Limits(target_return=0.031)).solve("cvar")
    np.testing.assert_allclose(targeted.weights, [0.3, 0.7], atol=1e-7)
    assert targeted.objective == pytest.approx(0.084, abs=1e-8)
    assert (
        Allocation(market).solve("cvar", confidence=0.99).status == "insufficient_tail"
    )


def test_group_factor_and_turnover_constraints(market):
    limits = Limits(
        groups={"first": {"assets": ["A"], "min": 0.43, "max": 0.55}},
        factors={"Mkt-RF": {"target": 1.05, "tolerance": 0.03}},
        turnover=0.06,
    )
    previous = [0.50, 0.50]
    result = Allocation(market, limits, previous).solve("gmv")
    w = result.weights
    assert max(result.residuals.values()) <= TOL
    assert 0.43 - TOL <= w[0] <= 0.55 + TOL
    assert 0.5 * np.sum(np.abs(w - previous)) <= 0.06 + TOL
    assert 1.02 - TOL <= 0.6 * w[0] + 1.6 * w[1] <= 1.08 + TOL


def test_invalid_infeasible_and_solver_failure(market, monkeypatch):
    impossible = [
        Limits(minimum=0.6),
        Limits(target_return=0.07),
        Limits(factors={"Mkt-RF": {"min": 2.0}}),
        Limits(turnover=0.01, maximum=0.6),
    ]
    for bound in impossible:
        result = Allocation(market, bound, [0.9, 0.1]).solve("gmv")
        assert result.weights is None and result.status == "infeasible"
    with pytest.raises(ValueError, match="semidefinite"):
        Allocation(replace(market, covariance=np.array([[1.0, 2.0], [2.0, 1.0]])))
    with pytest.raises(ValueError, match="align"):
        Allocation(replace(market, mean=np.ones(3)))
    with pytest.raises(ValueError, match="nonempty"):
        Allocation(replace(market, assets=()))

    def failed(*args, **kwargs):
        raise cp.error.SolverError("fixture failure")

    monkeypatch.setattr(cp.Problem, "solve", failed)
    result = Allocation(market).solve("markowitz")
    assert (
        result.status == "solver_error"
        and result.weights is None
        and result.message == "fixture failure"
    )


def test_exact_costs_within_and_outside_initial_purchase():
    executed, gross, cost = rebalance([100.0, 0.0], [0.0, 1.0], 0.01)
    # Sell 100, buy 100 minus the cost charged on the sale and buy.
    dollar_buy = 99 / 1.01
    np.testing.assert_allclose(executed, [0.0, dollar_buy])
    assert gross == pytest.approx(100 + dollar_buy)
    assert cost == pytest.approx(100 - dollar_buy)
    invested, gross, fee = rebalance([0.0, 0.0], [0.5, 0.5], 0.01, cash=100.0)
    assert gross == pytest.approx(100 / 1.01)
    assert invested.sum() + fee == pytest.approx(100)
    assert rebalance([25.0, 75.0], [0.25, 0.75], 0.01)[-1] == 0


def test_drift_rebalancing_and_gross_net_metrics():
    days = pd.date_range("2000-01-03", periods=70, freq="B")
    returns = pd.DataFrame(0.0, index=days, columns=["A", "B"])
    returns.iloc[:60] = np.random.default_rng(14).normal(0, 0.01, size=(60, 2))
    returns.iloc[60, 0] = 0.2
    factors = pd.DataFrame(
        np.random.default_rng(12).normal(0, 0.01, size=(70, 6)),
        index=days,
        columns=FACTORS,
    ).assign(RF=0.0)
    estimator = Estimator(returns, factors)
    allocation = Design(frequency="2")
    execution = Execution(capital=100, cost_bps=100)
    path, trades, _, holdings = run_path(
        estimator, 60, 70, "equal", allocation, Limits(), execution
    )
    assert path.gross_return.iloc[0] == pytest.approx(0.1)
    assert path.net_return.iloc[0] == pytest.approx(1.1 / 1.01 - 1)
    assert path.value.iloc[1] == pytest.approx(110 / 1.01)
    assert holdings.query("date == @days[60] and asset == 'A'").closing_weight.iloc[
        0
    ] == pytest.approx(6 / 11)
    assert trades.target_one_way_turnover.iloc[1] == pytest.approx(0.5 / 11)
    result = metrics(path, trades, 100, path.net_return)
    assert result["gross_return"] == pytest.approx(0.1)
    assert result["net_return"] < result["gross_return"]
    assert result["information_ratio"] is None
    np.testing.assert_array_equal(
        schedule(days[:4], "initial"), [True, False, False, False]
    )
    np.testing.assert_array_equal(schedule(days[:4], "2"), [True, False, True, False])
    for frequency in ("monthly", "quarterly"):
        assert schedule(days, frequency)[0]


def test_cash_fallback_preserves_dates_and_conservation():
    returns, factors, _, _ = simulate(240, 3, "normal", 17)
    estimator = Estimator(returns, factors)
    design = Design(frequency="5")
    path, trades, _, _ = run_path(
        estimator,
        200,
        240,
        "gmv",
        design,
        Limits(minimum=0.5),
        Execution(capital=100, cost_bps=0),
    )
    assert len(path) == 40
    assert trades.fallback.all() and trades.status.eq("infeasible").all()
    assert path.value.eq(100).all() and path.net_return.eq(0).all()
    with pytest.raises(ValueError, match="cannot allocate"):
        run_path(
            estimator,
            200,
            240,
            "gmv",
            design,
            Limits(minimum=0.5),
            Execution(fallback="raise"),
        )
    returns.iloc[:] = 0
    equal, _, _, _ = run_path(
        estimator,
        200,
        240,
        "equal",
        design,
        Limits(),
        Execution(capital=100, cost_bps=0),
    )
    assert equal.value.tolist() == pytest.approx([100.0] * 40)


def test_future_returns_perturbation_and_benchmark_alignment():
    returns, factors, _, _ = simulate(260, 3, "clustered", 17)
    changed = returns.copy()
    changed.iloc[230:] *= -0.6
    plan = Design(mean="factor", covariance="factor", frequency="5")
    outcomes = []
    for panel in (returns, changed):
        estimator = Estimator(panel, factors)
        path, trades, forecast, _ = run_path(
            estimator,
            200,
            260,
            "factor_constrained",
            plan,
            Limits(factors={"Mkt-RF": {"max": 1.6}}),
            Execution(),
        )
        equal = run_path(
            estimator, 200, 260, "equal", plan, Limits(), Execution(), details=False
        )[0]
        assert path.index.equals(equal.index)
        assert (trades.history_through < trades.date).all()
        outcomes.append(forecast[forecast.date.le(panel.index[230])])
    pd.testing.assert_frame_equal(outcomes[0], outcomes[1], atol=1e-12, rtol=1e-10)


def test_portfolio_cli(tmp_path):
    snapshot, report = tmp_path / "snap", tmp_path / "report"
    generate(snapshot, days=250, assets=3, scenario="normal", seed=23)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "financial_risk_intelligence.cli",
            "--database",
            str(tmp_path / "cat.duckdb"),
            "portfolio-optimize",
            "--snapshot",
            str(snapshot),
            "--report",
            str(report),
            "--fixed-design",
            "--skip-robustness",
            "--strategies",
            "equal",
            "gmv",
            "cvar",
            "--rebalance",
            "quarterly",
        ],
        check=True,
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path), "OMP_NUM_THREADS": "2"},
    )
    manifest = json.loads((report / "manifest.json").read_text())
    assert manifest["split"]["test_days"] == 63
    assert manifest["solver"] == "CLARABEL"
    events = pd.read_csv(report / "optimization_events.csv")
    assert not events.fallback.any()
    positions = pd.read_parquet(report / "holdings.parquet")
    returns = pd.read_parquet(report / "daily_portfolios.parquet")
    grouped = positions.groupby(["date", "strategy"]).position_usd.sum()
    np.testing.assert_allclose(
        grouped, returns.set_index(["date", "strategy"]).value.sort_index()
    )
