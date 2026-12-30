from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Iterator

OBSERVABILITY_LOGGER_NAME = "ec_web.observability"

_TRACE_CTX: contextvars.ContextVar[dict[str, str | None]] = contextvars.ContextVar(
    "ec_web_trace",
    default={"request_id": None, "job_id": None, "user_id": None},
)

_BEARER_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]+")
_SK_TOKEN_RE = re.compile(r"\bsk-[A-Za-z0-9._-]{4,}")
_KV_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|api_key|apikey|client_secret|access_token|refresh_token|secret)\s*([=:])\s*(?!\[REDACTED\])(?:\"[^\"]*\"|'[^']*'|[^\s,;}\]]+)"
)
_HEADER_SECRET_RE = re.compile(
    r"(?i)\b(Cookie|Set-Cookie|X-CSRF-Token|X-CSRFToken|X-API-Key)\s*([=:])\s*(?!\[REDACTED\])(?:\"[^\"]*\"|'[^']*'|[^\r\n]+?)(?=(?:\s+(?:Authorization|Bearer|Cookie|Set-Cookie|X-CSRF-Token|X-CSRFToken|X-API-Key|password|api_key|sk-)\b)|$)"
)
_JSON_SECRET_RE = re.compile(
    r'(?i)"(password|passwd|api_key|apikey|authorization|cookie|set-cookie|x-csrf-token|x-csrftoken|token|secret)"\s*:\s*"[^"]*"'
)

_OMITTED_EXTRA_KEYS = frozenset({
    "article_text",
    "full_text",
    "full_text_original",
    "prompt",
    "messages",
    "content",
    "text",
    "body",
    "api_key",
    "password",
    "token",
    "authorization",
    "cookie",
    "x_csrf_token",
})

_ALLOWED_METRIC_KEYS = (
    "model",
    "provider",
    "status",
    "method",
    "path",
    "http_status",
)


def redact_text(text: Any) -> str:
    if text is None:
        return ""
    value = str(text)
    value = _JSON_SECRET_RE.sub(lambda m: f'"{m.group(1)}": "[REDACTED]"', value)
    value = _BEARER_RE.sub(r"\1 [REDACTED]", value)
    value = _SK_TOKEN_RE.sub("[REDACTED]", value)
    value = _HEADER_SECRET_RE.sub(r"\1\2 [REDACTED]", value)
    value = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", value)
    return value


def get_trace_context() -> dict[str, str | None]:
    current = _TRACE_CTX.get()
    return {
        "request_id": current.get("request_id"),
        "job_id": current.get("job_id"),
        "user_id": current.get("user_id"),
    }


@contextmanager
def bind_trace(
    request_id: str | None = None,
    job_id: str | None = None,
    user_id: str | int | None = None,
) -> Iterator[dict[str, str | None]]:
    current = get_trace_context()
    next_ctx = {
        "request_id": str(request_id) if request_id is not None else current.get("request_id"),
        "job_id": str(job_id) if job_id is not None else current.get("job_id"),
        "user_id": str(user_id) if user_id is not None else current.get("user_id"),
    }
    token = _TRACE_CTX.set(next_ctx)
    try:
        yield next_ctx
    finally:
        _TRACE_CTX.reset(token)


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        for key in _OMITTED_EXTRA_KEYS:
            if hasattr(record, key):
                setattr(record, key, "[OMITTED]")
        return True


class JsonLinesFormatter(logging.Formatter):
    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        ctx = get_trace_context()
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        message = redact_text(record.getMessage())
        payload: dict[str, Any] = {
            "ts": ts,
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or ctx.get("request_id"),
            "job_id": getattr(record, "job_id", None) or ctx.get("job_id"),
            "user_id": getattr(record, "user_id", None) or ctx.get("user_id"),
            "event": getattr(record, "event", None) or "log",
            "message": message,
            "duration_ms": getattr(record, "duration_ms", None),
        }
        for key in _ALLOWED_METRIC_KEYS:
            if hasattr(record, key):
                val = getattr(record, key)
                payload[key] = redact_text(val) if isinstance(val, str) else val
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    service_name: str,
    log_dir: str | os.PathLike[str] | None = None,
    level: int | str = logging.INFO,
) -> logging.Logger:
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_ec_observability", False):
            root.removeHandler(existing)
            try:
                existing.close()
            except OSError:
                pass

    formatter = JsonLinesFormatter(service_name)
    redaction_filter = RedactionFilter()

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    stdout_handler.addFilter(redaction_filter)
    setattr(stdout_handler, "_ec_observability", True)

    handlers: list[logging.Handler] = [stdout_handler]

    if log_dir is not None:
        base_dir = Path(log_dir)
        target_dir = base_dir if base_dir.name == service_name else base_dir / service_name
    else:
        env_dir = os.getenv("EC_LOG_DIR", "").strip() or os.getenv("LOG_DIR", "").strip()
        base_dir = Path(env_dir) if env_dir else Path("/var/log/ec")
        target_dir = base_dir if base_dir.name == service_name else base_dir / service_name

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            target_dir / f"{service_name}.jsonl",
            maxBytes=20 * 1024 * 1024,
            backupCount=10,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redaction_filter)
        setattr(file_handler, "_ec_observability", True)
        handlers.append(file_handler)
    except OSError:
        pass

    root.setLevel(level)
    for handler in handlers:
        root.addHandler(handler)

    return logging.getLogger(f"{OBSERVABILITY_LOGGER_NAME}.{service_name}")
