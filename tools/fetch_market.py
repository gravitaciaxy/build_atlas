"""Refresh PoE2 price snapshots using only documented poe.ninja economy endpoints."""
import argparse
from datetime import datetime
import gzip
import json
import os
from pathlib import Path
import sys
import time
import zlib
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poegraph.market_data import (API, ALL, ROOT, atomic_write, digest, normalise,
                                  overview_url, save_prices, utc)


CACHE = ROOT / ".cache" / "market"
MAX_BYTES = 16 * 1024 * 1024


def open_page(request):
    for delay in (1, 3, 8):
        time.sleep(delay)
        try:
            return urlopen(request, timeout=20)
        except HTTPError:
            raise
        except OSError:
            if delay == 8:
                raise


def fetch(url, contact, offline=False, cache=CACHE, revalidate=False):
    if not url.startswith(API):
        raise ValueError("Unexpected host")
    path = cache / (digest(url.encode()) + ".json.gz")
    old = None
    if path.exists():
        try:
            with gzip.open(path, "rb") as stream:
                cached = stream.read(2*MAX_BYTES+1)
            if len(cached) > 2*MAX_BYTES:
                raise ValueError("Oversized cache entry")
            value = json.loads(cached)
            if (not isinstance(value, dict) or value["source"] != url
                    or datetime.fromisoformat(value["observed"]).tzinfo is None
                    or not isinstance(value["sha256"], str) or len(value["sha256"]) != 64
                    or not isinstance(value["data"], (dict, list))
                    or value["etag"] is not None and not isinstance(value["etag"], str)):
                raise ValueError("Invalid cache metadata")
            old = value
        except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error):
            if offline:
                raise ValueError("Invalid cached response: " + url) from None
    now = datetime.fromisoformat(utc())
    lifetime = 600 if revalidate and old and old.get("etag") else 3600
    if offline or (old and (now - datetime.fromisoformat(old["observed"])).total_seconds() < lifetime):
        if not old:
            raise FileNotFoundError("No cached response: " + url)
        return old
    headers = {"User-Agent": f"BuildAtlas/1.0 (local PoE 2 market analysis, {contact})"}
    if old and old.get("etag"):
        headers["If-None-Match"] = old["etag"]
    try:
        with open_page(Request(url, headers=headers)) as response:
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES or not response.geturl().startswith(API):
                raise ValueError("Unexpected response from poe.ninja")
            row = {"source": url, "etag": response.headers.get("ETag"),
                   "sha256": digest(raw), "observed": utc(), "data": json.loads(raw)}
    except HTTPError as exc:
        if exc.code != 304 or not old:
            raise
        row = dict(old, observed=utc())
    atomic_write(path, gzip.compress(json.dumps(row, ensure_ascii=False).encode(), mtime=0))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", help="Exact economy league ID, default first challenge league")
    parser.add_argument("--contact", default=os.environ.get("ATLAS_CONTACT"),
                        help="Public developer contact included in User-Agent")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="Reprocess cached responses only")
    mode.add_argument("--revalidate", action="store_true",
                      help="Allow conditional ETag checks after ten minutes (default one hour)")
    args = parser.parse_args()
    if not args.offline and (not args.contact or not args.contact.isascii() or not args.contact.isprintable()):
        parser.error("Pass --contact with your public contact (ASCII) or set ATLAS_CONTACT")
    def request(url):
        return fetch(url, args.contact, args.offline, revalidate=args.revalidate)

    leagues = [l["id"] for l in request(API + "leagues")["data"]]
    league = args.league or leagues[0]
    if league not in leagues:
        parser.error("Unknown league. Available: " + ", ".join(leagues))
    print(league, flush=True)
    groups = {}
    for category in ALL:
        page = request(overview_url(league, category))
        content = page.pop("data")
        try:
            groups[category] = {**page, **normalise(category, content)}
            print(category, len(groups[category]["rows"]), page["observed"], flush=True)
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"{category}: incompatible response, no snapshot published") from exc
    path = save_prices(league, groups)
    print(sum(len(g["rows"]) for g in groups.values()), "rows saved:", path)


if __name__ == "__main__":
    main()
