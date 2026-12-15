"""Additional PoB tables kept separate from inferred game mechanics."""
from collections import defaultdict
from itertools import combinations
import json
import re

from .items import _load
from .luautil import plain
from .world import _read


def _level_tables(g, misc):
    source = "Data/Misc.lua"
    tables = {k: v for k, v in misc.items() if k.startswith("monster") and k.endswith("Table")}
    if not tables or any(len(v) != 100 for v in tables.values()):
        raise ValueError("Unexpected level count for monster stats")
    for level in range(1, 101):
        props = {k: v[level-1] for k, v in tables.items()}
        g.node(f"monster_level:{level}", "monster_level", f"Monster · {level}",
               {"level": level, **props}, source)
    for key, node in list(g.nodes.items()):
        if node.kind == "world_area":
            level = json.loads(node.props)["level"]
            if f"monster_level:{level}" in g.nodes:
                g.edge(key, "AREA_LEVEL", f"monster_level:{level}", source=node.source)
    for name in sorted(misc.keys() - tables.keys()):
        g.node("pob_table:" + name, "pob_table", name, {"values": misc[name]}, source)


def _minions(g, data, lua):
    source = "Data/Minions.lua"
    for name, row in _read(data, lua, source).items():
        key = "minion:" + name
        for field, prefix, rel in (("skillList", "skill:", "USES_SKILL"),
                                   ("monsterTags", "monster_tag:", "HAS_MONSTER_TAG")):
            for value in row.get(field, ()):
                dest = prefix + value
                if field == "monsterTags" and dest not in g.nodes:
                    g.node(dest, "monster_tag", value, source=source)
                if dest in g.nodes:
                    g.edge(key, rel, dest, source=source)
                else:
                    row.setdefault("unresolvedSkills", []).append(value)
        g.node(key, "minion", row["name"], row, source)


def _skills(g, rows):
    source = "Data/Costs.lua"
    for index, row in enumerate(rows, 1):
        key = "cost:" + row["Resource"]
        g.node(key, "cost", row["Resource"], {**row, "index": index}, source)
        if row["Stat"].strip():
            stat = "stat:" + row["Stat"]
            if stat not in g.nodes:
                g.node(stat, "stat", row["Stat"], source="PoB:stat-id")
            g.edge(key, "COST_STAT", stat, source=source)
    for key, node in list(g.nodes.items()):
        if node.kind != "skill":
            continue
        raw = json.loads(node.props)
        for member in raw.get("minionList", []):
            if "minion:" + member in g.nodes:
                g.edge(key, "SUMMONS", "minion:" + member, source=node.source)
        levels = raw.get("levels", {})
        costs = defaultdict(dict)
        for number, row in (enumerate(levels, 1) if isinstance(levels, list) else levels.items()):
            for resource, value in row.get("cost", {}).items():
                costs[resource][str(number)] = value
        for resource, by_level in costs.items():
            target = "cost:" + resource
            if target in g.nodes:
                g.edge(key, "RESOURCE_COST", target, {"rawByLevel": by_level}, node.source)


def _queries(g, queries):
    source = "Data/QueryMods.lua"
    passives = {str(json.loads(v.props)["skill"]): k for k, v in g.nodes.items() if v.kind == "passive"}
    for category, rows in queries.items():
        for code, row in rows.items():
            trade = row["tradeMod"]
            key = "query:" + category + ":" + code
            g.node(key, "trade_query", trade["text"] or trade["id"], {"category": category, **row}, source)
            if match := re.fullmatch(r"\w+\.stat_(\d+)(?:\|(\d+))?", trade["id"]):
                target = "hash:" + match[1]
                if target in g.nodes:
                    g.edge(key, "HAS_TRADE_HASH", target, {"option": match[2]} if match[2] else {}, source)
                if "filter:" + trade["id"] in g.nodes:
                    g.edge(key, "USES_TRADE_FILTER", "filter:" + trade["id"], source=source)
                if category == "AllocatesXEnchant" and code == match[2] and code in passives:
                    target = passives[code]
                    if trade["text"] == "Allocates " + g.nodes[target].name:
                        g.edge(key, "ALLOCATES", target, source=source)


_NUMBER = re.compile(r"[+-]?(?:\(-?\d+(?:\.\d+)?--?\d+(?:\.\d+)?\)|\d+(?:\.\d+)?)")


def scale_template(line, lookup):
    """Prefer literal numbers, then the narrowest matching set of placeholders."""
    numbers = list(_NUMBER.finditer(line))
    if len(numbers) > 10:
        return None
    for count in range(len(numbers)+1):
        for selected in combinations(numbers, count):
            candidate = line
            for m in reversed(selected):
                candidate = candidate[:m.start()] + "#" + candidate[m.end():]
            if candidate in lookup:
                return candidate


def _scalability(g, rows):
    source = "Data/ModScalability.lua"
    for name, rules in rows.items():
        g.node("scale:" + name, "scale_rule", name, {"slots": rules}, source)
    for key, node in g.nodes.items():
        if node.kind == "stat_line" and (name := scale_template(node.name, rows)):
            g.edge(key, "SCALE_TEMPLATE", "scale:" + name, source=source)


def import_catalog(g, data, lua):
    def load(name):
        return plain(_load(lua, data / name))

    _level_tables(g, load("Misc.lua"))
    _minions(g, data, lua)
    _skills(g, load("Costs.lua"))
    _queries(g, load("QueryMods.lua"))
    _scalability(g, load("ModScalability.lua"))
    if (data / "RenamedBases_1_0.lua").exists():
        for old, new in load("RenamedBases_1_0.lua").items():
            key = "previous_base:" + old
            source = "Data/RenamedBases_1_0.lua"
            g.node(key, "previous_base", old, {"new": new}, source)
            if "base:" + new in g.nodes:
                g.edge(key, "RENAMED_TO", "base:" + new, source=source)
