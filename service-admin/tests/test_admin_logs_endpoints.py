import io
import json
import os
import zipfile
from pathlib import Path

import pytest


def _login_admin(client, password="super-secret-admin-password-1234"):
    resp = client.get("/admin/login")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    marker = 'name="_csrf_token" value="'
    start = html.index(marker) + len(marker)
    end = html.index('"', start)
    csrf_token = html[start:end]
    login_resp = client.post(
        "/admin/login",
        data={"password": password, "_csrf_token": csrf_token},
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    return csrf_token


@pytest.fixture()
def app_with_logs(tmp_path):
    from wsgi import create_app

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "web.log").write_text(
        "\n".join(
            [
                '{"ts":"2026-12-24T10:00:00Z","level":"INFO","service":"web","job_id":"job-42","request_id":"req-1","message":"Processing Authorization: Bearer secret-jwt-token-xyz"}',
                '{"ts":"2026-12-24T10:01:00Z","level":"ERROR","service":"web","job_id":"job-99","request_id":"req-2","message":"OpenAI call failed key=sk-live-abcdef123456"}',
                "2026-12-24 10:02:00 INFO [web] job_id=job-42 request_id=req-3 password=my_super_secret api_key=key_998877 Cookie: session=abc123def",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (log_dir / "worker.log").write_text(
        "2026-12-24 10:03:00 WARNING [worker] job_id=job-42 retry sk-test-token-9999\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "admin.db"
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "SECRET_KEY": "test-secret-key-at-least-32-bytes-long",
            "ADMIN_PASSWORD": "super-secret-admin-password-1234",
            "LOG_DIR": str(log_dir),
        }
    )
    return app, log_dir


def test_log_reader_allowlist_and_traversal_rejected(tmp_path):
    from service_admin.log_reader import LogReader

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    reader = LogReader(log_dir)

    for bad_service in ("../etc", "web/../secret", "unknown", "", "postgres", "..\\windows"):
        with pytest.raises(ValueError):
            reader.tail_lines(service=bad_service)
        with pytest.raises(ValueError):
            reader.build_sanitized_zip(service=bad_service)


def test_log_reader_rejects_symlink_escape(tmp_path, monkeypatch):
    from service_admin.log_reader import LogReader

    outside = tmp_path / "outside.log"
    outside.write_text("secret outside content\n", encoding="utf-8")
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    reader = LogReader(log_dir)

    with pytest.raises(ValueError):
        reader._ensure_within_log_dir(outside)

    link = log_dir / "web.log"
    try:
        os.symlink(outside, link)
    except OSError:
        real_resolve = Path.resolve

        def fake_resolve(self, strict=False):
            if self == link:
                return outside
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", fake_resolve)

    with pytest.raises(ValueError):
        reader.tail_lines(service="web")


def test_log_reader_bounded_tail_and_filters(tmp_path):
    from service_admin.log_reader import LogReader

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    lines = [
        f"2026-12-24 10:00:{i:02d} INFO [core] job_id=j-{i % 3} line-{i}"
        for i in range(50)
    ]
    (log_dir / "core.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    reader = LogReader(log_dir)
    tailed = reader.tail_lines(service="core", limit=5)
    assert len(tailed) == 5
    assert "line-49" in tailed[-1]["raw"]

    filtered = reader.tail_lines(service="core", job_id="j-1", q="line-4", limit=20)
    assert all("job_id=j-1" in item["raw"] and "line-4" in item["raw"] for item in filtered)


def test_log_download_redacts_secrets_and_logs_audit(app_with_logs):
    app, _ = app_with_logs
    client = app.test_client()

    unauth = client.get("/admin/logs/download?service=all")
    assert unauth.status_code == 403

    _login_admin(client)
    resp = client.get("/admin/logs/download?service=all")
    assert resp.status_code == 200
    assert resp.mimetype == "application/zip"

    zf = zipfile.ZipFile(io.BytesIO(resp.data))
    names = zf.namelist()
    assert "diagnostics.json" in names
    web_content = zf.read("logs/web.log").decode("utf-8")
    worker_content = zf.read("logs/worker.log").decode("utf-8")

    for secret in (
        "secret-jwt-token-xyz",
        "sk-live-abcdef123456",
        "my_super_secret",
        "key_998877",
        "abc123def",
        "sk-test-token-9999",
    ):
        assert secret not in web_content
        assert secret not in worker_content

    assert "[REDACTED]" in web_content
    assert "[REDACTED]" in worker_content

    diag = json.loads(zf.read("diagnostics.json").decode("utf-8"))
    assert diag["service"] == "all"

    with app.app_context():
        AuditLog = app.extensions["admin_models"]["AuditLog"]
        entry = AuditLog.query.filter_by(action_type="logs_downloaded").first()
        assert entry is not None
        assert entry.target == "all"


def test_log_download_invalid_service_returns_400(app_with_logs):
    app, _ = app_with_logs
    client = app.test_client()
    _login_admin(client)

    for bad in ("../etc", "unknown_svc", "../../etc/passwd"):
        resp = client.get(f"/admin/logs/download?service={bad}")
        assert resp.status_code == 400


def test_log_stream_sse_filters_by_service_and_job_id(app_with_logs):
    app, _ = app_with_logs
    client = app.test_client()

    unauth = client.get("/admin/logs/stream?service=web")
    assert unauth.status_code == 403

    _login_admin(client)
    bad = client.get("/admin/logs/stream?service=../etc")
    assert bad.status_code == 400

    resp = client.get("/admin/logs/stream?service=web&job_id=job-42")
    assert resp.status_code == 200
    assert resp.mimetype == "text/event-stream"

    body = resp.get_data(as_text=True)
    assert "data:" in body
    assert "job-42" in body
    assert "job-99" not in body
    assert "secret-jwt-token-xyz" not in body
    assert "[REDACTED]" in body


def test_log_reader_discovers_nested_jsonl_and_log_files(tmp_path):
    from service_admin.log_reader import LogReader

    log_dir = tmp_path / "logs"
    for subdir in ("core", "web", "docs", "nginx"):
        (log_dir / subdir).mkdir(parents=True)

    (log_dir / "core" / "core.jsonl").write_text(
        '{"ts":"2026-12-24T11:00:00Z","level":"INFO","service":"core","job_id":"j-core-1","message":"core ok Bearer core-secret-token"}\n',
        encoding="utf-8",
    )
    (log_dir / "web" / "web.jsonl").write_text(
        '{"ts":"2026-12-24T11:00:01Z","level":"ERROR","service":"web","job_id":"j-web-1","message":"web fail key=sk-web-999999"}\n',
        encoding="utf-8",
    )
    (log_dir / "docs" / "docs.jsonl").write_text(
        '{"ts":"2026-12-24T11:00:02Z","level":"INFO","service":"docs","job_id":"j-docs-1","message":"docs parsed"}\n',
        encoding="utf-8",
    )
    (log_dir / "nginx" / "access.log").write_text(
        '127.0.0.1 - - [24/Dec/2026:11:00:03 +0000] "GET /admin/ HTTP/1.1" 200 123\n',
        encoding="utf-8",
    )
    (log_dir / "admin.jsonl").write_text(
        '{"ts":"2026-12-24T11:00:04Z","level":"INFO","service":"admin","job_id":"j-adm-1","message":"admin top jsonl"}\n',
        encoding="utf-8",
    )

    reader = LogReader(log_dir)

    all_entries = reader.tail_lines(service="all", limit=50)
    services_seen = {entry["service"] for entry in all_entries}
    assert {"core", "web", "docs", "nginx", "admin"}.issubset(services_seen)
    assert any("core ok" in entry["message"] for entry in all_entries)
    assert any("web fail" in entry["message"] for entry in all_entries)
    assert any("docs parsed" in entry["message"] for entry in all_entries)
    assert any("admin top jsonl" in entry["message"] for entry in all_entries)

    core_entries = reader.tail_lines(service="core", limit=10)
    assert len(core_entries) == 1
    assert core_entries[0]["job_id"] == "j-core-1"
    assert "core-secret-token" not in core_entries[0]["raw"]

    sse_chunks = list(
        reader.stream_sse(
            {"service": "all"},
            limit=50,
            poll_interval=0.01,
            max_iterations=1,
        )
    )
    sse_text = "".join(sse_chunks)
    assert "j-core-1" in sse_text
    assert "j-web-1" in sse_text
    assert "j-docs-1" in sse_text
    assert "core-secret-token" not in sse_text
    assert "sk-web-999999" not in sse_text

    zip_bytes, _ = reader.build_sanitized_zip(service="all")
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    names = set(zf.namelist())
    assert "logs/core/core.jsonl" in names
    assert "logs/web/web.jsonl" in names
    assert "logs/docs/docs.jsonl" in names
    assert "logs/nginx/access.log" in names
    assert "logs/admin.jsonl" in names
    assert "core-secret-token" not in zf.read("logs/core/core.jsonl").decode("utf-8")
    assert "sk-web-999999" not in zf.read("logs/web/web.jsonl").decode("utf-8")


def test_wsgi_configures_rotating_jsonl_logging_with_redaction(tmp_path):
    import logging
    from logging.handlers import RotatingFileHandler
    from wsgi import create_app

    log_dir = tmp_path / "ec_logs"
    db_path = tmp_path / "admin.db"
    create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "SECRET_KEY": "test-secret-key-at-least-32-bytes-long",
            "ADMIN_PASSWORD": "super-secret-admin-password-1234",
            "LOG_DIR": str(log_dir),
        }
    )

    rotating_handlers = [
        h
        for h in logging.getLogger().handlers
        if isinstance(h, RotatingFileHandler) and getattr(h, "_ec_admin_logging", False)
    ]
    assert len(rotating_handlers) == 1
    assert rotating_handlers[0].maxBytes == 20 * 1024 * 1024
    assert rotating_handlers[0].backupCount == 10

    test_logger = logging.getLogger("service_admin.test_audit")
    test_logger.info("startup check Bearer jwt-top-secret-value sk-live-secret-9876")
    for handler in logging.getLogger().handlers:
        handler.flush()

    jsonl_path = log_dir / "admin" / "admin.jsonl"
    assert jsonl_path.is_file()
    lines = [line for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines
    parsed = json.loads(lines[-1])
    assert parsed["service"] == "admin"
    assert "jwt-top-secret-value" not in parsed["message"]
    assert "sk-live-secret-9876" not in parsed["message"]
    assert "[REDACTED]" in parsed["message"]

