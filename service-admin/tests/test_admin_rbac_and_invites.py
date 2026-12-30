import hashlib
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from flask_sqlalchemy import SQLAlchemy


def _extract_csrf(html: str) -> str:
    marker = 'name="_csrf_token" value="'
    start = html.index(marker) + len(marker)
    end = html.index('"', start)
    return html[start:end]


@pytest.fixture()
def admin_app(tmp_path):
    from wsgi import create_app

    db_path = tmp_path / "rbac.db"
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "SECRET_KEY": "test-secret-key-for-hmac-verification-32b",
            "ADMIN_PASSWORD": "super-secret-admin-password-1234",
            "LOG_DIR": str(log_dir),
            "INVITE_BASE_URL": "https://ec.example.local",
        }
    )

    with app.app_context():
        db = app.extensions["admin_db"]
        User = app.extensions["admin_models"]["User"]
        u1 = User(
            email="pending@example.com",
            full_name="Pending User",
            password_hash="hash1",
            is_verified=False,
            approval_status="pending",
            session_id="sess-1",
        )
        u2 = User(
            email="active@example.com",
            full_name="Active User",
            password_hash="hash2",
            is_verified=True,
            approval_status="active",
            last_login=datetime.now() - timedelta(hours=2),
            last_use=datetime.now() - timedelta(hours=1),
            session_id="sess-2",
        )
        db.session.add_all([u1, u2])
        db.session.commit()

    return app


def _login(client, password="super-secret-admin-password-1234"):
    r = client.get("/admin/login")
    csrf = _extract_csrf(r.get_data(as_text=True))
    res = client.post("/admin/login", data={"password": password, "_csrf_token": csrf})
    assert res.status_code == 302
    return csrf


def test_streamlit_app_removed():
    repo_root = Path(__file__).resolve().parent.parent
    assert not (repo_root / "streamlit_app.py").exists()
    assert not (repo_root / "service_admin" / "streamlit_app.py").exists()


def test_health_and_login_csp_without_tailwind_cdn(admin_app):
    client = admin_app.test_client()
    health = client.get("/admin/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"

    login_page = client.get("/admin/login")
    assert login_page.status_code == 200
    html = login_page.get_data(as_text=True)
    assert "cdn.tailwindcss.com" not in html
    assert "cdn.jsdelivr.net" not in html
    csp = login_page.headers.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp


def test_admin_guard_requires_session_and_valid_hmac_tag(admin_app):
    client = admin_app.test_client()

    dash_unauth = client.get("/admin/dashboard")
    assert dash_unauth.status_code == 302
    assert "/admin/login" in dash_unauth.headers["Location"]

    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_auth_tag"] = "forged-tag"
        sess["_csrf_token"] = "csrf-tok"

    dash_forged = client.get("/admin/dashboard")
    assert dash_forged.status_code == 302

    for path in ("/admin/user/1/approve", "/admin/user/1/reject", "/admin/invites"):
        resp = client.post(path, headers={"X-CSRF-Token": "csrf-tok"})
        assert resp.status_code == 403


def test_csrf_required_on_mutating_routes(admin_app):
    client = admin_app.test_client()
    _login(client)

    for path in (
        "/admin/user/1/approve",
        "/admin/user/1/reject",
        "/admin/user/1/ban",
        "/admin/user/1/unban",
        "/admin/user/1/kick",
        "/admin/user/1/delete",
        "/admin/invites",
    ):
        resp = client.post(path)
        assert resp.status_code == 403


def test_user_approve_reject_kick_ban_unban_delete_and_counts(admin_app):
    client = admin_app.test_client()
    csrf = _login(client)

    dash = client.get("/admin/dashboard")
    assert dash.status_code == 200
    dash_html = dash.get_data(as_text=True)
    assert "cdn.tailwindcss.com" not in dash_html
    assert "Логи сервисов" in dash_html

    r_approve = client.post("/admin/user/1/approve", data={"_csrf_token": csrf})
    assert r_approve.status_code == 302

    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        AuditLog = admin_app.extensions["admin_models"]["AuditLog"]
        u1 = db.session.get(User, 1)
        assert u1.approval_status == "active"
        assert u1.is_verified is True
        assert AuditLog.query.filter_by(action_type="user_approve").first() is not None

    r_reject = client.post("/admin/user/1/reject", data={"_csrf_token": csrf})
    assert r_reject.status_code == 302

    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        AuditLog = admin_app.extensions["admin_models"]["AuditLog"]
        u1 = db.session.get(User, 1)
        assert u1.approval_status == "rejected"
        assert u1.session_id is None
        assert AuditLog.query.filter_by(action_type="user_reject").first() is not None

    client.post("/admin/user/2/kick", data={"_csrf_token": csrf})
    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        assert db.session.get(User, 2).session_id is None

    client.post("/admin/user/2/ban", data={"_csrf_token": csrf})
    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        assert db.session.get(User, 2).is_banned is True

    client.post("/admin/user/2/unban", data={"_csrf_token": csrf})
    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        assert db.session.get(User, 2).is_banned is False

    client.post("/admin/user/1/delete", data={"_csrf_token": csrf})
    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        assert db.session.get(User, 1) is None


def test_invites_creation_stores_sha256_hash_and_returns_url(admin_app):
    client = admin_app.test_client()
    csrf = _login(client)

    bad = client.post(
        "/admin/invites",
        json={"role": "superroot"},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code == 400

    res = client.post(
        "/admin/invites",
        json={"role": "expert", "expires_hours": 24},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 201
    payload = res.get_json()
    assert payload["role"] == "expert"
    assert payload["invite_url"].startswith("https://ec.example.local/register?invite=")
    raw_token = payload["invite_url"].split("invite=")[1]
    expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    with admin_app.app_context():
        InviteToken = admin_app.extensions["admin_models"]["InviteToken"]
        AuditLog = admin_app.extensions["admin_models"]["AuditLog"]
        tok = InviteToken.query.filter_by(token_hash=expected_hash).first()
        assert tok is not None
        assert tok.role == "expert"
        assert tok.used_at is None
        assert AuditLog.query.filter_by(action_type="invite_created").first() is not None


def test_embedded_blueprint_compatibility(tmp_path):
    from service_admin import (
        compute_admin_auth_tag,
        create_admin_blueprint,
        make_activity_log_model,
        make_audit_log_model,
    )

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{tmp_path / 'embed.db'}"
    app.config["SECRET_KEY"] = "embedded-secret-key-at-least-32-bytes"
    app.config["ADMIN_PASSWORD"] = "embedded-admin-password-12345"

    db = SQLAlchemy(app)

    class CustomUser(db.Model):
        __tablename__ = "user"
        id = db.Column(db.Integer, primary_key=True)
        email = db.Column(db.String(120), unique=True, nullable=False)
        last_login = db.Column(db.DateTime, nullable=True)
        last_use = db.Column(db.DateTime, nullable=True)
        is_banned = db.Column(db.Boolean, default=False, nullable=False)
        is_verified = db.Column(db.Boolean, default=False, nullable=False)
        approval_status = db.Column(db.String(32), default="pending", nullable=False)
        session_id = db.Column(db.String(64), nullable=True)

    ActivityLog = make_activity_log_model(db)
    AuditLog = make_audit_log_model(db)

    @app.route("/login")
    def login():
        return "login", 200

    @app.route("/logout", methods=["POST"])
    def logout():
        return "logout", 200

    bp = create_admin_blueprint(
        db,
        CustomUser,
        ActivityLog,
        audit_log_model=AuditLog,
        log_dir=tmp_path,
    )
    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        db.session.add(CustomUser(email="u@test.local"))
        db.session.commit()

    client = app.test_client()
    assert client.get("/admin/dashboard").status_code == 302

    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_auth_tag"] = compute_admin_auth_tag(
            app.config["SECRET_KEY"], app.config["ADMIN_PASSWORD"]
        )
        sess["_csrf_token"] = "embed-csrf"

    dash = client.get("/admin/dashboard")
    assert dash.status_code == 200
    assert "u@test.local" in dash.get_data(as_text=True)

    approve = client.post(
        "/admin/user/1/approve",
        data={"_csrf_token": "embed-csrf"},
        follow_redirects=False,
    )
    assert approve.status_code == 302
    with app.app_context():
        assert db.session.get(CustomUser, 1).approval_status == "active"


def test_user_model_columns_match_ec_web_schema():
    from flask import Flask
    from flask_sqlalchemy import SQLAlchemy
    from service_admin.models import make_user_model

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    db = SQLAlchemy(app)
    User = make_user_model(db)

    col_names = {col.name for col in User.__table__.columns}
    assert "verify_code" not in col_names
    assert "verify_expires" not in col_names
    expected_cols = {
        "id",
        "email",
        "full_name",
        "password_hash",
        "role",
        "approval_status",
        "is_verified",
        "last_login",
        "last_use",
        "is_banned",
        "session_id",
        "created_at",
    }
    assert col_names == expected_cols


def test_admin_trailing_slash_redirects_not_404(admin_app):
    client = admin_app.test_client()

    unauth_resp = client.get("/admin/", follow_redirects=False)
    assert unauth_resp.status_code == 302
    assert "/admin/dashboard" in unauth_resp.headers["Location"]

    _login(client)
    auth_resp = client.get("/admin/", follow_redirects=True)
    assert auth_resp.status_code == 200
    assert "Логи сервисов" in auth_resp.get_data(as_text=True)


def test_user_delete_cleans_article_history_and_analysis_job_fks(admin_app):
    from sqlalchemy import event, text

    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]

        @event.listens_for(db.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        db.session.execute(
            text(
                "CREATE TABLE article_history ("
                "id INTEGER PRIMARY KEY, "
                "user_id INTEGER NOT NULL REFERENCES \"user\"(id), "
                "title VARCHAR(512) NOT NULL)"
            )
        )
        db.session.execute(
            text(
                "CREATE TABLE analysis_job ("
                "id VARCHAR(64) PRIMARY KEY, "
                "user_id INTEGER NOT NULL REFERENCES \"user\"(id), "
                "filename VARCHAR(256) NOT NULL)"
            )
        )
        db.session.execute(
            text("INSERT INTO article_history (id, user_id, title) VALUES (1, 2, 'Paper A')")
        )
        db.session.execute(
            text("INSERT INTO analysis_job (id, user_id, filename) VALUES ('job-2', 2, 'paper.pdf')")
        )
        db.session.commit()

    client = admin_app.test_client()
    csrf = _login(client)

    resp = client.post("/admin/user/2/delete", data={"_csrf_token": csrf})
    assert resp.status_code == 302

    with admin_app.app_context():
        db = admin_app.extensions["admin_db"]
        User = admin_app.extensions["admin_models"]["User"]
        assert db.session.get(User, 2) is None
        ah_count = db.session.execute(
            text("SELECT COUNT(*) FROM article_history WHERE user_id = 2")
        ).scalar()
        aj_count = db.session.execute(
            text("SELECT COUNT(*) FROM analysis_job WHERE user_id = 2")
        ).scalar()
        assert ah_count == 0
        assert aj_count == 0


def test_wsgi_skips_create_all_when_user_table_exists(tmp_path, monkeypatch):
    import sqlite3
    from flask_sqlalchemy import SQLAlchemy
    from wsgi import create_app

    db_path = tmp_path / "alembic_precreated.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        'CREATE TABLE "user" (id INTEGER PRIMARY KEY, email VARCHAR(120) UNIQUE NOT NULL)'
    )
    conn.commit()
    conn.close()

    called = {"count": 0}
    orig_create_all = SQLAlchemy.create_all

    def spy_create_all(self, *args, **kwargs):
        called["count"] += 1
        return orig_create_all(self, *args, **kwargs)

    monkeypatch.setattr(SQLAlchemy, "create_all", spy_create_all)

    create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "SECRET_KEY": "test-secret-key-at-least-32-bytes-long",
            "ADMIN_PASSWORD": "super-secret-admin-password-1234",
            "LOG_DIR": str(tmp_path / "logs"),
        }
    )
    assert called["count"] == 0

