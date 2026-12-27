#!/usr/bin/env bash
# Build and exercise the compiler wheel from a scratch checkout copy.
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
source_dir="$scratch/compiler"
mkdir -p "$source_dir"
cp -a "$root/compiler/pyproject.toml" "$root/compiler/setup.py" "$root/compiler/MANIFEST.in" "$source_dir/"
cp -a "$root/compiler/schema" "$root/compiler/src" "$source_dir/"
mkdir -p "$scratch/wheelhouse" "$scratch/install"

python3 -m pip wheel --no-index --disable-pip-version-check --no-deps --no-build-isolation \
  --wheel-dir "$scratch/wheelhouse" "$source_dir"
wheel=$(find "$scratch/wheelhouse" -maxdepth 1 -name 'gclu_compiler-*.whl' -print -quit)
[[ -n $wheel ]] || { echo 'wheel build produced no gclu-compiler wheel' >&2; exit 1; }
python3 -m pip install --no-index --disable-pip-version-check --no-deps --no-build-isolation \
  --target "$scratch/install" "$wheel"

cd "$scratch"
python3 -m pip install --no-index --disable-pip-version-check --no-deps --no-build-isolation \
  --target "$scratch/editable" -e "$source_dir"

for mode in install editable; do
PYTHONPATH=/tmp/tools python3 - "$mode" "$root" <<'PY'
import json
import os
import site
import sys
from pathlib import Path
from importlib.resources import files
from jsonschema import ValidationError
mode, root = sys.argv[1:]
site.addsitedir(str(Path(mode).resolve()))

from gclu_compiler.models.graph_ir import CompiledGraphIR, validate_against_schema
from gclu_compiler.stages.s5_verify import simulate_with_core, verify_graph_static

schema = files("gclu_compiler").joinpath("schema", "gclu-graph.schema.json")
if mode == "install":
    assert schema.is_file(), "wheel omitted the canonical graph schema resource"
    assert Path(schema).is_relative_to(Path("install").resolve())
valid = {
    "spec_version": "0.3",
    "graph_id": "wheel-check",
    "revision": "1",
    "tenant_id": "wheel-check",
    "entry_node": "start",
    "nodes": {"start": {"kind": "entry"}},
    "edges": [],
}
validate_against_schema(valid)
try:
    validate_against_schema({**valid, "spec_version": "invalid"})
except ValidationError:
    pass
else:
    raise AssertionError("default installed schema accepted an invalid graph")
examples = list((Path(root) / "modules/examples").glob("*.gclu.json"))
assert len(examples) >= 2
for example in examples:
    graph = CompiledGraphIR.model_validate_json(example.read_bytes())
    report = verify_graph_static(graph)
    assert report.passed, report.errors
    if os.environ.get("GCLU_CORE_LIB"):
        assert simulate_with_core(graph, [(2, "session.start")])[0][1] == graph.entry_node
print(mode, "schema and example verification passed")
PY
done
