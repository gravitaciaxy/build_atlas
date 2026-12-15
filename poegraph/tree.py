"""Passive connections are topology, not automatic permission to allocate a node."""
from collections import defaultdict
import json
from .luautil import plain


def node_keys(g, kind):
    names = defaultdict(list)
    for key, n in g.nodes.items():
        if n.kind == kind:
            names[n.name].append(key)
    return names


def import_tree(g, src, tree_version, lua, baselines=None, *, identity=None, tree_text=None):
    source = f"TreeData/{tree_version}/tree.lua"
    data = lua.execute(tree_text if tree_text is not None else (src / source).read_text(encoding="utf-8-sig"))
    for cls in data.classes.values():
        cid = "class:" + cls.name
        props = {k: cls[k] for k in ("base_str", "base_dex", "base_int", "integerId")}
        g.node(cid, "class", cls.name, props, source)
        if baselines is not None:
            baseline = f"baseline:{cls.name}"
            g.node(baseline, "baseline", cls.name + " · уровни 1–100",
                   {"levels": baselines[cls.name], "status": "calculated",
                    "conditions": "Нет предметов, пассивок, восхождения и наград кампании."},
                   "HeadlessWrapper.lua")
            g.edge(cid, "BASE_STATS", baseline, source="HeadlessWrapper.lua")
        for asc in cls.ascendancies.values():
            aid = "ascendancy:" + asc.name
            g.node(aid, "ascendancy", asc.name, {"internalId": asc.internalId, "replace": asc.replace}, source)
            g.edge(cid, "ASCENDS_TO", aid, source=source)
            if asc.replace:
                g.edge(aid, "REPLACES", "ascendancy:" + asc.replace, source=source)

    # v0.25 exports display names (including 305 identical "Attribute"
    # labels) in stringId. Join the versioned tree by the numeric skill ID.
    def identifier(key, x):
        if identity is None:
            return x.stringId or f"hash:{key}"
        if key != x.skill or str(key) not in identity:
            raise ValueError(f"No versioned passive identity for {tree_version}/{key}")
        return identity[str(key)]["id"]

    keys = {k: "passive:" + identifier(k, x) for k, x in data.nodes.items()}
    if len(set(keys.values())) != len(keys):
        raise ValueError("Duplicate passive identifiers")
    for key, x in data.nodes.items():
        pid = keys[key]
        props = plain(x)
        for field in ("connections", "options", "flavourText", "nodeOverlay", "activeEffectImage"):
            props.pop(field, None)
        unresolved = []
        for c in x.connections.values():
            # The old export contains some links to retired/absent hashes.
            if c.id in keys:
                g.edge(pid, "CONNECTED_TO", keys[c.id], {"orbit": c.orbit}, source)
            else:
                unresolved.append(c.id)
        if unresolved:
            props["unresolvedConnections"] = sorted(unresolved)
        g.node(pid, "passive", x.name or pid.removeprefix("passive:"), props, source)
        if x.classesStart:
            for name in x.classesStart.values():
                if "class:" + name in g.nodes:
                    g.edge("class:" + name, "STARTS_AT", pid, source=source)
        if x.ascendancyName:
            aid = "ascendancy:" + x.ascendancyName
            g.edge(aid, "STARTS_AT" if x.isAscendancyStart else "HAS_PASSIVE",
                   pid, source=source)
        if x.options:
            for ix, opt in x.options.items():
                oid = f"option:{pid.removeprefix('passive:')}:{opt.effectId or opt.id or ix}"
                g.node(oid, "option", opt.name or f"{x.name} #{ix}", plain(opt), source)
                g.edge(pid, "HAS_OPTION", oid, source=source)
                if opt.ascendancyName:
                    g.edge("ascendancy:" + opt.ascendancyName, "HAS_VARIANT", oid, source=source)


def link_domains(g):
    gems = node_keys(g, "gem")
    for key, n in list(g.nodes.items()):
        if n.kind in ("passive", "option"):
            for stat in json.loads(n.props).get("stats", []):
                if stat.startswith("Grants Skill: "):
                    matches = gems.get(stat.removeprefix("Grants Skill: ").strip(), [])
                    if len(matches) == 1:
                        g.edge(key, "GRANTS_GEM_EFFECT", matches[0], source=n.source)
        elif n.kind == "gem":
            req = json.loads(n.props).get("weaponRequirements") or ""
            for alternative in req.split(", "):
                # Broad groups and combinations never imply eligibility of a single base.
                tid = "item_type:" + alternative
                if alternative and tid in g.nodes:
                    g.edge(key, "ALLOWS_TYPE", tid, {"requirement": req}, n.source)
                elif alternative:
                    rid = "requirement:" + alternative
                    g.node(rid, "requirement", alternative, source="Data/Gems.lua")
                    g.edge(key, "ALLOWS_SETUP", rid, {"requirement": req}, n.source)
                    if alternative in ("Dual Swords", "Dual Daggers"):
                        family = "One Hand Sword" if alternative == "Dual Swords" else "Dagger"
                        if "item_type:" + family in g.nodes:
                            g.edge(rid, "NEEDS_TYPE", "item_type:" + family, {"count": 2}, "Data/Gems.lua")
