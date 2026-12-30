#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CERT_DIR="${REPO_ROOT}/nginx/certs"
CERT_PATH="${CERT_DIR}/server.crt"
KEY_PATH="${CERT_DIR}/server.key"

if [[ -f "${CERT_PATH}" && -f "${KEY_PATH}" ]]; then
    echo "TLS certificates already exist in ${CERT_DIR}"
    exit 0
fi

mkdir -p "${CERT_DIR}"

if command -v openssl >/dev/null 2>&1; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
        -keyout "${KEY_PATH}" \
        -out "${CERT_PATH}" \
        -subj "/CN=localhost" \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
else
    docker run --rm -v "${CERT_DIR}:/certs" alpine:3.20 sh -c \
        "apk add --no-cache openssl >/dev/null && openssl req -x509 -nodes -newkey rsa:2048 -days 365 -keyout /certs/server.key -out /certs/server.crt -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1'"
fi

chmod 600 "${KEY_PATH}"
chmod 644 "${CERT_PATH}"
echo "Generated self-signed TLS certificate at ${CERT_PATH}"
