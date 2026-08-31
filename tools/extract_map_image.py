"""
Extracts the game's own stylized overview map image for use as the mission editor's
map-picker background.

Found by surveying every .dds texture in the archive for large, map-shaped candidates:
material/ui/mission/map.dds (1024x1024, uncompressed RGB -- no DXT decoding needed,
Pillow opens it directly) turned out to be a genuine painted overview of the whole
playable area (coastline, city blocks, mountains, airport runway, and several drawn bus
routes with yellow highway segments).

Calibration (world (X,Z) -> image pixel): verified by fitting stop_coordinates.json's
183 known real stop positions against this image using a plain min/max linear scale
(image assumed to span the same bounding box as the known stops, no rotation or axis
flip) and rendering the result -- the overwhelming majority of points land directly on
the drawn roads (see research/assets/map_overlay_test1.png from that verification pass).
An attempted alternative calibration using each route's overlay_offset_x/y field against
average stop position was tried first and produced a much worse fit (RMSE ~160px vs.
visually near-perfect for the simple bounds fit), so overlay_offset_x/y is NOT pixel
position on this map -- it's presumably just manual UI layout for the mission-select
menu icons, unrelated to world position.

This is a best-effort visual calibration, not a confirmed ground-truth mapping (we have
no source data for the image's exact world-space bounds) -- but it's good enough to
navigate by, which is what the map picker needs.

Run once (or after re-extracting base.scs) to (re)generate tools/assets/map_bus1.png.
"""
from pathlib import Path
from PIL import Image

EXTRACTED = Path(__file__).parent.parent / "extracted"
ASSETS = Path(__file__).parent / "assets"
SOURCE = EXTRACTED / "material" / "ui" / "mission" / "map.dds"


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"{SOURCE} not found -- extract base.scs first.")
    ASSETS.mkdir(exist_ok=True)
    im = Image.open(SOURCE).convert("RGB")
    out = ASSETS / "map_bus1.png"
    im.save(out)
    print(f"Wrote {out} ({im.size[0]}x{im.size[1]})")


if __name__ == "__main__":
    main()
