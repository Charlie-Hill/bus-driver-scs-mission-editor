"""
Phase 2 groundwork: mine every existing def/route/*.sii + def/mission/*.sii pair to build
a data-driven picture of the mission schema -- which fields exist, what the career
tier/rank grid looks like, and which map-graph node indices are already known-valid
(so a mission-authoring GUI can offer real, working stop choices instead of guesses).

Outputs (into modding/research/):
  mission_schema.json   -- structured dump used by the GUI
  mission_schema.md      -- human-readable summary
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import siifmt

ROOT = Path(__file__).parent.parent
EXTRACTED = ROOT / "extracted"
RESEARCH = ROOT / "research"
RESEARCH.mkdir(exist_ok=True)


def load_route(route_id: str) -> siifmt.Unit:
    p = EXTRACTED / "def" / "route" / f"{route_id}.sii"
    doc = siifmt.parse(p.read_text(encoding="utf-8", errors="replace"))
    (unit,) = doc.units
    return unit


def load_mission_nodes(mission_id: str) -> list[int]:
    p = EXTRACTED / "def" / "mission" / f"{mission_id}.sii"
    doc = siifmt.parse(p.read_text(encoding="utf-8", errors="replace"))
    table = next(u for u in doc.units if u.type == "bus_line_data_table")
    refs = table.get_array("data_table")
    by_name = {u.name: u for u in doc.units if u.type == "bus_line_data"}
    return [int(by_name[ref].get("node_index")) for ref in refs]


def main():
    route_files = sorted((EXTRACTED / "def" / "route").glob("*.sii"))
    missions = []
    grid = {}  # (tier, rank) -> route_id
    all_nodes: set[int] = set()
    node_pool_by_route: dict[str, list[int]] = {}
    controllers: set[str] = set()
    vehicles: set[str] = set()

    for rp in route_files:
        route_id = rp.stem
        unit = load_route(route_id)
        tier = int(unit.get("tier"))
        rank = int(unit.get("rank"))
        controller = unit.get("controller_type")
        vehicle = unit.get("vehicle_data")
        map_name = unit.get("map_name")
        time_limit = unit.get("time_limit")
        bonus_time_limit = unit.get("bonus_time_limit")
        table_name = unit.get("time_table_name")
        n_stops = int(unit.get("bus_stop_cameras", "0"))

        controllers.add(controller)
        vehicles.add(vehicle)
        grid[(tier, rank)] = route_id

        nodes = []
        try:
            nodes = load_mission_nodes(route_id)
            all_nodes.update(nodes)
            node_pool_by_route[route_id] = nodes
        except Exception as e:
            print(f"  (no mission node file for {route_id}: {e})")

        missions.append({
            "id": route_id,
            "tier": tier,
            "rank": rank,
            "controller_type": controller,
            "vehicle_data": vehicle,
            "map_name": map_name,
            "time_limit": int(time_limit),
            "bonus_time_limit": int(bonus_time_limit),
            "time_table_name": table_name,
            "n_stops": n_stops,
            "node_indices": nodes,
            "entering_passengers": [int(x) for x in unit.get_array("entering_passengers")],
            "max_leaving_passengers": [int(x) for x in unit.get_array("max_leaving_passengers")],
            "driving_times": [int(x) for x in unit.get_array("driving_times")],
            "bus_stop_times": [int(x) for x in unit.get_array("bus_stop_times")],
        })

    # Mine the icons[] arrays too, so the GUI can offer real dropdowns for
    # time-of-day / weather / location icons instead of hardcoded guesses.
    icon_values: set[str] = set()
    for rp in route_files:
        unit = load_route(rp.stem)
        for k, v in unit.fields:
            if k == "icons[]":
                icon_values.add(v.strip('"'))
    icon_categories = {
        "time_of_day": sorted(v for v in icon_values if v.startswith("min_")),
        "am_pm": sorted(v for v in icon_values if v.startswith("time_")),
        "weather": sorted(v for v in icon_values if v.startswith("w_")),
        "location": sorted(v for v in icon_values if v.startswith("e_")),
        "other": sorted(v for v in icon_values
                         if not v.startswith(("min_", "time_", "w_", "e_"))),
    }

    max_tier = max(t for t, r in grid)
    max_rank = max(r for t, r in grid)
    free_slots = [
        (t, r) for t in range(max_tier + 1) for r in range(max_rank + 1)
        if (t, r) not in grid
    ]

    schema = {
        "map_name": "bus1",
        "controller_types": sorted(controllers),
        "vehicle_ids": sorted(vehicles),
        "grid_max_tier": max_tier,
        "grid_max_rank": max_rank,
        "occupied_grid": {f"{t},{r}": rid for (t, r), rid in sorted(grid.items())},
        "free_grid_slots": [f"{t},{r}" for t, r in free_slots],
        "icon_categories": icon_categories,
        "known_node_indices": sorted(all_nodes),
        "node_pool_by_route": node_pool_by_route,
        "missions": missions,
    }

    (RESEARCH / "mission_schema.json").write_text(json.dumps(schema, indent=2), encoding="utf-8")

    lines = [
        "# Bus Driver -- mined mission schema",
        "",
        f"- {len(missions)} existing missions, all on map `bus1` (only one physical map).",
        f"- Controller types seen: {', '.join(sorted(controllers))}",
        f"- Career grid is (tier x rank), tiers 0-{max_tier}, ranks 0-{max_rank}.",
        f"- {len(free_slots)} free (tier, rank) slots for new missions: {free_slots}",
        f"- {len(all_nodes)} distinct bus-stop node indices seen across all missions"
        " (safe candidates for new mission stops): "
        f"{sorted(all_nodes)}",
        "",
        "## Icon choices (mined from vanilla icons[] arrays)",
        "",
    ] + [f"- **{cat}**: {vals}" for cat, vals in icon_categories.items() if vals] + [
        "",
        "## Per-mission summary",
        "",
        "| id | tier | rank | controller | vehicle | stops | time_limit | nodes |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for m in missions:
        lines.append(
            f"| {m['id']} | {m['tier']} | {m['rank']} | {m['controller_type']} | "
            f"{m['vehicle_data']} | {m['n_stops']} | {m['time_limit']} | {m['node_indices']} |"
        )
    (RESEARCH / "mission_schema.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {RESEARCH / 'mission_schema.json'}")
    print(f"Wrote {RESEARCH / 'mission_schema.md'}")
    print(f"\n{len(missions)} missions, {len(all_nodes)} distinct known-good node indices, "
          f"{len(free_slots)} free grid slots.")


if __name__ == "__main__":
    main()
