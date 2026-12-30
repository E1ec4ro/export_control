#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env"
SQLITE_PATH="${1:-${LEGACY_SQLITE_PATH:-}}"

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "Missing .env file in ${REPO_ROOT}. Copy .env.example to .env and set strong secrets." >&2
    exit 1
fi

set -a
source "${ENV_FILE}"
set +a

for var_name in POSTGRES_PASSWORD DATABASE_URL SECRET_KEY ADMIN_PASSWORD EC_CORE_API_TOKEN EC_DOCS_API_TOKEN; do
    val="${!var_name:-}"
    if [[ -z "${val}" || ${#val} -lt 16 || "${val}" == *"CHANGE_ME"* ]]; then
        echo "Invalid or placeholder secret ${var_name} in .env" >&2
        exit 1
    fi
done

cd "${REPO_ROOT}"
docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml up -d --wait ec-postgres
docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml up ec-log-init
docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml run --rm --no-deps ec-web python -m alembic upgrade head

if [[ -n "${SQLITE_PATH}" ]]; then
    if [[ ! -f "${SQLITE_PATH}" ]]; then
        echo "SQLite file not found: ${SQLITE_PATH}" >&2
        exit 1
    fi
    ABS_SQLITE="$(cd "$(dirname "${SQLITE_PATH}")" && pwd)/$(basename "${SQLITE_PATH}")"
    MIG_ARGS=(
        --sqlite /tmp/users.db
        --pg-url "${DATABASE_URL}"
        --storage-dir /var/lib/ec/uploads
    )
    if [[ -n "${ADMIN_EMAILS:-}" ]]; then
        MIG_ARGS+=(--admin-emails "${ADMIN_EMAILS}")
    fi
    docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml run --rm --no-deps \
        -v "${ABS_SQLITE}:/tmp/users.db:ro" \
        ec-web python -m scripts.migrate_sqlite_to_postgres "${MIG_ARGS[@]}"
fi
