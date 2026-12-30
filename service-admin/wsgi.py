from __future__ import annotations

import json
import logging
import os
import secrets
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.middleware.proxy_fix import ProxyFix

from service_admin import (
    admin_password_is_secure,
    compute_admin_auth_tag,
    create_admin_blueprint,
    ensure_csrf_token,
    make_activity_log_model,
    make_audit_log_model,
    make_invite_token_model,
    make_user_model,
    redact_text,
)

BASE_DIR = Path(__file__).resolve().parent


class _RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


class _JsonLinesFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        payload: dict[str, Any] = {
            "ts": ts,
            "level": record.levelname,
            "service": "admin",
            "logger": record.name,
            "request_id": getattr(record, "request_id", None),
            "job_id": getattr(record, "job_id", None),
            "message": redact_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def _configure_logging(log_dir: str | Path, level: int | str = logging.INFO) -> None:
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_ec_admin_logging", False):
            root.removeHandler(existing)
            try:
                existing.close()
            except OSError:
                pass

    formatter = _JsonLinesFormatter()
    redaction_filter = _RedactionFilter()

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    stdout_handler.addFilter(redaction_filter)
    setattr(stdout_handler, "_ec_admin_logging", True)

    handlers: list[logging.Handler] = [stdout_handler]

    base_dir = Path(log_dir)
    target_dir = base_dir if base_dir.name == "admin" else base_dir / "admin"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            target_dir / "admin.jsonl",
            maxBytes=20 * 1024 * 1024,
            backupCount=10,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redaction_filter)
        setattr(file_handler, "_ec_admin_logging", True)
        handlers.append(file_handler)
    except OSError:
        pass

    root.setLevel(level)
    for handler in handlers:
        root.addHandler(handler)


def _normalize_database_url(raw_url: str, instance_path: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return f"sqlite:///{Path(instance_path) / 'admin.db'}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg2://" + url[len("postgresql+psycopg://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _validate_csrf_for_app() -> None:
    expected = session.get("_csrf_token")
    supplied = request.headers.get("X-CSRF-Token") or request.headers.get("X-Csrf-Token")
    if not supplied:
        supplied = request.form.get("_csrf_token") or request.form.get("csrf_token")
    if (
        not expected
        or not supplied
        or not secrets.compare_digest(str(supplied), str(expected))
    ):
        abort(403)


def create_app(test_config: Optional[dict[str, Any]] = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
        static_url_path="/admin/static",
    )
    os.makedirs(app.instance_path, exist_ok=True)

    cfg = test_config or {}
    secret_key = str(cfg.get("SECRET_KEY") or os.getenv("SECRET_KEY") or "")
    if not secret_key:
        secret_key = secrets.token_urlsafe(32)

    db_uri = _normalize_database_url(
        str(cfg.get("SQLALCHEMY_DATABASE_URI") or os.getenv("DATABASE_URL") or ""),
        app.instance_path,
    )

    app.config.update(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        ADMIN_PASSWORD=str(cfg.get("ADMIN_PASSWORD") or os.getenv("ADMIN_PASSWORD") or "").strip(),
        LOG_DIR=str(cfg.get("LOG_DIR") or os.getenv("LOG_DIR") or "/var/log/ec"),
        INVITE_BASE_URL=str(cfg.get("INVITE_BASE_URL") or os.getenv("INVITE_BASE_URL") or ""),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0") == "1",
    )
    if test_config:
        app.config.update(test_config)

    _configure_logging(app.config["LOG_DIR"])

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    db = SQLAlchemy(app)
    User = make_user_model(db)
    ActivityLog = make_activity_log_model(db)
    AuditLog = make_audit_log_model(db)
    InviteToken = make_invite_token_model(db)

    with app.app_context():
        if not inspect(db.engine).has_table("user"):
            db.create_all()

    app.extensions["admin_db"] = db
    app.extensions["admin_models"] = {
        "User": User,
        "ActivityLog": ActivityLog,
        "AuditLog": AuditLog,
        "InviteToken": InviteToken,
    }

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": lambda: ensure_csrf_token(session),
            "admin_page_title": "Экспортный контроль — Админ-панель",
        }

    def _diagnostics_provider() -> dict[str, Any]:
        return {
            "service": "ec-admin",
            "database_driver": db.engine.dialect.name,
            "user_count": User.query.count(),
            "pending_count": User.query.filter_by(approval_status="pending").count(),
        }

    admin_bp = create_admin_blueprint(
        db,
        User,
        ActivityLog,
        audit_log_model=AuditLog,
        invite_token_model=InviteToken,
        log_dir=app.config["LOG_DIR"],
        admin_page_title="Экспортный контроль — Админ-панель",
        login_endpoint="admin_login",
        logout_endpoint="admin_logout",
        service_home_url="/",
        order_users_by=User.id,
        diagnostics_provider=_diagnostics_provider,
    )
    app.register_blueprint(admin_bp)

    @app.route("/admin/health", methods=["GET"])
    @app.route("/health", methods=["GET"])
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify({"status": "ok", "service": "ec-admin", "db": "ok"}), 200
        except Exception:
            return jsonify({"status": "error", "service": "ec-admin", "db": "unavailable"}), 503

    @app.route("/admin/login", methods=["GET", "POST"], endpoint="admin_login")
    def admin_login():
        error = None
        status_code = 200
        if request.method == "POST":
            _validate_csrf_for_app()
            admin_pw = str(app.config.get("ADMIN_PASSWORD") or "").strip()
            supplied_pw = request.form.get("password", "")
            if not admin_password_is_secure(admin_pw):
                error = "Задайте ADMIN_PASSWORD длиной не менее 16 символов в окружении."
                status_code = 503
            elif secrets.compare_digest(supplied_pw, admin_pw):
                session["is_admin"] = True
                session["admin_auth_tag"] = compute_admin_auth_tag(app.secret_key, admin_pw)
                db.session.add(
                    AuditLog(
                        actor="admin",
                        action_type="admin_login",
                        target="session",
                        details="",
                        created_at=datetime.now(),
                    )
                )
                db.session.commit()
                return redirect(url_for("service_admin.dashboard"))
            else:
                error = "Неверный пароль администратора."
                status_code = 401
        return render_template("admin_login.html", error=error), status_code

    @app.route("/admin/logout", methods=["POST"], endpoint="admin_logout")
    def admin_logout():
        _validate_csrf_for_app()
        session.pop("is_admin", None)
        session.pop("admin_auth_tag", None)
        db.session.add(
            AuditLog(
                actor="admin",
                action_type="admin_logout",
                target="session",
                details="",
                created_at=datetime.now(),
            )
        )
        db.session.commit()
        return redirect(url_for("admin_login"))

    @app.route("/", methods=["GET"])
    @app.route("/admin", methods=["GET"])
    @app.route("/admin/", methods=["GET"])
    def root_redirect():
        return redirect(url_for("service_admin.dashboard"))

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if (
            "Cache-Control" not in response.headers
            and response.mimetype != "text/event-stream"
            and not request.path.startswith("/admin/static/")
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")))
