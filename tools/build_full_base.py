"""
Fallback / more-certain path to Phase 1's patch.scs approach: instead of relying on the
unproven patch.scs override mechanism, rebuild base.scs itself with staging/ merged in.

Why this is more certain: base.scs is the exact archive we've PROVEN the game loads
(it's the only thing that's ever worked). patch.scs relies on a VFS layering mechanism
we found evidence of in the exe (the literal string "../../patch.scs") but have not been
able to positively confirm actually applies overrides at runtime -- it may have been the
official-patch/DRM channel rather than a general mod hook. Rebuilding base.scs removes
that uncertainty entirely at the cost of a slower iteration loop (~230MB rewrite instead
of a few KB).

What it does:
  1. Opens the ORIGINAL base.scs (read-only) entry by entry.
  2. For every entry, uses the staged/ version instead if one exists at that path,
     otherwise copies the original bytes through unchanged.
  3. Appends any staged files that don't exist in the original archive at all (i.e. new
     missions).
  4. Writes everything out with ZIP_STORED (zero compression), matching the original
     archive's format exactly (confirmed: all 8,489 original entries are Stored).
  5. Never touches the original base.scs until the new one is built and verified -- the
     original is only overwritten (after an extra backup) once you pass --deploy.

Usage:
    python build_full_base.py                 # build modding/dist/base_modded.scs only
    python build_full_base.py --deploy         # build AND replace the live base.scs
                                                 # (keeps a fresh timestamped backup first)
"""
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import rebuild_zip_raw

GAME_ROOT = Path(__file__).parent.parent.parent
MODDING = GAME_ROOT / "modding"
STAGING = MODDING / "staging"
DIST = MODDING / "dist"
BACKUPS = MODDING / "backups"
BASE_SCS = GAME_ROOT / "base.scs"
PRISTINE_BASE = BACKUPS / "base.scs.bak"


def build(output_path: Path) -> tuple[int, int]:
    # Rebuild from the PRISTINE backup, not the live base.scs -- so re-running this
    # (e.g. after removing a mission from staging/) never compounds onto a previous
    # mod pass, and every build is staging/ applied cleanly on top of vanilla.
    # Uses a byte-exact rebuilder (see rebuild_zip_raw.py): unmodified entries are
    # copied verbatim (header + data) from the original, only touched/new entries get
    # freshly constructed 1.0-spec headers -- this was written specifically to rule out
    # zipfile-module metadata quirks (version-needed, external_attr) as a cause of
    # overrides not applying in-game.
    source = PRISTINE_BASE if PRISTINE_BASE.exists() else BASE_SCS
    return rebuild_zip_raw.rebuild(source, STAGING, output_path)


def verify(output_path: Path):
    with zipfile.ZipFile(output_path) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"Corrupt entry in rebuilt archive: {bad}")
        n = len(z.infolist())
        methods = {i.compress_type for i in z.infolist()}
        if methods != {zipfile.ZIP_STORED}:
            raise RuntimeError(f"Unexpected compression methods in output: {methods}")
    print(f"Verified: {n} entries, all Stored, zero CRC errors.")


def main():
    deploy = "--deploy" in sys.argv
    DIST.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = DIST / f"base_modded_{stamp}.scs"

    source = PRISTINE_BASE if PRISTINE_BASE.exists() else BASE_SCS
    print(f"Rebuilding base.scs from {source} + {STAGING} ...")
    overridden, added = build(output_path)
    print(f"  {overridden} original file(s) overridden by staged versions")
    print(f"  {added} new file(s) added from staging")
    print(f"Wrote {output_path} ({output_path.stat().st_size:,} bytes)")

    verify(output_path)

    if not deploy:
        print("\nDry run only (no --deploy passed). To install this into the live game:")
        print(f"  python build_full_base.py --deploy")
        return

    BACKUPS.mkdir(exist_ok=True)
    fresh_backup = BACKUPS / f"base_before_{stamp}.scs.bak"
    print(f"\nBacking up current live base.scs -> {fresh_backup}")
    shutil.copyfile(BASE_SCS, fresh_backup)

    print(f"Deploying rebuilt archive -> {BASE_SCS}")
    shutil.copyfile(output_path, BASE_SCS)
    print("Done. Launch the game normally to test.")
    print(f"To revert: copy {fresh_backup} back over {BASE_SCS} "
          f"(or use modding/backups/base.scs.bak, the very first pristine copy).")


if __name__ == "__main__":
    main()
