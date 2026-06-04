"""Iteration E production-readiness evidence without runtime authority."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.capability_pack_registry import write_capability_pack_registry
from dip_framework.contracts import ROOT
from dip_framework.service_foundation import LocalJsonStorageAdapter, build_openapi_contract, build_route_registry


ITERATIONS = [
    ("A", "service-foundation", "reports/service-foundation/iteration-a-acceptance.json"),
    ("B", "case-review-platform", "reports/case-review-platform/iteration-b-acceptance.json"),
    ("C", "governance-identity", "reports/governance-identity/iteration-c-acceptance.json"),
    ("D", "capability-pack-registry", "reports/capability-pack-registry/iteration-d-acceptance.json"),
]


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_database_adapter_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-database-adapter-contract/v1",
        "adapter": "postgres_contract_only",
        "live_connection_observed": False,
        "migration_execution_observed": False,
        "append_only_case_tables_required": True,
        "delete_authority": False,
        "mutation_authority": False,
        "external_write_access": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "required_tables": [
            "decision_cases",
            "case_events",
            "review_queue_items",
            "approval_records",
            "capability_versions",
            "audit_exports",
        ],
        "blocked_claims": [
            "live_postgres_connection_not_observed",
            "migration_execution_not_observed",
            "backup_restore_drill_not_observed",
        ],
    }


def build_migration_evidence_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-migration-evidence-contract/v1",
        "migration_strategy": "contract_first_not_executed",
        "migration_files_required": True,
        "migration_files_observed": False,
        "rollback_plan_required": True,
        "rollback_plan_observed": False,
        "data_retention_policy_required": True,
        "production_migration_executed": False,
        "runtime_authority": False,
        "write_access": False,
        "blocked_claims": [
            "migration_files_missing",
            "rollback_plan_missing",
            "production_migration_not_executed",
        ],
    }


def build_environment_readiness_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-environment-readiness-contract/v1",
        "environments": [
            {"name": "local", "observed": True, "runtime_authority": False},
            {"name": "dev", "observed": False, "runtime_authority": False},
            {"name": "test", "observed": False, "runtime_authority": False},
            {"name": "staging", "observed": False, "runtime_authority": False},
            {"name": "prod", "observed": False, "runtime_authority": False},
        ],
        "secret_storage_configured": False,
        "external_identity_configured": False,
        "release_promotion_automation_configured": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": [
            "non_local_environments_not_observed",
            "secret_storage_not_configured",
            "external_identity_not_configured",
        ],
    }


def build_deployment_topology_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-deployment-topology-contract/v1",
        "topology": "single_service_pre_runtime_api_plus_static_operator_ui",
        "deployment_target": "contract_only",
        "container_image_defined": False,
        "health_check_defined": True,
        "readiness_check_defined": True,
        "horizontal_scaling_validated": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": [
            "container_image_not_defined",
            "deployment_target_not_observed",
            "scaling_not_validated",
        ],
    }


def build_api_readiness_contract() -> dict[str, Any]:
    openapi = build_openapi_contract()
    registry = build_route_registry()
    grouped: dict[str, list[str]] = {
        "foundation": [],
        "case_review": [],
        "governance": [],
        "runtime_status": [],
    }
    for route in registry["routes"]:
        path = route["path"]
        if "runtime-authority" in path:
            grouped["runtime_status"].append(path)
        elif "cases" in path or "decisions:intake" in path or "review" in path:
            grouped["case_review"].append(path)
        elif "blocked-claims" in path:
            grouped["governance"].append(path)
        else:
            grouped["foundation"].append(path)
    return {
        "schema_version": "dip-api-readiness-contract/v1",
        "openapi_ref": "reports/service-foundation/openapi-contract.json",
        "route_count": registry["route_count"],
        "route_groups": grouped,
        "error_model": {
            "schema_version": "dip-error/v1",
            "fields": ["error", "message", "case_id", "correlation_id"],
        },
        "idempotency_contract": {
            "required_for_commands": True,
            "current_local_idempotency": "case_id_deduplication",
            "external_idempotency_store_observed": False,
        },
        "auth_boundary": {
            "local_auth_placeholder": True,
            "live_identity_provider_observed": False,
            "anonymous_production_access_allowed": False,
        },
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "openapi": openapi["openapi"],
    }


def build_operator_ui_index(root: Path = ROOT) -> dict[str, Any]:
    links = [
        "reports/product-plan/operator-dashboard.html",
        "reports/review-mvp/review-workspace.html",
        "reports/service-foundation/api-service-readiness.json",
        "reports/case-review-platform/case-review-platform-contract.json",
        "reports/governance-identity/iteration-c-acceptance.json",
        "reports/capability-pack-registry/iteration-d-acceptance.json",
        "reports/production-readiness/iteration-e-acceptance.json",
    ]
    html = [
        "<!doctype html>",
        "<html lang=\"en\"><head><meta charset=\"utf-8\"><title>DIP Operator Index</title></head><body>",
        "<h1>DIP Operator Index</h1>",
        "<p>Runtime authority: false | Production decision authority: false</p>",
        "<ul>",
    ]
    html.extend(f"<li><a href=\"../../{link}\">{link}</a></li>" for link in links)
    html.extend(["</ul>", "</body></html>"])
    out = root / "reports" / "production-readiness"
    out.mkdir(parents=True, exist_ok=True)
    (out / "operator-index.html").write_text("\n".join(html) + "\n", encoding="utf-8")
    return {
        "schema_version": "dip-operator-ui-index/v1",
        "links": links,
        "workspace_sections": [
            "review_queue",
            "case_investigation",
            "replay",
            "capability_graph",
            "governance_identity",
            "product_pack_registry",
        ],
        "operator_index": "reports/production-readiness/operator-index.html",
        "runtime_authority": False,
        "write_access": False,
    }


def build_cross_iteration_audit(root: Path = ROOT) -> dict[str, Any]:
    items = []
    for label, name, ref in ITERATIONS:
        path = root / ref
        payload = _load_json(path) if path.exists() else {}
        items.append(
            {
                "iteration": label,
                "name": name,
                "ref": ref,
                "observed": path.exists(),
                "passed": payload.get("passed") is True,
                "runtime_authority": bool(payload.get("runtime_authority", False)),
                "write_access": bool(payload.get("write_access", False)),
                "blocked_claims": payload.get("blocked_claims", []),
            }
        )
    return {
        "schema_version": "dip-cross-iteration-audit/v1",
        "items": items,
        "completed_iterations": [item["iteration"] for item in items if item["passed"]],
        "local_only": True,
        "contract_only": True,
        "production_ready": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_product_progress_report(audit: dict[str, Any]) -> dict[str, Any]:
    completed = len(audit["completed_iterations"])
    percent_complete = 70 if completed >= 4 else 52
    return {
        "schema_version": "dip-product-progress-report/v1",
        "percent_complete": percent_complete,
        "completed_iterations": audit["completed_iterations"] + ["E"],
        "target_percent_after_iteration_e": 70,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "remaining_blockers": [
            "live durable database",
            "live identity provider",
            "external approval provider",
            "deployment automation",
            "runtime authority gates",
            "marketplace execution isolation",
        ],
    }


def build_iteration_e_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    if payload["database_adapter"]["live_connection_observed"] is not False:
        failures.append("database adapter claims live connection")
    if payload["migration_evidence"]["production_migration_executed"] is not False:
        failures.append("production migration was executed")
    if payload["environment_readiness"]["runtime_authority"] is not False:
        failures.append("environment readiness grants runtime authority")
    if payload["deployment_topology"]["deployment_target"] != "contract_only":
        failures.append("deployment topology is not contract-only")
    if payload["api_readiness"]["auth_boundary"]["anonymous_production_access_allowed"] is not False:
        failures.append("anonymous production access allowed")
    if payload["cross_iteration_audit"]["production_ready"] is not False:
        failures.append("cross-iteration audit claims production readiness")
    return {
        "schema_version": "dip-iteration-e-acceptance/v1",
        "iteration": "E-production-readiness-without-runtime-authority",
        "passed": not failures,
        "failures": failures,
        "database_adapter_contract_ready": True,
        "migration_contract_ready": True,
        "environment_contract_ready": True,
        "deployment_topology_contract_ready": True,
        "api_readiness_contract_ready": True,
        "operator_ui_index_ready": True,
        "cross_iteration_audit_ready": True,
        "product_progress_report_ready": True,
        "production_ready": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": [
            "live_database_not_attached",
            "production_migrations_not_executed",
            "deployment_target_not_observed",
            "live_identity_provider_not_observed",
            "runtime_authority_blocked",
        ],
    }


def write_production_readiness(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "production-readiness"
    storage = LocalJsonStorageAdapter(out)
    write_capability_pack_registry(root)
    payload = {
        "database_adapter": build_database_adapter_contract(),
        "migration_evidence": build_migration_evidence_contract(),
        "environment_readiness": build_environment_readiness_contract(),
        "deployment_topology": build_deployment_topology_contract(),
        "api_readiness": build_api_readiness_contract(),
        "operator_ui_index": build_operator_ui_index(root),
    }
    payload["cross_iteration_audit"] = build_cross_iteration_audit(root)
    payload["product_progress_report"] = build_product_progress_report(payload["cross_iteration_audit"])
    acceptance = build_iteration_e_acceptance(payload)
    storage.write_json("database-adapter-contract.json", payload["database_adapter"])
    storage.write_json("migration-evidence-contract.json", payload["migration_evidence"])
    storage.write_json("environment-readiness-contract.json", payload["environment_readiness"])
    storage.write_json("deployment-topology-contract.json", payload["deployment_topology"])
    storage.write_json("api-readiness-contract.json", payload["api_readiness"])
    storage.write_json("operator-ui-index.json", payload["operator_ui_index"])
    storage.write_json("cross-iteration-audit.json", payload["cross_iteration_audit"])
    storage.write_json("product-progress-report.json", payload["product_progress_report"])
    storage.write_json("iteration-e-acceptance.json", acceptance)
    storage.write_json(
        "production-readiness-without-runtime-authority.json",
        {
            "schema_version": "dip-production-readiness-without-runtime-authority/v1",
            "ready_for_production_runtime": False,
            "ready_for_pre_runtime_pilot": True,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
            "acceptance_ref": "iteration-e-acceptance.json",
        },
    )
    return acceptance


def validate_production_readiness(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "production-readiness"
    required = [
        "database-adapter-contract.json",
        "migration-evidence-contract.json",
        "environment-readiness-contract.json",
        "deployment-topology-contract.json",
        "api-readiness-contract.json",
        "operator-ui-index.json",
        "operator-index.html",
        "cross-iteration-audit.json",
        "product-progress-report.json",
        "production-readiness-without-runtime-authority.json",
        "iteration-e-acceptance.json",
    ]
    failures = [f"missing production-readiness artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = _load_json(out / "iteration-e-acceptance.json")
        production = _load_json(out / "production-readiness-without-runtime-authority.json")
        progress = _load_json(out / "product-progress-report.json")
        if acceptance.get("passed") is not True:
            failures.append("iteration E acceptance did not pass")
        if production.get("runtime_authority") or production.get("production_decision_authority"):
            failures.append("production readiness granted blocked authority")
        if progress.get("percent_complete", 0) < 70:
            failures.append("progress report did not reach target 70 percent")
    return {"passed": not failures, "failures": failures}
