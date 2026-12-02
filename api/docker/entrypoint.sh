#!/bin/sh
# Starts one backend process. MODE: api (default), worker, or migrate.
set -eu

MODE="${MODE:-api}"

case "$MODE" in
  api)
    alembic upgrade head
    exec uvicorn app:create_app --factory --host 0.0.0.0 --port "${API_PORT:-5001}" --proxy-headers
    ;;
  worker)
    exec celery -A celery_app worker \
      --loglevel "${LOG_LEVEL:-INFO}" \
      --queues "${CELERY_QUEUES:-default}" \
      --concurrency "${CELERY_CONCURRENCY:-2}"
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  *)
    echo "unknown MODE: $MODE (expected api, worker, or migrate)" >&2
    exit 64
    ;;
esac
