from __future__ import annotations

import io
import json
import re
import time
import zipfile
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

ALLOWED_SERVICES = frozenset({"all", "web", "worker", "core", "docs", "nginx", "admin"})
CONCRETE_SERVICES = ("web", "worker", "core", "docs", "nginx", "admin")

_RE_BEARER = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_RE_SK = re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_\-]{3,}")
_RE_COOKIE_HEADER = re.compile(r"(?i)\b(set-cookie|cookie)\s*([:=])\s*([^\r\n]+)")
_RE_COOKIE_KV = re.compile(
    r"(?i)\b(session|sessionid|csrftoken|_csrf_token|admin_auth_tag)\s*=\s*([^\s;,\r\n\"']+)"
)
_RE_URL_CREDS = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)([^@\s]+)(@)")
_RE_KV_SECRET = re.compile(
    r"(?i)\b(password|passwd|pwd|api_key|apikey|secret_key|admin_password|database_url|access_token|refresh_token)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s;,\r\n\"']+)"
)
_RE_JSON_SECRET = re.compile(
    r'(?i)("?(?:password|passwd|pwd|api_key|apikey|secret|secret_key|admin_password|database_url|cookie|set-cookie|access_token|refresh_token)"?\s*:\s*)"[^"]*"'
)
_RE_JOB_ID = re.compile(r"\bjob_id=([^\s,;]+)")
_RE_REQUEST_ID = re.compile(r"\brequest_id=([^\s,;]+)")
_RE_LEVEL = re.compile(r"\b(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\b")

_SENSITIVE_KEYS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "cookie",
    "authorization",
    "database_url",
    "dsn",
    "private_key",
)


def redact_text(text: str) -> str:
    if not text:
        return ""
    out = _RE_BEARER.sub(r"\1 [REDACTED]", text)
    out = _RE_SK.sub("[REDACTED]", out)
    out = _RE_URL_CREDS.sub(r"\1[REDACTED]\3", out)
    out = _RE_COOKIE_HEADER.sub(r"\1\2 [REDACTED]", out)
    out = _RE_COOKIE_KV.sub(r"\1=[REDACTED]", out)
    out = _RE_KV_SECRET.sub(r"\1=[REDACTED]", out)
    out = _RE_JSON_SECRET.sub(r'\1"[REDACTED]"', out)
    return out


def redact_obj(obj: Any, redact_fn: Callable[[str], str] = redact_text) -> Any:
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            key_low = str(k).lower()
            if any(s in key_low for s in _SENSITIVE_KEYS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_obj(v, redact_fn=redact_fn)
        return cleaned
    if isinstance(obj, list):
        return [redact_obj(item, redact_fn=redact_fn) for item in obj]
    if isinstance(obj, str):
        return redact_fn(obj)
    return obj


class LogReader:
    def __init__(
        self,
        log_dir: Path | str,
        redact_fn: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.log_dir = Path(log_dir)
        self.custom_redact_fn = redact_fn

    def _redact(self, text: str) -> str:
        cleaned = redact_text(text)
        if self.custom_redact_fn is not None:
            cleaned = self.custom_redact_fn(cleaned)
        return cleaned

    def validate_service(self, service: str) -> str:
        if not isinstance(service, str) or service not in ALLOWED_SERVICES:
            raise ValueError(f"Unsupported or invalid service name: {service!r}")
        return service

    def _ensure_within_log_dir(self, path: Path) -> Path:
        root_resolved = self.log_dir.resolve()
        candidate_resolved = path.resolve()
        if not candidate_resolved.is_relative_to(root_resolved):
            raise ValueError(f"Path escapes log directory: {path}")
        return candidate_resolved

    def _service_files(self, service: str) -> list[tuple[str, Path]]:
        self.validate_service(service)
        targets = CONCRETE_SERVICES if service == "all" else (service,)
        files: list[tuple[str, Path]] = []
        for svc in targets:
            for ext in (".jsonl", ".log"):
                direct = self.log_dir / f"{svc}{ext}"
                self._ensure_within_log_dir(direct)
                if direct.is_file():
                    files.append((svc, direct))
            subdir = self.log_dir / svc
            self._ensure_within_log_dir(subdir)
            if subdir.is_dir():
                children = sorted(
                    child
                    for child in subdir.rglob("*")
                    if child.suffix.lower() in {".jsonl", ".log"}
                )
                for child in children:
                    self._ensure_within_log_dir(child)
                    if child.is_file():
                        files.append((svc, child))
        return files

    def _parse_line(self, svc: str, raw_line: str) -> dict[str, Any]:
        stripped = raw_line.rstrip("\r\n")
        redacted = self._redact(stripped)
        entry: dict[str, Any] = {
            "service": svc,
            "level": "",
            "job_id": "",
            "request_id": "",
            "timestamp": "",
            "message": redacted,
            "raw": redacted,
        }
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(redacted)
                if isinstance(parsed, dict):
                    entry["level"] = str(parsed.get("level") or "").upper()
                    entry["job_id"] = str(parsed.get("job_id") or "")
                    entry["request_id"] = str(parsed.get("request_id") or "")
                    entry["timestamp"] = str(parsed.get("ts") or parsed.get("timestamp") or "")
                    entry["service"] = str(parsed.get("service") or svc)
                    msg = parsed.get("message") or parsed.get("msg")
                    if msg is not None:
                        entry["message"] = str(msg)
                    return entry
            except ValueError:
                pass

        lvl_match = _RE_LEVEL.search(redacted)
        if lvl_match:
            lvl = lvl_match.group(1).upper()
            entry["level"] = "WARNING" if lvl == "WARN" else lvl
        job_match = _RE_JOB_ID.search(redacted)
        if job_match:
            entry["job_id"] = job_match.group(1)
        req_match = _RE_REQUEST_ID.search(redacted)
        if req_match:
            entry["request_id"] = req_match.group(1)
        return entry

    def _matches_filters(
        self,
        entry: dict[str, Any],
        *,
        level: str = "",
        job_id: str = "",
        request_id: str = "",
        q: str = "",
    ) -> bool:
        if level:
            want = "WARNING" if level.upper() == "WARN" else level.upper()
            if entry["level"].upper() != want:
                return False
        if job_id and entry["job_id"] != job_id and f"job_id={job_id}" not in entry["raw"]:
            return False
        if request_id and entry["request_id"] != request_id and f"request_id={request_id}" not in entry["raw"]:
            return False
        if q:
            q_low = q.lower()
            if q_low not in entry["raw"].lower():
                return False
        return True

    def tail_lines(
        self,
        service: str = "all",
        level: str = "",
        job_id: str = "",
        request_id: str = "",
        q: str = "",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        self.validate_service(service)
        bounded_limit = max(1, min(int(limit), 2000))
        files = self._service_files(service)
        buf: deque[dict[str, Any]] = deque(maxlen=bounded_limit)
        for svc, file_path in files:
            try:
                with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        entry = self._parse_line(svc, line)
                        if self._matches_filters(
                            entry,
                            level=level,
                            job_id=job_id,
                            request_id=request_id,
                            q=q,
                        ):
                            buf.append(entry)
            except OSError:
                continue
        return list(buf)

    def stream_sse(
        self,
        filters: Optional[dict[str, Any]] = None,
        *,
        limit: int = 200,
        poll_interval: float = 0.5,
        max_iterations: Optional[int] = None,
        heartbeat_every: float = 15.0,
    ) -> Iterator[str]:
        opts = filters or {}
        service = str(opts.get("service") or "all")
        level = str(opts.get("level") or "")
        job_id = str(opts.get("job_id") or "")
        request_id = str(opts.get("request_id") or "")
        q = str(opts.get("q") or "")
        self.validate_service(service)

        def _generator() -> Iterator[str]:
            initial = self.tail_lines(
                service=service,
                level=level,
                job_id=job_id,
                request_id=request_id,
                q=q,
                limit=limit,
            )
            offsets: dict[Path, int] = {}
            for _, fpath in self._service_files(service):
                try:
                    offsets[fpath] = fpath.stat().st_size
                except OSError:
                    offsets[fpath] = 0

            event_id = 0
            for item in initial:
                event_id += 1
                payload = json.dumps(item, ensure_ascii=False)
                yield f"id: {event_id}\nevent: log\ndata: {payload}\n\n"

            if not initial:
                hb = json.dumps({"ts": datetime.now(timezone.utc).isoformat()})
                yield f"event: heartbeat\ndata: {hb}\n\n"

            iterations = 0
            last_heartbeat = time.monotonic()
            while max_iterations is None or iterations < max_iterations:
                if max_iterations == 0:
                    break
                iterations += 1
                if max_iterations is not None and iterations >= max_iterations:
                    break
                time.sleep(poll_interval)
                emitted = False
                for svc, fpath in self._service_files(service):
                    try:
                        size = fpath.stat().st_size
                        prev = offsets.get(fpath, 0)
                        if size < prev:
                            prev = 0
                        if size > prev:
                            with fpath.open("r", encoding="utf-8", errors="replace") as handle:
                                handle.seek(prev)
                                for line in handle:
                                    entry = self._parse_line(svc, line)
                                    if self._matches_filters(
                                        entry,
                                        level=level,
                                        job_id=job_id,
                                        request_id=request_id,
                                        q=q,
                                    ):
                                        event_id += 1
                                        emitted = True
                                        payload = json.dumps(entry, ensure_ascii=False)
                                        yield f"id: {event_id}\nevent: log\ndata: {payload}\n\n"
                                offsets[fpath] = handle.tell()
                    except OSError:
                        continue
                now_mono = time.monotonic()
                if not emitted and (now_mono - last_heartbeat) >= heartbeat_every:
                    last_heartbeat = now_mono
                    hb = json.dumps({"ts": datetime.now(timezone.utc).isoformat()})
                    yield f"event: heartbeat\ndata: {hb}\n\n"

        return _generator()

    def build_sanitized_zip(
        self,
        service: str = "all",
        extra_diagnostics: Optional[dict[str, Any]] = None,
    ) -> tuple[bytes, str]:
        self.validate_service(service)
        files = self._service_files(service)
        buf = io.BytesIO()
        included: list[str] = []
        total_lines = 0

        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for svc, fpath in files:
                rel = fpath.relative_to(self.log_dir)
                arcname = f"logs/{rel.as_posix()}"
                sanitized_lines: list[str] = []
                try:
                    with fpath.open("r", encoding="utf-8", errors="replace") as handle:
                        for line in handle:
                            sanitized_lines.append(self._redact(line))
                            total_lines += 1
                except OSError:
                    continue
                zf.writestr(arcname, "".join(sanitized_lines).encode("utf-8"))
                included.append(arcname)

            diagnostics: dict[str, Any] = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "service": service,
                "files_included": included,
                "line_count": total_lines,
            }
            if extra_diagnostics:
                diagnostics["extra"] = extra_diagnostics

            sanitized_diag = redact_obj(diagnostics, redact_fn=self._redact)
            zf.writestr(
                "diagnostics.json",
                json.dumps(sanitized_diag, ensure_ascii=False, indent=2).encode("utf-8"),
            )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        filename = f"ec-logs-{service}-{stamp}.zip"
        return buf.getvalue(), filename
