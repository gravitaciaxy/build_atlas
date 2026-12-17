"""Build a self-contained Windows x64 ZIP from a prepared Build Atlas checkout."""
import hashlib
import json
from importlib.metadata import distribution
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

from poegraph import __version__
from poegraph.build import CURRENT, prepare, ready
from poegraph.market_data import prices
from poegraph.server import STATIC
from poegraph.store import ROOT, DB
from tools.desktop_graph import export_graph

CACHE = ROOT / ".cache/desktop"
ZIP = ROOT / "dist/BuildAtlas-Windows-x64.zip"
ICON = ROOT / "desktop/atlas.ico"
SDK_VERSION = "1.0.3537.50"
SDK_HASH = "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa"


def native_window(target):
    package = CACHE / "webview2.nupkg"
    if not package.exists() or hashlib.sha256(package.read_bytes()).hexdigest() != SDK_HASH:
        url = ("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/"
               f"{SDK_VERSION}/microsoft.web.webview2.{SDK_VERSION}.nupkg")
        with urlopen(url, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SDK_HASH:
            raise ValueError("Unexpected WebView2 SDK checksum")
        package.write_bytes(data)
    assemblies = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"]
    target.mkdir(parents=True, exist_ok=True)
    with ZipFile(package) as sdk:
        for path in ["build/native/x64/WebView2Loader.dll", "LICENSE.txt", "NOTICE.txt",
                     *("lib/net462/" + name for name in assemblies)]:
            (target / Path(path).name).write_bytes(sdk.read(path))
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
                    "/codepage:65001", "/win32icon:" + str(ICON), "/out:AtlasWindow.exe",
                    *("/reference:" + name for name in assemblies), ROOT / "desktop/AtlasWindow.cs"],
                   cwd=target, check=True)


def freeze(staging):
    subprocess.run([sys.executable, "-m", "PyInstaller", "--windowed", "--onedir", "--noupx",
                    "--log-level", "WARN", "--name", "BuildAtlas", "--icon", ICON,
                    "--paths", ROOT, "--specpath", CACHE, "--workpath", CACHE / "work",
                    "--distpath", staging, ROOT / "tools/desktop_entry.py"], cwd=ROOT, check=True)
    return staging / "BuildAtlas"


def verified_report(graph):
    """Verify tests, program inputs and the exact set of exported snapshots."""
    from contextlib import closing
    from poegraph.history import releases
    from poegraph.store import connect
    from poegraph.verify import source_digest
    proof = ROOT / "var/verification.json"
    try:
        result = json.loads(proof.read_text("utf8"))
        with closing(connect(graph, readonly=True)) as db:
            required = {(s["sid"], s["digest"]) for s in releases(db)}
        if (result.get("version") == __version__ and result.get("source_sha256") == source_digest()
                and result["failures"] == [] and result["tests"]["successful"] and result["tests"]["run"] > 0
                and result["tests"]["skipped"] == 0 and result["lua"]
                and required and required == {(s["sid"], s["digest"]) for s in result["observations"]}):
            return proof
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        pass
    return None


def populate(app, graph):
    """Allowlist bundled data. Never copy a working var, user profile or cache tree."""
    internal = app / "_internal"

    def copy(source, relative):
        target = internal / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    native_window(internal / "desktop")
    copy(graph, "var/poe.sqlite3")
    # Include the proof only if its exact set of snapshot hashes matches
    # the exported database. Build paths and user files stay outside the ZIP.
    proof = verified_report(graph)
    if not proof:
        raise RuntimeError("The code or data changed. Run verify.cmd again before packaging.")
    copy(proof, "var/verification.json")
    for filename in {name for name, mime in STATIC.values()}:
        copy(ROOT / "web" / filename, "web/" + filename)
    translations = sorted((ROOT / "locales/en").glob("*.json"))
    if not translations:
        raise ValueError("Missing English translations")
    for path in translations:
        copy(path, path.relative_to(ROOT))
    for name in ("art/display.json", "art/passives.json", "art/sources.json",
                 "campaign.json", "hubs.json", "signals.json", "routes12.json", "routes36.json",
                 "example.xml", "example-sets.json", "pob-trader.lua", "market/guides.json", "market/meta.json", "passive_meta.json",
                 "wiki-drops-1.0.json", "atlas-layout-1.0.json"):
        copy(ROOT / "data" / name, "data/" + name)
    batches = list((ROOT / "data/market").glob("????-??-??T??????-*.json.gz"))
    if not batches:
        raise ValueError("Missing price data")
    for path in batches:
        prices(path)  # Require the expected snapshot format and checksum.
        copy(path, path.relative_to(ROOT))

    # Only checked-in Lua sources and the two native modules used for headless
    # calculations. No PoB profiles, updater, full GUI, artwork or .git data.
    pob = CURRENT.checkout
    tracked = subprocess.check_output(["git", "-C", pob, "ls-files", "-z", "--",
                                       "src", "runtime/lua"]).decode("utf8").split("\0")
    for name in ["manifest.xml", "LICENSE.md", "runtime/lua51.dll", "runtime/lua-utf8.dll",
                 *(p for p in tracked if p.endswith(".lua") and (pob / p).is_file())]:
        copy(pob / name, ".cache/pob/" + name)
    python = Path(sys.base_prefix)
    copy(python / "LICENSE.txt", "licenses/Python.txt")
    copy(python / "tcl/tk8.6/license.terms", "licenses/Tk.txt")
    lupa = distribution("lupa")
    copy(next(lupa.locate_file(p) for p in lupa.files if str(p).endswith("/licenses/LICENSE.txt")),
         "licenses/Lupa.txt")
    for name in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copyfile(ROOT / name, app / name)
    for notice in (ROOT / "licenses").glob("*.txt"):
        copy(notice, notice.relative_to(ROOT))
    for name in ("START.txt", "START.en.txt"):
        instructions = (ROOT / "desktop" / name).read_text("utf8")
        (app / name).write_text(f"Build Atlas v{__version__}\n" + instructions, encoding="utf-8-sig")


def archive(app):
    # Verify the bundled data, frozen workers and leveling plans together.
    # A successful single-character calculation is insufficient to distribute a ZIP.
    result = subprocess.run([app / "BuildAtlas.exe", "--check-classes"],
                            cwd=app, capture_output=True, timeout=600,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    print(result.stdout.decode("utf8", "replace"), flush=True)
    if result.returncode or b"ALL_CLASSES_OK" not in result.stdout.splitlines():
        raise RuntimeError("Packaged class checks failed. ZIP was not created.")
    ZIP.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ZIP.parent) as temp:
        target = Path(temp) / ZIP.name
        with ZipFile(target, "w", ZIP_DEFLATED, compresslevel=6) as output:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    output.write(path, path.relative_to(app.parent))
        with ZipFile(target) as output:
            if output.testzip():
                raise RuntimeError("ZIP check failed")
        target.replace(ZIP)
    with ZIP.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    ZIP.with_suffix(".zip.sha256").write_text(f"{digest}  {ZIP.name}\n", encoding="ascii", newline="\n")
    print(f"Build Atlas v{__version__}: {ZIP} ({ZIP.stat().st_size:,} bytes)")


def main():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise RuntimeError("Build with Windows x64 Python")
    if not ready():
        raise RuntimeError("Run python -m poegraph.build --ensure first")
    prepare(CURRENT)
    if not verified_report(DB):
        subprocess.run([sys.executable, "-u", "-m", "poegraph.verify", "--full", "--report"],
                       cwd=ROOT, check=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as staging:
        graph = export_graph(DB, Path(staging) / "poe.sqlite3")
        app = freeze(Path(staging))
        populate(app, graph)
        archive(app)


if __name__ == "__main__":
    main()
