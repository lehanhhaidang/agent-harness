# One image for every backend process. MODE selects the process: api, worker, sandbox, or migrate.
# Build with the user guide as a second context, which the Setup Agent ships as its knowledge base:
#   docker build --build-context guide=../guide .

FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
WORKDIR /app

FROM base AS deps
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

FROM base AS runtime
RUN groupadd --system dawkeep && useradd --system --gid dawkeep --home /app dawkeep
# Owned as they are copied: a later `chown -R` would store every file a second time.
COPY --from=deps --chown=dawkeep:dawkeep /app/.venv /app/.venv
COPY --chown=dawkeep:dawkeep . .
COPY --from=guide --chown=dawkeep:dawkeep . guide/
# /app/storage holds the generated master key; mount a volume there.
# /app/sandbox-key holds the key the sandbox process shares with api and worker.
RUN chmod +x docker/entrypoint.sh && mkdir -p /app/storage /app/sandbox-key \
    && chown dawkeep:dawkeep /app /app/storage /app/sandbox-key
USER dawkeep
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 5001
ENTRYPOINT ["docker/entrypoint.sh"]
