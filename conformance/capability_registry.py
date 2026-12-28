"""Driver capability registry and common trace contract (H01)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class DriverCapability:
    name: str
    execution_mode: str
    supports_dtmf: bool
    supports_speech: bool
    supports_actions: bool
    mandatory_cases: int


CAPABILITY_REGISTRY: Dict[str, DriverCapability] = {
    "core": DriverCapability("core", "direct_core", True, True, True, 12),
    "livekit": DriverCapability("livekit", "room_worker", True, True, True, 12),
    "asterisk": DriverCapability("asterisk", "application_hooks", True, True, True, 12),
}


def get_capability(driver_name: str) -> DriverCapability:
    if driver_name not in CAPABILITY_REGISTRY:
        raise ValueError(f"Unknown or unsupported driver: {driver_name}")
    return CAPABILITY_REGISTRY[driver_name]


def validate_trace_record(record: dict) -> None:
    required = ("runtime", "execution_mode", "fixture_ids", "required_counts", "actual_counts")
    for key in required:
        if key not in record:
            raise ValueError(f"Missing trace field: {key}")
    cap = get_capability(record["runtime"])
    if record["execution_mode"] != cap.execution_mode:
        raise ValueError(f"Execution mode mismatch: {record['execution_mode']} != {cap.execution_mode}")
    if record["actual_counts"].get("cases", 0) < cap.mandatory_cases:
        raise ValueError("Mandatory case count not met")
