"""Iteration B case and review platform evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.contracts import ROOT
from dip_framework.local_api import (
    build_case_investigation_contract,
    build_case_lineage_graph,
    build_evidence_bundle,
    build_review_action_contract,
    build_review_queue_contract,
    build_review_sla_report,
    build_replay_attempt_record,
    filter_cases,
    write_local_api_evidence,
)
from dip_framework.service_foundation import LocalJsonStorageAdapter


def build_durable_case_store_contract(snapshot: dict[str, Any]) -> dict[str, Any]:
    bundle = snapshot["evidence_bundle"]
    return {
        "schema_version": "dip-durable-case-store-contract/v1",
        "adapter": "local_json_append_only",
        "case_id": bundle["case_id"],
        "append_only": True,
        "delete_authority": False,
        "mutation_authority": False,
        "runtime_authority": False,
        "write_access": False,
        "manifest_hash": bundle["case_manifest"]["manifest_hash"],
        "event_count": bundle["case_manifest"]["event_count"],
        "production_database_attached": False,
        "future_backend": "postgres_or_object_store",
        "blocked_claims": [
            "production_durable_database_not_attached",
            "migration_evidence_missing",
            "external_write_adapters_blocked",
        ],
    }


def build_case_review_platform_contract(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "dip-case-review-platform-contract/v1",
        "surfaces": {
            "case_store": "durable-case-store-contract.json",
            "review_queue": "review-queue-contract.json",
            "review_actions": "review-action-contract.json",
            "case_investigation": "case-investigation-contract.json",
            "replay": "replay-attempt-record.json",
            "evidence_bundle": "evidence-bundle.json",
            "filters": "case-filter-report.json",
        },
        "case_count": snapshot["cases"]["count"],
        "review_queue_count": snapshot["review_queue_contract"]["count"],
        "case_filter_count": snapshot["case_filter_report"]["count"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_iteration_b_acceptance(snapshot: dict[str, Any], durable_store: dict[str, Any]) -> dict[str, Any]:
    replay = snapshot["replay_attempt_record"]
    bundle = snapshot["evidence_bundle"]
    graph = snapshot["case_lineage_graph"]
    queue = snapshot["review_queue_contract"]
    failures = []
    if durable_store.get("append_only") is not True:
        failures.append("durable case store is not append-only")
    if replay.get("executes_anything") is not False:
        failures.append("replay attempt executed behavior")
    if not bundle.get("case_events"):
        failures.append("evidence bundle missing events")
    if len(graph.get("nodes", [])) < 5 or len(graph.get("edges", [])) < 4:
        failures.append("lineage graph incomplete")
    if queue.get("count", 0) < 1:
        failures.append("review queue empty")
    if snapshot["review_sla_report"].get("expired_reviews_auto_approve") is not False:
        failures.append("expired reviews auto-approved")
    return {
        "schema_version": "dip-iteration-b-acceptance/v1",
        "iteration": "B-case-and-review-platform",
        "passed": not failures,
        "failures": failures,
        "case_store_ready": durable_store["append_only"],
        "review_queue_ready": queue["count"] >= 1,
        "review_actions_ready": snapshot["review_action_contract"]["append_only"],
        "investigation_ready": bool(snapshot["case_investigation_contract"]["views"]["evidence_timeline"]),
        "replay_metadata_ready": replay["executes_anything"] is False,
        "evidence_bundle_ready": bool(bundle["case_events"]),
        "filters_ready": snapshot["case_filter_report"]["count"] >= 1,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": durable_store["blocked_claims"],
    }


def build_case_review_snapshot(root: Path = ROOT) -> dict[str, Any]:
    write_local_api_evidence(root)
    api_snapshot = json.loads((root / "reports" / "review-mvp" / "api-snapshot.json").read_text(encoding="utf-8"))
    case_id = api_snapshot["intake_result"]["case_id"]
    return {
        **api_snapshot,
        "case_investigation_contract": build_case_investigation_contract(case_id, root),
        "replay_attempt_record": build_replay_attempt_record(case_id, root),
        "evidence_bundle": build_evidence_bundle(case_id, root),
        "case_lineage_graph": build_case_lineage_graph(case_id, root),
        "case_filter_report": filter_cases({"state": "blocked", "blocked_claim": "runtime_authority"}, root),
        "review_queue_contract": build_review_queue_contract(root),
        "review_action_contract": build_review_action_contract(),
        "review_sla_report": build_review_sla_report(root),
    }


def write_case_review_platform(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "case-review-platform"
    storage = LocalJsonStorageAdapter(out)
    snapshot = build_case_review_snapshot(root)
    durable_store = build_durable_case_store_contract(snapshot)
    platform_contract = build_case_review_platform_contract(snapshot)
    acceptance = build_iteration_b_acceptance(snapshot, durable_store)
    storage.write_json("durable-case-store-contract.json", durable_store)
    storage.write_json("case-review-platform-contract.json", platform_contract)
    storage.write_json("review-queue-contract.json", snapshot["review_queue_contract"])
    storage.write_json("review-action-contract.json", snapshot["review_action_contract"])
    storage.write_json("review-sla-report.json", snapshot["review_sla_report"])
    storage.write_json("case-investigation-contract.json", snapshot["case_investigation_contract"])
    storage.write_json("replay-attempt-record.json", snapshot["replay_attempt_record"])
    storage.write_json("evidence-bundle.json", snapshot["evidence_bundle"])
    storage.write_json("case-lineage-graph.json", snapshot["case_lineage_graph"])
    storage.write_json("case-filter-report.json", snapshot["case_filter_report"])
    storage.write_json("iteration-b-acceptance.json", acceptance)
    return acceptance


def validate_case_review_platform(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "case-review-platform"
    required = [
        "durable-case-store-contract.json",
        "case-review-platform-contract.json",
        "review-queue-contract.json",
        "review-action-contract.json",
        "review-sla-report.json",
        "case-investigation-contract.json",
        "replay-attempt-record.json",
        "evidence-bundle.json",
        "case-lineage-graph.json",
        "case-filter-report.json",
        "iteration-b-acceptance.json",
    ]
    failures = [f"missing case-review-platform artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = json.loads((out / "iteration-b-acceptance.json").read_text(encoding="utf-8"))
        durable_store = json.loads((out / "durable-case-store-contract.json").read_text(encoding="utf-8"))
        replay = json.loads((out / "replay-attempt-record.json").read_text(encoding="utf-8"))
        if acceptance.get("passed") is not True:
            failures.append("iteration B acceptance did not pass")
        if durable_store.get("delete_authority") or durable_store.get("mutation_authority"):
            failures.append("case store grants delete or mutation authority")
        if replay.get("executes_anything") or replay.get("runtime_authority"):
            failures.append("replay record grants runtime behavior")
    return {"passed": not failures, "failures": failures}
