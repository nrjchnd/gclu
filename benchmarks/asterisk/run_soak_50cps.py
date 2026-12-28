#!/usr/bin/env python3
"""Run a 10-minute 50 CPS soak test with periodic RTP media & JEPA probes."""
from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.request

SIPP_URL = "http://127.0.0.1:9102"
DURATION_S = 600
RATE_CPS = 50
TOTAL_CALLS = RATE_CPS * DURATION_S  # 30,000 calls


def media_probe_loop(stop_evt: threading.Event) -> None:
    while not stop_evt.is_set():
        try:
            subprocess.run(
                [
                    "sipp", "asterisk:5060",
                    "-sf", "/sipp/uac_media_dtmf.xml",
                    "-p", "5062",
                    "-r", "1",
                    "-m", "1",
                    "-nd",
                ],
                capture_output=True,
                timeout=15,
            )
        except Exception:
            pass
        stop_evt.wait(12.0)


def jepa_probe_loop(stop_evt: threading.Event) -> None:
    while not stop_evt.is_set():
        try:
            subprocess.run(
                [
                    "sipp", "asterisk:5060",
                    "-sf", "/sipp/uac_booking_jepa.xml",
                    "-p", "5063",
                    "-r", "2",
                    "-m", "4",
                    "-nd",
                ],
                capture_output=True,
                timeout=15,
            )
        except Exception:
            pass
        stop_evt.wait(5.0)


def main() -> None:
    stop_evt = threading.Event()
    media_th = threading.Thread(target=media_probe_loop, args=(stop_evt,), daemon=True)
    jepa_th = threading.Thread(target=jepa_probe_loop, args=(stop_evt,), daemon=True)
    media_th.start()
    jepa_th.start()

    print(
        f"Starting {DURATION_S}s soak test at {RATE_CPS} CPS ({TOTAL_CALLS} calls) "
        "+ 12s RTP media probes + 5s JEPA probes...",
        flush=True,
    )
    t0 = time.perf_counter()
    url = f"{SIPP_URL}/run?scenario=dtmf&rate={RATE_CPS}&total={TOTAL_CALLS}&l=500"
    with urllib.request.urlopen(url, timeout=DURATION_S + 120) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    stop_evt.set()
    media_th.join(timeout=5.0)
    jepa_th.join(timeout=5.0)

    print(f"Completed in {elapsed:.1f}s: {json.dumps(res)}", flush=True)


if __name__ == "__main__":
    main()
