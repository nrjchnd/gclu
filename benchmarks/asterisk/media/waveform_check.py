#!/usr/bin/env python3
"""Compare captured Asterisk RTP audio (.ulaw/.wav) against static reference waveform."""
from __future__ import annotations

import json
import math
import struct
import sys
import wave
from pathlib import Path

# G.711 u-law decode table (ITU-T G.711)
def ulaw_to_linear(u: int) -> int:
    u = (~u) & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    sample = ((mantissa << 3) + 0x84) << exponent
    sample -= 0x84
    return -sample if sign else sample


def load_pcm(path: Path) -> list[float]:
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            return [float(s) for s in struct.unpack(f"<{len(raw)//2}h", raw)]
    raw = path.read_bytes()
    return [float(ulaw_to_linear(b)) for b in raw]


def compare_waveforms(ref: list[float], cap: list[float], max_lag: int = 1600) -> dict:
    if not ref or not cap:
        return {"ok": False, "error": "empty_waveform", "ncc": 0.0, "snr_db": 0.0}

    # Trim leading silence in captured audio (RTP jitter/setup)
    thresh = 200.0
    start = 0
    for i, v in enumerate(cap):
        if abs(v) > thresh:
            start = max(0, i - 16)
            break
    cap_trimmed = cap[start:]
    if len(cap_trimmed) < 800:
        return {"ok": False, "error": "captured_too_short", "ncc": 0.0, "snr_db": 0.0, "cap_len": len(cap_trimmed)}

    best_ncc = -1.0
    best_lag = 0
    best_ref_lag = 0
    n = min(len(ref), len(cap_trimmed)) - 400
    if n <= 400:
        n = min(len(ref), len(cap_trimmed))
    n = min(n, 3200)  # Compare a 400ms (3200-sample) continuous window

    # Coarse + fine 2D lag search to align both RTP start offset and jitter
    for rlag in range(0, max(1, len(ref) - n), 80):
        ref_slice = ref[rlag : rlag + n]
        ref_norm = math.sqrt(sum(x * x for x in ref_slice)) or 1.0
        search_end = min(max_lag, max(1, len(cap_trimmed) - n))
        for lag in range(0, search_end, 4):
            seg = cap_trimmed[lag : lag + n]
            dot = sum(a * b for a, b in zip(ref_slice, seg))
            seg_norm = math.sqrt(sum(x * x for x in seg)) or 1.0
            ncc = dot / (ref_norm * seg_norm)
            if ncc > best_ncc:
                best_ncc = ncc
                best_lag = lag
                best_ref_lag = rlag

    ref_slice = ref[best_ref_lag : best_ref_lag + n]
    ref_norm = math.sqrt(sum(x * x for x in ref_slice)) or 1.0
    search_end = min(max_lag, max(1, len(cap_trimmed) - n))
    for lag in range(max(0, best_lag - 8), min(search_end + 1, best_lag + 9)):
        seg = cap_trimmed[lag : lag + n]
        if len(seg) < n:
            continue
        dot = sum(a * b for a, b in zip(ref_slice, seg))
        seg_norm = math.sqrt(sum(x * x for x in seg)) or 1.0
        ncc = dot / (ref_norm * seg_norm)
        if ncc > best_ncc:
            best_ncc = ncc
            best_lag = lag

    aligned = cap_trimmed[best_lag : best_lag + n]
    # Gain-normalized SNR
    scale = (sum(a * b for a, b in zip(ref_slice, aligned)) / (sum(b * b for b in aligned) or 1.0))
    sig_pow = sum(a * a for a in ref_slice) / n
    noise_pow = sum((a - scale * b) ** 2 for a, b in zip(ref_slice, aligned)) / n
    snr_db = 10.0 * math.log10((sig_pow + 1e-9) / (noise_pow + 1e-9))

    passed = best_ncc >= 0.90 and snr_db >= 20.0
    return {
        "ok": passed,
        "ncc": round(best_ncc, 4),
        "snr_db": round(snr_db, 2),
        "lag_samples": best_lag,
        "compared_samples": n,
        "thresholds": {"min_ncc": 0.90, "min_snr_db": 20.0},
    }


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: waveform_check.py <ref.wav|ulaw> <captured.ulaw|wav>", file=sys.stderr)
        sys.exit(2)
    ref = load_pcm(Path(sys.argv[1]))
    cap = load_pcm(Path(sys.argv[2]))
    res = compare_waveforms(ref, cap)
    print(json.dumps(res, indent=2))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
