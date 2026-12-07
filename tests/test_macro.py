import json
import math
import os
import subprocess
import sys

import httpx
import numpy as np
import pandas as pd
import pytest

from financial_risk_intelligence.macro.classification import (
    exante_features,
    linked_credit,
    onset_labels,
    splits,
)
from financial_risk_intelligence.macro.data import (
    VARS,
    generate,
    load,
    mixed_panel,
    observations,
    transform,
)
from financial_risk_intelligence.macro.forecast import (
    fit_var,
    observed_panel,
    univariate,
)
from financial_risk_intelligence.macro.government import (
    bounded_get,
    parse_bls,
    parse_g17,
    parse_treasury,
)
from financial_risk_intelligence.macro.stress import (
    bond,
    bond_shocks,
    credit_projection,
    curve_analytics,
    market_projection,
    scenarios,
    stressed_moments,
)
from financial_risk_intelligence.portfolio.optimize import Market
from financial_risk_intelligence.warehouse import connect


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory):
    path = tmp_path_factory.mktemp("macro") / "snapshot"
    generate(path, 300, 127)
    return path


def test_bls_native_units_and_missing_values():
    key = "LNS14000000"
    data = [
        {"year": "2025", "period": f"M{i:02}", "value": "4.2" if i != 10 else "-"}
        for i in range(1, 13)
    ]
    body = {
        "status": "REQUEST_SUCCEEDED",
        "message": [],
        "Results": {"series": [{"seriesID": key, "data": data}]},
    }
    parsed = parse_bls(body, key, 2025, 2025)
    assert parsed.value.iloc[0] == 4.2
    assert np.isnan(parsed.value.iloc[9]) and len(parsed) == 12
    assert parsed.available_on.isna().all()
    data.append(data[0])
    with pytest.raises(ValueError, match="duplicate"):
        parse_bls(body, key, 2025, 2025)
    with pytest.raises(ValueError, match="failure"):
        parse_bls({"status": "REQUEST_FAILED"}, key, 2025, 2025)


def test_treasury_basis_and_board_csv():
    csv = b"Date,3 Mo,2 Yr,10 Yr\n12/30/2024,4.25,4.00,4.50\n"
    yields = parse_treasury(csv, 2024)
    assert yields.set_index("series").loc["ust_3m", "value"] == 4.25
    assert yields.query("series == 'ust_30y'").value.isna().all()
    with pytest.raises(ValueError, match="dates"):
        parse_treasury(csv, 2023)
    header = "INDICATOR,INDICATOR Name,Base_Per," + ",".join(
        f"2025-{i:02}" for i in range(1, 13)
    )
    rows = ["FREQ,M", header]
    for name in ("AIP_SA_IX", "AIP_IX"):
        rows.append(f"{name},Index,2022," + ",".join(["101.2"] * 12))
    values, meta = parse_g17("\n".join(rows).encode(), 2025, 2025)
    assert len(values) == 24 and values.value.iloc[0] == 101.2
    assert meta[0][3] == "index_2022_100"


def test_provider_http_failures_are_explicit():
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(429))
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            bounded_get(client, "https://api.bls.gov/example")
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"z" * 2_000_001)
        )
    ) as client:
        with pytest.raises(ValueError, match="megabytes"):
            bounded_get(client, "https://api.bls.gov/example")


def test_transformations_from_known_values():
    dates = pd.date_range("2020-03-31", periods=5, freq="QE")
    x = pd.Series([100.0, 101.0, 102.0, 103.0, 104.0], index=dates)
    assert transform(x, "Q", "annualized_quarter").iloc[1] == pytest.approx(1.01**4 - 1)
    assert transform(x, "Q", "yoy").iloc[4] == pytest.approx(0.04)
    assert transform(x, "Q", "log").iloc[1] == pytest.approx(math.log(1.01))
    monthly = pd.Series(
        [0.025, 0.030], index=pd.date_range("2020-01-31", periods=2, freq="ME")
    )
    assert transform(monthly, "M", "pp").iloc[1] == pytest.approx(0.5)
    assert transform(monthly, "M", "bp").iloc[1] == pytest.approx(50)
    with pytest.raises(ValueError, match="incompatible"):
        transform(monthly, "M", "annualized_quarter")
    assert np.isnan(transform(x.iloc[[0, 2]], "Q", "growth").iloc[-1])


def test_mixed_frequency_release_and_revision():
    dates = pd.to_datetime(["2020-03-31"])
    first = observations(
        "GDP", dates, [100], publication=pd.to_datetime(["2020-04-28"]), release_no=1
    )
    revised = observations(
        "GDP",
        dates,
        [102],
        publication=pd.to_datetime(["2020-04-28"]),
        revision=pd.to_datetime(["2020-07-28"]),
        release_no=2,
    )
    monthly = observations(
        "CPI", dates, [120], publication=pd.to_datetime(["2020-04-12"]), release_no=1
    )
    rows = pd.concat([first, revised, monthly])
    origins = pd.to_datetime(["2020-04-28", "2020-04-29", "2020-07-29"])
    features = mixed_panel(rows, origins, ["GDP", "CPI"])
    assert np.isnan(features.GDP.iloc[0])
    assert features.GDP.iloc[1:].tolist() == [100, 102]
    assert features.CPI.tolist() == [120, 120, 120]
    changed = rows.assign(value=rows.value.where(rows.available_on.le(origins[1]), 999))
    pd.testing.assert_frame_equal(
        mixed_panel(changed, origins[:2], ["GDP", "CPI"]), features.iloc[:2]
    )


def test_snapshot_reproducibility_vintage_and_checksum(snapshot, tmp_path):
    repeat = tmp_path / "same"
    second = generate(repeat, 300, 127)
    assert json.loads((snapshot / "manifest.json").read_text()) == second
    with connect(":memory:") as db:
        data = load(db, snapshot, "synthetic_macro")
        first = data.targets("first").query("series == 'growth'").iloc[10]
        final = data.targets("final").query("series == 'growth'").iloc[10]
        assert first.value != final.value
        assert (final.available_on - first.available_on).days == 180
        previous = data.asof(first.available_on)
        assert (
            previous.query(
                "series == 'growth' and observation == @first.observation"
            ).value.iloc[0]
            == first.value
        )
        early = observed_panel(data, pd.Timestamp("1975-01-31"))
        db.execute(
            "update macro.observations set value = 900 where available_on > date '1975-01-31'"
        )
        pd.testing.assert_frame_equal(
            early, observed_panel(data, pd.Timestamp("1975-01-31"))
        )
        p = repeat / "observations.parquet"
        p.write_bytes(p.read_bytes() + b"x")
        with pytest.raises(ValueError, match="checksum"):
            load(db, repeat, "synthetic_macro")


def test_arima_and_var_stability_and_reference_forecast():
    rng = np.random.default_rng(97)
    x = np.empty(150)
    x[0] = 0
    for i in range(1, len(x)):
        x[i] = 0.65 * x[i - 1] + rng.normal(0, 0.01)
    mean, details = univariate(x, "arima_100", 12, [1, 3])
    assert details["parameters"]["ar.L1"] == pytest.approx(0.65, abs=0.16)
    assert np.all(mean[:, 1] < mean[:, 0]) and np.all(mean[:, 2] > mean[:, 0])
    frame = pd.DataFrame(
        {"one": x, "two": rng.normal(size=len(x))},
        index=pd.date_range("2000-01-31", periods=len(x), freq="ME"),
    )
    fit = fit_var(frame, 1)
    expected = fit.intercept + fit.coefs[0] @ frame.iloc[-1].to_numpy()
    np.testing.assert_allclose(fit.forecast(frame.to_numpy()[-1:], 1)[0], expected)
    trend = pd.DataFrame(
        {
            "one": 1.03 ** np.arange(150) + rng.normal(0, 0.0001, 150),
            "two": rng.normal(size=150),
        },
        index=frame.index,
    )
    with pytest.raises(ValueError, match="unstable"):
        fit_var(trend, 1)


def test_recession_onset_purges_immature_labels():
    dates = pd.date_range("2020-01-31", periods=8, freq="ME")
    regime = pd.Series([0, 0, 1, 1, 0, 0, 1, 0], index=dates)
    labels, onsets, maturity = onset_labels(regime, 2, dates[-1])
    assert onsets.sum() == 2 and labels.iloc[0] == 1 and labels.iloc[2] == 0
    assert pd.isna(labels.iloc[-1])
    groups = splits(
        pd.Series(dates, index=dates), maturity, dates[-1], dates[4], dates[6]
    )
    assert not groups["train"].loc[dates[1]]
    assert not groups["test"].iloc[-1]


def test_yield_curve_and_duration_finite_differences():
    dates = pd.date_range("2000-01-31", periods=6, freq="ME")
    yields = pd.DataFrame(
        {
            "3m": [0.02] * 6,
            "2y": [0.03] * 6,
            "10y": [0.04, 0.019, 0.018, 0.021, 0.022, 0.018],
        },
        index=dates,
    )
    curve, _ = curve_analytics(yields, dates[-1])
    assert curve["10y_2y_bp"].iloc[0] == pytest.approx(100)
    assert curve["10y_3m_bp_inversion_streak"].tolist() == [0, 1, 2, 0, 0, 1]
    base = bond(1000, 0.04, 2, 2, 0.04)
    assert base["price"] == pytest.approx(1000)
    expected = (
        sum(n * v / 2 / 1.02**n for n, v in enumerate([20, 20, 20, 1020], 1)) / 1000
    )
    assert base["macaulay"] == pytest.approx(expected) and base[
        "modified"
    ] == pytest.approx(expected / 1.02)
    up, down = [
        bond(1000, 0.04, 2, 2, 0.04 + move)["price"] for move in (0.0001, -0.0001)
    ]
    assert base["dv01"] == pytest.approx((down - up) / 2, rel=1e-6)
    assert base["convexity"] == pytest.approx(
        (up + down - 2000) / (1000 * 0.0001**2), rel=1e-6
    )
    assert bond_shocks(0.04).exact_change.iloc[0] > 0


def test_scenario_covariance_domains_and_reproducibility(snapshot):
    with connect(":memory:") as db:
        s = load(db, snapshot, "synthetic_macro")
        origin = pd.Timestamp("1989-05-31")
        rows = s.asof(origin)
        levels = (
            rows[rows.series.isin(VARS)]
            .pivot(index="observation", columns="series", values="value")[VARS]
            .dropna()
        )
        a, b = [scenarios(levels, origin, 6, 60, 127) for _ in range(2)]
        np.testing.assert_array_equal(a.draws["recession"], b.draws["recession"])
        assert a.dates[0] == pd.Timestamp("1989-06-30")
        assert np.linalg.eigvalsh(a.metadata["innovation_covariance"]).min() > 0
        assert a.draws["severe_adverse"][:, :, 2].min() >= 0.005
        assert (
            a.deterministic["severe_adverse"][:, 0].mean()
            < a.deterministic["baseline"][:, 0].mean()
        )


def test_credit_marginal_allocation_and_rounded_loss():
    rows = pd.DataFrame(
        {
            "loan_id": [1],
            "product": ["auto"],
            "balance_cents": [10000],
            "remaining_term": [2],
            "annual_rate_decimal": [0.0],
            "scheduled_payment_cents": [5000],
            "days_past_due": [0],
        }
    )
    component = pd.DataFrame(
        {"hazard_defaulted": [0.12, 0.12], "hazard_prepaid": [0.1, 0.1]}
    )
    hud = {"all": component}
    base = np.zeros((2, 6))
    result = credit_projection(rows, hud, np.array([0.5]), base, base).iloc[0]
    alive = 1 - 0.12 - 0.88 * 0.1
    assert result.pd == pytest.approx(0.12 + alive * 0.12)
    assert result.ecl_cents == round(0.12 * 10000 * 0.5 + alive * 0.12 * 5000 * 0.5)
    assert result.open_probability == 0
    np.testing.assert_allclose(
        result.pd + result.prepay_probability + result.paid_probability, 1
    )
    stressed = base.copy()
    stressed[:, 2] = 0.04
    adverse = credit_projection(rows, hud, np.array([0.5]), stressed, base).iloc[0]
    assert adverse.ecl_cents > result.ecl_cents
    assert 0 <= adverse.lgd <= 1 and adverse.ead_cents <= adverse.balance_cents


def test_market_compounding_covariance_and_separate_loss_components():
    assets = ("X1", "X2")
    betas = dict.fromkeys(
        ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom"], np.array([1.0, 0.5])
    )
    market = Market(
        assets,
        np.array([0.01, 0.01]) / 21,
        np.diag([0.0001, 0.0004]),
        0.0,
        np.zeros((50, 2)),
        betas,
    )
    baseline = np.zeros((2, 6))
    zeros = np.zeros((50, 2, 2))
    measures, attributions, _ = market_projection(
        market, {"eq": np.array([0.5, 0.5])}, baseline, baseline, zeros, 100
    )
    np.testing.assert_allclose(measures.scenario_loss_usd, 100 * (1 - 1.01**2))
    np.testing.assert_allclose(
        measures.scenario_loss_usd, measures.horizon_mc_var95_usd
    )
    for _, sub in attributions.groupby("kind"):
        assert sub.contribution_usd.sum() == pytest.approx(
            measures.scenario_loss_usd.iloc[0]
        )
    assert "credit_ecl_cents" not in measures
    delta = np.array([0.0, 0.0, 0.03, 0.0, 0.04, 0.0])
    stressed = stressed_moments(market, delta)[1]
    assert np.linalg.eigvalsh(stressed).min() > 0 and stressed[0, 1] > 0
    with pytest.raises(ValueError, match="dimensions"):
        market_projection(
            market,
            {"eq": np.array([0.5, 0.5])},
            baseline,
            baseline,
            zeros[:, :1, :],
            100,
        )


def test_linked_credit_exante_and_paired_outcomes(snapshot):
    with connect(":memory:") as db:
        data = load(db, snapshot, "synthetic_macro")
        truth = (
            db.sql("select * from macro_simulation.outcomes order by observation")
            .df()
            .set_index("observation")
        )
        features = exante_features(data, truth.index)
        assert (
            "recession" not in features
            and features.growth.iloc[0] != features.growth.iloc[0]
        )
        results, scores, paired = linked_credit(data, truth, 127, loans_per_month=18)
        assert len(scores) and paired["adverse_defaults"] > paired["baseline_defaults"]
        assert results.query("split == 'test'").loss_mature_n.gt(0).all()


def test_macro_cli_and_legacy_entry_points(tmp_path):
    snapshot = tmp_path / "macro"
    cli = [sys.executable, "-m", "financial_risk_intelligence.cli"]
    result = subprocess.run(
        cli + ["macro-generate", "--snapshot", str(snapshot)],
        check=True,
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path)},
    )
    assert result.returncode == 0
    with connect(":memory:") as db:
        saved = load(db, snapshot, "synthetic_macro")
        assert not saved.asof(pd.Timestamp("1970-01-31")).empty
    for command in (
        "macro-forecast",
        "stress-test",
        "portfolio-optimize",
        "credit",
        "market-risk",
    ):
        assert subprocess.run(
            cli + [command, "--help"], capture_output=True, check=True
        ).stdout
