from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ec_core.policy_store import DirectoryPolicyStore, PackedPolicyStore
from ec_core.fstec import FSTEC_ORDER_FILES, build_order_evidence, extract_it_ot_candidates
from ec_core.screening import check_foreign_agents, check_undesirable_organizations
from scripts.build_policy_pack import POLICY_FILES, build_pack


class PolicyPackIntegrationTests(unittest.TestCase):
    def test_pack_round_trips_every_shipped_policy_byte_for_byte(self):
        data_dir = ROOT / "data"
        source = DirectoryPolicyStore(data_dir)
        expected = {name for name in POLICY_FILES if (data_dir / name).is_file()}
        expected.update(path.name for path in data_dir.glob("Приказ ФСТЭК*.rtf"))
        undesirable = data_dir / "Нежелательные организации.xlsx"
        if undesirable.is_file():
            expected.add(undesirable.name)
        self.assertTrue(expected, "policy source set should not be empty")

        with tempfile.TemporaryDirectory() as temp_dir:
            pack_path = Path(temp_dir) / "policy.pack"
            manifest = build_pack(ROOT, pack_path, "test-policy")
            packed = PackedPolicyStore(pack_path)

            self.assertEqual(set(manifest["files"]), expected)
            for name in sorted(expected):
                with self.subTest(policy_file=name):
                    self.assertEqual(packed.read_bytes(name), source.read_bytes(name))

            required = {
                "export_control_1299_flat.json",
                "foreign_agents.json",
                "Нежелательные организации.xlsx",
            } | set(FSTEC_ORDER_FILES.values())
            self.assertTrue(required.issubset(set(manifest["files"])))

    def test_screening_and_fstec_golden_results_match_across_store_types(self):
        data_dir = ROOT / "data"
        directory_store = DirectoryPolicyStore(data_dir)
        with tempfile.TemporaryDirectory() as temp_dir:
            pack_path = Path(temp_dir) / "policy.pack"
            build_pack(ROOT, pack_path, "test-policy")
            packed_store = PackedPolicyStore(pack_path)
            agents = directory_store.read_json("foreign_agents.json").get("agents", [])
            agent = next(item["name"] for item in agents if item.get("name"))
            text = f"На объекте КИИ работает SCADA. Упомянуты {agent} и Atlantic Council."

            results = []
            for store in (directory_store, packed_store):
                candidates = extract_it_ot_candidates(text)
                results.append({
                    "fstec_evidence": build_order_evidence(candidates, store),
                    "foreign_agents": check_foreign_agents(text, store),
                    "undesirable_orgs": check_undesirable_organizations(text, store),
                })
            self.assertEqual(results[0], results[1])
            self.assertTrue(results[0]["fstec_evidence"])
            self.assertTrue(results[0]["foreign_agents"])
            self.assertTrue(results[0]["undesirable_orgs"])


if __name__ == "__main__":
    unittest.main()
