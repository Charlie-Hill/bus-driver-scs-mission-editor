"""
Minimal reader/writer for SCS's "SiiNunit" text format, as used by Bus Driver (2007).

This is NOT a full implementation of the format (SCS's later games have richer nested
structures) -- it is scoped to what actually appears in this game's def/route/*.sii and
def/mission/*.sii files: a single top-level `SiiNunit { ... }` wrapper containing one or
more flat unit blocks of the form:

    <type> : <name> {
     key: value
     key[n]: value
     key[]: value          # auto-incrementing array append
    }

Values are kept as raw strings (numbers, quoted strings, bare tokens, tuples like
"(1, 2, 3)", or hex-float pairs like "(&c42d77bf, ...)") -- we don't need to interpret
them to author new mission/route files, only to read, tweak fields, and write back out
byte-for-byte compatible text.

Round-trips: parse(text) -> Document -> dump(Document) reproduces semantically identical
output (whitespace/formatting is normalized, not preserved verbatim).
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Unit:
    type: str
    name: str
    # ordered list of (key, value) -- key may repeat for key[n]/key[] forms, we store
    # the literal key text (including "[0]" / "[]") so callers can inspect array shape.
    fields: list[tuple[str, str]] = field(default_factory=list)

    def get(self, key: str, default=None):
        for k, v in self.fields:
            if k == key:
                return v
        return default

    def get_array(self, base_key: str) -> list[str]:
        """Return values for base_key[0], base_key[1], ... in index order."""
        items: dict[int, str] = {}
        for k, v in self.fields:
            m = re.match(rf"^{re.escape(base_key)}\[(\d+)\]$", k)
            if m:
                items[int(m.group(1))] = v
        return [items[i] for i in sorted(items)]

    def set(self, key: str, value: str):
        for i, (k, _) in enumerate(self.fields):
            if k == key:
                self.fields[i] = (key, value)
                return
        self.fields.append((key, value))

    def append(self, key: str, value: str):
        self.fields.append((key, value))


@dataclass
class Document:
    units: list[Unit] = field(default_factory=list)

    def find(self, type_: str) -> list[Unit]:
        return [u for u in self.units if u.type == type_]


_UNIT_HEADER = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^\s{]+)\s*(\{)?\s*$")
_FIELD = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*(?:\[\d*\])?)\s*:\s*(.*?)\s*$")


def parse(text: str) -> Document:
    lines = text.splitlines()
    # strip outer "SiiNunit { ... }" wrapper
    body: list[str] = []
    started = False
    depth = 0
    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()
        if not started:
            if stripped == "SiiNunit":
                continue
            if stripped == "{":
                started = True
                depth = 1
                continue
            if stripped == "":
                continue
            raise ValueError(f"Expected 'SiiNunit {{' header, got: {line!r}")
        else:
            # track nested unit braces so we only stop at the wrapper's own close brace
            if stripped == "}":
                depth -= 1
                if depth == 0:
                    break
            elif stripped.endswith("{"):
                depth += 1
            body.append(line)

    doc = Document()
    i = 0
    n = len(body)
    while i < n:
        line = body[i]
        stripped = line.strip()
        if stripped == "" or stripped.startswith("#") or stripped.startswith("//"):
            i += 1
            continue
        m = _UNIT_HEADER.match(line)
        if not m:
            raise ValueError(f"Expected unit header, got: {line!r}")
        unit = Unit(type=m.group(1), name=m.group(2))
        i += 1
        if not m.group(3):
            # "{" is on its own line (seen in def/city/*.sii)
            while i < n and body[i].strip() == "":
                i += 1
            if i >= n or body[i].strip() != "{":
                raise ValueError(f"Expected '{{' after unit header {unit.type}:{unit.name}, got: {body[i] if i < n else 'EOF'!r}")
            i += 1
        while i < n:
            fline = body[i]
            fstripped = fline.strip()
            if fstripped == "}":
                i += 1
                break
            if fstripped == "" or fstripped.startswith("#") or fstripped.startswith("//"):
                i += 1
                continue
            fm = _FIELD.match(fline)
            if not fm:
                raise ValueError(f"Expected 'key: value' inside {unit.type}:{unit.name}, got: {fline!r}")
            unit.fields.append((fm.group(1), fm.group(2)))
            i += 1
        doc.units.append(unit)
    return doc


def dump(doc: Document) -> str:
    out = ["SiiNunit", "{"]
    for u in doc.units:
        out.append(f"{u.type} : {u.name} {{")
        for k, v in u.fields:
            out.append(f" {k}: {v}")
        out.append("}")
        out.append("")
    out.append("}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    import sys
    p = sys.argv[1]
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    doc = parse(text)
    print(f"Parsed {len(doc.units)} unit(s) from {p}")
    for u in doc.units:
        print(f"  {u.type} : {u.name}  ({len(u.fields)} fields)")
    rt = dump(doc)
    doc2 = parse(rt)
    assert len(doc2.units) == len(doc.units), "round-trip lost units!"
    print("Round-trip OK.")
