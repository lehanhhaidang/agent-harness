#!/bin/sh
# Starts one backend process. MODE: api (default), worker, beat, channels, sandbox, or migrate.
set -eu

MODE="${MODE:-api}"

case "$MODE" in
  api)
    alembic upgrade head
    # --proxy-headers trusts X-Forwarded-For only from FORWARDED_ALLOW_IPS (read by uvicorn).
    set -- --proxy-headers
    if [ -n "${API_LIMIT_CONCURRENCY:-}" ]; then
      set -- "$@" --limit-concurrency "$API_LIMIT_CONCURRENCY"
    fi
    exec uvicorn app:create_app --factory --host 0.0.0.0 --port "${API_PORT:-5001}" "$@"
    ;;
  worker)
    exec celery -A celery_app worker \
      --loglevel "${LOG_LEVEL:-INFO}" \
      --queues "${CELERY_QUEUES:-default}" \
      --concurrency "${CELERY_CONCURRENCY:-2}"
    ;;
  beat)
    # Sends periodic tasks to the workers. Run exactly one per deployment: two would send everything twice.
    exec celery -A celery_app beat --loglevel "${LOG_LEVEL:-INFO}" --schedule /tmp/celerybeat-schedule --pidfile=
    ;;
  channels)
    # Holds outbound Telegram polling and Discord Gateway connections. Run exactly one per deployment.
    exec python -m channel_runner
    ;;
  sandbox)
    # Runs model-written code (spec P3-05). It must not get the database, Redis, or the master key.
    exec uvicorn sandbox_service.app:create_app --factory --host 0.0.0.0 --port "${SANDBOX_PORT:-8090}"
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  *)
    echo "unknown MODE: $MODE (expected api, worker, beat, channels, sandbox, or migrate)" >&2
    exit 64
    ;;
esac
