"""Freeze public, versioned PoE2DB trees and the public Waystones directory.

Refresh manually with --fetch. Without this flag parse the local source files.
Only structured facts are stored. No scripts or image assets are evaluated.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import unquote

from tools.fetch_bases import clean, client, fetch, ROOT


def read(name, url, refresh):
    path = ROOT / ".cache" / name
    if refresh:
        path.parent.mkdir(exist_ok=True)
        with client() as worker:
            page = fetch(worker, url)
        path.write_bytes(page.encode())
        time.sleep(1)
    raw = path.read_bytes()
    return raw.decode("utf-8-sig"), {
        "source": url, "sha256": hashlib.sha256(raw).hexdigest(),
        "observed_utc": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    }


def clean_stat(line):
    return re.sub(r"\[(?:[^\[\]|]*\|)?([^\[\]]+)\]", r"\1", clean(line))


def tree(page, atlas):
    raw = json.loads(page)
    if raw["tree"] != ("Atlas" if atlas else "Default"):
        raise ValueError("Unexpected PoE2DB tree")
    result = {}
    seen = set()
    for key, node in raw["nodes"].items():
        if key == "root" or (not atlas and not node.get("id")):
            continue
        if str(node["skill"]) != key or node["id"] in seen:
            raise ValueError(f"Ambiguous tree ID {key}")
        seen.add(node["id"])
        row = dict(id=node["id"], name=clean_stat(node["name"]), stats=[clean_stat(s) for s in node["stats"]])
        if atlas:
            row.update({k: node[k] for k in ("isNotable", "isKeystone", "isMastery", "group",
                                             "orbit", "orbitIndex") if k in node})
            row["connections"] = [{"id": str(c.get("id", c.get("to"))), "orbit": c["orbit"]}
                                  for c in node["connections"]]
            row["variants"] = [{"effect": e["effect"], "stats": [clean_stat(s) for s in e["stats"]]}
                               for e in node.get("variantEffects", [])]
        result[key] = row
    if not result:
        raise ValueError("No nodes")
    return {"nodes": result, "starts": raw["nodes"]["root"]["out"] if atlas else []}


def waystones(page):
    def section(key):
        body = page.split('id="' + key + '"', 1)[1].split('<div id=', 1)[0]
        expected = int(re.search(r'<h5[^>]*>[^<]+/(\d+)', body)[1])
        if "<tbody" in body:
            rows = re.findall(r"<tr>(.*?)</tr>", body.split("<tbody", 1)[1], re.S)
        else:
            rows = body.split('<div class="col">')[1:]
        if expected != len(rows) or not rows:
            raise ValueError(f"Incomplete {key} {len(rows)}/{expected}")
        return rows

    def link(row, kind):
        return [(href, clean(name)) for href, name in re.findall(
            rf'<a class="{kind}"[^>]* href="([^"]+)">(.*?)</a>', row, re.S)]

    maps, tiers, recipes, mods = [], [], [], []
    for row in section("EndGameMaps"):
        (slug, name), = link(row, "WorldAreas")
        maps.append(dict(slug=slug, name=name,
                         bosses=[dict(slug=href, name=boss) for href, boss in link(row, "MonsterVarieties")],
                         stats=[clean(s) for s in re.findall(r'<div class="implicitMod">(.*?)</div>', row, re.S)]))
    for row in section("WaystonesItem"):
        match = re.search(r"Waystone \(Tier (\d+)\).*?Area Level:\s*(\d+)", clean(row))
        tiers.append(dict(tier=int(match[1]), level=int(match[2])))
    for row in section("MapDeviceRecipes"):
        item = re.search(r'href="([^"]+)"', row)[1]
        (_, name), = link(row, "WorldAreas")
        recipes.append(dict(item=unquote(item).replace("_", " "), slug=item, area=name,
                            level=int(re.search(r"<td>(\d+)</td>", row)[1])))
    for row in section("DesecratedWaystoneMods"):
        name, kind, stats = re.findall("<td>(.*?)</td>", row, re.S)
        mods.append(dict(name=clean(name), type=clean(kind),
                         stats=[clean(s) for s in re.split(r"<br\s*/?>", stats)]))
    return dict(maps=maps, tiers=tiers, recipes=recipes, mods=mods)


def main(refresh):
    for patch in ("0.5", "1.0"):
        archive = {"patch": patch}
        for kind in ("atlas", "passive"):
            page, source = read(f"{kind}-skill-tree-{patch}.json",
                                f"https://poe2db.tw/data/{kind}-skill-tree/{patch}/data_us.json", refresh)
            archive[kind] = {**source, **tree(page, kind == "atlas")}
        if patch == "1.0":
            page, source = read("db-Waystones.html", "https://poe2db.tw/us/Waystones", refresh)
            archive["waystones"] = {**source, **waystones(page)}
        path = ROOT / "data" / f"atlas-{patch}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(archive, ensure_ascii=False, indent=1) + "\n", "utf8", newline="\n")
        tmp.replace(path)
        print(patch, {k: len(v["nodes"]) for k, v in archive.items() if isinstance(v, dict) and "nodes" in v})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    main(parser.parse_args().fetch)
