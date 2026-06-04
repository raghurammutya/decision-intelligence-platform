"""Decision output diff helpers."""

from __future__ import annotations

from typing import Any


def compute_decision_diff(
    *,
    decision_id: str,
    baseline_outputs: list[dict[str, Any]],
    proposed_outputs: list[dict[str, Any]],
) -> dict[str, Any]:
    baseline_by_case = {item.get("case_id"): item for item in baseline_outputs}
    proposed_by_case = {item.get("case_id"): item for item in proposed_outputs}
    changed = []
    for case_id in sorted(set(baseline_by_case) | set(proposed_by_case)):
        before = baseline_by_case.get(case_id, {})
        after = proposed_by_case.get(case_id, {})
        if before.get("result") != after.get("result"):
            changed.append(
                {
                    "case_id": case_id,
                    "from_result": before.get("result"),
                    "to_result": after.get("result"),
                }
            )
    return {
        "schema_version": "dip-decision-diff/v1",
        "decision_id": decision_id,
        "changed_outcome_count": len(changed),
        "changed_outcomes": changed,
        "runtime_authority": False,
        "write_access": False,
        "side_effects_executed": False,
    }
