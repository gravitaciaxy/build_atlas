"""One immutable public snapshot per process, plus private local references."""
from collections import Counter, defaultdict
from datetime import date
import json

from .store import ROOT


SNAPSHOT = ROOT / "data" / "passive_meta.json"
LOCAL = ROOT / "var" / "passive_meta.json"
TREE_VERSION = "1_0"
ATTRIBUTES = {"str": "Strength", "dex": "Dexterity", "int": "Intelligence"}
_INVALID = (OSError, ValueError, TypeError, KeyError, AttributeError)
_published = None


def publish(data):
    """Replace the entire version only after validation and atomic persistence."""
    global _published
    _published = data


def public_data():
    return _published if _published is not None else json.loads(SNAPSHOT.read_text("utf8"))


def observations():
    rows = json.loads((ROOT / "data/market/meta.json").read_text("utf8"))
    try:
        board = public_data().get("ladder")
        if board and all(row["observed"] < board["observed"] for row in rows
                         if row["league"] == board["league"] and row["patch"] == board["patch"]):
            rows.append(board)
    except _INVALID:
        pass
    return rows


def _key(value):
    return (value or "").strip().casefold()


def _aggregate(data, hero, ascendancy, skill):
    if data["treeVersion"] != TREE_VERSION:
        return None
    date.fromisoformat(data["date"])
    asc = _key(ascendancy)
    sample = [r for r in data["guides"]
              if _key(r["className"]) == _key(hero) and _key(r["skill"]) == _key(skill)
              and (asc in ("", "none") or _key(r["ascendancy"]) == asc)]
    if len({r["ascendancy"] for r in sample}) != 1:
        return None
    count = len(sample)
    votes = Counter()
    attributes = defaultdict(Counter)
    gems, items = Counter(), Counter()
    sources = []
    for guide in sample:
        ids = set(guide["nodes"])
        if (not ids or not all(type(n) is int and n > 0 for n in ids)
                or not 80 <= guide["level"] <= 100):
            return None
        votes.update(ids)
        for key, stat in guide["attributes"].items():
            if int(key) in ids:
                attributes[int(key)][ATTRIBUTES[stat]] += 1
        gems.update(list(dict.fromkeys(guide["gems"])))
        items.update(list(dict.fromkeys(guide["items"])))
        sources.append({k: guide[k] for k in ("author", "url", "date", "level")})
    # Require a strict majority among the trees containing this node.
    choices = {n: stat for n, stats in attributes.items() for stat, k in stats.items()
               if 2 * k > votes[n]}
    first = sample[0]
    public = any(r["url"] for r in sources)
    return {
        "className": first["className"], "ascendancy": first["ascendancy"],
        "skill": first["skill"], "count": count, "treeVersion": TREE_VERSION,
        "league": data["league"] if public else "", "sources": sources,
        "date": data["date"] if public else max(r["date"] for r in sources),
        "source": ", ".join(dict.fromkeys(r["author"] for r in sources)),
        "url": first["url"], "nodes": {n: k / count for n, k in votes.items()},
        "trees": [r["nodes"] for r in sample],
        "attributes": choices, "gems": [g for g, _ in gems.most_common(5)],
        "items": [i for i, _ in items.most_common(5)],
    }


def _include_local(data):
    """Local reference trees live outside the distributable catalogue."""
    local = json.loads(LOCAL.read_text("utf8"))
    if local["treeVersion"] != TREE_VERSION:
        return data
    known = {(g["skill"], tuple(sorted(g["nodes"]))) for g in data["guides"]}
    extra = []
    for guide in local["guides"]:
        key = (guide["skill"], tuple(sorted(guide["nodes"])))
        if key not in known:
            known.add(key)
            extra.append(dict(guide, author="PoB 2", url=""))
    return dict(data, guides=data["guides"] + extra)


def passive_meta(hero, ascendancy, skill):
    """Return exact build matches only. No network in the calculation path."""
    try:
        data = public_data()
        if LOCAL.exists():
            try:
                return _aggregate(_include_local(data), hero, ascendancy, skill)
            except _INVALID:
                pass  # A broken local file should not hide the public guides.
        return _aggregate(data, hero, ascendancy, skill)
    except _INVALID:
        return None
