"""Deterministic input file discovery and capability reporting (E01)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Collection, List


@dataclass
class DiscoveryResult:
    accepted: List[Path]
    unsupported: List[Path]


def discover_inputs(directory: Path, supported_extensions: Collection[str], *, allow_empty: bool = False) -> DiscoveryResult:
    if not directory.is_dir():
        raise ValueError(f"Input directory does not exist: {directory}")
    exts = {e.lower() for e in supported_extensions}
    accepted: List[Path] = []
    unsupported: List[Path] = []
    for item in sorted(directory.iterdir(), key=lambda p: p.name):
        if not item.is_file():
            continue
        if item.suffix.lower() in exts:
            accepted.append(item)
        else:
            unsupported.append(item)
    if not accepted and not allow_empty:
        if unsupported:
            raise ValueError(f"No supported inputs in {directory}; unsupported={[p.name for p in unsupported]}")
        raise ValueError(f"No input files found in {directory}")
    return DiscoveryResult(accepted=accepted, unsupported=unsupported)
