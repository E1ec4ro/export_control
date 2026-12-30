import json
import unittest

from ec_core.screening import (
    check_foreign_agents,
    check_undesirable_organizations,
    detect_export_categories,
    detect_locations,
    detect_verified_topics,
)


class PolicyStore:
    def read_bytes(self, name):
        return b""

    def read_json(self, name):
        if name == "foreign_agents.json":
            return {"agents": [{"name": "Example Person", "aliases": ["E. Person"]}]}
        raise FileNotFoundError(name)


class CoreScreeningTests(unittest.TestCase):
    def test_drone_topics_and_export_categories(self):
        text = "Испытан беспилотный летательный аппарат (БПЛА) для двойного назначения."
        topics = detect_verified_topics(text)
        self.assertEqual(topics[0]["topic"], "Дроны / БПЛА")
        self.assertGreaterEqual(topics[0]["count"], 2)
        self.assertIn("ДН,05", detect_export_categories(text))

    def test_registry_screening_uses_policy_store(self):
        text = "E. Person упомянут в докладе как иностранный агент. Atlantic Council участвовал."
        foreign = check_foreign_agents(text, PolicyStore())
        undesirable = check_undesirable_organizations(text, PolicyStore())
        self.assertTrue(any(item["name"] == "Example Person" for item in foreign))
        self.assertTrue(any(item["name"] == "Atlantic Council" for item in undesirable))
        self.assertTrue(any(item["source"] == "явное указание в тексте" for item in foreign))

    def test_local_location_suggestions_must_be_grounded_in_article(self):
        class Provider:
            def complete(self, messages, *, model, json_mode=False, options=None):
                return json.dumps({"locations": ["г. Магнитогорск", "Марс"]}, ensure_ascii=False)

        locations, status = detect_locations(
            "Исследование выполнено в г. Магнитогорск, ул. Ленина, д. 1.",
            local_provider=Provider(), model="test",
        )
        names = [item["name"] for item in locations]
        self.assertEqual(status, "complete")
        self.assertIn("г. Магнитогорск", names)
        self.assertNotIn("Марс", names)
        self.assertTrue(any("Ленина" in name and "1" in name for name in names))

    def test_location_deduplicates_mgtu_aliases_and_spacing(self):
        text = (
            "Работа выполнена в г. Магнитогорск в МГТУ им. Г.И.Носова, "
            "МГТУ им. Г.И. Носова и ФГБОУ ВО Магнитогорский государственный технический университет."
        )
        locations, _ = detect_locations(text)
        mgtu_entries = [item["name"] for item in locations if "мгту" in item["name"].lower() or "магнитогорск" in item["name"].lower() and "университет" in item["name"].lower()]
        self.assertLessEqual(len(mgtu_entries), 1)
        if mgtu_entries:
            self.assertNotIn("Г.И.Носова", mgtu_entries[0])

    def test_locations_filter_urls_journals_bibliography_and_truncated_cities(self):
        class Provider:
            calls = 0

            def complete(self, messages, *, model, json_mode=False, options=None):
                self.calls += 1
                return json.dumps({
                    "locations": [
                        "г. Санкт-",
                        "г. Санкт-Петербург",
                        "https://orcid.org/0000-0001-2345-6789",
                        "Materials and Design",
                        "Acta Materialia",
                        "Гироскопия и навигация",
                    ]
                }, ensure_ascii=False)

        text = (
            "Исследование выполнено в г. Санкт-\nПетербург.\n"
            "Материалы опубликованы в Materials and Design и Гироскопия и навигация.\n"
            "https://orcid.org/0000-0001-2345-6789\n"
            "Список литературы\n"
            "1. Smith A. Acta Materialia, г. Томск, 2022. http://example.org/123\n"
        ) + ("Ссылка 2. Библиография.\n" * 600)
        provider = Provider()
        locations, _ = detect_locations(text, local_provider=provider, model="test")
        names = [item["name"] for item in locations]
        self.assertIn("г. Санкт-Петербург", names)
        self.assertNotIn("г. Санкт-", names)
        self.assertFalse(any("orcid.org" in n or "http" in n for n in names))
        self.assertFalse(any(n in ("Materials and Design", "Acta Materialia", "Гироскопия и навигация") for n in names))
        self.assertNotIn("г. Томск", names)
        self.assertLessEqual(provider.calls, 4)

        net_locs, _ = detect_locations(
            "В г. Новосибирск описаны ЛВС АСУ ТП, демилитаризованная зона (ДМЗ) и зона корпоративной ЛВС.",
        )
        net_names = [x["name"] for x in net_locs]
        self.assertNotIn("ЛВС АСУ ТП", net_names)
        self.assertNotIn("демилитаризованная зона", net_names)


if __name__ == "__main__":
    unittest.main()
