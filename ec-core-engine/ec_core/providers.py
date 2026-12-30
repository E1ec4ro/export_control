from __future__ import annotations

from collections.abc import Mapping
import inspect
import json
import logging
import os
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from typing import Any, Protocol, Sequence

from .observability import OBSERVABILITY_LOGGER_NAME

_LOGGER = logging.getLogger(OBSERVABILITY_LOGGER_NAME)


def _log_llm_metrics(
    *,
    provider_name: str,
    model: str,
    prompt_eval_count: int,
    eval_count: int,
    duration_ms: float,
    status: str,
) -> None:
    _LOGGER.info(
        "LLM completion finished",
        extra={
            "event": "llm_complete",
            "provider": provider_name,
            "model": model,
            "prompt_eval_count": prompt_eval_count,
            "eval_count": eval_count,
            "duration_ms": duration_ms,
            "status": status,
        },
    )


class LLMProvider(Protocol):
    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        model: str,
        json_mode: bool = False,
        options: dict[str, Any] | None = None,
    ) -> str:
        pass


class OllamaProvider:
    def __init__(self, chat: Any | None = None, *, timeout: float | None = None, host: str | None = None):
        self._client = None
        self._clients: list[Any] = []
        self._rr_lock = threading.Lock()
        self._rr_index = 0
        if timeout is None:
            try:
                timeout = float(os.getenv("OLLAMA_TIMEOUT", "180") or 180)
            except (TypeError, ValueError):
                timeout = 180.0
        if chat is None:
            resolved_host = (host or os.getenv("EC_OLLAMA_HOSTS") or os.getenv("OLLAMA_HOST", "")).strip()
            hosts = [part.strip() for part in resolved_host.split(",") if part.strip()] if resolved_host else []
            if "," in os.getenv("OLLAMA_HOST", "") and hosts:
                os.environ["OLLAMA_HOST"] = hosts[0]
            import ollama
            if len(hosts) > 1:
                self._clients = [ollama.Client(host=item, timeout=timeout) for item in hosts]
                self._client = self._clients[0]
                chat = self._clients[0].chat
            elif len(hosts) == 1:
                self._client = ollama.Client(host=hosts[0], timeout=timeout)
                self._clients = [self._client]
                chat = self._client.chat
            else:
                self._client = ollama.Client(timeout=timeout)
                self._clients = [self._client]
                chat = self._client.chat
        self._chat = chat

    def close(self) -> None:
        targets = list(self._clients) if self._clients else ([self._client] if self._client is not None else [])
        for client in targets:
            closer = getattr(client, "close", None)
            if not callable(closer):
                closer = getattr(getattr(client, "_client", None), "close", None)
            if callable(closer):
                closer()
        self._clients = []
        self._client = None

    def _pick_client_and_chat(self) -> tuple[Any | None, Any]:
        if len(self._clients) > 1:
            with self._rr_lock:
                client = self._clients[self._rr_index % len(self._clients)]
                self._rr_index += 1
            return client, client.chat
        return self._client, self._chat

    def complete(self, messages, *, model, json_mode=False, options=None) -> str:
        started = time.monotonic()
        prompt_eval_count = 0
        eval_count = 0
        status = "ok"
        try:
            opts = dict(options or {})
            opts.pop("timeout", None)
            if "max_tokens" in opts and "num_predict" not in opts:
                opts["num_predict"] = opts.pop("max_tokens")
            request = {"model": model, "messages": list(messages), "options": opts}
            if json_mode:
                request["format"] = "json"
            max_attempts = max(1, len(self._clients) * 3 if len(self._clients) > 1 else len(self._clients))
            last_exc: Exception | None = None
            response = None
            for _ in range(max_attempts):
                active_client, active_chat = self._pick_client_and_chat()
                try:
                    transport = getattr(active_client, "_client", None)
                    probe_get = getattr(transport, "get", None)
                    if len(self._clients) > 1 and callable(probe_get):
                        probe_resp = probe_get("/api/ps", timeout=4.0)
                        raise_status = getattr(probe_resp, "raise_for_status", None)
                        if callable(raise_status):
                            raise_status()
                except Exception as exc:
                    last_exc = exc
                    if max_attempts == 1:
                        raise
                    continue
                try:
                    parameters = inspect.signature(active_chat).parameters.values()
                    supports_think = any(
                        parameter.name == "think" or parameter.kind == inspect.Parameter.VAR_KEYWORD
                        for parameter in parameters
                    )
                except (TypeError, ValueError):
                    supports_think = False
                try:
                    if supports_think:
                        response = active_chat(**request, think=False, stream=False)
                    else:
                        transport = getattr(active_client, "_client", None)
                        post = getattr(transport, "post", None)
                        if not callable(post):
                            raise RuntimeError("Installed Ollama client cannot disable thinking")
                        raw_response = post(
                            "/api/chat", json={**request, "think": False, "stream": False},
                        )
                        raw_response.raise_for_status()
                        response = raw_response.json()
                    break
                except Exception as exc:
                    last_exc = exc
                    if max_attempts == 1:
                        raise
            if response is None and last_exc is not None:
                raise last_exc
            prompt_eval_count = int(_field(response, "prompt_eval_count") or 0)
            eval_count = int(_field(response, "eval_count") or 0)
            message = _field(response, "message")
            return str(_field(message, "content") or "")
        except Exception:
            status = "error"
            raise
        finally:
            duration_ms = round((time.monotonic() - started) * 1000, 2)
            _log_llm_metrics(
                provider_name="ollama",
                model=model,
                prompt_eval_count=prompt_eval_count,
                eval_count=eval_count,
                duration_ms=duration_ms,
                status=status,
            )


def _field(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


class OpenAICompatibleProvider:
    def __init__(
        self,
        client: Any | None = None,
        *,
        api_key: str = "",
        base_url: str | None = None,
        default_timeout: float = 90,
    ):
        self._client = client
        self._default_timeout = default_timeout
        self._api_key = api_key
        self._base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        parsed = urlsplit(self._base_url)
        loopback_hosts = {"localhost", "127.0.0.1", "::1"}
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Invalid OpenAI-compatible base URL")
        if parsed.scheme != "https" and parsed.hostname not in loopback_hosts:
            raise ValueError("HTTPS is required for non-loopback LLM providers")

    def complete(self, messages, *, model, json_mode=False, options=None) -> str:
        started = time.monotonic()
        prompt_eval_count = 0
        eval_count = 0
        status = "ok"
        try:
            opts = dict(options or {})
            timeout = opts.pop("timeout", self._default_timeout)
            payload: dict[str, Any] = {
                "model": model,
                "messages": list(messages),
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            for key in ("temperature", "max_tokens", "top_p", "seed"):
                if key in opts:
                    payload[key] = opts[key]
            if self._client is not None:
                response = self._client.chat.completions.create(
                    **payload, timeout=timeout,
                )
                usage = getattr(response, "usage", None)
                if usage is not None:
                    prompt_eval_count = int(getattr(usage, "prompt_tokens", 0) or 0)
                    eval_count = int(getattr(usage, "completion_tokens", 0) or 0)
                choices = getattr(response, "choices", None) or []
                if not choices:
                    raise ValueError("LLM provider returned no choices")
                return str(choices[0].message.content or "")

            decoded = self._post_json(payload, timeout)
            usage = decoded.get("usage") if isinstance(decoded.get("usage"), dict) else {}
            prompt_eval_count = int(usage.get("prompt_tokens") or 0)
            eval_count = int(usage.get("completion_tokens") or 0)
            return self._content(decoded)
        except Exception:
            status = "error"
            raise
        finally:
            duration_ms = round((time.monotonic() - started) * 1000, 2)
            _log_llm_metrics(
                provider_name="openai_compatible",
                model=model,
                prompt_eval_count=prompt_eval_count,
                eval_count=eval_count,
                duration_ms=duration_ms,
                status=status,
            )

    def _post_json(self, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        if not self._api_key:
            raise ValueError("An API key is required for the HTTP provider")
        path = urlsplit(self._base_url).path.rstrip("/")
        endpoint = self._base_url if path.endswith("/chat/completions") else (
            self._base_url + "/chat/completions"
        )
        http_request = Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(http_request, timeout=float(timeout)) as response:
                decoded = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError(
                f"LLM provider HTTP request failed with status {exc.code}"
            ) from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise RuntimeError("LLM provider request failed") from None
        if not isinstance(decoded, dict):
            raise ValueError("LLM provider returned an invalid response")
        return decoded

    @staticmethod
    def _content(decoded: dict[str, Any]) -> str:
        choices = decoded.get("choices") if isinstance(decoded, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("LLM provider returned no choices")
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        return str(content or "")


class OpenAICompatibleClient:
    def __init__(self, *, api_key: str, base_url: str, default_timeout: float = 90):
        self._provider = OpenAICompatibleProvider(
            api_key=api_key, base_url=base_url, default_timeout=default_timeout,
        )
        self.chat = SimpleNamespace(completions=self)

    def create(self, **request: Any) -> Any:
        timeout = request.pop("timeout", self._provider._default_timeout)
        response = self._provider._post_json(request, timeout)
        raw_choices = response.get("choices")
        if not isinstance(raw_choices, list):
            raw_choices = []
        choices = []
        for row in raw_choices:
            if not isinstance(row, dict):
                continue
            message = row.get("message")
            content = (
                self._provider._content({"choices": [row]})
                if isinstance(message, dict) else ""
            )
            choices.append(SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=row.get("finish_reason"),
            ))
        usage = response.get("usage") if isinstance(response.get("usage"), dict) else {}
        return SimpleNamespace(
            choices=choices,
            usage=SimpleNamespace(
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                cost_rub=float(usage.get("cost_rub") or 0),
            ),
        )
