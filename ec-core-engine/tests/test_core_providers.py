import unittest
from unittest.mock import Mock
import json
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from ec_core.providers import (
    OllamaProvider,
    OpenAICompatibleClient,
    OpenAICompatibleProvider,
)


class OllamaProviderTests(unittest.TestCase):
    def test_passes_think_false_to_supported_client(self):
        calls = []

        def chat(*, model, messages, options, think, stream, format=None):
            calls.append({'think': think, 'stream': stream, 'format': format})
            return {'message': {'content': 'ok'}}

        provider = OllamaProvider(chat=chat)
        self.assertEqual(provider.complete([], model='test'), 'ok')
        self.assertEqual(calls, [{'think': False, 'stream': False, 'format': None}])

    def test_legacy_sdk_uses_configured_transport_for_think_flag(self):
        response = Mock()
        response.json.return_value = {'message': {'content': 'ok'}}
        transport = Mock()
        transport.post.return_value = response
        client = SimpleNamespace(
            chat=lambda model, messages=None, tools=None, stream=False,
                        format=None, options=None, keep_alive=None: None,
            _client=transport,
        )
        with patch.dict('sys.modules', {'ollama': SimpleNamespace(Client=lambda **_: client)}):
            provider = OllamaProvider()
        self.assertEqual(provider.complete([], model='test'), 'ok')
        self.assertFalse(transport.post.call_args.kwargs['json']['think'])
        self.assertFalse(transport.post.call_args.kwargs['json']['stream'])
        self.assertEqual(transport.post.call_args.args, ('/api/chat',))

    def test_close_supports_current_sdk_nested_http_client(self):
        provider = OllamaProvider(chat=lambda **_: None)
        transport = Mock()
        provider._client = SimpleNamespace(_client=transport)
        provider.close()
        transport.close.assert_called_once_with()
        self.assertIsNone(provider._client)

    def test_timeout_is_not_sent_as_a_generation_option(self):
        calls = []

        def chat(**kwargs):
            calls.append(kwargs)
            return {"message": {"content": "answer"}}

        provider = OllamaProvider(chat=chat)
        provider.complete(
            [{"role": "user", "content": "text"}], model="test",
            options={"temperature": 0, "timeout": 45, "max_tokens": 800},
        )
        self.assertEqual(calls[0]["options"], {"temperature": 0, "num_predict": 800})

    def test_accepts_sdk_object_response(self):
        provider = OllamaProvider(chat=lambda **_: SimpleNamespace(
            message=SimpleNamespace(content='{"ok": true}'),
        ))
        self.assertEqual(provider.complete(
            [{"role": "user", "content": "json"}],
            model="test", json_mode=True,
        ), '{"ok": true}')

    def test_accepts_mapping_response(self):
        provider = OllamaProvider(chat=lambda **_: {
            "message": {"content": "answer"},
        })
        self.assertEqual(provider.complete(
            [{"role": "user", "content": "text"}], model="test",
        ), "answer")

    def test_comma_separated_hosts_round_robin_across_cluster_nodes(self):
        hosts_created = []
        calls = []

        class FakeClient:
            def __init__(self, *, host=None, timeout=180):
                hosts_created.append(host)
                self._host = host
                self._closed = False

            def chat(self, model, messages=None, stream=False, format=None, options=None, think=False):
                calls.append(self._host)
                return {"message": {"content": self._host}}

            def close(self):
                self._closed = True

        with patch.dict("sys.modules", {"ollama": SimpleNamespace(Client=FakeClient)}):
            with patch.dict("os.environ", {"OLLAMA_HOST": "http://192.168.21.85:31434,http://192.168.21.87:31434"}):
                provider = OllamaProvider(host="http://192.168.21.85:31434, http://192.168.21.87:31434, http://192.168.21.94:31434")
                import os
                self.assertEqual(os.environ["OLLAMA_HOST"], "http://192.168.21.85:31434")

        self.assertEqual(
            hosts_created,
            ["http://192.168.21.85:31434", "http://192.168.21.87:31434", "http://192.168.21.94:31434"],
        )
        outs = [provider.complete([{"role": "user", "content": "hi"}], model="qwen2.5:7b") for _ in range(4)]
        self.assertEqual(
            outs,
            [
                "http://192.168.21.85:31434",
                "http://192.168.21.87:31434",
                "http://192.168.21.94:31434",
                "http://192.168.21.85:31434",
            ],
        )
        provider.close()

    def test_multi_host_retries_next_node_on_transient_500_or_timeout(self):
        attempts = []
        probed = []

        class FlakyClient:
            def __init__(self, *, host=None, timeout=180):
                self._host = host
                self._timeout = timeout
                self._client = self

            def get(self, path, timeout=None):
                probed.append((self._host, path, timeout))
                if self._host.endswith(".85:31434"):
                    raise TimeoutError("ps timeout")
                return SimpleNamespace(raise_for_status=lambda: None)

            def chat(self, model, messages=None, stream=False, format=None, options=None, think=False):
                attempts.append((self._host, self._timeout))
                if self._host.endswith(".87:31434"):
                    raise RuntimeError("HTTP 500 Internal Server Error")
                return {"message": {"content": f"ok:{self._host}"}}

        with patch.dict("sys.modules", {"ollama": SimpleNamespace(Client=FlakyClient)}):
            provider = OllamaProvider(host="http://192.168.21.85:31434,http://192.168.21.87:31434,http://192.168.21.94:31434")
            out = provider.complete([{"role": "user", "content": "hi"}], model="gemma2:9b")
        self.assertEqual(out, "ok:http://192.168.21.94:31434")
        self.assertEqual(probed, [
            ("http://192.168.21.85:31434", "/api/ps", 4.0),
            ("http://192.168.21.87:31434", "/api/ps", 4.0),
            ("http://192.168.21.94:31434", "/api/ps", 4.0),
        ])
        self.assertEqual([h for h, _ in attempts], ["http://192.168.21.87:31434", "http://192.168.21.94:31434"])
        self.assertGreaterEqual(attempts[0][1], 180)


class OpenAICompatibleProviderTests(unittest.TestCase):
    def test_stdlib_http_mode_sends_compatible_request(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["headers"] = {key.lower(): value for key, value in request.header_items()}
            seen["body"] = json.loads(request.data.decode("utf-8"))
            seen["timeout"] = timeout
            return BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

        provider = OpenAICompatibleProvider(
            api_key="test-secret", base_url="https://llm.example/v1",
        )
        with patch("ec_core.providers.urlopen", side_effect=fake_urlopen):
            result = provider.complete(
                [{"role": "user", "content": "hello"}], model="test-model",
                json_mode=True,
                options={"temperature": 0, "max_tokens": 64, "timeout": 12},
            )

        self.assertEqual(result, "ok")
        self.assertEqual(seen["url"], "https://llm.example/v1/chat/completions")
        self.assertEqual(seen["headers"]["authorization"], "Bearer test-secret")
        self.assertEqual(seen["timeout"], 12)
        self.assertEqual(seen["body"]["response_format"], {"type": "json_object"})
        self.assertEqual(seen["body"]["max_tokens"], 64)

    def test_http_errors_do_not_echo_credentials_or_response_body(self):
        from urllib.error import HTTPError

        response = HTTPError(
            "https://llm.example/v1/chat/completions", 403, "denied",
            hdrs=None, fp=BytesIO(b"secret provider response"),
        )
        provider = OpenAICompatibleProvider(
            api_key="test-secret", base_url="https://llm.example/v1",
        )
        with patch("ec_core.providers.urlopen", side_effect=response):
            with self.assertRaisesRegex(RuntimeError, "status 403") as raised:
                provider.complete([], model="test-model")
        self.assertNotIn("test-secret", str(raised.exception))
        self.assertNotIn("secret provider response", str(raised.exception))

    def test_rejects_invalid_base_url(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(api_key="secret", base_url="file:///etc/passwd")
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            OpenAICompatibleProvider(
                api_key="secret", base_url="http://llm.example/v1",
            )


class OpenAICompatibleClientTests(unittest.TestCase):
    def test_legacy_completions_interface_preserves_usage(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["body"] = json.loads(request.data.decode("utf-8"))
            seen["timeout"] = timeout
            return BytesIO(
                b'{"choices":[{"message":{"content":"report"}}],'
                b'"usage":{"prompt_tokens":12,"completion_tokens":5,"total_tokens":17}}'
            )

        client = OpenAICompatibleClient(
            api_key="test-secret", base_url="https://llm.example/v1",
        )
        with patch("ec_core.providers.urlopen", side_effect=fake_urlopen):
            response = client.chat.completions.create(
                messages=[{"role": "user", "content": "article fragment"}],
                model="test-model", max_tokens=800,
                reasoning={"effort": "low"}, timeout=30,
            )

        self.assertEqual(response.choices[0].message.content, "report")
        self.assertEqual(response.usage.prompt_tokens, 12)
        self.assertEqual(response.usage.completion_tokens, 5)
        self.assertEqual(seen["timeout"], 30)
        self.assertEqual(seen["body"]["max_tokens"], 800)
        self.assertEqual(seen["body"]["reasoning"], {"effort": "low"})


if __name__ == "__main__":
    unittest.main()
