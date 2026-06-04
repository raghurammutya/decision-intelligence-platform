# Standalone DIP Product Plan

Date: 2026-05-24

This repository is the standalone Decision Intelligence Platform implementation.
It uses EDI-style executable evidence to keep product, architecture, and
governance aligned.

## Eight-Step Execution Slice

1. Lock ML evidence and keep ML as a future adopter.
2. Maintain the standalone DIP modular repo skeleton.
3. Define core schemas for decisions, evidence, trust, authority, blocked
   claims, and capability graph nodes.
4. Generate a fixture-backed Product API snapshot.
5. Generate an append-only case/evidence store manifest.
6. Generate an operator dashboard.
7. Run product-plan acceptance gates.
8. Record the ML adoption adapter plan.

## Service Targets

The clean DIP implementation targets eleven neutral modules:

- `identity-evidence-service`
- `policy-config-service`
- `capability-registry-service`
- `case-evidence-service`
- `review-workflow-service`
- `source-ingestion-service`
- `shared-context-service`
- `usage-cost-service`
- `simulation-service`
- `gateway-bff`
- `realtime-notifier`

These are modular product boundaries first. They should not become deployed
microservices until evidence shows operational need.

## Source Ingestion Service

The `source-ingestion-service` is the mandatory boundary between product-pack
source systems and DIP decision evidence. It does not own raw domain data.
Instead, it accepts pack-owned source adapter output, applies the DIP source
spine envelope, validates governance metadata, and sends unsafe inputs to
quarantine.

Generated artifacts:

- `reports/source-ingestion/source-registry.json`
- `reports/source-ingestion/source-projection-contract.json`
- `reports/source-ingestion/source-spine-envelope-sample.json`
- `reports/source-ingestion/source-spine-validation-report.json`
- `reports/source-ingestion/quarantine-report.json`
- `reports/source-ingestion/source-lineage-index.json`
- `reports/source-ingestion/source-ingestion-acceptance.json`
- `reports/source-ingestion/projection-store.jsonl`
- `reports/source-ingestion/quarantine.jsonl`
- `reports/source-ingestion/source-adapter-sdk-report.json`
- `reports/source-ingestion/source-schema-registry.json`
- `reports/source-ingestion/real-api-ingestion-harness-report.json`
- `reports/source-ingestion/realtime-ingestion-contract.json`
- `reports/source-ingestion/batch-import-contract.json`
- `reports/source-ingestion/quarantine-review-workflow.json`
- `reports/source-ingestion/source-lineage-case-integration.json`
- `reports/source-ingestion/source-quality-gate-report.json`
- `reports/source-ingestion/pack-adapter-certification-report.json`
- `reports/source-ingestion/adapter-interface-implementation-report.json`
- `reports/source-ingestion/adapter-certification-cli-report.json`
- `reports/source-ingestion/dev-rest-probe-harness-report.json`
- `reports/source-ingestion/projection-query-api-report.json`
- `reports/source-ingestion/quarantine-review-api-report.json`
- `reports/source-ingestion/source-case-attachment-report.json`
- `reports/source-ingestion/replay-snapshot-report.json`
- `reports/source-ingestion/pack-source-adoption-report.json`
- `reports/source-ingestion/operator-source-dashboard-summary.json`
- `reports/source-ingestion/source-ingestion-adoption-acceptance.json`
- `configs/source-adapters/trading-ticker.json`
- `configs/source-adapters/trading-order.json`
- `configs/source-adapters/support-ticket.json`
- `fixtures/source-ingestion/trading-ticker-snapshot.json`
- `fixtures/source-ingestion/trading-order-state.json`
- `fixtures/source-ingestion/support-ticket-state.json`
- `reports/source-ingestion/dev-source-probe-runner-report.json`
- `reports/source-ingestion/source-adapter-config-report.json`
- `reports/source-ingestion/pack-source-fixture-report.json`
- `reports/source-ingestion/projection-persistence-report.json`
- `reports/source-ingestion/source-http-routes-report.json`
- `reports/source-ingestion/operator-source-panel-report.json`
- `reports/source-ingestion/source-freshness-monitor-report.json`
- `reports/source-ingestion/source-policy-gate-report.json`
- `reports/source-ingestion/source-ingestion-audit-bundle.json`
- `reports/source-ingestion/source-ingestion-dev-observed-acceptance.json`
- `reports/source-ingestion/source-review-workflow-report.json`
- `reports/source-ingestion/source-attachment-view-report.json`
- `reports/source-ingestion/adapter-certification-expansion-report.json`
- `reports/source-ingestion/source-quality-scoring-report.json`
- `reports/source-ingestion/shared-context-bridge-report.json`
- `reports/source-ingestion/pack-onboarding-template-report.json`
- `reports/source-ingestion/source-operational-summary-report.json`
- `reports/source-ingestion/source-ingestion-operational-review-acceptance.json`
- `reports/source-ingestion/decision-evidence-attachment-gate-report.json`
- `reports/source-ingestion/case-source-evidence-panel-report.json`
- `reports/source-ingestion/shared-context-registry.json`
- `reports/source-ingestion/shared-context-registry-report.json`
- `reports/source-ingestion/source-replay-pack.json`
- `reports/source-ingestion/source-replay-pack-report.json`
- `reports/source-ingestion/pack-certification-promotion-report.json`
- `reports/source-ingestion/source-review-backlog-prioritization-report.json`
- `reports/source-ingestion/source-to-decision-integration-acceptance.json`

The source spine requires:

- source identity: source service, adapter, operation, mode, product pack,
  correlation ID, idempotency key,
- evidence tags: classification, freshness, TTL, proves, blocked claims,
- authority tags: read/proposal/simulation/replay allowed, execution/mutation
  and production authority denied,
- privacy tags: no secrets, no credentials, masking applied, raw payload
  storage disabled by default,
- lineage tags: projection ID, source payload hash, adapter version, schema
  version,
- quality tags: normalization, validation, freshness, completeness, warnings,
  and violations.

Run:

```bash
python3 -m dip_framework source-ingestion
```

The expanded source-ingestion evidence now defines the pack adapter SDK,
versioned source schema registry, dev-mode real API ingestion harness contract,
realtime ingestion contract, batch import contract, quarantine review workflow,
source-to-case lineage integration, quality/freshness gates, and pack adapter
certification rules.

The adoption slice adds actual adapter classes for ticker, order, and support
ticket sources; a per-adapter certification command; read-only projection query
helpers; quarantine review dispositions; source-to-case evidence attachment;
replay snapshots; pack-level adoption reports; and an operator dashboard source
summary. These remain read-only governance surfaces.

The dev-observed slice adds configuration-backed source probes, pack-owned
fixtures, SQLite projection persistence with backup/restore dry run, source
HTTP routes on the pre-runtime pilot app, an operator source panel, freshness
monitoring, source policy gates, and a source ingestion audit bundle. The
routes and probes are evidence-only: they can record governed projections and
quarantine records, but cannot mutate source systems, execute decisions, or
grant production authority.

The operational-review slice adds reviewer dispositions for quarantined source
evidence, a case-facing source attachment view, registry-wide adapter
certification classification, source quality scoring, a projection-only shared
context bridge, a repeatable pack onboarding template, and an operational source
summary. This makes source intake reviewable and reusable while preserving the
same authority boundary.

The source-to-decision integration slice completes the pre-runtime source
ingestion path. It requires attachment policy, source quality score, freshness,
lineage, and shared-context evidence before a source projection can enter a
decision review case. It also adds a case source evidence panel, shared-context
registry, source replay pack, adapter promotion model, and prioritized source
review backlog. Completion here means decision-review ready, not runtime
authorized.

Run one adapter certification:

```bash
python3 -m dip_framework source-adapter-certify --adapter-id trading-pack.ticker.adapter.v1
```

## Authority Position

The first wedge remains pre-runtime:

- runtime authority is blocked,
- write authority is blocked,
- production decision authority is blocked,
- realtime is notification-only,
- AI is proposal-only,
- ML is a future adopter, not the DIP runtime.

## Generated Evidence

Run:

```bash
python3 -m dip_framework product-plan
```

Generated artifacts are written to `reports/product-plan/`.

## Review Workspace Slice

The review MVP now includes persistent local review cases while remaining
pre-runtime:

- `POST /api/v1/decisions:intake` records a new review case and evidence.
- `GET /api/v1/cases` lists persistent review cases.
- `GET /api/v1/cases/{case_id}` returns the case timeline and manifest.
- `POST /api/v1/cases/{case_id}:approve-review` records reviewer approval
  evidence only; it does not execute, mutate external systems, or grant runtime
  authority.

Review case states are:

- `intake_recorded`
- `preflight_complete`
- `simulation_complete`
- `diff_complete`
- `approval_required`
- `review_approved`
- `blocked`

Generated review artifacts are written to `reports/review-mvp/`, including:

- `api-contract.json`
- `api-snapshot.json`
- `review-state-contract.json`
- `reviewer-action-contract.json`
- `trust-summary-contract.json`
- `blocked-claim-unblock-report.json`
- `state-transition-report.json`
- `replay-readiness-contract.json`
- `review-workspace.html`

The operator trust surface now summarizes review cases instead of requiring
operators to inspect raw events first. The summary reports blocked claims,
unblock conditions, state-transition validity, replay readiness metadata, and
approval state while keeping execution authority blocked.

## Review Workflow Operationalization

The local review workflow now supports pre-runtime reviewer actions:

- `approve-review`
- `request-changes`
- `assign-reviewer`
- `mark-not-applicable`

These actions append review evidence only. They do not execute decisions, write
to external systems, approve AI output autonomously, or grant runtime authority.

Additional generated artifacts:

- `review-queue-contract.json`
- `review-action-contract.json`
- `review-sla-report.json`
- `decision-diff-summary.json`
- `review-workflow-acceptance.json`

The workspace groups review cases by state, severity, SLA status, assignee, and
required action. Expired reviews remain review evidence only and do not
auto-approve.

## Case Investigation And Replay Workspace

The local workspace now includes case investigation and replay evidence while
remaining pre-runtime:

- case investigation view,
- replay attempt record,
- portable evidence bundle,
- lightweight case lineage graph,
- case filter report.

Additional generated artifacts:

- `case-investigation-contract.json`
- `replay-attempt-record.json`
- `evidence-bundle.json`
- `case-lineage-graph.json`
- `case-filter-report.json`
- `case-investigation-acceptance.json`

Replay attempts record `replay_requested`, `replay_verified`, or
`replay_blocked` evidence only. Deterministic runtime replay remains disabled.

## Iteration A Service Foundation

Iteration A turns the local review product into a production-shaped service
foundation without introducing runtime authority or external write adapters.

Generated artifacts:

- `reports/service-foundation/route-registry.json`
- `reports/service-foundation/openapi-contract.json`
- `reports/service-foundation/storage-contract.json`
- `reports/service-foundation/api-service-readiness.json`
- `reports/service-foundation/iteration-a-acceptance.json`

The first service surface remains dependency-free and local. It is compatible
with a future FastAPI adapter, but does not add an external dependency yet.
Storage uses a local JSON adapter with a formal storage contract; database
adapters remain future work.

## Pre-Runtime Pilot Platform

The next implementation slice upgrades the local review product into a
pre-runtime pilot platform while preserving all blocked authority boundaries.
It introduces real app, storage, identity, UI, audit, deployment, and hardening
evidence without adding production decision execution.

Generated artifacts:

- `reports/pre-runtime-pilot/pre-runtime-app-contract.json`
- `reports/pre-runtime-pilot/live-openapi-contract.json`
- `reports/pre-runtime-pilot/storage-pilot-report.json`
- `reports/pre-runtime-pilot/identity-pilot-report.json`
- `reports/pre-runtime-pilot/operator-ui-smoke-report.json`
- `reports/pre-runtime-pilot/http-integration-test-report.json`
- `reports/pre-runtime-pilot/deployment-pilot-report.json`
- `reports/pre-runtime-pilot/audit-export-bundle.json`
- `reports/pre-runtime-pilot/hardening-report.json`
- `reports/pre-runtime-pilot/pre-runtime-pilot-acceptance.json`
- `reports/pre-runtime-pilot/product-progress-report.json`

This slice uses a dependency-free app object as the first service runtime
adapter. It serves the current review API routes, adds `/ready`, exposes a
generated OpenAPI contract, and serves a small operator trust surface at `/ui`.

The storage pilot uses SQLite migrations for local durability and keeps the
JSON adapter for fixtures and tests. It covers cases, case events, review
actions, approvals, capability registry records, and audit exports. The pilot
also records a backup/restore dry run.

The identity pilot uses fixture-only local operator tokens. Review and audit
actions require an actor identity and role check. This is not a production IdP
claim.

Hardening now includes idempotency keys, correlation IDs, structured errors,
request-size limits, and a rate-limit contract. Runtime authority, write-capable
adapters, marketplace execution, shared-context runtime exchange, and production
decision authority remain blocked.

Run:

```bash
python3 -m dip_framework pre-runtime-pilot
```

## Pilot Certification To 100 Percent

The final certification slice marks DIP as production-shaped and pilot-certified
for governed decision review, simulation, evidence, approval, audit, and release
gating. It does not authorize production runtime behavior.

Generated artifacts:

- `reports/pilot-certification/identity-integration-report.json`
- `reports/pilot-certification/durable-storage-certification.json`
- `reports/pilot-certification/http-service-certification.json`
- `reports/pilot-certification/operator-ui-workflow-acceptance.json`
- `reports/pilot-certification/release-certification-pack.json`
- `reports/pilot-certification/deployment-validation-report.json`
- `reports/pilot-certification/security-hardening-report.json`
- `reports/pilot-certification/dip-100-percent-acceptance.json`
- `reports/pilot-certification/product-progress-report.json`

The certification slice adds:

- a local HTTP service wrapper around the pre-runtime app object,
- observed local HTTP checks for health, readiness, UI, intake, idempotency, and
  audit export,
- a certified SQLite schema with migration versions, request audit log, and
  persistent idempotency tables,
- a Postgres adapter contract without claiming a live Postgres connection,
- release gates for `release_candidate`, `pilot_certified`,
  `production_blocked`, `runtime_blocked`, and
  `marketplace_execution_blocked`,
- security hardening evidence for identity, AI approval denial, correlation
  IDs, structured errors, size limits, and rate-limit contracts.

`100%` means the product is certifiable as a pre-runtime decision trust
platform. It does not mean runtime execution, marketplace execution, external
mutation, or production decision authority is available.

Run:

```bash
python3 -m dip_framework pilot-certification
```

## Iteration B Case And Review Platform

Iteration B consolidates the existing review MVP into a coherent case/review
platform package.

Generated artifacts:

- `reports/case-review-platform/durable-case-store-contract.json`
- `reports/case-review-platform/case-review-platform-contract.json`
- `reports/case-review-platform/review-queue-contract.json`
- `reports/case-review-platform/review-action-contract.json`
- `reports/case-review-platform/review-sla-report.json`
- `reports/case-review-platform/case-investigation-contract.json`
- `reports/case-review-platform/replay-attempt-record.json`
- `reports/case-review-platform/evidence-bundle.json`
- `reports/case-review-platform/case-lineage-graph.json`
- `reports/case-review-platform/case-filter-report.json`
- `reports/case-review-platform/iteration-b-acceptance.json`

The durable case-store contract remains local and append-only. Production
database attachment, migrations, mutation authority, and delete authority remain
blocked.

## Iteration C Governance And Identity

Iteration C adds executable governance and identity evidence without attaching a
live identity provider or external approval system.

Generated artifacts:

- `reports/governance-identity/identity-registry.json`
- `reports/governance-identity/approval-identity-contract.json`
- `reports/governance-identity/authority-grant-contract.json`
- `reports/governance-identity/blocked-claim-workflow.json`
- `reports/governance-identity/policy-gate-evidence.json`
- `reports/governance-identity/audit-export-contract.json`
- `reports/governance-identity/iteration-c-acceptance.json`

AI remains proposal-only. Approval authority is bound to a human reviewer
identity, while execution, mutation, secret, production decision, and runtime
authorities remain blocked.

## Iteration D Capability And Product-Pack Registry

Iteration D adds reusable capability and product-pack registry evidence without
authorizing marketplace execution or runtime invocation.

Generated artifacts:

- `reports/capability-pack-registry/capability-registry.json`
- `reports/capability-pack-registry/capability-version-graph.json`
- `reports/capability-pack-registry/capability-certification-states.json`
- `reports/capability-pack-registry/product-pack-contracts.json`
- `reports/capability-pack-registry/product-pack-registry.json`
- `reports/capability-pack-registry/capability-compatibility-report.json`
- `reports/capability-pack-registry/iteration-d-acceptance.json`

Capabilities record exact versions, trust class, dependencies, explainability
tier, and certification state. Product packs must declare required contract
sections and remain at `runtime_authority_level: none`.

## Iteration E Production Readiness Without Runtime Authority

Iteration E makes the platform production-shaped while explicitly avoiding
production runtime authority.

Generated artifacts:

- `reports/production-readiness/database-adapter-contract.json`
- `reports/production-readiness/migration-evidence-contract.json`
- `reports/production-readiness/environment-readiness-contract.json`
- `reports/production-readiness/deployment-topology-contract.json`
- `reports/production-readiness/api-readiness-contract.json`
- `reports/production-readiness/operator-ui-index.json`
- `reports/production-readiness/operator-index.html`
- `reports/production-readiness/cross-iteration-audit.json`
- `reports/production-readiness/product-progress-report.json`
- `reports/production-readiness/production-readiness-without-runtime-authority.json`
- `reports/production-readiness/iteration-e-acceptance.json`

The product progress target after Iteration E is 70%. The platform is ready for
a pre-runtime pilot, not for production decision execution. Live durable
database attachment, migration execution, deployment automation, live identity,
external approval, and runtime authority remain blocked.

Validation remains serial for evidence-writing commands because generated
reports are shared local artifacts.
