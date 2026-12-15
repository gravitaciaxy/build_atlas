"""Reconcile audit differences without changing the snapshots or PoB calculations.

The scope of "resolved" is the specific comparison in the record. In particular
an item-level filter is not a statement about what actually drops in game.
"""
from collections import defaultdict
from hashlib import sha256
import json
import re

from .game_items import VERSION
from .reconciliation_sources import (
    ARC, COIN_LEVELS, EXPORT_RULES, OWL, PIERCE, PIN, SOURCES, SPIRIT, STARTS,
    TREE_STATS, coin_versions_match,
)
from .store import encode


_COINS = tuple("game_base:Metadata/Items/AssassinCoins/AssassinCoin" + n for n in ("1", "2"))
_SNARE_MOD = "game_mod:TrapImplicitSnare1"
_TEMPLATES = {
    "local_apply_snare_on_hit": "stat_descriptions",
    PIERCE: "stat_descriptions",
    PIN: "stat_descriptions",
    ARC: "passive_skill_stat_descriptions",
    OWL: "stat_descriptions",
    SPIRIT: "stat_descriptions",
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
    """Keep the operators of the two historical templates separately."""
    descriptions, transforms = {}, {}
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
                if stat in (OWL, SPIRIT):
                    operator, limit = ("add_one", [[2, "#"]]) if stat == OWL else ("negate", [["#", -1]])
                    if rule == {"1": {"k": operator, "v": 1}, "limit": limit, "text": rule.get("text")}:
                        transforms[stat] = (key, operator, rule["text"])
                elif rule.get("limit") in ([[1, "#"]], [[1, 1]], [["#", "#"]]):
                    descriptions[stat, rule["text"]] = key
    return descriptions, transforms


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


def _coin(row, left, right, pool, members, verified_versions):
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
        # Leave the calculator's filter intact. The proof concerns the two
        # dated catalogue entries, not eligibility on the live game server.
        used.update(disputedRange=[1, level - 1], gameLevel=None)
        if verified_versions and COIN_LEVELS.get(code) == level:
            used.update(previousLevel=COIN_LEVELS[code], catalogueLevel=right["required_level"],
                        sourceKeys=["pobCoins", "coinsPrevious", "coinsCurrent"])
            return "coin_version_change", used, evidence
        return "coin_threshold", used, evidence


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
    corrected = row["external"][1]
    change = _passive_change(code, row["pob"][1], corrected)
    if change:
        rule, stat, template, values = change
        proof = descriptions.get((stat, template))
        if proof:
            return rule, {"scope": "description", "statId": stat, "text": corrected, **values}, [proof]


def _passive_change(code, original, corrected):
    values = {}
    if code == "AscendancyDuelist1Style2Choice3Notable2" and "within the its radius" in original:
        rule, stat = "brinerot_text", ARC
        template = expected = original.replace("within the its radius", "within its radius")
    elif code == "physical34" and original.startswith("10% increased Critical Damage Bonus "):
        rule, stat = "pin_cap", PIN
        template = "{0}" + original[2:] + ", up to 50%"
        expected = template.format(10)
        values = {"percentPerEnemy": 10, "capPercent": 50}
    elif code in {"projectiles23", "ranged34_", "ranged39", "ranged45", "ranged47_", "ranged9"}:
        match = re.fullmatch(r"([1-9][0-9]*)% chance to Pierce an Enemy", original)
        if not match:
            return
        rule, stat = "pierce_text", PIERCE
        template = "{0:+d}% Surpassing chance to Pierce a target"
        expected = template.format(int(match[1]))
        values = {"percent": int(match[1])}
    else:
        return
    if expected == corrected:
        return rule, stat, template, values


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


def _archive_starts(db, sid):
    starts = defaultdict(list)
    for src, dst, raw in db.execute("""
        SELECT e.src, e.dst, n.props FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.src
        WHERE e.sid=? AND e.rel='STARTS_AT' AND n.kind='ascendancy'
    """, (sid,)):
        starts[dst].append((src, json.loads(raw).get("internalId")))
    return starts


def _archive_05(code, row, left, starts, transforms, used, evidence):
    before, after = row["pob"], row["external"]
    if code in STARTS:
        skill, internal, title, alias = STARTS[code]
        key = "ascendancy:" + title
        if (skill == left["skill"] and left.get("isAscendancyStart") is True
                and left.get("ascendancyName") == title and before == [title] and after == [alias]
                and starts.get(row["id"]) == [(key, internal)]):
            return "archive_ascendancy", {
                **used, "ascendancyId": internal, "ascendancyName": title, "startNodeName": alias,
                "referenceText": title, "sourceKeys": ["tree05", "ascendancies05"],
            }, [*evidence, key]
        return
    witness = TREE_STATS["tree05"].get(code)
    if not witness or witness[0] != left["skill"] or before[0] != after[0]:
        return
    _, stat, value = witness
    if stat not in transforms:
        return
    key, operator, template = transforms[stat]
    if stat == OWL and operator == "add_one" and value >= 2:
        # Compare the complete two-line template, including the condition.
        original = template.format(value).splitlines()
        shown = value + 1
        rule = "archive_owl_feathers"
    elif stat == SPIRIT and operator == "negate" and value <= -1:
        original = [f"{value}% increased Spirit Reservation Efficiency"]
        shown = -value
        rule = "archive_reservation"
    else:
        return
    text = " ".join(template.format(shown).splitlines())
    if before[1:] == [*original, *after[2:]] and text == after[1]:
        return rule, {
            **used, "statId": stat, "rawValue": value, "operator": operator,
            "displayValue": shown, "referenceText": text, "sourceKeys": ["tree05"],
        }, [*evidence, key]


def _archive_10(code, row, left, descriptions, used, evidence):
    """Keep the morning release separate from that evening's first 1.0 export."""
    before, after = row["pob"], row["external"]
    witness = TREE_STATS["tree10"].get(code)
    if (not witness or witness[0] != left["skill"] or before[0] != after[0]
            or min(len(before), len(after)) < 2 or before[2:] != after[2:]):
        return
    change = _passive_change(code, before[1], after[1])
    if not change:
        return
    _, stat, template, values = change
    _, expected_stat, value = witness
    source, index, exported = EXPORT_RULES[expected_stat]
    if stat != expected_stat or exported != template or exported.format(value) != after[1]:
        return
    if stat == PIERCE:
        old = "{0}% chance to Pierce an Enemy"
        proof = descriptions.get((stat, old))
        if not proof or old.format(value) != before[1]:
            return
        evidence = [*evidence, proof]
    rule = {PIERCE: "archive_pierce", PIN: "archive_pin_cap", ARC: "archive_brinerot"}[stat]
    return rule, {
        **used, **values, "statId": stat, "rawValue": value, "referenceText": after[1],
        "templateIndex": index, "sourceKeys": ["tree10", source],
    }, evidence


def _archived_passive(row, left, right, revision, starts, descriptions, transforms):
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
    evidence = [row["id"], row["other"]]
    if change:
        return "archive_format", {**used, "format": change}, evidence
    result = (_archive_05(code, row, left, starts, transforms, used, evidence) if revision == "v0.24.0"
              else _archive_10(code, row, left, descriptions, used, evidence))
    return result or ("archive_difference", {**used, "gameValue": None}, evidence)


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
        descriptions, transforms = _descriptions(db, sid)
        starts = _archive_starts(db, sid) if historical == "v0.24.0" else {}
        verified_versions = coin_versions_match(nodes)
        pool, members = _coin_pool(db, sid)
    for row in records:
        left, right = nodes.get(row["id"], {}), nodes.get(row["other"], {})
        result = None
        if row["field"] == "level" and row["pool"] == "AssassinCoin":
            result = _coin(row, left, right, pool, members, verified_versions)
        elif row["field"] == "name":
            result = _blade(row, left, right)
        elif row["field"] == "implicit":
            result = _snare(row, left, right, nodes, descriptions)
        elif row["field"] == "stats":
            result = (_archived_passive(row, left, right, historical, starts, descriptions, transforms) if historical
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
    source_keys = {k for row in records for k in (row["used"] or {}).get("sourceKeys", [])}
    sources = {key: SOURCES[key].copy() for key in sorted(source_keys)}
    return dict(total=len(records), **counts, rawDigest=digest, groups=summaries, sources=sources,
                records=records)
