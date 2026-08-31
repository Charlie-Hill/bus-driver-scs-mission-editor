"""Sanity-check siifmt.py against every def/route and def/mission file in the extracted tree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import siifmt

ROOT = Path(__file__).parent.parent / "extracted"

ok, fail = 0, 0
for sub in ("def/route", "def/mission", "def/city"):
    for p in sorted((ROOT / sub).glob("*.sii")):
        text = p.read_text(encoding="utf-8", errors="replace")
        try:
            doc = siifmt.parse(text)
            rt = siifmt.dump(doc)
            doc2 = siifmt.parse(rt)
            assert len(doc2.units) == len(doc.units)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"FAIL {p}: {e}")

print(f"\n{ok} parsed OK, {fail} failed")
