"""Local read-only Client.txt tail. No input automation, no raw log persistence."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time

from .store import ROOT

_PREFIX = rb"^(?P<stamp>\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)(?: [a-fA-F0-9]+){0,4} "
_ZONE = re.compile(_PREFIX + rb'\[DEBUG Client \d+\] Generating level (\d{1,3}) area "([A-Za-z0-9_-]{1,120})"')
_ENTER = re.compile(_PREFIX + rb"\[INFO Client \d+\] : You have entered ([^:\r\n]{1,160})\.$")
_LEVEL = re.compile(_PREFIX + rb"\[INFO Client \d+\] : ([^:<>#%@$& \r\n]{1,256}) "
                    rb"\(([A-Za-z][A-Za-z -]{0,62})\) is now level (\d{1,3})\.?$")
_NICK = re.compile(r"[\w-]{1,64}")
# English titles from PoB TreeData/1_0. Keep the parser independent of Lua
# and SQLite on the overlay thread. A regression test compares every title
# with the bundled tree, including the alternate form of Lich.
_CLASS_BY_TITLE = {
    title.encode("ascii"): base
    for base, ascendancies in {
        "Witch": ("Infernalist", "Blood Mage", "Lich", "Abyssal Lich"),
        "Ranger": ("Deadeye", "Pathfinder"),
        "Duelist": ("Master at Arms", "Knight"),
        "Shadow": ("Assassin", "Infiltrator"),
        "Warrior": ("Titan", "Warbringer", "Smith of Kitava"),
        "Sorceress": ("Stormweaver", "Chronomancer", "Disciple of Varashta"),
        "Huntress": ("Amazon", "Spirit Walker", "Ritualist"),
        "Mercenary": ("Tactician", "Witchhunter", "Gemling Legionnaire"),
        "Monk": ("Martial Artist", "Invoker", "Acolyte of Chayula"),
        "Druid": ("Oracle", "Shaman"),
    }.items()
    for title in (base, *ascendancies)
}
_MAX_LEVEL_EVENTS = 128
MAX_TAIL = 4 * 1024 * 1024
_NPC = re.compile(_PREFIX + rb"\[INFO Client \d+\] ([^:\r\n]{1,80}: [^\r\n]{1,240})$")
SIGNALS = {r["id"]:r for r in json.loads((ROOT / "data/signals.json").read_text("utf8"))}
_CUES = {(r["npc"] + ": " + line).encode():r["id"] for r in SIGNALS.values() for line in r["lines"]}


def find_log():
    """Only conventional locations, plus paths explicitly configured in Steam."""
    steam = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"
    libs = [steam]
    try:
        index = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8")
        libs.extend(Path(k.replace("\\\\", "\\")) for k in re.findall(r'"path"\s+"([A-Za-z]:[\\/][^"]+)"', index))
    except (OSError, UnicodeError):
        pass
    roots = [p / "steamapps/common/Path of Exile 2" for p in libs]
    for base in ["ProgramFiles", "ProgramFiles(x86)"]:
        if base in os.environ:
            roots.append(Path(os.environ[base]) / "Grinding Gear Games/Path of Exile 2")
    options = [root / "logs/Client.txt" for root in roots]
    return max((p for p in options if p.is_file()), key=lambda p:p.stat().st_mtime, default=options[0])


def event(line):
    if b"Generating level " in line and (m := _ZONE.match(line)):
        return ("zone", m[1].decode(), m[3].decode(), int(m[2]))
    if b"You have entered " in line and (m := _ENTER.match(line)):
        return ("entered", m[1].decode(), m[2].decode("utf8", "replace"), None)
    if b"is now level " in line and (m := _LEVEL.match(line)) and 1 <= int(m[4]) <= 100:
        base = _CLASS_BY_TITLE.get(m[3])
        if base and _NICK.fullmatch(m[2].decode("utf8", "replace")):
            return ("level", m[1].decode(), (hashlib.sha256(m[2]).hexdigest(), base), int(m[4]))
    if b"[INFO Client " in line and b"] : " not in line and (m := _NPC.match(line)):
        if cue := _CUES.get(m[2]):
            return ("cue", m[1].decode(), cue, None)
    return None


class Tail:
    def __init__(self, path):
        self.path = Path(path)
        # A different --log on restart must not inherit the previous file's observations.
        self.source = hashlib.sha256(os.fsencode(os.path.normcase(self.path.absolute()))).hexdigest()
        self.identity = None
        self.offset = 0
        self.fragment = b""
        self.anchor = b""

    def read(self):
        """Recover from truncation, rotation and a partial final line."""
        stat = self.path.stat()
        key = (stat.st_dev, stat.st_ino)
        reset = self.identity != key or stat.st_size < self.offset
        with self.path.open("rb") as fh:
            if not reset and self.anchor:
                fh.seek(self.offset - len(self.anchor))
                reset = fh.read(len(self.anchor)) != self.anchor
            if reset or stat.st_size - self.offset > MAX_TAIL:
                self.fragment = b""
                self.anchor = b""
                self.offset = max(0, stat.st_size - MAX_TAIL)
            fh.seek(self.offset)
            raw = fh.read(MAX_TAIL)
            self.offset = fh.tell()
            self.identity = key
            self.anchor = (self.anchor + raw)[-64:]
        if not raw:
            return []
        rows = (self.fragment + raw).split(b"\n")
        self.fragment = rows.pop()[-2048:]
        return [e for line in rows if (e := event(line.rstrip(b"\r")))]


def normal(name):
    return name.strip().casefold().removeprefix("the ")


def read_routes():
    result = []
    for file in ("routes12.json", "routes36.json"):
        result.extend(json.loads((ROOT / "data" / file).read_text(encoding="utf-8")))
    return result


def world_names():
    path = ROOT / ".cache/pob/src/Data/WorldAreas.lua"
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8")
    return {code: (name, int(act)) for code, name, act in re.findall(
        r'worldAreas\["([^"]+)"\] = \{\s+name = "[^"]+",\s+baseName = "([^"]+)",'
        r'(?:(?!worldAreas\[).)*?act = (\d+),', raw, re.S)}


class Tracker:
    def __init__(self, path=None, statefile=None, routes=None, *, overlay=True):
        self.tail = Tail(path if path else find_log())
        self.file = Path(statefile) if statefile else ROOT / "var" / "tracker.json"
        self.lock = threading.RLock()
        self.routes = {}
        self.aliases = {}
        self.world = world_names()
        # RePoE 1.0.0.4 world_areas: the endgame town is absent from PoB.
        # Resolve by its unique route name, preserving existing act-six progress.
        self.world.setdefault("G_Endgame_Town", ("The Ziggurat Refuge", 10))
        self.hubs = json.loads((ROOT / "data/hubs.json").read_text("utf8"))
        self.objectives = {r["id"] for r in json.loads((ROOT / "data/campaign.json").read_text("utf8"))}
        for row in routes if routes is not None else read_routes():
            key = row["zone_id"] or f"{row['act']}-{row['name']}"
            if key in self.routes:
                raise ValueError(f"Duplicate route {key}")
            self.routes[key] = row
            for name in [row["name"], *row.get("aliases", [])]:
                self.aliases[row["act"], normal(name)] = key
        self.zones = [{"id": k, "name": r["name"], "act": r["act"]} for k, r in self.routes.items()]
        self.state = dict(claimed=[], done=[], visited=[], moves=[], signals=[], level=1, auto=True, overlay=overlay,
                          pinned=False, collapsed=False, clickthrough=False, opacity=94, pos=None,
                          logSource=self.tail.source, profile=None, profileClass=None, profileAmbiguous=False,
                          levelAt=None, levelEvents=[],
                          zoneAt=None, zone=None, areaLevel=None, previous=None,
                          migrated=False, manual=None, levelManual=True)
        if self.file.is_file():
            self.state.update(json.loads(self.file.read_text("utf8")))
            if self.state["logSource"] != self.tail.source:
                self._clear_observations()
            elif self.state["profile"] and not self.state["profileClass"]:
                # Previous versions bound only Duelist and Knight.
                self.state["profileClass"] = "Duelist"
            if not self.state["previous"] and self.state["moves"] and self.state["moves"][-1][1] == self.state["zone"]:
                self.state["previous"] = self.state["moves"][-1][0]
        self.overlay_supported = overlay
        self.online = False
        self.last_poll = 0
        self.version = time.time_ns() // 1000000
        self.poll()

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.file)
        self.version += 1

    def _clear_observations(self):
        self.state.update(logSource=self.tail.source, zone=None, zoneAt=None, previous=None, areaLevel=None,
                          profile=None, profileClass=None, profileAmbiguous=False,
                          levelAt=None, levelEvents=[], levelManual=True)

    def set_log(self, path):
        """Switch tails without treating the new file's history as fresh transitions."""
        with self.lock:
            if self.tail.path != path:
                self.tail = Tail(path)
                self.online = False
                self._clear_observations()
                self.version += 1
                self.save()
            self.poll()

    def resolve(self, code, act=None):
        if code in self.routes:
            return code
        if code in self.world:
            code, act = self.world[code]
        if act and (act, normal(code)) in self.aliases:
            return self.aliases[act, normal(code)]
        matches = [k for (_, name), k in self.aliases.items() if normal(code) == name]
        return matches[0] if len(set(matches)) == 1 else None

    def _remember_level(self, stamp, profile, level, location):
        history = self.state["levelEvents"]
        if history:
            latest = history[-1]["levelAt"]
            if stamp < latest:
                return False
            # Multiple heroes can level within one second. On replay keep the
            # original order without duplicating any of those observations.
            if stamp == latest and any(e["levelAt"] == stamp and e["profile"] == profile
                                       and e["level"] == level for e in history):
                return False
        key, zone_at, area_level = location
        history.append(dict(profile=profile, levelAt=stamp, level=level,
                            zoneId=key, zoneAt=zone_at, areaLevel=area_level))
        del history[:-_MAX_LEVEL_EVENTS]
        return True

    def _bind_profile(self, events, starting):
        # A party member's level-up has exactly the same format as our own.
        # Never choose the last one from a mixed log or let a single later
        # line resolve that ambiguity. Reassess on a fresh startup.
        st = self.state
        if st["profile"] or (st["profileAmbiguous"] and not starting):
            return False
        candidates = {e[2] for e in events if e[0] == "level"}
        if not candidates:
            return False
        if len(candidates) > 1:
            st["profileAmbiguous"] = True
            return True
        st["profile"], st["profileClass"] = candidates.pop()
        # Old manual-only saves may have seen these zones before this class
        # was supported. Keep that level on replay until a new event arrives.
        if starting and st["levelManual"] and st["zoneAt"] and not st["profileAmbiguous"]:
            st["levelAt"] = max((e[1] for e in events if e[0] == "level"
                                 and e[1] <= st["zoneAt"]), default=st["levelAt"])
        st["profileAmbiguous"] = False
        return True

    def poll(self):
        with self.lock:
            st = self.state
            if not st["auto"]:
                return
            self.last_poll = time.monotonic()
            starting = self.tail.identity is None
            try:
                events = self.tail.read()
            except OSError:
                if self.online:
                    self.version += 1
                self.online = False
                return
            if not self.online:
                self.version += 1
            self.online = True
            if not events:
                return
            changed = self._bind_profile(events, starting)
            # Do not infer completion of quests or route steps from old sessions.
            first = not st["zoneAt"]
            resume = -1
            last_zone = max((i for i,e in enumerate(events) if e[0] in ("zone","entered")), default=-1)
            if starting and not first:
                # The client only records seconds. A loading screen can generate
                # multiple zones at the same timestamp. Don't replay those moves.
                for i, (kind, stamp, val, _) in enumerate(events):
                    if kind in ("zone","entered") and stamp == st["zoneAt"] and (self.resolve(val) or val) == st["zone"]:
                        resume = i
            # Reconstruct the zone preceding each level-up even when loading
            # an older tracker.json where campaign progress is already saved.
            location = (st["zone"], st["zoneAt"], st["areaLevel"])
            if starting and events[0][1] < (st["zoneAt"] or ""):
                location = (None, None, None)
            for i, (kind, stamp, val, number) in enumerate(events):
                if kind == "level":
                    same_second = stamp == st["levelAt"] and not st["levelManual"] and number > st["level"]
                    if val == (st["profile"], st["profileClass"]) and (stamp > (st["levelAt"] or "") or same_second):
                        st.update(levelAt=stamp, level=number, levelManual=False)
                        changed = True
                    changed |= self._remember_level(stamp, val[0], number, location)
                    continue
                if kind == "cue":
                    if i <= resume or stamp < (st["zoneAt"] or ""):
                        continue
                    if (not first or i > last_zone) and st["zone"] == SIGNALS[val]["zone"] and val not in st["signals"]:
                        st["signals"].append(val)
                        changed = True
                    continue
                key = self.resolve(val)
                if kind == "entered" and not key:
                    continue
                key = key or val
                location = (key, stamp, location[2] if kind == "entered" and key == location[0] else number)
                if i <= resume or stamp < (st["zoneAt"] or ""):
                    continue
                if stamp == st["zoneAt"] and key == st["zone"]:
                    continue
                if kind == "entered" and key == st["zone"]:
                    number = st["areaLevel"]
                edge = [st["zone"], key]
                if key != st["zone"]:
                    st["previous"] = st["zone"]
                if (not first and key != st["zone"] and key in self.routes
                        and st["zone"] in self.routes and edge not in st["moves"]):
                    st["moves"].append(edge)
                st.update(zoneAt=stamp, zone=key, areaLevel=number)
                if not first and key in self.routes and key not in st["visited"]:
                    st["visited"].append(key)
                changed = True
            if first and st["zone"] in self.routes and st["zone"] not in st["visited"]:
                st["visited"].append(st["zone"])
            if changed:
                self.save()

    def character_context(self, name: str):
        """Only use log observations for this exact name, never campaign defaults or edits."""
        with self.lock:
            if time.monotonic() - self.last_poll >= .5:
                self.poll()
            st = self.state
            online = self.online and st["auto"]
            history = st["levelEvents"]
            matched = []
            if online and isinstance(name, str) and _NICK.fullmatch(name):
                profile = hashlib.sha256(name.encode("utf8")).hexdigest()
                matched = [e for e in history if e["profile"] == profile][-5:]
            last = matched[-1] if matched else {}
            # Zone lines have no character name. Withhold the current zone if
            # another hero has levelled more recently, including party members.
            current = bool(matched and last is history[-1])

            def area(key, stamp, number):
                row = self.routes.get(key, {})
                world = self.world.get(key, (None, None))
                return dict(zoneId=key, zoneAt=stamp, name=row.get("name") or world[0] or key,
                            act=row.get("act") or world[1], areaLevel=number or row.get("area_level"))

            zone = area(st["zone"], st["zoneAt"], st["areaLevel"]) if current else area(None, None, None)
            recent = [dict(level=e["level"], levelAt=e["levelAt"],
                           **area(e["zoneId"], e["zoneAt"], e["areaLevel"])) for e in matched]
            return dict(online=online, level=last.get("level"), levelAt=last.get("levelAt"),
                        recent=recent, **zone)

    def steps(self, key):
        st = self.state
        result = []
        for i, step in enumerate(self.routes.get(key, {}).get("steps", [])):
            oid = step.get("objective")
            target = self.resolve(step["to"], self.routes[key]["act"]) if step.get("to") else None
            cue = next((SIGNALS[c] for c in st["signals"] if c in SIGNALS and
                        key == SIGNALS[c]["zone"] and i in SIGNALS[c]["steps"]), None)
            auto = bool(not oid and (cue or (target and [key, target] in st["moves"])))
            token = f"{key}:{i}"
            done = (oid in st["claimed"]) if oid else (auto or token in st["done"])
            result.append({**step, "id": token, "done": done, "auto": auto,
                           "signal":cue["npc"] if cue and auto else None})
        # Move relevant town hints to the front without claiming a kill or
        # handing in quests on the player's behalf. Step IDs stay stable.
        if not st["manual"] and key == st["zone"] and key in self.hubs:
            order = self.hubs[key].get(st["previous"], [])
            sandstorm = "AsalaA2AncientGatesAfterKingSandsConjured" in st["signals"]
            if key == "G2_3" and st["previous"] == "G2_town" and sandstorm:
                order = [4,3]
            if key == "G2_town" and ((st["previous"] == "G2_3" and "G2_2" in st["visited"])
                                     or (st["previous"] in ("G2_13", "G2_2") and sandstorm)):
                order = [5,6,7,8,9]
            if key == "G2_town" and st["previous"] in ("G2_5_2","G2_4_3","G2_7") and (
                    {"G2_5_2","G2_4_3","G2_7"} <= set(st["visited"])):
                order = [9,10,11]
            order = [i for i in order if i < len(result)]
            rest = [i for i in range(len(result)) if i not in order]
            result = [result[i] for i in order + rest]
            result.sort(key=lambda r:r["done"])
        return result

    def snapshot(self):
        with self.lock:
            if time.monotonic() - self.last_poll >= .5:
                self.poll()
            st = self.state
            key = st["manual"] or st["zone"]
            row = self.routes.get(key, {})
            info = self.world.get(key, (None, None))
            visible = ("level", "claimed", "zoneAt", "levelAt", "levelManual", "profileAmbiguous", "auto", "manual",
                       "pinned", "collapsed", "opacity", "clickthrough", "pos", "migrated")
            return {**{k: st[k] for k in visible}, "version": self.version, "online": self.online and st["auto"],
                    "overlay": st["overlay"] and self.overlay_supported,
                    "supportsOverlay": self.overlay_supported,
                    "zoneId": key, "name": row.get("name") or info[0] or key,
                    "fromZone": None if st["manual"] else self.routes.get(st["previous"],{}).get("name"),
                    "act": row.get("act") or info[1], "source": row.get("source"),
                    "visited": list(st["visited"]), "steps": self.steps(key),
                    "areaLevel": (None if st["manual"] else st["areaLevel"]) or row.get("area_level")}

    def change(self, action, value):
        with self.lock:
            st = self.state
            if action in ("auto", "overlay", "collapsed", "clickthrough", "pinned") and type(value) is bool:
                st[action] = value
                if action == "auto" and value:
                    st["manual"] = None
                    self.poll()
            elif action == "opacity" and type(value) is int and 55 <= value <= 100:
                st[action] = value
            elif action == "pos" and (value is None or (
                    isinstance(value, list) and len(value)==2 and all(type(n) is int and abs(n) <= 50000 for n in value))):
                st["pos"] = value
            elif action == "level" and type(value) is int and 1 <= value <= 100:
                st.update(level=value, levelManual=True)
            elif action == "manual" and (value is None or isinstance(value, str) and value in self.routes):
                st["manual"] = value
            elif action == "migrate" and isinstance(value, list) and all(isinstance(k, str) for k in value):
                if not st["migrated"]:
                    st["claimed"] = sorted(set(st["claimed"]) | (self.objectives & set(value)))
                    st["migrated"] = True
            elif action in ("step", "claim") and isinstance(value, dict) and type(value.get("done")) is bool:
                token = value["id"]
                if action == "step":
                    key = st["manual"] or st["zone"]
                    step = next((r for r in self.steps(key) if r["id"] == token), None)
                    if step is None or step["auto"]:
                        raise ValueError("This step is no longer active")
                    if step.get("objective"):
                        action = "claim"
                        token = step["objective"]
                if action == "claim" and token not in self.objectives:
                    raise ValueError("Unknown objective")
                field = "claimed" if action=="claim" else "done"
                ids = set(st[field])
                (ids.add if value["done"] else ids.discard)(token)
                st[field] = sorted(ids)
            else:
                raise ValueError("Unknown tracker command")
            self.save()
            return self.snapshot()
