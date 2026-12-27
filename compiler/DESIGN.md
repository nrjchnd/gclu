# GCLU Graph Compiler (`compiler/`)

## 1. Purpose

The `compiler/` component transforms unstructured and semi-structured enterprise knowledge (uploaded call samples, Markdown knowledge bases (`.md`), SOPs, FAQs, OpenAPI specifications, and business rules) into an immutable, verified, deterministic `.gclu.json` executable conversation graph.

It implements **Sections 3, 4, 5, and 14** of [SPECIFICATION.md](../SPECIFICATION.md).

---

## 2. Technology Stack & Infrastructure

| Layer | Choice | Rationale |
|---|---|---|
| **Language & Runtime** | Python 3.12+ | First-class ecosystem for LLM SDKs, audio/NLP pipelines, graph verification, and async I/O |
| **API & CLI** | FastAPI + Typer | Supports both CI/CD CLI compilation (`gclu compile`) and Web/Studio upload APIs |
| **Validation & Schemas** | Pydantic v2 + JSON Schema | Strict typed intermediate representation (IR) for semantic nodes, edges, guards, entities, and actions |
| **Graph Analysis** | NetworkX + custom static verifier | Reachability, cycle/unbounded-loop detection, dead-end checks, and guard/entity conflict analysis |
| **Audio Transcription** | `faster-whisper` (local) / Deepgram (optional) | Converts uploaded `.wav`/`.mp3`/`.opus` call recordings into diarized, turn-segmented transcripts |
| **Speaker Diarization** | Stereo channel split (agent/caller) or `pyannote.audio` | Separates caller utterances from agent prompts for accurate intent & transition mining |
| **Document Parsing** | `markdown-it-py` + OpenAPI/YAML parsers | Structured ingestion of `.md` KBs, SOPs, policy tables, and API specs |
| **Artifact Storage** | Local filesystem / S3-compatible object store + SQLite/Postgres | Stores raw uploads, intermediate IR, compiled `.gclu.json` packages, SHA-256 manifests, and simulation reports |

---

## 3. Input Decomposition Pipeline

### 3.1 Supported Inputs
1. **Uploaded Call Samples**
   - Audio recordings (`.wav`, `.mp3`, `.ogg`, `.opus`)
   - Pre-transcribed call logs (`.json`, `.jsonl`, `.txt`, `.csv`)
   - Runtime observation logs (unmatched utterances, escalations, JEPA fallback resolutions from `SPECIFICATION.md` Section 14)
2. **Knowledge Base & Business Information**
   - Markdown (`.md`) knowledge bases, FAQs, and product/service docs
   - Standard Operating Procedures (SOPs) and escalation policies
   - Regulatory and compliance constraints (`.md` / `.yaml`)
3. **Technical Contracts**
   - OpenAPI 3.x / JSON Schema definitions for allowed **Business Actions** (auth rules, input schemas, failure codes, timeouts)
   - Entity validation rules (regex, enums, ranges, date/time formats)

### 3.2 Decomposition Stages
1. **Ingestion & Normalisation**
   - Audio files are resampled to 16 kHz mono/stereo, diarized into `caller` and `agent` turns, and PII-redacted (configurable regex/NER scrubber) before LLM analysis.
   - Markdown KBs are parsed by heading hierarchy into atomic policy/FAQ chunks with source provenance (`file#heading`).
2. **Call-Sample Mining**
   - Extracts observed caller intents, paraphrase clusters, multi-turn corrections (e.g., *"actually make it eight"*), interruptions, ambiguity patterns, and real-world failure/escalation triggers.
3. **Domain & Policy Merging**
   - Reconciles empirical call-sample flows against authoritative SOPs, business rules, and API specs so undocumented agent workarounds are flagged and policy constraints are enforced.

---

## 4. Six-Stage Compilation Pipeline

1. **Domain Analysis**: Consolidates mined call-sample insights, `.md` KBs, SOPs, and API contracts into a domain manifest.
2. **Semantic Decomposition**: Extracts atomic intents, entities, context variables, guards, business actions, responses, and terminal outcomes.
3. **Conversation Graph Generation**: Synthesises the directed graph (entry nodes, decision points, collection states, reusable subgraphs, recovery nodes, terminal nodes) with bounded retries.
4. **Linguistic Mapping**: Generates exact expressions, normalised forms, synonym groups, token patterns, parameterised templates, compiled grammars (ABNF/SRGS/regex), and entity extraction rules per state.
5. **Verification & Simulation**:
   - **Static checks**: Reachability from entry, no orphaned nodes, no unbounded loops without retry counters, guard/entity type soundness, unambiguous transitions, recovery/escalation coverage.
   - **Automated simulation**: Runs synthetic caller personas + held-out call-sample transcripts through `libgclu_core` to verify deterministic outcomes and policy compliance.
6. **Compilation & Packaging**: Emits an immutable `.gclu.json` package + SHA-256 checksum + optional precomputed JEPA target-state embedding index.

---

## 5. BYO LLM / API Key Provider Layer

All LLM calls route through a unified `LLMProvider` interface (`compiler/providers/`) supporting structured JSON-schema output, retries, token accounting, and per-stage model routing.

| Provider ID | SDK / Transport | Auth / Env Config | Recommended Roles |
|---|---|---|---|
| `gemini` | `google-genai` | `GEMINI_API_KEY` | Graph generation, domain analysis, simulation |
| `openai` | `openai` | `OPENAI_API_KEY` | Graph generation, semantic decomposition |
| `anthropic` | `anthropic` | `ANTHROPIC_API_KEY` | Policy verification, complex SOP decomposition |
| `ollama` | Ollama REST / OpenAI-compatible | `OLLAMA_BASE_URL` (default `http://localhost:11434`) | Air-gapped / local compilation, paraphrase expansion |

See [`providers.example.yaml`](./providers.example.yaml) for preconfigured profiles and stage-level routing.

---

## 6. Folder Layout (Target Implementation)

```text
compiler/
├── DESIGN.md
├── providers.example.yaml
├── schema/
│   └── gclu-graph.schema.json
├── src/gclu_compiler/
│   ├── cli.py                  # Typer CLI (ingest, compile, verify, simulate)
│   ├── api.py                  # FastAPI endpoints for studio/CI uploads
│   ├── ingest/
│   │   ├── audio.py            # faster-whisper + diarization + PII scrubbing
│   │   ├── markdown_kb.py      # .md KB & SOP parser
│   │   └── openapi.py          # Business action contract importer
│   ├── providers/
│   │   ├── base.py             # Unified structured-output LLM interface
│   │   ├── gemini.py
│   │   ├── openai.py
│   │   ├── anthropic.py
│   │   └── ollama.py
│   ├── stages/
│   │   ├── s1_domain_analysis.py
│   │   ├── s2_decomposition.py
│   │   ├── s3_graph_gen.py
│   │   ├── s4_linguistic_map.py
│   │   ├── s5_verify.py
│   │   └── s6_package.py
│   └── models/
│       └── graph_ir.py         # Pydantic v2 IR matching gclu-graph.schema.json
└── tests/
```
