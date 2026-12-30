from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

import redis
from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix

from .auth import ensure_csrf_token, protect_cookie_authenticated_mutations, register_auth_routes
from .clients import CoreEngineClient, DocProcessorClient
from .config import (
    get_max_content_length,
    is_production_env,
    normalize_database_url,
    resolve_session_cookie_secure,
    validate_production_secrets,
)
from .models import db
from .observability import configure_logging
from .routes import register_routes
from .worker import RedisPubSubBackend, RedisQueueBackend

BASE_DIR = Path(__file__).resolve().parent.parent


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    cfg = test_config or {}
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
        static_url_path="/static",
    )
    os.makedirs(app.instance_path, exist_ok=True)

    secret_key = cfg.get("SECRET_KEY") if "SECRET_KEY" in cfg else os.getenv("SECRET_KEY", "")
    admin_password = str(cfg.get("ADMIN_PASSWORD") if "ADMIN_PASSWORD" in cfg else os.getenv("ADMIN_PASSWORD", "")).strip()

    validate_production_secrets(secret_key, admin_password)

    if not secret_key:
        if is_production_env():
            raise RuntimeError("SECRET_KEY is required in production")
        secret_key = secrets.token_urlsafe(32)

    db_uri = normalize_database_url(
        str(cfg.get("SQLALCHEMY_DATABASE_URI") or os.getenv("DATABASE_URL") or ""),
        app.instance_path,
    )
    redis_url = str(cfg.get("REDIS_URL") or os.getenv("REDIS_URL") or "").strip()
    storage_dir = str(
        cfg.get("STORAGE_DIR")
        or cfg.get("UPLOAD_DIR")
        or os.getenv("STORAGE_DIR")
        or os.getenv("UPLOAD_DIR")
        or (BASE_DIR / "storage")
    )
    policy_dir = str(cfg.get("EC_POLICY_DATA_DIR") or os.getenv("EC_POLICY_DATA_DIR") or (BASE_DIR / "data"))
    raw_shared = cfg.get("SHARED_DATA_DIR") if "SHARED_DATA_DIR" in cfg else os.getenv("SHARED_DATA_DIR", "")
    explicit_shared = str(raw_shared or "").strip()
    shared_dir = explicit_shared or policy_dir
    commission_path = str(
        cfg.get("COMMISSION_PROFILES_PATH")
        or os.getenv("COMMISSION_PROFILES_PATH")
        or (Path(shared_dir) / "commission_profiles.json")
    )
    settings_path = str(
        cfg.get("SETTINGS_PATH")
        or os.getenv("SETTINGS_PATH")
        or ((Path(shared_dir) / "settings.json") if explicit_shared else (Path(app.instance_path) / "settings.json"))
    )
    prompts_path = str(
        cfg.get("PROMPTS_PATH")
        or os.getenv("PROMPTS_PATH")
        or ((Path(shared_dir) / "prompts.json") if explicit_shared else (Path(app.instance_path) / "prompts.json"))
    )

    app.config.update(
        SECRET_KEY=secret_key,
        ADMIN_PASSWORD=admin_password,
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        MAX_CONTENT_LENGTH=get_max_content_length(cfg.get("MAX_CONTENT_LENGTH")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=resolve_session_cookie_secure(cfg.get("SESSION_COOKIE_SECURE")),
        STORAGE_DIR=storage_dir,
        LOG_DIR=str(cfg.get("LOG_DIR") or os.getenv("EC_LOG_DIR") or os.getenv("LOG_DIR") or "/var/log/ec"),
        EC_POLICY_DATA_DIR=policy_dir,
        SHARED_DATA_DIR=shared_dir,
        COMMISSION_PROFILES_PATH=commission_path,
        SETTINGS_PATH=settings_path,
        PROMPTS_PATH=prompts_path,
        LOGO_DIR=str(cfg.get("LOGO_DIR") or (BASE_DIR / "static" / "logos")),
        REDIS_URL=redis_url,
        RATELIMIT_ENABLED=bool(cfg.get("RATELIMIT_ENABLED", True)),
        RATELIMIT_STORAGE_URI=str(
            cfg.get("RATELIMIT_STORAGE_URI")
            or (redis_url if redis_url and not cfg.get("TESTING") else "memory://")
        ),
    )
    for k, v in cfg.items():
        if k not in {"CORE_CLIENT", "DOC_CLIENT", "QUEUE_BACKEND", "PUBSUB_BACKEND"}:
            app.config[k] = v

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    db.init_app(app)

    service_role = str(cfg.get("SERVICE_ROLE") or "web")
    configure_logging(service_role, log_dir=app.config["LOG_DIR"])

    core_client = cfg.get("CORE_CLIENT") or CoreEngineClient()
    doc_client = cfg.get("DOC_CLIENT") or DocProcessorClient()
    queue_backend = cfg.get("QUEUE_BACKEND")
    pubsub_backend = cfg.get("PUBSUB_BACKEND")

    if (queue_backend is None or pubsub_backend is None) and redis_url:
        r_client = redis.Redis.from_url(redis_url, socket_connect_timeout=5, socket_timeout=15, retry_on_timeout=True)
        if queue_backend is None:
            queue_backend = RedisQueueBackend(r_client)
        if pubsub_backend is None:
            pubsub_backend = RedisPubSubBackend(r_client)

    app.extensions["core_client"] = core_client
    app.extensions["doc_client"] = doc_client
    app.extensions["queue_backend"] = queue_backend
    app.extensions["pubsub_backend"] = pubsub_backend

    limiter = Limiter(
        key_func=get_remote_address,
        app=app,
        storage_uri=app.config["RATELIMIT_STORAGE_URI"],
        enabled=app.config["RATELIMIT_ENABLED"],
    )
    app.extensions["limiter"] = limiter

    app.before_request(protect_cookie_authenticated_mutations)

    @app.context_processor
    def _inject_csrf():
        return {"csrf_token": lambda: ensure_csrf_token()}

    register_auth_routes(app, limiter)
    register_routes(app, limiter)

    return app
