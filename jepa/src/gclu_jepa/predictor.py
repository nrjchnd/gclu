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
    raw_similarity: float = 0.0


class JepaPredictor:
    def __init__(self, min_raw_similarity: float = 0.22) -> None:
        self.indexes: Dict[str, dict] = {}
        self.scoped_indexes: Dict[tuple[str, str, str], dict] = {}
        self.min_raw_similarity = min_raw_similarity

    def load_index(self, index_path: Path) -> None:
        idx = json.loads(index_path.read_text(encoding="utf-8"))
        tenant_id = idx.get("tenant_id", "")
        graph_id = idx["graph_id"]
        revision = idx.get("revision", "")
        if tenant_id:
            self.scoped_indexes[(tenant_id, graph_id, revision)] = idx
        else:
            self.indexes[graph_id] = idx

    def predict(
        self,
        graph_id: str,
        utterance: str,
        permitted_candidate_ids: List[str],
        *,
        tenant_id: str = "",
        revision: str = "",
    ) -> List[CandidatePrediction]:
        if tenant_id:
            idx = self.scoped_indexes.get((tenant_id, graph_id, revision))
            if idx is None and not revision:
                idx = next((v for (t, g, _), v in self.scoped_indexes.items() if t == tenant_id and g == graph_id), None)
            if idx is None:
                # Only fall back to legacy unscoped index if no scoped index exists for this graph_id
                if not any(g == graph_id for (_, g, _) in self.scoped_indexes):
                    idx = self.indexes.get(graph_id)
        else:
            idx = self.indexes.get(graph_id)
        if not idx or not permitted_candidate_ids:
            return []

        u_vec = embed_text(utterance, dim=idx.get("dim", 128))
        targets = idx["targets"]

        seen: set[str] = set()
        raw_scores: List[tuple[str, float]] = []
        for nid in permitted_candidate_ids:
            if nid in seen:
                continue
            seen.add(nid)
            t_vec = targets.get(nid)
            if not t_vec:
                continue
            sim = sum(a * b for a, b in zip(u_vec, t_vec))
            if not math.isfinite(sim):
                continue
            raw_scores.append((nid, sim))

        if not raw_scores:
            return []

        # P8-08: OOD raw-similarity floor prevents softmax from boosting unrelated speech
        max_s = max(s for _, s in raw_scores)
        if max_s < self.min_raw_similarity:
            return []

        temp = 0.12
        exps = [(nid, math.exp((s - max_s) / temp)) for nid, s in raw_scores]
        total = sum(e for _, e in exps) or 1.0
        sim_map = dict(raw_scores)
        ranked = [
            CandidatePrediction(
                node_id=nid,
                confidence=round(e / total, 4),
                raw_similarity=round(sim_map[nid], 4),
            )
            for nid, e in exps
        ]
        ranked.sort(key=lambda c: c.confidence, reverse=True)
        return ranked
