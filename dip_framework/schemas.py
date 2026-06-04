"""Core schema primitives for the pre-runtime DIP product slice."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


TRUST_STATES = {
    "fixture_only",
    "contract_validated",
    "observed",
    "replay_verified",
    "reviewer_approved",
    "operationally_certified",
    "release_certified",
}

AUTHORITY_TYPES = {
    "read_authority",
    "proposal_authority",
    "simulation_authority",
    "replay_authority",
    "approval_authority",
    "release_authority",
    "execution_authority",
    "mutation_authority",
    "policy_authority",
    "secret_authority",
}

PERMANENTLY_BLOCKED_AUTHORITY = {
    "execution_authority",
    "mutation_authority",
    "secret_authority",
}

EVIDENCE_CLASSIFICATIONS = {
    "observed",
    "inferred",
    "fixture_only",
    "contract_only",
    "user_declared",
    "ai_proposed",
    "reviewer_approved",
}


class SchemaValidationError(ValueError):
    """Raised when a DIP primitive is structurally invalid."""


def require_fields(payload: dict[str, Any], required: list[str], *, name: str) -> None:
    missing = [field_name for field_name in required if field_name not in payload]
    if missing:
        raise SchemaValidationError(f"{name} missing required fields: {missing}")


@dataclass(frozen=True)
class DecisionSpec:
    decision_id: str
    owner: str
    intent: str
    inputs: dict[str, Any]
    capability_refs: list[str]
    risk: str
    approval: dict[str, Any]
    production_decision_authority: bool = False
    runtime_authority: bool = False

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "DecisionSpec":
        require_fields(payload, ["decision_id", "owner", "intent", "inputs", "capability_refs", "risk", "approval"], name="DecisionSpec")
        spec = cls(
            decision_id=str(payload["decision_id"]),
            owner=str(payload["owner"]),
            intent=str(payload["intent"]),
            inputs=dict(payload["inputs"]),
            capability_refs=list(payload["capability_refs"]),
            risk=str(payload["risk"]),
            approval=dict(payload["approval"]),
            production_decision_authority=bool(payload.get("production_decision_authority", False)),
            runtime_authority=bool(payload.get("runtime_authority", False)),
        )
        if spec.production_decision_authority or spec.runtime_authority:
            raise SchemaValidationError("DecisionSpec cannot grant production or runtime authority in the first wedge")
        return spec


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    case_id: str
    source: str
    classification: str
    payload_hash: str
    created_at: str

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "EvidenceRecord":
        require_fields(payload, ["evidence_id", "case_id", "source", "classification", "payload_hash", "created_at"], name="EvidenceRecord")
        classification = str(payload["classification"])
        if classification not in EVIDENCE_CLASSIFICATIONS:
            raise SchemaValidationError(f"unknown evidence classification: {classification}")
        return cls(
            evidence_id=str(payload["evidence_id"]),
            case_id=str(payload["case_id"]),
            source=str(payload["source"]),
            classification=classification,
            payload_hash=str(payload["payload_hash"]),
            created_at=str(payload["created_at"]),
        )


@dataclass(frozen=True)
class TrustState:
    state: str
    evidence_refs: list[str]
    transition_rule: str
    blocked_claims: list[str]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TrustState":
        require_fields(payload, ["state", "evidence_refs", "transition_rule", "blocked_claims"], name="TrustState")
        state = str(payload["state"])
        if state not in TRUST_STATES:
            raise SchemaValidationError(f"unknown trust state: {state}")
        return cls(
            state=state,
            evidence_refs=list(payload["evidence_refs"]),
            transition_rule=str(payload["transition_rule"]),
            blocked_claims=list(payload["blocked_claims"]),
        )


@dataclass(frozen=True)
class AuthorityGrant:
    authority_type: str
    subject: str
    scope: str
    expiry: str
    approval_ref: str

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "AuthorityGrant":
        require_fields(payload, ["authority_type", "subject", "scope", "expiry", "approval_ref"], name="AuthorityGrant")
        authority_type = str(payload["authority_type"])
        if authority_type not in AUTHORITY_TYPES:
            raise SchemaValidationError(f"unknown authority type: {authority_type}")
        if authority_type in PERMANENTLY_BLOCKED_AUTHORITY:
            raise SchemaValidationError(f"{authority_type} is blocked in the first wedge")
        return cls(
            authority_type=authority_type,
            subject=str(payload["subject"]),
            scope=str(payload["scope"]),
            expiry=str(payload["expiry"]),
            approval_ref=str(payload["approval_ref"]),
        )


@dataclass(frozen=True)
class BlockedClaim:
    claim: str
    severity: str
    reason: str
    unblock_condition: str

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BlockedClaim":
        require_fields(payload, ["claim", "severity", "reason", "unblock_condition"], name="BlockedClaim")
        return cls(
            claim=str(payload["claim"]),
            severity=str(payload["severity"]),
            reason=str(payload["reason"]),
            unblock_condition=str(payload["unblock_condition"]),
        )


@dataclass(frozen=True)
class CapabilityNode:
    capability_id: str
    version: str
    trust_class: str
    dependencies: list[str] = field(default_factory=list)
    explainability_tier: int = 0

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "CapabilityNode":
        require_fields(payload, ["capability_id", "version", "trust_class", "dependencies", "explainability_tier"], name="CapabilityNode")
        tier = int(payload["explainability_tier"])
        if tier < 0 or tier > 4:
            raise SchemaValidationError("explainability_tier must be between 0 and 4")
        return cls(
            capability_id=str(payload["capability_id"]),
            version=str(payload["version"]),
            trust_class=str(payload["trust_class"]),
            dependencies=list(payload["dependencies"]),
            explainability_tier=tier,
        )


def runtime_authority_status() -> dict[str, Any]:
    return {
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "ai_approval_allowed": False,
        "realtime_authoritative": False,
    }
