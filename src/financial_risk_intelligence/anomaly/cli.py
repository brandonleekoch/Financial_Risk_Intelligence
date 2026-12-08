"""CLI wiring for anomaly research and local model operations."""

from pathlib import Path


def arguments(commands, config_path):
    gen = commands.add_parser("anomaly-generate")
    gen.add_argument("--snapshot", type=Path, required=True)
    gen.add_argument(
        "--profile", choices=["small", "development", "research"], default="small"
    )
    gen.add_argument(
        "--profiles-config", type=Path, default=config_path("profiles.toml")
    )
    gen.add_argument("--seed", type=int, default=127)
    gen.add_argument("--prevalence", type=float, default=0.01)
    gen.add_argument("--severity", type=float, default=1.0)
    features = commands.add_parser("anomaly-features")
    features.add_argument("--snapshot", type=Path, required=True)
    features.add_argument("--output", type=Path, required=True)
    fit = commands.add_parser("anomaly-train")
    fit.add_argument("--snapshot", type=Path, required=True)
    fit.add_argument("--features", type=Path, required=True)
    fit.add_argument("--output", type=Path, required=True)
    fit.add_argument("--store", type=Path, default=Path("artifacts/mlops"))
    fit.add_argument("--seed", type=int, default=127)
    fit.add_argument("--train-size", type=int, default=50000)
    fit.add_argument("--eval-size", type=int, default=30000)
    fit.add_argument("--lof-size", type=int, default=2500)
    fit.add_argument("--review", type=float, default=0.01)
    fit.add_argument("--absolute-alerts", type=int, nargs="+", default=[20, 100])
    fit.add_argument("--models", nargs="+")
    fit.add_argument("--holdout", default="duplicate_payment")
    lifecycle = commands.add_parser("model-lifecycle")
    lifecycle.add_argument(
        "action",
        choices=[
            "inventory",
            "validate",
            "promote",
            "challenge",
            "rollback",
            "retire",
            "lineage",
            "register",
        ],
    )
    lifecycle.add_argument("--store", type=Path, default=Path("artifacts/mlops"))
    lifecycle.add_argument("--model")
    lifecycle.add_argument("--actor")
    lifecycle.add_argument("--reason")
    lifecycle.add_argument("--manifest", type=Path)
    score = commands.add_parser("anomaly-score")
    score.add_argument("--features", type=Path, required=True)
    score.add_argument("--output", type=Path, required=True)
    score.add_argument("--store", type=Path, default=Path("artifacts/mlops"))
    score.add_argument("--model", default="champion")
    score.add_argument("--batch-size", type=int, default=40000)
    score.add_argument("--since")
    score.add_argument("--until")
    monitor = commands.add_parser("model-monitor")
    monitor.add_argument("--features", type=Path, required=True)
    monitor.add_argument("--output", type=Path, required=True)
    monitor.add_argument("--store", type=Path, default=Path("artifacts/mlops"))
    monitor.add_argument("--model", default="champion")
    monitor.add_argument("--compare")
    monitor.add_argument("--snapshot", type=Path)
    monitor.add_argument("--since", required=True)
    monitor.add_argument("--until")
    monitor.add_argument("--as-of")
    monitor.add_argument("--label-delay", type=int, default=30)
    monitor.add_argument("--psi-limit", type=float, default=0.2)
    monitor.add_argument("--js-limit", type=float, default=0.1)
    monitor.add_argument("--missing-limit", type=float, default=0.1)
    drift = commands.add_parser("anomaly-drift")
    drift.add_argument("--snapshot", type=Path, required=True)
    drift.add_argument("--output", type=Path, required=True)
    drift.add_argument("--store", type=Path, default=Path("artifacts/mlops"))
    drift.add_argument("--model", default="champion")
    drift.add_argument("--since", required=True)
    drift.add_argument("--as-of", required=True)
    drift.add_argument("--seed", type=int, default=127)


COMMANDS = {
    "anomaly-generate",
    "anomaly-features",
    "anomaly-train",
    "anomaly-score",
    "model-lifecycle",
    "model-monitor",
    "anomaly-drift",
}


def run(args, parse_config):
    if args.command == "anomaly-generate":
        from .simulation import generate

        config = parse_config(args.profiles_config)[args.profile]
        config.pop("loans")
        manifest = generate(
            args.snapshot,
            **config,
            seed=args.seed,
            prevalence=args.prevalence,
            severity=args.severity,
        )
        return manifest["config"]
    if args.command == "anomaly-features":
        from .features import build

        data = build(args.snapshot, args.output)
        return {
            k: data[k] for k in ("rows", "storage_bytes", "seconds", "rss_kib_linux")
        }
    from .lifecycle import Store, lineage

    store = Store(args.store)
    if args.command == "anomaly-train":
        from .report import train

        result = train(
            args.snapshot,
            args.features,
            args.output,
            store,
            seed=args.seed,
            train_size=args.train_size,
            eval_size=args.eval_size,
            lof_size=args.lof_size,
            review=args.review,
            holdout=args.holdout,
            selected=args.models,
            absolute=args.absolute_alerts,
        )
        return {
            k: result[k] for k in ("registered", "datasets", "seconds", "rss_kib_linux")
        }
    if args.command == "model-lifecycle":
        if args.action == "inventory":
            return store.inventory()
        if args.action == "lineage" and args.manifest:
            return lineage(store, args.manifest)
        if args.action == "register" and args.model:
            return {"version": str(store.register(args.model).version)}
        if args.action == "validate" and args.model:
            return store.validate(args.model)
        if (
            args.action in {"promote", "rollback", "challenge", "retire"}
            and args.actor
            and args.reason
        ):
            return store.alias(args.model, args.action, args.actor, args.reason)
        raise ValueError("required lifecycle arguments are missing")
    if args.command == "anomaly-score":
        from .inference import inference

        return inference(
            store,
            args.model,
            args.features,
            args.output,
            batch_size=args.batch_size,
            since=args.since,
            until=args.until,
        )
    from .monitor import drift_demo, monitor

    if args.command == "anomaly-drift":
        return drift_demo(
            store,
            args.model,
            args.snapshot,
            args.output,
            since=args.since,
            asof=args.as_of,
            seed=args.seed,
        )
    return monitor(
        store,
        args.model,
        args.features,
        args.output,
        since=args.since,
        until=args.until,
        raw=args.snapshot,
        asof=args.as_of,
        label_delay=args.label_delay,
        psi_limit=args.psi_limit,
        js_limit=args.js_limit,
        missing_limit=args.missing_limit,
        compare=args.compare,
    )
