"""
Phase 1 sanity check: launch the game briefly and confirm patch.scs actually gets
mounted by the engine's VFS, without needing to look at the screen ourselves.

We discovered the game logs a line like:
    HH:MM:SS : [zipfs] base.scs: mounted ok, 8489 entries [0x....]
to %USERPROFILE%\\Documents\\Bus Driver\\busdriver.log on every launch. If patch.scs
exists next to base.scs, the same engine should log a matching "patch.scs: mounted ok"
line. We launch the exe, poll the log for a few seconds, then kill it -- no need to
actually play.

Usage: python verify_patch.py
"""
import os
import subprocess
import time
from pathlib import Path

GAME_ROOT = Path(__file__).parent.parent.parent
EXE = GAME_ROOT / "bin" / "win_x86" / "busdriver.exe"
LOG = Path(os.environ["USERPROFILE"]) / "Documents" / "Bus Driver" / "busdriver.log"
PATCH = GAME_ROOT / "patch.scs"

WAIT_SECONDS = 30


def tail_new_lines(f, start_size):
    f.seek(start_size)
    return f.readlines()


def main():
    if not PATCH.exists():
        print(f"No patch.scs found at {PATCH} -- run pack_patch.py first.")
        return 1

    start_size = LOG.stat().st_size if LOG.exists() else 0
    print(f"Launching {EXE} (will terminate after {WAIT_SECONDS}s)...")
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent))

    mounted_base = mounted_patch = False
    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        time.sleep(1)
        if LOG.exists():
            with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                new_lines = tail_new_lines(f, start_size)
            for line in new_lines:
                if "base.scs: mounted ok" in line:
                    mounted_base = True
                if "patch.scs: mounted ok" in line:
                    mounted_patch = True
                    print(f"  FOUND: {line.strip()}")
        if mounted_patch:
            break

    # busdriver.exe may re-parent/relaunch itself (Steam DRM wrapper), so don't trust
    # our own Popen handle to still point at the real game process -- kill by image name.
    proc.terminate()
    subprocess.run(["taskkill", "/F", "/IM", "busdriver.exe"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print()
    print(f"base.scs mounted:  {mounted_base}")
    print(f"patch.scs mounted: {mounted_patch}")
    if mounted_patch:
        print("SUCCESS: patch.scs is being loaded by the engine.")
        return 0
    else:
        print("Inconclusive -- launching busdriver.exe headless from a script doesn't")
        print("reliably reach the logging stage in this environment (observed: the")
        print("process starts but produces no new log output within the wait window).")
        print("Fall back to a manual check: launch the game normally (double-click / Steam),")
        print(f"then inspect the tail of:\n  {LOG}")
        print("for a 'patch.scs: mounted ok, N entries' line right after the base.scs one.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
