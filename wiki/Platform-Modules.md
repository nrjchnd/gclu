# Platform Modules & Per-Call Graph Resolution

All platform integrations share `libgclu_core` (`modules/core/include/gclu_core.h`) and support unified per-call configuration and graph loading (`gclu_resolver.h` / `gclu_config_resolver.py`) from:
1. **Flat files** (`GCLU_SOURCE_FILE`): JSON route tables keyed by `did`, `tenant`, or `default`.
2. **Host databases** (`GCLU_SOURCE_DB`): Pluggable DB lookup callbacks (SQLite, ODBC, Asterisk/FreeSWITCH DBs).
3. **HTTP/HTTPS endpoints** (`GCLU_SOURCE_HTTP`): URL template expansion for `{did}`, `{ani}`, `{tenant}`, `{graph}`, `{call_id}`, and `{header.<name>}`.

## Supported Platforms
| Platform | Module | Event Bus / Signalling Integration |
|---|---|---|
| **Asterisk** | `modules/asterisk/` | `res_gclu`, `app_gclu`, and Stasis event bus (`stasis_gclu.c`) |
| **FreeSWITCH** | `modules/freeswitch/` | `mod_gclu` and ESL plain-event / `sendmsg` (`esl_gclu.c`) |
| **OpenSIPS** | `modules/opensips/` | SIP ingress routing, `X-GCLU-*` headers, Event Interface (`E_GCLU_ROUTE`) |
| **Kamailio** | `modules/kamailio/` | `dispatcher` failover, tenant policy, `evapi` JSON events |
| **Janus Gateway** | `modules/janus/` | WebRTC plugin + `push_event` / `notify_event_bus` |
| **LiveKit** | `modules/livekit/` | LiveKit room worker + `gclu.events` DataChannel publishing |
| **UniMRCP** | `modules/unimrcp/` | MRCPv2 SRGS grammar builder, NLSML parser, and session events |
