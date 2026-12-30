from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

import pytest
from werkzeug.security import generate_password_hash


class FakeCoreClient:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.calls: list[dict[str, Any]] = []

    def health(self, request_id: str | None = None) -> dict[str, Any]:
        return {"status": "ok"}

    def diagnostics(self, request_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
        return {"version": "2026.4", "health": {"core": "ok"}}

    def analyze(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append({"payload": payload, "request_id": request_id, "job_id": job_id, "user_id": user_id})
        if self.should_fail:
            raise RuntimeError("core_engine_failure_secret_detail")
        return self._build_result(payload)

    def analyze_stream(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
        user_id: str | None = None,
    ):
        self.calls.append({"payload": payload, "request_id": request_id, "job_id": job_id, "user_id": user_id})
        yield {"type": "progress", "progress": 15, "status": "processing", "message": "Извлечение ключевых слов..."}
        yield {"type": "progress", "progress": 65, "status": "processing", "message": "Проверка ФСТЭК и ТН ВЭД..."}
        if self.should_fail:
            yield {"type": "error", "error": "analysis_failed"}
            return
        yield {"type": "result", "result": self._build_result(payload)}

    @staticmethod
    def _build_result(payload: dict[str, Any]) -> dict[str, Any]:
        meta = payload.get("document_metadata") or {}
        return {
            "title": meta.get("title") or "Тестовая научная статья",
            "authors": meta.get("authors") or "Иванов И.И.",
            "affiliation": "ФГБОУ ВО МГТУ",
            "author_keywords": ["гироскоп"],
            "keywords": ["датчик", "стабилизация"],
            "tn_ved_codes": [{"code": "9031200000", "mentions_count": 2, "description": "Стенды испытательные", "selected": True}],
            "fstec_analysis": [],
            "export_control": [],
            "export_control_candidates": [],
            "state_secret_hits": [],
            "verified_topics": [],
            "locations": [],
            "undesirable_orgs": [],
            "foreign_agents": [],
            "export_categories": [],
            "risk_level": "Низкий",
            "page_count": meta.get("page_count", 3),
            "full_text_original": payload.get("text", ""),
        }


class FakeDocClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def health(self, request_id: str | None = None) -> dict[str, Any]:
        return {"status": "ok", "service": "ec-doc-processor"}

    def extract(
        self,
        file_bytes: bytes,
        filename: str,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append({"op": "extract", "filename": filename, "request_id": request_id, "job_id": job_id})
        if not file_bytes:
            raise ValueError("Пустой файл")
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in {".pdf", ".docx", ".doc", ".txt", ".rtf"}:
            raise ValueError("Неподдерживаемый формат файла")
        text = file_bytes.decode("utf-8", errors="ignore") or "Тестовый текст научной статьи"
        return {
            "ext": ext,
            "text": text,
            "page_count": 2,
            "sha256": hashlib.sha256(file_bytes).hexdigest(),
        }

    def parse_author_certificate(
        self,
        file_bytes: bytes,
        filename: str,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append({"op": "parse_author_certificate", "filename": filename})
        return {
            "success": True,
            "authors": ["Иванов И.И.", "Петров П.П."],
            "title": "Исследование систем управления",
            "affiliation": "МГТУ им. Г.И. Носова",
            "page_count": 6,
        }

    def export_excel(self, payload: dict[str, Any], request_id: str | None = None, job_id: str | None = None) -> tuple[bytes, str]:
        self.calls.append({"op": "export_excel", "payload": payload})
        return b"PK\x03\x04FAKE_XLSX", "conclusion.xlsx"

    def export_docx(self, payload: dict[str, Any], request_id: str | None = None, job_id: str | None = None) -> tuple[bytes, str]:
        self.calls.append({"op": "export_docx", "payload": payload})
        return b"PK\x03\x04FAKE_DOCX", "report.docx"

    def export_voo(self, payload: dict[str, Any], request_id: str | None = None, job_id: str | None = None) -> tuple[bytes, str]:
        self.calls.append({"op": "export_voo", "payload": payload})
        return b"PK\x03\x04FAKE_VOO", "voo_act.docx"

    def highlight(
        self,
        payload: dict[str, Any],
        file_bytes: bytes | None = None,
        filename: str | None = None,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str, str]:
        self.calls.append({"op": "highlight", "has_bytes": bool(file_bytes), "filename": filename})
        ext = ".pdf" if str(filename or payload.get("original_filename") or "").lower().endswith(".pdf") else ".docx"
        mime = "application/pdf" if ext == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        return b"%PDF-1.4 FAKE" if ext == ".pdf" else b"PK\x03\x04HIGHLIGHTED", f"doc_highlighted{ext}", mime


class InMemoryQueue:
    def __init__(self) -> None:
        self.items: list[str] = []

    def enqueue(self, item: dict[str, Any]) -> None:
        self.items.append(json.dumps(item, ensure_ascii=False))

    def dequeue(self, timeout: int = 1) -> dict[str, Any] | None:
        if not self.items:
            return None
        return json.loads(self.items.pop(0))


class InMemoryPubSub:
    def __init__(self) -> None:
        self.channels: dict[str, list[dict[str, Any]]] = {}

    def publish(self, channel: str, event: dict[str, Any]) -> None:
        self.channels.setdefault(channel, []).append(event)

    def read_events(self, channel: str) -> list[dict[str, Any]]:
        return list(self.channels.get(channel, []))


@pytest.fixture
def fake_core() -> FakeCoreClient:
    return FakeCoreClient()


@pytest.fixture
def fake_docs() -> FakeDocClient:
    return FakeDocClient()


@pytest.fixture
def mem_queue() -> InMemoryQueue:
    return InMemoryQueue()


@pytest.fixture
def mem_pubsub() -> InMemoryPubSub:
    return InMemoryPubSub()


@pytest.fixture
def app(tmp_path, fake_core, fake_docs, mem_queue, mem_pubsub):
    from ec_web.app_factory import create_app

    policy_dir = tmp_path / "policy_data"
    policy_dir.mkdir(parents=True, exist_ok=True)
    (policy_dir / "legal_sources.json").write_text(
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
    (policy_dir / "1299.txt").write_text("Контрольный список 1299", encoding="utf-8")

    db_path = tmp_path / "test.db"
    storage_dir = tmp_path / "storage"
    log_dir = tmp_path / "logs"

    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-with-more-than-32-chars!!",
            "ADMIN_PASSWORD": "SuperStrongAdminPassword123!",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "STORAGE_DIR": str(storage_dir),
            "LOG_DIR": str(log_dir),
            "EC_POLICY_DATA_DIR": str(policy_dir),
            "COMMISSION_PROFILES_PATH": str(policy_dir / "commission_profiles.json"),
            "SETTINGS_PATH": str(tmp_path / "settings.json"),
            "PROMPTS_PATH": str(tmp_path / "prompts.json"),
            "LOGO_DIR": str(tmp_path / "logos"),
            "RATELIMIT_ENABLED": False,
            "CORE_CLIENT": fake_core,
            "DOC_CLIENT": fake_docs,
            "QUEUE_BACKEND": mem_queue,
            "PUBSUB_BACKEND": mem_pubsub,
        }
    )
    from ec_web.models import db

    with application.app_context():
        db.create_all()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_user(app):
    from ec_web.models import User, db

    def _create(
        email: str = "user@example.com",
        password: str = "StrongPass123!",
        full_name: str = "Иванов И.И.",
        role: str = "user",
        approval_status: str = "active",
        is_verified: bool = True,
        is_banned: bool = False,
    ) -> User:
        with app.app_context():
            u = User(
                email=email.strip().lower(),
                full_name=full_name,
                password_hash=generate_password_hash(password),
                role=role,
                approval_status=approval_status,
                is_verified=is_verified,
                is_banned=is_banned,
                session_id=str(uuid.uuid4()),
                created_at=datetime.now(),
            )
            db.session.add(u)
            db.session.commit()
            db.session.refresh(u)
            return u

    return _create


@pytest.fixture
def csrf_token_for():
    def _get(test_client) -> str:
        with test_client.session_transaction() as sess:
            tok = sess.get("_csrf_token")
            if not tok:
                tok = "test-csrf-token-value"
                sess["_csrf_token"] = tok
            return tok

    return _get


@pytest.fixture
def auth_client(app, client, make_user, csrf_token_for):
    def _login(user=None):
        if user is None:
            user = make_user()
        with client.session_transaction() as sess:
            sess["user_id"] = user.id
            sess["session_token"] = user.session_id
            sess["_csrf_token"] = sess.get("_csrf_token") or "test-csrf-token-value"
        return client, user, sess_csrf(client)

    def sess_csrf(c):
        return csrf_token_for(c)

    return _login

