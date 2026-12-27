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
