"""Loopback-only graph, campaign tracker and PoB calculator."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import threading
import webbrowser
from urllib.parse import urlsplit, parse_qs

from .build import CURRENT, PREVIOUS
from . import __version__
from .account import Account
from . import game_art
from .local_character import last_import, lookup
from .campaign import budget
from .store import connect, latest, changes, ROOT, REPO
from .tracking import Tracker
from .calculator import calculate, _prepare
from .audit import audit
from .mechanics import inspect_mechanics
from .market import DEFAULT_LEAGUE, build_summary, market_report, quotes
from .market_sync import MarketUpdates
from .leveling import passive_route
from .planner import plan_build
from .meta_sync import MetaUpdates
from .adaptive import adaptive_plan, skill_goals
from .campaign_plans import campaign_plans
from .leveling_examples import examples
from .leveling_guides import active_links, gem_catalogue, leveling_guides
from .progress import character_progress, progress_build
from .optimizer import optimize
from .gear_search import gear_search
from .trade_search import trade_search
from .trade_advice import trade_advice
from .build_upgrades import build_upgrades
from .gear_plan import gear_plan
from .farming import WAYSTONE_LINES, WAYSTONE_TIER, atlas_paths
from .endgame import endgame
from .theorycraft import compare_supports
from .pob_trader import trader_action
from .mechanic_review import mechanic_review
from .craft import craft_pool
from .history import changed_nodes, history, releases
from .i18n import Language, english, english_response, english_source, saved_warnings

WEB = ROOT / "web"
STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/favicon.ico": ("atlas.svg","image/svg+xml"),
          "/map": ("graph-map.html","text/html"),
          "/graph-map.js": ("graph-map.js","text/javascript"),
          "/graph-map.css": ("graph-map.css","text/css"),
          "/atlas.svg": ("atlas.svg", "image/svg+xml"),
          "/language.js": ("language.js", "text/javascript"),
          "/companion.js": ("companion.js", "text/javascript"),
          "/waystones.js": ("waystones.js", "text/javascript"),
          "/companion.css": ("companion.css", "text/css"),
          "/coverage.js": ("coverage.js", "text/javascript"),
          "/coverage.css": ("coverage.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
ENGINE = threading.BoundedSemaphore(1)
# The automatic tree preview can take several seconds per encounter. Its
# isolated PoB subprocess must not block a new import or an interactive edit.
PREVIEW = threading.BoundedSemaphore(1)
UPGRADES = threading.BoundedSemaphore(1)
SHOPPING = threading.BoundedSemaphore(1)
for section in ("mechanics", "market", "optimizer", "history", "sets", "mybuild", "pob-sync","account","desktop","leveling","planner","advisor","gear-plan","endgame","atlas-tree"):
    for extension, mime in (("js", "text/javascript"), ("css", "text/css")):
        filename = f"{section}.{extension}"
        STATIC["/" + filename] = (filename, mime)


def rewards(db, sid):
    # Fresh and portable databases have no ANALYZE statistics. Avoid scanning
    # the entire snapshot (including large item/skill blobs) for a few rewards.
    return [json.loads(r[0]) for r in db.execute(
        "SELECT props FROM nodes INDEXED BY by_kind WHERE sid=? AND kind IN ('boss','quest','event') "
        "ORDER BY json_extract(props,'$.act'), json_extract(props,'$.order'), name", (sid,))]


def pob_desktop():
    """Only the fixed per-user installation. Never accept a command or path from a request."""
    appdata = os.environ.get("APPDATA")
    if sys.platform=="win32" and appdata and Path(appdata).is_absolute():
        path = Path(appdata)/"Path of Building Community (PoE2)"/"Path of Building-PoE2.exe"
        if path.is_file() and not path.is_symlink() and not path.parent.is_junction():
            return path
    return None


def summary(db, snapshot):
    sid = snapshot["sid"]
    kinds = dict(db.execute("SELECT kind, COUNT(*) FROM nodes WHERE sid=? GROUP BY kind", (sid,)))
    return {**snapshot, "counts": kinds, "nodes": sum(kinds.values()),
            "edges": db.execute("SELECT count(*) FROM edges WHERE sid=?", (sid,)).fetchone()[0]}


def node(db, sid, key):
    row = db.execute("SELECT * FROM nodes WHERE sid=? AND id=?", (sid, key)).fetchone()
    if not row:
        raise LookupError("Unknown node")
    links = db.execute("""
        SELECT n.id, n.name, n.kind, e.rel, e.props, e.source, 1 outgoing
          FROM edges e JOIN nodes n ON n.sid=e.sid AND n.id=e.dst
         WHERE e.sid=? AND e.src=?
        UNION ALL
        SELECT n.id, n.name, n.kind, e.rel, e.props, e.source, 0 outgoing
          FROM edges e INDEXED BY by_target JOIN nodes n ON n.sid=e.sid AND n.id=e.src
         WHERE e.sid=? AND e.dst=?
    """, (sid, key, sid, key))
    return {**dict(row), "props": json.loads(row["props"]),
            "links": [{**dict(r), "props": json.loads(r["props"])} for r in links]}


def overview(db):
    cur = latest(db, CURRENT.game)
    snapshots = [summary(db, cur)] + [summary(db, s) for s in reversed(releases(db)) if s["sid"]!=cur["sid"]]
    sid = cur["sid"]
    guide = node(db, sid, "guide:madarapoe:act2")["props"]
    skills = []
    for r in db.execute("""
        SELECT g.id, g.name, g.props, s.props AS effect
        FROM edges e JOIN nodes g ON g.id=e.dst AND g.sid=e.sid
        JOIN nodes s ON s.sid=g.sid AND s.id='skill:' || json_extract(g.props,'$.grantedEffectId')
        WHERE e.sid=? AND e.src='guide:madarapoe:act2' AND e.rel='SUGGESTS'
    """, (sid,)):
        g = json.loads(r["props"])
        tier = g["Tier"]
        req = g["requirementsByLevel"][str(tier)]
        effect = json.loads(r["effect"])["levels"][tier - 1]
        skills.append({"name": r["name"], "id": r["id"], "tier": tier, **req,
                       "setup": g.get("weaponRequirements"),
                       "spirit": effect.get("spiritReservationFlat", 0)})
    return {"apiVersion": 9, "snapshots": snapshots, "guide": guide, "rewards": rewards(db, sid),
            "campaignPlans": campaign_plans(db, sid),
            "advisor": {"version": 7, "shopping": 3, "paths": atlas_paths(db, sid), "league": DEFAULT_LEAGUE,
                        "patterns": WAYSTONE_LINES, "waystoneTier": WAYSTONE_TIER, "endgame": 1},
            "exampleClasses": list(examples()), "skillGoals": skill_goals(db, sid),
            "skills": skills, "repo": REPO,"pobDesktop":bool(pob_desktop()),
            "leveling": leveling_guides(db, sid), "art": game_art.catalogue()}


def verification(db, sid):
    """Only show a past run on the exact observation it checked."""
    row = db.execute("SELECT digest FROM snapshots WHERE sid=?", (sid,)).fetchone()
    if not row:
        return None
    try:
        report = json.loads((ROOT / "var/verification.json").read_text("utf8"))
        if (report.get("version") == __version__ and isinstance(report.get("failures"), list) and report.get("verified_utc")
                and any(s["sid"] == sid and s["digest"] == row[0] for s in report["observations"])):
            return report
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def query(db, route, params, *, in_english=False, price_folder=None):
    if in_english and route in ("/api/search", "/api/changes"):
        # Localize only names shown by the interface. Snapshot comparisons
        # still operate on the original node fields.
        db.create_function("display_name", 1, english, deterministic=True)
    if route == "/api/map":
        from tools.export_map import snapshot
        return snapshot(db, int(params["sid"]) if "sid" in params else None)
    if route == "/api/overview":
        return overview(db)
    if route == "/api/endgame":
        return endgame(db, latest(db, CURRENT.game)["sid"])
    if route == "/api/budget":
        level = int(params["level"])
        claimed = params.get("claimed", "").split(",") if params.get("claimed") else []
        return budget(level, rewards(db, latest(db, CURRENT.game)["sid"]), claimed)
    if route == "/api/changes":
        before = int(params["before"]) if "before" in params else latest(db, PREVIOUS.game)["sid"]
        after = int(params["after"]) if "after" in params else latest(db, CURRENT.game)["sid"]
        if "kind" in params:
            return changed_nodes(db, before, after, params["kind"], params["state"],
                                 int(params.get("offset", 0)), params.get("q",""), in_english=in_english)
        return changes(db, before, after)
    if route == "/api/market":
        return market_report(db, latest(db, CURRENT.game)["sid"], params, price_folder)
    sid = int(params["sid"])
    if route == "/api/history":
        compare = (int(params["before"]),int(params["after"])) if "before" in params else None
        return history(db, sid, params["id"], compare=compare, field=params.get("field"))
    if route == "/api/craft":
        return craft_pool(db, sid, params["id"], int(params.get("level", 100)),
                          params.get("exclude", "").split(",") if params.get("exclude") else [])
    if route == "/api/mechanics":
        return inspect_mechanics(db, sid, params["id"], params.get("supports", ""),
                                 params.get("level"), params.get("quality","0"), params.get("alt","0"))
    if route == "/api/mechanic-review":
        return mechanic_review(db, sid, key=params.get("key", ""), offset=int(params.get("offset", 0)),
                               in_english=in_english)
    if route == "/api/coverage":
        result = audit(db, sid, all_gaps=params.get("all") == "1")
        report = verification(db, sid)
        if report:
            result["verification"] = {k:report[k] for k in ("verified_utc","failures","tests","lua") if k in report}
        return result
    if route == "/api/verification":
        report = verification(db, sid)
        if report is None:
            raise LookupError("No matching report")
        return report
    if route == "/api/node":
        card = node(db, sid, params["id"])
        if card and card["kind"] in ("unique", "base", "game_base"):
            from .drop_sources import drop_sources
            card["acquisition"] = drop_sources(db, sid, params["id"])
        return card
    if route == "/api/search":
        q = params.get("q", "").strip()[:100]
        kind = params.get("kind", "")
        name = ("CASE WHEN kind IN ('route_step','reward','baseline') THEN display_name(name) ELSE name END"
                if in_english else "name")
        result = db.execute(f"""
            SELECT id,kind,{name} AS label FROM nodes
            WHERE sid=? AND (?='' OR kind=?) AND
                (instr(lower(label),lower(?)) OR id=?)
            ORDER BY label=? COLLATE NOCASE DESC, instr(lower(label),lower(?))=1 DESC,
                     label COLLATE NOCASE, id LIMIT 60
        """, (sid, kind, kind, q, q, q, q))
        return [dict(id=key, kind=kind, name=label) for key, kind, label in result]
    raise LookupError("Unknown endpoint")


class LocalServer(ThreadingHTTPServer):
    # WebView2 opens parallel connections for the UI scripts and styles.
    # A five-connection listen queue can drop assets during a busy startup.
    request_queue_size = 64
    meta = None
    prices = None
    trade_progress = None  # ENGINE allows one active calculation. Store no character or listing data.
    shopping_progress = None

    def enable_meta(self, profile):
        self.prices = MarketUpdates(profile)
        self.prices.start()
        self.meta = MetaUpdates(profile)
        self.meta.start()

    def server_close(self):
        if self.prices is not None:
            self.prices.stop()
        if self.meta is not None:
            self.meta.stop()
        super().server_close()

    language = None
    updates = None  # GitHub release notifications are desktop only.
    builds_folder = None  # Only the native file chooser may override the default roots.
    # Windows permits two HTTPServer instances to bind one port with SO_REUSEADDR.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
        self.account = Account(self.server_port)


class SharedTracker:
    """Keep the original overlay as the sole writer until its server exits."""
    def __init__(self, port):
        self.port = port
        self.zones = self.read("zones")

    def read(self, endpoint, data=None):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=3)) as conn:
            body = json.dumps(data).encode() if data is not None else None
            conn.request("POST" if body else "GET", "/api/" + endpoint, body,
                         {"X-Atlas":"1","Content-Type":"application/json"})
            try:
                reply = conn.getresponse()
                if reply.status == 400:
                    raise ValueError("Invalid tracker request")
                if reply.status != 200:
                    raise OSError("Tracker unavailable")
                return json.load(reply)
            except (HTTPException, json.JSONDecodeError) as exc:
                raise OSError("Tracker unavailable") from exc

    def snapshot(self):
        return self.read("live")

    def change(self, action, value):
        return self.read("live", dict(action=action, value=value))

    def character_context(self, name):
        # A legacy overlay has no per-character identity in its public
        # snapshot. Its campaign level cannot safely override this build.
        return dict(online=False, level=None, levelAt=None, recent=[], zoneId=None,
                    zoneAt=None, name=None, act=None, areaLevel=None)


def existing_app(port):
    with closing(HTTPConnection("127.0.0.1", port, timeout=4)) as conn:
        conn.request("GET", "/api/overview")
        reply = conn.getresponse()
        if reply.status == 200:
            state = json.load(reply)
            if state.get("repo") == REPO:
                return state
    raise OSError(f"Another application is using port {port}")


class Handler(BaseHTTPRequestHandler):
    @property
    def in_english(self):
        return self.server.language is not None and self.server.language.current == "en"

    def log_request(self, code="-", size="-"):
        if isinstance(code, int) and code >= 400:
            self.log_message("HTTP %s", code)

    def as_json(self, obj, status=200, cookie=None):
        if self.in_english:
            obj = english_response(urlsplit(self.path).path, obj)
        body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        try:
            self.reply(body, "application/json", status, cookie)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # Navigation can cancel a pending budget or passive-route response.
            # The request is already complete. Do not send a second status line.
            self.close_connection = True

    def character(self, raw):
        from .character import import_character
        if not ENGINE.acquire(blocking=False):
            raise RuntimeError("PoB занят другим расчётом. Повтори через несколько секунд.")
        try:
            return import_character(raw)
        finally:
            ENGINE.release()

    def do_POST(self):
        host = self.headers.get("Host", "")
        if (host not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                or self.headers.get("Origin", "http://" + host) != "http://" + host
                or self.headers.get("X-Atlas") != "1"
                or self.headers.get_content_type() != "application/json"):
            return self.as_json({"error":"Запрос разрешён только из локального приложения."}, 403)
        try:
            length = int(self.headers["Content-Length"])
            # A route can include two independent PoB exports, escaped as JSON.
            limit = 6 if self.path in ("/api/passive-route", "/api/plan", "/api/ascendancy-plan", "/api/gear-plan") else 3
            if not 0 < length <= limit * 1024 * 1024:
                return self.as_json({"error":f"Превышен лимит запроса {limit} МиБ."}, 413)
            self.connection.settimeout(15)
            payload = json.loads(self.rfile.read(length).decode("utf8"))
            if not isinstance(payload, dict):
                raise TypeError
            if self.path == "/api/market-sync" and self.server.prices is not None:
                result = self.server.prices.action(payload)
            elif self.path == "/api/passive-meta" and self.server.meta is not None:
                result = self.server.meta.action(payload)
            elif self.path == "/api/meta-supports" and self.server.meta is not None:
                base = payload.get("base")
                if not isinstance(base, dict):
                    raise TypeError
                with closing(connect(readonly=True)) as db:
                    result = adaptive_plan(db, latest(db, CURRENT.game)["sid"], _prepare(payload["build"]), base)
            elif self.path == "/api/game-art" and self.server.updates is not None:
                if payload != {"action": "install"}:
                    raise TypeError
                result = game_art.install()
            elif self.path == "/api/language" and self.server.language is not None:
                if payload.keys() != {"language"}:
                    raise TypeError
                result = self.server.language.set(payload["language"])
            elif self.path == "/api/build-warnings":
                result = saved_warnings(payload, self.in_english)
            elif self.path == "/api/releases" and self.server.updates is not None:
                result = self.server.updates.action(payload)
            elif self.path == "/api/live":
                result = self.server.tracker.change(payload["action"], payload["value"])
            elif self.path == "/api/character-progress":
                result = character_progress(self.server.tracker, payload["source"], payload["sourceLevel"])
            elif self.path == "/api/pob-trader":
                result = trader_action(pob_desktop(), payload)
            elif self.path == "/api/open-pob":
                exe = pob_desktop()
                if payload or not exe:
                    raise ValueError("Открой установленный PoB 2 вручную.")
                os.startfile(str(exe),cwd=str(exe.parent))
                result = {"opened":True}
            elif self.path == "/api/local-character":
                if payload.keys() - {"name", "previous"}:
                    raise ValueError("Для поиска укажи ник персонажа.")
                result = lookup(payload["name"], payload.get("previous",""), folder=self.server.builds_folder)
            elif self.path == "/api/pob-last":
                if payload.keys() - {"name", "previous"}:
                    raise ValueError("Для последнего импорта PoB можно указать только ник и подпись сборки.")
                meta, data = last_import(pob_desktop(), **payload)
                result = self.character(data) if data is not None else {"build": ""}
                result.update(meta)
            elif self.path == "/api/account":
                client = self.server.account
                owner = self.headers.get("Cookie","")
                if payload.get("action") == "login":
                    if host != f"127.0.0.1:{self.server.server_port}":
                        raise ValueError("Для входа открой сайт через 127.0.0.1.")
                    url, cookie = client.login(owner)
                    return self.as_json({"url":url},cookie=cookie)
                result = client.action(owner,payload)
                if "character" in result:
                    result = {**self.character({"character":result["character"]}),"digest":result["digest"]}
            elif self.path == "/api/character-import":
                result = self.character(payload["data"])
            elif self.path == "/api/character-group":
                from .character import select_group
                if not ENGINE.acquire(blocking=False):
                    raise RuntimeError("PoB занят другим расчётом. Повтори через несколько секунд.")
                try:
                    result = select_group(payload["build"],payload["index"])
                finally:
                    ENGINE.release()
            elif self.path == "/api/quotes":
                result = quotes(payload, self.server.prices.folder if self.server.prices else None)
            elif self.path == "/api/build-summary":
                result = build_summary(payload)
            elif self.path == "/api/passive-route":
                with closing(connect(readonly=True)) as db:
                    result = passive_route(db, payload)
            elif self.path == "/api/gear-search":
                # The worker acquires the engine per batch. Polls and cancellation
                # must remain available while PoB is evaluating a batch.
                result = gear_search(payload, ENGINE)
            elif self.path in ("/api/calculate", "/api/optimize", "/api/trade-search", "/api/trade-advice",
                               "/api/plan", "/api/ascendancy-plan", "/api/compare-supports", "/api/build-upgrades",
                               "/api/gear-plan"):
                worker = {"/api/plan": PREVIEW, "/api/build-upgrades": UPGRADES,
                          "/api/gear-plan": SHOPPING}.get(self.path, ENGINE)
                if not worker.acquire(blocking=False):
                    return self.as_json({"error":"PoB уже выполняет расчёт. Повтори через несколько секунд."}, 429)
                try:
                    if self.path in ("/api/plan", "/api/ascendancy-plan"):
                        with closing(connect(readonly=True)) as db:
                            result = plan_build(db, payload, ascendancy=self.path == "/api/ascendancy-plan")
                    elif self.path == "/api/build-upgrades":
                        with closing(connect(readonly=True)) as db:
                            result = build_upgrades(db, payload)
                    elif self.path == "/api/gear-plan":
                        run_id = payload.pop("runId", None)
                        if run_id is not None and not re.fullmatch(r"[a-f0-9]{32}", run_id):
                            raise TypeError

                        def publish_shopping(stage, count=0):
                            self.server.shopping_progress = (run_id, {"stage": stage, "count": count})

                        with closing(connect(readonly=True)) as db:
                            use_trader = payload.get("source", "auto") == "auto"
                            result = gear_plan(db, payload, trader=pob_desktop() if use_trader else None,
                                               progress=publish_shopping if run_id else None)
                    elif self.path == "/api/compare-supports":
                        with closing(connect(readonly=True)) as db:
                            result = compare_supports(db, latest(db, CURRENT.game)["sid"], payload)
                    elif self.path == "/api/optimize":
                        result = optimize(payload)
                    elif self.path == "/api/trade-search":
                        result = trade_search(payload)
                    elif self.path == "/api/trade-advice":
                        run_id = payload.pop("runId", None)
                        if run_id is not None and not re.fullmatch(r"[a-f0-9]{32}", run_id):
                            raise TypeError

                        def publish(stage, count=None):
                            self.server.trade_progress = (run_id, {"stage": stage, "count": count})

                        with closing(connect(readonly=True)) as db:
                            result = trade_advice(db, payload, self.server.prices.folder if self.server.prices else None,
                                                  trader=pob_desktop() if payload.get("live") else None,
                                                  progress=publish if run_id else None)
                    else:
                        build = payload["build"]
                        progress = None
                        game, combat = payload.get("game"), payload.get("combat")
                        if game is not None or combat is not None:
                            if payload.get("persist") is not True or payload.get("destination") or payload.get("item"):
                                raise TypeError
                            original = _prepare(build)
                            xml = original
                        if game is not None:
                            xml, progress = progress_build(original, self.server.tracker, game)
                            build = xml.decode("utf-8")
                        if combat is not None:
                            result = calculate(build, combat=combat)
                            xml = result["cleanBuild"].encode("utf-8")
                        else:
                            result = calculate(build, payload.get("item", ""), payload.get("slot","Weapon 1"))
                        if payload.get("persist") is True:
                            # The page persists the active build, never the original
                            # export with PoB's Import, Notes and sharing metadata.
                            if game is None and combat is None:
                                xml = _prepare(build)
                            elif xml != original:
                                result["sourceBuild"] = original.decode("utf-8")
                            if progress is not None:
                                result["progress"] = progress
                                before = result["before"]
                                if ((progress["playerLevel"] and before["level"] != progress["playerLevel"])
                                        or (progress["enemyLevel"] and (before["enemy"] != "None"
                                            or before["enemyLevel"] != progress["enemyLevel"]))):
                                    raise ValueError("Не удалось воспроизвести условия боя в PoB.")
                            result["cleanBuild"] = xml.decode("utf-8")
                            result["links"] = active_links(xml, result["before"].get("weaponSet", 1))
                            if payload.get("destination") is True:
                                names = {name for group in result["links"] or [] for name in group}
                                with closing(connect(readonly=True)) as db:
                                    result["gems"] = gem_catalogue(db, latest(db, CURRENT.game)["sid"], names)
                            else:
                                with closing(connect(readonly=True)) as db:
                                    result["adaptive"] = adaptive_plan(
                                        db, latest(db, CURRENT.game)["sid"], xml, result["before"])
                finally:
                    if self.path == "/api/trade-advice":
                        self.server.trade_progress = None
                    if self.path == "/api/gear-plan":
                        self.server.shopping_progress = None
                    worker.release()
            else:
                return self.as_json({"error":"Маршрут не найден."}, 404)
            self.as_json(result)
        except (KeyError, TypeError, RecursionError, UnicodeError, json.JSONDecodeError):
            self.as_json({"error":"Проверь данные запроса."}, 400)
        except ValueError as exc:
            self.as_json({"error":str(exc) if self.path!="/api/live" else "Обнови текущую зону и повтори отметку."}, 400)
        except RuntimeError as exc:
            self.as_json({"error":str(exc)}, 422)
        except OSError:
            self.as_json({"error":"Не удалось прочитать или сохранить локальные данные."}, 500)

    def reply(self, body, mime, status=200, cookie=None):
        self.send_response(status)
        if cookie:
            self.send_header("Set-Cookie",cookie)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::\d+)?", self.headers.get("Host", "")):
            return self.send_error(403)
        url = urlsplit(self.path)
        if url.path=="/oauth/callback":
            try:
                params = parse_qs(url.query, max_num_fields=12)
                self.server.account.complete(self.headers.get("Cookie",""),
                                             params.get("state",[""])[0],params.get("code",[""])[0])
            except ValueError as exc:
                parts = ("Не удалось подключить аккаунт.", str(exc), "Вернись в приложение и повтори вход.")
                message = " ".join(map(english, parts) if self.in_english else parts)
                return self.reply(message.encode(),"text/plain",400)
            self.send_response(303)
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Location","/#character")
            self.end_headers()
            return
        if url.path.startswith("/art/"):
            raw = game_art.image(url.path[5:])
            if raw is None:
                return self.send_error(404)
            return self.reply(raw, "image/webp")
        if url.path in STATIC:
            path, mime = STATIC[url.path]
            if self.in_english and path != "language.js" and path.endswith((".js", ".html")):
                source = english_source(path, (WEB / path).read_text("utf8"))
                return self.reply(source.encode(), mime)
            return self.reply((WEB / path).read_bytes(), mime)
        if not url.path.startswith("/api/"):
            return self.send_error(404)
        try:
            if url.path in ("/api/trade-progress", "/api/gear-plan-progress"):
                current = self.server.shopping_progress if url.path == "/api/gear-plan-progress" else self.server.trade_progress
                run_id = parse_qs(url.query, max_num_fields=1).get("runId", [None])[0]
                return self.as_json(current[1] if current and current[0] == run_id else {})
            if url.path == "/api/market-sync" and self.server.prices is not None:
                return self.as_json(self.server.prices.snapshot())
            if url.path == "/api/passive-meta" and self.server.meta is not None:
                revision = parse_qs(url.query, max_num_fields=2).get("revision", [None])[0]
                return self.as_json(self.server.meta.snapshot(revision))
            if url.path == "/api/releases":
                if self.server.updates is None:
                    return self.send_error(404)
                return self.as_json(self.server.updates.check())
            if url.path == "/api/live":
                return self.as_json(self.server.tracker.snapshot())
            if url.path == "/api/zones":
                return self.as_json(self.server.tracker.zones)
            if url.path == "/api/example":
                hero = parse_qs(url.query, max_num_fields=2).get("hero", [None])[0]
                if hero:
                    return self.as_json({"build": examples()[hero]})
                return self.as_json({"build": (ROOT/"data/example.xml").read_text("utf8"),
                                     "sets": json.loads((ROOT/"data/example-sets.json").read_text("utf8"))})
            params = {k: v[0] for k, v in parse_qs(url.query, max_num_fields=12).items()}
            with closing(connect(readonly=True)) as db:
                obj = query(db, url.path, params, in_english=self.in_english,
                            price_folder=self.server.prices.folder if self.server.prices else None)
            if url.path == "/api/market" and self.server.prices is not None:
                obj["sync"] = self.server.prices.snapshot()
            if url.path == "/api/overview" and self.server.meta is not None:
                obj["passiveMeta"] = self.server.meta.snapshot()
            self.as_json(obj)
        except (ValueError, KeyError, OverflowError):
            self.send_error(400)
        except LookupError:
            self.send_error(404)
        except sqlite3.Error:
            self.send_error(500)
        except OSError:
            self.send_error(503)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8726)
    parser.add_argument("--log", help="Path to PoE 2 logs/Client.txt")
    parser.add_argument("--no-overlay", action="store_true", help="Web UI only")
    parser.add_argument("--open", action="store_true", help="Open the character guide in your browser")
    parser.add_argument("--reuse", action="store_true", help="Share an older local overlay while upgrading")
    args = parser.parse_args()
    port = args.port
    with closing(connect(readonly=True)) as db:
        overview(db)
    shared = None
    while True:
        address = f"http://127.0.0.1:{port}/"
        try:
            server = LocalServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            if not (args.open or args.reuse):
                raise
            existing = existing_app(port)
            if (existing.get("apiVersion") == 9 and existing.get("leveling") and existing.get("skillGoals")
                    and isinstance(existing.get("advisor"), dict) and existing["advisor"].get("shopping") == 3
                    and existing["advisor"].get("version") == 7
                    and existing["advisor"].get("endgame")):
                if args.open:
                    webbrowser.open(address)
                print(address, flush=True)
                raise SystemExit(0)
            if port == 8728 and shared and existing.get("leveling"):
                port = 8729
                continue
            if port != 8726 or args.log:
                raise
            shared = SharedTracker(port)
            # The older campaign and graph servers may occupy both 8726 and 8727.
            port = 8728
    with server:
        native = shared is None and not args.no_overlay and sys.platform == "win32"
        server.language = Language(ROOT / "var")
        server.enable_meta(ROOT / "var")
        server.tracker = shared or Tracker(path=args.log, overlay=native)
        overlay = None
        if native:
            try:
                from .overlay import Overlay
                overlay = Overlay(server.tracker, server.language)
            except Exception as exc:
                print("Overlay unavailable:", exc, flush=True)
                server.tracker.overlay_supported = False
        print(address, flush=True)
        if args.open:
            webbrowser.open(address)
        if overlay:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                overlay.run()
            finally:
                server.shutdown()
        else:
            server.serve_forever()
