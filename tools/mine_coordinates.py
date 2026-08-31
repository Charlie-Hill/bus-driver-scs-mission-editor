"""
Mines REAL 3D world coordinates for bus stops straight out of the vanilla route files --
no .mbd decoding needed. Every def/route/<id>.sii has a bus_stop_cameras[i] field per
stop, and most (not all -- some are a "(0, 0, 0) (1; 0, 0, 0)" placeholder meaning "no
custom camera") encode a real camera transform as hex-float32 tokens:

    bus_stop_cameras[1]: (&c42d77bf, &41fab728, &c53327ab) (&3f68e884; &3ce4398b, &3ed3b8d4, &bcb5f2c1)
                          \\----------- position (X,Y,Z) ----------/ \\------ orientation quaternion (W; X,Y,Z) ------/

Confirmed by decoding: the '&'-prefixed tokens are big-endian IEEE-754 float32 (verified
against this exact sample -- position magnitudes in the tens-to-thousands range, and the
quaternion components satisfy w^2+x^2+y^2+z^2 ~= 1).

Cross-referencing each route's bus_stop_cameras[i] with its paired def/mission/<id>.sii
data_table[i] -> node_index gives us real (X, Y, Z) position + camera orientation for
every node_index that has ever had a non-placeholder camera in vanilla content. That's
enough to plot a real, data-grounded 2D map of known bus stops for the GUI, and to reuse
a real camera transform instead of the placeholder when a new mission reuses that node.

Output: research/stop_coordinates.json
  { "<node_index>": {"x":.., "y":.., "z":.., "qw":.., "qx":.., "qy":.., "qz":..,
                      "seen_in": ["city1", ...]} }
  plus "_bounds": {"min_x":.., "max_x":.., "min_z":.., "max_z":..} for canvas scaling.
"""
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import siifmt

ROOT = Path(__file__).parent.parent
EXTRACTED = ROOT / "extracted"
RESEARCH = ROOT / "research"

TUPLE_RE = re.compile(r"\(([^)]*)\)\s*\(([^)]*)\)")


def decode_token(tok: str) -> float:
    tok = tok.strip()
    if tok.startswith("&"):
        return struct.unpack(">f", bytes.fromhex(tok[1:]))[0]
    return float(tok)


def parse_camera(value: str):
    """Returns (x,y,z,qw,qx,qy,qz) or None if it's the placeholder / unparseable."""
    m = TUPLE_RE.match(value.strip())
    if not m:
        return None
    pos_tokens = [t.strip() for t in m.group(1).split(",")]
    rot_part = m.group(2)
    if ";" not in rot_part:
        return None
    w_tok, xyz_tok = rot_part.split(";", 1)
    rot_tokens = [w_tok.strip()] + [t.strip() for t in xyz_tok.split(",")]
    if len(pos_tokens) != 3 or len(rot_tokens) != 4:
        return None
    is_placeholder = all(not t.startswith("&") for t in pos_tokens + rot_tokens)
    if is_placeholder:
        return None
    x, y, z = (decode_token(t) for t in pos_tokens)
    qw, qx, qy, qz = (decode_token(t) for t in rot_tokens)
    return (x, y, z, qw, qx, qy, qz)


def load_mission_node_order(mission_id: str) -> list[int]:
    p = EXTRACTED / "def" / "mission" / f"{mission_id}.sii"
    if not p.exists():
        return []
    doc = siifmt.parse(p.read_text(encoding="utf-8", errors="replace"))
    table = next((u for u in doc.units if u.type == "bus_line_data_table"), None)
    if not table:
        return []
    refs = table.get_array("data_table")
    by_name = {u.name: u for u in doc.units if u.type == "bus_line_data"}
    return [int(by_name[r].get("node_index")) for r in refs if r in by_name]


def main():
    # Collect ALL observations per node (a node_index can be reused across missions,
    # each with its own camera transform for the same physical stop -- these differ
    # slightly, up to ~55 world units apart out of a ~6800-unit-wide map, presumably
    # because the camera is framing the stop rather than sitting exactly on it). We
    # average them instead of just keeping the first one seen, for a slightly more
    # stable position.
    observations: dict[int, list[tuple]] = {}
    for rp in sorted((EXTRACTED / "def" / "route").glob("*.sii")):
        mission_id = rp.stem
        doc = siifmt.parse(rp.read_text(encoding="utf-8", errors="replace"))
        unit = doc.units[0]
        cameras = unit.get_array("bus_stop_cameras")
        node_order = load_mission_node_order(mission_id)
        if not cameras or not node_order:
            continue
        for i, cam_str in enumerate(cameras):
            if i >= len(node_order):
                break
            decoded = parse_camera(cam_str)
            if decoded is None:
                continue
            node = node_order[i]
            observations.setdefault(node, []).append((mission_id, decoded))

    if not observations:
        print("No real (non-placeholder) camera coordinates found -- nothing to write.")
        return

    stops: dict[int, dict] = {}
    for node, obs in observations.items():
        n = len(obs)
        avg = [sum(o[1][i] for o in obs) / n for i in range(7)]
        x, y, z, qw, qx, qy, qz = avg
        stops[node] = {
            "x": x, "y": y, "z": z, "qw": qw, "qx": qx, "qy": qy, "qz": qz,
            "seen_in": [o[0] for o in obs],
        }

    xs = [s["x"] for s in stops.values()]
    zs = [s["z"] for s in stops.values()]
    min_x, max_x = min(xs), max(xs)
    min_z, max_z = min(zs), max(zs)

    # Map-picker calibration margin: found by rendering these points over the game's
    # overview map (tools/assets/map_bus1.png, see extract_map_image.py) and searching
    # for the min/max-bounds expansion that puts the most points on a road-colored
    # pixel. A plain 0-margin fit already looked good visually, but a small asymmetric
    # margin on the Z axis took the road-hit rate from 161/183 (88%) to 182/183 (99.5%)
    # -- see research/BUS_DRIVER_PHASE3_NOTES.md for the search. X needed no margin.
    calibration = {"z_margin_low_frac": 0.045, "z_margin_high_frac": 0.11, "x_margin_frac": 0.0}

    out = {str(k): v for k, v in stops.items()}
    out["_bounds"] = {"min_x": min_x, "max_x": max_x, "min_z": min_z, "max_z": max_z}
    out["_map_calibration"] = calibration
    out["_meta"] = {
        "total_nodes_with_coords": len(stops),
        "note": "X/Z form the ground plane (top-down map), Y is height. Big-endian "
                "float32 decoded from hex tokens in vanilla bus_stop_cameras fields. "
                "Positions are averaged across every mission that reuses a given node.",
    }

    RESEARCH.mkdir(exist_ok=True)
    out_path = RESEARCH / "stop_coordinates.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}: {len(stops)} node indices with real coordinates "
          f"(out of 207 known-valid node indices total).")
    print(f"Bounds: X [{min(xs):.1f}, {max(xs):.1f}]  Z [{min(zs):.1f}, {max(zs):.1f}]")


if __name__ == "__main__":
    main()
