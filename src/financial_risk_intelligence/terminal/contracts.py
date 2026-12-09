"""Terminal projections from published milestone artifact contracts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Table:
    source: str
    file: str
    fields: str
    filters: str = ""
    date: str = ""
    where: str = ""
    cap: int = 0


def tables():
    result = {
        "credit_migration": Table(
            "credit",
            "migration.csv",
            "from_state to_state transitions product vintage probability constructed",
            "product vintage",
        ),
        "market_tail": Table(
            "market",
            "tail_forecasts.parquet",
            "date portfolio model confidence loss var es exception forecast_origin",
            "portfolio model confidence",
            "date",
        ),
        "market_backtest": Table(
            "market",
            "tail_comparison.csv",
            "portfolio model confidence n exceptions expected_exceptions exception_rate mean_var mean_es kupiec_p conditional_p",
            "portfolio model confidence",
        ),
        "market_returns": Table(
            "market", "returns.parquet", "date asset return_decimal", "asset", "date"
        ),
        "market_history": Table(
            "market",
            "portfolio_history.csv",
            'date portfolio "return" wealth drawdown rolling_volatility_annual',
            "portfolio",
            "date",
        ),
        "market_volatility": Table(
            "market",
            "volatility_forecasts.csv",
            "date portfolio constant rolling ewma arch garch garch_t gjr_t forecast_origin",
            "portfolio",
            "date",
        ),
        "market_factors": Table(
            "market",
            "factor_coefficients.csv",
            "asset model term estimate ci_low ci_high adjusted_r2 n",
            "model asset",
        ),
        "market_risk_share": Table(
            "market",
            "risk_attribution.csv",
            "asset portfolio method weights component risk_share",
            "portfolio method",
        ),
        "market_matrix": Table(
            "market",
            "rolling_matrices.csv",
            "forecast_date asset other covariance correlation",
            "forecast_date",
            "forecast_date",
            "forecast_date = (select max(forecast_date) from src)",
        ),
        "portfolio_performance": Table(
            "portfolio",
            "performance.csv",
            "strategy days initial_capital ending_value net_return annualized_return annualized_volatility sharpe max_drawdown var_95 es_95 trading_cost annualized_one_way_turnover tracking_error information_ratio relative_wealth",
            "strategy",
        ),
        "portfolio_history": Table(
            "portfolio",
            "daily_portfolios.parquet",
            "date strategy value net_return drawdown cost_usd gross_traded_usd",
            "strategy",
            "date",
        ),
        "portfolio_frontier": Table(
            "portfolio",
            "efficient_frontier.csv",
            "name target_return estimated_return estimated_volatility estimated_sharpe status solver max_residual",
            "name",
        ),
        "portfolio_frontier_weights": Table(
            "portfolio", "frontier_weights.csv", "name asset weight", "name"
        ),
        "portfolio_allocations": Table(
            "portfolio",
            "target_allocations.csv",
            'date strategy asset target_weight executed_weight mean risk_share "factor_Mkt-RF"',
            "strategy date",
            "date",
        ),
        "portfolio_covariance": Table(
            "portfolio",
            "covariance_history.csv",
            "date asset other covariance",
            "date",
            "date",
            "date = (select min(date) from src)",
        ),
        "portfolio_costs": Table(
            "portfolio",
            "robustness.csv",
            "variant strategy cost_bps net_return annualized_volatility trading_cost annualized_one_way_turnover",
            "strategy cost_bps",
        ),
        "economic_history": Table(
            "economic",
            "observations.parquet",
            "series observation value available_on vintage",
            "series",
            "observation",
            "release_no = 1",
        ),
        "treasury_actual": Table(
            "treasury",
            "observations.parquet",
            "series observation value",
            "series",
            "observation",
        ),
        "economic_forecasts": Table(
            "economic",
            "monthly_forecasts.parquet",
            "origin target_date predictor_through horizon series model split mean lower90 upper90 first_release final_revision status",
            "series model horizon split",
            "target_date",
        ),
        "economic_errors": Table(
            "economic",
            "forecast_comparison.csv",
            "series model split horizon target_release forecasts mae rmse mase coverage90 availability selected_on_validation",
            "series model horizon split target_release",
        ),
        "economic_yields": Table(
            "economic",
            "synthetic_yield_curves.csv",
            'observation "3m" "2y" "10y" "10y_2y_bp" "10y_3m_bp" "10y_2y_bp_inversion_streak"',
            "",
            "observation",
        ),
        "economic_recession": Table(
            "economic",
            "recession_probabilities.csv",
            "origin outcome probability alarm model horizon",
            "model horizon",
            "origin",
        ),
        "economic_recession_metrics": Table(
            "economic",
            "recession_metrics.csv",
            "model horizon n events prevalence roc_auc average_precision brier false_alarm_months status",
            "model horizon",
        ),
        "economic_bonds": Table(
            "economic",
            "bond_repricing.csv",
            'shock_bp "yield" price modified convexity dv01 repriced exact_change approximate_change',
        ),
        "stress_paths": Table(
            "stress",
            "scenario_paths.csv",
            "scenario date variable central p05 p50 p95 macro_origin horizon_months",
            "scenario variable",
            "date",
        ),
        "stress_credit": Table(
            "stress",
            "credit_stress.csv",
            "scenario product loans exposure_cents mean_pd ead_weighted_lgd conditional_ead_cents expected_defaults ecl_cents incremental_ecl_cents macro_origin horizon_months",
            "scenario product",
        ),
        "stress_investment": Table(
            "stress",
            "market_stress.csv",
            "scenario strategy notional_usd scenario_loss_usd incremental_scenario_loss_usd horizon_mc_var95_usd horizon_mc_es95_usd monthly_volatility_mean path_drawdown macro_origin horizon_months",
            "scenario strategy",
        ),
        "stress_bonds": Table(
            "stress",
            "bond_stress.csv",
            "scenario repricing_yield_shock_bp base_price repriced_price dollar_loss_per_1000_face macro_origin horizon_months",
            "scenario",
        ),
        "stress_sensitivity": Table(
            "stress",
            "stress_sensitivity.csv",
            "variation credit_ecl_cents investment_mc_es95_usd investment_path_loss_usd",
        ),
        "anomaly_metrics": Table(
            "anomaly",
            "metrics.csv",
            "model split n positives prevalence roc_auc average_precision precision recall alerts_per_1000 tn fp fn tp brier",
            "model split",
        ),
        "anomaly_curves": Table(
            "anomaly", "roc_pr_calibration.csv", "model kind x y n", "model kind"
        ),
        "anomaly_families": Table(
            "anomaly",
            "family_detection.csv",
            "model kind label n alerted alert_rate",
            "model kind",
        ),
        "anomaly_unseen": Table(
            "anomaly",
            "unseen_family.csv",
            "model family excluded_from_supervised_training positives average_precision precision recall",
            "model family",
        ),
        "anomaly_capacity": Table(
            "anomaly",
            "review_capacity.csv",
            '"window" setting_type setting alerts detected missed false_alerts precision recall lift model',
            "model window setting_type",
        ),
        "anomaly_distribution": Table(
            "anomaly",
            "score_distributions.csv",
            "model class quantile score",
            "model class",
        ),
        "anomaly_alerts": Table(
            "scoring",
            "alerts.parquet",
            "transaction_id event_timestamp amount_cents model_name model_version raw_anomaly_score threshold alert_rank reason_codes",
            "model_name model_version",
            "event_timestamp",
            cap=1000,
        ),
        "ops_runs": Table(
            "anomaly",
            "training_runs.csv",
            "model status run_id fit_rows fit_seconds score_seconds",
            "model status",
        ),
    }
    credit = {
        "portfolio": (
            'cutoff balance_cents ecl_cents realized_loss_cents loans mean_pd weighted_pd loss_rate segment "group"',
            "segment group cutoff",
            "cutoff",
        ),
        "segments": (
            'segment "group" model n events mean_pd prevalence roc_auc average_precision brier',
            "segment group model",
            "",
        ),
        "roc": ("fpr tpr model", "model", ""),
        "pr": ("recall precision model", "model", ""),
        "calibration": ("decile predicted observed n model", "model", ""),
        "survival": (
            "month at_risk event_free_survival cif_defaulted cif_prepaid cif_paid product",
            "product",
            "",
        ),
        "scorecard": ("feature bin good bad woe iv points", "feature", ""),
        "conditional": (
            "target product model weighting n mae rmse bias",
            "target product model weighting",
            "",
        ),
    }
    for cohort in ("behavioral", "origination"):
        for name, (cols, filters, date) in credit.items():
            file = {
                "segments": "pd_segments",
                "survival": "observed_survival",
                "scorecard": "scorecard_bins",
                "conditional": "conditional_errors",
            }.get(name, name)
            result[f"credit_{cohort}_{name}"] = Table(
                "credit", f"{cohort}/{file}.csv", cols, filters, date
            )
    return result


TABLES = tables()
OPTIONAL_TABLES = {"treasury_actual"}
PROFILES = ("small", "development", "research")
CLASSES = {
    "credit": ("source", "synthetic", "fingerprint", "synthetic"),
    "market": ("classification", "synthetic_market", "fingerprint", "synthetic_market"),
    "portfolio": ("source", "synthetic_market", "data_fingerprint", "synthetic_market"),
    "economic": (
        "classification",
        "synthetic_strict_release_aware",
        "fingerprint",
        "synthetic_macro",
    ),
    "stress": (
        "classification",
        "synthetic_hypothetical_sensitivity",
        "macro_fingerprint",
        "synthetic_macro",
    ),
    "anomaly": (
        "datasets.source",
        "synthetic_anomaly",
        "data_fingerprint",
        "synthetic_anomaly",
    ),
    "scoring": (
        "source",
        "synthetic_anomaly",
        "source_fingerprint",
        "synthetic_anomaly",
    ),
}
