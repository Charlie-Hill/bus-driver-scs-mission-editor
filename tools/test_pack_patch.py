"""Regression test: base.scs stores every entry with ZERO compression, and patch.scs
must match that (this old engine's zipfs reader is suspected to not handle Deflate --
see README caveats). Guards against pack_patch.py silently reverting to ZIP_DEFLATED."""
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
GAME_ROOT = ROOT.parent
BASE_SCS = GAME_ROOT / "base.scs"

with zipfile.ZipFile(BASE_SCS) as z:
    methods = {info.filename: info.compress_type for info in z.infolist()}
    non_stored = {n: m for n, m in methods.items() if m != zipfile.ZIP_STORED}
    assert not non_stored, f"base.scs has non-Stored entries (unexpected): {list(non_stored)[:5]}"
    print(f"base.scs: all {len(methods)} entries confirmed Stored (0 compression).")

import pack_patch  # noqa: E402
import inspect
src = inspect.getsource(pack_patch.build_patch)
assert "ZIP_STORED" in src, "pack_patch.build_patch must use zipfile.ZIP_STORED to match base.scs"
assert "ZIP_DEFLATED" not in src, "pack_patch.build_patch must NOT use ZIP_DEFLATED"
print("pack_patch.py confirmed using ZIP_STORED.")
print("\nPASSED")
