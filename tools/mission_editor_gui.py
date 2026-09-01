"""
Bus Driver Mission Editor -- a form-based GUI for authoring new missions without
hand-writing SiiNunit text.

Built on the mined schema in modding/research/mission_schema.json (run
analyze_missions.py first if that file is missing/stale). Every dropdown is populated
from REAL data pulled out of the existing 40 vanilla missions:
  - bus-stop node indices: the pool of node_index values already proven to exist on the
    bus1 map (used by at least one existing mission), so every stop you pick is a stop
    the game engine already knows how to render.
  - career tier/rank slot: only free (unoccupied) grid slots are offered by default, so
    you don't silently overwrite an existing mission's place in the campaign menu.
  - vehicle + controller type + map + all 4 icon categories (time-of-day, am/pm,
    weather, location): every dropdown is a fixed (readonly) list of values actually
    used somewhere in the vanilla missions -- no free-text field that could produce an
    id/token/icon-name the game doesn't recognize.

"Load existing" picks any vanilla OR already-staged mission id, reads its def/route +
def/mission files (and pulls its title/briefing back out of local.def) straight into
every field above, including rebuilding the stop list -- so you can tweak an existing
mission instead of starting from scratch. Saving over an existing id asks for
confirmation before writing to staging/.

"Deploy to game" merges staging/ directly into a fresh base.scs (~230MB rewrite, still
only ~1-2s since no compression is involved) -- the exact file already proven to load,
backed up automatically before every deploy (see modding/backups/). This used to be one
of two deploy options; the other ("Build + deploy patch.scs", relying on an unconfirmed
archive-layering VFS mechanism) was removed from this bar after it caused a real bug:
clicking it after previously deploying to base.scs left a newer edit sitting inert in
patch.scs while base.scs (which the game actually reads) kept showing older content --
looking exactly like a stale/duplicate mission that "won't go away". patch.scs support
still exists for experimentation (pack_patch.py, run from the command line), and
"Deploy to game" now proactively offers to delete a stray patch.scs it finds, since its
mere presence is a standing source of that same ambiguity.

What it generates, into modding/staging/ (mirroring the game's internal archive layout):
  - def/route/<id>.sii     -- the mission definition (times, stops, vehicle, career slot)
  - def/mission/<id>.sii   -- the bus-stop node-index list
  - script/en_us/local.def -- appended with rt_<id>_tit / rt_<id>_brf text entries
                              (full original file is copied in first so we don't clobber
                              every other English string when this overrides the vanilla
                              file)

Bus-stop cameras: rather than waiting on full .mbd decoding (Phase 3, still open), we
mine REAL (X, Y, Z) positions + camera orientation quaternions straight out of every
vanilla route file's bus_stop_cameras field (see mine_coordinates.py -- most entries are
hex-encoded float32 camera transforms, not placeholders) and key them by node_index.
183 of the 207 known-good node indices have a real camera this way. Whenever a stop uses
one of those nodes, its real camera transform is used automatically; only genuinely
uncharted nodes fall back to the game's own "no custom camera" placeholder.

Map picker: "Pick stops on map..." opens a 2D scatter plot of every node_index we have
real coordinates for (from the same mining pass) -- click near a point to use that exact
stop, or click empty space to get a random known stop (we can't validate an arbitrary
click as a real road-graph position without full .mbd decoding, so empty space always
resolves to a real, working node rather than inventing one that might not exist). This
is NOT the game's actual map artwork -- no such asset exists in this game's files (we
checked; material/ui/overlay.dds, the only candidate, is just a UI vignette/glow, not a
map) -- it's a to-scale plot of real in-game stop positions, which in aggregate traces
the shape of the road network well enough to navigate by.

Run: python mission_editor_gui.py
"""
import json
import random
import re
import struct
import sys
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
from pathlib import Path

try:
    from PIL import Image, ImageTk
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

sys.path.insert(0, str(Path(__file__).parent))
import pack_patch
import build_full_base
import siifmt
from asset_catalog import AssetIndex
from asset_preview_widget import AssetPreviewLabel, set_app_icon

ROOT = Path(__file__).parent.parent
EXTRACTED = ROOT / "extracted"
STAGING = ROOT / "staging"
RESEARCH = ROOT / "research"
SCHEMA_PATH = RESEARCH / "mission_schema.json"
COORDS_PATH = RESEARCH / "stop_coordinates.json"
MAP_IMAGE_PATH = Path(__file__).parent / "assets" / "map_bus1.png"

DEFAULT_PASSENGER_MODEL = "/model/misc/people/crowd.pmd"
PLACEHOLDER_CAMERA = "(0, 0, 0) (1; 0, 0, 0)"


def load_schema() -> dict:
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(
            f"{SCHEMA_PATH} not found -- run analyze_missions.py first."
        )
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


DEFAULT_MAP_CALIBRATION = {"z_margin_low_frac": 0.0, "z_margin_high_frac": 0.0, "x_margin_frac": 0.0}


def load_coords() -> dict:
    """node_index (int) -> {x,y,z,qw,qx,qy,qz,seen_in}. Empty dict (map picker/real
    cameras just won't be available) if mine_coordinates.py hasn't been run yet."""
    if not COORDS_PATH.exists():
        return {}
    raw = json.loads(COORDS_PATH.read_text(encoding="utf-8"))
    return {int(k): v for k, v in raw.items() if not k.startswith("_")}


def load_map_calibration() -> dict:
    """Margin fractions that expand the plain min/max bounding-box fit before mapping
    world (X,Z) to the overview map image -- see mine_coordinates.py for how these were
    found (a search over which margin puts the most known stops on a road-colored
    pixel). Falls back to zero margin (the original plain fit) for older coordinate
    data files that predate this field."""
    if not COORDS_PATH.exists():
        return dict(DEFAULT_MAP_CALIBRATION)
    raw = json.loads(COORDS_PATH.read_text(encoding="utf-8"))
    return raw.get("_map_calibration", dict(DEFAULT_MAP_CALIBRATION))


def existing_ids(schema: dict) -> set[str]:
    ids = {m["id"] for m in schema["missions"]}
    staged_routes = STAGING / "def" / "route"
    if staged_routes.exists():
        ids |= {p.stem for p in staged_routes.glob("*.sii")}
    return ids


def find_relpath(relpath: str) -> Path | None:
    """Look up a file by its internal archive-relative path, preferring anything
    already staged (our own edits) over the read-only vanilla extraction."""
    staged = STAGING / relpath
    if staged.exists():
        return staged
    vanilla = EXTRACTED / relpath
    if vanilla.exists():
        return vanilla
    return None


def find_local_strings(mission_id: str) -> tuple[str, str]:
    """Best-effort lookup of an existing mission's title/briefing text out of
    script/en_us/local.def (staged copy if we've touched it, else vanilla)."""
    p = find_relpath("script/en_us/local.def")
    if not p:
        return "", ""
    text = p.read_text(encoding="utf-8", errors="replace")
    tit = re.search(rf'rt_{re.escape(mission_id)}_tit:\s*"([^"]*)"', text)
    brf = re.search(rf'rt_{re.escape(mission_id)}_brf:\s*"([^"]*)"', text)
    return (tit.group(1) if tit else ""), (brf.group(1) if brf else "")


class StopRow:
    def __init__(self, parent, node_choices: list[str], remove_cb, initial: dict | None = None):
        initial = initial or {}
        self.frame = ttk.Frame(parent)
        self.node_var = tk.StringVar(
            value=str(initial.get("node", node_choices[0] if node_choices else "")))
        self.enter_var = tk.StringVar(value=str(initial.get("enter", 5)))
        self.leave_var = tk.StringVar(value=str(initial.get("leave", 5)))
        self.drive_var = tk.StringVar(value=str(initial.get("drive", 30)))
        self.wait_var = tk.StringVar(value=str(initial.get("wait", 7)))

        ttk.Label(self.frame, text="node:").pack(side="left")
        ttk.Combobox(self.frame, textvariable=self.node_var, values=node_choices,
                     width=8, state="readonly").pack(side="left", padx=2)
        for label, var, lo, hi in (
                ("board:", self.enter_var, 0, 99),
                ("alight:", self.leave_var, 0, 99),
                ("drive s:", self.drive_var, 0, 999),
                ("wait s:", self.wait_var, 0, 999)):
            ttk.Label(self.frame, text=label).pack(side="left", padx=(6, 0))
            ttk.Spinbox(self.frame, textvariable=var, from_=lo, to=hi,
                        width=5).pack(side="left")
        ttk.Button(self.frame, text="Remove", command=lambda: remove_cb(self)).pack(
            side="left", padx=8)

    def pack(self, **kw):
        self.frame.pack(**kw)

    def destroy(self):
        self.frame.destroy()

    def values(self):
        return {
            "node": int(self.node_var.get()),
            "enter": int(self.enter_var.get() or 0),
            "leave": int(self.leave_var.get() or 0),
            "drive": int(self.drive_var.get() or 0),
            "wait": int(self.wait_var.get() or 0),
        }


class MapPicker(tk.Toplevel):
    """Interactive map picker over the game's own overview map image (extracted from
    material/ui/mission/map.dds -- see extract_map_image.py). Real (X,Z) positions for
    every node_index we have coordinates for (see mine_coordinates.py) are plotted on
    top of it using a min/max-bounds linear calibration verified by visual fit (183
    known stops land on the drawn roads -- see extract_map_image.py's docstring for how
    that was checked). Click near a marker to pick that exact stop, or click empty space
    for a random known stop -- we never invent a node_index that hasn't been proven to
    exist, since only ones actually used somewhere in vanilla content are safe (see
    BUS_DRIVER_PHASE3_NOTES.md on why arbitrary map positions can't be validated without
    full .mbd decoding)."""

    CANVAS_SIZE = 820
    SNAP_RADIUS_PX = 14

    DEFAULT_STOP_META = {"enter": 5, "leave": 5, "drive": 30, "wait": 7}

    def __init__(self, parent, coords: dict, on_confirm, calibration: dict | None = None,
                 initial_stops: list[dict] | None = None):
        super().__init__(parent)
        self.title("Pick bus stops on map")
        self.coords = coords
        self.on_confirm = on_confirm
        self.calibration = calibration or DEFAULT_MAP_CALIBRATION
        # stop_meta carries full per-stop data (node + timing); self.selected mirrors
        # just the node indices, kept in sync, since most geometry code only needs that.
        self.stop_meta: list[dict] = [dict(s) for s in initial_stops] if initial_stops else []
        self.selected: list[int] = [s["node"] for s in self.stop_meta]
        self.node_px: dict[int, tuple[float, float]] = {}
        self._bg_photo = None  # keep a reference so Tk doesn't garbage-collect it

        if not coords:
            ttk.Label(self, text="No coordinate data loaded -- run mine_coordinates.py "
                                  "first.", padding=20).pack()
            return

        xs = [c["x"] for c in coords.values()]
        zs = [c["z"] for c in coords.values()]
        self.min_x, self.max_x = min(xs), max(xs)
        self.min_z, self.max_z = min(zs), max(zs)

        has_map_image = HAVE_PIL and MAP_IMAGE_PATH.exists()
        note = (f"{len(coords)} known real bus-stop positions" +
                (" overlaid on the game's own overview map (extracted from the game's "
                 "files -- see extract_map_image.py for how, and a fit-quality caveat)."
                 if has_map_image else
                 " plotted to scale (no map artwork found/Pillow unavailable; see "
                 "extract_map_image.py).") +
                " Click a dot to use that exact stop; click empty space for a random "
                "known stop.")
        ttk.Label(self, text=note, wraplength=780, justify="left").pack(
            fill="x", padx=8, pady=(8, 0), anchor="w")

        self.canvas = tk.Canvas(self, width=self.CANVAS_SIZE, height=self.CANVAS_SIZE,
                                 bg="#1b1f24", highlightthickness=1,
                                 highlightbackground="#444")
        self.canvas.pack(padx=8, pady=8)
        self.canvas.bind("<Button-1>", self._on_click)

        self.status_var = tk.StringVar(value="No stops picked yet.")
        ttk.Label(self, textvariable=self.status_var).pack(anchor="w", padx=8)

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=8, pady=8)
        ttk.Button(btns, text="Undo last", command=self._undo).pack(side="left")
        ttk.Button(btns, text="Clear", command=self._clear).pack(side="left", padx=6)
        ttk.Button(btns, text="Random stop", command=self._add_random).pack(side="left")
        ttk.Button(btns, text="Use these stops", command=self._confirm).pack(side="right")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=6)

        if has_map_image:
            self._draw_map_background()
        self._draw_base()
        if self.selected:
            self._redraw_route()  # show the pre-populated route (from Load/existing stops) immediately

    def _draw_map_background(self):
        try:
            im = Image.open(MAP_IMAGE_PATH).convert("RGB")
            im = im.resize((self.CANVAS_SIZE, self.CANVAS_SIZE), Image.LANCZOS)
            self._bg_photo = ImageTk.PhotoImage(im)
            self.canvas.create_image(0, 0, anchor="nw", image=self._bg_photo)
        except Exception as e:
            self.status_var.set(f"(couldn't load map image: {e})")

    def _to_px(self, x: float, z: float) -> tuple[float, float]:
        # Calibration: the map image is assumed to span the bounding box of our known
        # stops, expanded by a small margin per axis-end (see mine_coordinates.py --
        # found by searching for the margin that puts the most known stops on a
        # road-colored pixel; a 0 margin already looked good, this refines it further).
        span_x = max(self.max_x - self.min_x, 1.0)
        span_z = max(self.max_z - self.min_z, 1.0)
        x_margin = span_x * self.calibration.get("x_margin_frac", 0.0)
        z_lo_margin = span_z * self.calibration.get("z_margin_low_frac", 0.0)
        z_hi_margin = span_z * self.calibration.get("z_margin_high_frac", 0.0)
        lo_x, hi_x = self.min_x - x_margin, self.max_x + x_margin
        lo_z, hi_z = self.min_z - z_lo_margin, self.max_z + z_hi_margin
        px = (x - lo_x) / (hi_x - lo_x) * self.CANVAS_SIZE
        py = (z - lo_z) / (hi_z - lo_z) * self.CANVAS_SIZE
        return px, py

    def _draw_base(self):
        outline = "#1b1f24" if self._bg_photo else ""
        for node, c in self.coords.items():
            px, py = self._to_px(c["x"], c["z"])
            self.node_px[node] = (px, py)
            self.canvas.create_oval(px - 3, py - 3, px + 3, py + 3,
                                     fill="#ff9d2e", outline=outline, width=1)

    def _redraw_route(self):
        self.canvas.delete("route")
        pts = [self.node_px[n] for n in self.selected if n in self.node_px]
        for i in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            self.canvas.create_line(x1, y1, x2, y2, fill="#ffd15c", width=2, tags="route")
        for i, n in enumerate(self.selected):
            if n not in self.node_px:
                continue
            px, py = self.node_px[n]
            self.canvas.create_oval(px - 7, py - 7, px + 7, py + 7,
                                     outline="#ff5c5c", width=2, tags="route")
            self.canvas.create_text(px + 10, py - 10, text=str(i + 1), fill="#ff5c5c",
                                     anchor="w", tags="route", font=("TkDefaultFont", 9, "bold"))
        self.status_var.set(
            f"{len(self.selected)} stop(s) picked: {self.selected}" if self.selected
            else "No stops picked yet.")

    def _nearest_node(self, px: float, py: float) -> tuple[int | None, float]:
        best_node, best_d2 = None, None
        for node, (nx, ny) in self.node_px.items():
            d2 = (nx - px) ** 2 + (ny - py) ** 2
            if best_d2 is None or d2 < best_d2:
                best_node, best_d2 = node, d2
        return best_node, (best_d2 ** 0.5 if best_d2 is not None else float("inf"))

    def _append(self, node: int):
        self.selected.append(node)
        self.stop_meta.append({"node": node, **self.DEFAULT_STOP_META})

    def _on_click(self, event):
        node, dist = self._nearest_node(event.x, event.y)
        if node is not None and dist <= self.SNAP_RADIUS_PX:
            self._append(node)
        else:
            node = random.choice(list(self.coords.keys()))
            self._append(node)
            self.status_var.set(f"No stop within click radius -- added random stop {node}.")
        self._redraw_route()

    def _add_random(self):
        self._append(random.choice(list(self.coords.keys())))
        self._redraw_route()

    def _undo(self):
        if self.selected:
            self.selected.pop()
            self.stop_meta.pop()
            self._redraw_route()

    def _clear(self):
        self.selected.clear()
        self.stop_meta.clear()
        self._redraw_route()

    def _confirm(self):
        if not self.selected:
            messagebox.showinfo("Map Picker", "Pick at least one stop first.")
            return
        self.on_confirm(self.stop_meta)
        self.destroy()


class App:
    def __init__(self, root):
        self.root = root
        root.title("Bus Driver Mission Editor")
        self.schema = load_schema()
        self.coords = load_coords()
        self.map_calibration = load_map_calibration()
        self.asset_index = AssetIndex()
        set_app_icon(root, self.asset_index)
        self.node_choices = [str(n) for n in self.schema["known_node_indices"]]
        self.stops: list[StopRow] = []

        self._build_form()
        self._log(f"Loaded schema: {len(self.schema['missions'])} existing missions, "
                   f"{len(self.node_choices)} known-good node indices, "
                   f"{len(self.schema['free_grid_slots'])} free career slots, "
                   f"{len(self.coords)} node indices with real camera coordinates "
                   f"(run mine_coordinates.py if that's 0).")

    # -- UI ----------------------------------------------------------------
    def _build_form(self):
        pad = {"padx": 6, "pady": 4}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)

        icons = self.schema.get("icon_categories", {})

        self.id_var = tk.StringVar()
        self.title_var = tk.StringVar(value="My New Route")
        self.brief_var = tk.StringVar(value="A custom route created with the mission editor.")
        self.slot_var = tk.StringVar(value=self.schema["free_grid_slots"][0]
                                      if self.schema["free_grid_slots"] else "0,0")
        self.controller_var = tk.StringVar(value=self.schema["controller_types"][0])
        self.vehicle_var = tk.StringVar(value=self.schema["vehicle_ids"][0])
        self.map_var = tk.StringVar(value=self.schema.get("map_name", "bus1"))
        self.time_limit_var = tk.StringVar(value="450")
        self.bonus_var = tk.StringVar(value="120")
        self.bus_number_var = tk.StringVar(value="1")

        def pick(values, fallback):
            return values[0] if values else fallback

        self.icon_time_var = tk.StringVar(value=pick(icons.get("time_of_day"), "min_08"))
        self.icon_ampm_var = tk.StringVar(value=pick(icons.get("am_pm"), "time_am"))
        self.icon_weather_var = tk.StringVar(value=pick(icons.get("weather"), "w_clear"))
        self.icon_location_var = tk.StringVar(value=pick(icons.get("location"), "e_town"))

        def row(label, widget, preview: tuple[tk.StringVar, callable] | None = None):
            """Builds one form row. If `preview` is given as (variable, lookup_fn),
            attaches a live thumbnail that re-resolves via lookup_fn(variable.get())
            whenever the variable changes -- covers both the user picking a different
            value AND a value being set programmatically (e.g. by Load existing),
            since trace_add fires on any .set(), not just GUI interaction. One code
            path for every "dropdown with a picture" row, instead of each one wiring
            its own preview update logic. Returns the thumbnail widget (or None), so
            callers that want to inspect/reuse it (tests included) can."""
            r = ttk.Frame(top)
            r.pack(fill="x", pady=1)
            ttk.Label(r, text=label, width=16).pack(side="left")
            widget(r).pack(side="left", fill="x", expand=True)
            if preview is None:
                return None
            var, lookup_fn = preview
            thumb = AssetPreviewLabel(r, size=(36, 36))
            thumb.pack(side="left", padx=(6, 0))

            def update_thumb(*_args, v=var, fn=lookup_fn, t=thumb):
                t.set_asset(fn(v.get()))

            var.trace_add("write", update_thumb)
            update_thumb()
            return thumb

        def dropdown(var, values):
            return lambda r: ttk.Combobox(r, textvariable=var, values=values,
                                           state="readonly")

        load_row = ttk.Frame(top)
        load_row.pack(fill="x", pady=(0, 6))
        ttk.Label(load_row, text="Load existing", width=16).pack(side="left")
        self.load_var = tk.StringVar()
        self.load_combo = ttk.Combobox(load_row, textvariable=self.load_var,
                                        values=sorted(existing_ids(self.schema)),
                                        state="readonly")
        self.load_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(load_row, text="Load", command=self.load_selected).pack(side="left", padx=4)
        ttk.Button(load_row, text="New (clear form)", command=self.new_mission).pack(side="left")
        # Vanilla missions all have a real in-game preview thumbnail
        # (material/ui/mission/<id>.dds); a mission you've authored yourself won't have
        # one until/unless the game itself renders one, so this just stays blank for
        # those -- set_asset(None) already handles that gracefully.
        self.mission_thumb = AssetPreviewLabel(load_row, size=(64, 64))
        self.mission_thumb.pack(side="left", padx=(6, 0))

        row("Mission ID", lambda r: ttk.Entry(r, textvariable=self.id_var))
        row("Title", lambda r: ttk.Entry(r, textvariable=self.title_var))
        row("Briefing", lambda r: ttk.Entry(r, textvariable=self.brief_var))
        row("Map", dropdown(self.map_var, [self.schema.get("map_name", "bus1")]))
        row("Career slot (tier,rank)",
            dropdown(self.slot_var, self.schema["free_grid_slots"] or ["0,0"]))
        row("Controller type", dropdown(self.controller_var, self.schema["controller_types"]))
        self.vehicle_thumb = row(
            "Vehicle", dropdown(self.vehicle_var, self.schema["vehicle_ids"]),
            preview=(self.vehicle_var, self.asset_index.vehicle_icon))
        row("Time-of-day icon", dropdown(self.icon_time_var, icons.get("time_of_day", [])),
            preview=(self.icon_time_var, self.asset_index.icon))
        row("AM/PM icon", dropdown(self.icon_ampm_var, icons.get("am_pm", [])),
            preview=(self.icon_ampm_var, self.asset_index.icon))
        row("Weather icon", dropdown(self.icon_weather_var, icons.get("weather", [])),
            preview=(self.icon_weather_var, self.asset_index.icon))
        row("Location icon", dropdown(self.icon_location_var, icons.get("location", [])),
            preview=(self.icon_location_var, self.asset_index.icon))
        row("Time limit (s)",
            lambda r: ttk.Spinbox(r, textvariable=self.time_limit_var, from_=30, to=3600))
        row("Bonus time (s)",
            lambda r: ttk.Spinbox(r, textvariable=self.bonus_var, from_=0, to=1200))
        row("Bus number", lambda r: ttk.Entry(r, textvariable=self.bus_number_var))

        ttk.Separator(self.root).pack(fill="x", pady=4)
        stops_hdr = ttk.Frame(self.root)
        stops_hdr.pack(fill="x", **pad)
        ttk.Label(stops_hdr, text="Bus stops (in order)").pack(side="left")
        ttk.Button(stops_hdr, text="Pick stops on map...",
                   command=self.open_map_picker).pack(side="right", padx=(0, 6))
        ttk.Button(stops_hdr, text="+ Add stop", command=self.add_stop).pack(side="right")

        self.stops_frame = ttk.Frame(self.root)
        self.stops_frame.pack(fill="x", **pad)
        for _ in range(3):
            self.add_stop()

        ttk.Separator(self.root).pack(fill="x", pady=4)
        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        ttk.Button(btns, text="Generate mission files", command=self.generate).pack(side="left")
        ttk.Button(btns, text="Deploy to game", command=self.deploy_full_base).pack(
            side="left", padx=6)
        ttk.Button(btns, text="Reload schema", command=self.reload_schema).pack(side="left")
        # NOTE: the old "Build + deploy patch.scs" button was removed from this bar on
        # purpose. Having two deploy paths caused a real, confusing bug: clicking the
        # patch.scs button after previously using the base.scs rebuild silently left a
        # NEWER edit sitting inert in patch.scs while base.scs (which the game actually
        # reads) kept showing the OLDER content -- looking exactly like "the old
        # mission won't go away" when really two edits were just in two different
        # places. patch.scs support still exists (pack_patch.py, runnable from the
        # command line) for anyone who wants to experiment with it, but it's no longer
        # one click away from the mission you're actively editing.

        self.log_box = scrolledtext.ScrolledText(self.root, height=12, width=90)
        self.log_box.pack(fill="both", expand=True, **pad)

    def open_map_picker(self):
        if not self.coords:
            messagebox.showinfo(
                "Map Picker",
                "No coordinate data loaded. Run tools/mine_coordinates.py once "
                "(mines real stop positions out of the vanilla route files), then "
                "click 'Reload schema'.")
            return

        def apply(stop_dicts: list[dict]):
            self.clear_stops()
            for s in stop_dicts:
                self.add_stop(s)
            nodes = [s["node"] for s in stop_dicts]
            self._log(f"Map picker: set {len(nodes)} stop(s) -> {nodes}")

        # Pre-populate with whatever's currently in the form (e.g. after Load existing)
        # so editing an existing route on the map starts from its real stops instead of
        # an empty map -- picking up each stop's current node AND its current
        # board/alight/drive/wait values, not just resetting them to defaults.
        current_stops = [s.values() for s in self.stops if s.node_var.get()]
        MapPicker(self.root, self.coords, apply, self.map_calibration, current_stops)

    def add_stop(self, initial: dict | None = None):
        row = StopRow(self.stops_frame, self.node_choices, self.remove_stop, initial)
        row.pack(fill="x", pady=1)
        self.stops.append(row)

    def remove_stop(self, row: StopRow):
        if len(self.stops) <= 1:
            messagebox.showinfo("Mission Editor", "A mission needs at least one stop.")
            return
        row.destroy()
        self.stops.remove(row)

    def clear_stops(self):
        for row in self.stops:
            row.destroy()
        self.stops.clear()

    def reload_schema(self):
        self.schema = load_schema()
        self.node_choices = [str(n) for n in self.schema["known_node_indices"]]
        self.refresh_load_choices()
        self._log("Schema reloaded.")

    def refresh_load_choices(self):
        self.load_combo["values"] = sorted(existing_ids(self.schema))

    def new_mission(self):
        self.id_var.set("")
        self.title_var.set("My New Route")
        self.brief_var.set("A custom route created with the mission editor.")
        self.clear_stops()
        for _ in range(3):
            self.add_stop()
        self.mission_thumb.set_asset(None)
        self._log("Cleared form for a new mission.")

    def load_selected(self):
        mission_id = self.load_var.get().strip()
        if not mission_id:
            messagebox.showinfo("Mission Editor", "Pick a mission from the dropdown first.")
            return
        try:
            self.load_mission(mission_id)
            self._log(f"Loaded '{mission_id}' -- edit fields as needed, then "
                      f"'Generate mission files' to save (will ask before overriding).")
        except Exception as e:
            messagebox.showerror("Load failed", str(e))
            self._log(f"ERROR loading '{mission_id}': {e}")

    def load_mission(self, mission_id: str):
        route_path = find_relpath(f"def/route/{mission_id}.sii")
        if not route_path:
            raise FileNotFoundError(f"No def/route/{mission_id}.sii found (staged or vanilla).")
        doc = siifmt.parse(route_path.read_text(encoding="utf-8", errors="replace"))
        unit = doc.units[0]

        self.mission_thumb.set_asset(self.asset_index.mission_thumbnail(mission_id))
        self.id_var.set(mission_id)
        title, brief = find_local_strings(mission_id)
        self.title_var.set(title)
        self.brief_var.set(brief)
        self.slot_var.set(f"{unit.get('tier', '0')},{unit.get('rank', '0')}")
        self.controller_var.set(unit.get("controller_type", self.controller_var.get()))
        self.vehicle_var.set(unit.get("vehicle_data", self.vehicle_var.get()))
        self.map_var.set(unit.get("map_name", self.map_var.get()))
        self.time_limit_var.set(unit.get("time_limit", "450"))
        self.bonus_var.set(unit.get("bonus_time_limit", "120"))
        self.bus_number_var.set(unit.get("bus_number", '"1"').strip('"'))

        for icon in unit.get_array("icons"):
            v = icon.strip('"')
            if v.startswith("min_"):
                self.icon_time_var.set(v)
            elif v.startswith("time_"):
                self.icon_ampm_var.set(v)
            elif v.startswith("w_"):
                self.icon_weather_var.set(v)
            elif v.startswith("e_"):
                self.icon_location_var.set(v)

        entering = [int(x) for x in unit.get_array("entering_passengers")]
        leaving = [int(x) for x in unit.get_array("max_leaving_passengers")]
        driving = [int(x) for x in unit.get_array("driving_times")]
        waiting = [int(x) for x in unit.get_array("bus_stop_times")]

        nodes: list[int] = []
        mission_path = find_relpath(f"def/mission/{mission_id}.sii")
        if mission_path:
            mdoc = siifmt.parse(mission_path.read_text(encoding="utf-8", errors="replace"))
            table = next((u for u in mdoc.units if u.type == "bus_line_data_table"), None)
            if table:
                refs = table.get_array("data_table")
                by_name = {u.name: u for u in mdoc.units if u.type == "bus_line_data"}
                nodes = [int(by_name[r].get("node_index")) for r in refs if r in by_name]
        else:
            self._log(f"(no def/mission/{mission_id}.sii -- this controller type may not "
                      f"use bus stops; loaded with 0 stops)")

        self.clear_stops()
        n = max(len(nodes), 1)
        for i in range(n):
            self.add_stop({
                "node": nodes[i] if i < len(nodes) else (int(self.node_choices[0])
                                                          if self.node_choices else 0),
                "enter": entering[i] if i < len(entering) else 5,
                "leave": leaving[i] if i < len(leaving) else 5,
                "drive": driving[i] if i < len(driving) else 30,
                "wait": waiting[i] if i < len(waiting) else 7,
            })

    def _log(self, msg: str):
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    # -- generation ----------------------------------------------------------
    def generate(self):
        try:
            mission_id = self.id_var.get().strip()
            if not mission_id or not mission_id.replace("_", "").isalnum():
                raise ValueError("Mission ID must be non-empty, alphanumeric/underscore only.")
            if not mission_id[0].isalpha():
                # SCS unit names (mission.<id>) are identifier-like tokens; every vanilla
                # id (city1, generic1, part1, ...) starts with a letter. A digit-first id
                # like "1" or "235" is silently rejected by the game's parser -- the
                # mission then just never shows up anywhere, with no error.
                raise ValueError(
                    "Mission ID must START WITH A LETTER (e.g. 'custom1', not '1' or "
                    "'235') -- the game silently ignores digit-first mission names."
                )
            if mission_id in existing_ids(self.schema):
                if not messagebox.askyesno(
                        "Mission already exists",
                        f"'{mission_id}' already exists (vanilla or already staged). "
                        f"Save and OVERRIDE it via patch.scs?\n\n"
                        f"(Its original files are untouched inside base.scs -- this "
                        f"only replaces what patch.scs contributes. Delete the staged "
                        f"files or patch.scs to fully revert.)"):
                    return

            tier_s, rank_s = self.slot_var.get().split(",")
            tier, rank = int(tier_s), int(rank_s)
            key = f"{tier},{rank}"
            if key in self.schema["occupied_grid"]:
                if not messagebox.askyesno(
                        "Slot occupied",
                        f"(tier={tier}, rank={rank}) is already used by "
                        f"'{self.schema['occupied_grid'][key]}'. Use it anyway "
                        f"(that mission will be pushed out of its menu slot)?"):
                    return

            stops = [s.values() for s in self.stops]
            n = len(stops)
            if n == 0:
                raise ValueError("Add at least one stop.")

            route_lines = self._build_route_sii(mission_id, tier, rank, stops)
            mission_lines = self._build_mission_sii(mission_id, stops)
            self._write_staged(mission_id, route_lines, mission_lines)
            self._log(f"Generated staging/def/route/{mission_id}.sii "
                      f"and staging/def/mission/{mission_id}.sii ({n} stops).")
            self._log("Click 'Deploy to game' when ready to test in-game.")
            self.refresh_load_choices()
        except Exception as e:
            messagebox.showerror("Generate failed", str(e))
            self._log(f"ERROR: {e}")

    def _camera_string(self, node: int) -> str:
        """Real camera transform (hex-float32, same format the game itself uses) if
        mine_coordinates.py found one for this node; the game's own documented
        "no custom camera" placeholder otherwise."""
        c = self.coords.get(node)
        if not c:
            return PLACEHOLDER_CAMERA
        def h(v):
            return "&" + struct.pack(">f", v).hex()
        pos = f"({h(c['x'])}, {h(c['y'])}, {h(c['z'])})"
        rot = f"({h(c['qw'])}; {h(c['qx'])}, {h(c['qy'])}, {h(c['qz'])})"
        return f"{pos} {rot}"

    def _build_route_sii(self, mission_id, tier, rank, stops) -> str:
        n = len(stops)
        lines = [
            "SiiNunit", "{",
            f"mission : mission.{mission_id} {{",
            f" controller_type: {self.controller_var.get()}",
            f' short_desc: "@@rt_{mission_id}_tit@@"',
            f' long_desc: "@@rt_{mission_id}_brf@@"',
            f" map_name: {self.map_var.get()}",
            f" time_limit: {int(self.time_limit_var.get())}",
            f" bonus_time_limit: {int(self.bonus_var.get())}",
            " sun_idx: 1",
            " sun_idx[0]: 26",
            " sky_idx: 1",
            " sky_idx[0]: 6",
            f" tier: {tier}",
            f" rank: {rank}",
            " overlay_offset_x: 95",
            " overlay_offset_y: 188",
            f" vehicle_data: {self.vehicle_var.get()}",
            f' bus_number:"{self.bus_number_var.get()}"',
            f' time_table_name: "/def/mission/{mission_id}.sii"',
            f" bus_stop_cameras: {n}",
        ]
        for i, s in enumerate(stops):
            lines.append(f" bus_stop_cameras[{i}]: {self._camera_string(s['node'])}")
        lines.append(f" entering_passengers: {n}")
        for i, s in enumerate(stops):
            lines.append(f" entering_passengers[{i}]: {s['enter']}")
        lines.append(f" max_leaving_passengers: {n}")
        for i, s in enumerate(stops):
            lines.append(f" max_leaving_passengers[{i}]: {s['leave']}")
        lines.append(f" driving_times: {n}")
        for i, s in enumerate(stops):
            lines.append(f" driving_times[{i}]: {s['drive']}")
        lines.append(f" bus_stop_times: {n}")
        for i, s in enumerate(stops):
            lines.append(f" bus_stop_times[{i}]: {s['wait']}")
        chosen_icons = [self.icon_time_var.get(), self.icon_weather_var.get(),
                        self.icon_location_var.get(), self.icon_ampm_var.get()]
        lines.append(f" icons: {len(chosen_icons)}")
        for icon in chosen_icons:
            lines.append(f' icons[]: "{icon}"')
        lines.append(f" passengers: {n}")
        for i in range(n):
            lines.append(f' passengers[{i}]: "{DEFAULT_PASSENGER_MODEL}"')
        lines += ["", "}", "", "}"]
        return "\n".join(lines) + "\n"

    def _build_mission_sii(self, mission_id, stops) -> str:
        table_name = f"_editor.{mission_id}.table"
        lines = ["SiiNunit", "{",
                 f"bus_line_data_table : {table_name} {{",
                 f" data_table: {len(stops)}"]
        names = [f"_editor.{mission_id}.stop{i}" for i in range(len(stops))]
        for i, name in enumerate(names):
            lines.append(f" data_table[{i}]: {name}")
        lines.append("}")
        lines.append("")
        for name, s in zip(names, stops):
            lines += [f"bus_line_data : {name} {{", f" node_index: {s['node']}", "}", ""]
        lines.append("}")
        return "\n".join(lines) + "\n"

    def _write_staged(self, mission_id, route_text, mission_text):
        route_path = STAGING / "def" / "route" / f"{mission_id}.sii"
        mission_path = STAGING / "def" / "mission" / f"{mission_id}.sii"
        route_path.parent.mkdir(parents=True, exist_ok=True)
        mission_path.parent.mkdir(parents=True, exist_ok=True)
        route_path.write_text(route_text, encoding="utf-8")
        mission_path.write_text(mission_text, encoding="utf-8")

        # local.def must be shipped whole (patch overrides the whole file), so seed it
        # from the vanilla file the first time we touch it, then append our strings.
        local_path = STAGING / "script" / "en_us" / "local.def"
        local_path.parent.mkdir(parents=True, exist_ok=True)
        if not local_path.exists():
            vanilla = EXTRACTED / "script" / "en_us" / "local.def"
            local_path.write_text(vanilla.read_text(encoding="utf-8", errors="replace"),
                                   encoding="utf-8")
        text = local_path.read_text(encoding="utf-8", errors="replace")
        title = self.title_var.get().replace('"', "'")
        brief = self.brief_var.get().replace('"', "'")
        tit_pattern = re.compile(rf'rt_{re.escape(mission_id)}_tit:\s*"[^"]*"')
        brf_pattern = re.compile(rf'rt_{re.escape(mission_id)}_brf:\s*"[^"]*"')

        if tit_pattern.search(text):
            # Editing an already-staged mission -- update the existing lines in place
            # rather than appending a duplicate (SCS just uses the last one anyway, but
            # duplicates make the file confusing to hand-inspect later).
            # IMPORTANT: use a replacement FUNCTION, not an f-string, as the 2nd arg to
            # .sub(). re.sub interprets backslashes in a string replacement specially
            # (\g<name>, \1, \0, ...) -- real vanilla text is full of literal "\r...\0"
            # in-game text-styling codes (e.g. "\rWestside\0"), which either get
            # silently mangled into actual control bytes or, depending on what follows
            # the backslash, crash with `re.error: missing < at position N`. A lambda
            # replacement is used completely literally, with no escape processing.
            text = tit_pattern.sub(lambda m, t=title: f'rt_{mission_id}_tit:\t"{t}"', text)
            text = brf_pattern.sub(lambda m, b=brief: f'rt_{mission_id}_brf:\t"{b}"', text)
        else:
            new_entry = (f'\nrt_{mission_id}_tit:\t"{title}"\n'
                         f'rt_{mission_id}_brf:\t"{brief}"\n')
            # The whole file is wrapped in "def translate:translate_bus_stop { ... }" --
            # our new keys MUST go before that closing brace, not appended after the
            # file ends (that produced invalid syntax and silently broke the strings).
            close_idx = text.rstrip().rfind("\n}")
            if close_idx == -1:
                raise ValueError(f"Couldn't find closing '}}' in {local_path} to insert into.")
            text = text[:close_idx] + new_entry + text[close_idx:]
        local_path.write_text(text, encoding="utf-8")

    def pack(self):
        """Deploys via the unconfirmed patch.scs mechanism. Not wired to a button
        anymore (see the module docstring for why) -- kept for anyone deliberately
        experimenting with it from a Python console."""
        try:
            result = pack_patch.build_patch(dry_run=False)
            if result:
                self._log(f"Deployed patch.scs -> {result}")
                self._log("Launch the game normally to test. Delete patch.scs next to "
                          "base.scs at any time to fully revert. NOTE: this mechanism "
                          "is unconfirmed to actually apply at runtime -- if it doesn't "
                          "seem to work, use 'Rebuild + deploy base.scs' instead.")
            else:
                self._log("Nothing packed (staging dir empty?).")
        except Exception as e:
            messagebox.showerror("Pack failed", str(e))
            self._log(f"ERROR: {e}")

    def deploy_full_base(self):
        if not any(STAGING.rglob("*.sii")):
            messagebox.showinfo("Mission Editor", "Nothing staged yet -- generate a mission first.")
            return
        stray_patch = build_full_base.GAME_ROOT / "patch.scs"
        if stray_patch.exists():
            # A leftover patch.scs is a standing footgun: whatever it contains sits
            # alongside base.scs and creates exactly the "which one does the game
            # actually use" ambiguity that caused a real, confusing bug here before --
            # an older edit in base.scs outliving a newer one that only made it into
            # patch.scs. Always resolve this before deploying, one way or the other.
            if messagebox.askyesno(
                    "Stray patch.scs found",
                    "A patch.scs file exists next to base.scs. Its effectiveness at "
                    "runtime is unconfirmed, and keeping it around risks it holding "
                    "different (possibly older) content than what you're about to "
                    "deploy to base.scs -- confusing to debug later.\n\n"
                    "Delete it now? (Recommended -- base.scs alone is the proven path.)"):
                stray_patch.unlink()
                self._log("Removed stray patch.scs.")
            else:
                self._log("Keeping patch.scs -- be aware it may contain different "
                          "content than what you're about to deploy to base.scs.")
        if not messagebox.askyesno(
                "Rebuild base.scs",
                "This rewrites base.scs (the live game archive) to include everything "
                "in staging/. A timestamped backup is taken automatically first "
                "(modding/backups/), and the very first pristine copy is also kept "
                "(base.scs.bak). Continue?"):
            return
        try:
            self._log("Rebuilding base.scs (merging staging/ in)...")
            self.root.update()
            import datetime as _dt
            stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            build_full_base.DIST.mkdir(exist_ok=True)
            out = build_full_base.DIST / f"base_modded_{stamp}.scs"
            overridden, added = build_full_base.build(out)
            build_full_base.verify(out)
            build_full_base.BACKUPS.mkdir(exist_ok=True)
            backup = build_full_base.BACKUPS / f"base_before_{stamp}.scs.bak"
            import shutil
            shutil.copyfile(build_full_base.BASE_SCS, backup)
            shutil.copyfile(out, build_full_base.BASE_SCS)
            self._log(f"Rebuilt base.scs: {overridden} file(s) overridden, {added} added.")
            self._log(f"Backup saved to {backup}")
            self._log("Deployed. Launch the game normally to test.")
        except Exception as e:
            messagebox.showerror("Rebuild failed", str(e))
            self._log(f"ERROR: {e}")


def main():
    root = tk.Tk()
    try:
        App(root)
    except FileNotFoundError as e:
        messagebox.showerror("Mission Editor", str(e))
        return
    root.mainloop()


if __name__ == "__main__":
    main()
