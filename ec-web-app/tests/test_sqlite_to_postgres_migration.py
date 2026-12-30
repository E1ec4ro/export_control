from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from werkzeug.security import generate_password_hash


def _create_legacy_sqlite(db_path: Path) -> dict[str, str]:
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE user (
            id INTEGER PRIMARY KEY,
            email VARCHAR(120) NOT NULL UNIQUE,
            password_hash VARCHAR(256) NOT NULL,
            is_verified BOOLEAN NOT NULL,
            verify_code VARCHAR(8),
            verify_expires DATETIME,
            last_login DATETIME,
            last_use DATETIME,
            is_banned BOOLEAN NOT NULL,
            session_id VARCHAR(64),
            full_name VARCHAR(256)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE activity_log (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            action_type VARCHAR(50),
            timestamp DATETIME
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE article_history (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            title VARCHAR(512) NOT NULL,
            authors VARCHAR(512),
            result_json TEXT,
            created_at DATETIME NOT NULL,
            analyzed_by VARCHAR(256),
            original_filename VARCHAR(256),
            stored_file_path VARCHAR(512)
        )
        """
    )

    h1 = generate_password_hash("OldPassword1!")
    h2 = generate_password_hash("OldPassword2!")
    h3 = generate_password_hash("OldPassword3!")

    conn.execute(
        "INSERT INTO user (id, email, password_hash, is_verified, is_banned, full_name) VALUES (1, 'Alice@Example.com', ?, 1, 0, NULL)",
        (h1,),
    )
    conn.execute(
        "INSERT INTO user (id, email, password_hash, is_verified, is_banned, full_name) VALUES (2, 'alice@example.com', ?, 0, 0, 'Алиса И.')",
        (h2,),
    )
    conn.execute(
        "INSERT INTO user (id, email, password_hash, is_verified, is_banned, full_name) VALUES (3, '  BOB@example.com ', ?, 1, 0, NULL)",
        (h3,),
    )

    blob = b"PK\x03\x04FAKE_EMBEDDED_DOCX_CONTENT"
    blob_b64 = base64.b64encode(blob).decode("ascii")
    result_with_blob = json.dumps(
        {
            "title": "Статья с вложением",
            "original_filename": "paper.docx",
            "original_extension": ".docx",
            "original_file_base64": blob_b64,
        },
        ensure_ascii=False,
    )
    now = datetime(2026, 3, 1, 12, 0, 0).isoformat(sep=" ")
    conn.execute(
        "INSERT INTO article_history (id, user_id, title, authors, result_json, created_at, analyzed_by, original_filename, stored_file_path) "
        "VALUES (10, 2, 'Статья с вложением', 'Иванов И.И.', ?, ?, 'alice@example.com', 'paper.docx', '')",
        (result_with_blob, now),
    )
    conn.execute(
        "INSERT INTO article_history (id, user_id, title, authors, result_json, created_at, analyzed_by, original_filename, stored_file_path) "
        "VALUES (11, 3, 'Вторая статья', 'Петров П.П.', ?, ?, 'bob@example.com', 'second.pdf', '')",
        (json.dumps({"title": "Вторая статья"}), now),
    )

    conn.execute("INSERT INTO activity_log (id, user_id, action_type, timestamp) VALUES (1, 1, 'login', ?)", (now,))
    conn.execute("INSERT INTO activity_log (id, user_id, action_type, timestamp) VALUES (2, 2, 'ai_process', ?)", (now,))
    conn.execute("INSERT INTO activity_log (id, user_id, action_type, timestamp) VALUES (3, 3, 'register', ?)", (now,))

    conn.commit()
    conn.close()
    return {"h1": h1, "h2": h2, "h3": h3, "blob_sha256": hashlib.sha256(blob).hexdigest()}


def test_sqlite_to_postgres_migration_is_idempotent_and_extracts_blobs(tmp_path):
    from scripts.migrate_sqlite_to_postgres import migrate_sqlite_to_postgres

    sqlite_db = tmp_path / "legacy_users.db"
    meta = _create_legacy_sqlite(sqlite_db)
    target_db = tmp_path / "target_pg.db"
    target_url = f"sqlite:///{target_db}"
    storage_dir = tmp_path / "migrated_storage"

    summary1 = migrate_sqlite_to_postgres(
        sqlite_path=str(sqlite_db),
        pg_url=target_url,
        storage_dir=str(storage_dir),
        admin_emails=["alice@example.com"],
    )

    summary2 = migrate_sqlite_to_postgres(
        sqlite_path=str(sqlite_db),
        pg_url=target_url,
        storage_dir=str(storage_dir),
        admin_emails=["alice@example.com"],
    )

    assert summary1["target"]["users"] == 2
    assert summary1["target"]["article_history"] == 2
    assert summary1["target"]["activity_log"] == 3
    assert summary2["target"] == summary1["target"]

    engine = create_engine(target_url)
    with engine.connect() as conn:
        users = conn.execute(text("SELECT id, email, full_name, password_hash, role, approval_status, is_verified FROM \"user\" ORDER BY email")).fetchall()
        assert len(users) == 2

        alice, bob = users[0], users[1]
        assert alice.email == "alice@example.com"
        assert alice.role == "admin"
        assert alice.approval_status == "active"
        assert bool(alice.is_verified) is True
        assert alice.full_name is not None
        assert alice.password_hash in (meta["h1"], meta["h2"])

        assert bob.email == "bob@example.com"
        assert bob.role == "user"
        assert bob.full_name == ""
        assert bob.password_hash == meta["h3"]

        histories = conn.execute(text("SELECT id, user_id, title, stored_file_path, result_json FROM article_history ORDER BY id")).fetchall()
        assert len(histories) == 2
        blob_row = histories[0]
        assert blob_row.user_id == alice.id
        parsed_json = json.loads(blob_row.result_json)
        assert "original_file_base64" not in parsed_json
        expected_blob_path = storage_dir / f"{meta['blob_sha256']}.docx"
        assert expected_blob_path.exists()
        assert Path(blob_row.stored_file_path).resolve() == expected_blob_path.resolve()

        acts = conn.execute(text("SELECT COUNT(*) FROM activity_log")).scalar_one()
        assert acts == 3


def test_sqlite_to_postgres_cli_module_invocation(tmp_path):
    import subprocess
    import sys

    sqlite_db = tmp_path / "cli_users.db"
    _create_legacy_sqlite(sqlite_db)
    target_db = tmp_path / "cli_target.db"
    target_url = f"sqlite:///{target_db}"
    storage_dir = tmp_path / "cli_storage"
    repo_root = Path(__file__).resolve().parent.parent

    help_proc = subprocess.run(
        [sys.executable, "-m", "scripts.migrate_sqlite_to_postgres", "--help"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    assert help_proc.returncode == 0
    for flag in ("--sqlite-path", "--postgres-url", "--storage-dir", "--admin-emails", "--skip-existing"):
        assert flag in help_proc.stdout

    cmd = [
        sys.executable,
        "-m",
        "scripts.migrate_sqlite_to_postgres",
        "--sqlite-path",
        str(sqlite_db),
        "--postgres-url",
        target_url,
        "--storage-dir",
        str(storage_dir),
        "--admin-emails",
        "alice@example.com",
        "--skip-existing",
    ]
    run1 = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True)
    assert run1.returncode == 0, run1.stderr + run1.stdout
    run2 = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True)
    assert run2.returncode == 0, run2.stderr + run2.stdout

    summary = json.loads(run2.stdout)
    assert summary["target"]["users"] == 2
    assert summary["target"]["article_history"] == 2
    assert summary["target"]["activity_log"] == 3

