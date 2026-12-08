"""Local MLflow research registry with declarative, integrity-checked model artifacts."""

import fcntl
import hashlib
import json
import re
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from .features import INPUTS, SCHEMA
from .models import validate_artifact

EXPERIMENT = "financial-transaction-anomalies"
REGISTRY = "fri-transaction-anomalies"
HEX = re.compile(r"^[a-f0-9]{64}$")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False, default=str) + "\n")


def versions():
    return {
        k: version(k)
        for k in (
            "mlflow",
            "numpy",
            "scipy",
            "scikit-learn",
            "pandas",
            "duckdb",
            "pyarrow",
        )
    }


def code_version():
    return (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        or None
    )


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        dbpath = self.root / "tracking.sqlite"
        if dbpath.is_symlink():
            raise ValueError("tracking database cannot be a symlink")
        uri = f"sqlite:///{dbpath}"
        self.client = MlflowClient(tracking_uri=uri, registry_uri=uri)

    def file(self, uri, filename, *, maximum=1_000_000):
        parsed = urlparse(uri)
        if (
            parsed.scheme not in {"", "file"}
            or parsed.netloc
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("only verified local registry artifacts are supported")
        directory = Path(unquote(parsed.path)).resolve()
        root = (self.root / "artifacts").resolve()
        path = (directory / filename).resolve()
        if (
            not root.is_relative_to(self.root)
            or not path.is_relative_to(root)
            or path.parent != directory
        ):
            raise ValueError("artifact path escapes the controlled local store")
        if not path.is_file() or path.stat().st_size > maximum:
            raise ValueError("missing or oversized controlled artifact")
        return path

    def experiment(self, name):
        existing = self.client.get_experiment_by_name(name)
        if existing:
            return existing.experiment_id
        output = (self.root / "artifacts" / name).resolve()
        if not output.is_relative_to(self.root):
            raise ValueError("tracking artifact root escapes the local store")
        return self.client.create_experiment(name, artifact_location=output.as_uri())

    @contextmanager
    def run(self, model, *, experiment=EXPERIMENT, tags=None):
        run = self.client.create_run(
            self.experiment(experiment),
            tags={
                "model_family": model,
                "fri.provenance": "project-local",
                **(tags or {}),
            },
            run_name=model,
        )
        try:
            yield run
        except Exception as error:
            self.client.set_tag(run.info.run_id, "failure", str(error)[:600])
            self.client.set_terminated(run.info.run_id, "FAILED")
            raise
        else:
            self.client.set_terminated(run.info.run_id, "FINISHED")

    def register(self, run_id):
        run = self.client.get_run(run_id)
        if (
            run.info.status != "FINISHED"
            or run.data.tags.get("fri.provenance") != "project-local"
        ):
            raise ValueError("registration requires a finished project run")
        source = run.info.artifact_uri.rstrip("/") + "/model"
        artifact = self.file(source, "model.json")
        validate_artifact(json.loads(artifact.read_text()))
        try:
            self.client.get_registered_model(REGISTRY)
        except MlflowException as error:
            if error.error_code != "RESOURCE_DOES_NOT_EXIST":
                raise
            self.client.create_registered_model(
                REGISTRY, description="Local synthetic anomaly candidates"
            )
        seen = self.client.search_model_versions(
            f"name = '{REGISTRY}' and run_id = '{run_id}'"
        )
        if seen:
            return seen[0]
        tags = {
            "status": "candidate",
            "schema": SCHEMA,
            "model_sha256": digest(artifact),
            "training_fingerprint": run.data.tags["data_fingerprint"],
            "reference_sha256": digest(
                self.file(source, "reference.parquet", maximum=20_000_000)
            ),
            "evaluation_sha256": digest(self.file(source, "evaluation.json")),
        }
        return self.client.create_model_version(
            REGISTRY, source, run_id=run_id, tags=tags
        )

    def resolve(self, selector):
        if selector in {"champion", "challenger"}:
            result = self.client.get_model_version_by_alias(REGISTRY, selector)
        elif str(selector).isascii() and str(selector).isdigit() and int(selector) > 0:
            result = self.client.get_model_version(REGISTRY, str(selector))
        else:
            raise ValueError(
                "model selector must be an explicit version, champion or challenger"
            )
        if result.tags.get("status") == "retired":
            raise ValueError("retired model cannot be resolved for inference")
        return result

    def verify(self, model_version):
        run = self.client.get_run(model_version.run_id)
        tag = model_version.tags
        if (
            tag.get("schema") != SCHEMA
            or run.info.status != "FINISHED"
            or not HEX.fullmatch(tag.get("training_fingerprint", ""))
        ):
            raise ValueError("registry metadata or data fingerprint invalid")
        model = self.file(model_version.source, "model.json")
        evaluation = self.file(model_version.source, "evaluation.json")
        reference = self.file(
            model_version.source, "reference.parquet", maximum=20_000_000
        )
        for path, key in [
            (model, "model_sha256"),
            (evaluation, "evaluation_sha256"),
            (reference, "reference_sha256"),
        ]:
            if digest(path) != tag.get(key):
                raise ValueError(f"artifact integrity check failed: {path.name}")
        record = json.loads(evaluation.read_text())
        artifact = validate_artifact(json.loads(model.read_text()))
        if (
            record["inputs"] != INPUTS
            or record["schema"] != SCHEMA
            or record["training_fingerprint"] != tag["training_fingerprint"]
            or record["training_fingerprint"] != run.data.tags.get("data_fingerprint")
            or record["datasets"]["source"] not in {"synthetic", "synthetic_anomaly"}
            or not record["bounds"]["start"]
            < record["bounds"]["validation"]
            < record["bounds"]["test"]
            < record["bounds"]["end"]
            or not all(
                record["gates"].get(key) is True
                for key in (
                    "temporal",
                    "finite_scores",
                    "threshold_verified",
                    "portable_parity",
                    "complete_evaluation",
                )
            )
            or not all(
                record["metrics"][split].get("n", 0) > 0
                for split in ("train", "validation", "test")
            )
            or any(
                record["dependencies"][k] != versions()[k]
                for k in ("numpy", "scipy", "scikit-learn")
            )
        ):
            raise ValueError("candidate did not satisfy validation gates")
        return artifact, record, reference

    def validate(self, selector):
        v = self.resolve(selector)
        try:
            _, record, _ = self.verify(v)
        except (ValueError, KeyError, TypeError) as error:
            self.client.set_model_version_tag(
                REGISTRY, v.version, "validation", "failed"
            )
            return {"version": str(v.version), "passed": False, "reason": str(error)}
        self.client.set_model_version_tag(REGISTRY, v.version, "validation", "passed")
        return {"version": str(v.version), "passed": True, "checks": record["gates"]}

    def alias(self, selector, action, actor, reason):
        if (
            action not in {"promote", "challenge", "rollback", "retire"}
            or not actor.strip()
            or not reason.strip()
        ):
            raise ValueError("explicit actor, action and approval context are required")
        with (self.root / "lifecycle.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            log = self.root / "lifecycle.jsonl"
            history = (
                [json.loads(line) for line in log.read_text().splitlines()]
                if log.exists()
                else []
            )
            alias = "challenger" if action == "challenge" else "champion"
            model_info = self.client.get_registered_model(REGISTRY)
            previous = model_info.aliases.get(alias)
            if action == "rollback" and selector is None:
                if previous is None:
                    raise ValueError("no current champion to roll back")
                change = next(
                    (
                        row
                        for row in reversed(history)
                        if row["action"] in {"promote", "rollback"}
                        and row["new"] == str(previous)
                        and row.get("previous")
                    ),
                    None,
                )
                if change is None:
                    raise ValueError("no recorded prior champion")
                selector = change["previous"]
            version_info = self.resolve(selector)
            target = str(version_info.version)
            if action == "retire":
                if target in {str(v) for v in model_info.aliases.values()}:
                    raise ValueError("move active aliases before retirement")
                self.client.set_model_version_tag(REGISTRY, target, "status", "retired")
            else:
                result = self.validate(target)
                if not result["passed"]:
                    with log.open("a") as stream:
                        stream.write(
                            json.dumps(
                                {
                                    "time": datetime.now(UTC).isoformat(),
                                    "action": "blocked",
                                    "requested_action": action,
                                    "alias": alias,
                                    "previous": previous,
                                    "new": target,
                                    "actor": actor,
                                    "reason": reason,
                                    "failure": result["reason"],
                                }
                            )
                            + "\n"
                        )
                    raise ValueError(f"promotion blocked: {result['reason']}")
                self.client.set_registered_model_alias(REGISTRY, alias, target)
                self.client.set_model_version_tag(
                    REGISTRY, target, "last_approval_actor", actor
                )
                self.client.set_model_version_tag(
                    REGISTRY, target, "last_approval_context", reason
                )
            comparison = {}
            if action != "retire":
                _, belief, _ = self.verify(version_info)
                comparison = {
                    "candidate_validation_ap": belief["metrics"]["validation"].get(
                        "average_precision"
                    ),
                    "candidate_validation_prevalence": belief["metrics"][
                        "validation"
                    ].get("prevalence"),
                }
                if previous:
                    prior = self.client.get_model_version(REGISTRY, str(previous))
                    comparison["prior_validation_ap"] = self.client.get_run(
                        prior.run_id
                    ).data.metrics.get("validation.average_precision")
            event = {
                "time": datetime.now(UTC).isoformat(),
                "action": action,
                "alias": alias,
                "previous": str(previous) if previous is not None else None,
                "new": target,
                "actor": actor,
                "reason": reason,
                **comparison,
            }
            with log.open("a") as stream:
                stream.write(json.dumps(event) + "\n")
            return event

    def inventory(self):
        info = self.client.get_registered_model(REGISTRY)
        return {
            "aliases": dict(info.aliases),
            "versions": [
                {
                    "version": str(m.version),
                    "run_id": m.run_id,
                    "source": m.source,
                    "tags": dict(m.tags),
                }
                for m in self.client.search_model_versions(f"name = '{REGISTRY}'")
            ],
        }


def lineage(store, manifest):
    data = json.loads(manifest.read_text())
    fingerprint = (
        data.get("fingerprint")
        or data.get("data_fingerprint")
        or data.get("macro_fingerprint")
    )
    if (
        manifest.name != "manifest.json"
        or not isinstance(fingerprint, str)
        or not HEX.fullmatch(fingerprint)
    ):
        raise ValueError("expected a fingerprinted prior financial workflow manifest")
    record = {
        k: data[k]
        for k in (
            "model_version",
            "code_sha",
            "boundaries_exclusive",
            "split",
            "thresholds",
            "model_config",
            "dependencies",
        )
        if k in data
    }
    record.update(
        fingerprint=fingerprint,
        manifest_sha256=digest(manifest),
        manifest_path=str(manifest.resolve()),
        python=sys.version.split()[0],
        usage="lineage only; rerun original workflow for inference",
    )
    credit = {}
    for cohort, details in data.get("cohorts", {}).items():
        credit[cohort] = {
            "selected": details["pd"]["selected_raw"],
            "metrics": details["pd"]["test"]["selected"],
        }
    record["credit_evaluation"] = credit
    with store.run(
        "financial-research-lineage", experiment="financial-research-lineage"
    ) as run:
        store.client.log_dict(run.info.run_id, record, "lineage.json")
        store.client.log_param(run.info.run_id, "data_fingerprint", fingerprint)
        for cohort, details in credit.items():
            for key, value in details["metrics"].items():
                if isinstance(value, (int, float)) and np.isfinite(value):
                    store.client.log_metric(
                        run.info.run_id, f"{cohort}.test.{key}", value
                    )
    return {"run_id": run.info.run_id, **record}
