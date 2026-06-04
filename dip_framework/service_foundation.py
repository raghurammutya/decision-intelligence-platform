"""Service-foundation evidence for the standalone pre-runtime DIP API."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from dip_framework.contracts import ROOT
from dip_framework.local_api import build_api_contract, write_local_api_evidence


SERVICE_FOUNDATION_DIR = ROOT / "reports" / "service-foundation"


class StorageAdapter(Protocol):
    """Minimal storage interface for DIP service evidence."""

    def write_json(self, name: str, payload: dict[str, Any]) -> Path:
        ...

    def read_json(self, name: str) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class LocalJsonStorageAdapter:
    """Dependency-free local adapter used before a database backend exists."""

    root: Path

    def __post_init__(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def write_json(self, name: str, payload: dict[str, Any]) -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def read_json(self, name: str) -> dict[str, Any]:
        return json.loads((self.root / name).read_text(encoding="utf-8"))


def build_route_registry() -> dict[str, Any]:
    contract = build_api_contract()
    return {
        "schema_version": "dip-route-registry/v1",
        "routes": [
            {
                "method": endpoint["method"],
                "path": endpoint["path"],
                "read_only": bool(endpoint.get("read_only", False)),
                "intake_only": bool(endpoint.get("intake_only", False)),
                "review_action_only": bool(endpoint.get("review_action_only", False)),
                "runtime_authority": False,
                "write_access": False,
            }
            for endpoint in contract["endpoints"]
        ],
        "route_count": len(contract["endpoints"]),
        "forbidden_methods": contract["forbidden_methods"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_openapi_contract() -> dict[str, Any]:
    registry = build_route_registry()
    paths: dict[str, dict[str, Any]] = {}
    for route in registry["routes"]:
        method = route["method"].lower()
        paths.setdefault(route["path"], {})[method] = {
            "summary": f"{route['method']} {route['path']}",
            "x-dip-read-only": route["read_only"],
            "x-dip-intake-only": route["intake_only"],
            "x-dip-review-action-only": route["review_action_only"],
            "x-dip-runtime-authority": False,
            "responses": {
                "200": {"description": "OK"},
                "202": {"description": "Accepted as pre-runtime evidence"},
                "400": {"description": "Validation failed"},
            },
        }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Decision Intelligence Platform Local API",
            "version": "0.1.0-pre",
            "description": "Pre-runtime governed decision review API contract.",
        },
        "paths": paths,
        "x-dip-runtime-authority": False,
        "x-dip-write-access": False,
        "x-dip-production-decision-authority": False,
    }


def build_storage_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-storage-contract/v1",
        "adapter": "local_json",
        "durable_database_attached": False,
        "append_only_case_events": True,
        "external_write_access": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "future_adapters": ["postgres", "object_store"],
        "blocked_claims": [
            "production_durable_database_not_attached",
            "database_migrations_not_defined",
            "external_write_adapters_blocked",
        ],
    }


def build_service_readiness(api_acceptance: dict[str, Any]) -> dict[str, Any]:
    route_registry = build_route_registry()
    storage = build_storage_contract()
    failures = []
    if not api_acceptance.get("passed"):
        failures.append("local API acceptance failed")
    if route_registry.get("runtime_authority") is not False:
        failures.append("route registry granted runtime authority")
    if storage.get("external_write_access") is not False:
        failures.append("storage contract granted external write access")
    return {
        "schema_version": "dip-service-readiness/v1",
        "iteration": "A-service-foundation",
        "passed": not failures,
        "failures": failures,
        "service_surface": "dependency_free_local_api",
        "fastapi_adapter_status": "not_attached_dependency_free_skeleton",
        "local_json_storage_ready": True,
        "openapi_contract_ready": True,
        "route_registry_ready": True,
        "validation_script_integrated": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "blocked_claims": storage["blocked_claims"],
    }


def write_service_foundation(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "service-foundation"
    out.mkdir(parents=True, exist_ok=True)
    storage = LocalJsonStorageAdapter(out)
    api_acceptance = write_local_api_evidence(root)
    route_registry = build_route_registry()
    openapi = build_openapi_contract()
    storage_contract = build_storage_contract()
    readiness = build_service_readiness(api_acceptance)
    storage.write_json("route-registry.json", route_registry)
    storage.write_json("openapi-contract.json", openapi)
    storage.write_json("storage-contract.json", storage_contract)
    storage.write_json("api-service-readiness.json", readiness)
    storage.write_json(
        "iteration-a-acceptance.json",
        {
            "schema_version": "dip-iteration-a-acceptance/v1",
            "passed": readiness["passed"],
            "route_registry_ready": readiness["route_registry_ready"],
            "openapi_contract_ready": readiness["openapi_contract_ready"],
            "storage_contract_ready": True,
            "local_api_acceptance_passed": api_acceptance["passed"],
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
            "blocked_claims": readiness["blocked_claims"],
        },
    )
    return readiness


def validate_service_foundation(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "service-foundation"
    required = [
        "route-registry.json",
        "openapi-contract.json",
        "storage-contract.json",
        "api-service-readiness.json",
        "iteration-a-acceptance.json",
    ]
    failures = [f"missing service-foundation artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        readiness = json.loads((out / "api-service-readiness.json").read_text(encoding="utf-8"))
        acceptance = json.loads((out / "iteration-a-acceptance.json").read_text(encoding="utf-8"))
        if readiness.get("passed") is not True:
            failures.append("service readiness did not pass")
        if acceptance.get("passed") is not True:
            failures.append("iteration A acceptance did not pass")
        if readiness.get("runtime_authority") or readiness.get("write_access"):
            failures.append("service foundation granted blocked authority")
    return {"passed": not failures, "failures": failures}
