import unittest

from dip_framework.contracts import ROOT
from dip_framework.service_foundation import (
    LocalJsonStorageAdapter,
    build_openapi_contract,
    build_route_registry,
    build_storage_contract,
    validate_service_foundation,
    write_service_foundation,
)


class ServiceFoundationTests(unittest.TestCase):
    def test_route_registry_is_pre_runtime(self) -> None:
        registry = build_route_registry()
        self.assertGreaterEqual(registry["route_count"], 1)
        self.assertFalse(registry["runtime_authority"])
        self.assertFalse(registry["write_access"])
        self.assertTrue(all(route["runtime_authority"] is False for route in registry["routes"]))

    def test_openapi_contract_carries_dip_authority_flags(self) -> None:
        contract = build_openapi_contract()
        self.assertEqual(contract["openapi"], "3.1.0")
        self.assertFalse(contract["x-dip-runtime-authority"])
        self.assertFalse(contract["x-dip-write-access"])
        self.assertIn("/api/v1/decisions:intake", contract["paths"])

    def test_local_json_storage_adapter_round_trips(self) -> None:
        adapter = LocalJsonStorageAdapter(ROOT / "reports" / "service-foundation" / "test-storage")
        adapter.write_json("round-trip.json", {"ok": True, "runtime_authority": False})
        payload = adapter.read_json("round-trip.json")
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["runtime_authority"])

    def test_storage_contract_blocks_external_write_adapters(self) -> None:
        contract = build_storage_contract()
        self.assertEqual(contract["adapter"], "local_json")
        self.assertFalse(contract["durable_database_attached"])
        self.assertFalse(contract["external_write_access"])
        self.assertIn("production_durable_database_not_attached", contract["blocked_claims"])

    def test_service_foundation_evidence_and_validation(self) -> None:
        readiness = write_service_foundation(ROOT)
        validation = validate_service_foundation(ROOT)
        self.assertTrue(readiness["passed"])
        self.assertTrue(validation["passed"])
        self.assertTrue((ROOT / "reports/service-foundation/route-registry.json").exists())
        self.assertTrue((ROOT / "reports/service-foundation/openapi-contract.json").exists())
        self.assertTrue((ROOT / "reports/service-foundation/storage-contract.json").exists())
        self.assertTrue((ROOT / "reports/service-foundation/api-service-readiness.json").exists())
        self.assertTrue((ROOT / "reports/service-foundation/iteration-a-acceptance.json").exists())
        self.assertFalse(readiness["runtime_authority"])


if __name__ == "__main__":
    unittest.main()
