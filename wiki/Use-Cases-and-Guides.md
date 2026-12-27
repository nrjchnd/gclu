# GCLU Use Cases

## 1. Deterministic Enterprise IVR & Call Containment
- **Problem**: Traditional DTMF trees frustrate callers; live-LLM voicebots introduce unpredictable hallucinations, high per-minute inference costs, and compliance risk.
- **GCLU Solution**: Compile call recordings, SOPs, and `.md` FAQs into an auditable `.gclu.json` graph executed natively inside **Asterisk** or **FreeSWITCH** with zero live LLM calls.

## 2. Restaurant Table Booking & Hospitality Reservations
- **Problem**: Callers frequently correct themselves (*"Make it eight... actually eight-thirty pm"*) or give ambiguous numbers (*"eight"*).
- **GCLU Solution**: Contextual state management interprets `"eight"` based on the active node (`n_collect_party_size` vs. `n_collect_time`), validates business rules, and confirms before calling the reservation API (see `modules/examples/restaurant-booking.gclu.json`).

## 3. Order Status & Account Self-Service
- **Problem**: High-volume transactional queries require strict entity validation, API timeouts, and reliable DTMF fallback in noisy environments.
- **GCLU Solution**: Dual speech + DTMF capture with bounded retries and deterministic API error recovery (see `modules/examples/order-status-ivr.gclu.json`).

## 4. Browser & In-App WebRTC Voice Assistants
- **Problem**: Real-time web apps need synchronized voice + UI state without exposing backend LLM prompts or incurring latency spikes.
- **GCLU Solution**: **Janus Gateway** and **LiveKit** modules stream audio, execute `libgclu_core`, and emit structured node transitions over WebRTC data channels.

## 5. Multi-Tenant Carrier & CPaaS Routing
- **Problem**: Carriers and CPaaS providers host thousands of tenants with strict revision isolation.
- **GCLU Solution**: **OpenSIPS** and **Kamailio** resolve `(tenant_id, graph_id, revision)` at SIP ingress, pinning active calls to immutable graph revisions while new revisions roll out safely.
# How to Compile GCLU Graphs

## 1. Prepare Your Inputs
Gather your domain materials into a working input folder:
- `kb/*.md`: Product docs, FAQs, SOPs, and escalation policies in Markdown.
- `calls/`: Recorded call samples (`.wav`, `.mp3`, `.opus`) or transcripts (`.jsonl`, `.txt`).
- `apis/openapi.yaml`: API contracts for allowed business actions.

## 2. Configure Your BYO LLM Provider
Copy [`compiler/providers.example.yaml`](../compiler/providers.example.yaml) and set the environment variable for your chosen provider:
- **Gemini**: `export GEMINI_API_KEY="..."`
- **OpenAI**: `export OPENAI_API_KEY="..."`
- **Anthropic**: `export ANTHROPIC_API_KEY="..."`
- **Local (Ollama)**: `ollama serve` (uses `http://localhost:11434`, no external API key required)

## 3. Run the 6-Stage Compilation Pipeline
1. **Ingest & Decompose**: Transcribe/diarize audio calls and parse `.md` KBs into atomic semantic components.
2. **Generate & Map**: Build the directed conversation graph and precompile exact, synonym, pattern, and DTMF matching rules.
3. **Verify & Simulate**: Run static reachability/loop checks and simulated caller conversations.
4. **Package**: Output an immutable `<graph_id>.gclu.json` package + SHA-256 checksum (and optional `.jepa.bin` target-state index).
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
