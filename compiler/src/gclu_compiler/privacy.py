"""Pre-provider and pre-log PII/PCI redaction with sanitized audit events (D15)."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List, Tuple


_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("card", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone", re.compile(r"(?:\+\d{1,3}[-.\s]?|\b)(?:\(?\d{2,4}\)?[-.\s]?)\d{3,4}[-.\s]?\d{3,4}\b")),
    ("secret", re.compile(r"\b(?:Bearer\s+[A-Za-z0-9._-]+|sk-[A-Za-z0-9_-]{8,})\b")),
]


@dataclass
class RedactionAuditEvent:
    tenant_id: str
    sink: str
    redacted_count: int
    categories: Dict[str, int]

    def to_dict(self) -> dict:
        return {
            "event": "privacy.redaction",
            "tenant_id": self.tenant_id,
            "sink": self.sink,
            "redacted_count": self.redacted_count,
            "categories": dict(self.categories),
        }


def redact_text(text: str, *, tenant_id: str = "unknown", sink: str = "provider") -> Tuple[str, RedactionAuditEvent]:
    redacted = text
    categories: Dict[str, int] = {}
    total = 0
    for name, pattern in _PATTERNS:
        matches = pattern.findall(redacted)
        if matches:
            categories[name] = len(matches)
            total += len(matches)
            redacted = pattern.sub(f"[REDACTED_{name.upper()}]", redacted)
    return redacted, RedactionAuditEvent(tenant_id=tenant_id, sink=sink, redacted_count=total, categories=categories)
