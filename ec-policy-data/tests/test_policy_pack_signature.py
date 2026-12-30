from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ec_policy.signer import (
    generate_keypair,
    resolve_safe_data_path,
    verify_policy_pack,
)
from scripts.build_policy_pack import build_pack


def test_generate_keypair_and_signed_pack_roundtrip(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    assert b"BEGIN PRIVATE KEY" in private_pem
    assert b"BEGIN PUBLIC KEY" in public_pem

    pack_path = tmp_path / "policy.pack"
    manifest = build_pack(ROOT, pack_path, "1.2.3", private_key_pem=private_pem)
    verified = verify_policy_pack(pack_path, public_pem)

    assert verified == manifest
    assert verified["format_version"] == 1
    assert verified["policy_version"] == "1.2.3"
    assert isinstance(verified["signature"], str) and len(verified["signature"]) > 20
    assert "commission_profiles.json" in verified["files"]
    assert "1299.txt" in verified["files"]
    assert "tnved_eaeu.db" not in verified["files"]


def test_build_pack_with_include_db(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "1003.txt").write_text("decree 1003", encoding="utf-8")
    (data_dir / "commission_profiles.json").write_text('{"profiles": {}}', encoding="utf-8")
    db_path = data_dir / "tnved_eaeu.db"
    con = sqlite3.connect(str(db_path))
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()

    pack_path = tmp_path / "policy_with_db.pack"
    manifest = build_pack(
        tmp_path,
        pack_path,
        "2.0.0",
        private_key_pem=private_pem,
        include_db=True,
    )
    verified = verify_policy_pack(pack_path, public_pem)

    assert "tnved_eaeu.db" in manifest["files"]
    assert "commission_profiles.json" in manifest["files"]
    assert verified["files"]["tnved_eaeu.db"]["sha256"]


def test_verify_fails_on_tampered_file_payload(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    pack_path = tmp_path / "policy.pack"
    build_pack(ROOT, pack_path, "1.0.0", private_key_pem=private_pem)

    tampered_path = tmp_path / "tampered.pack"
    with zipfile.ZipFile(pack_path, "r") as zin, zipfile.ZipFile(
        tampered_path, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "1003.txt":
                data = data + b"\nTAMPERED"
            zout.writestr(info.filename, data)

    with pytest.raises(ValueError):
        verify_policy_pack(tampered_path, public_pem)


def test_verify_fails_on_tampered_manifest_or_wrong_key(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    _, other_public_pem = generate_keypair()
    pack_path = tmp_path / "policy.pack"
    build_pack(ROOT, pack_path, "1.0.0", private_key_pem=private_pem)

    with pytest.raises(ValueError):
        verify_policy_pack(pack_path, other_public_pem)

    tampered_manifest_pack = tmp_path / "tampered_manifest.pack"
    with zipfile.ZipFile(pack_path, "r") as zin, zipfile.ZipFile(
        tampered_manifest_pack, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "manifest.json":
                manifest = json.loads(data.decode("utf-8"))
                manifest["policy_version"] = "9.9.9"
                data = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
            zout.writestr(info.filename, data)

    with pytest.raises(ValueError):
        verify_policy_pack(tampered_manifest_pack, public_pem)


def test_verify_fails_on_missing_signature_or_extra_entry(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    unsigned_path = tmp_path / "unsigned.pack"
    build_pack(ROOT, unsigned_path, "1.0.0")
    with pytest.raises(ValueError):
        verify_policy_pack(unsigned_path, public_pem)

    signed_path = tmp_path / "signed.pack"
    build_pack(ROOT, signed_path, "1.0.0", private_key_pem=private_pem)
    extra_path = tmp_path / "extra.pack"
    with zipfile.ZipFile(signed_path, "r") as zin, zipfile.ZipFile(
        extra_path, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for info in zin.infolist():
            zout.writestr(info.filename, zin.read(info.filename))
        zout.writestr("smuggled.txt", b"unexpected")

    with pytest.raises(ValueError):
        verify_policy_pack(extra_path, public_pem)


def test_cli_build_pack_sign_and_include_db(tmp_path: Path) -> None:
    private_pem, public_pem = generate_keypair()
    key_file = tmp_path / "ed25519.pem"
    key_file.write_bytes(private_pem)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "1003.txt").write_text("decree", encoding="utf-8")
    (data_dir / "commission_profiles.json").write_text('{"profiles": {}}', encoding="utf-8")
    (data_dir / "tnved_eaeu.db").write_bytes(b"SQLite format 3\x00dummy")
    out_pack = tmp_path / "dist" / "policy.pack"

    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "build_policy_pack.py"),
            "--root",
            str(tmp_path),
            "--output",
            str(out_pack),
            "--policy-version",
            "3.1.0",
            "--private-key",
            str(key_file),
            "--include-db",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["metadata"]["policy_version"] == "3.1.0"
    verified = verify_policy_pack(out_pack, public_pem)
    assert "tnved_eaeu.db" in verified["files"]
    assert "commission_profiles.json" in verified["files"]


def test_resolve_safe_data_path(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    safe = resolve_safe_data_path(data_dir, "decree_1299-v1.0.txt")
    assert safe == (data_dir / "decree_1299-v1.0.txt").resolve()

    invalid_names = [
        "",
        ".txt",
        "..",
        "../secret.txt",
        "..\\secret.txt",
        "sub/1003.txt",
        "1003.json",
        "1003.txt\x00.bak",
        "bad space.txt",
        "кириллица.txt",
    ]
    for bad in invalid_names:
        with pytest.raises(ValueError):
            resolve_safe_data_path(data_dir, bad)


def test_shipped_data_inventory_and_exclusions() -> None:
    data_dir = ROOT / "data"
    required_files = [
        "1003.txt",
        "1030.txt",
        "1284.txt",
        "1285.txt",
        "1286.txt",
        "1287.txt",
        "1288.txt",
        "1299.txt",
        "fstec_dictionary.json",
        "foreign_agents.json",
        "legal_sources.json",
        "export_control_1299_flat.json",
        "tnved_eaeu.db",
        "commission_profiles.json",
        "Нежелательные организации.xlsx",
        "template_unified.xlsx",
        "publication-reference.xlsx",
        "template_unified.xlsx",
        "Заключения по шаблон.xlsx",
    ]
    for name in required_files:
        assert (data_dir / name).is_file(), f"Missing required data file: {name}"

    fstec_orders = list(data_dir.glob("Приказ ФСТЭК*.rtf"))
    assert len(fstec_orders) == 3

    certs_dir = data_dir / "author_certificates"
    assert certs_dir.is_dir() and any(certs_dir.iterdir())

    profiles_payload = json.loads((data_dir / "commission_profiles.json").read_text(encoding="utf-8"))
    assert isinstance(profiles_payload.get("profiles"), dict)
    assert len(profiles_payload["profiles"]) >= 6

    forbidden = ["users.db", "app.db", "articles_storage", "test_doc_999.txt"]
    for name in forbidden:
        assert not (data_dir / name).exists(), f"Forbidden item must not exist: {name}"
