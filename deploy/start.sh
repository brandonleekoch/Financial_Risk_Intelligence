#!/bin/sh
set -eu
exec python -m uvicorn financial_risk_intelligence.terminal.api:create_app --factory \
    --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 \
    --limit-concurrency 24 --backlog 64 --timeout-keep-alive 3 \
    --timeout-graceful-shutdown 10 --no-server-header --no-proxy-headers
