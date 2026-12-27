# How to Integrate & Test Platform Modules

## 1. Build `libgclu_core`
All native C modules (`asterisk`, `freeswitch`, `opensips`, `kamailio`, `janus`, `unimrcp`) and FFI workers (`livekit`) link against `libgclu_core` using [`modules/core/include/gclu_core.h`](../modules/core/include/gclu_core.h).

## 2. Connect Optional JEPA Fallback
- **Embedded**: Enable ONNX Runtime in `libgclu_core` and point to `<graph_id>.jepa.bin`.
- **Sidecar**: Start `jepa-server` on `/run/gclu/jepa.sock` (or `127.0.0.1:50051`) and set `gclu_runtime_config_t.jepa_endpoint`.
- If JEPA is omitted (`NULL`) or exceeds `jepa_timeout_ms` (default 50 ms), `libgclu_core` deterministically routes to the graph's `recovery` / `clarify` node.

## 3. Test Each Module Independently
Use the shared example graphs in `modules/examples/`:
- `restaurant-booking.gclu.json`
- `order-status-ivr.gclu.json`

Run each module's standalone test harness (e.g., `test_asterisk_gclu`, SIPp container tests for OpenSIPS/Kamailio, or simulated room tests for LiveKit/Janus) and verify that identical input sequences produce identical `current_node_id` and `action_id` outputs.
