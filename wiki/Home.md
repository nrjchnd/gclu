# Graph-Compiled Language Understanding (GCLU)

> **Conversation compiled. Intelligence precomputed. Execution deterministic.**

GCLU is a computational architecture for real-time voice, conversational IVR, and telecommunications natural language understanding. Large language models (LLMs) are used **at compile time** to map call recordings, Markdown knowledge bases, SOPs, and OpenAPI specs into a verified, immutable semantic graph (`.gclu.json`). At runtime, `libgclu_core` executes conversations deterministically with **zero live LLM dependency** and optional bounded **JEPA** predictive fallback.

## Verified Performance Highlights
- **Graph Traversal Latency (`libgclu_core`)**: `0.13 µs` p50 / `0.16 µs` p95 (`10` nodes), `0.20 µs` p50 / `0.29 µs` p95 (`100` nodes), `0.95 µs` p50 / `1.80 µs` p95 (`1,000` nodes).
- **Concurrency**: `463,856.7 sessions/sec` across 8 threads (`10,000` full 5-turn sessions in `0.0216 s`, `13,628 KB` RSS delta).
- **JEPA Fallback Uplift**: `90.0%` (`9/10`) vs. `70.0%` (`7/10`) direct-matching baseline, with `50 ms` timeout fault-injection and OOD rejection verified.

## Wiki Navigation
- [[Technical-Specification|Technical Specification (v0.3)]]: Complete normative architecture and conformance requirements.
- [[Compiler-and-BYO-LLM|Compiler & BYO LLM Stack]]: 6-stage compilation pipeline and Gemini, OpenAI, Anthropic, and Ollama providers.
- [[JEPA-Predictive-Fallback|JEPA Predictive Fallback]]: Conditional latent-space fallback, OOD gating, and fault-injection safety.
- [[Platform-Modules|Platform Modules]]: Asterisk (Stasis), FreeSWITCH (ESL), OpenSIPS, Kamailio, Janus, LiveKit, and UniMRCP.
- [[Performance-Benchmarks|Performance Benchmarks]]: Reproducible latency, memory, and concurrency measurements.
- [[Use-Cases-and-Guides|Use Cases & Guides]]: Enterprise IVR, restaurant table booking, order lookup, and WebRTC assistants.
- [[Website-and-Interactive-Demo|Website & 3D Interactive Demo]]: Light-themed Next.js 15 app with Three.js WebGL graph, pre-canned neural audio, and `/llms.txt`.
