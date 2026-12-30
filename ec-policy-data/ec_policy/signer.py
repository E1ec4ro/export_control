from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

SAFE_DATA_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.txt$")


def resolve_safe_data_path(data_dir: str | Path, filename: str) -> Path:
    if not isinstance(filename, str) or not SAFE_DATA_FILENAME_RE.fullmatch(filename):
        raise ValueError(f"Unsafe data filename: {filename!r}")
    base = Path(data_dir).resolve()
    candidate = (base / filename).resolve()
    if candidate == base or candidate.parent != base:
        raise ValueError(f"Resolved path escapes data directory: {filename!r}")
    return candidate


def _to_pem_bytes(pem: bytes | str) -> bytes:
    if isinstance(pem, bytes):
        return pem
    if isinstance(pem, str):
        return pem.encode("utf-8")
    raise TypeError("PEM key must be bytes or str")


def generate_keypair() -> tuple[bytes, bytes]:
    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    manifest_payload = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(
        manifest_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sign_manifest(manifest: dict[str, Any], private_key_pem: bytes | str) -> dict[str, Any]:
    key = serialization.load_pem_private_key(_to_pem_bytes(private_key_pem), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("Private key must be Ed25519")
    signature = key.sign(canonical_manifest_bytes(manifest))
    signed = dict(manifest)
    signed["signature"] = base64.b64encode(signature).decode("ascii")
    return signed


def verify_manifest_signature(manifest: dict[str, Any], public_key_pem: bytes | str) -> None:
    sig_value = manifest.get("signature")
    if not isinstance(sig_value, str) or not sig_value:
        raise ValueError("Missing policy pack signature")
    try:
        sig_bytes = base64.b64decode(sig_value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Malformed base64 policy pack signature") from exc
    key = serialization.load_pem_public_key(_to_pem_bytes(public_key_pem))
    if not isinstance(key, Ed25519PublicKey):
        raise TypeError("Public key must be Ed25519")
    try:
        key.verify(sig_bytes, canonical_manifest_bytes(manifest))
    except InvalidSignature as exc:
        raise ValueError("Invalid policy pack signature") from exc


def verify_policy_pack(pack_path: str | Path, public_key_pem: bytes | str) -> dict[str, Any]:
    resolved_pack = Path(pack_path).resolve()
    with zipfile.ZipFile(resolved_pack, "r") as archive:
        try:
            manifest_raw = archive.read("manifest.json")
            manifest = json.loads(manifest_raw.decode("utf-8"))
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Invalid policy pack manifest") from exc

        if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
            raise ValueError("Unsupported policy pack format_version")
        files_index = manifest.get("files")
        if not isinstance(files_index, dict) or not files_index:
            raise ValueError("Invalid policy pack files index")

        verify_manifest_signature(manifest, public_key_pem)

        archive_members = {name for name in archive.namelist() if name != "manifest.json"}
        expected_members = set(files_index.keys())
        if archive_members != expected_members:
            raise ValueError("Policy pack entries do not match manifest")

        for name, entry in files_index.items():
            if not isinstance(entry, dict):
                raise TypeError(f"Invalid manifest entry for {name}")
            expected_sha = entry.get("sha256")
            if not isinstance(expected_sha, str) or not expected_sha:
                raise ValueError(f"Invalid manifest entry sha256 for {name}")
            payload = archive.read(name)
            actual_sha256 = hashlib.sha256(payload).hexdigest()
            if not hmac.compare_digest(actual_sha256, expected_sha):
                raise ValueError(f"SHA-256 mismatch for {name}")
            if "size" in entry and entry["size"] != len(payload):
                raise ValueError(f"Size mismatch for {name}")

    return manifest
