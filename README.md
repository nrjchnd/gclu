# GCLU Workspace Architecture

This repository implements the [Graph-Compiled Language Understanding (GCLU) Unified Technical Specification](./SPECIFICATION.md) as independent, modular components.

## Component Layout

| Folder | Purpose | Visibility |
|---|---|---|
| [`compiler/`](./compiler/DESIGN.md) | Graph compiler, call-sample & Markdown KB decomposition, BYO LLM providers (Gemini, OpenAI, Anthropic, Ollama) | Tracked |
| [`jepa/`](./jepa/DESIGN.md) | Optional JEPA predictive fallback service, ONNX runtime, and open-source module integration | Tracked |
| [`modules/`](./modules/DESIGN.md) | Portable `libgclu_core` engine, example graphs, and independent telephony/WebRTC modules (Asterisk, FreeSWITCH, OpenSIPS, Kamailio, Janus, LiveKit, UniMRCP) | Tracked |
| [`docs/`](./docs/README.md) | Use cases, compilation how-tos, and module integration guides | Tracked |
| `website/` | Full modern web application & interactive graph explorer | Gitignored (local only) |
