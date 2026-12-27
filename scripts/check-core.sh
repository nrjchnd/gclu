#!/usr/bin/env bash
# Invoke inside the build or suite profile of test-container.sh.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
scratch=$(mktemp -d)
cd "$scratch"
for config in Debug Release; do
    build="$scratch/$config"
    cmake -S "$root/modules" -B "$build" -DCMAKE_BUILD_TYPE="$config"
    cmake --build "$build" --parallel 2
    ctest --test-dir "$build" --output-on-failure
    probe_status=0
    diagnostic=$("$build/core/test_gclu_check_failure" 2>&1) || probe_status=$?
    [[ $probe_status == 1 && $diagnostic == *"CHECK FAILED: 2 + 2 == 5"* ]] || {
        echo "Unexpected $config failure probe result: $probe_status $diagnostic" >&2
        exit 1
    }
    for adapter in asterisk freeswitch janus unimrcp; do
        readelf -W -l "$build/$adapter/test_${adapter}_gclu" | grep -E 'GNU_STACK.* RW ' >/dev/null
    done
    export GCLU_CORE_LIB="$build/core/libgclu_core.so"
    PYTHONPATH="$root/conformance:${PYTHONPATH:-}" python3 - <<'PY'
import json
from runner import ROOT, load_core_lib, run_golden_conversation

lib = load_core_lib()
for name in ("restaurant-disambiguation", "order-status-lookup"):
    fixture = ROOT / "conformance" / "fixtures" / "golden" / (name + ".json")
    result = run_golden_conversation(lib, json.loads(fixture.read_text(encoding="utf-8")))
    if not result.passed:
        raise SystemExit(result.details)
    print(name, result.details)
PY
done
# Optional additional checks inherit the fresh Release library.
if (( $# )); then
    export PYTHONPATH="$root/compiler/src:$root/jepa/src:$root/conformance:${PYTHONPATH:-}"
    "$@"
fi
