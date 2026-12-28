#!/usr/bin/env bash
set -euo pipefail
rm -rf /tmp/w && cp -r /workspace /tmp/w
cmake -S /tmp/w/modules/janus -B /tmp/w/build-janus -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/w/build-janus -j"$(nproc)"
ctest --test-dir /tmp/w/build-janus --output-on-failure
