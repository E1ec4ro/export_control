from __future__ import annotations

import hmac
import json
import logging
import os
import platform
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from .contracts import AnalysisRequest
from .engine import ExportControlEngine
from .observability import OBSERVABILITY_LOGGER_NAME, bind_trace, configure_logging, redact_text
from .providers import OllamaProvider, OpenAICompatibleProvider
from .version import product_version_info

MAX_BODY_BYTES = 10 * 1024 * 1024
_LOGGER = logging.getLogger(OBSERVABILITY_LOGGER_NAME)


def make_handler(engine: ExportControlEngine, token: str):
    if not token:
        raise ValueError("An API token is required")

    class CoreHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "EC-Core"
        sys_version = ""

        def _extract_trace(self) -> tuple[str, str | None, str | None]:
            request_id = (self.headers.get("X-Request-ID") or "").strip() or uuid.uuid4().hex
            job_id = (self.headers.get("X-Job-ID") or "").strip() or None
            user_id = (self.headers.get("X-User-ID") or "").strip() or None
            self._trace_request_id = request_id
            self._trace_job_id = job_id
            return request_id, job_id, user_id

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            request_id = getattr(self, "_trace_request_id", None)
            if request_id:
                self.send_header("X-Request-ID", request_id)
            job_id = getattr(self, "_trace_job_id", None)
            if job_id:
                self.send_header("X-Job-ID", job_id)
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            scheme, _, value = supplied.partition(" ")
            valid = scheme.lower() == "bearer" and hmac.compare_digest(value, token)
            if not valid:
                self._send_json(401, {"error": "unauthorized"})
            return valid

        def do_GET(self) -> None:
            self._request_started = time.monotonic()
            request_id, job_id, user_id = self._extract_trace()
            with bind_trace(request_id=request_id, job_id=job_id, user_id=user_id):
                path = urlsplit(self.path).path
                if path == "/v1/health":
                    self._send_json(200, {"status": "ok"})
                elif path == "/v1/version":
                    policy = engine.policy_store.metadata if engine.policy_store else {}
                    self._send_json(200, {
                        "core_version": os.getenv("EC_CORE_VERSION", "").strip()
                        or product_version_info(policy)["version"],
                        **product_version_info(policy),
                        "policy": policy,
                    })
                elif path == "/v1/diagnostics":
                    if not self._authorized():
                        return
                    policy_status = "ok"
                    try:
                        if not engine.policy_store.read_bytes("foreign_agents.json"):
                            policy_status = "unavailable"
                    except Exception:
                        policy_status = "unavailable"
                    self._send_json(200, {
                        **product_version_info(
                            engine.policy_store.metadata if engine.policy_store else {},
                        ),
                        "health": {
                            "core": "ok",
                            "policy": policy_status,
                            "external_llm": (
                                "configured" if getattr(engine, "llm_provider", None)
                                else "not_configured"
                            ),
                            "local_llm": (
                                "configured" if getattr(engine, "local_llm_provider", None)
                                else "not_configured"
                            ),
                        },
                        "runtime": {"os": platform.system(), "python": platform.python_version()},
                    })
                else:
                    self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            self._request_started = time.monotonic()
            request_id, job_id, user_id = self._extract_trace()
            with bind_trace(request_id=request_id, job_id=job_id, user_id=user_id):
                if urlsplit(self.path).path != "/v1/analyze":
                    self.close_connection = True
                    self._send_json(404, {"error": "not_found"})
                    return
                if not self._authorized():
                    self.close_connection = True
                    return
                content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type != "application/json":
                    self.close_connection = True
                    self._send_json(415, {"error": "content_type_must_be_application_json"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    self.close_connection = True
                    self._send_json(400, {"error": "invalid_content_length"})
                    return
                if length < 0 or length > MAX_BODY_BYTES:
                    self.close_connection = True
                    self._send_json(413, {"error": "request_too_large"})
                    return
                try:
                    payload = json.loads(self.rfile.read(length))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._send_json(400, {"error": "invalid_json"})
                    return
                if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
                    self._send_json(422, {"error": "text_must_be_a_string"})
                    return
                metadata = payload.get("document_metadata", {})
                options = payload.get("options", {})
                if not isinstance(metadata, dict) or not isinstance(options, dict):
                    self._send_json(422, {"error": "metadata_and_options_must_be_objects"})
                    return
                stream_mode = urlsplit(self.path).query == "stream=1" or bool(options.get("stream_progress"))
                if stream_mode:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Transfer-Encoding", "chunked")
                    request_id_hdr = getattr(self, "_trace_request_id", None)
                    if request_id_hdr:
                        self.send_header("X-Request-ID", request_id_hdr)
                    job_id_hdr = getattr(self, "_trace_job_id", None)
                    if job_id_hdr:
                        self.send_header("X-Job-ID", job_id_hdr)
                    self.end_headers()

                    def _write_chunk(obj: dict[str, Any]) -> None:
                        line = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
                        header = f"{len(line):X}\r\n".encode("ascii")
                        self.wfile.write(header + line + b"\r\n")
                        self.wfile.flush()

                    def _progress_cb(progress: int, status: str, message: str = "") -> None:
                        _write_chunk({"type": "progress", "progress": progress, "status": status, "message": message})

                    try:
                        req_obj = AnalysisRequest(text=payload["text"], document_metadata=metadata, options=options)
                        result = engine.analyze(req_obj, progress_cb=_progress_cb)
                        _write_chunk({"type": "result", "result": result.to_web_report_dict()})
                    except Exception:
                        duration_ms = round((time.monotonic() - self._request_started) * 1000, 2)
                        _LOGGER.exception(
                            "Analysis execution failed",
                            extra={"event": "analysis_error", "duration_ms": duration_ms},
                        )
                        _write_chunk({"type": "error", "error": "analysis_failed"})
                    finally:
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    return
                try:
                    result = engine.analyze(AnalysisRequest(
                        text=payload["text"], document_metadata=metadata, options=options,
                    ))
                except Exception:
                    duration_ms = round((time.monotonic() - self._request_started) * 1000, 2)
                    _LOGGER.exception(
                        "Analysis execution failed",
                        extra={"event": "analysis_error", "duration_ms": duration_ms},
                    )
                    self._send_json(500, {"error": "analysis_failed"})
                    return
                self._send_json(200, result.to_web_report_dict())

        def log_message(self, fmt: str, *args: Any) -> None:
            started = getattr(self, "_request_started", None)
            duration_ms = round((time.monotonic() - started) * 1000, 2) if started is not None else None
            msg = redact_text(fmt % args if args else fmt)
            request_id = getattr(self, "_trace_request_id", None)
            job_id = getattr(self, "_trace_job_id", None)
            _LOGGER.info(
                msg,
                extra={
                    "event": "http_request",
                    "method": getattr(self, "command", None),
                    "path": urlsplit(getattr(self, "path", "") or "").path,
                    "duration_ms": duration_ms,
                    "request_id": request_id,
                    "job_id": job_id,
                },
            )

    return CoreHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    engine: ExportControlEngine | None = None,
    token: str | None = None,
) -> ThreadingHTTPServer:
    token = token if token is not None else os.getenv("EC_CORE_API_TOKEN", "")
    handler = make_handler(engine or ExportControlEngine(), token)
    return ThreadingHTTPServer((host, port), handler)


def engine_from_environment() -> ExportControlEngine:
    engine_options: dict[str, Any] = {}
    api_key = os.getenv("EC_CORE_LLM_API_KEY", "").strip()
    if api_key:
        model = os.getenv("EC_CORE_LLM_MODEL", "").strip()
        if not model:
            raise RuntimeError("EC_CORE_LLM_MODEL is required when the core LLM provider is enabled")
        try:
            base_url = os.getenv("EC_CORE_LLM_BASE_URL", "").strip() or None
            provider = OpenAICompatibleProvider(
                api_key=api_key, base_url=base_url,
            )
        except Exception:
            raise RuntimeError("Could not initialize the configured core LLM provider") from None
        engine_options.update(
            llm_provider=provider, llm_model=model,
        )
    local_model = os.getenv("EC_CORE_LOCAL_MODEL", "").strip()
    if local_model:
        ollama_host = os.getenv("OLLAMA_HOST", "").strip() or None
        try:
            local_provider = (
                OllamaProvider(host=ollama_host)
                if ollama_host
                else OllamaProvider()
            )
            engine_options.update(
                local_llm_provider=local_provider,
                local_llm_model=local_model,
                enable_tnved_llm=True,
            )
            if "llm_provider" not in engine_options:
                engine_options.update(
                    llm_provider=local_provider,
                    llm_model=local_model,
                )
        except Exception:
            raise RuntimeError("Could not initialize the configured local LLM provider") from None
    return ExportControlEngine(**engine_options)


def main() -> None:
    configure_logging(os.getenv("EC_SERVICE_NAME", "core"))
    host = os.getenv("EC_CORE_API_HOST", "127.0.0.1")
    port = int(os.getenv("EC_CORE_API_PORT", "8765"))
    engine = engine_from_environment()
    server = create_server(host, port, engine=engine)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for provider in (engine.llm_provider, engine.local_llm_provider):
            close = getattr(provider, "close", None)
            if callable(close):
                close()


if __name__ == "__main__":
    main()
