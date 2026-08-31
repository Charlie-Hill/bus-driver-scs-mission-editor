"""
Phase 1: pack the modding/staging/ tree (which mirrors the game's internal archive
path layout, e.g. staging/def/route/my_mission.sii) into patch.scs and drop it next to
base.scs so the game's layered VFS (base.scs -> patch.scs -> secure.scs) picks it up.

Also copies a timestamped backup into modding/dist/ so we keep history of every patch
we've built, and NEVER touches base.scs.

Usage:
    python pack_patch.py            # build + deploy patch.scs
    python pack_patch.py --dry-run  # just list what would be packed
"""
import sys
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

GAME_ROOT = Path(__file__).parent.parent.parent   # .../Bus Driver
MODDING = GAME_ROOT / "modding"
STAGING = MODDING / "staging"
DIST = MODDING / "dist"
PATCH_TARGET = GAME_ROOT / "patch.scs"


def build_patch(dry_run: bool = False) -> Path | None:
    files = sorted(p for p in STAGING.rglob("*") if p.is_file())
    if not files:
        print(f"Nothing staged under {STAGING} -- add files mirroring the game's internal "
              f"path layout first (e.g. staging/def/route/my_mission.sii).")
        return None

    print(f"Packing {len(files)} file(s) from {STAGING}:")
    for f in files:
        print(f"  {f.relative_to(STAGING).as_posix()}")

    if dry_run:
        return None

    DIST.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dist_copy = DIST / f"patch_{stamp}.scs"

    # base.scs stores every entry with ZERO compression (confirmed via `unzip -v`) --
    # this matches SCS community docs saying .scs archives need Store mode. Using
    # Deflate here (as an earlier version of this script did) is the leading suspect
    # for patch.scs silently not being picked up by this old engine's zipfs reader.
    with zipfile.ZipFile(dist_copy, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            arcname = f.relative_to(STAGING).as_posix()
            z.write(f, arcname)

    shutil.copyfile(dist_copy, PATCH_TARGET)
    print(f"\nWrote {dist_copy}")
    print(f"Deployed -> {PATCH_TARGET}")
    return PATCH_TARGET


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    build_patch(dry_run=dry)
