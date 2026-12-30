from __future__ import annotations

import contextvars
import datetime
import json
import logging
import os
import pathlib
import re
from typing import Any

DEFAULT_LOG_PATH = "/var/log/ec/docs/docs.jsonl"

_TRACE_CTX: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("ec_docs_trace_ctx", default={})

_SENSITIVE_KEYS = {
    "authorization",
    "token",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "ec_docs_api_token",
    "original_file_base64",
    "content_base64",
    "file_base64",
}

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"(?i)\b(token|secret|password|passwd|api_key|apikey|authorization)\b(\s*[:=]\s*['\"]?)([^\s,'\";\}]+)",
)

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "asctime",
        "taskName",
    }
)


def _redact_string(value: str) -> str:
    masked = _BEARER_RE.sub(r"\1[REDACTED]", value)
    masked = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", masked)
    return masked


def _redact_value(key: str, value: Any) -> Any:
    if key.lower() in _SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return _redact_string(value)
    if isinstance(value, dict):
        return {str(k): _redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(key, item) for item in value]
    return value


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _redact_string(record.msg)
        if isinstance(record.args, dict):
            record.args = {
                str(k): _redact_value(str(k), v) for k, v in record.args.items()
            }
        elif isinstance(record.args, tuple):
            record.args = tuple(
                _redact_string(a) if isinstance(a, str) else a for a in record.args
            )
        for attr in list(vars(record).keys()):
            if attr in _STANDARD_RECORD_ATTRS:
                continue
            setattr(record, attr, _redact_value(attr, getattr(record, attr)))
        return True


class _TraceBinding:
    def __init__(self, new_ctx: dict[str, Any]):
        self._previous = _TRACE_CTX.get()
        merged = dict(self._previous)
        for k, v in new_ctx.items():
            if v is not None:
                merged[k] = v
        self._token = _TRACE_CTX.set(merged)

    def __enter__(self) -> dict[str, Any]:
        return _TRACE_CTX.get()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        _TRACE_CTX.reset(self._token)


def bind_trace(request_id: str | None = None, job_id: str | None = None, **extra: Any) -> _TraceBinding:
    payload: dict[str, Any] = {}
    if request_id is not None:
        payload["request_id"] = request_id
    if job_id is not None:
        payload["job_id"] = job_id
    payload.update(extra)
    return _TraceBinding(payload)


def get_trace_context() -> dict[str, Any]:
    return dict(_TRACE_CTX.get())


class JsonlFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.datetime.fromtimestamp(record.created, tz=datetime.timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact_string(record.getMessage()),
        }
        trace_ctx = get_trace_context()
        if "request_id" in trace_ctx:
            payload["request_id"] = trace_ctx["request_id"]
        if "job_id" in trace_ctx:
            payload["job_id"] = trace_ctx["job_id"]
        for k, v in trace_ctx.items():
            if k not in payload:
                payload[k] = _redact_value(k, v)
        for attr, val in vars(record).items():
            if attr in _STANDARD_RECORD_ATTRS or attr.startswith("_"):
                continue
            payload[attr] = _redact_value(attr, val)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def get_logger(name: str = "ec_docs", log_path: str | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    if getattr(logger, "_ec_docs_configured", False):
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = JsonlFormatter()
    redactor = RedactionFilter()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    target_path = log_path or os.environ.get("EC_DOCS_LOG_PATH", DEFAULT_LOG_PATH)
    try:
        path_obj = pathlib.Path(target_path)
        path_obj.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(str(path_obj), encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redactor)
        logger.addHandler(file_handler)
    except OSError:
        pass

    logger._ec_docs_configured = True
    return logger
