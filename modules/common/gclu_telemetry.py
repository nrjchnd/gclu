"""Versioned redacted telemetry, correlation, and bounded non-blocking event queue (R01-R03)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time
from typing import Deque, Dict, List, Optional


SCHEMA_VERSION = "1.0"
_FORBIDDEN_KEYS = {"utterance", "raw_speech", "caller_number", "ani", "transcript"}


@dataclass
class TelemetryEvent:
    event_type: str
    tenant_id: str
    graph_id: str
    revision: str
    correlation_id: str
    outcome: str
    latency_ms: float = 0.0
    operation_id: Optional[str] = None
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> Dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "event_type": self.event_type,
            "tenant_id": self.tenant_id,
            "graph_id": self.graph_id,
            "revision": self.revision,
            "correlation_id": self.correlation_id,
            "outcome": self.outcome,
            "latency_ms": self.latency_ms,
            "operation_id": self.operation_id,
        }


class BoundedTelemetrySink:
    def __init__(self, max_queue: int = 128) -> None:
        self.queue: Deque[dict] = deque(maxlen=max_queue)
        self.max_queue = max_queue
        self.dropped_count = 0
        self.alerts: List[str] = []
        self.outage = False

    def emit(self, event: TelemetryEvent) -> bool:
        payload = event.to_dict()
        if any(k in payload for k in _FORBIDDEN_KEYS):
            raise ValueError("unredacted_telemetry_field")
        if self.outage:
            self.dropped_count += 1
            if "telemetry_outage" not in self.alerts:
                self.alerts.append("telemetry_outage")
            return False
        if len(self.queue) >= self.max_queue:
            self.dropped_count += 1
            if "telemetry_queue_full" not in self.alerts:
                self.alerts.append("telemetry_queue_full")
        self.queue.append(payload)
        return True
