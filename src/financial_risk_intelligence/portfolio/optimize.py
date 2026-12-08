"""Long-only allocation with independent objective and feasibility checks."""

from dataclasses import dataclass, field, replace
from time import perf_counter

import cvxpy as cp
import numpy as np
from scipy.optimize import minimize

from ..market_risk.risk import covariance_root, empirical_tail, weights_array
from .moments import estimated_moments

TOL = 2e-7
SOLVER_TOL = 1e-9
BUDGET_TOL = 2e-5
VAR_SCALE = 10_000
RETURN_SCALE = 100


@dataclass(frozen=True)
class Limits:
    minimum: float = 0.0
    maximum: float = 1.0
    asset_bounds: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)
    factors: dict = field(default_factory=dict)
    turnover: float | None = None
    target_return: float | None = None
    max_volatility: float | None = None


@dataclass(frozen=True)
class Market:
    assets: tuple
    mean: np.ndarray
    covariance: np.ndarray
    risk_free: float
    scenarios: np.ndarray
    exposures: dict = field(default_factory=dict)


@dataclass
class Solution:
    status: str
    weights: np.ndarray | None = None
    solver: str = "CLARABEL"
    method: str = "convex"
    iterations: int | None = None
    seconds: float = 0.0
    objective: float | None = None
    solver_objective_decimal: float | None = None
    estimated_return: float | None = None
    estimated_variance: float | None = None
    estimated_volatility: float | None = None
    estimated_sharpe: float | None = None
    residuals: dict = field(default_factory=dict)
    active_constraints: tuple = ()
    budget_deviation: float | None = None
    risk_budgets: list | None = None
    message: str = ""


def analytical_gmv(covariance):
    root = covariance_root(covariance)
    unit = np.ones(len(root))
    direction = np.linalg.solve(covariance, unit)
    return direction / direction.sum()


class Allocation:
    def __init__(self, market, limits=Limits(), previous=None):
        self.market, self.limits = market, limits
        self.n = len(market.assets)
        if not self.n or len(set(market.assets)) != self.n:
            raise ValueError("asset identifiers must be nonempty and unique")
        self.mean = np.asarray(market.mean, dtype=float)
        self.scenarios = np.asarray(market.scenarios, dtype=float)
        if (
            self.mean.shape != (self.n,)
            or self.scenarios.ndim != 2
            or self.scenarios.shape[1] != self.n
            or not len(self.scenarios)
            or not np.isfinite(self.mean).all()
            or not np.isfinite(self.scenarios).all()
            or not np.isfinite(market.risk_free)
        ):
            raise ValueError("market inputs must align with asset identifiers")
        root = covariance_root(market.covariance)
        if root.shape != (self.n, self.n):
            raise ValueError("covariance dimensions do not match assets")
        self.root = root
        self.cov = root @ root.T
        self.previous = None if previous is None else weights_array(previous, self.n)
        if set(limits.asset_bounds) - set(market.assets):
            raise ValueError("unknown asset bounds")
        bounds = np.asarray(
            [
                limits.asset_bounds.get(asset, (limits.minimum, limits.maximum))
                for asset in market.assets
            ],
            dtype=float,
        )
        if (
            bounds.shape != (self.n, 2)
            or not np.isfinite(bounds).all()
            or np.any((bounds < 0) | (bounds > 1))
        ):
            raise ValueError("asset bounds must be finite in [0, 1]")
        self.lo, self.hi = bounds.T
        self.rows = {}
        for name, group in limits.groups.items():
            assets = group["assets"]
            if not assets or set(assets) - set(market.assets):
                raise ValueError(f"invalid group assets for {name}")
            self.rows[f"group:{name}"] = (
                np.isin(market.assets, assets).astype(float),
                group.get("min"),
                group.get("max"),
            )
        for name, rule in limits.factors.items():
            values = np.asarray(market.exposures.get(name), dtype=float)
            if values.shape != (self.n,) or not np.isfinite(values).all():
                raise ValueError(f"unavailable factor exposure: {name}")
            if "target" in rule:
                tolerance = rule.get("tolerance", 0.0)
                if tolerance < 0 or "min" in rule or "max" in rule:
                    raise ValueError(
                        "factor target requires nonnegative tolerance and no explicit bounds"
                    )
                lo, hi = rule["target"] - tolerance, rule["target"] + tolerance
            else:
                lo, hi = rule.get("min"), rule.get("max")
            self.rows[f"factor:{name}"] = values, lo, hi
        if any(
            not np.isfinite(value)
            for _, lo, hi in self.rows.values()
            for value in (lo, hi)
            if value is not None
        ):
            raise ValueError("group and factor bounds must be finite")
        if limits.turnover is not None and not 0 <= limits.turnover <= 1:
            raise ValueError("turnover cap must lie in [0, 1]")
        if limits.target_return is not None:
            if not np.isfinite(limits.target_return):
                raise ValueError("target return must be finite")
            self.rows["target_return"] = (
                self.mean * RETURN_SCALE,
                limits.target_return * RETURN_SCALE,
                None,
            )
        if limits.max_volatility is not None and (
            not np.isfinite(limits.max_volatility) or limits.max_volatility <= 0
        ):
            raise ValueError("volatility cap must be positive")

    def cvx_constraints(self, weights, scale=1):
        constraints = [
            cp.sum(weights) == scale,
            weights >= self.lo * scale,
            weights <= self.hi * scale,
        ]
        for values, lo, hi in self.rows.values():
            if lo is not None:
                constraints.append(values @ weights >= lo * scale)
            if hi is not None:
                constraints.append(values @ weights <= hi * scale)
        if self.previous is not None and self.limits.turnover is not None:
            constraints.append(
                cp.norm1(weights - self.previous * scale)
                <= 2 * self.limits.turnover * scale
            )
        if self.limits.max_volatility is not None:
            constraints.append(
                RETURN_SCALE * cp.norm(self.root @ weights)
                <= RETURN_SCALE * self.limits.max_volatility * scale
            )
        return constraints

    def slacks(self, w):
        s = {
            "asset_lower": float(np.min(w - self.lo)),
            "asset_upper": float(np.min(self.hi - w)),
        }
        for name, (x, lo, hi) in self.rows.items():
            if lo is not None:
                s[f"{name}:lower"] = float(x @ w - lo)
            if hi is not None:
                s[f"{name}:upper"] = float(hi - x @ w)
        if self.previous is not None and self.limits.turnover is not None:
            s["turnover"] = float(
                self.limits.turnover - 0.5 * np.abs(w - self.previous).sum()
            )
        if self.limits.max_volatility is not None:
            s["max_volatility"] = RETURN_SCALE * (
                self.limits.max_volatility - np.linalg.norm(self.root @ w)
            )
        return s

    def _solve(self, expression, constraints, variable, *, scale=None, certificate=1.0):
        problem = cp.Problem(cp.Minimize(expression), constraints)
        try:
            problem.solve(
                solver="CLARABEL",
                tol_gap_abs=SOLVER_TOL,
                tol_gap_rel=SOLVER_TOL,
                tol_feas=SOLVER_TOL,
                max_iter=300,
            )
        except cp.error.SolverError as error:
            return Solution("solver_error", message=str(error))
        result = Solution(problem.status, iterations=problem.solver_stats.num_iters)
        # Retain inaccurate termination as a diagnostic rather than executing its portfolio.
        if problem.status == cp.OPTIMAL and variable.value is not None:
            divisor = float(scale.value) if scale is not None else 1.0
            if not np.isfinite(divisor) or divisor <= 0:
                return replace(result, status="invalid_scale")
            result.weights = np.asarray(variable.value, dtype=float) / divisor
            result.solver_objective_decimal = float(problem.value) / certificate
        return result

    def linear(self, direction):
        w = cp.Variable(self.n)
        return self.finish(
            self._solve(
                -RETURN_SCALE * direction @ w,
                self.cvx_constraints(w),
                w,
                certificate=RETURN_SCALE,
            ),
            lambda x: -float(direction @ x),
        )

    def finish(self, result, objective):
        w = result.weights
        if w is None:
            return result
        if not np.isfinite(w).all():
            return replace(result, status="invalid_solution", weights=None)
        w = np.clip(w, 0, None) if np.min(w) >= -TOL else w
        w = w / w.sum() if abs(w.sum() - 1) <= TOL else w
        slacks = self.slacks(w)
        result.residuals = {
            "budget_error": float(abs(w.sum() - 1)),
            **{name: max(0.0, -value) for name, value in slacks.items()},
        }
        if max(result.residuals.values()) > TOL:
            return replace(result, status="residual_violation", weights=None)
        result.weights = w
        result.active_constraints = tuple(
            name for name, slack in slacks.items() if abs(slack) <= 5 * TOL
        )
        result.objective = objective(w)
        (
            result.estimated_return,
            result.estimated_variance,
            result.estimated_volatility,
        ) = estimated_moments(w, self.mean, self.cov)
        result.estimated_sharpe = (
            (result.estimated_return - self.market.risk_free)
            / result.estimated_volatility
            if result.estimated_volatility > 1e-12
            else None
        )
        return result

    def ratio(self, numerator, *, allow_nonpositive):
        best = self.linear(numerator)
        if best.weights is None:
            return best
        if float(numerator @ best.weights) > 1e-10:
            y, scale = cp.Variable(self.n), cp.Variable(nonneg=True)
            constraints = self.cvx_constraints(y, scale) + [
                RETURN_SCALE * numerator @ y == 1
            ]
            result = self._solve(
                VAR_SCALE * cp.sum_squares(self.root @ y), constraints, y, scale=scale
            )
            result.method = "homogeneous_convex"
            if result.weights is not None:
                if (
                    np.linalg.norm(self.root @ result.weights) <= 1e-12
                    or numerator @ result.weights <= 0
                ):
                    return replace(result, status="undefined_ratio", weights=None)
                result.solver_objective_decimal = None
            return result
        if not allow_nonpositive:
            return Solution(
                "undefined_ratio", message="no positive diversification numerator"
            )
        return self.nonlinear(
            lambda w: -float(numerator @ w) / max(np.linalg.norm(self.root @ w), 1e-12),
            [best.weights, self.solve("gmv").weights, self.linear(-numerator).weights],
            "nonpositive_excess_multiple_starts",
        )

    def nonlinear(self, objective, starts, method):
        best = Solution("nonlinear_failed", solver="SLSQP", method=method)
        constraints = [
            {"type": "eq", "fun": lambda w: w.sum() - 1},
            {"type": "ineq", "fun": lambda w: np.array(list(self.slacks(w).values()))},
        ]
        for start in starts:
            if start is None:
                continue
            opt = minimize(
                objective,
                start,
                method="SLSQP",
                bounds=[(0.0, 1.0)] * self.n,
                constraints=constraints,
                options={"ftol": 1e-11, "maxiter": 400},
            )
            weights = opt.x
            if (
                opt.success
                and np.isfinite(opt.fun)
                and abs(weights.sum() - 1) <= TOL
                and min(self.slacks(weights).values()) >= -TOL
                and (best.weights is None or opt.fun < objective(best.weights))
            ):
                best = Solution(
                    "optimal_local",
                    weights,
                    solver="SLSQP",
                    method=method,
                    iterations=int(opt.nit),
                    message=str(opt.message),
                )
            elif best.weights is None:
                best.message = str(opt.message)
        return best

    def budget(self, budgets):
        b = (
            np.full(self.n, 1 / self.n)
            if budgets is None
            else weights_array(budgets, self.n)
        )
        if (b <= 0).any():
            raise ValueError("risk budgets must be strictly positive")
        if np.linalg.eigvalsh(self.cov)[0] <= 1e-14:
            return Solution(
                "invalid_covariance",
                message="risk budgeting requires positive definite covariance",
            )
        x = cp.Variable(self.n, nonneg=True)
        raw = self._solve(
            0.5 * VAR_SCALE * cp.sum_squares(self.root @ x) - b @ cp.log(x), [], x
        )
        if raw.weights is None:
            return raw

        def error(w):
            marginal = self.cov @ w
            return w * marginal / (w @ marginal) - b

        normalized = raw.weights / raw.weights.sum()

        def objective(w):
            return float(np.sum(error(w) ** 2))

        if (
            np.max(np.abs(error(normalized))) <= BUDGET_TOL
            and min(self.slacks(normalized).values()) >= -TOL
        ):
            result = replace(
                raw,
                weights=normalized,
                solver_objective_decimal=None,
                method="exact_risk_budget",
            )
        else:
            result = self.nonlinear(
                objective,
                [self.solve("gmv").weights, self.linear(self.mean).weights],
                "constrained_risk_budget_local",
            )
        result = self.finish(result, objective)
        result.risk_budgets = b.tolist()
        if result.weights is not None:
            result.budget_deviation = float(np.max(np.abs(error(result.weights))))
        return result

    def solve(
        self,
        strategy,
        *,
        aversion=8.0,
        regularization=0.0,
        turnover_penalty=0.0,
        confidence=0.95,
        budgets=None,
    ):
        start = perf_counter()
        result = self._strategy(
            strategy, aversion, regularization, turnover_penalty, confidence, budgets
        )
        result.seconds = perf_counter() - start
        return result

    def _strategy(
        self, strategy, aversion, regularization, turnover_penalty, confidence, budgets
    ):
        if (
            not np.isfinite([aversion, regularization, turnover_penalty]).all()
            or aversion <= 0
            or min(regularization, turnover_penalty) < 0
        ):
            raise ValueError("invalid aversion or penalties")
        if strategy == "risk_parity":
            return self.budget(budgets)
        if strategy in {"sharpe", "diversification"}:
            numerator = (
                self.mean - self.market.risk_free
                if strategy == "sharpe"
                else np.sqrt(np.diag(self.cov))
            )
            result = self.ratio(numerator, allow_nonpositive=strategy == "sharpe")
            if (
                result.weights is not None
                and np.linalg.norm(self.root @ result.weights) <= 1e-12
            ):
                return replace(result, weights=None, status="undefined_ratio")
            return self.finish(
                result, lambda x: float(numerator @ x / np.linalg.norm(self.root @ x))
            )
        w = cp.Variable(self.n)
        constraints = self.cvx_constraints(w)
        variance = cp.sum_squares(self.root @ w)
        if strategy == "cvar":
            if (
                not 0.5 <= confidence < 1
                or len(self.scenarios) * (1 - confidence) < 5 - 1e-10
            ):
                return Solution(
                    "insufficient_tail", message="minimum five scenarios of tail mass"
                )
            z, u = cp.Variable(), cp.Variable(len(self.scenarios), nonneg=True)
            constraints.append(u >= -RETURN_SCALE * self.scenarios @ w - z)
            result = self._solve(
                z + cp.sum(u) / (len(self.scenarios) * (1 - confidence)),
                constraints,
                w,
                certificate=RETURN_SCALE,
            )
            result = self.finish(
                result, lambda x: empirical_tail(-self.scenarios @ x, confidence)[1]
            )
        else:
            if strategy not in {"gmv", "markowitz", "robust"}:
                raise ValueError(f"unknown strategy: {strategy}")
            expression = (
                variance if strategy == "gmv" else aversion * variance - self.mean @ w
            )
            l2 = regularization if strategy == "robust" else 0.0
            penalty = (
                turnover_penalty
                if strategy == "robust" and self.previous is not None
                else 0.0
            )
            expression += l2 * cp.sum_squares(w)
            if penalty:
                expression += penalty * cp.norm1(w - self.previous)

            def objective(x):
                var = x @ self.cov @ x
                if strategy == "gmv":
                    return float(var)
                trade = np.abs(x - self.previous).sum() if penalty else 0.0
                return float(
                    aversion * var - self.mean @ x + l2 * (x @ x) + penalty * trade
                )

            result = self.finish(
                self._solve(
                    VAR_SCALE * expression, constraints, w, certificate=VAR_SCALE
                ),
                objective,
            )
        if (
            result.weights is not None
            and abs(result.objective - result.solver_objective_decimal) > 2e-8
        ):
            return replace(result, status="objective_mismatch", weights=None)
        return result


def frontier(market, limits, points=15, previous=None):
    if not 2 <= points <= 100:
        raise ValueError("frontier requires 2–100 points")
    allocation = Allocation(market, limits, previous)
    gmv, maximum = allocation.solve("gmv"), allocation.linear(allocation.mean)
    if gmv.weights is None or maximum.weights is None:
        return [(None, gmv), (None, maximum)]
    targets = np.linspace(gmv.estimated_return, maximum.estimated_return, points)
    return [
        (
            float(target),
            Allocation(
                market, replace(limits, target_return=float(target)), previous
            ).solve("gmv"),
        )
        for target in targets
    ]
