#!/usr/bin/env bash
set -euo pipefail
rm -rf /tmp/w && cp -r /workspace /tmp/w
cmake -S /tmp/w/modules/core -B /tmp/w/build-core -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/w/build-core -j"$(nproc)"
export GCLU_CORE_LIB=/tmp/w/build-core/libgclu_core.so
export PYTHONPATH=/tmp/w/compiler/src:/tmp/w/modules/common
pytest -v /tmp/w/modules/kamailio/tests
