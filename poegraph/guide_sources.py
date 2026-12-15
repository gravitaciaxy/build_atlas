"""Read public planner records without executing website code.

Downloads and their cache, host allowlist and pacing are the caller's
responsibility. A guide contributes only its shared endgame tree.
"""
from collections import defaultdict
from contextlib import closing
from datetime import date
import html
import json
import re
from xml.etree import ElementTree as ET

from .calculator import _active, _prepare
from .luautil import runtime
from .passive_meta import ATTRIBUTES, TREE_VERSION
from .store import ROOT, connect, latest


SANCTUM = "https://sanctumbuilds.com"
SANCTUM_INDEX = SANCTUM + "/sitemap.xml"
PICKER = "https://poebuilds.app"
_MAX_GUIDES = 100


def slug(value):
    return re.sub("[^a-z0-9]+", "-", value.lower().replace("'", "")).strip("-")


class Catalogue:
    """Check all allocations against the same numeric hashes PoB will use."""

    def __init__(self):
        path = ROOT / ".cache/pob/src/TreeData" / TREE_VERSION / "tree.lua"
        self.tree = runtime().execute(path.read_text("utf-8-sig"))
        self.classes = {}
        for ci, hero in self.tree.classes.items():
            for ai, asc in hero.ascendancies.items():
                self.classes[hero.name, asc.name] = (ci, ai, hero.integerId, asc.internalId)
        self.starts = defaultdict(set)
        self.edges = defaultdict(set)
        for node in self.tree.nodes.values():
            if node.classesStart:
                for hero in node.classesStart.values():
                    self.starts[hero].add(node.skill)
            if node.isAscendancyStart:
                self.starts[node.ascendancyName].add(node.skill)
            for edge in node.connections.values():
                self.edges[node.skill].add(edge.id)
                self.edges[edge.id].add(node.skill)
        with closing(connect(readonly=True)) as db:
            sid = latest(db, "1.0")["sid"]
            rows = db.execute("SELECT kind, name, json_extract(props, '$.gemType') FROM nodes "
                              "WHERE sid=? AND kind IN ('gem','base')", (sid,)).fetchall()
        self.gems = {slug(n): n for k, n, typ in rows if k == "gem" and typ == "Support"}
        self.active = {n for k, n, typ in rows if k == "gem" and typ != "Support"}
        self.bases = {n for k, n, _ in rows if k == "base"}

    def validate(self, row):
        hero, asc = row["className"], row["ascendancy"]
        if ((hero, asc) not in self.classes or row["skill"] not in self.active
                or type(row["level"]) is not int or not 80 <= row["level"] <= 100):
            raise ValueError("Unsupported class, ascendancy, main skill or level")
        date.fromisoformat(row["date"])
        ids = set(row["nodes"])
        if (len(ids) != len(row["nodes"]) or not 60 <= len(ids) <= 165
                or not all(type(n) is int and 0 < n <= 65535 and self.tree.nodes[n] for n in ids)):
            raise ValueError("Unknown, duplicated or incomplete allocation")
        if {self.tree.nodes[n].ascendancyName for n in ids} != {None, asc}:
            raise ValueError("Tree and ascendancy do not match")
        seen = self.starts[hero] | self.starts[asc]
        ids -= seen
        todo = list(seen)
        while todo:
            new = (self.edges[todo.pop()] & ids) - seen
            todo.extend(new)
            seen.update(new)
        if not ids <= seen:
            raise ValueError(f"Unreachable nodes: {sorted(ids - seen)[:5]}")
        for key, stat in row["attributes"].items():
            if int(key) not in ids or not self.tree.nodes[int(key)].isAttribute or stat not in ATTRIBUTES:
                raise ValueError("Invalid attribute choice")
        row["nodes"] = sorted(ids)
        row["gems"] = list(dict.fromkeys(g for g in row["gems"] if g in self.gems.values()))
        row["items"] = list(dict.fromkeys(i for i in row["items"] if i in self.bases))
        return row


def from_pob(catalogue, code, today):
    root = ET.fromstring(_prepare(code))
    build, spec = root.find("Build"), root.find("Tree/Spec")
    hero, asc = build.get("className"), build.get("ascendClassName")
    expected = catalogue.classes.get((hero, asc))
    fields = ("classId", "ascendClassId", "classInternalId", "ascendancyInternalId")
    if not expected or any(spec.get(k, str(v)) != str(v) for k, v in zip(fields, expected)):
        raise ValueError("Class and tree IDs do not match")
    skills = root.find("Skills")
    groups = [] if skills is None else _active(skills, "SkillSet").findall("Skill")
    index = int(build.get("mainSocketGroup", "1")) - 1
    if not 0 <= index < len(groups) or groups[index].get("enabled") == "false":
        raise ValueError("Missing or disabled main skill")
    gems = groups[index].findall("Gem")
    if not gems or gems[0].get("enabled") == "false":
        raise ValueError("Missing or disabled main gem")
    ids = {int(k) for k in spec.get("nodes").split(",") if k}
    for child in spec:
        if child.tag.startswith("WeaponSet"):
            ids.difference_update(int(k) for k in child.get("nodes", "").split(",") if k)
    attributes = {k: stat for override in spec.findall("Overrides/AttributeOverride")
                  for stat in ATTRIBUTES for k in override.get(stat + "Nodes", "").split(",")
                  if k and int(k) in ids}
    return catalogue.validate({
        "className": hero, "ascendancy": asc, "level": int(build.get("level")),
        "skill": gems[0].get("nameSpec"), "author": "PoB 2", "url": "", "date": today,
        "nodes": sorted(ids), "attributes": attributes, "items": [],
        "gems": [g.get("nameSpec") for g in gems[1:] if g.get("enabled") != "false"],
    })


def _text(markup):
    return html.unescape(" ".join(re.sub(r"<[^>]*>", " ", markup).split()))


def _sanctum_gems(page):
    # Main damage, main trap and main clear are explicit role labels.
    # Do not mistake the levelling links, a boss-only alternative or a
    # five-socket utility group for the primary skill.
    groups = []
    for label, links in re.findall(r'<strong>([^<]+)</strong><ul class="gem-list">(.*?)</ul>', page, re.S):
        cells = [_text(cell) for cell in re.findall(r"<li>(.*?)</li>", links, re.S)]
        if not cells:
            continue
        skill = cells[0].partition(" · level")[0]
        if not _text(label).startswith(skill + ":"):
            continue
        role = _text(label).partition(":")[2].strip().lower()
        if role.startswith("main "):
            supports = [c.partition(" (support)")[0] for c in cells[1:] if " (support)" in c]
            groups.append((skill, supports))
    return groups[0] if len(groups) == 1 else None


def sanctum_guide(catalogue, page, assets, key="cyclone-knight"):
    """Read the exact planner path, with no private build or account endpoints."""
    text = _text(page)
    header = re.search(r"\b(\w+) / ([A-Za-z ]+) · 1\.0 league starter\b", text)
    updated = re.search(r"\bUpdated ([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", text)
    level = re.search(r"\bpoints Level (\d+)\b", text)
    if not (header and updated and level and "1.0 tree" in text):
        raise ValueError("Expected a Sanctum 1.0 starter guide")
    main = _sanctum_gems(page)
    if main is None:
        return None
    skill, supports = main
    entry = re.search(r'"' + re.escape(key) + r'":\{order:(\[[0-9",]+\]),ascOrder:(\[[0-9",]+\]),'
                      r'attr:\{([^}]+)\}', assets)
    if not entry:
        raise ValueError("Missing Sanctum planner allocation")
    # Sanctum uses English month names regardless of the user's locale.
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(updated[1]) + 1
    body = assets[entry.end():entry.end() + 40000].partition("}]}")[0]
    final_stage = body.partition("stages:[{")[2].split("},{")[-1]
    bases = re.findall(r'(?:^|,)(?:w[12]|helmet|body|gloves|boots|belt|ring[12]|amulet):'
                       r'\["[a-z]","([^"]+)"', final_stage)
    return catalogue.validate({
        "className": header[1], "ascendancy": header[2], "skill": skill,
        "author": "Sanctum Builds", "url": SANCTUM + "/b/" + key,
        "date": date(int(updated[3]), month, int(updated[2])).isoformat(),
        "level": int(level[1]), "nodes": list(map(int, json.loads(entry[1]) + json.loads(entry[2]))),
        "attributes": dict(re.findall(r'(\d+):"(str|dex|int)"', entry[3])),
        "gems": supports, "items": bases,
    })


def discover(catalogue, fetch, *, select=lambda url: True, error=lambda url, exc: None):
    """Discover public 1.0 Sanctum starter plans, sharing a single data file."""
    index = fetch(SANCTUM_INDEX)
    keys = dict.fromkeys(re.findall(r"<loc>https://sanctumbuilds\.com/b/([a-z0-9-]{1,120})</loc>", index))
    if not keys:
        raise ValueError("Empty Sanctum guide index")
    source, assets = None, None
    for key in list(keys)[:_MAX_GUIDES]:
        url = SANCTUM + "/b/" + key
        if not select(url):
            continue
        try:
            page = fetch(url)
            if "1.0 league starter" not in _text(page):
                continue
            script = re.search(r'src="(/assets/index-[\w-]+\.js)"', page)
            if not script:
                raise ValueError("Missing public Sanctum tree data")
            if source != script[1]:
                assets = fetch(SANCTUM + script[1])
                source = script[1]
            row = sanctum_guide(catalogue, page, assets, key)
        except (OSError, ValueError, LookupError, TypeError, RecursionError) as exc:
            error(url, exc)
            continue
        if row:
            yield row



def _picker_cards(cards):
    # Public Wraeclast Build Picker listings. Bind the author to the exact
    # Maxroll planner cited by the listing; no requests to Maxroll are needed.
    for block in cards.split("\n  },"):
        card = re.search(r"\bid: '([a-z0-9-]+)', name: '([^'\n]+)', className: '([^'\n]+)', "
                         r"ascendancy: '([^'\n]+)',\s*skillIcon: '([^'\n]+)'", block)
        if not card or "patch: '1.0'" not in block or re.search("levell?ing", card[2], re.I):
            continue
        author = re.search(r"label: '([^'\n]+) · [^'\n]+', url: '(https://maxroll\.gg/poe2/planner/"
                           r"[a-z0-9]+)', type: 'Planner'", block)
        if author:
            yield card.groups(), author[1], author[2]


def _picker_main(catalogue, stage, names, title, icon):
    # Some planners give six links to ten skills. Require the active gem
    # in the actual guide title. For a duo title, the guide icon breaks ties.
    matches = {}
    picture = slug(icon.rsplit("/", 1)[-1].split(".")[0])
    for group in stage["skills"]:
        keys = [g[0] for g in group["gems"]]
        if len(keys) < 3:
            continue
        gem = names[keys[0]]
        skill = gem["name"]
        if (skill not in catalogue.active or gem.get("gone")
                or not re.search(r"\b" + re.escape(skill) + r"\b", title, re.I)):
            continue
        image = slug(gem.get("icon", "").rsplit("/", 1)[-1].split(".")[0])
        supports = [names[k]["name"] for k in keys[1:] if not names[k].get("gone")]
        matches[skill] = (supports, bool(picture) and picture in {image, slug(skill)})
    if len(matches) > 1:
        matches = {k: v for k, v in matches.items() if v[1]}
    if len(matches) == 1:
        skill, (supports, _) = next(iter(matches.items()))
        return skill, supports
    return None


def _picker_guide(catalogue, card, author, record, names):
    key, title, hero, asc, icon = card
    _, _, hero_id, asc_id = catalogue.classes[hero, asc]
    error = None
    preferred = None
    # Use one vote per guide. If the aspirational tree needs special jewels
    # to connect, try the author's previous endgame stage, never the campaign.
    for stage in reversed(record["stages"]):
        if (stage.get("level", 0) < 80 or re.search(r"campaign|levell?ing", stage["name"], re.I)):
            continue
        main = _picker_main(catalogue, stage, names, title, icon)
        if not main or (preferred and main[0] != preferred):
            continue
        preferred = main[0]
        tree = stage["tree"]
        if (tree["version"] != "poe2-1.0" or tree["classId"] != hero_id
                or hero + str(tree["ascendancyId"]) != asc_id):
            raise ValueError("Picker class or tree version does not match the guide")
        specialized = {int(n) for n in tree.get("sets", {})}
        ids = [n for n in tree["nodes"] if n not in specialized]
        # Confirmed against the zero-based choices in tree-data/poe2-1.0.json.
        attributes = {k: ("str", "dex", "int")[v] for k, v in tree.get("choices", {}).items()
                      if int(k) in ids and catalogue.tree.nodes[int(k)]
                      and catalogue.tree.nodes[int(k)].isAttribute and type(v) is int and 0 <= v < 3}
        slots = stage["gear"]["slots"]
        bases = []
        for slot in ("weapon", "offhand", "helmet", "body", "gloves", "boots", "belt", "amulet",
                     "ring-left", "ring-right"):
            if slot in slots:
                item = record["items"][slots[slot]]
                bases.append(item.get("base") or item.get("name"))
        try:
            return catalogue.validate({
                "className": hero, "ascendancy": asc, "level": stage["level"],
                "skill": main[0], "author": author + " (Wraeclast Build Picker)",
                "url": PICKER + "/builds/" + key + "/", "date": record["saved"],
                "nodes": ids, "attributes": attributes, "gems": main[1], "items": bases,
            })
        except ValueError as exc:
            error = exc
    if error:
        raise error
    return None


def discover_picker(catalogue, fetch, *, select=lambda url: True, error=lambda url, exc: None):
    """Three shared public files contain all cards and planner stages."""
    base = PICKER + "/poe2/"
    cards = fetch(base + "builds-ssf.js") + "\n" + fetch(base + "builds-trade.js")
    candidates = [c for c in list(_picker_cards(cards))[:_MAX_GUIDES]
                  if select(PICKER + "/builds/" + c[0][0] + "/")]
    if not candidates:
        return
    page = fetch(base + "planner-data.js")
    decoder = json.JSONDecoder()
    names, _ = decoder.raw_decode(page, page.index("window.poe2Gems = ") + len("window.poe2Gems = "))
    records, _ = decoder.raw_decode(page, page.index("window.poe2PlannerData = ") + len("window.poe2PlannerData = "))
    for card, author, planner in candidates:
        try:
            entry = records[card[0]]
            if entry["url"] != planner:
                raise ValueError("Unexpected planner link")
            row = _picker_guide(catalogue, card, author, entry, names)
        except (ValueError, LookupError, TypeError, AttributeError, RecursionError, OverflowError) as exc:
            error(PICKER + "/builds/" + card[0] + "/", exc)
            continue
        if row:
            yield row
