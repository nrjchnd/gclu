from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from ..models.graph_ir import CompiledGraphIR, validate_against_schema


@dataclass
class CompiledPackage:
    graph_path: Path
    sha256_path: Path
    sha256: str


def package_graph(graph: CompiledGraphIR, output_dir: Path) -> CompiledPackage:
    """Stage 6: Emit immutable .gclu.json package and .sha256 checksum."""
    pkg = graph.to_package_dict()
    validate_against_schema(pkg)

    output_dir.mkdir(parents=True, exist_ok=True)
    graph_path = output_dir / f"{graph.graph_id}.gclu.json"
    raw = (json.dumps(pkg, indent=2) + "\n").encode("utf-8")
    graph_path.write_bytes(raw)

    digest = hashlib.sha256(raw).hexdigest()
    sha_path = output_dir / f"{graph.graph_id}.gclu.sha256"
    sha_path.write_text(f"{digest}  {graph_path.name}\n", encoding="utf-8")

    return CompiledPackage(graph_path=graph_path, sha256_path=sha_path, sha256=digest)
