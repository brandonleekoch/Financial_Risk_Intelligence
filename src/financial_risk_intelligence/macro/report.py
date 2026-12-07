"""Reproducible economic forecasts and separately accounted stress outputs."""

import json
import resource
import subprocess
from importlib.metadata import version
from time import perf_counter

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..market_risk.data import load as load_market
from ..market_risk.report import chart, write
from ..warehouse import load_synthetic, verified_manifest
from .classification import linked_credit, recession
from .data import VARS, load, transform
from .forecast import evaluate, observed_panel, quarterly, stationarity
from .stress import (
    SCENARIOS,
    TRANSMISSION,
    bond,
    bond_shocks,
    credit_book,
    credit_projection,
    curve_analytics,
    market_projection,
    market_weights,
    scenarios,
)


def metadata(root, started, **fields):
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    info = {
        "model_version": "economic-risk-1",
        "code_sha": git.stdout.strip() or None,
        "packages": {
            k: version(k)
            for k in (
                "numpy",
                "pandas",
                "scipy",
                "statsmodels",
                "scikit-learn",
                "duckdb",
                "pyarrow",
                "cvxpy",
            )
        },
        "runtime_seconds": perf_counter() - started,
        "peak_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "files": sorted(f.name for f in root.iterdir()) + ["manifest.json"],
        **fields,
    }
    (root / "manifest.json").write_text(
        json.dumps(info, indent=2, default=str, allow_nan=False) + "\n"
    )
    return {k: info[k] for k in ("runtime_seconds", "peak_rss_kib_linux")}


def government_report(db, root, source):
    start = perf_counter()
    data = load(db, source, "government_macro")
    rows = data.targets("final")
    descriptions = db.execute(
        """
        select s.series, first(s.definition) definition, first(s.unit) unit, first(s.frequency) frequency,
               first(s.seasonal_adjustment) seasonal_adjustment, count(*) observations,
               count(o.value) observed, min(o.observation) first_observation, max(o.observation) last_observation
        from macro.series s join macro.observations o using (fingerprint, series)
        where fingerprint = ? group by s.series order by s.series
        """,
        [data.fingerprint],
    ).df()
    root.mkdir(parents=True, exist_ok=False)
    write(descriptions, root, "government_series")
    wide = rows.pivot(index="observation", columns="series", values="value")
    monthly, statistics = [], []
    for series in [
        "CUUR0000SA0",
        "CUSR0000SA0",
        "CUSR0000SA0L1E",
        "LNS14000000",
        "CES0000000001",
        "AIP_SA_IX",
        "AIP_IX",
    ]:
        if series not in wide:
            continue
        original = wide[series].dropna()
        native = (
            original if series == "LNS14000000" else transform(original, "M", "yoy")
        )
        monthly.append(
            pd.DataFrame(
                {
                    "date": native.index,
                    "series": series,
                    "value": native.to_numpy(),
                    "unit": "percent" if series == "LNS14000000" else "decimal_yoy",
                }
            )
        )
        statistics.append(
            {
                "series": series,
                "latest_value": original.iloc[-1],
                "latest_date": original.index[-1],
                "distribution_mean": original.mean(),
            }
        )
    if monthly:
        write(pd.concat(monthly), root, "monthly_transforms")
        write(pd.DataFrame(statistics), root, "monthly_summary")
    treasury = [c for c in wide if c.startswith("ust_")]
    if treasury:
        panel = (
            wide[treasury]
            .dropna(how="all")
            .rename(columns=lambda x: x.removeprefix("ust_"))
            / 100
        )
        curves, pca = curve_analytics(panel, panel.index[int(len(panel) * 0.75)])
        write(curves.reset_index(), root, "treasury_curves")
        write(
            pca.assign(explained_variance=str(pca.attrs.get("explained_variance"))),
            root,
            "yield_pca",
            index=True,
        )
        write(bond_shocks(panel["10y"].dropna().iloc[-1]), root, "bond_repricing")

        def draw(ax):
            labels = sorted(
                panel.columns, key=lambda x: int(x[:-1]) / (12 if x[-1] == "m" else 1)
            )
            for i in (0, len(panel) // 2, len(panel) - 1):
                ax.plot(
                    labels,
                    panel.iloc[i][labels] * 100,
                    label=str(panel.index[i].date()),
                )
            ax.legend()

        chart(
            root, "yield_curve", draw, "U.S. Treasury par yields", "Maturity", "Percent"
        )
    strict = len(data.asof(pd.Timestamp.today().normalize()))
    return {
        "observed_rows": len(rows),
        "strict_asof_rows": strict,
        **metadata(
            root,
            start,
            classification="government_latest_snapshot_descriptive",
            fingerprint=data.fingerprint,
            source=data.manifest,
            strict_asof_rows=strict,
        ),
    }


def forecasting(db, source, root, *, stride=6, window=180, seed=127, threads=2):
    if not 1 <= threads <= 8 or seed < 0:
        raise ValueError("invalid seed or thread count")
    started = perf_counter()
    snapshot = load(db, source, "synthetic_macro")
    root.mkdir(parents=True, exist_ok=False)
    with threadpool_limits(limits=threads):
        monthly, summary, fits, split = evaluate(snapshot, stride=stride, window=window)
        monthly.to_parquet(root / "monthly_forecasts.parquet", index=False)
        write(summary, root, "forecast_comparison")
        q, q_summary = quarterly(snapshot)
        write(q, root, "quarterly_forecasts")
        write(q_summary, root, "quarterly_comparison")
        pd.DataFrame(fits).to_json(
            root / "model_fits.jsonl", orient="records", lines=True, date_format="iso"
        )
        truth = (
            db.execute("select * from macro_simulation.outcomes order by observation")
            .df()
            .set_index("observation")
        )
        train_end = pd.Timestamp(split["validation_start"])
        vintage = observed_panel(snapshot, train_end)
        write(pd.DataFrame(stationarity(vintage)), root, "unit_root_diagnostics")
        predictor_rows = snapshot.asof(truth.index[-1])
        all_releases = db.execute(
            "select series, observation, initial_publication, vintage, available_on, release_no, value from macro.observations where fingerprint = ?",
            [snapshot.fingerprint],
        ).df()
        releases = all_releases.assign(
            lag_days=(all_releases.available_on - all_releases.observation).dt.days
        )
        vintage_audit = []
        for date in sorted(monthly.origin.unique()):
            known = (
                snapshot.asof(date)
                .sort_values("observation")
                .drop_duplicates("series", keep="last")
            )
            vintage_audit.append(known.assign(origin=date))
        write(
            pd.concat(vintage_audit, ignore_index=True),
            root,
            "forecast_origin_vintages",
        )
        write(
            releases.groupby(["series", "release_no"], as_index=False).agg(
                observations=("value", "size"),
                average_availability_lag_days=("lag_days", "mean"),
            ),
            root,
            "vintage_diagnostics",
        )
        first = snapshot.targets("first").pivot(
            index="observation", columns="series", values="value"
        )
        final = snapshot.targets("final").pivot(
            index="observation", columns="series", values="value"
        )
        revision = final - first
        write(
            revision.abs().mean().rename("mean_absolute_revision").reset_index(),
            root,
            "revision_magnitude",
        )
        summary_series = first.describe().T.reset_index(names="series")
        write(summary_series, root, "economic_descriptive")
        write(first[VARS].corr(), root, "economic_correlation", index=True)
        lead = pd.DataFrame(
            {
                "lag_months": range(-12, 13),
                "slope_growth_correlation": [
                    first.slope.corr(first.growth.shift(-i)) for i in range(-12, 13)
                ],
                "spread_unemployment_correlation": [
                    first.credit_spread.corr(first.unemployment.shift(-i))
                    for i in range(-12, 13)
                ],
            }
        )
        write(lead, root, "lead_lag_correlation")
        write(
            first[VARS].rolling(12).std().reset_index(),
            root,
            "economic_rolling_volatility",
        )
        write(
            first[VARS].groupby(truth.recession).mean().reset_index(),
            root,
            "recession_descriptive",
        )
        preds, results, events, reliability = recession(snapshot, truth, seed)
        write(preds, root, "recession_probabilities")
        write(results, root, "recession_metrics")
        write(events, root, "recession_event_detection")
        write(reliability, root, "recession_calibration")
        credit, credit_scores, pairs = linked_credit(snapshot, truth, seed)
        write(credit, root, "linked_credit_metrics")
        credit_scores.to_parquet(
            root / "linked_credit_predictions.parquet", index=False
        )
        (root / "linked_credit_paired.json").write_text(
            json.dumps(pairs, indent=2) + "\n"
        )
        panel = (
            first[["treasury_3m", "treasury_2y", "treasury_10y"]]
            .dropna()
            .rename(columns=lambda x: x.removeprefix("treasury_"))
        )
        curves, pca = curve_analytics(panel, train_end)
        write(curves.reset_index(), root, "synthetic_yield_curves")
        write(
            pca.assign(explained_variance=str(pca.attrs.get("explained_variance"))),
            root,
            "yield_pca",
            index=True,
        )
        write(bond_shocks(panel["10y"].iloc[-1]), root, "bond_repricing")
    chart(
        root,
        "economic_indicators",
        lambda ax: (100 * first[["growth", "inflation", "unemployment"]]).plot(ax=ax),
        "Synthetic first-release indicators",
        "Simulation date",
        "Percent or monthly log change × 100",
    )
    chart(
        root,
        "recession_probability",
        lambda ax: (
            preds.query("horizon == 6")
            .pivot(index="origin", columns="model", values="probability")
            .plot(ax=ax)
        ),
        "Six-month recession onset forecasts",
        "Origin",
        "Probability",
    )
    selection = summary.query(
        "selected_on_validation and series == 'growth' and horizon == 3 and split == 'test'"
    )
    if not selection.empty:
        chosen = selection.model.iloc[0]
        f = monthly[
            (monthly.model == chosen)
            & (monthly.series == "growth")
            & (monthly.horizon == 3)
            & (monthly.split == "test")
        ].set_index("target_date")

        def intervals(ax):
            ax.plot(f.index, f.first_release, label="first release")
            ax.plot(f.index, f["mean"], label=chosen)
            ax.fill_between(
                f.index, f.lower90, f.upper90, alpha=0.22, label="90% interval"
            )
            ax.legend()

        chart(
            root,
            "forecast_interval",
            intervals,
            "Three-month output growth",
            "Target period",
            "Monthly log change",
        )
    return {
        "forecasts": len(monthly),
        "linked_credit_rows": pairs["cohort_rows"],
        **metadata(
            root,
            started,
            classification="synthetic_strict_release_aware",
            fingerprint=snapshot.fingerprint,
            data=snapshot.manifest,
            seed=seed,
            thresholds=split,
            vintage_rows=len(all_releases),
            currently_available_period_values=len(predictor_rows),
            linked_credit=pairs,
            threads=threads,
        ),
    }


def credit_summary(frame):
    frame = frame.copy()
    frame["weighted_ead"] = frame.pd * frame.ead_cents
    group = frame.groupby("product", as_index=False).agg(
        loans=("loan_id", "size"),
        exposure_cents=("balance_cents", "sum"),
        expected_defaults=("pd", "sum"),
        expected_prepays=("prepay_probability", "sum"),
        expected_payoffs=("paid_probability", "sum"),
        ecl_cents=("ecl_cents", "sum"),
        expected_ead_mass=("weighted_ead", "sum"),
    )
    total = group.drop(columns="product").sum().to_frame().T.assign(product="all")
    group = pd.concat([total, group], ignore_index=True)
    group["mean_pd"] = group.expected_defaults / group.loans
    group["conditional_ead_cents"] = group.expected_ead_mass / group.expected_defaults
    group["ead_weighted_lgd"] = group.ecl_cents / group.expected_ead_mass
    group["loss_rate"] = group.ecl_cents / group.exposure_cents
    return group


def stress_test(
    db,
    source,
    credit_source,
    market_source,
    root,
    *,
    horizon=12,
    draws=600,
    seed=127,
    notional=1_000_000,
    threads=2,
):
    if not 1 <= threads <= 8 or seed < 0:
        raise ValueError("invalid seed or thread count")
    start = perf_counter()
    macro = load(db, source, "synthetic_macro")
    last = pd.Timestamp(
        db.execute("select max(observation) from macro_simulation.outcomes").fetchone()[
            0
        ]
    )
    origin = last
    eligible = macro.asof(origin)
    current = eligible[eligible.series.isin(VARS)].pivot(
        index="observation", columns="series", values="value"
    )
    history = current[VARS].dropna().iloc[-240:]
    load_synthetic(db, credit_source)
    _, credit_fingerprint = verified_manifest(credit_source, "synthetic")
    market_returns, factors, _, market_fingerprint = load_market(db, market_source)
    root.mkdir(parents=True, exist_ok=False)
    with threadpool_limits(limits=threads):
        paths = scenarios(history, origin, horizon, draws, seed)
        loans, cutoff, hazard, lgd, mature_n = credit_book(db, horizon)
        market, weights, statuses = market_weights(market_returns, factors)
        write(statuses, root, "allocation_status")
        write(
            pd.DataFrame(weights, index=market.assets)
            .rename_axis("asset")
            .reset_index(),
            root,
            "frozen_allocations",
        )
        normals = np.random.default_rng(seed + 1).standard_normal(
            (draws, horizon, len(market.assets))
        )
        macro_rows, credit_rows, market_rows, attribution, portfolio, bond_rows = (
            [],
            [],
            [],
            [],
            [],
            [],
        )
        base = paths.deterministic["baseline"]
        initial_yield = float(
            eligible.query("series == 'treasury_10y'")
            .sort_values("observation")
            .value.iloc[-1]
        )
        initial_bond = bond(1000, 0.04, 10, 2, initial_yield)
        for name, central in paths.deterministic.items():
            stochastic = paths.draws[name]
            for j, key in enumerate(VARS):
                quantiles = np.quantile(stochastic[:, :, j], [0.05, 0.5, 0.95], axis=0)
                macro_rows.append(
                    pd.DataFrame(
                        {
                            "scenario": name,
                            "date": paths.dates,
                            "variable": key,
                            "central": central[:, j],
                            "p05": quantiles[0],
                            "p50": quantiles[1],
                            "p95": quantiles[2],
                            "initial": paths.initial[j],
                        }
                    )
                )
            credit = credit_projection(loans, hazard, lgd, central, base)
            credit_rows.append(credit_summary(credit).assign(scenario=name))
            measures, components, monthly = market_projection(
                market,
                weights,
                central,
                base,
                normals,
                notional,
                economic_draws=stochastic,
            )
            market_rows.append(measures.assign(scenario=name))
            attribution.append(components.assign(scenario=name))
            portfolio.append(monthly.assign(scenario=name))
            delta = central[-1] - base[-1]
            rate = 0.65 * delta[3] + 0.12 * delta[4]
            exact = bond(1000, 0.04, 10, 2, initial_yield + rate)["price"]
            approx = initial_bond["price"] * (
                1
                - initial_bond["modified"] * rate
                + 0.5 * initial_bond["convexity"] * rate**2
            )
            bond_rows.append(
                {
                    "scenario": name,
                    "repricing_yield_shock_bp": rate * 10000,
                    "base_price": initial_bond["price"],
                    "repriced_price": exact,
                    "approximate_price": approx,
                    "dollar_loss_per_1000_face": initial_bond["price"] - exact,
                }
            )
        credit_table, market_table, macro_table = map(
            pd.concat, (credit_rows, market_rows, macro_rows)
        )
        lookup = (
            credit_table.query("scenario == 'baseline'").set_index("product").ecl_cents
        )
        credit_table["incremental_ecl_cents"] = credit_table.ecl_cents - credit_table[
            "product"
        ].map(lookup)
        comparison = market_table.query("scenario == 'baseline'").set_index("strategy")
        for key in (
            "scenario_loss_usd",
            "horizon_mc_var95_usd",
            "horizon_mc_es95_usd",
            "monthly_volatility_mean",
        ):
            market_table[f"incremental_{key}"] = market_table[
                key
            ] - market_table.strategy.map(comparison[key])
        tables = {
            "scenario_paths": macro_table,
            "credit_stress": credit_table,
            "market_stress": market_table,
            "portfolio_paths": pd.concat(portfolio),
            "market_attribution": pd.concat(attribution),
            "bond_stress": pd.DataFrame(bond_rows),
            "bond_standard_shocks": bond_shocks(initial_yield),
        }
        common = {
            "macro_origin": origin,
            "horizon_months": horizon,
            "version": "economic-risk-1",
        }
        for name, frame in tables.items():
            write(frame.assign(**common), root, name)
        probe = []
        severe = paths.deterministic["severe_adverse"]
        for (
            name,
            shock_scale,
            pd_mult,
            lgd_mult,
            ead_mult,
            vol,
            corr,
            simulation_seed,
        ) in [
            ("reference", 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, seed),
            ("half_macro", 0.5, 1.0, 1.0, 1.0, 1.0, 1.0, seed),
            ("higher_pd_sensitivity", 1.0, 1.5, 1.0, 1.0, 1.0, 1.0, seed),
            ("lower_lgd_sensitivity", 1.0, 1.0, 0.5, 1.0, 1.0, 1.0, seed),
            ("no_ead_retention", 1.0, 1.0, 1.0, 0.0, 1.0, 1.0, seed),
            ("higher_volatility", 1.0, 1.0, 1.0, 1.0, 1.5, 1.0, seed),
            ("baseline_correlation", 1.0, 1.0, 1.0, 1.0, 1.0, 0.0, seed),
            ("alternative_market_seed", 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, seed + 311),
        ]:
            path = base + shock_scale * (severe - base)
            credit = credit_projection(
                loans,
                hazard,
                lgd,
                path,
                base,
                pd_multiplier=pd_mult,
                lgd_multiplier=lgd_mult,
                ead_multiplier=ead_mult,
            )
            samples = (
                normals
                if simulation_seed == seed
                else np.random.default_rng(simulation_seed).standard_normal(
                    normals.shape
                )
            )
            result = market_projection(
                market,
                {"equal": weights["equal"]},
                path,
                base,
                samples,
                notional,
                volatility_sensitivity=vol,
                correlation_sensitivity=corr,
                economic_draws=paths.draws["baseline"]
                + shock_scale
                * (paths.draws["severe_adverse"] - paths.draws["baseline"]),
            )[0].iloc[0]
            probe.append(
                {
                    "variation": name,
                    "credit_ecl_cents": int(credit.ecl_cents.sum()),
                    "investment_mc_es95_usd": result.horizon_mc_es95_usd,
                    "investment_path_loss_usd": result.scenario_loss_usd,
                }
            )
        write(pd.DataFrame(probe), root, "stress_sensitivity")
    chart(
        root,
        "scenario_unemployment",
        lambda ax: (
            macro_table.query("variable == 'unemployment'")
            .pivot(index="date", columns="scenario", values="central")
            .mul(100)
            .plot(ax=ax)
        ),
        "Conditional unemployment paths",
        "Scenario month",
        "Percent",
    )
    chart(
        root,
        "credit_losses",
        lambda ax: (
            credit_table.query("product == 'all'")
            .set_index("scenario")
            .ecl_cents.div(100)
            .plot.bar(ax=ax)
        ),
        "Credit expected principal loss",
        "Scenario",
        "USD",
    )
    chart(
        root,
        "investment_losses",
        lambda ax: (
            market_table.query("strategy == 'equal'")
            .set_index("scenario")
            .scenario_loss_usd.plot.bar(ax=ax)
        ),
        "Equal-weight central path loss",
        "Scenario",
        "USD",
    )
    return {
        "scenarios": len(SCENARIOS),
        "open_loans": len(loans),
        **metadata(
            root,
            start,
            classification="synthetic_hypothetical_sensitivity",
            macro_origin=str(origin.date()),
            horizon_months=horizon,
            seed=seed,
            threads=threads,
            credit_cutoff=str(cutoff.date()),
            market_history_through=str(market_returns.index[-1].date()),
            alignment="relative scenario months applied to independently frozen credit and market books",
            macro_fingerprint=macro.fingerprint,
            credit_fingerprint=credit_fingerprint,
            market_fingerprint=market_fingerprint,
            macro_paths=paths.metadata,
            credit_training_landmarks=mature_n,
            eligible_loans=len(loans),
            market_assets=len(market.assets),
            investment_notional_usd=notional,
            credit_book_cents=int(loans.balance_cents.sum()),
            credit_loss_unit="undiscounted USD cents",
            market_loss_unit="USD for specified standalone notional",
            market_model="monthly reset to frozen target weights, zero costs; 21 weekdays; VAR macro innovations plus independent conditional market residuals",
            stress_transmission=TRANSMISSION,
            bond_face_usd=1000,
        ),
    }
