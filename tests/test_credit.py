import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pandas.testing as pdt
import pytest

from financial_risk_intelligence.credit.cohorts import (
    feature_names,
    label,
    landmarks,
    partition,
    terminal_outcomes,
)
from financial_risk_intelligence.credit.finance import (
    amortized_openings,
    expected_cents,
    hazard_backtest,
    hazard_model,
    incidence,
    migration,
    portfolio,
    risk_sets,
)
from financial_risk_intelligence.credit.models import Scorecard, metrics, pd_experiment
from financial_risk_intelligence.synthetic import Profile, generate
from financial_risk_intelligence.warehouse import connect, load_synthetic


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory):
    path = tmp_path_factory.mktemp("credit") / "snapshot"
    generate(path, Profile(borrowers=350, loans=900, months=36, transactions=1000))
    return path


def test_cutoff_perturbation(snapshot):
    with connect(":memory:") as db:
        load_synthetic(db, snapshot)
        cutoff = "2016-01-01"
        orig = landmarks(db, "origination", cutoff)
        beh = landmarks(db, "behavioral", cutoff, 1)
        db.execute("""
            create table modified as
            select * replace (
                case when performance_date > date '2016-01-01'
                    then 999999999 else ending_principal_cents end as ending_principal_cents,
                case when performance_date > date '2016-01-01'
                    then 180 else days_past_due end as days_past_due,
                case when performance_date > date '2016-01-01'
                    then 0 else actual_payment_cents end as actual_payment_cents
            ) from research.loan_performance;
            create or replace view research.loan_performance as select * from modified;
            drop view simulation.credit_truth cascade;
        """)
        pdt.assert_frame_equal(orig, landmarks(db, "origination", cutoff))
        pdt.assert_frame_equal(beh, landmarks(db, "behavioral", cutoff, 1))
        assert len(orig) and len(beh)
        assert orig.cutoff.eq(orig.origination_date).all()
        assert beh.cutoff.gt(beh.origination_date).all()
        assert beh.cutoff.lt(beh.maturity_date).all()
        assert beh.balance_cents.gt(0).all()
        for cohort, frame in [("origination", orig), ("behavioral", beh)]:
            names = feature_names(cohort)
            assert set(names) <= set(frame)
            assert not set(names) & {
                "latent_distress",
                "miss_probability",
                "loan_id",
                "borrower_id",
                "status",
                "event",
                "chargeoff_cents",
                "recovery_cents",
                "default_event",
            }
        assert "days_past_due" not in feature_names("origination")


def test_forwards_and_recovery_accounting():
    scoring = pd.DataFrame(
        {
            "loan_id": range(1, 6),
            "cutoff": pd.to_datetime(["2015-01-01"] * 4 + ["2015-08-01"]),
        }
    )
    outcomes = pd.DataFrame(
        [
            (1, "2015-04-01", "defaulted", 1000, 1000, 250),
            (2, "2015-05-01", "defaulted", 1200, 1200, 0),
            (3, "2015-02-01", "prepaid", None, None, None),
            (4, "2015-03-01", "defaulted", 500, 500, 0),
            (5, "2015-09-01", "defaulted", 100, 100, 0),
        ],
        columns=[
            "loan_id",
            "event_date",
            "event",
            "ead_cents",
            "chargeoff_cents",
            "recovery_cents",
        ],
    )
    outcomes.event_date = pd.to_datetime(outcomes.event_date)
    labeled = label(scoring, outcomes, 3, pd.Timestamp("2015-11-01"))
    assert labeled.default.tolist() == [1, 0, 0, 1, 1]
    assert labeled.observed_months.tolist() == [3, 3, 1, 2, 1]
    assert labeled.loss_cents.iloc[[0, 3]].tolist() == [750, 500]
    assert labeled.lgd.iloc[[0, 3]].tolist() == [0.75, 1]
    assert pd.isna(labeled.lgd.iloc[4])
    assert not labeled.mature.iloc[4]
    assert not labeled.censored.iloc[4]
    censored = label(scoring, outcomes.iloc[:-1], 3, pd.Timestamp("2015-10-01"))
    assert pd.isna(censored.default.iloc[4])
    assert censored.observed_months.iloc[4] == 1
    assert censored.censored.iloc[4]
    outcomes.loc[0, "recovery_cents"] = 1001
    with pytest.raises(ValueError, match="accounting"):
        label(scoring, outcomes, 3, pd.Timestamp("2015-11-01"))


def test_end_of_recovery_window(snapshot):
    with connect(":memory:") as db:
        load_synthetic(db, snapshot)
        event = db.execute("""
            select loan_id, performance_date
            from research.loan_performance
            where default_event and performance_date < date '2016-01-01'
            limit 1
        """).fetchone()
        db.execute("""
            create table recovery_fixture(loan_id bigint, recovery_date date, recovery_cents bigint);
            create or replace view fact_recovery as select * from recovery_fixture
        """)
        loan, date = event
        for lag, amount in [(0, 100), (1, 200), (6, 300), (7, 400)]:
            db.execute(
                "insert into recovery_fixture select ?, ?::date + ? * interval '1 month', ?",
                [loan, date, lag, amount],
            )
        end = terminal_outcomes(db).set_index("loan_id").loc[loan]
        assert end.recovery_cents == 500
        assert end.ead_cents == end.chargeoff_cents > 500


def test_purge_and_invalid_horizon():
    rows = pd.DataFrame(
        {
            "cutoff": pd.to_datetime(
                ["2015-01-01", "2015-02-01", "2015-03-01", "2015-06-01", "2015-07-01"]
            ),
            "horizon_end": pd.to_datetime(
                ["2015-02-01", "2015-03-01", "2015-04-01", "2015-07-01", "2015-08-01"]
            ),
            "mature": [True, True, True, True, False],
        }
    )
    boundaries = pd.to_datetime(["2015-03-01", "2015-06-01", "2015-09-01"])
    parts = partition(rows, boundaries)
    assert {k: v.index.tolist() for k, v in parts.items()} == {
        "train": [0],
        "validation": [2],
        "test": [3],
    }
    with pytest.raises(ValueError, match="positive"):
        label(rows, pd.DataFrame(), 0, boundaries[-1])


def test_scorecard_and_training_only_preprocessing():
    n = 160
    train = pd.DataFrame(
        {
            "product": ["auto", "personal"] * (n // 2),
            "score": np.arange(n, dtype=float),
            "default": [int(i % 5 == 0 or i < 20) for i in range(n)],
        }
    )
    train.loc[0, "score"] = np.nan
    validation = train.copy()
    validation["score"] += 10000
    validation["cutoff"] = pd.to_datetime(["2017-01-01"] * 80 + ["2017-02-01"] * 80)
    names = ["product", "score"]
    models, predict, meta = pd_experiment(train, validation, names, 127)
    assert meta["tuning_end"] < meta["calibration_start"]
    assert meta["tuning_count"] == meta["calibration_count"] == 80
    numeric = models["ridge_logistic"].steps[0][1].named_transformers_["numeric"]
    assert numeric.steps[0][1].statistics_[0] == 80
    card = models["scorecard"]
    points = card.points(train[names]).sum(axis=1)
    np.testing.assert_allclose(
        card.pd_from_score(points), card.predict_proba(train[names])[:, 1]
    )
    assert card.pd_from_score(600) == pytest.approx(1 / 21)
    assert card.pd_from_score(650) == pytest.approx(1 / 41)
    assert np.all(np.diff(card.pd_from_score(np.arange(400, 800))) < 0)
    predictions = predict(validation)
    assert all(
        np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all()
        for p in predictions.values()
    )
    assert metrics([0, 0], [0.01, 0.01])["roc_auc"] is None
    assert metrics([], []) == {"n": 0}
    with pytest.raises(ValueError, match="both training classes"):
        pd_experiment(train.assign(default=0), validation, names, 127)
    assert isinstance(card, Scorecard)


def test_competing_incidence_and_censoring():
    rows = pd.DataFrame(
        {
            "observed_months": [1, 1, 1, 2, 2, 2],
            "event": ["defaulted", "prepaid", None, "defaulted", "paid", None],
            "censored": [False, False, True, False, False, False],
            "product": ["auto"] * 6,
        }
    )
    counts = risk_sets(rows, 2)
    assert counts.at_risk.tolist() == [6, 3]
    assert counts.censored.tolist() == [1, 0]
    result = incidence(counts)
    assert result.cif_defaulted.tolist() == pytest.approx(
        [1 / 6, 1 / 6 + (4 / 6) * (1 / 3)]
    )
    assert result.default_km_competitors_censored.iloc[-1] == pytest.approx(
        (5 / 6) * (2 / 3)
    )
    assert result.event_free_survival.iloc[-1] == pytest.approx(2 / 9)
    result = hazard_backtest(rows, hazard_model(rows, 2), 2)
    assert result.censor_survival_before.tolist() == pytest.approx([1, 0.75])
    assert result.ipcw_brier.between(0, 1).all()


def test_amortization_and_portfolio():
    schedule = pd.DataFrame(
        {
            "balance_cents": [1000, 900],
            "annual_rate_decimal": [0.12, 0],
            "scheduled_payment_cents": [310, 300],
            "remaining_term": [3, 1],
        }
    )
    assert [p.tolist() for p in amortized_openings(schedule, 4)] == [
        [1000, 900],
        [700, 0],
        [397, 0],
        [0, 0],
    ]
    assert expected_cents([0.5, 0.5], [1, 1], [5, 7]).tolist() == [2, 4]
    with pytest.raises(ValueError, match="expected-loss"):
        expected_cents([1.1], [0.35], [100])
    rows = schedule.assign(
        cutoff=pd.Timestamp("2018-01-01"),
        loan_id=[1, 2],
        currency="USD",
        product=["auto", "mortgage"],
        pd=[0.10, 0.20],
        lgd=[0.40, 0.50],
        ead_cents=[900, 800],
        direct_ecl_cents=[30, 70],
        realized_loss_cents=[0, 100],
    )
    summary = portfolio(rows)
    total = summary[summary.segment.eq("all")].iloc[0]
    assert total.ecl_cents == 116 and total.realized_loss_cents == 100
    assert total.loss_rate == pytest.approx(116 / 1900)
    assert total.weighted_pd == pytest.approx(280 / 1900)
    with pytest.raises(ValueError, match="unique USD"):
        portfolio(pd.concat([rows, rows]))


def test_migration_denominator(snapshot):
    with connect(":memory:") as db:
        load_synthetic(db, snapshot)
        result = migration(db)
        overall = result[result["product"].eq("all") & result.vintage.eq("all")]
        expected = db.execute("""
            select count(*) - count(distinct loan_id) from research.loan_performance
        """).fetchone()[0]
        assert overall.transitions.sum() == expected
        assert not overall.constructed.any()
        measured = (
            overall[overall.denominator.gt(0)].groupby("from_state").probability.sum()
        )
        assert np.allclose(measured, 1)
        assert (
            overall.loc[overall.from_state.eq("defaulted"), "probability"].isna().all()
        )


def test_cli(snapshot, tmp_path):
    output = tmp_path / "results"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "financial_risk_intelligence.cli",
            "--database",
            str(tmp_path / "catalog.duckdb"),
            "credit",
            "--snapshot",
            str(snapshot),
            "--report",
            str(output),
            "--horizon",
            "6",
            "--boundaries",
            "2016-01-01",
            "2016-12-01",
            "2018-01-01",
        ],
        check=True,
        env={**os.environ, "XDG_CACHE_HOME": str(tmp_path)},
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["counts"]["dim_loan"] == 900
    for cohort in ("origination", "behavioral"):
        assert manifest["cohorts"][cohort]["test"]["defaults"] > 0
        scores = pd.read_parquet(output / cohort / "scores.parquet")
        assert not scores.duplicated(["loan_id", "cutoff"]).any()
        assert scores.pd.between(0, 1).all()
