from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime
from functools import wraps
from typing import Any, Callable

from flask import (
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .models import ActivityLog, AuditLog, InviteToken, User, db

_WEAK_ADMIN_PASSWORDS = frozenset({
    "admin",
    "replace-with-a-long-random-secret",
    "changeme",
    "password",
})
ALLOWED_ROLES = frozenset({"user", "expert", "operator", "admin"})
_PENDING_REGISTRATION_MSG = "Заявка на регистрацию принята и ожидает подтверждения администратором."


def admin_password_is_secure(password: str | None) -> bool:
    pw = str(password or "").strip()
    return len(pw) >= 16 and pw.lower() not in _WEAK_ADMIN_PASSWORDS


def compute_admin_auth_tag(secret_key: str | bytes, admin_password: str) -> str:
    key_bytes = secret_key if isinstance(secret_key, bytes) else str(secret_key).encode("utf-8")
    return hmac.new(key_bytes, admin_password.encode("utf-8"), hashlib.sha256).hexdigest()


def ensure_csrf_token(session_obj: Any = None) -> str:
    target = session if session_obj is None else session_obj
    token = target.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        target["_csrf_token"] = token
    return token


def _wants_json_response() -> bool:
    return bool(
        request.is_json
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.path.startswith("/api/")
        or request.path.startswith("/history")
        or request.path.startswith("/download_")
        or request.path in ("/analyze", "/recalculate_keywords", "/upload_logo", "/settings", "/prompts")
    )


def protect_cookie_authenticated_mutations():
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    expected = session.get("_csrf_token")
    supplied = request.headers.get("X-CSRF-Token") or request.headers.get("X-Csrf-Token")
    if not supplied and (
        request.mimetype == "application/x-www-form-urlencoded"
        or (request.mimetype and request.mimetype.startswith("multipart/form-data"))
    ):
        supplied = request.form.get("_csrf_token") or request.form.get("csrf_token")
    if not supplied and request.is_json:
        payload = request.get_json(silent=True)
        if isinstance(payload, dict):
            supplied = payload.get("_csrf_token") or payload.get("csrf_token")
    if (
        not expected
        or not supplied
        or not secrets.compare_digest(str(supplied), str(expected))
    ):
        if _wants_json_response():
            return jsonify({"error": "csrf_token_invalid"}), 403
        abort(403)
    return None


def current_user() -> User | None:
    uid = session.get("user_id")
    if not uid:
        return None
    return db.session.get(User, uid)


def is_admin_authenticated() -> bool:
    admin_pw = str(current_app.config.get("ADMIN_PASSWORD") or "").strip()
    secret_key = current_app.secret_key or current_app.config.get("SECRET_KEY") or ""
    if not admin_password_is_secure(admin_pw) or not secret_key:
        return False
    if not session.get("is_admin"):
        return False
    expected = compute_admin_auth_tag(secret_key, admin_pw)
    supplied = str(session.get("admin_auth_tag") or "")
    return bool(supplied) and hmac.compare_digest(supplied, expected)


def login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def decorated(*args, **kwargs):
        user = current_user()
        if user is None:
            if request.method == "GET" and request.path == "/" and not _wants_json_response():
                return redirect(url_for("auth_login"))
            return jsonify({"error": "authentication_required"}), 401
        if user.is_banned:
            session.clear()
            if request.method == "GET" and request.path == "/" and not _wants_json_response():
                return redirect(url_for("auth_login", error="banned"))
            return jsonify({"error": "account_banned"}), 403
        if user.approval_status != "active" or not user.is_verified:
            if _wants_json_response():
                return jsonify({"error": "account_not_approved", "approval_status": user.approval_status}), 403
            return render_template(
                "auth_login.html",
                error="Ваша учётная запись ожидает подтверждения администратором.",
                info=None,
                prefill_email=user.email,
            ), 403
        if user.session_id and session.get("session_token") != user.session_id:
            session.clear()
            if request.method == "GET" and request.path == "/" and not _wants_json_response():
                return redirect(url_for("auth_login", error="kicked"))
            return jsonify({"error": "session_invalidated"}), 401
        return fn(*args, **kwargs)

    return decorated


def admin_required(fn: Callable) -> Callable:
    @wraps(fn)
    def decorated(*args, **kwargs):
        if not is_admin_authenticated():
            session.pop("is_admin", None)
            session.pop("admin_auth_tag", None)
            return jsonify({"error": "admin_required"}), 403
        return fn(*args, **kwargs)

    return decorated


def register_auth_routes(app: Any, limiter: Any) -> None:
    @app.route("/register", methods=["GET", "POST"], endpoint="auth_register")
    @limiter.limit("10 per minute")
    def auth_register():
        if current_user() is not None and current_user().approval_status == "active":
            return redirect(url_for("index"))

        invite_raw = (request.values.get("invite") or "").strip()
        error = None
        info = None
        prefill = ""
        status_code = 200

        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            full_name = (request.form.get("full_name") or "").strip()[:256]
            pwd = request.form.get("password") or ""
            pwd2 = request.form.get("password2") or ""
            prefill = email

            if not email or "@" not in email or len(email) > 120:
                error = "Введите корректный email."
                status_code = 400
            elif len(pwd) < 8:
                error = "Пароль должен быть не менее 8 символов."
                status_code = 400
            elif pwd != pwd2:
                error = "Пароли не совпадают."
                status_code = 400
            elif invite_raw:
                token_hash = hashlib.sha256(invite_raw.encode("utf-8")).hexdigest()
                now = datetime.now()
                invite = InviteToken.query.filter_by(token_hash=token_hash).first()
                if (
                    invite is None
                    or invite.used_at is not None
                    or invite.expires_at <= now
                ):
                    error = "Недействительная или просроченная ссылка-приглашение."
                    status_code = 400
                elif User.query.filter_by(email=email).first() is not None:
                    error = "Невозможно активировать приглашение для указанного email."
                    status_code = 400
                else:
                    role = invite.role if invite.role in ALLOWED_ROLES else "user"
                    tok = str(uuid.uuid4())
                    user = User(
                        email=email,
                        full_name=full_name,
                        password_hash=generate_password_hash(pwd),
                        role=role,
                        approval_status="active",
                        is_verified=True,
                        is_banned=False,
                        session_id=tok,
                        last_login=now,
                        created_at=now,
                    )
                    invite.used_at = now
                    db.session.add(user)
                    db.session.flush()
                    db.session.add(ActivityLog(user_id=user.id, action_type="register", timestamp=now))
                    db.session.add(
                        AuditLog(
                            actor=email,
                            action_type="invite_used",
                            target=role,
                            details=f"token_prefix={token_hash[:12]}",
                            created_at=now,
                        )
                    )
                    db.session.commit()
                    session["user_id"] = user.id
                    session["session_token"] = tok
                    return redirect(url_for("index"))
            else:
                existing = User.query.filter_by(email=email).first()
                if existing is None:
                    now = datetime.now()
                    user = User(
                        email=email,
                        full_name=full_name,
                        password_hash=generate_password_hash(pwd),
                        role="user",
                        approval_status="pending",
                        is_verified=False,
                        is_banned=False,
                        session_id=None,
                        created_at=now,
                    )
                    db.session.add(user)
                    db.session.flush()
                    db.session.add(ActivityLog(user_id=user.id, action_type="register_pending", timestamp=now))
                    db.session.commit()
                info = _PENDING_REGISTRATION_MSG
                prefill = ""

        return (
            render_template(
                "auth_register.html",
                error=error,
                info=info,
                prefill_email=prefill,
                invite_token=invite_raw,
            ),
            status_code,
        )

    @app.route("/login", methods=["GET", "POST"], endpoint="auth_login")
    @limiter.limit("10 per minute")
    def auth_login():
        u = current_user()
        if u is not None and u.approval_status == "active" and u.is_verified and not u.is_banned:
            return redirect(url_for("index"))

        error = request.args.get("error")
        info = request.args.get("info")
        prefill = ""
        status_code = 200

        msg_map = {
            "banned": "Ваш аккаунт заблокирован администратором.",
            "kicked": "Ваша сессия была завершена администратором.",
        }
        if error in msg_map:
            error = msg_map[error]

        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            pwd = request.form.get("password") or ""
            prefill = email
            user = User.query.filter_by(email=email).first()
            if not user or not check_password_hash(user.password_hash, pwd):
                error = "Неверный email или пароль."
                status_code = 401
            elif user.is_banned:
                error = "Ваш аккаунт заблокирован администратором."
                status_code = 403
            elif user.approval_status == "rejected":
                error = "Заявка на регистрацию отклонена администратором."
                status_code = 403
            elif user.approval_status != "active" or not user.is_verified:
                error = "Ваша учётная запись ожидает подтверждения администратором."
                status_code = 403
            else:
                tok = str(uuid.uuid4())
                now = datetime.now()
                user.session_id = tok
                user.last_login = now
                db.session.add(ActivityLog(user_id=user.id, action_type="login", timestamp=now))
                db.session.commit()
                session["user_id"] = user.id
                session["session_token"] = tok
                return redirect(url_for("index"))

        return (
            render_template("auth_login.html", error=error, info=info, prefill_email=prefill),
            status_code,
        )

    @app.route("/logout", methods=["POST"], endpoint="auth_logout")
    def auth_logout():
        user = current_user()
        if user:
            user.session_id = None
            db.session.commit()
        session.clear()
        return redirect(url_for("auth_login"))

    @app.route("/admin/login", methods=["GET", "POST"], endpoint="admin_login")
    @limiter.limit("5 per minute")
    def admin_login():
        error = None
        status_code = 200
        if request.method == "POST":
            admin_pw = str(current_app.config.get("ADMIN_PASSWORD") or "").strip()
            supplied = request.form.get("password") or ""
            if not admin_password_is_secure(admin_pw):
                error = "Задайте ADMIN_PASSWORD длиной не менее 16 символов в окружении."
                status_code = 503
            elif secrets.compare_digest(supplied, admin_pw):
                session["is_admin"] = True
                session["admin_auth_tag"] = compute_admin_auth_tag(current_app.secret_key, admin_pw)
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
                return redirect(url_for("index"))
            else:
                error = "Неверный пароль администратора."
                status_code = 401
        return render_template("admin_login.html", error=error), status_code

    @app.route("/admin/logout", methods=["POST"], endpoint="admin_logout")
    def admin_logout():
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

