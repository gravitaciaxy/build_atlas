"""Evidence coverage within a single observed graph. No global completeness score."""
from collections import defaultdict, Counter
from contextlib import closing
import json
from .store import connect, latest
from .mechanics import audit_mechanics
from .resolve_conflicts import reconcile
from .external_effects import REVISION, VERSION


class _ExternalChecks:
    """Recheck only references missing in the observed PoB data, within one sid."""

    codes = {"gem", "spectre", "minion", "equipment", "craft", "verisium", "skill"}

    def __init__(self, db, sid):
        self.db = db
        self.sid = sid
        self.effects = {}

    def _node(self, key):
        row = self.db.execute("SELECT kind, name, props FROM nodes WHERE sid=? AND id=?",
                              (self.sid, key)).fetchone()
        if not row or row[0] != key.partition(":")[0]:
            return {}
        p = json.loads(row[2])
        if p.get("externalVersion") != VERSION:
            return {}
        if key.startswith("external_") and p.get("externalRevision") != REVISION:
            return {}
        if key.startswith("game_mod:") and key != "game_mod:" + row[1]:
            return {}
        return p

    def _edges(self, key, rel):
        return [(dst, json.loads(raw)) for dst, raw in self.db.execute(
            "SELECT dst,props FROM edges WHERE sid=? AND src=? AND rel=?", (self.sid, key, rel))]

    def _effect(self, key):
        if key not in self.effects:
            p = self._node(key)
            data = p.get("data", {})
            self.effects[key] = bool(p.get("effectId") == key.removeprefix("external_effect:")
                                     and data.get("stat_sets")
                                     and (data.get("active_skill") or data.get("support_gem")))
        return self.effects[key]

    def _grants(self, key):
        p = self._node(key)
        data = p.get("data", {})
        if p.get("gameId") != key.removeprefix("external_gem:") or data.get("base_item", {}).get("id") != p["gameId"]:
            return set()
        edges = self._edges(key, "EXTERNAL_GRANTS")
        grants = set()
        for i, effect in enumerate(data.get("grants_skills", []), 1):
            target = "external_effect:" + effect
            if (target, {"index": i}) not in edges or not self._effect(target):
                return set()
            grants.add(target)
        return grants

    def references(self, code, key, p, targets):
        """Yield external node and proof result once per declared position."""
        if code in ("spectre", "minion"):
            links = self._edges(key, "EXACT_EFFECT_ID")
            for i, effect in enumerate(p["skillList"], 1):
                if "skill:" + effect not in targets[key, "USES_SKILL"]:
                    dst = "external_effect:" + effect
                    yield dst, (dst, {"index": i}) in links and self._effect(dst)
        elif code == "gem":
            gem = "external_gem:" + p.get("gameId", "")
            grants = self._grants(gem) if (gem, {}) in self._edges(key, "GEM_ID_MATCH") else set()
            links = self._edges(key, "EXACT_EFFECT_ID")
            for field, effect in p.items():
                if field != "grantedEffectId" and not field.startswith("additionalGrantedEffectId"):
                    continue
                if "skill:" + effect not in targets[key, "GRANTS_SKILL"] or effect in p.get("unresolvedGrantedEffects", []):
                    dst = "external_effect:" + effect
                    yield dst, (dst, {"field": field}) in links and dst in grants
        elif code == "equipment":
            links = self._edges(key, "EXACT_GEM_ID")
            for i, gem in enumerate(p["gameIds"], 1):
                if gem in p.get("unresolved", []):
                    dst = "external_gem:" + gem
                    yield dst, (dst, {"index": i}) in links and bool(self._grants(dst))
        elif code == "craft":
            links = self._edges(key, "ESSENCE_GAME_MOD")
            for item, mod in p["mods"].items():
                if "mod:" + mod not in targets[key, "ESSENCE_MOD"]:
                    dst = "game_mod:" + mod
                    stats = self._node(dst).get("stats", [])
                    rolls = self._edges(dst, "ROLLS_STAT")
                    yield dst, (dst, {"itemType": item}) in links and bool(stats) and all(
                        ("stat:" + stat["id"], {"position": i, "min": stat["min"], "max": stat["max"]}) in rolls
                        for i, stat in enumerate(stats, 1))
        elif code == "verisium":
            # Distinct position numbers can point to the same base. Retain
            # both positions rather than inflating the count of distinct bases.
            links = self._edges(key, "RECIPE_GAME_OUTCOME")
            for i, outcome in enumerate(p["outcomes"], 1):
                dst = "game_base:" + outcome["baseTypeId"]
                base = self._node(dst)
                yield dst, ((dst, {"position": i, "nameAgrees": True}) in links
                            and base.get("baseTypeId") == outcome["baseTypeId"]
                            and base.get("name") == outcome["name"])
        elif code == "skill":
            dst = "external_effect:" + key.removeprefix("skill:")
            if (dst, {}) in self._edges(key, "EFFECT_ID_MATCH") and self._effect(dst):
                links = self._edges(dst, "EXTERNAL_STAT")
                for i, group in enumerate(self._node(dst)["data"]["stat_sets"], 1):
                    for j, stat in enumerate(group["static"].get("stats", []), 1):
                        if not stat.get("id"):
                            continue
                        expected = {"statSet": i, "index": j, "role": "stats",
                                    **{k: stat[k] for k in ("value", "type") if k in stat}}
                        if ("stat:" + stat["id"], expected) in links:
                            # The raw "skill" check asks for at least one linked stat.
                            yield dst, True
                            yield "stat:" + stat["id"], True
                            return
            yield dst, False


def audit(db,sid, *, all_gaps=False):
    stamp = db.execute("SELECT digest,patch,pob,observed_utc FROM snapshots WHERE sid=?", (sid,)).fetchone()
    if not stamp:
        raise LookupError("Unknown observation")
    names = {}
    kinds = defaultdict(list)
    props = {}
    fields = ("base","stat_line","gem","spectre","essence","equipment_pair","minion",
              "db_card","passive","mod","verisium_recipe","atlas_map","world_area")
    for key,kind,name,raw in db.execute(
            "SELECT id,kind,name,CASE WHEN kind IN (" + ",".join("?" * len(fields)) +
            ") THEN props END FROM nodes WHERE sid=?",
            (*fields,sid)):
        names[key]=name
        kinds[kind].append(key)
        if raw:
            props[key]=json.loads(raw)
    outgoing = defaultdict(set)
    incoming = defaultdict(set)
    filter_hashes=set()
    targets = defaultdict(set)
    tree_matches = {}
    encounters = {}
    agreements = defaultdict(set)
    conflicts = defaultdict(list)
    for src,rel,dst,raw in db.execute("SELECT src,rel,dst,CASE WHEN rel IN ('TREE_IDENTITY','MOD_IDENTITY',"
                                      "'AREA_IDENTITY','BASE_IDENTITY','LEVEL_CHECK') THEN props END "
                                      "FROM edges WHERE sid=?", (sid,)):
        outgoing[rel].add(src)
        incoming[rel].add(dst)
        if rel=="HAS_TRADE_HASH" and src.startswith("filter:"):
            filter_hashes.add(dst)
        if rel in ("GRANTS_SKILL","USES_SKILL","ESSENCE_MOD","VERISIUM_OUTCOME",
                   "AREA_NAME_CANDIDATE","LISTS_BOSS","HAS_ENCOUNTER","TREE_IDENTITY",
                   "EXACT_EFFECT_ID","EXACT_GEM_ID","ESSENCE_GAME_MOD","RECIPE_GAME_OUTCOME"):
            targets[src,rel].add(dst)
        if rel == "TREE_IDENTITY":
            tree_matches[src] = json.loads(raw)
        elif raw:
            data = json.loads(raw)
            if rel=="LEVEL_CHECK" and not data["differences"]:
                agreements[rel].add(src)
            elif rel!="LEVEL_CHECK" and all(v for k,v in data.items() if k.endswith("Agrees")):
                agreements[rel].add(src)
            elif rel=="MOD_IDENTITY" and not data["levelAgrees"]:
                conflicts[("level",props[src]["pool"],data["pobLevel"],data["externalLevel"])].append((src,dst))
            elif rel=="BASE_IDENTITY" and not data["nameAgrees"]:
                conflicts[("name","",names[src],names[dst])].append((src,dst))
    checks=[]
    proofs = _ExternalChecks(db, sid)
    def check(code,group,title,keys,confirmed):
        if not keys:
            return
        missing=[key for key in keys if key not in confirmed]
        examples = []
        backed = 0
        for key in sorted(set(missing)):
            evidence, absent = [], []
            if code in proofs.codes:
                for target, ok in proofs.references(code, key, props.get(key, {}), targets):
                    (evidence if ok else absent).append(target)
            verified = bool(evidence) and not absent
            backed += int(verified)
            if all_gaps or len(examples) < 4:
                item = dict(id=key, name=names[key])
                if all_gaps:
                    item.update(externalConfirmed=verified, evidence=evidence, missing=absent)
                examples.append(item)
        checks.append(dict(code=code,group=group,title=title,total=len(keys),linked=len(keys)-len(missing),
                           gaps=len(missing),examples=examples,externalConfirmed=backed,unresolved=len(missing)-backed))

    if kinds["external_effect"]:
        section = "RePoE · ссылки на игровые данные"
        for kind, title in (("spectre","Призраки"),("minion","Приспешники"),("gem","Камни")):
            def declared(key):
                if kind=="gem":
                    return [v for k,v in props[key].items() if k=="grantedEffectId"
                            or k.startswith("additionalGrantedEffectId")]
                return props[key]["skillList"]
            rows = [k for k in kinds[kind] if declared(k)]
            check("ext_"+kind,section,title+" со всеми ID эффектов",rows,
                  {k for k in rows if all("external_effect:"+v in targets[k,"EXACT_EFFECT_ID"] for v in declared(k))})
        check("ext_pair",section,"Сочетания экипировки со всеми ID камней",kinds["equipment_pair"],
              {k for k in kinds["equipment_pair"] if all("external_gem:"+v in targets[k,"EXACT_GEM_ID"]
                                                         for v in props[k]["gameIds"])})
        check("ext_effect",section,"Эффекты PoB с таким же ID в выгрузке",kinds["skill"],outgoing["EFFECT_ID_MATCH"])
    if kinds["game_mod"]:
        section = "RePoE · предметы и крафт"
        check("ext_mod",section,"Модификаторы PoB с точным ID",kinds["mod"],outgoing["MOD_IDENTITY"])
        check("ext_base",section,"Базы PoB с точным ID",kinds["base"],outgoing["BASE_IDENTITY"])
        check("ext_rune",section,"Руны с однозначным именем без диакритики",kinds["rune"],outgoing["AUGMENT_LABEL"])
        check("ext_mod_level","Сверка источников","Совпадает требуемый уровень модификатора PoB и RePoE",
              kinds["mod"],agreements["MOD_IDENTITY"])
        check("ext_base_name","Сверка источников","Совпадают название базы и технический ID",
              kinds["base"],agreements["BASE_IDENTITY"])
        rows = [k for k in kinds["essence"] if props[k]["mods"]]
        check("ext_craft",section,"Эссенции со всеми ID модификаторов",rows,
              {k for k in rows if all("game_mod:"+v in targets[k,"ESSENCE_GAME_MOD"]
                                      for v in props[k]["mods"].values())})
        check("ext_verisium",section,"Рецепты со всеми ID исходов",kinds["verisium_recipe"],
              {k for k in kinds["verisium_recipe"] if all("game_base:"+v["baseTypeId"] in targets[k,"RECIPE_GAME_OUTCOME"]
                                                          for v in props[k]["outcomes"])})
        check("ext_levels","Сверка источников","Уровни монстров с шестью совпавшими значениями",
              kinds["monster_level"],agreements["LEVEL_CHECK"])
    if kinds["world_record"]:
        check("ext_world","Сверка источников","Зоны с совпадением ID, имени, акта и уровня",
              kinds["world_area"],agreements["AREA_IDENTITY"])
        check("ext_variety","Мир и кампания","Призраки с ID в составе групп монстров или списках боссов",
              kinds["spectre"],outgoing["VARIETY_IDENTITY"])
    check("gem", "Умения", "Камни со всеми заявленными эффектами в PoB", kinds["gem"],
          {k for k in kinds["gem"] if not props[k].get("unresolvedGrantedEffects") and
           "skill:"+props[k]["grantedEffectId"] in targets[k,"GRANTS_SKILL"] and
           all("skill:"+v in targets[k,"GRANTS_SKILL"] for f,v in props[k].items()
               if f.startswith("additionalGrantedEffectId"))})
    audit_mechanics(db,sid,check)
    check("skill", "Умения", "Эффекты с прямой ссылкой на ID характеристики",kinds["skill"],
          set().union(*(outgoing[k] for k in ("HAS_CONSTANT_STAT","HAS_INDEXED_STAT","HAS_QUALITY_STAT",
                                               "HAS_ALT_QUALITY_STAT","NOT_MINION_STAT","DECLARES_STAT_MAP"))))
    check("desc","Умения", "ID характеристик со справочным описанием",
          kinds["stat"],incoming["DESCRIBES_STAT"])
    check("unique","Предметы", "Уникальные предметы с однозначными базами", kinds["unique"],
          ((outgoing["HAS_BASE"] | outgoing["HAS_VARIANT_BASE"]) - outgoing["POSSIBLE_BASE"])
          | outgoing["VERIFIED_UNIQUE_BASE"])
    check("trade","Предметы","Модификаторы с торговым хешем", kinds["mod"], outgoing["HAS_TRADE_HASH"])
    check("hash","Предметы","Хеши с фильтром в выгрузке торговли",kinds["trade_hash"],
          filter_hashes)
    check("scale","Предметы","Строки свойств с шаблоном масштабирования PoB",
          kinds["stat_line"] if kinds["scale_rule"] else [], outgoing["SCALE_TEMPLATE"])
    check("query","Предметы","Торговые запросы с хешем в графе", kinds["trade_query"],outgoing["HAS_TRADE_HASH"])
    essences=[k for k in kinds["essence"] if props[k]["mods"]]
    check("craft","Крафт","Эссенции со всеми модификаторами в PoB",
          essences,{k for k in essences if all("mod:"+mod in targets[k,"ESSENCE_MOD"] for mod in props[k]["mods"].values())})
    check("verisium","Крафт","Рецепты с привязкой всех исходов в PoB",
          kinds["verisium_recipe"], {k for k in kinds["verisium_recipe"]
                                  if len(targets[k,"VERISIUM_OUTCOME"]) == len(props[k]["outcomes"])})
    check("equipment","Предметы","Сочетания экипировки со всеми базовыми умениями в PoB",
          kinds["equipment_pair"],{k for k in kinds["equipment_pair"] if not props[k]["unresolved"]})
    if kinds["db_card"]:
        bases=[k for k in kinds["base"] if props[k].get("implicit") and not props[k].get("hidden")]
        check("poe2db","PoE2DB","Базы со встроенным свойством и сверенным ID, без скрытых",
              bases,outgoing["VERIFIED_BASE_ID"])
        check("implicit","PoE2DB","Базы с таблицей модов и проверенным ID хотя бы одного свойства",
              [props[k]["matchedBase"] for k in kinds["db_card"] if props[k].get("matchedBase") and props[k]["mods"]],
              outgoing["VERIFIED_IMPLICIT_STAT"])
        check("card","PoE2DB","Карточки с совпадением имени и ID",kinds["db_card"],incoming["VERIFIED_BASE_ID"])
    check("tree","Пассивки","Узлы без ссылок на отсутствующие пассивки",kinds["passive"],
          {k for k in kinds["passive"] if not props[k].get("unresolvedConnections")})
    if kinds["tree_card"]:
        check("treeId","Пассивки","Узлы с подтверждением ID в дереве PoE2DB",kinds["passive"],set(tree_matches))
        check("treeText","Сверка источников","Совпадают название и строки пассивки",tree_matches,
              {k for k,v in tree_matches.items() if v["nameAgrees"] and v["linesAgree"]})
    check("atlas","Атлас","Записи каталога с единственной одноимённой зоной PoB",kinds["atlas_map"],
          {k for k in kinds["atlas_map"] if len(targets[k,"AREA_NAME_CANDIDATE"])==1})
    check("encounter","Атлас","Имена боссов из Атласа, найденные в PoB",kinds["encounter"],
          outgoing["BOSS_NAME_CANDIDATE"])
    for k in kinds["atlas_map"]:
        areas = targets[k,"AREA_NAME_CANDIDATE"]
        if len(areas) != 1:
            continue
        area = next(iter(areas))
        bosses = {names[d].strip().casefold() for d in targets[area,"LISTS_BOSS"]}
        listed = {names[d].casefold() for d in targets[k,"HAS_ENCOUNTER"]}
        if bosses or listed:
            encounters[k] = (bosses,listed)
    check("atlasBoss","Сверка источников","Совпадают списки боссов у одноимённых зон",
          encounters,{k for k,(a,b) in encounters.items() if a==b})
    check("minion","Мир и кампания","Приспешники со всеми указанными умениями",
          [k for k in kinds["minion"] if props[k].get("skillList")],
          {k for k in kinds["minion"] if all("skill:" + s in targets[k,"USES_SKILL"] for s in props[k].get("skillList",()))})
    check("area","Мир и кампания","Маршруты с точным ID зоны",kinds["route"],outgoing["FOR_WORLD_AREA"])
    check("boss","Мир и кампания","Боссы из чеклиста с совпадением имени и зоны",
          kinds["boss"],outgoing["MATCHES_BOSS_NAME"])
    check("spectre","Мир и кампания","Призраки со всеми указанными умениями в PoB",
          [k for k in kinds["spectre"] if props[k].get("skillList")],
          {k for k in kinds["spectre"] if all("skill:" + s in targets[k,"USES_SKILL"] for s in props[k].get("skillList",()))})
    check("weights","Целостность","У модов совпадает число тегов и весов", kinds["mod"],
          {k for k in kinds["mod"] if all(len(props[k].get(p+"Key",())) == len(props[k].get(p+"Val",()))
                                          for p in ("weight","weightMultiplier"))})
    for kind in ("base","passive"):
        ids = {k:props[k].get("baseTypeId" if kind=="base" else "skill") for k in kinds[kind]}
        counts = Counter(v for v in ids.values() if v is not None)
        check(kind+"Ids","Целостность","Уникальные технические ID " + ("баз" if kind=="base" else "пассивок"),
              [k for k,v in ids.items() if v is not None],{k for k,v in ids.items() if counts[v]==1})
    check("shadow","Целостность","Призраки без повторной записи ID в исходном Lua",kinds["spectre"],
          {k for k in kinds["spectre"] if not props[k].get("overwrittenDefinitionLines")})
    lines = kinds["stat_line"]
    cache = Counter(props[k]["cache"] for k in lines)
    templates = Counter(min(props[k]["templateCandidates"],2) for k in lines)
    samples = {}
    for idx in (0,1,2):
        matches = [k for k in lines if min(props[k]["templateCandidates"],2)==idx]
        samples[idx]=[{"id":k,"name":names[k]} for k in matches[:3]]
    discrepancies = []
    for k in kinds["db_card"]:
        base = props[k].get("matchedBase")
        if base and props[k]["mods"] and base not in outgoing["VERIFIED_IMPLICIT_STAT"]:
            discrepancies.append(dict(id=base, name=names[base], other=k,
                pob=props[base].get("implicit","").splitlines(),
                external=[f"{stat['scope']} · {stat['name']} · {stat['value']}"
                          for mod in props[k]["mods"] for stat in mod["stats"]]))
    for k, match in sorted(tree_matches.items()):
        if not (match["nameAgrees"] and match["linesAgree"]):
            other, = targets[k,"TREE_IDENTITY"]
            ref = json.loads(db.execute("SELECT props FROM nodes WHERE sid=? AND id=?", (sid,other)).fetchone()[0])
            discrepancies.append(dict(id=k, name=names[k], other=other,
                pob=[names[k], *(props[k].get("stats") or [])], external=[names[other],*ref["stats"]]))
    for k, (pob, external) in sorted(encounters.items()):
        if pob!=external:
            area, = targets[k,"AREA_NAME_CANDIDATE"]
            discrepancies.append(dict(id=area, name=names[k], other=k,
                pob=sorted(names[d] for d in targets[area,"LISTS_BOSS"]),
                external=sorted(names[d] for d in targets[k,"HAS_ENCOUNTER"])))
    comparisons = []
    for (field,pool,pob,external),pairs in sorted(conflicts.items()):
        examples = [dict(id=src,other=dst,name=names[src])
                    for src,dst in sorted(pairs)[:None if all_gaps else 4]]
        comparisons.append(dict(field=field,pool=pool,pob=pob,external=external,
                                count=len(pairs),examples=examples))
    reconciliation = reconcile(db, sid, names, conflicts, discrepancies)
    snares = {r["id"]: [*r["evidence"], "stat:" + r["used"]["statId"]]
              for r in reconciliation["records"] if r["rule"] == "snare"}
    for row in checks:
        if row["code"] == "implicit":
            row["externalConfirmed"] = len(snares)
            row["unresolved"] = row["gaps"] - len(snares)
            if all_gaps:
                for item in row["examples"]:
                    if item["id"] in snares:
                        item.update(externalConfirmed=True, evidence=snares[item["id"]])
    return {**dict(stamp),"checks":checks,"cache":cache,"discrepancies":discrepancies,
            "repoeDifferences":comparisons,
            "reconciliation":reconciliation,
            "templates":[dict(count=templates[i],examples=samples[i]) for i in (0,1,2)],
            "missingSpectreSkills":sum(len(props[k].get("unresolvedSkills",[])) for k in kinds["spectre"]),
            "missingGemEffects":sum(len(props[k].get("unresolvedGrantedEffects",[])) for k in kinds["gem"]),
            "sourceFiles":len(kinds["stat_scope"])}


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch",default="1.0")
    parser.add_argument("--json",action="store_true")
    parser.add_argument("--all-gaps",action="store_true",help="Include all missing IDs in JSON")
    args=parser.parse_args()
    with closing(connect(readonly=True)) as db:
        report=audit(db,latest(db,args.patch)["sid"],all_gaps=args.all_gaps)
    if args.json:
        print(json.dumps(report,ensure_ascii=False,indent=2))
    else:
        print(report["patch"],report["pob"],report["digest"])
        for item in report["checks"]:
            print(f"{item['linked']:>6} / {item['total']:<6} {item['title']}")
        result = report["reconciliation"]
        print(f"Source differences: {result['total']}, resolved in scope: {result['resolved']}, "
              f"uncertain: {result['uncertain']}, unreviewed: {result['unreviewed']}")
        print("Templates (none, single, multiple)",[r["count"] for r in report["templates"]])
