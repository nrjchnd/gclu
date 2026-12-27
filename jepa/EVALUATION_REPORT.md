# Phase 6 JEPA Evaluation Report

**Environment:** Throwaway `ubuntu:24.04` Docker container (WSL2), `libgclu_core.so` + `gclu_jepa.server`.

## Coverage Comparison (Phase 5 Baseline vs. Phase 6 JEPA)

| Mode | Total Cases | Matched | Resolution Rate | Notes |
|---|---|---|---|---|
| **Core Only (Phase 5 Baseline)** | 10 | 7 | **70.0%** | Direct exact/synonym/pattern/DTMF matching |
| **Core + JEPA Fallback (Phase 6)** | 10 | 9 | **90.0%** | **+20.0% uplift** (`2` JEPA-resolved indirect utterances; out-of-context `"eight"` safely rejected) |

## Fault-Injection Verification
- **Timeout (`150 ms` server delay vs. `50 ms` client deadline)**: `libgclu_core` aborted socket read at 50 ms, set `used_jepa_fallback = 0`, and preserved `n_greet` state (`fault_injection_timeout_passed: true`).
- **Unavailable (`ConnectionRefused`)**: `libgclu_core` fell back deterministically without crash or state corruption (`fault_injection_unavailable_passed: true`).
