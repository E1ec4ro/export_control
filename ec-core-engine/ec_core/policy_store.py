from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import zipfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def resolve_data_dir(data_dir: str | os.PathLike[str] | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    env_dir = os.getenv("EC_POLICY_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    repo_root = Path(__file__).resolve().parents[1]
    local_data = repo_root / "data"
    if local_data.is_dir():
        return local_data
    sibling_data = repo_root.parent / "ec-policy-data" / "data"
    if sibling_data.is_dir():
        return sibling_data
    return local_data


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    payload = dict(manifest)
    payload["signature"] = None
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def sign_manifest(manifest: dict[str, Any], private_key_pem: str | bytes) -> str:
    pem_bytes = private_key_pem.encode("utf-8") if isinstance(private_key_pem, str) else private_key_pem
    private_key = serialization.load_pem_private_key(pem_bytes, password=None)
    signature_bytes = private_key.sign(canonical_manifest_bytes(manifest))
    return base64.b64encode(signature_bytes).decode("ascii")


def _load_public_key_bytes(key_or_path: str | bytes) -> bytes:
    if isinstance(key_or_path, bytes):
        return key_or_path
    stripped = key_or_path.strip()
    if "-----BEGIN " in stripped:
        return stripped.replace("\\n", "\n").encode("utf-8")
    candidate = Path(stripped)
    if candidate.is_file():
        return candidate.read_bytes()
    return stripped.replace("\\n", "\n").encode("utf-8")


def verify_manifest_signature(manifest: dict[str, Any], public_key_pem: str | bytes) -> None:
    signature = manifest.get("signature")
    if not isinstance(signature, str) or not signature.strip():
        raise ValueError("Policy pack signature is missing")
    sig_str = signature.strip()
    try:
        signature_bytes = base64.b64decode(sig_str, validate=True)
    except (binascii.Error, ValueError):
        try:
            signature_bytes = bytes.fromhex(sig_str)
        except ValueError as exc:
            raise ValueError("Invalid policy pack signature encoding") from exc
    try:
        pem_bytes = _load_public_key_bytes(public_key_pem)
        public_key = serialization.load_pem_public_key(pem_bytes)
        if not isinstance(public_key, Ed25519PublicKey):
            raise ValueError("Policy public key must be Ed25519")
        try:
            public_key.verify(signature_bytes, canonical_manifest_bytes(manifest))
        except InvalidSignature:
            alt_payload = json.dumps(
                {k: v for k, v in manifest.items() if k != "signature"},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            public_key.verify(signature_bytes, alt_payload)
    except InvalidSignature as exc:
        raise ValueError("Policy pack signature verification failed") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid policy public key or signature") from exc


class PolicyStore(ABC):
    @abstractmethod
    def read_bytes(self, name: str) -> bytes:
        pass

    def read_text(self, name: str, encoding: str = "utf-8") -> str:
        return self.read_bytes(name).decode(encoding)

    def read_json(self, name: str) -> Any:
        return json.loads(self.read_text(name))

    @property
    def metadata(self) -> dict[str, Any]:
        return {}


class DirectoryPolicyStore(PolicyStore):
    def __init__(self, root: str | os.PathLike[str]):
        self.root = Path(root).resolve()

    def read_bytes(self, name: str) -> bytes:
        candidate = (self.root / name).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("Policy artifact path escapes the configured directory")
        return candidate.read_bytes()


class PackedPolicyStore(PolicyStore):
    MANIFEST = "manifest.json"

    def __init__(
        self,
        pack_path: str | os.PathLike[str],
        public_key_pem: str | bytes | None = None,
    ):
        self.pack_path = Path(pack_path).resolve()
        with zipfile.ZipFile(self.pack_path, "r") as archive:
            try:
                manifest = json.loads(archive.read(self.MANIFEST))
            except (KeyError, json.JSONDecodeError) as exc:
                raise ValueError("Invalid policy.pack manifest") from exc
        if manifest.get("format_version") != 1:
            raise ValueError("Unsupported policy.pack format_version")
        if not isinstance(manifest.get("files"), dict):
            raise ValueError("Invalid policy.pack file index")
        effective_key = public_key_pem if public_key_pem is not None else os.getenv("EC_POLICY_PUBLIC_KEY", "").strip()
        if effective_key:
            verify_manifest_signature(manifest, effective_key)
        self._metadata = manifest

    @property
    def metadata(self) -> dict[str, Any]:
        return {key: self._metadata.get(key) for key in (
            "format_version", "policy_version", "build_date", "source_revision",
            "signature",
        )}

    def read_bytes(self, name: str) -> bytes:
        normalized = Path(name).as_posix()
        entry = self._metadata["files"].get(normalized)
        if not entry:
            raise FileNotFoundError(normalized)
        with zipfile.ZipFile(self.pack_path, "r") as archive:
            payload = archive.read(normalized)
        expected = entry.get("sha256") if isinstance(entry, dict) else None
        actual = hashlib.sha256(payload).hexdigest()
        if not expected or actual != expected:
            raise ValueError(f"Policy artifact integrity check failed: {normalized}")
        return payload


def default_policy_store(data_dir: str | os.PathLike[str] | None = None) -> PolicyStore:
    pack_path = os.getenv("EC_POLICY_PACK_PATH", "").strip()
    if pack_path:
        return PackedPolicyStore(pack_path)
    return DirectoryPolicyStore(resolve_data_dir(data_dir))
