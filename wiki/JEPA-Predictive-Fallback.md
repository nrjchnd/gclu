# JEPA Predictive Fallback

When primary deterministic semantic matching in `libgclu_core` cannot establish a unique valid transition, the runtime may conditionally invoke the JEPA predictor.

## Runtime Guarantees
- **Permitted-Candidate Filtering**: Scores only valid outgoing edges from the active node.
- **Confidence & Margin Gating**: Requires `confidence >= 0.72` and `top1 - top2 >= 0.15`.
- **OOD Raw-Similarity Floor**: Rejects out-of-distribution utterances (`min_raw_similarity = 0.22`) before softmax normalization.
- **Strict Deadline**: Enforces a `50 ms` socket timeout (`SO_RCVTIMEO` / `SO_SNDTIMEO`) over TCP or Unix Domain Socket (`unix://`). On timeout or unavailability, `libgclu_core` falls back deterministically to the graph's recovery path.

## Evaluation Summary (`jepa/EVALUATION_REPORT.md`)
| Mode | Matched | Resolution Rate | Notes |
|---|---|---|---|
| Core Only (Baseline) | 7 / 10 | 70.0% | Direct exact/synonym/pattern/DTMF matching |
| Core + JEPA Fallback | 9 / 10 | 90.0% | +20.0% uplift; out-of-context and OOD inputs safely rejected |
