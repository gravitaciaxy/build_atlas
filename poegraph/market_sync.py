"""Local, opt-in collection of complete economy observations with an HTTP cache."""
import json
import threading
import time

from tools.fetch_market import fetch
from .market import DEFAULT_LEAGUE
from .market_data import ALL, atomic_write, normalise, overview_url, prices, save_prices


INTERVAL = 6 * 3600
CONTACT = "https://github.com/gravitaciaxy/build_atlas/issues"


def collect(folder, read, stopped, progress):
    """Keep earlier complete snapshots on any cancellation or upstream error."""
    groups = {}
    for category in ALL:
        if stopped():
            return None
        url = overview_url(DEFAULT_LEAGUE, category)
        row = read(url, CONTACT, cache=folder / "responses")
        if row["source"] != url:
            raise ValueError("Wrong category in the response cache")
        values = normalise(category, row["data"])
        if not values["rows"]:
            raise ValueError("Empty price category")
        groups[category] = {k: row[k] for k in ("observed", "source", "sha256", "etag")} | values
        progress(len(groups))
    return None if stopped() else groups


class MarketUpdates:
    def __init__(self, profile, read=fetch):
        self.folder = profile / "market"
        self.settings = self.folder / "settings.json"
        self.lock = threading.RLock()
        self.shutdown = threading.Event()
        self.read = read
        self.running = self.failed = self.automatic = False
        self.count = self.checked = 0
        self.key = None
        try:
            data = json.loads(self.settings.read_text("utf8"))
            self.checked = min(int(time.time()), max(0, int(data["checked"])))
            self.automatic = data["automatic"] is True
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            pass

    def _save(self):
        atomic_write(self.settings, json.dumps(dict(checked=self.checked, automatic=self.automatic)).encode())

    def snapshot(self):
        with self.lock:
            return dict(running=self.running, automatic=self.automatic, failed=self.failed,
                        count=self.count, total=len(ALL), key=self.key, checked=self.checked,
                        retryAt=self.checked + 3600, nextAt=self.checked + INTERVAL)

    def action(self, request):
        with self.lock:
            if request == {"action": "check"}:
                self.check(manual=True)
            elif (set(request) == {"action", "automatic"} and request["action"] == "configure"
                  and type(request["automatic"]) is bool):
                self.automatic = request["automatic"]
                self._save()
                if self.automatic:
                    self.check()
            else:
                raise ValueError("Invalid market update request")
            return self.snapshot()

    def check(self, manual=False):
        with self.lock:
            if self.running or self.shutdown.is_set() or not (manual or self.automatic):
                return
            now = int(time.time())
            if now < self.checked + (3600 if manual else INTERVAL):
                return
            self.checked = now
            self._save()
            self.running, self.failed, self.count = True, False, 0
            threading.Thread(target=self._update, args=(manual,), name="price-archive", daemon=True).start()

    def _update(self, manual):
        def stopped():
            return self.shutdown.is_set() or not (self.automatic or manual)
        def progress(count):
            with self.lock:
                self.count = count
        try:
            groups = collect(self.folder, self.read, stopped, progress)
            with self.lock:
                if groups and not stopped():
                    path = save_prices(DEFAULT_LEAGUE, groups, self.folder)
                    self.key = prices(path)["key"]
        except Exception:
            with self.lock:
                self.failed = True
        finally:
            with self.lock:
                self.running = False

    def start(self):
        def poll():
            while not self.shutdown.is_set():
                try:
                    self.check()
                except OSError:
                    self.failed = True
                self.shutdown.wait(60)
        threading.Thread(target=poll, name="price-poll", daemon=True).start()

    def stop(self):
        self.shutdown.set()
