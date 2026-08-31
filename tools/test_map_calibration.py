"""Regression check for the map-picker calibration: renders every known stop coordinate
onto the extracted overview map using the current _map_calibration margins and confirms
the overwhelming majority land on a road-colored pixel. Guards against a future
mine_coordinates.py change silently regressing the fit found in this session (0-margin:
161/183 on-road; current asymmetric-Z-margin: 182/183)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PIL import Image

RESEARCH = Path(__file__).parent.parent / "research"
MAP_IMAGE = Path(__file__).parent / "assets" / "map_bus1.png"

MIN_HIT_RATE = 0.95  # current fit achieves ~0.995; leave headroom for minor data changes


def is_roadish(rgb) -> bool:
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    if r < 70 and g < 70 and b < 70:
        return True
    if r > 180 and g > 140 and b < 100:  # yellow highway highlight
        return True
    return False


def main():
    data = json.loads((RESEARCH / "stop_coordinates.json").read_text())
    bounds = data["_bounds"]
    calibration = data.get("_map_calibration", {"x_margin_frac": 0, "z_margin_low_frac": 0,
                                                  "z_margin_high_frac": 0})
    coords = {int(k): v for k, v in data.items() if not k.startswith("_")}

    im = Image.open(MAP_IMAGE).convert("RGB")
    W, H = im.size
    px_get = im.load()

    span_x = bounds["max_x"] - bounds["min_x"]
    span_z = bounds["max_z"] - bounds["min_z"]
    x_margin = span_x * calibration.get("x_margin_frac", 0.0)
    lo_x = bounds["min_x"] - x_margin
    hi_x = bounds["max_x"] + x_margin
    lo_z = bounds["min_z"] - span_z * calibration.get("z_margin_low_frac", 0.0)
    hi_z = bounds["max_z"] + span_z * calibration.get("z_margin_high_frac", 0.0)

    radius = 10
    bad = []
    for node, c in coords.items():
        px = int(round((c["x"] - lo_x) / (hi_x - lo_x) * W))
        py = int(round((c["z"] - lo_z) / (hi_z - lo_z) * H))
        found = False
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                xx, yy = px + dx, py + dy
                if 0 <= xx < W and 0 <= yy < H and is_roadish(px_get[xx, yy]):
                    found = True
                    break
            if found:
                break
        if not found:
            bad.append(node)

    hit_rate = 1 - len(bad) / len(coords)
    print(f"{len(coords) - len(bad)}/{len(coords)} known stops land on a road-colored "
          f"pixel ({hit_rate:.1%}). Off-road: {bad}")
    assert hit_rate >= MIN_HIT_RATE, (
        f"road-hit rate {hit_rate:.1%} dropped below {MIN_HIT_RATE:.0%} -- calibration "
        f"may have regressed")
    print("\nPASSED")


if __name__ == "__main__":
    main()
