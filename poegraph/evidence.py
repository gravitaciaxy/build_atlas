"""Index source facts. A text match is never equivalent to a game stat identifier."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
import re

from .items import _load, _PREFIX
from .luautil import plain
from .mechanics import import_mechanics

_PLACEHOLDER = re.compile(r"\{\d*(?::[^}]+)?\}")
_PLACEHOLDER_WITH_SIGN = re.compile(r"[+-]?" + _PLACEHOLDER.pattern)
_N = r"\d+(?:\.\d+)?"
_VALUE = rf"[+-]?(?:\(-?{_N}--?{_N}\)|{_N})"
_NUMBER = re.compile(_VALUE)


def _fingerprint(value):
    return hashlib.sha256(value.encode("utf8")).hexdigest()[:24]


def _signature(text):
    # Some formats include the sign in the placeholder ({:+d}), others
    # spell it out (+{0}). This only selects candidates for the full check.
    return _NUMBER.sub("#", _PLACEHOLDER_WITH_SIGN.sub("#", text))


@lru_cache(maxsize=16384)
def _pattern(template):
    # Fixed numbers (e.g. "for 4 seconds") remain part of the pattern.
    return re.compile(_VALUE.join(map(re.escape, _PLACEHOLDER.split(template))))


def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, list):
        return [_finite(v) for v in value]
    if isinstance(value, dict):
        return {k:_finite(v) for k,v in value.items()}
    return value


def descriptions(g, data, lua):
    groups = defaultdict(list)
    by_template = defaultdict(list)
    scopes = {}
    folder = data / "StatDescriptions"
    for path in sorted(folder.rglob("*.lua")):
        source = path.relative_to(data.parent).as_posix()
        scope = path.relative_to(folder).with_suffix("").as_posix().lower()
        table = _load(lua, path)
        parent = table["parent"]
        scopes[scope] = parent
        g.node("scope:" + scope, "stat_scope", path.stem, {"parent":parent}, source)
        for index, value in table.items():
            # String keys are a reverse lookup table, not more definitions.
            if type(index) is not int:
                continue
            ids = tuple(value.stats[i] for i in range(1,len(value.stats)+1))
            groups[scope, ids].append((index, _finite(plain(value[1]))))
    for scope, parent in scopes.items():
        if parent and parent.lower() in scopes:
            g.edge("scope:"+scope, "INHERITS_SCOPE", "scope:"+parent.lower(),
                   source=g.nodes["scope:"+scope].source)
    for (scope, ids), entries in groups.items():
        key = "description:"+scope+":"+_fingerprint("\0".join(ids))
        source = g.nodes["scope:"+scope].source
        entries.sort(key=lambda t:t[0])
        formats = [{"index":idx,"rules":rows or []} for idx,rows in entries]
        texts = [row["text"] for _,rows in entries for row in (rows or []) if row.get("text")]
        g.node(key, "stat_description", texts[0] if texts else " / ".join(ids),
               {"scope":scope, "stats":ids, "formats":formats},source)
        g.edge(key, "IN_SCOPE", "scope:"+scope, source=source)
        for index,stat in enumerate(ids):
            g.node("stat:"+stat, "stat", stat, {}, "PoB:stat-id")
            g.edge(key, "DESCRIBES_STAT", "stat:"+stat, {"column":index},source)
        if scope in ("stat_descriptions","passive_skill_stat_descriptions"):
            for text in set(texts):
                by_template[_signature(text)].append((key,text,scope))
    for key, node in list(g.nodes.items()):
        if node.kind == "skill":
            for i, block in enumerate(json.loads(node.props).get("statSets",[]),1):
                scope = block.get("statDescriptionScope","").lower()
                if not scope:
                    continue
                if scope not in scopes:
                    scope = "specific_skill_stat_descriptions/"+scope
                if scope in scopes:
                    g.edge(key,"USES_SCOPE","scope:"+scope,{"set":i},node.source)
    return by_template


def _lines(props,kind):
    if kind in ("passive","option"):
        yield props.get("stats") or [], {}, {}
    elif kind == "base":
        yield (props.get("implicit") or "").splitlines(), {"implicit":True}, {}
    elif kind in ("unique","mod"):
        yield props["lines"], {}, props.get("tradeHashes") or {}
    else:
        for slot, effect in props["effects"].items():
            for bonded, block in ((False,effect),(True,effect.get("bonded"))):
                if block:
                    yield block["lines"], {"slot":slot,"bonded":bonded}, block.get("tradeHashes") or {}


def _trade(g, data, lua):
    source = "Data/TradeSiteStats.lua"
    entries = defaultdict(list)
    for category in plain(_load(lua, data/"TradeSiteStats.lua")):
        for entry in category["entries"]:
            entries[entry["id"]].append(entry)
    for key, records in entries.items():
        name = records[0].get("text") or key
        g.node("filter:"+key,"trade_filter",name,{"variants":records},source)
        match = re.fullmatch(r"[^.]+\.stat_(\d+)(?:\|(\d+))?",key)
        if match:
            code = match[1]
            g.node("hash:"+code,"trade_hash",code,source="PoB:trade-hash")
            g.edge("filter:"+key,"HAS_TRADE_HASH","hash:"+code,
                   {"option":match[2]} if match[2] else {},source)


def import_evidence(g, data, lua):
    templates = descriptions(g,data,lua)
    _trade(g,data,lua)
    # Pinned PoB cache is a data table. Only math.huge is needed.
    cache = lua.eval("function(s) return setfenv(assert(loadstring(s)), {math={huge=math.huge}})() end")(
        (data/"ModCache.lua").read_text(encoding="utf-8-sig"))
    bases = {n.name for n in g.nodes.values() if n.kind=="base"}
    for key,node in list(g.nodes.items()):
        if node.kind not in ("base","mod","rune","unique","passive","option"):
            continue
        props = json.loads(node.props)
        if node.kind == "mod":
            if group := props.get("group"):
                g.node("mod_group:"+group,"mod_group",group,source="PoB:mod-group")
                g.edge(key,"IN_MOD_GROUP","mod_group:"+group,source=node.source)
            for tag in props["modTags"]:
                g.node("mod_tag:"+tag,"mod_tag",tag,source="PoB:mod-tag")
                g.edge(key,"HAS_MOD_TAG","mod_tag:"+tag,source=node.source)
        for lines, context, hashes in _lines(props,node.kind):
            for code, labels in hashes.items():
                g.node("hash:"+code,"trade_hash",code,source="PoB:trade-hash")
                g.edge(key,"HAS_TRADE_HASH","hash:"+code,{**context,"labels":labels},node.source)
            for index, raw in enumerate(lines,1):
                line = _PREFIX.sub("",raw).strip()
                if not line or (node.kind=="unique" and (line in bases or
                        line.startswith(("Variant:", "Source:", "Requires Level ", "League:",
                                         "Implicits:", "Selected Variant:", "Class:", "Quality:")))):
                    continue
                line_id = "line:"+_fingerprint(line)
                edge = {**context,"line":index}
                if raw != line:
                    edge["original"] = raw
                g.edge(key,"HAS_STAT_LINE",line_id,edge,node.source)
                if line_id in g.nodes:
                    if g.nodes[line_id].name != line:
                        raise ValueError("Line key collision")
                    continue
                row = cache[line]
                status = ("absent" if row is None else "unparsed" if not row[1] else
                          "partial" if row[2] else "parsed")
                candidates = {}
                for desc,template,scope in templates.get(_signature(line),()):
                    if _pattern(template).fullmatch(line):
                        candidates[desc] = scope
                g.node(line_id,"stat_line",line,
                       {"cache":status,"templateCandidates":len(candidates),
                        "remainder":row[2] if row is not None else None},"PoB:source-line")
                for desc,scope in candidates.items():
                    g.edge(line_id,"MATCHES_TEMPLATE",desc,{"scope":scope,"candidates":len(candidates)},
                           g.nodes[desc].source)
                if row is None or not row[1]:
                    continue
                for pos,expr in row[1].items():
                    name = expr.name
                    g.node("pob_stat:"+name,"pob_stat",name,source="PoB:engine-stat")
                    g.edge(line_id,"CACHE_PARSES_AS","pob_stat:"+name,
                           {"position":pos,"partial":status=="partial","expression":_finite(plain(expr))},
                           "Data/ModCache.lua")
    _equipment(g,data,lua)
    _rules(g)
    import_mechanics(g)


def _equipment(g, data, lua):
    ids = defaultdict(list)
    for key,n in g.nodes.items():
        if n.kind == "gem":
            ids[json.loads(n.props).get("gameId")].append(key)
    source = "Data/CharacterMeleeSkills.lua"
    setups = plain(_load(lua, data/"CharacterMeleeSkills.lua"))
    for main, pairs in setups.items():
        for off, codes in pairs.items():
            setup = "pair:"+main+":"+off
            missing = [c for c in codes if len(ids[c])!=1]
            g.node(setup,"equipment_pair",main+" / "+off,
                   {"main":main,"off":off,"gameIds":codes,"unresolved":missing},source)
            for position,cls in (("MAIN_CLASS",main),("OFF_CLASS",off)):
                g.node("equip_class:"+cls,"equipment_class",cls,source=source)
                g.edge(setup,position,"equip_class:"+cls,source=source)
            for index,code in enumerate(codes,1):
                if len(ids[code])==1:
                    g.edge(setup,"DEFAULT_GEM",ids[code][0],{"order":index},source)

    path=data/"CharacterSkillDisplayMods.lua"
    if not path.is_file():
        return
    grants=plain(_load(lua,path))
    for key,n in list(g.nodes.items()):
        if n.kind!="base":
            continue
        props=json.loads(n.props)
        family=props["type"]
        # Use the pinned ItemTools mapping only in the revision defining it.
        cls=None
        if family=="Shield":
            cls=next((v for t,v in (("buckler","Buckler"),("targe","Targe"),("crest","CrestShield"))
                      if props["tags"].get(t)),"TowerShield")
        elif family=="Trap":
            cls="TrapTool"
        elif props.get("weapon"):
            cls=props.get("subType") or family
        if cls and "equip_class:"+cls in g.nodes:
            g.edge(key,"USES_EQUIPMENT_CLASS","equip_class:"+cls,source="Modules/ItemTools.lua:14")
        for i,line in enumerate((props.get("implicit") or "").splitlines(),1):
            entry=grants.get(family,{}).get(line)
            if entry and len(ids[entry["gameId"]])==1:
                g.edge(key,"DISPLAY_GEM",ids[entry["gameId"]][0],
                       {**entry,"line":i},"Data/CharacterSkillDisplayMods.lua")


def _calls(value,path=()):
    if isinstance(value,list):
        for i,child in enumerate(value,1):
            yield from _calls(child,path+(i,))
    if not isinstance(value,dict):
        return
    call = value.get("call")
    if call in ("mod","flag","skill"):
        args=value["args"]
        name=args[0] if isinstance(args,list) else args.get("1")
        if isinstance(name,str) and name:
            yield call,name,path
    for key,child in value.items():
        yield from _calls(child,path+(key,))


def _rules(g):
    # A reference to a parameter does not make the rule unconditional. The
    # declaration, flags, conditions, and scope remain on the original records.
    def link(owner,source,decl,context):
        for call,name,path in _calls(decl):
            kind = "skill_field" if call=="skill" else "pob_stat"
            target=kind+":"+name
            g.node(target,kind,name,source="PoB:engine-stat")
            g.edge(owner,"REFERENCES_FIELD",target,
                   {**context,"constructor":call,"path":path},source)
    for key,node in list(g.nodes.items()):
        if node.kind=="skill_stat_map":
            link(key,node.source,json.loads(node.props)["declaration"],{})
    for (skill,rel,stat,props),source in list(g.edges.items()):
        if rel=="DECLARES_STAT_MAP":
            details=json.loads(props)
            decl=details.pop("declaration")
            link(skill,source,decl,{"stat":stat,**details})
