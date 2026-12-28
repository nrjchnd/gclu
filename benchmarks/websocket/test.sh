#!/usr/bin/env bash
set -euo pipefail
rm -rf /tmp/w && cp -r /workspace /tmp/w
cmake -S /tmp/w/modules/websocket -B /tmp/w/build-ws -DCMAKE_BUILD_TYPE=Release -DUWS_DIR=/opt/uWebSockets
cmake --build /tmp/w/build-ws -j"$(nproc)"
export GCLU_WS_BIN=/tmp/w/build-ws/gclu_ws_gateway
pytest -v /tmp/w/modules/websocket/tests
