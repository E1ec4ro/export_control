import unittest
import json
import sys
import tempfile
import zipfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ec_core import analyze_document
from ec_core.contracts import AnalysisRequest, AnalysisResult
from ec_core.policy_store import DirectoryPolicyStore, PackedPolicyStore
from ec_core.providers import OllamaProvider, OpenAICompatibleProvider
from ec_core.version import product_version_info
from ec_core.quality import (
    build_ranked_codes,
    clean_tnved_code,
    remove_electrical_false_positives,
    selected_codes,
    validate_control_list_links,
)
from ec_core import export_control as ec_service


class QualityRulesTests(unittest.TestCase):

    def test_engine_facade_preserves_legacy_candidate_detection(self):
        text = 'Бериллиевый сплав с массовой долей бериллия 3% используется в эксперименте.'
        legacy = ec_service.build_analysis_payload(text).get('candidates', [])
        result = analyze_document(text, {'filename': 'fixture.txt'})
        self.assertEqual(
            [item.get('term') for item in result.candidates],
            [item.get('term') for item in remove_electrical_false_positives(text, legacy)],
        )
        self.assertEqual(result.metadata['candidate_count'], len(result.candidates))

    def test_ollama_provider_uses_injected_client(self):
        seen = {}

        def fake_chat(**kwargs):
            seen.update(kwargs)
            return {'message': {'content': '{"ok": true}'}}

        provider = OllamaProvider(chat=fake_chat)
        result = provider.complete(
            [{'role': 'user', 'content': 'return json'}],
            model='fake-model', json_mode=True, options={'num_predict': 40},
        )
        self.assertEqual(result, '{"ok": true}')
        self.assertEqual(seen['format'], 'json')
        self.assertEqual(seen['options']['num_predict'], 40)

    def test_openai_compatible_provider_uses_injected_client(self):
        seen = {}

        class Completions:
            def create(self, **kwargs):
                seen.update(kwargs)
                return SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(content='{"status":"ok"}'))])

        client = SimpleNamespace(chat=SimpleNamespace(
            completions=Completions()))
        provider = OpenAICompatibleProvider(client)
        result = provider.complete(
            [{'role': 'user', 'content': 'return json'}],
            model='fake-model', json_mode=True,
            options={'max_tokens': 80, 'temperature': 0},
        )
        self.assertEqual(result, '{"status":"ok"}')
        self.assertEqual(seen['response_format'], {'type': 'json_object'})
        self.assertEqual(seen['max_tokens'], 80)

    def test_analysis_contract_is_json_compatible(self):
        request = AnalysisRequest('test', {'filename': 'a.txt'}, {'mode': 'fast'})
        self.assertEqual(request.document_metadata['filename'], 'a.txt')
        result = AnalysisResult(candidates=[{'term': 'GaN'}], warnings=['review'])
        self.assertEqual(json.loads(json.dumps(result.to_dict()))['candidates'][0]['term'], 'GaN')

    def test_web_report_projection_preserves_data_and_does_not_invent_assessments(self):
        result = AnalysisResult(
            author_keywords=['БПЛА'],
            candidates=[{'term': 'бериллий'}],
            fstec_evidence=[{
                'orders': [
                    {'order_name': 'Приказ ФСТЭК №17'},
                    {'order_name': 'Приказ ФСТЭК №17'},
                    {'order_name': 'Приказ ФСТЭК №31'},
                ],
            }],
            warnings=['review'],
            tnved=[{'code': '8105'}],
            metadata={
                'fundamental_assessment': {'status': 'not_configured'},
                'keywords_llm_status': 'not_configured',
                'state_secret_hits': [{'term': 'fixture'}],
            },
        )
        payload = result.to_web_report_dict()
        self.assertEqual(payload['article_keywords'], ['БПЛА'])
        self.assertEqual(payload['tn_ved_codes'], payload['tnved'])
        self.assertEqual(payload['export_control_candidates'], payload['candidates'])
        self.assertEqual(payload['fundamental_status'], 'not_configured')
        self.assertEqual(payload['state_secret_hits'], [{'term': 'fixture'}])
        self.assertEqual(payload['keyword_extraction_status'], 'not_configured')
        self.assertEqual(payload['warning'], 'review')
        self.assertEqual(payload['applied_order'], 'Приказ ФСТЭК №17, Приказ ФСТЭК №31')
        self.assertIsNone(payload['is_fundamental_science'])
        self.assertIsNone(payload['risk_level'])
        self.assertNotIn('risk_level', result.to_dict())

    def test_version_uses_pack_identity_when_build_environment_is_absent(self):
        with patch.dict('os.environ', {}, clear=True):
            version = product_version_info({
                'source_revision': 'a' * 40,
                'build_date': '2026-09-24T10:00:00+00:00',
                'policy_version': '2026.09',
            })
        self.assertEqual(version['commit'], 'a' * 40)
        self.assertEqual(version['build'], '2026-09-24T10:00:00+00:00')
        self.assertEqual(version['policy_version'], '2026.09')

    def test_explicit_version_environment_overrides_pack_identity(self):
        with patch.dict('os.environ', {
            'MSTU_BUILD_COMMIT': 'release-commit',
            'MSTU_BUILD_ID': 'ci-2026-09-24',
        }, clear=True):
            version = product_version_info({
                'source_revision': 'pack-commit', 'build_date': 'pack-date',
            })
        self.assertEqual(version['commit'], 'release-commit')
        self.assertEqual(version['build'], 'ci-2026-09-24')

    def test_directory_policy_store_prevents_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'policy.json').write_text('{"ok": true}', encoding='utf-8')
            store = DirectoryPolicyStore(root)
            self.assertTrue(store.read_json('policy.json')['ok'])
            with self.assertRaises(ValueError):
                store.read_bytes('../outside.json')

    def test_packed_policy_store_checks_manifest_hashes(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            pack_path = Path(tmp) / 'policy.pack'
            payload = b'{"version": 1}'
            manifest = {
                'format_version': 1,
                'policy_version': 'test',
                'build_date': '2026-09-23T00:00:00+00:00',
                'source_revision': 'test-revision',
                'signature': None,
                'files': {'rules.json': {'sha256': hashlib.sha256(payload).hexdigest()}},
            }
            with zipfile.ZipFile(pack_path, 'w') as archive:
                archive.writestr('manifest.json', json.dumps(manifest))
                archive.writestr('rules.json', payload)
            store = PackedPolicyStore(pack_path)
            self.assertEqual(store.read_json('rules.json')['version'], 1)
            self.assertEqual(store.metadata['policy_version'], 'test')

            manifest['files']['rules.json']['sha256'] = '0' * 64
            with zipfile.ZipFile(pack_path, 'w') as archive:
                archive.writestr('manifest.json', json.dumps(manifest))
                archive.writestr('rules.json', payload)
            corrupted = PackedPolicyStore(pack_path)
            with self.assertRaises(ValueError):
                corrupted.read_bytes('rules.json')

    def test_accepts_only_supported_tnved_lengths(self):
        self.assertEqual(clean_tnved_code('8806 21 000 1'), '8806210001')
        self.assertEqual(clean_tnved_code('8806'), '8806')
        self.assertEqual(clean_tnved_code('12345'), '')

    def test_ranks_by_article_mentions_and_preserves_exact_code(self):
        article = 'бериллий бериллий бериллий; графит.'
        codes = build_ranked_codes(article, [
            {'tnved_hint': '3801', 'term': 'графит', 'description': 'Графит'},
            {'tnved_hint': '8112 12 000 0', 'term': 'бериллий', 'description': 'Бериллий'},
        ])
        self.assertEqual([row['code'] for row in codes], ['8112120000', '3801'])
        self.assertEqual(codes[0]['mentions_count'], 3)
        self.assertTrue(all(row['selected'] for row in codes))

    def test_excludes_ambiguous_material_from_electrical_context(self):
        items = [{'term': 'магний', 'context': 'Магний упомянут в описании электрической сети.'}]
        self.assertEqual(remove_electrical_false_positives('Электрическая сеть', items), [])

    def test_keeps_material_when_local_characteristics_are_present(self):
        items = [{'term': 'бериллий', 'article_context': 'Бериллиевый сплав: массовая доля бериллия 3%.'}]
        self.assertEqual(len(remove_electrical_false_positives('Электрический привод', items)), 1)

    def test_selected_codes_respects_expert_choice(self):
        result = selected_codes([
            {'code': '8806210001', 'selected': True},
            {'code': '3801', 'selected': False},
        ])
        self.assertEqual(result, [{'code': '8806210001', 'selected': True}])

    def test_does_not_truncate_confirmed_codes(self):
        real_codes = ['3801', '7204', '7404', '8104', '8504', '9013']
        terms = ['графит', 'сталь', 'медь', 'магний', 'преобразователь', 'оптика']
        article = ' '.join(terms)
        sources = [
            {'tnved_hint': real_codes[i], 'term': term, 'description': term}
            for i, term in enumerate(terms)
        ]
        self.assertEqual(len(build_ranked_codes(article, sources)), 6)

    def test_requires_exact_local_control_position(self):
        candidates = [{'term': 'бериллий', 'decree': '1299', 'id': '1.3.10'}]
        wrong = validate_control_list_links([
            {'term': 'бериллий', 'clause': 'Постановление №1299, п.1.2'}], candidates)[0]
        right = validate_control_list_links([
            {'term': 'бериллий', 'clause': 'Постановление №1299, п.1.3.10'}], candidates)[0]
        self.assertFalse(wrong['control_link_verified'])
        self.assertTrue(right['control_link_verified'])

    def test_material_names_do_not_match_similar_electrical_words(self):
        payload = ec_service.build_analysis_payload(
            'Электронный луч направляется магнитным полем; график процесса построен.'
        )
        terms = {item['term'] for item in payload['candidates']}
        self.assertNotIn('магний', terms)
        self.assertNotIn('графит', terms)
        toxin_payload = ec_service.build_analysis_payload('Очистка от токсичных компонентов выхлопа.')
        self.assertNotIn('токсин', {item['term'] for item in toxin_payload['candidates']})

    def test_fstec_isolated_candidates_exclude_non_it_objects(self):
        from ec_core.fstec import extract_it_ot_candidates

        text = (
            'Ферментер и биореактор используются в стенде. '
            'АСУ ТП использует ПЛК, SCADA и промышленную сеть Ethernet. '
            'Объект КИИ защищён межсетевым экраном и шифрованием AES-256.'
        )
        terms = {item['term'] for item in extract_it_ot_candidates(text)}
        self.assertTrue({'АСУ ТП', 'ПЛК', 'SCADA', 'КИИ', 'шифрование'} <= terms)
        self.assertNotIn('ферментер', terms)
        self.assertNotIn('биореактор', terms)

    def test_validate_links_enforces_below_threshold_and_b42_strips_allcaps_title(self):
        from ec_core.quality import comparison_text

        cands = [{
            'id': '3.1.1::частотные преобразователи',
            'decree': '1286',
            'term': 'частотные преобразователи',
            'tnved_hint': '850440',
            'article_context': 'СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ РЕГУЛИРОВАНИЯ ПРИВОДОВ Горно-обогательное производство использует ЧРП на 50 Гц.',
            'threshold': '≥ 600 Гц',
            'line_metrics': [{'raw': '50 Гц', 'value': 50.0, 'unit': 'Гц'}],
            'param_status': 'below_threshold',
            'legal_position_verified': True,
        }]
        checked = validate_control_list_links([{
            'term': 'частотные преобразователи',
            'candidate_id': '3.1.1::частотные преобразователи',
            'decree': '1286',
            'clause': 'Постановление №1286, позиция 3.1.1',
            'status': 'Требует уточнения',
            'tnved_hint': '850440',
        }], cands)
        self.assertEqual(checked[0]['status'], 'Не контролируется')
        self.assertTrue(checked[0]['control_link_verified'])

        b42 = comparison_text({
            'term': 'частотные преобразователи',
            'decree': '1286',
            'clause': 'Постановление №1286, позиция 3.1.1',
            'status': 'Не контролируется',
            'tnved_hint': '850440',
            'article_context': cands[0]['article_context'],
            'threshold': '≥ 600 Гц',
        })
        self.assertNotIn('СОВЕРШЕНСТВОВАНИЕ ПРИНЦИПОВ', b42)
        self.assertIn('Горно-обогательное производство', b42)


if __name__ == '__main__':
    unittest.main()
