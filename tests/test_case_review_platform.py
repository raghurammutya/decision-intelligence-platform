import unittest

from dip_framework.case_review_platform import (
    build_case_review_platform_contract,
    build_case_review_snapshot,
    build_durable_case_store_contract,
    build_iteration_b_acceptance,
    validate_case_review_platform,
    write_case_review_platform,
)
from dip_framework.contracts import ROOT


class CaseReviewPlatformTests(unittest.TestCase):
    def test_durable_case_store_contract_is_append_only(self) -> None:
        snapshot = build_case_review_snapshot(ROOT)
        contract = build_durable_case_store_contract(snapshot)
        self.assertTrue(contract["append_only"])
        self.assertFalse(contract["delete_authority"])
        self.assertFalse(contract["mutation_authority"])
        self.assertFalse(contract["runtime_authority"])
        self.assertIn("production_durable_database_not_attached", contract["blocked_claims"])

    def test_platform_contract_references_required_surfaces(self) -> None:
        snapshot = build_case_review_snapshot(ROOT)
        durable_store = build_durable_case_store_contract(snapshot)
        contract = build_case_review_platform_contract(snapshot)
        acceptance = build_iteration_b_acceptance(snapshot, durable_store)
        self.assertIn("case_store", contract["surfaces"])
        self.assertIn("review_queue", contract["surfaces"])
        self.assertIn("case_investigation", contract["surfaces"])
        self.assertTrue(acceptance["passed"])
        self.assertFalse(acceptance["runtime_authority"])

    def test_write_and_validate_case_review_platform(self) -> None:
        acceptance = write_case_review_platform(ROOT)
        validation = validate_case_review_platform(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertTrue((ROOT / "reports/case-review-platform/durable-case-store-contract.json").exists())
        self.assertTrue((ROOT / "reports/case-review-platform/case-review-platform-contract.json").exists())
        self.assertTrue((ROOT / "reports/case-review-platform/iteration-b-acceptance.json").exists())
        self.assertFalse(acceptance["write_access"])


if __name__ == "__main__":
    unittest.main()
