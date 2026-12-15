"""Local, opt-in cache for the original PoE 2 artwork. Never send a build or a name."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__
from .store import ROOT

INDEX = ROOT / "data/art"
CACHE = ((Path(os.environ["LOCALAPPDATA"]) / "Build Atlas")
         if getattr(sys, "frozen", False) else ROOT / "var") / "art"
_LOCK = threading.Lock()
_MAX_SIZE = 4 * 1024 * 1024


@lru_cache(maxsize=3)
def _load(name):
    return json.loads((INDEX / (name + ".json")).read_text("utf8"))


def _valid(raw, digest):
    return (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
            and hashlib.sha256(raw).hexdigest() == digest)


@lru_cache(maxsize=256)
def _local(filename):
    digest = _load("sources")[filename]["sha256"]
    try:
        with (CACHE / filename).open("rb") as stream:
            raw = stream.read(_MAX_SIZE + 1)
    except OSError:
        return None
    return raw if _valid(raw, digest) else None


def image(filename):
    # Only file names from the shipped catalogue are addressable.
    if filename in _load("sources") and re.fullmatch(r"[a-zA-Z0-9_-]+\.webp", filename):
        return _local(filename)
    return None


@lru_cache(maxsize=1)
def catalogue():
    available = {name for name in _load("sources") if image(name)}
    index = _load("display")
    result = {"complete": len(available) == len(_load("sources")),
              "classes": {key: value for key, value in index["classes"].items() if value[0] in available},
              "icons": {key: file for key, file in index["icons"].items() if file in available},
              "intro": "intro.webp" in available, "campaign": "campaign.webp" in available}
    if "skills.webp" in available:
        result.update(_load("passives"))
    return result


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _download(filename):
    if image(filename):
        return
    entry = _load("sources")[filename]
    url = urlsplit(entry["url"])
    if (url.scheme != "https" or url.netloc not in ("web.poecdn.com", "cdn.poe2db.tw")
            or not re.fullmatch(r"[a-zA-Z0-9_-]+\.webp", filename)):
        raise ValueError("Invalid game art source")
    request = Request(entry["url"], headers={
        "User-Agent": f"BuildAtlas/{__version__} (+https://github.com/gravitaciaxy/build_atlas)"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=10) as response:
            raw = response.read(_MAX_SIZE + 1)
    except (OSError, HTTPException):
        return
    if not _valid(raw, entry["sha256"]):
        return
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
        tmp.write(raw)
    Path(tmp.name).replace(CACHE / filename)


def install():
    """Fetch a fixed set of verified images on explicit request, without any account data."""
    if not _LOCK.acquire(blocking=False):
        return {"busy": True}
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(_download, _load("sources")))
        _local.cache_clear()
        catalogue.cache_clear()
        return catalogue()
    finally:
        _LOCK.release()


if __name__ == "__main__":
    print("Complete" if install().get("complete") else "Partial cache. Re-run to retry missing images.")
