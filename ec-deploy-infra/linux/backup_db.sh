#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
    echo "Missing .env file in ${REPO_ROOT}" >&2
    exit 1
fi

set -a
source "${ENV_FILE}"
set +a

PG_USER="${POSTGRES_USER:-ec_user}"
PG_DB="${POSTGRES_DB:-export_control}"
BACKUP_DIR="${1:-${REPO_ROOT}/backups}"
RETENTION_DAYS="${EC_JOB_RETENTION_DAYS:-30}"
BACKUP_KEEP_DAYS="${EC_BACKUP_KEEP_DAYS:-14}"
STAMP="$(date +%Y%m%d_%H%M%S)"

mkdir -p "${BACKUP_DIR}"
cd "${REPO_ROOT}"

docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml exec -T ec-postgres \
    pg_dump -U "${PG_USER}" -d "${PG_DB}" --clean --if-exists | gzip > "${BACKUP_DIR}/ec_postgres_${STAMP}.sql.gz"

docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml exec -T ec-web \
    tar -czf - -C /var/lib/ec/uploads . > "${BACKUP_DIR}/ec_uploads_${STAMP}.tar.gz"

docker compose -f docker-compose.yml -f docker-compose.ubuntu.yml exec -T ec-postgres \
    psql -U "${PG_USER}" -d "${PG_DB}" -c "DELETE FROM analysis_job WHERE status IN ('completed', 'failed') AND updated_at < NOW() - INTERVAL '${RETENTION_DAYS} days';"

find "${BACKUP_DIR}" -type f -mtime "+${BACKUP_KEEP_DAYS}" -delete
echo "Backup complete: ${BACKUP_DIR}/ec_postgres_${STAMP}.sql.gz"

