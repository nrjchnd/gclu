# GCLU End-to-End Journey Tests

This document describes the automated caller journeys, media quality checks, and SLA estimate assertions across all GCLU runtime modules.

---

## 1. Telephony Journeys (Asterisk + SIPp)

Defined in [benchmarks/asterisk/sipp/](../benchmarks/asterisk/sipp/):

| Journey | Scenario File | Flow & Assertions |
|---|---|---|
| **DTMF Booking (Happy Path)** | `uac_booking_dtmf.xml` | `INVITE` -> `200 OK` -> `ACK` -> DTMF `1` (`n_collect_party_size`) -> `8` (`n_collect_time`) -> `8` (`n_confirm_booking`) -> `1` (`n_exec_book` -> HTTP `POST` -> `n_done`) -> `BYE` |
| **JEPA Indirect Speech** | `uac_booking_jepa.xml` | `INVITE` with `X-GCLU-Utterance: can we grab a spot for dinner` -> deterministic miss -> JEPA `/predict` -> `n_collect_party_size` (`used_jepa_fallback=1`) -> DTMF `8`, `8`, `1` -> `n_done` |
| **Host Transfer Escalation** | `uac_transfer_dtmf.xml` | `INVITE` -> DTMF `0` -> `n_escalate` (`GCLU_OUTCOME_TRANSFER`) -> `BYE` |
| **Real RTP Media + Waveform** | `uac_media_dtmf.xml` | Asterisk streams static `gclu_prompt_ref.ulaw`; SIPp streams `caller_speech_ref.ulaw` via `rtp_stream`; Asterisk captures `AST_FRAME_VOICE` and [waveform_check.py](../benchmarks/asterisk/media/waveform_check.py) verifies **NCC >= 0.90** and **SNR >= 20.0 dB** |

### Running Load & Soak Tests
- **Multi-phase functional suite**: `python3 benchmarks/asterisk/run_tests.py`
- **Stepped load-to-failure ramp**: `python3 benchmarks/asterisk/run_load_to_failure.py`
- **10-minute 50 CPS soak + periodic media/JEPA probes**: `python3 benchmarks/asterisk/run_soak_50cps.py`

---

## 2. WebSocket (`wss://`) Journeys

Defined in [modules/websocket/tests/test_ws_gclu.py](../modules/websocket/tests/test_ws_gclu.py) and [ws_load_client.py](../benchmarks/websocket/ws_load_client.py):

1. **Handshake Auth Rejection**: Missing or invalid Bearer/query token is rejected at HTTP upgrade (`401`) and increments `gclu_ws_auth_rejected_total`.
2. **Tenant Isolation**: Authenticated `demo-bistro` token attempting `session.start` for another `tenant_id` receives `tenant_forbidden` and closes (`1008`).
3. **Barge-In Flush & Binary Audio**: Nodes with `barge_in: true` emit `{"type":"barge_in.flush"}` before `turn.result`; binary 20 ms G.711 µ-law frames are captured and verified via `waveform_check.py` (**NCC >= 0.90**, **SNR >= 20 dB**).
4. **JEPA + DTMF Completion**: Indirect speech resolves via JEPA (`used_jepa: true`), followed by DTMF confirmation and action dispatch to `n_done`.
5. **Abrupt Socket Close Cleanup**: Closing the underlying TCP/TLS transport mid-call triggers `gclu_session_end()` and returns `gclu_ws_connections_active` to `0`.

---

## 3. Baseline Cross-Module Parity Journey

Using persistent baseline artifacts in [benchmarks/baseline/](../benchmarks/baseline/):
- **Inputs**: `sample_kb.md` + `sample_transcript.json` -> compiled into `baseline-compiled.gclu.json` (`demo-clinic` / `clinic-appointment`).
- **Expected Deterministic Path**: `n_greet -> n_collect_day -> n_collect_slot -> n_confirm -> n_exec_book -> n_done`.
- **Runner**: [run_cross_module_parity.py](../benchmarks/baseline/run_cross_module_parity.py) executes the same journey across `core`, `livekit`, `websocket (wss://)`, `opensips`, `kamailio`, `asterisk`, `freeswitch`, `janus`, and `unimrcp` in sequence and asserts identical node transitions, sub-millisecond core latency, and audio quality.
