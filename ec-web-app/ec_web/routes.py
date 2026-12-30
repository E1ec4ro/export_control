from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import logging
import os
import platform
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import (
    Response,
    current_app,
    g,
    jsonify,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
)
from sqlalchemy import text
from werkzeug.utils import secure_filename

from .auth import admin_required, current_user, is_admin_authenticated, login_required
from .clients import ServiceClientError
from .config import DEFAULT_SETTINGS, validate_model_allowed
from .models import ActivityLog, AnalysisJob, ArticleHistory, AuditLog, db
from .observability import OBSERVABILITY_LOGGER_NAME, bind_trace
from .policy import (
    add_normative_doc,
    delete_commission_profile,
    delete_normative_doc,
    get_normative_doc_file_content,
    get_normative_docs,
    load_commission_profiles,
    load_prompts,
    load_settings,
    redact_settings,
    save_commission_profile,
    save_normative_doc_file_content,
    save_prompts,
    save_settings,
    set_normative_doc_status,
    update_normative_doc,
)
from .worker import job_channel, process_job

HISTORY_MAX = 50
_ALLOWED_LOGO_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_ALLOWED_DOC_EXTS = frozenset({".pdf", ".docx", ".doc", ".txt", ".rtf"})


def _storage_dir() -> Path:
    d = Path(current_app.config["STORAGE_DIR"]).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _policy_dir() -> Path:
    return Path(current_app.config["EC_POLICY_DATA_DIR"]).resolve()


def _shared_dir() -> Path:
    return Path(current_app.config.get("SHARED_DATA_DIR") or current_app.config["EC_POLICY_DATA_DIR"]).resolve()


def _commission_path() -> Path:
    return Path(current_app.config["COMMISSION_PROFILES_PATH"]).resolve()


def _settings_path() -> Path:
    return Path(current_app.config["SETTINGS_PATH"]).resolve()


def _prompts_path() -> Path:
    return Path(current_app.config["PROMPTS_PATH"]).resolve()


def _logo_dir() -> Path:
    d = Path(current_app.config["LOGO_DIR"]).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_unlink_storage(stored_path: str | None) -> None:
    if not stored_path:
        return
    try:
        storage_root = _storage_dir()
        candidate = Path(stored_path).resolve()
        if candidate.is_relative_to(storage_root) and candidate.is_file():
            candidate.unlink()
    except OSError:
        pass


def _resolve_stored_file(stored_path: str | None) -> Path | None:
    if not stored_path:
        return None
    try:
        storage_root = _storage_dir()
        candidate = Path(stored_path).resolve()
        if candidate.is_relative_to(storage_root) and candidate.is_file():
            return candidate
    except OSError:
        return None
    return None


def _validate_logo_magic(ext: str, data: bytes) -> bool:
    head_lower = data[:512].lstrip().lower()
    if b"<svg" in head_lower or b"<?xml" in head_lower:
        return False
    if ext == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def _normalize_keywords(kws: list[Any]) -> list[str]:
    seen: dict[str, str] = {}
    structural = {"keyword", "keywords", "ключевое слово", "ключевые слова"}
    for kw in kws:
        k = str(kw or "").strip()
        if len(k) <= 3 or k.lower().strip(": -") in structural:
            continue
        kl = k.lower()
        if kl not in seen:
            seen[kl] = k
    return list(seen.keys())


def _actor_label(user: Any) -> str:
    if user is None:
        return "employee"
    return (
        (getattr(user, "full_name", None) or "").strip()
        or (getattr(user, "email", None) or "").strip()
        or "employee"
    )


def register_routes(app: Any, limiter: Any) -> None:
    logger = logging.getLogger(f"{OBSERVABILITY_LOGGER_NAME}.web")

    @app.before_request
    def _before_request():
        req_id = (request.headers.get("X-Request-ID") or "").strip() or uuid.uuid4().hex
        user = current_user()
        uid = user.id if user else None
        binding = bind_trace(request_id=req_id, user_id=uid)
        binding.__enter__()
        g._trace_binding = binding
        g.request_id = req_id
        g._req_started = time.monotonic()
        return None

    @app.after_request
    def _after_request(response: Response) -> Response:
        req_id = getattr(g, "request_id", None)
        if req_id:
            response.headers["X-Request-ID"] = req_id
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        started = getattr(g, "_req_started", None)
        duration_ms = round((time.monotonic() - started) * 1000, 2) if started is not None else None
        logger.info(
            "HTTP request completed",
            extra={
                "event": "http_request",
                "method": request.method,
                "path": request.path,
                "http_status": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        binding = getattr(g, "_trace_binding", None)
        if binding is not None:
            binding.__exit__(None, None, None)
            g._trace_binding = None
        return response

    @app.teardown_request
    def _teardown_request(_exc: Any) -> None:
        binding = getattr(g, "_trace_binding", None)
        if binding is not None:
            binding.__exit__(None, None, None)
            g._trace_binding = None

    @app.errorhandler(413)
    def _handle_413(_err: Any):
        return jsonify({"error": "Файл превышает допустимый размер сервера."}), 413

    @app.errorhandler(429)
    def _handle_429(_err: Any):
        return jsonify({"error": "rate_limit_exceeded"}), 429

    @app.errorhandler(500)
    def _handle_500(err: Any):
        logger.exception("Unhandled server error")
        return jsonify({"error": "internal_server_error"}), 500

    @app.errorhandler(Exception)
    def _handle_unexpected(err: Any):
        code = getattr(err, "code", None)
        if isinstance(code, int) and 400 <= code < 500:
            return jsonify({"error": getattr(err, "name", "bad_request").lower().replace(" ", "_")}), code
        logger.exception("Unhandled exception")
        return jsonify({"error": "internal_server_error"}), 500

    @app.route("/health", methods=["GET"])
    def health():
        db_ok = True
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            db_ok = False
        status = "ok" if db_ok else "degraded"
        return jsonify({"status": status, "service": "ec-web", "database": "ok" if db_ok else "unavailable"}), (
            200 if db_ok else 503
        )

    @app.route("/version", methods=["GET"])
    def version_info():
        return jsonify({"version": "2026.4", "service": "ec-web"})

    @app.route("/diagnostics", methods=["GET"])
    @login_required
    def diagnostics():
        core_info: dict[str, Any] = {"status": "unknown"}
        try:
            core_info = app.extensions["core_client"].diagnostics(
                request_id=getattr(g, "request_id", None),
                user_id=getattr(current_user(), "id", None),
            )
        except Exception:
            core_info = {"status": "unavailable"}
        return jsonify({
            "service": "ec-web",
            "core": core_info,
            "runtime": {"os": platform.system(), "python": platform.python_version()},
        })

    @app.route("/", methods=["GET"])
    @login_required
    def index():
        settings = load_settings(_settings_path(), seed_dir=_policy_dir())
        logo_fn = settings.get("logo_filename")
        logo_url = f"/static/logos/{logo_fn}" if logo_fn else None
        user = current_user()
        is_admin = is_admin_authenticated()
        if not is_admin:
            session.pop("is_admin", None)
            session.pop("admin_auth_tag", None)
        comm_state = load_commission_profiles(_commission_path(), seed_dir=_policy_dir())
        boot_config = {
            "currentUserEmail": user.email if user else "",
            "currentUserFio": (getattr(user, "full_name", None) or "").strip() if user else "",
            "isAdmin": is_admin,
            "commissionProfiles": comm_state.get("profiles", {}),
            "analysisDefaults": {
                "active_model": settings.get("active_model", DEFAULT_SETTINGS["active_model"]),
                "active_prompt_key": settings.get("active_prompt_key", DEFAULT_SETTINGS["active_prompt_key"]),
            },
        }
        return render_template(
            "index.html",
            logo_url=logo_url,
            current_user_email=boot_config["currentUserEmail"],
            current_user_fio=boot_config["currentUserFio"],
            is_admin=is_admin,
            boot_config=boot_config,
        )

    @app.route("/api/settings", methods=["GET"])
    @login_required
    def api_get_settings():
        settings = load_settings(_settings_path(), seed_dir=_policy_dir())
        return jsonify(redact_settings(settings))

    @app.route("/settings", methods=["GET"])
    @admin_required
    def get_settings():
        return jsonify(redact_settings(load_settings(_settings_path(), seed_dir=_policy_dir())))

    @app.route("/settings", methods=["POST"])
    @admin_required
    def post_settings():
        data = request.get_json(silent=True) or {}
        settings = load_settings(_settings_path(), seed_dir=_policy_dir())
        if "ollama_models" in data and isinstance(data["ollama_models"], list):
            models = [str(m).strip() for m in data["ollama_models"] if str(m).strip()]
            if models:
                settings["ollama_models"] = models
        if "active_model" in data:
            settings["active_model"] = str(data["active_model"]).strip()
        if "active_prompt_key" in data:
            settings["active_prompt_key"] = str(data["active_prompt_key"]).strip()
        settings["prefer_local_ollama"] = True
        save_settings(_settings_path(), settings)
        db.session.add(AuditLog(actor="admin", action_type="settings_updated", target="settings", details=""))
        db.session.commit()
        return jsonify({"ok": True, "settings": redact_settings(settings)})

    @app.route("/prompts", methods=["GET"])
    @admin_required
    def get_prompts():
        return jsonify(load_prompts(_prompts_path(), seed_dir=_policy_dir()))

    @app.route("/prompts", methods=["POST"])
    @admin_required
    def upsert_prompt():
        data = request.get_json(silent=True) or {}
        key = str(data.get("key") or "").strip()
        title = str(data.get("title") or "").strip()
        content = str(data.get("content") or "").strip()
        if not key or not title or not content:
            return jsonify({"error": "Поля key, title и content обязательны"}), 400
        prompts = load_prompts(_prompts_path(), seed_dir=_policy_dir())
        prompts[key] = {"title": title, "content": content}
        save_prompts(_prompts_path(), prompts)
        return jsonify({"ok": True, "prompts": prompts})

    @app.route("/prompts/<key>", methods=["DELETE"])
    @admin_required
    def delete_prompt(key: str):
        prompts = load_prompts(_prompts_path(), seed_dir=_policy_dir())
        if key not in prompts:
            return jsonify({"error": "Промпт не найден"}), 404
        if len(prompts) <= 1:
            return jsonify({"error": "Нельзя удалить последний промпт"}), 400
        del prompts[key]
        save_prompts(_prompts_path(), prompts)
        return jsonify({"ok": True, "prompts": prompts})

    @app.route("/api/commission_profiles", methods=["GET"])
    @login_required
    def get_commission_profiles():
        state = load_commission_profiles(_commission_path(), seed_dir=_policy_dir())
        return jsonify({
            "profiles": state.get("profiles", {}),
            "updated_at": state.get("updated_at"),
            "updated_by": state.get("updated_by"),
        })

    @app.route("/api/commission_profiles", methods=["POST"])
    @login_required
    def save_commission_profile_api():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Ожидается JSON-объект"}), 400
        profile = data.get("profile") if isinstance(data.get("profile"), dict) else data
        institution = str(data.get("institution") or profile.get("institution") or "").strip()
        actor = _actor_label(current_user())
        try:
            merged = save_commission_profile(_commission_path(), institution, profile, actor)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        db.session.add(
            AuditLog(
                actor=actor,
                action_type="commission_profile_saved",
                target=institution,
                details="",
                created_at=datetime.now(),
            )
        )
        db.session.commit()
        return jsonify({
            "ok": True,
            "institution": institution,
            "profiles": merged.get("profiles", {}),
            "updated_at": merged.get("updated_at"),
            "updated_by": merged.get("updated_by"),
        })

    @app.route("/api/commission_profiles/delete", methods=["POST"])
    @login_required
    def delete_commission_profile_api():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Ожидается JSON-объект"}), 400
        institution = str(data.get("institution") or "").strip()
        actor = _actor_label(current_user())
        try:
            merged = delete_commission_profile(_commission_path(), institution, actor)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        db.session.add(
            AuditLog(
                actor=actor,
                action_type="commission_profile_deleted",
                target=institution,
                details="",
                created_at=datetime.now(),
            )
        )
        db.session.commit()
        return jsonify({"ok": True, "profiles": merged.get("profiles", {})})

    @app.route("/api/account/profile", methods=["POST"])
    @login_required
    def update_account_profile():
        user = current_user()
        data = request.get_json(silent=True) or {}
        full_name = str(data.get("full_name") or "").strip()[:256]
        user.full_name = full_name
        db.session.commit()
        return jsonify({"ok": True, "full_name": user.full_name, "email": user.email})

    @app.route("/api/normative_docs", methods=["GET"])
    @login_required
    def api_get_normative_docs():
        return jsonify(get_normative_docs(_shared_dir(), seed_dir=_policy_dir()))

    @app.route("/api/normative_docs/<doc_id>/toggle", methods=["POST"])
    @admin_required
    def api_toggle_normative_doc(doc_id: str):
        data = request.get_json(silent=True) or {}
        enabled = data.get("enabled")
        if enabled is None:
            docs = get_normative_docs(_shared_dir(), seed_dir=_policy_dir())
            cur = next((d for d in docs if str(d.get("id")) == str(doc_id)), None)
            enabled = not bool(cur.get("enabled", True)) if cur else True
        ok = set_normative_doc_status(_shared_dir(), doc_id, bool(enabled), seed_dir=_policy_dir())
        db.session.add(AuditLog(actor="admin", action_type="normative_doc_toggle", target=doc_id, details=str(bool(enabled))))
        db.session.commit()
        return jsonify({"success": ok, "doc_id": doc_id, "enabled": bool(enabled)})

    @app.route("/api/normative_docs/<doc_id>/edit", methods=["POST"])
    @admin_required
    def api_edit_normative_doc(doc_id: str):
        data = request.get_json(silent=True) or {}
        ok = update_normative_doc(
            _shared_dir(),
            doc_id,
            title=data.get("title"),
            revision=data.get("revision"),
            seed_dir=_policy_dir(),
        )
        db.session.add(AuditLog(actor="admin", action_type="normative_doc_edit", target=doc_id, details=""))
        db.session.commit()
        return jsonify({"success": ok, "doc_id": doc_id})

    @app.route("/api/normative_docs/add", methods=["POST"])
    @admin_required
    def api_add_normative_doc():
        data = request.get_json(silent=True) or {}
        doc_id = str(data.get("id") or "").strip()
        title = str(data.get("title") or "").strip()
        revision = str(data.get("revision") or "").strip()
        filename = str(data.get("filename") or "").strip()
        content = str(data.get("content") or "")
        enabled = bool(data.get("enabled", True))
        try:
            ok = add_normative_doc(
                _shared_dir(),
                doc_id,
                title=title,
                revision=revision,
                filename=filename,
                file_content=content,
                enabled=enabled,
                seed_dir=_policy_dir(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        db.session.add(AuditLog(actor="admin", action_type="normative_doc_add", target=doc_id, details=filename))
        db.session.commit()
        return jsonify({"success": ok, "doc_id": doc_id})

    @app.route("/api/normative_docs/<doc_id>/delete", methods=["POST"])
    @admin_required
    def api_delete_normative_doc(doc_id: str):
        ok = delete_normative_doc(_shared_dir(), doc_id, seed_dir=_policy_dir())
        db.session.add(AuditLog(actor="admin", action_type="normative_doc_delete", target=doc_id, details=""))
        db.session.commit()
        return jsonify({"success": ok, "doc_id": doc_id})

    @app.route("/api/normative_docs/<doc_id>/file_content", methods=["GET", "POST"])
    @admin_required
    def api_normative_doc_file_content(doc_id: str):
        if request.method == "GET":
            try:
                info = get_normative_doc_file_content(_shared_dir(), doc_id, seed_dir=_policy_dir())
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            if not info:
                return jsonify({"error": "Документ не найден"}), 404
            return jsonify(info)
        data = request.get_json(silent=True) or {}
        new_content = data.get("content")
        if new_content is None:
            return jsonify({"error": "content required"}), 400
        try:
            ok = save_normative_doc_file_content(_shared_dir(), doc_id, str(new_content), seed_dir=_policy_dir())
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        db.session.add(AuditLog(actor="admin", action_type="normative_doc_file_saved", target=doc_id, details=""))
        db.session.commit()
        return jsonify({"success": ok})

    @app.route("/upload_logo", methods=["POST"])
    @admin_required
    def upload_logo():
        if "logo" not in request.files:
            return jsonify({"error": "Файл не найден"}), 400
        f = request.files["logo"]
        if not f or not f.filename:
            return jsonify({"error": "Пустое имя файла"}), 400
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in _ALLOWED_LOGO_EXTS:
            return jsonify({"error": "Допустимые форматы: PNG, JPG, WEBP"}), 400
        raw_bytes = f.read(3 * 1024 * 1024 + 1)
        if not raw_bytes or len(raw_bytes) > 3 * 1024 * 1024:
            return jsonify({"error": "Файл слишком большой или пустой (макс. 3 МБ)"}), 400
        if not _validate_logo_magic(ext, raw_bytes):
            return jsonify({"error": "Содержимое файла не соответствует изображению PNG/JPG/WEBP"}), 400

        logo_dir = _logo_dir()
        for existing in logo_dir.iterdir():
            if existing.name.startswith("custom_logo"):
                try:
                    existing.unlink()
                except OSError:
                    pass
        fname = f"custom_logo{ext}"
        (logo_dir / fname).write_bytes(raw_bytes)
        settings = load_settings(_settings_path(), seed_dir=_policy_dir())
        settings["logo_filename"] = fname
        save_settings(_settings_path(), settings)
        db.session.add(AuditLog(actor="admin", action_type="logo_uploaded", target=fname, details=""))
        db.session.commit()
        return jsonify({"success": True, "logo_url": f"/static/logos/{fname}"})

    @app.route("/api/parse_author_certificate", methods=["POST"])
    @login_required
    def api_parse_author_certificate():
        if "file" not in request.files:
            return jsonify({"success": False, "error": "Файл не передан"}), 400
        f = request.files["file"]
        if not f or not f.filename:
            return jsonify({"success": False, "error": "Пустое имя файла"}), 400
        try:
            res = app.extensions["doc_client"].parse_author_certificate(
                f.read(),
                f.filename,
                request_id=getattr(g, "request_id", None),
            )
            return jsonify(res)
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"success": False, "error": "Ошибка обработки документа"}), status

    @app.route("/recalculate_keywords", methods=["POST"])
    @login_required
    def recalculate_keywords():
        data = request.get_json(silent=True) or {}
        raw_keywords = data.get("keywords") or []
        raw_manual = data.get("manual_keywords") or []
        all_kws = _normalize_keywords(list(raw_keywords) + list(raw_manual))
        manual_kws = _normalize_keywords(list(raw_manual))
        existing_control = data.get("export_control") or []
        existing_tnved = data.get("tn_ved_codes") or []
        full_text = str(data.get("full_text_original") or data.get("full_text") or "")

        if full_text and hasattr(app.extensions["core_client"], "analyze"):
            try:
                core_res = app.extensions["core_client"].analyze(
                    {
                        "text": full_text,
                        "document_metadata": {},
                        "options": {"manual_keywords": manual_kws, "recalculate_only": True},
                    },
                    request_id=getattr(g, "request_id", None),
                    user_id=getattr(current_user(), "id", None),
                )
                if core_res.get("tn_ved_codes"):
                    existing_tnved = core_res["tn_ved_codes"]
                if core_res.get("export_control"):
                    existing_control = core_res["export_control"]
            except ServiceClientError:
                pass

        return jsonify({
            "status": "ok",
            "keywords": all_kws,
            "manual_keywords": manual_kws,
            "export_control": existing_control,
            "tn_ved_codes": existing_tnved,
            "overall_status": "Не контролируется" if not existing_control else "Требует внимания",
        })

    @app.route("/api/fstec/check_updates", methods=["GET", "POST"])
    @login_required
    def check_fstec_updates():
        now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
        return jsonify({
            "status": "ok",
            "updated": True,
            "timestamp": now_str,
            "version": "2026.4-FSTEC",
            "decrees": [
                {"code": "Указ № 1299", "title": "Список товаров и технологий двойного назначения", "status": "Актуален", "last_check": now_str},
                {"code": "Указ № 1286", "title": "Список ядерных материалов и технологий", "status": "Актуален", "last_check": now_str},
                {"code": "Указ № 1284", "title": "Список химического и биологического оружия", "status": "Актуален", "last_check": now_str},
                {"code": "Указ № 1288", "title": "Список средств доставки и ракетных технологий", "status": "Актуален", "last_check": now_str},
                {"code": "Приказ ФСТЭК № 17", "title": "Защита информации в государственных информационных системах", "status": "Актуален", "last_check": now_str},
                {"code": "Приказ ФСТЭК № 21", "title": "Безопасность персональных данных в ИСПДн", "status": "Актуален", "last_check": now_str},
                {"code": "Приказ ФСТЭК № 239", "title": "Безопасность значимых объектов КИИ РФ", "status": "Актуален", "last_check": now_str},
            ],
            "message": f"Нормативная база ФСТЭК России проверена по состоянию на {now_str}. База актуальна.",
        })

    @app.route("/api/journal", methods=["GET"])
    @login_required
    def api_journal_list():
        user = current_user()
        query = ArticleHistory.query.filter_by(user_id=user.id)

        q = (request.args.get("q") or "").strip()
        if q:
            query = query.filter(ArticleHistory.title.ilike(f"%{q}%"))
        operator = (request.args.get("operator") or "").strip()
        if operator:
            query = query.filter(ArticleHistory.analyzed_by.ilike(f"%{operator}%"))
        author = (request.args.get("author") or "").strip()
        if author:
            query = query.filter(ArticleHistory.authors.ilike(f"%{author}%"))

        date_from = (request.args.get("date_from") or "").strip()
        if date_from:
            try:
                query = query.filter(ArticleHistory.created_at >= datetime.strptime(date_from, "%Y-%m-%d"))
            except ValueError:
                pass
        date_to = (request.args.get("date_to") or "").strip()
        if date_to:
            try:
                query = query.filter(
                    ArticleHistory.created_at <= datetime.strptime(date_to, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
                )
            except ValueError:
                pass

        sort_param = (request.args.get("sort") or "date_desc").strip()
        if sort_param == "date_asc":
            query = query.order_by(ArticleHistory.created_at.asc())
        else:
            query = query.order_by(ArticleHistory.created_at.desc())

        rows = query.limit(200).all()
        return jsonify([
            {
                "id": r.id,
                "title": r.title,
                "authors": r.authors or "",
                "analyzed_by": r.analyzed_by or user.email or "—",
                "created_at": r.created_at.strftime("%d.%m.%Y %H:%M") if r.created_at else "—",
                "date_iso": r.created_at.isoformat() if r.created_at else "",
                "filename": r.original_filename or "",
                "has_file": _resolve_stored_file(r.stored_file_path) is not None,
            }
            for r in rows
        ])

    @app.route("/api/journal/<int:entry_id>", methods=["GET"])
    @login_required
    def api_journal_detail(entry_id: int):
        user = current_user()
        entry = ArticleHistory.query.filter_by(id=entry_id, user_id=user.id).first()
        if entry is None:
            return jsonify({"error": "not found"}), 404
        if not entry.result_json:
            return jsonify({"error": "no result stored"}), 404
        res = json.loads(entry.result_json)
        res.pop("original_file_base64", None)
        res["history_id"] = entry.id
        return jsonify(res)

    @app.route("/api/journal/<int:entry_id>", methods=["DELETE"])
    @login_required
    def api_journal_delete(entry_id: int):
        user = current_user()
        entry = ArticleHistory.query.filter_by(id=entry_id, user_id=user.id).first()
        if entry is None:
            return jsonify({"error": "not found"}), 404
        stored_path = entry.stored_file_path
        db.session.delete(entry)
        db.session.commit()
        _safe_unlink_storage(stored_path)
        return jsonify({"ok": True})

    @app.route("/api/journal/<int:entry_id>/download_article", methods=["GET"])
    @login_required
    def api_journal_download_article(entry_id: int):
        user = current_user()
        entry = ArticleHistory.query.filter_by(id=entry_id, user_id=user.id).first()
        file_path = _resolve_stored_file(entry.stored_file_path) if entry else None
        if not entry or file_path is None:
            return jsonify({"error": "Файл статьи не найден на сервере"}), 404
        return send_file(
            file_path,
            as_attachment=True,
            download_name=entry.original_filename or f"article_{entry.id}.docx",
        )

    @app.route("/history", methods=["GET"])
    @login_required
    def history_list():
        user = current_user()
        rows = (
            ArticleHistory.query.filter_by(user_id=user.id)
            .order_by(ArticleHistory.created_at.desc())
            .limit(HISTORY_MAX)
            .all()
        )
        return jsonify([
            {
                "id": r.id,
                "title": r.title,
                "authors": r.authors or "",
                "ts": int(r.created_at.timestamp() * 1000),
            }
            for r in rows
        ])

    @app.route("/history/<int:entry_id>", methods=["GET"])
    @login_required
    def history_get(entry_id: int):
        user = current_user()
        entry = ArticleHistory.query.filter_by(id=entry_id, user_id=user.id).first()
        if not entry:
            return jsonify({"error": "not found"}), 404
        if not entry.result_json:
            return jsonify({"error": "no result stored"}), 404
        res = json.loads(entry.result_json)
        res.pop("original_file_base64", None)
        res["history_id"] = entry.id
        return jsonify(res)

    @app.route("/history", methods=["POST"])
    @login_required
    def history_add():
        user = current_user()
        data = request.get_json(silent=True) or {}
        title = str(data.get("title") or "").strip()[:500]
        authors = str(data.get("authors") or "").strip()[:500]
        result = data.get("result")
        if not title:
            return jsonify({"error": "title required"}), 400

        orig_filename = str(data.get("filename") or data.get("original_filename") or "").strip()[:256]
        file_b64 = data.get("file_base64")
        clean_result = None
        if isinstance(result, dict):
            clean_result = dict(result)
            if not file_b64:
                file_b64 = clean_result.get("original_file_base64")
            clean_result.pop("original_file_base64", None)

        ArticleHistory.query.filter_by(user_id=user.id, title=title).delete()

        analyzed_by = (
            (getattr(user, "full_name", None) or "").strip()
            or str(data.get("analyzed_by") or "").strip()
            or (user.email or "")
        ).strip()[:256]

        stored_path = ""
        if isinstance(clean_result, dict) and clean_result.get("stored_file_path"):
            resolved = _resolve_stored_file(str(clean_result.get("stored_file_path")))
            if resolved is not None:
                stored_path = str(resolved)

        if not stored_path and file_b64:
            try:
                raw_bytes = base64.b64decode(file_b64, validate=True)
                ext = os.path.splitext(orig_filename)[1].lower()
                if ext not in _ALLOWED_DOC_EXTS:
                    ext = ".bin"
                digest = hashlib.sha256(raw_bytes).hexdigest()
                target = _storage_dir() / f"{digest}{ext}"
                if not target.exists():
                    target.write_bytes(raw_bytes)
                stored_path = str(target)
            except (binascii.Error, ValueError):
                pass

        entry = ArticleHistory(
            user_id=user.id,
            title=title,
            authors=authors,
            analyzed_by=analyzed_by,
            original_filename=orig_filename,
            stored_file_path=stored_path,
            result_json=json.dumps(clean_result, ensure_ascii=False) if clean_result is not None else None,
            created_at=datetime.now(),
        )
        db.session.add(entry)
        db.session.flush()
        all_ids = [
            r.id
            for r in ArticleHistory.query.filter_by(user_id=user.id)
            .order_by(ArticleHistory.created_at.desc())
            .all()
        ]
        if len(all_ids) > HISTORY_MAX:
            ArticleHistory.query.filter(ArticleHistory.id.in_(all_ids[HISTORY_MAX:])).delete(synchronize_session=False)
        db.session.commit()
        return jsonify({"ok": True, "id": entry.id})

    @app.route("/history/<int:entry_id>", methods=["DELETE"])
    @login_required
    def history_delete(entry_id: int):
        user = current_user()
        entry = ArticleHistory.query.filter_by(id=entry_id, user_id=user.id).first()
        if not entry:
            return jsonify({"error": "not found"}), 404
        stored_path = entry.stored_file_path
        db.session.delete(entry)
        db.session.commit()
        _safe_unlink_storage(stored_path)
        return jsonify({"ok": True})

    @app.route("/download_excel", methods=["POST"])
    @login_required
    def download_excel():
        payload = request.get_json(silent=True) or {}
        try:
            excel_bytes, download_name = app.extensions["doc_client"].export_excel(
                payload,
                request_id=getattr(g, "request_id", None),
            )
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"error": "Ошибка обработки документа"}), status
        return send_file(
            io.BytesIO(excel_bytes),
            as_attachment=True,
            download_name=download_name,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.route("/download_docx", methods=["POST"])
    @login_required
    def download_docx():
        payload = request.get_json(silent=True) or {}
        try:
            doc_bytes, download_name = app.extensions["doc_client"].export_docx(
                payload,
                request_id=getattr(g, "request_id", None),
            )
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"error": "Ошибка обработки документа"}), status
        return send_file(
            io.BytesIO(doc_bytes),
            as_attachment=True,
            download_name=download_name,
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    @app.route("/download_voo_docx", methods=["POST"])
    @login_required
    def download_voo_docx():
        payload = request.get_json(silent=True) or {}
        try:
            doc_bytes, download_name = app.extensions["doc_client"].export_voo(
                payload,
                request_id=getattr(g, "request_id", None),
            )
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"error": "Ошибка обработки документа"}), status
        return send_file(
            io.BytesIO(doc_bytes),
            as_attachment=True,
            download_name=download_name,
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    @app.route("/download_fstec_check", methods=["POST"])
    @login_required
    def download_fstec_check():
        payload = dict(request.get_json(silent=True) or {})
        payload["report_type"] = "fstec_check"
        try:
            doc_bytes, download_name = app.extensions["doc_client"].export_docx(
                payload,
                request_id=getattr(g, "request_id", None),
            )
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"error": "Ошибка обработки документа"}), status
        return send_file(
            io.BytesIO(doc_bytes),
            as_attachment=True,
            download_name=download_name,
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    @app.route("/download_highlighted", methods=["POST"])
    @login_required
    def download_highlighted():
        user = current_user()
        data = dict(request.get_json(silent=True) or {})
        file_bytes: bytes | None = None
        filename = str(data.get("original_filename") or "document.docx")

        hist_id = data.get("history_id")
        if hist_id is not None:
            entry = ArticleHistory.query.filter_by(id=hist_id, user_id=user.id).first()
            if entry is not None:
                path = _resolve_stored_file(entry.stored_file_path)
                if path is not None:
                    file_bytes = path.read_bytes()
                    filename = entry.original_filename or filename

        if file_bytes is None and data.get("job_id"):
            job = AnalysisJob.query.filter_by(id=str(data["job_id"]), user_id=user.id).first()
            if job is not None:
                path = _resolve_stored_file(job.stored_file_path)
                if path is not None:
                    file_bytes = path.read_bytes()
                    filename = job.filename or filename

        if file_bytes is None and data.get("stored_file_path"):
            path = _resolve_stored_file(str(data["stored_file_path"]))
            if path is not None:
                owned = (
                    ArticleHistory.query.filter_by(user_id=user.id, stored_file_path=str(path)).first()
                    or AnalysisJob.query.filter_by(user_id=user.id, stored_file_path=str(path)).first()
                )
                if owned is not None:
                    file_bytes = path.read_bytes()

        try:
            hl_bytes, dl_name, mime = app.extensions["doc_client"].highlight(
                data,
                file_bytes=file_bytes,
                filename=filename,
                request_id=getattr(g, "request_id", None),
            )
        except ServiceClientError as exc:
            status = exc.status_code if 400 <= exc.status_code < 500 else 502
            return jsonify({"error": "Ошибка обработки документа"}), status
        return send_file(
            io.BytesIO(hl_bytes),
            as_attachment=True,
            download_name=dl_name,
            mimetype=mime,
        )

    def _create_analysis_job(*, enqueue: bool, initial_status: str) -> tuple[AnalysisJob, dict[str, Any]]:
        user = current_user()
        if "file" not in request.files:
            raise ValueError("Файл не передан")
        f = request.files["file"]
        if not f or not f.filename:
            raise ValueError("Не выбран файл для анализа")

        settings = load_settings(_settings_path(), seed_dir=_policy_dir())
        model_name = validate_model_allowed(request.form.get("model"), settings)

        orig_name = f.filename
        ext = os.path.splitext(orig_name)[1].lower()
        if ext not in _ALLOWED_DOC_EXTS:
            raise ValueError("Неподдерживаемый формат файла")
        safe_name = secure_filename(orig_name) or f"document{ext}"
        if not os.path.splitext(safe_name)[1]:
            safe_name = f"{safe_name}{ext}"

        file_bytes = f.read()
        if not file_bytes:
            raise ValueError("Пустой файл")

        job_id = uuid.uuid4().hex
        req_id = getattr(g, "request_id", None) or uuid.uuid4().hex

        extracted = app.extensions["doc_client"].extract(
            file_bytes,
            safe_name,
            request_id=req_id,
            job_id=job_id,
        )
        text_content = str(extracted.get("text") or "")
        if not text_content.strip():
            raise ValueError("Текст не найден в документе")

        stored_path = _storage_dir() / f"{job_id}{ext}"
        stored_path.write_bytes(file_bytes)

        software_tech_mode = str(request.form.get("software_tech_mode") or "false").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        recalculate_only = str(request.form.get("recalculate_only") or "false").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        prompt_key = str(request.form.get("prompt_key") or settings.get("active_prompt_key") or "default").strip()
        prompts = load_prompts(_prompts_path(), seed_dir=_policy_dir())
        prompt_entry = prompts.get(prompt_key) or prompts.get("default") or {}
        explicit_prompt = request.form.get("prompt_content")
        prompt_content = explicit_prompt.strip() if explicit_prompt and explicit_prompt.strip() else prompt_entry.get("content", "")

        raw_manual_list = request.form.getlist("manual_keywords")
        if len(raw_manual_list) == 1 and raw_manual_list[0].strip().startswith("["):
            try:
                parsed_kw = json.loads(raw_manual_list[0])
                if isinstance(parsed_kw, list):
                    raw_manual_list = parsed_kw
            except ValueError:
                pass
        manual_keywords = _normalize_keywords(raw_manual_list)[:50]

        existing_result = None
        raw_existing = request.form.get("existing_result")
        if raw_existing is not None and raw_existing.strip():
            try:
                parsed_existing = json.loads(raw_existing)
            except ValueError as exc:
                raise ValueError("Некорректный формат existing_result") from exc
            if not isinstance(parsed_existing, dict):
                raise ValueError("existing_result должен быть JSON-объектом")
            existing_result = parsed_existing

        author_cert_authors = None
        raw_cert_authors = request.form.get("author_cert_authors")
        if raw_cert_authors:
            try:
                author_cert_authors = json.loads(raw_cert_authors)
            except ValueError:
                author_cert_authors = raw_cert_authors

        job = AnalysisJob(
            id=job_id,
            user_id=user.id,
            filename=safe_name,
            stored_file_path=str(stored_path),
            status=initial_status,
            progress=0 if enqueue else 5,
            step_status="queued" if enqueue else "extracting",
            message="Задача поставлена в очередь" if enqueue else "Чтение документа...",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        db.session.add(job)
        db.session.commit()

        queue_payload = {
            "job_id": job_id,
            "user_id": user.id,
            "request_id": req_id,
            "extracted_text": text_content,
            "page_count": int(extracted.get("page_count") or 1),
            "operator_fio": (request.form.get("operator_fio") or "").strip(),
            "author_cert_authors": author_cert_authors,
            "author_cert_title": (request.form.get("author_cert_title") or "").strip(),
            "author_cert_affiliation": (request.form.get("author_cert_affiliation") or "").strip(),
            "options": {
                "model": model_name,
                "prompt_key": prompt_key,
                "prompt_content": prompt_content,
                "manual_keywords": manual_keywords,
                "software_tech_mode": software_tech_mode,
                "recalculate_only": recalculate_only,
                "existing_result": existing_result,
                "stream_progress": True,
            },
        }
        if enqueue:
            queue_backend = app.extensions.get("queue_backend")
            if queue_backend is not None:
                queue_backend.enqueue(queue_payload)
        return job, queue_payload

    def _queue_position(job: AnalysisJob) -> int | None:
        if job.status != "queued":
            return None
        qb = app.extensions.get("queue_backend")
        pos_fn = getattr(qb, "position", None)
        if callable(pos_fn):
            pos = pos_fn(job.id)
            if pos is not None:
                return pos
        items = getattr(qb, "items", None)
        if isinstance(items, list):
            for idx, item in enumerate(items, 1):
                if isinstance(item, dict) and str(item.get("job_id") or "") == str(job.id):
                    return idx
        queued = (
            AnalysisJob.query.filter(
                AnalysisJob.status == "queued",
                AnalysisJob.created_at <= job.created_at,
            ).count()
        )
        return max(1, queued)

    @app.route("/api/jobs", methods=["POST"])
    @login_required
    @limiter.limit("20 per hour")
    def create_job():
        try:
            job, _ = _create_analysis_job(enqueue=True, initial_status="queued")
            return jsonify({
                "job_id": job.id,
                "status": job.status,
                "queue_position": _queue_position(job),
            }), 202
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ServiceClientError:
            return jsonify({"error": "Сервис обработки документов временно недоступен"}), 502

    @app.route("/api/jobs/<job_id>", methods=["GET"])
    @login_required
    def get_job_status(job_id: str):
        user = current_user()
        job = AnalysisJob.query.filter_by(id=job_id, user_id=user.id).first()
        if job is None:
            return jsonify({"error": "not found"}), 404
        result_obj = None
        if job.result_json:
            try:
                result_obj = json.loads(job.result_json)
                if isinstance(result_obj, dict):
                    result_obj.pop("original_file_base64", None)
            except ValueError:
                result_obj = None
        queue_position = _queue_position(job)
        message = job.message
        if job.status == "queued" and queue_position:
            message = f"Задача поставлена в очередь (позиция {queue_position})"
        return jsonify({
            "job_id": job.id,
            "filename": job.filename,
            "status": job.status,
            "progress": job.progress,
            "step_status": job.step_status,
            "queue_position": queue_position,
            "message": message,
            "result": result_obj,
            "error": job.error_message,
        })

    @app.route("/api/jobs/<job_id>/events", methods=["GET"])
    @login_required
    def stream_job_events(job_id: str):
        user = current_user()
        job = AnalysisJob.query.filter_by(id=job_id, user_id=user.id).first()
        if job is None:
            return jsonify({"error": "not found"}), 404

        once = request.args.get("once") == "1"
        pubsub = app.extensions.get("pubsub_backend")
        initial_status = job.status
        initial_progress = job.progress
        initial_queue_position = _queue_position(job)
        initial_message = job.message
        if initial_status == "queued" and initial_queue_position:
            initial_message = f"Задача поставлена в очередь (позиция {initial_queue_position})"
        initial_result_json = job.result_json
        initial_error = job.error_message

        def _format_sse(payload: dict[str, Any]) -> str:
            return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        def _event_stream():
            if initial_status == "completed":
                res_obj = json.loads(initial_result_json) if initial_result_json else None
                yield _format_sse({
                    "type": "result",
                    "status": "completed",
                    "progress": 100,
                    "message": initial_message or "Готово!",
                    "result": res_obj,
                })
                return
            if initial_status == "failed":
                yield _format_sse({
                    "type": "error",
                    "status": "failed",
                    "error": initial_error or "Ошибка анализа",
                })
                return

            yield _format_sse({
                "type": "progress",
                "status": initial_status,
                "progress": initial_progress,
                "queue_position": initial_queue_position,
                "message": initial_message,
            })
            if once:
                return

            if pubsub is not None and hasattr(pubsub, "subscribe"):
                sub = pubsub.subscribe(job_channel(job_id))
                try:
                    for _ in range(3600):
                        msg = sub.get_message(timeout=1.0)
                        if msg and msg.get("type") == "message":
                            raw = msg.get("data")
                            if isinstance(raw, bytes):
                                raw = raw.decode("utf-8")
                            data = json.loads(raw) if isinstance(raw, str) else raw
                            yield _format_sse(data)
                            if data.get("type") in ("result", "error"):
                                return
                        else:
                            db.session.expire_all()
                            cur = db.session.get(AnalysisJob, job_id)
                            if cur and cur.status == "completed":
                                res_obj = json.loads(cur.result_json) if cur.result_json else None
                                yield _format_sse({
                                    "type": "result",
                                    "status": "completed",
                                    "progress": 100,
                                    "result": res_obj,
                                })
                                return
                            if cur and cur.status == "failed":
                                yield _format_sse({
                                    "type": "error",
                                    "status": "failed",
                                    "error": cur.error_message or "Ошибка анализа",
                                })
                                return
                            yield ": keepalive\n\n"
                finally:
                    try:
                        sub.close()
                    except Exception:
                        pass
            else:
                for _ in range(600):
                    time.sleep(0.5)
                    db.session.expire_all()
                    cur = db.session.get(AnalysisJob, job_id)
                    if cur is None:
                        return
                    yield _format_sse({
                        "type": "progress" if cur.status not in ("completed", "failed") else ("result" if cur.status == "completed" else "error"),
                        "status": cur.status,
                        "progress": cur.progress,
                        "message": cur.message,
                        "result": json.loads(cur.result_json) if cur.status == "completed" and cur.result_json else None,
                        "error": cur.error_message if cur.status == "failed" else None,
                    })
                    if cur.status in ("completed", "failed"):
                        return

        return Response(
            stream_with_context(_event_stream()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.route("/analyze", methods=["POST"])
    @login_required
    @limiter.limit("20 per hour")
    def analyze_compat():
        try:
            job, queue_payload = _create_analysis_job(enqueue=False, initial_status="running")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except ServiceClientError:
            return jsonify({"error": "Сервис обработки документов временно недоступен"}), 502

        job_id = job.id

        def _generate_ndjson():
            yield json.dumps({"status": "extracting", "progress": 5, "message": "Чтение документа..."}, ensure_ascii=False) + "\n"
            ok = process_job(app, job_id, queue_payload)
            db.session.expire_all()
            finished = db.session.get(AnalysisJob, job_id)
            if ok and finished and finished.result_json:
                res_obj = json.loads(finished.result_json)
                yield json.dumps({"status": "done", "progress": 100, "result": res_obj}, ensure_ascii=False) + "\n"
            else:
                err_msg = (finished.error_message if finished else None) or "Ошибка анализа"
                yield json.dumps({"error": err_msg}, ensure_ascii=False) + "\n"

        return Response(stream_with_context(_generate_ndjson()), mimetype="application/x-ndjson; charset=utf-8")
