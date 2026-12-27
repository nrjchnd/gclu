# Compiler & BYO LLM Stack

The `compiler/` package converts uploaded call recordings (`.wav`, `.mp3`, `.opus`), transcripts, Markdown knowledge bases (`.md`), SOPs, and OpenAPI 3.x action specs into verified `.gclu.json` packages.

## 6-Stage Compilation Pipeline
1. **Domain Analysis**: Consolidates call-sample insights, `.md` KBs, and API contracts into a domain manifest.
2. **Semantic Decomposition**: Extracts atomic intents, typed entities, context variables, guards, business actions, and terminal outcomes.
3. **Conversation Graph Generation**: Builds the directed graph with bounded retry limits, recovery nodes, and escalation paths.
4. **Linguistic Mapping**: Generates exact expressions, normalised forms, synonyms, regex patterns, and DTMF mappings per edge.
5. **Verification & Simulation**: Runs static reachability, cycle, ambiguous-edge, and schema checks, then simulates conversations against `libgclu_core`.
6. **Packaging**: Emits `<graph_id>.gclu.json` and a deterministic LF-normalised `.gclu.sha256` checksum.

## BYO LLM Providers (`compiler/providers.example.yaml`)
- **Gemini**: `GEMINI_API_KEY` (`gemini-2.5-pro` / `gemini-2.5-flash`)
- **OpenAI**: `OPENAI_API_KEY` (`gpt-4o` / `gpt-4o-mini`)
- **Anthropic**: `ANTHROPIC_API_KEY` (`claude-sonnet-4-20250514` / `claude-3-5-haiku-20241022`)
- **Local / Ollama**: `OLLAMA_BASE_URL` (`http://localhost:11434`, e.g., `qwen2.5:32b` / `qwen2.5:7b`)
