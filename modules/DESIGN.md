# GCLU Platform Modules (`modules/`)

## 1. Architecture Overview

Every telecommunications and real-time media integration shares the same portable deterministic execution engine (**`libgclu_core`**), exposed via a stable C11 ABI ([`core/include/gclu_core.h`](./core/include/gclu_core.h)).

*(Note: SEMS is excluded from this workspace.)*

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                     Platform Integration Modules                        │
│  asterisk/  freeswitch/  opensips/  kamailio/  janus/  livekit/ unimrcp/│
└────────────────────────────────────┬────────────────────────────────────┘
                                     │ C ABI / FFI / Sidecar
┌────────────────────────────────────▼────────────────────────────────────┐
│                       libgclu_core (modules/core/)                      │
│  • Graph Loader & SHA-256 Verifier   • Deterministic Matcher & Guards   │
│  • Session State & Retry Manager     • Entity Extractor                 │
│  • Business Action Dispatcher        • Conditional JEPA Fallback Client │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Supported Platform Modules

| Module | Integration Type | Primary Role |
|---|---|---|
| [`asterisk/`](./asterisk/DESIGN.md) | Native C module (`app_gclu.so` / `res_gclu.so`) | In-process IVR/voice graph execution, ASR/TTS/MRCP/DTMF & call transfer |
| [`freeswitch/`](./freeswitch/DESIGN.md) | Native C module (`mod_gclu.so`) | Session-level graph execution, `mod_unimrcp`, DTMF & ESL events |
| [`opensips/`](./opensips/DESIGN.md) | SIP routing & tenant-selection module | SIP ingress, tenant/graph lookup, admission control & media server dispatch |
| [`kamailio/`](./kamailio/DESIGN.md) | SIP signalling & policy module | Tenant identification, load balancing, `evapi`/`http_async` graph routing |
| [`janus/`](./janus/DESIGN.md) | Native C gateway plugin (`libjanus_gclu.so`) | WebRTC audio/DataChannel conversational sessions |
| [`livekit/`](./livekit/DESIGN.md) | Go / Python / Node LiveKit Agent worker | Real-time WebRTC room audio, VAD, streaming ASR/TTS & `libgclu_core` FFI |
| [`unimrcp/`](./unimrcp/DESIGN.md) | UniMRCP client/server adapter | MRCPv2 `RECOGNIZE`, `SPEAK`, and compiled grammar (`DEFINE-GRAMMAR`) bridge |

---

## 3. Independent Testability with Example Graphs

Every module folder defines an **independent test harness** (mocked ASR/DTMF/SIP events or containerized smoke test) that runs against the shared example graphs in [`examples/`](./examples/):

- [`examples/restaurant-booking.gclu.json`](./examples/restaurant-booking.gclu.json): Tests contextual disambiguation (e.g., `"eight"` as party size vs. reservation time), entity extraction, confirmation guards, DTMF fallback, and host escalation.
- [`examples/order-status-ivr.gclu.json`](./examples/order-status-ivr.gclu.json): Tests alphanumeric order ID extraction, HTTP business action execution, retry limits, and recovery paths.

Because `libgclu_core` is deterministic, feeding identical input sequences to any module must yield identical node transitions, entity states, and action invocations.
