# GCLU Performance Benchmark Report (Phase 5)

**Environment:** Throwaway `ubuntu:24.04` Docker container (WSL2), GCC 13.3.0 (`-O3` Release).

## 1. Per-Turn Graph Traversal Latency (`libgclu_core`)

| Graph Size | Iterations | p50 (µs) | p95 (µs) | p99 (µs) |
|---|---|---|---|---|
| 10 nodes | 5,000 | 0.12 µs | 0.15 µs | 0.34 µs |
| 100 nodes | 5,000 | 0.21 µs | 0.29 µs | 0.38 µs |
| 1,000 nodes | 2,000 | 0.83 µs | 1.56 µs | 1.67 µs |

*Sub-millisecond (`< 1,000 µs`) graph traversal is empirically verified across all tested graph sizes.*

## 2. Multi-Threaded Concurrency & Memory Footprint

- **Workload**: 8 threads × 1,250 full 5-turn `restaurant-booking.gclu.json` sessions (**10,000 sessions** held open simultaneously before cleanup).
- **Elapsed Time**: `0.0830 s`
- **Throughput**: **`120,548.6 sessions/sec`**
- **Peak RSS Delta**: `13,744 KB` (~1.37 KB per active session).

## 3. Baseline Direct Semantic Resolution (Without JEPA)

- **Held-out set (`eval_baseline_accuracy.py`)**: `7 / 10` (**70.0%** direct resolution rate).
- **Unmatched cases**: 3 indirect/paraphrased utterances (*"can we grab a spot for dinner tonight"*, *"reception or someone at the front desk please"*, *"table for a few of us around eight"*), establishing the baseline for Phase 6 JEPA uplift.
