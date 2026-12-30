from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

from sqlalchemy import create_engine, inspect

from ec_web.models import AnalysisJob, ArticleHistory, db
from ec_web.worker import RedisJobWorker


def test_async_jobs_enqueue_worker_execution_sse_and_journal_unlink(app, make_user, auth_client, mem_queue, mem_pubsub):
    user1 = make_user(email="worker_user1@example.com")
    user2 = make_user(email="worker_user2@example.com")

    c1, _, csrf1 = auth_client(user1)

    submit = c1.post(
        "/api/jobs",
        data={
            "file": (io.BytesIO("Гироскоп для системы навигации".encode("utf-8")), "nav_article.txt"),
            "model": "gemma2:9b",
            "prompt_key": "default",
            "software_tech_mode": "true",
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf1},
    )
    assert submit.status_code == 202
    submit_json = submit.get_json()
    job_id = submit_json["job_id"]
    assert submit_json["queue_position"] == 1
    assert len(mem_queue.items) == 1

    queued_status = c1.get(f"/api/jobs/{job_id}").get_json()
    assert queued_status["queue_position"] == 1
    assert "позиция 1" in queued_status["message"]

    submit2 = c1.post(
        "/api/jobs",
        data={
            "file": (io.BytesIO("Волоконный лазер промышленный".encode("utf-8")), "laser.txt"),
            "model": "gemma2:9b",
            "prompt_key": "default",
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf1},
    )
    assert submit2.status_code == 202
    submit2_json = submit2.get_json()
    job2_id = submit2_json["job_id"]
    assert submit2_json["queue_position"] == 2
    mem_queue.items.pop()

    with app.app_context():
        job = db.session.get(AnalysisJob, job_id)
        assert job is not None
        assert job.status == "queued"
        stored_path = Path(job.stored_file_path)
        assert stored_path.exists()

    worker = RedisJobWorker(
        app=app,
        queue_backend=mem_queue,
        pubsub_backend=mem_pubsub,
        core_client=app.extensions["core_client"],
        doc_client=app.extensions["doc_client"],
    )
    processed = worker.run_once(timeout=1)
    assert processed == job_id

    status_resp = c1.get(f"/api/jobs/{job_id}")
    assert status_resp.status_code == 200
    job_data = status_resp.get_json()
    assert job_data["status"] == "completed"
    assert job_data["progress"] == 100
    assert job_data["result"]["title"] == "Тестовая научная статья"
    assert "original_file_base64" not in job_data["result"]

    events_resp = c1.get(f"/api/jobs/{job_id}/events?once=1")
    assert events_resp.status_code == 200
    assert "text/event-stream" in events_resp.content_type
    sse_body = events_resp.get_data(as_text=True)
    assert "completed" in sse_body or "result" in sse_body

    log_file = Path(app.config["LOG_DIR"]) / "worker" / "worker.jsonl"
    assert log_file.exists()
    assert job_id in log_file.read_text(encoding="utf-8")

    with c1.session_transaction() as sess:
        sess["user_id"] = user2.id
        sess["session_token"] = user2.session_id
    assert c1.get(f"/api/jobs/{job_id}").status_code == 404
    assert c1.get(f"/api/jobs/{job_id}/events?once=1").status_code == 404

    with c1.session_transaction() as sess:
        sess["user_id"] = user1.id
        sess["session_token"] = user1.session_id

    journal_list = c1.get("/api/journal")
    assert journal_list.status_code == 200
    items = journal_list.get_json()
    assert len(items) == 1
    entry_id = items[0]["id"]

    with app.app_context():
        hist = db.session.get(ArticleHistory, entry_id)
        assert hist is not None
        assert "original_file_base64" not in (hist.result_json or "")

    del_resp = c1.delete(f"/api/journal/{entry_id}", headers={"X-CSRF-Token": csrf1})
    assert del_resp.status_code == 200
    assert not stored_path.exists()


def test_legacy_analyze_ndjson_compatibility_endpoint(app, make_user, auth_client, mem_queue, mem_pubsub, fake_core):
    user = make_user(email="legacy_api@example.com")
    c, _, csrf = auth_client(user)

    resp = c.post(
        "/analyze",
        data={
            "file": (io.BytesIO("Текст статьи для проверки".encode("utf-8")), "legacy.txt"),
            "model": "gemma2:9b",
            "prompt_content": "Пользовательский промпт",
            "software_tech_mode": "true",
            "manual_keywords": ["бериллий", "гироскоп"],
            "recalculate_only": "true",
            "existing_result": json.dumps({"title": "Предыдущая версия"}),
            "author_cert_authors": json.dumps(["Иванов И.И.", "Петров П.П."]),
            "author_cert_title": "Заголовок из справки",
            "author_cert_affiliation": "МГТУ им. Г.И. Носова",
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    assert "application/x-ndjson" in resp.content_type
    lines = [json.loads(line) for line in resp.get_data(as_text=True).splitlines() if line.strip()]
    assert any(item.get("status") == "done" and "result" in item for item in lines)

    assert len(mem_queue.items) == 0
    assert len(fake_core.calls) == 1
    core_payload = fake_core.calls[0]["payload"]
    opts = core_payload["options"]
    meta = core_payload["document_metadata"]
    assert opts["model"] == "gemma2:9b"
    assert opts["prompt_content"] == "Пользовательский промпт"
    assert opts["software_tech_mode"] is True
    assert opts["manual_keywords"] == ["бериллий", "гироскоп"]
    assert opts["recalculate_only"] is True
    assert opts["existing_result"] == {"title": "Предыдущая версия"}
    assert meta["title"] == "Заголовок из справки"
    assert meta["authors"] == ["Иванов И.И.", "Петров П.П."]
    assert meta["affiliation"] == "МГТУ им. Г.И. Носова"

    with app.app_context():
        jobs = AnalysisJob.query.filter_by(user_id=user.id).all()
        assert len(jobs) == 1
        assert jobs[0].status == "completed"


def test_jobs_and_analyze_reject_md_and_forward_all_options(app, make_user, auth_client, mem_queue, fake_core):
    user = make_user(email="opts_user@example.com")
    c, _, csrf = auth_client(user)

    bad_job = c.post(
        "/api/jobs",
        data={"file": (io.BytesIO(b"# Markdown article"), "paper.md")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_job.status_code == 400

    bad_legacy = c.post(
        "/analyze",
        data={"file": (io.BytesIO(b"# Markdown article"), "paper.md")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_legacy.status_code == 400

    ok_job = c.post(
        "/api/jobs",
        data={
            "file": (io.BytesIO("Статья о системах управления".encode("utf-8")), "paper.txt"),
            "model": "gemma2:9b",
            "prompt_content": "Свой промпт для очереди",
            "software_tech_mode": "true",
            "manual_keywords": ["система", "управление"],
            "recalculate_only": "true",
            "existing_result": json.dumps({"keywords": ["старое"]}),
            "author_cert_authors": json.dumps(["Сидоров С.С."]),
            "author_cert_title": "Название из авторской справки",
            "author_cert_affiliation": "МГТУ",
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert ok_job.status_code == 202
    job_id = ok_job.get_json()["job_id"]
    worker = RedisJobWorker(app=app, queue_backend=mem_queue)
    assert worker.run_once(timeout=1) == job_id
    assert len(fake_core.calls) == 1
    opts = fake_core.calls[0]["payload"]["options"]
    meta = fake_core.calls[0]["payload"]["document_metadata"]
    assert opts["model"] == "gemma2:9b"
    assert opts["prompt_content"] == "Свой промпт для очереди"
    assert opts["software_tech_mode"] is True
    assert opts["manual_keywords"] == ["система", "управление"]
    assert opts["recalculate_only"] is True
    assert opts["existing_result"] == {"keywords": ["старое"]}
    assert meta["title"] == "Название из авторской справки"
    assert meta["authors"] == ["Сидоров С.С."]
    assert meta["affiliation"] == "МГТУ"


def test_alembic_initial_migration_creates_all_tables(tmp_path):
    repo_root = Path(__file__).resolve().parent.parent
    alembic_db = tmp_path / "alembic_test.db"
    env = {"DATABASE_URL": f"sqlite:///{alembic_db}"}
    import os

    full_env = {**os.environ, **env}
    proc = subprocess.run(
        ["python", "-m", "alembic", "-c", str(repo_root / "alembic.ini"), "upgrade", "head"],
        cwd=str(repo_root),
        env=full_env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout

    engine = create_engine(f"sqlite:///{alembic_db}")
    tables = set(inspect(engine).get_table_names())
    expected = {
        "user",
        "invite_token",
        "article_history",
        "activity_log",
        "analysis_job",
        "audit_log",
        "system_settings",
        "commission_profile",
        "normative_source",
    }
    assert expected.issubset(tables)

