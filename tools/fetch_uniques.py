"""Observe PoE2DB's ambiguous bases and the individual unique cards listed there."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.fetch_bases import clean, client, fetch

BASES = ("Two-Stone_Ring", "Shrine_Sceptre", "Ornate_Buckler", "Studded_Boots")
ORIGIN = "https://poe2db.tw/us/"
OUTPUT = ROOT / "data/unique-evidence.json"


def _card(html, unique):
    header = r'<div class="itemName typeLine">\s*<span class="lc">([^<]+)</span>'
    if unique:
        header = r'<div class="itemName">\s*<span class="lc">([^<]+)</span>\s*</div>\s*' + header
    item = re.search(header, html)
    if not item:
        raise ValueError("Missing card header")
    body, sep, _ = html[item.end():].partition('class="itemboximage"')
    if not sep or 'class="itemName' in body:
        raise ValueError("Ambiguous card")
    properties = [clean(v) for v in re.findall(r'<div class="property">(.*?)</div>', body, re.S)]
    implicit = [clean(v) for v in re.findall(r'<div class="implicitMod">(.*?)</div>', body, re.S)]
    requirements, = [clean(v) for v in re.findall(r'<div class="requirements">(.*?)</div>', body, re.S)]
    level = re.search(r"\bLevel (\d+)", requirements)
    if not level or len(implicit) > 1:
        raise ValueError("Unknown requirement or implicit format")
    req = {"level": int(level[1])}
    req.update({stat.lower(): int(value) for value, stat in re.findall(r"(\d+) (Str|Dex|Int)", requirements)})
    result = {"base": clean(item[2 if unique else 1]), "req": req, "implicit": next(iter(implicit), "")}
    if unique:
        result["name"] = clean(item[1])
    for text in properties:
        if m := re.fullmatch(r"Evasion Rating: (\d+)", text):
            result["evasion"] = int(m[1])
        elif m := re.fullmatch(r"Evasion Rating: \((\d+)-(\d+)\)", text):
            result["evasion"] = [int(m[1]), int(m[2])]
        elif m := re.fullmatch(r"Quality: \+(\d+)%", text):
            result["quality"] = int(m[1])
    if unique and "evasion" in result:
        mods = [clean(v) for v in re.findall(r'<div class="explicitMod">(.*?)</div>', body, re.S)]
        result["evasionMod"], = [m for m in mods if m.endswith("% increased Evasion Rating")]
    return result


def base_page(page):
    tabs = re.split(r'<div id="([^"]*)" class="tab-pane\b[^"]*">', page)
    rows, links = [], []
    for tab, body in zip(tabs[1::2], tabs[2::2], strict=True):
        if tab == "Unique":
            links.extend(re.findall(
                r'<a class="UniqueItem" [^>]*href="/us/([\w-]+)"><span class="uniqueName">([^<]+)</span>'
                r'\s*<span class="uniqueTypeLine">([^<]+)</span>', body))
        ids = re.findall(r'<div class="value">\s*(Metadata/Items/[^<]+?)\s*</div>', body)
        if ids:
            code, = ids
            if not tab.endswith(code.rsplit("/", 1)[-1]):
                raise ValueError("Mismatched base tab")
            rows.append({**_card(body, False), "baseTypeId": code})
    if not links or len(rows) < 2:
        raise ValueError("Missing unique list or base variants")
    return rows, links


def _read(slug, process):
    if not re.fullmatch(r"[\w-]+", slug, re.ASCII):
        raise ValueError("Invalid card URL")
    cache = ROOT / ".cache"
    path = cache / f"unique-{slug}.html"
    if process:
        time.sleep(0.7)
        page = fetch(process, ORIGIN + slug)
        cache.mkdir(exist_ok=True)
        path.write_text(page, encoding="utf-8")
    elif not path.exists():
        path = cache / f"db-{slug}.html"
    observed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    return path.read_text("utf-8-sig"), {"source": ORIGIN + slug, "observed_utc": observed}


def refresh(process=None):
    records = []
    for slug in BASES:
        page, source = _read(slug, process)
        bases, links = base_page(page)
        cards = []
        for ref, name, base in links:
            page, stamp = _read(ref, process)
            item = _card(page, True)
            if (item["name"], item["base"]) != (clean(name), clean(base)):
                raise ValueError("Detail and index disagree")
            cards.append({**stamp, **item})
        print(slug, len(bases), len(cards))
        records.append({**source, "bases": bases, "uniques": cards})
    if OUTPUT.exists():
        def ids(data):
            return {item["source"] for block in data for item in block["uniques"]}
        if not ids(json.loads(OUTPUT.read_text("utf-8"))) <= ids(records):
            raise ValueError("Missing a previously observed unique")
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")
    tmp.replace(OUTPUT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    if parser.parse_args().cached:
        refresh()
    else:
        with client() as process:
            refresh(process)
