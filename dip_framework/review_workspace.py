"""Static review workspace HTML for local operator use."""

from __future__ import annotations

import html
import json
from pathlib import Path

from dip_framework.contracts import ROOT
from dip_framework.local_api import write_local_api_evidence


def render_review_workspace(root: Path = ROOT) -> str:
    write_local_api_evidence(root)
    out = root / "reports" / "review-mvp"
    snapshot = json.loads((out / "api-snapshot.json").read_text(encoding="utf-8"))
    acceptance = json.loads((out / "acceptance.json").read_text(encoding="utf-8"))
    api_acceptance = json.loads((out / "api-acceptance.json").read_text(encoding="utf-8"))
    case_manifest = snapshot["intake_result"]["case_manifest"]
    blocked = snapshot["blocked_claims"]["items"]
    blocked_items = "\n".join(f"<li>{html.escape(item)}</li>" for item in blocked)
    trust_summary = snapshot["trust_summary"]["items"]
    trust_items = "\n".join(f"<li>{html.escape(item)}</li>" for item in trust_summary)
    unblock_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(item['claim'])}</td>"
        f"<td>{html.escape(item['severity'])}</td>"
        f"<td>{html.escape(item['reason'])}</td>"
        f"<td>{html.escape(item['unblock_condition'])}</td>"
        "</tr>"
        for item in snapshot["blocked_claim_unblock_report"]["items"]
    )
    replay = snapshot["replay_readiness"]
    replay_attempt = snapshot["replay_attempt_record"]
    evidence_bundle = snapshot["evidence_bundle"]
    lineage = snapshot["case_lineage_graph"]
    filters = snapshot["case_filter_report"]
    diff_summary = snapshot["decision_diff_summary"]
    sla = snapshot["review_sla_report"]
    case_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(case['case_id'])}</td>"
        f"<td>{html.escape(case['state'])}</td>"
        f"<td>{html.escape(case['severity'])}</td>"
        f"<td>{html.escape(case['sla_status'])}</td>"
        f"<td>{html.escape(case['required_action'])}</td>"
        f"<td>{case['event_count']}</td>"
        "</tr>"
        for case in snapshot["cases"]["items"]
    )
    queue_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(item['case_id'])}</td>"
        f"<td>{html.escape(item['state'])}</td>"
        f"<td>{html.escape(item['severity'])}</td>"
        f"<td>{html.escape(item['assignee'])}</td>"
        f"<td>{html.escape(item['sla_status'])}</td>"
        f"<td>{html.escape(item['required_action'])}</td>"
        "</tr>"
        for item in snapshot["review_queue_contract"]["items"]
    )
    events = [
        json.loads(line)
        for line in (out / "case-events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    timeline_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(event['event_id'])}</td>"
        f"<td>{html.escape(event['event_type'])}</td>"
        f"<td>{html.escape(event['classification'])}</td>"
        f"<td>{html.escape(event['summary'])}</td>"
        "</tr>"
        for event in events
    )
    lineage_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(edge['from'])}</td>"
        f"<td>{html.escape(edge['relationship'])}</td>"
        f"<td>{html.escape(edge['to'])}</td>"
        "</tr>"
        for edge in lineage["edges"]
    )
    return f"""<!doctype html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\">
  <title>DIP Review Workspace</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #17202a; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 12px; }}
    th, td {{ border: 1px solid #d5d8dc; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #eef2f7; }}
    .status {{ font-weight: 700; color: #146c2e; }}
  </style>
</head>
<body>
  <h1>DIP Review Workspace</h1>
  <p class=\"status\">Review acceptance: {str(acceptance['passed']).lower()} | API acceptance: {str(api_acceptance['passed']).lower()}</p>
  <p>Runtime authority: false | Write access: false | Production decision authority: false</p>
  <h2>Decision Review</h2>
  <p>Preflight: {html.escape(str(snapshot['review_mvp']['preflight_decision']))}</p>
  <p>Simulation cases: {snapshot['review_mvp']['simulation_case_count']} | Changed outcomes: {snapshot['review_mvp']['changed_outcome_count']}</p>
  <p>Local intake case: {html.escape(snapshot['intake_result']['case_id'])} | Manifest events: {case_manifest['event_count']}</p>
  <p>Review action: {html.escape(snapshot['review_action_result']['decision'])} | Blocked intake state: {html.escape(snapshot['blocked_intake_result']['state'])}</p>
  <h2>Review Workflow</h2>
  <p>Request changes: {html.escape(snapshot['changes_action_result']['state'])} | Assignment: {html.escape(snapshot['assignment_action_result']['state'])} | Expired review auto-approval: {str(sla['expired_reviews_auto_approve']).lower()}</p>
  <table>
    <thead><tr><th>Case</th><th>State</th><th>Severity</th><th>Assignee</th><th>SLA</th><th>Required Action</th></tr></thead>
    <tbody>{queue_rows}</tbody>
  </table>
  <h2>Decision Diff Summary</h2>
  <p>Policy impact: {html.escape(diff_summary['policy_impact'])} | Approval impact: {html.escape(diff_summary['approval_impact'])} | Cost impact: {html.escape(diff_summary['cost_impact'])}</p>
  <p>Risk changed: {str(diff_summary['risk_changed']).lower()} | Capability dependency impact: {html.escape(diff_summary['capability_dependency_impact'])}</p>
  <h2>Trust Summary</h2>
  <ul>{trust_items}</ul>
  <p>State transition valid: {str(snapshot['state_transition_report']['valid']).lower()} | Runtime state present: {str(snapshot['state_transition_report']['runtime_state_present']).lower()}</p>
  <h2>Replay Readiness</h2>
  <p>Replay ready: {str(replay['replay_ready']).lower()} | Deterministic runtime replay enabled: {str(replay['deterministic_runtime_replay_enabled']).lower()}</p>
  <p>Policy version: {html.escape(str(replay['required_refs']['policy_version']))} | Simulation input set: {html.escape(str(replay['required_refs']['simulation_input_set']))}</p>
  <h2>Case Investigation</h2>
  <p>Investigation case: {html.escape(snapshot['case_investigation_contract']['case_id'])} | Evidence events: {len(snapshot['case_investigation_contract']['views']['evidence_timeline'])} | Review actions: {len(snapshot['case_investigation_contract']['views']['review_actions'])}</p>
  <h2>Replay Attempt</h2>
  <p>Replay final state: {html.escape(replay_attempt['final_state'])} | Executes anything: {str(replay_attempt['executes_anything']).lower()} | Runtime replay enabled: {str(replay_attempt['deterministic_runtime_replay_enabled']).lower()}</p>
  <h2>Evidence Bundle</h2>
  <p>Bundle case: {html.escape(evidence_bundle['case_id'])} | Events: {len(evidence_bundle['case_events'])} | Manifest events: {evidence_bundle['case_manifest']['event_count']}</p>
  <h2>Lineage Graph</h2>
  <table>
    <thead><tr><th>From</th><th>Relationship</th><th>To</th></tr></thead>
    <tbody>{lineage_rows}</tbody>
  </table>
  <h2>Filtered Queue Summary</h2>
  <p>Filter count: {filters['count']} | Filters: {html.escape(json.dumps(filters['filters'], sort_keys=True))}</p>
  <h2>Cases</h2>
  <table>
    <thead><tr><th>Case</th><th>State</th><th>Severity</th><th>SLA</th><th>Required Action</th><th>Events</th></tr></thead>
    <tbody>{case_rows}</tbody>
  </table>
  <h2>Blocked Claims</h2>
  <ul>{blocked_items}</ul>
  <h2>Unblock Conditions</h2>
  <table>
    <thead><tr><th>Claim</th><th>Severity</th><th>Reason</th><th>Unblock Condition</th></tr></thead>
    <tbody>{unblock_rows}</tbody>
  </table>
  <h2>Case Timeline</h2>
  <table>
    <thead><tr><th>Event</th><th>Type</th><th>Classification</th><th>Summary</th></tr></thead>
    <tbody>{timeline_rows}</tbody>
  </table>
</body>
</html>
"""


def write_review_workspace(path: Path = ROOT / "reports" / "review-mvp" / "review-workspace.html") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_review_workspace(ROOT), encoding="utf-8")
    return path
