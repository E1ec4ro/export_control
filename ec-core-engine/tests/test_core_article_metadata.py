import json
import unittest

from ec_core.article_metadata import (
    extract_author_keywords,
    extract_authors,
    extract_keywords_from_chunk,
    extract_model_keywords,
    extract_model_title,
    extract_title,
    find_clean_occurrence_context,
    strip_front_matter_and_bibliography,
)
from ec_core.contracts import AnalysisRequest
from ec_core.engine import ExportControlEngine


class ArticleMetadataTests(unittest.TestCase):
    def test_title_and_author_keywords_are_grounded_in_opening(self):
        text = (
            "УДК 004.9\n" +
            "РАЗРАБОТКА МЕТОДА ЗАЩИТЫ ПРОМЫШЛЕННОЙ СЕТИ\n" +
            "Иванов И.И., Петров П.П.\n" +
            "Магнитогорский государственный технический университет\n" +
            "Ключевые слова: кибербезопасность; промышленная сеть; SCADA\n"
        )
        self.assertEqual(extract_title(text), "РАЗРАБОТКА МЕТОДА ЗАЩИТЫ ПРОМЫШЛЕННОЙ СЕТИ")
        authors, affiliation = extract_authors(text)
        self.assertIn("Иванов И.И.", authors)
        self.assertIn("Петров П.П.", authors)
        self.assertIn("университет", affiliation.lower())
        self.assertEqual(extract_author_keywords(text), [
            "кибербезопасность", "промышленная сеть", "SCADA",
        ])

    def test_author_extractor_matches_legacy_proceedings_and_named_affiliation_rules(self):
        proceedings = (
            "Сборник материалов конференции\nИванов И.И.\n"
            "Магнитогорский государственный технический университет"
        )
        self.assertEqual(extract_authors(proceedings), ("", ""))
        text = (
            "Корнилов Геннадий Петрович*, Газизова О.В.\n"
            "МГТУ имени Н.Э. Баумана, кафедра автоматизации"
        )
        authors, affiliation = extract_authors(text)
        self.assertIn("Корнилов Геннадий Петрович", authors)
        self.assertIn("Газизова О.В.", authors)
        self.assertNotIn("Баумана", authors)
        self.assertIn("кафедра автоматизации", affiliation)

    def test_local_model_title_must_be_literal_in_source(self):
        class Provider:
            def __init__(self, answer):
                self.answer = answer

            def complete(self, *args, **kwargs):
                return json.dumps({"title": self.answer}, ensure_ascii=False)

        text = "Исследование систем защиты технологического процесса\n" + "текст " * 50
        original = extract_title(text)
        title, status = extract_model_title(text, original, Provider("Вымышленный заголовок статьи"), "test")
        self.assertEqual(title, original)
        self.assertEqual(status, "complete")

    def test_title_skips_front_matter_and_journal_lines(self):
        text = (
            "УДК 004.9\nЖурнал Технические системы, том 4, выпуск 2\n"
            "ИССЛЕДОВАНИЕ ПРОМЫШЛЕННЫХ СЕТЕЙ И МЕТОДОВ ЗАЩИТЫ"
        )
        self.assertEqual(extract_title(text), "ИССЛЕДОВАНИЕ ПРОМЫШЛЕННЫХ СЕТЕЙ И МЕТОДОВ ЗАЩИТЫ")

    def test_local_keywords_cover_bounded_25_plus_5_chunks(self):
        class Provider:
            def __init__(self):
                self.count = 0

            def complete(self, *args, **kwargs):
                self.count += 1
                return json.dumps({"keywords": [f"термин {self.count}"]}, ensure_ascii=False)

        provider = Provider()
        keywords, status = extract_model_keywords(
            "x" * (3000 * 40), provider, "test", page_count=21,
        )
        self.assertEqual(provider.count, 30)
        self.assertEqual(len(keywords), 30)
        self.assertEqual(status, "complete")

    def test_english_article_keywords_are_requested_in_russian(self):
        class Provider:
            prompts = []

            def complete(self, messages, **kwargs):
                self.prompts.append(messages[0]["content"])
                return json.dumps({"keywords": ["математическое моделирование"]}, ensure_ascii=False)

        provider = Provider()
        text = "This research develops a method for industrial network protection. " * 100
        _, status = extract_model_keywords(text, provider, "test", page_count=1)
        self.assertEqual(status, "complete")
        self.assertTrue(provider.prompts)
        self.assertTrue(all("переводи ключевые слова на русский язык" in p.lower() for p in provider.prompts))

    def test_chunk_helper_preserves_custom_prompt_and_context_isolation(self):
        class Provider:
            prompt = ""

            def complete(self, messages, **kwargs):
                self.prompt = messages[0]["content"]
                return json.dumps({"keywords": ["защита сетей"]}, ensure_ascii=False)

        provider = Provider()
        result, status = extract_keywords_from_chunk(
            "fragment-only", provider, "gemma4:e4b",
            prompt_prefix="CUSTOM PROMPT",
            additional_instruction="CUSTOM GUIDANCE",
        )
        self.assertEqual(result, ["защита сетей"])
        self.assertEqual(status, "complete")
        self.assertTrue(provider.prompt.startswith("CUSTOM PROMPT"))
        self.assertIn("CUSTOM GUIDANCE", provider.prompt)
        self.assertIn("fragment-only", provider.prompt)

    def test_engine_returns_metadata_and_explicit_local_status(self):
        class PolicyStore:
            metadata = {}

            def read_json(self, name):
                return {"categories": [], "specific_terms": [], "patterns": []}

            def read_bytes(self, name):
                raise FileNotFoundError(name)

        result = ExportControlEngine(PolicyStore()).analyze(AnalysisRequest(
            "МЕТОД ЗАЩИТЫ ПРОМЫШЛЕННОЙ СЕТИ В СИСТЕМАХ АВТОМАТИЗАЦИИ\n"
            "Иванов И.И.\nКлючевые слова: SCADA, кибербезопасность",
            {"filename": "article.txt"},
        ))
        self.assertTrue(result.title)
        self.assertEqual(result.author_keywords, ["SCADA", "кибербезопасность"])
        self.assertEqual(result.metadata["keywords_llm_status"], "not_configured")
        self.assertEqual(result.keywords, [])

    def test_strip_front_matter_and_bibliography_excludes_title_and_refs(self):
        raw = (
            "УДК 621.65\n"
            "СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ\n"
            "А.Ю. Литвинов, О.В. Газизова\n"
            "В работе исследуются центробежные насосные агрегаты с частотными преобразователями при 50 Гц.\n"
            "Список литературы\n"
            "1. Расчет и анализ режимов работы центробежных насосов / В.Л. Егоров. — 2020.\n"
        )
        cleaned = strip_front_matter_and_bibliography(
            raw, title="СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ"
        )
        self.assertNotIn("СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ", cleaned)
        self.assertNotIn("Егоров", cleaned)
        self.assertIn("центробежные насосные агрегаты", cleaned)

    def test_find_clean_occurrence_context_matches_inflected_russian_and_skips_citations(self):
        raw = (
            "СОВЕРШЕНСТВОВАНИЕ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ\n"
            "Особенности применения частотных преобразователей показаны в [7].\n"
            "При модернизации насосных агрегатов оборотного водоснабжения установлен резервуар.\n"
            "Для регулирования приводов использован частотный преобразователь мощностью 250 кВт и частотой 50 Гц.\n"
        )
        ctx_pump = find_clean_occurrence_context(
            raw, "насосные агрегаты", title="СОВЕРШЕНСТВОВАНИЕ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ"
        )
        self.assertIn("насосных агрегатов", ctx_pump)
        self.assertFalse(ctx_pump.startswith("СОВЕРШЕНСТВОВАНИЕ ПРИВОДОВ"))

        ctx_freq = find_clean_occurrence_context(raw, "частотные преобразователи")
        self.assertIn("50 Гц", ctx_freq)
        self.assertNotIn("[7]", ctx_freq)

    def test_extract_authors_strips_english_author_footnotes_from_affiliation(self):
        text = (
            "Fluxgate Magnetometer Based on Ac Choke of an LED Driver\n"
            "Ivan V. Bryakina,*, Igor V. Bochkareva,b and Vadim R. Khramshinc\n"
            "aNosov Magnitogorsk State Technical University, Magnitogorsk, Russia\n"
            "b,cIgor V. Bochkareva, b and Vadim R. Khramshinc Institute of Mechanical Engineering, NAS KR\n"
        )
        authors, affiliation = extract_authors(text)
        self.assertIn("Bryakin", authors)
        self.assertNotIn("Bochkareva", affiliation)
        self.assertNotIn("Khramshinc", affiliation)
        self.assertIn("Institute of Mechanical Engineering", affiliation)

    def test_bilingual_authors_never_prepend_english_authors_to_institute(self):
        bilingual_txt = (
            "Journal of Siberian Federal University 2026\n"
            "Fluxgate Magnetometer Based on Ac Choke of an LED Driver\n"
            "Ivan V. Bryakina,\n"
            "Igor V. Bochkareva, b and Vadim R. Khramshinc*\n"
            "aInstitute of Mechanical Engineering, Automation and Geomechanics\n"
            "bKyrgyz State Technical University named after I. Razzakov\n"
            "сNosov Magnitogorsk State Technical University\n"
            "Abstract. Text.\n"
            "Список литературы / Для цитирования: Брякин И.В., Бочкарев И.В., Храмшин В.Р.\n"
        )
        authors, aff = extract_authors(bilingual_txt)
        self.assertIn("Nosov Magnitogorsk State Technical University", aff)
        self.assertIn("Institute of Mechanical Engineering", aff)
        self.assertNotIn("Bochkarev", aff)
        self.assertNotIn("Khramshin", aff)

    def test_extract_title_skips_author_line_and_extract_model_title_keeps_multiline_suffix(self):
        from ec_core.article_metadata import extract_model_title, extract_title

        doc_text = (
            "УДК 530.145\n"
            "Давыдов А.П., Злыднева Т.П.\n"
            "численное моделирование эволюции Одно- и двухфотонной интерференции в опыте Юнга "
            "с помощью 6- и 1-компонентных координатных волновых функций фотонов сферически\n"
            "симметричного излучения на фоне амплитуд фейнмана\n"
            "В рамках сформулированной ранее квантовой механики фотона проводится расчет.\n"
        )
        regex_title = extract_title(doc_text)
        self.assertNotIn("Давыдов А.П.", regex_title)
        self.assertIn("симметричного излучения", regex_title.lower())

        class PartialProvider:
            def complete(self, *args, **kwargs):
                return (
                    '{"title":"ЧИСЛЕННОЕ МОДЕЛИРОВАНИЕ ЭВОЛЮЦИИ ОДНО- И ДВУХФОТОННОЙ '
                    'ИНТЕРФЕРЕНЦИИ В ОПЫТЕ ЮНГА С ПОМОЩЬЮ 6- И 1-КОМПОНЕНТНЫХ КООРДИНАТНЫХ '
                    'ВОЛНОВЫХ ФУНКЦИЙ ФОТОНОВ СФЕРИЧЕСКИ"}'
                )

        final_title, _ = extract_model_title(doc_text, regex_title, PartialProvider(), "mock")
        self.assertIn("симметричного излучения", final_title.lower())
        self.assertNotIn("Давыдов", final_title)

    def test_normalize_display_title_collapses_spaces_and_fixes_all_caps_while_keeping_acronyms(self):
        from ec_core.article_metadata import normalize_display_title

        self.assertEqual(
            normalize_display_title("Развитие технологии и конструкций   непрерывной разливки стали"),
            "Развитие технологии и конструкций непрерывной разливки стали",
        )
        self.assertEqual(
            normalize_display_title("СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ АСУ ТП В МГТУ"),
            "Совершенствование принципов регулирования АСУ ТП в МГТУ",
        )
        self.assertIn(
            "НЕПРЕРЫВНЫЙ ИТТЕРБИЕВЫЙ",
            extract_title("ВКВО-2021- ЛАЗЕРЫ\nDOI 10.24412/123\nНЕПРЕРЫВНЫЙ ИТТЕРБИЕВЫЙ ОДНОМОДОВЫЙ ЛАЗЕР\nКолегов А.А."),
        )
        self.assertNotIn(
            "Поступила",
            extract_title("Поступила: 05 июня 2024 Принята к печати: 28 июня 2024\nВлияние технологических параметров на свойства сплава AlSiMg"),
        )

    def test_acronyms_single_initial_authors_and_no_review_or_thanks_names(self):
        from ec_core.article_metadata import normalize_display_title

        self.assertEqual(
            normalize_display_title("НЕПРЕРЫВНЫЙ ИТТЕРБИЕВЫЙ ЛАЗЕР МОЩНОСТЬЮ 1500 ВТ ДЛЯ ГТД И АСУТП"),
            "Непрерывный иттербиевый лазер мощностью 1500 Вт для ГТД и АСУТП",
        )

        article = (
            "Влияние параметров СЛП на сплав AlSiMg\n"
            "Хрусталёв А.П., Тань Л., Промахов В.В.\n"
            "Томский государственный университет, г. Томск\n"
            "Введение\n"
            "В работах [1, 2] Каблов Е.Н. и Парусникова Н.А. исследовали жаропрочные сплавы.\n"
            "Благодарности\n"
            "Авторы выражают благодарность Химич М.А., Чебодаева В.В. и Глухову И.А. за помощь.\n"
        )
        authors, _ = extract_authors(article)
        self.assertIn("Хрусталёв А.П.", authors)
        self.assertIn("Тань Л.", authors)
        self.assertIn("Промахов В.В.", authors)
        self.assertNotIn("Каблов", authors)
        self.assertNotIn("Парусникова", authors)
        self.assertNotIn("Химич", authors)
        self.assertNotIn("Глухову", authors)

        single_front = (
            "Безопасность АСУ ТП\n"
            "Б. Н. Пищик\n"
            "Конструкторско-технологический институт вычислительной техники СО РАН, Новосибирск\n"
            "Ключевые слова: информационная безопасность, АСУ ТП.\n"
        )
        authors2, aff2 = extract_authors(single_front)
        self.assertIn("Пищик Б.Н.", authors2)
        self.assertIn("Новосибирск", aff2)

        slm_front = (
            "ОБРАБОТКА МЕТАЛЛОВ\n"
            "Влияние технологических параметров на свойства сплава AlSiMg\n"
            "Наталья Сапрыкина 1, a, *, Александр Сапрыкин 1, b, Юрий Шаркеев 2, c, Егор Ибрагимов 1, d\n"
            "1 Национальный исследовательский Томский политехнический университет, г. Томск\n"
            "2 Институт физики прочности и материаловедения СО РАН, г. Томск\n"
        )
        authors3, aff3 = extract_authors(slm_front)
        self.assertIn("Сапрыкина", authors3)
        self.assertIn("Сапрыкин", authors3)
        self.assertIn("Шаркеев", authors3)
        self.assertIn("Ибрагимов", authors3)

        ti_text = (
            "ВИАМ/2013-Тр-03-02\n"
            "СОСТОЯНИЕ И ПЕРСПЕКТИВЫ СОЗДАНИЯ ТИТАНОВЫХ СПЛАВОВ ДЛЯ ДЕТАЛЕЙ ГТД\n"
            "О.С. Кашапов\nА.В. Новак\nН.А. Ночовная\nТ.В. Павлова\nМарт 2013\n"
            "Всероссийский институт авиационных материалов (ФГУП «ВИАМ»)\n"
            "Аннотация: С. Полуфабрикаты изготавливаются в исследовательских лабораториях и цехах ВИАМ вы-\n"
            "полняют исследования. В работах Каблов Е.Н. и Новак Н.А. показаны результаты.\n"
        )
        authors4, aff4 = extract_authors(ti_text)
        self.assertNotIn("Полуфабрикаты", authors4)
        self.assertNotIn("Каблов", authors4)
        self.assertNotIn("ВИАМ вы-", aff4)
        self.assertNotIn("исследовательских лабораториях", aff4)

    def test_multiline_russian_affiliations_preserve_abbreviations_and_deduplicate(self):
        sid_front = (
            "УДК 621.791.042\n"
            "М.А. Шекшеев канд. техн. наук,\n"
            "ФГБОУ ВО «Магнитогорский государственный технический\n"
            "университет им. Г.И. Носова»\n"
            "Н.В. Коберник д-р. техн. наук,\n"
            "ФГАУ «Научно-учебный центр\n"
            "«Сварка и контроль» при\n"
            "МГТУ им. Н. Э. Баумана»\n"
            "ФРАКТОГРАФИЧЕСКИЕ ИССЛЕДОВАНИЯ\n"
        )
        authors, aff = extract_authors(sid_front)
        self.assertIn("Шекшеев", authors)
        self.assertIn("Коберник", authors)
        self.assertIn("ФГБОУ ВО «Магнитогорский государственный технический университет им. Г.И. Носова»", aff)
        self.assertIn("МГТУ им. Н. Э. Баумана»", aff)
        self.assertNotIn("; ГТУ", aff)

        dup_front = (
            "Наталья Сапрыкина 1, a, Александр Сапрыкин 1, b\n"
            "Национальный исследовательский Томский политехнический университет, г. Томск\n"
            "1 Национальный исследовательский Томский политехнический университет, г. Томск\n"
            "2 Институт физики прочности и материаловедения СО РАН, г. Томск\n"
        )
        _, aff_dup = extract_authors(dup_front)
        self.assertEqual(aff_dup.count("Томский политехнический университет"), 1)
        self.assertIn("Институт физики прочности", aff_dup)


if __name__ == "__main__":
    unittest.main()
