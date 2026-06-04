"""Executable product-plan evidence for the standalone DIP wedge."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from dip_framework.dashboard import render_operator_dashboard
from dip_framework.contracts import ROOT


SERVICES: list[dict[str, Any]] = [
    {
        "service_id": "identity-evidence-service",
        "layer": "foundation",
        "inspired_by": "ML user_service",
        "purpose": "Identity, role, actor, and approval-scope evidence.",
        "first_surface": ["actor_context_read", "approval_scope_read", "identity_evidence_projection"],
        "blocked_authority": ["approval_authority", "mutation_authority", "secret_authority", "runtime_authority"],
        "parallel_lane": "foundation_metadata",
    },
    {
        "service_id": "policy-config-service",
        "layer": "foundation",
        "inspired_by": "ML config_service",
        "purpose": "Versioned policy, config, environment, and freshness evidence.",
        "first_surface": ["policy_bundle_read", "config_version_read", "evidence_freshness_read"],
        "blocked_authority": ["policy_mutation_authority", "secret_authority", "runtime_authority"],
        "parallel_lane": "foundation_metadata",
    },
    {
        "service_id": "capability-registry-service",
        "layer": "capability",
        "inspired_by": "ML marketplace_service",
        "purpose": "Governed capability metadata, versions, trust class, and compatibility evidence.",
        "first_surface": ["capability_metadata_read", "capability_version_graph_read", "trust_class_read"],
        "blocked_authority": ["marketplace_execution_authority", "untrusted_runtime_authority", "write_access"],
        "parallel_lane": "capability_metadata",
    },
    {
        "service_id": "case-evidence-service",
        "layer": "trust",
        "inspired_by": "DIP evidence fixtures",
        "purpose": "Append-only case records, evidence events, manifests, and replay packs.",
        "first_surface": ["append_case_event", "read_case_timeline", "export_replay_pack"],
        "blocked_authority": ["delete_authority", "mutable_history_authority", "runtime_authority"],
        "parallel_lane": "case_evidence",
    },
    {
        "service_id": "review-workflow-service",
        "layer": "human_workflow",
        "inspired_by": "ML calendar/comms/message/alert patterns",
        "purpose": "Review queues, approval workflows, schedules, alerts, messages, and escalation evidence.",
        "first_surface": ["review_queue_read", "approval_task_projection", "escalation_notification_evidence"],
        "blocked_authority": ["automated_approval", "message_as_truth", "runtime_authority"],
        "parallel_lane": "human_workflow",
    },
    {
        "service_id": "shared-context-service",
        "layer": "context",
        "inspired_by": "DIP shared-context contracts",
        "purpose": "Permissioned semantic projections for safe product collaboration.",
        "first_surface": ["context_contract_read", "projection_lineage_read", "policy_gated_context_export"],
        "blocked_authority": ["direct_database_access", "implicit_data_inheritance", "runtime_authority"],
        "parallel_lane": "shared_context",
    },
    {
        "service_id": "source-ingestion-service",
        "layer": "source_projection",
        "inspired_by": "ML DIP metadata endpoints and compute intent metadata",
        "purpose": "Mandatory governed source spine envelopes, projection validation, quarantine, and source lineage.",
        "first_surface": ["source_registry_read", "source_spine_envelope_validate", "projection_quarantine_evidence"],
        "blocked_authority": ["raw_domain_data_ownership", "runtime_authority", "mutation_authority", "production_decision_authority"],
        "parallel_lane": "source_projection",
    },
    {
        "service_id": "usage-cost-service",
        "layer": "economics",
        "inspired_by": "ML billing_service",
        "purpose": "Semantic cost, usage, entitlement projection, and budget evidence.",
        "first_surface": ["cost_estimate_read", "usage_attribution_read", "entitlement_projection_read"],
        "blocked_authority": ["payment_authority", "invoice_mutation", "entitlement_mutation", "runtime_authority"],
        "parallel_lane": "cost_evidence",
    },
    {
        "service_id": "simulation-service",
        "layer": "simulation",
        "inspired_by": "ML ml_runtime_service",
        "purpose": "No-side-effect dry-run and simulation evidence.",
        "first_surface": ["simulation_request_contract", "simulation_result_read", "decision_diff_input"],
        "blocked_authority": ["live_execution_authority", "side_effect_authority", "production_decision_authority"],
        "parallel_lane": "simulation",
    },
    {
        "service_id": "gateway-bff",
        "layer": "api",
        "inspired_by": "ML api_gateway",
        "purpose": "REST-authoritative product API and operator UI composition.",
        "first_surface": ["rest_query_api", "rest_command_intake", "operator_snapshot_read"],
        "blocked_authority": ["direct_state_authority", "runtime_authority", "write_bypass_authority"],
        "parallel_lane": "gateway_read_model",
    },
    {
        "service_id": "realtime-notifier",
        "layer": "notification",
        "inspired_by": "ML ws_gateway_service",
        "purpose": "Notification-only progress events with REST recovery links.",
        "first_surface": ["progress_event", "rest_recovery_uri", "event_resume_cursor"],
        "blocked_authority": ["realtime_source_of_truth", "state_authority", "runtime_authority"],
        "parallel_lane": "realtime_notifications",
    },
]


CORE_PRIMITIVES: list[dict[str, Any]] = [
    {"name": "DecisionSpec", "authority": "canonical_intent", "required_fields": ["decision_id", "owner", "intent", "inputs", "capability_refs", "risk", "approval"]},
    {"name": "EvidenceRecord", "authority": "immutable_evidence", "required_fields": ["evidence_id", "case_id", "source", "classification", "payload_hash", "created_at"]},
    {"name": "TrustState", "authority": "promotion_state", "required_fields": ["state", "evidence_refs", "transition_rule", "blocked_claims"]},
    {"name": "AuthorityGrant", "authority": "explicit_permission", "required_fields": ["authority_type", "subject", "scope", "expiry", "approval_ref"]},
    {"name": "BlockedClaim", "authority": "denial_record", "required_fields": ["claim", "severity", "reason", "unblock_condition"]},
    {"name": "CapabilityNode", "authority": "graph_node", "required_fields": ["capability_id", "version", "trust_class", "dependencies", "explainability_tier"]},
]


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _hash_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_service_plan() -> dict[str, Any]:
    return {
        "schema_version": "dip-product-plan/v1",
        "plan_id": "standalone-dip-product-plan-2026-05-24",
        "evidence_source": "edi_guided_autopilot",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "services": SERVICES,
        "serial_steps": [
            "lock_ml_evidence",
            "standalone_repo_skeleton",
            "core_schema_primitives",
            "fixture_backed_product_api",
            "append_only_case_evidence_store",
            "operator_dashboard",
            "acceptance_gates",
            "ml_adoption_adapter_plan",
        ],
        "parallel_lanes": sorted({service["parallel_lane"] for service in SERVICES}),
    }


def build_schema_registry() -> dict[str, Any]:
    return {
        "schema_version": "dip-schema-registry/v1",
        "registry_id": "standalone-dip-core-schema-registry-2026-05-24",
        "evidence_source": "contract_first",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "primitives": CORE_PRIMITIVES,
        "trust_state_transitions": [
            "fixture_only",
            "contract_validated",
            "observed",
            "replay_verified",
            "reviewer_approved",
            "operationally_certified",
            "release_certified",
        ],
        "authority_types": [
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
        ],
        "permanent_invariants": [
            "AI may propose but cannot approve, execute, or grant authority.",
            "REST is authoritative; realtime is notification-only.",
            "Every composed decision records exact capability versions.",
            "Direct database access is not a product contract.",
        ],
    }


def build_product_api_snapshot() -> dict[str, Any]:
    return {
        "schema_version": "dip-product-api-snapshot/v1",
        "api_id": "standalone-dip-fixture-api-2026-05-24",
        "runtime_authority": False,
        "write_access": False,
        "resources": {
            "decisions": "/api/v1/decisions",
            "review_queue": "/api/v1/review-queue",
            "evidence": "/api/v1/evidence",
            "cases": "/api/v1/cases",
            "capability_graph": "/api/v1/capability-graph",
            "policy_preflight": "/api/v1/policies/preflight",
            "simulations": "/api/v1/simulations",
            "decision_diffs": "/api/v1/decision-diffs",
            "approvals": "/api/v1/approvals",
            "usage": "/api/v1/usage",
            "source_ingestion": "/api/v1/source-ingestion",
            "shared_context": "/api/v1/shared-context",
            "runtime_authority": "/api/v1/runtime/authority",
        },
        "commands_are_intake_only": True,
        "realtime_authoritative": False,
        "fixture_backed": True,
    }


def build_case_store() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    events = [
        {
            "event_id": "case-event-001",
            "case_id": "dip-product-plan-case-001",
            "event_type": "decision_spec_registered",
            "classification": "contract_only",
            "summary": "Standalone DIP service plan registered.",
        },
        {
            "event_id": "case-event-002",
            "case_id": "dip-product-plan-case-001",
            "event_type": "authority_denial_recorded",
            "classification": "reviewer_approved",
            "summary": "Runtime, write, and production decision authority remain blocked.",
        },
        {
            "event_id": "case-event-003",
            "case_id": "dip-product-plan-case-001",
            "event_type": "ml_adoption_boundary_recorded",
            "classification": "observed",
            "summary": "ML is a future adopter and reference source, not the DIP runtime.",
        },
    ]
    manifest = {
        "schema_version": "dip-case-store-manifest/v1",
        "case_id": "dip-product-plan-case-001",
        "append_only": True,
        "delete_authority": False,
        "runtime_authority": False,
        "event_count": len(events),
        "event_hashes": [_hash_payload(event) for event in events],
    }
    manifest["manifest_hash"] = _hash_payload(manifest)
    return manifest, events


def build_ml_adoption_plan() -> dict[str, Any]:
    return {
        "schema_version": "dip-ml-adoption-adapter-plan/v1",
        "plan_id": "ml-to-dip-adoption-plan-2026-05-24",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "relationship": "ML is a future product-pack adopter, not the DIP implementation.",
        "adoption_sequence": [
            "map ML service evidence to DIP clean contracts",
            "admit read-only metadata adapters",
            "pilot dry-run simulation only",
            "compare ML legacy decision flow against DIP case evidence",
            "retire legacy service paths only after release-certified DIP replacements exist",
        ],
        "excluded_from_neutral_core": [
            "ticker_service",
            "market_data_service",
            "data_relay_service",
            "news_service",
            "screener_service",
            "signal_service",
            "payoff_service",
            "algo_engine",
            "execution_service",
            "order_service",
            "backend",
        ],
        "blocked_claims": [
            "ml_runtime_authority",
            "trading_pack_as_core",
            "direct_database_contract",
            "production_decision_execution",
            "untrusted_marketplace_execution",
        ],
    }


def build_acceptance(plan: dict[str, Any], schemas: dict[str, Any], api: dict[str, Any], case_manifest: dict[str, Any], ml_plan: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    if len(plan["services"]) != 11:
        failures.append("expected eleven clean DIP service targets")
    if plan["runtime_authority"] or plan["write_access"] or plan["production_decision_authority"]:
        failures.append("service plan must not grant authority")
    if api["realtime_authoritative"]:
        failures.append("realtime must not be authoritative")
    if not case_manifest["append_only"] or case_manifest["delete_authority"]:
        failures.append("case store must be append-only without delete authority")
    if ml_plan["runtime_authority"] or ml_plan["write_access"] or ml_plan["production_decision_authority"]:
        failures.append("ML adoption plan must remain non-authoritative")
    if not schemas["permanent_invariants"]:
        failures.append("schema registry must define invariants")
    return {
        "schema_version": "dip-product-plan-acceptance/v1",
        "acceptance_id": "standalone-dip-product-plan-acceptance-2026-05-24",
        "passed": not failures,
        "failures": failures,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "completed_steps": plan["serial_steps"],
        "service_count": len(plan["services"]),
        "primitive_count": len(schemas["primitives"]),
        "api_resource_count": len(api["resources"]),
        "case_event_count": case_manifest["event_count"],
    }


def write_product_plan(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "product-plan"
    plan = build_service_plan()
    schemas = build_schema_registry()
    api = build_product_api_snapshot()
    case_manifest, case_events = build_case_store()
    ml_plan = build_ml_adoption_plan()
    acceptance = build_acceptance(plan, schemas, api, case_manifest, ml_plan)
    write_json(out / "service-plan.json", plan)
    write_json(out / "schema-registry.json", schemas)
    write_json(out / "product-api-snapshot.json", api)
    write_json(out / "case-store-manifest.json", case_manifest)
    (out / "case-events.jsonl").write_text(
        "".join(json.dumps(event, sort_keys=True) + "\n" for event in case_events),
        encoding="utf-8",
    )
    write_json(out / "ml-adoption-adapter-plan.json", ml_plan)
    write_json(out / "acceptance.json", acceptance)
    (out / "operator-dashboard.html").write_text(render_operator_dashboard(), encoding="utf-8")
    return acceptance


def validate_product_plan(root: Path = ROOT) -> dict[str, Any]:
    acceptance_path = root / "reports" / "product-plan" / "acceptance.json"
    if not acceptance_path.exists():
        return {"passed": False, "failures": ["product-plan acceptance artifact missing"]}
    acceptance = json.loads(acceptance_path.read_text(encoding="utf-8"))
    required = [
        "service-plan.json",
        "schema-registry.json",
        "product-api-snapshot.json",
        "case-store-manifest.json",
        "case-events.jsonl",
        "ml-adoption-adapter-plan.json",
        "operator-dashboard.html",
    ]
    failures = list(acceptance.get("failures", []))
    for name in required:
        if not (root / "reports" / "product-plan" / name).exists():
            failures.append(f"missing product-plan artifact: {name}")
    return {"passed": acceptance.get("passed") is True and not failures, "failures": failures}
