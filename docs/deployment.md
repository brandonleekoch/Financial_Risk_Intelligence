# Deploy the portfolio demonstration

The repository contains a Docker deployment for a single free Render web service. Public deployment remains pending owner review. The runtime verifies the portable bundle at startup and uses one non-root Uvicorn worker. No credentials, database, persistent disk, public MLflow service or paid resource are required.

## Local container verification

```sh
docker build -t financial-risk-intelligence:1.0.0 .
docker run --rm --memory=512m --cpus=1 --read-only --tmpfs /tmp:rw,size=64m \
  -p 127.0.0.1:10000:10000 financial-risk-intelligence:1.0.0
curl --fail http://127.0.0.1:10000/ready
```

Port defaults to 10000. The entrypoint uses Render’s assigned `PORT` when present. Requests use the prepared bundle exclusively. The public API caps POST bodies at 8 KiB and query strings at 2 KiB, limits rows by resource, and disables interactive API documentation. CSP permits the chart library’s inline styles and restricts script and data requests to the application origin. API and HTML responses use no-store. Fingerprinted static assets are immutable.

The minimal Python runtime is resolved from the shared uv lock. To reproduce its export or run it outside Docker:

```sh
uv export --locked --only-group public-runtime --no-emit-project --output-file deploy/runtime.lock
uv venv --python 3.12 /tmp/fri-runtime
uv pip sync --python /tmp/fri-runtime/bin/python --require-hashes deploy/runtime.lock
FRI_TERMINAL_PUBLIC=1 PYTHONPATH=src OPENBLAS_NUM_THREADS=1 PATH="/tmp/fri-runtime/bin:$PATH" sh deploy/start.sh
```

Build the frontend with `npm --prefix terminal-web ci` and `npm --prefix terminal-web run build` before running outside Docker.

## Owner deployment on Render after merge

1. In the workspace that owns your portfolio services, check free instance hours and included build and outbound bandwidth. Keep the existing service intact. If the workspace cannot fit a second service without charges, stop before creating it.
2. In the Render dashboard choose **New → Blueprint**, connect your existing GitHub repository, and choose `main` and the root `render.yaml`.
3. Review the preview before applying it. Expect exactly one web service, Docker runtime, Free compute, health check `/ready`, no disk or database, and automatic deployments disabled. If the suggested service name conflicts, use a distinct available name. Confirm the plan is free before applying.
4. After the first build and health check pass, copy the HTTPS address shown by Render. Verify its `/ready`, the overview, a direct refresh on another page, an analytical API response, and a calculator. Only then add the verified address to the README or release.
5. For later releases, deploy the reviewed commit manually from the service dashboard. Create the annotated `v1.0.0` tag and GitHub release only after review and merge, using the reviewed merge commit and [release notes](releases/v1.0.0.md).

Render documents a 15-minute inactivity spin-down and a wake-up delay of about a minute. The Free compute plan lists 512 MB and 0.1 CPU. Each workspace shares 750 free instance hours per calendar month, plus its applicable pipeline and bandwidth allowances. The filesystem is ephemeral and free services may be suspended or restricted when allowances are exhausted. Verify current workspace limits and billing settings before deployment. Local timing does not predict hosted cold start or throughput. [Free services](https://render.com/docs/free) · [Docker](https://render.com/docs/docker) · [Web services](https://render.com/docs/web-services) · [Blueprint specification](https://render.com/docs/blueprint-spec) · [Health checks](https://render.com/docs/health-checks)
