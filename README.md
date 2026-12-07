# Financial Risk Intelligence

A local Python, Parquet and DuckDB research project for quantitative financial risk. Milestone 1 builds an offline credit and transaction simulation, a validated analytical warehouse, and separate adapters for official public sources. The project is educational and supports reproducible research.

## Reproduce Milestone 1

Install [uv](https://docs.astral.sh/uv/) and Python 3.12, then run from the checkout.

```sh
uv sync --locked
uv run --offline --locked fri workflow --snapshot data/processed/small --report artifacts/small
uv run --offline --locked pytest -q
uv run --offline --locked ruff check .
```

The first sync may download dependencies. The workflow then requires no network access or credentials. It writes six Parquet datasets, a checksum manifest, the DuckDB catalog, and CSV/PNG profiles. Use a fresh snapshot directory for another generation. The catalog refers to Parquet files by absolute path. Keep them in place or reload after moving them.

| Topic | Guide |
| --- | --- |
| Setup and CLI | [Local setup](docs/local_setup.md) |
| Data sources and acquisition status | [Source registry](docs/data_sources.md), [Live acquisition report](reports/public_data_integration_validation.md) |
| Schemas and accounting | [Financial data dictionary](docs/financial_data_dictionary.md), [Warehouse design](docs/warehouse_design.md) |
| Simulation | [Methodology](docs/synthetic_generation_methodology.md), [Financial assumptions](docs/financial_assumptions.md) |
| Historical research | [Point-in-time controls](docs/point_in_time_research.md), [Research integrity](docs/research_integrity.md) |
| Validation | [Quality controls](docs/data_quality.md), [Measured validation report](reports/milestone_1_validation.md) |
| Project direction | [Architecture](docs/architecture.md), [Roadmap](docs/project_roadmap.md), [Hands-on learning](docs/learning/README.md) |

The [MIT license](LICENSE) covers original code. See [Data licensing](docs/data_licensing.md) for external datasets and output handling.

The follow-up run loaded 14,940 local French factor and portfolio records with unknown historical release dates. See the [acquisition report](reports/public_data_integration_validation.md) for the remaining source dependencies and the fixture-validated local mortgage importer.
