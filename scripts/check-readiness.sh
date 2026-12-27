#!/usr/bin/env bash
# WSL entry point for a fresh, isolated native and Python integration run.
set -euo pipefail
cd "$(dirname "$0")/.."
exec bash scripts/test-container.sh suite bash /src/scripts/check-core.sh bash -ec '
    python3 /src/scripts/check-abi.py
    bash /src/scripts/check-wheel.sh
    python3 /src/conformance/runner.py --report-dir /tmp/reports
    python3 -m pytest -q --tb=short /src/compiler/tests /src/conformance/tests /src/jepa/tests /src/modules
    python3 -O -m pytest -q --tb=short /src/modules/livekit/tests
'
