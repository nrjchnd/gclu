#!/usr/bin/env python3
"""Generate deterministic 8kHz G.711 u-law WAV, raw .ulaw, and SIPp RTP PCAP files."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 8000
DURATION_S = 0.8
NUM_SAMPLES = int(SAMPLE_RATE * DURATION_S)


def linear_to_ulaw(sample: int) -> int:
    """Encode 16-bit signed linear PCM to G.711 u-law byte."""
    BIAS = 0x84
    CLIP = 32635
    sign = 0x80 if sample < 0 else 0
    if sample < 0:
        sample = -sample
    if sample > CLIP:
        sample = CLIP
    sample += BIAS
    exponent = 7
    mask = 0x4000
    while exponent > 0 and not (sample & mask):
        exponent -= 1
        mask >>= 1
    mantissa = (sample >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


def synth_pcm(freqs: list[tuple[float, float]]) -> list[int]:
    """Synthesize clean multi-tone 16-bit PCM waveform with smooth envelope."""
    samples: list[int] = []
    for i in range(NUM_SAMPLES):
        t = i / SAMPLE_RATE
        # 20ms fade-in/fade-out envelope
        env = 1.0
        if i < 160:
            env = i / 160.0
        elif i > NUM_SAMPLES - 160:
            env = (NUM_SAMPLES - i) / 160.0
        val = sum(amp * math.sin(2.0 * math.pi * f * t) for f, amp in freqs)
        s = int(max(-32767, min(32767, env * val * 16000.0)))
        samples.append(s)
    return samples


def write_wav(path: Path, samples: list[int]) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def write_ulaw(path: Path, samples: list[int]) -> None:
    data = bytes(linear_to_ulaw(s) for s in samples)
    path.write_bytes(data)


def write_rtp_pcap(path: Path, ulaw_bytes: bytes, ssrc: int = 0x12345678) -> None:
    """Write a standard libpcap file containing 20ms G.711 PCMU RTP/UDP/IPv4 packets."""
    # Global PCAP header: magic, major=2, minor=4, tz=0, sigfigs=0, snaplen=65535, linktype=1 (Ethernet)
    out = bytearray(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    pkt_samples = 160  # 20ms at 8kHz
    seq = 1
    ts = 0
    for offset in range(0, len(ulaw_bytes), pkt_samples):
        payload = ulaw_bytes[offset : offset + pkt_samples]
        if len(payload) < pkt_samples:
            payload = payload + b"\xff" * (pkt_samples - len(payload))
        rtp_hdr = struct.pack(">BBHII", 0x80, 0x00, seq & 0xFFFF, ts, ssrc)
        udp_len = 8 + len(rtp_hdr) + len(payload)
        udp_hdr = struct.pack(">HHHH", 10000, 20000, udp_len, 0)
        ip_len = 20 + udp_len
        ip_hdr = struct.pack(
            ">BBHHHBBH4s4s",
            0x45, 0, ip_len, seq & 0xFFFF, 0, 64, 17, 0,
            bytes([127, 0, 0, 1]), bytes([127, 0, 0, 1]),
        )
        eth_hdr = b"\x00" * 12 + b"\x08\x00"
        frame = eth_hdr + ip_hdr + udp_hdr + rtp_hdr + payload
        sec = (seq * 20) // 1000
        usec = ((seq * 20) % 1000) * 1000
        out.extend(struct.pack("<IIII", sec, usec, len(frame), len(frame)))
        out.extend(frame)
        seq += 1
        ts += pkt_samples
    path.write_bytes(bytes(out))


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    # Prompt reference (Asterisk -> SIPp): 440Hz + 880Hz chime
    prompt_pcm = synth_pcm([(440.0, 0.6), (880.0, 0.4)])
    write_wav(out_dir / "gclu_prompt_ref.wav", prompt_pcm)
    write_ulaw(out_dir / "gclu_prompt_ref.ulaw", prompt_pcm)

    # Caller speech reference (SIPp -> Asterisk): 523.25Hz (C5) + 659.25Hz (E5) + 783.99Hz (G5)
    caller_pcm = synth_pcm([(523.25, 0.45), (659.25, 0.35), (783.99, 0.20)])
    write_wav(out_dir / "caller_speech_ref.wav", caller_pcm)
    caller_ulaw = bytes(linear_to_ulaw(s) for s in caller_pcm)
    write_ulaw(out_dir / "caller_speech_ref.ulaw", caller_pcm)
    write_rtp_pcap(out_dir / "caller_speech_ref.pcap", caller_ulaw)
    print(f"Generated media assets in {out_dir}")


if __name__ == "__main__":
    main()
