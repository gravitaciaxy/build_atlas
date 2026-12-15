"""Progression from a PoB socket group and the matching graph snapshot."""

import json
import sqlite3
from xml.etree import ElementTree as ET

from .calculator import _active
from .leveling_guides import _enabled_in_set, _requirements
from .mechanics_query import support_checks
from .passive_meta import passive_meta


def _main_group(xml, base):
    root = ET.fromstring(xml)
    skills = root.find("Skills")
    weapon_set = base.get("weaponSet", 1)
    if skills is None or weapon_set not in (1, 2, 3):
        return []
    # SkillsTab.LoadSkill keeps disabled groups in the index, but moves
    # removed groups into a separate collection. Never index active_links().
    groups = [g for g in _active(skills, "SkillSet").findall("Skill") if g.get("removed") != "true"]
    index = base.get("mainGroup")
    if index is None:
        build = root.find("Build")
        index = int(build.get("mainSocketGroup", "1")) if build is not None else 1
    if not 1 <= index <= len(groups):
        return []
    group = groups[index - 1]
    if (group.get("source") or not _enabled_in_set(group, weapon_set)
            or not (group.get("active") == "true" or group.get("enabled") == "true")):
        return []
    gems = group.findall("Gem")
    if not gems or gems[0].get("enabled", "true") != "true":
        return []
    return [g for g in gems if g.get("enabled", "true") == "true"]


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
    aliases = {token: json.loads(raw).get("aliases", [token]) for token, raw in db.execute(
        "SELECT name,props FROM nodes INDEXED BY by_kind WHERE sid=? AND kind='skill_type'", (sid,))}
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
        return result
    except (ET.ParseError, ValueError, KeyError, TypeError, sqlite3.Error):
        # A stale group or an incomplete historical graph must never turn a
        # successful PoB import into an error or recommend an unrelated gem.
        return {}
