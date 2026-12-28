#!/usr/bin/env python3
"""Stepped SIPp load-to-failure ramp against Asterisk + GCLU + JEPA."""
from __future__ import annotations

import json
import sys
import time
import urllib.request

SIPP_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9102"
AST_METRICS_URL = "http://asterisk:9101/metrics"


def get_ast_snapshot() -> dict[str, float]:
    out: dict[str, float] = {}
    with urllib.request.urlopen(AST_METRICS_URL, timeout=5) as resp:
        for line in resp.read().decode("utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            k, v = line.rsplit(" ", 1)
            out[k] = float(v)
    return out


# Ramp CPS in steps until SIPp reports failed calls or Asterisk reports failures/breaches
STEPS = [
    ("dtmf", 50, 150, 500),
    ("dtmf", 100, 300, 500),
    ("jepa", 100, 300, 500),
    ("dtmf", 200, 600, 1000),
    ("dtmf", 350, 1000, 1500),
    ("dtmf", 500, 1500, 2000),
    ("dtmf", 750, 2000, 3000),
]

prev_fail = 0
prev_breaches = 0
before = get_ast_snapshot()
prev_fail = int(before.get('gclu_calls_outcome_total{outcome="failed"}', 0))
prev_breaches = sum(
    int(v) for k, v in before.items() if k.startswith("gclu_estimate_breaches_total")
)

for scenario, rate, total, max_conc in STEPS:
    s_before_fail = None
    url = f"{SIPP_URL}/run?scenario={scenario}&rate={rate}&total={total}&l={max_conc}"
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=180) as resp:
        r = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    st = r["stats"]

    ast = get_ast_snapshot()
    ast_fail = int(ast.get('gclu_calls_outcome_total{outcome="failed"}', 0))
    ast_breaches = sum(
        int(v) for k, v in ast.items() if k.startswith("gclu_estimate_breaches_total")
    )
    delta_ast_fail = ast_fail - prev_fail
    delta_breaches = ast_breaches - prev_breaches
    prev_fail = ast_fail
    prev_breaches = ast_breaches

    print(
        f"step={scenario:4s} target_cps={rate:3d} total={total:4d} elapsed={elapsed:5.2f}s "
        f"sipp_rc={r['returncode']} cum_sipp_fail={st['calls_failed_total']} "
        f"last_rtd_ms={st['response_time_ms']:6.2f} "
        f"ast_fail_delta={delta_ast_fail} ast_breach_delta={delta_breaches}",
        flush=True,
    )

    if r["returncode"] != 0 or delta_ast_fail > 0:
        print(f"\nFAILURE THRESHOLD REACHED at {rate} CPS ({scenario})!", flush=True)
        break
