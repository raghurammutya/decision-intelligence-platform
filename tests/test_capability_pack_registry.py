import unittest

from dip_framework.capability_pack_registry import (
    build_capability_registry,
    build_capability_version_graph,
    build_certification_states,
    build_compatibility_report,
    build_product_pack_contracts,
    build_product_pack_registry,
    validate_capability_pack_registry,
    write_capability_pack_registry,
)
from dip_framework.contracts import ROOT


class CapabilityPackRegistryTests(unittest.TestCase):
    def test_capability_registry_records_versions_without_runtime_invocation(self) -> None:
        registry = build_capability_registry()
        self.assertGreaterEqual(registry["capability_count"], 1)
        self.assertFalse(registry["marketplace_execution_authority"])
        self.assertFalse(registry["runtime_authority"])
        self.assertTrue(all(item["runtime_invocation_allowed"] is False for item in registry["capabilities"]))

    def test_capability_version_graph_includes_dependencies(self) -> None:
        registry = build_capability_registry()
        graph = build_capability_version_graph(registry)
        self.assertGreaterEqual(len(graph["nodes"]), 1)
        self.assertGreaterEqual(len(graph["edges"]), 1)
        self.assertFalse(graph["runtime_authority"])

    def test_certification_states_keep_runtime_blocked(self) -> None:
        states = build_certification_states(build_capability_registry())
        self.assertIn("candidate", states["allowed_states"])
        self.assertIn("certified", states["allowed_states"])
        self.assertEqual(states["certified_capability_count"], 0)
        self.assertFalse(states["runtime_integration_authorized"])

    def test_product_pack_contracts_require_sections_and_no_runtime(self) -> None:
        contracts = build_product_pack_contracts()
        self.assertIn("runtime_authority", contracts["required_sections"])
        self.assertTrue(all(item["declares_all_required_sections"] for item in contracts["products"]))
        self.assertFalse(contracts["runtime_integration_authorized"])
        self.assertFalse(contracts["production_decision_execution_authorized"])

    def test_product_pack_compatibility_is_checked(self) -> None:
        registry = build_capability_registry()
        packs = build_product_pack_registry()
        report = build_compatibility_report(registry, packs)
        self.assertTrue(report["compatible"])
        self.assertFalse(report["marketplace_execution_authority"])
        self.assertTrue(all(item["compatible"] for item in report["checks"]))

    def test_write_and_validate_capability_pack_registry(self) -> None:
        acceptance = write_capability_pack_registry(ROOT)
        validation = validate_capability_pack_registry(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertTrue((ROOT / "reports/capability-pack-registry/capability-registry.json").exists())
        self.assertTrue((ROOT / "reports/capability-pack-registry/product-pack-registry.json").exists())
        self.assertTrue((ROOT / "reports/capability-pack-registry/iteration-d-acceptance.json").exists())
        self.assertFalse(acceptance["marketplace_execution_authority"])


if __name__ == "__main__":
    unittest.main()
