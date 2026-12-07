"""Label-free, timestamp-strict transaction features and feature snapshots."""

import hashlib
import json
import resource
from pathlib import Path
from time import perf_counter

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from ..warehouse import quoted_list, verified_manifest

SCHEMA = "transaction-post-event-1"
KEYS = ["transaction_id", "borrower_id", "timestamp", "amount_cents"]
CATEGORIES = ["direction", "category", "channel", "region"]
SPEC = {
    "log_amount": ("log1p of current amount", "log_cents", "transaction", "event"),
    "hour": ("UTC hour", "hour", "timestamp", "event"),
    "weekend": ("Saturday or Sunday indicator", "binary", "timestamp", "event"),
    "prior_count": ("Borrower event count", "events", "borrower", "all prior"),
    "prior_log_avg": ("Mean log amount", "log_cents", "borrower", "all prior"),
    "prior_log_sd": ("Sample SD of log amount", "log_cents", "borrower", "all prior"),
    "prior_log_max": ("Maximum log amount", "log_cents", "borrower", "all prior"),
    "log_gap_seconds": (
        "Log seconds since latest borrower event",
        "log_seconds",
        "borrower",
        "all prior",
    ),
    "amount_deviation": (
        "Current log amount minus historical mean",
        "log_cents",
        "borrower",
        "all prior",
    ),
    "category_share": (
        "Borrower frequency of current category",
        "share",
        "borrower",
        "all prior",
    ),
    "channel_share": (
        "Borrower frequency of current channel",
        "share",
        "borrower",
        "all prior",
    ),
    "velocity_5m": ("Borrower event count", "events", "borrower", "5 minutes"),
    "velocity_1h": ("Borrower event count", "events", "borrower", "1 hour"),
    "velocity_24h": ("Borrower event count", "events", "borrower", "24 hours"),
    "velocity_7d": ("Borrower event count", "events", "borrower", "7 days"),
    "velocity_30d": ("Borrower event count", "events", "borrower", "30 days"),
    "log_debits_7d": (
        "Log sum of prior debit amounts",
        "log_cents",
        "borrower",
        "7 days",
    ),
    "log_credits_7d": (
        "Log sum of prior credit amounts",
        "log_cents",
        "borrower",
        "7 days",
    ),
    "balance_after_signed_log": (
        "Signed log of posted balance",
        "signed_log_cents",
        "posted ledger",
        "event",
    ),
    "balance_before_signed_log": (
        "Signed log of posted balance less signed current movement",
        "signed_log_cents",
        "posted ledger",
        "event",
    ),
    "amount_to_balance": (
        "Log amount divided by one plus absolute prior balance",
        "log_ratio",
        "posted ledger",
        "event",
    ),
    "prior_overdraft_share": (
        "Share of earlier posted balances below zero",
        "share",
        "borrower",
        "all prior",
    ),
    "exact_matches_24h": (
        "Matches on direction, category and amount",
        "events",
        "borrower",
        "24 hours",
    ),
    "near_matches_1h": (
        "Matches on direction, category and fixed log-amount bucket",
        "events",
        "borrower",
        "1 hour",
    ),
    "log_match_gap": (
        "Log seconds since prior exact match",
        "log_seconds",
        "borrower",
        "all prior",
    ),
    "market_velocity": (
        "All accounts including own, five preceding completed minutes",
        "events",
        "transaction universe",
        "5 minutes",
    ),
}
NUMERIC = list(SPEC)
INPUTS = NUMERIC + CATEGORIES


def registry():
    rows = []
    for name in INPUTS:
        definition, unit, source, window = (
            SPEC[name]
            if name in SPEC
            else (f"Posted {name}", "category", "transaction", "event")
        )
        rows.append(
            {
                "name": name,
                "definition": definition,
                "dtype": "double" if name in SPEC else "string",
                "unit": unit,
                "source": source,
                "lookback": window,
                "availability": "after event posts",
                "missing": "training median with indicator"
                if name in SPEC
                else "explicit missing or unknown",
                "predictive": True,
                "leakage_control": (
                    "ledger orders same-time postings by transaction ID"
                    if source == "posted ledger"
                    else "history excludes all same-timestamp peers"
                ),
            }
        )
    return rows


def connect(root=None):
    db = duckdb.connect(
        config={"threads": 2, "memory_limit": "2GB", "preserve_insertion_order": False}
    )
    if root is not None:
        db.execute("set temp_directory = ?", [str(root.resolve())])
    return db


def raw_source(root):
    root = Path(root).resolve()
    classification = json.loads((root / "manifest.json").read_text())["classification"]
    if classification not in {"synthetic", "synthetic_anomaly"}:
        raise ValueError("only project synthetic transaction snapshots are eligible")
    manifest, fingerprint = verified_manifest(root, classification)
    partitions = [
        (str(root / e["path"]), e["rows"])
        for e in manifest["files"]
        if Path(e["path"]).parent.name == "fact_financial_transaction"
    ]
    truth = [
        str(root / e["path"])
        for e in manifest["files"]
        if Path(e["path"]).parent.name == "transaction_truth"
    ]
    if (
        not partitions
        or not truth
        or manifest["currency"] != "USD"
        or manifest["money_unit"] != "cent"
    ):
        raise ValueError("missing USD transaction or evaluation partitions")
    return manifest, fingerprint, partitions, truth


FEATURE_SQL = """
with posted as (
    select transaction_id, borrower_id, timestamp, amount_cents, direction, category, channel, region,
        balance_after_cents, epoch(timestamp)::bigint as secs, floor(epoch(timestamp)/60)::bigint as minute,
        ln(1.0 + amount_cents) as log_amount,
        floor(ln(1.0 + amount_cents) * 8)::bigint as amount_bin,
        balance_after_cents - case when direction='credit' then amount_cents else -amount_cents end as pre_balance
    from read_parquet({source})
), history as (
    select *,
        count(*) over all_prior as prior_count,
        avg(log_amount) over all_prior as prior_log_avg,
        stddev_samp(log_amount) over all_prior as prior_log_sd,
        max(log_amount) over all_prior as prior_log_max,
        max(secs) over all_prior as previous_secs,
        avg((balance_after_cents < 0)::int) over all_prior as prior_overdraft_share,
        count(*) over (partition by borrower_id,category order by secs range between unbounded preceding and 1 preceding) as prior_category,
        count(*) over (partition by borrower_id,channel order by secs range between unbounded preceding and 1 preceding) as prior_channel,
        count(*) over (b range between 300 preceding and 1 preceding) as velocity_5m,
        count(*) over (b range between 3600 preceding and 1 preceding) as velocity_1h,
        count(*) over (b range between 86400 preceding and 1 preceding) as velocity_24h,
        count(*) over week as velocity_7d,
        count(*) over (b range between 2592000 preceding and 1 preceding) as velocity_30d,
        sum(amount_cents) filter (where direction='debit') over week as debits,
        sum(amount_cents) filter (where direction='credit') over week as credits,
        count(*) over (matching range between 86400 preceding and 1 preceding) as exact_matches_24h,
        max(secs) over (matching range between unbounded preceding and 1 preceding) as exact_secs,
        count(*) over (partition by borrower_id,direction,category,amount_bin order by secs range between 3600 preceding and 1 preceding) as near_matches_1h
    from posted
    window b as (partition by borrower_id order by secs),
       all_prior as (b range between unbounded preceding and 1 preceding),
       week as (b range between 604800 preceding and 1 preceding),
       matching as (partition by borrower_id,direction,category,amount_cents order by secs)
)
select transaction_id, borrower_id, timestamp, amount_cents, direction,category,channel,region,
    log_amount, hour(timestamp) as hour, (dayofweek(timestamp) in (0,6))::int as weekend,
    prior_count, prior_log_avg, prior_log_sd, prior_log_max,
    ln(1.0 + secs - previous_secs) as log_gap_seconds, log_amount - prior_log_avg as amount_deviation,
    prior_category / nullif(prior_count,0) as category_share, prior_channel / nullif(prior_count,0) as channel_share,
    velocity_5m, velocity_1h, velocity_24h, velocity_7d, velocity_30d,
    ln(1.0 + coalesce(debits,0)) as log_debits_7d, ln(1.0 + coalesce(credits,0)) as log_credits_7d,
    sign(balance_after_cents) * ln(1.0 + abs(balance_after_cents)) as balance_after_signed_log,
    sign(pre_balance) * ln(1.0 + abs(pre_balance)) as balance_before_signed_log,
    ln(1.0 + amount_cents / (1.0 + abs(pre_balance))) as amount_to_balance,
    prior_overdraft_share, exact_matches_24h, near_matches_1h,
    ln(1.0 + secs - exact_secs) as log_match_gap, coalesce(market_velocity,0) as market_velocity
from history left join minute_context using (minute)
"""


def build(raw, output):
    started = perf_counter()
    manifest, fingerprint, partitions, _ = raw_source(raw)
    output.mkdir(parents=True, exist_ok=False)
    files = []
    with connect(output / ".spill") as db:
        pool = quoted_list([p for p, _ in partitions])
        db.execute(
            f"create temp view posted_all as select * from read_parquet({pool}, filename=true)"
        )
        counts = db.execute("""
            select count(*), count(distinct transaction_id), count(distinct borrower_id),
                   min(timestamp), max(timestamp), count(*) filter (
                      where transaction_id is null or borrower_id is null or timestamp is null or amount_cents <= 0
                      or amount_cents is null or currency is distinct from 'USD' or balance_after_cents is null
                      or direction is null or direction not in ('credit','debit')
                   ) from posted_all
        """).fetchone()
        expected = manifest["config"]["transactions"]
        if counts[0] != expected or counts[1] != expected or counts[-1]:
            raise ValueError(
                "invalid transaction contract or duplicate transaction IDs"
            )
        if db.execute("""
            select count(*) from (select borrower_id from posted_all
                group by borrower_id having min(filename) != max(filename))
        """).fetchone()[0]:
            raise ValueError("borrower history must remain in one source partition")
        db.execute("""
            create temp table minute_context as
            with minutes as (select floor(epoch(timestamp)/60)::bigint as minute,count(*)::bigint n
                 from posted_all group by 1)
            select minute,sum(n) over(order by minute range between 5 preceding and 1 preceding)::bigint market_velocity
            from minutes
        """)
        for i, (source, n) in enumerate(partitions):
            if (
                db.execute("select count(*) from read_parquet(?)", [source]).fetchone()[
                    0
                ]
                != n
            ):
                raise ValueError("transaction partition count mismatch")
            errors = db.execute(
                """
                select count(*) from (
                    select balance_after_cents - lag(balance_after_cents, 1, 500000)
                       over(partition by borrower_id order by timestamp,transaction_id) as movement,
                       case when direction='credit' then amount_cents else -amount_cents end as signed
                    from read_parquet(?)
                ) where movement <> signed
            """,
                [source],
            ).fetchone()[0]
            if errors:
                raise ValueError("signed transaction balance identity failed")
            query = FEATURE_SQL.format(source=quoted_list([source]))
            numeric = ",".join(f"{k}::double as {k}" for k in NUMERIC)
            query = f"select {','.join(KEYS + CATEGORIES)},{numeric} from ({query}) order by transaction_id"
            path = (output / f"features-{i:04}.parquet").resolve()
            db.execute(
                f"copy ({query}) to ? (format parquet, compression zstd)", [str(path)]
            )
            with path.open("rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            files.append(
                {
                    "path": path.name,
                    "rows": n,
                    "sha256": sha,
                    "bytes": path.stat().st_size,
                }
            )
        inputs = quoted_list([str((output / e["path"]).resolve()) for e in files])
        missing = db.execute(
            f"select {','.join(f'count(*) filter (where {key} is null)' for key in INPUTS)} from read_parquet({inputs})"
        ).fetchone()
    result = {
        "classification": "synthetic_transaction_features",
        "source_classification": manifest["classification"],
        "source_fingerprint": fingerprint,
        "schema": SCHEMA,
        "inputs": list(INPUTS),
        "registry": registry(),
        "rows": expected,
        "borrowers_with_events": counts[2],
        "first": str(counts[3]),
        "last": str(counts[4]),
        "missing": dict(zip(INPUTS, missing, strict=True)),
        "files": files,
        "storage_bytes": sum(x["bytes"] for x in files),
        "seconds": perf_counter() - started,
        "rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def read_features(root):
    root = Path(root).resolve()
    info, _ = verified_manifest(root, "synthetic_transaction_features")
    if (
        info["schema"] != SCHEMA
        or info["inputs"] != INPUTS
        or info["registry"] != registry()
        or info.get("source_classification") not in {"synthetic", "synthetic_anomaly"}
    ):
        raise ValueError("incompatible feature registry or source")
    files = [str(root / x["path"]) for x in info["files"]]
    for file in files:
        layout = pq.read_schema(file)
        if layout.names != KEYS + CATEGORIES + NUMERIC or any(
            not pa.types.is_float64(layout.field(key).type) for key in NUMERIC
        ):
            raise ValueError("feature Parquet layout does not match the allowlist")
    identity = {key: info[key] for key in ("source_fingerprint", "schema", "files")}
    fingerprint = hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode()
    ).hexdigest()
    return info, fingerprint, files


def audit(raw):
    manifest, fingerprint, partitions, truth = raw_source(raw)
    with connect() as db:
        db.execute(
            f"create temp view t as select * from read_parquet({quoted_list([x[0] for x in partitions])})"
        )
        severity = (
            "severity"
            if manifest["classification"] == "synthetic_anomaly"
            else "'legacy'"
        )
        db.execute(
            f"create temp view y as select transaction_id,scenario,{severity} as severity from read_parquet({quoted_list(truth)})"
        )
        observed = db.execute(
            "select count(*), count(distinct transaction_id) from y"
        ).fetchone()
        total = sum(x[1] for x in partitions)
        if (
            observed != (total, total)
            or db.execute(
                "select count(*) from t anti join y using (transaction_id)"
            ).fetchone()[0]
        ):
            raise ValueError("truth coverage mismatch")
        overview = db.execute("""
            with a as (select *,count(*) over(partition by borrower_id,timestamp,amount_cents,category,channel,direction) counterparts
                 from t)
            select scenario,severity,count(*) n,count(distinct borrower_id) borrowers,min(timestamp) first_event,
             max(timestamp) last_event,median(amount_cents) median_amount_cents, max(amount_cents) max_amount_cents,
             count(*) filter(where counterparts>1) same_timestamp_matches,
             count(*) filter(where amount_cents=97500) fixed_97500,
             count(*) filter(where category='luxury') luxury
            from a join y using(transaction_id) group by scenario,severity order by scenario,severity
        """).df()
        periods = db.execute("""
            select date_trunc('month', timestamp) as month, scenario, count(*) n
            from t join y using (transaction_id) group by month,scenario order by month,scenario
        """).df()
    return overview, periods, fingerprint
