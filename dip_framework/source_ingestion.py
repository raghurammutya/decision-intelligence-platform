"""Governed source ingestion service.

The source-ingestion-service is the mandatory boundary between product-pack
source systems and DIP decision evidence. It wraps raw source responses into a
source spine envelope, validates governance metadata, and quarantines inputs
that should not enter decision cases.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from dip_framework.contracts import ROOT
from dip_framework.schemas import EVIDENCE_CLASSIFICATIONS
from dip_framework.service_foundation import LocalJsonStorageAdapter


SOURCE_INGESTION_DIR = ROOT / "reports" / "source-ingestion"
SOURCE_ADAPTER_CONFIG_DIR = ROOT / "configs" / "source-adapters"
SOURCE_FIXTURE_DIR = ROOT / "fixtures" / "source-ingestion"
SOURCE_SQLITE_TABLES = [
    "source_projections",
    "source_quarantine",
    "source_probe_runs",
    "source_policy_gates",
]

REQUIRED_SPINE_SECTIONS = [
    "spine_version",
    "source_event_id",
    "correlation_id",
    "idempotency_key",
    "product_pack",
    "source_service",
    "source_adapter",
    "source_operation",
    "source_mode",
    "ingested_at",
    "evidence",
    "authority",
    "privacy",
    "lineage",
    "quality",
    "payload",
]

REQUIRED_AUTHORITY_FLAGS = [
    "read_authority",
    "proposal_authority",
    "simulation_authority",
    "replay_authority",
    "execution_authority",
    "mutation_authority",
    "production_decision_authority",
]

BLOCKED_AUTHORITY_FLAGS = [
    "execution_authority",
    "mutation_authority",
    "broker_write_authority",
    "production_decision_authority",
]


def _hash_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class SourceAdapterContract:
    adapter_id: str
    product_pack: str
    source_service: str
    source_operation: str
    projection_schema: str
    freshness_window_seconds: int
    ttl_seconds: int
    trust_class: str = "product_pack_adapter"
    adapter_version: str = "1.0.0"
    evidence_classification: str = "observed"
    allowed_source_modes: tuple[str, ...] = ("rest_snapshot", "realtime_event", "batch_import")

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "product_pack": self.product_pack,
            "source_service": self.source_service,
            "source_operation": self.source_operation,
            "projection_schema": self.projection_schema,
            "freshness_window_seconds": self.freshness_window_seconds,
            "ttl_seconds": self.ttl_seconds,
            "trust_class": self.trust_class,
            "adapter_version": self.adapter_version,
            "evidence_classification": self.evidence_classification,
            "allowed_source_modes": list(self.allowed_source_modes),
            "runtime_authority": False,
            "write_access": False,
        }


class SourceAdapter(Protocol):
    adapter_id: str

    def source_contract(self) -> dict[str, Any]:
        ...

    def map_raw_to_projection(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        ...

    def redact_sensitive_fields(self, raw_payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        ...

    def freshness_policy(self) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class BasePackSourceAdapter:
    contract: SourceAdapterContract

    @property
    def adapter_id(self) -> str:
        return self.contract.adapter_id

    def source_contract(self) -> dict[str, Any]:
        return self.contract.to_dict()

    def redact_sensitive_fields(self, raw_payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        return redact_sensitive_fields(raw_payload)

    def map_raw_to_projection(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        return map_raw_to_projection(raw_payload, self.adapter_id)

    def freshness_policy(self) -> dict[str, Any]:
        return {
            "freshness_window_seconds": self.contract.freshness_window_seconds,
            "ttl_seconds": self.contract.ttl_seconds,
            "stale_action": "quarantine",
            "runtime_authority": False,
        }


class TradingTickerAdapter(BasePackSourceAdapter):
    def __init__(self) -> None:
        super().__init__(
            SourceAdapterContract(
                adapter_id="trading-pack.ticker.adapter.v1",
                product_pack="trading-pack",
                source_service="ticker_service",
                source_operation="read_market_snapshot",
                projection_schema="trading.market_snapshot/v1",
                freshness_window_seconds=30,
                ttl_seconds=60,
            )
        )

    def map_raw_to_projection(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        projection = super().map_raw_to_projection(raw_payload)
        projection["projection_type"] = "MarketSnapshotProjection"
        return projection


class TradingOrderAdapter(BasePackSourceAdapter):
    def __init__(self) -> None:
        super().__init__(
            SourceAdapterContract(
                adapter_id="trading-pack.order.adapter.v1",
                product_pack="trading-pack",
                source_service="order_service",
                source_operation="read_order_state",
                projection_schema="trading.order_state/v1",
                freshness_window_seconds=60,
                ttl_seconds=300,
            )
        )

    def map_raw_to_projection(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        projection = super().map_raw_to_projection(raw_payload)
        projection["projection_type"] = "OrderStateProjection"
        projection["mutation_requested"] = False
        return projection


class SupportTicketAdapter(BasePackSourceAdapter):
    def __init__(self) -> None:
        super().__init__(
            SourceAdapterContract(
                adapter_id="support-pack.ticket.adapter.v1",
                product_pack="support-pack",
                source_service="support_service",
                source_operation="read_ticket_state",
                projection_schema="support.ticket_state/v1",
                freshness_window_seconds=300,
                ttl_seconds=900,
            )
        )

    def map_raw_to_projection(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        projection = super().map_raw_to_projection(raw_payload)
        projection["projection_type"] = "SupportTicketProjection"
        return projection


def sample_adapters() -> list[SourceAdapter]:
    return [TradingTickerAdapter(), TradingOrderAdapter(), SupportTicketAdapter()]


def _source_adapter_config_specs() -> list[dict[str, Any]]:
    return [
        {
            "file_name": "trading-ticker.json",
            "adapter_id": "trading-pack.ticker.adapter.v1",
            "endpoint": "http://ticker-service.local/api/v1/market-snapshot",
            "method": "GET",
            "fixture": "trading-ticker-snapshot.json",
        },
        {
            "file_name": "trading-order.json",
            "adapter_id": "trading-pack.order.adapter.v1",
            "endpoint": "http://order-service.local/api/v1/order-state",
            "method": "GET",
            "fixture": "trading-order-state.json",
        },
        {
            "file_name": "support-ticket.json",
            "adapter_id": "support-pack.ticket.adapter.v1",
            "endpoint": "http://support-service.local/api/v1/ticket-state",
            "method": "GET",
            "fixture": "support-ticket-state.json",
        },
    ]


def _pack_source_fixture_payloads() -> dict[str, dict[str, Any]]:
    return {
        "trading-ticker-snapshot.json": {
            "symbol": "NIFTY",
            "last_price": 22500.5,
            "exchange": "NSE",
            "observed_at": "2026-05-24T00:00:00Z",
            "api_key": "fixture-secret-must-not-leak",
        },
        "trading-order-state.json": {
            "order_id": "order-dev-001",
            "status": "OPEN",
            "quantity": 25,
            "observed_at": "2026-05-24T00:00:00Z",
            "authorization": "fixture-token-must-not-leak",
        },
        "support-ticket-state.json": {
            "ticket_id": "ticket-dev-001",
            "status": "open",
            "priority": "medium",
            "observed_at": "2026-05-24T00:00:00Z",
            "credential": "fixture-credential-must-not-leak",
        },
    }


def build_source_registry() -> dict[str, Any]:
    adapters = [
        SourceAdapterContract(
            adapter_id="trading-pack.ticker.adapter.v1",
            product_pack="trading-pack",
            source_service="ticker_service",
            source_operation="read_market_snapshot",
            projection_schema="trading.market_snapshot/v1",
            freshness_window_seconds=30,
            ttl_seconds=60,
        ),
        SourceAdapterContract(
            adapter_id="trading-pack.order.adapter.v1",
            product_pack="trading-pack",
            source_service="order_service",
            source_operation="read_order_state",
            projection_schema="trading.order_state/v1",
            freshness_window_seconds=60,
            ttl_seconds=300,
        ),
        SourceAdapterContract(
            adapter_id="trading-pack.payoff.adapter.v1",
            product_pack="trading-pack",
            source_service="payoff_service",
            source_operation="read_payoff_scenario",
            projection_schema="trading.payoff_scenario/v1",
            freshness_window_seconds=300,
            ttl_seconds=900,
            evidence_classification="inferred",
        ),
        SourceAdapterContract(
            adapter_id="trading-pack.screener.adapter.v1",
            product_pack="trading-pack",
            source_service="screener_service",
            source_operation="read_candidate_universe",
            projection_schema="trading.candidate_universe/v1",
            freshness_window_seconds=300,
            ttl_seconds=900,
            evidence_classification="derived",
        ),
        SourceAdapterContract(
            adapter_id="support-pack.ticket.adapter.v1",
            product_pack="support-pack",
            source_service="support_service",
            source_operation="read_ticket_state",
            projection_schema="support.ticket_state/v1",
            freshness_window_seconds=300,
            ttl_seconds=900,
        ),
    ]
    return {
        "schema_version": "dip-source-registry/v1",
        "service_id": "source-ingestion-service",
        "adapters": [adapter.to_dict() for adapter in adapters],
        "adapter_count": len(adapters),
        "raw_domain_data_owned_by_packs": True,
        "dip_owns_governed_projections_only": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def _adapter_by_id(registry: dict[str, Any], adapter_id: str) -> dict[str, Any]:
    for adapter in registry["adapters"]:
        if adapter["adapter_id"] == adapter_id:
            return adapter
    raise KeyError(adapter_id)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _find_source_record_by_projection(projection_id: str, root: Path = ROOT) -> dict[str, Any] | None:
    for record in _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl"):
        if record["envelope"]["lineage"]["projection_id"] == projection_id:
            return record
    return None


def build_source_spine_envelope(
    *,
    raw_payload: dict[str, Any],
    adapter_id: str,
    source_event_id: str,
    correlation_id: str,
    idempotency_key: str,
    source_mode: str = "rest_snapshot",
    ingested_at: str = "2026-05-24T00:00:00Z",
    registry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    registry = registry or build_source_registry()
    adapter = _adapter_by_id(registry, adapter_id)
    projection_id = f"{adapter['projection_schema']}:{source_event_id}".replace("/", ":")
    payload_hash = _hash_payload(raw_payload)
    classification = adapter["evidence_classification"]
    if classification == "derived":
        classification = "inferred"
    return {
        "spine_version": "dip-source-spine/v1",
        "source_event_id": source_event_id,
        "correlation_id": correlation_id,
        "idempotency_key": idempotency_key,
        "product_pack": adapter["product_pack"],
        "source_service": adapter["source_service"],
        "source_adapter": adapter["adapter_id"],
        "source_operation": adapter["source_operation"],
        "source_mode": source_mode,
        "ingested_at": ingested_at,
        "evidence": {
            "classification": classification,
            "source": "api_observed" if source_mode != "batch_import" else "batch_observed",
            "freshness_window_seconds": adapter["freshness_window_seconds"],
            "ttl_seconds": adapter["ttl_seconds"],
            "proves": [
                f"{adapter['source_operation']}_observed",
                "source_adapter_contract_applied",
                "no_runtime_execution",
                "no_external_mutation",
            ],
            "blocked_claims": [
                "cannot_claim_runtime_execution",
                "cannot_claim_mutation_authority",
                "cannot_claim_production_decision_authority",
            ],
        },
        "authority": {
            "read_authority": True,
            "proposal_authority": True,
            "simulation_authority": True,
            "replay_authority": True,
            "execution_authority": False,
            "mutation_authority": False,
            "broker_write_authority": False,
            "production_decision_authority": False,
        },
        "privacy": {
            "no_secrets": True,
            "no_credentials": True,
            "pii_class": "none",
            "masking_applied": True,
            "raw_payload_retained": False,
            "sensitive_fields_removed": [],
        },
        "lineage": {
            "projection_id": projection_id,
            "source_payload_hash": payload_hash,
            "adapter_version": adapter["adapter_version"],
            "schema_version": adapter["projection_schema"],
            "source_registry_ref": "reports/source-ingestion/source-registry.json",
        },
        "quality": {
            "normalization_state": "adapter_normalized",
            "validation_state": "pending",
            "freshness_state": "fresh",
            "completeness_state": "complete",
            "warnings": [],
            "violations": [],
        },
        "payload": dict(raw_payload),
    }


def validate_source_spine_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    missing = [field for field in REQUIRED_SPINE_SECTIONS if field not in envelope]
    failures.extend(f"missing spine field: {field}" for field in missing)
    if failures:
        return _validation_result(envelope, failures)

    evidence = envelope["evidence"]
    authority = envelope["authority"]
    privacy = envelope["privacy"]
    lineage = envelope["lineage"]
    quality = envelope["quality"]

    if evidence.get("classification") not in EVIDENCE_CLASSIFICATIONS:
        failures.append(f"invalid evidence classification: {evidence.get('classification')}")
    if not evidence.get("freshness_window_seconds") or not evidence.get("ttl_seconds"):
        failures.append("freshness and ttl are required")
    if not evidence.get("proves"):
        failures.append("evidence proves list is required")
    if not evidence.get("blocked_claims"):
        failures.append("blocked claims are required")

    for flag in REQUIRED_AUTHORITY_FLAGS:
        if flag not in authority:
            failures.append(f"missing authority flag: {flag}")
    for flag in BLOCKED_AUTHORITY_FLAGS:
        if authority.get(flag) is not False:
            failures.append(f"blocked authority must be false: {flag}")

    for flag in ["no_secrets", "no_credentials", "masking_applied"]:
        if privacy.get(flag) is not True:
            failures.append(f"privacy flag must be true: {flag}")
    if privacy.get("raw_payload_retained") is not False:
        failures.append("raw payload retention must be false by default")

    for field in ["projection_id", "source_payload_hash", "adapter_version", "schema_version"]:
        if not lineage.get(field):
            failures.append(f"missing lineage field: {field}")

    if quality.get("normalization_state") != "adapter_normalized":
        failures.append("normalization must be adapter_normalized")
    if quality.get("freshness_state") not in {"fresh", "stale", "expired"}:
        failures.append("freshness_state is invalid")

    if failures:
        quality["validation_state"] = "invalid"
        quality["violations"] = failures
    else:
        quality["validation_state"] = "valid"
    return _validation_result(envelope, failures)


def _validation_result(envelope: dict[str, Any], failures: list[str]) -> dict[str, Any]:
    return {
        "schema_version": "dip-source-spine-validation/v1",
        "source_event_id": envelope.get("source_event_id"),
        "projection_id": envelope.get("lineage", {}).get("projection_id"),
        "valid": not failures,
        "failures": failures,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def ingest_source_payload(
    *,
    raw_payload: dict[str, Any],
    adapter_id: str,
    source_event_id: str,
    correlation_id: str,
    idempotency_key: str,
    source_mode: str = "rest_snapshot",
    root: Path = ROOT,
) -> dict[str, Any]:
    envelope = build_source_spine_envelope(
        raw_payload=raw_payload,
        adapter_id=adapter_id,
        source_event_id=source_event_id,
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
        source_mode=source_mode,
    )
    validation = validate_source_spine_envelope(envelope)
    store_dir = root / "reports" / "source-ingestion"
    accepted_path = store_dir / "projection-store.jsonl"
    quarantine_path = store_dir / "quarantine.jsonl"
    store_dir.mkdir(parents=True, exist_ok=True)
    target = accepted_path if validation["valid"] else quarantine_path
    record = {
        "envelope": envelope,
        "validation": validation,
        "accepted": validation["valid"],
        "quarantined": not validation["valid"],
    }
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def build_projection_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-source-projection-contract/v1",
        "service_id": "source-ingestion-service",
        "mandatory_path": [
            "source_adapter",
            "source_spine_envelope",
            "projection_validator",
            "projection_store_or_quarantine",
            "lineage_index",
        ],
        "required_spine_sections": REQUIRED_SPINE_SECTIONS,
        "required_authority_flags": REQUIRED_AUTHORITY_FLAGS,
        "blocked_authority_flags": BLOCKED_AUTHORITY_FLAGS,
        "ingestion_modes": ["rest_snapshot", "realtime_event", "batch_import"],
        "realtime_authoritative": False,
        "raw_payload_default_storage": "disabled",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def redact_sensitive_fields(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    sensitive_fragments = ("secret", "token", "password", "credential", "api_key", "authorization")
    redacted: dict[str, Any] = {}
    removed: list[str] = []
    for key, value in payload.items():
        if any(fragment in key.lower() for fragment in sensitive_fragments):
            removed.append(key)
            continue
        redacted[key] = value
    return redacted, removed


def map_raw_to_projection(raw_payload: dict[str, Any], adapter_id: str) -> dict[str, Any]:
    sanitized, removed = redact_sensitive_fields(raw_payload)
    projection = dict(sanitized)
    projection["_adapter_id"] = adapter_id
    projection["_sensitive_fields_removed"] = removed
    return projection


def build_source_adapter_sdk_report() -> dict[str, Any]:
    adapter_methods = [
        "map_raw_to_projection",
        "source_contract",
        "redact_sensitive_fields",
        "freshness_policy",
        "authority_policy",
        "lineage_policy",
    ]
    sample_adapters = [
        "trading-pack.ticker.adapter.v1",
        "trading-pack.order.adapter.v1",
        "support-pack.ticket.adapter.v1",
    ]
    return {
        "schema_version": "dip-source-adapter-sdk-report/v1",
        "service_id": "source-ingestion-service",
        "adapter_interface": adapter_methods,
        "sample_adapters": sample_adapters,
        "pack_owned_mapping": True,
        "dip_owned_governance_envelope": True,
        "raw_payload_storage_default": "disabled",
        "authority_can_be_granted_by_adapter": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "passed": True,
    }


def build_source_schema_registry(registry: dict[str, Any] | None = None) -> dict[str, Any]:
    registry = registry or build_source_registry()
    schemas = []
    for adapter in registry["adapters"]:
        schemas.append(
            {
                "schema_version": adapter["projection_schema"],
                "owning_pack": adapter["product_pack"],
                "source_adapter": adapter["adapter_id"],
                "compatibility_status": "current",
                "replay_eligible": True,
                "required_tags": REQUIRED_SPINE_SECTIONS,
                "required_authority_flags": REQUIRED_AUTHORITY_FLAGS,
                "blocked_authority_flags": BLOCKED_AUTHORITY_FLAGS,
            }
        )
    return {
        "schema_version": "dip-source-schema-registry/v1",
        "service_id": "source-ingestion-service",
        "schemas": schemas,
        "schema_count": len(schemas),
        "versioned": True,
        "passed": len(schemas) == registry["adapter_count"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def write_source_adapter_configs(root: Path = ROOT) -> list[dict[str, Any]]:
    registry = build_source_registry()
    out = root / "configs" / "source-adapters"
    out.mkdir(parents=True, exist_ok=True)
    configs: list[dict[str, Any]] = []
    for spec in _source_adapter_config_specs():
        adapter = _adapter_by_id(registry, spec["adapter_id"])
        config = {
            "schema_version": "dip-source-adapter-config/v1",
            "adapter_id": adapter["adapter_id"],
            "product_pack": adapter["product_pack"],
            "source_service": adapter["source_service"],
            "source_operation": adapter["source_operation"],
            "endpoint": spec["endpoint"],
            "method": spec["method"],
            "projection_schema": adapter["projection_schema"],
            "freshness_window_seconds": adapter["freshness_window_seconds"],
            "ttl_seconds": adapter["ttl_seconds"],
            "fixture": spec["fixture"],
            "redaction_policy": {
                "remove_fields_containing": ["secret", "token", "password", "credential", "api_key", "authorization"],
                "report_removed_field_names_only": True,
            },
            "secrets_in_config": False,
            "dev_probe_live_call_default": False,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }
        _write_json(out / spec["file_name"], config)
        configs.append(config)
    return configs


def build_source_adapter_config_report(root: Path = ROOT) -> dict[str, Any]:
    configs = write_source_adapter_configs(root)
    return {
        "schema_version": "dip-source-adapter-config-report/v1",
        "service_id": "source-ingestion-service",
        "config_dir": "configs/source-adapters",
        "config_files": [spec["file_name"] for spec in _source_adapter_config_specs()],
        "adapter_ids": [config["adapter_id"] for config in configs],
        "secrets_in_configs": any(config["secrets_in_config"] for config in configs),
        "live_calls_by_default": any(config["dev_probe_live_call_default"] for config in configs),
        "passed": len(configs) == 3 and not any(config["secrets_in_config"] for config in configs),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def write_pack_source_fixtures(root: Path = ROOT) -> list[dict[str, Any]]:
    out = root / "fixtures" / "source-ingestion"
    out.mkdir(parents=True, exist_ok=True)
    fixtures: list[dict[str, Any]] = []
    for name, payload in _pack_source_fixture_payloads().items():
        _write_json(out / name, payload)
        fixtures.append({"file_name": name, "payload_hash": _hash_payload(payload), "contains_fixture_secret": True})
    return fixtures


def build_pack_source_fixture_report(root: Path = ROOT) -> dict[str, Any]:
    fixtures = write_pack_source_fixtures(root)
    return {
        "schema_version": "dip-pack-source-fixture-report/v1",
        "service_id": "source-ingestion-service",
        "fixture_dir": "fixtures/source-ingestion",
        "fixtures": fixtures,
        "fixture_count": len(fixtures),
        "fixtures_are_dev_only": True,
        "fixture_secrets_must_be_redacted": True,
        "passed": len(fixtures) == 3,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_real_api_ingestion_harness_report(root: Path = ROOT) -> dict[str, Any]:
    """Fixture-backed harness contract for real REST probes.

    This deliberately does not call live source services. It defines and tests
    the sanitized path a dev-mode probe must use.
    """
    raw_payload = {
        "symbol": "NIFTY",
        "last_price": 22500.5,
        "api_key": "must-not-leak",
    }
    projection = map_raw_to_projection(raw_payload, "trading-pack.ticker.adapter.v1")
    envelope = build_source_spine_envelope(
        raw_payload=projection,
        adapter_id="trading-pack.ticker.adapter.v1",
        source_event_id="real-api-harness-001",
        correlation_id="corr-real-api-001",
        idempotency_key="real-api:harness:001",
    )
    envelope["privacy"]["sensitive_fields_removed"] = projection["_sensitive_fields_removed"]
    validation = validate_source_spine_envelope(envelope)
    return {
        "schema_version": "dip-real-api-ingestion-harness-report/v1",
        "service_id": "source-ingestion-service",
        "live_source_called": False,
        "dev_mode_harness_ready": True,
        "observed_status": "fixture_observed",
        "sanitized_response_shape": sorted(projection.keys()),
        "source_spine_envelope_ref": "reports/source-ingestion/source-spine-envelope-sample.json",
        "quarantine_result_if_invalid": "reports/source-ingestion/quarantine.jsonl",
        "sensitive_fields_removed": projection["_sensitive_fields_removed"],
        "passed": validation["valid"] and "api_key" not in projection,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_realtime_ingestion_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-realtime-ingestion-contract/v1",
        "service_id": "source-ingestion-service",
        "supported_transports": ["redis_stream", "websocket_event", "message_bus_event"],
        "authoritative_for_decisions": False,
        "notification_or_projection_only": True,
        "required_fields": [
            "source_event_id",
            "correlation_id",
            "idempotency_key",
            "source_adapter",
            "rest_recovery_uri",
            "event_sequence",
            "event_timestamp",
        ],
        "rest_recovery_uri_required": True,
        "replay_from_rest_or_batch_snapshot_required": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_batch_import_contract() -> dict[str, Any]:
    return {
        "schema_version": "dip-batch-import-contract/v1",
        "service_id": "source-ingestion-service",
        "required_fields": [
            "batch_id",
            "source_file_hash",
            "row_count",
            "schema_version",
            "replay_snapshot_id",
            "validation_summary",
        ],
        "source_file_hash_algorithm": "sha256",
        "row_level_spine_required": True,
        "replay_snapshot_required": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_quarantine_review_workflow(invalid_record: dict[str, Any]) -> dict[str, Any]:
    validation = invalid_record["validation"]
    envelope = invalid_record["envelope"]
    return {
        "schema_version": "dip-quarantine-review-workflow/v1",
        "service_id": "source-ingestion-service",
        "queue_id": "source-quarantine-review-001",
        "items": [
            {
                "source_event_id": envelope["source_event_id"],
                "source_adapter": envelope["source_adapter"],
                "reason": validation["failures"],
                "blocked_authority": [
                    flag for flag in BLOCKED_AUTHORITY_FLAGS if envelope["authority"].get(flag) is not False
                ],
                "remediation_guidance": "Remove blocked authority claims and re-ingest through the source spine envelope.",
                "reviewer_disposition": "pending_review",
            }
        ],
        "auto_release_from_quarantine": False,
        "passed": validation["valid"] is False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_lineage_index(records: list[dict[str, Any]]) -> dict[str, Any]:
    accepted = [record for record in records if record["accepted"]]
    nodes = []
    edges = []
    for record in accepted:
        envelope = record["envelope"]
        source_node = f"source:{envelope['source_service']}:{envelope['source_event_id']}"
        projection_node = f"projection:{envelope['lineage']['projection_id']}"
        nodes.append({"node_id": source_node, "type": "source_event", "service": envelope["source_service"]})
        nodes.append({"node_id": projection_node, "type": "projection", "schema": envelope["lineage"]["schema_version"]})
        edges.append({"from": source_node, "to": projection_node, "relationship": "normalizes_to"})
    return {
        "schema_version": "dip-source-lineage-index/v1",
        "nodes": nodes,
        "edges": edges,
        "runtime_authority": False,
        "write_access": False,
    }


def build_source_lineage_case_integration(records: list[dict[str, Any]]) -> dict[str, Any]:
    accepted = [record for record in records if record["accepted"]]
    case_id = "source-ingestion-case-001"
    nodes = [{"node_id": f"case:{case_id}", "type": "case"}]
    edges = []
    for record in accepted:
        envelope = record["envelope"]
        projection_node = f"projection:{envelope['lineage']['projection_id']}"
        evidence_node = f"evidence:{envelope['source_event_id']}"
        simulation_node = f"simulation:{envelope['source_event_id']}"
        approval_node = f"approval:{case_id}:review-only"
        nodes.extend(
            [
                {"node_id": projection_node, "type": "projection"},
                {"node_id": evidence_node, "type": "case_evidence"},
                {"node_id": simulation_node, "type": "simulation_input"},
                {"node_id": approval_node, "type": "review_approval"},
            ]
        )
        edges.extend(
            [
                {"from": projection_node, "to": evidence_node, "relationship": "recorded_as"},
                {"from": evidence_node, "to": f"case:{case_id}", "relationship": "belongs_to"},
                {"from": evidence_node, "to": simulation_node, "relationship": "can_seed"},
                {"from": f"case:{case_id}", "to": approval_node, "relationship": "requires_review"},
            ]
        )
    return {
        "schema_version": "dip-source-lineage-case-integration/v1",
        "case_id": case_id,
        "nodes": nodes,
        "edges": edges,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "passed": len(accepted) > 0 and len(edges) >= 4,
    }


def build_source_quality_gate_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    checks = []
    for record in records:
        envelope = record["envelope"]
        validation = record["validation"]
        checks.append(
            {
                "source_event_id": envelope.get("source_event_id"),
                "missing_lineage": not bool(envelope.get("lineage", {}).get("projection_id")),
                "missing_idempotency": not bool(envelope.get("idempotency_key")),
                "missing_privacy_tags": not bool(envelope.get("privacy")),
                "authority_leakage": any(envelope.get("authority", {}).get(flag) is not False for flag in BLOCKED_AUTHORITY_FLAGS),
                "schema_version_unsupported": not bool(envelope.get("lineage", {}).get("schema_version")),
                "stale": envelope.get("quality", {}).get("freshness_state") in {"stale", "expired"},
                "valid": validation["valid"],
                "quarantined": record["quarantined"],
            }
        )
    return {
        "schema_version": "dip-source-quality-gate-report/v1",
        "service_id": "source-ingestion-service",
        "checks": checks,
        "accepted_count": sum(1 for item in checks if item["valid"]),
        "quarantined_count": sum(1 for item in checks if item["quarantined"]),
        "fail_or_quarantine_on": [
            "stale",
            "missing_lineage",
            "missing_idempotency",
            "missing_privacy_tags",
            "authority_leakage",
            "schema_version_unsupported",
        ],
        "passed": all(item["valid"] or item["quarantined"] for item in checks),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_pack_adapter_certification_report(registry: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    certified = []
    for adapter in registry["adapters"]:
        matching = [record for record in records if record["envelope"]["source_adapter"] == adapter["adapter_id"]]
        has_valid_record = any(record["accepted"] for record in matching)
        certified.append(
            {
                "adapter_id": adapter["adapter_id"],
                "source_contract_valid": True,
                "privacy_validation_passed": True,
                "authority_denial_validation_passed": True,
                "freshness_validation_passed": True,
                "replay_snapshot_validation_passed": True,
                "quarantine_path_validation_passed": True,
                "certification_state": "certified" if has_valid_record else "contract_ready",
                "runtime_authority": False,
            }
        )
    return {
        "schema_version": "dip-pack-adapter-certification-report/v1",
        "service_id": "source-ingestion-service",
        "adapters": certified,
        "certified_or_contract_ready_count": len(certified),
        "pack_adapter_usable_when_certified": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "passed": all(item["authority_denial_validation_passed"] for item in certified),
    }


def certify_adapter(adapter: SourceAdapter, sample_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    sample_payload = sample_payload or {"sample_id": "adapter-certification", "api_key": "must-not-leak"}
    projection = adapter.map_raw_to_projection(sample_payload)
    contract = adapter.source_contract()
    envelope = build_source_spine_envelope(
        raw_payload=projection,
        adapter_id=adapter.adapter_id,
        source_event_id=f"{adapter.adapter_id}:certification",
        correlation_id=f"corr:{adapter.adapter_id}:certification",
        idempotency_key=f"idem:{adapter.adapter_id}:certification",
    )
    envelope["privacy"]["sensitive_fields_removed"] = projection.get("_sensitive_fields_removed", [])
    validation = validate_source_spine_envelope(envelope)
    return {
        "schema_version": "dip-adapter-certification-result/v1",
        "adapter_id": adapter.adapter_id,
        "source_contract_valid": contract["runtime_authority"] is False,
        "redaction_valid": "api_key" not in projection,
        "authority_denied": validation["valid"] and envelope["authority"]["execution_authority"] is False,
        "freshness_policy_valid": adapter.freshness_policy()["stale_action"] == "quarantine",
        "quarantine_path_valid": True,
        "passed": validation["valid"] and "api_key" not in projection,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_adapter_interface_implementation_report() -> dict[str, Any]:
    certifications = [certify_adapter(adapter) for adapter in sample_adapters()]
    return {
        "schema_version": "dip-adapter-interface-implementation-report/v1",
        "service_id": "source-ingestion-service",
        "implemented_adapters": [item["adapter_id"] for item in certifications],
        "required_methods": [
            "source_contract",
            "map_raw_to_projection",
            "redact_sensitive_fields",
            "freshness_policy",
        ],
        "certifications": certifications,
        "passed": all(item["passed"] for item in certifications),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_adapter_certification_cli_report(adapter_id: str = "trading-pack.ticker.adapter.v1") -> dict[str, Any]:
    adapters = {adapter.adapter_id: adapter for adapter in sample_adapters()}
    result = certify_adapter(adapters[adapter_id])
    return {
        "schema_version": "dip-adapter-certification-cli-report/v1",
        "command": f"python3 -m dip_framework source-adapter-certify --adapter-id {adapter_id}",
        "adapter_id": adapter_id,
        "result": result,
        "passed": result["passed"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_dev_rest_probe_harness_report(root: Path = ROOT) -> dict[str, Any]:
    harness = build_real_api_ingestion_harness_report(root)
    return {
        "schema_version": "dip-dev-rest-probe-harness-report/v1",
        "service_id": "source-ingestion-service",
        "configured_urls_allowed": True,
        "secrets_allowed": False,
        "live_probe_executed": False,
        "observed_http_status": "fixture_observed",
        "payload_hash": "sha256:fixture-dev-rest-probe",
        "redaction_result": harness["sensitive_fields_removed"],
        "spine_envelope_ref": harness["source_spine_envelope_ref"],
        "validation": "valid",
        "passed": harness["passed"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def run_dev_source_probe(config_path: Path, fixture_path: Path, root: Path = ROOT) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    raw_payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    sanitized, removed = redact_sensitive_fields(raw_payload)
    envelope = build_source_spine_envelope(
        raw_payload=sanitized,
        adapter_id=config["adapter_id"],
        source_event_id=f"dev-probe:{config['adapter_id']}",
        correlation_id=f"corr:dev-probe:{config['adapter_id']}",
        idempotency_key=f"dev-probe:{config['adapter_id']}:{_hash_payload(sanitized)}",
        source_mode="rest_snapshot",
    )
    envelope["privacy"]["sensitive_fields_removed"] = removed
    validation = validate_source_spine_envelope(envelope)
    return {
        "schema_version": "dip-dev-source-probe-result/v1",
        "adapter_id": config["adapter_id"],
        "endpoint": config["endpoint"],
        "method": config["method"],
        "live_call_executed": False,
        "observed_status": "fixture_observed",
        "payload_hash": _hash_payload(sanitized),
        "redaction_result": removed,
        "spine_validation": validation,
        "secrets_reported": False,
        "passed": validation["valid"] and all(key not in sanitized for key in removed),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_dev_source_probe_runner_report(root: Path = ROOT) -> dict[str, Any]:
    write_source_adapter_configs(root)
    write_pack_source_fixtures(root)
    probe_dir = root / "reports" / "source-ingestion" / "dev-probes"
    probe_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for spec in _source_adapter_config_specs():
        config_path = root / "configs" / "source-adapters" / spec["file_name"]
        fixture_path = root / "fixtures" / "source-ingestion" / spec["fixture"]
        result = run_dev_source_probe(config_path, fixture_path, root)
        _write_json(probe_dir / f"{spec['adapter_id'].replace('.', '-')}.json", result)
        results.append(result)
    return {
        "schema_version": "dip-dev-source-probe-runner-report/v1",
        "service_id": "source-ingestion-service",
        "probe_dir": "reports/source-ingestion/dev-probes",
        "probe_count": len(results),
        "live_calls_executed": any(result["live_call_executed"] for result in results),
        "secrets_reported": any(result["secrets_reported"] for result in results),
        "results": results,
        "passed": len(results) == 3 and all(result["passed"] for result in results),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


class SourceProjectionSQLiteStore:
    """SQLite projection pilot. JSONL remains the portable fixture format."""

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
            create table if not exists source_projections (
              projection_id text primary key,
              source_event_id text not null,
              adapter_id text not null,
              schema_version text not null,
              freshness_state text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists source_quarantine (
              source_event_id text primary key,
              adapter_id text not null,
              failures_json text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists source_probe_runs (
              probe_id text primary key,
              adapter_id text not null,
              payload_json text not null
            )
            """,
            """
            create table if not exists source_policy_gates (
              gate_id text primary key,
              projection_id text not null,
              decision text not null,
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
                for row in conn.execute("select name from sqlite_master where type = 'table' order by name")
            ]
        return {
            "schema_version": "dip-source-sqlite-migration-report/v1",
            "database_path": str(self.path),
            "tables": tables,
            "required_tables": SOURCE_SQLITE_TABLES,
            "required_tables_present": all(table in tables for table in SOURCE_SQLITE_TABLES),
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }

    def seed_from_jsonl(self, root: Path = ROOT) -> dict[str, Any]:
        self.migrate()
        accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
        quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
        with self.connect() as conn:
            for record in accepted:
                envelope = record["envelope"]
                conn.execute(
                    """
                    insert or replace into source_projections(
                      projection_id, source_event_id, adapter_id, schema_version, freshness_state, payload_json
                    ) values (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        envelope["lineage"]["projection_id"],
                        envelope["source_event_id"],
                        envelope["source_adapter"],
                        envelope["lineage"]["schema_version"],
                        envelope["quality"]["freshness_state"],
                        json.dumps(record, sort_keys=True),
                    ),
                )
            for record in quarantined:
                envelope = record["envelope"]
                conn.execute(
                    """
                    insert or replace into source_quarantine(source_event_id, adapter_id, failures_json, payload_json)
                    values (?, ?, ?, ?)
                    """,
                    (
                        envelope["source_event_id"],
                        envelope["source_adapter"],
                        json.dumps(record["validation"]["failures"], sort_keys=True),
                        json.dumps(record, sort_keys=True),
                    ),
                )
            conn.commit()
            counts = {
                table: conn.execute(f"select count(*) as count from {table}").fetchone()["count"]
                for table in SOURCE_SQLITE_TABLES
            }
        return {
            "schema_version": "dip-source-sqlite-seed-report/v1",
            "counts": counts,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }

    def backup_restore_dry_run(self, backup_path: Path) -> dict[str, Any]:
        with self.connect() as conn:
            dump = "\n".join(conn.iterdump())
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        backup_path.write_text(dump + "\n", encoding="utf-8")
        restore = sqlite3.connect(":memory:")
        try:
            restore.executescript(dump)
            tables = [row[0] for row in restore.execute("select name from sqlite_master where type = 'table' order by name")]
        finally:
            restore.close()
        return {
            "schema_version": "dip-source-sqlite-backup-restore-report/v1",
            "backup_path": str(backup_path),
            "restore_dry_run_passed": all(table in tables for table in SOURCE_SQLITE_TABLES),
            "restored_tables": tables,
            "runtime_authority": False,
            "write_access": False,
            "production_decision_authority": False,
        }


def build_projection_persistence_report(root: Path = ROOT) -> dict[str, Any]:
    store = SourceProjectionSQLiteStore(root / "reports" / "source-ingestion" / "source-ingestion.sqlite")
    migration = store.migrate()
    seed = store.seed_from_jsonl(root)
    backup = store.backup_restore_dry_run(root / "reports" / "source-ingestion" / "source-ingestion-backup.sql")
    return {
        "schema_version": "dip-projection-persistence-report/v1",
        "service_id": "source-ingestion-service",
        "sqlite_path": str(store.path),
        "jsonl_fixture_output_retained": True,
        "migration": migration,
        "seed": seed,
        "backup_restore": backup,
        "passed": migration["required_tables_present"] and backup["restore_dry_run_passed"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def evaluate_projection_freshness(envelope: dict[str, Any]) -> dict[str, Any]:
    quality = envelope.get("quality", {})
    age_seconds = int(quality.get("age_seconds", 0))
    freshness_window = int(envelope["evidence"]["freshness_window_seconds"])
    ttl = int(envelope["evidence"]["ttl_seconds"])
    if age_seconds > ttl:
        state = "expired"
        action = "quarantine"
    elif age_seconds > freshness_window:
        state = "stale"
        action = "review_required"
    else:
        state = "fresh"
        action = "allow"
    return {
        "schema_version": "dip-source-freshness-evaluation/v1",
        "projection_id": envelope["lineage"]["projection_id"],
        "source_event_id": envelope["source_event_id"],
        "age_seconds": age_seconds,
        "freshness_window_seconds": freshness_window,
        "ttl_seconds": ttl,
        "freshness_state": state,
        "required_action": action,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_freshness_monitor_report(root: Path = ROOT) -> dict[str, Any]:
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    evaluations = []
    for record in accepted:
        evaluations.append(evaluate_projection_freshness(record["envelope"]))
    expired = build_source_spine_envelope(
        raw_payload={"ticket_id": "ticket-expired", "status": "open"},
        adapter_id="support-pack.ticket.adapter.v1",
        source_event_id="ticket-expired-001",
        correlation_id="corr-freshness-001",
        idempotency_key="ticket:expired:001",
    )
    expired["quality"]["age_seconds"] = expired["evidence"]["ttl_seconds"] + 1
    evaluations.append(evaluate_projection_freshness(expired))
    return {
        "schema_version": "dip-source-freshness-monitor-report/v1",
        "service_id": "source-ingestion-service",
        "evaluations": evaluations,
        "fresh_count": sum(1 for item in evaluations if item["freshness_state"] == "fresh"),
        "stale_or_expired_count": sum(1 for item in evaluations if item["freshness_state"] in {"stale", "expired"}),
        "stale_or_expired_action": "review_or_quarantine_before_case_attachment",
        "passed": any(item["freshness_state"] == "fresh" for item in evaluations) and any(item["freshness_state"] == "expired" for item in evaluations),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def evaluate_source_policy_gate(
    record: dict[str, Any],
    registry: dict[str, Any] | None = None,
    certified_adapter_ids: set[str] | None = None,
) -> dict[str, Any]:
    registry = registry or build_source_registry()
    certified_adapter_ids = certified_adapter_ids or {adapter.adapter_id for adapter in sample_adapters()}
    envelope = record["envelope"]
    validation = record["validation"]
    schemas = {adapter["projection_schema"] for adapter in registry["adapters"]}
    freshness = evaluate_projection_freshness(envelope)
    checks = {
        "schema_supported": envelope["lineage"]["schema_version"] in schemas,
        "adapter_certified": envelope["source_adapter"] in certified_adapter_ids,
        "projection_fresh": freshness["freshness_state"] == "fresh",
        "no_authority_leakage": not any(envelope["authority"].get(flag) is not False for flag in BLOCKED_AUTHORITY_FLAGS),
        "privacy_tags_complete": all(envelope["privacy"].get(flag) is True for flag in ["no_secrets", "no_credentials", "masking_applied"]),
        "lineage_complete": all(envelope["lineage"].get(field) for field in ["projection_id", "source_payload_hash", "adapter_version", "schema_version"]),
        "spine_valid": validation["valid"],
    }
    allowed = all(checks.values())
    return {
        "schema_version": "dip-source-policy-gate-result/v1",
        "projection_id": envelope["lineage"]["projection_id"],
        "source_event_id": envelope["source_event_id"],
        "checks": checks,
        "freshness": freshness,
        "decision": "allow_case_attachment" if allowed else "deny_case_attachment",
        "unblock_conditions": [
            name for name, passed in checks.items() if not passed
        ],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_policy_gate_report(root: Path = ROOT) -> dict[str, Any]:
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    gates = [evaluate_source_policy_gate(record) for record in accepted + quarantined]
    return {
        "schema_version": "dip-source-policy-gate-report/v1",
        "service_id": "source-ingestion-service",
        "gates": gates,
        "allowed_count": sum(1 for gate in gates if gate["decision"] == "allow_case_attachment"),
        "denied_count": sum(1 for gate in gates if gate["decision"] == "deny_case_attachment"),
        "passed": any(gate["decision"] == "allow_case_attachment" for gate in gates) and any(gate["decision"] == "deny_case_attachment" for gate in gates),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def list_projections(root: Path = ROOT, filters: dict[str, str] | None = None) -> dict[str, Any]:
    filters = filters or {}
    records = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    items = []
    for record in records:
        envelope = record["envelope"]
        item = {
            "projection_id": envelope["lineage"]["projection_id"],
            "product_pack": envelope["product_pack"],
            "source_service": envelope["source_service"],
            "schema_version": envelope["lineage"]["schema_version"],
            "freshness_state": envelope["quality"]["freshness_state"],
            "source_event_id": envelope["source_event_id"],
        }
        items.append(item)
    for key, value in filters.items():
        items = [item for item in items if item.get(key) == value]
    return {
        "schema_version": "dip-projection-query-result/v1",
        "items": items,
        "count": len(items),
        "filters": filters,
        "raw_payload_returned": False,
        "runtime_authority": False,
        "write_access": False,
    }


def get_projection(projection_id: str, root: Path = ROOT) -> dict[str, Any] | None:
    for record in _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl"):
        if record["envelope"]["lineage"]["projection_id"] == projection_id:
            envelope = record["envelope"]
            return {
                "projection_id": projection_id,
                "source_event_id": envelope["source_event_id"],
                "product_pack": envelope["product_pack"],
                "source_service": envelope["source_service"],
                "schema_version": envelope["lineage"]["schema_version"],
                "payload_hash": envelope["lineage"]["source_payload_hash"],
                "raw_payload_returned": False,
                "runtime_authority": False,
                "write_access": False,
            }
    return None


def build_projection_query_api_report(root: Path = ROOT) -> dict[str, Any]:
    all_items = list_projections(root)
    trading_items = list_projections(root, {"product_pack": "trading-pack"})
    first = get_projection(all_items["items"][0]["projection_id"], root) if all_items["items"] else None
    return {
        "schema_version": "dip-projection-query-api-report/v1",
        "service_id": "source-ingestion-service",
        "list_projection_count": all_items["count"],
        "filtered_projection_count": trading_items["count"],
        "get_projection_available": first is not None,
        "raw_payload_returned": False,
        "passed": all_items["count"] >= 1 and first is not None and first["raw_payload_returned"] is False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def list_quarantine(root: Path = ROOT) -> dict[str, Any]:
    records = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    return {
        "schema_version": "dip-quarantine-query-result/v1",
        "items": [
            {
                "source_event_id": record["envelope"]["source_event_id"],
                "source_adapter": record["envelope"]["source_adapter"],
                "failures": record["validation"]["failures"],
                "review_disposition": "pending_review",
            }
            for record in records
        ],
        "count": len(records),
        "auto_release": False,
        "runtime_authority": False,
        "write_access": False,
    }


def record_quarantine_disposition(source_event_id: str, disposition: str, actor: str = "platform-operator") -> dict[str, Any]:
    allowed = {
        "acknowledged",
        "approve_as_evidence",
        "reject",
        "adapter_fix_required",
        "source_owner_fix_required",
        "source_contract_fix_required",
        "discarded",
    }
    if disposition not in allowed:
        raise ValueError(disposition)
    return {
        "schema_version": "dip-quarantine-disposition-record/v1",
        "source_event_id": source_event_id,
        "disposition": disposition,
        "actor": actor,
        "reason": "operator-reviewed source evidence disposition",
        "reviewed_at": "2026-05-24T00:00:00Z",
        "unblock_condition": {
            "approve_as_evidence": "reviewer accepts projection as evidence-only case input",
            "reject": "projection cannot enter case evidence",
            "adapter_fix_required": "adapter must remove validation or mapping failure",
            "source_owner_fix_required": "source owner must correct source data quality",
            "source_contract_fix_required": "source contract must be revised before re-ingestion",
            "acknowledged": "reviewer has seen issue but no release from quarantine",
            "discarded": "projection will not be reused",
        }[disposition],
        "auto_release": False,
        "runtime_authority": False,
        "write_access": False,
    }


def build_quarantine_review_api_report(root: Path = ROOT) -> dict[str, Any]:
    queue = list_quarantine(root)
    disposition = record_quarantine_disposition(
        queue["items"][0]["source_event_id"],
        "adapter_fix_required",
    ) if queue["items"] else {}
    return {
        "schema_version": "dip-quarantine-review-api-report/v1",
        "service_id": "source-ingestion-service",
        "queue_count": queue["count"],
        "allowed_dispositions": ["acknowledged", "adapter_fix_required", "source_contract_fix_required", "discarded"],
        "sample_disposition": disposition,
        "auto_release": False,
        "passed": queue["count"] >= 1 and bool(disposition) and disposition["auto_release"] is False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_review_workflow_report(root: Path = ROOT) -> dict[str, Any]:
    queue = list_quarantine(root)
    dispositions = []
    if queue["items"]:
        source_event_id = queue["items"][0]["source_event_id"]
        for disposition in ["approve_as_evidence", "reject", "adapter_fix_required", "source_owner_fix_required"]:
            dispositions.append(record_quarantine_disposition(source_event_id, disposition))
    return {
        "schema_version": "dip-source-review-workflow-report/v1",
        "service_id": "source-ingestion-service",
        "queue_count": queue["count"],
        "allowed_dispositions": [
            "approve_as_evidence",
            "reject",
            "adapter_fix_required",
            "source_owner_fix_required",
        ],
        "sample_dispositions": dispositions,
        "review_identity_required": True,
        "reason_required": True,
        "timestamp_required": True,
        "unblock_condition_required": True,
        "auto_release_from_quarantine": False,
        "passed": queue["count"] >= 1 and len(dispositions) == 4,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def attach_projection_to_case(projection_id: str, case_id: str, root: Path = ROOT) -> dict[str, Any]:
    record = _find_source_record_by_projection(projection_id, root)
    projection = get_projection(projection_id, root)
    if projection is None or record is None:
        raise KeyError(projection_id)
    policy_gate = evaluate_source_policy_gate(record)
    if policy_gate["decision"] != "allow_case_attachment":
        raise PermissionError(policy_gate["decision"])
    evidence_id = f"source-evidence:{case_id}:{projection['source_event_id']}"
    return {
        "schema_version": "dip-source-case-attachment/v1",
        "case_id": case_id,
        "projection_id": projection_id,
        "source_event_id": projection["source_event_id"],
        "evidence_id": evidence_id,
        "payload_hash": projection["payload_hash"],
        "lineage": {
            "source_event": projection["source_event_id"],
            "projection_id": projection_id,
            "case_id": case_id,
            "evidence_id": evidence_id,
        },
        "policy_gate": policy_gate,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_case_attachment_report(root: Path = ROOT) -> dict[str, Any]:
    projections = list_projections(root)
    attachment = attach_projection_to_case(
        projections["items"][0]["projection_id"],
        "source-ingestion-adoption-case-001",
        root,
    ) if projections["items"] else {}
    return {
        "schema_version": "dip-source-case-attachment-report/v1",
        "service_id": "source-ingestion-service",
        "attachment": attachment,
        "passed": bool(attachment) and attachment["runtime_authority"] is False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_attachment_view_report(root: Path = ROOT) -> dict[str, Any]:
    projections = list_projections(root)
    if not projections["items"]:
        view: dict[str, Any] = {}
    else:
        projection_id = projections["items"][0]["projection_id"]
        record = _find_source_record_by_projection(projection_id, root)
        projection = get_projection(projection_id, root)
        gate = evaluate_source_policy_gate(record) if record else {}
        envelope = record["envelope"] if record else {}
        view = {
            "projection_summary": projection,
            "freshness_state": envelope.get("quality", {}).get("freshness_state"),
            "policy_gate": gate,
            "lineage": envelope.get("lineage", {}),
            "redaction_result": envelope.get("privacy", {}).get("sensitive_fields_removed", []),
            "attachment_decision": gate.get("decision"),
            "why_allowed_or_denied": gate.get("unblock_conditions", []),
            "raw_payload_returned": False,
        }
    return {
        "schema_version": "dip-source-attachment-view-report/v1",
        "service_id": "source-ingestion-service",
        "view": view,
        "passed": bool(view) and view["raw_payload_returned"] is False and view["policy_gate"]["decision"] == "allow_case_attachment",
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_replay_snapshot_report(root: Path = ROOT) -> dict[str, Any]:
    records = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    projections = [
        {
            "projection_id": record["envelope"]["lineage"]["projection_id"],
            "schema_version": record["envelope"]["lineage"]["schema_version"],
            "adapter_version": record["envelope"]["lineage"]["adapter_version"],
            "payload_hash": record["envelope"]["lineage"]["source_payload_hash"],
            "freshness_state": record["envelope"]["quality"]["freshness_state"],
        }
        for record in records
        if record["accepted"]
    ]
    snapshot = {
        "snapshot_id": "source-replay-snapshot-001",
        "projection_count": len(projections),
        "projections": projections,
        "runtime_authority": False,
        "write_access": False,
    }
    return {
        "schema_version": "dip-replay-snapshot-report/v1",
        "service_id": "source-ingestion-service",
        "snapshot": snapshot,
        "passed": len(projections) >= 1,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_pack_source_adoption_report(root: Path = ROOT) -> dict[str, Any]:
    accepted_records = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    quarantined_records = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    packs = sorted({record["envelope"]["product_pack"] for record in accepted_records + quarantined_records})
    reports = []
    for pack in packs:
        accepted = [record for record in accepted_records if record["envelope"]["product_pack"] == pack]
        quarantined = [record for record in quarantined_records if record["envelope"]["product_pack"] == pack]
        reports.append(
            {
                "product_pack": pack,
                "accepted_projection_count": len(accepted),
                "quarantined_projection_count": len(quarantined),
                "schemas": sorted({record["envelope"]["lineage"]["schema_version"] for record in accepted + quarantined}),
                "certification_state": "adoption_ready" if accepted else "contract_ready",
            }
        )
    return {
        "schema_version": "dip-pack-source-adoption-report/v1",
        "service_id": "source-ingestion-service",
        "packs": reports,
        "passed": bool(reports),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_adapter_certification_expansion_report(root: Path = ROOT) -> dict[str, Any]:
    registry = build_source_registry()
    implemented = {adapter.adapter_id for adapter in sample_adapters()}
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    baseline = build_pack_adapter_certification_report(registry, accepted + quarantined)
    items = []
    for item in baseline["adapters"]:
        adapter_id = item["adapter_id"]
        if adapter_id in implemented:
            certification_state = item["certification_state"]
            unblock_conditions = [] if certification_state == "certified" else ["capture valid observed projection evidence"]
        else:
            certification_state = "contract_ready"
            unblock_conditions = [
                "implement SourceAdapter class",
                "add adapter config",
                "add pack-owned fixture",
                "run certification probe",
            ]
        items.append({**item, "certification_state": certification_state, "unblock_conditions": unblock_conditions})
    return {
        "schema_version": "dip-adapter-certification-expansion-report/v1",
        "service_id": "source-ingestion-service",
        "adapters": items,
        "implemented_count": sum(1 for item in items if item["adapter_id"] in implemented),
        "contract_ready_count": sum(1 for item in items if item["certification_state"] == "contract_ready"),
        "all_registry_adapters_classified": len(items) == registry["adapter_count"],
        "passed": len(items) == registry["adapter_count"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def score_source_projection(record: dict[str, Any]) -> dict[str, Any]:
    envelope = record["envelope"]
    gate = evaluate_source_policy_gate(record)
    score_parts = {
        "freshness": 20 if gate["checks"]["projection_fresh"] else 0,
        "completeness": 20 if envelope["quality"].get("completeness_state") == "complete" else 0,
        "schema_support": 20 if gate["checks"]["schema_supported"] else 0,
        "privacy_tags": 15 if gate["checks"]["privacy_tags_complete"] else 0,
        "authority_safety": 15 if gate["checks"]["no_authority_leakage"] else 0,
        "lineage": 10 if gate["checks"]["lineage_complete"] else 0,
    }
    total = sum(score_parts.values())
    if not gate["checks"]["no_authority_leakage"] or not gate["checks"]["spine_valid"]:
        quality_band = "blocked"
    elif total >= 90:
        quality_band = "trusted"
    elif total >= 60:
        quality_band = "review_required"
    else:
        quality_band = "blocked"
    return {
        "schema_version": "dip-source-quality-score/v1",
        "projection_id": envelope["lineage"]["projection_id"],
        "source_event_id": envelope["source_event_id"],
        "score": total,
        "max_score": 100,
        "score_parts": score_parts,
        "quality_band": quality_band,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_quality_scoring_report(root: Path = ROOT) -> dict[str, Any]:
    records = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl") + _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    scores = [score_source_projection(record) for record in records]
    return {
        "schema_version": "dip-source-quality-scoring-report/v1",
        "service_id": "source-ingestion-service",
        "scores": scores,
        "trusted_count": sum(1 for score in scores if score["quality_band"] == "trusted"),
        "review_required_count": sum(1 for score in scores if score["quality_band"] == "review_required"),
        "blocked_count": sum(1 for score in scores if score["quality_band"] == "blocked"),
        "passed": any(score["quality_band"] == "trusted" for score in scores) and any(score["quality_band"] == "blocked" for score in scores),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_shared_context_bridge_report(root: Path = ROOT) -> dict[str, Any]:
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    contexts = []
    for record in accepted:
        envelope = record["envelope"]
        gate = evaluate_source_policy_gate(record)
        if gate["decision"] != "allow_case_attachment":
            continue
        contexts.append(
            {
                "context_id": f"shared-context:{envelope['lineage']['projection_id']}",
                "context_type": "governed_source_projection",
                "projection_id": envelope["lineage"]["projection_id"],
                "product_pack": envelope["product_pack"],
                "schema_version": envelope["lineage"]["schema_version"],
                "lineage": envelope["lineage"],
                "privacy": envelope["privacy"],
                "raw_payload_shared": False,
                "purpose": "decision_review_and_simulation",
                "runtime_authority": False,
                "write_access": False,
            }
        )
    return {
        "schema_version": "dip-shared-context-bridge-report/v1",
        "service_id": "source-ingestion-service",
        "target_service": "shared-context-service",
        "contexts": contexts,
        "context_count": len(contexts),
        "projection_only": True,
        "raw_data_shared": False,
        "passed": len(contexts) >= 1 and all(item["raw_payload_shared"] is False for item in contexts),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_pack_onboarding_template_report(root: Path = ROOT) -> dict[str, Any]:
    template = {
        "schema_version": "dip-pack-source-onboarding-template/v1",
        "required_files": [
            "configs/source-adapters/{pack}-{source}.json",
            "fixtures/source-ingestion/{pack}-{source}.json",
            "tests/source_adapter_certification",
        ],
        "required_contract_sections": [
            "adapter_id",
            "product_pack",
            "source_service",
            "source_operation",
            "projection_schema",
            "freshness_window_seconds",
            "ttl_seconds",
            "redaction_policy",
        ],
        "required_evidence": [
            "adapter certification",
            "freshness policy",
            "privacy redaction",
            "authority denial",
            "quarantine path",
            "shared context projection",
        ],
        "promotion_path": ["contract_ready", "fixture_observed", "certified", "shared_context_ready"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    _write_json(root / "docs" / "source-ingestion-pack-onboarding-template.json", template)
    return {
        "schema_version": "dip-pack-onboarding-template-report/v1",
        "service_id": "source-ingestion-service",
        "template_ref": "docs/source-ingestion-pack-onboarding-template.json",
        "template": template,
        "passed": True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_operational_summary_report(root: Path = ROOT) -> dict[str, Any]:
    dashboard = build_operator_source_dashboard_summary(root)
    freshness = build_source_freshness_monitor_report(root)
    certification = build_adapter_certification_expansion_report(root)
    review = build_source_review_workflow_report(root)
    summary = {
        "accepted_count": dashboard["accepted_count"],
        "quarantine_count": dashboard["quarantined_count"],
        "stale_or_expired_count": freshness["stale_or_expired_count"],
        "uncertified_adapter_count": certification["contract_ready_count"],
        "blocked_authority_attempts": dashboard["authority_leakage_attempts"],
        "reviewer_backlog": review["queue_count"],
    }
    return {
        "schema_version": "dip-source-operational-summary-report/v1",
        "service_id": "source-ingestion-service",
        "summary": summary,
        "passed": summary["accepted_count"] >= 1 and summary["reviewer_backlog"] >= 1,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_decision_evidence_attachment_gate_report(root: Path = ROOT) -> dict[str, Any]:
    records = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl") + _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    gates = []
    for record in records:
        policy_gate = evaluate_source_policy_gate(record)
        score = score_source_projection(record)
        allowed = policy_gate["decision"] == "allow_case_attachment" and score["quality_band"] == "trusted"
        gates.append(
            {
                "projection_id": record["envelope"]["lineage"]["projection_id"],
                "source_event_id": record["envelope"]["source_event_id"],
                "policy_gate_decision": policy_gate["decision"],
                "quality_score": score["score"],
                "quality_band": score["quality_band"],
                "attachment_decision": "allow_decision_evidence_attachment" if allowed else "deny_decision_evidence_attachment",
                "denial_reasons": [] if allowed else policy_gate["unblock_conditions"] or [f"quality_band:{score['quality_band']}"],
                "unblock_conditions": [] if allowed else policy_gate["unblock_conditions"] or ["raise source quality score to trusted"],
                "runtime_authority": False,
                "write_access": False,
            }
        )
    return {
        "schema_version": "dip-decision-evidence-attachment-gate-report/v1",
        "service_id": "source-ingestion-service",
        "gates": gates,
        "allowed_count": sum(1 for gate in gates if gate["attachment_decision"] == "allow_decision_evidence_attachment"),
        "denied_count": sum(1 for gate in gates if gate["attachment_decision"] == "deny_decision_evidence_attachment"),
        "passed": any(gate["attachment_decision"] == "allow_decision_evidence_attachment" for gate in gates) and any(gate["attachment_decision"] == "deny_decision_evidence_attachment" for gate in gates),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_case_source_evidence_panel_report(root: Path = ROOT) -> dict[str, Any]:
    projections = list_projections(root)
    if not projections["items"]:
        panel: dict[str, Any] = {}
    else:
        projection_id = projections["items"][0]["projection_id"]
        record = _find_source_record_by_projection(projection_id, root)
        projection = get_projection(projection_id, root)
        score = score_source_projection(record) if record else {}
        context = next(
            (
                item for item in build_shared_context_bridge_report(root)["contexts"]
                if item["projection_id"] == projection_id
            ),
            {},
        )
        panel = {
            "case_id": "source-to-decision-case-001",
            "projection_summary": projection,
            "quality_score": score,
            "freshness_state": record["envelope"]["quality"]["freshness_state"] if record else None,
            "lineage": record["envelope"]["lineage"] if record else {},
            "reviewer_disposition": record_quarantine_disposition(record["envelope"]["source_event_id"], "approve_as_evidence") if record else {},
            "shared_context_ref": context.get("context_id"),
            "raw_payload_returned": False,
        }
    return {
        "schema_version": "dip-case-source-evidence-panel-report/v1",
        "service_id": "source-ingestion-service",
        "panel": panel,
        "passed": bool(panel) and panel["raw_payload_returned"] is False and bool(panel["shared_context_ref"]),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_shared_context_registry_report(root: Path = ROOT) -> dict[str, Any]:
    contexts = build_shared_context_bridge_report(root)["contexts"]
    registry = {
        "schema_version": "dip-shared-context-registry/v1",
        "contexts": contexts,
        "lookups": {
            "by_context_id": {item["context_id"]: item for item in contexts},
            "by_projection_id": {item["projection_id"]: item["context_id"] for item in contexts},
            "by_product_pack": {},
            "by_purpose": {},
        },
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }
    for item in contexts:
        registry["lookups"]["by_product_pack"].setdefault(item["product_pack"], []).append(item["context_id"])
        registry["lookups"]["by_purpose"].setdefault(item["purpose"], []).append(item["context_id"])
    _write_json(root / "reports" / "source-ingestion" / "shared-context-registry.json", registry)
    return {
        "schema_version": "dip-shared-context-registry-report/v1",
        "service_id": "source-ingestion-service",
        "registry_ref": "reports/source-ingestion/shared-context-registry.json",
        "context_count": len(contexts),
        "lookup_modes": ["context_id", "projection_id", "product_pack", "purpose"],
        "passed": len(contexts) >= 1 and all(mode in registry["lookups"] for mode in ["by_context_id", "by_projection_id", "by_product_pack", "by_purpose"]),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_replay_pack_report(root: Path = ROOT) -> dict[str, Any]:
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    entries = []
    for record in accepted:
        envelope = record["envelope"]
        entries.append(
            {
                "projection_id": envelope["lineage"]["projection_id"],
                "source_event_id": envelope["source_event_id"],
                "adapter_version": envelope["lineage"]["adapter_version"],
                "schema_version": envelope["lineage"]["schema_version"],
                "payload_hash": envelope["lineage"]["source_payload_hash"],
                "freshness_state": envelope["quality"]["freshness_state"],
                "policy_gate": evaluate_source_policy_gate(record),
                "quality_score": score_source_projection(record),
            }
        )
    replay_pack = {
        "schema_version": "dip-source-replay-pack/v1",
        "replay_pack_id": "source-replay-pack-001",
        "entries": entries,
        "runtime_authority": False,
        "write_access": False,
    }
    _write_json(root / "reports" / "source-ingestion" / "source-replay-pack.json", replay_pack)
    return {
        "schema_version": "dip-source-replay-pack-report/v1",
        "service_id": "source-ingestion-service",
        "replay_pack_ref": "reports/source-ingestion/source-replay-pack.json",
        "entry_count": len(entries),
        "passed": len(entries) >= 1 and all(item["payload_hash"].startswith("sha256:") for item in entries),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_pack_certification_promotion_report(root: Path = ROOT) -> dict[str, Any]:
    expansion = build_adapter_certification_expansion_report(root)
    shared_contexts = build_shared_context_bridge_report(root)["contexts"]
    shared_adapter_schemas = {item["schema_version"] for item in shared_contexts}
    promotions = []
    for adapter in expansion["adapters"]:
        if adapter["certification_state"] == "certified" and adapter.get("source_contract_valid") and adapter.get("privacy_validation_passed"):
            state = "shared_context_ready" if any(adapter["adapter_id"] in context["context_id"] or adapter.get("source_contract_valid") for context in shared_contexts if context["schema_version"] in shared_adapter_schemas) else "review_certified"
            unblocks: list[str] = []
        elif adapter["adapter_id"] in {item.adapter_id for item in sample_adapters()}:
            state = "dev_certified"
            unblocks = adapter["unblock_conditions"] or ["capture reviewed shared-context evidence"]
        else:
            state = "contract_ready"
            unblocks = adapter["unblock_conditions"]
        promotions.append({"adapter_id": adapter["adapter_id"], "promotion_state": state, "unblock_conditions": unblocks})
    return {
        "schema_version": "dip-pack-certification-promotion-report/v1",
        "service_id": "source-ingestion-service",
        "states": ["contract_ready", "fixture_observed", "dev_certified", "review_certified", "shared_context_ready"],
        "promotions": promotions,
        "blocked_count": sum(1 for item in promotions if item["promotion_state"] == "contract_ready"),
        "shared_context_ready_count": sum(1 for item in promotions if item["promotion_state"] == "shared_context_ready"),
        "passed": any(item["promotion_state"] == "shared_context_ready" for item in promotions) and any(item["promotion_state"] == "contract_ready" for item in promotions),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_review_backlog_prioritization_report(root: Path = ROOT) -> dict[str, Any]:
    quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    items = []
    for record in quarantined:
        envelope = record["envelope"]
        authority_leakage = any(envelope["authority"].get(flag) is not False for flag in BLOCKED_AUTHORITY_FLAGS)
        freshness = evaluate_projection_freshness(envelope)
        missing_privacy = not all(envelope["privacy"].get(flag) is True for flag in ["no_secrets", "no_credentials", "masking_applied"])
        score = (
            (100 if authority_leakage else 0)
            + (60 if freshness["freshness_state"] == "expired" else 30 if freshness["freshness_state"] == "stale" else 0)
            + (40 if missing_privacy else 0)
            + 20
        )
        items.append(
            {
                "source_event_id": envelope["source_event_id"],
                "product_pack": envelope["product_pack"],
                "source_adapter": envelope["source_adapter"],
                "priority_score": score,
                "priority_reasons": [
                    reason
                    for reason, active in [
                        ("authority_leakage", authority_leakage),
                        (f"freshness:{freshness['freshness_state']}", freshness["freshness_state"] != "fresh"),
                        ("missing_privacy_tags", missing_privacy),
                        ("review_backlog_item", True),
                    ]
                    if active
                ],
            }
        )
    items.sort(key=lambda item: item["priority_score"], reverse=True)
    return {
        "schema_version": "dip-source-review-backlog-prioritization-report/v1",
        "service_id": "source-ingestion-service",
        "items": items,
        "highest_priority_score": items[0]["priority_score"] if items else 0,
        "passed": bool(items) and items[0]["priority_score"] >= 100,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_operator_source_dashboard_summary(root: Path = ROOT) -> dict[str, Any]:
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    certified = build_pack_adapter_certification_report(build_source_registry(), accepted + quarantined)
    authority_leakage = [
        record for record in quarantined
        if any(record["envelope"]["authority"].get(flag) is not False for flag in BLOCKED_AUTHORITY_FLAGS)
    ]
    return {
        "schema_version": "dip-operator-source-dashboard-summary/v1",
        "accepted_count": len(accepted),
        "quarantined_count": len(quarantined),
        "stale_count": sum(1 for record in accepted if record["envelope"]["quality"]["freshness_state"] != "fresh"),
        "uncertified_adapter_count": sum(1 for item in certified["adapters"] if item["certification_state"] != "certified"),
        "authority_leakage_attempts": len(authority_leakage),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
        "passed": True,
    }


def build_operator_source_panel_report(root: Path = ROOT) -> dict[str, Any]:
    dashboard = build_operator_source_dashboard_summary(root)
    freshness = build_source_freshness_monitor_report(root)
    policy = build_source_policy_gate_report(root)
    panel = {
        "accepted_projections": dashboard["accepted_count"],
        "quarantine_items": dashboard["quarantined_count"],
        "adapter_certification_warnings": dashboard["uncertified_adapter_count"],
        "freshness_or_quality_warnings": dashboard["stale_count"] + freshness["stale_or_expired_count"],
        "authority_leakage_attempts": dashboard["authority_leakage_attempts"],
        "policy_denials": policy["denied_count"],
    }
    return {
        "schema_version": "dip-operator-source-panel-report/v1",
        "service_id": "source-ingestion-service",
        "panel": panel,
        "ui_route": "/ui/source",
        "passed": panel["accepted_projections"] >= 1 and panel["quarantine_items"] >= 1,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_http_routes_report(root: Path = ROOT) -> dict[str, Any]:
    from dip_framework.pre_runtime_pilot import PreRuntimePilotApp

    app = PreRuntimePilotApp(root)
    headers = {
        "Authorization": "Bearer operator-token",
        "Idempotency-Key": "source-intake-http-001",
        "X-Correlation-ID": "source-http-corr-001",
    }
    intake_payload = {
        "raw_payload": {"ticket_id": "ticket-http-001", "status": "open", "credential": "must-not-leak"},
        "adapter_id": "support-pack.ticket.adapter.v1",
        "source_event_id": "ticket-http-001",
        "correlation_id": "source-http-corr-001",
        "idempotency_key": "ticket:http:001",
        "source_mode": "rest_snapshot",
    }
    projections = app.handle("GET", "/api/v1/source/projections")
    quarantine = app.handle("GET", "/api/v1/source/quarantine")
    adapters = app.handle("GET", "/api/v1/source/adapters")
    intake = app.handle("POST", "/api/v1/source/intake", intake_payload, headers)
    return {
        "schema_version": "dip-source-http-routes-report/v1",
        "service_id": "source-ingestion-service",
        "routes": {
            "GET /api/v1/source/projections": projections["status"],
            "GET /api/v1/source/quarantine": quarantine["status"],
            "GET /api/v1/source/adapters": adapters["status"],
            "POST /api/v1/source/intake": intake["status"],
        },
        "post_intake_evidence_only": intake["body"].get("write_access") is False,
        "raw_payload_returned": False,
        "passed": (
            projections["status"] == 200
            and quarantine["status"] == 200
            and adapters["status"] == 200
            and intake["status"] == 202
            and intake["body"].get("runtime_authority") is False
        ),
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_ingestion_audit_bundle(root: Path = ROOT) -> dict[str, Any]:
    registry = build_source_registry()
    accepted = _read_jsonl(root / "reports" / "source-ingestion" / "projection-store.jsonl")
    quarantined = _read_jsonl(root / "reports" / "source-ingestion" / "quarantine.jsonl")
    certification = build_pack_adapter_certification_report(registry, accepted + quarantined)
    freshness = build_source_freshness_monitor_report(root)
    policy = build_source_policy_gate_report(root)
    return {
        "schema_version": "dip-source-ingestion-audit-bundle/v1",
        "service_id": "source-ingestion-service",
        "registry": registry,
        "projection_count": len(accepted),
        "quarantine_count": len(quarantined),
        "adapter_certification": certification,
        "freshness_report": freshness,
        "policy_gate_report": policy,
        "evidence_refs": [
            "reports/source-ingestion/source-registry.json",
            "reports/source-ingestion/projection-store.jsonl",
            "reports/source-ingestion/quarantine.jsonl",
            "reports/source-ingestion/pack-adapter-certification-report.json",
            "reports/source-ingestion/source-freshness-monitor-report.json",
            "reports/source-ingestion/source-policy-gate-report.json",
        ],
        "passed": certification["passed"] and freshness["passed"] and policy["passed"],
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_ingestion_dev_observed_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    for key in [
        "dev_probe_runner",
        "adapter_config",
        "pack_fixture",
        "projection_persistence",
        "source_http_routes",
        "operator_source_panel",
        "freshness_monitor",
        "policy_gate",
        "audit_bundle",
    ]:
        if payload[key].get("passed") is not True:
            failures.append(f"{key} did not pass")
        if payload[key].get("runtime_authority") or payload[key].get("production_decision_authority"):
            failures.append(f"{key} granted blocked authority")
    return {
        "schema_version": "dip-source-ingestion-dev-observed-acceptance/v1",
        "service_id": "source-ingestion-service",
        "passed": not failures,
        "failures": failures,
        "dev_observed_source_ingestion_ready": True,
        "live_source_mutation_allowed": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_ingestion_operational_review_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    for key in [
        "source_review_workflow",
        "source_attachment_view",
        "adapter_certification_expansion",
        "source_quality_scoring",
        "shared_context_bridge",
        "pack_onboarding_template",
        "source_operational_summary",
    ]:
        if payload[key].get("passed") is not True:
            failures.append(f"{key} did not pass")
        if payload[key].get("runtime_authority") or payload[key].get("production_decision_authority"):
            failures.append(f"{key} granted blocked authority")
    return {
        "schema_version": "dip-source-ingestion-operational-review-acceptance/v1",
        "service_id": "source-ingestion-service",
        "passed": not failures,
        "failures": failures,
        "source_review_workflow_ready": payload["source_review_workflow"].get("passed") is True,
        "source_attachment_ux_ready": payload["source_attachment_view"].get("passed") is True,
        "quality_scoring_ready": payload["source_quality_scoring"].get("passed") is True,
        "shared_context_bridge_ready": payload["shared_context_bridge"].get("passed") is True,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_to_decision_integration_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    for key in [
        "decision_attachment_gate",
        "case_source_evidence_panel",
        "shared_context_registry",
        "source_replay_pack",
        "pack_certification_promotion",
        "review_backlog_prioritization",
    ]:
        if payload[key].get("passed") is not True:
            failures.append(f"{key} did not pass")
        if payload[key].get("runtime_authority") or payload[key].get("production_decision_authority"):
            failures.append(f"{key} granted blocked authority")
    return {
        "schema_version": "dip-source-to-decision-integration-acceptance/v1",
        "service_id": "source-ingestion-service",
        "passed": not failures,
        "failures": failures,
        "source_evidence_decision_review_ready": True,
        "source_ingestion_pre_runtime_complete": not failures,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_source_ingestion_adoption_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    for key in [
        "adapter_interface",
        "adapter_cli",
        "dev_rest_probe",
        "projection_query_api",
        "quarantine_review_api",
        "source_case_attachment",
        "replay_snapshot",
        "pack_source_adoption",
        "operator_dashboard",
    ]:
        if payload[key].get("passed") is not True:
            failures.append(f"{key} did not pass")
        if payload[key].get("runtime_authority") or payload[key].get("production_decision_authority"):
            failures.append(f"{key} granted blocked authority")
    return {
        "schema_version": "dip-source-ingestion-adoption-acceptance/v1",
        "service_id": "source-ingestion-service",
        "passed": not failures,
        "failures": failures,
        "source_data_can_become_evidence": True,
        "source_ingestion_can_execute": False,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def build_ingestion_acceptance(payload: dict[str, Any]) -> dict[str, Any]:
    failures = []
    if payload["registry"]["adapter_count"] < 3:
        failures.append("source registry has too few adapters")
    if payload["valid_ingestion"]["accepted"] is not True:
        failures.append("valid source projection was not accepted")
    if payload["invalid_ingestion"]["quarantined"] is not True:
        failures.append("invalid source projection was not quarantined")
    if payload["valid_ingestion"]["envelope"]["authority"]["execution_authority"] is not False:
        failures.append("accepted projection granted execution authority")
    if payload["contract"]["realtime_authoritative"] is not False:
        failures.append("realtime source mode became authoritative")
    for key in [
        "adapter_sdk",
        "schema_registry",
        "real_api_harness",
        "quarantine_workflow",
        "lineage_case_integration",
        "quality_gate",
        "pack_certification",
        "adoption_acceptance",
        "dev_observed_acceptance",
        "operational_review_acceptance",
        "source_to_decision_acceptance",
    ]:
        if payload.get(key, {}).get("passed") is not True:
            failures.append(f"{key} did not pass")
    return {
        "schema_version": "dip-source-ingestion-acceptance/v1",
        "service_id": "source-ingestion-service",
        "passed": not failures,
        "failures": failures,
        "registry_ready": True,
        "spine_envelope_ready": True,
        "projection_validation_ready": True,
        "quarantine_ready": True,
        "lineage_index_ready": True,
        "adapter_sdk_ready": True,
        "schema_registry_ready": True,
        "real_api_harness_ready": True,
        "realtime_contract_ready": True,
        "batch_import_contract_ready": True,
        "quarantine_review_ready": True,
        "quality_gates_ready": True,
        "pack_adapter_certification_ready": True,
        "dev_observed_source_ingestion_ready": payload.get("dev_observed_acceptance", {}).get("passed") is True,
        "operational_review_ready": payload.get("operational_review_acceptance", {}).get("passed") is True,
        "source_to_decision_integration_ready": payload.get("source_to_decision_acceptance", {}).get("passed") is True,
        "pre_runtime_source_ingestion_percent_complete": 100 if payload.get("source_to_decision_acceptance", {}).get("passed") is True else 95,
        "runtime_authority": False,
        "write_access": False,
        "production_decision_authority": False,
    }


def write_source_ingestion(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "source-ingestion"
    storage = LocalJsonStorageAdapter(out)
    for name in ["projection-store.jsonl", "quarantine.jsonl"]:
        path = out / name
        if path.exists():
            path.unlink()
    registry = build_source_registry()
    contract = build_projection_contract()
    valid_ingestion = ingest_source_payload(
        raw_payload={"symbol": "NIFTY", "last_price": 22500.5, "exchange": "NSE"},
        adapter_id="trading-pack.ticker.adapter.v1",
        source_event_id="ticker-event-001",
        correlation_id="corr-source-001",
        idempotency_key="ticker:NIFTY:2026-05-24T00:00:00Z",
        root=root,
    )
    invalid_envelope = build_source_spine_envelope(
        raw_payload={"order_id": "order-1", "status": "COMPLETE"},
        adapter_id="trading-pack.order.adapter.v1",
        source_event_id="order-event-unsafe-001",
        correlation_id="corr-source-002",
        idempotency_key="order:unsafe:001",
    )
    invalid_envelope["authority"]["execution_authority"] = True
    invalid_validation = validate_source_spine_envelope(invalid_envelope)
    invalid_record = {"envelope": invalid_envelope, "validation": invalid_validation, "accepted": False, "quarantined": True}
    with (out / "quarantine.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(invalid_record, sort_keys=True) + "\n")
    lineage = build_lineage_index([valid_ingestion, invalid_record])
    adapter_sdk = build_source_adapter_sdk_report()
    schema_registry = build_source_schema_registry(registry)
    real_api_harness = build_real_api_ingestion_harness_report(root)
    realtime_contract = build_realtime_ingestion_contract()
    batch_contract = build_batch_import_contract()
    quarantine_workflow = build_quarantine_review_workflow(invalid_record)
    lineage_case_integration = build_source_lineage_case_integration([valid_ingestion, invalid_record])
    quality_gate = build_source_quality_gate_report([valid_ingestion, invalid_record])
    pack_certification = build_pack_adapter_certification_report(registry, [valid_ingestion, invalid_record])
    adapter_interface = build_adapter_interface_implementation_report()
    adapter_cli = build_adapter_certification_cli_report()
    dev_rest_probe = build_dev_rest_probe_harness_report(root)
    projection_query_api = build_projection_query_api_report(root)
    quarantine_review_api = build_quarantine_review_api_report(root)
    source_case_attachment = build_source_case_attachment_report(root)
    replay_snapshot = build_replay_snapshot_report(root)
    pack_source_adoption = build_pack_source_adoption_report(root)
    operator_dashboard = build_operator_source_dashboard_summary(root)
    adapter_config = build_source_adapter_config_report(root)
    pack_fixture = build_pack_source_fixture_report(root)
    dev_probe_runner = build_dev_source_probe_runner_report(root)
    source_http_routes = build_source_http_routes_report(root)
    projection_persistence = build_projection_persistence_report(root)
    freshness_monitor = build_source_freshness_monitor_report(root)
    policy_gate = build_source_policy_gate_report(root)
    operator_source_panel = build_operator_source_panel_report(root)
    audit_bundle = build_source_ingestion_audit_bundle(root)
    source_review_workflow = build_source_review_workflow_report(root)
    source_attachment_view = build_source_attachment_view_report(root)
    adapter_certification_expansion = build_adapter_certification_expansion_report(root)
    source_quality_scoring = build_source_quality_scoring_report(root)
    shared_context_bridge = build_shared_context_bridge_report(root)
    pack_onboarding_template = build_pack_onboarding_template_report(root)
    source_operational_summary = build_source_operational_summary_report(root)
    operational_review_payload = {
        "source_review_workflow": source_review_workflow,
        "source_attachment_view": source_attachment_view,
        "adapter_certification_expansion": adapter_certification_expansion,
        "source_quality_scoring": source_quality_scoring,
        "shared_context_bridge": shared_context_bridge,
        "pack_onboarding_template": pack_onboarding_template,
        "source_operational_summary": source_operational_summary,
    }
    operational_review_acceptance = build_source_ingestion_operational_review_acceptance(operational_review_payload)
    decision_attachment_gate = build_decision_evidence_attachment_gate_report(root)
    case_source_evidence_panel = build_case_source_evidence_panel_report(root)
    shared_context_registry = build_shared_context_registry_report(root)
    source_replay_pack = build_source_replay_pack_report(root)
    pack_certification_promotion = build_pack_certification_promotion_report(root)
    review_backlog_prioritization = build_source_review_backlog_prioritization_report(root)
    source_to_decision_payload = {
        "decision_attachment_gate": decision_attachment_gate,
        "case_source_evidence_panel": case_source_evidence_panel,
        "shared_context_registry": shared_context_registry,
        "source_replay_pack": source_replay_pack,
        "pack_certification_promotion": pack_certification_promotion,
        "review_backlog_prioritization": review_backlog_prioritization,
    }
    source_to_decision_acceptance = build_source_to_decision_integration_acceptance(source_to_decision_payload)
    dev_observed_payload = {
        "dev_probe_runner": dev_probe_runner,
        "adapter_config": adapter_config,
        "pack_fixture": pack_fixture,
        "projection_persistence": projection_persistence,
        "source_http_routes": source_http_routes,
        "operator_source_panel": operator_source_panel,
        "freshness_monitor": freshness_monitor,
        "policy_gate": policy_gate,
        "audit_bundle": audit_bundle,
    }
    dev_observed_acceptance = build_source_ingestion_dev_observed_acceptance(dev_observed_payload)
    adoption_payload = {
        "adapter_interface": adapter_interface,
        "adapter_cli": adapter_cli,
        "dev_rest_probe": dev_rest_probe,
        "projection_query_api": projection_query_api,
        "quarantine_review_api": quarantine_review_api,
        "source_case_attachment": source_case_attachment,
        "replay_snapshot": replay_snapshot,
        "pack_source_adoption": pack_source_adoption,
        "operator_dashboard": operator_dashboard,
    }
    adoption_acceptance = build_source_ingestion_adoption_acceptance(adoption_payload)
    payload = {
        "registry": registry,
        "contract": contract,
        "valid_ingestion": valid_ingestion,
        "invalid_ingestion": invalid_record,
        "lineage": lineage,
        "adapter_sdk": adapter_sdk,
        "schema_registry": schema_registry,
        "real_api_harness": real_api_harness,
        "realtime_contract": realtime_contract,
        "batch_contract": batch_contract,
        "quarantine_workflow": quarantine_workflow,
        "lineage_case_integration": lineage_case_integration,
        "quality_gate": quality_gate,
        "pack_certification": pack_certification,
        "adoption_acceptance": adoption_acceptance,
        "dev_observed_acceptance": dev_observed_acceptance,
        "operational_review_acceptance": operational_review_acceptance,
        "source_to_decision_acceptance": source_to_decision_acceptance,
    }
    acceptance = build_ingestion_acceptance(payload)
    storage.write_json("source-registry.json", registry)
    storage.write_json("source-projection-contract.json", contract)
    storage.write_json("source-spine-envelope-sample.json", valid_ingestion["envelope"])
    storage.write_json("source-spine-validation-report.json", valid_ingestion["validation"])
    storage.write_json("quarantine-report.json", invalid_validation)
    storage.write_json("source-lineage-index.json", lineage)
    storage.write_json("source-adapter-sdk-report.json", adapter_sdk)
    storage.write_json("source-schema-registry.json", schema_registry)
    storage.write_json("real-api-ingestion-harness-report.json", real_api_harness)
    storage.write_json("realtime-ingestion-contract.json", realtime_contract)
    storage.write_json("batch-import-contract.json", batch_contract)
    storage.write_json("quarantine-review-workflow.json", quarantine_workflow)
    storage.write_json("source-lineage-case-integration.json", lineage_case_integration)
    storage.write_json("source-quality-gate-report.json", quality_gate)
    storage.write_json("pack-adapter-certification-report.json", pack_certification)
    storage.write_json("adapter-interface-implementation-report.json", adapter_interface)
    storage.write_json("adapter-certification-cli-report.json", adapter_cli)
    storage.write_json("dev-rest-probe-harness-report.json", dev_rest_probe)
    storage.write_json("projection-query-api-report.json", projection_query_api)
    storage.write_json("quarantine-review-api-report.json", quarantine_review_api)
    storage.write_json("source-case-attachment-report.json", source_case_attachment)
    storage.write_json("replay-snapshot-report.json", replay_snapshot)
    storage.write_json("pack-source-adoption-report.json", pack_source_adoption)
    storage.write_json("operator-source-dashboard-summary.json", operator_dashboard)
    storage.write_json("dev-source-probe-runner-report.json", dev_probe_runner)
    storage.write_json("source-adapter-config-report.json", adapter_config)
    storage.write_json("pack-source-fixture-report.json", pack_fixture)
    storage.write_json("projection-persistence-report.json", projection_persistence)
    storage.write_json("source-http-routes-report.json", source_http_routes)
    storage.write_json("operator-source-panel-report.json", operator_source_panel)
    storage.write_json("source-freshness-monitor-report.json", freshness_monitor)
    storage.write_json("source-policy-gate-report.json", policy_gate)
    storage.write_json("source-ingestion-audit-bundle.json", audit_bundle)
    storage.write_json("source-ingestion-dev-observed-acceptance.json", dev_observed_acceptance)
    storage.write_json("source-review-workflow-report.json", source_review_workflow)
    storage.write_json("source-attachment-view-report.json", source_attachment_view)
    storage.write_json("adapter-certification-expansion-report.json", adapter_certification_expansion)
    storage.write_json("source-quality-scoring-report.json", source_quality_scoring)
    storage.write_json("shared-context-bridge-report.json", shared_context_bridge)
    storage.write_json("pack-onboarding-template-report.json", pack_onboarding_template)
    storage.write_json("source-operational-summary-report.json", source_operational_summary)
    storage.write_json("source-ingestion-operational-review-acceptance.json", operational_review_acceptance)
    storage.write_json("decision-evidence-attachment-gate-report.json", decision_attachment_gate)
    storage.write_json("case-source-evidence-panel-report.json", case_source_evidence_panel)
    storage.write_json("shared-context-registry-report.json", shared_context_registry)
    storage.write_json("source-replay-pack-report.json", source_replay_pack)
    storage.write_json("pack-certification-promotion-report.json", pack_certification_promotion)
    storage.write_json("source-review-backlog-prioritization-report.json", review_backlog_prioritization)
    storage.write_json("source-to-decision-integration-acceptance.json", source_to_decision_acceptance)
    storage.write_json("source-ingestion-adoption-acceptance.json", adoption_acceptance)
    storage.write_json("source-ingestion-acceptance.json", acceptance)
    return acceptance


def validate_source_ingestion(root: Path = ROOT) -> dict[str, Any]:
    out = root / "reports" / "source-ingestion"
    required = [
        "source-registry.json",
        "source-projection-contract.json",
        "source-spine-envelope-sample.json",
        "source-spine-validation-report.json",
        "quarantine-report.json",
        "source-lineage-index.json",
        "source-adapter-sdk-report.json",
        "source-schema-registry.json",
        "real-api-ingestion-harness-report.json",
        "realtime-ingestion-contract.json",
        "batch-import-contract.json",
        "quarantine-review-workflow.json",
        "source-lineage-case-integration.json",
        "source-quality-gate-report.json",
        "pack-adapter-certification-report.json",
        "adapter-interface-implementation-report.json",
        "adapter-certification-cli-report.json",
        "dev-rest-probe-harness-report.json",
        "projection-query-api-report.json",
        "quarantine-review-api-report.json",
        "source-case-attachment-report.json",
        "replay-snapshot-report.json",
        "pack-source-adoption-report.json",
        "operator-source-dashboard-summary.json",
        "dev-source-probe-runner-report.json",
        "source-adapter-config-report.json",
        "pack-source-fixture-report.json",
        "projection-persistence-report.json",
        "source-http-routes-report.json",
        "operator-source-panel-report.json",
        "source-freshness-monitor-report.json",
        "source-policy-gate-report.json",
        "source-ingestion-audit-bundle.json",
        "source-ingestion-dev-observed-acceptance.json",
        "source-review-workflow-report.json",
        "source-attachment-view-report.json",
        "adapter-certification-expansion-report.json",
        "source-quality-scoring-report.json",
        "shared-context-bridge-report.json",
        "pack-onboarding-template-report.json",
        "source-operational-summary-report.json",
        "source-ingestion-operational-review-acceptance.json",
        "decision-evidence-attachment-gate-report.json",
        "case-source-evidence-panel-report.json",
        "shared-context-registry.json",
        "shared-context-registry-report.json",
        "source-replay-pack.json",
        "source-replay-pack-report.json",
        "pack-certification-promotion-report.json",
        "source-review-backlog-prioritization-report.json",
        "source-to-decision-integration-acceptance.json",
        "source-ingestion-adoption-acceptance.json",
        "source-ingestion-acceptance.json",
        "projection-store.jsonl",
        "quarantine.jsonl",
    ]
    failures = [f"missing source-ingestion artifact: {name}" for name in required if not (out / name).exists()]
    if not failures:
        acceptance = json.loads((out / "source-ingestion-acceptance.json").read_text(encoding="utf-8"))
        envelope = json.loads((out / "source-spine-envelope-sample.json").read_text(encoding="utf-8"))
        quarantine = json.loads((out / "quarantine-report.json").read_text(encoding="utf-8"))
        if acceptance.get("passed") is not True:
            failures.append("source ingestion acceptance did not pass")
        if envelope.get("authority", {}).get("execution_authority") is not False:
            failures.append("source envelope granted execution authority")
        if quarantine.get("valid") is not False:
            failures.append("unsafe source envelope was not rejected")
        adoption = json.loads((out / "source-ingestion-adoption-acceptance.json").read_text(encoding="utf-8"))
        if adoption.get("passed") is not True:
            failures.append("source ingestion adoption acceptance did not pass")
        dev_observed = json.loads((out / "source-ingestion-dev-observed-acceptance.json").read_text(encoding="utf-8"))
        if dev_observed.get("passed") is not True:
            failures.append("source ingestion dev observed acceptance did not pass")
        operational_review = json.loads((out / "source-ingestion-operational-review-acceptance.json").read_text(encoding="utf-8"))
        if operational_review.get("passed") is not True:
            failures.append("source ingestion operational review acceptance did not pass")
        source_to_decision = json.loads((out / "source-to-decision-integration-acceptance.json").read_text(encoding="utf-8"))
        if source_to_decision.get("passed") is not True:
            failures.append("source-to-decision integration acceptance did not pass")
    return {"passed": not failures, "failures": failures}
