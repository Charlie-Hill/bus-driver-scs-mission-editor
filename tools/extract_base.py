"""
Phase 0 setup: extract the game's base.scs and take the pristine backups everything
else in this toolkit assumes exist. Safe to re-run -- never overwrites an existing
backup, and re-extracting just refreshes the read-only reference tree.

base.scs turns out to be a plain ZIP archive (PK header, confirmed by inspection) with
every entry stored uncompressed -- no special tool needed, Python's stdlib zipfile
handles it directly despite it predating the modern SCS Extractor's supported format
range.

Run this once after cloning, before anything else:
    python extract_base.py
"""
import shutil
import zipfile
from pathlib import Path

GAME_ROOT = Path(__file__).parent.parent.parent
MODDING = Path(__file__).parent.parent
BASE_SCS = GAME_ROOT / "base.scs"
CONFIG_CFG = Path.home() / "Documents" / "Bus Driver" / "config.cfg"

BACKUPS = MODDING / "backups"
EXTRACTED = MODDING / "extracted"


def main():
    if not BASE_SCS.exists():
        raise FileNotFoundError(
            f"{BASE_SCS} not found -- run this from a 'modding' folder placed directly "
            f"inside your Bus Driver install directory (next to base.scs)."
        )

    BACKUPS.mkdir(exist_ok=True)
    base_backup = BACKUPS / "base.scs.bak"
    if not base_backup.exists():
        print(f"Backing up {BASE_SCS} -> {base_backup} (one-time, ~230MB, may take a "
              f"few seconds)...")
        shutil.copyfile(BASE_SCS, base_backup)
    else:
        print(f"Pristine backup already exists at {base_backup}, leaving it alone.")

    if CONFIG_CFG.exists():
        config_backup = BACKUPS / "config.cfg.bak"
        if not config_backup.exists():
            shutil.copyfile(CONFIG_CFG, config_backup)
            print(f"Backed up {CONFIG_CFG} -> {config_backup}")
    else:
        print(f"(No config.cfg found at {CONFIG_CFG} yet -- normal if you haven't "
              f"launched the game once. Nothing to back up.)")

    print(f"Extracting {BASE_SCS} -> {EXTRACTED} ...")
    EXTRACTED.mkdir(exist_ok=True)
    with zipfile.ZipFile(base_backup if base_backup.exists() else BASE_SCS) as z:
        z.extractall(EXTRACTED)
        n = len(z.infolist())
    print(f"Done: {n} entries extracted.")
    print("\nNext: python analyze_missions.py && python mine_coordinates.py "
          "&& python extract_map_image.py")


if __name__ == "__main__":
    main()
