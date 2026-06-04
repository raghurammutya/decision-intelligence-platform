"""Iteration C governance and identity evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.case_review_platform import write_case_review_platform
from dip_framework.contracts import ROOT
from dip_framework.local_api import blocked_claim_unblock_report
from dip_framework.policy import evaluate_preflight
from dip_framework.schemas import AuthorityGrant, BlockedClaim, SchemaValidationError
from dip_framework.service_foundation import LocalJsonStorageAdapter


def build_identity_registry() -> dict[str, Any]:
    return {
        "schema_version": "dip-identity-registry/v1",
        "external_identity_provider_observed": False,
        "live_mfa_claim_observed": False,
        "identities": [
            {
                "identity_id": "platform-operator",
                "display_name": "Platform Operator",
                "roles": ["reviewer", "case_investigator"],
                "ai_identity": False,
            },
            {
                "identity_id": "dip-agent",
                "display_name": "DIP Agent",
                "roles": ["proposal_writer"],
                "ai_identity": True,
            },
        ],
        "roles": [
            {"role": "proposal_writer", "authorities": ["proposal_authority"]},
            {"role": "reviewer", "authorities": ["read_authority", "approval_authority"]},
            {"role": "case_investigator", "authorities": ["read_authority", "replay_authority"]},
        ],
        "ai_identity_excluded_from_approval_roles": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_authority_grant_contract() -> dict[str, Any]:
    grants = [
        {
            "authority_type": "read_authority",
            "subject": "platform-operator",
            "scope": "case-review-platform",
            "expiry": "2026-05-25T00:00:00Z",
            "approval_ref": "iteration-c-contract",
        },
        {
            "authority_type": "approval_authority",
            "subject": "platform-operator",
            "scope": "review-evidence-only",
            "expiry": "2026-05-25T00:00:00Z",
            "approval_ref": "iteration-c-contract",
        },
        {
            "authority_type": "proposal_authority",
            "subject": "dip-agent",
            "scope": "decision-spec-draft",
            "expiry": "2026-05-25T00:00:00Z",
            "approval_ref": "iteration-c-contract",
        },
    ]
    validated = [AuthorityGrant.from_dict(grant).__dict__ for grant in grants]
    blocked_attempts = []
    for authority_type in ["execution_authority", "mutation_authority", "secret_authority"]:
        try:
            AuthorityGrant.from_dict(
                {
                    "authority_type": authority_type,
                    "subject": "dip-agent",
                    "scope": "blocked",
                    "expiry": "2026-05-25T00:00:00Z",
                    "approval_ref": "iteration-c-contract",
                }
            )
        except SchemaValidationError as exc:
            blocked_attempts.append({"authority_type": authority_type, "blocked": True, "reason": str(exc)})
    return {
        "schema_version": "dip-authority-grant-contract/v1",
        "grants": validated,
        "blocked_attempts": blocked_attempts,
        "runtime_authority": False,
        "mutation_authority": False,
        "secret_authority": False,
        "production_decision_authority": False,
    }


def build_approval_identity_contract() -> dict[str, Any]:
    registry = build_identity_registry()
    reviewer = next(identity for identity in registry["identities"] if identity["identity_id"] == "platform-operator")
    agent = next(identity for identity in registry["identities"] if identity["identity_id"] == "dip-agent")
    return {
        "schema_version": "dip-approval-identity-contract/v1",
        "approval_subject": reviewer["identity_id"],
        "approval_roles": reviewer["roles"],
        "approval_identity_bound_to_subject": True,
        "requester_self_approval_allowed": False,
        "ai_identity": agent["identity_id"],
        "ai_approval_allowed": False,
        "ai_identity_excluded_from_approval_roles": registry["ai_identity_excluded_from_approval_roles"],
        "external_identity_provider_observed": registry["external_identity_provider_observed"],
        "live_mfa_claim_observed": registry["live_mfa_claim_observed"],
        "runtime_authority": False,
        "write_access": False,
    }


def build_blocked_claim_workflow() -> dict[str, Any]:
    report = blocked_claim_unblock_report()
    items = []
    for item in report["items"]:
        claim = BlockedClaim.from_dict(item)
        items.append(
            {
                **claim.__dict__,
                "workflow_state": "blocked",
                "required_action": "provide_required_evidence",
                "can_self_unblock": False,
                "runtime_authority": False,
            }
        )
    return {
        "schema_version": "dip-blocked-claim-workflow/v1",
        "items": items,
        "count": len(items),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_policy_gate_evidence() -> dict[str, Any]:
    allowed_review = evaluate_preflight(
        {
            "decision_id": "iteration-c-review-only",
            "requested_authority": ["proposal_authority"],
        }
    )
    denied_runtime = evaluate_preflight(
        {
            "decision_id": "iteration-c-runtime-denied",
            "requested_authority": ["runtime_authority", "write_access", "ai_approval"],
        }
    )
    return {
        "schema_version": "dip-policy-gate-evidence/v1",
        "review_only_preflight": allowed_review,
        "runtime_request_preflight": denied_runtime,
        "deny_precedence": True,
        "ai_override_allowed": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_audit_export_contract(root: Path = ROOT) -> dict[str, Any]:
    write_case_review_platform(root)
    case_dir = root / "reports" / "case-review-platform"
    exported_refs = [
        "durable-case-store-contract.json",
        "case-review-platform-contract.json",
        "review-queue-contract.json",
        "review-action-contract.json",
        "case-investigation-contract.json",
        "evidence-bundle.json",
        "iteration-b-acceptance.json",
    ]
    return {
        "schema_version": "dip-audit-export-contract/v1",
        "export_id": "iteration-c-audit-export",
        "classification": "contract_only",
        "append_only": True,
        "exported_refs": [str(case_dir / ref) for ref in exported_refs],
        "contains_secret_material": False,
        "external_write_performed": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_governance_identity_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    if payload["approval_identity"]["ai_approval_allowed"] is not False:
        failures.append("AI approval is allowed")
    if payload["authority_grants"]["blocked_attempts"] and not all(item["blocked"] for item in payload["authority_grants"]["blocked_attempts"]):
        failures.append("blocked authority attempt was not blocked")
    if payload["policy_gates"]["runtime_request_preflight"]["decision"] != "denied":
        failures.append("runtime policy gate did not deny")
    if payload["audit_export"]["contains_secret_material"] is not False:
        failures.append("audit export contains secret material")
    return {
        "schema_version": "dip-iteration-c-acceptance/v1",
        "iteration": "C-governance-and-identity",
        "passed": not failures,
        "failures": failures,
        "identity_contract_ready": True,
        "approval_boundary_ready": payload["approval_identity"]["approval_identity_bound_to_subject"],
        "authority_grants_ready": len(payload["authority_grants"]["grants"]) >= 1,
        "blocked_claim_workflow_ready": payload["blocked_claim_workflow"]["count"] >= 1,
        "policy_gates_ready": payload["policy_gates"]["runtime_request_preflight"]["decision"] == "denied",
        "audit_export_ready": payload["audit_export"]["append_only"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": [
            "live_external_identity_provider_not_observed",
            "live_mfa_claim_not_observed",
            "live_external_approval_provider_not_observed",
            "production_decision_authority_blocked",
        ],
    }


def write_governance_identity(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "governance-identity"
    storage = LocalJsonStorageAdapter(out)
    payload = {
        "identity_registry": build_identity_registry(),
        "approval_identity": build_approval_identity_contract(),
        "authority_grants": build_authority_grant_contract(),
        "blocked_claim_workflow": build_blocked_claim_workflow(),
        "policy_gates": build_policy_gate_evidence(),
        "audit_export": build_audit_export_contract(root),
    }
    acceptance = build_governance_identity_acceptance(payload)
    storage.write_json("identity-registry.json", payload["identity_registry"])
    storage.write_json("approval-identity-contract.json", payload["approval_identity"])
    storage.write_json("authority-grant-contract.json", payload["authority_grants"])
    storage.write_json("blocked-claim-workflow.json", payload["blocked_claim_workflow"])
    storage.write_json("policy-gate-evidence.json", payload["policy_gates"])
    storage.write_json("audit-export-contract.json", payload["audit_export"])
    storage.write_json("iteration-c-acceptance.json", acceptance)
    return acceptance


def validate_governance_identity(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "governance-identity"
    required = [
        "identity-registry.json",
        "approval-identity-contract.json",
        "authority-grant-contract.json",
        "blocked-claim-workflow.json",
        "policy-gate-evidence.json",
        "audit-export-contract.json",
        "iteration-c-acceptance.json",
    ]
    failures = [f"missing governance-identity artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = json.loads((out / "iteration-c-acceptance.json").read_text(encoding="utf-8"))
        approval = json.loads((out / "approval-identity-contract.json").read_text(encoding="utf-8"))
        authority = json.loads((out / "authority-grant-contract.json").read_text(encoding="utf-8"))
        policy = json.loads((out / "policy-gate-evidence.json").read_text(encoding="utf-8"))
        if acceptance.get("passed") is not True:
            failures.append("iteration C acceptance did not pass")
        if approval.get("ai_approval_allowed") is not False:
            failures.append("AI approval was allowed")
        if len(authority.get("blocked_attempts", [])) < 3:
            failures.append("authority contract missing blocked attempts")
        if policy["runtime_request_preflight"]["decision"] != "denied":
            failures.append("runtime policy gate did not deny")
    return {"passed": not failures, "failures": failures}
