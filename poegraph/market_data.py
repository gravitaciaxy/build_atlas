"""Reproducible, league-specific economy observations. No requests at import time."""
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from urllib.parse import quote
import zlib

from .store import ROOT


MARKET = ROOT / "data" / "market"
API = "https://poe.ninja/poe2/api/economy/"
EXCHANGE = ("Currency", "Fragments", "Abyss", "UncutGems", "LineageSupportGems",
            "Essences", "SoulCores", "Idols", "Runes", "Ritual", "Expedition",
            "Delirium", "Breach", "Verisium", "Forgemarks")
STASH = ("UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks",
         "UniqueCharms", "UniqueJewels", "UniqueSanctumRelics", "UniqueTablets",
         "PrecursorTablets")
ALL = EXCHANGE + STASH


def overview_url(league, category):
    if category not in ALL:
        raise ValueError("Unknown economy category")
    endpoint = "exchange/current" if category in EXCHANGE else "stash/current/item"
    return f"{API}{endpoint}/overview?league={quote(league, safe='')}&type={category}"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(x):
    if not isinstance(x, str) or not x.strip() or len(x) > 400:
        raise ValueError("Expected text in economy data")
    return x


def number(x, *, minimum=None):
    if (type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1e20
            or (minimum is not None and x < minimum)):
        raise ValueError("Invalid economy value")
    return x


def normalise(category, data):
    """Keep distinct identities, no tooltip text, listings or character information."""
    if category not in ALL or not isinstance(data["lines"], list):
        raise ValueError("Unexpected economy category or row list")
    exchange = category in EXCHANGE
    names = {_text(r["id"]): _text(r["name"]) for r in data["items"]} if exchange else {}
    if exchange and len(names) != len(data["items"]):
        raise ValueError("Duplicate item identifiers")
    core = data["core"]
    unit = _text(core["primary"])
    rates = {k: number(v, minimum=1e-20) for k, v in core["rates"].items()}
    seen = set()
    rows = []
    for src in data["lines"]:
        value = number(src["primaryValue"], minimum=0)
        if exchange:
            key = _text(src["id"])
            row = dict(id=key, name=names[key], volume=number(src["volumePrimaryValue"], minimum=0),
                       pair=_text(src["maxVolumeCurrency"]))
        else:
            if type(src["corrupted"]) is not bool or type(src["listingCount"]) is not int or src["listingCount"] < 0:
                raise ValueError("Invalid listing count or corruption")
            row = dict(id=_text(src["itemId"]), name=_text(src["name"]),
                       base=_text(src["baseType"]), variant=src.get("variant") or "",
                       corrupted=src["corrupted"], listings=src["listingCount"])
            if row["variant"]:
                _text(row["variant"])
            key = row["id"], row["variant"], row["corrupted"]
        if key in seen:
            raise ValueError(f"Duplicate row in {category}: {key!r}")
        seen.add(key)
        spark = src.get("sparkline" if exchange else "sparkLine") or {}
        row["trend"] = [number(x) if x is not None else None for x in spark.get("data") or []]
        row["value"] = value if value > 0 else None
        rows.append(row)
    return {"unit": unit, "rates": rates, "rows": rows}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def atomic_write(dest, data):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def save_prices(league, groups, folder=MARKET):
    """Publish a complete batch at once. A repeated collection uses its old timestamp."""
    if set(groups) != set(ALL) or not groups["Currency"]["rows"]:
        raise ValueError("Incomplete price batch")
    stamp = max(g["observed"] for g in groups.values())
    if any((datetime.fromisoformat(stamp) - datetime.fromisoformat(g["observed"])).total_seconds() > 3600
           for g in groups.values()):
        raise ValueError("Price batch spans more than an hour. Refresh again later.")
    if len({g["unit"] for g in groups.values()}) != 1:
        raise ValueError("Different primary currencies in a single batch")
    snapshot = {"schema": 1, "league": _text(league), "observed": stamp, "groups": groups}
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, allow_nan=False,
                         separators=(",", ":")).encode()
    path = folder / (stamp[:19].replace(":", "") + "-" + digest(encoded) + ".json.gz")
    if not path.exists():
        atomic_write(path, gzip.compress(encoded, mtime=0))
    return path


@lru_cache(maxsize=4)
def _read(path, mtime, size):
    try:
        raw = gzip.decompress(path.read_bytes())
    except (OSError, EOFError, zlib.error):
        raise ValueError("Не удалось распаковать снимок цен.") from None
    if not path.name.endswith("-" + digest(raw) + ".json.gz"):
        raise ValueError("Нарушена контрольная сумма снимка цен.")
    snapshot = json.loads(raw)
    if snapshot["schema"] != 1 or set(snapshot["groups"]) != set(ALL):
        raise ValueError("Неподдерживаемый формат снимка цен.")
    snapshot["key"] = digest(raw)
    return snapshot


def prices(path):
    stat = path.stat()
    return _read(path, stat.st_mtime_ns, stat.st_size)
