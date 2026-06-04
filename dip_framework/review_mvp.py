"""End-to-end pre-runtime review queue MVP workflow."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.case_store import JsonlCaseStore, payload_hash, verify_manifest
from dip_framework.contracts import ROOT
from dip_framework.diff import compute_decision_diff
from dip_framework.policy import evaluate_preflight
from dip_framework.schemas import DecisionSpec
from dip_framework.simulation import dry_run_decision


REVIEW_MVP_DIR = ROOT / "reports" / "review-mvp"
CASE_ID = "review-mvp-case-001"
DECISION_ID = "review-mvp-decision-001"


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def default_decision_spec() -> dict[str, Any]:
    return {
        "decision_id": DECISION_ID,
        "owner": "platform-operator",
        "intent": "Route a proposed product decision through governed review before any runtime use.",
        "inputs": {"case_id": CASE_ID, "source": "fixture"},
        "capability_refs": [
            "policy-config-service@0.1.0-pre",
            "simulation-service@0.1.0-pre",
            "review-workflow-service@0.1.0-pre",
        ],
        "risk": "medium",
        "approval": {"required": True, "approval_type": "review_only"},
        "requested_authority": ["proposal_authority", "simulation_authority"],
        "runtime_authority": False,
        "production_decision_authority": False,
    }


def default_simulation_cases() -> list[dict[str, Any]]:
    return [
        {"case_id": "case-low-risk", "risk": "low"},
        {"case_id": "case-medium-risk", "risk": "medium"},
        {"case_id": "case-high-risk", "risk": "high"},
    ]


def baseline_outputs(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"case_id": item["case_id"], "result": "manual_review"} for item in cases]


def append_evidence(store: JsonlCaseStore, event_id: str, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return store.append_event(
        {
            "event_id": event_id,
            "case_id": CASE_ID,
            "event_type": event_type,
            "classification": "observed",
            "summary": event_type.replace("_", " "),
            "payload_hash": payload_hash(payload),
            "runtime_authority": False,
            "write_access": False,
        }
    )


def build_review_queue_item(preflight: dict[str, Any], diff: dict[str, Any]) -> dict[str, Any]:
    blocked_claims = [
        "runtime_authority",
        "write_access",
        "production_decision_authority",
        "ai_approval",
    ]
    return {
        "schema_version": "dip-review-queue-item/v1",
        "queue_id": "review-mvp-queue-001",
        "case_id": CASE_ID,
        "decision_id": DECISION_ID,
        "state": "approval_required" if preflight["decision"] == "approval_required" else "preflight_blocked",
        "preflight_decision": preflight["decision"],
        "changed_outcome_count": diff["changed_outcome_count"],
        "blocked_claims": blocked_claims,
        "runtime_authority": False,
        "write_access": False,
        "automated_approval": False,
    }


def build_review_only_approval() -> dict[str, Any]:
    return {
        "schema_version": "dip-approval-record/v1",
        "approval_id": "review-mvp-approval-001",
        "case_id": CASE_ID,
        "decision_id": DECISION_ID,
        "approval_type": "review_evidence_only",
        "decision": "approved_for_review_record",
        "approver_identity": "platform-operator",
        "ai_approved": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "executes_anything": False,
    }


def build_acceptance(
    preflight: dict[str, Any],
    simulation: dict[str, Any],
    diff: dict[str, Any],
    approval: dict[str, Any],
    manifest_valid: bool,
) -> dict[str, Any]:
    failures = []
    if preflight.get("runtime_authority") or preflight.get("write_access"):
        failures.append("preflight granted authority")
    if simulation.get("side_effects_executed") or simulation.get("runtime_authority"):
        failures.append("simulation executed side effects")
    if diff.get("side_effects_executed") or diff.get("runtime_authority"):
        failures.append("diff executed side effects")
    if approval.get("ai_approved") or approval.get("runtime_authority") or approval.get("executes_anything"):
        failures.append("approval exceeded review-only authority")
    if not manifest_valid:
        failures.append("case manifest verification failed")
    return {
        "schema_version": "dip-review-mvp-acceptance/v1",
        "acceptance_id": "review-mvp-acceptance-2026-05-24",
        "passed": not failures,
        "failures": failures,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "ai_approval_allowed": False,
        "side_effects_executed": False,
        "preflight_decision": preflight["decision"],
        "simulation_case_count": simulation["case_count"],
        "changed_outcome_count": diff["changed_outcome_count"],
        "case_manifest_valid": manifest_valid,
    }


def run_review_mvp(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "review-mvp"
    out.mkdir(parents=True, exist_ok=True)
    event_path = out / "case-events.jsonl"
    if event_path.exists():
        event_path.unlink()
    store = JsonlCaseStore(event_path)

    decision = default_decision_spec()
    DecisionSpec.from_dict(decision)
    cases = default_simulation_cases()
    preflight = evaluate_preflight(decision)
    simulation = dry_run_decision(decision, cases)
    diff = compute_decision_diff(
        decision_id=DECISION_ID,
        baseline_outputs=baseline_outputs(cases),
        proposed_outputs=simulation["outputs"],
    )
    queue_item = build_review_queue_item(preflight, diff)
    approval = build_review_only_approval()

    append_evidence(store, "review-mvp-event-001", "decision_intake_recorded", decision)
    append_evidence(store, "review-mvp-event-002", "policy_preflight_recorded", preflight)
    append_evidence(store, "review-mvp-event-003", "simulation_recorded", simulation)
    append_evidence(store, "review-mvp-event-004", "decision_diff_recorded", diff)
    append_evidence(store, "review-mvp-event-005", "review_queue_item_recorded", queue_item)
    append_evidence(store, "review-mvp-event-006", "review_only_approval_recorded", approval)

    manifest = store.manifest(CASE_ID)
    acceptance = build_acceptance(preflight, simulation, diff, approval, verify_manifest(store, manifest))

    write_json(out / "decision-spec.json", decision)
    write_json(out / "policy-preflight.json", preflight)
    write_json(out / "simulation-result.json", simulation)
    write_json(out / "decision-diff.json", diff)
    write_json(out / "review-queue.json", {"items": [queue_item], "automated_approval": False})
    write_json(out / "approval-record.json", approval)
    write_json(out / "case-manifest.json", manifest)
    write_json(out / "acceptance.json", acceptance)
    return acceptance


def validate_review_mvp(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "review-mvp"
    required = [
        "decision-spec.json",
        "policy-preflight.json",
        "simulation-result.json",
        "decision-diff.json",
        "review-queue.json",
        "approval-record.json",
        "case-events.jsonl",
        "case-manifest.json",
        "acceptance.json",
    ]
    failures = [f"missing review-mvp artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
        failures.extend(acceptance.get("failures", []))
        if acceptance.get("passed") is not True:
            failures.append("review-mvp acceptance did not pass")
    return {"passed": not failures, "failures": failures}
