"""Minimal policy helpers for the pre-runtime product API."""

from __future__ import annotations

from typing import Any


BLOCKED_AUTHORITY_CLAIMS = {
    "runtime_authority",
    "write_access",
    "production_decision_authority",
    "ai_approval",
    "realtime_source_of_truth",
}


def evaluate_preflight(decision: dict[str, Any]) -> dict[str, Any]:
    requested = set(decision.get("requested_authority", []))
    denied = sorted(requested & BLOCKED_AUTHORITY_CLAIMS)
    return {
        "schema_version": "dip-policy-preflight/v1",
        "decision_id": decision.get("decision_id"),
        "decision": "denied" if denied else "approval_required",
        "denied_claims": denied,
        "ai_override_allowed": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
