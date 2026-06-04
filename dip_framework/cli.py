"""CLI for the DIP pre-runtime trust loop."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dip_framework.case_review_platform import validate_case_review_platform, write_case_review_platform
from dip_framework.capability_pack_registry import validate_capability_pack_registry, write_capability_pack_registry
from dip_framework.contracts import ROOT, validate_default_examples, validate_file
from dip_framework.final_certification import validate_pilot_certification, write_pilot_certification
from dip_framework.governance_identity import validate_governance_identity, write_governance_identity
from dip_framework.pre_runtime_pilot import validate_pre_runtime_pilot, write_pre_runtime_pilot
from dip_framework.production_readiness import validate_production_readiness, write_production_readiness
from dip_framework.product_plan import validate_product_plan, write_product_plan
from dip_framework.review_mvp import run_review_mvp, validate_review_mvp
from dip_framework.review_workspace import write_review_workspace
from dip_framework.local_api import run_server, write_local_api_evidence
from dip_framework.service_foundation import validate_service_foundation, write_service_foundation
from dip_framework.source_ingestion import build_adapter_certification_cli_report, validate_source_ingestion, write_source_ingestion
from dip_framework.trust_loop import write_trust_loop
from dip_framework.v02 import write_v0_2_evidence


def print_json(payload: dict) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def validate(args: argparse.Namespace) -> int:
    result = validate_default_examples(ROOT)
    if args.json:
        print_json(result)
    else:
        print(f"validation_passed={result['passed']}")
        print(f"passed={result['passed_count']}/{result['record_count']}")
    return 0 if result["passed"] else 1


def validate_one(args: argparse.Namespace) -> int:
    result = validate_file(args.kind, Path(args.path))
    if args.json:
        print_json(result)
    else:
        print(f"{args.kind}_valid={result['passed']}")
    return 0 if result["passed"] else 1


def trust_loop(args: argparse.Namespace) -> int:
    out = Path(args.out)
    result = write_trust_loop(out, ROOT)
    if args.json:
        print_json(
            {
                "trust_loop_complete": result["acceptance"]["trust_loop_complete"],
                "runtime_execution_requested": result["trust_loop_run"]["runtime_execution_requested"],
                "out": str(out),
            }
        )
    else:
        print(f"wrote={out}")
        print(f"trust_loop_complete={result['acceptance']['trust_loop_complete']}")
        print(f"runtime_execution_requested={result['trust_loop_run']['runtime_execution_requested']}")
    return 0 if result["acceptance"]["trust_loop_complete"] else 1


def release_pack(args: argparse.Namespace) -> int:
    result = write_v0_2_evidence(ROOT, ROOT / "reports" / "trust-loop", args.version, args.source_commit)
    if args.json:
        print_json(result["release"])
    else:
        print(f"release_version={result['release']['release_version']}")
        print(f"release_acceptance_passed={result['release']['release_acceptance_passed']}")
        print(f"runtime_integration_authorized={result['release']['runtime_integration_authorized']}")
    return 0 if result["release"]["release_acceptance_passed"] else 1


def product_plan(args: argparse.Namespace) -> int:
    acceptance = write_product_plan(ROOT)
    validation = validate_product_plan(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"product_plan_passed={validation['passed']}")
        print(f"service_count={acceptance['service_count']}")
        print(f"completed_steps={len(acceptance['completed_steps'])}")
    return 0 if validation["passed"] else 1


def review_mvp(args: argparse.Namespace) -> int:
    acceptance = run_review_mvp(ROOT)
    api_acceptance = write_local_api_evidence(ROOT)
    workspace = write_review_workspace(ROOT / "reports" / "review-mvp" / "review-workspace.html")
    validation = validate_review_mvp(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "api_acceptance": api_acceptance, "validation": validation, "workspace": str(workspace)})
    else:
        print(f"review_mvp_passed={validation['passed']}")
        print(f"local_api_passed={api_acceptance['passed']}")
        print(f"preflight_decision={acceptance['preflight_decision']}")
        print(f"simulation_case_count={acceptance['simulation_case_count']}")
        print(f"changed_outcome_count={acceptance['changed_outcome_count']}")
        print(f"workspace={workspace}")
    return 0 if validation["passed"] else 1


def service_foundation(args: argparse.Namespace) -> int:
    readiness = write_service_foundation(ROOT)
    validation = validate_service_foundation(ROOT)
    if args.json:
        print_json({"readiness": readiness, "validation": validation})
    else:
        print(f"service_foundation_passed={validation['passed']}")
        print(f"service_surface={readiness['service_surface']}")
        print(f"openapi_contract_ready={readiness['openapi_contract_ready']}")
        print(f"runtime_authority={readiness['runtime_authority']}")
    return 0 if validation["passed"] else 1


def case_review_platform(args: argparse.Namespace) -> int:
    acceptance = write_case_review_platform(ROOT)
    validation = validate_case_review_platform(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"case_review_platform_passed={validation['passed']}")
        print(f"case_store_ready={acceptance['case_store_ready']}")
        print(f"review_queue_ready={acceptance['review_queue_ready']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
    return 0 if validation["passed"] else 1


def governance_identity(args: argparse.Namespace) -> int:
    acceptance = write_governance_identity(ROOT)
    validation = validate_governance_identity(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"governance_identity_passed={validation['passed']}")
        print(f"identity_contract_ready={acceptance['identity_contract_ready']}")
        print(f"policy_gates_ready={acceptance['policy_gates_ready']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
    return 0 if validation["passed"] else 1


def capability_pack_registry(args: argparse.Namespace) -> int:
    acceptance = write_capability_pack_registry(ROOT)
    validation = validate_capability_pack_registry(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"capability_pack_registry_passed={validation['passed']}")
        print(f"capability_registry_ready={acceptance['capability_registry_ready']}")
        print(f"compatibility_checks_ready={acceptance['compatibility_checks_ready']}")
        print(f"marketplace_execution_authority={acceptance['marketplace_execution_authority']}")
    return 0 if validation["passed"] else 1


def production_readiness(args: argparse.Namespace) -> int:
    acceptance = write_production_readiness(ROOT)
    validation = validate_production_readiness(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"production_readiness_passed={validation['passed']}")
        print(f"database_adapter_contract_ready={acceptance['database_adapter_contract_ready']}")
        print(f"production_ready={acceptance['production_ready']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
    return 0 if validation["passed"] else 1


def pre_runtime_pilot(args: argparse.Namespace) -> int:
    acceptance = write_pre_runtime_pilot(ROOT)
    validation = validate_pre_runtime_pilot(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"pre_runtime_pilot_passed={validation['passed']}")
        print(f"percent_complete={acceptance['percent_complete']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
        print(f"production_decision_authority={acceptance['production_decision_authority']}")
    return 0 if validation["passed"] else 1


def pilot_certification(args: argparse.Namespace) -> int:
    acceptance = write_pilot_certification(ROOT)
    validation = validate_pilot_certification(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"pilot_certification_passed={validation['passed']}")
        print(f"percent_complete={acceptance['percent_complete']}")
        print(f"certification_state={acceptance['certification_state']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
        print(f"production_decision_authority={acceptance['production_decision_authority']}")
    return 0 if validation["passed"] else 1


def source_ingestion(args: argparse.Namespace) -> int:
    acceptance = write_source_ingestion(ROOT)
    validation = validate_source_ingestion(ROOT)
    if args.json:
        print_json({"acceptance": acceptance, "validation": validation})
    else:
        print(f"source_ingestion_passed={validation['passed']}")
        print(f"registry_ready={acceptance['registry_ready']}")
        print(f"quarantine_ready={acceptance['quarantine_ready']}")
        print(f"runtime_authority={acceptance['runtime_authority']}")
    return 0 if validation["passed"] else 1


def source_adapter_certify(args: argparse.Namespace) -> int:
    result = build_adapter_certification_cli_report(args.adapter_id)
    if args.json:
        print_json(result)
    else:
        print(f"source_adapter_certify_passed={result['passed']}")
        print(f"adapter_id={result['adapter_id']}")
        print(f"runtime_authority={result['runtime_authority']}")
    return 0 if result["passed"] else 1


def serve(args: argparse.Namespace) -> int:
    print(f"serving=http://{args.host}:{args.port}")
    run_server(args.host, args.port)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Validate all bundled examples.")
    validate_parser.add_argument("--json", action="store_true")
    validate_parser.set_defaults(func=validate)

    validate_one_parser = subparsers.add_parser("validate-file", help="Validate one file by kind.")
    validate_one_parser.add_argument("kind", choices=[
        "decision_spec",
        "capability_registry",
        "policy_definitions",
        "preflight",
        "simulation",
        "decision_diff",
        "approval",
        "identity_rbac_registry",
        "repository_governance_policy",
        "release_lifecycle_policy",
        "external_identity_evidence",
        "durable_evidence_store_policy",
        "solo_maintainer_governance_exception",
        "schema_stability_policy",
        "external_approval_boundary",
        "external_approval_adapter",
        "durable_case_store_adapter",
        "shared_context_contract",
        "case_evidence",
        "replay",
        "api_resource_model",
        "product_pack_registry",
        "shared_service_certification",
        "ml_shared_capability_inventory",
        "adapter_evidence_contract",
        "governance_store_contract",
        "runtime_authority_blocked_model",
        "shared_capability_certification_states",
        "product_pack_contracts",
        "rest_api_contracts",
        "event_recovery_contract",
        "certification_evidence_packs",
        "product_pack_admission",
        "openapi_skeleton",
        "event_recovery_fixtures",
        "governance_store_logical_schema",
        "canonical_openapi_contract",
        "product_pack_contract_kit",
        "adapter_evidence_contract_kit",
        "governance_store_logical_api",
        "event_recovery_contract_v2",
        "shared_capability_certification_workflow",
        "runtime_authority_gate_contract",
        "cost_usage_evidence_contract",
        "shared_context_semantic_projection_contract",
        "product_pack_developer_kit",
        "contract_compatibility_versioning",
        "policy_test_pack_framework",
        "product_pack_cli_scaffold_contract",
        "case_evidence_query_contract",
        "governance_dashboard_data_contract",
        "product_pack_authoring_ux_contract",
        "governance_review_queue_contract",
        "capability_lineage_explorer_contract",
        "replay_workspace_contract",
        "v40_usability_acceptance_pack_contract",
        "evidence_retention_legal_hold_contract",
        "tenant_workspace_boundary_contract",
        "entitlement_usage_gate_contract",
        "integration_certification_ux_contract",
        "platform_operator_readiness_pack_contract",
    ])
    validate_one_parser.add_argument("path")
    validate_one_parser.add_argument("--json", action="store_true")
    validate_one_parser.set_defaults(func=validate_one)

    trust_loop_parser = subparsers.add_parser("trust-loop", help="Write pre-runtime trust-loop evidence.")
    trust_loop_parser.add_argument("--out", default="reports/trust-loop")
    trust_loop_parser.add_argument("--json", action="store_true")
    trust_loop_parser.set_defaults(func=trust_loop)

    release_parser = subparsers.add_parser("release-pack", help="Write DIP release acceptance evidence.")
    release_parser.add_argument("--version", default="v50.0.0-pre")
    release_parser.add_argument("--source-commit", default="local-validation")
    release_parser.add_argument("--json", action="store_true")
    release_parser.set_defaults(func=release_pack)

    product_plan_parser = subparsers.add_parser("product-plan", help="Write standalone product-plan evidence.")
    product_plan_parser.add_argument("--json", action="store_true")
    product_plan_parser.set_defaults(func=product_plan)

    review_mvp_parser = subparsers.add_parser("review-mvp", help="Write review queue MVP evidence.")
    review_mvp_parser.add_argument("--json", action="store_true")
    review_mvp_parser.set_defaults(func=review_mvp)

    service_foundation_parser = subparsers.add_parser("service-foundation", help="Write Iteration A service-foundation evidence.")
    service_foundation_parser.add_argument("--json", action="store_true")
    service_foundation_parser.set_defaults(func=service_foundation)

    case_review_parser = subparsers.add_parser("case-review-platform", help="Write Iteration B case/review platform evidence.")
    case_review_parser.add_argument("--json", action="store_true")
    case_review_parser.set_defaults(func=case_review_platform)

    governance_identity_parser = subparsers.add_parser("governance-identity", help="Write Iteration C governance/identity evidence.")
    governance_identity_parser.add_argument("--json", action="store_true")
    governance_identity_parser.set_defaults(func=governance_identity)

    capability_pack_parser = subparsers.add_parser("capability-pack-registry", help="Write Iteration D capability/product-pack evidence.")
    capability_pack_parser.add_argument("--json", action="store_true")
    capability_pack_parser.set_defaults(func=capability_pack_registry)

    production_readiness_parser = subparsers.add_parser("production-readiness", help="Write Iteration E production-readiness evidence.")
    production_readiness_parser.add_argument("--json", action="store_true")
    production_readiness_parser.set_defaults(func=production_readiness)

    pre_runtime_pilot_parser = subparsers.add_parser("pre-runtime-pilot", help="Write pre-runtime pilot platform evidence.")
    pre_runtime_pilot_parser.add_argument("--json", action="store_true")
    pre_runtime_pilot_parser.set_defaults(func=pre_runtime_pilot)

    pilot_certification_parser = subparsers.add_parser("pilot-certification", help="Write 100 percent pre-runtime pilot certification evidence.")
    pilot_certification_parser.add_argument("--json", action="store_true")
    pilot_certification_parser.set_defaults(func=pilot_certification)

    source_ingestion_parser = subparsers.add_parser("source-ingestion", help="Write governed source-ingestion evidence.")
    source_ingestion_parser.add_argument("--json", action="store_true")
    source_ingestion_parser.set_defaults(func=source_ingestion)

    source_adapter_parser = subparsers.add_parser("source-adapter-certify", help="Certify one governed source adapter.")
    source_adapter_parser.add_argument("--adapter-id", default="trading-pack.ticker.adapter.v1")
    source_adapter_parser.add_argument("--json", action="store_true")
    source_adapter_parser.set_defaults(func=source_adapter_certify)

    serve_parser = subparsers.add_parser("serve", help="Run local dependency-free DIP API.")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8765)
    serve_parser.set_defaults(func=serve)

    args = parser.parse_args()
    return args.func(args)
