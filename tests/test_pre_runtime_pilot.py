import unittest

from dip_framework.contracts import ROOT
from dip_framework.pre_runtime_pilot import (
    PILOT_DIR,
    SQLitePilotStorage,
    PreRuntimePilotApp,
    build_audit_export_bundle,
    build_http_integration_report,
    build_identity_pilot_report,
    build_live_openapi_contract,
    build_operator_ui_smoke_report,
    sample_decision,
    validate_pre_runtime_pilot,
    write_pre_runtime_pilot,
    write_storage_pilot_report,
)


class PreRuntimePilotTests(unittest.TestCase):
    def test_app_health_readiness_and_openapi_keep_authority_blocked(self) -> None:
        app = PreRuntimePilotApp(ROOT)
        health = app.handle("GET", "/health")
        ready = app.handle("GET", "/ready")
        openapi = build_live_openapi_contract()
        self.assertEqual(health["status"], 200)
        self.assertEqual(ready["status"], 200)
        self.assertFalse(ready["body"]["runtime_authority"])
        self.assertIn("/ready", openapi["paths"])
        self.assertFalse(openapi["x-dip-runtime-authority"])

    def test_identity_and_role_checks_gate_review_actions(self) -> None:
        app = PreRuntimePilotApp(ROOT)
        unauthorized = app.handle("POST", "/api/v1/decisions:intake", sample_decision("unauth-case"))
        forbidden = app.handle(
            "POST",
            "/api/v1/cases/missing-case:approve-review",
            {"actor": "dip-agent"},
            {"Authorization": "Bearer agent-token"},
        )
        self.assertEqual(unauthorized["status"], 401)
        self.assertEqual(forbidden["status"], 403)
        self.assertFalse(unauthorized["body"]["runtime_authority"])

    def test_authorized_intake_review_and_idempotency(self) -> None:
        app = PreRuntimePilotApp(ROOT)
        headers = {
            "Authorization": "Bearer operator-token",
            "Idempotency-Key": "unit-intake-001",
            "X-Correlation-ID": "unit-corr-001",
        }
        first = app.handle("POST", "/api/v1/decisions:intake", sample_decision("unit-idem-case"), headers)
        second = app.handle("POST", "/api/v1/decisions:intake", sample_decision("unit-idem-case"), headers)
        case_id = first["body"]["case_id"]
        approval = app.handle(
            "POST",
            f"/api/v1/cases/{case_id}:approve-review",
            {"actor": "platform-operator"},
            {"Authorization": "Bearer operator-token"},
        )
        self.assertEqual(first["status"], 202)
        self.assertEqual(second["status"], 202)
        self.assertEqual(second["body"]["case_id"], case_id)
        self.assertTrue(second["body"]["idempotent_replay"])
        self.assertEqual(approval["status"], 202)
        self.assertFalse(approval["body"]["executes_anything"])

    def test_sqlite_storage_migration_and_backup_restore(self) -> None:
        report = write_storage_pilot_report(ROOT)
        storage = SQLitePilotStorage(PILOT_DIR / "pre-runtime-pilot.sqlite")
        backup = storage.backup_restore_dry_run(PILOT_DIR / "unit-backup.sql")
        self.assertTrue(report["passed"])
        self.assertTrue(report["migration"]["required_tables_present"])
        self.assertTrue(backup["restore_dry_run_passed"])
        self.assertFalse(report["runtime_authority"])

    def test_audit_export_includes_case_policy_capability_and_product_pack(self) -> None:
        write_pre_runtime_pilot(ROOT)
        bundle = build_audit_export_bundle(ROOT)
        self.assertIn("case_evidence", bundle)
        self.assertIn("policy_gates", bundle)
        self.assertIn("capability_versions", bundle)
        self.assertIn("product_pack_registry", bundle)
        self.assertFalse(bundle["runtime_authority"])

    def test_ui_and_http_reports_pass(self) -> None:
        http = build_http_integration_report(ROOT)
        identity = build_identity_pilot_report(ROOT)
        ui = build_operator_ui_smoke_report(ROOT)
        self.assertTrue(http["passed"])
        self.assertTrue(identity["passed"])
        self.assertTrue(ui["passed"])
        self.assertEqual(http["steps"]["unauthorized_review"], 401)

    def test_write_and_validate_pre_runtime_pilot(self) -> None:
        acceptance = write_pre_runtime_pilot(ROOT)
        validation = validate_pre_runtime_pilot(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertGreaterEqual(acceptance["percent_complete"], 90)
        self.assertFalse(acceptance["runtime_authority"])
        self.assertTrue((PILOT_DIR / "pre-runtime-pilot-acceptance.json").exists())
        self.assertTrue((PILOT_DIR / "http-integration-test-report.json").exists())
        self.assertTrue((PILOT_DIR / "storage-pilot-report.json").exists())


if __name__ == "__main__":
    unittest.main()
