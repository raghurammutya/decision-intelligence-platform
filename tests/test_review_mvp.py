import json
import unittest

from dip_framework.case_store import JsonlCaseStore, verify_manifest
from dip_framework.contracts import ROOT
from dip_framework.dashboard import render_operator_dashboard
from dip_framework.product_api import get_review_mvp_summary
from dip_framework.review_mvp import CASE_ID, run_review_mvp, validate_review_mvp


class ReviewMvpTests(unittest.TestCase):
    def setUp(self) -> None:
        run_review_mvp(ROOT)

    def test_review_mvp_generates_end_to_end_pre_runtime_evidence(self) -> None:
        validation = validate_review_mvp(ROOT)
        acceptance = json.loads((ROOT / "reports/review-mvp/acceptance.json").read_text(encoding="utf-8"))

        self.assertTrue(validation["passed"])
        self.assertTrue(acceptance["passed"])
        self.assertEqual(acceptance["simulation_case_count"], 3)
        self.assertEqual(acceptance["changed_outcome_count"], 3)
        self.assertFalse(acceptance["runtime_authority"])
        self.assertFalse(acceptance["write_access"])
        self.assertFalse(acceptance["production_decision_authority"])
        self.assertFalse(acceptance["ai_approval_allowed"])
        self.assertFalse(acceptance["side_effects_executed"])

    def test_review_mvp_case_store_is_append_only_and_manifest_valid(self) -> None:
        store = JsonlCaseStore(ROOT / "reports/review-mvp/case-events.jsonl")
        manifest = json.loads((ROOT / "reports/review-mvp/case-manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(len(store.read_case(CASE_ID)), 6)
        self.assertTrue(verify_manifest(store, manifest))
        self.assertTrue(manifest["append_only"])
        self.assertFalse(manifest["delete_authority"])
        self.assertFalse(manifest["runtime_authority"])

    def test_review_only_approval_does_not_execute_or_self_approve(self) -> None:
        approval = json.loads((ROOT / "reports/review-mvp/approval-record.json").read_text(encoding="utf-8"))
        queue = json.loads((ROOT / "reports/review-mvp/review-queue.json").read_text(encoding="utf-8"))

        self.assertEqual(approval["decision"], "approved_for_review_record")
        self.assertFalse(approval["ai_approved"])
        self.assertFalse(approval["executes_anything"])
        self.assertFalse(approval["runtime_authority"])
        self.assertFalse(queue["automated_approval"])
        self.assertIn("runtime_authority", queue["items"][0]["blocked_claims"])

    def test_product_api_and_dashboard_show_review_mvp_summary(self) -> None:
        summary = get_review_mvp_summary()
        dashboard = render_operator_dashboard()

        self.assertTrue(summary["available"])
        self.assertTrue(summary["acceptance_passed"])
        self.assertFalse(summary["approval_executes_anything"])
        self.assertIn("Review Queue MVP", dashboard)
        self.assertIn("approved_for_review_record", dashboard)
