import tempfile
import unittest
from pathlib import Path

from dip_framework.case_store import CaseStoreError, JsonlCaseStore, verify_manifest
from dip_framework.dashboard import render_operator_dashboard
from dip_framework.policy import evaluate_preflight
from dip_framework.product_api import (
    build_operator_snapshot,
    get_blocked_claims,
    get_capability_graph,
    get_case_timeline,
    get_review_queue,
    list_decisions,
    list_services,
)
from dip_framework.product_plan import write_product_plan
from dip_framework.schemas import (
    AuthorityGrant,
    BlockedClaim,
    CapabilityNode,
    DecisionSpec,
    EvidenceRecord,
    SchemaValidationError,
    TrustState,
    runtime_authority_status,
)
from dip_framework.simulation import dry_run_decision


class ProductMechanicsTests(unittest.TestCase):
    def setUp(self) -> None:
        write_product_plan()

    def test_schema_primitives_validate_and_block_runtime_authority(self) -> None:
        spec = DecisionSpec.from_dict(
            {
                "decision_id": "decision-1",
                "owner": "platform",
                "intent": "route review item",
                "inputs": {"case_id": "case-1"},
                "capability_refs": ["review-workflow-service@0.1.0-pre"],
                "risk": "medium",
                "approval": {"required": True},
            }
        )
        self.assertEqual(spec.decision_id, "decision-1")
        EvidenceRecord.from_dict(
            {
                "evidence_id": "ev-1",
                "case_id": "case-1",
                "source": "fixture",
                "classification": "observed",
                "payload_hash": "abc",
                "created_at": "2026-05-24T00:00:00Z",
            }
        )
        TrustState.from_dict(
            {
                "state": "contract_validated",
                "evidence_refs": ["ev-1"],
                "transition_rule": "schema_valid",
                "blocked_claims": ["runtime_authority"],
            }
        )
        AuthorityGrant.from_dict(
            {
                "authority_type": "read_authority",
                "subject": "reviewer",
                "scope": "case",
                "expiry": "2026-05-25T00:00:00Z",
                "approval_ref": "approval-1",
            }
        )
        BlockedClaim.from_dict(
            {
                "claim": "runtime_authority",
                "severity": "authority",
                "reason": "first wedge is pre-runtime",
                "unblock_condition": "runtime certification",
            }
        )
        CapabilityNode.from_dict(
            {
                "capability_id": "review-workflow-service",
                "version": "0.1.0-pre",
                "trust_class": "contract_only",
                "dependencies": [],
                "explainability_tier": 3,
            }
        )
        with self.assertRaises(SchemaValidationError):
            AuthorityGrant.from_dict(
                {
                    "authority_type": "execution_authority",
                    "subject": "agent",
                    "scope": "prod",
                    "expiry": "2026-05-25T00:00:00Z",
                    "approval_ref": "approval-1",
                }
            )

    def test_append_only_case_store_denies_delete_and_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonlCaseStore(Path(tmp) / "case-events.jsonl")
            store.append_event(
                {
                    "event_id": "event-1",
                    "case_id": "case-1",
                    "event_type": "decision_spec_registered",
                    "classification": "contract_only",
                    "summary": "registered",
                }
            )
            manifest = store.manifest("case-1")
            self.assertTrue(verify_manifest(store, manifest))
            self.assertEqual(manifest["event_count"], 1)
            with self.assertRaises(CaseStoreError):
                store.delete_event("event-1")
            with self.assertRaises(CaseStoreError):
                store.mutate_event("event-1", {"summary": "changed"})

    def test_product_api_is_fixture_backed_and_non_authoritative(self) -> None:
        self.assertEqual(list_services()["count"], 11)
        self.assertFalse(list_services()["runtime_authority"])
        self.assertFalse(list_decisions()["runtime_authority"])
        self.assertFalse(get_review_queue()["automated_approval"])
        self.assertFalse(get_case_timeline("dip-product-plan-case-001")["runtime_authority"])
        self.assertFalse(get_capability_graph()["runtime_authority"])
        self.assertIn("runtime_authority", get_blocked_claims()["items"])
        status = runtime_authority_status()
        self.assertFalse(status["runtime_authority"])
        self.assertFalse(status["realtime_authoritative"])

    def test_policy_and_simulation_do_not_execute(self) -> None:
        preflight = evaluate_preflight(
            {
                "decision_id": "decision-1",
                "requested_authority": ["runtime_authority", "ai_approval"],
            }
        )
        self.assertEqual(preflight["decision"], "denied")
        self.assertFalse(preflight["ai_override_allowed"])
        simulation = dry_run_decision({"decision_id": "decision-1"}, [{"case_id": "case-1"}])
        self.assertFalse(simulation["side_effects_executed"])
        self.assertFalse(simulation["runtime_authority"])

    def test_dashboard_uses_product_api_snapshot(self) -> None:
        snapshot = build_operator_snapshot()
        html = render_operator_dashboard()
        self.assertEqual(snapshot["service_count"], 11)
        self.assertIn("DIP Operator Trust Surface", html)
        self.assertIn("runtime_authority", html)
        self.assertIn("usage-cost-service", html)
        self.assertIn("source-ingestion-service", html)
