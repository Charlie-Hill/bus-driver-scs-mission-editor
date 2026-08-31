"""
Phase 3 aid: byte-level diff between two binary files, for the live-editor-diffing
reverse-engineering methodology (make ONE controlled change in the in-game editor,
save, then diff the old vs new .mbd to see exactly which bytes moved).

Usage: python diff_bytes.py before.mbd after.mbd
"""
import struct
import sys


def main():
    if len(sys.argv) != 3:
        print("Usage: python diff_bytes.py <before> <after>")
        return 1
    a = open(sys.argv[1], "rb").read()
    b = open(sys.argv[2], "rb").read()

    if len(a) != len(b):
        print(f"Sizes differ: {len(a)} -> {len(b)} bytes (diff of {len(b) - len(a):+d})")
    n = min(len(a), len(b))
    regions = []
    i = 0
    while i < n:
        if a[i] != b[i]:
            start = i
            while i < n and a[i] != b[i]:
                i += 1
            regions.append((start, i))
        else:
            i += 1

    print(f"{len(regions)} changed byte region(s) in the common {n:,}-byte prefix:")
    for start, end in regions[:50]:
        length = end - start
        print(f"\n  offset 0x{start:06x} ({start}), {length} byte(s) changed")
        print(f"    before: {a[start:end].hex()}")
        print(f"    after:  {b[start:end].hex()}")
        if length % 4 == 0 and length <= 64:
            fa = struct.unpack(f"<{length // 4}f", a[start:end])
            fb = struct.unpack(f"<{length // 4}f", b[start:end])
            print(f"    as floats before: {[round(x, 3) for x in fa]}")
            print(f"    as floats after:  {[round(x, 3) for x in fb]}")
            ia = struct.unpack(f"<{length // 4}i", a[start:end])
            ib = struct.unpack(f"<{length // 4}i", b[start:end])
            print(f"    as int32 before:  {ia}")
            print(f"    as int32 after:   {ib}")
    if len(regions) > 50:
        print(f"\n  ... and {len(regions) - 50} more regions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
