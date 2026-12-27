from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass
class CallTurn:
    speaker: str  # "caller" or "agent"
    text: str


@dataclass
class CallTranscript:
    source: str
    turns: List[CallTurn]


_PII_PATTERNS = [
    (re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"), "[REDACTED_CARD]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{2,4}\)?[-.\s]?){2,3}\d{3,4}\b"), "[REDACTED_PHONE]"),
]


def scrub_pii(text: str) -> str:
    out = text
    for pat, repl in _PII_PATTERNS:
        out = pat.sub(repl, out)
    return out


def ingest_transcript_file(path: Path, redact_pii: bool = True) -> CallTranscript:
    """Ingest a call transcript (.json, .jsonl, or .txt) with optional PII scrubbing."""
    raw = path.read_text(encoding="utf-8").strip()
    turns: List[CallTurn] = []

    if path.suffix.lower() == ".jsonl":
        for line in raw.splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            txt = scrub_pii(obj["text"]) if redact_pii else obj["text"]
            turns.append(CallTurn(speaker=obj.get("speaker", "caller").lower(), text=txt))
    elif path.suffix.lower() == ".json":
        data = json.loads(raw)
        items = data if isinstance(data, list) else data.get("turns", [])
        for obj in items:
            txt = scrub_pii(obj["text"]) if redact_pii else obj["text"]
            turns.append(CallTurn(speaker=obj.get("speaker", "caller").lower(), text=txt))
    else:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            if ":" in line:
                spk, txt = line.split(":", 1)
                spk_norm = "agent" if spk.strip().lower() in {"agent", "bot", "system", "host"} else "caller"
            else:
                spk_norm, txt = "caller", line
            turns.append(CallTurn(speaker=spk_norm, text=scrub_pii(txt.strip()) if redact_pii else txt.strip()))

    return CallTranscript(source=path.name, turns=turns)


def transcribe_audio_file(audio_path: Path, model_size: str = "base", redact_pii: bool = True) -> CallTranscript:
    """Transcribe an uploaded audio file using faster-whisper when installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is required for audio transcription (`pip install faster-whisper`)"
        ) from exc

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(audio_path))
    turns = [
        CallTurn(speaker="caller", text=scrub_pii(seg.text.strip()) if redact_pii else seg.text.strip())
        for seg in segments
        if seg.text.strip()
    ]
    return CallTranscript(source=audio_path.name, turns=turns)
