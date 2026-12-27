from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runner import run_suite  # type: ignore


def test_conformance_suite_passes() -> None:
    results = run_suite()
    assert len(results) >= 6
    failures = [r for r in results if not r.passed]
    assert not failures, f"Conformance failures: {failures}"
