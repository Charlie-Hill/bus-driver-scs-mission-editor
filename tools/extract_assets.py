"""
Extracts every image and catalogs every 3D model file out of the extracted base.scs
tree, into a browsable library for asset_browser_gui.py.

Images (.dds, 913 of them as of this writing): converted to .png, preserving the
original relative path, using Pillow -- the same library already used for the map
picker background. Most of this game's .dds files turn out to be uncompressed RGB (no
DXT decoding needed), but Pillow 9+ also decodes DXT1/3/5 for the ones that are, so this
covers the large majority; any that fail to open are logged, not silently dropped.

3D models (.pmd/.pmg/.pdd/.pma): no format decoder exists yet for these proprietary
formats (same era/family as the still-undecoded .mbd map format -- see
research/BUS_DRIVER_PHASE3_NOTES.md), so there's no way to convert them into a viewable
mesh yet. They're copied byte-for-byte into the library folder so they're at least
organized and browsable by name/size, cataloged alongside the images. Actually decoding
and rendering them is tracked as its own future feature (see FUTURE_FEATURES_PLAN.md
item 7 -- a natural side-quest once .mbd parsing is underway, since they likely share
structure).

Output:
  assets_library/images/<same relative path>.png
  assets_library/models/<same relative path>            (raw copy, original extension)
  assets_library/catalog.json                            -- index used by the browser

Run:
    python extract_assets.py
"""
import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

MODDING = Path(__file__).parent.parent
EXTRACTED = MODDING / "extracted"
LIBRARY = MODDING / "assets_library"
IMAGES_OUT = LIBRARY / "images"
MODELS_OUT = LIBRARY / "models"
CATALOG_PATH = LIBRARY / "catalog.json"

IMAGE_EXTS = {".dds"}
MODEL_EXTS = {".pmd", ".pmg", ".pdd", ".pma"}


def convert_image(src: Path, dst: Path) -> dict | None:
    try:
        im = Image.open(src)
        w, h = im.size
        mode = im.mode
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.convert("RGBA" if "A" in im.getbands() else "RGB").save(dst)
        return {"width": w, "height": h, "mode": mode}
    except Exception:
        return None


def main():
    if not EXTRACTED.exists():
        raise FileNotFoundError(f"{EXTRACTED} not found -- run extract_base.py first.")

    IMAGES_OUT.mkdir(parents=True, exist_ok=True)
    MODELS_OUT.mkdir(parents=True, exist_ok=True)

    catalog = []
    all_files = [p for p in EXTRACTED.rglob("*") if p.is_file()]
    total = len(all_files)
    start = time.time()
    n_images = n_models = n_failed = 0
    failed_paths = []

    for i, path in enumerate(all_files):
        ext = path.suffix.lower()
        rel = path.relative_to(EXTRACTED)

        if ext in IMAGE_EXTS:
            out_path = IMAGES_OUT / rel.with_suffix(".png")
            info = convert_image(path, out_path)
            if info:
                catalog.append({
                    "type": "image",
                    "name": path.name,
                    "source_path": rel.as_posix(),
                    "library_path": out_path.relative_to(LIBRARY).as_posix(),
                    "size_bytes": path.stat().st_size,
                    **info,
                })
                n_images += 1
            else:
                n_failed += 1
                failed_paths.append(rel.as_posix())
        elif ext in MODEL_EXTS:
            out_path = MODELS_OUT / rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out_path)
            catalog.append({
                "type": "model",
                "name": path.name,
                "source_path": rel.as_posix(),
                "library_path": out_path.relative_to(LIBRARY).as_posix(),
                "size_bytes": path.stat().st_size,
                "format": ext.lstrip("."),
            })
            n_models += 1

        if i % 200 == 0 or i == total - 1:
            print(f"  {i + 1}/{total} scanned...", end="\r", flush=True)

    catalog.sort(key=lambda e: e["source_path"])
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")

    elapsed = time.time() - start
    print()
    print(f"Done in {elapsed:.1f}s: {n_images} images converted, {n_models} models "
          f"copied, {n_failed} failed conversions.")
    if failed_paths:
        print(f"Failed to convert ({len(failed_paths)}):")
        for p in failed_paths[:20]:
            print(f"    {p}")
        if len(failed_paths) > 20:
            print(f"    ... and {len(failed_paths) - 20} more")
    print(f"Catalog written to {CATALOG_PATH}")
    print(f"Open the browser with: python asset_browser_gui.py")


if __name__ == "__main__":
    main()
