#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "Missing .env file in ${REPO_ROOT}. Copy .env.example to .env and set strong secrets." >&2
    exit 1
fi

set -a
source "${ENV_FILE}"
set +a

for var_name in POSTGRES_PASSWORD DATABASE_URL SECRET_KEY ADMIN_PASSWORD EC_CORE_API_TOKEN EC_DOCS_API_TOKEN; do
    val="${!var_name:-}"
    if [[ -z "${val}" || ${#val} -lt 16 ]]; then
        echo "Secret ${var_name} must be set and at least 16 characters long in .env" >&2
        exit 1
    fi
    if [[ "${val}" == *"CHANGE_ME"* || "${val}" == *"replace-with"* || "${val}" == *"changeme"* ]]; then
        echo "Secret ${var_name} still uses a placeholder value in .env" >&2
        exit 1
    fi
done

"${REPO_ROOT}/scripts/init_tls.sh"

cd "${REPO_ROOT}"
if [[ "${EC_COMPOSE_PROFILE:-}" == "ollama-gpu" ]]; then
    docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml --profile ollama-gpu up -d --build
else
    docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml up -d --build
fi
