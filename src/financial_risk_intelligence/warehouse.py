"""Transactional catalog refreshes and SQL quality gates."""

import hashlib
import json
from datetime import date
from pathlib import Path

import duckdb

SYNTHETIC = {
    "dim_borrower": ("borrower_id",),
    "dim_loan": ("loan_id",),
    "fact_loan_performance": ("loan_id", "performance_date"),
    "simulation.credit_truth": ("loan_id", "event_date"),
    "fact_financial_transaction": ("transaction_id",),
    "simulation.transaction_truth": ("transaction_id",),
}

CHECKS = {
    "loan borrower or origination": """
        select count(*) from dim_loan l left join dim_borrower b using (borrower_id)
        where b.borrower_id is null or l.origination_date < b.account_open_date
          or l.maturity_date <> l.origination_date + l.term_months * interval '1 month'
          or l.original_principal_cents <= 0 or l.scheduled_payment_cents <= 0
          or (l.product in ('auto','mortgage')) <> (l.collateral_cents is not null)
    """,
    "loan balance and payment allocation": """
        select count(*) from fact_loan_performance
        where beginning_principal_cents <= 0 or ending_principal_cents < 0
          or principal_paid_cents < 0 or interest_paid_cents < 0 or chargeoff_cents < 0
          or scheduled_principal_cents not between 0 and beginning_principal_cents
          or scheduled_interest_cents < 0
          or beginning_principal_cents <> ending_principal_cents + principal_paid_cents + chargeoff_cents
          or actual_payment_cents <> principal_paid_cents + interest_paid_cents
          or closed is distinct from (ending_principal_cents = 0)
          or (chargeoff_cents > 0) is distinct from default_event
          or (default_event and (chargeoff_cents <> beginning_principal_cents or actual_payment_cents <> 0))
          or (prepayment and (not closed or default_event))
    """,
    "loan lifecycle or credit transition": """
        with panel as (
            select *, lag(ending_principal_cents) over w as prior_balance,
                lag(performance_date) over w as prior_date, lag(days_past_due, 1, 0) over w as prior_dpd
            from fact_loan_performance
            window w as (partition by loan_id order by performance_date)
        )
        select count(*) from panel p left join dim_loan l using (loan_id)
        where l.loan_id is null or performance_date <= origination_date
          or performance_date > maturity_date or prior_balance = 0
          or beginning_principal_cents <> coalesce(prior_balance, original_principal_cents)
          or performance_date <> coalesce(prior_date, origination_date) + interval '1 month'
          or (performance_date = maturity_date and not closed)
          or status <> case when default_event then 'defaulted' when prepayment then 'prepaid'
                            when closed then 'paid' when days_past_due > 0 then 'delinquent' else 'current' end
          or (days_past_due > 0 and (days_past_due <> least(prior_dpd + 30, 180) or actual_payment_cents <> 0))
          or (default_event and days_past_due < 60 and performance_date <> maturity_date)
    """,
    "exposure or recovery": """
        select count(*) from simulation.credit_truth t full join fact_loan_performance p
          on t.loan_id = p.loan_id and t.event_date = p.performance_date
        where t.loan_id is null or p.loan_id is null or t.exposure_at_default_cents <> p.chargeoff_cents
          or t.recovery_cents not between 0 and t.exposure_at_default_cents
          or (t.recovery_date is not null) is distinct from (t.recovery_cents > 0)
          or t.recovery_date <= t.event_date
    """,
    "transaction lifecycle or label": """
        select count(*) from fact_financial_transaction f full join simulation.transaction_truth t using(transaction_id)
        left join dim_borrower b on f.borrower_id = b.borrower_id
        where b.borrower_id is null or t.transaction_id is null or f.transaction_id is null
          or f.timestamp < b.account_open_date or f.amount_cents <= 0
          or f.direction not in ('credit','debit')
          or t.scenario not in ('ordinary','large_amount','frequency_burst','duplicate_payment',
                               'rare_category','balance_movement','coordinated_cluster')
    """,
    "transaction balance": """
        select count(*) from (
            select balance_after_cents - coalesce(lag(balance_after_cents) over (
                partition by borrower_id order by timestamp, transaction_id), 500000) as movement,
                case direction when 'credit' then amount_cents else -amount_cents end as signed
            from fact_financial_transaction
        ) where movement <> signed
    """,
}


def connect(path):
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect(str(path), config={"memory_limit": "2GB", "threads": 4})
    db.execute("""
        create schema if not exists simulation;
        create schema if not exists research;
        create table if not exists dataset_manifest (
            fingerprint varchar primary key, classification varchar not null, manifest json not null
        );
        create table if not exists ingestion_run (
            fingerprint varchar primary key, loaded_at timestamptz not null default current_timestamp
        );
        create table if not exists data_quality_result (
            fingerprint varchar, check_name varchar, failures bigint not null,
            primary key (fingerprint, check_name)
        );
        create table if not exists data_source_registry (
            provider varchar primary key, details json not null
        );
        create table if not exists dim_company (
            cik varchar primary key, company varchar not null
        );
        create table if not exists dim_economic_series (
            series_id varchar, provider varchar, title varchar not null, frequency varchar not null,
            units varchar not null, seasonal_adjustment varchar not null, coverage_start date,
            coverage_end date, source_url varchar not null, primary key (provider, series_id)
        );
        create table if not exists fact_economic_observation (
            series_id varchar, provider varchar, observation_date date, vintage_start date,
            vintage_end date, available_on date, value double, is_missing boolean not null,
            retrieved_at timestamptz not null, classification varchar not null check (classification='real'),
            primary key (provider, series_id, observation_date, vintage_start),
            check (is_missing = (value is null)), check (vintage_end >= vintage_start),
            check (available_on is null or available_on > observation_date)
        );
        create table if not exists dim_market_series (
            dataset varchar, series_id varchar, return_type varchar not null,
            original_units varchar not null, currency varchar not null, frequency varchar not null,
            source_url varchar not null, primary key(dataset, series_id)
        );
        create table if not exists fact_factor_return (
            dataset varchar, series_id varchar, period_end date, return_decimal double,
            is_missing boolean not null, available_on date, retrieved_at timestamptz not null,
            classification varchar not null check (classification='real'),
            primary key(dataset, series_id, period_end),
            check (is_missing = (return_decimal is null))
        );
        create table if not exists fact_corporate_financial_statement (
            cik varchar, accession varchar, concept varchar, taxonomy varchar, unit varchar,
            period_start date, period_end date, value decimal(38,0) not null,
            metric varchar not null, filed date not null, available_on date not null,
            form varchar not null, fiscal_year integer, fiscal_period varchar, frame varchar,
            period_kind varchar not null, amended boolean not null, retrieved_at timestamptz not null,
            classification varchar not null check (classification='real'),
            primary key(cik, accession, taxonomy, concept, unit, period_start, period_end),
            check (period_start <= period_end and period_end <= filed and available_on > filed)
        );
        create or replace view fact_market_observation as select * from fact_factor_return;
        create or replace view research.economic_known as
            select * from fact_economic_observation where available_on is not null;
        create or replace view research.corporate_known as select * from fact_corporate_financial_statement;
    """)
    return db


def verified_manifest(root, classification):
    manifest = json.loads((root / "manifest.json").read_text())
    files = manifest["files"]
    if manifest["classification"] != classification or not files:
        raise ValueError(f"expected a nonempty {classification} manifest")
    seen = set()
    for entry in files:
        relative = entry["path"]
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()) or relative in seen:
            raise ValueError(f"invalid manifest path {relative}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError(f"checksum mismatch for {relative}")
        seen.add(relative)
    content = {key: value for key, value in manifest.items() if key != "created_at"}
    fingerprint = hashlib.sha256(
        json.dumps(content, sort_keys=True).encode()
    ).hexdigest()
    return manifest, fingerprint


def money_and_keys(db, name, key):
    fields = db.execute(f"describe {name}").fetchall()
    cent_fields = [column for column, _, *_ in fields if column.endswith("_cents")]
    for column, kind, *_ in fields:
        if column in cent_fields and kind != "BIGINT":
            raise ValueError(f"{name}.{column} must be BIGINT cents, got {kind}")
    keys = ", ".join(key)
    missing = " or ".join(
        f"{column} is null"
        for column, *_ in fields
        if column not in {"collateral_cents", "loan_to_value", "recovery_date"}
    )
    return {
        f"{name} required fields": db.execute(
            f"select count(*) from {name} where {missing}"
        ).fetchone()[0],
        f"{name} duplicate keys": db.execute(
            f"select count(*) from (select {keys} from {name} group by {keys} having count(*) > 1)"
        ).fetchone()[0],
    }


def load_synthetic(db, root, *, validate_only=False):
    manifest, fingerprint = verified_manifest(root, "synthetic")
    if manifest["currency"] != "USD" or manifest["money_unit"] != "cent":
        raise ValueError("synthetic monetary units must be USD cents")
    db.begin()
    try:
        checks = {}
        for name, key in SYNTHETIC.items():
            entries = [
                entry
                for entry in manifest["files"]
                if Path(entry["path"]).parent.name == name.split(".")[-1]
            ]
            files = [str(root / entry["path"]) for entry in entries]
            incoming = db.read_parquet(files)
            if incoming.count("*").fetchone()[0] != sum(
                entry["rows"] for entry in entries
            ):
                raise ValueError(f"manifest row count mismatch for {name}")
            db.execute(
                f"create or replace view {name} as select * from read_parquet({quoted_list(files)})"
            )
            checks.update(money_and_keys(db, name, key))
        for table, config_key in {
            "dim_borrower": "borrowers",
            "dim_loan": "loans",
            "fact_financial_transaction": "transactions",
        }.items():
            actual = db.execute(f"select count(*) from {table}").fetchone()[0]
            if actual != manifest["config"][config_key]:
                raise ValueError(
                    f"{table}: count {actual} differs from generation profile"
                )

        for name, sql in CHECKS.items():
            checks[name] = db.execute(sql).fetchone()[0]
        checks["panel cutoff"] = db.execute(
            """
            select (select count(*) from fact_loan_performance where performance_date >= ?)
                 + (select count(*) from simulation.credit_truth where recovery_date >= ?)
                 + (select count(*) from fact_financial_transaction where timestamp >= ?)
        """,
            [manifest["panel_end_exclusive"]] * 3,
        ).fetchone()[0]
        checks["complete loan panel"] = db.execute(
            """
            with last_month as (
                select loan_id, max(performance_date) final_date, bool_or(closed) closed
                from fact_loan_performance group by loan_id
            )
            select count(*) from dim_loan l left join last_month p using(loan_id)
            where l.origination_date >= ?::date or (
                l.origination_date + interval '1 month' < ?::date
                and (p.final_date is null or (not p.closed and p.final_date <> ?::date - interval '1 month'))
            )
        """,
            [manifest["panel_end_exclusive"]] * 3,
        ).fetchone()[0]
        failures = {name: count for name, count in checks.items() if count}
        if failures:
            raise ValueError(f"financial invariant failures: {failures}")
        panel_end = date.fromisoformat(manifest["panel_end_exclusive"]).isoformat()
        db.execute(f"""
            create or replace view research.snapshot_coverage as select date '{panel_end}' panel_end_exclusive;
            create or replace view dim_date as
                select day::date as date from generate_series(date '2015-01-01',
                    (select max(maturity_date) from dim_loan), interval '1 day') t(day);
            create or replace view dim_loan_product as select distinct product from dim_loan;
            create or replace view fact_loan_origination as select * from dim_loan;
            create or replace view fact_credit_event as select loan_id, performance_date, status,
                chargeoff_cents from fact_loan_performance where closed or days_past_due > 0;
            create or replace view fact_loan_payment as select loan_id, performance_date,
                actual_payment_cents, principal_paid_cents, interest_paid_cents
                from fact_loan_performance where actual_payment_cents > 0;
            create or replace view fact_recovery as select loan_id, recovery_date, recovery_cents
                from simulation.credit_truth where recovery_cents > 0;
            create or replace view research.borrowers as select * from main.dim_borrower;
            create or replace view research.loans as select * from main.dim_loan;
            create or replace view research.loan_performance as select * from main.fact_loan_performance;
            create or replace view research.transactions as select * from main.fact_financial_transaction;
        """)
        record_snapshot(db, manifest, fingerprint)
        db.executemany(
            "insert or replace into data_quality_result values (?, ?, ?)",
            [(fingerprint, name, count) for name, count in checks.items()],
        )
        db.rollback() if validate_only else db.commit()
        return checks
    except Exception:
        db.rollback()
        raise


def quoted_list(files):
    return "[" + ", ".join("'" + file.replace("'", "''") + "'" for file in files) + "]"


def record_snapshot(db, manifest, fingerprint):
    db.execute(
        "insert or ignore into dataset_manifest values (?, ?, ?)",
        [fingerprint, manifest["classification"], json.dumps(manifest)],
    )
    db.execute(
        "insert or ignore into ingestion_run(fingerprint) values (?)", [fingerprint]
    )
