from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List
from .indexer import embed_text


@dataclass
class CandidatePrediction:
    node_id: str
    confidence: float


class JepaPredictor:
    def __init__(self) -> None:
        self.indexes: Dict[str, dict] = {}

    def load_index(self, index_path: Path) -> None:
        idx = json.loads(index_path.read_text(encoding="utf-8"))
        self.indexes[idx["graph_id"]] = idx

    def predict(
        self,
        graph_id: str,
        utterance: str,
        permitted_candidate_ids: List[str],
    ) -> List[CandidatePrediction]:
        idx = self.indexes.get(graph_id)
        if not idx or not permitted_candidate_ids:
            return []

        u_vec = embed_text(utterance, dim=idx.get("dim", 128))
        targets = idx["targets"]

        raw_scores: List[tuple[str, float]] = []
        for nid in permitted_candidate_ids:
            t_vec = targets.get(nid)
            if not t_vec:
                continue
            sim = sum(a * b for a, b in zip(u_vec, t_vec))
            raw_scores.append((nid, sim))

        if not raw_scores:
            return []

        # Temperature-scaled softmax over permitted candidates
        temp = 0.12
        max_s = max(s for _, s in raw_scores)
        exps = [(nid, math.exp((s - max_s) / temp)) for nid, s in raw_scores]
        total = sum(e for _, e in exps) or 1.0
        ranked = [
            CandidatePrediction(node_id=nid, confidence=round(e / total, 4))
            for nid, e in exps
        ]
        ranked.sort(key=lambda c: c.confidence, reverse=True)
        return ranked
