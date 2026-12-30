from __future__ import annotations

import json
import os
import re
from typing import Any, Iterator
from urllib.parse import unquote

import requests


class ServiceClientError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _extract_download_name(content_disposition: str | None, fallback: str) -> str:
    cd = content_disposition or ""
    star = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", cd, re.IGNORECASE)
    if star:
        return unquote(star.group(1).strip().strip("\"'"))
    plain = re.search(r'filename="?([^";]+)"?', cd, re.IGNORECASE)
    if plain:
        return plain.group(1).strip()
    return fallback


class CoreEngineClient:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("EC_CORE_URL") or "http://ec-core:8765").rstrip("/")
        self.token = token if token is not None else os.getenv("EC_CORE_API_TOKEN", "")
        self.timeout = int(timeout if timeout is not None else os.getenv("EC_CORE_TIMEOUT", "1200"))

    def _headers(
        self,
        *,
        request_id: str | None = None,
        job_id: str | None = None,
        user_id: str | int | None = None,
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        if job_id:
            headers["X-Job-ID"] = str(job_id)
        if user_id is not None:
            headers["X-User-ID"] = str(user_id)
        return headers

    def health(self, request_id: str | None = None) -> dict[str, Any]:
        try:
            resp = requests.get(
                f"{self.base_url}/v1/health",
                headers=self._headers(request_id=request_id),
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise ServiceClientError(f"Core health check failed: {exc}", status_code=503) from exc

    def diagnostics(
        self,
        request_id: str | None = None,
        user_id: str | int | None = None,
    ) -> dict[str, Any]:
        try:
            resp = requests.get(
                f"{self.base_url}/v1/diagnostics",
                headers=self._headers(request_id=request_id, user_id=user_id),
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise ServiceClientError(f"Core diagnostics failed: {exc}", status_code=502) from exc

    def analyze(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
        user_id: str | int | None = None,
    ) -> dict[str, Any]:
        try:
            resp = requests.post(
                f"{self.base_url}/v1/analyze",
                json=payload,
                headers=self._headers(request_id=request_id, job_id=job_id, user_id=user_id),
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                raise ServiceClientError("Core analysis request failed", status_code=resp.status_code)
            return resp.json()
        except ServiceClientError:
            raise
        except requests.RequestException as exc:
            raise ServiceClientError(f"Core connection failed: {exc}", status_code=502) from exc

    def analyze_stream(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
        user_id: str | int | None = None,
    ) -> Iterator[dict[str, Any]]:
        try:
            with requests.post(
                f"{self.base_url}/v1/analyze?stream=1",
                json=payload,
                headers=self._headers(request_id=request_id, job_id=job_id, user_id=user_id),
                stream=True,
                timeout=self.timeout,
            ) as resp:
                if resp.status_code >= 400:
                    raise ServiceClientError("Core stream request failed", status_code=resp.status_code)
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line or not raw_line.strip():
                        continue
                    yield json.loads(raw_line)
        except ServiceClientError:
            raise
        except (requests.RequestException, ValueError) as exc:
            raise ServiceClientError(f"Core stream failed: {exc}", status_code=502) from exc


class DocProcessorClient:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: int = 120,
    ) -> None:
        self.base_url = (base_url or os.getenv("EC_DOCS_URL") or "http://ec-docs:8766").rstrip("/")
        self.token = token if token is not None else os.getenv("EC_DOCS_API_TOKEN", "")
        self.timeout = timeout

    def _headers(
        self,
        *,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if request_id:
            headers["X-Request-ID"] = str(request_id)
        if job_id:
            headers["X-Job-ID"] = str(job_id)
        return headers

    def health(self, request_id: str | None = None) -> dict[str, Any]:
        try:
            resp = requests.get(
                f"{self.base_url}/v1/health",
                headers=self._headers(request_id=request_id),
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise ServiceClientError(f"Doc processor health check failed: {exc}", status_code=503) from exc

    def extract(
        self,
        file_bytes: bytes,
        filename: str,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            resp = requests.post(
                f"{self.base_url}/v1/extract",
                files={"file": (filename, file_bytes)},
                headers=self._headers(request_id=request_id, job_id=job_id),
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                err = resp.json().get("error") if resp.headers.get("Content-Type", "").startswith("application/json") else None
                raise ValueError(err or "Ошибка проверки документа")
            return resp.json()
        except ValueError:
            raise
        except requests.RequestException as exc:
            raise ServiceClientError(f"Document extraction failed: {exc}", status_code=502) from exc

    def parse_author_certificate(
        self,
        file_bytes: bytes,
        filename: str,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            resp = requests.post(
                f"{self.base_url}/v1/parse_author_certificate",
                files={"file": (filename, file_bytes)},
                headers=self._headers(request_id=request_id, job_id=job_id),
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                err = resp.json().get("error") if resp.headers.get("Content-Type", "").startswith("application/json") else None
                raise ServiceClientError(err or "Ошибка разбора авторской справки", status_code=resp.status_code)
            return resp.json()
        except ServiceClientError:
            raise
        except requests.RequestException as exc:
            raise ServiceClientError(f"Author certificate failed: {exc}", status_code=502) from exc

    def _post_export(
        self,
        endpoint: str,
        payload: dict[str, Any],
        fallback_name: str,
        *,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str]:
        try:
            resp = requests.post(
                f"{self.base_url}{endpoint}",
                json=payload,
                headers=self._headers(request_id=request_id, job_id=job_id),
                timeout=self.timeout,
            )
            if resp.status_code >= 400:
                raise ServiceClientError("Export failed", status_code=resp.status_code)
            name = _extract_download_name(resp.headers.get("Content-Disposition"), fallback_name)
            return resp.content, name
        except ServiceClientError:
            raise
        except requests.RequestException as exc:
            raise ServiceClientError(f"Export request failed: {exc}", status_code=502) from exc

    def export_excel(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str]:
        return self._post_export("/v1/export/excel", payload, "conclusion.xlsx", request_id=request_id, job_id=job_id)

    def export_docx(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str]:
        return self._post_export("/v1/export/docx", payload, "report.docx", request_id=request_id, job_id=job_id)

    def export_voo(
        self,
        payload: dict[str, Any],
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str]:
        return self._post_export("/v1/export/voo", payload, "voo_act.docx", request_id=request_id, job_id=job_id)

    def highlight(
        self,
        payload: dict[str, Any],
        file_bytes: bytes | None = None,
        filename: str | None = None,
        request_id: str | None = None,
        job_id: str | None = None,
    ) -> tuple[bytes, str, str]:
        headers = self._headers(request_id=request_id, job_id=job_id)
        try:
            if file_bytes is not None:
                fname = filename or payload.get("original_filename") or "document.docx"
                resp = requests.post(
                    f"{self.base_url}/v1/highlight",
                    files={"file": (fname, file_bytes)},
                    data={"payload": json.dumps(payload, ensure_ascii=False)},
                    headers=headers,
                    timeout=self.timeout,
                )
            else:
                resp = requests.post(
                    f"{self.base_url}/v1/highlight",
                    json=payload,
                    headers=headers,
                    timeout=self.timeout,
                )
            if resp.status_code >= 400:
                raise ServiceClientError("Highlight failed", status_code=resp.status_code)
            fallback = "highlighted.pdf" if str(filename or "").lower().endswith(".pdf") else "highlighted.docx"
            name = _extract_download_name(resp.headers.get("Content-Disposition"), fallback)
            mime = resp.headers.get("Content-Type") or "application/octet-stream"
            return resp.content, name, mime
        except ServiceClientError:
            raise
        except requests.RequestException as exc:
            raise ServiceClientError(f"Highlight request failed: {exc}", status_code=502) from exc

