import json
import math
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad
from scipy.stats import t

from financial_risk_intelligence.market_risk.backtest import coverage, tail_diagnostics
from financial_risk_intelligence.market_risk.data import (
    FACTORS,
    annualized_return,
    compound_blocks,
    episodes,
    generate,
    load,
    performance,
    price_returns,
    simulate,
    validate_series,
    wealth,
)
from financial_risk_intelligence.market_risk.econometrics import (
    factor_regression,
    variance_update,
    volatility_path,
)
from financial_risk_intelligence.market_risk.report import forecast_risk, portfolios
from financial_risk_intelligence.market_risk.risk import (
    attribution,
    covariance,
    covariance_root,
    empirical_tail,
    ewma_variance,
    parametric_tail,
    simulate_returns,
    weights_array,
)
from financial_risk_intelligence.warehouse import connect


def test_price_returns_no_gap_and_geometric_compounding():
    index = pd.date_range("2020-01-31", periods=3, freq="ME")
    prices = pd.Series([100.0, 110.0, 99.0], index=index)
    result = price_returns(prices, "M")
    assert result.tolist() == pytest.approx([0.10, -0.10])
    assert price_returns(prices, "M", logarithmic=True).sum() == pytest.approx(
        math.log(0.99)
    )
    assert wealth(result).iloc[-1] == pytest.approx(0.99)
    assert annualized_return(result, "M") == pytest.approx(0.99**6 - 1)
    with pytest.raises(ValueError, match="off-calendar"):
        price_returns(prices.iloc[[0, 2]], "M")
    with pytest.raises(ValueError, match="positive"):
        price_returns(prices * 0, "M")
    with pytest.raises(ValueError, match="investable"):
        wealth(result, "factor_return")


@pytest.mark.parametrize("indices", [[1, 1, 2], [2, 1, 0], [0, 2]])
def test_return_frequency_duplicates_and_order(indices):
    series = pd.Series(
        0.01, index=pd.date_range("2010-01-01", periods=3, freq="B")[indices]
    )
    with pytest.raises(ValueError):
        validate_series(series, "B")


def test_drawdown_peak_trough_recovery():
    dates = pd.date_range("2000-01-03", periods=5, freq="B")
    series = pd.Series([0.20, -0.25, 1 / 3, -0.10, -0.10], index=dates)
    result = performance(series, "B", window=2)
    np.testing.assert_allclose(result.drawdown, [0, -0.25, 0, -0.10, -0.19], atol=1e-12)
    outcome = episodes(result.wealth)
    assert outcome.iloc[0].peak == dates[0] and outcome.iloc[0].trough == dates[1]
    assert (
        outcome.iloc[0].recovery == dates[2] and outcome.iloc[0].underwater_periods == 1
    )
    assert pd.isna(outcome.iloc[1].recovery) and outcome.iloc[1].underwater_periods == 2


def test_nonoverlapping_asset_compounding():
    dates = pd.date_range("2026-01-01", periods=5, freq="B")
    returns = pd.DataFrame(
        {"a": [0.2, -0.1, 0.3, -0.2, 0.8], "b": [-0.3, 0.4, 0.1, -0.2, 0.4]},
        index=dates,
    )
    blocks = compound_blocks(returns, 2)
    assert blocks.index.tolist() == [dates[1], dates[3]]
    np.testing.assert_allclose(blocks.to_numpy(), [[0.08, -0.02], [0.04, -0.12]])
    assert (blocks @ [0.5, 0.5]).tolist() == pytest.approx([0.03, -0.04])


def test_synthetic_reproducibility_and_isolation(tmp_path):
    config = {"days": 250, "assets": 4, "scenario": "clustered", "seed": 17}
    first = generate(tmp_path / "one", **config)
    assert first == generate(tmp_path / "two", **config)
    with connect(":memory:") as db:
        a, f, _, fingerprint = load(db, tmp_path / "one")
        b, g, _, second = load(db, tmp_path / "two")
        pd.testing.assert_frame_equal(a, b)
        pd.testing.assert_frame_equal(f, g)
        assert fingerprint == second and a.shape == (250, 4)
        assert "elevated" not in a and "variance_multiplier" not in f
        assert db.sql("select count(*) from market_simulation.states").fetchone() == (
            250,
        )
        assert db.sql("select count(*) from fact_factor_return").fetchone() == (0,)
    ordinary = simulate(250, 4, "normal", 17)[0]
    assert not np.array_equal(a.to_numpy(), ordinary.to_numpy())
    with pytest.raises(ValueError, match="dimensions"):
        simulate(200, 4, "normal", 0)


def test_covariance_correlation_and_euler_identity():
    a = np.array([[0.04, -0.02], [-0.02, 0.09]])
    w = [0.75, 0.25]
    outcome = attribution(a, w)
    assert outcome["portfolio_volatility"] == pytest.approx(np.sqrt(0.020625))
    assert sum(outcome["component"]) == pytest.approx(outcome["portfolio_volatility"])
    assert sum(outcome["risk_share"]) == pytest.approx(1)
    assert attribution(a, [0.9, 0.1])["component"][1] < 0
    for method in ["sample", "ewma", "ledoit_wolf"]:
        cov = covariance([[1.0, 2.0], [2.0, 3.0], [1.0, 0.0]], method)
        root = covariance_root(cov)
        np.testing.assert_allclose(root @ root, cov, atol=1e-12)
    with pytest.raises(ValueError, match="semidefinite"):
        covariance_root([[1, 2], [2, 1]])
    for invalid in [[0.5, 0.4], [-0.1, 1.1], [np.nan, 0.5]]:
        with pytest.raises(ValueError, match="weights"):
            weights_array(invalid, 2)


def test_exact_historical_and_normal_tail_conventions():
    assert empirical_tail([1, 4, 7, 10], 0.625) == pytest.approx((7, 9))
    assert empirical_tail([1, 4, 7, 10], 0.75) == pytest.approx((7, 10))
    assert empirical_tail([1, 7, 7, 10], 0.625) == pytest.approx((7, 9))
    assert parametric_tail(0.001, 0.02, 0.95) == pytest.approx(
        (0.03189707254, 0.04025425615)
    )
    with pytest.raises(ValueError):
        empirical_tail([np.nan], 0.95)
    with pytest.raises(ValueError, match="confidence"):
        empirical_tail([1], 1.0)


def test_student_tail_against_numerical_integral_and_correlated_simulation():
    df, confidence, sigma = 6, 0.99, 0.018
    scale = sigma * math.sqrt(4 / 6)
    var, es = parametric_tail(0, sigma, confidence, df)
    expected = quad(lambda x: x * t.pdf(x, df, scale=scale), var, np.inf)[0] / 0.01
    assert es == pytest.approx(expected, rel=1e-7)
    with pytest.raises(ValueError, match="finite variance"):
        parametric_tail(0, sigma, confidence, 2)
    cov = np.array([[0.0004, 0.0001], [0.0001, 0.000225]])
    w = np.array([0.6, 0.4])
    for degrees in (None, df):
        draws = simulate_returns(cov, 140000, 17, degrees)
        np.testing.assert_allclose(np.cov(draws.T), cov, rtol=0.04, atol=1e-6)
        vol = np.sqrt(w @ cov @ w)
        actual = empirical_tail(-draws @ w, confidence)
        assert actual == pytest.approx(
            parametric_tail(0, vol, confidence, degrees), rel=0.045
        )
    np.testing.assert_array_equal(
        simulate_returns(cov, 100, 9), simulate_returns(cov, 100, 9)
    )


def test_ewma_and_gjr_hand_steps():
    assert ewma_variance([0.2, -0.1], 0.01, 0.8) == pytest.approx(0.0148)
    coefficients = {"omega": 0.01, "alpha": 0.1, "beta": 0.7, "gamma": 0.1}
    assert variance_update(coefficients, 0.04, -0.20) == pytest.approx(0.046)
    assert variance_update(coefficients, 0.04, 0.20) == pytest.approx(0.042)


def test_factor_coefficients_recover_known_terms():
    rng = np.random.default_rng(11)
    index = pd.date_range("2000-01-03", periods=300, freq="B")
    factors = pd.DataFrame(
        rng.normal(0, 0.01, (300, 6)), index=index, columns=FACTORS
    ).assign(RF=0.0002)
    coefficients = np.array([1.2, -0.5, 0.4, 0.3, -0.2, 0.1])
    asset = factors[FACTORS] @ coefficients + 0.0007 + factors.RF
    result = factor_regression(asset, factors, "ff5_momentum", "B")
    np.testing.assert_allclose(result.estimate, np.r_[0.0007, coefficients], atol=1e-12)
    assert result.adjusted_r2.iloc[0] == pytest.approx(1)
    disrupted = factors.drop(index[35])
    with pytest.raises(ValueError):
        factor_regression(asset, disrupted, "ff5_momentum", "B")


def test_kupiec_christoffersen_independent_likelihoods():
    flags = [0, 0, 1, 1, 0, 0, 1, 0, 0, 0]
    result = coverage(flags, 0.90)
    # n00 = 4, n01 = 2, n10 = 2, n11 = 1. Pooled transition rate = 1/3.
    uc = 2 * math.log((0.3**3 * 0.7**7) / (0.1**3 * 0.9**7))
    assert (result["n00"], result["n01"], result["n10"], result["n11"]) == (4, 2, 2, 1)
    assert result["kupiec_lr"] == pytest.approx(uc)
    assert result["independence_lr"] == pytest.approx(0)
    assert result["conditional_lr"] == pytest.approx(uc)
    cluster = coverage([0, 0, 0, 1, 1, 1, 0, 0, 0], 0.9)
    restricted = (0.375**3) * (0.625**5)
    unrestricted = (0.2**1) * (0.8**4) * ((2 / 3) ** 2) * (1 / 3)
    assert cluster["independence_lr"] == pytest.approx(
        2 * math.log(unrestricted / restricted)
    )
    assert coverage([0] * 10, 0.95)["independence_p"] is None
    assert coverage([1] * 10, 0.95)["kupiec_lr"] == pytest.approx(-20 * math.log(0.05))
    assert coverage([], 0.95)["kupiec_p"] is None
    with pytest.raises(ValueError, match="binary"):
        coverage([0, np.nan], 0.95)


def test_es_joint_score_and_strict_equality():
    output = tail_diagnostics([0.0, 0.2, 0.4, 0.8], [0.4] * 4, [0.8] * 4, 0.75, 1)
    assert output["exceptions"] == 1
    assert output["mean_loss_on_exceptions"] == 0.8
    assert output["es_moment_mean"] == pytest.approx(0)
    assert output["fz0"] == pytest.approx(math.log(0.8))
    with pytest.raises(ValueError, match="incoherent"):
        tail_diagnostics([0.0], [0.4], [0.3], 0.75, 1)


def test_volatility_and_tail_forecasts_ignore_future_returns():
    returns = simulate(340, 2, "normal", 20)[0]
    weights = portfolios(returns.columns, None)
    nav = pd.DataFrame({name: returns @ w for name, w in weights.items()})
    mutated = returns.copy()
    mutated.iloc[290:] *= -2
    mutated_nav = pd.DataFrame({name: mutated @ w for name, w in weights.items()})

    def run(frame, series):
        vol = {}
        for name in weights:
            path, fits, _, _ = volatility_path(series[name], 250, 280, 250, 30)
            assert fits.date.iloc[0] == frame.index[280]
            path["fit_history_n"] = 250
            vol[name] = path
        risk, cov, _ = forecast_risk(
            frame,
            series,
            weights,
            vol,
            train_end=250,
            validation_end=280,
            window=250,
            draws=250,
            levels=[0.95],
            seed=17,
            notional=1e6,
        )
        return risk, cov, vol

    risk, cov, volatility = run(returns, nav)
    changed_risk, changed_cov, new_volatility = run(mutated, mutated_nav)
    same_day = returns.index[290]
    for base, changed, columns in [
        (risk, changed_risk, ["var", "es"]),
        (cov, changed_cov, ["variance"]),
    ]:
        pd.testing.assert_frame_equal(
            base.loc[base.date.le(same_day), columns],
            changed.loc[changed.date.le(same_day), columns],
        )
    for name in weights:
        pd.testing.assert_frame_equal(
            volatility[name].loc[:same_day], new_volatility[name].loc[:same_day]
        )
    _, parameters, _, _ = volatility_path(nav["equal"], 250, 280, 250, 30)
    flag = parameters[
        (parameters.model == "garch") & (parameters.date == returns.index[280])
    ].iloc[0]
    assert flag.status == "ok"
    original = volatility["equal"].garch.iloc[0]
    following = variance_update(flag.to_dict(), original, nav["equal"].iloc[280])
    assert volatility["equal"].garch.iloc[1] == pytest.approx(following)


def test_market_cli(tmp_path):
    profiles = tmp_path / "profiles.toml"
    profiles.write_text('[small]\ndays=720\nassets=2\nscenario="normal"\n')
    weights = tmp_path / "weights.json"
    weights.write_text('{"SYN01": 0.25, "SYN02": 0.75}')
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path), "OMP_NUM_THREADS": "2"}
    cli = [
        sys.executable,
        "-m",
        "financial_risk_intelligence.cli",
        "--database",
        str(tmp_path / "catalog.duckdb"),
    ]
    snap, report = tmp_path / "snapshot", tmp_path / "report"
    subprocess.run(
        cli
        + [
            "market-generate",
            "--profiles-config",
            str(profiles),
            "--snapshot",
            str(snap),
        ],
        env=env,
        check=True,
    )
    subprocess.run(
        cli
        + [
            "market-risk",
            "--snapshot",
            str(snap),
            "--report",
            str(report),
            "--train-days",
            "250",
            "--validation-days",
            "30",
            "--window",
            "0",
            "--horizon",
            "2",
            "--draws",
            "250",
            "--confidence",
            "0.95",
            "--weights",
            str(weights),
        ],
        env=env,
        check=True,
    )
    info = json.loads((report / "manifest.json").read_text())
    assert info["split"]["test_n"] == 80 and info["window"] == "expanding"
    assert info["horizon_trading_days"] == 2
    assert info["portfolio_weights"]["custom"] == [0.25, 0.75]
    forecasts = pd.read_parquet(report / "tail_forecasts.parquet")
    assert (forecasts.forecast_origin < forecasts.date).all()
    assert not forecasts.duplicated(["date", "portfolio", "model", "confidence"]).any()
    assert (
        forecasts.dropna(subset=["es"]).es >= forecasts.dropna(subset=["es"])["var"]
    ).all()
