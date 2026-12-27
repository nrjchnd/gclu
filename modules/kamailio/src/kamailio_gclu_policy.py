from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass
class DispatcherTarget:
    uri: str
    healthy: bool = True


class KamailioDispatcher:
    def __init__(self, targets: List[DispatcherTarget]) -> None:
        self.targets = targets
        self._idx = 0

    def select_next(self) -> str:
        n = len(self.targets)
        for _ in range(n):
            t = self.targets[self._idx % n]
            self._idx += 1
            if t.healthy:
                return t.uri
        raise RuntimeError("503 No healthy media servers")
