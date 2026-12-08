import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from financial_risk_intelligence.anomaly.evaluation import (
    capacities,
    fixed_threshold,
    metrics,
    ranked,
)
from financial_risk_intelligence.anomaly.features import (
    INPUTS,
    NUMERIC,
    SCHEMA,
    build,
    read_features,
)
from financial_risk_intelligence.anomaly.inference import inference
from financial_risk_intelligence.anomaly.lifecycle import Store, dump, lineage, versions
from financial_risk_intelligence.anomaly.models import (
    artifact,
    encode,
    explain,
    fit_encoder,
    fit_model,
    fit_rules,
    portable_score,
    raw_score,
    rules,
    validate_artifact,
)
from financial_risk_intelligence.anomaly.monitor import (
    controlled,
    measures,
    monitor,
    psi,
)
from financial_risk_intelligence.anomaly.simulation import balance, generate
from financial_risk_intelligence.synthetic import write_part
from financial_risk_intelligence.warehouse import verified_manifest


def transactions(path, future=200, bad=False):
    times = pd.to_datetime(
        [
            "2015-01-01T10:00:00",
            "2015-01-01T10:04:00",
            "2015-01-01T10:04:00",
            "2015-01-01T10:15:00",
            "2015-01-01T10:02:00",
        ]
    )
    ids = np.arange(5)
    borrowers = np.array([0, 0, 0, 0, 1])
    amount = np.array([100, 100, 110, future, 200])
    credit = np.array([False, False, False, True, False])
    values = balance(ids, borrowers, times.astype("int64").to_numpy(), amount, credit)
    if bad:
        values[2] += 1
    path.mkdir()
    events = write_part(
        path,
        "fact_financial_transaction",
        0,
        {
            "transaction_id": ids,
            "borrower_id": borrowers,
            "timestamp": times,
            "amount_cents": amount,
            "direction": np.where(credit, "credit", "debit"),
            "category": "retail",
            "merchant_category": "retail",
            "channel": "card",
            "region": "South",
            "balance_after_cents": values,
            "currency": "USD",
        },
    )
    truth = write_part(
        path,
        "transaction_truth",
        0,
        {"transaction_id": ids, "scenario": "ordinary", "severity": "ordinary"},
    )
    dump(
        path / "manifest.json",
        {
            "classification": "synthetic_anomaly",
            "currency": "USD",
            "money_unit": "cent",
            "config": {"transactions": 5},
            "files": [events, truth],
        },
    )
    return path


def frame(root):
    _, _, paths = read_features(root)
    return pd.read_parquet(paths[0]).set_index("transaction_id").sort_index()


def test_features_at_simultaneous_events_and_booked_balances(tmp_path):
    source = transactions(tmp_path / "source")
    output = tmp_path / "features"
    info = build(source, output)
    rows = frame(output)
    assert info["rows"] == 5 and info["schema"] == SCHEMA
    assert set(INPUTS).isdisjoint(
        {"scenario", "severity", "transaction_id", "borrower_id"}
    )
    assert rows.loc[0, "prior_count"] == 0 and np.isnan(rows.loc[0, "prior_log_avg"])
    assert rows.loc[1, "prior_count"] == rows.loc[2, "prior_count"] == 1
    assert rows.loc[1, "velocity_5m"] == rows.loc[2, "velocity_5m"] == 1
    assert (
        rows.loc[1, "exact_matches_24h"] == 1 and rows.loc[2, "exact_matches_24h"] == 0
    )
    assert rows.loc[1, "market_velocity"] == 2
    assert np.expm1(rows.loc[2, "balance_before_signed_log"]) == pytest.approx(499800)
    assert np.expm1(rows.loc[2, "balance_after_signed_log"]) == pytest.approx(499690)
    assert rows.loc[3, "prior_count"] == 3 and rows.loc[3, "velocity_5m"] == 0


def test_future_events_do_not_change_earlier_features_or_scores(tmp_path):
    for name, amount in [("original", 200), ("perturbed", 900_000)]:
        build(transactions(tmp_path / name, amount), tmp_path / (name + "-features"))
    a, b = (frame(tmp_path / (n + "-features")) for n in ("original", "perturbed"))
    pd.testing.assert_frame_equal(a.drop(index=3), b.drop(index=3), check_exact=True)
    train = a.drop(index=3)
    model = {"name": "stat_context", "rules": fit_rules(train)}
    np.testing.assert_array_equal(
        raw_score(model, train), raw_score(model, b.drop(index=3))
    )
    build(tmp_path / "original", tmp_path / "repeat")
    assert (
        read_features(tmp_path / "original-features")[1]
        == read_features(tmp_path / "repeat")[1]
    )


def test_bad_ledger_and_feature_allowlist(tmp_path):
    with pytest.raises(ValueError, match="balance"):
        build(transactions(tmp_path / "bad", bad=True), tmp_path / "bad-features")
    path = tmp_path / "features"
    result = build(transactions(tmp_path / "raw"), path)
    result["inputs"] = [*result["inputs"], "scenario"]
    dump(path / "manifest.json", result)
    with pytest.raises(ValueError, match="registry"):
        read_features(path)


def test_enhanced_generation_checksum_ledger_and_drift(tmp_path):
    cfg = {"borrowers": 100, "transactions": 2400, "months": 36, "seed": 21}
    first, second = [tmp_path / key for key in ("one", "two")]
    for p in (first, second):
        generate(p, **cfg)
    a, fa = verified_manifest(first, "synthetic_anomaly")
    _, fb = verified_manifest(second, "synthetic_anomaly")
    assert fa == fb and a["config"]["seed"] == 21
    original = pd.read_parquet(first / "fact_financial_transaction/00000.parquet")
    y = pd.read_parquet(first / "transaction_truth/00000.parquet")
    assert y.scenario.ne("ordinary").sum() == 24
    assert y.scenario.nunique() == 7 and "luxury" in original.category.to_numpy()
    shifted = tmp_path / "shift"
    controlled(first, shifted, seed=8, since="2017-03-01")
    build(shifted, tmp_path / "shift-features")
    z = pd.read_parquet(shifted / "transaction_truth/00000.parquet")
    assert len(z) > len(y) and z.scenario.eq("rapid_reversal").any()
    events = pd.read_parquet(shifted / "fact_financial_transaction/00000.parquet")
    earlier = events[events.timestamp.lt(pd.Timestamp("2017-03-01"))].sort_values(
        "transaction_id"
    )
    expected = original[original.timestamp.lt(pd.Timestamp("2017-03-01"))].sort_values(
        "transaction_id"
    )
    pd.testing.assert_frame_equal(
        earlier.reset_index(drop=True),
        expected.reset_index(drop=True),
        check_dtype=False,
    )


def test_rules_and_encoded_novel_categories():
    rows = pd.DataFrame({name: [1.0, 1.0, 1.0] for name in NUMERIC})
    for name in ("direction", "category", "channel", "region"):
        rows[name] = "seen"
    stat = fit_rules(rows)
    assert stat["mad"] == 0.05 and stat["std"] == 0.05
    assert rules(rows, stat, "zscore").tolist() == [0, 0, 0]
    ext = rows.iloc[:1].assign(log_amount=2.0, category="unseen")
    assert rules(ext, stat, "mad")[0] == pytest.approx(20.0)
    enc = fit_encoder(rows)
    x = encode(ext, enc)
    assert enc["levels"]["category"] == ["seen"]
    assert x[0, 0] == 1 and x[0, 2 * len(NUMERIC) + 3] == 1


def test_model_scores_finite_and_portable_parity(tmp_path):
    raw = tmp_path / "raw"
    generate(raw, borrowers=100, transactions=2400, months=36)
    out = tmp_path / "output"
    build(raw, out)
    events = (
        frame(out)
        .reset_index()
        .merge(pd.read_parquet(raw / "transaction_truth/00000.parquet"))
    )
    train = events.iloc[:1700]
    test = events.iloc[1700:]
    for name in (
        "isolation_forest",
        "lof",
        "pca",
        "mahalanobis",
        "logistic",
        "ridge",
        "boosted",
        "heldout_ridge",
    ):
        fitted, n = fit_model(name, train, 43, lof_sample=100)
        val = raw_score(fitted, test)
        assert len(val) == len(test) and np.isfinite(val).all()
        if name == "lof":
            assert n == 100
        if name == "heldout_ridge":
            assert n == train.scenario.ne("duplicate_payment").sum()
        if name == "ridge":
            portable = validate_artifact(artifact(fitted, [1.0, 0.0], 0.1))
            independent = 1 / (1 + np.exp(-val))
            np.testing.assert_allclose(
                independent, portable_score(portable, test), atol=1e-12
            )
            assert (
                explain(portable, test.iloc[:3])
                .top_logit_contribution.str.contains("=")
                .all()
            )


def test_metrics_capacity_and_ties():
    y = [1, 0, 1, 0]
    p = [0.7, 0.7, 0.3, 0.1]
    m = metrics(y, p, 0.7, True)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)
    assert m["precision"] == m["recall"] == 0.5 and m["brier"] == pytest.approx(0.27)
    assert metrics([0, 0], [0.5, 0.1], 0.5, False)["average_precision"] is None
    assert fixed_threshold(p, 0.25) > 0.7
    frame = pd.DataFrame(
        {
            "transaction_id": [3, 1, 4, 2],
            "timestamp": pd.Timestamp("2015-01-01"),
            "score": p,
            "anomaly": np.array(y, bool),
            "amount_cents": 100,
        }
    )
    assert ranked(frame, 1).transaction_id.tolist() == [1]
    out = (
        capacities(frame, rates=(0.5,), absolute=(1,))
        .query("window=='overall' and setting_type=='fraction'")
        .iloc[0]
    )
    assert (
        out.precision == 0.5
        and out.recall == 0.5
        and out.detected_transaction_amount_cents == 100
    )


def make_candidate(store, root, features, source_fingerprint, threshold):
    root.mkdir()
    model = {"name": "stat_context", "rules": fit_rules(features)}
    serial = artifact(model, None, threshold)
    dump(root / "model.json", serial)
    features.assign(score=portable_score(serial, features)).to_parquet(
        root / "reference.parquet", index=False
    )
    record = {
        "inputs": INPUTS,
        "schema": SCHEMA,
        "training_fingerprint": source_fingerprint,
        "datasets": {
            "source": "synthetic_anomaly",
            "population": {"train": len(features)},
        },
        "bounds": {
            "start": "2015-01-01",
            "validation": "2015-01-02",
            "test": "2015-01-03",
            "end": "2015-01-04",
        },
        "metrics": {split: {"n": 2} for split in ("train", "validation", "test")},
        "dependencies": versions(),
        "gates": dict.fromkeys(
            [
                "temporal",
                "finite_scores",
                "threshold_verified",
                "portable_parity",
                "complete_evaluation",
            ],
            True,
        ),
    }
    dump(root / "evaluation.json", record)
    with store.run(
        "stat_context", tags={"data_fingerprint": source_fingerprint}
    ) as run:
        store.client.log_artifacts(run.info.run_id, str(root), "model")
    return store.register(run.info.run_id)


def test_registry_inference_validation_rollback_and_monitoring(tmp_path):
    source = transactions(tmp_path / "source")
    features = tmp_path / "features"
    info = build(source, features)
    reference = frame(features).reset_index()
    store = Store(tmp_path / "mlflow")
    a = make_candidate(
        store, tmp_path / "a", reference, info["source_fingerprint"], 0.1
    )
    b = make_candidate(
        store, tmp_path / "b", reference, info["source_fingerprint"], 10.0
    )
    assert a.version != b.version and store.validate(str(a.version))["passed"]
    store.alias(str(a.version), "promote", "fixture", "control")
    store.alias(str(b.version), "challenge", "fixture", "challenger")
    store.alias(str(b.version), "promote", "fixture", "temporary approval")
    assert store.resolve("champion").version == b.version
    store.alias(None, "rollback", "fixture", "restore prior approved candidate")
    assert store.resolve("champion").version == a.version
    out = tmp_path / "scored"
    first = inference(store, "champion", features, out, batch_size=2)
    second = inference(
        store, str(a.version), features, tmp_path / "again", batch_size=2
    )
    assert first["prediction_hash"] == second["prediction_hash"] and first["rows"] == 5
    expected = portable_score(store.verify(a)[0], reference)
    actual = pd.concat(
        [pd.read_parquet(p) for p in sorted((out / "scores").glob("*.parquet"))]
    )
    np.testing.assert_allclose(actual.sort_values("transaction_id").score, expected)
    alerts = pd.read_parquet(out / "alerts.parquet")
    assert "scenario" not in alerts and alerts.alert_rank.tolist() == list(
        range(1, len(alerts) + 1)
    )
    result = monitor(
        store,
        "champion",
        features,
        tmp_path / "monitor",
        since="2015-01-01",
        raw=source,
        asof="2015-01-15",
        label_delay=30,
        compare="challenger",
    )
    assert result["population"] == 5 and result["matured_performance"]["eligible"] == 0
    b_file = store.file(b.source, "model.json")
    b_file.write_text("{}")
    assert not store.validate(str(b.version))["passed"]
    with pytest.raises(ValueError, match="promotion blocked"):
        store.alias(str(b.version), "promote", "fixture", "tampered")
    assert store.resolve("champion").version == a.version
    with pytest.raises(ValueError, match="escapes"):
        store.file(Path("/tmp").as_uri(), "model.json")


def test_psi_and_monitoring_population_effect_size():
    expected = (0.25 - 0.5) * np.log(0.25 / 0.5) + (0.75 - 0.5) * np.log(0.75 / 0.5)
    assert psi([9.5, 9.5], [4.5, 14.5]) == pytest.approx(expected)
    raw = pd.DataFrame({k: np.arange(100, dtype=float) for k in NUMERIC + ["score"]})
    raw = raw.assign(
        direction="debit", category="retail", channel="card", region="South"
    )
    changes = raw.assign(log_amount=raw.log_amount + 300, channel="new", region=None)
    limits = {"psi": 0.2, "js": 0.1, "missing": 0.1}
    assert not measures(raw, raw, limits).drift_flag.any()
    flags = measures(raw, changes, limits).set_index("feature")
    assert flags.loc[["log_amount", "channel", "region"], "drift_flag"].all()
    assert not flags.loc["score", "drift_flag"]


def test_cli_and_previous_research_lineage(tmp_path):
    config = tmp_path / "profiles.toml"
    config.write_text(
        "[small]\nborrowers=100\ntransactions=1500\nmonths=36\nloans=150\n"
    )
    cli = [sys.executable, "-m", "financial_risk_intelligence.cli"]
    env = {
        **os.environ,
        "XDG_CACHE_HOME": str(tmp_path),
        "MLFLOW_DISABLE_AGENT_HINT": "1",
    }
    raw, features = tmp_path / "raw", tmp_path / "features"
    subprocess.run(
        cli
        + [
            "anomaly-generate",
            "--profiles-config",
            str(config),
            "--snapshot",
            str(raw),
        ],
        check=True,
        env=env,
    )
    subprocess.run(
        cli + ["anomaly-features", "--snapshot", str(raw), "--output", str(features)],
        check=True,
        env=env,
    )
    assert read_features(features)[0]["rows"] == 1500
    root = tmp_path / "prior"
    root.mkdir()
    dump(
        root / "manifest.json",
        {
            "fingerprint": "a" * 64,
            "model_version": "credit-1",
            "cohorts": {
                "origination": {
                    "pd": {
                        "selected_raw": "ridge",
                        "test": {"selected": {"brier": 0.1}},
                    }
                }
            },
        },
    )
    store = Store(tmp_path / "store")
    result = lineage(store, root / "manifest.json")
    run = store.client.get_run(result["run_id"])
    assert (
        run.data.metrics["origination.test.brier"] == 0.1
        and run.info.status == "FINISHED"
    )
