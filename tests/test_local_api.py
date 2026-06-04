import json
import unittest

from dip_framework.contracts import ROOT
from dip_framework.case_store import CaseStoreError, JsonlCaseStore
from dip_framework.local_api import (
    blocked_claim_unblock_report,
    build_api_contract,
    build_case_lineage_graph,
    build_evidence_bundle,
    build_review_action_contract,
    build_replay_attempt_record,
    filter_cases,
    handle_get,
    handle_post,
    intake_decision,
    list_cases,
    record_review_action,
    reset_multi_case_store,
    validate_state_transitions,
    write_local_api_evidence,
)
from dip_framework.review_workspace import render_review_workspace, write_review_workspace


class LocalApiTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_multi_case_store(ROOT)
        write_local_api_evidence(ROOT)

    def test_get_endpoints_are_read_only_and_runtime_denied(self) -> None:
        for path in [
            "/health",
            "/api/v1/operator-snapshot",
            "/api/v1/review-mvp",
            "/api/v1/cases",
            "/api/v1/cases/review-mvp-case-001",
            "/api/v1/blocked-claims",
            "/api/v1/runtime-authority",
        ]:
            status, _headers, body = handle_get(path)
            payload = json.loads(body)
            self.assertEqual(status, 200)
            self.assertFalse(payload.get("runtime_authority", False))
        runtime = json.loads(handle_get("/api/v1/runtime-authority")[2])
        self.assertFalse(runtime["runtime_authority"])
        self.assertFalse(runtime["write_access"])
        self.assertFalse(runtime["production_decision_authority"])

    def test_intake_endpoint_appends_evidence_only(self) -> None:
        decision = {
            "decision_id": "api-test-decision",
            "owner": "platform-operator",
            "intent": "Test local API intake.",
            "inputs": {"case_id": "api-test-case"},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "low",
            "approval": {"required": True, "approval_type": "review_only"},
            "requested_authority": ["proposal_authority"],
        }
        status, _headers, body = handle_post("/api/v1/decisions:intake", decision)
        payload = json.loads(body)
        self.assertEqual(status, 202)
        self.assertEqual(payload["case_id"], "api-test-case")
        self.assertFalse(payload["side_effects_executed"])
        self.assertFalse(payload["runtime_authority"])
        self.assertFalse(payload["write_access"])
        self.assertEqual(payload["case_manifest"]["event_count"], 5)
        self.assertEqual(payload["state"], "approval_required")
        self.assertIn("approval_incomplete", payload["trust_summary"]["items"])
        self.assertTrue(payload["state_transition_report"]["valid"])
        self.assertFalse(payload["state_transition_report"]["runtime_state_present"])
        self.assertTrue(payload["replay_readiness"]["replay_ready"])
        self.assertFalse(payload["replay_readiness"]["deterministic_runtime_replay_enabled"])

    def test_case_listing_and_review_only_approval_action(self) -> None:
        decision = {
            "decision_id": "api-test-review-action",
            "owner": "platform-operator",
            "intent": "Test review action.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "low",
            "approval": {"required": True, "approval_type": "review_only"},
        }
        intake_status, _headers, intake_body = handle_post("/api/v1/decisions:intake", decision)
        intake = json.loads(intake_body)
        approve_status, _headers, approve_body = handle_post(
            f"/api/v1/cases/{intake['case_id']}:approve-review",
            {"actor": "reviewer"},
        )
        approval = json.loads(approve_body)
        cases = list_cases(ROOT)
        self.assertEqual(intake_status, 202)
        self.assertEqual(approve_status, 202)
        self.assertEqual(approval["decision"], "approved_for_review_record")
        self.assertEqual(approval["state"], "review_approved")
        self.assertFalse(approval["executes_anything"])
        self.assertIn(intake["case_id"], {item["case_id"] for item in cases["items"]})

    def test_mutating_methods_are_not_in_contract(self) -> None:
        contract = build_api_contract()
        method_paths = {(item["method"], item["path"]) for item in contract["endpoints"]}
        self.assertNotIn(("DELETE", "/api/v1/cases/{case_id}"), method_paths)
        self.assertNotIn(("PUT", "/api/v1/decisions:intake"), method_paths)
        self.assertIn(("POST", "/api/v1/cases/{case_id}:approve-review"), method_paths)
        self.assertIn("DELETE", contract["forbidden_methods"])
        self.assertFalse(contract["runtime_authority"])
        self.assertFalse(contract["write_access"])
        self.assertIn(("POST", "/api/v1/cases/{case_id}:request-changes"), method_paths)
        self.assertIn(("POST", "/api/v1/cases/{case_id}:assign-reviewer"), method_paths)
        self.assertIn(("POST", "/api/v1/cases/{case_id}:mark-not-applicable"), method_paths)

    def test_intake_rejects_runtime_authority_request(self) -> None:
        decision = {
            "decision_id": "api-test-runtime-denied",
            "owner": "platform-operator",
            "intent": "Attempt runtime authority.",
            "inputs": {"case_id": "api-test-case"},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "high",
            "approval": {"required": True},
            "runtime_authority": True,
        }
        status, _headers, body = handle_post("/api/v1/decisions:intake", decision)
        payload = json.loads(body)
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "schema_validation_failed")

    def test_runtime_authority_request_as_requested_authority_becomes_blocked_case(self) -> None:
        decision = {
            "decision_id": "api-test-runtime-requested",
            "owner": "platform-operator",
            "intent": "Attempt requested runtime authority.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "high",
            "approval": {"required": True},
            "requested_authority": ["runtime_authority"],
        }
        status, _headers, body = handle_post("/api/v1/decisions:intake", decision)
        payload = json.loads(body)
        self.assertEqual(status, 202)
        self.assertEqual(payload["state"], "blocked")
        self.assertEqual(payload["preflight_decision"], "denied")
        self.assertFalse(payload["runtime_authority"])

    def test_api_evidence_and_workspace_are_generated(self) -> None:
        acceptance = write_local_api_evidence(ROOT)
        workspace = write_review_workspace()
        html = render_review_workspace(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue((ROOT / "reports/review-mvp/api-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/api-snapshot.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/review-state-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/reviewer-action-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/trust-summary-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/blocked-claim-unblock-report.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/state-transition-report.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/replay-readiness-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/review-queue-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/review-action-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/review-sla-report.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/decision-diff-summary.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/review-workflow-acceptance.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/case-investigation-contract.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/replay-attempt-record.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/evidence-bundle.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/case-lineage-graph.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/case-filter-report.json").exists())
        self.assertTrue((ROOT / "reports/review-mvp/case-investigation-acceptance.json").exists())
        self.assertTrue(workspace.exists())
        self.assertIn("DIP Review Workspace", html)
        self.assertIn("Runtime authority: false", html)
        self.assertIn("review_approved", html)
        self.assertIn("Trust Summary", html)
        self.assertIn("Unblock Conditions", html)
        self.assertIn("Replay Readiness", html)
        self.assertIn("Review Workflow", html)
        self.assertIn("Decision Diff Summary", html)
        self.assertIn("Case Investigation", html)
        self.assertIn("Replay Attempt", html)
        self.assertIn("Evidence Bundle", html)
        self.assertIn("Lineage Graph", html)

    def test_blocked_claims_include_unblock_conditions(self) -> None:
        report = blocked_claim_unblock_report()
        by_claim = {item["claim"]: item for item in report["items"]}
        self.assertIn("runtime_authority", by_claim)
        self.assertIn("unblock_condition", by_claim["runtime_authority"])
        self.assertIn("required_evidence", by_claim["runtime_authority"])
        self.assertFalse(report["runtime_authority"])

    def test_state_transition_validator_blocks_runtime_states(self) -> None:
        report = validate_state_transitions(
            [
                {"event_type": "decision_intake_recorded"},
                {"event_type": "runtime_executed"},
            ]
        )
        self.assertFalse(report["valid"])
        self.assertTrue(report["runtime_state_present"])

    def test_case_store_rejects_unknown_evidence_classification(self) -> None:
        store = JsonlCaseStore(ROOT / "reports" / "review-mvp" / "classification-test-events.jsonl")
        if store.path.exists():
            store.path.unlink()
        with self.assertRaises(CaseStoreError):
            store.append_event(
                {
                    "event_id": "classification-test-001",
                    "case_id": "classification-test",
                    "event_type": "classification_test",
                    "classification": "unknown",
                    "summary": "classification test",
                }
            )

    def test_request_changes_action_appends_evidence_only(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "request-changes-test",
                "owner": "platform-operator",
                "intent": "Request changes test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "medium",
                "approval": {"required": True},
            }
        )
        result = record_review_action(intake["case_id"], "request-changes", actor="reviewer")
        self.assertEqual(result["state"], "changes_requested")
        self.assertFalse(result["executes_anything"])
        self.assertFalse(result["external_write_performed"])

    def test_assignment_action_does_not_write_external_systems(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "assignment-test",
                "owner": "platform-operator",
                "intent": "Assignment test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "low",
                "approval": {"required": True},
            }
        )
        result = record_review_action(intake["case_id"], "assign-reviewer", actor="reviewer")
        self.assertEqual(result["state"], "review_required")
        self.assertFalse(result["external_write_performed"])
        self.assertFalse(result["runtime_authority"])

    def test_expired_reviews_do_not_auto_approve(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "expired-review-test",
                "owner": "platform-operator",
                "intent": "Expired review test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "medium",
                "approval": {"required": True},
            }
        )
        result = record_review_action(intake["case_id"], "expire-review", actor="platform-operator")
        self.assertEqual(result["state"], "expired")
        self.assertNotEqual(result["state"], "review_approved")
        self.assertFalse(result["executes_anything"])

    def test_review_action_contract_is_pre_runtime(self) -> None:
        contract = build_review_action_contract()
        self.assertIn("request-changes", contract["allowed_actions"])
        self.assertTrue(contract["append_only"])
        self.assertFalse(contract["executes_anything"])
        self.assertFalse(contract["runtime_authority"])

    def test_replay_attempt_does_not_execute(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "replay-attempt-test",
                "owner": "platform-operator",
                "intent": "Replay attempt test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "low",
                "approval": {"required": True},
            }
        )
        replay = build_replay_attempt_record(intake["case_id"])
        self.assertIn(replay["final_state"], {"replay_verified", "replay_blocked"})
        self.assertFalse(replay["executes_anything"])
        self.assertFalse(replay["deterministic_runtime_replay_enabled"])

    def test_evidence_bundle_contains_manifest_events_and_refs(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "evidence-bundle-test",
                "owner": "platform-operator",
                "intent": "Evidence bundle test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "low",
                "approval": {"required": True},
            }
        )
        bundle = build_evidence_bundle(intake["case_id"])
        self.assertEqual(bundle["case_manifest"]["case_id"], intake["case_id"])
        self.assertGreaterEqual(len(bundle["case_events"]), 5)
        self.assertIn("policy", bundle["refs"])
        self.assertIn("decision_diff", bundle["refs"])
        self.assertFalse(bundle["runtime_authority"])

    def test_lineage_graph_includes_required_nodes_and_edges(self) -> None:
        intake = intake_decision(
            {
                "decision_id": "lineage-test",
                "owner": "platform-operator",
                "intent": "Lineage graph test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "low",
                "approval": {"required": True},
            }
        )
        graph = build_case_lineage_graph(intake["case_id"])
        node_ids = {node["node_id"] for node in graph["nodes"]}
        self.assertTrue({"decision_spec", "policy_preflight", "simulation", "decision_diff", "case_manifest"}.issubset(node_ids))
        self.assertGreaterEqual(len(graph["edges"]), 4)
        self.assertFalse(graph["runtime_authority"])

    def test_case_filters_return_expected_blocked_cases(self) -> None:
        intake_decision(
            {
                "decision_id": "blocked-filter-test",
                "owner": "platform-operator",
                "intent": "Blocked filter test.",
                "inputs": {},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "high",
                "approval": {"required": True},
                "requested_authority": ["runtime_authority"],
            }
        )
        report = filter_cases({"state": "blocked", "blocked_claim": "runtime_authority"})
        self.assertGreaterEqual(report["count"], 1)
        self.assertTrue(all(item["state"] == "blocked" for item in report["items"]))
        self.assertFalse(report["runtime_authority"])


class IntakeFunctionTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_multi_case_store(ROOT)

    def test_intake_function_keeps_authority_blocked(self) -> None:
        result = intake_decision(
            {
                "decision_id": "direct-intake",
                "owner": "platform-operator",
                "intent": "Direct intake test.",
                "inputs": {"case_id": "direct-intake-case"},
                "capability_refs": ["policy-config-service@0.1.0-pre"],
                "risk": "low",
                "approval": {"required": True},
            }
        )
        self.assertFalse(result["runtime_authority"])
        self.assertFalse(result["write_access"])
        self.assertFalse(result["production_decision_authority"])
