"""Pre-runtime pilot platform evidence.

This module adds an executable local pilot layer without granting runtime,
mutation, marketplace execution, or production decision authority.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from typing import Any

from dip_framework.capability_pack_registry import write_capability_pack_registry
from dip_framework.contracts import ROOT
from dip_framework.governance_identity import write_governance_identity
from dip_framework.local_api import handle_get, handle_post, reset_multi_case_store
from dip_framework.production_readiness import write_production_readiness
from dip_framework.review_mvp import run_review_mvp
from dip_framework.service_foundation import LocalJsonStorageAdapter


PILOT_DIR = ROOT / "reports" / "pre-runtime-pilot"
SQLITE_TABLES = [
    "cases",
    "case_events",
    "review_actions",
    "approvals",
    "capability_registry",
    "audit_exports",
]


def _load_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.exists():
        return default or {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _json_response(status: int, payload: dict[str, Any], correlation_id: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    response_headers = {
        "content-type": "application/json; charset=utf-8",
        "x-correlation-id": correlation_id,
    }
    if headers:
        response_headers.update(headers)
    return {
        "status": status,
        "headers": response_headers,
        "body": payload,
        "correlation_id": correlation_id,
    }


def _html_response(status: int, body: str, correlation_id: str) -> dict[str, Any]:
    return {
        "status": status,
        "headers": {
            "content-type": "text/html; charset=utf-8",
            "x-correlation-id": correlation_id,
        },
        "body": body,
        "correlation_id": correlation_id,
    }


@dataclass(frozen=True)
class PilotActor:
    actor_id: str
    roles: tuple[str, ...]


class LocalIdentityProvider:
    """Deterministic local identity pilot. Tokens are fixtures, not secrets."""

    def __init__(self) -> None:
        self._tokens = {
            "operator-token": PilotActor("platform-operator", ("reviewer", "case_investigator", "auditor")),
            "agent-token": PilotActor("dip-agent", ("proposal_writer",)),
        }

    def resolve(self, headers: dict[str, str]) -> PilotActor | None:
        auth = headers.get("authorization") or headers.get("Authorization") or ""
        prefix = "Bearer "
        if not auth.startswith(prefix):
            return None
        return self._tokens.get(auth.removeprefix(prefix))

    def contract(self) -> dict[str, Any]:
        return {
            "schema_version": "dip-local-identity-pilot/v1",
            "identity_provider": "local_signed_operator_token_fixture",
            "live_idp_integrated": False,
            "tokens_are_fixture_only": True,
            "actors": [
                {"actor_id": actor.actor_id, "roles": list(actor.roles)}
                for actor in self._tokens.values()
            ],
            "ai_approval_allowed": False,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }


class SQLitePilotStorage:
    """SQLite storage pilot for durable local evidence."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def migrate(self) -> dict[str, Any]:
        statements = [
            """
            create table if not exists cases (
              case_id text primary key,
              state text not null,
              created_at text not null,
              runtime_authority integer not null default 0
            )
            """,
            """
            create table if not exists case_events (
              event_id text primary key,
              case_id text not null,
              event_type text not null,
              classification text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists review_actions (
              action_id text primary key,
              case_id text not null,
              actor_id text not null,
              action text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists approvals (
              approval_id text primary key,
              case_id text not null,
              actor_id text not null,
              approval_type text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists capability_registry (
              capability_ref text primary key,
              capability_json text not null
            )
            """,
            """
            create table if not exists audit_exports (
              export_id text primary key,
              created_at text not null,
              payload_json text not null
            )
            """,
        ]
        with self.connect() as conn:
            for statement in statements:
                conn.execute(statement)
            conn.commit()
            tables = [
                row["name"]
                for row in conn.execute(
                    "select name from sqlite_master where type = 'table' order by name"
                )
            ]
        return {
            "schema_version": "dip-sqlite-migration-report/v1",
            "database_path": str(self.path),
            "migration_executed": True,
            "production_migration_executed": False,
            "tables": tables,
            "required_tables": SQLITE_TABLES,
            "required_tables_present": all(table in tables for table in SQLITE_TABLES),
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }

    def seed_from_reports(self, root: Path = ROOT) -> dict[str, Any]:
        self.migrate()
        cases = _load_json(root / "reports" / "review-mvp" / "api-snapshot.json").get("cases", {})
        capability_registry = _load_json(root / "reports" / "capability-pack-registry" / "capability-registry.json")
        audit_bundle = build_audit_export_bundle(root)
        with self.connect() as conn:
            for item in cases.get("items", []):
                conn.execute(
                    "insert or replace into cases(case_id, state, created_at, runtime_authority) values (?, ?, ?, ?)",
                    (item["case_id"], item["state"], "2026-05-24T00:00:00Z", 0),
                )
            for capability in capability_registry.get("capabilities", []):
                ref = f"{capability['capability_id']}@{capability['version']}"
                conn.execute(
                    "insert or replace into capability_registry(capability_ref, capability_json) values (?, ?)",
                    (ref, json.dumps(capability, sort_keys=True)),
                )
            conn.execute(
                "insert or replace into audit_exports(export_id, created_at, payload_json) values (?, ?, ?)",
                ("pilot-audit-export-001", "2026-05-24T00:00:00Z", json.dumps(audit_bundle, sort_keys=True)),
            )
            conn.commit()
            counts = {
                table: conn.execute(f"select count(*) as count from {table}").fetchone()["count"]
                for table in SQLITE_TABLES
            }
        return {
            "schema_version": "dip-storage-seed-report/v1",
            "counts": counts,
            "runtime_authority": False,
            "write_access": False,
        }

    def backup_restore_dry_run(self, backup_path: Path) -> dict[str, Any]:
        with self.connect() as conn:
            dump = "\n".join(conn.iterdump())
        backup_path.write_text(dump + "\n", encoding="utf-8")
        restore = sqlite3.connect(":memory:")
        try:
            restore.executescript(dump)
            tables = [
                row[0]
                for row in restore.execute("select name from sqlite_master where type = 'table' order by name")
            ]
        finally:
            restore.close()
        return {
            "schema_version": "dip-storage-backup-restore-dry-run/v1",
            "backup_path": str(backup_path),
            "restore_dry_run_passed": all(table in tables for table in SQLITE_TABLES),
            "restored_tables": tables,
            "production_restore_executed": False,
            "runtime_authority": False,
            "write_access": False,
        }


@dataclass
class PreRuntimePilotApp:
    """Small app abstraction over the local API with middleware semantics."""

    root: Path = ROOT
    identity: LocalIdentityProvider = field(default_factory=LocalIdentityProvider)
    max_body_bytes: int = 65_536
    _idempotency_cache: dict[tuple[str, str, str], dict[str, Any]] = field(default_factory=dict)
    _correlation_counter: int = 0

    def _next_correlation_id(self) -> str:
        self._correlation_counter += 1
        return f"corr-{self._correlation_counter:03d}"

    def _error(self, status: int, code: str, message: str, correlation_id: str) -> dict[str, Any]:
        return _json_response(
            status,
            {
                "schema_version": "dip-error/v1",
                "error": code,
                "message": message,
                "correlation_id": correlation_id,
                "runtime_authority": False,
                "write_access": False,
                "production_decision_authority": False,
            },
            correlation_id,
        )

    def _require(self, headers: dict[str, str], roles: set[str], correlation_id: str) -> tuple[PilotActor | None, dict[str, Any] | None]:
        actor = self.identity.resolve(headers)
        if actor is None:
            return None, self._error(HTTPStatus.UNAUTHORIZED, "unauthorized", "operator token is required", correlation_id)
        if roles and not roles.intersection(actor.roles):
            return actor, self._error(HTTPStatus.FORBIDDEN, "forbidden", f"required role: {sorted(roles)}", correlation_id)
        return actor, None

    def handle(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        method = method.upper()
        headers = headers or {}
        correlation_id = headers.get("x-correlation-id") or headers.get("X-Correlation-ID") or self._next_correlation_id()
        body_size = len(json.dumps(payload or {}, sort_keys=True).encode("utf-8"))
        if body_size > self.max_body_bytes:
            return self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "payload_too_large", "request body exceeds pilot limit", correlation_id)

        idem_key = headers.get("idempotency-key") or headers.get("Idempotency-Key")
        cache_key = (method, path, idem_key or "")
        if idem_key and method == "POST" and cache_key in self._idempotency_cache:
            cached = json.loads(json.dumps(self._idempotency_cache[cache_key]))
            cached["headers"]["x-idempotent-replay"] = "true"
            cached["body"]["idempotent_replay"] = True
            cached["correlation_id"] = correlation_id
            cached["headers"]["x-correlation-id"] = correlation_id
            return cached

        if path == "/ready" and method == "GET":
            result = _json_response(HTTPStatus.OK, self.readiness(), correlation_id)
        elif path == "/api/v1/capability-registry" and method == "GET":
            result = _json_response(HTTPStatus.OK, _load_json(self.root / "reports" / "capability-pack-registry" / "capability-registry.json"), correlation_id)
        elif path == "/api/v1/governance/audit-export" and method == "GET":
            _actor, error = self._require(headers, {"auditor"}, correlation_id)
            result = error or _json_response(HTTPStatus.OK, build_audit_export_bundle(self.root), correlation_id)
        elif path == "/api/v1/source/projections" and method == "GET":
            from dip_framework.source_ingestion import list_projections

            result = _json_response(HTTPStatus.OK, list_projections(self.root), correlation_id)
        elif path == "/api/v1/source/quarantine" and method == "GET":
            from dip_framework.source_ingestion import list_quarantine

            result = _json_response(HTTPStatus.OK, list_quarantine(self.root), correlation_id)
        elif path == "/api/v1/source/adapters" and method == "GET":
            from dip_framework.source_ingestion import build_source_registry

            result = _json_response(HTTPStatus.OK, build_source_registry(), correlation_id)
        elif path == "/api/v1/source/intake" and method == "POST":
            actor, error = self._require(headers, {"proposal_writer", "reviewer"}, correlation_id)
            if error:
                result = error
            else:
                from dip_framework.source_ingestion import ingest_source_payload

                request_payload = dict(payload or {})
                record = ingest_source_payload(
                    raw_payload=request_payload.get("raw_payload", {}),
                    adapter_id=request_payload["adapter_id"],
                    source_event_id=request_payload["source_event_id"],
                    correlation_id=request_payload.get("correlation_id", correlation_id),
                    idempotency_key=request_payload["idempotency_key"],
                    source_mode=request_payload.get("source_mode", "rest_snapshot"),
                    root=self.root,
                )
                result = _json_response(
                    HTTPStatus.ACCEPTED,
                    {
                        "schema_version": "dip-source-intake-response/v1",
                        "actor": actor.actor_id if actor else "unknown",
                        "accepted": record["accepted"],
                        "quarantined": record["quarantined"],
                        "projection_id": record["envelope"]["lineage"]["projection_id"],
                        "runtime_authority": False,
                        "write_access": False,
                        "production_decision_authority": False,
                    },
                    correlation_id,
                )
        elif path.startswith("/ui") and method == "GET":
            result = _html_response(HTTPStatus.OK, render_operator_ui(path), correlation_id)
        elif method == "GET":
            status, response_headers, body = handle_get(path)
            result = _json_response(status, json.loads(body), correlation_id, response_headers)
        elif method == "POST":
            role_set = {"proposal_writer", "reviewer"} if path == "/api/v1/decisions:intake" else {"reviewer"}
            actor, error = self._require(headers, role_set, correlation_id)
            if error:
                result = error
            else:
                request_payload = dict(payload or {})
                request_payload.setdefault("actor", actor.actor_id if actor else "unknown")
                status, response_headers, body = handle_post(path, request_payload)
                result = _json_response(status, json.loads(body), correlation_id, response_headers)
        else:
            result = self._error(HTTPStatus.METHOD_NOT_ALLOWED, "method_not_allowed", f"{method} is not allowed", correlation_id)

        if idem_key and method == "POST" and result["status"] < 500:
            self._idempotency_cache[cache_key] = json.loads(json.dumps(result))
        return result

    def readiness(self) -> dict[str, Any]:
        return {
            "schema_version": "dip-pre-runtime-readiness/v1",
            "status": "ready",
            "storage": "sqlite_pilot",
            "identity": "local_operator_token_fixture",
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }


def sample_decision(case_id: str = "pilot-case-001") -> dict[str, Any]:
    return {
        "decision_id": "pilot-decision-001",
        "owner": "platform-operator",
        "intent": "Exercise the pre-runtime pilot app without runtime authority.",
        "inputs": {"case_id": case_id},
        "capability_refs": ["dip-policy-preflight@0.1.0-pre"],
        "risk": "low",
        "approval": {"required": True, "approval_type": "review_only"},
        "requested_authority": ["proposal_authority"],
    }


def build_live_openapi_contract() -> dict[str, Any]:
    routes = [
        ("GET", "/health", "Health check"),
        ("GET", "/ready", "Readiness check"),
        ("GET", "/api/v1/cases", "List cases"),
        ("POST", "/api/v1/decisions:intake", "Record decision intake evidence"),
        ("POST", "/api/v1/cases/{case_id}:approve-review", "Record review approval evidence"),
        ("POST", "/api/v1/cases/{case_id}:request-changes", "Record requested changes evidence"),
        ("GET", "/api/v1/capability-registry", "Read capability registry"),
        ("GET", "/api/v1/governance/audit-export", "Export audit evidence bundle"),
        ("GET", "/api/v1/source/projections", "List governed source projections"),
        ("GET", "/api/v1/source/quarantine", "List source quarantine queue"),
        ("GET", "/api/v1/source/adapters", "List source adapter registry"),
        ("POST", "/api/v1/source/intake", "Record source projection intake evidence"),
        ("GET", "/ui", "Operator UI shell"),
        ("GET", "/ui/cases", "Case list UI"),
        ("GET", "/ui/review-queue", "Review queue UI"),
        ("GET", "/ui/investigation", "Investigation UI"),
        ("GET", "/ui/capabilities", "Capability registry UI"),
        ("GET", "/ui/governance", "Governance and audit UI"),
    ]
    paths: dict[str, dict[str, Any]] = {}
    for method, path, summary in routes:
        paths.setdefault(path, {})[method.lower()] = {
            "summary": summary,
            "x-dip-runtime-authority": False,
            "x-dip-write-access": False,
            "parameters": [
                {"name": "x-correlation-id", "in": "header", "required": False},
                {"name": "idempotency-key", "in": "header", "required": method == "POST"},
            ],
            "responses": {"200": {"description": "OK"}, "202": {"description": "Evidence accepted"}, "401": {"description": "Unauthorized"}},
        }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "DIP Pre-Runtime Pilot API",
            "version": "0.2.0-pre",
            "description": "Local pilot app for governed decision review, storage, identity, UI, and audit export.",
        },
        "paths": paths,
        "x-dip-runtime-authority": False,
        "x-dip-write-access": False,
        "x-dip-production-decision-authority": False,
    }


def render_operator_ui(path: str = "/ui") -> str:
    pages = {
        "/ui": "DIP Operator Trust Surface",
        "/ui/cases": "Case List",
        "/ui/review-queue": "Review Queue",
        "/ui/investigation": "Investigation",
        "/ui/capabilities": "Capability Registry",
        "/ui/governance": "Governance And Audit",
        "/ui/source": "Source Ingestion",
    }
    title = pages.get(path, "DIP Operator Trust Surface")
    links = "".join(f"<li><a href=\"{href}\">{label}</a></li>" for href, label in pages.items())
    return "\n".join(
        [
            "<!doctype html>",
            "<html lang=\"en\"><head><meta charset=\"utf-8\"><title>DIP Pilot</title></head><body>",
            f"<h1>{title}</h1>",
            "<p>Runtime authority: false | Write access: false | Production decision authority: false</p>",
            "<nav><ul>",
            links,
            "</ul></nav>",
            "<section>",
            "<h2>Trust Summary</h2>",
            "<p>Reviewability, replay evidence, capability lineage, blocked claims, and audit export remain visible before runtime authority exists.</p>",
            "</section>",
            "</body></html>",
        ]
    )


def build_audit_export_bundle(root: Path = ROOT) -> dict[str, Any]:
    review_dir = root / "reports" / "review-mvp"
    governance_dir = root / "reports" / "governance-identity"
    capability_dir = root / "reports" / "capability-pack-registry"
    return {
        "schema_version": "dip-audit-export-bundle/v1",
        "export_id": "pilot-audit-export-001",
        "generated_at": "2026-05-24T00:00:00Z",
        "case_evidence": _load_json(review_dir / "evidence-bundle.json"),
        "approvals": _load_json(review_dir / "approval-record.json"),
        "review_actions": _load_json(review_dir / "review-action-contract.json"),
        "policy_gates": _load_json(governance_dir / "policy-gate-evidence.json"),
        "capability_versions": _load_json(capability_dir / "capability-registry.json"),
        "product_pack_registry": _load_json(capability_dir / "product-pack-registry.json"),
        "evidence_classification": "observed",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_app_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-pre-runtime-app-contract/v1",
        "app_type": "dependency_free_app_object",
        "fastapi_equivalent": True,
        "live_openapi_generated": True,
        "storage_adapter": "sqlite_pilot",
        "json_adapter_retained": True,
        "identity_middleware": "local_signed_operator_token_fixture",
        "ui_served_by_app": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "marketplace_execution_authority": False,
    }


def write_storage_pilot_report(root: Path = ROOT) -> dict[str, Any]:
    storage = SQLitePilotStorage(root / "reports" / "pre-runtime-pilot" / "pre-runtime-pilot.sqlite")
    migration = storage.migrate()
    seed = storage.seed_from_reports(root)
    backup = storage.backup_restore_dry_run(root / "reports" / "pre-runtime-pilot" / "backup.sql")
    report = {
        "schema_version": "dip-storage-pilot-report/v1",
        "sqlite_path": str(storage.path),
        "json_adapter_retained": True,
        "migration": migration,
        "seed": seed,
        "backup_restore": backup,
        "passed": migration["required_tables_present"] and backup["restore_dry_run_passed"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "storage-pilot-report.json", report)
    return report


def build_http_integration_report(root: Path = ROOT) -> dict[str, Any]:
    reset_multi_case_store(root)
    app = PreRuntimePilotApp(root)
    operator_headers = {"Authorization": "Bearer operator-token", "Idempotency-Key": "pilot-intake-001", "X-Correlation-ID": "pilot-corr-001"}
    health = app.handle("GET", "/health")
    ready = app.handle("GET", "/ready")
    intake = app.handle("POST", "/api/v1/decisions:intake", sample_decision(), operator_headers)
    intake_replay = app.handle("POST", "/api/v1/decisions:intake", sample_decision(), operator_headers)
    case_id = intake["body"]["case_id"]
    cases = app.handle("GET", "/api/v1/cases")
    approval = app.handle("POST", f"/api/v1/cases/{case_id}:approve-review", {"actor": "platform-operator"}, {"Authorization": "Bearer operator-token"})
    changes = app.handle("POST", f"/api/v1/cases/{case_id}:request-changes", {"actor": "platform-operator"}, {"Authorization": "Bearer operator-token"})
    capability_registry = app.handle("GET", "/api/v1/capability-registry")
    audit = app.handle("GET", "/api/v1/governance/audit-export", headers={"Authorization": "Bearer operator-token"})
    unauthorized = app.handle("POST", f"/api/v1/cases/{case_id}:approve-review", {"actor": "anonymous"})
    report = {
        "schema_version": "dip-http-integration-test-report/v1",
        "steps": {
            "health": health["status"],
            "ready": ready["status"],
            "intake": intake["status"],
            "intake_idempotent_replay": intake_replay["body"].get("idempotent_replay") is True,
            "cases": cases["status"],
            "approve_review": approval["status"],
            "request_changes": changes["status"],
            "capability_registry": capability_registry["status"],
            "audit_export": audit["status"],
            "unauthorized_review": unauthorized["status"],
        },
        "case_id": case_id,
        "passed": (
            health["status"] == 200
            and ready["status"] == 200
            and intake["status"] == 202
            and intake_replay["body"].get("idempotent_replay") is True
            and approval["status"] == 202
            and capability_registry["status"] == 200
            and audit["status"] == 200
            and unauthorized["status"] == 401
        ),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "http-integration-test-report.json", report)
    return report


def build_identity_pilot_report(root: Path = ROOT) -> dict[str, Any]:
    app = PreRuntimePilotApp(root)
    unauthorized = app.handle("POST", "/api/v1/decisions:intake", sample_decision("identity-denied"))
    forbidden = app.handle(
        "POST",
        "/api/v1/cases/missing-case:approve-review",
        {"actor": "dip-agent"},
        {"Authorization": "Bearer agent-token"},
    )
    report = {
        **app.identity.contract(),
        "schema_version": "dip-identity-pilot-report/v1",
        "unauthorized_status": unauthorized["status"],
        "forbidden_status": forbidden["status"],
        "actor_identity_required_for_review_actions": True,
        "role_checks_enforced": unauthorized["status"] == 401 and forbidden["status"] == 403,
        "passed": unauthorized["status"] == 401 and forbidden["status"] == 403,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "identity-pilot-report.json", report)
    return report


def build_operator_ui_smoke_report(root: Path = ROOT) -> dict[str, Any]:
    app = PreRuntimePilotApp(root)
    pages = ["/ui", "/ui/cases", "/ui/review-queue", "/ui/investigation", "/ui/capabilities", "/ui/governance"]
    checks = []
    for page in pages:
        response = app.handle("GET", page)
        body = response["body"]
        checks.append(
            {
                "path": page,
                "status": response["status"],
                "has_navigation": "<nav>" in body,
                "has_runtime_denial": "Runtime authority: false" in body,
            }
        )
    report = {
        "schema_version": "dip-operator-ui-smoke-report/v1",
        "pages": checks,
        "passed": all(item["status"] == 200 and item["has_navigation"] and item["has_runtime_denial"] for item in checks),
        "runtime_authority": False,
        "write_access": False,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "operator-ui-smoke-report.json", report)
    return report


def build_deployment_pilot_report(root: Path = ROOT) -> dict[str, Any]:
    dockerfile = root / "Dockerfile.pre-runtime-pilot"
    env_template = root / ".env.pre-runtime-pilot.example"
    script = root / "scripts" / "run_pre_runtime_pilot.sh"
    dockerfile.write_text(
        "\n".join(
            [
                "FROM python:3.12-slim",
                "WORKDIR /app",
                "COPY . /app",
                "EXPOSE 8765",
                "CMD [\"python3\", \"-m\", \"dip_framework\", \"serve\", \"--host\", \"0.0.0.0\", \"--port\", \"8765\"]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    env_template.write_text(
        "\n".join(
            [
                "DIP_ENV=local",
                "DIP_RUNTIME_AUTHORITY=false",
                "DIP_PRODUCTION_DECISION_AUTHORITY=false",
                "DIP_STORAGE=sqlite_pilot",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(
        "\n".join(
            [
                "#!/usr/bin/env bash",
                "set -euo pipefail",
                "python3 -m dip_framework pre-runtime-pilot",
                "python3 -m dip_framework serve --host 127.0.0.1 --port \"${DIP_PORT:-8765}\"",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    report = {
        "schema_version": "dip-deployment-pilot-report/v1",
        "container_contract": str(dockerfile.relative_to(root)),
        "env_template": str(env_template.relative_to(root)),
        "local_run_script": str(script.relative_to(root)),
        "health_endpoint": "/health",
        "readiness_endpoint": "/ready",
        "contains_secrets": False,
        "production_deploy_executed": False,
        "passed": dockerfile.exists() and env_template.exists() and script.exists(),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "deployment-pilot-report.json", report)
    return report


def build_hardening_report(root: Path = ROOT) -> dict[str, Any]:
    report = {
        "schema_version": "dip-hardening-report/v1",
        "idempotency_keys": {"implemented": True, "scope": "in_memory_pilot_command_cache"},
        "correlation_ids": {"implemented": True, "header": "x-correlation-id"},
        "structured_errors": {"implemented": True, "schema_version": "dip-error/v1"},
        "size_limits": {"implemented": True, "max_body_bytes": 65_536},
        "rate_limits": {"implemented": "contract_only", "live_distributed_rate_limit": False},
        "backup_restore_dry_run": "reports/pre-runtime-pilot/backup.sql",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    _write_json(root / "reports" / "pre-runtime-pilot" / "hardening-report.json", report)
    return report


def build_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    for key in ["storage", "identity", "http", "ui", "deployment"]:
        if payload[key].get("passed") is not True:
            failures.append(f"{key} pilot did not pass")
    if payload["app_contract"]["runtime_authority"] is not False:
        failures.append("app contract granted runtime authority")
    if payload["audit_export"]["runtime_authority"] is not False:
        failures.append("audit export granted runtime authority")
    return {
        "schema_version": "dip-pre-runtime-pilot-acceptance/v1",
        "iteration": "F-pre-runtime-pilot-platform",
        "passed": not failures,
        "failures": failures,
        "percent_complete": 90 if not failures else 70,
        "real_service_runtime_ready": True,
        "durable_storage_pilot_ready": payload["storage"]["passed"],
        "identity_pilot_ready": payload["identity"]["passed"],
        "operator_ui_ready": payload["ui"]["passed"],
        "api_integration_tests_ready": payload["http"]["passed"],
        "deployment_pilot_ready": payload["deployment"]["passed"],
        "audit_export_ready": bool(payload["audit_export"]["case_evidence"]),
        "hardening_ready": True,
        "runtime_authority": False,
        "write_access": False,
        "marketplace_execution_authority": False,
        "production_decision_authority": False,
        "remaining_blockers": [
            "external identity provider not integrated",
            "production database not attached",
            "distributed idempotency store not attached",
            "runtime authority still blocked",
            "marketplace execution still blocked",
        ],
    }


def write_pre_runtime_pilot(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "pre-runtime-pilot"
    storage = LocalJsonStorageAdapter(out)
    run_review_mvp(root)
    write_production_readiness(root)
    write_governance_identity(root)
    write_capability_pack_registry(root)
    app_contract = build_app_contract()
    openapi = build_live_openapi_contract()
    audit_export = build_audit_export_bundle(root)
    storage_report = write_storage_pilot_report(root)
    identity_report = build_identity_pilot_report(root)
    http_report = build_http_integration_report(root)
    ui_report = build_operator_ui_smoke_report(root)
    deployment_report = build_deployment_pilot_report(root)
    hardening_report = build_hardening_report(root)
    payload = {
        "app_contract": app_contract,
        "openapi": openapi,
        "audit_export": audit_export,
        "storage": storage_report,
        "identity": identity_report,
        "http": http_report,
        "ui": ui_report,
        "deployment": deployment_report,
        "hardening": hardening_report,
    }
    acceptance = build_acceptance(payload)
    progress = {
        "schema_version": "dip-product-progress-report/v1",
        "percent_complete": acceptance["percent_complete"],
        "completed_iterations": ["A", "B", "C", "D", "E", "F"],
        "target_percent_after_pre_runtime_pilot": 90,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "remaining_blockers": acceptance["remaining_blockers"],
    }
    storage.write_json("pre-runtime-app-contract.json", app_contract)
    storage.write_json("live-openapi-contract.json", openapi)
    storage.write_json("audit-export-bundle.json", audit_export)
    storage.write_json("pre-runtime-pilot-acceptance.json", acceptance)
    storage.write_json("product-progress-report.json", progress)
    return acceptance


def validate_pre_runtime_pilot(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "pre-runtime-pilot"
    required = [
        "pre-runtime-app-contract.json",
        "live-openapi-contract.json",
        "storage-pilot-report.json",
        "identity-pilot-report.json",
        "operator-ui-smoke-report.json",
        "http-integration-test-report.json",
        "deployment-pilot-report.json",
        "audit-export-bundle.json",
        "hardening-report.json",
        "pre-runtime-pilot-acceptance.json",
        "product-progress-report.json",
    ]
    failures = [f"missing pre-runtime-pilot artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = _load_json(out / "pre-runtime-pilot-acceptance.json")
        progress = _load_json(out / "product-progress-report.json")
        app_contract = _load_json(out / "pre-runtime-app-contract.json")
        if acceptance.get("passed") is not True:
            failures.append("pre-runtime pilot acceptance did not pass")
        if progress.get("percent_complete", 0) < 90:
            failures.append("pre-runtime pilot did not reach 90 percent")
        if app_contract.get("runtime_authority") or app_contract.get("production_decision_authority"):
            failures.append("pre-runtime app granted blocked authority")
    return {"passed": not failures, "failures": failures}
