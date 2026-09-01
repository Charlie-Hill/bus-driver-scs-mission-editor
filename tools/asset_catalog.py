"""
Shared asset-catalog access. Every tool that wants to look up or preview an extracted
image (mission_editor_gui.py, asset_browser_gui.py, mod_launcher.py) imports from here
instead of re-implementing "where's the library", "how do I load catalog.json", or "how
do I map a vehicle id / icon code / mission id to its image" -- so there's exactly one
place that knows those things, and one place to fix or extend them.

Naming conventions discovered by cross-referencing mission_schema.json's vehicle ids /
icon codes / mission ids against assets_library/catalog.json (see extract_assets.py for
how that catalog gets built) -- all three turned out to be fully deterministic:
  - vehicle "vehicle.generic1"       -> material/ui/bus/busico_generic1.dds
  - icon code "w_clear"              -> material/ui/icon/w_clear.dds
  - mission id "city1" (vanilla only) -> material/ui/mission/city1.dds
"""
import json
from pathlib import Path

MODDING = Path(__file__).parent.parent
LIBRARY = MODDING / "assets_library"
CATALOG_PATH = LIBRARY / "catalog.json"

APP_ICON_SOURCE_PATH = "system/console/p3dlogo.dds"  # the engine's own logo -- used as
                                                       # a consistent window icon across
                                                       # every GUI tool in this toolkit


def load_catalog() -> list[dict]:
    """Returns [] (not an error) if extract_assets.py hasn't been run yet -- every
    lookup built on this degrades gracefully to "no preview available" rather than the
    whole GUI failing to start."""
    if not CATALOG_PATH.exists():
        return []
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


class AssetIndex:
    """Fast lookups over the catalog, by exact source path or by one of this project's
    known naming conventions. Extend with a new `@staticmethod ..._source_path()` +
    lookup method pair when a new convention is found -- existing lookups are
    unaffected (open/closed: adding a convention never means editing another one)."""

    def __init__(self, catalog: list[dict] | None = None):
        self.catalog = catalog if catalog is not None else load_catalog()
        self.images = [a for a in self.catalog if a["type"] == "image"]
        self.models = [a for a in self.catalog if a["type"] == "model"]
        self._by_source_path = {a["source_path"]: a for a in self.catalog}

    def find_by_source_path(self, source_path: str) -> dict | None:
        return self._by_source_path.get(source_path)

    @staticmethod
    def vehicle_icon_source_path(vehicle_id: str) -> str:
        short = vehicle_id.split(".", 1)[-1]  # "vehicle.generic1" -> "generic1"
        return f"material/ui/bus/busico_{short}.dds"

    def vehicle_icon(self, vehicle_id: str) -> dict | None:
        return self.find_by_source_path(self.vehicle_icon_source_path(vehicle_id))

    @staticmethod
    def icon_source_path(icon_code: str) -> str:
        return f"material/ui/icon/{icon_code}.dds"

    def icon(self, icon_code: str) -> dict | None:
        return self.find_by_source_path(self.icon_source_path(icon_code))

    @staticmethod
    def mission_thumbnail_source_path(mission_id: str) -> str:
        return f"material/ui/mission/{mission_id}.dds"

    def mission_thumbnail(self, mission_id: str) -> dict | None:
        return self.find_by_source_path(self.mission_thumbnail_source_path(mission_id))

    def app_icon(self) -> dict | None:
        return self.find_by_source_path(APP_ICON_SOURCE_PATH)

    def png_path(self, asset: dict) -> Path:
        return LIBRARY / asset["library_path"]
