from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest


def test_production_fail_closed_requires_strong_secrets_and_secure_cookies(tmp_path, monkeypatch):
    from ec_web.app_factory import create_app

    monkeypatch.setenv("EC_ENV", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)

    with pytest.raises(RuntimeError):
        create_app(
            {
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'p1.db'}",
                "SECRET_KEY": "short-secret",
                "ADMIN_PASSWORD": "StrongAdminPassword12345",
            }
        )

    with pytest.raises(RuntimeError):
        create_app(
            {
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'p2.db'}",
                "SECRET_KEY": "a-very-long-production-secret-key-at-least-32-bytes",
                "ADMIN_PASSWORD": "short",
            }
        )

    prod_app = create_app(
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'p3.db'}",
            "SECRET_KEY": "a-very-long-production-secret-key-at-least-32-bytes",
            "ADMIN_PASSWORD": "StrongAdminPassword12345",
            "RATELIMIT_ENABLED": False,
        }
    )
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert prod_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True


def test_validate_model_allowed_and_route_check(app, make_user, auth_client):
    from ec_web.config import DEFAULT_SETTINGS, validate_model_allowed

    assert DEFAULT_SETTINGS["active_model"] == "gemma2:9b"
    assert DEFAULT_SETTINGS["ollama_models"] == ["gemma2:9b"]

    settings = {"ollama_models": ["gemma2:9b", "llama3.2:3b"], "active_model": "gemma2:9b"}
    assert validate_model_allowed("gemma2:9b", settings) == "gemma2:9b"
    with pytest.raises(ValueError):
        validate_model_allowed("evil-unapproved-model", settings)

    active = make_user(email="model_user@example.com")
    c, _, csrf = auth_client(active)
    import io

    res = c.post(
        "/api/jobs",
        data={
            "file": (io.BytesIO(b"article text"), "paper.txt"),
            "model": "evil-unapproved-model",
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 400


def test_rate_limiting_enforced_for_login_and_admin(tmp_path, fake_core, fake_docs, mem_queue, mem_pubsub):
    from ec_web.app_factory import create_app
    from ec_web.models import db

    limited_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-more-than-32-chars!!",
            "ADMIN_PASSWORD": "SuperStrongAdminPassword123!",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'rl.db'}",
            "STORAGE_DIR": str(tmp_path / "storage"),
            "LOG_DIR": str(tmp_path / "logs"),
            "EC_POLICY_DATA_DIR": str(tmp_path / "policy"),
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
            "CORE_CLIENT": fake_core,
            "DOC_CLIENT": fake_docs,
            "QUEUE_BACKEND": mem_queue,
            "PUBSUB_BACKEND": mem_pubsub,
        }
    )
    with limited_app.app_context():
        db.create_all()

    c = limited_app.test_client()
    with c.session_transaction() as sess:
        sess["_csrf_token"] = "csrf-rl"

    statuses = []
    for _ in range(7):
        r = c.post(
            "/admin/login",
            data={"_csrf_token": "csrf-rl", "password": "wrong-password-123456"},
        )
        statuses.append(r.status_code)
    assert 429 in statuses


def test_500_error_masks_exception_string_and_logs_redacted(app, tmp_path, make_user, auth_client):
    from ec_web.observability import configure_logging

    log_dir = tmp_path / "obs_logs"
    logger = configure_logging("web", log_dir=log_dir)
    logger.info(
        "Auth debug Bearer my-secret-jwt sk-abcd123456 password=topsecret api_key=key123 Cookie=sess=abc X-CSRF-Token=tok999"
    )
    for h in list(logging.getLogger().handlers):
        h.flush()

    log_file = log_dir / "web" / "web.jsonl"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    for leak in ("my-secret-jwt", "sk-abcd123456", "topsecret", "key123", "sess=abc", "tok999"):
        assert leak not in content

    parsed = json.loads(content.splitlines()[-1])
    assert parsed["service"] == "web"

    active = make_user(email="err_user@example.com")
    c, _, csrf = auth_client(active)

    def _boom(*args, **kwargs):
        raise RuntimeError("SENSITIVE_DB_HOST_LEAK_XYZ")

    app.extensions["doc_client"].export_excel = _boom
    app.config["PROPAGATE_EXCEPTIONS"] = False
    res = c.post("/download_excel", json={"title": "t"}, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 500
    body = res.get_json()
    assert "SENSITIVE_DB_HOST_LEAK_XYZ" not in json.dumps(body)
