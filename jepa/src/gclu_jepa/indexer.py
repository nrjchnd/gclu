from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Dict, List

DIM = 128

_SYNONYM_ANCHORS = {
    "book": ["reserve", "reservation", "table", "spot", "dinner", "seat", "dining", "grab"],
    "host": ["reception", "desk", "front", "staff", "human", "person", "someone", "operator"],
    "confirm": ["yes", "sure", "correct", "okay", "ok", "proceed"],
    "cancel": ["no", "change", "different", "nevermind"],
    "order": ["package", "delivery", "parcel", "status", "track"],
}


def _expand_tokens(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    expanded = list(tokens)
    for tok in tokens:
        for anchor, group in _SYNONYM_ANCHORS.items():
            if tok == anchor or tok in group:
                expanded.append(anchor)
                expanded.extend(group[:3])
    return expanded


def embed_text(text: str, dim: int = DIM) -> List[float]:
    """Deterministic lightweight latent embedding using hashed n-grams + semantic anchors."""
    vec = [0.0] * dim
    tokens = _expand_tokens(text)
    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        vec[h % dim] += 1.0
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                ht = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=8).hexdigest(), 16)
                vec[ht % dim] += 0.35
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def build_jepa_index(graph_path: Path, out_path: Path | None = None) -> Path:
    """Compile-time indexer: precomputes target-state embeddings for a .gclu.json graph."""
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    nodes = graph["nodes"]
    edges = graph["edges"]

    node_texts: Dict[str, List[str]] = {nid: [] for nid in nodes}
    for nid, nd in nodes.items():
        if nd.get("semantic_summary"):
            node_texts[nid].append(nd["semantic_summary"])
        if nd.get("prompt"):
            node_texts[nid].append(nd["prompt"])
    for e in edges:
        expr = e.get("expressions", {})
        phrases = expr.get("exact", []) + expr.get("synonyms", [])
        if phrases:
            node_texts[e["to"]].extend(phrases)

    index = {
        "graph_id": graph["graph_id"],
        "revision": graph["revision"],
        "dim": DIM,
        "targets": {nid: embed_text(" ".join(texts)) for nid, texts in node_texts.items()},
    }
    if out_path is None:
        out_path = graph_path.with_suffix(".jepa.json")
    out_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    return out_path
