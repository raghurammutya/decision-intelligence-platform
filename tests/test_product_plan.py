import json
import unittest

from dip_framework.contracts import ROOT
from dip_framework.product_plan import validate_product_plan, write_product_plan


class ProductPlanTests(unittest.TestCase):
    def test_product_plan_generates_eight_step_evidence_without_authority(self) -> None:
        acceptance = write_product_plan(ROOT)
        validation = validate_product_plan(ROOT)

        self.assertTrue(validation["passed"])
        self.assertTrue(acceptance["passed"])
        self.assertEqual(acceptance["service_count"], 11)
        self.assertEqual(len(acceptance["completed_steps"]), 8)
        self.assertFalse(acceptance["runtime_authority"])
        self.assertFalse(acceptance["write_access"])
        self.assertFalse(acceptance["production_decision_authority"])

    def test_ml_adoption_plan_keeps_trading_pack_out_of_core(self) -> None:
        write_product_plan(ROOT)
        plan = json.loads((ROOT / "reports/product-plan/ml-adoption-adapter-plan.json").read_text(encoding="utf-8"))

        self.assertFalse(plan["runtime_authority"])
        self.assertIn("ticker_service", plan["excluded_from_neutral_core"])
        self.assertIn("trading_pack_as_core", plan["blocked_claims"])

    def test_product_api_snapshot_keeps_realtime_non_authoritative(self) -> None:
        write_product_plan(ROOT)
        snapshot = json.loads((ROOT / "reports/product-plan/product-api-snapshot.json").read_text(encoding="utf-8"))

        self.assertTrue(snapshot["fixture_backed"])
        self.assertFalse(snapshot["realtime_authoritative"])
        self.assertFalse(snapshot["runtime_authority"])
        self.assertIn("runtime_authority", snapshot["resources"])
