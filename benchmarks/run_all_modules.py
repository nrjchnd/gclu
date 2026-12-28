#!/usr/bin/env python3
"""Build and run compile + functional call tests for every GCLU module in Docker."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPOSE = ROOT / "docker-compose.modules.yml"

MODULES = [
    "core",
    "common",
    "asterisk-unit",
    "freeswitch",
    "janus",
    "unimrcp",
    "opensips",
    "kamailio",
    "livekit",
    "websocket",
]


def main() -> int:
    # Build the shared module-runner image once
    subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), "build"],
        check=True,
    )

    results: list[tuple[str, int, float]] = []
    for mod in MODULES:
        print(f"\n==================== Testing {mod} ====================", flush=True)
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE), "run", "--rm", mod],
        )
        dt = time.perf_counter() - t0
        results.append((mod, proc.returncode, dt))

    print("\n==================== MODULE TEST SUMMARY ====================", flush=True)
    failed = 0
    for mod, rc, dt in results:
        status = "PASS" if rc == 0 else f"FAIL (rc={rc})"
        if rc != 0:
            failed += 1
        print(f"  {mod:15s}  {status:12s}  {dt:6.2f}s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
