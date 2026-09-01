# Future features — growing this into a full Bus Driver modding suite

Status: planning only, nothing here is implemented. The mission editor is one tool
in what could be a bigger GUI app. This sketches out what else fits, roughly ordered by
how directly it builds on what already exists.

## Near-term: extending what's already built

### 1. Multi-tab app shell
Right now `mission_editor_gui.py` is a single-window tool. The natural next step before
adding more tools is restructuring it into a `ttk.Notebook`-based shell with the mission
editor as one tab, so everything below has an obvious home instead of becoming more
single-purpose scripts. Low effort, unblocks everything else in this list.

### 2. Localization editor
Every mission's title/briefing only gets written to `script/en_us/local.def`. A tab
that shows all languages side by side (the archive already has `cs_cz`, `de_de`,
`en_gb`, `es_es`, `fr_fr`, `hu_hu`, `it_it`, `nl_nl`, `pl_pl`, `ru_ru`) and lets you fill
in translations for a mission you've authored, writing each into its own staged
`local.def`. Straightforward, same file-patching approach already in use.

### 3. Career grid visual editor
`mission_schema.json` already models the tier×rank grid. A visual tab showing the grid
as an actual grid (not a dropdown of "free slots") — click a cell to jump to editing
whatever mission lives there, drag to reassign tier/rank, see at a glance which slots
are free. Would also be the natural place to surface the "two missions in the same
slot" conflict warning proactively instead of only at generate-time.

### 4. Vehicle/timing tuning tab
`def/vehicle/*.sii` (brakes, chassis, engine per vehicle) is untouched territory —
another `.sii`-based format `siifmt.py` can already parse. A tab for tweaking numeric
vehicle stats (top speed, braking, handling) per vehicle type, generating overrides the
same way missions do. Good next target specifically because it reuses 100% of the
existing patch-and-deploy pipeline — the mission editor's `_write_staged`/deploy code
isn't mission-specific in spirit, just in which files it happens to touch.

### 5. Map picker improvements
- Show a small preview image or the destination city name near each cluster of stops
  (would need clustering + reverse-lookup from node → likely city, which is buildable
  today by cross-referencing `def/city/*.sii` names against nearby stop density; not
  exact but useful).
- Draw the *existing* vanilla missions' routes on the map too (toggleable overlay), so
  you can see what territory is already "claimed" by other missions and route around it
  intentionally, or deliberately overlap.
- Zoom/pan for finer clicking in dense areas (currently one fixed 820×820 view).
- A small distance/time estimate readout as you add stops (straight-line, not routed —
  still no road graph — but useful for sanity-checking a route's total length against
  the time_limit you set).

## Medium-term: needs new reverse-engineering, but well-scoped

### 6. `.mbd` decoding (real terrain/road geometry)
Still the single biggest open item from the original plan. Would unlock:
- A real rendered top-down map (actual road/terrain geometry instead of the game's
  painted overview art) as the picker background, pannable/zoomable at any resolution.
- Validating a clicked point against the actual road graph instead of only offering
  known existing stops — i.e. genuinely new stop positions, not just reused ones.
- Exporting the map into another engine (the original plan's Phase 3 stretch goal).

Approach is already documented in `research/BUS_DRIVER_PHASE3_NOTES.md`: use the
in-game map editor (`edit <map>` console command) as an oracle, making one controlled
change at a time and diffing the `.mbd` bytes before/after (`diff_bytes.py` is ready for
this). Needs a human driving the editor — the biggest reason this hasn't happened yet is
that it's an interactive, iterative process, not something to automate away.

### 7. Prefab / road-piece browser
`prefab/*.pmd/.pmg/.pdd` (151 files: intersections, road segments) are the same era's
format as `.mbd`, likely sharing structure once one is cracked. A viewer for these
(even just metadata — dimensions, connection points) would help anyone wanting to
understand the road network's building blocks, and is a natural side-quest once `.mbd`
parsing is underway.

### 8. Save-game inspector/editor
`%USERPROFILE%\Documents\Bus Driver\save\*.sii` holds per-mission completion records in
the same SiiNunit format `siifmt.py` already parses. A tab to view/edit best times,
mark missions complete/incomplete, or reset progress — useful for testing new missions
without replaying the whole career to unlock a slot, and technically almost free given
the existing parser.

## Longer-term / bigger swings

### 9. Full mission scripting beyond bus routes
`prison_mission_ctrl` exists as a second controller type in vanilla data (used by 3
missions) with a completely different structure (no bus stops) that isn't reverse
documented yet. Understanding and exposing that controller type (and any others that
might exist but aren't used by any vanilla mission — worth checking `busdriver.exe`'s
strings for controller-type names beyond the two seen in data) would meaningfully
expand what kind of missions the editor can create, not just parameter variations on
the existing bus-route format.

### 10. Asset browser / swapper — partially done
`extract_assets.py` + `asset_browser_gui.py` now cover the "browse/search/preview every
image and cataloged model" half of this. The mission editor also shows real game icons
(vehicle, weather/time/location) and mission thumbnails live via `asset_catalog.py` +
`asset_preview_widget.py`. Still open: an actual "swap what model a vehicle id renders
as" editor needs a `.pmd`/`.pmg` (model format) viewer/decoder, which doesn't exist yet
(see item 7). A few more naming-convention lookups worth adding to `asset_catalog.py`
once there's a use for them: `vehicle/driveable/<name>/<name>.dds` (confirmed exact —
the actual vehicle livery texture, distinct from its `busico_*` menu icon).
`model/skybox/sky_*.dds` also exists (one per weather/time condition, e.g. `sky_rain`,
`sky_fog`, `sky_dawn`, `sky_sunset`) and could pair with the weather/time icon previews
for a fuller "what will this look like" picture without needing terrain rendering at
all — but unlike the other three conventions, the skybox filenames don't map 1:1 onto
this project's icon codes (`w_clear`/`min_08`/etc.), so that mapping would need to be
worked out by hand rather than assumed.

### 11. One-click mod packaging/sharing
A "export this mission as a shareable package" feature — bundle a mission's
`def/route/*.sii` + `def/mission/*.sii` + `local.def` fragment + any custom vehicle
overrides into a single file another user of this toolkit could drop into their own
`staging/` and deploy. Needs a defined package format and an "import" counterpart in the
GUI. Directly useful once there's any kind of community around this project.

### 12. Undo/version history for staged missions
`staging/` currently has no history — overwriting a mission's files is final (aside
from the base.scs-level backups, which are whole-archive, not per-mission). A
lightweight local history (even just timestamped copies on every Generate, independent
of git) would make experimentation less risky, especially for anyone not using git
themselves day-to-day.

## Explicitly out of scope for now
- **Binary patching `busdriver.exe`** (Phase 4 in the original plan) — real code-level
  mods would need this, but it's a different risk/skill category (reverse engineering
  compiled code, hooking) from everything above, which all stays in the safe
  data-file-and-archive territory. Worth revisiting only once the data-driven surface
  area (this whole list) is exhausted and something is found that genuinely can't be
  expressed as data.
- **Multiplayer/anything requiring new engine features** — Bus Driver has no such
  systems to extend; out of reach without engine-level modification.
