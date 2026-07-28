#!/bin/sh
# CERIP backend entrypoint.
# 1. Wait for PostgreSQL (60 s timeout, 1 s retry interval).
# 2. Run Alembic migrations — exit immediately on failure.
# 3. Launch uvicorn.
set -e

DIVIDER="━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

printf "\n%s\n" "$DIVIDER"
printf "  CERIP Explorer\n"
printf "\n"
printf "  Environment : %s\n" "${APP_ENV:-development}"
printf "  Database    : %s\n" "${POSTGRES_HOST:-postgres}"
printf "%s\n\n" "$DIVIDER"

# ── Wait for PostgreSQL ───────────────────────────────────────────────────────
TIMEOUT=60
ELAPSED=0

printf "  Postgres    : Waiting (timeout: %ds)...\n" "$TIMEOUT"

until pg_isready -h "${POSTGRES_HOST:-postgres}" -p "${POSTGRES_PORT:-5432}" -U "${POSTGRES_USER:-cerip}" -q; do
    if [ "$ELAPSED" -ge "$TIMEOUT" ]; then
        printf "\n  Postgres    : Timed out waiting for PostgreSQL after %ds.\n\n" "$TIMEOUT"
        exit 1
    fi
    sleep 1
    ELAPSED=$((ELAPSED + 1))
    printf "  Postgres    : Retrying... (%ds elapsed)\n" "$ELAPSED"
done

printf "  Postgres    : Ready (%ds)\n" "$ELAPSED"

# ── Run migrations ────────────────────────────────────────────────────────────
printf "  Migration   : Running...\n"

alembic upgrade head

printf "  Migration   : Complete\n"

# ── Launch application ────────────────────────────────────────────────────────
printf "  API         : Starting...\n"
printf "  Listening   : http://0.0.0.0:%s\n" "${PORT:-8000}"
printf "\n%s\n\n" "$DIVIDER"

exec uvicorn cerip.api.server:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --log-level "${LOG_LEVEL:-info}"
