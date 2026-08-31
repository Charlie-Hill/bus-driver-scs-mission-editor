"""
Phase 3 (map reverse engineering) -- best-effort static probe of the proprietary .mbd
map format (map/bus1.mbd, map/ui.mbd). There is no public documentation or existing
parser for this exact format (it predates the .base/.aux format later SCS titles use),
so this script does NOT fully decode the file. It:

  1. Dumps the header as a run of little-endian int32s (candidate counts/version fields).
  2. Heuristically finds runs of plausible float32 triples (candidate vertex/node
     positions) by looking for sequences of 3+ consecutive floats that are finite and
     within a plausible in-game coordinate range.
  3. Writes a report so we (and future-you) have a documented starting hypothesis
     instead of re-deriving it from scratch each time.

This is a research aid, not a converter. See research/mbd_format_notes.md for the
live-diffing methodology to actually pin the format down (requires using the in-game
editor to make a single controlled change and re-running this + diff_bytes.py against
the before/after files).
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
EXTRACTED = ROOT / "extracted"
RESEARCH = ROOT / "research"


def header_ints(data: bytes, n: int = 16) -> list[int]:
    return list(struct.unpack_from(f"<{n}i", data, 0))


def find_float_runs(data: bytes, min_run: int = 6, lo: float = -20000.0, hi: float = 20000.0):
    """Scan for consecutive 4-byte-aligned float32s that look like real coordinates."""
    runs = []
    n = len(data)
    i = 0
    run_start = None
    run_len = 0
    while i + 4 <= n:
        (v,) = struct.unpack_from("<f", data, i)
        plausible = (v == 0.0) or (lo <= v <= hi and abs(v) > 1e-6)
        # also require it's not NaN/inf
        plausible = plausible and (v == v) and (v not in (float("inf"), float("-inf")))
        if plausible:
            if run_start is None:
                run_start = i
            run_len += 1
        else:
            if run_start is not None and run_len >= min_run:
                runs.append((run_start, run_len))
            run_start = None
            run_len = 0
        i += 4
    if run_start is not None and run_len >= min_run:
        runs.append((run_start, run_len))
    return runs


def probe(path: Path, report_lines: list[str]):
    data = path.read_bytes()
    report_lines.append(f"## {path.relative_to(EXTRACTED).as_posix()}  ({len(data):,} bytes)")
    ints = header_ints(data, 16)
    report_lines.append(f"- First 16 int32 (LE) at offset 0: {ints}")
    report_lines.append(f"- First 16 bytes (hex): {data[:16].hex()}")

    runs = find_float_runs(data)
    report_lines.append(f"- Found {len(runs)} candidate float32 run(s) of length >= 6 "
                         f"(possible vertex/node position blocks):")
    for off, length in runs[:25]:
        sample = struct.unpack_from(f"<{min(length, 9)}f", data, off)
        report_lines.append(f"    offset 0x{off:06x} ({off}), {length} floats, "
                             f"sample: {[round(x, 2) for x in sample]}")
    if len(runs) > 25:
        report_lines.append(f"    ... and {len(runs) - 25} more")
    report_lines.append("")


def main():
    RESEARCH.mkdir(exist_ok=True)
    report = ["# .mbd static probe report (auto-generated, best-effort)", ""]
    for name in ("map/bus1.mbd", "map/ui.mbd"):
        p = EXTRACTED / name
        if p.exists():
            probe(p, report)
        else:
            report.append(f"## {name} -- NOT FOUND in extracted tree\n")
    out = RESEARCH / "mbd_probe_report.md"
    out.write_text("\n".join(report), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
