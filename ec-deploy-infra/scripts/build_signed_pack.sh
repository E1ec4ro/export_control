#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
POLICY_REPO="$(cd "${REPO_ROOT}/../ec-policy-data" && pwd)"
OUT_DIR="${REPO_ROOT}/policy_pack"
PRIV_KEY="${OUT_DIR}/private.pem"
PUB_KEY="${OUT_DIR}/public.pem"
PACK_PATH="${OUT_DIR}/policy.pack"
POLICY_VERSION="${1:-1.0.0}"

mkdir -p "${OUT_DIR}"

if [[ ! -f "${PRIV_KEY}" || ! -f "${PUB_KEY}" ]]; then
    python3 -c 'import pathlib, sys; sys.path.insert(0, sys.argv[1]); from ec_policy.signer import generate_keypair; priv, pub = generate_keypair(); pathlib.Path(sys.argv[2]).write_bytes(priv); pathlib.Path(sys.argv[3]).write_bytes(pub)' "${POLICY_REPO}" "${PRIV_KEY}" "${PUB_KEY}"
fi

python3 "${POLICY_REPO}/scripts/build_policy_pack.py" --root "${POLICY_REPO}" --output "${PACK_PATH}" --policy-version "${POLICY_VERSION}" --private-key "${PRIV_KEY}"
python3 -c 'import pathlib, sys; sys.path.insert(0, sys.argv[1]); from ec_policy.signer import verify_policy_pack; info = verify_policy_pack(sys.argv[2], pathlib.Path(sys.argv[3]).read_bytes()); print("Verified policy pack:", info.get("policy_version"))' "${POLICY_REPO}" "${PACK_PATH}" "${PUB_KEY}"

