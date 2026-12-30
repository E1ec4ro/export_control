import unittest
import json
import re

from ec_core import export_control
from ec_core.contracts import AnalysisRequest
from ec_core.engine import ExportControlEngine


class FakeVerdictProvider:
    def __init__(self):
        self.prompts = []

    def complete(self, messages, *, model, json_mode=False, options=None):
        prompt = messages[0]["content"]
        self.prompts.append(prompt)
        source = re.search(r"ИСТОЧНИК: Постановление №([^,]+), позиция ([^\n]+)", prompt)
        if not source:
            raise AssertionError("Prompt did not carry an isolated local source")
        decree, position = (part.strip() for part in source.groups())
        return json.dumps({"export_control": [{
            "term": "model-invented-term",
            "clause": f"Постановление №{decree}, позиция {position}",
            "status": "Требует уточнения",
            "tnved_hint": "8112",
        }]})


class CoreExportControlTests(unittest.TestCase):

    def test_policy_data_loads_and_candidate_scanner_runs(self):
        result = export_control.build_analysis_payload(
            "Бериллиевый сплав содержит 3% бериллия и применяется в эксперименте."
        )
        self.assertTrue(result["candidates"])
        self.assertTrue(any("берилл" in item["term"].lower() for item in result["candidates"]))

    def test_isolated_prompt_builder_remains_available(self):
        prompt = export_control.build_isolated_export_control_prompt({
            "term": "бериллий",
            "decree": "1299",
            "id": "1.3.10",
            "context": "Бериллиевый сплав.",
        })
        self.assertIn("бериллий", prompt.lower())
        self.assertIn("Бериллиевый сплав", prompt)

    def test_engine_combines_strict_it_ot_and_state_secret_candidates(self):
        class PolicyStore:
            metadata = {"policy_version": "test"}

            def read_json(self, name):
                self.assert_name = name
                return {
                    "categories": [],
                    "specific_terms": ["SCADA"],
                    "patterns": [],
                }

            def read_bytes(self, filename):
                if "N 31 " in filename:
                    return br"{\rtf1\ansi SCADA must be protected.\par}"
                return br"{\rtf1\ansi unrelated requirements.\par}"

        result = ExportControlEngine(PolicyStore()).analyze(AnalysisRequest(
            "SCADA описывает тактико-технические характеристики вооружения",
            {"filename": "fixture.txt"},
        ))
        self.assertEqual([item["term"] for item in result.fstec_candidates], ["SCADA"])
        self.assertEqual(result.metadata["state_secret_hits"][0]["article"], "п.17")
        self.assertEqual(result.metadata["fundamental_assessment"]["status"], "not_configured")
        self.assertIsNone(result.metadata["is_fundamental"])
        self.assertEqual(result.metadata["filename"], "fixture.txt")
        self.assertTrue(any(
            source["order"] == "31"
            for item in result.fstec_evidence for source in item["orders"]
        ))

    def test_provider_receives_isolated_context_and_local_candidate_is_canonical(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, name):
                return {"categories": [], "specific_terms": [], "patterns": []}

        provider = FakeVerdictProvider()
        text = (
            "Общий фон исследования. Бериллиевый сплав содержит 3% бериллия. "
            + ("Дополнительное описание. " * 80)
            + "REMOTE_ARTICLE_END_MARKER"
        )
        result = ExportControlEngine(
            PolicyStore(), llm_provider=provider, llm_model="test-model",
        ).analyze(AnalysisRequest(text))
        self.assertTrue(result.candidates)
        self.assertEqual(len(provider.prompts), len(result.candidates))
        self.assertTrue(all("REMOTE_ARTICLE_END_MARKER" not in prompt for prompt in provider.prompts))
        self.assertEqual(result.metadata["llm_status"], "complete")
        self.assertEqual(len(result.export_control), len(result.candidates))
        self.assertEqual(result.export_control[0]["term"], result.candidates[0]["term"])
        self.assertTrue(result.export_control[0]["control_link_verified"])

    def test_missing_provider_is_explicit_and_does_not_fabricate_verdict(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, name):
                return {"categories": [], "specific_terms": [], "patterns": []}

        result = ExportControlEngine(PolicyStore()).analyze(AnalysisRequest(
            "Бериллиевый сплав содержит 3% бериллия.",
        ))
        self.assertTrue(result.candidates)
        self.assertEqual(result.export_control, [])
        self.assertIn("export_control_llm_not_configured", result.warnings)
        self.assertEqual(result.metadata["llm_status"], "not_configured")

    def test_enrich_candidates_from_tnved_rejects_nuclear_naval_false_positives_and_cleans_context(self):
        text = (
            "СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ\n"
            "Комплекс оборотного водоснабжения использует центробежные насосные агрегаты, "
            "асинхронные двигатели и частотные преобразователи на промышленной частоте 50 Гц.\n"
            "Вода подается в накопительный резервуар и зумпф.\n"
            "Список литературы\n"
            "7. Применение частотных преобразователей / В.Л. Егоров.\n"
        )
        tnved_items = [
            {"code": "841370", "evidence_term": "насосные агрегаты"},
            {"code": "8501", "evidence_term": "асинхронными двигателями"},
            {"code": "730900", "evidence_term": "зумпф"},
            {"code": "850440", "evidence_term": "частотные преобразователи"},
        ]
        extra = export_control.enrich_candidates_from_tnved(
            text, tnved_items, [], max_extra=5,
            title="СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ",
        )
        bad_links = [(c["decree"], c["id"]) for c in extra if c["decree"] == "1285" or "8.1.2.1.2" in c["id"]]
        self.assertEqual(bad_links, [])
        vfd_cands = [c for c in extra if "частот" in c.get("term", "").lower()]
        for c in vfd_cands:
            self.assertFalse(c["article_context"].startswith("СОВЕРШЕНСТВОВАНИЕ ПРИВОДОВ"))
            self.assertNotIn("[7]", c["article_context"])
            self.assertNotIn("КонсультантПлюс", c.get("decree_excerpt", ""))
            self.assertEqual(c.get("param_status"), "below_threshold")

    def test_scan_filters_unrelated_units_for_nt_threshold_and_strips_allcaps_tail(self):
        from ec_core.quality import comparison_text

        bryakin_text = (
            "МАГНИТОМЕТРИЧЕСКИЙ ДАТЧИК\n"
            "Магниточувствительный элемент выполнен на феррозонде с сердечником "
            "толщиной 17.5 мм и пленкой 2000 нм при частоте возбуждения.\n"
        )
        hits = export_control.scan_for_candidates(bryakin_text)
        ferro = next((h for h in hits if "феррозонд" in h["term"].lower()), None)
        self.assertIsNotNone(ferro)
        self.assertEqual(ferro["line_metrics"], [])
        self.assertEqual(ferro["metrics"], [])
        self.assertEqual(ferro["param_status"], "missing")
        b42 = comparison_text(ferro)
        self.assertNotIn("фактические параметры объекта (17500", b42)
        self.assertIn("не указаны", b42)

        argon_text = (
            "Применяется узел подачи аргона в проточку защитной трубы "
            "РАЗВИТИЕ ТЕХНОЛОГИЙ И КОНСТРУКЦИЙ ДЛЯ ЗАЩИТЫ СТАЛИ ОТ ВТОРИЧНОГО ОКИСЛЕНИЯ"
        )
        argon_hits = export_control.scan_for_candidates(argon_text)
        ar = next((h for h in argon_hits if "аргон" in h["term"].lower()), None)
        self.assertIsNotNone(ar)
        self.assertNotIn("РАЗВИТИЕ ТЕХНОЛОГИЙ", ar["article_context"])
        self.assertNotIn("РАЗВИТИЕ ТЕХНОЛОГИЙ", comparison_text(ar))

    def test_embedded_allcaps_banner_removed_from_mid_window_and_b42(self):
        from ec_core.quality import comparison_text

        mid_text = (
            "1 – промежуточный ковш; 3 - защитная труба; 4 – узел подачи аргона в проточку защитной трубы "
            "РАЗВИТИЕ ТЕХНОЛОГИЙ И КОНСТРУКЦИЙ ДЛЯ ЗАЩИТЫ ЖИДКОЙ СТАЛИ ПРИ РАЗЛИВКЕ НА МНЛЗ\n"
            "Далее показаны результаты моделирования струи металла."
        )
        hits = export_control.scan_for_candidates(mid_text)
        ar = next((h for h in hits if "аргон" in h["term"].lower()), None)
        self.assertIsNotNone(ar)
        self.assertNotIn("РАЗВИТИЕ ТЕХНОЛОГИЙ", ar["article_context"])
        self.assertNotIn("РАЗВИТИЕ ТЕХНОЛОГИЙ", comparison_text(ar))

    def test_laser_hits_615_blocks_pump_diode_photodetector_and_sanitizes_prompt_echo(self):
        from ec_core.engine import _apply_tnved_hint_and_recommendations, _sanitize_llm_placeholder_fields

        laser_text = (
            "Непрерывный иттербиевый одномодовый волоконный лазер с выходной мощностью излучения 1500 Вт "
            "на длине волны 1070 нм и параметром качества пучка M2 = 1.1. Накачка выполняется лазерными диодными модулями."
        )
        hits = export_control.scan_for_candidates(laser_text)
        self.assertTrue(any(str(h.get("id", "")).startswith("6.1.5") for h in hits))

        extra = export_control.enrich_candidates_from_tnved(
            laser_text,
            [{"code": "8541410000", "evidence_term": "диодный модуль накачки", "object_name": "лазерные диодные модули"}],
            hits,
            title="Волоконный лазер",
        )
        self.assertFalse(any(str(x.get("id", "")).startswith("6.1.2.1") for x in extra))

        prompt = export_control.build_isolated_export_control_prompt({
            "id": "6.1.5.1",
            "decree": "1299",
            "term": "волоконный лазер",
            "article_context": laser_text,
        })
        self.assertNotIn("только действие по экспертизе/лицензии", prompt)

        leaked = [{
            "term": "волоконный лазер",
            "clause": "Постановление №1299, позиция 6.1.5.1",
            "decree": "1299",
            "status": "Контролируется",
            "parameter_match": "до 240 символов",
            "recommendation": "до 240 символов, только действие по экспертизе/лицензии",
            "tnved_hint": "901320",
        }]
        _sanitize_llm_placeholder_fields(leaked)
        _apply_tnved_hint_and_recommendations(leaked, [{"code": "9013200000", "evidence_term": "волоконный лазер"}])
        self.assertNotIn("до 240 символов", leaked[0]["recommendation"])
        self.assertNotIn("до 240 символов", leaked[0]["parameter_match"])
        self.assertIn("специального контроля", leaked[0]["recommendation"])

    def test_frequency_converter_synonym_above_threshold_and_plc_context_skips_journal_header(self):
        from ec_core.quality import comparison_text
        from ec_core.tnved_classifier import classify_article_tnved

        asutp_text = (
            "Вычислительные технологии Том 18, Специальный выпуск, 2013\n"
            "Безопасность АСУ ТП\n"
            "А. Б. Иванов\n"
            "Институт СО РАН, Новосибирск, Россия e-mail: author@example.com\n"
            "Дан краткий обзор проблем безопасности АСУ ТП.\n"
            "Червь перехватывал данные и управлял частотными конверторами Vacon с частотой 807–1210 Гц.\n"
            "Заражались программируемые логические контроллеры (PLC) Siemens S7-300.\n"
        )
        hits = export_control.scan_for_candidates(asutp_text)
        conv_hits = [h for h in hits if "конвертор" in h.get("term", "").lower() or "преобразоват" in h.get("term", "").lower()]
        self.assertTrue(conv_hits)
        self.assertTrue(any(h.get("decree") == "1286" and str(h.get("id", "")).startswith("3.1.1") for h in conv_hits))
        self.assertTrue(any(h.get("param_status") == "above_threshold" for h in conv_hits))

        codes = classify_article_tnved(asutp_text, title="Безопасность АСУ ТП")
        self.assertTrue(any(str(x.get("code", "")).startswith("8504") for x in codes))

        extra = export_control.enrich_candidates_from_tnved(
            asutp_text,
            [{"code": "854231", "evidence_term": "программируемые логические контроллеры (ПЛК)"}],
            hits,
            title="Безопасность АСУ ТП",
        )
        plc_ctx = next((c["article_context"] for c in extra if "контроллер" in c.get("term", "").lower()), "")
        if plc_ctx:
            self.assertNotIn("Вычислительные технологии", plc_ctx)
            self.assertNotIn("author@example.com", plc_ctx)
            self.assertIn("Siemens S7-300", plc_ctx)

        cmp_hdr = comparison_text({
            "term": "программируемые логические контроллеры (ПЛК)",
            "article_context": "Вычислительные технологии Том 18 Безопасность АСУ ТП А. Б. Иванов Новосибирск, Россия e-mail: author@example.com Дан обзор.",
        })
        self.assertNotIn("author@example.com", cmp_hdr)


if __name__ == "__main__":
    unittest.main()
