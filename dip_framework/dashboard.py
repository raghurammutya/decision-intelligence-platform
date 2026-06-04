"""Operator dashboard generation from the fixture-backed Product API."""

from __future__ import annotations

import html
from pathlib import Path

from dip_framework.product_api import build_operator_snapshot, get_blocked_claims, get_review_mvp_summary, list_services


def render_operator_dashboard() -> str:
    snapshot = build_operator_snapshot()
    services = list_services()["items"]
    blocked_claims = get_blocked_claims()["items"]
    review_mvp = get_review_mvp_summary()
    service_rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(service['service_id'])}</td>"
        f"<td>{html.escape(service['layer'])}</td>"
        f"<td>{html.escape(service['parallel_lane'])}</td>"
        f"<td>{html.escape(', '.join(service['blocked_authority']))}</td>"
        "</tr>"
        for service in services
    )
    blocked_items = "\n".join(f"<li>{html.escape(claim)}</li>" for claim in blocked_claims)
    return f"""<!doctype html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\">
  <title>DIP Operator Trust Surface</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #17202a; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border: 1px solid #d5d8dc; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #eef2f7; }}
    .status {{ font-weight: 700; color: #146c2e; }}
  </style>
</head>
<body>
  <h1>DIP Operator Trust Surface</h1>
  <p class=\"status\">Runtime authority: {str(snapshot['runtime_authority']).lower()}</p>
  <p>Services: {snapshot['service_count']} | Review items: {snapshot['review_queue_count']} | Capability nodes: {snapshot['capability_node_count']}</p>
  <h2>Review Queue MVP</h2>
  <p>Available: {str(review_mvp['available']).lower()} | Acceptance: {str(review_mvp['acceptance_passed']).lower()} | Preflight: {html.escape(str(review_mvp['preflight_decision']))}</p>
  <p>Simulation cases: {review_mvp['simulation_case_count']} | Changed outcomes: {review_mvp['changed_outcome_count']} | Approval: {html.escape(str(review_mvp['approval_decision']))}</p>
  <h2>Blocked Claims</h2>
  <ul>{blocked_items}</ul>
  <h2>Services</h2>
  <table>
    <thead><tr><th>Service</th><th>Layer</th><th>Lane</th><th>Blocked Authority</th></tr></thead>
    <tbody>{service_rows}</tbody>
  </table>
</body>
</html>
"""


def write_operator_dashboard(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_operator_dashboard(), encoding="utf-8")
    return path
