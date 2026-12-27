# GCLU Documentation (`docs/`)

Welcome to the documentation for **Graph-Compiled Language Understanding (GCLU)**.

- [**Production readiness review and delivery plan**](./production-readiness.md) covers observed failures, performance measurements, release gates and rollout.
- [**Production readiness tracker**](./production-readiness-tracker.md) assigns implementation work to parallel agents and records dependencies, acceptance checks and cleanup.

- [**Use Cases**](./use-cases.md): Enterprise IVR, restaurant table booking, order self-service, WebRTC assistants, and multi-tenant carrier routing.
- [**How to Compile Graphs**](./how-to-compile-graphs.md): Preparing call samples, `.md` knowledge bases, and BYO LLM keys (Gemini, OpenAI, Anthropic, Ollama) to build verified `.gclu.json` packages.
- [**How to Integrate Modules**](./how-to-integrate-modules.md): Running `libgclu_core`, enabling optional JEPA fallback, and testing platform modules independently.
- [**Unified Technical Specification**](../SPECIFICATION.md): The normative architecture and conformance specification.
