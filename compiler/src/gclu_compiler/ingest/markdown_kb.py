from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass
class KBSection:
    source: str
    heading: str
    content: str


def parse_markdown_kb(path: Path) -> List[KBSection]:
    """Parse a Markdown (.md) KB/SOP file into heading-scoped sections."""
    lines = path.read_text(encoding="utf-8").splitlines()
    sections: List[KBSection] = []
    cur_heading = path.stem
    buf: List[str] = []

    for line in lines:
        if line.lstrip().startswith("#"):
            if buf and "\n".join(buf).strip():
                sections.append(KBSection(source=path.name, heading=cur_heading, content="\n".join(buf).strip()))
                buf.clear()
            cur_heading = line.lstrip("#").strip()
        else:
            buf.append(line)

    if buf and "\n".join(buf).strip():
        sections.append(KBSection(source=path.name, heading=cur_heading, content="\n".join(buf).strip()))
    return sections
