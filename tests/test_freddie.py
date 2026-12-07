"""Controlled Freddie Mac layouts and mortgage lifecycle tests."""

import zipfile

import pytest

from financial_risk_intelligence.freddie import (
    ORIG,
    PERF,
    import_mortgage,
    load_mortgage,
)
from financial_risk_intelligence.warehouse import connect


def row(fields, **values):
    assert values.keys() <= set(fields)
    return "|".join(str(values.get(key, "")) for key in fields) + "\n"


def inputs(tmp_path):
    ids = ["F00000000001", "F00000000002", "F00000000003"]
    orig = tmp_path / "sample_orig_2010.txt"
    orig.write_text(
        "".join(
            row(
                ORIG,
                loan_id=loan,
                fico=9999,
                dti=999,
                first_payment=201001,
                maturity=204001,
                original_upb=100000,
                original_term=360,
                original_rate=4,
            )
            for loan in ids
        )
    )
    perf = tmp_path / "sample_perf_2010.txt"
    perf.write_text(
        "".join(
            [
                row(
                    PERF,
                    loan_id=ids[0],
                    reporting_period=201001,
                    delinquency="02",
                    current_upb=99000,
                ),
                row(
                    PERF,
                    loan_id=ids[0],
                    reporting_period=201002,
                    delinquency="03",
                    current_upb=98000,
                ),
                row(
                    PERF,
                    loan_id=ids[0],
                    reporting_period=201003,
                    delinquency="RA",
                    zero_balance_code="09",
                    zero_balance_effective=201003,
                    current_upb=0,
                    removal_upb=98000,
                    actual_loss=9800,
                ),
                row(
                    PERF,
                    loan_id=ids[1],
                    reporting_period=201001,
                    delinquency="00",
                    zero_balance_code="01",
                    zero_balance_effective=201001,
                    current_upb=0,
                ),
                row(
                    PERF,
                    loan_id=ids[2],
                    reporting_period=201001,
                    delinquency="XX",
                    current_upb=99000,
                ),
            ]
        )
    )
    return orig, perf


def test_zip_fixture_idempotency_and_isolation(tmp_path):
    orig, perf = inputs(tmp_path)
    archive = tmp_path / "sample_2010.zip"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.write(orig, f"nested/{orig.name}")
        zipped.write(perf, f"nested/{perf.name}")
        zipped.writestr("../unrelated.txt", "never extracted")
    root = tmp_path / "snapshot"
    import_mortgage(root, [archive], "2026-07", fixture=True)
    with connect(":memory:") as db:
        load_mortgage(db, root, fixture=True)
        load_mortgage(db, root, fixture=True)
        assert db.execute("select count(*) from mortgage.release").fetchone() == (1,)
        assert db.execute(
            "select count(*) from mortgage.origination_raw"
        ).fetchone() == (3,)
        assert db.execute(
            "select count(*) from mortgage.performance_raw"
        ).fetchone() == (5,)
        assert db.execute("select count(*) from mortgage.origination").fetchone() == (
            0,
        )
        assert db.execute("select count(*) from mortgage.lifecycle").fetchone() == (0,)
        assert db.execute(
            "select distinct fico, dti from mortgage.origination_raw"
        ).fetchone() == ("9999", "999")
        with pytest.raises(ValueError, match="real_mortgage manifest"):
            load_mortgage(db, root, rights_confirmed=True)


def test_mortgage_lifecycle_views_with_controlled_rows(tmp_path):
    root = tmp_path / "snapshot"
    import_mortgage(root, inputs(tmp_path), "2026-07", fixture=True)
    with connect(":memory:") as db:
        load_mortgage(db, root, fixture=True)
        # Exercise the real-row view predicates only in this disposable test transaction.
        db.begin()
        try:
            for kind in ("origination", "performance"):
                db.execute(
                    f"update mortgage.{kind}_raw set classification='real_mortgage'"
                )
            assert db.execute(
                "select distinct credit_score, dti_percent, origination_date from mortgage.origination"
            ).fetchone() == (None, None, None)
            assert db.execute("""
                select first_observed_distress, pre_distress_upb_usd, termination_type,
                       reo_acquisition, right_censored, loss_to_removal_upb
                from mortgage.lifecycle order by loan_id, reporting_month
            """).fetchall() == [
                (False, None, None, False, False, None),
                (True, 99000, None, False, False, None),
                (False, None, "reo_disposition", True, False, 0.1),
                (False, None, "voluntary_payoff_or_maturity", False, False, None),
                (False, None, None, False, True, None),
            ]
            assert db.execute(
                "select count(*) from mortgage.strict_performance_features"
            ).fetchone() == (0,)
        finally:
            db.rollback()


def test_failed_mortgage_load_rolls_back_and_recovers(tmp_path):
    orig, perf = inputs(tmp_path)
    original = perf.read_text()
    perf.write_text(original + original)
    invalid = tmp_path / "invalid"
    import_mortgage(invalid, (orig, perf), "2026-07", fixture=True)
    with connect(":memory:") as db:
        with pytest.raises(ValueError, match="duplicate loan month"):
            load_mortgage(db, invalid, fixture=True)
        assert db.execute("select count(*) from ingestion_run").fetchone() == (0,)
        perf.write_text(original)
        valid = tmp_path / "valid"
        import_mortgage(valid, (orig, perf), "2026-07", fixture=True)
        load_mortgage(db, valid, fixture=True)
        assert db.execute(
            "select count(*) from mortgage.performance_raw"
        ).fetchone() == (5,)
        part = next(valid.glob("*performance.parquet"))
        part.write_bytes(b"corrupted")
        with pytest.raises(ValueError, match="checksum mismatch"):
            load_mortgage(db, valid, fixture=True)
