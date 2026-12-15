"""Reconcile audit differences without changing the snapshots or PoB calculations.

The scope of "resolved" is the specific comparison in the record. In particular
an item-level filter is not a statement about what actually drops in game.
"""
from collections import defaultdict
from hashlib import sha256
import json
import re

from .game_items import VERSION
from .store import encode


_COINS = tuple("game_base:Metadata/Items/AssassinCoins/AssassinCoin" + n for n in ("1", "2"))
_SNARE_MOD = "game_mod:TrapImplicitSnare1"
_TEMPLATES = {
    "local_apply_snare_on_hit": "stat_descriptions",
    "base_chance_to_pierce_%": "stat_descriptions",
    "critical_strike_multiplier_+_per_enemy_pinned_in_past_8_seconds": "stat_descriptions",
    "brinerot_conduit_arcs_on_owner_strike": "passive_skill_stat_descriptions",
}
# Different revisions have different definitions even for the same passive
# hash. Only apply the two historical reviews to the exact observed inputs.
_HISTORY = {
    ("473b801a0c64ab8d735f92077334e49134c4c8c5",
     "2072c9b82ff412a6911d4f22679c12bfa7dc5f5d8c8a98f7413145e5b66ff714"): "v0.24.0",
    ("9a094f80853e72e5ca4a71530363dd5ea478dcb0",
     "a5ff46ad74623b69f4530529a7c91253b5224967aacfaf5b7b7a7fd728e760c2"): "v0.25.0",
}


def _descriptions(db, sid):
    """Look up the affirmative English templates through their exact stat IDs."""
    descriptions = {}
    for key, raw in db.execute("""
        SELECT n.id, n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.src
        WHERE e.sid=? AND e.rel='DESCRIBES_STAT' AND n.kind='stat_description'
          AND e.dst IN (SELECT value FROM json_each(?))
    """, (sid, encode(["stat:" + stat for stat in _TEMPLATES]))):
        desc = json.loads(raw)
        if len(desc["stats"]) != 1:
            continue
        stat = desc["stats"][0]
        if _TEMPLATES.get(stat) != desc["scope"]:
            continue
        for fmt in desc["formats"]:
            for rule in fmt["rules"]:
                if rule.get("limit") in ([[1, "#"]], [[1, 1]], [["#", "#"]]):
                    descriptions[stat, rule["text"]] = key
    return descriptions


def _coin_pool(db, sid):
    """Both coin bases must share one ordinary RePoE pool with default tags."""
    links = list(db.execute("""
        SELECT e.src, e.dst, n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.src
        WHERE e.sid=? AND e.rel='HAS_CRAFT_POOL' AND e.src IN (?, ?)
    """, (sid, *_COINS)))
    if (len(links) != 2 or {r[0] for r in links} != set(_COINS) or links[0][1] != links[1][1]
            or any(json.loads(r[2]).get("tags") != ["default"] for r in links)):
        return None, {}
    pool = links[0][1]
    members = {dst: (rel, json.loads(raw)) for dst, rel, raw in db.execute("""
        SELECT dst, rel, props FROM edges
        WHERE sid=? AND src=? AND rel IN ('POOL_MEMBER', 'CONDITIONAL_MEMBER')
    """, (sid, pool))}
    return pool, members


def _coin(row, left, right, pool, members):
    level = row["pob"]
    code = left.get("modId")
    if not (pool and code and row["id"] == "mod:AssassinCoin:" + code
            and row["other"] == "game_mod:" + code
            and left.get("pool") == "AssassinCoin" and right.get("domain") == "assassin_coin"
            and right.get("externalVersion") == VERSION
            and type(level) is int and level == left.get("level")
            and row["external"] == right.get("required_level") == 1
            and left.get("affix") == right.get("name") and left.get("group") == right.get("type")
            and left.get("type", "").lower() == right.get("generation_type")
            and left.get("weightKey") == ["default"] and not left.get("weightMultiplierKey")
            and left.get("weightVal") in ([0], [1]) and not right.get("generation_weights")):
        return
    weight, = left["weightVal"]
    if right.get("spawn_weights") != [{"tag": "default", "weight": weight}]:
        return
    member = members.get(row["other"])
    evidence = [pool, *_COINS]
    used = {"scope": "craft_pool", "minItemLevel": max(1, level), "weight": weight}
    if weight == 0:
        if level == 0 and not member:
            return "coin_disabled", {**used, "minItemLevel": None}, evidence
        return
    if member != ("POOL_MEMBER", {"level": 1, "type": right["generation_type"], "group": left["group"]}):
        return
    if level == 0:
        # craft_pool accepts integer ilvl 1..100. Both predicates agree on
        # every input here. Do not shift any of the positive levels by one.
        return "coin_floor", used, evidence
    if level in (75, 76, 78, 79):
        # RePoE and the PoB data disagree for a non-empty part of the domain.
        # The local filter uses PoB. Neither a drop level nor an equip level
        # can be inferred from that choice.
        return "coin_threshold", {**used, "disputedRange": [1, level - 1], "gameLevel": None}, evidence


def _blade(row, left, right):
    for hand in ("One", "Two"):
        key = f"Metadata/Items/Weapons/{hand}HandWeapons/{hand}HandSwords/StormBlade{hand}Hand"
        title = f"Energy Blade {hand} Handed"
        category = f"{hand} Hand Sword"
        if (row["id"] == "base:" + title and row["other"] == "game_base:" + key
                and left.get("baseTypeId") == right.get("baseTypeId") == key
                and row["pob"] == left.get("name") == title
                and row["external"] == right.get("name") == "Energy Blade"
                and left.get("type") == right.get("item_class") == category):
            # The common display name is not an identifier across the two bases.
            return "energy_blade", {"scope": "identity", "baseTypeId": key,
                                    "name": title, "itemClass": category, "alias": "Energy Blade"}, [row["other"]]


def _snare(row, left, right, nodes, descriptions):
    base = left.get("baseTypeId", "")
    key = "game_base:" + base
    implicit = nodes.get(_SNARE_MOD, {})
    stat = "local_apply_snare_on_hit"
    phrase = "Snares targets Hit"
    template = descriptions.get((stat, phrase))
    mod = {"family": "LocalMaimOnHit", "text": phrase,
           "stats": [{"name": stat.replace("_", " "), "scope": "Global", "value": "1 - 1"}]}
    if (row["id"] in ("base:Snare Trap", "base:Hook Trap") and template
            and base and row["other"] == "poe2db:" + base and right.get("baseTypeId") == base
            and right.get("matchedBase") == row["id"] and right.get("mods") == [mod]
            and right.get("skills") == ["Shrapnel Trap"] and row["pob"] == ["Grants Skill: Shrapnel Trap", phrase]
            and row["external"] == ["Global · local apply snare on hit · 1 - 1"]
            and nodes.get(key, {}).get("implicits") == ["TrapImplicitDisplayShrapnelTrap1", "TrapImplicitSnare1"]
            and implicit.get("groups") == [mod["family"]]
            and implicit.get("stats") == [{"id": stat, "min": 1, "max": 1}]):
        # Only the ID/value are corroborated. The card says Global but its
        # identifier starts with local_. Do not infer modifier scope from either.
        return "snare", {"scope": "implicitId", "statId": stat, "value": 1, "text": phrase,
                         "modifierScope": None, "cardScope": "Global"}, [
            key, _SNARE_MOD, template]


def _passive(row, left, right, descriptions):
    code = left.get("stringId")
    if not (code and row["id"] == "passive:" + code and row["other"] == "tree_card:" + code
            and code == right.get("id") and type(left.get("skill")) is int
            and left["skill"] == right.get("skill") and row["name"] == left.get("name") == right.get("name")
            and len(row["pob"]) >= 2 and len(row["external"]) >= 2
            and row["pob"][0] == row["external"][0] == row["name"]
            and row["pob"][1:] == left.get("stats") and row["external"][1:] == right.get("stats")
            and row["pob"][2:] == row["external"][2:]):
        return
    original, corrected = row["pob"][1], row["external"][1]
    values = {}
    if code == "AscendancyDuelist1Style2Choice3Notable2" and "within the its radius" in original:
        rule, stat = "brinerot_text", "brinerot_conduit_arcs_on_owner_strike"
        template = expected = original.replace("within the its radius", "within its radius")
    elif code == "physical34" and original.startswith("10% increased Critical Damage Bonus "):
        rule, stat = "pin_cap", "critical_strike_multiplier_+_per_enemy_pinned_in_past_8_seconds"
        template = "{0}" + original[2:] + ", up to 50%"
        expected = template.format(10)
        values = {"percentPerEnemy": 10, "capPercent": 50}
    elif code in {"projectiles23", "ranged34_", "ranged39", "ranged45", "ranged47_", "ranged9"}:
        match = re.fullmatch(r"([1-9][0-9]*)% chance to Pierce an Enemy", original)
        if not match:
            return
        rule, stat = "pierce_text", "base_chance_to_pierce_%"
        template = "{0:+d}% Surpassing chance to Pierce a target"
        expected = template.format(int(match[1]))
        values = {"percent": int(match[1])}
    else:
        return
    proof = descriptions.get((stat, template))
    if proof and expected == corrected:
        return rule, {"scope": "description", "statId": stat, "text": corrected, **values}, [proof]


def _format_change(code, pob, external):
    """Compare tokens exactly. Never strip general punctuation or brackets."""
    if pob[0] != external[0]:
        return None
    before = " ".join(pob[1:]).split()
    after = " ".join(external[1:]).split()
    if before == after:
        return "lineBreaks"
    if code in ("AscendancyHuntress2Notable1", "AscendancyHuntress2Notable5"):
        # A standalone granted skill label equal to the node's own name.
        if (pob[-1] == "Grants Skill: " + pob[0] and external[-1] == "Grants Skill: {" + pob[0] + "}"
                and " ".join(pob[1:-1]).split() == " ".join(external[1:-1]).split()):
            return "skillLabel"
    if code in ("AscendancyRanger3Notable8_1", "AscendancyRanger3Notable8_3"):
        if before[-5:] == ["Grants", "4", "Passive", "Skill", "Point"] and after == before[:-1] + ["Points"]:
            return "plural"
    if code in ("AscendancyMercenary3Notable3", "AscendancyMonk1Notable5",
                "passive_keystone_hollow_palm_technique", "passive_keystone_wildsurge_incantation"):
        prefix, *items = " ".join(external[1:]).split("•")
        # Every marked item must correspond to one complete source line.
        n = len(items)
        if (n and prefix.split() == " ".join(pob[1:-n]).split()
                and [item.split() for item in items] == [line.split() for line in pob[-n:]]):
            return "bullets"
    return None


def _archived_passive(row, left, right, revision):
    code = right.get("id")
    if not (code and row["id"] == "passive:" + code and row["other"] == "tree_card:" + code
            and type(left.get("skill")) is int and left["skill"] == right.get("skill")
            and row["pob"] == [left.get("name"), *(left.get("stats") or [])]
            and row["external"] == [right.get("name"), *(right.get("stats") or [])]):
        return
    # PoB 0.25 originally stored labels as stringId. Its graph key was joined
    # via the integer skill hash. Do not copy 0.26 descriptions backwards.
    expected = left.get("name") if revision == "v0.25.0" else code
    if left.get("stringId") != expected:
        return
    change = _format_change(code, row["pob"], row["external"])
    used = {"scope": "archivedText", "revision": revision, "source": "pob", "skill": left["skill"]}
    if change:
        return "archive_format", {**used, "format": change}, [row["id"], row["other"]]
    return "archive_difference", {**used, "gameValue": None}, [row["id"], row["other"]]


def _boss(row, left, right, nodes):
    code = row["id"].removeprefix("world_area:")
    key = "world_record:" + code
    world = nodes.get(key, {})
    unused = "[DNT-UNUSED] Dog Trader"
    if (code in ("MapInferno", "MapVaalVillage") and world.get("id") == code
            and world.get("name") == row["name"] == left.get("baseName") == right.get("name")
            and world.get("bosses") == ["Metadata/Monsters/NPC/DogTrader_"]
            and left.get("bossVarieties") == row["pob"] == [] and row["external"] == [unused]
            and right.get("bosses") == [{"name": unused, "slug": "/us/DNT-UNUSED_Dog_Trader"}]):
        return "unused_boss", {"scope": "listedEncounters", "bosses": [], "excluded": [unused]}, [
            key, "monster_variety:Metadata/Monsters/NPC/DogTrader_"]


def reconcile(db, sid, names, conflicts, discrepancies):
    """One deterministic record per raw pair, independent of UI example limits."""
    records = []
    for (field, pool, pob, external), pairs in conflicts.items():
        for key, other in pairs:
            records.append(dict(id=key, other=other, name=names[key], source="RePoE",
                                field=field, pool=pool, pob=pob, external=external))
    for raw in discrepancies:
        kind = raw["id"].partition(":")[0]
        field = {"passive": "stats", "world_area": "bosses", "base": "implicit"}.get(kind, "unknown")
        records.append(dict(raw, source="PoE2DB", field=field))
    records.sort(key=lambda r: (r["source"], r["field"], r["id"], r["other"]))
    digest = sha256(encode(records).encode()).hexdigest()
    groups = defaultdict(list)
    counts = dict(resolved=0, uncertain=0, unreviewed=0)
    if records:
        revision = db.execute("SELECT revision FROM snapshots WHERE sid=?", (sid,)).fetchone()[0]
        historical = _HISTORY.get((revision, digest))
        keys = {key for r in records for key in (r["id"], r["other"])}
        keys.update("game_base:" + k.removeprefix("poe2db:") for k in list(keys) if k.startswith("poe2db:"))
        keys.update("world_record:" + k.removeprefix("world_area:") for k in list(keys) if k.startswith("world_area:"))
        keys.add(_SNARE_MOD)
        nodes = {key: json.loads(raw) for key, raw in db.execute(
            "SELECT id, props FROM nodes WHERE sid=? AND id IN (SELECT value FROM json_each(?))",
            (sid, encode(sorted(keys))))}
        descriptions = _descriptions(db, sid)
        pool, members = _coin_pool(db, sid)
    for row in records:
        left, right = nodes.get(row["id"], {}), nodes.get(row["other"], {})
        result = None
        if row["field"] == "level" and row["pool"] == "AssassinCoin":
            result = _coin(row, left, right, pool, members)
        elif row["field"] == "name":
            result = _blade(row, left, right)
        elif row["field"] == "implicit":
            result = _snare(row, left, right, nodes, descriptions)
        elif row["field"] == "stats":
            result = (_archived_passive(row, left, right, historical) if historical
                      else _passive(row, left, right, descriptions))
        elif row["field"] == "bosses":
            result = _boss(row, left, right, nodes)
        rule, used, evidence = result or ("unknown", None, [])
        status = {"unknown": "unreviewed", "coin_threshold": "uncertain",
                  "archive_difference": "uncertain"}.get(rule, "resolved")
        row.update(status=status, rule=rule, used=used, evidence=evidence)
        counts[status] += 1
        groups[rule, status].append(row)
    summaries = [dict(rule=rule, status=status, count=len(rows),
                      examples=[{k: row[k] for k in ("id", "other", "name")} for row in rows[:4]])
                 for (rule, status), rows in sorted(groups.items())]
    return dict(total=len(records), **counts, rawDigest=digest, groups=summaries, records=records)
