"""Tests for redacted telemetry (R01-R03) and capability registry (H01)."""
import json
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "common", ROOT / "conformance"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from gclu_telemetry import BoundedTelemetrySink, TelemetryEvent
from capability_registry import get_capability, validate_trace_record


def test_redacted_telemetry_and_nonblocking_outage_r01_to_r03():
    sink = BoundedTelemetrySink(max_queue=4)
    evt = TelemetryEvent(
        event_type="turn.completed",
        tenant_id="demo-bistro",
        graph_id="restaurant-booking",
        revision="2026.12.27-1",
        correlation_id="corr-001",
        outcome="continue",
        latency_ms=1.2,
    )
    assert sink.emit(evt) is True
    serialized = json.dumps(list(sink.queue))
    assert "utterance" not in serialized and "caller_number" not in serialized

    sink.outage = True
    assert sink.emit(evt) is False
    assert "telemetry_outage" in sink.alerts


def test_capability_registry_and_trace_validation_h01():
    with pytest.raises(ValueError, match="Unknown or unsupported driver"):
        get_capability("unknown-host")
    cap = get_capability("livekit")
    assert cap.execution_mode == "room_worker"
    validate_trace_record({
        "runtime": "livekit",
        "execution_mode": "room_worker",
        "fixture_ids": ["f1"],
        "required_counts": {"cases": 12},
        "actual_counts": {"cases": 12},
    })
