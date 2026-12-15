"""Scheduled, anonymous reads of public PoE 2 reference data."""
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
import logging
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from . import __version__, editorial_guides, extra_guides, guide_sources, league_meta, passive_meta
from .adaptive import _focus
from .leveling_guides import _requirements, gem_catalogue
from .market import DEFAULT_LEAGUE
from .market_data import atomic_write
from .store import connect, latest


INTERVAL = 6 * 3600
MAX_PAGE = 5 * 1024 * 1024
MAX_GUIDES = 600
_BAD = (OSError, ValueError, LookupError, TypeError, RecursionError, AttributeError, RuntimeError)
_LOG = logging.getLogger(__name__)
_HOSTS = {
    "metabot.gg": r"/en/path-of-exile-2/(?:meta|builds(?:/[a-z0-9-]{1,90})?)",
    "poe2source.com": r"/(?:builds|build-guides/[a-z0-9-]{1,150})",
    "sanctumbuilds.com": r"/(?:sitemap\.xml|b/[a-z0-9-]{1,120}|assets/index-[\w-]{1,80}\.js)",
    "poebuilds.app": r"/poe2/(?:planner-data|builds-ssf|builds-trade)\.js",
    "ninthskygames.com": r"/en/poe2/guides/(?:category/build|[a-z0-9-]{1,180})",
}


def _encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode()


def _allowed(url):
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.netloc in _HOSTS and not parts.query
            and not parts.fragment and re.fullmatch(_HOSTS[parts.netloc], parts.path, re.ASCII))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Reader:
    """Fixed public paths, no credentials or user-controlled remote URLs."""
    def __init__(self, cancel=None):
        self.client = build_opener(_NoRedirect())
        self.cancel = cancel or threading.Event()
        self.last = {}
        self.blocked = set()
        self.requests = 0

    def __call__(self, url):
        if not _allowed(url):
            raise ValueError("Unexpected public data URL")
        host = urlsplit(url).netloc
        if self.requests >= 125 or host in self.blocked:
            raise OSError("Remote source paused")
        delay = self.last.get(host, 0) + 1.1 - time.monotonic()
        if self.cancel.wait(max(0, delay)):
            raise OSError("Cancelled")
        self.requests += 1
        request = Request(url, headers={"User-Agent": "BuildAtlas/" + __version__ + " (PoE 2 guide updates)"})
        try:
            with self.client.open(request, timeout=10) as response:
                body = response.read(MAX_PAGE + 1)
        except HTTPError as exc:
            if exc.code in (403, 429) or exc.code >= 500:
                self.blocked.add(host)
            exc.close()
            raise
        except OSError:
            self.blocked.add(host)
            raise
        finally:
            self.last[host] = time.monotonic()
        if len(body) > MAX_PAGE:
            raise ValueError("Oversized data")
        return body.decode("utf-8-sig")


def _fresh_board(row, previous):
    if (row["league"] != DEFAULT_LEAGUE or row["patch"] != "1.0"
            or row["publisher"] != "MetaBot.GG" or row["source"] != league_meta.SOURCE
            or type(row["sample"]) is not int or row["sample"] < 1
            or not isinstance(row["shares"], dict) or not row["shares"]
            or not all(type(v) in (float, int) and 0 < v <= 100 for v in row["shares"].values())
            or sum(row["shares"].values()) > 100.1):
        raise ValueError("Invalid league report")
    stamp = datetime.fromisoformat(row["observed"])
    if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
        raise ValueError("Invalid report timestamp")
    return not previous or stamp > datetime.fromisoformat(previous["observed"])


def _valid_ref(url):
    return bool(_allowed(url) or re.fullmatch(r"https://poebuilds\.app/builds/[a-z0-9-]{1,180}/", url)
                or re.fullmatch(r"https://raiddex\.com/en/path-of-exile-2/builds/[a-z0-9-]{1,180}", url))


def _clean(catalogue, row, today):
    if (not _valid_ref(row["url"]) or not isinstance(row["author"], str)
            or not 1 <= len(row["author"]) <= 140 or date.fromisoformat(row["date"]) > today):
        raise ValueError("Invalid attribution")
    guide = catalogue.validate({k: row[k] for k in (
        "className", "ascendancy", "level", "skill", "author", "url", "date",
        "nodes", "attributes", "gems", "items")})
    if not guide["gems"]:
        raise ValueError("Unidentified links")
    return guide


def merge(old, incoming):
    """One current tree per source URL and one vote per distinct skill + tree."""
    records = {r["url"]: r for r in old}
    for row in incoming:
        prev = records.get(row["url"])
        if not prev or prev["date"] <= row["date"]:
            records[row["url"]] = row
    unique = {}
    for row in records.values():
        key = row["skill"], tuple(sorted(row["nodes"]))
        if key not in unique or unique[key]["date"] < row["date"]:
            unique[key] = row
    return list(unique.values())[:MAX_GUIDES]


def providers():
    return (guide_sources.discover_picker, editorial_guides.discover,
            extra_guides.discover, guide_sources.discover, extra_guides.discover_ninth)


def refresh(previous, *, manual=False, fetch=None, checked=None, progress=lambda count: None,
            sources=None, catalogue=None):
    """Keep good records from any unavailable publisher. No half-written snapshots."""
    fetch = fetch or Reader()
    now = datetime.now(timezone.utc)
    today = now.date()
    seen = (checked or {}).copy()
    incoming, failures, skipped = [], set(), set()
    current = dict(previous)
    board_ok = False
    try:
        board = league_meta.refresh(fetch)
        if _fresh_board(board, current.get("ladder")):
            current["ladder"] = board
        board_ok = True
    except _BAD:
        failures.add(league_meta.SOURCE)
    catalogue = catalogue or guide_sources.Catalogue()
    known = {row["url"] for row in previous["guides"]}
    def error(url, exc):
        if url in known or isinstance(exc, OSError):
            failures.add(url)
        else:
            skipped.add(url)

    successful = 0
    for source in providers() if sources is None else sources:
        # Reuse the index for this publisher only. Selecting the first twelve
        # links on every startup would starve later pages for once-a-day users.
        index, discovered = {}, set()
        def remember(url):
            if url not in index:
                index[url] = fetch(url)
            return index[url]

        def collect(url):
            if _valid_ref(url):
                discovered.add(url)
            return False

        def read(url):
            return index[url] if url in index else fetch(url)

        try:
            for _ in source(catalogue, remember, select=collect, error=error):
                pass
            due = sorted((url for url in discovered if manual or now.timestamp() - seen.get(url, 0) >= 86400),
                         key=lambda url: (seen.get(url, 0), url not in known, url))
            selected = set(due[:45 if manual else 12])
            # This catalogue is shipped in three public data files. Checking
            # every card costs the same number of requests as a single one.
            selected.update(u for u in discovered if urlsplit(u).netloc == "poebuilds.app")
            for record in source(catalogue, read, select=selected.__contains__, error=error):
                try:
                    row = _clean(catalogue, record, today)
                except _BAD:
                    skipped.add(str(record.get("url", "")) if isinstance(record, dict) else "")
                    continue
                incoming.append(row)
                progress(len(incoming))
            successful += 1
        except _BAD:
            failures.add(source.__module__)
            continue
        for url in selected:
            seen[url] = int(now.timestamp())
    if not (board_ok or incoming or (successful and not failures)):
        raise OSError("No usable source")
    current["guides"] = merge(previous["guides"], incoming)
    if incoming:
        current["date"] = today.isoformat()
    status = "partial" if failures or not board_ok else "ok"
    recent = dict(sorted(seen.items(), key=lambda pair: pair[1], reverse=True)[:1500])
    return current, recent, dict(status=status, checkedAt=int(time.time()),
                                 received=len(incoming), skipped=len(skipped), failures=len(failures))


def describe(data):
    """Expose choices for the class picker, never the source exports."""
    skills = {g["skill"] for g in data["guides"]}
    with closing(connect(readonly=True)) as db:
        sid = latest(db, "1.0")["sid"]
        gems = gem_catalogue(db, sid, skills)
        focus = {}
        # An item trigger and a cuttable gem can have the same display name
        # (Spark). Retain unambiguous Ascendancy grants even if their tier is 0.
        rows = db.execute("""
            SELECT g.id,g.name,g.props,s.props FROM nodes g INDEXED BY by_kind
              LEFT JOIN nodes s ON s.sid=g.sid AND s.id='skill:' || json_extract(g.props,'$.grantedEffectId')
             WHERE g.sid=? AND g.kind='gem' AND g.name IN (SELECT value FROM json_each(?))
               AND json_extract(g.props,'$.gemType')!='Support'
        """, (sid, json.dumps(sorted(skills))))
        ranked = {}
        for key, name, raw, effect in rows:
            gem = json.loads(raw)
            focus.setdefault(name, _focus(gem))
            if gem.get("Tier"):
                ranked.setdefault(name, []).append((key, gem, effect))
        for name, variants in ranked.items():
            if name not in gems and len(variants) == 1:
                key, gem, effect = variants[0]
                focus[name] = _focus(gem)
                gems[name] = _requirements(key, gem, json.loads(effect or "{}"))
    goals = []
    for hero, asc, skill in sorted({(g["className"], g["ascendancy"], g["skill"]) for g in data["guides"]}):
        group = passive_meta._aggregate(data, hero, asc, skill)
        if group:
            goals.append(dict(className=hero, ascendancy=asc, skill=skill, count=group["count"],
                              focus=focus.get(skill, "attack"), items=group["items"], gems=group["gems"],
                              url=group["url"], source=group["source"], sources=group["sources"],
                              requirements=gems.get(skill, {})))
    ladder = None
    if row := data.get("ladder"):
        ladder = dict(publisher=row["publisher"], url=row["source"], sample=row["sample"],
                      date=row["observed"][:10], observed=row["observed"], shares=row["shares"])
    # A new polling timestamp alone must not trigger character recalculation.
    revision = hashlib.sha256(_encoded([data["guides"], row["shares"] if row else {}])).hexdigest()[:20]
    return dict(count=len(data["guides"]), classes=len({g["className"] for g in goals}),
                goals=goals, revision=revision, ladder=ladder, date=data["date"])


def _load(path, fallback):
    try:
        if path.stat().st_size <= 8 * 1024 * 1024:
            return json.loads(path.read_text("utf8"))
    except _BAD:
        pass
    return fallback


def restore(bundle, cached):
    """Accept an intact cache for this league only. Keep newer bundled coverage."""
    data = cached["data"]
    if (data["treeVersion"] != bundle["treeVersion"] or data["league"] != bundle["league"]
            or hashlib.sha256(_encoded(data)).hexdigest() != cached["checksum"]
            or not 0 < len(data["guides"]) <= MAX_GUIDES
            or not all(_valid_ref(row["url"]) for row in data["guides"])):
        raise ValueError("Mismatched or broken cache")
    restored = dict(bundle, guides=merge(bundle["guides"], data["guides"]), date=max(bundle["date"], data["date"]))
    if data.get("ladder") and _fresh_board(data["ladder"], bundle.get("ladder")):
        restored["ladder"] = data["ladder"]
    return restored


class MetaUpdates:
    """One worker per app, periodic while open, with durable opt-out and manual retry."""
    def __init__(self, profile):
        self.cache = profile / "build-meta-1_0.json"
        self.config = profile / "build-meta-settings.json"
        self.automatic = _load(self.config, True) is True
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.cancel = threading.Event()
        self.running = False
        self.started = None
        bundle = json.loads(passive_meta.SNAPSHOT.read_text("utf8"))
        try:
            saved = _load(self.cache, {})
            self.data = restore(bundle, saved)
            self.checked = {k: v for k, v in saved["checked"].items() if type(v) is int and v <= time.time()}
            self.info = saved["info"]
            if not 0 < self.info["checkedAt"] <= time.time():
                raise ValueError
            self.public = describe(self.data)
        except _BAD:
            self.data = bundle
            self.public = describe(bundle)
            self.info = dict(status="bundled", checkedAt=0, received=0, skipped=0, failures=0)
            self.checked = {}
        self.due = self.info["checkedAt"] + INTERVAL
        passive_meta.publish(self.data)

    def snapshot(self, revision=None):
        with self.lock:
            public = self.public.copy()
            if revision == public["revision"]:
                public.pop("goals")
            return dict(public, **self.info, automatic=self.automatic, running=self.running,
                        nextAt=int(self.due) if self.automatic else None, interval=INTERVAL)

    def action(self, request):
        if request == {"action": "refresh"}:
            self.check(manual=True)
        elif set(request) == {"action", "automatic"} and request["action"] == "configure" and type(request["automatic"]) is bool:
            with self.lock:
                atomic_write(self.config, _encoded(request["automatic"]))
                self.automatic = request["automatic"]
                if not self.automatic:
                    self.cancel.set()
            self.check()
        else:
            raise ValueError("Проверь данные запроса.")
        return self.snapshot()

    def check(self, manual=False):
        with self.lock:
            if self.running or self.stop_event.is_set():
                return
            if not manual and (not self.automatic or time.time() < self.due):
                return
            if self.started is not None and time.monotonic() - self.started < 60:
                return
            self.cancel.clear()
            self.running = True
            self.started = time.monotonic()
            self.info = dict(self.info, received=0)
            threading.Thread(target=self._update, args=(manual,), daemon=True, name="build-meta").start()

    def _update(self, manual):
        try:
            def progress(count):
                with self.lock:
                    self.info["received"] = count
            data, checked, info = refresh(self.data, manual=manual, checked=self.checked,
                                          fetch=Reader(self.cancel), progress=progress)
            public = describe(data)
            result = dict(data=data, checksum=hashlib.sha256(_encoded(data)).hexdigest(),
                          checked=checked, info=info)
            with self.lock:
                if self.cancel.is_set():
                    return
                atomic_write(self.cache, _encoded(result))
                self.public, self.data, self.checked, self.info = public, data, checked, info
                passive_meta.publish(data)
                self.due = time.time() + INTERVAL
        except Exception:
            with self.lock:
                if not self.cancel.is_set():
                    self.info = dict(self.info, status="offline")
                    self.due = time.time() + 1800
                    _LOG.warning("Could not refresh build references. Keeping the last snapshot.")
        finally:
            with self.lock:
                self.running = False

    def start(self):
        def poll():
            while not self.stop_event.wait(10):
                self.check()
        threading.Thread(target=poll, name="build-meta-timer", daemon=True).start()

    def stop(self):
        self.stop_event.set()
        self.cancel.set()
