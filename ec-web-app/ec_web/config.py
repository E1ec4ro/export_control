from __future__ import annotations

import os
from pathlib import Path
from typing import Any

_WEAK_SECRETS = frozenset({
    "",
    "dev",
    "secret",
    "changeme",
    "replace-me",
    "replace-with-a-long-random-secret",
    "admin",
    "password",
})

DEFAULT_SETTINGS: dict[str, Any] = {
    "ollama_models": ["gemma2:9b"],
    "active_model": "gemma2:9b",
    "prefer_local_ollama": True,
    "active_prompt_key": "default",
    "logo_filename": None,
}


def get_default_ollama_model() -> str:
    return (os.getenv("OLLAMA_MODEL") or DEFAULT_SETTINGS["active_model"]).strip() or DEFAULT_SETTINGS["active_model"]

DEFAULT_PROMPT_CONTENT = (
    "Роль: Ты — эксперт-аналитик научной терминологии.\n\n"
    "Твоя задача — извлечь КЛЮЧЕВЫЕ СЛОВА из научного текста.\n"
    "Ищи их преимущественно в разделах:\n"
    "- Введение / Introduction / Аннотация / Abstract / Автореферат\n"
    "- Заключение / Выводы / Conclusion / Summary / Итоги\n\n"
    "Ищи термины следующих категорий:\n"
    "1. Объект/Предмет исследования (напр. \"профессиональное образование\").\n"
    "2. Инновационные средства/инструменты (напр. \"нейронные сети\", \"робототехника\").\n"
    "3. Методы/Процессы (напр. \"моделирование\", \"проектирование\").\n\n"
    "Игнорируй: общие слова (\"актуальность\", \"задачи\"), бренды, воду.\n"
    "ВАЖНО: Пиши ТОЛЬКО на русском языке. Если статья на английском — переведи\n"
    "каждое ключевое слово на русский (например, \"beryllium\" → \"бериллий\",\n"
    "\"gyroscope\" → \"гироскоп\"). Никаких английских слов в выводе.\n"
    "Верни JSON: { \"keywords\": [\"термин1\", \"термин2\"] }"
)


def is_production_env() -> bool:
    ec_env = os.getenv("EC_ENV", "").strip().lower()
    env = os.getenv("ENV", "").strip().lower()
    return ec_env == "production" or env == "production"


def validate_production_secrets(secret_key: str | bytes | None, admin_password: str | None) -> None:
    if not is_production_env():
        return
    sk = secret_key.decode("utf-8", errors="ignore") if isinstance(secret_key, bytes) else str(secret_key or "")
    sk_clean = sk.strip()
    if len(sk_clean) < 32 or sk_clean.lower() in _WEAK_SECRETS:
        raise RuntimeError("Production environment requires SECRET_KEY of at least 32 non-trivial characters")
    pw = str(admin_password or "").strip()
    if len(pw) < 16 or pw.lower() in _WEAK_SECRETS:
        raise RuntimeError("Production environment requires ADMIN_PASSWORD of at least 16 non-trivial characters")


def resolve_session_cookie_secure(explicit: Any = None) -> bool:
    if explicit is not None:
        return bool(explicit)
    raw = os.getenv("SESSION_COOKIE_SECURE", "").strip().lower()
    if raw in ("1", "true", "yes"):
        return True
    if raw in ("0", "false", "no"):
        return False
    return is_production_env()


def get_max_content_length(explicit: Any = None) -> int:
    if explicit is not None:
        return int(explicit)
    return int(os.getenv("MAX_CONTENT_LENGTH", str(50 * 1024 * 1024)))


def normalize_database_url(raw_url: str, instance_path: str | Path) -> str:
    url = (raw_url or "").strip()
    if not url:
        return f"sqlite:///{Path(instance_path) / 'ec_web.db'}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg2://" + url[len("postgresql+psycopg://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def validate_model_allowed(model: str | None, settings: dict[str, Any] | None) -> str:
    cfg = settings or DEFAULT_SETTINGS
    allowed = [str(m).strip() for m in (cfg.get("ollama_models") or []) if str(m).strip()]
    active = str(cfg.get("active_model") or "").strip()
    if active and active not in allowed:
        allowed.append(active)
    candidate = str(model or active or get_default_ollama_model()).strip()
    if not candidate or candidate not in allowed:
        raise ValueError(f"Модель '{candidate}' не входит в разрешённый список")
    return candidate

