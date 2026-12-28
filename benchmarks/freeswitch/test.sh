#!/usr/bin/env bash
set -euo pipefail
rm -rf /tmp/w && cp -r /workspace /tmp/w
cmake -S /tmp/w/modules/freeswitch -B /tmp/w/build-fs -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/w/build-fs -j"$(nproc)"
ctest --test-dir /tmp/w/build-fs --output-on-failure
