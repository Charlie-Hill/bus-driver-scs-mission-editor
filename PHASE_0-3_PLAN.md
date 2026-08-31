# Bus Driver (2007, SCS Software) — Modding Feasibility & Plan

Status: **PLAN ONLY — nothing has been modified yet.** This documents what was found by
inspecting this install and researching the SCS Prism-engine ecosystem, and lays out a
phased approach for (a) writing/editing missions, (b) extracting map data for reuse, and
(c) eventually writing code-level mods. Educational use, legally owned copies.

---

## 1. What we already confirmed by inspecting this install

- **`base.scs` is a plain ZIP archive**, just with a `.scs` extension (PK\x03\x04 header
  verified). The bundled `scs_extractor.exe` in this folder is a *modern* SCS Extractor
  build and refuses it (`Unsupported file format!`) because Bus Driver predates the
  archive-format revisions that tool targets. **Standard `unzip` / 7-Zip / Explorer (via
  rename to `.zip`) opens it fine** — confirmed: `unzip -l base.scs` lists all 8,494
  entries correctly.
- Archive layout (top-level folders): `automat/`, `def/`, `effect/`, `font/`, `map/`,
  `material/`, `model/`, `prefab/`, `script/`, `sound/`, `system/`, `ui/`, `uilab/`,
  `unit/`, `vehicle/`.
- **Missions live at `def/mission/*.sii`** — one file per mission (e.g. `city1.sii`,
  `airport2.sii`, `factory6.sii`, `history4.sii`, `hotel3.sii`, `long1.sii`, ~30+ files).
  They are **plain-text `SiiNunit` files** (SCS's human-readable config format used across
  all their games), e.g.:
  ```
  SiiNunit {
  bus_line_data_table : _nameless.2259.CB88 { data_table: 8 data_table[0]: ... }
  bus_line_data : _nameless.0DC9.3F48 { node_index: 544 }
  ...
  }
  ```
  This is trivially editable/generatable by hand or by script — no reverse engineering
  needed. `def/city/*.sii` similarly holds per-city metadata.
- **The map itself is a proprietary binary format**: `map/bus1.mbd` (~1.5MB) and
  `map/ui.mbd`. Header inspection shows packed floats/ints with no recognizable public
  format signature — this is SCS's internal "map binary data" format from the
  pre-Prism2 engine era (older/different from the `.base`/`.aux` map format used by later
  ETS2/ATS, which the popular community tools — SCS Blender addon `io_scs_tools`,
  `ConverterPIX` — target). **No existing public tool reads this exact format.**
- **Prefabs** (road/intersection pieces) are `.pmd`/`.pmg`/`.pdd` files under `prefab/`
  (151 files) — also proprietary binary, likely a variant of the same era's format as
  `.mbd`.
- **The executable (`bin/win_x86/busdriver.exe`) uses SCS's "Prism" engine VFS** — string
  evidence: `prism::Vfs_device_t`, and critically it looks for **`../../base.scs`,
  `../../patch.scs`, `../../secure.scs`** relative to the exe. This is the *layered
  archive* mechanism: any of those three archives that exist get mounted, with later
  ones overriding earlier ones on a per-file basis. **This is the safe, standard way to
  mod without ever touching `base.scs`.** There is no `/mod` folder / in-game mod manager
  like modern SCS titles (confirmed by community forum discussion) — everything hangs off
  `patch.scs` (and `secure.scs` for signed/official patches).
- **There is a built-in in-game map/mission editor**, left over from SCS's internal
  tooling — evidence in the executable and asset tree: `editor_hud_hdl`,
  `ui/editor/editorhud.sii`, and editor icon materials for node types (`ico_node_start`,
  `ico_node_mission`, `ico_node_sign`, `ico_node_cut`, etc.), plus a `debug_camera`.
  Community documentation (SCS forums) confirms it's reachable via the developer console:
  1. Close the game, edit `%USERPROFILE%\Documents\Bus Driver\config.cfg`
     (confirmed present on this machine; `uset g_console "1"` is already set — just add
     `uset g_developer "1"`).
  2. Launch the game, press **`~`** (tilde/grave) to open console (there is literally a
     keybind for it: `def grave { command:"ui t console:system_02" }`).
  3. Type **`edit <mapname>`** (e.g. `edit bus1`) to enter the map/node editor.
  4. Create a `base/map/` folder next to `base.scs` for the editor to save into.
  5. Save your edits, then zip the changed `map/` (and any other touched) folders in
     **Store** (no compression needed, but Deflate works too) mode, rename to
     `patch.scs`, drop next to `base.scs`, relaunch normally (not via `edit`) to test.
  This sidesteps needing to reverse-engineer `.mbd` for *editing* — the game's own editor
  read/writes it. It does **not** by itself solve "extract map geometry into another
  engine" (see Phase 3).
- `%USERPROFILE%\Documents\Bus Driver\save\*.sii` holds per-mission save/progress state
  in the same `SiiNunit` text format — useful reference for what a "completed mission"
  record looks like, and a second, real-world example corpus of the format beyond
  `def/mission/`.
- No accessible scripting hooks (no Lua/Python console exposed to modders) were found —
  Bus Driver's console is a debug console for engine cvars (`uset g_quality`, etc.), not
  a scripting layer. Real "write code" mods means either (a) new mission/def content
  through data files (very achievable), or (b) binary-level modification of
  `busdriver.exe` (hard, last resort — see Phase 4).

---

## 2. Guiding principles

1. **Never write to `base.scs` directly.** All mods ship as a `patch.scs` (or
   differently-named archive if we later build a loader that supports multiple mod
   files). This is fully reversible — delete `patch.scs` to go back to vanilla.
2. **Keep a pristine backup** of `base.scs` and the original `config.cfg` before any
   experimentation.
3. Work file-format-first: everything under `def/`, `script/`, `automat/`, `material/`
   is human-readable text — start there for maximum payoff/effort ratio. Binary formats
   (`.mbd`, `.pmd/.pmg/.pdd`, `.tobj/.dds`, models) are progressively harder and go later.
4. Treat "extract map into another game/engine" as a **separate, research-heavy track**
   from "make new missions in Bus Driver," since the former requires reverse engineering
   an undocumented format and the latter does not.

---

## 3. Phased plan

### Phase 0 — Safe workspace setup (low effort)
- Copy `base.scs` to a backup location; never edit the live one.
- Back up `%USERPROFILE%\Documents\Bus Driver\config.cfg`.
- Fully extract `base.scs` once (`unzip base.scs -d extracted/`) into a working tree for
  reading/reference — this is our "source of truth" for asset paths and formats, not
  something we repack wholesale.
- Set up a small repo (even without git remote, `git init` locally) to track our own
  authored mod files, separate from the extracted vanilla tree.

### Phase 1 — Tooling foundations (low–medium effort)
- Write a small **`.sii` parser/serializer** (Python). Grammar is simple: `SiiNunit { }`
  root, blocks of `type : name { key: value ... }`, arrays via `key[n]:`. This unlocks
  programmatic mission/city editing and validation.
- Write a **patch packer script**: takes a staging folder mirroring the game's internal
  path layout, zips it (store or deflate, SCS accepts standard zip), writes `patch.scs`
  next to `base.scs`.
- Write an **archive diff tool**: compares our authored patch tree against the extracted
  vanilla tree so we always know exactly what we're overriding.
- Confirm round-trip: extract one mission `.sii`, re-zip untouched as `patch.scs`
  containing only that file, launch the game, confirm the mission still loads (sanity
  check that the override mechanism works before changing content).

### Phase 2 — Mission modding (medium effort, high payoff — do this first)
- Reverse-document the `def/mission/*.sii` schema by diffing all ~30 existing missions
  (bus line stop counts, node indices, any timing/scoring fields not seen in the `city1`
  sample) against `def/city/*.sii` (city geometry references) and the node graph implied
  by `node_index` values (these index into the map's road-graph nodes baked in the
  `.mbd` — so new missions must reference node indices that already exist in a city's
  map, *unless/until* Phase 3 lets us add new nodes via the in-game editor).
  - Every mission's node graph reference is a numeric index, so to be safe: build new
    missions using only node indices confirmed to exist in that map (extract via the
    in-game editor's node overlay, or by decoding enough of `.mbd`'s node table —
    Phase 3 groundwork pays off here too).
- Use the **in-game editor** (`edit <mapname>`) to place new mission start/stop nodes
  visually where the format is unclear, then inspect the `.sii`/`.mbd` diff it produces
  to learn the schema empirically (fastest way to reverse a format: change one thing,
  diff the output).
- Author new `def/mission/*.sii` + matching save-friendly IDs, package into `patch.scs`,
  and get them appearing in the mission-select UI. (May also require editing a menu/list
  `.sii` under `def/` or `ui/` that enumerates available missions — locate it during
  extraction and confirm.)
- Stretch goal: parameterize mission generation (write a script that emits N mission
  `.sii` variants from a template + a list of node indices) once the schema is confirmed.

### Phase 3 — Map/prefab extraction & reverse engineering (high effort, high risk)
Goal: get enough understanding of `.mbd` (and `.pmd`/`.pmg`/`.pdd` prefabs) to either
(a) let the game's own editor be the "export" surface, or (b) write an independent parser
that dumps geometry/terrain/road-spline data into a portable format (glTF/OBJ + a custom
JSON road graph) usable in another engine (Unity/Unreal/Godot).
- Start from the known: this is the **predecessor** of the format SCS later formalized for
  ETS2/ATS (`.base`/`.aux`, documented and supported by `io_scs_tools` and `mwl4`'s
  `ConverterPIX`). Read those tools' source for conceptual scaffolding (terrain
  quads/heightmaps, item types, node tables, prefab curve data) even though the exact
  byte layout here is older and different — the *design vocabulary* likely transfers
  (node lists, item lists, sector-based terrain).
- Use the in-game editor as an oracle: make one controlled edit at a time (move a single
  node, add a single prefab), diff the `.mbd` bytes before/after, and correlate byte
  offsets with the visible change. This is the standard black-box reverse-engineering
  loop and is far more tractable than static analysis alone.
- Cross-check header fields already visible: `bus1.mbd` starts with 4 little-endian
  int32s (`0xD4, 0x340, 0x1DBF, 0x4`) that read like counts (e.g. node count / item
  count / size / version) followed by a run of what look like float triples (position
  data) — worth confirming with a hex editor + the editor-diff method above.
- Consider also checking `busdriver.exe` in a disassembler (Ghidra/IDA free) for the
  `.mbd` loader function — the VFS/Prism engine strings confirm this is discoverable
  native code, not encrypted, and the load routine will directly reveal the struct
  layout. This is the most reliable route if the diffing approach stalls, at the cost of
  needing basic reverse-engineering skills.
- Output target: a converter `mbd2gltf.py` (or similar) once the format is known,
  producing terrain mesh + road spline/node graph + prefab placements, importable into
  Blender/Unity/Godot for reuse outside Bus Driver.
- **Scope warning**: this phase has no guaranteed timeline — treat Phases 1–2 as the
  concrete deliverable and this as an open-ended research project alongside it.

### Phase 4 — Code-level modding (highest effort, likely last resort)
- Bus Driver exposes no scripting API to modders (unlike some later titles). "Writing
  code" for new gameplay logic realistically means one of:
  1. **Data-driven extension** — most gameplay (routes, timing, scoring, vehicle stats
     under `vehicle/`, `unit/`) is `.sii`/`.def` text, so most "logic" changes are really
     data changes. Push this as far as possible before considering binary patching.
  2. **DLL injection / function hooking** on `busdriver.exe` (e.g. via MinHook) to alter
     runtime behavior — legitimate for personal single-player educational modding of a
     legally owned game, but high effort, fragile across relaunches, and offers no
     redistribution story. Only pursue this for specific behaviors that data files
     genuinely cannot express, after Phases 1–3 are exhausted.
- Not planned in the near term; listed here for completeness.

---

## 4. Immediate next actions (once you say go)
1. Back up `base.scs` and `config.cfg`.
2. Extract full archive to a working/reference tree.
3. Add `uset g_developer "1"` to `config.cfg`, launch, confirm `~` console and
   `edit bus1` open the internal editor.
4. Build the `.sii` parser + patch-packer scripts (Phase 1).
5. Do the "repackage one untouched mission file as patch.scs" round-trip test to prove
   the override mechanism before changing any content.

## 5. Legal/ethical notes
- All work here targets legally owned copies for personal/educational modding.
- Don't redistribute extracted/decompiled SCS assets or binaries; share only your own
  authored mission/patch content and, if a converter is built, the converter tool itself
  (not bundled game data).
