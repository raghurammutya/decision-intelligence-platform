import unittest

from dip_framework.contracts import ROOT
from dip_framework.governance_identity import (
    build_approval_identity_contract,
    build_authority_grant_contract,
    build_audit_export_contract,
    build_blocked_claim_workflow,
    build_identity_registry,
    build_policy_gate_evidence,
    validate_governance_identity,
    write_governance_identity,
)


class GovernanceIdentityTests(unittest.TestCase):
    def test_identity_registry_excludes_ai_from_approval_roles(self) -> None:
        registry = build_identity_registry()
        agent = next(identity for identity in registry["identities"] if identity["identity_id"] == "dip-agent")
        self.assertTrue(agent["ai_identity"])
        self.assertTrue(registry["ai_identity_excluded_from_approval_roles"])
        self.assertFalse(registry["external_identity_provider_observed"])
        self.assertFalse(registry["runtime_authority"])

    def test_approval_identity_contract_is_human_bound(self) -> None:
        contract = build_approval_identity_contract()
        self.assertEqual(contract["approval_subject"], "platform-operator")
        self.assertTrue(contract["approval_identity_bound_to_subject"])
        self.assertFalse(contract["ai_approval_allowed"])
        self.assertFalse(contract["live_mfa_claim_observed"])

    def test_authority_grant_contract_blocks_dangerous_authorities(self) -> None:
        contract = build_authority_grant_contract()
        blocked = {item["authority_type"] for item in contract["blocked_attempts"] if item["blocked"]}
        self.assertTrue({"execution_authority", "mutation_authority", "secret_authority"}.issubset(blocked))
        self.assertFalse(contract["runtime_authority"])
        self.assertFalse(contract["mutation_authority"])
        self.assertFalse(contract["secret_authority"])

    def test_blocked_claim_workflow_has_unblock_actions(self) -> None:
        workflow = build_blocked_claim_workflow()
        self.assertGreaterEqual(workflow["count"], 1)
        self.assertTrue(all(item["workflow_state"] == "blocked" for item in workflow["items"]))
        self.assertTrue(all(item["can_self_unblock"] is False for item in workflow["items"]))

    def test_policy_gate_denies_runtime_and_ai_approval(self) -> None:
        gates = build_policy_gate_evidence()
        self.assertEqual(gates["review_only_preflight"]["decision"], "approval_required")
        self.assertEqual(gates["runtime_request_preflight"]["decision"], "denied")
        self.assertIn("runtime_authority", gates["runtime_request_preflight"]["denied_claims"])
        self.assertIn("ai_approval", gates["runtime_request_preflight"]["denied_claims"])
        self.assertFalse(gates["ai_override_allowed"])

    def test_audit_export_is_append_only_and_secret_free(self) -> None:
        contract = build_audit_export_contract(ROOT)
        self.assertTrue(contract["append_only"])
        self.assertFalse(contract["contains_secret_material"])
        self.assertFalse(contract["external_write_performed"])
        self.assertGreaterEqual(len(contract["exported_refs"]), 1)

    def test_write_and_validate_governance_identity(self) -> None:
        acceptance = write_governance_identity(ROOT)
        validation = validate_governance_identity(ROOT)
        self.assertTrue(acceptance["passed"])
        self.assertTrue(validation["passed"])
        self.assertTrue((ROOT / "reports/governance-identity/identity-registry.json").exists())
        self.assertTrue((ROOT / "reports/governance-identity/approval-identity-contract.json").exists())
        self.assertTrue((ROOT / "reports/governance-identity/authority-grant-contract.json").exists())
        self.assertTrue((ROOT / "reports/governance-identity/policy-gate-evidence.json").exists())
        self.assertFalse(acceptance["runtime_authority"])


if __name__ == "__main__":
    unittest.main()
