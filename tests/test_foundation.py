import hashlib
import json
import os
import subprocess
import sys
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from financial_risk_intelligence.research import (
    asof_join,
    chronological_split,
    default_labels,
)
from financial_risk_intelligence.synthetic import Profile, generate
from financial_risk_intelligence.warehouse import connect, load_synthetic

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Profile(borrowers=180, loans=500, months=24, transactions=2800, batch_size=80)


@pytest.fixture
def sandbox(tmp_path):
    root = tmp_path / "snapshot"
    return root, generate(root, CONFIG)


def test_reproducibility_and_partition_counts(sandbox, tmp_path):
    _, first = sandbox
    second = generate(tmp_path / "repeat", CONFIG)
    assert first["files"] == second["files"]
    assert first["classification"] == "synthetic"
    assert datetime.fromisoformat(first["created_at"]).tzinfo == UTC
    with pytest.raises(ValueError, match="at least borrowers"):
        Profile(borrowers=2, loans=1, months=6, transactions=1)


def test_warehouse_reopen_idempotency_and_isolation(sandbox, tmp_path):
    root, _ = sandbox
    path = tmp_path / "warehouse.duckdb"
    db = connect(path)
    assert not any(load_synthetic(db, root).values())
    load_synthetic(db, root)
    assert db.execute("select count(*) from ingestion_run").fetchone() == (1,)
    assert db.execute("select count(*) from dataset_manifest").fetchone() == (1,)
    assert db.execute("select count(*) from data_quality_result").fetchone() == (20,)
    db.close()
    with connect(path) as db:
        assert db.execute("select count(*) from research.loans").fetchone() == (500,)
        assert db.execute("select count(*) from research.transactions").fetchone() == (
            2800,
        )
        assert db.execute(
            "select count(distinct scenario) from simulation.transaction_truth"
        ).fetchone() == (7,)
        assert db.execute("select count(*) from fact_recovery").fetchone()[0] > 0
        assert (
            "scenario"
            not in db.execute("describe research.transactions")
            .df()["column_name"]
            .tolist()
        )
        assert (
            "miss_probability"
            not in db.execute("describe research.loan_performance")
            .df()["column_name"]
            .tolist()
        )
        assert (
            db.execute("""
            select count(*) from fact_loan_performance where default_event and chargeoff_cents = beginning_principal_cents
        """).fetchone()[0]
            > 0
        )


def mutate_part(root, manifest, name, mutate):
    entry = next(row for row in manifest["files"] if row["path"].startswith(f"{name}/"))
    path = root / entry["path"]
    original = pq.read_table(path)
    changed = mutate(original)
    pq.write_table(changed, path)
    entry["rows"] = changed.num_rows
    entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest))


@pytest.mark.parametrize(
    ("name", "column", "reason"),
    [
        ("dim_loan", "borrower_id", "loan borrower or origination"),
        (
            "fact_loan_performance",
            "actual_payment_cents",
            "loan balance and payment allocation",
        ),
        (
            "fact_loan_performance",
            "days_past_due",
            "loan lifecycle or credit transition",
        ),
        ("credit_truth", "recovery_cents", "exposure or recovery"),
        ("fact_financial_transaction", "balance_after_cents", "transaction balance"),
    ],
)
def test_financial_invariant_failures(sandbox, name, column, reason):
    root, manifest = sandbox

    def mutate(table):
        old = table[column]
        new = [old[0].as_py() + 900001, *old.to_pylist()[1:]]
        if column == "days_past_due":
            new[0] = 700
        return table.set_column(
            table.schema.get_field_index(column), column, pa.array(new, type=old.type)
        )

    mutate_part(root, manifest, name, mutate)
    with connect(":memory:") as db, pytest.raises(ValueError, match=reason):
        load_synthetic(db, root)


def test_duplicate_and_checksum_controls(sandbox):
    root, manifest = sandbox
    mutate_part(
        root,
        manifest,
        "fact_loan_performance",
        lambda t: pa.concat_tables([t, t.slice(0, 1)]),
    )
    with connect(":memory:") as db, pytest.raises(ValueError, match="duplicate"):
        load_synthetic(db, root)
    path = root / manifest["files"][0]["path"]
    path.write_bytes(b"corrupted")
    with (
        connect(":memory:") as db,
        pytest.raises(ValueError, match="checksum mismatch"),
    ):
        load_synthetic(db, root)


def test_label_maturity_includes_terminal_but_caps_observation_at_panel(sandbox):
    root, _ = sandbox
    with connect(":memory:") as db:
        load_synthetic(db, root)
        cutoff = date(2016, 1, 1)
        labels = default_labels(db, cutoff, 24, date(2030, 1, 1))
        assert labels["default_within_horizon"].isna().any()
        assert labels["default_within_horizon"].fillna(False).any()
        assert not set(labels["loan_id"]).intersection(
            row[0]
            for row in db.execute(
                """
                select loan_id from fact_loan_performance where closed and performance_date <= ?
            """,
                [cutoff],
            ).fetchall()
        )


def test_asof_join_and_purged_chronological_splits():
    events = pd.DataFrame(
        {"security": ["A", "A"], "cutoff": pd.to_datetime(["2015-01-01", "2015-04-01"])}
    )
    observations = pd.DataFrame(
        {
            "security": ["A"] * 4,
            "available": pd.to_datetime(["2014-12-31", "2015-01-02", None, None]),
            "data": [1, 2, 3, 4],
        }
    )
    joined = asof_join(
        events, observations, entity="security", cutoff="cutoff", available="available"
    )
    assert joined["data"].tolist() == [1, 2]
    with pytest.raises(ValueError, match="ambiguous"):
        asof_join(
            events,
            pd.concat([observations, observations.iloc[:1]]),
            entity="security",
            cutoff="cutoff",
            available="available",
        )
    events["mature"] = pd.to_datetime(["2015-03-01", "2015-04-15"])
    splits = chronological_split(
        events,
        "cutoff",
        "mature",
        *pd.to_datetime(["2015-02-01", "2015-05-01", "2015-06-01"]),
    )
    assert splits["train"].empty
    assert len(splits["validation"]) == 1


def test_cli_offline_workflow(tmp_path):
    configs = tmp_path / "profiles.toml"
    profile = tomllib.loads((ROOT / "configs" / "profiles.toml").read_text())["small"]
    profile.update(borrowers=70, loans=101, months=12, transactions=2000, batch_size=33)
    configs.write_text(
        "[small]\n" + "\n".join(f"{name}={value}" for name, value in profile.items())
    )
    report = tmp_path / "report"
    env = dict(os.environ, XDG_CACHE_HOME=str(tmp_path / "cache"))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "financial_risk_intelligence.cli",
            "--database",
            str(tmp_path / "test.duckdb"),
            "workflow",
            "--profiles-config",
            str(configs),
            "--snapshot",
            str(tmp_path / "snapshot"),
            "--report",
            str(report),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert json.loads(result.stdout)["loans"] == 101
    assert (report / "1-portfolio.png").stat().st_size > 1000


def test_loan_features_exclude_future_rows_and_labels(sandbox):
    from financial_risk_intelligence.research import loan_features_asof

    root, _ = sandbox
    with connect(":memory:") as db:
        load_synthetic(db, root)
        cutoff = date(2015, 6, 1)
        known = loan_features_asof(db, cutoff)
        labels = default_labels(db, cutoff, 3, cutoff)
        assert set(known["loan_id"]) == set(labels["loan_id"])
        assert known["origination_date"].max() <= pd.Timestamp(cutoff)
        assert known["last_observed_date"].dropna().max() <= pd.Timestamp(cutoff)
        assert "default_event" not in known
        assert "miss_probability" not in known
        assert loan_features_asof(db, date(2017, 1, 1)).empty
