"""Campaign guide steps and NPC cues. These are suggestions, never player state."""
import json

from .store import ROOT


def _read(filename):
    return json.loads((ROOT / "data" / filename).read_text(encoding="utf-8"))


def import_routes(g):
    """Run after the matching campaign and world imports for the current patch."""
    zones = {}
    destinations = {}
    for filename in ("routes12.json", "routes36.json"):
        for row in _read(filename):
            # Use the same fallback and zero-based step indexes as the tracker.
            key = row["zone_id"] or f"{row['act']}-{row['name']}"
            if key in zones or row["name"] in destinations:
                raise ValueError(f"Ambiguous guide route: {key} / {row['name']}")
            zones[key] = row
            destinations[row["name"]] = key
            route = "route:" + key
            props = {k: v for k, v in row.items() if k not in ("steps", "source")}
            props.update(status="author_advice", file="data/" + filename)
            if row["zone_id"]:
                world = "world_area:" + row["zone_id"]
                if world not in g.nodes or g.nodes[world].kind != "world_area":
                    raise ValueError(f"Missing world area for route {key}")
                g.edge(route, "FOR_WORLD_AREA", world, source=props["file"])
            else:
                props["unresolvedWorldArea"] = "missing_zone_id"
            g.node(route, "route", row["name"], props, row["source"])

    for key, row in zones.items():
        route = "route:" + key
        source = row["source"]
        for index, step in enumerate(row["steps"]):
            node = f"route_step:{key}:{index}"
            props = {**step, "index": index, "status": "author_advice"}
            g.node(node, "route_step", step["text"], props, source)
            g.edge(route, "HAS_ROUTE_STEP", node, {"index": index}, source)
            if step["objective"]:
                obj = "objective:" + step["objective"]
                if obj not in g.nodes or g.nodes[obj].kind not in {"boss", "event", "quest"}:
                    raise ValueError(f"Missing objective for {node}: {obj}")
                g.edge(node, "SUGGESTS_OBJECTIVE", obj, {"manual": True}, source)
            if step["to"]:
                # Only a guide destination. A waypoint or returning to town may
                # be involved, so this is not an adjacency between world areas.
                target = "route:" + destinations[step["to"]]
                g.edge(route, "SUGGESTS_NEXT_ROUTE", target, {
                    "status": "author_advice", "index": index, "optional": step["optional"],
                }, source)

    for cue in _read("signals.json"):
        zone = cue["zone"]
        npc = "npc:" + cue["npc"]
        signal = "npc_signal:" + cue["id"]
        g.node(npc, "npc", cue["npc"], source=cue["source"])
        g.node(signal, "npc_signal", cue["id"], cue, cue["source"])
        g.edge(npc, "HAS_SIGNAL", signal, source=cue["source"])
        for index in cue["steps"]:
            steps = zones[zone]["steps"]
            if not 0 <= index < len(steps) or steps[index]["objective"]:
                raise ValueError(f"Invalid NPC hint for {zone}:{index}")
            g.edge(signal, "HINTS_AT_STEP", f"route_step:{zone}:{index}", source="data/signals.json")
