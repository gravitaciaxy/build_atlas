"""Windows desktop lifecycle. File picker results only travel over the child pipes."""
from contextlib import closing
import ctypes
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading

from . import local_character
from .account import Account
from .build import CURRENT
from .i18n import Language, english
from .server import Handler, LocalServer
from .store import ROOT, connect, latest
from .tracking import Tracker, find_log
from .updates import ReleaseChecker


PORT = 18726  # Keep a stable WebView2 origin for localStorage and IndexedDB.
HOST = ROOT / "desktop" / "AtlasWindow.exe"


class DesktopHandler(Handler):
    def parse_request(self):
        if not super().parse_request():
            return False
        key = self.headers.get("X-Atlas-Desktop", "").encode("latin1")
        if not hmac.compare_digest(key, self.server.session_key):
            self.send_error(403)
            return False
        return True

    def log_message(self, *args):
        # A windowed executable has no stderr.
        pass


def valid_path(kind, path):
    if not local_character._local(path) or not path.name:
        return False
    try:
        if kind == "builds":
            return local_character._safe_directory(path)
        return (kind == "log" and path.name.lower() == "client.txt"
                and local_character._safe_directory(path.parent)
                and not local_character._linked(path.lstat()) and path.is_file())
    except (ValueError, OSError):
        return False


class DesktopFiles:
    """Choose one local log and optionally override the bounded PoB save search."""
    def __init__(self, profile, server):
        self.file = profile / "paths.json"
        self.server = server
        self.custom = {}
        try:
            saved = json.loads(self.file.read_text("utf8"))
            if isinstance(saved, dict):
                for kind in ("log", "builds"):
                    raw = saved.get(kind)
                    if isinstance(raw, str) and "\0" not in raw:
                        path = Path(raw)
                        if local_character._local(path) and path.name and (
                                kind == "builds" or path.name.lower() == "client.txt"):
                            self.custom[kind] = path
        except (OSError, ValueError):
            pass
        server.builds_folder = self.custom.get("builds")

    def snapshot(self):
        result = {"type": "paths"}
        for kind in ("log", "builds"):
            path = self.custom.get(kind)
            if path is None:
                if kind == "log":
                    path = self.server.tracker.tail.path
                else:
                    roots = list(local_character._roots())
                    path = next((p for p in roots if valid_path(kind, p)), None)
                    if not path and roots:
                        path = roots[0]
            result[kind] = dict(path=str(path) if path else "", custom=kind in self.custom,
                                available=bool(path and valid_path(kind, path)))
        return result

    def command(self, line):
        action, _, value = line.partition("\t")
        operation, _, kind = action.partition("-")
        if operation not in {"auto", "pick"} or kind not in {"log", "builds"}:
            return self.snapshot()
        updated = self.custom.copy()
        if operation == "pick":
            if not value:  # cancelled
                return self.snapshot()
            path = Path(value)
            if not valid_path(kind, path):
                message = ("Выбери локальный файл Client.txt из папки logs." if kind == "log"
                           else "Выбери локальную папку с XML. Сетевые папки и ссылки не подходят.")
                return dict(self.snapshot(), error=message)
            updated[kind] = path
        else:
            updated.pop(kind, None)
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: str(v) for k, v in updated.items()}), encoding="utf8")
            tmp.replace(self.file)
            self.custom = updated
            if kind == "log":
                self.server.tracker.set_log(updated.get("log") or find_log())
            else:
                self.server.builds_folder = updated.get("builds")
        except OSError:
            return dict(self.snapshot(), error="Не удалось сохранить выбор. Проверь доступ к папке приложения.")
        return self.snapshot()


def bridge(window, server, files):
    try:
        window.stdin.write(server.session_key.decode("ascii") + "\n")
        window.stdin.flush()
        for line in window.stdout:
            response = files.command(line.rstrip("\r\n"))
            if server.language.current == "en" and response.get("error"):
                response["error"] = english(response["error"])
            window.stdin.write(json.dumps(response) + "\n")
            window.stdin.flush()
    except OSError:
        pass  # The user closed the window.


def desktop_language(profile):
    primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff
    return Language(profile, default="ru" if primary == 0x19 else "en")


def run():
    from .overlay import Overlay
    profile = Path(os.environ["LOCALAPPDATA"]) / "Build Atlas"
    profile.mkdir(exist_ok=True, parents=True)
    with closing(connect(readonly=True)) as db:
        latest(db, CURRENT.game)
    try:
        server = LocalServer(("127.0.0.1", PORT), DesktopHandler)
    except OSError as exc:
        raise RuntimeError(f"Build Atlas уже открыт или порт {PORT} занят. "
                           "Закрой другое окно приложения и повтори запуск.") from exc
    with server:
        server.language = desktop_language(profile)
        server.session_key = secrets.token_hex(32).encode("ascii")
        # A browser OAuth callback cannot share the desktop session.
        server.account = Account(PORT, client="", contact="")
        server.updates = ReleaseChecker(profile)
        server.enable_meta(profile)
        files = DesktopFiles(profile, server)
        state = profile / "tracker.json"
        first_run = not state.exists()
        server.tracker = Tracker(path=files.custom.get("log"), statefile=state)
        if first_run:
            if server.tracker.state["levelManual"]:
                server.tracker.change("level", 1)
            server.tracker.change("overlay", False)
        overlay = Overlay(server.tracker, server.language)
        with subprocess.Popen([str(HOST), str(PORT), str(profile / "WebView2")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                              cwd=HOST.parent, creationflags=subprocess.CREATE_NO_WINDOW) as window:
            def check_window():
                if window.poll() is not None:
                    overlay.root.quit()
                else:
                    overlay.root.after(200, check_window)

            threading.Thread(target=server.serve_forever, args=(.1,), daemon=True).start()
            threading.Thread(target=bridge, args=(window, server, files), daemon=True).start()
            try:
                overlay.root.after(200, check_window)
                overlay.run()
            finally:
                server.shutdown()
                overlay.root.destroy()
                if window.poll() is None:
                    window.terminate()
            if window.returncode:
                raise RuntimeError("Не удалось открыть окно Build Atlas. Проверь, что архив полностью "
                                   "распакован и установлен Microsoft Edge WebView2 Runtime.")


def main():
    try:
        run()
    except Exception as exc:
        if not getattr(sys, "frozen", False):
            raise
        language = desktop_language(Path(os.environ["LOCALAPPDATA"]) / "Build Atlas")
        message = english(str(exc)) if language.current == "en" else str(exc)
        ctypes.windll.user32.MessageBoxW(None, message, "Build Atlas", 0x10)
        return 1
    return 0
