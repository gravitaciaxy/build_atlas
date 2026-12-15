"""Versioned tree evidence and an observed endgame directory, independent of PoB."""
from collections import defaultdict, Counter
import hashlib
import json
import re
from urllib.parse import urljoin

from .store import encode


def _index(g, kind, field=None):
    result = defaultdict(list)
    for key, node in g.nodes.items():
        if node.kind == kind:
            name = json.loads(node.props)[field] if field else node.name
            result[name.strip().casefold()].append(key)
    return result


def _normal(lines):
    # Compare visible text only, preserving signs, case, order and all values.
    return [" ".join(re.sub(r"^Grants Skill: [{]([^{}]+)[}]$", r"Grants Skill: \1", s.replace("•"," ")).split())
            for s in lines or ()]


def _passives(g, archive, interim):
    source = archive["source"]
    for number, row in archive["nodes"].items():
        key = "tree_card:" + row["id"]
        target = "passive:" + row["id"]
        g.node(key, "tree_card", row["name"] or row["id"],
               {**row, "skill": int(number)}, source)
        g.edge("catalog:passive", "IN_DIRECTORY", key, source=source)
        if target not in g.nodes:
            continue
        props = json.loads(g.nodes[target].props)
        if props["skill"] == int(number):
            g.edge(target, "TREE_IDENTITY", key, {
                "by": "skill" if interim else "skill+stringId",
                "nameAgrees": _normal([row["name"] or row["id"]]) == _normal([g.nodes[target].name]),
                "linesAgree": _normal(row["stats"]) == _normal(props.get("stats"))
            }, source)


def _atlas(g, archive):
    source = archive["source"]
    keys = {k: "atlas:" + row["id"] for k, row in archive["nodes"].items()}
    if len(set(keys.values())) != len(keys):
        raise ValueError("Duplicate Atlas ID")
    for number, row in archive["nodes"].items():
        key = keys[number]
        props = {k: v for k, v in row.items() if k not in ("connections", "variants")}
        g.node(key, "atlas_passive", row["name"] or row["id"], {**props, "skill": int(number)}, source)
        g.edge("catalog:atlas", "IN_DIRECTORY", key, source=source)
        for connection in row["connections"]:
            g.edge(key, "ATLAS_CONNECTION", keys[connection["id"]], {"orbit": connection["orbit"]}, source)
        for variant in row["variants"]:
            choice = f"atlas_option:{row['id']}:{variant['effect']}"
            g.node(choice, "atlas_option", f"{row['name']} · {variant['effect']}", variant, source)
            g.edge(key, "HAS_OPTION", choice, source=source)
    for start in archive["starts"]:
        g.edge("catalog:atlas", "STARTS_AT", keys[start], source=source)


def _directory(g, data):
    source = data["source"]
    areas = _index(g, "world_area", "baseName")
    bosses = _index(g, "boss_name")
    currency = _index(g, "currency")
    for row in data["tiers"]:
        key = "waystone:" + str(row["tier"])
        g.node(key, "waystone", f"Waystone (Tier {row['tier']})", row, source)
        g.edge("catalog:waystones", "IN_DIRECTORY", key, source=source)
        g.edge(key, "AREA_LEVEL", "monster_level:" + str(row["level"]), source=source)
    # Repeated listings often have the same slug. Preserve multiplicity,
    # separating entries with different encounters or modifiers.
    grouped = Counter(encode(row) for row in data["maps"])
    for raw, count in sorted(grouped.items()):
        row = json.loads(raw)
        key = "atlas_map:" + row["slug"] + ":" + hashlib.sha256(raw.encode()).hexdigest()[:16]
        g.node(key, "atlas_map", row["name"], {**row, "listings": count}, source)
        g.edge("catalog:waystones", "IN_DIRECTORY", key, source=source)
        for area in areas[row["name"].casefold()]:
            g.edge(key, "AREA_NAME_CANDIDATE", area, source=source)
        for boss in row["bosses"]:
            if not re.fullmatch(r"/us/[^?#\s]+", boss["slug"]):
                raise ValueError("Unexpected encounter URL")
            ref = "encounter:" + boss["slug"]
            g.node(ref, "encounter", boss["name"], {"url": urljoin(source, boss["slug"])}, source)
            g.edge(key, "HAS_ENCOUNTER", ref, source=source)
            for name in bosses[boss["name"].casefold()]:
                g.edge(ref, "BOSS_NAME_CANDIDATE", name, source=source)
    for row in data["recipes"]:
        key = "device:" + row["slug"]
        g.node(key, "device_recipe", row["item"], row, source)
        g.edge("catalog:waystones", "IN_DIRECTORY", key, source=source)
        for area in areas[row["area"].casefold()]:
            g.edge(key, "AREA_NAME_CANDIDATE", area, source=source)
        for item in currency[row["item"].casefold()]:
            g.edge(key, "CURRENCY_NAME_CANDIDATE", item, source=source)
    for row in data["mods"]:
        key = "waystone_mod:" + hashlib.sha256(encode(row).encode()).hexdigest()[:16]
        g.node(key, "waystone_mod", row["name"] + " · " + row["stats"][0], row, source)
        g.edge("catalog:waystones", "DESECRATED_MOD", key, source=source)


def import_atlas(g, trees, *, current, interim=False):
    for kind, title in (("atlas", "Atlas"), ("passive", "Passive Skill Tree"), ("waystones", "Waystones")):
        if kind == "waystones" and not current:
            continue
        archive = trees[kind]
        props = {k: archive[k] for k in ("source", "observed_utc", "sha256")}
        if not props["source"].startswith("https://poe2db.tw/"):
            raise ValueError("Unexpected tree origin")
        props["patch"] = trees["patch"]
        props["counts"] = {k: len(v) for k, v in archive.items() if isinstance(v, (list, dict))}
        g.node("catalog:" + kind, "catalog", title, props, archive["source"])
    _passives(g, trees["passive"], interim)
    _atlas(g, trees["atlas"])
    if current:
        _directory(g, trees["waystones"])
