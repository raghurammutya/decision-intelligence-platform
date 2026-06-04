"""Iteration D capability and product-pack registry evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from dip_framework.contracts import ROOT
from dip_framework.governance_identity import write_governance_identity
from dip_framework.schemas import CapabilityNode
from dip_framework.service_foundation import LocalJsonStorageAdapter


def build_capability_registry() -> dict[str, Any]:
    capabilities = [
        {
            "capability_id": "dip-policy-preflight",
            "version": "0.1.0-pre",
            "trust_class": "trusted_internal",
            "dependencies": [],
            "explainability_tier": 3,
            "certification_state": "observed",
            "runtime_invocation_allowed": False,
            "marketplace_execution_allowed": False,
        },
        {
            "capability_id": "dip-simulation-dry-run",
            "version": "0.1.0-pre",
            "trust_class": "trusted_internal",
            "dependencies": ["dip-policy-preflight@0.1.0-pre"],
            "explainability_tier": 3,
            "certification_state": "observed",
            "runtime_invocation_allowed": False,
            "marketplace_execution_allowed": False,
        },
        {
            "capability_id": "dip-case-evidence-bundle",
            "version": "0.1.0-pre",
            "trust_class": "trusted_internal",
            "dependencies": ["dip-policy-preflight@0.1.0-pre", "dip-simulation-dry-run@0.1.0-pre"],
            "explainability_tier": 4,
            "certification_state": "observed",
            "runtime_invocation_allowed": False,
            "marketplace_execution_allowed": False,
        },
        {
            "capability_id": "future-ml-trading-pack-adapter",
            "version": "0.1.0-pre",
            "trust_class": "restricted_external",
            "dependencies": ["dip-case-evidence-bundle@0.1.0-pre"],
            "explainability_tier": 2,
            "certification_state": "candidate",
            "runtime_invocation_allowed": False,
            "marketplace_execution_allowed": False,
        },
    ]
    validated = [
        {
            **CapabilityNode.from_dict(item).__dict__,
            "certification_state": item["certification_state"],
            "runtime_invocation_allowed": item["runtime_invocation_allowed"],
            "marketplace_execution_allowed": item["marketplace_execution_allowed"],
        }
        for item in capabilities
    ]
    return {
        "schema_version": "dip-capability-registry/v1",
        "registry_id": "iteration-d-capability-registry",
        "capabilities": validated,
        "capability_count": len(validated),
        "runtime_authority": False,
        "write_access": False,
        "marketplace_execution_authority": False,
        "production_decision_authority": False,
    }


def build_capability_version_graph(registry: dict[str, Any]) -> dict[str, Any]:
    nodes = [
        {
            "node_id": f"{item['capability_id']}@{item['version']}",
            "capability_id": item["capability_id"],
            "version": item["version"],
            "trust_class": item["trust_class"],
            "certification_state": item["certification_state"],
        }
        for item in registry["capabilities"]
    ]
    edges = []
    for item in registry["capabilities"]:
        source = f"{item['capability_id']}@{item['version']}"
        for dependency in item["dependencies"]:
            edges.append({"from": source, "to": dependency, "relationship": "depends_on"})
    return {
        "schema_version": "dip-capability-version-graph/v1",
        "nodes": nodes,
        "edges": edges,
        "runtime_authority": False,
        "write_access": False,
    }


def build_certification_states(registry: dict[str, Any]) -> dict[str, Any]:
    allowed_states = ["candidate", "observed", "certified", "restricted", "revoked"]
    return {
        "schema_version": "dip-capability-certification-states/v1",
        "allowed_states": allowed_states,
        "promotion_evidence_required": [
            "neutral_contract",
            "policy_hooks",
            "tenant_isolation",
            "audit_export",
            "lineage_export",
            "failure_mode_tests",
            "cost_attribution",
            "rollback_evidence",
        ],
        "capabilities": [
            {
                "capability_id": item["capability_id"],
                "version": item["version"],
                "state": item["certification_state"],
                "certification_evidence_complete": item["certification_state"] == "certified",
                "runtime_invocation_allowed": False,
            }
            for item in registry["capabilities"]
        ],
        "certified_capability_count": 0,
        "runtime_integration_authorized": False,
        "production_decision_execution_authorized": False,
    }


def build_product_pack_contracts() -> dict[str, Any]:
    required_sections = [
        "product_identity",
        "owned_decisions",
        "consumed_capabilities",
        "provided_capabilities",
        "shared_context_contracts",
        "approval_authorities",
        "policy_requirements",
        "evidence_outputs",
        "replay_guarantees",
        "cost_and_entitlement_model",
        "runtime_authority",
    ]
    products = [
        {
            "product_id": "support-decision-review",
            "contract_version": "0.1.0-pre",
            "declares_all_required_sections": True,
            "cross_product_database_access_allowed": False,
            "runtime_authority": "none",
        },
        {
            "product_id": "future-ml-trading-decisions",
            "contract_version": "0.1.0-pre",
            "declares_all_required_sections": True,
            "cross_product_database_access_allowed": False,
            "runtime_authority": "none",
        },
    ]
    return {
        "schema_version": "dip-product-pack-contracts/v1",
        "required_sections": required_sections,
        "products": products,
        "runtime_integration_authorized": False,
        "production_decision_execution_authorized": False,
    }


def build_product_pack_registry() -> dict[str, Any]:
    return {
        "schema_version": "dip-product-pack-registry/v1",
        "registry_id": "iteration-d-product-pack-registry",
        "product_packs": [
            {
                "product_id": "support-decision-review",
                "product_pack_id": "support-decision-review-pack",
                "product_pack_version": "0.1.0-pre",
                "owned_decisions": ["support-review-readiness"],
                "provided_capabilities": ["ticket-routing-policy-fixture"],
                "consumed_capabilities": ["dip-policy-preflight", "dip-simulation-dry-run", "dip-case-evidence-bundle"],
                "runtime_authority_level": "none",
                "shared_certified_services_used": [],
            },
            {
                "product_id": "future-ml-trading-decisions",
                "product_pack_id": "future-ml-trading-decision-pack",
                "product_pack_version": "0.1.0-pre",
                "owned_decisions": ["strategy-script-readiness", "broker-action-admission"],
                "provided_capabilities": ["future-ml-trading-pack-adapter"],
                "consumed_capabilities": ["dip-policy-preflight", "dip-case-evidence-bundle"],
                "runtime_authority_level": "none",
                "shared_certified_services_used": [],
            },
        ],
        "runtime_integration_authorized": False,
        "production_decision_execution_authorized": False,
    }


def build_compatibility_report(registry: dict[str, Any], product_packs: dict[str, Any]) -> dict[str, Any]:
    capability_ids = {item["capability_id"] for item in registry["capabilities"]}
    failures = []
    checks = []
    for pack in product_packs["product_packs"]:
        missing = [capability for capability in pack["consumed_capabilities"] if capability not in capability_ids]
        checks.append(
            {
                "product_pack_id": pack["product_pack_id"],
                "missing_capabilities": missing,
                "compatible": not missing and pack["runtime_authority_level"] == "none",
            }
        )
        if missing:
            failures.append(f"{pack['product_pack_id']} missing capabilities: {missing}")
        if pack["runtime_authority_level"] != "none":
            failures.append(f"{pack['product_pack_id']} requested runtime authority")
    return {
        "schema_version": "dip-capability-compatibility-report/v1",
        "checks": checks,
        "compatible": not failures,
        "failures": failures,
        "runtime_authority": False,
        "write_access": False,
        "marketplace_execution_authority": False,
    }


def build_iteration_d_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    registry = payload["capability_registry"]
    certifications = payload["certification_states"]
    product_contracts = payload["product_pack_contracts"]
    compatibility = payload["compatibility_report"]
    if registry["marketplace_execution_authority"] is not False:
        failures.append("marketplace execution authority was granted")
    if certifications["runtime_integration_authorized"] is not False:
        failures.append("runtime integration authorized")
    if product_contracts["production_decision_execution_authorized"] is not False:
        failures.append("production decision execution authorized")
    if compatibility["compatible"] is not True:
        failures.extend(compatibility["failures"])
    return {
        "schema_version": "dip-iteration-d-acceptance/v1",
        "iteration": "D-capability-and-pack-registry",
        "passed": not failures,
        "failures": failures,
        "capability_registry_ready": registry["capability_count"] >= 1,
        "version_graph_ready": len(payload["capability_version_graph"]["nodes"]) >= 1,
        "certification_states_ready": certifications["certified_capability_count"] == 0,
        "product_pack_contracts_ready": all(item["declares_all_required_sections"] for item in product_contracts["products"]),
        "compatibility_checks_ready": compatibility["compatible"],
        "runtime_authority": False,
        "write_access": False,
        "marketplace_execution_authority": False,
        "production_decision_authority": False,
        "blocked_claims": [
            "marketplace_execution_authority_blocked",
            "runtime_invocation_blocked",
            "certified_capability_count_zero",
            "production_decision_execution_blocked",
        ],
    }


def write_capability_pack_registry(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "capability-pack-registry"
    storage = LocalJsonStorageAdapter(out)
    write_governance_identity(root)
    capability_registry = build_capability_registry()
    product_pack_registry = build_product_pack_registry()
    payload = {
        "capability_registry": capability_registry,
        "capability_version_graph": build_capability_version_graph(capability_registry),
        "certification_states": build_certification_states(capability_registry),
        "product_pack_contracts": build_product_pack_contracts(),
        "product_pack_registry": product_pack_registry,
        "compatibility_report": build_compatibility_report(capability_registry, product_pack_registry),
    }
    acceptance = build_iteration_d_acceptance(payload)
    storage.write_json("capability-registry.json", payload["capability_registry"])
    storage.write_json("capability-version-graph.json", payload["capability_version_graph"])
    storage.write_json("capability-certification-states.json", payload["certification_states"])
    storage.write_json("product-pack-contracts.json", payload["product_pack_contracts"])
    storage.write_json("product-pack-registry.json", payload["product_pack_registry"])
    storage.write_json("capability-compatibility-report.json", payload["compatibility_report"])
    storage.write_json("iteration-d-acceptance.json", acceptance)
    return acceptance


def validate_capability_pack_registry(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "capability-pack-registry"
    required = [
        "capability-registry.json",
        "capability-version-graph.json",
        "capability-certification-states.json",
        "product-pack-contracts.json",
        "product-pack-registry.json",
        "capability-compatibility-report.json",
        "iteration-d-acceptance.json",
    ]
    failures = [f"missing capability-pack-registry artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = json.loads((out / "iteration-d-acceptance.json").read_text(encoding="utf-8"))
        registry = json.loads((out / "capability-registry.json").read_text(encoding="utf-8"))
        compatibility = json.loads((out / "capability-compatibility-report.json").read_text(encoding="utf-8"))
        if acceptance.get("passed") is not True:
            failures.append("iteration D acceptance did not pass")
        if registry.get("marketplace_execution_authority") or registry.get("runtime_authority"):
            failures.append("capability registry granted marketplace/runtime authority")
        if compatibility.get("compatible") is not True:
            failures.append("capability compatibility report failed")
    return {"passed": not failures, "failures": failures}
