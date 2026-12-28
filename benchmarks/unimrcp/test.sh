#!/usr/bin/env bash
set -euo pipefail
rm -rf /tmp/w && cp -r /workspace /tmp/w
cmake -S /tmp/w/modules/unimrcp -B /tmp/w/build-unimrcp -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/w/build-unimrcp -j"$(nproc)"
ctest --test-dir /tmp/w/build-unimrcp --output-on-failure
