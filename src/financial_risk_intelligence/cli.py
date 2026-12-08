"""Local command-line entry points."""

import argparse
import json
import logging
import os
import tomllib
from contextlib import closing
from datetime import date
from pathlib import Path
from time import perf_counter

from .freddie import import_mortgage, load_mortgage
from .profiling import profile
from .public import fetch, load_public
from .synthetic import Profile, generate
from .warehouse import connect, load_synthetic

LOG = logging.getLogger("fri")


def config_path(name):
    local = Path("configs") / name
    return (
        local if local.is_file() else Path(__file__).with_name("default_config") / name
    )


def parse_config(path):
    with path.open("rb") as stream:
        return tomllib.load(stream)


def main():
    parser = argparse.ArgumentParser(prog="fri", description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/warehouse.duckdb"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    terminal = commands.add_parser("terminal-build-data")
    terminal.add_argument("--sources", type=Path, required=True)
    terminal.add_argument("--output", type=Path, required=True)
    terminal.add_argument("--mode", choices=("demo", "local"), default="demo")
    for name in ("workflow", "generate"):
        sub = commands.add_parser(name)
        sub.add_argument(
            "--profile", choices=["small", "development", "research"], default="small"
        )
        sub.add_argument(
            "--profiles-config", type=Path, default=config_path("profiles.toml")
        )
        sub.add_argument("--seed", type=int)
        sub.add_argument("--snapshot", type=Path, required=True)
        if name == "workflow":
            sub.add_argument("--report", type=Path, required=True)
            sub.add_argument(
                "--cutoff", type=date.fromisoformat, default=date(2017, 1, 1)
            )
    for name in ("validate", "load"):
        commands.add_parser(name).add_argument("snapshot", type=Path)
    acquire = commands.add_parser("acquire")
    acquire.add_argument(
        "provider", choices=["FRED", "ALFRED", "SEC", "FRENCH", "ALPHA_VANTAGE"]
    )
    acquire.add_argument("snapshot", type=Path)
    acquire.add_argument("--since", type=date.fromisoformat, default=date(2006, 1, 1))
    acquire.add_argument(
        "--series", nargs="+", help="Select configured FRED or ALFRED series"
    )
    acquire.add_argument("--full-universe", action="store_true")
    acquire.add_argument("--confirm-storage-rights", action="store_true")
    acquire.add_argument(
        "--providers-config", type=Path, default=config_path("providers.toml")
    )
    public = commands.add_parser("load-public")
    public.add_argument("snapshot", type=Path)
    public.add_argument(
        "--providers-config", type=Path, default=config_path("providers.toml")
    )
    mortgage = commands.add_parser("import-freddie")
    mortgage.add_argument("snapshot", type=Path)
    mortgage.add_argument("sources", type=Path, nargs="*")
    mortgage.add_argument("--layout", choices=["2026-07"], default="2026-07")
    mortgage.add_argument("--fixture", action="store_true")
    mortgage.add_argument("--confirm-storage-rights", action="store_true")
    report = commands.add_parser("profile")
    report.add_argument("report", type=Path)
    report.add_argument("--cutoff", type=date.fromisoformat, required=True)
    credit = commands.add_parser("credit")
    credit.add_argument("--snapshot", type=Path, required=True)
    credit.add_argument("--report", type=Path, required=True)
    credit.add_argument("--horizon", type=int, default=12)
    credit.add_argument(
        "--boundaries",
        type=date.fromisoformat,
        nargs=3,
        required=True,
        metavar=("TRAIN_END", "VALIDATION_END", "TEST_END"),
    )
    credit.add_argument("--stride", type=int, default=3)
    credit.add_argument("--seed", type=int, default=127)
    credit.add_argument("--threads", type=int, default=2)
    market_generate = commands.add_parser("market-generate")
    market_generate.add_argument("--snapshot", type=Path, required=True)
    market_generate.add_argument(
        "--profile", choices=["small", "development", "research"], default="small"
    )
    market_generate.add_argument(
        "--profiles-config", type=Path, default=config_path("market_profiles.toml")
    )
    market_generate.add_argument("--seed", type=int, default=127)
    market_generate.add_argument("--scenario", choices=["normal", "clustered"])
    market_risk = commands.add_parser("market-risk")
    market_risk.add_argument("--snapshot", type=Path, required=True)
    market_risk.add_argument("--report", type=Path, required=True)
    market_risk.add_argument("--seed", type=int, default=127)
    market_risk.add_argument(
        "--confidence", type=float, nargs="+", default=[0.95, 0.99]
    )
    market_risk.add_argument(
        "--window", type=int, default=750, help="Set zero for expanding history"
    )
    market_risk.add_argument("--refit", type=int, default=126)
    market_risk.add_argument("--draws", type=int, default=2048)
    market_risk.add_argument("--notional", type=float, default=1_000_000)
    market_risk.add_argument(
        "--weights", type=Path, help="JSON mapping from synthetic asset to weight"
    )
    market_risk.add_argument(
        "--horizon",
        type=int,
        default=1,
        help="Simulated weekdays per nonoverlapping block",
    )
    market_risk.add_argument(
        "--train-days",
        "--train-periods",
        type=int,
        help="Number of training horizon blocks",
    )
    market_risk.add_argument(
        "--validation-days",
        "--validation-periods",
        type=int,
        help="Number of validation horizon blocks",
    )
    market_risk.add_argument("--threads", type=int, default=2)
    archive = commands.add_parser("market-archive")
    archive.add_argument("--report", type=Path, required=True)
    archive.add_argument("--since", type=date.fromisoformat, default=date(2006, 1, 1))
    archive.add_argument("--until", type=date.fromisoformat, default=date.max)
    portfolio = commands.add_parser("portfolio-optimize")
    portfolio.add_argument("--snapshot", type=Path, required=True)
    portfolio.add_argument("--report", type=Path, required=True)
    portfolio.add_argument(
        "--config", type=Path, help="JSON with design, execution and limits objects"
    )
    portfolio.add_argument("--capital", type=float)
    portfolio.add_argument("--cost-bps", type=float)
    portfolio.add_argument("--window", type=int)
    portfolio.add_argument("--rebalance")
    portfolio.add_argument("--confidence", type=float)
    portfolio.add_argument("--seed", type=int, default=127)
    portfolio.add_argument("--threads", type=int, default=2)
    portfolio.add_argument("--train-days", type=int)
    portfolio.add_argument("--validation-days", type=int)
    portfolio.add_argument("--strategies", nargs="+")
    portfolio.add_argument("--fixed-design", action="store_true")
    portfolio.add_argument("--skip-robustness", action="store_true")
    macro_gen = commands.add_parser("macro-generate")
    macro_gen.add_argument("--snapshot", type=Path, required=True)
    macro_gen.add_argument(
        "--profile", choices=["small", "development", "research"], default="small"
    )
    macro_gen.add_argument("--seed", type=int, default=127)
    macro_gen.add_argument(
        "--profiles-config", type=Path, default=config_path("macro_profiles.toml")
    )
    macro_acquire = commands.add_parser("macro-acquire")
    macro_acquire.add_argument("--snapshot", type=Path, required=True)
    macro_acquire.add_argument(
        "--providers",
        nargs="+",
        choices=["BLS", "TREASURY", "FED_BOARD"],
        required=True,
    )
    macro_acquire.add_argument("--start-year", type=int, required=True)
    macro_acquire.add_argument("--end-year", type=int, required=True)
    macro_fit = commands.add_parser("macro-forecast")
    macro_fit.add_argument("--snapshot", type=Path, required=True)
    macro_fit.add_argument("--report", type=Path, required=True)
    macro_fit.add_argument("--stride", type=int, default=6)
    macro_fit.add_argument("--window", type=int, default=180)
    macro_fit.add_argument("--seed", type=int, default=127)
    macro_fit.add_argument("--threads", type=int, default=2)
    macro_describe = commands.add_parser("macro-government")
    macro_describe.add_argument("--snapshot", type=Path, required=True)
    macro_describe.add_argument("--report", type=Path, required=True)
    stress = commands.add_parser("stress-test")
    stress.add_argument("--macro-snapshot", type=Path, required=True)
    stress.add_argument("--credit-snapshot", type=Path, required=True)
    stress.add_argument("--market-snapshot", type=Path, required=True)
    stress.add_argument("--report", type=Path, required=True)
    stress.add_argument("--horizon", type=int, default=12)
    stress.add_argument("--draws", type=int, default=600)
    stress.add_argument("--seed", type=int, default=127)
    stress.add_argument("--threads", type=int, default=2)
    stress.add_argument("--notional", type=float, default=1_000_000)
    from .anomaly.cli import COMMANDS as anomaly_commands
    from .anomaly.cli import arguments as anomaly_arguments
    from .anomaly.cli import run as run_anomaly

    anomaly_arguments(commands, config_path)
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    started = perf_counter()
    try:
        if args.command == "terminal-build-data":
            from .terminal.prepare import build

            print(json.dumps(build(args.sources, args.output, args.mode), indent=2))
            return
        if args.command in anomaly_commands:
            os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
            os.environ.setdefault(
                "MPLCONFIGDIR", str(args.database.absolute().parent / ".matplotlib")
            )
            print(json.dumps(run_anomaly(args, parse_config), indent=2, default=str))
            return
        if args.command == "macro-generate":
            from .macro.data import generate as generate_macro

            config = parse_config(args.profiles_config)[args.profile]
            generate_macro(args.snapshot, config["months"], args.seed)
            return
        if args.command == "macro-acquire":
            from .macro.government import acquire as acquire_macro

            acquire_macro(args.snapshot, args.providers, args.start_year, args.end_year)
            return
        if args.command == "market-generate":
            from .market_risk.data import generate as generate_market

            config = parse_config(args.profiles_config)[args.profile]
            if args.scenario:
                config["scenario"] = args.scenario
            generate_market(args.snapshot, seed=args.seed, **config)
            LOG.info(
                "event=generated profile=%s seconds=%.3f",
                args.profile,
                perf_counter() - started,
            )
            return
        if args.command in {"workflow", "generate"}:
            values = parse_config(args.profiles_config)[args.profile]
            if args.seed is not None:
                values["seed"] = args.seed
            manifest = generate(args.snapshot.resolve(), Profile(**values))
            LOG.info(
                "event=generated profile=%s parts=%d seconds=%.3f",
                args.profile,
                len(manifest["files"]),
                perf_counter() - started,
            )
            if args.command == "generate":
                return
        if args.command == "acquire":
            fetch(
                args.snapshot,
                args.provider,
                parse_config(args.providers_config),
                args.since,
                full_universe=args.full_universe,
                rights_confirmed=args.confirm_storage_rights,
                series_ids=args.series,
            )
            LOG.info(
                "event=acquired provider=%s snapshot=%s", args.provider, args.snapshot
            )
            return
        if args.command == "import-freddie" and args.sources:
            import_mortgage(
                args.snapshot,
                args.sources,
                args.layout,
                fixture=args.fixture,
                rights_confirmed=args.confirm_storage_rights,
            )
        database = ":memory:" if args.command == "validate" else args.database
        os.environ.setdefault(
            "MPLCONFIGDIR", str(args.database.absolute().parent / ".matplotlib")
        )
        with closing(connect(database)) as db:
            if args.command in {"load", "validate", "workflow"}:
                checks = load_synthetic(
                    db,
                    args.snapshot.resolve(),
                    validate_only=args.command == "validate",
                )
                LOG.info(
                    "event=validated checks=%d seconds=%.3f",
                    len(checks),
                    perf_counter() - started,
                )
            if args.command == "import-freddie":
                load_mortgage(
                    db,
                    args.snapshot,
                    fixture=args.fixture,
                    rights_confirmed=args.confirm_storage_rights,
                )
            if args.command == "load-public":
                load_public(
                    db,
                    args.snapshot.resolve(),
                    parse_config(args.providers_config)["source"],
                )
            if args.command in {"market-risk", "market-archive"}:
                from .market_risk.report import archive_report
                from .market_risk.report import experiment as market_experiment

                if args.command == "market-risk":
                    result = market_experiment(
                        db,
                        args.snapshot,
                        args.report,
                        seed=args.seed,
                        levels=args.confidence,
                        window=args.window,
                        refit=args.refit,
                        draws=args.draws,
                        notional=args.notional,
                        custom=json.loads(args.weights.read_text())
                        if args.weights
                        else None,
                        train_days=args.train_days,
                        validation_days=args.validation_days,
                        threads=args.threads,
                        horizon=args.horizon,
                    )
                else:
                    result = archive_report(db, args.report, args.since, args.until)
                print(json.dumps(result, indent=2))
            if args.command == "portfolio-optimize":
                from .portfolio.optimize import Limits
                from .portfolio.report import experiment as portfolio_experiment
                from .portfolio.research import Design, Execution

                config = json.loads(args.config.read_text()) if args.config else {}
                if set(config) - {"design", "execution", "limits"}:
                    raise ValueError("unknown portfolio configuration section")
                design = config.get("design", {})
                execution = config.get("execution", {})
                design.update(
                    {
                        k: v
                        for k, v in {
                            "window": args.window,
                            "frequency": args.rebalance,
                        }.items()
                        if v is not None
                    }
                )
                execution.update(
                    {
                        k: v
                        for k, v in {
                            "capital": args.capital,
                            "cost_bps": args.cost_bps,
                            "confidence": args.confidence,
                        }.items()
                        if v is not None
                    }
                )
                result = portfolio_experiment(
                    db,
                    args.snapshot,
                    args.report,
                    design=Design(**design),
                    execution=Execution(**execution),
                    limits=Limits(**config.get("limits", {"maximum": 0.7})),
                    threads=args.threads,
                    seed=args.seed,
                    tune=not args.fixed_design,
                    stress=not args.skip_robustness,
                    strategies=args.strategies,
                    training=args.train_days,
                    validation=args.validation_days,
                )
                print(json.dumps(result, indent=2))
            if args.command in {"macro-forecast", "macro-government", "stress-test"}:
                from .macro.report import forecasting, government_report, stress_test

                if args.command == "macro-forecast":
                    result = forecasting(
                        db,
                        args.snapshot,
                        args.report,
                        stride=args.stride,
                        window=args.window,
                        seed=args.seed,
                        threads=args.threads,
                    )
                elif args.command == "macro-government":
                    result = government_report(db, args.report, args.snapshot)
                else:
                    result = stress_test(
                        db,
                        args.macro_snapshot,
                        args.credit_snapshot,
                        args.market_snapshot,
                        args.report,
                        horizon=args.horizon,
                        draws=args.draws,
                        seed=args.seed,
                        threads=args.threads,
                        notional=args.notional,
                    )
                print(json.dumps(result, indent=2))
            if args.command == "credit":
                from .credit.report import experiment

                print(
                    json.dumps(
                        experiment(
                            db,
                            args.snapshot,
                            args.report,
                            months=args.horizon,
                            boundaries=args.boundaries,
                            stride=args.stride,
                            seed=args.seed,
                            threads=args.threads,
                        ),
                        indent=2,
                    )
                )
            if args.command in {"profile", "workflow"}:
                print(json.dumps(profile(db, args.report, args.cutoff), indent=2))
        LOG.info(
            "event=finished command=%s seconds=%.3f",
            args.command,
            perf_counter() - started,
        )
    except Exception as error:
        LOG.error("event=failed command=%s error=%s", args.command, error)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
