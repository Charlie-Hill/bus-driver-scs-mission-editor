# Development history / debugging log

Kept for transparency and for anyone hitting similar issues modding an old SCS Software
title. Not needed reading to use the tool — see `README.md` for that.

## Bug: "old mission persists after re-overriding it"
Cause: the GUI used to offer two deploy buttons. Clicking "Build + deploy patch.scs"
after previously using "Rebuild + deploy base.scs" left the newer edit sitting inert in
`patch.scs` while `base.scs` (which the game actually reads) kept showing the *older*
content — looking exactly like a stale duplicate that "won't go away", when really two
edits just ended up in two different files. Fixed structurally, not just for this one
case: the patch.scs button is gone from the GUI entirely (there is now exactly one
deploy button, **"Deploy to game"**, which always rebuilds `base.scs`), and it now
proactively detects and offers to delete any stray `patch.scs` it finds before
deploying. `pack_patch.py` still exists for anyone deliberately experimenting with the
patch.scs mechanism from the command line, but it's no longer one click away from the
mission you're actively editing.

Also fixed while investigating: our own test suite (`test_gui_smoke.py`) was writing
test missions into the REAL `staging/` directory and relying on manual cleanup, which
leaked stray test artifacts into it more than once. It now runs entirely against a
throwaway temp directory and never touches `staging/` at all.

## Why there's exactly one deploy mechanism now
`build_full_base.py` / "Deploy to game" merges `staging/` directly into a freshly-built
`base.scs` — the exact archive the game is *proven* to load (it's the only thing that's
ever demonstrably worked). No separate mechanism to trust. Turns out to be fast in
practice (~1-2s) since there's no compression involved — rewriting 230MB of
already-uncompressed bytes is just an I/O copy. A timestamped backup is taken
automatically before every deploy, in addition to the original pristine backup taken
once on first setup.

There used to be a second option (`pack_patch.py` / a "Build + deploy patch.scs"
button), relying on a base/patch/secure archive-layering VFS mechanism we found string
evidence for inside `busdriver.exe` but were never able to positively confirm applies at
runtime. It caused the bug above and was removed from the GUI. `pack_patch.py` still
exists as a standalone script for anyone who wants to experiment with that mechanism
directly.

## Investigation: override didn't take effect at all
After deploying a `schoolbus1` override (different vehicle/icons), launching the game
and starting that mission showed the **unmodified vanilla content**, despite the on-disk
`base.scs` verifiably containing the change (confirmed byte-for-byte against what was
deployed).

Found and fixed one real discrepancy: Python's `zipfile` module was silently rewriting
metadata on **every** entry when rebuilding the archive — not just the ones being
changed — bumping "version needed to extract" from 1.0 to 2.0 on all 8,489 entries, and
forcing `external_attr` from `0` to `0o600<<16` even when explicitly set to match the
original (confirmed: this happens inside `zipfile.writestr`/`.open()` itself). The
DOS-relevant low byte of `external_attr` was unaffected either way, so this was more
likely cosmetic than causal, but since it was a genuine, verified difference from the
original archive format, it's eliminated entirely: `rebuild_zip_raw.py` reconstructs the
archive at the byte level, copying every unmodified entry's local header + central
directory record **verbatim** from the original (see `test_rebuild_zip_raw.py`, which
confirms thousands of entries are byte-identical metadata-and-content to the pristine
backup) and only constructing fresh 1.0-spec headers for changed entries.
`build_full_base.py` always rebuilds from the pristine backup, never from a
possibly-already-modified live `base.scs`, so repeated rebuilds can't compound.

Separately found (unrelated, but worth knowing): `%USERPROFILE%\Documents\Bus
Driver\game.crash` can appear from an ACCESS_VIOLATION during `edit <map>`
console/editor use — that in-game editor is unstable in this build. Also worth **fully
closing the game (and reopening) between tests** rather than reloading via the in-game
menu, in case something is only re-read at process start.

## Bug: crash / corrupted text when saving a loaded mission's briefing
The game's own localization format uses literal `\r...\0` in-game text-styling codes
(e.g. `"...\rWestside\0..."`). `_write_staged()` in the mission editor used to feed
loaded/typed title & briefing text straight into `re.sub()`'s **replacement-string**
argument, which Python treats specially (`\g<name>`, `\1`, ...). A bare `\g` (e.g. from
someone experimenting with the game's own styling codes) crashes with
`re.error: missing < at position N`; `\r`/`\0` alone don't crash but get silently
corrupted into real control bytes instead of staying literal text. Fixed by using a
replacement **function** instead of a string — Python never backslash-interprets
function replacements. Covered by a regression test using real vanilla briefing text
that contains these codes.

## Map picker: finding real coordinates and a real map image without decoding `.mbd`
Phase 3 (decoding the proprietary `.mbd` map format to get real terrain/road geometry)
is still an open problem — but two things turned out not to need it:

- **Real bus-stop coordinates**: every vanilla route file's `bus_stop_cameras` field
  encodes a real (X,Y,Z) camera position + orientation quaternion as hex float32 tokens
  (most entries — a few are a `(0,0,0)(1;0,0,0)` placeholder meaning "no custom
  camera"). Decoded and cross-referenced against each route's stop-node-index list to
  get real coordinates for 183 of the 207 known-valid node indices, confirmed
  round-trip-exact and physically sane (quaternions satisfy w²+x²+y²+z²≈1).
- **Real map artwork**: `material/ui/mission/map.dds` (1024×1024, uncompressed RGB) is a
  genuine painted overview of the whole playable area — coastline, city blocks,
  mountains, airport runway, drawn bus routes. Found by surveying every large texture in
  the archive for map-shaped candidates.

Calibrating world (X,Z) → image pixel: tried the obvious shortcut first (each route's
`overlay_offset_x/y` field against its average stop position) and it fit badly (RMSE
~160px on 32 samples), so that field is almost certainly just manual mission-select menu
layout, unrelated to world position. A plain min/max bounding-box fit (no rotation, no
flip) did much better — rendering all known points on the map and checking whether they
land on a road-colored pixel got 161/183 (88%) right away. Searching for a small
per-axis margin expanding that bounding box (the true road network apparently doesn't
extend edge-to-edge in the image) improved that to 182/183 (99.5%) — see
`mine_coordinates.py` for the found margin values and `test_map_calibration.py` for the
regression check.
