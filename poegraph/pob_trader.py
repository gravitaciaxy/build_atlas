"""Opt-in desktop PoB Trader integration. Exchange only searches and selected item fields."""
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time

from .store import ROOT


_LOCK = threading.Lock()
# The tested PoB 2 v0.26.0 Trader, with line endings normalized.
_HASH = "9350024431c5460883f7c261cf587d778aeca41d37b3b642d411d02765a90281"
# Previous rare-only extension, without the enclosing marker lines.
_RARE_ONLY = "d63a0507d21296c5486000a339665a7ed32bc066f6738cbe5762ed1106943d49"
_ANCHOR = b'\tself.hostName = "https://www.pathofexile.com/"\n\treturn self'
_START = b"-- BEGIN Build Atlas Trader"
_END = b"-- END Build Atlas Trader"


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        out.write(content)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _read(path, limit):
    try:
        if _linked(path):
            return {}
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        result = json.loads(data) if len(data) <= limit else None
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _status(folder):
    data = _read(folder / "status.json", 256)
    stamp = data.get("time")
    if type(stamp) is int and data.get("state") in ("login", "ready"):
        return data["state"] if abs(time.time() - stamp) < 14 else "paused"
    return "restart"


def _configure(exe, action):
    if not exe:
        return "missing", None
    script = exe.parent / "Classes" / "TradeQuery.lua"
    folder = exe.parent / "BuildAtlasTrader"
    if any(_linked(p) for p in (exe.parent, script.parent, script, folder)) or not script.is_file():
        return "unsupported", None
    raw = script.read_bytes()
    start, sep, rest = raw.partition(_START)
    installed = bool(sep)
    original = start + rest.partition(_END)[2].partition(b"\n")[2] if installed else raw
    if hashlib.sha256(original.replace(b"\r\n", b"\n")).hexdigest() != _HASH:
        return "unsupported", None
    if action == "remove" and installed:
        # Never overwrite updates or edits elsewhere in PoB.
        if script.read_bytes() != raw:
            return "unsupported", None
        _write(script, original)
        return "off", None
    if action == "update" and not installed:
        return "off", None
    if (action == "install" and not installed) or action == "update":
        if action == "install":
            folder.mkdir(exist_ok=True)
        backup = folder / "TradeQuery.lua.bak"
        if _linked(backup) or backup.exists() and (not backup.is_file() or backup.read_bytes() != original):
            return "unsupported", None
        if not backup.exists():
            if installed:
                return "unsupported", None
            _write(backup, original)
        extension = (ROOT / "data/pob-trader.lua").read_bytes().replace(b"\r\n", b"\n")
        block = b"\n".join((_START, extension.rstrip(), _END, b""))
        newline = b"\r\n" if b"\r\n" in original else b"\n"
        anchor = _ANCHOR.replace(b"\n", newline)
        if original.count(anchor) != 1 or script.read_bytes() != raw:
            return "unsupported", None
        updated = original.replace(anchor, block.replace(b"\n", newline) + anchor)
        if installed:
            if updated == raw:
                return "restart", folder
            # Only replace the known previous block at its original anchor.
            # Preserve the installation's existing backup byte for byte.
            prior, end, tail = rest.partition(_END)
            if (not end or start != original.partition(anchor)[0] or tail != newline + original[len(start):]
                    or hashlib.sha256(prior.replace(b"\r\n", b"\n").strip()).hexdigest() != _RARE_ONLY):
                return "unsupported", None
        _write(script, updated)
        return "restart", folder
    return (_status(folder), folder) if installed else ("off", None)


def trader_action(exe, payload):
    if set(payload) != {"action"} or payload["action"] not in ("status", "install", "update", "remove"):
        raise TypeError
    # Status is a read of atomically replaced files. Never wait behind a market request.
    if payload["action"] == "status":
        state, folder = _configure(exe, "status")
        status = {"state": state}
        # Older installed extensions only understand rare equipment. Ask
        # the running copy, not the version on disk awaiting a restart.
        if folder and state == "ready" and _read(folder / "status.json", 256).get("supplies") is True:
            status["supplies"] = True
        return status
    with _LOCK:
        state, _ = _configure(exe, payload["action"])
    return {"state": state}


class TraderUnavailable(Exception):
    """Public status code only. Never forward a native error body or session data."""


def request(exe, league, queries, *, verify=False):
    with _LOCK:
        state, folder = _configure(exe, "status")
        if verify and state == "paused" and folder:
            # PoB heartbeats can stall while minimised or busy. Allow the
            # player to resume it without issuing a duplicate market request.
            until = time.monotonic() + 15
            while state == "paused" and time.monotonic() < until:
                time.sleep(.25)
                state = _status(folder)
        if state != "ready":
            raise TraderUnavailable(state)
        nonce = secrets.token_hex(16)
        inbox, out = folder / "request.json", folder / (nonce + ".json")
        now = int(time.time())
        ttl = 45 if verify else 75
        payload = dict(id=nonce, league=league, queries=queries, verify=verify, expires=now + ttl)
        data = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        if not 1 <= len(queries) <= 4 or len(data) > 131072:
            raise TraderUnavailable("failed")
        deadline = time.monotonic() + ttl
        _write(inbox, data)
        try:
            while time.monotonic() < deadline:
                time.sleep(0.25)
                if not out.is_file():
                    if not verify and _status(folder) == "paused":
                        raise TraderUnavailable("paused")
                    continue
                result = _read(out, 2 * 1024 * 1024)
                if result.get("id") != nonce:
                    raise TraderUnavailable("failed")
                rows = result.get("rows")
                if result.get("error") == "login":
                    raise TraderUnavailable("login")
                if (verify or not rows) and result.get("error") == "timeout":
                    raise TraderUnavailable("timeout")
                if verify and result.get("error"):
                    raise TraderUnavailable("failed")
                if (not isinstance(rows, list) or not rows or len(rows) > len(queries) or any(
                        not isinstance(r, dict) or type(r.get("time")) is not int
                        or not now <= r["time"] <= int(time.time()) + 1 for r in rows)):
                    raise TraderUnavailable("failed")
                return rows
            raise TraderUnavailable("paused" if _status(folder) == "paused" else "timeout")
        finally:
            if _read(inbox, 131072).get("id") == nonce:
                inbox.unlink(missing_ok=True)
            out.unlink(missing_ok=True)
