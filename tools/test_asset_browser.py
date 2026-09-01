"""Headless-ish smoke test for asset_browser_gui.py: loads the real catalog, exercises
search/filter/selection logic and confirms an image preview actually renders."""
import sys
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import asset_browser_gui as ab

assert ab.CATALOG_PATH.exists(), "catalog.json missing -- run extract_assets.py first"

root = tk.Tk()
root.withdraw()
app = ab.AssetBrowser(root)

assert len(app.catalog) > 0, "empty catalog"
assert app.n_images > 0 and app.n_models > 0, "expected both images and models in catalog"
print(f"Loaded catalog: {len(app.catalog)} assets ({app.n_images} images, {app.n_models} models)")

# search filters down
app.search_var.set("schoolbus")
matches_schoolbus = len(app._by_path)
assert matches_schoolbus > 0, "expected at least one schoolbus-related asset"
print(f"Search 'schoolbus' -> {matches_schoolbus} matches (capped at {ab.MAX_RESULTS})")

app.search_var.set("")
app.type_var.set("image")
app._refresh_results()
assert all(a["type"] == "image" for a in app._by_path.values())
print(f"Type filter 'image' -> {len(app._by_path)} matches, all confirmed type=image")

# select an image and confirm a preview actually loads -- filter by type first so the
# chosen asset is guaranteed to be within the MAX_RESULTS-capped visible tree.
app.search_var.set("")
app.type_var.set("image")
app._refresh_results()
image_asset = next(a for a in app.catalog if a["source_path"] in app._by_path)
app.tree.selection_set(image_asset["source_path"])
app._on_select()
assert app._preview_photo is not None, "image preview failed to render"
print(f"Image preview rendered OK for {image_asset['source_path']}")

# select a model and confirm metadata-only path works (no crash, no fake preview)
app.type_var.set("model")
app._refresh_results()
model_asset = next(a for a in app.catalog if a["source_path"] in app._by_path)
app.tree.selection_set(model_asset["source_path"])
app._on_select()
assert app._preview_photo is None, "models should not produce an image preview"
meta = app.meta_text.get("1.0", "end")
assert model_asset["name"] in meta and "No 3D preview available" in meta
print(f"Model metadata-only view OK for {model_asset['source_path']}")

root.destroy()
print("\nPASSED")
