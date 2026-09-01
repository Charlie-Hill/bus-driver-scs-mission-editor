"""Regression test for asset_catalog.py's naming-convention lookups against real mined
data -- confirms every vehicle id and icon code the mission editor actually offers
resolves to a real image in the catalog, so a form dropdown is never silently missing
its preview."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from asset_catalog import AssetIndex, load_catalog

RESEARCH = Path(__file__).parent.parent / "research"
SCHEMA_PATH = RESEARCH / "mission_schema.json"

idx = AssetIndex(load_catalog())
assert idx.images, "no images in catalog -- run extract_assets.py first"

schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

missing_vehicles = [v for v in schema["vehicle_ids"] if idx.vehicle_icon(v) is None]
assert not missing_vehicles, f"no icon found for vehicles: {missing_vehicles}"
print(f"All {len(schema['vehicle_ids'])} vehicle ids resolve to a real busico_*.dds icon.")

all_icon_codes = [c for cat in schema["icon_categories"].values() for c in cat]
missing_icons = [c for c in all_icon_codes if idx.icon(c) is None]
assert not missing_icons, f"no image found for icon codes: {missing_icons}"
print(f"All {len(all_icon_codes)} icon codes resolve to a real material/ui/icon/*.dds image.")

vanilla_ids = [m["id"] for m in schema["missions"]]
missing_thumbs = [m for m in vanilla_ids if idx.mission_thumbnail(m) is None]
assert not missing_thumbs, f"no thumbnail found for vanilla missions: {missing_thumbs}"
print(f"All {len(vanilla_ids)} vanilla missions resolve to a real thumbnail.")

assert idx.find_by_source_path("this/does/not/exist.dds") is None
assert idx.vehicle_icon("vehicle.totally_made_up") is None
assert idx.icon("not_a_real_code") is None
print("Unknown ids/codes correctly resolve to None (no crash, no false positive).")

app_icon = idx.app_icon()
assert app_icon is not None, "expected the engine logo (system/console/p3dlogo.dds) to be cataloged"
assert idx.png_path(app_icon).exists()
print("App icon (engine logo) resolves and its PNG exists on disk.")

print("\nPASSED")
