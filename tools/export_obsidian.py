"""Export a portable Obsidian vault from the active PoE 2 snapshot, read only."""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poegraph.store import ROOT, REPO, connect, latest


DEST = ROOT / "var/Build-Atlas-Obsidian.zip"
START = "00 Начать здесь"
BOARD = "01 Knight и две связки.canvas"
CLASS = "class:Duelist"
KNIGHT = "ascendancy:Knight"
GUIDE = "guide:madarapoe:act2"
KINDS = {
    "class": ("01 Герой", "Класс"), "ascendancy": ("01 Герой", "Восхождение"),
    "baseline": ("01 Герой", "Базовые характеристики"), "guide": ("01 Герой", "Гайд"),
    "passive": ("02 Дерево", "Пассивка"), "option": ("02 Дерево", "Вариант"),
    "gem": ("03 Камни", "Камень"), "skill": ("04 Эффекты", "Эффект"),
    "minion": ("04 Эффекты", "Спутник"), "mechanic": ("05 Механики", "Механика"),
    "mechanic_rule": ("05 Механики", "Правило"), "mechanic_condition": ("05 Механики", "Условие"),
    "damage_type": ("05 Механики", "Тип урона"), "act": ("06 Кампания", "Акт"),
    "area": ("06 Кампания", "Зона"), "quest": ("06 Кампания", "Задание"),
    "event": ("06 Кампания", "Событие"), "boss": ("06 Кампания", "Босс"),
    "reward": ("06 Кампания", "Награда"),
}
# The first label describes the outgoing link. The second is read from the target.
RELATIONS = {
    "ASCENDS_TO": ("Восхождение", "Класс"), "STARTS_AT": ("Начало дерева", "Старт для"),
    "BASE_STATS": ("Базовые характеристики", "Класс"), "TARGETS": ("Цель гайда", "Гайд"),
    "SUGGESTS": ("Автор советует", "Гайд"), "COVERS": ("Этап", "Гайд"),
    "SUGGESTED_SUPPORT": ("Поддержка по гайду", "В гайде усиливает"),
    "HAS_PASSIVE": ("Ветка восхождения", "Восхождение"),
    "HAS_OPTION": ("Вариант на выбор", "Исходная пассивка"),
    "GRANTS_GEM_EFFECT": ("Даёт умение", "Откуда даётся"),
    "GRANTS_SKILL": ("Даёт эффект", "Камень"), "SUMMONS": ("Призывает", "Призыв"),
    "CAN_ENTER": ("Переход в стойку", "Вход через"), "CREATES": ("Создаёт", "Источник поля"),
    "MODIFIES": ("Меняет действие", "Зависит от"), "HAS_MECHANIC": ("Правило PoB", "Применяется в"),
    "CONNECTED_TO": ("Сосед по дереву", "Сосед по дереву"),
    "REQUIRES_CONDITION": ("Требуется", "Условие для"),
    "SETS_CONDITION": ("Устанавливает условие", "Устанавливается правилом"),
    "EXCLUDES_CONDITION": ("Исключает", "Исключено в"),
    "SCALES_BY": ("Масштабирование", "Масштабирует"), "GLOBAL_EFFECT": ("Область эффекта", "Действует в"),
    "GAINS_AS": ("Добавляется как", "Добавляется по правилу"),
    "GAINS_FROM": ("Добавляется от", "Основа для добавления"),
    "CONVERTS_FROM": ("Исходный урон", "Конвертируется по правилу"),
    "CONVERTS_TO": ("Результат конвертации", "Получается при конвертации"),
    "CONTAINS_AREA": ("Зона с наградой", "Акт"), "HAS_OBJECTIVE": ("Цель", "Местоположение"),
    "REWARDS": ("Награда", "Условие получения"),
}


@dataclass
class Entry:
    kind: str
    name: str
    props: dict
    source: str


@dataclass
class Slice:
    snapshot: dict
    notes: dict
    edges: dict
    distance: dict
    stats: dict


def select_graph(db):
    """Expand only typed links in the active release. Never open tracking or market files."""
    snapshot = latest(db, "1.0")
    sid = snapshot["sid"]
    selected = {CLASS, KNIGHT, GUIDE}
    cache = {}

    def node(key):
        if key not in cache:
            row = db.execute("SELECT kind,name,props,source FROM nodes WHERE sid=? AND id=?",
                             (sid, key)).fetchone()
            if not row:
                raise ValueError(f"Missing current graph entry {key}")
            kind, name, raw, source = row
            cache[key] = Entry(kind, name, json.loads(raw), source)
        return cache[key]

    def expand(keys, *rels):
        result = {target for key in list(keys)
                  for rel, target in db.execute("SELECT rel,dst FROM edges WHERE sid=? AND src=?", (sid, key))
                  if rel in rels and node(target).kind in KINDS}
        selected.update(result)
        return result

    start, = expand([CLASS], "STARTS_AT")
    expand([CLASS], "BASE_STATS")
    distance = {start: 0}
    frontier = {start}
    for depth in range(1, 9):
        near = set()
        for key in frontier:
            for (other,) in db.execute("""
                SELECT dst FROM edges WHERE sid=? AND src=? AND rel='CONNECTED_TO'
                UNION SELECT src FROM edges WHERE sid=? AND dst=? AND rel='CONNECTED_TO'
            """, (sid, key, sid, key)):
                if other not in distance and node(other).kind == "passive" and not node(other).props.get("ascendancyName"):
                    near.add(other)
        frontier = near
        distance.update(dict.fromkeys(near, depth))
    selected.update(distance)
    branch = expand([KNIGHT], "STARTS_AT", "HAS_PASSIVE")
    choices = expand(branch | set(distance), "HAS_OPTION")
    gems = expand(branch | choices, "GRANTS_GEM_EFFECT") | expand([GUIDE], "SUGGESTS")
    gems |= expand(gems, "SUGGESTED_SUPPORT")
    effects = expand(gems, "GRANTS_SKILL")
    expand(effects, "SUMMONS", "CAN_ENTER", "CREATES")
    rules = expand(effects, "HAS_MECHANIC")
    expand(rules, "REQUIRES_CONDITION", "SETS_CONDITION", "EXCLUDES_CONDITION", "SCALES_BY",
           "GLOBAL_EFFECT", "CONVERTS_FROM", "CONVERTS_TO", "GAINS_AS", "GAINS_FROM")
    act = expand([GUIDE], "COVERS")
    objectives = expand(expand(act, "CONTAINS_AREA"), "HAS_OBJECTIVE")
    expand(objectives, "REWARDS")
    edges = defaultdict(list)
    stats = defaultdict(list)
    for src in sorted(selected):
        for rel, dst, raw, source in db.execute(
                "SELECT rel,dst,props,source FROM edges WHERE sid=? AND src=? ORDER BY rel,dst,props", (sid, src)):
            if src in effects and rel in ("HAS_CONSTANT_STAT", "HAS_INDEXED_STAT", "MISSING_MECHANIC"):
                stats[src].append((rel, dst.removeprefix("stat:"), json.loads(raw)))
            if dst not in selected or rel not in RELATIONS or src == dst:
                continue
            props = json.loads(raw)
            if rel == "SUGGESTED_SUPPORT" and props.get("guide") != GUIDE:
                continue
            edges[src, rel, dst].append((props, source))
    return Slice(snapshot, {key: node(key) for key in sorted(selected)}, dict(edges), distance, stats)


def portable(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r'[\x00-\x1f<>:"/\\|?*#^\[\]%]', ' ', text)
    text = " ".join(text.split()).strip(" .") or "Узел"
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", text, re.I):
        text = "Узел " + text
    while len(unicodedata.normalize("NFD", text).encode()) > 120:
        text = text[:-1]
    return text.rstrip(" .")


def folded(text):
    return unicodedata.normalize("NFD", text).casefold()


def filenames(graph):
    titles = {}
    for key, n in graph.notes.items():
        name = n.name
        if n.kind == "guide":
            name = f"{n.props['author']} · Duelist · акт {n.props['act']}"
        elif n.kind == "reward":
            name = graph.notes[next(s for s, r, d in graph.edges if d == key and r == "REWARDS")].name
        elif n.kind == "mechanic_rule":
            fields = list(dict.fromkeys(v["field"] for v in n.props["modifiers"] if v.get("field")))
            name = " и ".join(fields[:2]) or name.replace("_", " ")
            if n.props["conversions"]:
                name = ", ".join(n.props["conversions"])
        elif n.kind == "mechanic_condition":
            name = n.props.get("var") or n.props.get("effectName") or n.props.get("effectType") or n.props["type"]
        elif n.kind == "passive" and (n.props.get("isAscendancyStart") or n.props.get("classesStart")):
            name = n.name.title() + " · старт"
        elif key == "skill:WarBannerReservationPlayer":
            name += " · резерв"
        elif key == "skill:WarBannerPlayer":
            name += " · установка"
        titles[key] = portable(name + " · " + KINDS[n.kind][1])
    counts = Counter(folded(s) for s in titles.values())
    paths = {}
    for key, title in titles.items():
        n = graph.notes[key]
        if counts[folded(title)] > 1:
            token = n.props.get("skill") or n.props.get("effectId") or hashlib.sha256(key.encode()).hexdigest()[:8]
            title += " " + str(token)
        paths[key] = KINDS[n.kind][0] + "/" + title + ".md"
    if len({folded(Path(path).stem) for path in paths.values()}) != len(paths):
        raise ValueError("Duplicate Obsidian note title")
    return paths


def clean(text):
    return str(text).replace("[", "［").replace("]", "］").replace("`", "ʼ").replace("<", "‹").replace(">", "›")


def value(x):
    return clean(json.dumps(x, ensure_ascii=False, separators=(", ", ": "))) if not isinstance(x, str) else clean(x)


def source_line(src, snapshot):
    if src.startswith("https://"):
        return f"[{src.split('/')[2]}](<{src}>)"
    match = re.fullmatch(r"([\w/.-]+\.lua)(?::(\d+))?", src)
    if match:
        anchor = "#L" + match[2] if match[2] else ""
        return f"[{src}]({REPO}/blob/{snapshot['revision']}/src/{match[1]}{anchor})"
    return f"`{clean(src)}`"


def describe(graph, key):
    n = graph.notes[key]
    p = n.props
    if n.kind == "class":
        return [f"**Базовые характеристики** · Сила {p['base_str']} · Ловкость {p['base_dex']} · Интеллект {p['base_int']}"]
    if n.kind == "baseline":
        return [p["conditions"], "", "| Уровень | Жизнь | Сила | Ловкость | Интеллект |", "|---:|---:|---:|---:|---:|",
                *[f"| {i} | {r['Life']} | {r['Str']} | {r['Dex']} | {r['Int']} |" for i, r in enumerate(p["levels"], 1)]]
    if n.kind == "guide":
        return [f"**{p['author']}** · акт {p['act']} · уровни {p['from_level']}–{p['to_level']} · обновлено {p['updated']}",
                "", "Авторские связки. Проверяй тип умения, условия эффекта и требования по уровню.", "",
                *["- **" + clean(active) + "** · " + " + ".join(map(clean, supports)) for active, *supports in p["groups"]]]
    if n.kind == "ascendancy":
        return ["Ветка восхождения Duelist. Открой Bannerlord для выбора знамени или начальный узел, чтобы пройти ветку по соседям."]
    if n.kind in ("passive", "option"):
        branch = p.get("ascendancyName") or any(
            r == "HAS_OPTION" and dst == key and graph.notes[src].props.get("ascendancyName")
            for src, r, dst in graph.edges)
        where = "Восхождение Knight" if branch else "Дерево Duelist"
        if key in graph.distance:
            where += f" · расстояние от старта в рёбрах — {graph.distance[key]}"
        if p.get("isNotable"):
            where += " · значимый узел"
        if n.kind == "option" or p.get("isMultipleChoiceVariant"):
            where += " · выбери один вариант"
        return [where, "", *["- " + clean(line) for line in p.get("stats") or []],
                "", "Технический ID · `" + str(p.get("skill", p.get("effectId"))) + "`"]
    if n.kind == "gem":
        lines = [f"**{clean(p.get('gemType','Камень'))}** · тир {p.get('Tier','—')} · максимальный уровень {p.get('naturalMaxLevel','—')}"]
        for field in ("tagString", "weaponRequirements"):
            if p.get(field):
                lines.extend(["", clean(p[field])])
        req = p.get("requirementsByLevel", {})
        if req:
            lines.extend(["", "## Требования по уровням", "", "| Камень | Герой | Сила | Ловкость | Интеллект |", "|---:|---:|---:|---:|---:|"])
            for i, row in sorted(req.items(), key=lambda pair: int(pair[0])):
                lines.append(f"| {i} | {row['reqLevel']} | {row['reqStr']} | {row['reqDex']} | {row['reqInt']} |")
        return lines
    if n.kind == "skill":
        lines = [clean(p.get("description") or "Дополнительный эффект. Параметры взяты из таблицы умения PoB.")]
        for label, field in (("Типы", "skillTypes"), ("Требования", "requireSkillTypes"),
                             ("Исключения", "excludeSkillTypes"), ("Добавляет", "addSkillTypes")):
            if p.get(field):
                types = p[field]
                if isinstance(types,dict) and all(t is True for t in types.values()):
                    types = ", ".join(sorted(types))
                lines.extend(["", f"**{label}** · `{value(types)}`"])
        stats = graph.stats[key]
        constants = [(stat, v) for r, stat, v in stats if r == "HAS_CONSTANT_STAT"]
        if constants:
            lines.extend(["", "## Постоянные значения", ""])
            for stat, v in sorted(constants, key=lambda x: (x[1].get("statSet", 0), x[1].get("index", 0))):
                lines.append(f"- {clean(v.get('label',''))} · `{stat}` · **{value(v['value'])}**")
        gaps = sorted({stat for r, stat, v in stats if r == "MISSING_MECHANIC"})
        if gaps:
            lines.extend(["", "## Границы разбора", "", f"Без сопоставленного правила PoB · {len(gaps)} ID. Отсутствие связи не доказывает отсутствие эффекта.", "",
                          *[f"- `{stat}`" for stat in gaps]])
        return lines
    if n.kind == "mechanic_rule":
        lines = ["Поле игры · `" + clean(p["stat"]) + "`",""]
        if p["conversions"]:
            lines += ["", "**Конвертация** · " + ", ".join(map(clean, p["conversions"]))]
        for mod in p["modifiers"]:
            terms = [mod.get(k) for k in ("operation", "field", "flags", "keywordFlags") if mod.get(k)]
            if "value" in mod:
                terms.append(value(mod["value"]))
            lines.append("- " + " · ".join(f"`{value(v)}`" for v in terms))
        if not p["modifiers"]:
            lines.extend(["", "В этом объявлении PoB нет распознанного модификатора."])
        return lines
    if n.kind in ("quest", "event", "boss"):
        return [clean(p["area"]) + " · акт " + str(p["act"]), "", clean(p["condition"]), "", "**Награда** · " + clean(p["reward"])]
    if n.kind == "reward":
        return [f"- {label} · {p[k]}" for k, label in (("passive_points", "Пассивные умения"),
                ("weapon_set_points", "Из них для наборов оружия"), ("ascendancy_points", "Восхождение")) if p.get(k)] or ["Условие получения указано в связанной цели."]
    if n.kind == "mechanic_condition":
        return ["Параметры фильтра PoB", "", *[f"- `{k}` · {value(v)}" for k, v in p.items()]]
    if n.kind == "minion":
        return [f"- `{k}` · {value(p[k])}" for k in ("attackRange","attackTime","baseMovementSpeed","companionReservation","skillList") if k in p]
    return [{"act": "Зоны с постоянными наградами из чеклиста второго акта.",
             "area": "Зона второго акта. Связанная цель содержит порядок получения награды.",
             "mechanic": "Условия появления и взаимодействие с умением приведены в связях.",
             "damage_type": "Этот тип урона участвует в правилах конвертации или добавления урона."}[n.kind]]


def metadata(**fields):
    return ["---", *[f"{k}: {json.dumps(v, ensure_ascii=False)}" for k,v in fields.items()], "---", ""]


def wiki(paths, key):
    return "[[" + Path(paths[key]).stem + "]]"


def notes(graph, paths):
    neighbours = defaultdict(list)
    for (s, r, d), rows in graph.edges.items():
        labels = []
        for props, source in rows:
            extra = props.get("condition") or props.get("effect") or props.get("label")
            if extra and extra not in labels:
                labels.append(extra)
        suffix = " · " + " / ".join(map(clean, labels)) if labels else ""
        if r in {"MODIFIES","CAN_ENTER","CREATES"}:
            suffix += " · " + source_line(rows[0][1], graph.snapshot)
        for i,(current,other) in enumerate(((s,d),(d,s))):
            arrow = "↔" if r=="CONNECTED_TO" else "→" if not i else "←"
            text = f"- {arrow} **{RELATIONS[r][i]}** · {wiki(paths,other)}{suffix} · `{r}`"
            neighbours[current].append((r, text))
    files = {}
    stamp = graph.snapshot
    for key, n in graph.notes.items():
        lines = metadata(type=KINDS[n.kind][1], graph_id=key, source=n.source, patch=stamp["patch"],
                         tags=["poe2/"+n.kind])
        lines += ["# " + clean(n.name), "", *describe(graph,key), "", "## Связи", "",
                  *[text for _,text in sorted(set(neighbours[key]))], "",
                  "## Источник", "", source_line(n.source,stamp)]
        files[paths[key]] = "\n".join(lines).strip()+"\n"
    intro = metadata(type="Навигация", patch=stamp["patch"], pob=stamp["pob"], revision=stamp["revision"],
                     observed=stamp["observed_utc"], digest=stamp["digest"])
    intro += ["# Knight · карта связей", "", f"Открой [[{BOARD}]] для двух связок со стрелками. Нажми на карточку, чтобы изучить её связи.", "",
              f"В срезе {len(paths)} игровых записей и {len(graph.edges)} типизированных связей. Стрелка → ведёт по исходной связи, ← возвращает к источнику, ↔ обозначает соседство на дереве.", "",
              "## С чего начать", "",
              f"- {wiki(paths,GUIDE)} · шесть групп камней для второго акта.",
              f"- {wiki(paths,KNIGHT)} · ветка восхождения и варианты знамён.",
              f"- {wiki(paths,CLASS)} · базовые характеристики и дерево в радиусе восьми связей от старта.",
              f"- {wiki(paths,'act:2')} · цели и постоянные награды.", "",
              "## Две связки", "",
              " → ".join(wiki(paths,k) for k in BANNER), "",
              " → ".join(wiki(paths,k) for k in STANCE), "",
              "## Как исследовать", "",
              "В палитре команд Obsidian выбери **Open local graph** для ближайших соседей или **Graph view** для всей сети. Поиск по `path:\"05 Механики\"` оставит правила и условия. В самом графе линии показывают соседство, точный тип связи указан в тексте карточек.", "",
              "Связки из гайда отражают выбор автора. Соседство на дереве не гарантирует доступность узла. Формулы PoB могут зависеть от условий боя и других частей сборки.", "",
              f"Снимок {stamp['observed_utc'][:10]} · PoE 2 {stamp['patch']} · [PoB {stamp['pob']}]({REPO}/tree/{stamp['revision']})."]
    files[START+".md"] = "\n".join(intro)+"\n"
    return files


BANNER = [KNIGHT, "passive:AscendancyDuelist2Notable6", "option:AscendancyDuelist2Notable6:44073",
          "gem:Metadata/Items/Gems/SkillGemCulturalBannerVaal", "skill:CulturalBannerVaalPlayer",
          "mechanic:Blood Ground", "skill:CyclonePlayer"]
STANCE = ["gem:Metadata/Items/Gems/SkillGemBloodiedBlade", "skill:ChannelledBloodiedBladePlayer",
          "mechanic:Ready Stance","skill:ChargedSlashPlayer"]


def canvas(graph, paths):
    cells, links = [], []
    def add(key,x,y,color):
        token = hashlib.sha256(key.encode()).hexdigest()[:16]
        cells.append(dict(id=token,type="file",file=paths[key],x=x*560,y=y*445,width=375,height=300,color=color))
    for key,(x,y) in zip(BANNER,[(0,0),(1,0),(2,0),(3,0),(3,1),(2,1),(1,1)]):
        add(key,x,y,"#c79348")
    add("gem:Metadata/Items/Gems/SkillGemCyclone",0,1,"#63a895")
    for x,key in enumerate(STANCE):
        add(key,x,3,"#559ac6")
    add("gem:Metadata/Items/Gems/SkillGemChargedSlash",3,4,"#63a895")
    position = {cell["file"]:cell for cell in cells}
    for s,r,d in graph.edges:
        a,b = position.get(paths[s]),position.get(paths[d])
        if not a or not b:
            continue
        side = "bottom" if a["y"] < b["y"] else "top" if a["y"]>b["y"] else "right" if a["x"]<b["x"] else "left"
        opposite = {"bottom":"top","top":"bottom","left":"right","right":"left"}
        links.append(dict(id=f"{len(links):016x}",fromNode=a["id"],toNode=b["id"],fromSide=side,
                          toSide=opposite[side],toEnd="arrow",label=RELATIONS[r][0],color=a["color"]))
    for label,y,col in (("01   Knight   ·   Знамя ваал и Cyclone",0,"#c79348"),
                        ("02   Duelist   ·   Ready Stance и Charged Slash",3,"#559ac6")):
        cells.insert(0,dict(id=hashlib.sha256(label.encode()).hexdigest()[:16],type="group",label=label,
                            x=-50,y=y*445-45,width=2155,height=835,color=col))
    return json.dumps({"nodes":cells,"edges":links},ensure_ascii=False,indent=2)+"\n"


def verify(path):
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Invalid archive checksum")
        files = archive.namelist()
        texts = {Path(p).stem:archive.read(p).decode("utf8") for p in files if p.endswith(".md")}
        if START not in texts or len({folded(k) for k in texts}) != len(files)-1:
            raise ValueError("Missing or duplicate titles")
        connected = {}
        for title, text in texts.items():
            refs = set(re.findall(r"\[\[([^\[\]\n]+)\]\]",text)) - {BOARD}
            if not refs or refs-set(texts):
                raise ValueError(f"Unresolved links in {title}")
            connected[title] = refs
        for title, refs in connected.items():
            if title != START and any(title not in connected[r] for r in refs):
                raise ValueError(f"Missing backlink for {title}")
        seen = {START}
        while any(refs-seen for title,refs in connected.items() if title in seen):
            seen |= set().union(*(connected[t] for t in seen))
        if seen != set(texts):
            raise ValueError("Disconnected vault")
        board = json.loads(archive.read(BOARD))
        cards = {c["id"] for c in board["nodes"] if c["type"]=="file"}
        if any(c["file"] not in files for c in board["nodes"] if c["type"]=="file"):
            raise ValueError("Missing Canvas file")
        if any(e["fromNode"] not in cards or e["toNode"] not in cards for e in board["edges"]):
            raise ValueError("Missing Canvas endpoint")
        return {"notes":len(texts), "pairs":sum(len(r) for t,r in connected.items() if t!=START)//2,
                "cards":len(cards), "arrows":len(board["edges"])}


def export(db, dest=DEST):
    graph = select_graph(db)
    paths = filenames(graph)
    files = notes(graph,paths)
    files[BOARD] = canvas(graph,paths)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with zipfile.ZipFile(path,"w") as archive:
            for name, text in sorted(files.items()):
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry,text.encode("utf8"),compress_type=zipfile.ZIP_DEFLATED)
        result = verify(path)
        path.replace(dest)
    finally:
        path.unlink(missing_ok=True)
    return dict(result, sid=graph.snapshot["sid"], edges=len(graph.edges),
                evidence=sum(len(rows) for rows in graph.edges.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=DEST)
    args = parser.parse_args()
    if args.out.suffix.lower()!=".zip":
        parser.error("Choose a .zip output")
    with closing(connect(readonly=True)) as db:
        print(export(db,args.out),args.out)
