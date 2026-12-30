import hashlib
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ec_core import legal_sources
from ec_core.api import create_server, engine_from_environment
from ec_core.contracts import AnalysisRequest
from ec_core.engine import ExportControlEngine, apply_fstec_order_logic
from ec_core.policy_store import PackedPolicyStore, resolve_data_dir, sign_manifest


class HardeningAndEngineTests(unittest.TestCase):
    def test_legal_sources_rejects_traversal_and_absolute_paths(self):
        self.assertRegex("custom_doc-1.txt", legal_sources._SAFE_DOC_FILENAME_RE)
        for bad in ("../secret.txt", "..\\secret.txt", "/etc/passwd", "C:\\temp\\a.txt", "bad.rtf", "sub/a.txt"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    legal_sources._resolve_safe_data_path(bad)

    def test_legal_sources_atomic_save_and_thread_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources_path = Path(tmp) / "legal_sources.json"
            sources_path.write_text('{"schema_version": 1, "sources": []}', encoding="utf-8")
            with patch.object(legal_sources, "_LEGAL_SOURCES_PATH", str(sources_path)):
                errors = []

                def worker(idx: int):
                    try:
                        legal_sources.add_normative_doc(
                            f"DOC-{idx}",
                            f"Title {idx}",
                            filename=f"doc_{idx}.txt",
                            file_content=f"content {idx}",
                        )
                    except Exception as exc:
                        errors.append(exc)

                threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

                self.assertEqual(errors, [])
                docs = legal_sources.get_normative_docs()
                self.assertEqual(len(docs), 6)
                for idx in range(6):
                    self.assertTrue((Path(tmp) / f"doc_{idx}.txt").is_file())

    def test_packed_policy_store_verifies_ed25519_signature(self):
        private_key = Ed25519PrivateKey.generate()
        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")

        with tempfile.TemporaryDirectory() as tmp:
            pack_path = Path(tmp) / "policy.pack"
            payload = b'{"rules": [1, 2]}'
            manifest = {
                "format_version": 1,
                "policy_version": "2026.12",
                "build_date": "2026-12-24T00:00:00+00:00",
                "source_revision": "rev1",
                "signature": None,
                "files": {"rules.json": {"sha256": hashlib.sha256(payload).hexdigest()}},
            }
            manifest["signature"] = sign_manifest(manifest, private_pem)
            with zipfile.ZipFile(pack_path, "w") as archive:
                archive.writestr("manifest.json", json.dumps(manifest))
                archive.writestr("rules.json", payload)

            store = PackedPolicyStore(pack_path, public_key_pem=public_pem)
            self.assertEqual(store.read_json("rules.json"), {"rules": [1, 2]})

            with patch.dict("os.environ", {"EC_POLICY_PUBLIC_KEY": public_pem}):
                store_env = PackedPolicyStore(pack_path)
                self.assertEqual(store_env.read_json("rules.json"), {"rules": [1, 2]})

            tampered = dict(manifest)
            tampered["policy_version"] = "9999.01"
            tampered_path = Path(tmp) / "tampered.pack"
            with zipfile.ZipFile(tampered_path, "w") as archive:
                archive.writestr("manifest.json", json.dumps(tampered))
                archive.writestr("rules.json", payload)
            with self.assertRaises(ValueError):
                PackedPolicyStore(tampered_path, public_key_pem=public_pem)

            unsigned = dict(manifest, signature=None)
            unsigned_path = Path(tmp) / "unsigned.pack"
            with zipfile.ZipFile(unsigned_path, "w") as archive:
                archive.writestr("manifest.json", json.dumps(unsigned))
                archive.writestr("rules.json", payload)
            with self.assertRaises(ValueError):
                PackedPolicyStore(unsigned_path, public_key_pem=public_pem)

    def test_resolve_data_dir_prefers_env_var(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict("os.environ", {"EC_POLICY_DATA_DIR": tmp}):
                self.assertEqual(resolve_data_dir(), Path(tmp))

    def test_engine_progress_callback_ferrozond_tnved_and_verdict(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, _name):
                raise FileNotFoundError("not needed")

        class FerroProvider:
            def complete(self, messages, *, model, json_mode=False, options=None):
                return json.dumps({"export_control": [{
                    "term": "феррозонд",
                    "clause": "Постановление №1299, позиция 6.1.6.1.3",
                    "status": "Требует уточнения",
                    "tnved_hint": "",
                }]}, ensure_ascii=False)

        events = []
        result = ExportControlEngine(
            PolicyStore(),
            llm_provider=FerroProvider(),
            llm_model="test-model",
        ).analyze(
            AnalysisRequest("Разработан феррозонд (fluxgate magnetometer) для магнитных измерений."),
            progress_cb=lambda p, s, m: events.append((p, s, m)),
        )
        self.assertTrue(events)
        self.assertEqual(events[-1][0], 100)
        self.assertEqual(events[-1][1], "done")
        self.assertIn(result.metadata["risk_level"], ("Средний", "Высокий"))
        self.assertTrue(result.metadata["verdict"])
        ferro_items = [x for x in result.export_control if "феррозонд" in x.get("term", "").lower() or "fluxgate" in x.get("term", "").lower()]
        self.assertTrue(ferro_items)
        for item in ferro_items:
            self.assertEqual(item["tnved_hint"], "9015809300")
            self.assertTrue(item.get("recommendation"))
            self.assertTrue(item.get("expert_recommendation"))

    def test_apply_fstec_order_logic_fills_defaults_without_overwriting_unverified(self):
        verified_item = {"term": "SCADA", "status": "Контролируется", "reason": "КИИ защита", "citation_verified": True}
        unverified_item = {"term": "ПЛК", "status": "Требует уточнения", "clause": "", "citation_verified": False}
        out = apply_fstec_order_logic([verified_item, unverified_item], "КИИ")
        self.assertIn("Приказ ФСТЭК России №31", out[0]["clause"])
        self.assertTrue(out[0]["recommendation"])
        self.assertTrue(out[0]["violator_categories"])
        self.assertEqual(out[1]["clause"], "")

    def test_api_trace_headers_and_engine_from_environment_ollama_host(self):
        class FakeEngine:
            policy_store = None

            def analyze(self, _req):
                from ec_core.contracts import AnalysisResult
                from ec_core.observability import get_trace_context

                ctx = get_trace_context()
                return AnalysisResult(metadata={
                    "trace_seen": ctx,
                    "fundamental_assessment": {"status": "not_configured"},
                })

        from urllib.request import Request, urlopen

        server = create_server("127.0.0.1", 0, engine=FakeEngine(), token="tok")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            req = Request(
                f"http://127.0.0.1:{server.server_port}/v1/analyze",
                data=json.dumps({"text": "sample"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer tok",
                    "X-Request-ID": "req-abc",
                    "X-Job-ID": "job-xyz",
                },
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.headers.get("X-Request-ID"), "req-abc")
                self.assertEqual(resp.headers.get("X-Job-ID"), "job-xyz")
                body = json.loads(resp.read())
            self.assertEqual(body["metadata"]["trace_seen"]["request_id"], "req-abc")
            self.assertEqual(body["metadata"]["trace_seen"]["job_id"], "job-xyz")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        with patch.dict("os.environ", {
            "EC_CORE_LOCAL_MODEL": "gemma4:e4b",
            "OLLAMA_HOST": "http://ollama:11434",
        }, clear=True):
            with patch("ec_core.api.OllamaProvider") as mock_ollama:
                engine = engine_from_environment()
                mock_ollama.assert_called_once_with(host="http://ollama:11434")
                self.assertEqual(engine.local_llm_model, "gemma4:e4b")

    def test_engine_honors_model_prompt_content_and_metadata_overrides(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, _name):
                raise FileNotFoundError("not needed")

        class RecordingLocalProvider:
            def __init__(self):
                self.calls = []

            def complete(self, messages, *, model, json_mode=False, options=None):
                prompt = messages[0]["content"]
                self.calls.append((model, prompt))
                if "is_fundamental" in prompt:
                    return json.dumps({
                        "is_fundamental": False,
                        "reason": "Прикладное исследование",
                        "evidence_excerpt": "В работе разработан новый датчик давления.",
                    }, ensure_ascii=False)
                if "locations" in prompt:
                    return json.dumps({"locations": ["Магнитогорск"]}, ensure_ascii=False)
                return json.dumps({"keywords": ["датчик давления"]}, ensure_ascii=False)

        text = (
            "СТАРЫЙ ЗАГОЛОВОК ИЗ ТЕКСТА\n"
            "Сидоров С.С.\n"
            "Неизвестный институт\n"
            "В работе разработан новый датчик давления в г. Магнитогорск.\n"
        )
        local_provider = RecordingLocalProvider()
        engine = ExportControlEngine(
            PolicyStore(),
            local_llm_provider=local_provider,
            local_llm_model="default-local-model",
        )
        result = engine.analyze(AnalysisRequest(
            text,
            document_metadata={
                "filename": "article.pdf",
                "title": "Ручной заголовок из справки",
                "authors": ["Иванов И.И.", "Петров П.П."],
                "affiliation": "ФГБОУ ВО «МГТУ им. Г.И. Носова»",
            },
            options={
                "model": "override-model:latest",
                "prompt_content": "CUSTOM_EXPERT_PROMPT_PREFIX",
            },
        ))
        self.assertTrue(local_provider.calls)
        self.assertTrue(all(model == "override-model:latest" for model, _ in local_provider.calls))
        kw_prompts = [p for _, p in local_provider.calls if "Текст фрагмента:" in p]
        self.assertTrue(kw_prompts)
        self.assertTrue(all(p.startswith("CUSTOM_EXPERT_PROMPT_PREFIX") for p in kw_prompts))
        self.assertEqual(result.title, "Ручной заголовок из справки")
        self.assertEqual(result.authors, "Иванов И.И.; Петров П.П.")
        self.assertEqual(result.affiliation, "ФГБОУ ВО «МГТУ им. Г.И. Носова»")
        self.assertEqual(result.metadata["model"], "override-model:latest")

        local_provider.calls.clear()
        result_fallback = engine.analyze(AnalysisRequest(
            text,
            document_metadata={"authors": "Единственный Автор"},
            options={"model": "   "},
        ))
        self.assertTrue(local_provider.calls)
        self.assertTrue(all(model == "default-local-model" for model, _ in local_provider.calls))
        self.assertEqual(result_fallback.authors, "Единственный Автор")
        self.assertEqual(result_fallback.metadata["model"], "default-local-model")

    def test_engine_honors_manual_keywords_in_tnved_and_screening(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, _name):
                raise FileNotFoundError("not needed")

        result = ExportControlEngine(PolicyStore()).analyze(AnalysisRequest(
            "Статья посвящена анализу производственного участка.",
            options={"manual_keywords": ["центробежный насос", "бериллий"]},
        ))
        self.assertIn("центробежный насос", result.keywords)
        self.assertIn("бериллий", result.keywords)
        self.assertEqual(result.metadata["manual_keywords"], ["центробежный насос", "бериллий"])
        self.assertTrue(any(str(item.get("code", "")).startswith("8413") for item in result.tnved))
        self.assertTrue(any("берилли" in str(item.get("term", "")).lower() for item in result.candidates))

    def test_engine_honors_software_tech_mode_in_fstec_and_prompts(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, filename):
                if "N 31 " in filename or "N 239 " in filename:
                    return br"{\rtf1\ansi 13.1.2 Software source code protection requirements.\par}"
                return br"{\rtf1\ansi unrelated.\par}"

        class RecordingLocalProvider:
            def __init__(self):
                self.prompts = []

            def complete(self, messages, *, model, json_mode=False, options=None):
                self.prompts.append(messages[0]["content"])
                if "is_fundamental" in messages[0]["content"]:
                    return json.dumps({
                        "is_fundamental": False,
                        "reason": "ПО",
                        "evidence_excerpt": "Разработано программное обеспечение и исходный код.",
                    }, ensure_ascii=False)
                if "locations" in messages[0]["content"]:
                    return json.dumps({"locations": []}, ensure_ascii=False)
                return json.dumps({"keywords": ["программное обеспечение"]}, ensure_ascii=False)

        local_provider = RecordingLocalProvider()
        text = "Разработано программное обеспечение и исходный код модуля протокола Modbus."
        result = ExportControlEngine(
            PolicyStore(),
            local_llm_provider=local_provider,
            local_llm_model="gemma4:e4b",
        ).analyze(AnalysisRequest(
            text,
            options={"software_tech_mode": True},
        ))
        self.assertTrue(result.metadata["software_tech_mode"])
        self.assertTrue(result.to_web_report_dict()["software_tech_mode"])
        fstec_terms = {c["term"] for c in result.fstec_candidates}
        self.assertTrue(fstec_terms & {"программное обеспечение", "исходный код", "протокол связи"})
        kw_prompts = [p for p in local_provider.prompts if "Текст фрагмента:" in p]
        self.assertTrue(any("4D" in p or "Списки 4, 5" in p for p in kw_prompts))

        forced_logic = apply_fstec_order_logic(
            [{"term": "программное обеспечение", "status": "Требует уточнения", "citation_verified": True}],
            "ДРУГОЕ",
            force_fstec_mode=True,
        )
        self.assertIn("Приказ ФСТЭК России", forced_logic[0]["clause"])

    def test_engine_recalculate_only_skips_llm_loops_and_recalculates(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, _name):
                raise FileNotFoundError("not needed")

        class FailIfCalledProvider:
            def complete(self, *args, **kwargs):
                raise AssertionError("LLM must not be called in recalculate_only mode")

        existing = {
            "title": "Сохранённый заголовок",
            "authors": "Сохранённый Автор",
            "affiliation": "Сохранённая Организация",
            "keywords": ["феррозонд"],
            "export_control": [{
                "term": "феррозонд",
                "clause": "Постановление №1299, позиция 6.1.6.1.3",
                "status": "Требует уточнения",
                "tnved_hint": "",
            }],
            "fstec_analysis": [{
                "term": "SCADA",
                "status": "Контролируется",
                "citation_verified": True,
            }],
            "metadata": {
                "fundamental_assessment": {
                    "is_fundamental": False,
                    "reason": "Прикладная работа",
                    "evidence_excerpt": "феррозонд",
                    "status": "complete",
                }
            },
        }
        result = ExportControlEngine(
            PolicyStore(),
            llm_provider=FailIfCalledProvider(),
            llm_model="ext-model",
            local_llm_provider=FailIfCalledProvider(),
            local_llm_model="loc-model",
        ).analyze(AnalysisRequest(
            "Разработан феррозонд для магнитных измерений на объекте КИИ с SCADA.",
            options={
                "recalculate_only": True,
                "existing_result": existing,
                "manual_keywords": ["центробежный насос"],
            },
        ))
        self.assertEqual(result.title, "Сохранённый заголовок")
        self.assertEqual(result.authors, "Сохранённый Автор")
        self.assertEqual(result.affiliation, "Сохранённая Организация")
        self.assertIn("феррозонд", result.keywords)
        self.assertIn("центробежный насос", result.keywords)
        self.assertTrue(any(str(item.get("code", "")).startswith("8413") for item in result.tnved))
        self.assertTrue(any(str(item.get("code", "")).startswith("9015") for item in result.tnved))
        self.assertTrue(str(result.export_control[0]["tnved_hint"]).startswith("9015"))
        self.assertTrue(result.export_control[0]["control_link_verified"])
        self.assertIn("Приказ ФСТЭК России", result.fstec_analysis[0]["clause"])

    def test_api_http11_chunked_streaming_yields_progress_and_result(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, _name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, _name):
                raise FileNotFoundError("not needed")

        import requests
        from urllib.request import Request, urlopen

        server = create_server(
            "127.0.0.1", 0, engine=ExportControlEngine(PolicyStore()), token="stream-tok",
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/v1/analyze?stream=1"
        try:
            req = Request(
                url,
                data=json.dumps({"text": "Бериллиевый сплав содержит 3% бериллия."}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer stream-tok",
                },
                method="POST",
            )
            with urlopen(req, timeout=15) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.version, 11)
                self.assertEqual((resp.headers.get("Transfer-Encoding") or "").lower(), "chunked")
                raw_lines = [line.decode("utf-8").strip() for line in resp.read().splitlines() if line.strip()]
            events_urllib = [json.loads(line) for line in raw_lines]
            self.assertTrue(any(ev.get("type") == "progress" for ev in events_urllib))
            result_events = [ev for ev in events_urllib if ev.get("type") == "result"]
            self.assertEqual(len(result_events), 1)
            self.assertTrue(result_events[0]["result"]["candidates"])

            with requests.post(
                url,
                json={"text": "Бериллиевый сплав содержит 3% бериллия."},
                headers={"Authorization": "Bearer stream-tok"},
                stream=True,
                timeout=15,
            ) as r:
                self.assertEqual(r.status_code, 200)
                self.assertEqual((r.headers.get("Transfer-Encoding") or "").lower(), "chunked")
                events_req = [
                    json.loads(line)
                    for line in r.iter_lines(decode_unicode=True)
                    if line and line.strip()
                ]
            self.assertTrue(any(ev.get("type") == "progress" for ev in events_req))
            self.assertEqual(events_req[-1]["type"], "result")
            self.assertEqual(events_req[-1]["result"]["risk_level"], "Средний")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
