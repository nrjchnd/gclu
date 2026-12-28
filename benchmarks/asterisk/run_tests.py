#!/usr/bin/env python3
"""Run the GCLU Asterisk + SIPp + JEPA benchmark suite and print summary metrics."""
from __future__ import annotations

import json
import sys
import urllib.request

SIPP_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9102"

PHASES = [
    ("dtmf", 10, 40),
    ("jepa", 10, 30),
    ("transfer", 10, 20),
    ("dtmf", 25, 75),
]

for scenario, rate, total in PHASES:
    url = f"{SIPP_URL}/run?scenario={scenario}&rate={rate}&total={total}"
    with urllib.request.urlopen(url, timeout=180) as resp:
        r = json.loads(resp.read().decode("utf-8"))
    st = r["stats"]
    print(
        f"phase={scenario:8s} rate={rate:2d}cps total={total:3d} "
        f"rc={r['returncode']} cum_succ={st['calls_successful_total']} "
        f"cum_fail={st['calls_failed_total']} last_rtd_ms={st['response_time_ms']:.2f}"
    )
