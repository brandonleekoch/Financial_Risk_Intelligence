# FRED integration

The official Version 1 API accepted a bounded connectivity check using `FRED_API`. The adapter prefers that variable and falls back to `FRED_API_KEY`. Set the variable through a private runtime secret or your local secret manager. Leave shell tracing disabled. Request credentials stay out of manifests and HTTP client logs.

FRED Services terms prohibit using services or content in connection with software development or training, including machine learning. This project's intended integration falls within that restriction. The live check ended before payload storage or warehouse ingestion. Obtain written authorization for the intended software and modeling use and confirm rights for each underlying series before enabling live ingestion. ICE credit spreads and University of Michigan sentiment require separate source review. [FRED legal notices](https://fred.stlouisfed.org/legal/), [API terms](https://fred.stlouisfed.org/docs/api/terms_of_use.html), [Verified series registry](data_sources.md)

With those permissions, start with a named series confirmed by your rights review and use a private directory.

```sh
uv run --locked fri acquire FRED data/raw/fred-pilot --series GDPC1 --since 2006-01-01 --confirm-storage-rights
uv run --locked fri load-public data/raw/fred-pilot
```

Omitting `--series` requests the 25 registry entries. The API metadata supplies titles, native units, frequency, seasonal adjustment and coverage. Source metadata payloads retain original notes and attribution, and each observation links to its series and retrieval time. A dot is an explicit missing value. A current FRED observation has unknown historical availability and stays out of strict cutoff queries.
