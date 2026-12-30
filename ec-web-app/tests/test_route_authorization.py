from __future__ import annotations

import json
from pathlib import Path

from ec_web.auth import compute_admin_auth_tag
from ec_web.models import AuditLog


def _set_admin_session(app, client, csrf_token: str) -> None:
    with client.session_transaction() as sess:
        sess["is_admin"] = True
        sess["admin_auth_tag"] = compute_admin_auth_tag(
            app.config["SECRET_KEY"],
            app.config["ADMIN_PASSWORD"],
        )
        sess["_csrf_token"] = csrf_token


def test_commission_profiles_shared_for_active_employees_and_blocked_for_pending_and_anon(app, client, make_user, auth_client, csrf_token_for):
    anon_get = client.get("/api/commission_profiles")
    assert anon_get.status_code in (401, 403)

    tok = csrf_token_for(client)
    anon_post = client.post(
        "/api/commission_profiles",
        json={"institution": "Новый институт", "director": "Иванов А.А."},
        headers={"X-CSRF-Token": tok},
    )
    assert anon_post.status_code in (401, 403)

    pending = make_user(email="pending_comm@example.com", approval_status="pending", is_verified=False)
    with client.session_transaction() as sess:
        sess["user_id"] = pending.id
        sess["session_token"] = pending.session_id
        sess["_csrf_token"] = tok

    assert client.get("/api/commission_profiles").status_code == 403
    assert client.post(
        "/api/commission_profiles",
        json={"institution": "Новый институт"},
        headers={"X-CSRF-Token": tok},
    ).status_code == 403

    with client.session_transaction() as sess:
        sess.clear()

    active = make_user(email="employee@example.com", role="user", approval_status="active")
    c, _, csrf = auth_client(active)

    res = c.post(
        "/api/commission_profiles",
        json={
            "institution": "Институт робототехники",
            "profile": {
                "institution": "Институт робототехники",
                "director": "Петров П.П.",
                "director_title": "директор института робототехники",
                "commission_order": "приказ № 77",
                "izek_code": "21",
                "expert_group_leader": "Петров П.П.",
                "experts": [{"fio": "Сидоров С.С.", "position": "доцент"}],
                "commission_members": ["Сидоров С.С."],
                "publication_mode": "Открытое опубликование",
            },
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is True
    assert "Институт робототехники" in body["profiles"]

    stored = json.loads(Path(app.config["COMMISSION_PROFILES_PATH"]).read_text(encoding="utf-8"))
    assert "Институт робототехники" in stored["profiles"]

    with app.app_context():
        audit = AuditLog.query.filter_by(action_type="commission_profile_saved").first()
        assert audit is not None

    del_res = c.post(
        "/api/commission_profiles/delete",
        json={"institution": "Институт робототехники"},
        headers={"X-CSRF-Token": csrf},
    )
    assert del_res.status_code == 200
    assert "Институт робототехники" not in del_res.get_json()["profiles"]


def test_normative_docs_mutations_are_admin_only_and_reject_traversal(app, client, make_user, auth_client):
    active = make_user(email="active_emp@example.com", role="user", approval_status="active")
    c, _, csrf = auth_client(active)

    assert c.get("/api/normative_docs").status_code == 200

    for method, url, payload in [
        ("POST", "/api/normative_docs/1299/toggle", {"enabled": False}),
        ("POST", "/api/normative_docs/1299/edit", {"title": "Изменено", "revision": "2027"}),
        ("POST", "/api/normative_docs/add", {"id": "9999", "title": "Новый", "filename": "9999.txt", "content": "text"}),
        ("POST", "/api/normative_docs/1299/delete", {}),
        ("POST", "/api/normative_docs/1299/file_content", {"content": "hacked"}),
    ]:
        resp = c.open(url, method=method, json=payload, headers={"X-CSRF-Token": csrf})
        assert resp.status_code == 403, f"Expected 403 for {url}, got {resp.status_code}"

    _set_admin_session(app, c, csrf)

    for bad_name in ("../secret.txt", "/etc/passwd", "sub\\evil.txt", "evil.exe", "bad\x00.txt"):
        trav = c.post(
            "/api/normative_docs/add",
            json={"id": "bad", "title": "Bad", "filename": bad_name, "content": "x"},
            headers={"X-CSRF-Token": csrf},
        )
        assert trav.status_code == 400, f"Expected 400 for {bad_name}, got {trav.status_code}"

    ok_add = c.post(
        "/api/normative_docs/add",
        json={"id": "1300", "title": "Тестовый акт", "revision": "2026", "filename": "1300.txt", "content": "Содержимое 1300"},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok_add.status_code == 200
    assert ok_add.get_json()["success"] is True

    tog = c.post(
        "/api/normative_docs/1300/toggle",
        json={"enabled": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert tog.status_code == 200
    assert tog.get_json()["enabled"] is False


def test_api_settings_redacts_secrets(app, make_user, auth_client):
    settings_path = Path(app.config["SETTINGS_PATH"])
    settings_path.write_text(
        json.dumps(
            {
                "active_model": "gemma2:9b",
                "ollama_models": ["gemma2:9b"],
                "api_key": "sk-super-secret-value",
                "secret_token": "secret123",
            }
        ),
        encoding="utf-8",
    )
    active = make_user(email="viewer@example.com")
    c, _, _ = auth_client(active)
    resp = c.get("/api/settings")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["active_model"] == "gemma2:9b"
    assert "sk-super-secret-value" not in json.dumps(data)
    assert "secret123" not in json.dumps(data)


def test_shared_data_dir_seeding_and_ro_policy_fallback(tmp_path, fake_core, fake_docs, mem_queue, mem_pubsub, make_user, csrf_token_for):
    from ec_web.app_factory import create_app
    from ec_web.models import db

    ro_policy = tmp_path / "ro_policy"
    ro_policy.mkdir(parents=True, exist_ok=True)
    (ro_policy / "legal_sources.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "sources": [
                    {
                        "id": "1299",
                        "title": "Указ Президента РФ № 1299",
                        "revision": "2026",
                        "local_text": "1299.txt",
                        "searchable": True,
                        "enabled": True,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (ro_policy / "1299.txt").write_text("Исходный текст 1299", encoding="utf-8")
    (ro_policy / "commission_profiles.json").write_text(
        json.dumps(
            {
                "profiles": {
                    "Тестовый институт": {
                        "institution": "Тестовый институт",
                        "director": "Сидоров С.С.",
                        "experts": [],
                        "commission_members": [],
                        "publication_mode": "Открытое опубликование",
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (ro_policy / "settings.json").write_text(
        json.dumps({"ollama_models": ["gemma2:9b"], "active_model": "gemma2:9b"}),
        encoding="utf-8",
    )
    (ro_policy / "prompts.json").write_text(
        json.dumps({"default": {"title": "Базовый", "content": "Промпт из policy"}}),
        encoding="utf-8",
    )

    shared_dir = tmp_path / "shared_data"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-more-than-32-chars!!",
            "ADMIN_PASSWORD": "SuperStrongAdminPassword123!",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'ro_test.db'}",
            "UPLOAD_DIR": str(tmp_path / "uploads_via_env"),
            "EC_POLICY_DATA_DIR": str(ro_policy),
            "SHARED_DATA_DIR": str(shared_dir),
            "RATELIMIT_ENABLED": False,
            "CORE_CLIENT": fake_core,
            "DOC_CLIENT": fake_docs,
            "QUEUE_BACKEND": mem_queue,
            "PUBSUB_BACKEND": mem_pubsub,
        }
    )
    with app.app_context():
        db.create_all()

    assert Path(app.config["STORAGE_DIR"]) == (tmp_path / "uploads_via_env")
    assert Path(app.config["COMMISSION_PROFILES_PATH"]) == (shared_dir / "commission_profiles.json")
    assert Path(app.config["SETTINGS_PATH"]) == (shared_dir / "settings.json")
    assert Path(app.config["PROMPTS_PATH"]) == (shared_dir / "prompts.json")

    from ec_web.models import User
    from werkzeug.security import generate_password_hash
    import uuid

    with app.app_context():
        u = User(
            email="ro_user@example.com",
            full_name="Романов Р.Р.",
            password_hash=generate_password_hash("StrongPass123!"),
            role="user",
            approval_status="active",
            is_verified=True,
            session_id=str(uuid.uuid4()),
        )
        db.session.add(u)
        db.session.commit()
        uid = u.id
        sid = u.session_id

    c = app.test_client()
    with c.session_transaction() as sess:
        sess["user_id"] = uid
        sess["session_token"] = sid
        sess["_csrf_token"] = "csrf-ro-test"
    _set_admin_session(app, c, "csrf-ro-test")

    docs_res = c.get("/api/normative_docs")
    assert docs_res.status_code == 200
    assert (shared_dir / "legal_sources.json").is_file()

    comm_res = c.get("/api/commission_profiles")
    assert comm_res.status_code == 200
    assert "Тестовый институт" in comm_res.get_json()["profiles"]
    assert (shared_dir / "commission_profiles.json").is_file()

    settings_res = c.get("/api/settings")
    assert settings_res.status_code == 200
    assert (shared_dir / "settings.json").is_file()

    prompts_res = c.get("/prompts")
    assert prompts_res.status_code == 200
    assert prompts_res.get_json()["default"]["content"] == "Промпт из policy"
    assert (shared_dir / "prompts.json").is_file()

    fallback_res = c.get("/api/normative_docs/1299/file_content")
    assert fallback_res.status_code == 200
    assert fallback_res.get_json()["content"] == "Исходный текст 1299"

    add_res = c.post(
        "/api/normative_docs/add",
        json={"id": "1301", "title": "Новый", "filename": "1301.txt", "content": "Текст в shared"},
        headers={"X-CSRF-Token": "csrf-ro-test"},
    )
    assert add_res.status_code == 200
    assert (shared_dir / "normative_docs" / "1301.txt").is_file()
    assert not (ro_policy / "1301.txt").exists()

    read_new = c.get("/api/normative_docs/1301/file_content")
    assert read_new.status_code == 200
    assert read_new.get_json()["content"] == "Текст в shared"

    trav = c.post(
        "/api/normative_docs/add",
        json={"id": "evil", "title": "Evil", "filename": "../evil.txt", "content": "x"},
        headers={"X-CSRF-Token": "csrf-ro-test"},
    )
    assert trav.status_code == 400

