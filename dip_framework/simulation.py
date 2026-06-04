"""No-side-effect simulation helpers."""

from __future__ import annotations

from typing import Any


def dry_run_decision(decision: dict[str, Any], cases: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": "dip-simulation-result/v1",
        "decision_id": decision.get("decision_id"),
        "case_count": len(cases),
        "side_effects_executed": False,
        "runtime_authority": False,
        "outputs": [
            {
                "case_id": case.get("case_id"),
                "result": "review_required",
                "reason": "first wedge is pre-runtime and approval-gated",
            }
            for case in cases
        ],
    }
