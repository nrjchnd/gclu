# LiveKit Module (`modules/livekit/`)

## 1. Integration Type
LiveKit Agents worker (Go or Python/TypeScript) embedding `libgclu_core` via CGo / `ctypes` / N-API FFI, plus optional gRPC connection to `jepa-server`.

## 2. Real-Time Audio & Room Hooks
- **Room Participation**: Joins LiveKit rooms on dispatch, subscribes to caller audio tracks, and runs Silero VAD + end-of-turn detection.
- **Streaming ASR/TTS**: Feeds final ASR transcripts into `gclu_session_step()` and synthesises `response_text` (or plays `audio_ref`) back to the room audio track with barge-in cancellation.
- **Data Messages**: Publishes deterministic node-transition telemetry to room data channels for frontend observability.

## 3. Independent Test Harness
- **Simulated Room / CLI Test**: Runs the LiveKit worker in text/mock-audio test mode against `../examples/restaurant-booking.gclu.json` and `../examples/order-status-ivr.gclu.json`, verifying identical state transitions to the C modules.
