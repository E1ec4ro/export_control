import json
import unittest
from types import SimpleNamespace

from ec_core.export_control import build_export_control_prompt, check_fundamental_science
from ec_core.fundamental import assess_fundamental_science, representative_excerpts


class FundamentalAssessmentTests(unittest.TestCase):
    def test_uses_bounded_evidence_fragments_not_the_full_article(self):
        class Provider:
            prompt = ""

            def complete(self, messages, **kwargs):
                self.prompt = messages[0]["content"]
                excerpt = "В настоящей работе разработана теоретическая математическая модель."
                return json.dumps({
                    "is_fundamental": True,
                    "reason": "В статье рассматривается теория.",
                    "evidence_excerpt": excerpt,
                }, ensure_ascii=False)

        marker = "SECRET_END_MARKER"
        source = (
            "В настоящей работе разработана теоретическая математическая модель."
            + ("обычный текст без маркеров " * 100)
            + " изготовление экспериментального сплава в производстве. "
            + ("обычный текст " * 100)
            + marker
        )
        provider = Provider()
        result = assess_fundamental_science(source, provider, "test")
        self.assertEqual(result["status"], "complete")
        self.assertIs(result["is_fundamental"], True)
        self.assertIn(result["evidence_excerpt"], source)
        self.assertNotIn(marker, provider.prompt)
        self.assertLessEqual(len(provider.prompt), 8000)

    def test_hallucinated_quote_returns_unknown(self):
        class Provider:
            def complete(self, *args, **kwargs):
                return json.dumps({
                    "is_fundamental": False,
                    "reason": "практическая работа",
                    "evidence_excerpt": "Цитаты нет в статье",
                }, ensure_ascii=False)

        result = assess_fundamental_science("Статья описывает опытную установку.", Provider())
        self.assertIsNone(result["is_fundamental"])
        self.assertEqual(result["status"], "unverified_evidence")

    def test_numeric_verdict_is_not_accepted_as_boolean(self):
        class Provider:
            def complete(self, *args, **kwargs):
                return json.dumps({
                    "is_fundamental": 0,
                    "reason": "reason",
                    "evidence_excerpt": "Статья содержит теорему.",
                }, ensure_ascii=False)

        result = assess_fundamental_science("Статья содержит теорему.", Provider())
        self.assertIsNone(result["is_fundamental"])
        self.assertEqual(result["status"], "insufficient_evidence")

    def test_provider_failure_never_becomes_negative_verdict(self):
        class Provider:
            def complete(self, *args, **kwargs):
                raise RuntimeError("offline")

        result = assess_fundamental_science("Статья содержит теорему.", Provider())
        self.assertIsNone(result["is_fundamental"])
        self.assertEqual(result["status"], "failed")

    def test_absent_provider_and_empty_source_are_distinct(self):
        self.assertEqual(
            assess_fundamental_science("статья", None)["status"], "not_configured",
        )
        self.assertEqual(
            assess_fundamental_science("", object())["status"], "insufficient_text",
        )

    def test_excerpts_are_non_overlapping_and_limited(self):
        source = "теоретическая " + ("x" * 1500) + " эксперимент " + ("y" * 1500)
        excerpts = representative_excerpts(source, max_excerpts=2, width=500)
        self.assertLessEqual(len(excerpts), 2)
        self.assertTrue(all(len(excerpt) <= 500 for excerpt in excerpts))

    def test_legacy_api_adapter_preserves_verified_result_and_failure_status(self):
        quote = "В настоящей работе исследована математическая теорема."
        payload = json.dumps({
            "is_fundamental": True,
            "reason": "Теоретическая работа.",
            "evidence_excerpt": quote,
        }, ensure_ascii=False)
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=lambda **kwargs: SimpleNamespace(choices=[SimpleNamespace(
                message=SimpleNamespace(content=payload),
            )]),
        )))
        result = check_fundamental_science(quote, client, "test")
        self.assertEqual(result["status"], "complete")
        self.assertIs(result["is_fundamental"], True)
        self.assertEqual(result["evidence_excerpt"], quote)

        empty_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=lambda **kwargs: SimpleNamespace(choices=[]),
        )))
        failed = check_fundamental_science(quote, empty_client, "test")
        self.assertIsNone(failed["is_fundamental"])
        self.assertEqual(failed["status"], "failed")

    def test_export_prompt_does_not_treat_fundamental_flag_as_exemption(self):
        prompt = build_export_control_prompt({
            "candidates": [{
                "id": "x", "term": "оборудование", "section": "x", "category": "x",
                "article_context": "оборудование", "decree_excerpt": "",
                "metrics": [], "threshold": "",
            }],
            "is_fundamental": True,
            "fundamental_reason": "Теоретические признаки.",
            "fundamental_evidence_excerpt": "точная цитата",
        })
        self.assertIn("не трактуй этот индикатор как автоматическое освобождение", prompt.casefold())
        self.assertIn("точная цитата", prompt)

    def test_verifies_excerpt_across_pdf_line_breaks_and_hyphens(self):
        class Provider:
            def complete(self, *args, **kwargs):
                return json.dumps({
                    "is_fundamental": False,
                    "reason": "Прикладной обзор мер безопасности АСУ ТП.",
                    "evidence_excerpt": "Дан краткий обзор проблем информационной безопасности автоматизированных систем управления.",
                }, ensure_ascii=False)

        pdf_wrapped = (
            "Дан краткий обзор проблем информационной безопасности автоматизирован-\n"
            "ных систем управления технологическими процессами."
        )
        res = assess_fundamental_science(pdf_wrapped, Provider(), "test")
        self.assertEqual(res["status"], "complete")
        self.assertIs(res["is_fundamental"], False)


if __name__ == "__main__":
    unittest.main()
