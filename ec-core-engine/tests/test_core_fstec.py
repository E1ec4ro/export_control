import unittest
import json

from ec_core.contracts import AnalysisRequest
from ec_core.engine import ExportControlEngine
from ec_core.fstec import (
    FSTECService,
    article_has_it_ot,
    build_isolated_fstec_prompt,
    build_order_evidence,
    extract_it_ot_candidates,
    is_fstec_it_ot_candidate,
)


class CoreFSTECTests(unittest.TestCase):
    def setUp(self):
        self.dictionary = {
            "categories": [{
                "id": "IT",
                "name": "IT/OT",
                "description": "Тестовая категория",
                "keywords": ["межсетевой экран"],
            }],
            "specific_terms": ["SCADA"],
            "patterns": [r"AES[- ]?256"],
        }

    def test_scanner_works_from_injected_dictionary_without_flask(self):
        scanner = FSTECService(dictionary_data=self.dictionary)
        text = "На объекте КИИ установлена SCADA, межсетевой экран и AES-256."
        terms = {item["term"] for item in scanner.scan_text(text)}
        self.assertEqual(terms, {"SCADA", "межсетевой экран", "AES-256"})

    def test_strict_it_ot_gate_excludes_physical_materials(self):
        physical = "Бериллиевый сплав содержит 3% бериллия; изучены насосы и металлургия."
        self.assertFalse(article_has_it_ot(physical))
        self.assertEqual(extract_it_ot_candidates(physical), [])

    def test_it_ot_candidates_are_occurrence_anchored_and_specific(self):
        text = (
            "В исследовании сравниваются сплавы. На объекте КИИ работает SCADA, "
            "ПЛК передает данные по промышленной сети с шифрованием AES-256."
        )
        candidates = extract_it_ot_candidates(text)
        terms = {item["term"] for item in candidates}
        self.assertTrue({"SCADA", "КИИ", "шифрование"} <= terms)
        self.assertTrue(all(item["context"] and item["position"] >= 0 for item in candidates))
        self.assertTrue(all(is_fstec_it_ot_candidate(item) for item in candidates))

    def test_order_evidence_is_literal_and_never_invents_missing_clause(self):
        class PolicyStore:
            def read_bytes(self, filename):
                if "N 31 " in filename:
                    return br"{\rtf1\ansi \b SCADA\b0 systems must be protected.\par}"
                return br"{\rtf1\ansi unrelated normative text.\par}"

        candidates = [
            {"term": "SCADA", "context": "SCADA контролирует процесс."},
            {"term": "ПЛК", "context": "ПЛК упоминается в статье."},
        ]
        evidence = build_order_evidence(candidates, PolicyStore())
        scada_orders = evidence[0]["orders"]
        self.assertTrue(any(item["order"] == "31" for item in scada_orders))
        self.assertTrue(all(item["source"] == "policy_store_literal_match" for item in scada_orders))
        self.assertEqual(evidence[1]["orders"], [])

    def test_fstec_model_citation_and_quote_are_verified_against_source(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, filename):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, filename):
                if "N 31 " in filename:
                    return br"{\rtf1\ansi 13.1.2 SCADA systems must be protected.\par}"
                return br"{\rtf1\ansi unrelated requirements.\par}"

        class FakeProvider:
            def complete(self, messages, *, model, json_mode=False, options=None):
                return json.dumps({"fstec_analysis": [{
                    "term": "hallucinated",
                    "status": "Контролируется",
                    "reason": "Проверить применение требования.",
                    "clause": "Приказ ФСТЭК №31, п.13.1.2",
                    "evidence_excerpt": "13.1.2 SCADA systems must be protected.",
                    "violator_categories": ["Н2", "Н9"],
                }]})

        result = ExportControlEngine(
            PolicyStore(), llm_provider=FakeProvider(), llm_model="test",
        ).analyze(AnalysisRequest("SCADA контролирует промышленный процесс."))
        self.assertEqual(result.metadata["fstec_llm_status"], "complete")
        item = result.fstec_analysis[0]
        self.assertEqual(item["term"], "SCADA")
        self.assertEqual(item["violator_categories"], ["Н2"])
        self.assertTrue(item["citation_verified"])

        prompt = build_isolated_fstec_prompt(result.fstec_candidates[0], result.fstec_evidence[0])
        self.assertIn("SCADA контролирует промышленный процесс", prompt)
        self.assertIn("13.1.2 SCADA systems must be protected", prompt)

    def test_fstec_hallucinated_clause_is_removed_and_downgraded(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, filename):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, filename):
                if "N 31 " in filename:
                    return br"{\rtf1\ansi 13.1.2 SCADA systems must be protected.\par}"
                return br"{\rtf1\ansi unrelated requirements.\par}"

        class FakeProvider:
            def complete(self, messages, *, model, json_mode=False, options=None):
                return json.dumps({"fstec_analysis": [{
                    "status": "Контролируется",
                    "reason": "Проверить применение требования.",
                    "clause": "Приказ ФСТЭК №239, п.99.88.77",
                    "evidence_excerpt": "SCADA systems must be protected.",
                    "violator_categories": [],
                }]})

        result = ExportControlEngine(
            PolicyStore(), llm_provider=FakeProvider(), llm_model="test",
        ).analyze(AnalysisRequest("SCADA контролирует промышленный процесс."))
        item = result.fstec_analysis[0]
        self.assertEqual(item["status"], "Требует уточнения")
        self.assertFalse(item["citation_verified"])
        self.assertEqual(item["clause"], "")
        self.assertEqual(item["evidence_excerpt"], "")

    def test_order_evidence_matches_legal_synonyms_and_verifies_single_point_or_measure_code(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, filename):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, filename):
                if "N 31 " in filename:
                    return (
                        b"{\\rtf1\\ansi 24. \\'cf\\'f0\\'e8\\'ec\\'e5\\'ed\\'e5\\'ed\\'e8\\'e5 "
                        b"\\'ea\\'f0\\'e8\\'ef\\'f2\\'ee\\'e3\\'f0\\'e0\\'f4\\'e8\\'f7\\'e5\\'f1\\'ea\\'e8\\'f5 "
                        b"\\'ec\\'e5\\'f2\\'ee\\'e4\\'ee\\'e2 \\'e7\\'e0\\'f9\\'e8\\'f2\\'fb \\'e2 "
                        b"\\'e0\\'e2\\'f2\\'ee\\'ec\\'e0\\'f2\\'e8\\'e7\\'e8\\'f0\\'ee\\'e2\\'e0\\'ed\\'ed\\'fb\\'f5 "
                        b"\\'f1\\'e8\\'f1\\'f2\\'e5\\'ec\\'e0\\'f5 \\'f3\\'ef\\'f0\\'e0\\'e2\\'eb\\'e5\\'ed\\'e8\\'ff.\\par "
                        b"\\par VII. \\'cf\\'f0\\'e5\\'e4\\'ee\\'f2\\'e2\\'f0\\'e0\\'f9\\'e5\\'ed\\'e8\\'e5 "
                        b"\\'e2\\'f2\\'ee\\'f0\\'e6\\'e5\\'ed\\'e8\\'e9 (\\'d1\\'ce\\'c2)\\par "
                        b"\\'d1\\'ce\\'c2.0 \\'d0\\'e0\\'e7\\'f0\\'e0\\'e1\\'ee\\'f2\\'ea\\'e0 "
                        b"\\'ef\\'ee\\'eb\\'e8\\'f2\\'e8\\'ea\\'e8 \\'ef\\'f0\\'e5\\'e4\\'ee\\'f2\\'e2\\'f0\\'e0\\'f9\\'e5\\'ed\\'e8\\'ff "
                        b"\\'e2\\'f2\\'ee\\'f0\\'e6\\'e5\\'ed\\'e8\\'e9.\\par}"
                    )
                if "N 239 " in filename:
                    return (
                        b"{\\rtf1\\ansi \\'c0\\'d3\\'c4.5 \\'ca\\'ee\\'ed\\'f2\\'f0\\'ee\\'eb\\'fc "
                        b"\\'e8 \\'e0\\'ed\\'e0\\'eb\\'e8\\'e7 \\'f1\\'e5\\'f2\\'e5\\'e2\\'ee\\'e3\\'ee "
                        b"\\'f2\\'f0\\'e0\\'f4\\'e8\\'ea\\'e0.\\par}"
                    )
                return br"{\rtf1\ansi other.\par}"

        cands = [
            {"term": "шифрование", "context": "шифрование трафика АСУ ТП"},
            {"term": "система обнаружения вторжений", "context": "IDS обнаружение вторжений"},
            {"term": "промышленная сеть", "context": "анализ сетевого трафика"},
        ]
        ev = build_order_evidence(cands, PolicyStore())
        by_term = {e["term"]: e["orders"] for e in ev}
        self.assertTrue(any(o["order"] == "31" and "криптограф" in o["excerpt"].lower() for o in by_term["шифрование"]))
        self.assertTrue(any(o["order"] == "31" and "СОВ.0" in o["excerpt"] for o in by_term["система обнаружения вторжений"]))
        self.assertTrue(any(o["order"] == "239" and "АУД.5" in o["excerpt"] for o in by_term["промышленная сеть"]))

        class FakeProvider:
            def complete(self, messages, *, model, json_mode=False, options=None):
                prompt = messages[0]["content"]
                if "СОВ.0" in prompt:
                    return json.dumps({"fstec_analysis": [{
                        "term": "система обнаружения вторжений",
                        "status": "Требует уточнения",
                        "reason": "Предотвращение вторжений регламентировано мерой СОВ.0.",
                        "clause": "Приказ ФСТЭК №31, СОВ.0",
                        "evidence_excerpt": "СОВ.0 Разработка политики предотвращения вторжений.",
                        "violator_categories": ["Н2"],
                    }]}, ensure_ascii=False)
                if "криптографических" in prompt:
                    return json.dumps({"fstec_analysis": [{
                        "term": "шифрование",
                        "status": "Требует уточнения",
                        "reason": "Требования к криптографическим методам.",
                        "clause": "Приказ ФСТЭК №31, п.24",
                        "evidence_excerpt": "24. Применение криптографических методов защиты",
                        "violator_categories": ["Н2"],
                    }]}, ensure_ascii=False)
                return json.dumps({"fstec_analysis": [{
                    "term": "промышленная сеть",
                    "status": "Требует уточнения",
                    "reason": "Контроль сетевого трафика по АУД.5.",
                    "clause": "Приказ ФСТЭК №239, АУД.5",
                    "evidence_excerpt": "АУД.5 Контроль и анализ сетевого трафика.",
                    "violator_categories": ["Н2"],
                }]}, ensure_ascii=False)

        res = ExportControlEngine(
            PolicyStore(), llm_provider=FakeProvider(), llm_model="test",
        ).analyze(AnalysisRequest("На объекте АСУ ТП внедрены СОВ (IDS), шифрование и промышленная сеть."))
        verified_by_term = {x["term"]: x["citation_verified"] for x in res.fstec_analysis}
        self.assertTrue(verified_by_term.get("шифрование"))
        self.assertTrue(verified_by_term.get("система обнаружения вторжений"))
        self.assertTrue(verified_by_term.get("промышленная сеть"))


if __name__ == "__main__":
    unittest.main()
