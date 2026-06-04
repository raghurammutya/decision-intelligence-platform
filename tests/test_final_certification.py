import unittest

from dip_framework.contracts import ROOT
from dip_framework.final_certification import (
    CERT_DIR,
    CERT_TABLES,
    CertifiedPilotStorage,
    build_deployment_validation_report,
    build_dip_100_acceptance,
    build_durable_storage_certification,
    build_http_service_certification,
    build_identity_integration_report,
    build_operator_ui_workflow_acceptance,
    build_release_certification_pack,
    build_security_hardening_report,
    validate_pilot_certification,
    write_pilot_certification,
)


class FinalCertificationTests(unittest.TestCase):
    def test_identity_integration_blocks_ai_approval(self) -> None:
        report = build_identity_integration_report(ROOT)
        self.assertTrue(report["passed"])
        self.assertTrue(report["ai_can_propose"])
        self.assertFalse(report["ai_can_approve"])
        self.assertFalse(report["production_idp_integrated"])
        self.assertFalse(report["runtime_authority"])

    def test_certified_storage_has_migration_idempotency_and_audit_tables(self) -> None:
        report = build_durable_storage_certification(ROOT)
        self.assertTrue(report["passed"])
        self.assertTrue(report["request_audit_log_ready"])
        self.assertTrue(report["persistent_idempotency_ready"])
        self.assertFalse(report["postgres_adapter_contract"]["live_postgres_connected"])
        for table in CERT_TABLES:
            self.assertIn(table, report["migration"]["tables"])

    def test_http_service_wrapper_is_observed(self) -> None:
        report = build_http_service_certification(ROOT)
        self.assertTrue(report["passed"])
        self.assertEqual(report["health_status"], 200)
        self.assertEqual(report["readiness_status"], 200)
        self.assertTrue(report["idempotent_replay_observed"])
        self.assertFalse(report["runtime_authority"])

    def test_operator_ui_release_deployment_and_security_reports_pass(self) -> None:
        storage = build_durable_storage_certification(ROOT)
        self.assertTrue(storage["passed"])
        ui = build_operator_ui_workflow_acceptance(ROOT)
        release = build_release_certification_pack(ROOT)
        deployment = build_deployment_validation_report(ROOT)
        security = build_security_hardening_report(ROOT)
        self.assertTrue(ui["passed"])
        self.assertTrue(release["passed"])
        self.assertEqual(release["release_state"], "pilot_certified")
        self.assertFalse(release["production_promotion_allowed"])
        self.assertTrue(deployment["passed"])
        self.assertTrue(security["passed"])

    def test_100_acceptance_preserves_blocked_authority(self) -> None:
        reports = {
            "identity": build_identity_integration_report(ROOT),
            "durable_storage": build_durable_storage_certification(ROOT),
            "http_service": build_http_service_certification(ROOT),
            "operator_ui": build_operator_ui_workflow_acceptance(ROOT),
            "release": build_release_certification_pack(ROOT),
            "deployment": build_deployment_validation_report(ROOT),
            "security": build_security_hardening_report(ROOT),
        }
        acceptance = build_dip_100_acceptance(reports)
        self.assertTrue(acceptance["passed"])
        self.assertEqual(acceptance["percent_complete"], 100)
        self.assertFalse(acceptance["production_authoritative"])
        self.assertFalse(acceptance["runtime_authority"])

    def test_write_and_validate_pilot_certification(self) -> None:
        acceptance = write_pilot_certification(ROOT)
        validation = validate_pilot_certification(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertEqual(acceptance["percent_complete"], 100)
        self.assertTrue((CERT_DIR / "dip-100-percent-acceptance.json").exists())
        self.assertTrue((CERT_DIR / "http-service-certification.json").exists())

    def test_certified_storage_class_can_migrate_directly(self) -> None:
        storage = CertifiedPilotStorage(ROOT / "reports" / "pilot-certification" / "unit-certified.sqlite")
        migration = storage.migrate_certified()
        self.assertTrue(migration["required_tables_present"])
        self.assertTrue(migration["versioned_migrations_observed"])
        self.assertFalse(migration["production_migration_executed"])


if __name__ == "__main__":
    unittest.main()
