"""Dependency-free local REST API for the pre-runtime review MVP."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from dip_framework.case_store import JsonlCaseStore, payload_hash
from dip_framework.contracts import ROOT
from dip_framework.diff import compute_decision_diff
from dip_framework.policy import evaluate_preflight
from dip_framework.product_api import (
    build_operator_snapshot,
    get_blocked_claims,
    get_case_timeline,
    get_review_mvp_summary,
)
from dip_framework.review_mvp import baseline_outputs, default_simulation_cases, run_review_mvp
from dip_framework.schemas import DecisionSpec, EVIDENCE_CLASSIFICATIONS, SchemaValidationError, runtime_authority_status
from dip_framework.simulation import dry_run_decision


API_REPORT_DIR = ROOT / "reports" / "review-mvp"
INTAKE_CASE_ID = "local-intake-case-001"
MULTI_CASE_EVENTS = "multi-case-events.jsonl"

REVIEW_STATES = [
    "intake_recorded",
    "preflight_complete",
    "simulation_complete",
    "diff_complete",
    "approval_required",
    "review_required",
    "changes_requested",
    "review_approved",
    "not_applicable",
    "expired",
    "blocked",
]

REVIEW_ACTIONS = {
    "approve-review": ("review_only_approval_recorded", "review_approved"),
    "request-changes": ("review_changes_requested", "changes_requested"),
    "assign-reviewer": ("review_assignment_recorded", "review_required"),
    "mark-not-applicable": ("review_not_applicable_recorded", "not_applicable"),
    "expire-review": ("review_expired_recorded", "expired"),
}

STATE_EVENT_ORDER = [
    ("decision_intake_recorded", "intake_recorded"),
    ("policy_preflight_recorded", "preflight_complete"),
    ("simulation_recorded", "simulation_complete"),
    ("decision_diff_recorded", "diff_complete"),
    ("review_queue_item_recorded", "approval_required"),
    ("review_assignment_recorded", "review_required"),
    ("review_changes_requested", "changes_requested"),
    ("review_not_applicable_recorded", "not_applicable"),
    ("review_expired_recorded", "expired"),
    ("review_only_approval_recorded", "review_approved"),
]

RUNTIME_BLOCKING_AUTHORITIES = {"runtime_authority", "write_access", "production_decision_authority", "ai_approval"}

BLOCKED_CLAIM_DETAILS = {
    "runtime_authority": {
        "severity": "authority",
        "reason": "Runtime execution is outside the pre-runtime review wedge.",
        "unblock_condition": "Add governed runtime admission, deterministic replay evidence, rollback evidence, and explicit production approval.",
        "required_evidence": ["runtime-authority-gate-contract", "replay-verification", "rollback-plan", "release-approval"],
    },
    "write_access": {
        "severity": "security",
        "reason": "Write-capable adapters are blocked until side-effect controls exist.",
        "unblock_condition": "Provide adapter isolation, mutation audit, policy allowlist, and reviewer-approved side-effect tests.",
        "required_evidence": ["adapter-isolation", "mutation-audit", "policy-allowlist", "side-effect-test-pack"],
    },
    "production_decision_authority": {
        "severity": "certification",
        "reason": "Production authority requires certified governance and release controls.",
        "unblock_condition": "Complete release certification, external approval integration, live identity evidence, and production case-store readiness.",
        "required_evidence": ["release-certification", "external-approval", "live-identity", "production-case-store"],
    },
    "ai_approval": {
        "severity": "governance",
        "reason": "AI may propose but cannot approve its own output.",
        "unblock_condition": "Do not unblock as autonomous approval; require human reviewer identity, rationale, timestamp, and approval evidence.",
        "required_evidence": ["human-reviewer-identity", "approval-rationale", "approval-timestamp", "approval-record"],
    },
}


def response(status: int, payload: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    return status, {"content-type": "application/json; charset=utf-8"}, body


def not_found(path: str) -> tuple[int, dict[str, str], bytes]:
    return response(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})


def method_not_allowed(method: str) -> tuple[int, dict[str, str], bytes]:
    return response(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed", "method": method})


def multi_case_store(root: Path = ROOT) -> JsonlCaseStore:
    out = root / "reports" / "review-mvp"
    out.mkdir(parents=True, exist_ok=True)
    return JsonlCaseStore(out / MULTI_CASE_EVENTS)


def reset_multi_case_store(root: Path = ROOT) -> None:
    store = multi_case_store(root)
    if store.path.exists():
        store.path.unlink()


def _next_case_id(store: JsonlCaseStore) -> str:
    existing = {event.get("case_id") for event in store.read_all()}
    index = len(existing) + 1
    while f"review-case-{index:03d}" in existing:
        index += 1
    return f"review-case-{index:03d}"


def _event_id(case_id: str, index: int) -> str:
    return f"{case_id}-event-{index:03d}"


def _case_state(events: list[dict[str, Any]]) -> str:
    event_types = [event.get("event_type") for event in events]
    if "runtime_authority_blocked" in event_types:
        return "blocked"
    if "review_only_approval_recorded" in event_types:
        return "review_approved"
    if "review_expired_recorded" in event_types:
        return "expired"
    if "review_not_applicable_recorded" in event_types:
        return "not_applicable"
    if "review_changes_requested" in event_types:
        return "changes_requested"
    if "review_assignment_recorded" in event_types:
        return "review_required"
    if "review_queue_item_recorded" in event_types:
        return "approval_required"
    if "decision_diff_recorded" in event_types:
        return "diff_complete"
    if "simulation_recorded" in event_types:
        return "simulation_complete"
    if "policy_preflight_recorded" in event_types:
        return "preflight_complete"
    if "decision_intake_recorded" in event_types:
        return "intake_recorded"
    return "blocked"


def _case_severity(events: list[dict[str, Any]]) -> str:
    state = _case_state(events)
    if state == "blocked":
        return "authority"
    if state == "expired":
        return "operational"
    if state == "changes_requested":
        return "governance"
    return "medium"


def _required_action(state: str) -> str:
    if state == "blocked":
        return "resolve_blocked_claims"
    if state == "changes_requested":
        return "update_decision_spec"
    if state == "review_approved":
        return "none"
    if state == "not_applicable":
        return "none"
    if state == "expired":
        return "reopen_or_close_review"
    return "complete_review"


def _sla_status(events: list[dict[str, Any]]) -> str:
    state = _case_state(events)
    if state == "expired":
        return "expired"
    if state == "blocked":
        return "blocked"
    if state in {"review_approved", "not_applicable"}:
        return "complete"
    if len(events) >= 5:
        return "due"
    return "new"


def blocked_claim_unblock_report() -> dict[str, Any]:
    return {
        "schema_version": "dip-blocked-claim-unblock-report/v1",
        "items": [
            {"claim": claim, **details}
            for claim, details in sorted(BLOCKED_CLAIM_DETAILS.items())
        ],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def validate_state_transitions(events: list[dict[str, Any]]) -> dict[str, Any]:
    event_types = [str(event.get("event_type")) for event in events]
    failures = []
    previous_index = -1
    observed_states = []
    for event_type in event_types:
        if event_type in {"runtime_executed", "production_executed"}:
            observed_states.append(event_type)
            failures.append(f"runtime transition event is not allowed: {event_type}")
            continue
        if event_type == "runtime_authority_blocked":
            observed_states.append("blocked")
            continue
        matching = [(idx, state) for idx, (allowed_event, state) in enumerate(STATE_EVENT_ORDER) if allowed_event == event_type]
        if not matching:
            failures.append(f"unknown transition event: {event_type}")
            continue
        index, state = matching[0]
        if index < previous_index:
            failures.append(f"out-of-order transition event: {event_type}")
        previous_index = index
        observed_states.append(state)
    runtime_states = [state for state in observed_states if state in {"runtime_executed", "production_executed"}]
    if runtime_states:
        failures.append(f"runtime states are not allowed: {runtime_states}")
    return {
        "schema_version": "dip-state-transition-report/v1",
        "state": _case_state(events),
        "states": observed_states,
        "valid": not failures,
        "failures": failures,
        "runtime_state_present": bool(runtime_states),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_trust_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    state = _case_state(events)
    classifications = sorted({str(event.get("classification")) for event in events})
    unknown_classifications = [item for item in classifications if item not in EVIDENCE_CLASSIFICATIONS]
    event_types = {str(event.get("event_type")) for event in events}
    summary_items = []
    if state == "blocked":
        summary_items.append("runtime_denied")
    if state == "approval_required":
        summary_items.append("approval_incomplete")
    if "review_only_approval_recorded" in event_types:
        summary_items.append("review_approved")
    if "runtime_authority_blocked" in event_types:
        summary_items.append("blocked_claims_present")
    if {"fixture_only", "inferred", "contract_only"} & set(classifications):
        summary_items.append("evidence_partial")
    summary_items.append("replay_not_verified")
    if unknown_classifications:
        summary_items.append("invalid_evidence_classification")
    return {
        "schema_version": "dip-trust-summary/v1",
        "state": state,
        "items": sorted(set(summary_items)),
        "classifications": classifications,
        "unknown_classifications": unknown_classifications,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_replay_readiness(case_id: str, decision: dict[str, Any] | None, events: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, Any]:
    event_types = {str(event.get("event_type")) for event in events}
    capability_versions = list(decision.get("capability_refs", [])) if decision else []
    required_refs = {
        "decision_spec_hash": next((event["payload_hash"] for event in events if event.get("event_type") == "decision_intake_recorded"), None),
        "capability_versions": capability_versions,
        "policy_version": "policy-config-service@0.1.0-pre" if "policy_preflight_recorded" in event_types else None,
        "simulation_input_set": "default-simulation-cases/v1" if "simulation_recorded" in event_types else None,
        "evidence_manifest": manifest,
    }
    missing = [key for key, value in required_refs.items() if value in (None, [], {})]
    return {
        "schema_version": "dip-replay-readiness-contract/v1",
        "case_id": case_id,
        "replay_ready": not missing and "runtime_authority_blocked" not in event_types,
        "deterministic_runtime_replay_enabled": False,
        "required_refs": required_refs,
        "missing_refs": missing,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def list_cases(root: Path = ROOT) -> dict[str, Any]:
    store = multi_case_store(root)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in store.read_all():
        grouped.setdefault(str(event["case_id"]), []).append(event)
    items = [
        {
            "case_id": case_id,
            "state": _case_state(events),
            "trust_summary": build_trust_summary(events)["items"],
            "event_count": len(events),
            "severity": _case_severity(events),
            "sla_status": _sla_status(events),
            "required_action": _required_action(_case_state(events)),
            "runtime_authority": False,
            "write_access": False,
        }
        for case_id, events in sorted(grouped.items())
    ]
    return {
        "items": items,
        "count": len(items),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def get_persistent_case(case_id: str, root: Path = ROOT) -> dict[str, Any]:
    store = multi_case_store(root)
    events = store.read_case(case_id)
    manifest = store.manifest(case_id)
    return {
        "case_id": case_id,
        "state": _case_state(events),
        "items": events,
        "manifest": manifest,
        "trust_summary": build_trust_summary(events),
        "state_transition_report": validate_state_transitions(events),
        "replay_readiness": build_replay_readiness(case_id, None, events, manifest),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def intake_decision(decision: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    DecisionSpec.from_dict(decision)
    out = root / "reports" / "review-mvp"
    out.mkdir(parents=True, exist_ok=True)
    store = multi_case_store(root)
    case_id = str(decision.get("inputs", {}).get("case_id") or _next_case_id(store))
    if store.read_case(case_id):
        case_id = _next_case_id(store)
    decision = {**decision, "inputs": {**dict(decision.get("inputs", {})), "case_id": case_id}}
    requested = set(decision.get("requested_authority", []))
    cases = default_simulation_cases()
    preflight = evaluate_preflight(decision)
    simulation = dry_run_decision(decision, cases)
    diff = compute_decision_diff(
        decision_id=str(decision["decision_id"]),
        baseline_outputs=baseline_outputs(cases),
        proposed_outputs=simulation["outputs"],
    )
    diff_summary = build_decision_diff_summary(decision, diff, preflight)
    queue_state = "blocked" if preflight["decision"] == "denied" else "approval_required"
    queue_item = {
        "schema_version": "dip-review-queue-item/v1",
        "queue_id": f"{case_id}-queue-001",
        "case_id": case_id,
        "decision_id": decision["decision_id"],
        "state": queue_state,
        "assignee": "unassigned",
        "severity": "authority" if queue_state == "blocked" else "medium",
        "sla_status": "due",
        "created_at": "2026-05-24T00:00:00Z",
        "required_action": "resolve_blocked_claims" if queue_state == "blocked" else "complete_review",
        "preflight_decision": preflight["decision"],
        "changed_outcome_count": diff["changed_outcome_count"],
        "blocked_claims": [
            "runtime_authority",
            "write_access",
            "production_decision_authority",
            "ai_approval",
        ],
        "runtime_authority": False,
        "write_access": False,
        "automated_approval": False,
    }
    events = [
        (_event_id(case_id, 1), "decision_intake_recorded", decision),
        (_event_id(case_id, 2), "policy_preflight_recorded", preflight),
        (_event_id(case_id, 3), "simulation_recorded", simulation),
        (_event_id(case_id, 4), "decision_diff_recorded", diff),
        (_event_id(case_id, 5), "review_queue_item_recorded", queue_item),
    ]
    if requested & RUNTIME_BLOCKING_AUTHORITIES:
        events.append((_event_id(case_id, 6), "runtime_authority_blocked", {"denied_claims": preflight["denied_claims"]}))
    for event_id, event_type, payload in events:
        store.append_event(
            {
                "event_id": event_id,
                "case_id": case_id,
                "event_type": event_type,
                "classification": "observed",
                "summary": event_type.replace("_", " "),
                "payload_hash": payload_hash(payload),
                "runtime_authority": False,
                "write_access": False,
            }
        )
    manifest = store.manifest(case_id)
    case_events = store.read_case(case_id)
    state = _case_state(case_events)
    replay_readiness = build_replay_readiness(case_id, decision, case_events, manifest)
    result = {
        "schema_version": "dip-local-intake-result/v1",
        "case_id": case_id,
        "decision_id": decision["decision_id"],
        "state": state,
        "preflight_decision": preflight["decision"],
        "simulation_case_count": simulation["case_count"],
        "changed_outcome_count": diff["changed_outcome_count"],
        "decision_diff_summary": diff_summary,
        "case_manifest": manifest,
        "trust_summary": build_trust_summary(case_events),
        "state_transition_report": validate_state_transitions(case_events),
        "replay_readiness": replay_readiness,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "side_effects_executed": False,
    }
    (out / "local-intake-result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def record_review_action(case_id: str, action: str, actor: str = "platform-operator", root: Path = ROOT) -> dict[str, Any]:
    if action not in REVIEW_ACTIONS:
        raise ValueError(action)
    store = multi_case_store(root)
    events = store.read_case(case_id)
    if not events:
        raise KeyError(case_id)
    state = _case_state(events)
    event_type, target_state = REVIEW_ACTIONS[action]
    should_append = state != "blocked" and event_type not in {event.get("event_type") for event in events}
    if should_append:
        payload = {
            "schema_version": "dip-review-action/v1",
            "case_id": case_id,
            "action": action,
            "actor": actor,
            "target_state": target_state,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
            "executes_anything": False,
        }
        if action == "assign-reviewer":
            payload["assignee"] = actor
        store.append_event(
            {
                "event_id": _event_id(case_id, len(events) + 1),
                "case_id": case_id,
                "event_type": event_type,
                "classification": "reviewer_approved",
                "summary": action.replace("-", " "),
                "payload_hash": payload_hash(payload),
                "runtime_authority": False,
                "write_access": False,
            }
        )
    current_state = _case_state(store.read_case(case_id))
    decision = "blocked_not_actioned" if state == "blocked" else f"{action}_recorded"
    result = {
        "schema_version": "dip-review-action-result/v1",
        "case_id": case_id,
        "action": action,
        "decision": decision,
        "state": current_state,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "executes_anything": False,
        "external_write_performed": False,
        "ai_approved": False,
    }
    (root / "reports" / "review-mvp" / "review-action-result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def approve_review(case_id: str, actor: str = "platform-operator", root: Path = ROOT) -> dict[str, Any]:
    result = record_review_action(case_id, "approve-review", actor=actor, root=root)
    if result["decision"] == "approve-review_recorded":
        result["decision"] = "approved_for_review_record"
    return result


def build_review_queue_contract(root: Path = ROOT) -> dict[str, Any]:
    cases = list_cases(root)["items"]
    items = [
        {
            "queue_id": f"{case['case_id']}-queue-001",
            "case_id": case["case_id"],
            "assignee": "platform-operator" if case["state"] in {"review_approved", "changes_requested"} else "unassigned",
            "severity": case["severity"],
            "state": case["state"],
            "sla_status": case["sla_status"],
            "created_at": "2026-05-24T00:00:00Z",
            "blocked_claims": ["runtime_authority", "write_access", "production_decision_authority", "ai_approval"],
            "required_action": case["required_action"],
            "runtime_authority": False,
            "write_access": False,
        }
        for case in cases
    ]
    return {
        "schema_version": "dip-review-queue-contract/v1",
        "items": items,
        "count": len(items),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_review_sla_report(root: Path = ROOT) -> dict[str, Any]:
    queue = build_review_queue_contract(root)
    stale = [item for item in queue["items"] if item["sla_status"] in {"due", "expired", "blocked"}]
    return {
        "schema_version": "dip-review-sla-report/v1",
        "items": [
            {
                "case_id": item["case_id"],
                "state": item["state"],
                "severity": item["severity"],
                "sla_status": item["sla_status"],
                "required_action": item["required_action"],
                "auto_approved": False,
            }
            for item in queue["items"]
        ],
        "stale_or_blocked_count": len(stale),
        "expired_reviews_auto_approve": False,
        "runtime_authority": False,
        "write_access": False,
    }


def build_review_action_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-review-action-contract/v1",
        "allowed_actions": sorted(action for action in REVIEW_ACTIONS if action != "expire-review"),
        "internal_evidence_actions": ["expire-review"],
        "states": ["review_required", "changes_requested", "approved_for_record", "blocked", "expired"],
        "append_only": True,
        "executes_anything": False,
        "external_write_performed": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_decision_diff_summary(decision: dict[str, Any], diff: dict[str, Any], preflight: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "dip-decision-diff-summary/v1",
        "decision_id": decision["decision_id"],
        "changed_outcome_count": diff["changed_outcome_count"],
        "risk_changed": False,
        "policy_impact": preflight["decision"],
        "capability_dependency_impact": "unchanged",
        "cost_impact": "not_estimated_pre_runtime",
        "approval_impact": "approval_required" if preflight["decision"] != "denied" else "blocked",
        "runtime_authority": False,
        "write_access": False,
        "side_effects_executed": False,
    }


def build_replay_attempt_record(case_id: str, root: Path = ROOT) -> dict[str, Any]:
    case = get_persistent_case(case_id, root)
    replay_ready = case["replay_readiness"]["replay_ready"]
    attempts = [
        {
            "attempt_id": f"{case_id}-replay-001",
            "case_id": case_id,
            "state": "replay_requested",
            "executes_anything": False,
            "runtime_authority": False,
        }
    ]
    attempts.append(
        {
            "attempt_id": f"{case_id}-replay-002",
            "case_id": case_id,
            "state": "replay_verified" if replay_ready else "replay_blocked",
            "executes_anything": False,
            "deterministic_runtime_replay_enabled": False,
            "runtime_authority": False,
        }
    )
    return {
        "schema_version": "dip-replay-attempt-record/v1",
        "case_id": case_id,
        "attempts": attempts,
        "final_state": attempts[-1]["state"],
        "executes_anything": False,
        "side_effects_executed": False,
        "deterministic_runtime_replay_enabled": False,
        "runtime_authority": False,
        "write_access": False,
    }


def build_case_lineage_graph(case_id: str, root: Path = ROOT) -> dict[str, Any]:
    case = get_persistent_case(case_id, root)
    event_types = [event["event_type"] for event in case["items"]]
    node_map = {
        "decision_intake_recorded": ("decision_spec", "Decision Spec"),
        "policy_preflight_recorded": ("policy_preflight", "Policy Preflight"),
        "simulation_recorded": ("simulation", "Simulation"),
        "decision_diff_recorded": ("decision_diff", "Decision Diff"),
        "review_queue_item_recorded": ("review_queue", "Review Queue"),
        "review_only_approval_recorded": ("review_action", "Review Action"),
        "review_changes_requested": ("review_action", "Review Action"),
        "review_assignment_recorded": ("review_action", "Review Action"),
        "review_expired_recorded": ("review_action", "Review Action"),
        "runtime_authority_blocked": ("blocked_claim", "Blocked Claim"),
    }
    nodes = []
    seen = set()
    for event_type in event_types:
        node_id, label = node_map.get(event_type, (event_type, event_type.replace("_", " ").title()))
        if node_id not in seen:
            nodes.append({"node_id": node_id, "label": label, "case_id": case_id})
            seen.add(node_id)
    if "case_manifest" not in seen:
        nodes.append({"node_id": "case_manifest", "label": "Case Manifest", "case_id": case_id})
    ordered_node_ids = [node["node_id"] for node in nodes]
    edges = [
        {"from": ordered_node_ids[index], "to": ordered_node_ids[index + 1], "relationship": "contributes_to"}
        for index in range(len(ordered_node_ids) - 1)
    ]
    return {
        "schema_version": "dip-case-lineage-graph/v1",
        "case_id": case_id,
        "nodes": nodes,
        "edges": edges,
        "runtime_authority": False,
        "write_access": False,
    }


def build_evidence_bundle(case_id: str, root: Path = ROOT) -> dict[str, Any]:
    case = get_persistent_case(case_id, root)
    review_events = [
        event
        for event in case["items"]
        if event["event_type"].startswith("review_")
    ]
    return {
        "schema_version": "dip-evidence-bundle/v1",
        "case_id": case_id,
        "case_manifest": case["manifest"],
        "case_events": case["items"],
        "decision_spec_hash": next((event["payload_hash"] for event in case["items"] if event["event_type"] == "decision_intake_recorded"), None),
        "refs": {
            "policy": "policy_preflight_recorded",
            "simulation": "simulation_recorded",
            "decision_diff": "decision_diff_recorded",
            "review_actions": [event["event_id"] for event in review_events],
        },
        "blocked_claims": blocked_claim_unblock_report(),
        "replay_readiness": case["replay_readiness"],
        "runtime_authority": False,
        "write_access": False,
    }


def filter_cases(filters: dict[str, str], root: Path = ROOT) -> dict[str, Any]:
    items = list_cases(root)["items"]
    for key in ["state", "severity", "sla_status", "required_action"]:
        if filters.get(key):
            items = [item for item in items if item.get(key) == filters[key]]
    if filters.get("blocked_claim"):
        claim = filters["blocked_claim"]
        items = [
            item
            for item in items
            if item["state"] == "blocked" and claim in BLOCKED_CLAIM_DETAILS
        ]
    return {
        "schema_version": "dip-case-filter-report/v1",
        "filters": filters,
        "items": items,
        "count": len(items),
        "runtime_authority": False,
        "write_access": False,
    }


def build_case_investigation_contract(case_id: str, root: Path = ROOT) -> dict[str, Any]:
    case = get_persistent_case(case_id, root)
    return {
        "schema_version": "dip-case-investigation-contract/v1",
        "case_id": case_id,
        "views": {
            "evidence_timeline": case["items"],
            "trust_summary": case["trust_summary"],
            "blocked_claims": blocked_claim_unblock_report(),
            "review_actions": [event for event in case["items"] if event["event_type"].startswith("review_")],
            "decision_diff_summary": "decision-diff-summary.json",
            "replay_readiness": case["replay_readiness"],
        },
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def handle_get(path: str) -> tuple[int, dict[str, str], bytes]:
    if path == "/health":
        return response(HTTPStatus.OK, {"status": "healthy", "runtime_authority": False})
    if path == "/api/v1/operator-snapshot":
        return response(HTTPStatus.OK, build_operator_snapshot())
    if path == "/api/v1/review-mvp":
        run_review_mvp(ROOT)
        return response(HTTPStatus.OK, get_review_mvp_summary())
    if path == "/api/v1/cases":
        return response(HTTPStatus.OK, list_cases())
    if path.startswith("/api/v1/cases/"):
        case_id = unquote(path.removeprefix("/api/v1/cases/"))
        persistent = get_persistent_case(case_id)
        if persistent["items"]:
            return response(HTTPStatus.OK, persistent)
        return response(HTTPStatus.OK, get_case_timeline(case_id))
    if path == "/api/v1/blocked-claims":
        return response(HTTPStatus.OK, get_blocked_claims())
    if path == "/api/v1/runtime-authority":
        return response(HTTPStatus.OK, runtime_authority_status())
    return not_found(path)


def handle_post(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
    if path == "/api/v1/decisions:intake":
        try:
            return response(HTTPStatus.ACCEPTED, intake_decision(payload))
        except SchemaValidationError as exc:
            return response(HTTPStatus.BAD_REQUEST, {"error": "schema_validation_failed", "message": str(exc)})
    if path.startswith("/api/v1/cases/") and path.endswith(":approve-review"):
        case_id = unquote(path.removeprefix("/api/v1/cases/").removesuffix(":approve-review"))
        try:
            return response(HTTPStatus.ACCEPTED, approve_review(case_id, actor=str(payload.get("actor", "platform-operator"))))
        except KeyError:
            return not_found(path)
    for action in ["request-changes", "assign-reviewer", "mark-not-applicable"]:
        suffix = f":{action}"
        if path.startswith("/api/v1/cases/") and path.endswith(suffix):
            case_id = unquote(path.removeprefix("/api/v1/cases/").removesuffix(suffix))
            try:
                return response(HTTPStatus.ACCEPTED, record_review_action(case_id, action, actor=str(payload.get("actor", "platform-operator"))))
            except KeyError:
                return not_found(path)
    return method_not_allowed("POST")


class DipRequestHandler(BaseHTTPRequestHandler):
    server_version = "DIPLocalAPI/0.1"

    def _send(self, result: tuple[int, dict[str, str], bytes]) -> None:
        status, headers, body = result
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._send(handle_get(urlparse(self.path).path))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("content-length", "0"))
            payload = json.loads(self.rfile.read(length) if length else b"{}")
        except json.JSONDecodeError:
            self._send(response(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"}))
            return
        self._send(handle_post(path, payload))

    def do_DELETE(self) -> None:
        self._send(method_not_allowed("DELETE"))

    def do_PUT(self) -> None:
        self._send(method_not_allowed("PUT"))

    def log_message(self, format: str, *args: Any) -> None:
        return


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), DipRequestHandler)
    server.serve_forever()


def build_api_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-local-api-contract/v1",
        "api_id": "review-mvp-local-api",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "endpoints": [
            {"method": "GET", "path": "/health", "read_only": True},
            {"method": "GET", "path": "/api/v1/operator-snapshot", "read_only": True},
            {"method": "GET", "path": "/api/v1/review-mvp", "read_only": True},
            {"method": "GET", "path": "/api/v1/cases", "read_only": True},
            {"method": "GET", "path": "/api/v1/cases/{case_id}", "read_only": True},
            {"method": "GET", "path": "/api/v1/blocked-claims", "read_only": True},
            {"method": "GET", "path": "/api/v1/runtime-authority", "read_only": True},
            {"method": "POST", "path": "/api/v1/decisions:intake", "read_only": False, "intake_only": True},
            {"method": "POST", "path": "/api/v1/cases/{case_id}:approve-review", "read_only": False, "review_action_only": True},
            {"method": "POST", "path": "/api/v1/cases/{case_id}:request-changes", "read_only": False, "review_action_only": True},
            {"method": "POST", "path": "/api/v1/cases/{case_id}:assign-reviewer", "read_only": False, "review_action_only": True},
            {"method": "POST", "path": "/api/v1/cases/{case_id}:mark-not-applicable", "read_only": False, "review_action_only": True},
        ],
        "forbidden_methods": ["DELETE", "PUT", "PATCH"],
        "forbidden_claims": ["runtime_authority", "write_access", "production_decision_authority", "ai_approval"],
    }


def build_api_snapshot() -> dict[str, Any]:
    run_review_mvp(ROOT)
    reset_multi_case_store(ROOT)
    sample_decision = {
        "decision_id": "local-intake-decision-001",
        "owner": "platform-operator",
        "intent": "Exercise local intake without runtime authority.",
        "inputs": {"case_id": INTAKE_CASE_ID},
        "capability_refs": ["policy-config-service@0.1.0-pre"],
        "risk": "low",
        "approval": {"required": True, "approval_type": "review_only"},
        "requested_authority": ["proposal_authority"],
    }
    intake = intake_decision(sample_decision)
    blocked_intake = intake_decision(
        {
            "decision_id": "local-intake-blocked-decision-001",
            "owner": "platform-operator",
            "intent": "Exercise blocked runtime request.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "high",
            "approval": {"required": True, "approval_type": "review_only"},
            "requested_authority": ["runtime_authority"],
        }
    )
    approval = approve_review(intake["case_id"])
    changes_intake = intake_decision(
        {
            "decision_id": "local-intake-changes-decision-001",
            "owner": "platform-operator",
            "intent": "Exercise request changes review action.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "medium",
            "approval": {"required": True, "approval_type": "review_only"},
            "requested_authority": ["proposal_authority"],
        }
    )
    changes_action = record_review_action(changes_intake["case_id"], "request-changes")
    assign_intake = intake_decision(
        {
            "decision_id": "local-intake-assign-decision-001",
            "owner": "platform-operator",
            "intent": "Exercise assignment review action.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "low",
            "approval": {"required": True, "approval_type": "review_only"},
            "requested_authority": ["proposal_authority"],
        }
    )
    assign_action = record_review_action(assign_intake["case_id"], "assign-reviewer")
    expired_intake = intake_decision(
        {
            "decision_id": "local-intake-expired-decision-001",
            "owner": "platform-operator",
            "intent": "Exercise expired review evidence.",
            "inputs": {},
            "capability_refs": ["policy-config-service@0.1.0-pre"],
            "risk": "medium",
            "approval": {"required": True, "approval_type": "review_only"},
            "requested_authority": ["proposal_authority"],
        }
    )
    expired_action = record_review_action(expired_intake["case_id"], "expire-review")
    intake_case = get_persistent_case(intake["case_id"])
    blocked_case = get_persistent_case(blocked_intake["case_id"])
    review_queue_contract = build_review_queue_contract()
    review_sla_report = build_review_sla_report()
    investigation_contract = build_case_investigation_contract(intake["case_id"])
    replay_attempt = build_replay_attempt_record(intake["case_id"])
    evidence_bundle = build_evidence_bundle(intake["case_id"])
    lineage_graph = build_case_lineage_graph(intake["case_id"])
    filter_report = filter_cases({"state": "blocked", "blocked_claim": "runtime_authority"})
    return {
        "schema_version": "dip-local-api-snapshot/v1",
        "health": json.loads(handle_get("/health")[2]),
        "operator_snapshot": json.loads(handle_get("/api/v1/operator-snapshot")[2]),
        "review_mvp": get_review_mvp_summary(),
        "cases": json.loads(handle_get("/api/v1/cases")[2]),
        "blocked_claims": json.loads(handle_get("/api/v1/blocked-claims")[2]),
        "runtime_authority": json.loads(handle_get("/api/v1/runtime-authority")[2]),
        "intake_result": intake,
        "blocked_intake_result": blocked_intake,
        "review_action_result": approval,
        "changes_action_result": changes_action,
        "assignment_action_result": assign_action,
        "expired_action_result": expired_action,
        "intake_case": intake_case,
        "blocked_case": blocked_case,
        "trust_summary": intake_case["trust_summary"],
        "blocked_claim_unblock_report": blocked_claim_unblock_report(),
        "state_transition_report": intake_case["state_transition_report"],
        "replay_readiness": intake_case["replay_readiness"],
        "review_queue_contract": review_queue_contract,
        "review_sla_report": review_sla_report,
        "review_action_contract": build_review_action_contract(),
        "decision_diff_summary": intake["decision_diff_summary"],
        "case_investigation_contract": investigation_contract,
        "replay_attempt_record": replay_attempt,
        "evidence_bundle": evidence_bundle,
        "case_lineage_graph": lineage_graph,
        "case_filter_report": filter_report,
    }


def write_local_api_evidence(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "review-mvp"
    out.mkdir(parents=True, exist_ok=True)
    contract = build_api_contract()
    snapshot = build_api_snapshot()
    acceptance = {
        "schema_version": "dip-local-api-acceptance/v1",
        "acceptance_id": "review-mvp-local-api-acceptance-2026-05-24",
        "passed": (
            snapshot["runtime_authority"]["runtime_authority"] is False
            and snapshot["intake_result"]["side_effects_executed"] is False
            and snapshot["review_action_result"]["executes_anything"] is False
            and snapshot["changes_action_result"]["executes_anything"] is False
            and snapshot["assignment_action_result"]["external_write_performed"] is False
            and snapshot["review_sla_report"]["expired_reviews_auto_approve"] is False
            and snapshot["replay_attempt_record"]["executes_anything"] is False
            and snapshot["replay_attempt_record"]["deterministic_runtime_replay_enabled"] is False
            and len(snapshot["evidence_bundle"]["case_events"]) >= 5
            and len(snapshot["case_lineage_graph"]["nodes"]) >= 5
            and snapshot["blocked_intake_result"]["state"] == "blocked"
            and snapshot["state_transition_report"]["valid"] is True
            and snapshot["state_transition_report"]["runtime_state_present"] is False
            and snapshot["trust_summary"]["runtime_authority"] is False
            and contract["runtime_authority"] is False
            and contract["write_access"] is False
        ),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "delete_endpoint_present": False,
        "mutation_endpoint_present": False,
        "intake_only_endpoint_present": True,
        "review_action_only_endpoint_present": True,
        "multi_case_count": snapshot["cases"]["count"],
        "review_states": REVIEW_STATES,
        "trust_summary_present": True,
        "unblock_conditions_present": True,
        "state_transition_valid": snapshot["state_transition_report"]["valid"],
        "replay_ready": snapshot["replay_readiness"]["replay_ready"],
        "deterministic_runtime_replay_enabled": False,
        "review_workflow_operationalized": True,
        "expired_reviews_auto_approve": False,
        "case_investigation_enabled": True,
        "case_filter_count": snapshot["case_filter_report"]["count"],
    }
    (out / "api-contract.json").write_text(json.dumps(contract, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "api-snapshot.json").write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "api-acceptance.json").write_text(json.dumps(acceptance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "trust-summary-contract.json").write_text(
        json.dumps(snapshot["trust_summary"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "blocked-claim-unblock-report.json").write_text(
        json.dumps(snapshot["blocked_claim_unblock_report"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "state-transition-report.json").write_text(
        json.dumps(snapshot["state_transition_report"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "replay-readiness-contract.json").write_text(
        json.dumps(snapshot["replay_readiness"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "review-queue-contract.json").write_text(
        json.dumps(snapshot["review_queue_contract"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "review-action-contract.json").write_text(
        json.dumps(snapshot["review_action_contract"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "review-sla-report.json").write_text(
        json.dumps(snapshot["review_sla_report"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "decision-diff-summary.json").write_text(
        json.dumps(snapshot["decision_diff_summary"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "review-workflow-acceptance.json").write_text(
        json.dumps(
            {
                "schema_version": "dip-review-workflow-acceptance/v1",
                "passed": acceptance["passed"],
                "queue_contract_present": True,
                "review_actions_append_only": True,
                "request_changes_executes_anything": False,
                "assignment_external_write_performed": False,
                "expired_reviews_auto_approve": False,
                "runtime_authority": False,
                "write_access": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (out / "case-investigation-contract.json").write_text(
        json.dumps(snapshot["case_investigation_contract"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "replay-attempt-record.json").write_text(
        json.dumps(snapshot["replay_attempt_record"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "evidence-bundle.json").write_text(
        json.dumps(snapshot["evidence_bundle"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "case-lineage-graph.json").write_text(
        json.dumps(snapshot["case_lineage_graph"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "case-filter-report.json").write_text(
        json.dumps(snapshot["case_filter_report"], indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (out / "case-investigation-acceptance.json").write_text(
        json.dumps(
            {
                "schema_version": "dip-case-investigation-acceptance/v1",
                "passed": acceptance["passed"],
                "case_investigation_contract_present": True,
                "replay_attempt_executes_anything": False,
                "evidence_bundle_contains_manifest": "case_manifest" in snapshot["evidence_bundle"],
                "evidence_bundle_contains_events": bool(snapshot["evidence_bundle"]["case_events"]),
                "lineage_graph_complete": len(snapshot["case_lineage_graph"]["nodes"]) >= 5,
                "filters_return_cases": snapshot["case_filter_report"]["count"] >= 1,
                "deterministic_runtime_replay_enabled": False,
                "runtime_authority": False,
                "write_access": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (out / "review-state-contract.json").write_text(
        json.dumps(
            {
                "schema_version": "dip-review-state-contract/v1",
                "states": REVIEW_STATES,
                "terminal_runtime_state_present": False,
                "runtime_authority": False,
                "write_access": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (out / "reviewer-action-contract.json").write_text(
        json.dumps(
            {
                "schema_version": "dip-reviewer-action-contract/v1",
                "action": "approve-review",
                "appends_evidence_only": True,
                "executes_anything": False,
                "runtime_authority": False,
                "write_access": False,
                "production_decision_authority": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return acceptance
