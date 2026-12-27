"""Parser and static reference checker for the guard language in SPECIFICATION 5.1."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable


MAX_GUARD_LENGTH = 4096
MAX_NESTING = 64
RUNTIME_IDENTIFIERS = frozenset({"action_success"})
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


class GuardError(ValueError):
    """A guard syntax or reference error with a stable machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Token:
    kind: str
    value: Any
    offset: int


def _tokens(source: str) -> list[Token]:
    if not isinstance(source, str) or len(source) > MAX_GUARD_LENGTH:
        raise GuardError("invalid_guard_syntax", "guard must be a string no longer than 4096 characters")
    out: list[Token] = []
    i = 0
    while i < len(source):
        c = source[i]
        if c in " \t\r\n\v\f":
            i += 1
            continue
        if ord(c) < 32 or ord(c) == 127:
            raise GuardError("invalid_guard_syntax", f"control character at offset {i}")
        if c in "'\"":
            quote, start = c, i
            i += 1
            chars: list[str] = []
            while i < len(source) and source[i] != quote:
                c = source[i]
                if ord(c) < 32 or ord(c) == 127:
                    raise GuardError("invalid_guard_syntax", f"control character at offset {i}")
                if c == "\\":
                    i += 1
                    if i >= len(source) or source[i] not in (quote, "\\"):
                        raise GuardError("invalid_guard_syntax", f"invalid string escape at offset {i}")
                    c = source[i]
                chars.append(c)
                i += 1
            if i >= len(source):
                raise GuardError("invalid_guard_syntax", f"unterminated string at offset {start}")
            i += 1
            out.append(Token("string", "".join(chars), start))
            continue
        if m := _IDENT.match(source, i):
            out.append(Token("ident", m.group(), i))
            i = m.end()
            continue
        if c.isdigit() or (c == "-" and i + 1 < len(source) and source[i + 1].isdigit()):
            m = _NUMBER.match(source, i)
            if not m:
                raise GuardError("invalid_guard_syntax", f"malformed number at offset {i}")
            if not math.isfinite(float(m.group())):
                raise GuardError("invalid_guard_syntax", f"nonfinite number at offset {i}")
            out.append(Token("literal", m.group(), i))
            i = m.end()
            continue
        op = next((x for x in ("&&", "||", "==", "!=", "<=", ">=") if source.startswith(x, i)), None)
        if op:
            out.append(Token("op", op, i))
            i += 2
            continue
        if c in "()<>":
            out.append(Token("op", c, i))
            i += 1
            continue
        raise GuardError("invalid_guard_syntax", f"unexpected character at offset {i}")
    out.append(Token("eof", None, len(source)))
    return out


class _Parser:
    def __init__(self, source: str, entities: set[str]):
        self.ts = _tokens(source)
        self.i = 0
        self.entities = entities
        self.depth = 0

    @property
    def t(self) -> Token:
        return self.ts[self.i]

    def take(self, value: str | None = None) -> Token:
        t = self.t
        if value is not None and (t.kind != "op" or t.value != value):
            raise GuardError("invalid_guard_syntax", f"expected {value!r} at offset {t.offset}")
        self.i += 1
        return t

    def nesting(self):
        self.depth += 1
        if self.depth > MAX_NESTING:
            raise GuardError("invalid_guard_syntax", f"guard nesting exceeds {MAX_NESTING}")

    def unnest(self):
        self.depth -= 1

    def parse(self) -> None:
        self.or_expr()
        if self.t.kind != "eof":
            raise GuardError("invalid_guard_syntax", f"trailing token at offset {self.t.offset}")

    def or_expr(self) -> None:
        self.and_expr()
        while self.t.kind in ("ident", "op") and self.t.value in ("or", "||"):
            self.take()
            self.and_expr()

    def and_expr(self) -> None:
        self.unary()
        while self.t.kind in ("ident", "op") and self.t.value in ("and", "&&"):
            self.take()
            self.unary()

    def unary(self) -> None:
        if self.t.kind == "ident" and self.t.value == "not":
            self.nesting()
            self.take()
            self.unary()
            self.unnest()
            return
        if self.t.kind == "op" and self.t.value == "(":
            self.nesting()
            self.take("(")
            self.or_expr()
            self.take(")")
            self.unnest()
            return
        self.predicate()

    def predicate(self) -> None:
        if self.t.kind != "ident":
            raise GuardError("invalid_guard_syntax", f"expected predicate at offset {self.t.offset}")
        name = self.take().value
        if name in ("entity_present", "entity_fresh"):
            self.take("(")
            if self.t.kind != "string":
                raise GuardError("invalid_guard_syntax", f"expected entity name string at offset {self.t.offset}")
            entity = self.take().value
            if entity not in self.entities:
                raise GuardError("unknown_guard_reference", f"unknown entity {entity!r}")
            self.take(")")
            return
        if self.t.value == "(":
            raise GuardError("unknown_guard_function", f"unknown function {name!r}")
        if name in ("true", "false", "null", "and", "or", "not"):
            raise GuardError("invalid_guard_syntax", f"reserved word {name!r} is not an identifier")
        if self.t.kind != "op" or self.t.value not in ("==", "!=", "<", "<=", ">", ">="):
            raise GuardError("invalid_guard_syntax", f"expected comparison after {name!r}")
        if name not in self.entities and name not in RUNTIME_IDENTIFIERS:
            raise GuardError("unknown_guard_reference", f"unknown identifier {name!r}")
        self.take()
        if self.t.kind == "string" or self.t.kind == "literal":
            self.take(); return
        if self.t.kind == "ident" and self.t.value in ("true", "false", "null"):
            self.take(); return
        raise GuardError("invalid_guard_syntax", f"expected literal at offset {self.t.offset}")


def validate_guard(source: str, entity_names: Iterable[str]) -> None:
    """Parse a complete guard and verify every entity/runtime reference."""
    _Parser(source, set(entity_names)).parse()


def validate_graph_guards(graph: Any) -> list[str]:
    """Return edge-scoped diagnostics for every invalid guard on a graph."""
    errors: list[str] = []
    for edge in graph.edges:
        for guard in edge.guards:
            try:
                validate_guard(guard, graph.entities)
            except GuardError as exc:
                errors.append(f"Edge '{edge.id}' has invalid guard ({exc.code}): {exc}")
    return errors
