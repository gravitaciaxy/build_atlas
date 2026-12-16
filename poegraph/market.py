"""Join offline economy and published aggregate observations to a specific PoB graph."""
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
import json
import math
import re
from xml.etree import ElementTree as ET

from .calculator import _prepare
from .leveling_guides import active_gems
from .market_data import ALL, STASH, MARKET, digest, number, prices, utc
from .passive_meta import TREE_VERSION, observations, public_data


DEFAULT_LEAGUE = "Conquerors of Wraeclast"


@lru_cache(maxsize=1024)
def _info(path, mtime, size):
    s = prices(path)
    return {k: s[k] for k in ("key", "league", "observed")}


def _catalogue(folder=None):
    out = {}
    paths = list(MARKET.glob("*.json.gz"))
    if folder:
        paths.extend(folder.glob("????-??-??T??????-*.json.gz"))
    for path in sorted(paths, key=lambda p:p.name, reverse=True):
        try:
            stat = path.stat()
            info = _info(path, stat.st_mtime_ns, stat.st_size)
        except (ValueError, KeyError, TypeError, OSError):
            if path.parent == MARKET:
                raise
            continue
        out[info["key"]] = (info, path)
    return out


def _batch(catalogue, key, league=DEFAULT_LEAGUE, before=None):
    if key is not None:
        if not isinstance(key, str) or key not in catalogue:
            raise ValueError("Неизвестный снимок цен.")
        s = prices(catalogue[key][1])
        if before and (s["league"] != league or s["observed"] >= before):
            raise ValueError("Выбери более ранний снимок той же лиги.")
        return s
    for info, path in catalogue.values():
        if info["league"] == league and (not before or info["observed"] < before):
            return prices(path)
    return None


def _quote(snapshot, name, base, corrupted):
    if not snapshot:
        return None
    matches = []
    for cat in STASH:
        if not cat.startswith("Unique"):
            continue
        group = snapshot["groups"][cat]
        for r in group["rows"]:
            if (r["name"], r["base"], r["corrupted"]) == (name, base, corrupted):
                matches.append((r, group))
    if len(matches) != 1:
        return None
    row, group = matches[0]
    if row["variant"] or not row["listings"] or not row["value"] or group["unit"] != "divine":
        return None
    return {"value": row["value"], "unit": group["unit"], "league": snapshot["league"],
            "observed": group["observed"], "listings": row["listings"], "source": group["source"]}


def item_quote(name, base, corrupted=False):
    return _quote(_batch(_catalogue(), None), name, base, corrupted)


def quotes(payload, folder=None):
    items = payload.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError("Передай от 1 до 20 предметов.")
    snapshot = _batch(_catalogue(folder), payload.get("key"))
    result = []
    for item in items:
        if (not isinstance(item, dict) or type(item.get("corrupted", False)) is not bool
                or not all(isinstance(item.get(k), str) and 0 < len(item[k]) <= 200 for k in ("name", "base"))):
            raise ValueError("Нужны имя, база и признак осквернения предмета.")
        result.append(_quote(snapshot, item["name"], item["base"], item.get("corrupted", False)))
    return {"quotes": result}


def _identity(row):
    return row["id"], row.get("variant"), row.get("corrupted")


def compare_prices(current, previous):
    if previous and (current["league"] != previous["league"] or previous["observed"] >= current["observed"]):
        raise ValueError("Incompatible price batches")
    groups = {}
    for cat in ALL:
        group = current["groups"][cat]
        old = previous["groups"][cat] if previous else None
        comparable = old and old["unit"] == group["unit"] and old["observed"] < group["observed"]
        prior = {_identity(r): r for r in old["rows"]} if comparable else {}
        rows = []
        for r in group["rows"]:
            prev = prior.pop(_identity(r), None)
            before = prev["value"] if prev else None
            change = 100 * (r["value"] / before - 1) if before and r["value"] else None
            rows.append({**r, "before": before, "change": change, "added": bool(comparable and not prev),
                         "priorListings": prev.get("listings") if prev else None})
        # A missing quote in a later batch is not evidence that the item was removed.
        groups[cat] = {**group, "rows": rows, "missing": [r["name"] for r in prior.values()],
                       "compared": old["observed"] if comparable else None}
    return groups


def _graph(db, sid):
    index = defaultdict(list)
    rows = db.execute("""
        SELECT kind,name,id,
               CASE WHEN kind='unique' THEN json_extract(props, '$.baseNames')
                    WHEN kind='gem' THEN props END
          FROM nodes WHERE sid=? AND kind IN
          ('unique','ascendancy','gem','essence','currency','rune','liquid_emotion')
    """, (sid,))
    for kind, name, key, props in rows:
        index[kind, name].append((key, json.loads(props) if props else None))
    return index


def _find(index, kind, name, base=None):
    matches = index.get((kind, name), [])
    if kind == "unique":
        matches = [(k, names) for k, names in matches if base in (names or [])]
    return matches[0] if len(matches) == 1 else (None, None)


def link_prices(index, groups):
    mapped = {"Essences": "essence", "LineageSupportGems": "gem", "Delirium": "liquid_emotion",
              "Runes": "rune", "Idols": "rune", "SoulCores": "rune"}
    for cat, group in groups.items():
        linked = 0
        kind = "unique" if cat.startswith("Unique") else mapped.get(cat, "currency")
        for r in group["rows"]:
            r["node"], _ = _find(index, kind, r["name"], r.get("base"))
            linked += bool(r["node"])
        group["linked"] = linked


def meta_history(index, league):
    rows = observations()
    rows = [r for r in rows if r["league"] == league and r["patch"] == "1.0"]
    rows.sort(key=lambda r: datetime.fromisoformat(r["observed"]))
    last = {}
    for row in rows:
        if type(row["sample"]) is not int or row["sample"] <= 0:
            raise ValueError("Invalid sample size")
        if sum(number(v, minimum=0) for v in row["shares"].values()) > 100.1:
            raise ValueError("Overlapping ascendancies")
        row["rank"] = [
            {"name": name, "node": _find(index, "ascendancy", name)[0], "share": share,
             "delta": round(share - last[name], 3) if name in last else None}
            for name, share in sorted(row["shares"].items(), key=lambda x: -x[1])
        ]
        last = row["shares"]
        row["usage"] = []
        for tag, skills in row.get("skills", {}).items():
            for name, count in skills.items():
                if type(count) is not int or not 0 <= count <= row["sample"]:
                    raise ValueError("Invalid skill count")
                row["usage"].append({"name": name, "count": count, "type": tag,
                                     "node": _find(index, "gem", name)[0]})
    return rows


def guide_report(db, sid, index, snapshot):
    local = db.execute("SELECT props FROM nodes WHERE sid=? AND id='guide:madarapoe:act2'", (sid,)).fetchone()
    guides = json.loads((MARKET / "guides.json").read_text("utf8"))
    if local:
        plan = json.loads(local[0])
        guides.insert(0, {"author": plan["author"], "source": plan["source"], "target": "Knight",
                          "stages": [{"title": f"Акт 2 · уровни {plan['from_level']}–{plan['to_level']}",
                                      "groups": plan["groups"]}]})
    for guide in guides:
        guide["node"] = _find(index, "ascendancy", guide["target"])[0]
        for stage in guide["stages"]:
            stage["priced"] = [
                {"name": n, "base": b, "quote": _quote(snapshot, n, b, False),
                 "node": _find(index, "unique", n, b)[0]} for n, b in stage.get("items", [])
            ]
            stage["links"] = {}
            for group in stage["groups"]:
                for name in group:
                    node, props = _find(index, "gem", name)
                    req = (props or {}).get("requirementsByLevel", {}).get(str((props or {}).get("Tier")), {})
                    stage["links"][name] = {"node": node, "level": req.get("reqLevel") if name == group[0] else None,
                                             "setup": (props or {}).get("weaponRequirements")}
    return guides


def _currency_rates(currency):
    """Return units per primary orb, preferring published rates to inverted prices."""
    def positive(value):
        return type(value) in (int, float) and value > 0 and math.isfinite(value)

    rates = {key: rate for key, rate in currency["rates"].items() if positive(rate)}
    names = {}
    for row in currency["rows"]:
        key, value = row["id"], row["value"]
        if key not in rates and positive(value):
            rate = 1 / value
            if math.isfinite(rate):
                rates[key] = rate
        if key in rates:
            names[key] = row["name"]
    return {"unit": currency["unit"], "rates": rates, "names": names, "observed": currency["observed"]}


def public_guides(db, sid, index, league):
    """Keep guide comparisons independent of the player's private references."""
    data = public_data()
    if data["treeVersion"] != TREE_VERSION or league != data["league"]:
        return []
    rows = []
    passive = defaultdict(list)
    for key, name, code, notable, keystone in db.execute("""
            SELECT id,name,json_extract(props,'$.skill'),json_extract(props,'$.isNotable'),
                   json_extract(props,'$.isKeystone') FROM nodes WHERE sid=? AND kind='passive'""", (sid,)):
        if code is not None:
            passive[code].append((key, name, notable or keystone))
    for ref in data["guides"]:
        if not ref["url"].startswith("https://"):
            continue
        row = {k: ref[k] for k in ("className","ascendancy","skill","level","author","date","url")}
        row["skillId"] = _find(index, "gem", ref["skill"])[0]
        row["gems"] = [{"name": name, "id": _find(index, "gem", name)[0]}
                       for name in dict.fromkeys(ref["gems"])]
        row["items"] = list(dict.fromkeys(ref["items"]))
        row["nodes"] = []
        row["notables"] = []
        for code in sorted(set(ref["nodes"])):
            matched = passive.get(code, [])
            if len(matched) == 1:
                key, name, notable = matched[0]
                row["nodes"].append(code)
                if notable:
                    row["notables"].append(dict(id=key, name=name, code=code))
        rows.append(row)
    return rows


def market_report(db, sid, params, folder=None):
    catalogue = _catalogue(folder)
    current = _batch(catalogue, params.get("key"))
    if not current:
        raise LookupError("Нет снимка цен")
    if params.get("rates") == "1":
        currency = _currency_rates(current["groups"]["Currency"])
        return {"key": current["key"], "league": current.get("league"), "groups": {"Currency": currency}}
    previous = _batch(catalogue, params.get("before"), current["league"], current["observed"])
    groups = compare_prices(current, previous)
    index = _graph(db, sid)
    link_prices(index, groups)
    report = {"catalogue": [info for info, _ in catalogue.values()], "key": current["key"],
              "before": previous["key"] if previous else None, "groups": groups, "sid": sid,
              "meta": meta_history(index, current["league"]),
              "guides": guide_report(db, sid, index, current)}
    if params.get("guides") == "1":
        report["publicGuides"] = public_guides(db, sid, index, current["league"])
    if params.get("builds") == "1":
        rows = db.execute("""SELECT json_extract(props,'$.skill'),name,id
                             FROM nodes WHERE sid=? AND kind='passive'""", (sid,))
        by_hash = defaultdict(list)
        for code, name, key in rows:
            if code is not None:
                by_hash[str(code)].append([name, key])
        report["passives"] = {k: v[0] for k, v in by_hash.items() if len(v) == 1}
        report["gems"] = {name: matches[0][0] for (kind, name), matches in index.items()
                          if kind == "gem" and len(matches) == 1}
    return report


def _active(root, section, subset):
    parent = root.find(section)
    if parent is None:
        return ()
    sets = parent.findall(subset)
    if not sets:
        return parent
    active = parent.get("active" + subset, "1")
    choices = [item for item in sets if item.get("id") == active]
    if len(choices) != 1:
        raise ValueError("Неверно выбран набор в PoB.")
    return choices[0]


def build_summary(payload):
    """Reduce a validated PoB2 export to locally comparable fields. Never retain raw input."""
    root = ET.fromstring(_prepare(payload.get("build")))
    character = root.find("Build")
    tree = root.find("Tree/Spec")
    nodes = [n.strip() for n in tree.get("nodes").split(",")] if tree.get("nodes") else []
    if len(nodes) > 2048 or any(not re.fullmatch(r"[0-9]{1,10}", n) for n in nodes):
        raise ValueError("Некорректные ID пассивных умений.")
    groups, levels = [], []
    equipment = _active(root, "Items", "ItemSet")
    weapon_set = equipment.get("weaponSet", "1") if root.find("Items") is not None else "1"
    if weapon_set not in ("1", "2", "3"):
        raise ValueError("Неизвестный набор оружия.")
    for skill in _active(root, "Skills", "SkillSet"):
        if skill.tag != "Skill":
            continue
        gems = active_gems(skill, int(weapon_set))
        group = [g.get("nameSpec", "").strip() or g.get("skillId", "").strip() for g in gems]
        if group:
            if len(group) > 32 or not all(n and len(n) <= 120 for n in group):
                raise ValueError("Проверь названия камней в PoB.")
            groups.append(group)
            levels.append([[g.get("level", "")[:5], g.get("quality", "")[:5]] for g in gems])
    items = {item.get("id"): (item.text or "").strip() for item in root.findall("Items/Item")}
    gear, uniques = {}, {}
    for pos, slot in enumerate(equipment):
        if pos > 256:
            raise ValueError("Слишком много слотов в наборе.")
        key, name = slot.get("itemId"), slot.get("name")
        if slot.tag != "Slot" or not name or not key or key not in items:
            continue
        text = items[key]
        gear[name] = digest(text.encode())
        lines = [line.strip() for line in text.splitlines()]
        if len(lines) >= 3 and lines[0].lower() == "rarity: unique" and max(map(len, lines[1:3])) <= 200:
            uniques[name] = [lines[1], lines[2], "Corrupted" in lines]
    if len(gear) > 80 or any(len(name) > 80 for name in gear) or len(groups) > 80:
        raise ValueError("Слишком много групп умений или предметов.")
    return {"observed": utc(), "patch": "1.0", "level": int(character.get("level")),
            "class": character.get("className", "")[:80],
            "ascendancy": character.get("ascendClassName", "")[:80],
            "passives": sorted(set(nodes)), "gear": gear, "groups": groups,
            "levels": levels, "uniques": uniques}
