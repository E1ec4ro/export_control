import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ec_core.article_metadata import extract_authors_and_affiliation, extract_author_keywords, extract_title
from ec_core.export_control import (
    deduplicate_export_control_candidates,
    enrich_candidates_from_tnved,
    scan_for_candidates,
)
from ec_core.quality import build_ranked_codes, comparison_text
from ec_core.screening import detect_locations
from ec_core.tnved_catalog import get_tnved_node, reverse_lookup_decrees, search_tnved
from ec_core.tnved_classifier import classify_article_tnved


class UniversalTnvedAndRemarksTests(unittest.TestCase):
    def test_01_tnved_catalog_covers_all_domains(self):
        cases = [
            ("питательный насос", ("8413",)),
            ("полупроводниковый диод", ("8541",)),
            ("DX54D оцинкованный прокат", ("7210", "7212")),
            ("09Г2С", ("7225",)),
            ("компрессор воздушный", ("8414",)),
            ("подшипник шариковый", ("8482",)),
            ("серная кислота", ("2807",)),
            ("силовой трансформатор", ("8504",)),
        ]
        for query, prefixes in cases:
            hits = search_tnved(query, limit=5)
            self.assertTrue(hits, f"Expected catalog hits for {query}")
            self.assertTrue(
                any(h["code"].startswith(prefixes) for h in hits),
                f"{query} -> {[h['code'] for h in hits]} did not match {prefixes}",
            )

    def test_02_feedwater_pumps_and_location_newline_remark(self):
        text = (
            "УДК 621.18\n"
            "ОПРЕДЕЛЕНИЕ ЭКОНОМИЧЕСКИ ЦЕЛЕСООБРАЗНОГО СОСТАВА И РЕЖИМА РАБОТЫ ПИТАТЕЛЬНЫХ НАСОСОВ\n"
            "Лыгин М.М., Газизова О.В., Логинов Б.М.\n"
            "Россия, г. Магнитогорск\n"
            "Аннотация. Рассмотрено частотное регулирование питательных насосов электростанции.\n"
            "Ключевые слова: питательные насосы; частотное регулирование; режим работы насосного оборудования."
        )
        locs, _ = detect_locations(text)
        loc_names = [l["name"] for l in locs]
        self.assertIn("г. Магнитогорск", loc_names)
        self.assertFalse(any("Аннотация" in n for n in loc_names))

        tn = classify_article_tnved(
            text,
            title=extract_title(text),
            author_keywords=extract_author_keywords(text),
        )
        ranked = build_ranked_codes(text, tn)
        codes = [r["code"] for r in ranked]
        self.assertTrue(any(c.startswith("8413") for c in codes), f"Missing 8413 pump code: {ranked}")

    def test_03_no_false_boron_or_random_words_on_pumps_and_steels(self):
        lit_text = (
            "РЕГУЛИРОВАНИЕ ПРИВОДОВ НАСОСНЫХ СТАНЦИЙ КОМПЛЕКСА ОБОРОТНОГО ВОДОСНАБЖЕНИЯ "
            "МЕТАЛЛУРГИЧЕСКОГО КОМБИНАТА\n"
            "А.Ю. Литвинов, О.В. Газизова\n"
            "user1@example.com, user2@example.com\n"
            "В системе используются насосные агрегаты, двигатель переменного тока и частотный преобразователь. "
            "Технологические агрегаты-потребители получают воду."
        )
        cands = deduplicate_export_control_candidates(scan_for_candidates(lit_text))
        terms = [c["term"].lower() for c in cands]
        self.assertFalse(any(t in ("b", "бор", "агрегаты") for t in terms), f"Unexpected EC triggers: {cands}")

        diss_text = (
            "Применялись приборы спектрального анализа в лаборатории ПАО «ММК». "
            "Скорость восстановления неметаллических включений при разливке сталей DX54D, DX56D, 08Ю, 09Г2С, 17Г1С-У, 65Г."
        )
        cands2 = scan_for_candidates(diss_text)
        terms2 = [c["term"].lower() for c in cands2]
        self.assertFalse(any(w in terms2 for w in ("бор", "восстановления", "длина волны")), f"Unexpected confusers: {terms2}")

        tn_steel = classify_article_tnved(diss_text, title="Исследование марок стали")
        ranked_steel = build_ranked_codes(diss_text, tn_steel)
        self.assertTrue(any(r["code"].startswith("72") for r in ranked_steel), f"Steel grades missed: {ranked_steel}")

    def test_05_diodes_presentation_no_slide_authors_and_reverse_lookup(self):
        slides = (
            "ФГБОУ ВО «Магнитогорский государственный технический \n"
            "университет им. Г. И. Носова»\n"
            "КУРС: ЭЛЕКТРОННАЯ ТЕХНИКА\nЛЕКЦИЯ 14\nПолупроводниковый диод — что это?\n"
            "Анод Катод\nПрименение Выпрямительные\nДиоды Шоттки\nВарикапы Управляемая\n"
            "Обратное восстановление диода. Длина волны светодиода. Применяют диоды на карбиде кремния (SiC).\n"
            "Конденсатор сглаживает пульсации выпрямителя. Ток диода зависит от напряжения."
        )
        authors, aff = extract_authors_and_affiliation(slides)
        self.assertEqual(authors, "")
        self.assertIn("Магнитогорский", aff)

        cands = scan_for_candidates(slides)
        self.assertFalse(any(c["term"].lower() in ("восстановления", "длина волны") for c in cands))
        tn = classify_article_tnved(slides, title="Полупроводниковый диод — что это?")
        ranked = build_ranked_codes(slides, tn)
        codes = [r["code"] for r in ranked]
        self.assertTrue(any(c.startswith("8541") for c in codes), f"Missing 8541 diode code: {ranked}")
        self.assertFalse(any(c.startswith("2204") for c in codes), f"False wine Tokaj code on 'ток диода': {ranked}")

        rev_8541 = reverse_lookup_decrees("8541100000")
        self.assertTrue(any(r["decree"] == "1299" and r["position"].startswith("3.1.1") for r in rev_8541))
        rev_8486 = reverse_lookup_decrees("8486100000")
        self.assertTrue(any(r["decree"] == "1299" and "3.2.1" in r["position"] for r in rev_8486))

    def test_06_comparison_text_formats_metric_dicts_cleanly(self):
        out = comparison_text({
            "term": "карбид кремния (SiC)",
            "clause": "1.3.7",
            "decree": "1299",
            "status": "Требует уточнения",
            "tnved_hint": "3818009000",
            "metrics": [{"value": 13, "unit": "В", "raw": "13 В"}, {"value": 0.5, "unit": "Вт", "raw": "0.5 Вт"}],
            "threshold": "порошок: размер частиц ≤ 50 мкм",
        })
        self.assertIn("13 В, 0.5 Вт", out)
        self.assertNotIn("{'value':", out)

    def test_10_fundamental_and_offdomain_hygiene(self):
        from ec_core.tnved_classifier import classify_article_tnved, _is_offdomain_match

        fund_res = classify_article_tnved(
            "Волновая функция частицы на детектирующем экране с апертурами в пакете MATLAB Simulink.",
            title="Дифракция электронов",
            is_fundamental=True,
        )
        self.assertEqual(fund_res, [])

        steel_res = classify_article_tnved(
            "Сталеразливочный ковш СРК, промежуточный ковш ПК, погружной разливочный стакан на МНЛЗ.",
            title="Развитие технологии непрерывной разливки стали",
        )
        for item in steel_res:
            code = str(item.get("code") or "")
            self.assertFalse(
                code.startswith(("86", "97", "63", "51", "840211")),
                f"Off-domain TN VED leaked for metallurgy: {item}",
            )

        self.assertTrue(_is_offdomain_match({"code": "8605000003", "short_name": "Вагоны пассажирские железнодорожные"}, "экран", "дифракция"))
        self.assertTrue(_is_offdomain_match({"code": "9701290000", "short_name": "Картины, рисунки и пастели"}, "интерференционная картина", "физика"))
        self.assertTrue(_is_offdomain_match({"code": "6305320000", "short_name": "Мешки и пакеты упаковочные гибкие"}, "защитный пакет", "разливка стали"))

    def test_11_locations_and_affiliation_cleanup(self):
        from types import SimpleNamespace
        from ec_core.screening import detect_locations
        from ec_core.article_metadata import extract_authors_and_affiliation

        fake_provider = SimpleNamespace(
            complete=lambda *a, **kw: '{"locations": ["MATLAB Simulink", "Юнга", "первом экране", "ФГБОУ ВО МГТУ им. Г.И. Носова"]}'
        )
        locs, status = detect_locations(
            "Опыт Юнга на первом экране и моделирование в системе MATLAB Simulink на базе ФГБОУ ВО МГТУ им. Г.И. Носова.",
            local_provider=fake_provider,
            model="mock",
        )
        names = [x["name"] for x in locs]
        self.assertEqual(status, "complete")
        self.assertNotIn("MATLAB Simulink", names)
        self.assertNotIn("Юнга", names)
        self.assertNotIn("первом экране", names)
        self.assertIn("ФГБОУ ВО МГТУ им. Г.И. Носова", names)

        sample = (
            "Иванов И.И., Петров П.П.\n"
            "ФГБОУ ВО «Магнитогорский государственный технический университет им. Г.И. Носова»,\n"
            "Уральское отделение РАН.\n"
        )
        _authors, affil = extract_authors_and_affiliation(sample)
        self.assertNotIn(",;", affil)
        self.assertNotIn(".;", affil)

    def test_14_chapter30_rejected_llm_hints_validated_and_prefix_deduped(self):
        from ec_core.tnved_classifier import _is_offdomain_match, classify_article_tnved
        from ec_core.quality import build_ranked_codes

        self.assertTrue(
            _is_offdomain_match(
                {"code": "300660", "short_name": "СРЕДСТВА ХИМИЧЕСКИЕ КОНТРАЦЕПТИВНЫЕ, ИЗГОТОВЛЕННЫЕ НА ОСНОВЕ ГОРМОНОВ"},
                "бак-накопитель",
                "система оборотного водоснабжения",
            )
        )
        res = classify_article_tnved(
            "Бак-накопитель и резервуар-накопитель в системе оборотного водоснабжения насосной станции.",
            title="Регулирование приводов насосных станций",
        )
        for item in res:
            self.assertFalse(str(item.get("code") or "").startswith("30"), f"Chapter 30 leaked: {item}")

        ranked = build_ranked_codes(
            "Подача аргона в защитную трубу для защиты жидкой стали.",
            [
                {"term": "аргон", "tnved_hint": "284121", "status": "Не контролируется"},
                {"term": "аргон", "code": "280421", "evidence_term": "аргон", "description": "ГАЗЫ ИНЕРТНЫЕ — АРГОН"},
                {"code": "690390", "evidence_term": "защитная труба", "description": "Прочие огнеупорные керамические изделия"},
                {"code": "6903", "evidence_term": "защитная труба", "description": "Огнеупорные керамические изделия"},
            ],
        )
        codes = [r["code"] for r in ranked]
        self.assertNotIn("284121", codes)
        self.assertIn("280421", codes)
        self.assertIn("690390", codes)
        self.assertNotIn("6903", codes)

    def test_16_word_boundary_triggers_and_material_guards(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node

        self.assertTrue(
            is_offdomain_tnved_node(
                {"code": "590220", "short_name": "МАТЕРИАЛЫ КОРДНЫЕ ДЛЯ ШИН ИЗ ПОЛИЭФИРНЫХ НИТЕЙ"},
                "шины электростанции",
                "отклонение напряжения на шинах СГ электростанции",
            )
        )
        self.assertTrue(
            is_offdomain_tnved_node(
                {"code": "740610", "short_name": "ПОРОШКИ НЕСЛОИСТОЙ СТРУКТУРЫ МЕДНЫЕ"},
                "система электроснабжения",
                "заводских систем электроснабжения предприятия",
            )
        )
        self.assertTrue(
            is_offdomain_tnved_node(
                {"code": "6906", "short_name": "ТРУБЫ КЕРАМИЧЕСКИЕ, ТРУБОПРОВОДЫ ИЗОЛЯЦИОННЫЕ"},
                "трубопроводах",
                "насосные станции на напорных трубопроводах оборотного водоснабжения",
            )
        )
        self.assertFalse(
            is_offdomain_tnved_node(
                {"code": "690390", "short_name": "ПРОЧИЕ ОГНЕУПОРНЫЕ КЕРАМИЧЕСКИЕ ИЗДЕЛИЯ"},
                "защитная труба",
                "промежуточный ковш МНЛЗ при разливке жидкой стали",
            )
        )

    def test_17_downgrade_unverified_numeric_thresholds_and_qualifiers(self):
        from ec_core.tnved_catalog import get_tnved_node
        from ec_core.tnved_classifier import downgrade_unverified_node

        node_840681 = get_tnved_node("840681")
        self.assertIsNotNone(node_840681)
        down_turb = downgrade_unverified_node(
            node_840681,
            "разные фактические мощности паровой турбины заводской ТЭЦ",
            entity_name="паровой турбины",
        )
        self.assertEqual(down_turb["code"], "8406")

        kept_turb = downgrade_unverified_node(
            node_840681,
            "установлена паровая турбина мощностью 50 МВт",
            entity_name="паровой турбины",
        )
        self.assertEqual(kept_turb["code"], "840681")

        node_850140 = get_tnved_node("850140")
        self.assertIsNotNone(node_850140)
        down_motor = downgrade_unverified_node(
            node_850140,
            "применение асинхронного двигателя переменного тока в насосном агрегате",
            entity_name="двигатель переменного тока",
        )
        self.assertEqual(down_motor["code"], "8501")

    def test_18_system_abstractions_filtered_from_commodities(self):
        from ec_core.tnved_classifier import _is_meaningful_commodity_phrase

        self.assertFalse(_is_meaningful_commodity_phrase("заводских систем электроснабжения"))
        self.assertFalse(_is_meaningful_commodity_phrase("электросетевого комплекса"))
        self.assertFalse(_is_meaningful_commodity_phrase("комплекса оборотного водоснабжения"))
        self.assertTrue(_is_meaningful_commodity_phrase("центробежный насос"))
        self.assertTrue(_is_meaningful_commodity_phrase("групповое автоматическое регулирование возбуждения"))

    def test_19_cross_object_guard_automotive_sanitary_ebonite_and_properties(self):
        import json
        from ec_core.tnved_catalog import is_offdomain_tnved_node
        from ec_core.tnved_classifier import _is_meaningful_commodity_phrase, classify_article_tnved

        self.assertFalse(_is_meaningful_commodity_phrase("устойчивость генераторов"))
        self.assertFalse(_is_meaningful_commodity_phrase("техническая вода"))
        self.assertTrue(is_offdomain_tnved_node({"code": "870880", "short_name": "АМОРТИЗАТОРЫ ПОДВЕСКИ"}, "генераторы", "заводская ТЭЦ"))
        self.assertTrue(is_offdomain_tnved_node({"code": "851150", "short_name": "ГЕНЕРАТОРЫ ПРОЧИЕ"}, "ротор генератора", "синхронный генератор ТЭЦ"))
        self.assertTrue(is_offdomain_tnved_node({"code": "732490", "short_name": "ОБОРУДОВАНИЕ САНИТАРНО-ТЕХНИЧЕСКОЕ"}, "вода", "оборотное водоснабжение"))
        self.assertTrue(is_offdomain_tnved_node({"code": "4017000001", "short_name": "трубопроводы с фитингами из эбонита"}, "напорный трубопровод", "насосная станция"))

        def fake_llm(prompt: str) -> str:
            if "Перечисли ВСЕ реальные физические товары" in prompt:
                return json.dumps({
                    "items": [
                        {"name": "автоматический регулятор возбуждения", "evidence_term": "автоматический регулятор возбуждения", "specs": ""},
                        {"name": "центробежный насос", "evidence_term": "центробежный насос", "specs": ""},
                    ]
                }, ensure_ascii=False)
            return json.dumps({
                "tn_ved_codes": [
                    {"code": "8413704500", "evidence_term": "автоматический регулятор возбуждения", "object_name": "автоматический регулятор возбуждения"},
                    {"code": "841370", "evidence_term": "центробежный насос", "object_name": "центробежный насос"},
                ]
            }, ensure_ascii=False)

        res = classify_article_tnved(
            "В работе рассмотрены автоматический регулятор возбуждения синхронного генератора и центробежный насос.",
            title="Энергоустановка",
            llm_complete=fake_llm,
        )
        by_obj = {r["object_name"]: r["code"] for r in res}
        self.assertNotIn("автоматический регулятор возбуждения", by_obj)
        self.assertEqual(by_obj.get("центробежный насос"), "841370")

    def test_21_llm_tnved_db_validation_and_guards(self):
        from ec_core.tnved_catalog import get_tnved_node, validate_llm_tnved_item
        from ec_core.tnved_classifier import downgrade_unverified_node

        article_argon = "Подача аргона в защитную трубу для разливки стали."
        self.assertIsNone(validate_llm_tnved_item(
            {"code": "284210", "description": "Аргон технический", "evidence_term": "аргон"},
            article_argon,
        ))
        self.assertIsNone(validate_llm_tnved_item(
            {"code": "85011000", "description": "Генераторы электрические", "evidence_term": "генератор"},
            "Высокочастотный генератор.",
        ))
        ok_argon = validate_llm_tnved_item(
            {"code": "280421", "description": "ГАЗЫ ИНЕРТНЫЕ - АРГОН", "evidence_term": "аргон"},
            article_argon,
        )
        self.assertIsNotNone(ok_argon)
        self.assertEqual(ok_argon["code"], "280421")

        motor_node = get_tnved_node("8501408002")
        if motor_node and motor_node["code"] == "8501408002":
            dg = downgrade_unverified_node(motor_node, "Асинхронный двигатель переменного тока насосной станции.", entity_name="двигатель переменного тока")
            self.assertEqual(dg["code"], "8501")

        self.assertIsNone(validate_llm_tnved_item(
            {"code": "848180", "description": "Арматура прочая", "evidence_term": "резервуар-накопитель"},
            "Резервуар-накопитель комплекса оборотного водоснабжения.",
        ))

    def test_22_pdf_author_footnotes_metrics_and_excel_number(self):
        from ec_core.article_metadata import extract_authors_and_affiliation
        from ec_core.export_control import extract_metrics
        from ec_core.quality import comparison_text

        header = (
            "И.\u2009В.\xa0Брякина, И.\u2009В.\xa0Бочкарева, б, В.\u2009Р.\xa0Храмшинв\n"
            "аИнститут машиноведения, Бишкек\n"
            "бКыргызский государственный технический университет\n"
            "вМагнитогорский государственный технический университет\n"
            "Цитирование: Брякин И.В., Бочкарев И.В., Храмшин В.Р.\n"
        )
        authors, _ = extract_authors_and_affiliation(header)
        self.assertEqual(authors, "Брякин И.В.; Бочкарев И.В.; Храмшин В.Р.")

        metrics = extract_metrics("Ёмкость 7000 кг, 1. В данной работе рассмотрена подача газа.")
        self.assertFalse(any(m["unit"] == "В" for m in metrics))

        cmp_txt = comparison_text({
            "term": "защитная труба",
            "article_context": ", Платов С.И., Михалев А.В., Мычак М.Н. Магнитогорский государственный технический университет Рис. 1. Промежуточный ковш",
        })
        self.assertNotIn("(,", cmp_txt)

    def test_23_tnved_homonyms_udk_decree1285_and_voo_grammar(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node, validate_llm_tnved_item
        from ec_core.tnved_classifier import classify_article_tnved
        from ec_core.export_control import scan_for_candidates
        from ec_core.quality import comparison_text

        pump_art = (
            "Совершенствование принципов регулирования приводов насосных агрегатов. "
            "Частотно-регулируемый электропривод ЧРП и асинхронный двигатель А4-400 насосной станции."
        )
        plant_art = (
            "Особенности применения группового автоматического регулирования турбогенераторов на заводской электростанции. "
            "Статор генератора, первичный двигатель турбины и электрические шины СГ распределительного устройства 10 кВ."
        )
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "841210", "short_name": "ДВИГАТЕЛИ РЕАКТИВНЫЕ, КРОМЕ ТУРБОРЕАКТИВНЫХ"},
            "двигателей",
            pump_art,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {
                "code": "8515391800",
                "short_name": "генераторами или вращающимися преобразователями или статическими преобразователями",
                "full_name": "МАШИНЫ И АППАРАТЫ ДЛЯ ЭЛЕКТРИЧЕСКОЙ СВАРКИ — МАШИНЫ ДЛЯ РУЧНОЙ СВАРКИ",
            },
            "статор генератора",
            plant_art,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "847751", "short_name": "МАШИНЫ ДЛЯ ЛИТЬЯ ИЛИ ВОССТАНОВЛЕНИЯ ПНЕВМАТИЧЕСКИХ ШИН И ПОКРЫШЕК"},
            "электрические шины",
            plant_art,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "7601202001", "short_name": "из первичных алюминиевых сплавов для производства авиационных двигателей"},
            "первичный двигатель",
            plant_art,
        ))
        for code in ("841210", "8515391800", "847751", "7601202001"):
            self.assertIsNone(validate_llm_tnved_item({"code": code, "evidence_term": "двигатель генератор шины"}, plant_art))

        res_pump = classify_article_tnved(pump_art, title="Насосная станция", author_keywords=["асинхронный двигатель", "насос"])
        self.assertFalse(any(str(x.get("code", "")).startswith(("841210", "8515", "8477", "7601")) for x in res_pump))

        res_plant = classify_article_tnved(
            plant_art,
            title="Регулирование электростанции",
            author_keywords=["статор генератора", "электрические шины", "первичный двигатель"],
        )
        self.assertFalse(any(str(x.get("code", "")).startswith(("841210", "8515", "8477", "7601")) for x in res_plant))

        raw_udk = (
            "УДК621.3 А.Э. Морщакин, smorshchakin@mail.ru ФГБОУ ВО «МГТУ им. Г.И. Носова», г. Магнитогорск, Россия "
            "Применение турбин в системе регулирования заводской электростанции. Рассмотрена паровая турбина мощностью 12 МВт."
        )
        hits = scan_for_candidates(raw_udk)
        for h in hits:
            self.assertNotIn("smorshchakin@mail.ru", h.get("article_context", ""))
        cmp_udk = comparison_text({"term": "турбина", "article_context": raw_udk})
        self.assertNotIn("smorshchakin@mail.ru", cmp_udk)
        self.assertNotIn("УДК621.3", cmp_udk)

    def test_24_continuous_casting_wood_chem_density_and_b41_b42(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node, validate_llm_tnved_item
        from ec_core.tnved_classifier import classify_article_tnved
        from ec_core.export_control import extract_metrics, scan_for_candidates
        from ec_core.quality import comparison_text

        casting_art = (
            "Развитие технологии и конструкций   непрерывной разливки стали.\n"
            "Ключевые слова: непрерывная разливка, сталеразливочный ковш, защитная труба, аргон, промежуточный ковш.\n"
            "Аннотация: Рассмотрена подача аргона в защитную трубу из сталеразливочного ковша (СРК) в промежуточный ковш (ПК) на МНЛЗ.\n"
            "Температура жидкой стали 1555 °C; плотность жидкой стали 7000 кг/м3. Аргон защищает металл."
        )

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "440726", "short_name": "ДРЕВЕСИНА РАЗЛИЧНЫХ ВИДОВ ШОРЕИ"},
            "разливки стали",
            casting_art,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "3824996200", "short_name": "промежуточные продукты производства солей монензина"},
            "промежуточный ковш",
            casting_art,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "3824", "short_name": "ГОТОВЫЕ СВЯЗУЮЩИЕ ВЕЩЕСТВА ДЛЯ ПРОИЗВОДСТВА ЛИТЕЙНЫХ ФОРМ"},
            "промежуточный ковш",
            casting_art,
        ))
        self.assertIsNone(validate_llm_tnved_item({"code": "440726", "evidence_term": "разливки стали"}, casting_art))
        self.assertIsNone(validate_llm_tnved_item({"code": "3824", "evidence_term": "промежуточный ковш"}, casting_art))

        tn_items = classify_article_tnved(
            casting_art,
            title="Развитие технологии и конструкций   непрерывной разливки стали",
            author_keywords=["разливки стали", "промежуточный ковш", "сталеразливочный ковш", "защитная труба", "аргон"],
        )
        codes = [str(x.get("code") or "") for x in tn_items]
        self.assertFalse(any(c.startswith(("44", "3824", "2903")) for c in codes), f"Unexpected homonyms: {tn_items}")
        self.assertTrue(any(c.startswith("8454") for c in codes), f"Expected ladle 8454 code in {tn_items}")

        self.assertEqual(extract_metrics("Плотность жидкой стали 7000 кг/м3."), [])
        argon_hits = scan_for_candidates(casting_art)
        for h in argon_hits:
            if "аргон" in str(h.get("term", "")).lower():
                self.assertFalse(any(m.get("raw") == "7000 кг" for m in (h.get("metrics") or [])))

        cmp_clipped = comparison_text({
            "term": "защитная труба",
            "decree": "1285",
            "clause": "2.1.5",
            "article_context": ". 1. Промежуточный ковш с защитной трубой при разливке на МНЛЗ.",
        })
        self.assertNotIn("(. 1.", cmp_clipped)
        self.assertIn("Постановление Правительства РФ № 1285", cmp_clipped)

    def test_25_topdown_97chapter_gate_and_morphological_stemming(self):
        import json
        from ec_core.tnved_catalog import (
            _ru_stem,
            infer_article_chapters_deterministic,
            is_offdomain_tnved_node,
            search_tnved,
        )
        from ec_core.tnved_classifier import classify_article_tnved

        self.assertEqual(_ru_stem("разливки"), "разливк")
        self.assertEqual(_ru_stem("стали"), "стал")
        self.assertGreaterEqual(len(_ru_stem("разливки")), 7)

        elec_art = (
            "Моделирование электропривода и синхронного генератора насосной станции. "
            "Механический узел ротора и блок управления частотой вращения."
        )
        for node, ent in (
            ({"code": "9403", "short_name": "МЕБЕЛЬ ПРОЧАЯ И ЕЕ ЧАСТИ"}, "блок"),
            ({"code": "9603", "short_name": "МЕТЛЫ, ЩЕТКИ, КИСТИ"}, "узел ротора"),
            ({"code": "9102", "short_name": "ЧАСЫ НАРУЧНЫЕ"}, "частота"),
            ({"code": "8901", "short_name": "СУДА КРУИЗНЫЕ И ТАНКЕРЫ"}, "бортовой преобразователь"),
            ({"code": "290371", "short_name": "ГАЛОГЕНИРОВАННЫЕ ПРОИЗВОДНЫЕ УГЛЕВОДОРОДОВ"}, "частотный привод"),
            ({"code": "3401", "short_name": "МЫЛО И ПОВЕРХНОСТНО-АКТИВНЫЕ СРЕДСТВА"}, "насосная станция"),
        ):
            self.assertTrue(
                is_offdomain_tnved_node(node, ent, elec_art),
                f"Expected chapter {node['code'][:2]} to be gated off-domain for electrical article",
            )

        wood_chs = infer_article_chapters_deterministic("Исследование сушки пиломатериалов и фанеры из березы на деревообрабатывающем предприятии.")
        self.assertIn("44", wood_chs)
        chem_chs = infer_article_chapters_deterministic("Каталитический синтез органических углеводородов и бензола.")
        self.assertIn("29", chem_chs)
        self.assertIn("38", chem_chs)

        ladle_hits = search_tnved("промежуточный ковш", limit=5)
        self.assertTrue(ladle_hits and ladle_hits[0]["code"].startswith("8454"), f"Expected 8454 first: {ladle_hits}")

        def topdown_fake_llm(prompt: str) -> str:
            if "двузначных глав ТН ВЭД" in prompt:
                return json.dumps({"chapters": ["84", "44", "94"]}, ensure_ascii=False)
            if "Перечисли ВСЕ реальные физические товары" in prompt:
                return json.dumps({"items": [{"name": "центробежный насос", "evidence_term": "центробежный насос"}]}, ensure_ascii=False)
            return json.dumps({"tn_ved_codes": [
                {"code": "841370", "evidence_term": "центробежный насос", "object_name": "центробежный насос"},
            ]}, ensure_ascii=False)

        res = classify_article_tnved(
            "Центробежный насос тепловой электростанции с асинхронным приводом.",
            title="Насосный агрегат",
            llm_complete=topdown_fake_llm,
        )
        self.assertEqual([r["code"] for r in res], ["841370"])

    def test_26_litvinov_server_drilling_azs_antimony_and_rf_email(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node, validate_llm_tnved_item
        from ec_core.quality import comparison_text

        lit_art = (
            "Совершенствование принципов регулирования приводов насосных станций комплекса "
            "оборотного водоснабжения горно-обогатительного производства. "
            "Насосный агрегат, зумпф насосной станции, накопительный резервуар, руда."
        )
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "730422", "short_name": "ТРУБЫ ОБСАДНЫЕ НАСОСНО-КОМПРЕССОРНЫЕ И БУРИЛЬНЫЕ ИСПОЛЬЗУЕМЫЕ ПРИ БУРЕНИИ НЕФТЯНЫХ ИЛИ ГАЗОВЫХ СКВАЖИН"},
            "насосный агрегат",
            lit_art,
        ))
        self.assertIsNone(validate_llm_tnved_item({"code": "730422", "evidence_term": "насосный агрегат"}, lit_art))

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8413110000", "short_name": "насосы для горюче-смазочных материалов, используемые на заправочных станциях или в гаражах"},
            "зумпф",
            lit_art,
        ))
        self.assertIsNone(validate_llm_tnved_item({"code": "8413110000", "evidence_term": "зумпф насосной станции"}, lit_art))

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "261710", "short_name": "РУДЫ И КОНЦЕНТРАТЫ СУРЬМЯНИСТЫЕ"},
            "руда",
            lit_art,
        ))
        self.assertIsNone(validate_llm_tnved_item({"code": "261710", "evidence_term": "руда"}, lit_art))

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "7326905000", "short_name": "барабаны для канатов, трубок и аналогичных изделий"},
            "защитная труба",
            "Защитная труба МНЛЗ при подаче аргона.",
        ))

        cmp_rf = comparison_text({
            "term": "насосные агрегаты",
            "decree": "1299",
            "clause": "8.1.2.1.2",
            "article_context": ".А. Казанов, z-kazanov@mail.ru, ФГБОУ ВО «МГТУ им. Г.И. Носова», г. Магнитогорск, РФ В работе рассмотрены насосные станции.",
        })
        self.assertNotIn("z-kazanov@mail.ru", cmp_rf)
        self.assertNotIn(".А. Казанов", cmp_rf)
        self.assertIn("В работе рассмотрены насосные станции", cmp_rf)

    def test_27_nonferrous_chapters_require_metal_evidence(self):
        from ec_core.tnved_catalog import (
            infer_article_chapters_deterministic,
            is_offdomain_tnved_node,
            get_tnved_node,
            validate_llm_tnved_item,
        )
        water_pump_text = (
            "Модернизация насосной станции оборотного водоснабжения: установлены "
            "питательные насосные агрегаты, накопительный резервуар и стальной зумпф."
        )
        chapters = infer_article_chapters_deterministic(water_pump_text)
        self.assertNotIn("76", chapters)
        self.assertNotIn("74", chapters)
        self.assertIn("73", chapters)
        self.assertIn("84", chapters)

        al_tank = get_tnved_node("761100")
        self.assertIsNotNone(al_tank)
        self.assertTrue(is_offdomain_tnved_node(al_tank, "накопительный резервуар", water_pump_text))
        self.assertIsNone(
            validate_llm_tnved_item(
                {"code": "761100", "evidence_term": "накопительный резервуар"},
                water_pump_text,
                allowed_chapters=chapters,
            )
        )

        al_text = water_pump_text + " Накопительный резервуар выполнен из алюминиевого сплава АМг6."
        al_chapters = infer_article_chapters_deterministic(al_text)
        self.assertIn("76", al_chapters)
        self.assertFalse(is_offdomain_tnved_node(al_tank, "накопительный резервуар", al_text))

    def test_28_leaf_medium_qualifier_downgrades_and_drive_disambiguates(self):
        from ec_core.tnved_catalog import validate_llm_tnved_item
        from ec_core.tnved_classifier import classify_article_tnved

        pump_text = (
            "Насосная станция комплекса оборотного водоснабжения оснащена центробежными "
            "насосными агрегатами с асинхронными двигателями и частотными преобразователями (ЧРП) 50 Гц. "
            "Электропривод с асинхронными двигателями обеспечивает экономию энергии. "
            "Вода с примесью взвешенных твердых веществ поступает в зумпф и накопительный резервуар. "
            "Моделирование выполнено в Matlab Simulink."
        )
        val = validate_llm_tnved_item(
            {"code": "7309009000", "evidence_term": "зумпф"},
            pump_text,
        )
        self.assertIsNotNone(val)
        self.assertIn(val["code"], ("730900", "7309"))

        results = classify_article_tnved(
            pump_text,
            ai_keywords=["частотное регулирование", "matlab simulink", "моделирование", "зумпф"],
        )
        codes = {r["code"] for r in results}
        evidences = " ".join(r.get("evidence_term", "").lower() for r in results)
        self.assertIn("8501", codes)
        self.assertNotIn("841280", codes)
        self.assertNotIn("7309009000", codes)
        self.assertNotIn("761100", codes)
        self.assertNotIn("matlab", evidences)

    def test_29_single_mention_vfd_acronym_chrp_detected_without_llm(self):
        from ec_core.quality import resolve_domain_abbreviations
        from ec_core.tnved_classifier import classify_article_tnved

        litvinov_like = (
            "Совершенствование принципов регулирования приводов насосных станций. "
            "Насосный агрегат приводится асинхронным двигателем с ЧРП и накопительным резервуаром."
        )
        abbr = resolve_domain_abbreviations(litvinov_like)
        self.assertTrue(any(a["code"].startswith("8504") for a in abbr))

        res = classify_article_tnved(
            litvinov_like,
            title="Совершенствование принципов регулирования приводов насосных станций",
            llm_complete=None,
        )
        self.assertTrue(any(r["code"].startswith("850440") for r in res), f"Expected 850440 in {res}")

    def test_30_molten_steel_flow_never_maps_to_flat_highspeed_steel_722620(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node, validate_llm_tnved_item
        from ec_core.tnved_classifier import classify_article_tnved

        casting_text = (
            "Развитие технологий и конструкций для защиты жидкой стали при разливке из сталеразливочного ковша на МНЛЗ. "
            "Результаты моделирования движения потоков стали через защитную трубу с подачей аргона. "
            "Жидкий металл — сталь поступает в промежуточный ковш."
        )
        hss_node = {
            "code": "722620",
            "short_name": "ПРОКАТ ПЛОСКИЙ ИЗ ПРОЧИХ ЛЕГИРОВАННЫХ СТАЛЕЙ, ШИРИНОЙ МЕНЕЕ 600 ММ, ИЗ СТАЛИ БЫСТРОРЕЖУЩЕЙ",
        }
        self.assertTrue(is_offdomain_tnved_node(hss_node, "потоков стали", casting_text))
        self.assertIsNone(validate_llm_tnved_item({"code": "722620", "evidence_term": "потоков стали"}, casting_text))
        res = classify_article_tnved(casting_text, title="Защита жидкой стали при разливке", llm_complete=None)
        self.assertFalse(any(r["code"].startswith("7226") for r in res), f"Unexpected 7226 in {res}")

    def test_31_bryakin_choke_8479_and_8486_rejected_and_partial_llm_keeps_deterministic_pump_ferroprobe(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node
        from ec_core.tnved_classifier import classify_article_tnved

        bryakin_txt = (
            "Fluxgate Magnetometer Based on Ac Choke of an LED Driver. "
            "Феррозонд на базе дросселя LED-драйвера и магнитометр с конденсатором связи."
        )
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8479810000", "short_name": "для обработки металлов, включая машины для намотки электропровода на катушки"},
            "choke",
            bryakin_txt,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "848620", "short_name": "МАШИНЫ И АППАРАТУРА, ИСПОЛЬЗУЕМЫЕ ИСКЛЮЧИТЕЛЬНО ИЛИ В ОСНОВНОМ ДЛЯ ПРОИЗВОДСТВА ПОЛУПРОВОДНИКОВЫХ ПРИБОРОВ"},
            "fluxgate sensor",
            bryakin_txt,
        ))

        pump_txt = (
            "Совершенствование регулирования насосных станций. Центробежный насос и асинхронный двигатель "
            "подают воду в накопительный резервуар, используется ЧРП. Насос и двигатель регулируются."
        )
        def partial_llm(p):
            if "двузначных глав" in p:
                return json.dumps({"chapters": ["73", "84", "85"]})
            if "Перечисли ВСЕ реальные физические товары" in p:
                return json.dumps({"items": [{"name": "накопительный резервуар", "evidence_term": "накопительный резервуар"}]})
            return json.dumps({"tn_ved_codes": [{"code": "730900", "evidence_term": "накопительный резервуар", "object_name": "накопительный резервуар"}]})

        res = classify_article_tnved(pump_txt, title="Насосные станции", llm_complete=partial_llm)
        codes = {r["code"] for r in res}
        self.assertIn("730900", codes)
        self.assertTrue(any(c.startswith("8504") for c in codes), f"Missing 8504 in {res}")
        self.assertTrue(any(c.startswith("8413") for c in codes), f"Missing 8413 in {res}")

    def test_32_machine_tools_spools_rejected_and_det_slots_preserved_over_llm(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node
        from ec_core.tnved_classifier import classify_article_tnved

        bryakin_txt = (
            "Fluxgate Magnetometer Based on Ac Choke of an LED Driver. "
            "Феррозонд на базе дросселя от LED-драйвера, магнитометров, конденсатор связи, "
            "генератор переменного тока, преобразователь и светодиодного драйвера. "
            "Магнитометр и конденсатор применяются в схеме измерения."
        )
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8460", "short_name": "СТАНКИ ОБДИРОЧНО-ШЛИФОВАЛЬНЫЕ, ЗАТОЧНЫЕ, ШЛИФОВАЛЬНЫЕ"},
            "феррозонд",
            bryakin_txt,
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "392340", "short_name": "КАТУШКИ, ШПУЛЬКИ, БОБИНЫ И АНАЛОГИЧНЫЕ ИЗДЕЛИЯ"},
            "choke",
            bryakin_txt,
        ))

        def crowded_llm(p):
            if "двузначных глав" in p:
                return json.dumps({"chapters": ["84", "85", "90", "94"]})
            if "Перечисли ВСЕ реальные физические товары" in p:
                return json.dumps({"items": [
                    {"name": "choke", "evidence_term": "Choke"},
                    {"name": "LED driver", "evidence_term": "LED Driver"},
                    {"name": "дроссель", "evidence_term": "дросселя"},
                    {"name": "катушка индуктивности", "evidence_term": "дросселя"},
                    {"name": "ферримагнитный сердечник", "evidence_term": "феррозонда"},
                    {"name": "постоянный магнит", "evidence_term": "магнит"},
                    {"name": "электрод", "evidence_term": "феррозонда"},
                    {"name": "корпус", "evidence_term": "феррозонда"},
                    {"name": "плата", "evidence_term": "драйвера"},
                    {"name": "датчик", "evidence_term": "феррозонда"},
                ]})
            return json.dumps({"tn_ved_codes": [
                {"code": "8460", "evidence_term": "феррозонда", "object_name": "феррозонд"},
                {"code": "392340", "evidence_term": "Choke", "object_name": "choke"},
                {"code": "9405310000", "evidence_term": "LED Driver", "object_name": "LED driver"},
            ]})

        res = classify_article_tnved(bryakin_txt, title="Fluxgate Magnetometer", llm_complete=crowded_llm)
        codes = {r["code"] for r in res}
        self.assertFalse(any(c.startswith("8460") for c in codes), f"Unexpected 8460 in {res}")
        self.assertFalse(any(c.startswith("392340") for c in codes), f"Unexpected 392340 in {res}")
        self.assertTrue(any(c.startswith(("9015", "9030")) for c in codes), f"Missing 9015/9030 in {res}")
        self.assertTrue(any(c.startswith("8532") for c in codes), f"Missing 8532 in {res}")

    def test_33_stage0_preserves_electrical_and_instrument_chapters_and_blocks_8455_8405_8404_9405(self):
        import json
        from ec_core.tnved_catalog import is_offdomain_tnved_node
        from ec_core.tnved_classifier import (
            _llm_extract_commodities,
            classify_article_tnved,
            infer_article_chapters,
        )

        sensor_text = (
            "Fluxgate Magnetometer Based on Ac Choke of an LED Driver. "
            "Предложена новая конструкция феррозонда (феррозондового магнитометра) на базе дросселя от LED-драйвера. "
            "В электрической схеме применены конденсатор, генератор переменного напряжения, катушка индуктивности "
            "и постоянный магнит. В качестве светильника устройство не применяется; для энергоэффективности измеряется магнитное поле."
        )
        for node, ent in (
            ({"code": "8455", "short_name": "СТАНЫ МЕТАЛЛОПРОКАТНЫЕ И ВАЛКИ ДЛЯ НИХ"}, "магнитометр"),
            ({"code": "840510", "short_name": "ГАЗОГЕНЕРАТОРЫ ИЛИ ГЕНЕРАТОРЫ ВОДЯНОГО ГАЗА"}, "генератор"),
            ({"code": "8404200000", "short_name": "конденсаторы для пароводяных или других паровых силовых установок"}, "конденсатор"),
            ({"code": "9405310000", "short_name": "предназначенные для использования исключительно с источниками света светодиодными (LED)"}, "LED driver"),
            ({"code": "9405310000", "short_name": "предназначенные для использования исключительно с источниками света светодиодными (LED)"}, "светодиодного"),
        ):
            self.assertTrue(
                is_offdomain_tnved_node(node, ent, sensor_text),
                f"Expected off-domain rejection for {node['code']} / {ent}",
            )

        def biased_stage0_llm(prompt: str) -> str:
            return json.dumps({"chapters": ["25", "27", "38", "39", "73", "84", "94"]})

        chs = infer_article_chapters(sensor_text, "Fluxgate Magnetometer", ["дроссель", "конденсатор"], llm_complete=biased_stage0_llm)
        self.assertIn("85", chs)
        self.assertIn("90", chs)

        def parroting_llm(prompt: str) -> str:
            return json.dumps({"items": [
                {"name": "питательный насос многоступенчатый", "evidence_term": "питательные насосы"},
                {"name": "дроссель", "evidence_term": "дросселя"},
            ]}, ensure_ascii=False)

        extracted = _llm_extract_commodities(sensor_text, "Fluxgate Magnetometer", ["дроссель"], parroting_llm)
        names = [e["name"] for e in extracted]
        self.assertNotIn("питательный насос многоступенчатый", names)
        self.assertIn("дроссель", names)

        def realistic_gemma_llm(prompt: str) -> str:
            if "двузначных глав ТН ВЭД" in prompt:
                return json.dumps({"chapters": ["25", "27", "38", "39", "73", "84", "94"]})
            if "Перечисли ВСЕ реальные физические товары" in prompt:
                return json.dumps({"items": [
                    {"name": "питательный насос многоступенчатый", "evidence_term": "питательные насосы"},
                    {"name": "LED driver", "evidence_term": "LED-драйвера"},
                    {"name": "дроссель", "evidence_term": "дросселя"},
                    {"name": "конденсатор", "evidence_term": "конденсатор"},
                    {"name": "генератор", "evidence_term": "генератор"},
                    {"name": "магнитометр", "evidence_term": "магнитометра"},
                ]}, ensure_ascii=False)
            return json.dumps({"tn_ved_codes": [
                {"code": "9405310000", "evidence_term": "LED-драйвера", "object_name": "LED driver"},
                {"code": "8455", "evidence_term": "магнитометра", "object_name": "магнитометр"},
                {"code": "840510", "evidence_term": "генератор", "object_name": "генератор"},
                {"code": "8404200000", "evidence_term": "конденсатор", "object_name": "конденсатор"},
            ]}, ensure_ascii=False)

        res = classify_article_tnved(
            sensor_text,
            title="Fluxgate Magnetometer Based on Ac Choke of an LED Driver",
            author_keywords=["дроссель", "конденсатор", "феррозонд", "генератор"],
            llm_complete=realistic_gemma_llm,
        )
        codes = {r["code"] for r in res}
        self.assertFalse(any(c.startswith(("8455", "8405", "8404", "9405")) for c in codes), f"Off-domain codes leaked: {res}")
        self.assertTrue(any(c.startswith(("9015", "9030")) for c in codes), f"Missing magnetometer 9015/9030 in {res}")
        self.assertTrue(any(c.startswith("8532") for c in codes), f"Missing capacitor 8532 in {res}")

    def test_34_distinct_tnved_subheadings_8454_preserved_and_offdomain_reverse_lookup_filtered(self):
        from ec_core.tnved_classifier import classify_article_tnved
        from ec_core.export_control import enrich_candidates_from_tnved

        metallurgy_text = (
            "Развитие технологии и конструкций   непрерывной разливки стали. "
            "Применяются сталеразливочный ковш и промежуточный ковш, конвертер, "
            "защитная труба и разливочный стакан-дозатор с шиберным затвором."
        )
        res = classify_article_tnved(
            metallurgy_text,
            title="Развитие технологии и конструкций   непрерывной разливки стали",
            author_keywords=["сталеразливочный ковш", "промежуточный ковш", "разливочный стакан"],
            llm_complete=None,
        )
        sub6 = {r["code"][:6] for r in res}
        self.assertIn("845420", sub6)

        with self.subTest("distinct subheading under 8454 not dropped"):
            def partial_8454_llm(prompt: str) -> str:
                if "двузначных глав ТН ВЭД" in prompt:
                    return json.dumps({"chapters": ["72", "84"]})
                if "Перечисли ВСЕ реальные физические товары" in prompt:
                    return json.dumps({"items": []}, ensure_ascii=False)
                return json.dumps({"tn_ved_codes": [
                    {"code": "845420", "evidence_term": "литейный ковш", "object_name": "литейный ковш"},
                ]}, ensure_ascii=False)

            two_items = classify_article_tnved(
                "Сталь разливается из конвертера в литейный ковш.",
                title="Непрерывная разливка стали",
                manual_keywords=["конвертер", "литейный ковш"],
                llm_complete=partial_8454_llm,
            )
            subs = {r["code"][:6] for r in two_items}
            self.assertIn("845410", subs)
            self.assertIn("845420", subs)

        sensor_body = (
            "В статье исследуется феррозондовый магнитометр (fluxgate sensor) "
            "на основе дросселя (choke) от LED-драйвера без криогеники и без подводного применения."
        )
        extra = enrich_candidates_from_tnved(
            sensor_body,
            [
                {"code": "850450", "evidence_term": "дроссель", "object_name": "дроссель"},
                {"code": "9015809300", "evidence_term": "феррозонд", "object_name": "магнитометр"},
            ],
            [],
            title="Fluxgate Magnetometer",
        )
        clauses = {(str(x.get("decree")), str(x.get("id"))) for x in extra}
        self.assertNotIn(("1299", "3.1.1.5.3"), clauses)
        self.assertNotIn(("1299", "3.1.1.8"), clauses)
        self.assertNotIn(("1299", "6.1.1.1.1.2"), clauses)
        self.assertNotIn(("1299", "6.1.1.1.2.4"), clauses)

    def test_26_laser_turbine_imu_slm_and_software_homonyms_blocked(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node, validate_llm_tnved_item
        from ec_core.tnved_classifier import classify_article_tnved

        laser_art = (
            "Непрерывный иттербиевый одномодовый волоконный лазер с мощностью излучения 1500 Вт. "
            "Накачка осуществляется лазерными диодными модулями, представлена схема лазера."
        )
        gtd_art = (
            "Состояние проблемы и перспективы создания жаропрочных титановых сплавов и алюминидов титана "
            "для деталей газотурбинных двигателей (ГТД), включая рабочие лопатки компрессора высокого давления (КВД)."
        )
        imu_art = (
            "Алгоритм быстрой компенсации погрешностей комплексированной инерциально-спутниковой системы навигации "
            "малогабаритных БПЛА с датчиком угловой скорости (ДУС > 2 рад/с) и генератором траектории полета."
        )
        slm_art = (
            "Влияние технологических параметров селективного лазерного плавления (СЛП) на микроструктуру и свойства "
            "порошка алюминиевого сплава AlSiMg и полученных деталей."
        )

        cases = [
            ({"code": "8519209100", "short_name": "с лазерной считывающей системой"}, "лазер", laser_art),
            ({"code": "853400", "short_name": "СХЕМЫ ПЕЧАТНЫЕ"}, "схема лазера", laser_art),
            ({"code": "8541430000", "short_name": "фотоэлектрические элементы солнечных батарей"}, "лазерные диодные модули", laser_art),
            ({"code": "841430", "short_name": "компрессоры, используемые в холодильном оборудовании"}, "компрессор КВД", gtd_art),
            ({"code": "8406820000", "short_name": "ТУРБИНЫ НА ВОДЯНОМ ПАРУ И ТУРБИНЫ ПАРОВЫЕ ПРОЧИЕ"}, "детали ГТД турбины", gtd_art),
            ({"code": "740321", "short_name": "сплавы на основе меди и цинка (латуни)"}, "алюминид титана", gtd_art),
            ({"code": "8428102001", "short_name": "лифты и подъемники скоростью более 2 м/с"}, "датчик угловой скорости", imu_art),
            ({"code": "848350", "short_name": "МАХОВИКИ И ШКИВЫ"}, "датчик угловой скорости", imu_art),
            ({"code": "8501", "short_name": "ДВИГАТЕЛИ И ГЕНЕРАТОРЫ ЭЛЕКТРИЧЕСКИЕ"}, "генератор траектории полета", imu_art),
            ({"code": "760711", "short_name": "ФОЛЬГА АЛЮМИНИЕВАЯ"}, "сплав AlSiMg", slm_art),
        ]
        for node, entity, ctx in cases:
            self.assertTrue(is_offdomain_tnved_node(node, entity, ctx), f"Expected off-domain: {node['code']}")
            self.assertIsNone(validate_llm_tnved_item({"code": node["code"], "evidence_term": entity}, ctx))

        self.assertFalse(is_offdomain_tnved_node(
            {"code": "9013200000", "short_name": "лазеры, кроме лазерных диодов"},
            "волоконный лазер",
            laser_art,
        ))
        laser_codes = classify_article_tnved(laser_art, title="Непрерывный волоконный лазер", manual_keywords=["волоконный лазер"])
        self.assertTrue(any(str(x.get("code", "")).startswith("9013") for x in laser_codes))
        self.assertFalse(any(str(x.get("code", "")).startswith(("8519", "8534", "854143")) for x in laser_codes))

    def test_27_optical_disc_bearing_gear_intermetallic_and_software_generator_blocked(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "852349", "short_name": "ДИСКИ ДЛЯ ЛАЗЕРНЫХ СЧИТЫВАЮЩИХ СИСТЕМ"},
            "одномодовый волоконный лазер",
            "Волоконный лазер 1500 Вт и селективное лазерное плавление (СЛП).",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8482109001", "short_name": "ПОДШИПНИКИ ШАРИКОВЫЕ"},
            "стоимость порошка",
            "Влияние параметров СЛП на свойства порошка AlSiMg.",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "848340", "short_name": "ЗУБЧАТЫЕ ПЕРЕДАЧИ И ЗУБЧАТЫЕ КОЛЕСА"},
            "датчики угловой скорости",
            "Навигационная система БПЛА с датчиками угловой скорости (ДУС).",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "740321", "short_name": "СПЛАВЫ НА ОСНОВЕ МЕДИ И ЦИНКА (ЛАТУНИ)"},
            "интерметаллидные сплавы",
            "Жаропрочные титановые и интерметаллидные сплавы Ti3Al и TiAl для ГТД.",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8501", "short_name": "ДВИГАТЕЛИ И ГЕНЕРАТОРЫ ЭЛЕКТРИЧЕСКИЕ"},
            "разработанного генератора",
            "Алгоритм навигации малогабаритных БПЛА использует разработанного генератора сигналов/траектории.",
        ))

    def test_28_welding_wire_radio_sewing_and_tractor_homonyms_blocked(self):
        from ec_core.tnved_catalog import is_offdomain_tnved_node

        self.assertTrue(is_offdomain_tnved_node(
            {"code": "731300", "short_name": "ПРОВОЛОКА КОЛЮЧАЯ ИЗ ЧЕРНЫХ МЕТАЛЛОВ"},
            "порошковая проволока",
            "Сварка низколегированной стали выполнена электродами и порошковой проволокой.",
        ))
        self.assertFalse(is_offdomain_tnved_node(
            {"code": "731300", "short_name": "ПРОВОЛОКА КОЛЮЧАЯ ИЗ ЧЕРНЫХ МЕТАЛЛОВ"},
            "колючая проволока",
            "Колючая проволока из оцинкованной стали для периметрального ограждения.",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "852721", "short_name": "ШИРОКОВЕЩАТЕЛЬНЫЕ РАДИОПРИЕМНИКИ"},
            "селективного лазерного",
            "Селективное лазерное плавление порошка AlSiMg на установке с иттербиевым лазером.",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "8452101100", "short_name": "МАШИНЫ ШВЕЙНЫЕ"},
            "стоимость порошка",
            "Высокая стоимость порошка для СЛП сдерживает внедрение технологии.",
        ))
        self.assertTrue(is_offdomain_tnved_node(
            {"code": "842482", "short_name": "РАСПРЕДЕЛИТЕЛИ ПОРОШКОВ ДЛЯ УСТАНОВКИ НА ТРАКТОРАХ"},
            "новых порошковых",
            "Разработка новых порошковых композиций на основе алюминия и кремния.",
        ))


if __name__ == "__main__":
    unittest.main()

