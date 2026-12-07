"""Bounded verified model inference and ranked, label-free alert artifacts."""

import hashlib
import resource
from datetime import UTC, datetime
from time import perf_counter

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits

from ..warehouse import quoted_list
from .features import INPUTS, KEYS, SCHEMA, connect, read_features
from .lifecycle import dump
from .models import explain, portable_score


def inference(
    store, selector, features, output, *, batch_size=40000, since=None, until=None
):
    if not 1 <= batch_size <= 150000:
        raise ValueError("invalid scoring batch size")
    start = perf_counter()
    info, fingerprint, files = read_features(features)
    registered = store.resolve(selector)
    model, _, _ = store.verify(registered)
    output.mkdir(parents=True, exist_ok=False)
    score_directory = output / "scores"
    score_directory.mkdir()
    timestamp = datetime.now(UTC).isoformat()
    count = alerts = 0
    files_out = []
    with threadpool_limits(limits=2):
        for path in files:
            for batch in pq.ParquetFile(path).iter_batches(
                batch_size=batch_size, columns=KEYS + INPUTS
            ):
                frame = batch.to_pandas()
                if since is not None:
                    frame = frame[frame.timestamp.ge(pd.Timestamp(since))]
                if until is not None:
                    frame = frame[frame.timestamp.lt(pd.Timestamp(until))]
                if frame.empty:
                    continue
                score = portable_score(model, frame)
                if not np.isfinite(score).all():
                    raise ValueError("inference returned nonfinite scores")
                mask = score >= model["threshold"]
                result = frame[KEYS].assign(score=score, alert=mask)
                result["reason_codes"] = ""
                result["top_logit_contribution"] = ""
                if mask.any():
                    reasons = explain(model, frame[mask])
                    result.loc[mask, reasons.columns] = reasons
                file = score_directory / f"scores-{len(files_out):05}.parquet"
                result.to_parquet(file, index=False, compression="zstd")
                files_out.append(str(file.resolve()))
                count += len(frame)
                alerts += int(mask.sum())
    if not count:
        raise ValueError("empty scoring population")
    with connect(output / ".spill") as db:
        sources = quoted_list(files_out)
        db.register(
            "job_metadata",
            pd.DataFrame(
                [
                    {
                        "data_fingerprint": info["source_fingerprint"],
                        "scoring_timestamp": timestamp,
                        "model_name": model["name"],
                        "model_version": str(registered.version),
                        "feature_schema": SCHEMA,
                        "threshold": model["threshold"],
                        "experiment_run_id": registered.run_id,
                        "source_classification": info["source_classification"],
                    }
                ]
            ),
        )
        db.execute(
            f"""
            copy (select sha256(data_fingerprint || ':' || transaction_id::varchar || ':' || experiment_run_id) as alert_id,
                    transaction_id,borrower_id,timestamp as event_timestamp,amount_cents,
                    scoring_timestamp,model_name,model_version,feature_schema,
                    score as raw_anomaly_score,'higher_is_more_anomalous' as score_direction,threshold,
                    alert,row_number() over(order by score desc,timestamp,transaction_id) as alert_rank,
                    reason_codes,top_logit_contribution,data_fingerprint,experiment_run_id,source_classification
                 from read_parquet({sources}) cross join job_metadata where alert order by alert_rank)
             to ? (format parquet,compression zstd)
        """,
            [str((output / "alerts.parquet").resolve())],
        )
    seconds = perf_counter() - start
    record = {
        "version": str(registered.version),
        "requested_selector": selector,
        "source": info["source_classification"],
        "source_fingerprint": info["source_fingerprint"],
        "feature_fingerprint": fingerprint,
        "schema": SCHEMA,
        "run_id": registered.run_id,
        "model_sha256": registered.tags["model_sha256"],
        "threshold": model["threshold"],
        "rows": count,
        "alert_rows": alerts,
        "since": str(since) if since else None,
        "until": str(until) if until else None,
        "seconds": seconds,
        "rows_per_second": count / seconds,
        "rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "files": ["scores/", "alerts.parquet", "manifest.json"],
        "scoring_timestamp": timestamp,
        "prediction_hash": hashlib.sha256(
            "".join(
                hashlib.sha256(
                    (score_directory / f"scores-{i:05}.parquet").read_bytes()
                ).hexdigest()
                for i in range(len(files_out))
            ).encode()
        ).hexdigest(),
        "storage_bytes": sum(p.stat().st_size for p in output.rglob("*.parquet")),
    }
    dump(output / "manifest.json", record)
    return record
