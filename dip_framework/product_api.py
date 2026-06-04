"""Fixture-backed Product API for the pre-runtime DIP wedge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.case_store import JsonlCaseStore
from dip_framework.contracts import ROOT
from dip_framework.schemas import runtime_authority_status


PRODUCT_PLAN_DIR = ROOT / "reports" / "product-plan"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_json_if_exists(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return load_json(path)


def service_plan() -> dict[str, Any]:
    return load_json(PRODUCT_PLAN_DIR / "service-plan.json")


def schema_registry() -> dict[str, Any]:
    return load_json(PRODUCT_PLAN_DIR / "schema-registry.json")


def product_api_snapshot() -> dict[str, Any]:
    return load_json(PRODUCT_PLAN_DIR / "product-api-snapshot.json")


def list_services() -> dict[str, Any]:
    plan = service_plan()
    return {
        "items": plan["services"],
        "count": len(plan["services"]),
        "runtime_authority": plan["runtime_authority"],
        "write_access": plan["write_access"],
    }


def list_decisions() -> dict[str, Any]:
    return {
        "items": [
            {
                "decision_id": "dip-product-plan-case-001",
                "state": "review_ready",
                "owner": "platform",
                "runtime_authority": False,
            }
        ],
        "runtime_authority": False,
    }


def get_review_queue() -> dict[str, Any]:
    return {
        "items": [
            {
                "queue_id": "review-dip-product-plan-001",
                "case_id": "dip-product-plan-case-001",
                "state": "review_ready",
                "blocked_claims": [
                    "runtime_authority",
                    "write_access",
                    "production_decision_authority",
                    "ai_approval",
                ],
            }
        ],
        "automated_approval": False,
    }


def get_case_timeline(case_id: str) -> dict[str, Any]:
    store = JsonlCaseStore(PRODUCT_PLAN_DIR / "case-events.jsonl")
    return {
        "case_id": case_id,
        "items": store.read_case(case_id),
        "manifest": store.manifest(case_id),
        "runtime_authority": False,
    }


def get_capability_graph() -> dict[str, Any]:
    services = service_plan()["services"]
    return {
        "nodes": [
            {
                "node_id": service["service_id"],
                "version": "0.1.0-pre",
                "trust_class": "contract_only",
                "layer": service["layer"],
                "blocked_authority": service["blocked_authority"],
            }
            for service in services
        ],
        "edges": [
            {"from": "gateway-bff", "to": "case-evidence-service", "relationship": "reads_case_evidence"},
            {"from": "gateway-bff", "to": "review-workflow-service", "relationship": "reads_review_queue"},
            {"from": "simulation-service", "to": "capability-registry-service", "relationship": "resolves_capability_versions"},
            {"from": "source-ingestion-service", "to": "case-evidence-service", "relationship": "records_source_projection_evidence"},
            {"from": "source-ingestion-service", "to": "shared-context-service", "relationship": "publishes_governed_projections"},
            {"from": "shared-context-service", "to": "case-evidence-service", "relationship": "records_projection_lineage"},
        ],
        "runtime_authority": False,
    }


def get_blocked_claims() -> dict[str, Any]:
    blocked = sorted({claim for service in service_plan()["services"] for claim in service["blocked_authority"]})
    return {
        "items": blocked,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_operator_snapshot() -> dict[str, Any]:
    authority = runtime_authority_status()
    services = list_services()
    queue = get_review_queue()
    blocked = get_blocked_claims()
    graph = get_capability_graph()
    return {
        "schema_version": "dip-operator-snapshot/v1",
        "service_count": services["count"],
        "review_queue_count": len(queue["items"]),
        "blocked_claim_count": len(blocked["items"]),
        "capability_node_count": len(graph["nodes"]),
        "capability_edge_count": len(graph["edges"]),
        **authority,
    }


def get_review_mvp_summary() -> dict[str, Any]:
    review_dir = ROOT / "reports" / "review-mvp"
    acceptance = load_json_if_exists(review_dir / "acceptance.json", {})
    queue = load_json_if_exists(review_dir / "review-queue.json", {"items": []})
    preflight = load_json_if_exists(review_dir / "policy-preflight.json", {})
    simulation = load_json_if_exists(review_dir / "simulation-result.json", {})
    diff = load_json_if_exists(review_dir / "decision-diff.json", {})
    approval = load_json_if_exists(review_dir / "approval-record.json", {})
    return {
        "available": bool(acceptance),
        "acceptance_passed": acceptance.get("passed", False),
        "preflight_decision": preflight.get("decision"),
        "simulation_case_count": simulation.get("case_count", 0),
        "changed_outcome_count": diff.get("changed_outcome_count", 0),
        "review_queue_count": len(queue.get("items", [])),
        "approval_decision": approval.get("decision"),
        "approval_executes_anything": approval.get("executes_anything", False),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
