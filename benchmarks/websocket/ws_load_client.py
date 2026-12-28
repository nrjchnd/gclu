#!/usr/bin/env python3
"""Concurrent wss:// load client with binary G.711 u-law audio + waveform SNR/NCC check."""
from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import sys
import time
from pathlib import Path

import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent / "media"))
sys.path.insert(0, "/src/media")
from waveform_check import compare_waveforms, load_pcm


async def run_one_call(
    idx: int,
    url: str,
    token: str,
    ssl_ctx: ssl.SSLContext | None,
    audio_bytes: bytes,
    use_jepa: bool,
    capture_media: bool,
) -> bool:
    async with websockets.connect(f"{url}/?token={token}", ssl=ssl_ctx) as ws:
        await ws.send(json.dumps({
            "type": "session.start",
            "tenant_id": "demo-bistro",
            "graph_id": "restaurant-booking",
            "call_id": f"ws-load-{idx}",
            "capture_media": "1" if capture_media else "0",
        }))
        # Drain greeting barge_in.flush + turn.result
        for _ in range(2):
            _ = await ws.recv()

        # Stream binary 20ms G.711 u-law audio frames (160 bytes each)
        for off in range(0, len(audio_bytes), 160):
            await ws.send(audio_bytes[off : off + 160])
            await asyncio.sleep(0.002)

        if use_jepa:
            await ws.send(json.dumps({"type": "input.speech", "text": "can we grab a spot for dinner"}))
        else:
            await ws.send(json.dumps({"type": "input.dtmf", "digit": "1"}))
        _ = await ws.recv()
        _ = await ws.recv()

        for d in ("8", "8", "1"):
            await ws.send(json.dumps({"type": "input.dtmf", "digit": d}))
            while True:
                pkt = json.loads(await ws.recv())
                if pkt.get("type") == "turn.result":
                    if pkt.get("outcome") in ("terminal", "transfer"):
                        return pkt.get("node_id") == "n_done"
                    if pkt.get("outcome") == "action":
                        continue
                    break
        return True


async def main_async(args: argparse.Namespace) -> int:
    ssl_ctx = ssl._create_unverified_context() if args.url.startswith("wss://") else None
    ulaw_path = Path(args.ulaw)
    ref_wav = Path(args.ref_wav)
    audio_bytes = ulaw_path.read_bytes()

    sem = asyncio.Semaphore(args.concurrency)
    ok_count = 0
    fail_count = 0

    async def worker(i: int) -> None:
        nonlocal ok_count, fail_count
        async with sem:
            try:
                ok = await run_one_call(
                    i,
                    args.url,
                    args.token,
                    ssl_ctx,
                    audio_bytes,
                    use_jepa=(i % 4 == 0),
                    capture_media=(i == 0),
                )
                if ok:
                    ok_count += 1
                else:
                    fail_count += 1
            except Exception as exc:
                fail_count += 1
                print(f"call {i} error: {exc}", file=sys.stderr)

    t0 = time.perf_counter()
    await asyncio.gather(*(worker(i) for i in range(args.calls)))
    dt = time.perf_counter() - t0

    cap_path = Path(args.captured)
    wf_res = {"ok": False, "error": "not_captured"}
    if cap_path.exists() and ref_wav.exists():
        wf_res = compare_waveforms(load_pcm(ref_wav), load_pcm(cap_path))

    summary = {
        "calls": args.calls,
        "concurrency": args.concurrency,
        "ok": ok_count,
        "failed": fail_count,
        "elapsed_s": round(dt, 2),
        "cps": round(args.calls / max(dt, 1e-6), 2),
        "waveform_check": wf_res,
    }
    print(json.dumps(summary, indent=2))
    return 0 if (fail_count == 0 and wf_res.get("ok")) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="wss://127.0.0.1:8443")
    ap.add_argument("--token", default="gclu-dev-token")
    ap.add_argument("--calls", type=int, default=40)
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--ulaw", default="/src/media/caller_speech_ref.ulaw")
    ap.add_argument("--ref-wav", default="/src/media/caller_speech_ref.wav")
    ap.add_argument("--captured", default="/tmp/gclu_ws_media/captured_latest.ulaw")
    args = ap.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
