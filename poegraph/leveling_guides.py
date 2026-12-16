"""Small offline guide catalogue for the character page, independent of price snapshots."""
import json
from xml.etree import ElementTree as ET

from .calculator import _active
from .market_data import MARKET


def _enabled_in_set(skill, weapon_set):
    # SkillsTab.lua LoadSkill and ProcessSocketGroup. Older exports have
    # no set3 flag, and PoB resets an all-disabled selection to all sets.
    slot = skill.get("slot", "")
    source = skill.get("source", "")
    if source == "Default Attack" or source.startswith("Item:"):
        for index, suffix in enumerate(("", " Swap", " Set 3"), 1):
            if slot in ("Weapon 1" + suffix, "Weapon 2" + suffix):
                return index == weapon_set
    flags = [skill.get(key, "true") == "true" for key in ("set1", "set2")]
    flags.append(skill.get("set3") == "true" if "set3" in skill.attrib else all(flags))
    return not any(flags) or flags[weapon_set - 1]


def active_gems(skill, weapon_set):
    """Keep granted skills, but never promote a support when its primary is off."""
    enabled = skill.get("active") == "true" or skill.get("enabled") == "true"
    if not enabled or skill.get("removed") == "true" or not _enabled_in_set(skill, weapon_set):
        return []
    gems = skill.findall("Gem")
    if not gems or gems[0].get("enabled", "true") != "true":
        return []
    return [gem for gem in gems if gem.get("enabled", "true") == "true"]


def active_links(xml: bytes, weapon_set: int) -> list[list[str]] | None:
    """Enabled links as saved in a prepared export, not a proof of support compatibility."""
    skills = ET.fromstring(xml).find("Skills")
    if skills is None or weapon_set not in (1, 2, 3):
        return None
    groups = []
    for skill in _active(skills, "SkillSet").findall("Skill"):
        gems = active_gems(skill, weapon_set)
        if not gems:
            continue
        names = [gem.get("nameSpec", "").strip() or gem.get("skillId", "").strip() for gem in gems]
        if len(groups) >= 80 or len(names) > 32 or not all(0 < len(n) <= 120 for n in names):
            return None
        groups.append(names)
    return groups


def _guides(db, sid):
    # The desktop distribution includes this stage in SQLite, not as knight.json.
    row = db.execute("SELECT props FROM nodes WHERE sid=? AND id='guide:madarapoe:act2'",
                     (sid,)).fetchone()
    if row:
        plan = json.loads(row[0])
        first, last, act = plan["from_level"], plan["to_level"], plan["act"]
        yield {"author": plan["author"], "target": "Knight", "source": plan["source"],
               "stages": [{"title": f"Акт {act} · уровни {first}–{last}", "act": act,
                           "fromLevel": first, "toLevel": last, "groups": plan["groups"], "items": []}]}

    for guide in json.loads((MARKET / "guides.json").read_text("utf8")):
        for stage in guide["stages"]:
            stage.setdefault("items", [])
        yield guide


def _requirements(node_id, gem, effect):
    # PoB's Tier gives the first cut level of active gems. A support's tier
    # is not its level, and the raw reqStr/Dex/Int on a gem are weights.
    tier = gem.get("Tier")
    support = gem.get("gemType") == "Support"
    req = {} if support else gem.get("requirementsByLevel", {}).get(str(tier), {})
    levels = effect.get("levels", [])
    if isinstance(levels, list):
        skill = levels[tier - 1] if tier and 1 <= tier <= len(levels) else {}
    else:
        skill = levels.get(str(tier), {})
    return {"id": node_id, "level": req.get("reqLevel"), "tier": tier, "support": support,
            "str": req.get("reqStr", 0), "dex": req.get("reqDex", 0), "int": req.get("reqInt", 0),
            "spirit": skill.get("spiritReservationFlat", 0), "setup": gem.get("weaponRequirements")}


def leveling_guides(db, sid):
    guides = list(_guides(db, sid))
    names = {name for guide in guides for stage in guide["stages"]
             for group in stage["groups"] for name in group}
    return {"guides": guides, "gems": gem_catalogue(db, sid, names)}


def gem_catalogue(db, sid, names):
    """Look up names in the requested graph snapshot without guessing variants."""
    names = set(names)
    if not names:
        return {}
    # Use the packaged name index also on SQLite databases without ANALYZE.
    # Otherwise SQLite may read all 170k nodes on every overview request.
    rows = db.execute("""
        SELECT g.id, g.name, g.props, s.props
          FROM nodes g INDEXED BY by_kind
          LEFT JOIN nodes s ON s.sid=g.sid AND s.id='skill:' || json_extract(g.props,'$.grantedEffectId')
         WHERE g.sid=? AND g.kind='gem' AND g.name COLLATE NOCASE IN (SELECT value FROM json_each(?))
    """, (sid, json.dumps(sorted(names))))
    gems = {}
    seen = set()
    for node_id, name, gem, effect in rows:
        if name not in names:
            continue
        if name in seen:
            # A guide has names only. Do not select an arbitrary variant.
            gems.pop(name, None)
            continue
        seen.add(name)
        gems[name] = _requirements(node_id, json.loads(gem), json.loads(effect or "{}"))
    return gems
