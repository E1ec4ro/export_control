from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Optional, Type

from sqlalchemy import inspect, text

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)

from .log_reader import LogReader
from .logic import build_dashboard_context, parse_dashboard_redirect_args
from .models import make_audit_log_model, make_invite_token_model

ALLOWED_INVITE_ROLES = frozenset({"user", "expert", "operator", "admin"})
_WEAK_ADMIN_PASSWORDS = frozenset({"admin", "replace-with-a-long-random-secret", "changeme", "password"})


def admin_password_is_secure(password: str) -> bool:
    pw = (password or "").strip()
    return len(pw) >= 16 and pw.lower() not in _WEAK_ADMIN_PASSWORDS


def compute_admin_auth_tag(secret_key: str | bytes, admin_password: str) -> str:
    key_bytes = secret_key if isinstance(secret_key, bytes) else str(secret_key).encode("utf-8")
    return hmac.new(key_bytes, admin_password.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_admin_session(
    session_obj: Any,
    *,
    secret_key: str | bytes,
    admin_password: str,
    session_admin_key: str = "is_admin",
) -> bool:
    if not admin_password_is_secure(admin_password):
        return False
    if not session_obj.get(session_admin_key):
        return False
    if not secret_key:
        return False
    expected = compute_admin_auth_tag(secret_key, admin_password)
    supplied = str(session_obj.get("admin_auth_tag") or "")
    return bool(supplied) and hmac.compare_digest(supplied, expected)


def ensure_csrf_token(session_obj: Any) -> str:
    token = session_obj.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session_obj["_csrf_token"] = token
    return token


def _resolve_asset_dir(folder_name: str) -> str:
    pkg_dir = Path(__file__).resolve().parent
    candidate = pkg_dir / folder_name
    if candidate.is_dir():
        return str(candidate)
    return str(pkg_dir.parent / folder_name)


def _find_or_make_model(db: Any, tablename: str, factory: Callable[[Any], Type[Any]]) -> Type[Any]:
    registry = getattr(db.Model, "registry", None)
    if registry is not None:
        for mapper in getattr(registry, "mappers", ()):
            cls = mapper.class_
            if getattr(cls, "__tablename__", None) == tablename:
                return cls
    return factory(db)


def create_admin_blueprint(
    db: Any,
    user_model: Type[Any],
    activity_log_model: Type[Any],
    *,
    audit_log_model: Optional[Type[Any]] = None,
    invite_token_model: Optional[Type[Any]] = None,
    log_reader: Optional[LogReader] = None,
    log_dir: Optional[str | Path] = None,
    blueprint_name: str = "service_admin",
    url_prefix: str = "/admin",
    session_admin_key: str = "is_admin",
    login_endpoint: str = "login",
    service_home_url: str = "/",
    logout_endpoint: Optional[str] = "logout",
    admin_page_title: str = "Админ-панель",
    order_users_by: Any = None,
    admin_password: Optional[str] = None,
    secret_key: Optional[str | bytes] = None,
    invite_base_url: Optional[str] = None,
    diagnostics_provider: Optional[Callable[[], dict[str, Any]]] = None,
) -> Blueprint:
    if order_users_by is None:
        order_users_by = user_model.id

    audit_model = audit_log_model or _find_or_make_model(db, "audit_log", make_audit_log_model)
    invite_model = invite_token_model or _find_or_make_model(db, "invite_token", make_invite_token_model)

    bp = Blueprint(
        blueprint_name,
        __name__,
        template_folder=_resolve_asset_dir("templates"),
        static_folder=_resolve_asset_dir("static"),
        static_url_path="/static",
        url_prefix=url_prefix,
    )

    def _get_admin_password() -> str:
        if admin_password is not None:
            return admin_password.strip()
        cfg_val = current_app.config.get("ADMIN_PASSWORD")
        if cfg_val is not None:
            return str(cfg_val).strip()
        return os.getenv("ADMIN_PASSWORD", "").strip()

    def _get_secret_key() -> str | bytes:
        if secret_key is not None:
            return secret_key
        return current_app.secret_key or current_app.config.get("SECRET_KEY") or os.getenv("SECRET_KEY", "")

    def _get_log_reader() -> LogReader:
        if log_reader is not None:
            return log_reader
        configured_dir = log_dir or current_app.config.get("LOG_DIR") or os.getenv("LOG_DIR", "/var/log/ec")
        return LogReader(Path(configured_dir))

    def _wants_json() -> bool:
        return bool(
            request.is_json
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        )

    def _record_audit(action_type: str, target: str = "", details: str = "", actor: str = "admin") -> None:
        entry = audit_model(
            actor=actor,
            action_type=action_type,
            target=target,
            details=details,
            created_at=datetime.now(),
        )
        db.session.add(entry)

    @bp.before_request
    def _enforce_csrf_on_mutations():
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
            if _wants_json():
                return jsonify({"error": "csrf_token_invalid"}), 403
            abort(403)
        return None

    def admin_required(view: Callable) -> Callable:
        @wraps(view)
        def wrapped(*args, **kwargs):
            ok = verify_admin_session(
                session,
                secret_key=_get_secret_key(),
                admin_password=_get_admin_password(),
                session_admin_key=session_admin_key,
            )
            if not ok:
                session.pop(session_admin_key, None)
                session.pop("admin_auth_tag", None)
                if (
                    request.method == "GET"
                    and request.endpoint == f"{blueprint_name}.dashboard"
                    and not _wants_json()
                ):
                    try:
                        return redirect(url_for(login_endpoint))
                    except Exception:
                        return jsonify({"error": "admin_required"}), 403
                return jsonify({"error": "admin_required"}), 403
            return view(*args, **kwargs)

        return wrapped

    @bp.context_processor
    def inject_nav_urls():
        try:
            logout_url = url_for(logout_endpoint) if logout_endpoint else "/admin/logout"
        except Exception:
            logout_url = "/admin/logout"
        return {
            "service_home_url": service_home_url,
            "logout_url": logout_url,
            "admin_page_title": admin_page_title,
            "csrf_token": lambda: ensure_csrf_token(session),
        }

    @bp.route("/dashboard")
    @admin_required
    def dashboard():
        now = datetime.now()
        users = user_model.query.order_by(order_users_by).all()
        ctx = build_dashboard_context(
            users=users,
            activity_log_model=activity_log_model,
            now=now,
            request=request,
            audit_log_model=audit_model,
            invite_token_model=invite_model,
        )
        return render_template("service_admin_dashboard.html", **ctx)

    def _redirect_after_action(user_id: int, action: str):
        if _wants_json():
            return jsonify({"ok": True, "user_id": user_id, "action": action})
        args = parse_dashboard_redirect_args(request)
        return redirect(url_for(".dashboard", **args))

    @bp.route("/user/<int:user_id>/kick", methods=["POST"])
    @admin_required
    def user_kick(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        user.session_id = None
        _record_audit("user_kick", target=str(getattr(user, "email", user_id)))
        db.session.commit()
        return _redirect_after_action(user_id, "kick")

    @bp.route("/user/<int:user_id>/ban", methods=["POST"])
    @admin_required
    def user_ban(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        user.is_banned = True
        if hasattr(user, "session_id"):
            user.session_id = None
        _record_audit("user_ban", target=str(getattr(user, "email", user_id)))
        db.session.commit()
        return _redirect_after_action(user_id, "ban")

    @bp.route("/user/<int:user_id>/unban", methods=["POST"])
    @admin_required
    def user_unban(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        user.is_banned = False
        _record_audit("user_unban", target=str(getattr(user, "email", user_id)))
        db.session.commit()
        return _redirect_after_action(user_id, "unban")

    @bp.route("/user/<int:user_id>/approve", methods=["POST"])
    @admin_required
    def user_approve(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        if hasattr(user, "approval_status"):
            user.approval_status = "active"
        if hasattr(user, "is_verified"):
            user.is_verified = True
        _record_audit("user_approve", target=str(getattr(user, "email", user_id)))
        db.session.commit()
        return _redirect_after_action(user_id, "approve")

    @bp.route("/user/<int:user_id>/reject", methods=["POST"])
    @admin_required
    def user_reject(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        if hasattr(user, "approval_status"):
            user.approval_status = "rejected"
        if hasattr(user, "session_id"):
            user.session_id = None
        _record_audit("user_reject", target=str(getattr(user, "email", user_id)))
        db.session.commit()
        return _redirect_after_action(user_id, "reject")

    @bp.route("/user/<int:user_id>/delete", methods=["POST"])
    @admin_required
    def user_delete(user_id):
        user = db.session.get(user_model, user_id)
        if user is None:
            abort(404)
        email = str(getattr(user, "email", user_id))
        inspector = inspect(db.engine)
        for child_table in ("article_history", "analysis_job"):
            if inspector.has_table(child_table):
                db.session.execute(
                    text(f"DELETE FROM {child_table} WHERE user_id = :uid"),
                    {"uid": user.id},
                )
        activity_log_model.query.filter_by(user_id=user.id).delete()
        db.session.delete(user)
        _record_audit("user_delete", target=email)
        db.session.commit()
        return _redirect_after_action(user_id, "delete")

    @bp.route("/invites", methods=["POST"])
    @admin_required
    def create_invite():
        if request.is_json:
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                payload = {}
        else:
            payload = request.form.to_dict()
        role = str(payload.get("role") or "user").strip().lower()
        if role not in ALLOWED_INVITE_ROLES:
            return jsonify({"error": "invalid_role"}), 400

        raw_hours = payload.get("expires_hours", 72)
        try:
            expires_hours = int(raw_hours)
        except (TypeError, ValueError):
            return jsonify({"error": "invalid_expires_hours"}), 400
        expires_hours = max(1, min(expires_hours, 720))

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        now = datetime.now()
        expires_at = now + timedelta(hours=expires_hours)

        invite = invite_model(
            token_hash=token_hash,
            role=role,
            created_by="admin",
            expires_at=expires_at,
            created_at=now,
        )
        db.session.add(invite)
        _record_audit(
            "invite_created",
            target=role,
            details=f"expires_at={expires_at.isoformat()}",
        )
        db.session.commit()

        base = (
            invite_base_url
            or current_app.config.get("INVITE_BASE_URL")
            or request.url_root
        ).rstrip("/")
        invite_url = f"{base}/register?invite={raw_token}"

        return (
            jsonify(
                {
                    "ok": True,
                    "invite_url": invite_url,
                    "role": role,
                    "expires_at": expires_at.isoformat(),
                    "token_prefix": token_hash[:12],
                }
            ),
            201,
        )

    @bp.route("/logs/stream", methods=["GET"])
    @admin_required
    def logs_stream():
        service = request.args.get("service", "all")
        level = request.args.get("level", "")
        job_id = request.args.get("job_id", "")
        request_id = request.args.get("request_id", "")
        q = request.args.get("q", "")
        limit = request.args.get("limit", 200, type=int) or 200

        reader = _get_log_reader()
        try:
            reader.validate_service(service)
        except ValueError:
            return jsonify({"error": "invalid_service"}), 400

        follow = request.args.get("follow")
        once = request.args.get("once") == "1"
        max_iter = 1 if (once or (current_app.testing and follow != "1")) else None

        sse_gen = reader.stream_sse(
            {
                "service": service,
                "level": level,
                "job_id": job_id,
                "request_id": request_id,
                "q": q,
            },
            limit=limit,
            max_iterations=max_iter,
        )
        return Response(
            stream_with_context(sse_gen),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @bp.route("/logs/download", methods=["GET"])
    @admin_required
    def logs_download():
        service = request.args.get("service", "all")
        reader = _get_log_reader()
        try:
            reader.validate_service(service)
        except ValueError:
            return jsonify({"error": "invalid_service"}), 400

        extra_diag: dict[str, Any] = {}
        if diagnostics_provider is not None:
            extra_diag = diagnostics_provider()
        else:
            extra_diag = {"service_title": admin_page_title}

        zip_bytes, filename = reader.build_sanitized_zip(
            service=service,
            extra_diagnostics=extra_diag,
        )
        _record_audit(
            "logs_downloaded",
            target=service,
            details=f"filename={filename}",
        )
        db.session.commit()

        return send_file(
            io.BytesIO(zip_bytes),
            mimetype="application/zip",
            as_attachment=True,
            download_name=filename,
        )

    return bp
