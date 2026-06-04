# DIP Large Iteration Plan

Date: 2026-05-24

This plan replaces narrow feature slices with release-sized work packages. Each
iteration must still follow the EDI discipline: documentation, contracts,
generated evidence, tests, validation, and explicit blocked claims.

## Iteration A: Service Foundation

Goal: make DIP a local service platform instead of only CLI/report generation.

Scope:

- dependency-free service skeleton,
- route registry,
- storage abstraction,
- local JSON storage adapter,
- OpenAPI-style contract evidence,
- API/service readiness evidence,
- validation script integration.

Blocked:

- runtime decision execution,
- production decision authority,
- write-capable external adapters,
- marketplace execution,
- shared-context runtime exchange.

## Iteration B: Case And Review Platform

Goal: close the pre-runtime case/review product surface.

Scope:

- durable case-store contract,
- review queue,
- review actions,
- investigation workspace,
- replay metadata,
- evidence bundles,
- filters.

## Iteration C: Governance And Identity

Goal: make governance enforceable beyond local fixtures.

Scope:

- approval identity model,
- authority grants,
- blocked-claim workflow,
- policy gates,
- audit export contracts.

## Iteration D: Capability And Pack Registry

Goal: establish reusable capability governance without runtime invocation.

Scope:

- capability metadata,
- capability versions,
- certification states,
- compatibility checks,
- product-pack contracts.

## Iteration E: Production Readiness Without Runtime Authority

Goal: prepare a production-shaped pre-runtime platform.

Scope:

- database adapter contract,
- migration evidence,
- API tests,
- operator UI,
- release acceptance pack,
- deployment documentation.

## Iteration Acceptance Checklist

Every iteration must include:

- architecture/doc update,
- schema/contracts,
- API/service surface,
- workspace or operator evidence where applicable,
- generated EDI evidence,
- unit/integration tests,
- `./scripts/validate.sh`,
- explicit blocked claims.
