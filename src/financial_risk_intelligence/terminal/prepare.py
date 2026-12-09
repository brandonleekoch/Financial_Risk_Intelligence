"""Validate source runs and assemble a relocatable synthetic analytical bundle."""

import hashlib
import json
import re
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb

from .contracts import CLASSES, PROFILES, TABLES


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, default=str, allow_nan=False) + "\n")


def inside(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"missing or unsafe source file: {name}")
    return path


def raw_snapshot(root, kind, expected):
    manifest = read(inside(root, "manifest.json"))
    if manifest["classification"] != kind or not manifest["files"]:
        raise ValueError(f"invalid snapshot classification: {kind}")
    for entry in manifest["files"]:
        if checksum(inside(root, entry["path"])) != entry["sha256"]:
            raise ValueError(f"snapshot checksum mismatch: {entry['path']}")
    content = {key: val for key, val in manifest.items() if key != "created_at"}
    if (
        hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        != expected
    ):
        raise ValueError(f"run fingerprint does not match {kind} snapshot")
    return {
        key: manifest[key]
        for key in ("config", "panel_end_exclusive", "frequency", "calendar")
        if key in manifest
    }


def provenance(name, report, snapshots):
    key, classification, fingerprint_key, kind = CLASSES[name]
    value = report
    for part in key.split("."):
        value = value[part]
    fingerprint = report[fingerprint_key]
    if value != classification or not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
        raise ValueError(f"invalid source classification or fingerprint: {name}")
    raw = raw_snapshot(Path(snapshots[name]), kind, fingerprint)
    if name == "stress":
        for book, identity in (("credit", "synthetic"), ("market", "synthetic_market")):
            raw[book] = raw_snapshot(
                Path(snapshots[f"stress_{book}"]),
                identity,
                report[f"{book}_fingerprint"],
            )
            raw[book]["fingerprint"] = report[f"{book}_fingerprint"]
    metadata = {
        k: report[k]
        for k in (
            "split",
            "bounds",
            "boundaries_exclusive",
            "macro_origin",
            "horizon_months",
            "horizon_trading_days",
            "credit_cutoff",
            "market_history_through",
            "currency",
            "frequency",
            "return_units",
            "portfolio_notional_usd",
            "investment_notional_usd",
            "rows",
            "alert_rows",
            "rows_per_second",
            "prediction_hash",
            "model_sha256",
            "datasets",
            "counts",
            "feature_fingerprint",
        )
        if k in report
    }
    return {
        "classification": classification,
        "publication": "Project-generated synthetic research",
        "fingerprint": fingerprint,
        "model_version": report.get("model_version", report.get("schema", "unknown")),
        "code_sha": report.get("code_sha"),
        "snapshot": raw,
        "scope": metadata,
    }


def operations(config):
    out = {}
    if "lifecycle" in config:
        root = Path(config["lifecycle"])
        inventory = read(inside(root, "inventory.json"))
        out["aliases"] = {
            k: int(v)
            for k, v in inventory["aliases"].items()
            if k in ("champion", "challenger")
        }
        out["versions"] = [
            {
                "version": v["version"],
                "run_id": v["run_id"],
                **{
                    k: v["tags"][k]
                    for k in (
                        "status",
                        "schema",
                        "validation",
                        "model_sha256",
                        "training_fingerprint",
                        "last_approval_actor",
                        "last_approval_context",
                    )
                    if k in v["tags"]
                },
            }
            for v in inventory["versions"]
        ]
        out["decisions"] = [
            {
                "event": fn,
                **{
                    k: val
                    for k, val in read(inside(root, fn + ".json")).items()
                    if k
                    in (
                        "actor",
                        "reason",
                        "previous",
                        "new",
                        "candidate",
                        "current_champion",
                        "passed",
                        "run_id",
                    )
                },
            }
            for fn in (
                "promote1",
                "challenge3",
                "promote3",
                "rollback",
                "failed_gate",
                "credit_lineage",
            )
        ]
    if "drift" in config:
        root = Path(config["drift"])
        out["drift"] = [
            {
                k: val
                for k, val in row.items()
                if k
                in (
                    "mode",
                    "rejected",
                    "reference_start",
                    "reference_end",
                    "comparison_start",
                    "comparison_end",
                    "n",
                    "population",
                    "alert_rate",
                    "alert_disagreement",
                    "drift_flags",
                    "matured_performance",
                )
            }
            for row in read(inside(root, "comparison.json"))
        ]
        with inside(root, "shift/monitor/feature_and_score_drift.csv").open() as stream:
            import csv

            out["features"] = [
                {
                    k: row[k]
                    for k in (
                        "feature",
                        "kind",
                        "psi",
                        "ks",
                        "wasserstein",
                        "js_divergence",
                        "drift_flag",
                    )
                }
                for row in csv.DictReader(stream)
            ]
    if "replay" in config:
        left, right = [read(inside(Path(p), "manifest.json")) for p in config["replay"]]
        out["replay"] = {
            "identical": left["prediction_hash"] == right["prediction_hash"],
            "rows": left["rows"],
            "version": left["version"],
        }
    return out


def build_table(db, table, path, output, mode):
    reader = (
        "read_parquet(?)"
        if path.suffix == ".parquet"
        else "read_csv(?, header=true, sample_size=20000)"
    )
    selected = table.fields.split()
    fields = [
        f"cast({col} as double)/100 as {col.removesuffix('_cents')}_usd"
        if col.endswith("_cents")
        else f"cast({col} as varchar) as {col}"
        if col.strip('"') == table.date
        or col in table.filters.split()
        and col in ("cutoff", "forecast_date")
        else col
        for col in selected
    ]
    clause = (
        f"where {table.where}"
        if table.where and not table.where.startswith("qualify")
        else table.where
    )
    transform = f"with src as (select * from {reader}) select {', '.join(fields)} from src {clause}"
    curve_group = {
        "pr.csv": ("model", "recall", "precision"),
        "roc.csv": ("model", "fpr", "tpr"),
        "roc_pr_calibration.csv": ("model, kind", "x", "y"),
    }.get(Path(table.file).name)
    if curve_group:
        group, x, y = curve_group
        transform = f"""select * exclude(rn, sample_count, peak) from (
            select *, row_number() over(partition by {group} order by {x} nulls last, {y} nulls last) rn,
            count(*) over(partition by {group}) sample_count, row_number() over(partition by {group} order by {y} desc nulls last, {x}) peak
            from ({transform})
        ) where rn = 1 or rn = sample_count or (rn - 1) % greatest(1, ceil(sample_count / 200.0)::int) = 0
            or peak = 1"""

    if table.cap and mode == "demo":
        transform += f" order by alert_rank, transaction_id limit {table.cap}"
    db.execute(f"create or replace temp table prepared as {transform}", [str(path)])
    columns = {r[0]: r[1] for r in db.execute("describe prepared").fetchall()}
    rows = db.execute("select count(*) from prepared").fetchone()[0]
    if not rows:
        raise ValueError(f"empty required artifact: {table.file}")
    db.execute("copy prepared to ? (format parquet, compression zstd)", [str(output)])
    periods = (
        db.execute(
            f'select min("{table.date}"), max("{table.date}") from prepared'
        ).fetchone()
        if table.date
        else (None, None)
    )
    return {
        "columns": columns,
        "rows": rows,
        "sha256": checksum(output),
        "source_sha256": checksum(path),
        "source_file": table.file,
        "first": periods[0],
        "last": periods[1],
        "domain": table.source,
        "sampling": f"First {table.cap} ranked alerts"
        if table.cap and mode == "demo"
        else "Curve endpoints, peak and approximately 200 ordered points per model and curve"
        if curve_group
        else "All projected rows",
    }


def build(config_path, output, mode):
    config = read(config_path)
    if (
        not config
        or not config.keys() <= set(PROFILES)
        or mode not in ("demo", "local")
    ):
        raise ValueError("expected named terminal profiles and demo or local mode")
    output = output.resolve()
    if output.exists():
        raise ValueError(
            "terminal output already exists; choose a new output directory"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=output.parent) as directory,
        closing(duckdb.connect(config={"threads": 2, "memory_limit": "350MB"})) as db,
    ):
        staging = Path(directory) / "bundle"
        staging.mkdir()
        summary = {"version": 1, "mode": mode, "profiles": {}}
        for profile, inputs in config.items():
            bank = staging / profile
            bank.mkdir()
            roots = {key: Path(inputs[key]) for key in CLASSES}
            reports = {
                key: read(inside(root, "manifest.json")) for key, root in roots.items()
            }
            source = {
                key: provenance(key, reports[key], inputs["snapshots"]) for key in roots
            }
            if (
                source["anomaly"]["fingerprint"] != source["scoring"]["fingerprint"]
                or reports["anomaly"]["feature_fingerprint"]
                != reports["scoring"]["feature_fingerprint"]
            ):
                raise ValueError("anomaly training and replay fingerprints disagree")
            for name, field, expected in (
                ("credit", "borrowers", (2000, 20000, 100000)),
                ("market", "days", (1260, 2520, 5040)),
                ("portfolio", "days", (1260, 2520, 5040)),
                ("anomaly", "transactions", (25000, 500000, 5000000)),
            ):
                if (
                    source[name]["snapshot"]["config"][field]
                    != expected[PROFILES.index(profile)]
                ):
                    raise ValueError(f"{name} run does not match profile {profile}")
            if "treasury" in inputs:
                treasury = Path(inputs["treasury"])
                tr = read(inside(treasury, "manifest.json"))
                fingerprint = hashlib.sha256(
                    json.dumps(
                        {k: v for k, v in tr.items() if k != "created_at"},
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                raw = raw_snapshot(treasury, "government_macro", fingerprint)
                if not tr["sources"] or any(
                    x["publisher"] != "TREASURY"
                    or not x["url"].startswith("https://home.treasury.gov/")
                    for x in tr["sources"]
                ):
                    raise ValueError("unsupported government publication source")
                source["treasury"] = {
                    "classification": "government_latest_snapshot",
                    "publication": "U.S. Department of the Treasury published par yield statistics",
                    "fingerprint": fingerprint,
                    "model_version": "descriptive snapshot",
                    "code_sha": None,
                    "snapshot": raw,
                    "scope": {
                        "frequency": "daily",
                        "native_unit": "percent_yield",
                        "historical_availability": "unknown",
                        "publisher": "U.S. Department of the Treasury",
                        "urls": [x["url"] for x in tr["sources"]],
                        "retrieval_dates": [x["retrieved_at"] for x in tr["sources"]],
                    },
                }
                roots["treasury"] = treasury
            built = {}
            for name, table in TABLES.items():
                if table.source not in roots:
                    continue
                raw_projection = name in ("economic_history", "market_returns")
                root = (
                    Path(inputs["snapshots"][table.source])
                    if raw_projection
                    else roots[table.source]
                )
                try:
                    built[name] = build_table(
                        db,
                        table,
                        inside(root, table.file),
                        bank / f"{name}.parquet",
                        mode,
                    )
                except duckdb.Error as exc:
                    raise ValueError(
                        f"invalid projection {profile}/{table.file}: {exc}"
                    ) from exc
            summary["profiles"][profile] = {
                "sources": source,
                "tables": built,
                "operations": operations(inputs),
            }
        write(staging / "manifest.json", summary)
        staging.rename(output)
    return {
        "mode": mode,
        "profiles": list(config),
        "bytes": sum(p.stat().st_size for p in output.rglob("*") if p.is_file()),
    }
