from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ec_policy.signer import resolve_safe_data_path, sign_manifest

POLICY_FILES = (
    "1003.txt",
    "1030.txt",
    "1284.txt",
    "1285.txt",
    "1286.txt",
    "1287.txt",
    "1288.txt",
    "1299.txt",
    "export_control_1299_flat.json",
    "foreign_agents.json",
    "fstec_dictionary.json",
    "legal_sources.json",
    "commission_profiles.json",
)


def source_revision(root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _collect_payloads(data_dir: Path, include_db: bool) -> dict[str, bytes]:
    payloads: dict[str, bytes] = {}
    for name in POLICY_FILES:
        if name.endswith(".txt"):
            path = resolve_safe_data_path(data_dir, name)
        else:
            path = data_dir / name
        if path.is_file():
            payloads[name] = path.read_bytes()
    for path in sorted(data_dir.glob("Приказ ФСТЭК*.rtf")):
        payloads[path.name] = path.read_bytes()
    undesirable = data_dir / "Нежелательные организации.xlsx"
    if undesirable.is_file():
        payloads[undesirable.name] = undesirable.read_bytes()
    if include_db:
        db_path = data_dir / "tnved_eaeu.db"
        if not db_path.is_file():
            raise FileNotFoundError(f"Missing tnved_eaeu.db in {data_dir}")
        payloads[db_path.name] = db_path.read_bytes()
    return payloads


def build_pack(
    root: Path,
    output: Path,
    policy_version: str,
    private_key_pem: bytes | str | None = None,
    include_db: bool = False,
) -> dict[str, Any]:
    data_dir = root / "data"
    payloads = _collect_payloads(data_dir, include_db=include_db)
    if not payloads:
        raise RuntimeError(f"No policy files found under {data_dir}")

    manifest: dict[str, Any] = {
        "format_version": 1,
        "policy_version": policy_version,
        "build_date": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "source_revision": source_revision(root),
        "signature": None,
        "files": {
            name: {
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
            for name, content in sorted(payloads.items())
        },
    }
    if private_key_pem is not None:
        manifest = sign_manifest(manifest, private_key_pem)

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        )
        for name, content in sorted(payloads.items()):
            archive.writestr(name, content)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=Path("build/policy.pack"))
    parser.add_argument("--policy-version", default="1.0.0")
    parser.add_argument("--private-key", type=Path, default=None)
    parser.add_argument("--include-db", action="store_true")
    args = parser.parse_args()

    private_key_pem: bytes | None = None
    if args.private_key is not None:
        private_key_pem = args.private_key.resolve().read_bytes()

    manifest = build_pack(
        args.root.resolve(),
        args.output.resolve(),
        args.policy_version,
        private_key_pem=private_key_pem,
        include_db=args.include_db,
    )
    print(
        json.dumps(
            {
                "output": str(args.output.resolve()),
                "metadata": {
                    key: manifest[key]
                    for key in (
                        "format_version",
                        "policy_version",
                        "build_date",
                        "source_revision",
                        "signature",
                    )
                },
                "file_count": len(manifest["files"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
