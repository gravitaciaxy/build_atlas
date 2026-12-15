"""Opt-out desktop notifications for stable Build Atlas releases on GitHub."""
from contextlib import closing
from http.client import HTTPSConnection, HTTPException
import json
import re
import threading
import time

from . import __version__


LATEST = "/repos/gravitaciaxy/build_atlas/releases/latest"
# The UI polls every six hours. Leave margin for network delay and timer jitter.
CACHE_SECONDS = 5 * 60 * 60 + 55 * 60
MAX_RESPONSE = 256 * 1024


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", tag):
        raise ValueError("Expected a stable version tag")
    return tuple(map(int, tag.removeprefix("v").split(".")))


def fetch_latest():
    # Keep the host, path and headers fixed. No OAuth, cookies or character data.
    with closing(HTTPSConnection("api.github.com", timeout=5)) as connection:
        connection.request("GET", LATEST, headers={
            "User-Agent": "BuildAtlas/" + __version__,
            "Accept": "application/vnd.github+json",
        })
        response = connection.getresponse()
        if response.status == 404:
            return None
        if response.status != 200:
            raise OSError("GitHub unavailable")
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Release too large")
    release = json.loads(raw)
    if not isinstance(release, dict):
        raise ValueError("Invalid GitHub response")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        return None
    tag = release.get("tag_name")
    version_number(tag)
    return tag.removeprefix("v")


class ReleaseChecker:
    """Cache per session. A manual check never changes the saved preference."""
    def __init__(self, profile):
        self.file = profile / "updates.json"
        self.lock = threading.Lock()
        try:
            self.automatic = json.loads(self.file.read_text("utf8")) == {"automatic": True}
        except FileNotFoundError:
            self.automatic = True
        except (ValueError, OSError):
            self.automatic = False
        self.latest = None
        self.checked_at = None
        self.status = "disabled"
        self.due = 0

    def snapshot(self):
        return dict(version=__version__, latest=self.latest, status=self.status,
                    automatic=self.automatic, checkedAt=self.checked_at,
                    update=bool(self.status != "disabled" and self.latest
                                and version_number(self.latest) > version_number(__version__)))

    def check(self, manual=False):
        with self.lock:
            if not manual and (not self.automatic or time.monotonic() < self.due):
                return self.snapshot()
            try:
                self.latest = fetch_latest()
                self.status = "ok" if self.latest else "empty"
                self.checked_at = int(time.time())
                self.due = time.monotonic() + CACHE_SECONDS
            except (OSError, HTTPException, ValueError, RecursionError):
                # If offline, keep the last successful observation from this session.
                self.status = "offline"
                self.due = time.monotonic() + 300
            return self.snapshot()

    def action(self, request):
        if request == {"action": "check"}:
            return self.check(manual=True)
        if (set(request) != {"action", "value"} or request["action"] != "automatic"
                or type(request["value"]) is not bool):
            raise ValueError("Неизвестная команда проверки релизов.")
        with self.lock:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"automatic": request["value"]}), encoding="utf8")
            tmp.replace(self.file)
            self.automatic = request["value"]
            self.due = 0
            if not self.automatic:
                self.status = "disabled"
                return self.snapshot()
        return self.check()
