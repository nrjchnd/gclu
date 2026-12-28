# GCLU User Guide

This guide covers end-to-end deployment, configuration, graph hosting, and live benchmarking of **Graph-Compiled Language Understanding (GCLU)** across telephony, WebRTC, and WebSocket (`wss://`) runtimes.

---

## 1. Architecture & Configuration Methodology

GCLU separates **compile-time intelligence** from **deterministic runtime execution**:
1. **Offline Graph Compilation**: [compiler/](../compiler/DESIGN.md) compiles domain Markdown KBs (`.md`), call transcripts/recordings, and OpenAPI action contracts into an immutable `.gclu.json` package with a SHA-256 digest.
2. **Compiler Graph Host (LAN/WAN)**: [graph_host.py](../compiler/src/gclu_compiler/graph_host.py) (and [api.py](../compiler/src/gclu_compiler/api.py)) hosts compiled graphs over HTTP/HTTPS so any Asterisk, FreeSWITCH, WebSocket, OpenSIPS, or Kamailio node can fetch graphs dynamically via `GET /v1/graphs/resolve?did={did}&ani={ani}&tenant={tenant}&graph_id={graph}` using `libgclu_core`'s `GCLU_SOURCE_HTTP` resolver ([gclu_resolver.h](../modules/core/include/gclu_resolver.h)).
3. **Externalized Runtime Config**: Modules never hardcode graph paths, JEPA URLs, action endpoints, or SLA/call budgets:
   - **Action API endpoints** live inside the `.gclu.json` graph (`actions.<id>.endpoint`).
   - **JEPA endpoint, timeouts, metrics port, and estimate budgets** live in `gclu.config.json` (passed via `GCLU_CONFIG_FILE`) with per-tenant `routes` and per-call channel/session overrides (e.g., `GCLU_CALL_BUDGET_MS`).
   - **JEPA Predictive Fallback**: Invoked only when deterministic matching fails, bounded by `jepa_timeout_ms` (`50 ms`), `jepa_min_conf` (`0.72`), and `jepa_min_margin` (`0.15`).

---

## 2. Running the Full Asterisk + SIPp + WebSocket + JEPA + Grafana Stack

All Docker Compose scaffolding lives under [benchmarks/asterisk/](../benchmarks/asterisk/):

```bash
cd /mnt/c/LocalProjects/gclu/benchmarks/asterisk
docker compose up -d --build
```

### Services & Ports
| Service | Port | Purpose |
|---|---|---|
| `compiler-graph-host` | `8070` | Hosts `.gclu.json` graphs by DID/DNIS, ANI, tenant, graph_id, SIP header |
| `mock-reservation-api` | `8080` | Mock business action backend (`POST /v1/reservations`) |
| `jepa` | `8090` | JEPA predictive fallback server + `/metrics` |
| `asterisk` | `5060/udp`, `9101` | Real Asterisk 20 with native `app_gclu_ast.so` + `/metrics` |
| `sipp` | `9102` | SIPp 3.7.2 load/media runner + `/metrics` |
| `websocket` | `8443` | C++20 `uWebSockets` (`wss://`) gateway + `/metrics` |
| `prometheus` | `9090` | 2-second scrape interval across all services |
| `grafana` | `3000` | Live dashboard (`http://localhost:3000/d/gclu-asterisk-overview`) |

---

## 3. Running Cross-Module Builds & Parity Tests

1. **Build & Test All 10 Platform Modules** (`core`, `common`, `asterisk-unit`, `freeswitch`, `janus`, `unimrcp`, `opensips`, `kamailio`, `livekit`, `websocket`):
   ```bash
   cd /mnt/c/LocalProjects/gclu/benchmarks
   python3 run_all_modules.py
   ```
2. **Generate Baseline Sample Graph & Run Cross-Module Parity**:
   ```bash
   python3 benchmarks/baseline/generate_baseline_graph.py
   # Then run run_cross_module_parity.py inside the websocket container
   ```
   This verifies that `core`, `livekit`, `websocket (wss://)`, `opensips`, `kamailio`, `asterisk`, `freeswitch`, `janus`, and `unimrcp` produce the **exact same state transitions, latency bounds, and media quality** on [baseline-compiled.gclu.json](../benchmarks/baseline/baseline-compiled.gclu.json).
