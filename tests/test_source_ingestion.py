import unittest

from dip_framework.contracts import ROOT
from dip_framework.source_ingestion import (
    SOURCE_INGESTION_DIR,
    SupportTicketAdapter,
    TradingOrderAdapter,
    TradingTickerAdapter,
    attach_projection_to_case,
    build_adapter_certification_cli_report,
    build_adapter_certification_expansion_report,
    build_adapter_interface_implementation_report,
    build_batch_import_contract,
    build_case_source_evidence_panel_report,
    build_decision_evidence_attachment_gate_report,
    build_dev_source_probe_runner_report,
    build_dev_rest_probe_harness_report,
    build_operator_source_dashboard_summary,
    build_operator_source_panel_report,
    build_pack_adapter_certification_report,
    build_pack_source_fixture_report,
    build_pack_onboarding_template_report,
    build_pack_certification_promotion_report,
    build_pack_source_adoption_report,
    build_projection_persistence_report,
    build_projection_contract,
    build_projection_query_api_report,
    build_quarantine_review_workflow,
    build_quarantine_review_api_report,
    build_realtime_ingestion_contract,
    build_real_api_ingestion_harness_report,
    build_replay_snapshot_report,
    build_source_case_attachment_report,
    build_source_attachment_view_report,
    build_source_adapter_config_report,
    build_source_adapter_sdk_report,
    build_source_freshness_monitor_report,
    build_source_http_routes_report,
    build_source_ingestion_audit_bundle,
    build_source_operational_summary_report,
    build_source_policy_gate_report,
    build_source_quality_scoring_report,
    build_source_registry,
    build_source_review_workflow_report,
    build_source_schema_registry,
    build_source_spine_envelope,
    build_source_quality_gate_report,
    build_shared_context_bridge_report,
    build_shared_context_registry_report,
    build_source_replay_pack_report,
    build_source_review_backlog_prioritization_report,
    evaluate_source_policy_gate,
    certify_adapter,
    get_projection,
    ingest_source_payload,
    list_projections,
    validate_source_ingestion,
    validate_source_spine_envelope,
    write_source_ingestion,
)


class SourceIngestionTests(unittest.TestCase):
    def test_source_registry_keeps_domain_sources_out_of_core(self) -> None:
        registry = build_source_registry()
        services = {item["source_service"] for item in registry["adapters"]}
        self.assertIn("ticker_service", services)
        self.assertIn("support_service", services)
        self.assertTrue(registry["dip_owns_governed_projections_only"])
        self.assertFalse(registry["runtime_authority"])

    def test_spine_envelope_adds_mandatory_metadata(self) -> None:
        envelope = build_source_spine_envelope(
            raw_payload={"symbol": "NIFTY", "last_price": 22500.5},
            adapter_id="trading-pack.ticker.adapter.v1",
            source_event_id="ticker-unit-001",
            correlation_id="corr-unit-001",
            idempotency_key="ticker:NIFTY:unit",
        )
        self.assertEqual(envelope["product_pack"], "trading-pack")
        self.assertEqual(envelope["source_service"], "ticker_service")
        self.assertEqual(envelope["evidence"]["classification"], "observed")
        self.assertFalse(envelope["authority"]["execution_authority"])
        self.assertFalse(envelope["authority"]["mutation_authority"])
        self.assertTrue(envelope["privacy"]["no_secrets"])
        self.assertIn("source_payload_hash", envelope["lineage"])

    def test_validator_rejects_authority_leakage(self) -> None:
        envelope = build_source_spine_envelope(
            raw_payload={"order_id": "order-1"},
            adapter_id="trading-pack.order.adapter.v1",
            source_event_id="order-unit-001",
            correlation_id="corr-unit-002",
            idempotency_key="order:unit",
        )
        envelope["authority"]["broker_write_authority"] = True
        validation = validate_source_spine_envelope(envelope)
        self.assertFalse(validation["valid"])
        self.assertTrue(any("broker_write_authority" in item for item in validation["failures"]))
        self.assertFalse(validation["runtime_authority"])

    def test_ingestion_accepts_valid_projection_and_quarantines_invalid(self) -> None:
        accepted = ingest_source_payload(
            raw_payload={"ticket_id": "ticket-1", "status": "open"},
            adapter_id="support-pack.ticket.adapter.v1",
            source_event_id="ticket-unit-001",
            correlation_id="corr-ticket-001",
            idempotency_key="ticket:unit",
            root=ROOT,
        )
        self.assertTrue(accepted["accepted"])
        self.assertFalse(accepted["quarantined"])
        self.assertTrue((SOURCE_INGESTION_DIR / "projection-store.jsonl").exists())

    def test_projection_contract_keeps_realtime_non_authoritative(self) -> None:
        contract = build_projection_contract()
        self.assertIn("realtime_event", contract["ingestion_modes"])
        self.assertFalse(contract["realtime_authoritative"])
        self.assertFalse(contract["runtime_authority"])
        self.assertIn("source_spine_envelope", contract["mandatory_path"])

    def test_write_and_validate_source_ingestion(self) -> None:
        acceptance = write_source_ingestion(ROOT)
        validation = validate_source_ingestion(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertTrue(acceptance["quarantine_ready"])
        self.assertTrue((SOURCE_INGESTION_DIR / "source-ingestion-acceptance.json").exists())
        self.assertTrue((SOURCE_INGESTION_DIR / "quarantine.jsonl").exists())

    def test_adapter_sdk_and_schema_registry_are_pack_owned(self) -> None:
        sdk = build_source_adapter_sdk_report()
        registry = build_source_schema_registry()
        self.assertTrue(sdk["passed"])
        self.assertIn("map_raw_to_projection", sdk["adapter_interface"])
        self.assertTrue(sdk["pack_owned_mapping"])
        self.assertTrue(sdk["dip_owned_governance_envelope"])
        self.assertTrue(registry["passed"])
        self.assertGreaterEqual(registry["schema_count"], 5)
        self.assertFalse(registry["runtime_authority"])

    def test_real_api_harness_sanitizes_sensitive_fields(self) -> None:
        report = build_real_api_ingestion_harness_report(ROOT)
        self.assertTrue(report["passed"])
        self.assertFalse(report["live_source_called"])
        self.assertIn("api_key", report["sensitive_fields_removed"])
        self.assertNotIn("api_key", report["sanitized_response_shape"])
        self.assertFalse(report["runtime_authority"])

    def test_realtime_and_batch_contracts_are_non_authoritative(self) -> None:
        realtime = build_realtime_ingestion_contract()
        batch = build_batch_import_contract()
        self.assertTrue(realtime["rest_recovery_uri_required"])
        self.assertFalse(realtime["authoritative_for_decisions"])
        self.assertTrue(batch["row_level_spine_required"])
        self.assertTrue(batch["replay_snapshot_required"])
        self.assertFalse(batch["runtime_authority"])

    def test_quarantine_quality_and_pack_certification_reports(self) -> None:
        accepted = ingest_source_payload(
            raw_payload={"symbol": "NIFTY", "last_price": 22500.5},
            adapter_id="trading-pack.ticker.adapter.v1",
            source_event_id="ticker-cert-001",
            correlation_id="corr-cert-001",
            idempotency_key="ticker:cert:001",
            root=ROOT,
        )
        unsafe = build_source_spine_envelope(
            raw_payload={"order_id": "order-unsafe"},
            adapter_id="trading-pack.order.adapter.v1",
            source_event_id="order-cert-unsafe-001",
            correlation_id="corr-cert-002",
            idempotency_key="order:cert:unsafe",
        )
        unsafe["authority"]["execution_authority"] = True
        unsafe_record = {
            "envelope": unsafe,
            "validation": validate_source_spine_envelope(unsafe),
            "accepted": False,
            "quarantined": True,
        }
        quarantine = build_quarantine_review_workflow(unsafe_record)
        quality = build_source_quality_gate_report([accepted, unsafe_record])
        certification = build_pack_adapter_certification_report(build_source_registry(), [accepted, unsafe_record])
        self.assertTrue(quarantine["passed"])
        self.assertEqual(quarantine["items"][0]["reviewer_disposition"], "pending_review")
        self.assertTrue(quality["passed"])
        self.assertGreaterEqual(quality["quarantined_count"], 1)
        self.assertTrue(certification["passed"])
        self.assertFalse(certification["runtime_authority"])

    def test_real_adapter_classes_certify_without_authority(self) -> None:
        for adapter in [TradingTickerAdapter(), TradingOrderAdapter(), SupportTicketAdapter()]:
            result = certify_adapter(adapter)
            self.assertTrue(result["passed"])
            self.assertTrue(result["redaction_valid"])
            self.assertTrue(result["authority_denied"])
            self.assertFalse(result["runtime_authority"])
        interface = build_adapter_interface_implementation_report()
        cli = build_adapter_certification_cli_report("trading-pack.ticker.adapter.v1")
        self.assertTrue(interface["passed"])
        self.assertTrue(cli["passed"])

    def test_projection_query_api_and_case_attachment(self) -> None:
        write_source_ingestion(ROOT)
        query = list_projections(ROOT)
        report = build_projection_query_api_report(ROOT)
        projection_id = query["items"][0]["projection_id"]
        projection = get_projection(projection_id, ROOT)
        attachment = attach_projection_to_case(projection_id, "source-test-case", ROOT)
        attachment_report = build_source_case_attachment_report(ROOT)
        self.assertGreaterEqual(query["count"], 1)
        self.assertIsNotNone(projection)
        self.assertFalse(projection["raw_payload_returned"])
        self.assertEqual(attachment["case_id"], "source-test-case")
        self.assertTrue(report["passed"])
        self.assertTrue(attachment_report["passed"])

    def test_quarantine_review_api_replay_pack_reports_and_dashboard(self) -> None:
        write_source_ingestion(ROOT)
        quarantine = build_quarantine_review_api_report(ROOT)
        replay = build_replay_snapshot_report(ROOT)
        adoption = build_pack_source_adoption_report(ROOT)
        dashboard = build_operator_source_dashboard_summary(ROOT)
        dev_probe = build_dev_rest_probe_harness_report(ROOT)
        self.assertTrue(quarantine["passed"])
        self.assertFalse(quarantine["auto_release"])
        self.assertTrue(replay["passed"])
        self.assertTrue(adoption["passed"])
        self.assertTrue(dashboard["passed"])
        self.assertGreaterEqual(dashboard["accepted_count"], 1)
        self.assertTrue(dev_probe["passed"])

    def test_dev_observed_configs_fixtures_and_probe_runner(self) -> None:
        config = build_source_adapter_config_report(ROOT)
        fixtures = build_pack_source_fixture_report(ROOT)
        probes = build_dev_source_probe_runner_report(ROOT)
        self.assertTrue(config["passed"])
        self.assertTrue(fixtures["passed"])
        self.assertTrue(probes["passed"])
        self.assertFalse(probes["live_calls_executed"])
        self.assertFalse(probes["secrets_reported"])

    def test_projection_persistence_http_routes_and_operator_panel(self) -> None:
        write_source_ingestion(ROOT)
        persistence = build_projection_persistence_report(ROOT)
        http = build_source_http_routes_report(ROOT)
        panel = build_operator_source_panel_report(ROOT)
        audit = build_source_ingestion_audit_bundle(ROOT)
        self.assertTrue(persistence["passed"])
        self.assertGreaterEqual(persistence["seed"]["counts"]["source_projections"], 1)
        self.assertTrue(http["passed"])
        self.assertEqual(http["routes"]["POST /api/v1/source/intake"], 202)
        self.assertTrue(panel["passed"])
        self.assertTrue(audit["passed"])

    def test_freshness_monitor_and_policy_gate_block_unsafe_attachment(self) -> None:
        write_source_ingestion(ROOT)
        freshness = build_source_freshness_monitor_report(ROOT)
        policy = build_source_policy_gate_report(ROOT)
        self.assertTrue(freshness["passed"])
        self.assertGreaterEqual(freshness["stale_or_expired_count"], 1)
        self.assertTrue(policy["passed"])
        self.assertGreaterEqual(policy["allowed_count"], 1)
        self.assertGreaterEqual(policy["denied_count"], 1)

        stale = build_source_spine_envelope(
            raw_payload={"ticket_id": "ticket-stale"},
            adapter_id="support-pack.ticket.adapter.v1",
            source_event_id="ticket-stale-unit-001",
            correlation_id="corr-stale-unit-001",
            idempotency_key="ticket:stale:unit",
        )
        stale["quality"]["age_seconds"] = stale["evidence"]["ttl_seconds"] + 1
        stale_validation = validate_source_spine_envelope(stale)
        gate = evaluate_source_policy_gate(
            {"envelope": stale, "validation": stale_validation, "accepted": True, "quarantined": False}
        )
        self.assertEqual(gate["decision"], "deny_case_attachment")
        self.assertIn("projection_fresh", gate["unblock_conditions"])

    def test_operational_review_workflow_and_attachment_view(self) -> None:
        write_source_ingestion(ROOT)
        review = build_source_review_workflow_report(ROOT)
        view = build_source_attachment_view_report(ROOT)
        self.assertTrue(review["passed"])
        self.assertIn("approve_as_evidence", review["allowed_dispositions"])
        self.assertTrue(review["review_identity_required"])
        self.assertTrue(view["passed"])
        self.assertFalse(view["view"]["raw_payload_returned"])

    def test_quality_scoring_shared_context_and_pack_template(self) -> None:
        write_source_ingestion(ROOT)
        scoring = build_source_quality_scoring_report(ROOT)
        bridge = build_shared_context_bridge_report(ROOT)
        template = build_pack_onboarding_template_report(ROOT)
        summary = build_source_operational_summary_report(ROOT)
        self.assertTrue(scoring["passed"])
        self.assertGreaterEqual(scoring["trusted_count"], 1)
        self.assertGreaterEqual(scoring["blocked_count"], 1)
        self.assertTrue(bridge["passed"])
        self.assertTrue(bridge["projection_only"])
        self.assertFalse(bridge["raw_data_shared"])
        self.assertTrue(template["passed"])
        self.assertTrue(summary["passed"])

    def test_adapter_certification_expansion_classifies_unimplemented_adapters(self) -> None:
        write_source_ingestion(ROOT)
        report = build_adapter_certification_expansion_report(ROOT)
        self.assertTrue(report["passed"])
        self.assertGreaterEqual(report["implemented_count"], 3)
        self.assertGreaterEqual(report["contract_ready_count"], 2)
        contract_ready = [item for item in report["adapters"] if item["certification_state"] == "contract_ready"]
        self.assertTrue(all(item["unblock_conditions"] for item in contract_ready))

    def test_source_to_decision_attachment_gate_and_case_panel(self) -> None:
        write_source_ingestion(ROOT)
        gate = build_decision_evidence_attachment_gate_report(ROOT)
        panel = build_case_source_evidence_panel_report(ROOT)
        self.assertTrue(gate["passed"])
        self.assertGreaterEqual(gate["allowed_count"], 1)
        self.assertGreaterEqual(gate["denied_count"], 1)
        self.assertTrue(panel["passed"])
        self.assertFalse(panel["panel"]["raw_payload_returned"])
        self.assertIsNotNone(panel["panel"]["shared_context_ref"])

    def test_shared_context_registry_replay_pack_promotion_and_backlog(self) -> None:
        write_source_ingestion(ROOT)
        registry = build_shared_context_registry_report(ROOT)
        replay = build_source_replay_pack_report(ROOT)
        promotion = build_pack_certification_promotion_report(ROOT)
        backlog = build_source_review_backlog_prioritization_report(ROOT)
        self.assertTrue(registry["passed"])
        self.assertIn("projection_id", registry["lookup_modes"])
        self.assertTrue(replay["passed"])
        self.assertGreaterEqual(replay["entry_count"], 1)
        self.assertTrue(promotion["passed"])
        self.assertGreaterEqual(promotion["shared_context_ready_count"], 1)
        self.assertTrue(backlog["passed"])
        self.assertGreaterEqual(backlog["highest_priority_score"], 100)


if __name__ == "__main__":
    unittest.main()
