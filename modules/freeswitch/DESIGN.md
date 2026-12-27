# FreeSWITCH Module (`modules/freeswitch/`)

## 1. Integration Type
Native C module (`mod_gclu.so`) using the FreeSWITCH core session API (`switch_core_session_t`) and linked against `libgclu_core`.

## 2. Session & Media Hooks
- **Dialplan App**: `<action application="gclu" data="tenant=demo-bistro graph=restaurant-booking"/>`
- **ASR / TTS**: Uses `switch_ivr_detect_speech()` (compatible with `mod_unimrcp` and `mod_vosk`) and `switch_ivr_speak_text()` / `switch_ivr_play_file()`.
- **DTMF & Barge-In**: `switch_input_args_t` callback captures DTMF and speech-start events, immediately interrupting TTS playback when `barge_in == 1`.
- **ESL Events**: Emits custom `gclu::transition` and `gclu::action` events over Event Socket Library for observability.

## 3. Independent Test Harness
- **Unit Test**: C test runner feeding simulated `switch_event_t` ASR/DTMF payloads into `mod_gclu` with `../examples/restaurant-booking.gclu.json`.
- **Containerized Test**: FreeSWITCH + `mod_gclu.so` + `sipp` + mock HTTP action server verifying `order-status-ivr.gclu.json` end-to-end.
