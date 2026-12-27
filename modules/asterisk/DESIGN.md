# Asterisk Module (`modules/asterisk/`)

## 1. Integration Type
Native C loadable modules linked against `libgclu_core`:
- `res_gclu.so`: Shared engine manager, tenant graph cache, SHA-256 verification, atomic reload (`gclu reload`), and optional JEPA sidecar/ONNX client.
- `app_gclu.so`: Dialplan application `GCLU(tenant_id,graph_id[,options])` executing the full conversational loop on an `ast_channel`.

## 2. Channel & Media Hooks
- **ASR / TTS**: Integrates with `res_speech` / `app_mrcp` (UniMRCP) or local audio playback (`ast_streamfile`) + streaming ASR hooks.
- **DTMF**: Captures `AST_FRAME_DTMF` directly during playback (barge-in) and feeds `GCLU_INPUT_DTMF` into `gclu_session_step()`.
- **Actions & Transfers**: Maps `GCLU_OUTCOME_TRANSFER` to `ast_async_goto()` / `Dial()` / `Transfer()` and `GCLU_OUTCOME_ACTION` to non-blocking `libcurl` HTTP dispatchers.

## 3. Independent Test Harness
- **Unit /ABI Test**: Standalone C test binary (`test_asterisk_gclu`) mocking `ast_channel` frames against `../examples/restaurant-booking.gclu.json` and `../examples/order-status-ivr.gclu.json`.
- **Containerized SIPp Smoke Test**: `docker-compose.test.yml` running Asterisk 20/22 + `app_gclu.so` + `sipp` DTMF/audio scenario verifying deterministic node transitions.
