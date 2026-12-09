FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS frontend
RUN --mount=type=bind,source=terminal-web,target=/input \
    mkdir /build && cp -r /input/. /build/ && cd /build \
    && npm ci --no-audit --no-fund && npm run build \
    && mv dist /frontend && rm -rf /build /root/.npm

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=1 FRI_TERMINAL_PUBLIC=1
RUN --mount=type=bind,source=deploy,target=/deploy \
    --mount=type=bind,source=LICENSE,target=/project-license \
    --mount=type=bind,source=src,target=/research-source \
    --mount=type=bind,source=terminal-demo,target=/demo \
    --mount=type=bind,from=frontend,source=/frontend,target=/frontend \
    python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r /deploy/runtime.lock \
    && python -m pip check && mkdir -p /app/terminal-web \
    && cp -r /research-source /app/src && cp -r /demo /app/terminal-demo \
    && cp -r /frontend /app/terminal-web/dist && cp /deploy/start.sh /app/start.sh \
    && cp /project-license /app/LICENSE && chmod -R a+rX /app
WORKDIR /app
USER 10001:10001
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
    CMD python -c 'import os, urllib.request; urllib.request.urlopen("http://127.0.0.1:" + os.getenv("PORT", "10000") + "/ready", timeout=2).close()'
ENTRYPOINT ["/bin/sh", "/app/start.sh"]
