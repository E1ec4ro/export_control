from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from ec_web.models import ActivityLog, ArticleHistory, User, db

_ALLOWED_BLOB_EXTS = frozenset({".pdf", ".docx", ".doc", ".txt", ".md", ".rtf", ".bin"})


def _normalize_pg_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg2://" + url[len("postgresql+psycopg://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _parse_dt(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _extract_blob_and_clean_result(
    raw_json: str | None,
    orig_filename: str,
    existing_stored_path: str,
    storage_dir: Path,
) -> tuple[str | None, str, int]:
    if not raw_json:
        return raw_json, existing_stored_path, 0
    try:
        parsed = json.loads(raw_json)
    except ValueError:
        return raw_json, existing_stored_path, 0
    if not isinstance(parsed, dict):
        return raw_json, existing_stored_path, 0

    b64_data = parsed.pop("original_file_base64", None)
    extracted_count = 0
    stored_path = existing_stored_path

    if isinstance(b64_data, str) and b64_data.strip():
        try:
            raw_bytes = base64.b64decode(b64_data, validate=True)
            ext = (
                str(parsed.get("original_extension") or "")
                or os.path.splitext(str(parsed.get("original_filename") or orig_filename or ""))[1]
            ).lower()
            if ext not in _ALLOWED_BLOB_EXTS:
                ext = ".bin"
            digest = hashlib.sha256(raw_bytes).hexdigest()
            storage_dir.mkdir(parents=True, exist_ok=True)
            out_path = storage_dir / f"{digest}{ext}"
            if not out_path.exists():
                out_path.write_bytes(raw_bytes)
            if not stored_path:
                stored_path = str(out_path)
            extracted_count = 1
        except (binascii.Error, ValueError):
            pass

    cleaned_json = json.dumps(parsed, ensure_ascii=False)
    return cleaned_json, stored_path, extracted_count


def _sync_postgres_sequences(conn: Any) -> None:
    if conn.dialect.name != "postgresql":
        return
    for table_name in ("user", "article_history", "activity_log"):
        conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('\"{table_name}\"', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM \"{table_name}\"), 1), "
                f"(SELECT MAX(id) FROM \"{table_name}\") IS NOT NULL)"
            )
        )


def migrate_sqlite_to_postgres(
    sqlite_path: str,
    pg_url: str,
    storage_dir: str,
    admin_emails: Iterable[str] | None = None,
    skip_existing: bool = False,
) -> dict[str, Any]:
    src_path = Path(sqlite_path).resolve()
    uri = f"file:{src_path.as_posix()}?mode=ro"
    src = sqlite3.connect(uri, uri=True)
    src.row_factory = sqlite3.Row

    admin_set = {str(e).strip().lower() for e in (admin_emails or []) if str(e).strip()}
    storage_path = Path(storage_dir).resolve()
    storage_path.mkdir(parents=True, exist_ok=True)

    target_engine = create_engine(_normalize_pg_url(pg_url))
    db.metadata.create_all(target_engine)

    try:
        src_users = src.execute("SELECT * FROM user ORDER BY id ASC").fetchall()
        src_histories = src.execute("SELECT * FROM article_history ORDER BY id ASC").fetchall()
        src_activities = src.execute("SELECT * FROM activity_log ORDER BY id ASC").fetchall()

        sqlite_counts = {
            "users": len(src_users),
            "article_history": len(src_histories),
            "activity_log": len(src_activities),
        }

        canonical_by_email: dict[str, dict[str, Any]] = {}
        old_id_to_email: dict[int, str] = {}

        for row in src_users:
            norm_email = str(row["email"] or "").strip().lower()
            if not norm_email:
                continue
            old_id_to_email[int(row["id"])] = norm_email
            full_name = str(row["full_name"] or "").strip() if "full_name" in row.keys() else ""
            is_ver = bool(row["is_verified"])
            existing = canonical_by_email.get(norm_email)
            if existing is None:
                canonical_by_email[norm_email] = {
                    "email": norm_email,
                    "full_name": full_name,
                    "password_hash": str(row["password_hash"] or ""),
                    "is_verified": is_ver,
                    "is_banned": bool(row["is_banned"]),
                    "last_login": _parse_dt(row["last_login"]),
                    "last_use": _parse_dt(row["last_use"]),
                }
            else:
                if not existing["full_name"] and full_name:
                    existing["full_name"] = full_name
                if is_ver and not existing["is_verified"]:
                    existing["password_hash"] = str(row["password_hash"] or "")
                    existing["is_verified"] = True
                ll = _parse_dt(row["last_login"])
                if ll and (existing["last_login"] is None or ll > existing["last_login"]):
                    existing["last_login"] = ll
                lu = _parse_dt(row["last_use"])
                if lu and (existing["last_use"] is None or lu > existing["last_use"]):
                    existing["last_use"] = lu

        extracted_blobs = 0
        with Session(target_engine) as session:
            email_to_target_id: dict[str, int] = {}
            for norm_email, udata in canonical_by_email.items():
                target_user = session.query(User).filter_by(email=norm_email).first()
                desired_role = "admin" if norm_email in admin_set else "user"
                if target_user is None:
                    target_user = User(
                        email=norm_email,
                        full_name=udata["full_name"],
                        password_hash=udata["password_hash"],
                        role=desired_role,
                        approval_status="active",
                        is_verified=True,
                        is_banned=udata["is_banned"],
                        last_login=udata["last_login"],
                        last_use=udata["last_use"],
                        session_id=None,
                        created_at=udata["last_login"] or datetime.now(),
                    )
                    session.add(target_user)
                    session.flush()
                else:
                    if not skip_existing:
                        if not target_user.full_name and udata["full_name"]:
                            target_user.full_name = udata["full_name"]
                        if norm_email in admin_set:
                            target_user.role = "admin"
                        target_user.approval_status = "active"
                        target_user.is_verified = True
                email_to_target_id[norm_email] = target_user.id

            for hrow in src_histories:
                old_uid = int(hrow["user_id"])
                norm_email = old_id_to_email.get(old_uid)
                if not norm_email or norm_email not in email_to_target_id:
                    continue
                target_uid = email_to_target_id[norm_email]
                title = str(hrow["title"] or "").strip()
                created_at = _parse_dt(hrow["created_at"]) or datetime.now()
                existing_hist = (
                    session.query(ArticleHistory)
                    .filter_by(user_id=target_uid, title=title, created_at=created_at)
                    .first()
                )
                if existing_hist is not None:
                    continue

                keys = hrow.keys()
                orig_fn = str(hrow["original_filename"] or "").strip() if "original_filename" in keys else ""
                stored_p = str(hrow["stored_file_path"] or "").strip() if "stored_file_path" in keys else ""
                analyzed_by = str(hrow["analyzed_by"] or "").strip() if "analyzed_by" in keys else ""
                raw_rj = hrow["result_json"] if "result_json" in keys else None

                cleaned_rj, resolved_path, n_blobs = _extract_blob_and_clean_result(
                    raw_rj, orig_fn, stored_p, storage_path
                )
                extracted_blobs += n_blobs

                hist = ArticleHistory(
                    user_id=target_uid,
                    title=title,
                    authors=str(hrow["authors"] or "").strip(),
                    analyzed_by=analyzed_by,
                    original_filename=orig_fn,
                    stored_file_path=resolved_path,
                    result_json=cleaned_rj,
                    created_at=created_at,
                )
                session.add(hist)

            for arow in src_activities:
                if arow["user_id"] is None:
                    continue
                old_uid = int(arow["user_id"])
                norm_email = old_id_to_email.get(old_uid)
                if not norm_email or norm_email not in email_to_target_id:
                    continue
                target_uid = email_to_target_id[norm_email]
                action_type = str(arow["action_type"] or "")
                ts = _parse_dt(arow["timestamp"])
                existing_act = (
                    session.query(ActivityLog)
                    .filter_by(user_id=target_uid, action_type=action_type, timestamp=ts)
                    .first()
                )
                if existing_act is not None:
                    continue
                session.add(ActivityLog(user_id=target_uid, action_type=action_type, timestamp=ts))

            session.commit()

        with target_engine.begin() as conn:
            _sync_postgres_sequences(conn)

        with Session(target_engine) as session:
            target_counts = {
                "users": session.query(User).count(),
                "article_history": session.query(ArticleHistory).count(),
                "activity_log": session.query(ActivityLog).count(),
            }

        summary = {
            "sqlite": sqlite_counts,
            "target": target_counts,
            "deduped_users": sqlite_counts["users"] - len(canonical_by_email),
            "extracted_blobs": extracted_blobs,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return summary
    finally:
        src.close()
        target_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite-path", "--sqlite", dest="sqlite_path", required=True)
    parser.add_argument("--postgres-url", "--pg-url", dest="postgres_url", default=os.getenv("DATABASE_URL", ""))
    parser.add_argument(
        "--storage-dir",
        default=os.getenv("STORAGE_DIR") or os.getenv("UPLOAD_DIR") or "/var/lib/ec/uploads",
    )
    parser.add_argument("--admin-emails", default=os.getenv("ADMIN_EMAILS", ""))
    parser.add_argument("--skip-existing", action="store_true", default=False)
    args = parser.parse_args()
    if not args.postgres_url:
        parser.error("--postgres-url (or DATABASE_URL) is required")
    admins = [e.strip() for e in args.admin_emails.split(",") if e.strip()]
    migrate_sqlite_to_postgres(
        args.sqlite_path,
        args.postgres_url,
        args.storage_dir,
        admin_emails=admins,
        skip_existing=args.skip_existing,
    )


if __name__ == "__main__":
    main()

