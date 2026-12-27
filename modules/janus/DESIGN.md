# Janus Gateway Module (`modules/janus/`)

## 1. Integration Type
Native C Janus plugin (`libjanus_gclu.so`) implementing `janus_plugin` and linking directly to `libgclu_core`.

## 2. WebRTC & Media Hooks
- **Audio & DataChannel**: Receives Opus/PCM RTP frames from WebRTC PeerConnection (`incoming_rtp`), performs VAD/end-of-speech segmentation, and streams to configured ASR.
- **Dual-Mode Input**: Accepts both recognised speech (`GCLU_INPUT_SPEECH`) and WebRTC DataChannel JSON/DTMF events (`GCLU_INPUT_DTMF`).
- **Response Delivery**: Streams TTS audio back via `outgoing_rtp` and sends structured state/transcript events over the Janus DataChannel for browser UI sync.

## 3. Independent Test Harness
- **Plugin Harness**: Headless WebRTC/DataChannel test client connecting to Janus `janus.plugin.gclu` and running scripted turns against `../examples/restaurant-booking.gclu.json`.
