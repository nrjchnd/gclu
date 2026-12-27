# JEPA Predictive Fallback Stack (`jepa/`)

## 1. Purpose

The `jepa/` component provides the optional, conditional **Joint-Embedding Predictive Architecture (JEPA)** fallback service described in **Section 7** of [SPECIFICATION.md](../SPECIFICATION.md).

It is invoked **only** when primary deterministic semantic matching in `libgclu_core` cannot establish a unique, valid interpretation (no match, multiple plausible matches, indirect phrasing, or ambiguous context). It never executes transitions itself and has **zero live LLM dependency**.

---

## 2. How It Works with Open-Source Modules

All platform modules (`asterisk`, `freeswitch`, `opensips`, `kamailio`, `janus`, `livekit`, `unimrcp`) share the same integration path through `libgclu_core` or the `jepa-server` sidecar:

1. **Compile Time (Precomputed Target Embeddings)**
   - During Stage 6 of `compiler/`, each semantic node's `semantic_summary`, prompt, and valid transitions are encoded into fixed-dimension latent vectors (`d = 384`) and stored in a sidecar index (`<graph_id>.jepa.bin` / `safetensors`).
2. **Runtime (Sub-15 ms Conditional Inference)**
   - When `libgclu_core` hits an unresolved utterance, it sends `(utterance, current_node_id, context_summary, permitted_candidate_node_ids[])` to the JEPA predictor over:
     - **Option A — Embedded ONNX Runtime (C/C++ API)**: Linked directly into `libgclu_core` for zero-network, in-process inference inside Asterisk, FreeSWITCH, or Janus.
     - **Option B — Local Sidecar (`jepa-server`)**: gRPC over Unix Domain Socket (`/run/gclu/jepa.sock`) or HTTP/2 (`127.0.0.1:50051`) for shared multi-worker access from Kamailio, OpenSIPS, LiveKit, or UniMRCP.
3. **Strict Validation & Deadline**
   - Default execution deadline: **50 ms** (configurable per tenant).
   - If the predictor times out, is unavailable, or returns confidence/margin below threshold, `libgclu_core` immediately routes to the graph's precompiled `recovery` or `clarify` path.

---

## 3. Model & Runtime Stack

| Component | Technology | Notes |
|---|---|---|
| **Utterance Encoder** | Distilled MiniLM / BGE-small (`all-MiniLM-L6-v2` or `bge-small-en-v1.5`) | Quantised INT8 ONNX model (~25 MB) for fast CPU inference |
| **Context Encoder** | Lightweight MLP / GRU over `(active_node_emb, entity_flags, last_turn_emb)` | Captures state-dependent meaning (e.g., *"eight"* as quantity vs. time) |
| **JEPA Predictor Head** | 2-layer residual projection (`[utterance_emb; context_emb] -> z_pred`) | Predicts target state representation in the shared latent space |
| **Scoring & Calibration** | Cosine similarity against `permitted_candidate_node_ids` + temperature scaling (Platt/isotonic) | Enforces `confidence >= min_confidence` and `(top1 - top2) >= min_margin` |
| **Inference Engine** | ONNX Runtime (`onnxruntime` C++ & Python) | Runs on CPU (AVX2/AVX-512) or GPU without PyTorch in production |
| **Training Pipeline** | PyTorch + InfoNCE / VICReg-style latent prediction loss | Offline only; trained on compiled graph paraphrases + Section 14 runtime logs |

---

## 4. Acceptance & Safety Contract

A prediction is **only** accepted by `libgclu_core` when all conditions hold:
- `candidate_node_id` is in the caller-permitted transition set from `current_node_id`.
- `confidence >= 0.72` (configurable per graph/edge).
- `top1_confidence - top2_confidence >= 0.15` (ambiguity margin).
- All edge `guards` and required `entities` are satisfied (or `requires_confirmation: true` triggers an explicit confirmation node).

---

## 5. Folder Layout (Target Implementation)

```text
jepa/
├── DESIGN.md
├── proto/
│   └── jepa_predictor.proto    # gRPC contract for sidecar mode
├── src/gclu_jepa/
│   ├── server.py               # Fast gRPC/UDS + HTTP health/predict server
│   ├── runtime_onnx.py         # ONNX Runtime inference + candidate ranking
│   ├── indexer.py              # Compile-time target-state embedding generator
│   └── train/
│       ├── dataset.py          # Builds contrastive pairs from .gclu.json + logs
│       ├── model.py            # JEPA predictor architecture
│       └── export_onnx.py      # INT8 quantisation & ONNX export
└── tests/
```
