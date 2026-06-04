import unittest

from dip_framework.contracts import ROOT
from dip_framework.production_readiness import (
    build_api_readiness_contract,
    build_cross_iteration_audit,
    build_database_adapter_contract,
    build_deployment_topology_contract,
    build_environment_readiness_contract,
    build_migration_evidence_contract,
    build_operator_ui_index,
    build_product_progress_report,
    validate_production_readiness,
    write_production_readiness,
)


class ProductionReadinessTests(unittest.TestCase):
    def test_database_adapter_contract_is_contract_only(self) -> None:
        contract = build_database_adapter_contract()
        self.assertEqual(contract["adapter"], "postgres_contract_only")
        self.assertFalse(contract["live_connection_observed"])
        self.assertFalse(contract["delete_authority"])
        self.assertFalse(contract["runtime_authority"])

    def test_migration_evidence_does_not_execute_production_migration(self) -> None:
        contract = build_migration_evidence_contract()
        self.assertFalse(contract["production_migration_executed"])
        self.assertFalse(contract["write_access"])
        self.assertIn("rollback_plan_missing", contract["blocked_claims"])

    def test_environment_and_deployment_contracts_remain_non_authoritative(self) -> None:
        environment = build_environment_readiness_contract()
        deployment = build_deployment_topology_contract()
        self.assertTrue(any(item["name"] == "local" and item["observed"] for item in environment["environments"]))
        self.assertFalse(environment["runtime_authority"])
        self.assertEqual(deployment["deployment_target"], "contract_only")
        self.assertFalse(deployment["production_decision_authority"])

    def test_api_readiness_has_error_idempotency_and_auth_boundaries(self) -> None:
        contract = build_api_readiness_contract()
        self.assertIn("case_review", contract["route_groups"])
        self.assertIn("error", contract["error_model"]["fields"])
        self.assertTrue(contract["idempotency_contract"]["required_for_commands"])
        self.assertFalse(contract["auth_boundary"]["anonymous_production_access_allowed"])

    def test_operator_ui_index_is_generated(self) -> None:
        index = build_operator_ui_index(ROOT)
        self.assertIn("review_queue", index["workspace_sections"])
        self.assertTrue((ROOT / "reports/production-readiness/operator-index.html").exists())
        self.assertFalse(index["runtime_authority"])

    def test_cross_iteration_audit_and_progress_report(self) -> None:
        write_production_readiness(ROOT)
        audit = build_cross_iteration_audit(ROOT)
        progress = build_product_progress_report(audit)
        self.assertIn("A", audit["completed_iterations"])
        self.assertGreaterEqual(progress["percent_complete"], 70)
        self.assertFalse(progress["runtime_authority"])

    def test_write_and_validate_production_readiness(self) -> None:
        acceptance = write_production_readiness(ROOT)
        validation = validate_production_readiness(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertFalse(acceptance["production_ready"])
        self.assertTrue((ROOT / "reports/production-readiness/iteration-e-acceptance.json").exists())
        self.assertTrue((ROOT / "reports/production-readiness/product-progress-report.json").exists())
        self.assertTrue((ROOT / "reports/production-readiness/production-readiness-without-runtime-authority.json").exists())


if __name__ == "__main__":
    unittest.main()
