"""Append-only file-backed case evidence store."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from dip_framework.schemas import EVIDENCE_CLASSIFICATIONS


class CaseStoreError(ValueError):
    """Raised when case-store invariants are violated."""


def payload_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class JsonlCaseStore:
    """Minimal append-only JSONL store for case events."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append_event(self, event: dict[str, Any]) -> dict[str, Any]:
        if event.get("delete_authority") or event.get("runtime_authority"):
            raise CaseStoreError("case events cannot grant delete or runtime authority")
        for field_name in ["event_id", "case_id", "event_type", "classification", "summary"]:
            if field_name not in event:
                raise CaseStoreError(f"case event missing {field_name}")
        if event["classification"] not in EVIDENCE_CLASSIFICATIONS:
            raise CaseStoreError(f"unknown evidence classification: {event['classification']}")
        existing_ids = {item["event_id"] for item in self.read_all()}
        if event["event_id"] in existing_ids:
            raise CaseStoreError(f"duplicate event_id: {event['event_id']}")
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, sort_keys=True) + "\n")
        return event

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        records = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
        return records

    def read_case(self, case_id: str) -> list[dict[str, Any]]:
        return [event for event in self.read_all() if event.get("case_id") == case_id]

    def manifest(self, case_id: str) -> dict[str, Any]:
        events = self.read_case(case_id)
        manifest = {
            "schema_version": "dip-case-store-manifest/v1",
            "case_id": case_id,
            "append_only": True,
            "delete_authority": False,
            "runtime_authority": False,
            "event_count": len(events),
            "event_hashes": [payload_hash(event) for event in events],
        }
        manifest["manifest_hash"] = payload_hash(manifest)
        return manifest

    def delete_event(self, _event_id: str) -> None:
        raise CaseStoreError("delete is not supported by the append-only case store")

    def mutate_event(self, _event_id: str, _patch: dict[str, Any]) -> None:
        raise CaseStoreError("mutation is not supported by the append-only case store")


def verify_manifest(store: JsonlCaseStore, manifest: dict[str, Any]) -> bool:
    if manifest.get("delete_authority") or manifest.get("runtime_authority"):
        return False
    rebuilt = store.manifest(str(manifest["case_id"]))
    return rebuilt == manifest
