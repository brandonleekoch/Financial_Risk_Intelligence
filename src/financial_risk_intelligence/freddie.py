"""Local-only Freddie Mac Standard and sample file ingestion."""

import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .warehouse import record_snapshot, verified_manifest

SOURCE = "https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset"
ORIG = """
fico first_payment homebuyer maturity msa mortgage_insurance units occupancy cltv dti
original_upb ltv original_rate channel prepayment_penalty amortization state property_type
postal_code loan_id purpose original_term borrowers seller super_conforming pre_harp_id
eligibility harp valuation interest_only vantage_score
""".split()
PERF = """
loan_id reporting_period current_upb delinquency loan_age remaining_months defect_settlement
modification zero_balance_code zero_balance_effective current_rate noninterest_upb last_paid_due
mi_recovery net_sale_proceeds non_mi_recovery total_expenses legal_expenses preservation_expenses
tax_insurance_expenses misc_expenses actual_loss cumulative_mod_cost rate_step payment_deferral
estimated_ltv removal_upb accrued_interest disaster assistance current_mod_cost interest_upb
mi_cancellation servicer bankruptcy_cramdown
""".split()
LAYOUTS = {"2026-07": {"origination": ORIG, "performance": PERF}}
FILENAME = re.compile(
    r"(?:sample_(orig|perf)_\d{4}|(orig|perf)_\d{4}Q[1-4])\.txt", re.I
)
LOAN_ID = re.compile(r"[A-Z0-9]{12}")
BATCH_ROWS = 25_000
MONEY = "decimal(18,2)"
RATE = "decimal(12,3)"


def _file_info(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"path": path.name, "bytes": path.stat().st_size, "sha256": digest}


def _classification(fixture, rights_confirmed):
    if not fixture and not rights_confirmed:
        raise ValueError("confirm Freddie Mac storage rights for authorized files")
    return "fixture" if fixture else "real_mortgage"


def _members(sources, stack):
    for source in sources:
        info = _file_info(source)
        if source.suffix.lower() == ".zip":
            archive = stack.enter_context(zipfile.ZipFile(source))
            for entry in archive.infolist():
                if FILENAME.fullmatch(Path(entry.filename).name):
                    yield Path(entry.filename).name, info, archive.open(entry)
        else:
            yield source.name, info, source.open("rb")


def _write_parquet(stream, destination, fields, name):
    schema = pa.schema([(field, pa.string()) for field in fields])
    batch = []
    count = 0
    with pq.ParquetWriter(destination, schema, compression="zstd") as writer:
        while line := stream.readline(32769):
            count += 1
            if len(line) > 32768:
                raise ValueError(f"{name} row {count}: line exceeds length limit")
            values = line.decode("utf-8").rstrip("\r\n").split("|")
            if len(values) != len(fields) or not LOAN_ID.fullmatch(
                values[fields.index("loan_id")]
            ):
                raise ValueError(
                    f"{name} row {count}: incorrect field count or invalid loan ID"
                )
            batch.append([value or None for value in values])
            if len(batch) == BATCH_ROWS:
                writer.write_table(_arrow_batch(batch, schema))
                batch.clear()
        if batch:
            writer.write_table(_arrow_batch(batch, schema))
    if not count:
        raise ValueError(f"{name}: empty input")
    return count


def _arrow_batch(batch, schema):
    return pa.Table.from_arrays(
        [pa.array(column, type=pa.string()) for column in zip(*batch, strict=True)],
        schema=schema,
    )


def import_mortgage(root, sources, layout, *, fixture=False, rights_confirmed=False):
    classification = _classification(fixture, rights_confirmed)
    fields = LAYOUTS[layout]
    if root.exists():
        raise FileExistsError("snapshot already exists")
    root.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{root.name}-", dir=root.parent))
    try:
        files = []
        with ExitStack() as stack:
            for name, source, stream in _members(sources, stack):
                with stream:
                    match = FILENAME.fullmatch(name)
                    if not match:
                        raise ValueError(
                            f"unrecognized Freddie Mac data filename: {name}"
                        )
                    kind = "origination" if "orig" in match.groups() else "performance"
                    output = stage / f"{len(files):04d}-{kind}.parquet"
                    rows = _write_parquet(stream, output, fields[kind], name)
                    files.append(
                        {
                            **_file_info(output),
                            "kind": kind,
                            "rows": rows,
                            "member": name,
                            "original": source,
                        }
                    )
        if {file["kind"] for file in files} != set(fields):
            raise ValueError("provide paired origination and monthly performance data")
        manifest = {
            "provider": "FREDDIE",
            "source_url": SOURCE,
            "version": layout,
            "classification": classification,
            "currency": "USD",
            "created_at": datetime.now(UTC).isoformat(),
            "files": files,
            "availability": "Retrospective release; historical publication dates unverified",
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        stage.rename(root)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def _stage_tables(db, root, manifest):
    for kind in LAYOUTS[manifest["version"]]:
        files = [entry for entry in manifest["files"] if entry["kind"] == kind]
        table = f"_freddie_{kind}"
        paths = [str(root / entry["path"]) for entry in files]
        db.execute(
            f"create temporary table {table} as select * from read_parquet(?)", [paths]
        )
        if db.execute(f"select count(*) from {table}").fetchone()[0] != sum(
            file["rows"] for file in files
        ):
            raise ValueError(f"Freddie Mac {kind} manifest count mismatch")


def _validate(db):
    checks = {
        "duplicate loan": """
            select loan_id from _freddie_origination group by loan_id having count(*) > 1
        """,
        "duplicate loan month": """
            select loan_id from _freddie_performance group by loan_id, reporting_period
            having count(*) > 1
        """,
        "unmatched loan or invalid performance month": """
            select p.loan_id from _freddie_performance p
            left join _freddie_origination o using (loan_id)
            where o.loan_id is null or reporting_period is null
               or not regexp_full_match(reporting_period, '[0-9]{6}')
               or try_strptime(reporting_period, '%Y%m') is null
        """,
        "invalid balances or term": f"""
            select loan_id from _freddie_performance
            where try_cast(current_upb as {MONEY}) < 0
               or (current_upb is not null and try_cast(current_upb as {MONEY}) is null)
            union all
            select loan_id from _freddie_origination
            where coalesce(try_cast(original_upb as {MONEY}), 0) <= 0
               or coalesce(try_cast(original_term as integer), 0) <= 0
        """,
        "invalid status or terminal month": """
            select loan_id from _freddie_performance
            where (delinquency is not null and not regexp_full_match(delinquency, '[0-9]{2}|RA|XX'))
               or (zero_balance_code is not null and zero_balance_code not in
                   ('00', '01', '02', '03', '09', '15', '16', '96'))
               or (zero_balance_effective is not null and
                   (not regexp_full_match(zero_balance_effective, '[0-9]{6}')
                    or try_strptime(zero_balance_effective, '%Y%m') is null
                    or zero_balance_effective > reporting_period))
        """,
    }
    checks["invalid origination field"] = """
        select loan_id from _freddie_origination
        where (first_payment is not null and (not regexp_full_match(first_payment, '[0-9]{6}')
               or try_strptime(first_payment, '%Y%m') is null))
           or (maturity is not null and (not regexp_full_match(maturity, '[0-9]{6}')
               or try_strptime(maturity, '%Y%m') is null or maturity <= first_payment))
           or (fico is not null and fico <> '9999' and
               (try_cast(fico as integer) is null or try_cast(fico as integer) not between 300 and 850))
           or (vantage_score is not null and vantage_score <> '9999' and
               (try_cast(vantage_score as integer) is null
                or try_cast(vantage_score as integer) not between 300 and 850))
    """
    cast_rules = {
        "origination": {
            "original_rate": RATE,
            **dict.fromkeys(("dti", "cltv", "ltv", "mortgage_insurance"), "integer"),
        },
        "performance": {
            **dict.fromkeys(("loan_age", "remaining_months"), "integer"),
            **dict.fromkeys(
                (
                    "mi_recovery",
                    "non_mi_recovery",
                    "net_sale_proceeds",
                    "removal_upb",
                    "actual_loss",
                    "total_expenses",
                    "accrued_interest",
                ),
                MONEY,
            ),
        },
    }
    for kind, fields in cast_rules.items():
        invalid = " or ".join(
            f"({field} is not null and try_cast({field} as {dtype}) is null)"
            for field, dtype in fields.items()
        )
        checks[f"unparseable {kind} values"] = (
            f"select loan_id from _freddie_{kind} where {invalid}"
        )
    for label, sql in checks.items():
        if db.execute(f"select 1 from ({sql}) limit 1").fetchone():
            raise ValueError(f"Freddie Mac validation failed: {label}")


def load_mortgage(db, root, *, fixture=False, rights_confirmed=False):
    classification = _classification(fixture, rights_confirmed)
    manifest, fingerprint = verified_manifest(root, classification)
    if manifest["provider"] != "FREDDIE":
        raise ValueError("expected a Freddie Mac snapshot")
    # Use content and layout as release identity. Copying identical inputs or rerunning
    # the command against the same snapshot should not duplicate any facts.
    keys = sorted((entry["kind"], entry["sha256"]) for entry in manifest["files"])
    identity = json.dumps([classification, manifest["version"], keys]).encode()
    release = hashlib.sha256(identity).hexdigest()
    db.begin()
    try:
        db.execute("create schema if not exists mortgage")
        db.execute("""
            create table if not exists mortgage.release (
                release_id varchar primary key, fingerprint varchar not null,
                classification varchar not null
            )
        """)
        if db.execute(
            "select 1 from mortgage.release where release_id=?", [release]
        ).fetchone():
            db.rollback()
            return
        _stage_tables(db, root, manifest)
        _validate(db)
        for kind in LAYOUTS[manifest["version"]]:
            table = f"_freddie_{kind}"
            db.execute(f"""
                create table if not exists mortgage.{kind}_raw as
                select ''::varchar as release_id, ''::varchar as classification, *
                from {table} where false
            """)
            db.execute(
                f"insert into mortgage.{kind}_raw select ?, ?, * from {table}",
                [release, classification],
            )
            db.execute(f"drop table {table}")
        _research_views(db)
        db.execute(
            "insert into mortgage.release values (?, ?, ?)",
            [release, fingerprint, classification],
        )
        record_snapshot(db, manifest, fingerprint)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _research_views(db):
    db.execute(f"""
        create or replace view mortgage.origination as
        select release_id, loan_id, strptime(first_payment, '%Y%m')::date as first_payment_month,
               strptime(maturity, '%Y%m')::date as maturity_month,
               null::date as origination_date, null::date as available_on,
               nullif(fico, '9999')::integer as credit_score,
               nullif(vantage_score, '9999')::integer as vantage_score,
               nullif(dti, '999')::integer as dti_percent,
               nullif(ltv, '999')::integer as ltv_percent,
               nullif(cltv, '999')::integer as cltv_percent,
               nullif(mortgage_insurance, '999')::integer as mortgage_insurance_percent,
               original_upb::{MONEY} as original_upb_usd,
               original_rate::{RATE} as original_rate_percent,
               original_term::integer as term_months, occupancy, purpose, property_type, state
        from mortgage.origination_raw where classification = 'real_mortgage';
        create or replace view mortgage.performance_features as
        select release_id, loan_id, strptime(reporting_period, '%Y%m')::date as reporting_month,
               null::date as available_on, current_upb::{MONEY} as current_upb_usd,
               try_cast(delinquency as integer) as delinquency_months,
               loan_age::integer as loan_age_months, remaining_months::integer as remaining_months,
               modification
        from mortgage.performance_raw where classification = 'real_mortgage';
        create or replace view mortgage.strict_performance_features as
        select * from mortgage.performance_features where available_on is not null;
        create or replace view mortgage.lifecycle as
        with timeline as (
            select *, strptime(reporting_period, '%Y%m')::date as reporting_month,
                strptime(zero_balance_effective, '%Y%m')::date as termination_month,
                try_cast(delinquency as integer) as delinquency_months,
                lag(try_cast(delinquency as integer)) over loan as previous_delinquency,
                lag(strptime(reporting_period, '%Y%m')::date) over loan as previous_month,
                lag(current_upb::{MONEY}) over loan as previous_upb,
                (coalesce(try_cast(delinquency as integer) >= 3, false)
                    or delinquency = 'RA') as distressed,
                row_number() over (partition by release_id, loan_id order by reporting_period desc) as last_row
            from mortgage.performance_raw where classification = 'real_mortgage'
            window loan as (partition by release_id, loan_id order by reporting_period)
        ), events as (
            select *, case when distressed then row_number() over
                (partition by release_id, loan_id, distressed order by reporting_month) = 1
                else false end as first_observed_distress
            from timeline
        ), terminations as (
            select release_id, loan_id, bool_or(coalesce(zero_balance_code <> '00', false)) as terminated
            from timeline group by release_id, loan_id
        )
        select release_id, loan_id, reporting_month, termination_month, zero_balance_code,
            case zero_balance_code when '01' then 'voluntary_payoff_or_maturity'
                when '02' then 'third_party_sale' when '03' then 'short_sale_or_charge_off'
                when '09' then 'reo_disposition' when '15' then 'whole_loan_sale'
                when '16' then 'reperforming_securitization' when '96' then 'defect_removal' end
                as termination_type,
            coalesce(delinquency = 'RA', false) as reo_acquisition, first_observed_distress,
            delinquency_months,
            case when date_diff('month', previous_month, reporting_month) = 1
                then previous_delinquency end as previous_delinquency_months,
            case when first_observed_distress and date_diff('month', previous_month, reporting_month) = 1
                then previous_upb end as pre_distress_upb_usd,
            last_row = 1 and not terminated as right_censored,
            mi_recovery::{MONEY} as mi_recovery_usd, non_mi_recovery::{MONEY} as non_mi_recovery_usd,
            net_sale_proceeds::{MONEY} as net_sale_proceeds_usd,
            removal_upb::{MONEY} as removal_upb_usd, actual_loss::{MONEY} as actual_loss_usd,
            actual_loss::{MONEY} / nullif(removal_upb::{MONEY}, 0) as loss_to_removal_upb,
            case when zero_balance_code in ('02', '03', '09', '15') and actual_loss is not null
                and defect_settlement is null
                then removal_upb::{MONEY} + net_sale_proceeds::{MONEY} + accrued_interest::{MONEY}
                    + total_expenses::{MONEY} + mi_recovery::{MONEY} + non_mi_recovery::{MONEY}
                end as reconstructed_loss_usd
        from events join terminations using (release_id, loan_id);
    """)
