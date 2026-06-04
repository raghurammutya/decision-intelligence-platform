#!/usr/bin/env bash
set -euo pipefail

python3 -m dip_framework validate
python3 -m dip_framework product-plan
python3 -m dip_framework review-mvp
python3 -m dip_framework service-foundation
python3 -m dip_framework case-review-platform
python3 -m dip_framework governance-identity
python3 -m dip_framework capability-pack-registry
python3 -m dip_framework production-readiness
python3 -m dip_framework pre-runtime-pilot
python3 -m dip_framework pilot-certification
python3 -m dip_framework source-ingestion
python3 -m dip_framework source-adapter-certify --adapter-id trading-pack.ticker.adapter.v1
python3 -m dip_framework trust-loop --out reports/trust-loop
python3 -m dip_framework release-pack --version v50.0.0-pre
python3 -m unittest discover -s tests -p 'test_*.py'
