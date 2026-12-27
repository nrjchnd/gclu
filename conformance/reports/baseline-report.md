# GCLU Baseline Conformance Report

- **Runtime**: `libgclu_core`
- **Total Cases**: 7
- **Passed**: 7/7

| Case | Kind | Status | Details |
|---|---|---|---|
| `order-status-lookup` | golden | PASS | All 3 turns matched |
| `restaurant-disambiguation` | golden | PASS | All 5 turns matched |
| `restaurant-recovery-escalation` | golden | PASS | All 5 turns matched |
| `revision-pinning` | golden | PASS | Session 1 pinned to 2026.12.27-1; session 2 on 2026.12.27-2 |
| `reject_bad_sha256` | negative | PASS | load_graph_file returned rc=-2 |
| `reject_malformed_json` | negative | PASS | malformed JSON returned rc=-3 |
| `reject_unknown_tenant` | negative | PASS | unknown tenant returned NULL session |
