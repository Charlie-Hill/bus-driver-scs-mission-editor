# Bus Driver Modding Toolkit

SCS Software's 2007 bus simulation game "Bus Driver" was made primarily as a tech demo for future developments that would bring us their record breaking "Euro Truck Simulator 2" game. It's always been a game with so much potential that was unfortunately limited due to the nature of it's small & tight spec. 

After replaying the game for the 1,000th time, I wanted to make modifications to the game and thought it would be a great opportunity to flex the capability of Anthropic's Claude Code. 

Between my deep domain knowledge of the game and with some basic goals to begin with, assisted heavily by Claude I have the basics of a mission editing GUI system made using Python and tkInter along with a mirage of lower level scripts that allow us to unlock the secrets of the game.

I would love others to contribute to this project and expand the tools so that we can turn Bus Driver into a true sandbox and unlock capabilities that the developers could never have believed possible.

![preview of gui](https://i.ibb.co/YFFQ73t4/image.png)

Community modding tools for **Bus Driver** (SCS Software, 2007) — a form-based GUI
mission editor plus the archive/format tooling behind it, built by reverse-engineering
the game's file formats (no official SDK exists for this game).

Highlights:
- **A GUI mission editor** (no hand-written config files) — pick a career slot, vehicle,
  weather/time icons, and bus stops from real, verified-valid options, or load an
  existing mission and tweak it.
- **An interactive map picker** using the game's own overview map artwork, with every
  real bus-stop position plotted to scale — click to pick a stop, or let it pick a
  random valid one for you.
- **A safe deploy path**: your edits are merged into a freshly-rebuilt `base.scs`,
  never patching the live file in place, with an automatic backup before every deploy.
- **A byte-exact archive rebuilder** that doesn't rely on Python's `zipfile` module's
  metadata quirks — see `HISTORY.md` if you're curious why that mattered.

> **Legal note**: this is unofficial, community-made tooling, unaffiliated with and not
> endorsed by SCS Software. It requires your own legally-owned copy of Bus Driver — it
> does not include, and this repository does not distribute, any of the game's data or
> assets. Extraction/mining scripts here pull data out of *your own* game install
> locally; none of that output is committed to this repo (see `.gitignore`).



## Getting started (fresh clone)

**Prerequisites**: Python 3.10+, with `tkinter` (bundled with most Python installs —
on Linux you may need a package like `python3-tk`), and [Pillow](https://pypi.org/project/Pillow/):
```
pip install -r requirements.txt
```

**Setup**: clone this repo as a `modding` folder directly inside your Bus Driver
install directory (next to `base.scs`) — the tools locate the game by relative path:
```
cd "path/to/Bus Driver"
git clone <this-repo-url> modding
cd modding/tools
```

Then run the setup scripts once, in order, against your own copy of the game:
```
python extract_base.py       # unpacks base.scs into ../extracted/ (also makes a backup)
python analyze_missions.py   # mines the vanilla mission/career data into ../research/
python mine_coordinates.py   # decodes real bus-stop coordinates + camera transforms
python extract_map_image.py  # pulls the game's own overview map image for the GUI
```
(If `extract_base.py` doesn't exist yet in your checkout, extract `base.scs` — it's a
plain ZIP archive — into `modding/extracted/`, and copy it to
`modding/backups/base.scs.bak`, by hand or with `unzip`/7-Zip; see `PHASE_0-3_PLAN.md`
for the full manual steps this automates.)

## Using the mission editor

```
python mission_editor_gui.py
```

Fill in the form — mission ID, title/briefing, career slot, vehicle, weather/time icons
— then either add stops manually (every dropdown is a node index already proven to
exist in the game) or click **Pick stops on map** for a visual picker over the game's
real overview map, with every known real stop plotted to scale. Click a dot to use that
exact stop, or click empty space for a random valid one. Click **Generate mission
files**, then **Deploy to game**. Launch the game normally to test.

**Editing an existing mission**: pick it from the **Load existing** dropdown (every
vanilla mission, plus anything you've already staged) and click **Load** — every field,
including the full stop list and the map picker's pre-populated route, comes from its
real data. Re-generating asks for confirmation before overriding it.

**Reverting**: copy `modding/backups/base.scs.bak` back over `base.scs` to fully restore
vanilla. Every deploy also takes its own timestamped backup first.

**Mission IDs must start with a letter** (e.g. `custom1`, not `1`) — the game's config
format treats them as identifier tokens, and a digit-first id is silently ignored with
no error. The GUI enforces this.

## How it's put together
- `staging/` — your authored content, mirroring the game's internal archive layout
  (e.g. `staging/def/route/mymission.sii`). This is the only thing you edit by hand or
  through the GUI.
- **Deploy** (`build_full_base.py` / "Deploy to game" in the GUI) merges `staging/`
  into a freshly-rebuilt `base.scs`, backing up whatever was live first.
- `extracted/`, `backups/`, `dist/`, and the mined `research/*.json` files are all
  regenerated from your own game install by the setup scripts above — see `.gitignore`.

## Tools reference
| Script | Purpose |
|---|---|
| `mission_editor_gui.py` | The form-based mission creator (tkinter + Pillow). |
| `siifmt.py` | Parser/serializer for the SiiNunit text format used by route/mission/city defs. |
| `analyze_missions.py` | Mines all vanilla missions into `research/mission_schema.json` (node pool, career grid, vehicle/controller lists). Re-run after hand-editing staged missions so the GUI sees them as "existing". |
| `mine_coordinates.py` | Decodes real (X,Y,Z) bus-stop positions + camera orientation straight out of vanilla route files' `bus_stop_cameras` hex-float fields into `research/stop_coordinates.json`. |
| `extract_map_image.py` | Extracts the game's own overview map (`material/ui/mission/map.dds`) to `tools/assets/map_bus1.png` for the map picker background. |
| `build_full_base.py` | Merges `staging/` into a freshly-rebuilt `base.scs`, always starting from the pristine backup. `--deploy` installs it live; without that flag it just builds to `dist/` for inspection. |
| `rebuild_zip_raw.py` | The byte-exact archive rebuilder `build_full_base.py` uses internally — unmodified entries are copied verbatim from the original (header + data), only touched/new entries get fresh headers. |
| `pack_patch.py` | Standalone/experimental: zips `staging/` into `patch.scs` instead. Not wired into the GUI — see `HISTORY.md` for why. |
| `mbd_probe.py` / `diff_bytes.py` | Open research: static structural probing and byte-diffing tools for the still-undecoded proprietary `.mbd` map/terrain format. |
| `test_*.py` | Regression tests — run any of them directly with `python test_whatever.py`. |

## Known limitations
- Full map/terrain geometry (`.mbd` format) is still undecoded — the map picker uses
  real stop coordinates and the game's own overview art, not decoded road geometry. See
  `research/BUS_DRIVER_PHASE3_NOTES.md` for the reverse-engineering approach that would
  close this gap (needs someone driving the game's own in-game map editor).
- The map picker's world-to-image calibration is a verified visual fit (99%+ of known
  stops land on a drawn road), not a confirmed ground-truth transform — don't treat
  exact pixel positions on it as authoritative for anything beyond picking real stops.
- Only `script/en_us/local.def` gets your mission's title/briefing text; other
  languages show the raw `@@rt_..._tit@@` key until translated the same way.
- `pack_patch.py`'s archive-layering mechanism was never confirmed to work at runtime —
  it's kept for experimentation only, not part of the normal workflow.

See `HISTORY.md` for the debugging story behind these, `PHASE_0-3_PLAN.md` for the
original project plan, and `FUTURE_FEATURES_PLAN.md` for where this could go next.
