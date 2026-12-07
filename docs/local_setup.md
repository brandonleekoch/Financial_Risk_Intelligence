# Local setup

Use Python 3.12 and `uv sync --locked`. To work offline after dependency setup use `uv run --offline --locked`. Commands below use the checkout's `configs/` files. Wheels package the defaults for use from other directories.

```sh
uv run --locked fri init
uv run --locked fri generate --profile small --snapshot data/processed/small
uv run --locked fri validate data/processed/small
uv run --locked fri load data/processed/small
uv run --locked fri profile artifacts/small --cutoff 2017-01-01
```

The `workflow` command combines generation, validation, load and profiling. Place `--database data/development.duckdb` before the subcommand when maintaining more than one catalog. Use `--profile development` or `--profile research`, a fresh output directory, and a separate report path. `--seed` overrides the profile's default. `--profiles-config` accepts a custom TOML file with a named small, development, or research section.

A failed synthetic generation may leave an incomplete directory. Public downloads and Freddie Mac Parquet staging publish their snapshot only after staging succeeds. Failed warehouse loads roll back and can reuse a verified snapshot. Database refreshes commit only after validation. Preserve snapshot files while any catalog references them. Keep temporary spill and plotted outputs on writable storage. For plotting on a restricted host, set `XDG_CACHE_HOME` to a writable directory if Fontconfig emits cache warnings.

Check disk and memory before scaling. The measured research run used 481 MiB of Parquet and peaked at roughly 1.06 GiB resident memory. DuckDB uses four threads and a 2 GB configured memory limit. Its process can allocate memory outside that limit. See [measured results](../reports/milestone_1_validation.md).

For credential setup, local or Cloud commands, and rights prerequisites, use the [provider workflows](data_sources.md). Keep source files, credentials and warehouse outputs in private storage.
