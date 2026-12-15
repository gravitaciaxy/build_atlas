"""Refresh verified public EN base implicits for one or more PoB item types.

Run with Python and PowerShell installed. Examples:
  python tools/fetch_bases.py "Two Hand Sword" Ring --resume
  python tools/fetch_bases.py "Two Hand Sword" Ring --report
"""
import argparse
import base64
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from poegraph.store import connect, latest

OUTPUT = ROOT / "data/poe2db-bases.json"
DEFAULT = ["Two Hand Sword", "One Hand Sword", "Ring"]


def clean(raw):
    text = unescape(re.sub(r"<[^>]*>", "", raw))
    text = text.translate(str.maketrans("—–−", "---"))
    return " ".join(text.split())


def parse(page, code, implicit):
    ids = re.findall(r"""<div class=["']value["']>\s*(Metadata/[^<]+?)\s*</div>""", page)
    if code not in ids:
        return []
    expected = {clean(line) for line in implicit.splitlines()}
    cards = re.findall(r"""<h5 class=["']card-header["']>((?:(?!</h5>).)*)</h5>\s*<table\b[^>]*>(.*?)</table>""",
                       page, re.S)
    mods = []
    for header, table in cards:
        text = clean(header)
        if not re.search(r"""<span class=["']item_magic["']""", header) or text not in expected:
            continue
        rows = {}
        for row in re.split("<tr[^>]*>", table):
            label, sep, body = row.partition("<td>")
            if sep:
                rows[clean(label)] = body
        family = clean(rows.get("Family", ""))
        stats = []
        for li in re.findall(r"<li\b[^>]*>(.*?)</li>", rows.get("Stats", ""), re.S):
            parts = re.split(r"""<span class=["']badge bg-(?:primary|secondary)["']>""", li)
            if len(parts) not in (2, 3):
                break
            name, value = map(clean, parts[:2])
            scope = clean(parts[2]) if len(parts) == 3 else ""
            scope = scope.removesuffix(" - Unscalable Value")
            if not name or scope not in ("Local", "", "Global"):
                break
            if not re.fullmatch(r"-?\d+(?:\.\d+)?(?: - -?\d+(?:\.\d+)?)?", value):
                break
            stats.append({"name": name, "scope": scope, "value": value})
        else:
            mod = {"family": family, "text": text, "stats": stats}
            if family and stats and mod not in mods:
                mods.append(mod)
    return mods


def card_facts(page, code, name, implicit):
    """Keep the primary name, ID, granted skills and mods inside one variant tab."""
    variants = re.split(r'<div id="[^"]*" class="tab-pane\b[^"]*">', page)
    verified = []
    for tab in variants:
        ids = re.findall(r"""<div class=["']value["']>\s*(Metadata/[^<]+?)\s*</div>""", tab)
        if ids != [code]:
            continue
        header = re.search(r'<div class="itemName typeLine">\s*<span class="lc">(.*?)</span>', tab, re.S)
        if not header or clean(header[1]) != name:
            continue
        body = tab[header.end():].split('class="itemboximage"', 1)[0]
        skills = [clean(x) for x in re.findall(r'Grants Skill:[^<]*<a [^>]*>(.*?)</a>', body)]
        verified.append({"mods": parse(tab, code, implicit), "skills": skills})
    return verified[0] if len(verified) == 1 else None


def client():
    """Keep the Windows HTTP client alive, returning one response per URL."""
    shell = shutil.which("pwsh") or "powershell"
    command = """
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    while ($url = [Console]::ReadLine()) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 30 -MaximumRedirection 0
            [Console]::WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($r.Content)))
        } catch {
            $status = [int]$_.Exception.Response.StatusCode
            [Console]::WriteLine("HTTP $status")
            if ($status -ne 404) { exit 1 }
        }
    }
    """
    return subprocess.Popen([shell, "-NoProfile", "-NonInteractive", "-Command", command],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def fetch(process, url):
    process.stdin.write((url + "\n").encode("ascii"))
    process.stdin.flush()
    result = process.stdout.readline().strip()
    if not result or result.startswith(b"HTTP "):
        raise OSError(result.decode("ascii") or "No response")
    return base64.b64decode(result, validate=True).decode("utf-8-sig")


def candidates(types):
    selected = defaultdict(list)
    with closing(connect(readonly=True)) as db:
        sid = latest(db, "1.0")["sid"]
        rows = db.execute("SELECT name,props FROM nodes WHERE sid=? AND kind='base'", (sid,))
        for name, raw in rows:
            props = json.loads(raw)
            if props["type"] in types and props.get("implicit") and not props.get("hidden"):
                selected[name].append(props)
    for name in sorted(selected, key=lambda n: (
            n != "Rippled Longsword", types.index(selected[n][0]["type"]), n)):
        for variant in selected[name]:
            yield name, variant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("types", nargs="*", default=DEFAULT)
    parser.add_argument("--resume", action="store_true", help="Skip cards already in the file")
    parser.add_argument("--all", action="store_true", help="All base types with visible implicits")
    parser.add_argument("--cached", action="store_true", help="Only parse local .cache/db-*.html copies")
    parser.add_argument("--name", action="append", help="Refresh only this base (repeatable)")
    parser.add_argument("--report", action="store_true", help="List coverage and missing bases offline")
    args = parser.parse_args()
    if args.all:
        with closing(connect(readonly=True)) as db:
            args.types = [r[0] for r in db.execute(
                "SELECT name FROM nodes WHERE sid=? AND kind='item_type' ORDER BY name",
                (latest(db,"1.0")["sid"],))]
    existing = json.loads(OUTPUT.read_text("utf8")) if OUTPUT.exists() else []
    cards = {card["baseTypeId"]: card for card in existing}
    if len(existing) != len(cards):
        raise ValueError("Duplicate baseTypeId in input file")
    if args.report:
        report(args.types, cards)
        return 0
    if args.cached:
        return refresh(None, args, cards)
    with client() as process:
        return refresh(process, args, cards)


def report(types, cards):
    seen = defaultdict(int)
    missing = defaultdict(list)
    for name, base in candidates(types):
        row = cards.get(base["baseTypeId"])
        if (row and row["name"] == name
                and all(mod["text"] in base["implicit"].splitlines() for mod in row["mods"])):
            seen[base["type"]] += 1
        else:
            missing[base["type"]].append(name)
    for item_type in types:
        total = seen[item_type] + len(missing[item_type])
        print(f"{item_type}: {seen[item_type]}/{total}", ", ".join(missing[item_type]))


def save(cards):
    tmp = OUTPUT.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(list(cards.values()), file, indent=2, ensure_ascii=False)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(OUTPUT)


def refresh(process, args, cards):
    next_request = 0
    previous_url = None
    for name, base in candidates(args.types):
        if args.name and name not in args.name:
            continue
        code = base["baseTypeId"]
        if args.resume and code in cards:
            continue
        slug = quote(name.replace(" ", "_").replace("'", ""), safe="")
        url = "https://poe2db.tw/us/" + slug
        if args.cached:
            path = ROOT / ".cache" / ("db-" + slug + ".html")
            if not path.exists():
                continue
            page = path.read_text("utf-8-sig")
            observed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        elif url != previous_url:
            time.sleep(max(0, next_request - time.monotonic()))
            try:
                page = fetch(process, url)
                previous_url = url
                observed = datetime.now(timezone.utc)
            except OSError as exc:
                print(name, exc, flush=True)
                if str(exc) != "HTTP 404":
                    return 1
                continue
            finally:
                next_request = time.monotonic() + 1
        facts = card_facts(page, code, name, base["implicit"])
        if not facts or (cards.get(code,{}).get("mods") and not facts["mods"]):
            print("Skip unverified:", name, code, flush=True)
            continue
        cards[code] = {"baseTypeId": code, "name": name, "source": url,
                       "observed_utc": observed.isoformat(timespec="seconds"), **facts}
        if not args.cached:
            save(cards)
        print("Verified", name, len(facts["mods"]), flush=True)
    if args.cached:
        save(cards)
    return 0


if __name__ == "__main__":
    sys.exit(main())
