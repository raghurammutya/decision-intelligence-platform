#!/usr/bin/env bash
set -euo pipefail
python3 -m dip_framework pre-runtime-pilot
python3 -m dip_framework serve --host 127.0.0.1 --port "${DIP_PORT:-8765}"
