from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from ..models.graph_ir import CompiledGraphIR, validate_against_schema


@dataclass
class CompiledPackage:
    graph_path: Path
    sha256_path: Path
    sha256: str


def package_graph(graph: CompiledGraphIR, output_dir: Path) -> CompiledPackage:
    """Stage 6: Emit deterministic, immutable .gclu.json package and .sha256 checksum."""
    pkg = graph.to_package_dict()
    validate_against_schema(pkg)

    output_dir.mkdir(parents=True, exist_ok=True)
    graph_path = output_dir / f"{graph.graph_id}.gclu.json"
    raw = (json.dumps(pkg, indent=2, sort_keys=True) + "\n").encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()

    if graph_path.is_file():
        existing_raw = graph_path.read_bytes()
        existing_sha = hashlib.sha256(existing_raw).hexdigest()
        existing_rev = json.loads(existing_raw.decode("utf-8")).get("revision")
        if existing_rev == graph.revision and existing_sha != digest:
            raise ValueError(f"Refusing to overwrite existing revision '{graph.revision}' with different bytes")

    fd, tmp_name = tempfile.mkstemp(dir=str(output_dir), prefix=".tmp_", suffix=".gclu.json")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.replace(tmp_name, graph_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

    sha_path = output_dir / f"{graph.graph_id}.gclu.sha256"
    sha_path.write_text(f"{digest}  {graph_path.name}\n", encoding="utf-8")

    return CompiledPackage(graph_path=graph_path, sha256_path=sha_path, sha256=digest)
