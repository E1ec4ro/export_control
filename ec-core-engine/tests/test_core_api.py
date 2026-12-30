import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from ec_core.api import create_server, engine_from_environment
from ec_core.contracts import AnalysisResult
from ec_core.engine import ExportControlEngine
from ec_core.providers import OpenAICompatibleProvider


class FakeEngine:
    policy_store = None

    def analyze(self, request):
        return AnalysisResult(
            author_keywords=["БПЛА"],
            candidates=[{"term": request.text}],
            fstec_evidence=[{
                "term": "сервер",
                "orders": [{"order_name": "Приказ ФСТЭК №17"}],
            }],
            warnings=["needs_review"],
            tnved=[{"code": "8806", "description": "Беспилотные летательные аппараты"}],
            metadata={
                "is_fundamental": None,
                "fundamental_reason": "",
                "fundamental_assessment": {
                    "status": "not_configured", "evidence_excerpt": "",
                },
                "state_secret_hits": [],
                "keywords_llm_status": "not_configured",
            },
        )


class CoreAPITests(unittest.TestCase):
    def setUp(self):
        self.server = create_server("127.0.0.1", 0, engine=FakeEngine(), token="test-secret")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, *, method="GET", payload=None, token=None):
        headers = {}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(self.base + path, data=body, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=2)
        except HTTPError as exc:
            response = exc
        return response.code, json.loads(response.read())

    def test_health_and_version_are_available(self):
        self.assertEqual(self.request("/v1/health"), (200, {"status": "ok"}))
        status, version = self.request("/v1/version")
        self.assertEqual(status, 200)
        self.assertIn("core_version", version)
        self.assertIn("policy_version", version)

    def test_diagnostics_are_authenticated_and_do_not_expose_sources(self):
        self.assertEqual(self.request("/v1/diagnostics")[0], 401)
        status, result = self.request("/v1/diagnostics", token="test-secret")
        self.assertEqual(status, 200)
        self.assertEqual(result["health"]["core"], "ok")
        self.assertNotIn("policy data", json.dumps(result).lower())
        self.assertNotIn("prompt", json.dumps(result).lower())

    def test_analysis_requires_token_and_returns_contract(self):
        payload = {"text": "article", "document_metadata": {"name": "fixture.txt"}}
        self.assertEqual(self.request("/v1/analyze", method="POST", payload=payload)[0], 401)
        status, result = self.request(
            "/v1/analyze", method="POST", payload=payload, token="test-secret",
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["candidates"], [{"term": "article"}])
        self.assertEqual(result["export_control_candidates"], result["candidates"])
        self.assertEqual(result["article_keywords"], ["БПЛА"])
        self.assertEqual(result["tn_ved_codes"], result["tnved"])
        self.assertIsNone(result["is_fundamental_science"])
        self.assertEqual(result["fundamental_status"], "not_configured")
        self.assertEqual(result["keyword_extraction_status"], "not_configured")
        self.assertEqual(result["warning"], "needs_review")
        self.assertEqual(result["applied_order"], "Приказ ФСТЭК №17")
        self.assertIsNone(result["risk_level"])

    def test_invalid_shape_and_private_routes_are_rejected(self):
        self.assertEqual(self.request("/prompts")[0], 404)
        status, result = self.request(
            "/v1/analyze", method="POST", payload={"text": 123}, token="test-secret",
        )
        self.assertEqual(status, 422)
        self.assertEqual(result["error"], "text_must_be_a_string")

    def test_real_engine_endpoint_runs_without_ollama_or_external_api(self):
        server = create_server("127.0.0.1", 0, engine=ExportControlEngine(), token="core-token")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            request = Request(
                f"http://127.0.0.1:{server.server_port}/v1/analyze",
                data=json.dumps({"text": "Бериллиевый сплав содержит 3% бериллия."}).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer core-token",
                },
                method="POST",
            )
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read())
            self.assertTrue(result["candidates"])
            self.assertEqual(result["metadata"]["llm_status"], "not_configured")
            self.assertIsNone(result["metadata"]["is_fundamental"])
            self.assertEqual(
                result["metadata"]["fundamental_assessment"]["status"],
                "not_configured",
            )
            self.assertEqual(
                result["metadata"]["candidate_count"], len(result["candidates"]),
            )
            self.assertTrue({
                "title", "authors", "affiliation", "author_keywords", "keywords",
                "locations", "verified_topics", "undesirable_orgs",
                "foreign_agents", "export_categories", "fstec_analysis",
            } <= result.keys())
            self.assertEqual(result["metadata"]["keywords_llm_status"], "not_configured")
            self.assertEqual(result["tn_ved_codes"], result["tnved"])
            self.assertEqual(result["export_control_candidates"], result["candidates"])
            self.assertEqual(result["keyword_extraction_status"], "not_configured")
            self.assertEqual(result["fundamental_status"], "not_configured")
            self.assertIsNone(result["is_fundamental_science"])
            self.assertEqual(result["risk_level"], "Средний")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_environment_configures_sdk_free_openai_compatible_provider(self):
        values = {
            "EC_CORE_LLM_API_KEY": "test-secret",
            "EC_CORE_LLM_MODEL": "gemini-compatible-model",
            "EC_CORE_LLM_BASE_URL": "https://llm.example/v1",
            "EC_CORE_LOCAL_MODEL": "",
        }
        with patch.dict("os.environ", values, clear=True):
            engine = engine_from_environment()
        self.assertIsInstance(engine.llm_provider, OpenAICompatibleProvider)
        self.assertEqual(engine.llm_model, "gemini-compatible-model")
        self.assertIsNone(engine.local_llm_provider)


if __name__ == "__main__":
    unittest.main()
