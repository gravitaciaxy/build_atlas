"""Progression from a PoB socket group and the matching graph snapshot."""

import json
import sqlite3
from xml.etree import ElementTree as ET

from .leveling_guides import _requirements
from .mechanics_query import support_checks
from .passive_meta import passive_meta
from .skill_roles import enabled_gems, socket_groups


def _main_group(xml, base):
    root = ET.fromstring(xml)
    weapon_set = base.get("weaponSet", 1)
    if weapon_set not in (1, 2, 3):
        return []
    groups = socket_groups(root)
    index = base.get("mainGroup")
    if index is None:
        build = root.find("Build")
        index = int(build.get("mainSocketGroup", "1")) if build is not None else 1
    if not 1 <= index <= len(groups):
        return []
    return enabled_gems(groups[index - 1], weapon_set)


def _gem(db, sid, node, selected=None):
    # Save files contain the game's gemId, not the PoB node ID. These can
    # differ even for common supports, e.g. Rapid Attacks and Martial Tempo.
    game, skill, variant = (node.get(k, "") for k in ("gemId", "skillId", "variantId"))
    if game or skill:
        relation, target = ("GEM_ID_MATCH", "external_gem:" + game) if game else ("GRANTS_SKILL", "skill:" + skill)
        rows = db.execute("""
            SELECT g.id,g.props FROM edges e INDEXED BY by_target
            CROSS JOIN nodes g ON g.sid=e.sid AND g.id=e.src
            WHERE e.sid=? AND e.dst=? AND e.rel=? AND e.src GLOB 'gem:*'
        """, (sid, target, relation))
        rows = list(rows)
        if game and not rows:
            # Some hand-built XML files use the PoB key instead of gameId.
            rows = db.execute("SELECT id,props FROM nodes WHERE sid=? AND id=?", (sid, "gem:" + game))
    else:
        # A legacy name-only save can still be resolved if PoB selected
        # a specific effect. The name alone can also denote an item skill.
        skill = selected
        rows = db.execute("""
            SELECT id,props FROM nodes INDEXED BY by_kind
            WHERE sid=? AND kind='gem' AND name COLLATE NOCASE=?
        """, (sid, node.get("nameSpec", "").strip()))
    matches = []
    for key, raw in rows:
        gem = json.loads(raw)
        if ((not variant or variant == gem.get("variantId"))
                and (not skill or skill == gem.get("grantedEffectId"))):
            matches.append((key, gem))
    return matches[0] if len(matches) == 1 else None


def _effect(db, sid, code):
    row = db.execute("SELECT props FROM nodes WHERE sid=? AND id=?", (sid, "skill:" + code)).fetchone()
    return json.loads(row[0]) if row else None


def _focus(gem):
    tags = gem.get("tags", {})
    # Spark is a spell as well as a projectile. Charged Slash and several
    # slams carry a projectile tag in addition to the melee hit.
    for kind in ("minion", "spell", "melee", "projectile", "attack"):
        if tags.get(kind):
            return kind
    return "defense"


def skill_goals(db, sid):
    """First cut requirements for active gems, independent of guides and class."""
    rows = db.execute("""
        SELECT g.id, g.name, g.props, s.props
        FROM nodes g INDEXED BY by_kind
        JOIN nodes s ON s.sid=g.sid AND s.id='skill:' || json_extract(g.props,'$.grantedEffectId')
        WHERE g.sid=? AND g.kind='gem' AND json_extract(g.props,'$.Tier')>0
          AND json_extract(g.props,'$.gemType')!='Support'
        ORDER BY g.name COLLATE NOCASE
    """, (sid,))
    goals, seen = {}, set()
    for key, name, raw, effect in rows:
        # A saved choice identifies the skill by name. Never guess a variant.
        if name in seen:
            goals.pop(name, None)
            continue
        seen.add(name)
        gem = json.loads(raw)
        req = _requirements(key, gem, json.loads(effect))
        if req["level"] is not None:
            goals[name] = dict(req, focus=_focus(gem))
    if "Flicker Strike" in goals:
        goals["Flicker Strike"]["aliases"] = ["Фликер", "Внезапный удар"]
    return goals


def _cuttable_support(gem):
    # Lineage and non-cuttable gems have Tier 0 in the bundled data.
    tier = gem.get("Tier")
    return (gem.get("gemType") == "Support" and type(tier) is int and tier > 0
            and gem.get("name") and gem.get("gemFamily") and gem.get("grantedEffectId"))


def _candidates(db, sid, main, preferred):
    # passive_meta orders supports by independent guide votes. Resolve names
    # against this snapshot only and skip ambiguous or obsolete variants.
    for name in preferred:
        if not isinstance(name, str) or not 1 <= len(name) <= 120:
            continue
        resolved = _gem(db, sid, {"nameSpec": name})
        if not resolved:
            continue
        key, gem = resolved
        if _cuttable_support(gem):
            yield key, gem, True
    # RePoE's recommendations are ordered. Prefer earlier cut tiers within
    # this list, keeping the original order as the tiebreaker. Start with
    # the current gem to avoid scanning every edge on desktop databases.
    rows = db.execute("""
        SELECT g.id, g.props FROM edges r
        CROSS JOIN edges e INDEXED BY by_target ON e.sid=r.sid AND e.dst=r.dst AND e.rel='GEM_ID_MATCH'
        CROSS JOIN nodes g ON g.sid=e.sid AND g.id=e.src
        WHERE r.sid=? AND r.src=? AND r.rel='EXTERNAL_RECOMMENDS'
        ORDER BY json_extract(g.props,'$.Tier'), json_extract(r.props,'$.index'), g.id
    """, (sid, "external_gem:" + main["gameId"]))
    for key, raw in rows:
        gem = json.loads(raw)
        if _cuttable_support(gem):
            yield key, gem, False


def _aliases(db, sid):
    return {token: json.loads(raw).get("aliases", [token]) for token, raw in db.execute(
        "SELECT name,props FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='skill_type'", (sid,))}


def _attack_role(db, sid, gems, base, aliases):
    """Only strongly linked direct attacks qualify for automatic pairing."""
    if not 3 <= len(gems) <= 6:
        return
    resolved = _gem(db, sid, gems[0])
    if not resolved:
        return
    _, gem = resolved
    if (gem.get("gemType") != "Attack" or not gem.get("Tier")
            or gem["name"] != gems[0].get("nameSpec", "").strip()):
        return
    active = _effect(db, sid, gem["grantedEffectId"])
    if not active or active.get("support") or not {"Attack", "Hit"} <= set(active.get("skillTypes", ())):
        return
    weapons = base.get("weaponTypes", {})
    if not isinstance(weapons, dict):
        return
    weapon = weapons.get("Weapon 1")
    if weapon and active.get("weaponTypes") and weapon not in active["weaponTypes"]:
        return
    supports, families = [], set()
    for node in gems[1:]:
        linked = _gem(db, sid, node)
        if not linked:
            return
        code, family = linked[1]["grantedEffectId"], linked[1].get("gemFamily")
        effect = _effect(db, sid, code)
        if not family or family in families or not effect or not effect.get("support") or effect.get("isTrigger"):
            return
        supports.append((code, effect))
        families.add(family)
    types, checks = support_checks(active, supports, aliases)
    types = set(types)
    if not all(c["compatible"] for c in checks) or types & {
        "Buff", "Aura", "Herald", "HasReservation", "Persistent", "Minion", "UsedByProxy",
        "SummonsTotem", "ThrowsTrap", "Cooldown", "EntersReadiedStance", "EmpowersOtherSkill",
        "HasUsageCondition", "TriggersOtherSkill", "InbuiltTrigger", "Travel",
    }:
        return
    # Broad coverage and sustained damage are different signals. When both fit,
    # avoid picking a role based on group order or the currently selected skill.
    spread = bool(families & {"Chain", "Fork", "Pierce", "Additional Projectiles"})
    clear = "Chains" in types or ("Projectile" in types and ("Area" in types or spread))
    continuous = bool(types & {"Channel", "Sustained"})
    sustained = continuous and (bool(families & {"Burgeon", "Close Combat"})
                                or "Movement" in types and "Momentum" in families)
    focused = "Area" not in types and not clear and bool(types & {"Strike", "Projectile"})
    if clear == (sustained or focused):
        return
    if clear:
        return "clear", gem["name"]
    if passive_meta(base["className"], base.get("ascendancy", ""), gem["name"]):
        return "boss", gem["name"]


def _auto_roles(db, sid, xml, base):
    if base.get("disabled") or not base.get("className") or not base.get("mainGroup"):
        return
    groups = socket_groups(ET.fromstring(xml))
    if not 2 <= len(groups) <= 80:
        return
    aliases = _aliases(db, sid)
    candidates = {"clear": [], "boss": []}
    for index, group in enumerate(groups, 1):
        gems = enabled_gems(group, base.get("weaponSet", 1))
        candidate = _attack_role(db, sid, gems, base, aliases)
        if candidate:
            role, name = candidate
            candidates[role].append((index, name))
    pairs = [(clear, boss, goal) for clear, skill in candidates["clear"] for boss, goal in candidates["boss"]
             if base["mainGroup"] in (clear, boss) and skill != goal]
    if len(pairs) == 1:
        clear, boss, goal = pairs[0]
        return dict(clear=clear, boss=boss, bossWeight=50, goal=goal)


def _supports(db, sid, main, active, sockets, result, base):
    # Evaluate each addition with the existing supports and the previous
    # suggestions in order. A type added by one can invalidate another.
    selected, families = [], set()
    for node, name in zip(sockets, result["linked"]):
        resolved = _gem(db, sid, node)
        if not resolved:
            return
        key, gem = resolved
        code = gem["grantedEffectId"]
        effect = _effect(db, sid, code)
        if not effect or not effect.get("support") or not gem.get("gemFamily"):
            return
        families.add(gem["gemFamily"])
        selected.append((code, effect))
        result["gems"][name] = _requirements(key, gem, effect)
    if (base.get("disabled") or active.get("cannotBeSupported")
            or len(families) != len(selected) or len(selected) >= 5):
        return
    aliases = _aliases(db, sid)
    hero = base.get("className")
    meta = passive_meta(hero, base.get("ascendancy", ""), result["primary"]) if hero else None
    for key, gem, from_meta in _candidates(db, sid, main, meta.get("gems", []) if meta else []):
        name, code, family = gem["name"], gem["grantedEffectId"], gem["gemFamily"]
        if family in families or name in result["gems"]:
            continue
        effect = _effect(db, sid, code)
        if not effect or not effect.get("support"):
            continue
        trial = selected + [(code, effect)]
        _, checks = support_checks(active, trial, aliases)
        if not all(c["compatible"] for c in checks):
            continue
        selected = trial
        families.add(family)
        result["supports"].append(name)
        if from_meta:
            result["metaSupports"].append(name)
            result["metaSources"] = meta.get("sources", [])
        result["gems"][name] = _requirements(key, gem, effect)
        result["recommended"] = True
        if len(result["supports"]) == 3 or len(selected) == 5:
            break


def adaptive_plan(db, sid, xml: bytes, base: dict) -> dict:
    """Optional advice for a prepared export. No changes to the PoB snapshot."""
    try:
        nodes = _main_group(xml, base)
        if not 1 <= len(nodes) <= 32:
            return {}
        names = [g.get("nameSpec", "").strip() or g.get("skillId", "").strip() for g in nodes]
        if not all(0 < len(n) <= 120 for n in names):
            return {}
        resolved = _gem(db, sid, nodes[0], base.get("skillId"))
        if not resolved:
            return {}
        key, main = resolved
        if main.get("gemType") == "Support" or not main.get("Tier"):
            return {}
        # The selected PoB effect may be the shot from an ammunition gem.
        # Require a direct grant from this exact gem, not a matching name.
        code = base.get("skillId") or main["grantedEffectId"]
        if code != main["grantedEffectId"] and not db.execute("""
            SELECT 1 FROM edges WHERE sid=? AND src=? AND rel='GRANTS_SKILL' AND dst=?
        """, (sid, key, "skill:" + code)).fetchone():
            return {}
        active = _effect(db, sid, code)
        if not active or active.get("support"):
            return {}
        raw_level = nodes[0].get("level", "")
        level = int(raw_level) if raw_level.isdecimal() and len(raw_level) <= 2 else None
        ranks = []
        for rank in range(main["Tier"], main["naturalMaxLevel"] + 1):
            req = main["requirementsByLevel"].get(str(rank))
            if req and "reqLevel" in req:
                ranks.append(dict(rank=rank, level=req["reqLevel"], str=req["reqStr"],
                                  dex=req["reqDex"], int=req["reqInt"]))
        # A renamed gem may retain its previous display name in an old XML.
        # Match the original link once, but show the same canonical gem whose
        # identifiers supplied the rank requirements and recommendations.
        primary = main["name"]
        result = dict(primary=primary, level=level or None,
                      ranks=ranks, focus=_focus(main), linked=names[1:], supports=[], metaSupports=[], recommended=False,
                      gems={primary: _requirements(key, main, active)})
        if names[0] != primary:
            result["originalPrimary"] = names[0]
        _supports(db, sid, main, active, nodes[1:], result, base)
        roles = _auto_roles(db, sid, xml, base)
        if roles:
            result["roles"] = roles
        return result
    except (ET.ParseError, ValueError, KeyError, TypeError, sqlite3.Error):
        # A stale group or an incomplete historical graph must never turn a
        # successful PoB import into an error or recommend an unrelated gem.
        return {}
