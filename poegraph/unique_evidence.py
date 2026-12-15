"""Resolve ambiguous PoB base names against independent, scoped PoE2DB cards."""
from collections import defaultdict
from datetime import datetime
import json
import re

from .store import ROOT


def _validate(card, name):
    slug = name.replace(" ", "_").replace("'", "")
    if (card["source"] != "https://poe2db.tw/us/" + slug
            or datetime.fromisoformat(card["observed_utc"]).tzinfo is None):
        raise ValueError(f"Invalid observation for {name}")


def _line(text):
    # Only the variable level is absent from plain PoE2DB skill labels.
    return text.replace("Grants Skill: Level (1-20) ", "Grants Skill: ")


def _implicits(lines):
    marks = [(i, int(m[1])) for i, line in enumerate(lines)
             if (m := re.fullmatch(r"Implicits: (\d+)", line))]
    if not marks:
        return []
    (start, count), = marks
    return lines[start+1:start+1+count]


def _same_base(base, row):
    return (base["name"] == row["base"] and base["baseTypeId"] == row["baseTypeId"]
            and _line(base.get("implicit", "")) == row["implicit"]
            and all(row["req"].get(k) == v for k, v in base["req"].items())
            and base.get("armour", {}).get("Evasion") == row.get("evasion"))


def _criterion(unique, candidate, card):
    if unique.get("level", card["req"]["level"]) != card["req"]["level"]:
        return None
    props = _implicits(unique["lines"])
    if props:
        if len(props) != 1 or _line(re.sub(r"^\{tags:[^}]+\}", "", props[0])) != card["implicit"]:
            return None
        if not card["implicit"] or card["implicit"] != candidate["implicit"]:
            return None
    if "evasion" in candidate:
        # Only these two observed armour cards have one unambiguous local
        # percent roll. Validate both endpoint values, level and Dexterity.
        if (candidate["req"] != card["req"] or "dex" not in candidate["req"]
                or card.get("evasionMod") not in unique["lines"]):
            return None
        roll = re.fullmatch(r"\((\d+)-(\d+)\)% increased Evasion Rating", card["evasionMod"])
        if not roll or "quality" not in card:
            return None
        endpoints = [candidate["evasion"] * (100 + card["quality"]) * (100 + int(x)) // 10000
                     for x in roll.groups()]
        if endpoints == card.get("evasion"):
            return "level+dex+evasion"
    elif props:
        return "implicit"
    return None


def _variants(g, key, props, candidates, page):
    # An obsolete multi-variant template has no current namesake. Retain
    # per-variant observations only. Never count them as a verified unique.
    for text in _implicits(props["lines"]):
        match = re.fullmatch(r"\{variant:([\d,]+)\}(.+)", text)
        if not match:
            continue
        indexes = [int(i) for i in match[1].split(",")]
        targets = [k for k, row in candidates.items() if row["implicit"] == _line(match[2])]
        if len(targets) == 1 and all(1 <= i <= len(props["variants"]) for i in indexes):
            dst = targets[0]
            g.edge(key, "VARIANT_BASE_MATCH", dst,
                   {"indices": indexes, "variants": [props["variants"][i-1] for i in indexes],
                    "implicit": text, "baseTypeId": candidates[dst]["baseTypeId"],
                    "baseSource": page["source"], "observed_utc": page["observed_utc"]},
                   g.nodes[key].source)


def import_unique_evidence(g, pages=None):
    if pages is None:
        pages = json.loads((ROOT / "data/unique-evidence.json").read_text("utf-8"))
    by_base = {}
    for page in pages:
        name, = {r["base"] for r in page["bases"]}
        _validate(page, name)
        if name in by_base:
            raise ValueError(f"Duplicate base page {name}")
        by_base[name] = page
        for item in page["uniques"]:
            _validate(item, item["name"])
            if item["base"] != name:
                raise ValueError("Unique and index disagree")
    possible = defaultdict(set)
    for src, rel, dst, _ in g.edges:
        if rel == "POSSIBLE_BASE":
            possible[src].add(dst)
    for src, ids in possible.items():
        node = g.nodes[src]
        props = json.loads(node.props)
        if len(props["baseNames"]) != 1 or len(ids) < 2:
            continue
        page = by_base.get(props["baseNames"][0])
        if not page or len(ids) != len(page["bases"]):
            continue
        candidates = {}
        for dst in ids:
            base = json.loads(g.nodes[dst].props)
            if not base.get("baseTypeId"):
                continue
            rows = [r for r in page["bases"] if _same_base(base, r)]
            if len(rows) == 1:
                candidates[dst] = rows[0]
        if len({v["baseTypeId"] for v in candidates.values()}) != len(ids):
            continue  # A missing rival must not make a surviving one look certain.
        cards = [c for c in page["uniques"] if c["name"] == node.name]
        if not cards:
            _variants(g, src, props, candidates, page)
        elif len(cards) == 1:
            card = cards[0]
            matches = [(dst, test) for dst, r in candidates.items()
                       if (test := _criterion(props, r, card))]
            if len(matches) == 1:
                dst, method = matches[0]
                g.edge(src, "VERIFIED_UNIQUE_BASE", dst,
                       {"baseTypeId": candidates[dst]["baseTypeId"], "method": method,
                        "baseSource": page["source"], "baseObserved": page["observed_utc"],
                        "baseCard": candidates[dst], "uniqueCard": card}, card["source"])
