#!/usr/bin/env bash
set -euo pipefail
cmake -S /src/modules -B /tmp/ubsan -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_CXX_FLAGS="-fsanitize=undefined -fno-sanitize-recover=all -fno-omit-frame-pointer" \
  -DCMAKE_C_FLAGS="-fsanitize=undefined -fno-sanitize-recover=all -fno-omit-frame-pointer"
cmake --build /tmp/ubsan -j2
ctest --test-dir /tmp/ubsan --output-on-failure --timeout 15
