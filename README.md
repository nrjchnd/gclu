# Graph-Compiled Language Understanding (GCLU)

**Conversation compiled. Intelligence precomputed. Execution deterministic.**

Graph-Compiled Language Understanding (GCLU) is a computational architecture for real-time voice, conversational IVR, and telecommunications NLU. Instead of running live large language models (LLMs) during active calls, GCLU uses an LLM **at compile time** to map domain knowledge, call recordings, policies, and APIs into a verified, immutable semantic graph (`.gclu.json`). At runtime, a lightweight deterministic interpreter (`libgclu_core`) executes conversations—empirically measured at **0.12–1.56 µs** per turn (`10`–`1,000` nodes, [`BENCHMARK_REPORT.md`](./benchmarks/BENCHMARK_REPORT.md))—with optional bounded **JEPA** predictive fallback and **zero live LLM dependency**.

> **Normative Reference:** [Unified Technical Specification — Version 0.3](./SPECIFICATION.md)

---

## Architecture Overview

```text
  COMPILE TIME (Offline, BYO LLM: Gemini / OpenAI / Anthropic / Ollama)
  ┌─────────────────────────────────────────────────────────────────────┐
  │  Call Recordings (.wav/.mp3) + Markdown KBs (.md) + OpenAPI Specs   │
  │                                  │                                  │
  │                                  ▼                                  │
  │       6-Stage Compiler (Analyze → Decompose → Graph → Verify)       │
  └──────────────────────────────────┬──────────────────────────────────┘
                                     │ Immutable .gclu.json + SHA-256
                                     ▼
  RUNTIME (Zero Live LLM, Deterministic Core + Optional JEPA Fallback)
  ┌─────────────────────────────────────────────────────────────────────┐
  │  Telephony / WebRTC Modules                                         │
  │  (Asterisk, FreeSWITCH, OpenSIPS, Kamailio, Janus, LiveKit, UniMRCP)│
  │                                  │                                  │
  │                                  ▼                                  │
  │  libgclu_core (C11 ABI) ──► Unique match? ──Yes──► Graph Transition │
  │                                  │                                  │
  │                                  No                                 │
  │                                  ▼                                  │
  │                      Optional JEPA Predictor                        │
  │                  (ONNX / gRPC, ≤50 ms deadline)                     │
  │                      │                   │                          │
  │                Valid & Confident   Uncertain / Unavailable          │
  │                      │                   │                          │
  │                      ▼                   ▼                          │
  │              Graph Transition    Precompiled Recovery               │
  └─────────────────────────────────────────────────────────────────────┘
```

---

## Repository Structure

| Path | Description | Status |
|---|---|---|
| [`SPECIFICATION.md`](./SPECIFICATION.md) | Unified GCLU Technical Specification (v0.3) covering compilation, runtime, JEPA fallback, distribution, and conformance | Tracked |
| [`compiler/`](./compiler/DESIGN.md) | Graph compiler, audio/transcript & `.md` KB decomposition pipeline, `.gclu.json` schema, and BYO LLM providers | Tracked |
| [`jepa/`](./jepa/DESIGN.md) | Optional JEPA predictive fallback stack (INT8 ONNX Runtime + `jepa_predictor.proto` gRPC sidecar) | Tracked |
| [`modules/`](./modules/DESIGN.md) | Portable `libgclu_core` C11 ABI, shared example graphs, and independent telephony/WebRTC module designs | Tracked |
| [`docs/`](./docs/README.md) | Use cases, graph compilation guide, and module integration/testing guides | Tracked |
| [`roadmap/`](./roadmap/README.md) | Phased implementation plans and trackers (Phases 1–7) | Tracked |
| `website/` | Full modern Next.js 15 web application, clickable demos, and AI-citation endpoints | Gitignored (local only) |
| `.archive/` | Starter specification drafts | Gitignored (local only) |

---

## Key Components

### 1. Graph Compiler (`compiler/`)
- **Inputs**: Uploaded call recordings (`.wav`, `.mp3`, `.opus`), call transcripts, Markdown knowledge bases (`.md`), SOPs, regulatory policies, and OpenAPI/JSON Schema action contracts.
- **Pipeline**: Ingestion & PII-scrubbed diarization (`faster-whisper`) → Domain Analysis → Semantic Decomposition → Conversation Graph Generation → Linguistic Mapping → Static Verification & Automated Simulation → Immutable `.gclu.json` Packaging.
- **BYO LLM Providers** ([`providers.example.yaml`](./compiler/providers.example.yaml)): Preconfigured for **Gemini** (`GEMINI_API_KEY`), **OpenAI** (`OPENAI_API_KEY`), **Anthropic** (`ANTHROPIC_API_KEY`), and **Local / Ollama** (`OLLAMA_BASE_URL`).
- **Contract**: [`compiler/schema/gclu-graph.schema.json`](./compiler/schema/gclu-graph.schema.json).

### 2. JEPA Predictive Fallback (`jepa/`)
- Invoked **only** when primary deterministic semantic matching cannot establish a unique, valid interpretation.
- Evaluates `(utterance, current_node, context)` against precompiled target-state embeddings for **permitted candidate states only**.
- Enforces strict confidence (`>= 0.72`), ambiguity margin (`>= 0.15`), and latency deadline (`50 ms` default) before `libgclu_core` accepts a candidate.
- Integrates via embedded ONNX Runtime or local gRPC/UDS sidecar ([`jepa_predictor.proto`](./jepa/proto/jepa_predictor.proto)).

### 3. Portable Core & Platform Modules (`modules/`)
All modules share [`modules/core/include/gclu_core.h`](./modules/core/include/gclu_core.h) (`libgclu_core`) and are independently testable against the shared example graphs in [`modules/examples/`](./modules/examples/):
- [`restaurant-booking.gclu.json`](./modules/examples/restaurant-booking.gclu.json) — Restaurant table reservation (`demo-bistro`): contextual disambiguation (e.g., `"eight"` as `party_size` vs. `reservation_time`), confirmation guards, DTMF fallback, and host transfer.
- [`order-status-ivr.gclu.json`](./modules/examples/order-status-ivr.gclu.json) — Retail order lookup (`demo-retail`): alphanumeric/numeric entity capture, HTTP API action dispatch, and retry recovery.

| Platform | Module | Integration Scope |
|---|---|---|
| **Asterisk** | [`modules/asterisk/`](./modules/asterisk/DESIGN.md) | Native `res_gclu.so` + `app_gclu.so` dialplan app, ASR/TTS/MRCP/DTMF & transfers |
| **FreeSWITCH** | [`modules/freeswitch/`](./modules/freeswitch/DESIGN.md) | Native `mod_gclu.so` session app, `mod_unimrcp`, DTMF barge-in & ESL events |
| **OpenSIPS** | [`modules/opensips/`](./modules/opensips/DESIGN.md) | SIP ingress tenant/graph resolution, `X-GCLU-*` headers & admission control |
| **Kamailio** | [`modules/kamailio/`](./modules/kamailio/DESIGN.md) | SIP signalling, `dispatcher` load balancing, `rtpengine` & tenant policy |
| **Janus Gateway** | [`modules/janus/`](./modules/janus/DESIGN.md) | Native `libjanus_gclu.so` WebRTC audio + DataChannel plugin |
| **LiveKit** | [`modules/livekit/`](./modules/livekit/DESIGN.md) | LiveKit Agents worker (WebRTC audio, VAD, streaming ASR/TTS & `libgclu_core` FFI) |
| **UniMRCP** | [`modules/unimrcp/`](./modules/unimrcp/DESIGN.md) | MRCPv2 `DEFINE-GRAMMAR`, `RECOGNIZE`, and `SPEAK` adapter |

---

## Documentation

- [Documentation Index](./docs/README.md)
- [Use Cases](./docs/use-cases.md)
- [How to Compile Graphs](./docs/how-to-compile-graphs.md)
- [How to Integrate & Test Platform Modules](./docs/how-to-integrate-modules.md)
- [Unified Technical Specification (v0.3)](./SPECIFICATION.md)

---

## Core Design Principles

1. **Zero Live LLM Dependency**: No generative language model is required on any runtime execution path.
2. **Deterministic Authority**: `libgclu_core` owns all state transitions, guard evaluations, entity validations, and business actions.
3. **Platform Independence**: A compiled `.gclu.json` graph produces identical transitions and outcomes across every supported telephony and WebRTC runtime.
4. **Immutable & Versioned**: Active sessions stay pinned to the graph revision selected at call start; new revisions roll out without interrupting live calls.
