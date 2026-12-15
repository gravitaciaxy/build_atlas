"""Discover public PoE Source and 9SKY guides and read published 1.0 stages."""
from html.parser import HTMLParser
import json
import re

from .passive_meta import TREE_VERSION


_SITE = "https://poe2source.com"
# /builds is the public index. /builds/ contains private planner routes.
INDEX = _SITE + "/builds"
_NINTH = "https://ninthskygames.com"
NINTH_INDEX = _NINTH + "/en/poe2/guides/category/build"
_CHUNK = re.compile(r"<script\b[^>]*>\s*self\.__next_f\.push\(")
_INVALID = (OSError, ValueError, TypeError, LookupError, AttributeError, RuntimeError)


class _Links(HTMLParser):
    def __init__(self, site, path):
        super().__init__()
        self.site = site
        self.pattern = re.compile(rf"(?:{re.escape(site)})?({path}/[a-z0-9][a-z0-9-]{{0,149}})/?")
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            link = self.pattern.fullmatch(dict(attrs).get("href") or "")
            if link:
                self.urls[self.site + link[1]] = None


def _published(page, marker):
    """Reassemble JSON strings from the page without running its scripts."""
    decoder = json.JSONDecoder()
    chunks = []
    for match in _CHUNK.finditer(page):
        chunk, _ = decoder.raw_decode(page, match.end())
        if isinstance(chunk, list) and len(chunk) == 2 and chunk[0] == 1:
            chunks.append(chunk[1])
    stream = "".join(chunks)
    if marker not in stream:
        return None
    data, _ = decoder.raw_decode(stream, stream.index(marker))
    return data


def _stage(build, stages):
    # A single guide gets one vote. At the same level favour the tree with
    # the most shared points. Specialised nodes cannot inform a common route.
    # The top-level build.mainSkill is often a levelling gem.
    candidates = []
    for spec in build["tree"]["specs"]:
        stats = stages.get(spec["title"].strip().casefold())
        if spec["treeVersion"] != TREE_VERSION or not stats:
            continue
        level = stats.get("level")
        if type(level) is int and 80 <= level <= 100:
            common = set(spec["nodes"]).difference(spec["weaponSet1"], spec["weaponSet2"])
            candidates.append((level, len(common), spec["index"], spec, stats["mainSkill"]))
    if candidates:
        return max(candidates, key=lambda row: row[:3])


def _parse(catalogue, url, page):
    guide = _published(page, '{"build":{"name"')
    if not guide:
        raise ValueError("Missing PoE Source guide data")
    build = guide["build"]
    if guide["madeFor"] != "1.0" or build["game"] != "poe2":
        return None
    if guide["guideSlug"] != url.rsplit("/", 1)[-1]:
        raise ValueError("PoE Source guide address changed")
    stage = _stage(build, (guide.get("guideStats") or {}).get("stages", {}))
    if not stage:
        return None
    level, _, index, spec, skill = stage
    hero, asc = build["className"], build["ascendClassName"]
    # The site uses the game class ID, not the PoB array index.
    _, asc_id, hero_id, _ = catalogue.classes[hero, asc]
    if (spec["classId"], spec["ascendClassId"]) != (hero_id, asc_id):
        raise ValueError("PoE Source tree and class disagree")
    if not guide["subtitle"].startswith("by ") or not guide["subtitle"][3:].strip():
        raise ValueError("Missing PoE Source author")

    def matches(group):
        return group["id"] == str(index) and group["title"] == spec["title"]

    links, = filter(matches, build["skills"]["skillSets"])
    main, = [g for g in links["groups"] if g["isMain"] and g["enabled"]]
    gem, *supports = main["gems"]
    if not gem["enabled"] or gem["name"] != skill or main["activeGemIndex"] != 1:
        raise ValueError("PoE Source main skill and stage disagree")
    gear = build["gear"]
    items = next((s["items"] for s in gear["itemSets"] if matches(s)), [])
    if isinstance(items, str) and gear["activeItemSetId"] == str(index):
        # The active set can be a reference to the already emitted gear list.
        items = gear["items"] if items.endswith(":build:gear:items") else []

    weapon = set(spec["weaponSet1"]) | set(spec["weaponSet2"])
    attributes = {}
    for stat, keys in spec["attributeChoices"].items():
        if stat not in ("strength", "dexterity", "intelligence"):
            raise ValueError("Unknown PoE Source attribute")
        for node in keys:
            if node in weapon:
                continue
            if str(node) in attributes:
                raise ValueError("Duplicate attribute choice")
            attributes[str(node)] = stat[:3]
    return catalogue.validate({
        "className": hero, "ascendancy": asc, "level": level, "skill": skill,
        "author": guide["subtitle"][3:].strip() + " (PoE Source)",
        "url": url, "date": guide["savedAt"],
        "nodes": [n for n in spec["nodes"] if n not in weapon], "attributes": attributes,
        "gems": [g["name"] for g in supports if g["enabled"]],
        "items": [g["baseType"] for g in items if isinstance(g, dict)
                  and g.get("baseType") and not g["slot"].endswith(" Swap")],
    })


def _read(catalogue, fetch, select, error, index, links, parse):
    # An unavailable index is a provider failure, distinct from a single
    # malformed build. The caller retains the last verified snapshot.
    links.feed(fetch(index))
    links.close()
    if not links.urls:
        raise ValueError("No public guide links")
    seen = set()
    for url in sorted(links.urls, key=lambda u: "endgame" not in u)[:100]:
        if not select(url):
            continue
        try:
            row = parse(catalogue, url, fetch(url))
        except _INVALID as exc:
            error(url, exc)
            continue
        if row:
            key = row["skill"], tuple(row["nodes"])
            if key not in seen:
                seen.add(key)
                yield row


def discover(catalogue, fetch, *, select=lambda url: True, error=lambda url, exc: None):
    """Yield one validated endgame allocation per distinct PoE Source guide."""
    yield from _read(catalogue, fetch, select, error, INDEX,
                     _Links(_SITE, "/build-guides"), _parse)


_WEAPON = re.compile(r"(?:(.+) · )?Weapon set ([12])(?: · (.+)| \(.*\))?")


def _ninth_final(variants):
    """Keep only nodes shared by both weapon sets of the *same* final stage."""
    last = variants[-1]
    split = _WEAPON.fullmatch(last["name"])
    if not split:
        if "weapon set" in last["name"].casefold():
            return None
        return last["pob"], last["pob"]["nodes"], None
    pair = {}
    for v in variants:
        match = _WEAPON.fullmatch(v["name"])
        if match and match[1] == split[1]:
            if match[2] in pair:
                return None
            pair[match[2]] = (v["pob"], match[3])
    if len(pair) != 2:
        return None
    primary, label = pair["1"]
    secondary, other_label = pair["2"]
    fields = ("treeVersion", "className", "ascendancy", "level", "classId", "ascendClassId")
    if any(primary[k] != secondary[k] for k in fields):
        raise ValueError("9SKY weapon sets do not match")
    second = set(secondary["nodes"])
    nodes = [n for n in primary["nodes"] if n in second]

    def marked(build):
        return [g["gems"][0]["name"] for g in build["skills"] if g["enabled"] and g["main"]]

    first_skill, second_skill = marked(primary), marked(secondary)
    if first_skill and second_skill and first_skill != second_skill:
        return None
    if second_skill and not first_skill:
        return secondary, nodes, other_label
    return primary, nodes, label


def _ninth(catalogue, url, page):
    # The build category also includes articles without a planner and old
    # guides updated for the release without changing the underlying tree.
    data = _published(page, '{"variants":[{"name":')
    if not data:
        return None
    final = _ninth_final(data["variants"])
    if not final:
        return None
    build, nodes, label = final
    level = build["level"]
    if build["treeVersion"] != TREE_VERSION or type(level) is not int or not 80 <= level <= 100:
        return None
    hero, asc = build["className"], build["ascendancy"]
    _, asc_id, hero_id, _ = catalogue.classes[hero, asc]
    if (build["classId"], build["ascendClassId"]) != (hero_id, asc_id):
        raise ValueError("9SKY tree and class disagree")
    groups = [g for g in build["skills"] if g["enabled"] and g["gems"]
              and g["gems"][0]["enabled"] and not g["gems"][0]["support"]]
    main = [g for g in groups if g["main"]]
    # Some layouts have no main flag. Only accept an explicit first-set
    # skill also featured by name in the article. Never guess by link count.
    if not main and label and url.rsplit("/", 1)[-1].startswith(label.lower().replace(" ", "-") + "-"):
        main = [g for g in groups if g["gems"][0]["name"] == label]
    if len(main) != 1:
        return None
    gem, *links = main[0]["gems"]
    modified = re.search(r'"dateModified":"(\d{4}-\d\d-\d\d)', page)
    if not modified:
        raise ValueError("Missing 9SKY article date")
    return catalogue.validate({
        "className": hero, "ascendancy": asc, "level": level, "skill": gem["name"],
        "author": "9SKY", "url": url, "date": modified[1],
        "nodes": [int(n) for n in nodes], "attributes": {},
        "gems": [g["name"] for g in links if g["enabled"] and g["support"]],
        "items": [g["item"]["base"] for g in build["slots"] if g.get("item")
                  and not g["slot"].endswith(" Swap")],
    })


def discover_ninth(catalogue, fetch, *, select=lambda url: True, error=lambda url, exc: None):
    """Read 9SKY article planners separately from the PoE Source catalogue."""
    yield from _read(catalogue, fetch, select, error, NINTH_INDEX,
                     _Links(_NINTH, "/en/poe2/guides"), _ninth)
