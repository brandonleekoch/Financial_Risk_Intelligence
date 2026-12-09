"""Read-only, same-origin Financial Risk Terminal API."""

import csv
import io
import math
import os
from contextlib import asynccontextmanager, closing
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import duckdb
from anyio import to_thread
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, JsonValue

from .contracts import OPTIONAL_TABLES, TABLES
from .prepare import checksum, inside, read
from .public import PublicHTTP

Profile = Literal["small", "development", "research"]
Cell = str | int | float | bool | list[str] | None
PAGES = {
    "overview",
    "economic",
    "credit",
    "market",
    "portfolio",
    "stress",
    "anomaly",
    "operations",
    "research",
}


class Health(BaseModel):
    status: str


class Metadata(BaseModel):
    version: int
    mode: Literal["demo", "local"]
    profiles: dict[Profile, dict[str, JsonValue]]


class Dataset(BaseModel):
    profile: Profile
    resource: str
    source: dict[str, JsonValue]
    table: dict[str, JsonValue]
    rows: list[dict[str, Cell]]
    total: int
    limit: int
    offset: int


class Catalog(BaseModel):
    fields: list[str]
    filters: dict[str, list[str]]
    date: str | None


class PortfolioRequest(BaseModel):
    weights: dict[str, Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]] = (
        Field(min_length=1, max_length=12)
    )


class PortfolioEstimate(BaseModel):
    date: str
    daily_return: float
    daily_volatility: float
    annualized_volatility: float
    weight_sum: float


class BondRequest(BaseModel):
    face: float = Field(default=1000, ge=1, le=1_000_000)
    coupon: float = Field(default=0.04, ge=0, le=0.25)
    maturity: int = Field(default=10, ge=1, le=50)
    frequency: Literal[1, 2, 4, 12] = 2
    annual_yield: float = Field(default=0.04, ge=0, le=0.35)
    shock_bp: int = Field(default=100, ge=-500, le=1500)


def open_db():
    return duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "64MB",
            "allow_unsigned_extensions": False,
        }
    )


def verify(root):
    manifest = Metadata.model_validate(read(inside(root, "manifest.json")))
    if manifest.version != 1 or not manifest.profiles:
        raise ValueError("unsupported bundle manifest")
    for profile, entry in manifest.profiles.items():
        if set(entry["tables"]) - OPTIONAL_TABLES != set(TABLES) - OPTIONAL_TABLES:
            raise ValueError("incomplete terminal profile")
        for name, info in entry["tables"].items():
            if name not in TABLES:
                raise ValueError("unknown bundle table")
            expected = {
                c.strip('"').removesuffix("_cents") + "_usd"
                if c.endswith("_cents")
                else c.strip('"')
                for c in TABLES[name].fields.split()
            }
            if set(info["columns"]) != expected:
                raise ValueError("unexpected terminal columns")
            if checksum(inside(root, f"{profile}/{name}.parquet")) != info["sha256"]:
                raise ValueError("terminal table checksum mismatch")
    return manifest


def routes(root, frontend, *, public=False):
    @asynccontextmanager
    async def lifespan(app):
        bundle = verify(root)
        if public:
            if bundle.mode != "demo":
                raise ValueError("Public serving requires a portable demo bundle")
            if (
                not (frontend / "index.html").is_file()
                or not (frontend / "assets").is_dir()
            ):
                raise ValueError("Public serving requires a compiled frontend")
        app.state.bundle = bundle
        limiter = to_thread.current_default_thread_limiter()
        previous = limiter.total_tokens
        if public:
            limiter.total_tokens = 4
        try:
            yield
        finally:
            limiter.total_tokens = previous

    app = FastAPI(
        title="Financial Risk Terminal",
        version="1.0.0",
        lifespan=lifespan,
        **(
            {"docs_url": None, "redoc_url": None, "openapi_url": None} if public else {}
        ),
    )
    if public:
        app.add_middleware(PublicHTTP)

        @app.exception_handler(RequestValidationError)
        async def invalid_request(request, exc):
            return JSONResponse(
                {"detail": "Invalid request parameters"}, status_code=422
            )

        @app.exception_handler(duckdb.Error)
        async def failed_query(request, exc):
            return JSONResponse(
                {"detail": "Analytical query could not be completed"}, status_code=503
            )

    prefix = "/api/v1"

    @app.get("/health", response_model=Health)
    def health():
        return {"status": "ok"}

    @app.get("/ready", response_model=Health)
    def ready():
        if not hasattr(app.state, "bundle"):
            raise HTTPException(503, "Bundle verification has not completed")
        return {"status": "ready"}

    @app.get(prefix + "/metadata", response_model=Metadata)
    def metadata():
        return app.state.bundle

    def resource(profile, name):
        manifest = metadata()
        if (
            profile not in manifest.profiles
            or name not in manifest.profiles[profile]["tables"]
        ):
            raise HTTPException(
                404, "Research profile or analytical resource unavailable"
            )
        entry = manifest.profiles[profile]
        return (
            entry,
            entry["tables"][name],
            TABLES[name],
            str(root / profile / f"{name}.parquet"),
        )

    @lru_cache(maxsize=160)
    def load_catalog(profile, name):
        _, info, table, path = resource(profile, name)
        fields = {}
        with closing(open_db()) as db:
            for key in table.filters.split():
                fields[key] = [
                    row[0]
                    for row in db.execute(
                        f'select distinct cast("{key}" as varchar) as label from read_parquet(?) where "{key}" is not null order by label limit 400',
                        [path],
                    ).fetchall()
                ]
        return {
            "fields": list(info["columns"]),
            "filters": fields,
            "date": table.date or None,
        }

    @app.get(prefix + "/{profile}/catalog/{name}", response_model=Catalog)
    def catalog(profile: Profile, name: str):
        return load_catalog(profile, name)

    def query(profile, name, limit, offset, filters, start, end, sort, descending):
        entry, info, table, path = resource(profile, name)
        allowed = set(table.filters.split())
        clauses, values = [], [path]
        if len(filters) > 8:
            raise HTTPException(422, "Too many filters")
        for item in filters:
            key, equal, value = item.partition("=")
            if key not in allowed or not equal or not value or len(value) > 100:
                raise HTTPException(422, "Invalid filter")
            clauses.append(f'cast("{key}" as varchar) = ?')
            values.append(value)
        if (start or end) and (not table.date or (start and end and start > end)):
            raise HTTPException(422, "Date range is not valid for this resource")
        for bound, operator in ((start, ">="), (end, "<=")):
            if bound:
                clauses.append(f'try_cast("{table.date}" as date) {operator} ?')
                values.append(bound)
        columns = info["columns"]
        sort = sort or ("alert_rank" if name == "anomaly_alerts" else table.date)
        if sort and sort not in columns:
            raise HTTPException(422, "Invalid sort field")
        tail = (" where " + " and ".join(clauses)) if clauses else ""
        order = f' order by "{sort}" {"desc" if descending else "asc"}' if sort else ""
        if name == "anomaly_alerts":
            order += ', "transaction_id"'
        with closing(open_db()) as db:
            total = db.execute(
                "select count(*) from read_parquet(?)" + tail, values
            ).fetchone()[0]
            result = db.execute(
                "select * from read_parquet(?)" + tail + order + " limit ? offset ?",
                [*values, limit, offset],
            )
            names = [x[0] for x in result.description]
            rows = [
                {
                    k: str(v)
                    if isinstance(v, date)
                    else None
                    if isinstance(v, float) and not math.isfinite(v)
                    else v
                    for k, v in zip(names, row, strict=True)
                }
                for row in result.fetchall()
            ]
        return Dataset(
            profile=profile,
            resource=name,
            source=entry["sources"][table.source],
            table=info,
            rows=rows,
            total=total,
            limit=limit,
            offset=offset,
        )

    @app.get(prefix + "/{profile}/data/{name}", response_model=Dataset)
    def data(
        profile: Profile,
        name: str,
        limit: Annotated[int, Query(ge=1, le=5100)] = 100,
        offset: Annotated[int, Query(ge=0, le=200000)] = 0,
        filter: Annotated[list[str] | None, Query()] = None,
        start: date | None = None,
        end: date | None = None,
        sort: str | None = None,
        descending: bool = False,
    ):
        if name == "anomaly_alerts" and limit > 100:
            raise HTTPException(422, "Alert pages are limited to 100 rows")
        return query(
            profile, name, limit, offset, filter or [], start, end, sort, descending
        )

    @app.get(prefix + "/{profile}/export/{name}")
    def export(
        profile: Profile, name: str, filter: Annotated[list[str] | None, Query()] = None
    ):
        if name not in {
            "portfolio_performance",
            "stress_credit",
            "market_backtest",
            "anomaly_metrics",
            "economic_errors",
        }:
            raise HTTPException(403, "CSV export is unavailable for this resource")
        result = query(profile, name, 1000, 0, filter or [], None, None, None, False)
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=list(result.table["columns"]))
        writer.writeheader()
        for row in result.rows:
            writer.writerow(
                {
                    key: "'" + value
                    if isinstance(value, str)
                    and value.startswith(("=", "+", "-", "@", "\t", "\r"))
                    else value
                    for key, value in row.items()
                }
            )
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
        )

    @app.post(
        prefix + "/{profile}/calculate/portfolio", response_model=PortfolioEstimate
    )
    def portfolio(profile: Profile, request: PortfolioRequest):
        matrix = query(
            profile, "portfolio_covariance", 150, 0, [], None, None, None, False
        ).rows
        origin = matrix[0]["date"]
        allocations = query(
            profile,
            "portfolio_allocations",
            20,
            0,
            [f"date={origin}", "strategy=buy_hold"],
            None,
            None,
            None,
            False,
        ).rows
        means = {r["asset"]: r["mean"] for r in allocations}
        weights = request.weights
        if weights.keys() != means.keys() or not math.isclose(
            sum(weights.values()), 1, abs_tol=1e-6
        ):
            raise HTTPException(
                422, "Provide all snapshot assets with long-only weights summing to one"
            )
        from ..portfolio.moments import estimated_moments

        assets = sorted(means)
        cells = {(row["asset"], row["other"]): row["covariance"] for row in matrix}
        expected, _, volatility = estimated_moments(
            [weights[asset] for asset in assets],
            [means[asset] for asset in assets],
            [[cells[a, b] for b in assets] for a in assets],
        )
        return {
            "date": origin,
            "daily_return": expected,
            "daily_volatility": volatility,
            "annualized_volatility": volatility * math.sqrt(252),
            "weight_sum": sum(weights.values()),
        }

    @app.post(prefix + "/calculate/bond", response_model=dict[str, float])
    def bond(request: BondRequest):
        from ..macro.bonds import bond as price

        args = (request.face, request.coupon, request.maturity, request.frequency)
        base = price(*args, request.annual_yield)
        repriced = price(*args, request.annual_yield + request.shock_bp / 10000)
        return {
            **base,
            "repriced": repriced["price"],
            "exact_change": repriced["price"] / base["price"] - 1,
        }

    if (frontend / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/{page}", include_in_schema=False)
    def index(page: str = "overview"):
        if page not in PAGES or not (frontend / "index.html").is_file():
            raise HTTPException(
                404, "Page unavailable. Build the frontend to open the terminal."
            )
        return FileResponse(
            frontend / "index.html", headers={"Cache-Control": "no-cache"}
        )

    return app


def create_app():
    return routes(
        Path(os.getenv("FRI_TERMINAL_DATA", "terminal-demo")),
        Path(os.getenv("FRI_TERMINAL_WEB", "terminal-web/dist")),
        public=os.getenv("FRI_TERMINAL_PUBLIC") == "1",
    )
