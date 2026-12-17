"""Install or undo the optional snapshot checkbox in local PoB 2 v0.26.0."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile


TAB_SHA256 = "3321519dbea45fce75b49ed208361a2993e70ec57176e411db0367d563cc3b7f"
API_SHA256 = "aa4f957ce928b2d04a8b58a5e26d80868b14b7fc45db2eca7e5f334b9b1111c2"
# Exact snapshot-only patch from be4eeeb, normalized to LF.
SNAPSHOT_SHA256 = "7f0ac011f2c8f9821232db41aff1af4b6a083ef97d2f56c5076184bb394de7f9"
# The first editor patch could apply a cached response on explicit Sync.
EDITOR_SHA256 = "eaeddaba3e1554ae1a31e6a97b541eb143a908b070af938f68a366f9ea45f51c"
# Before the per-character level lookup only the last party event was read.
LAST_EVENT_SHA256 = "a804dd2d7e62da03a21ab81d252ddd2150bbb42cbaf1d193327732499e7ec182"
# Before the editor read free quest passives it relied on quest_stats alone.
QUEST_STATS_ONLY_SHA256 = "cb1a1a97f8075488478ce698a2d6aa5eb0d1a755d4b36153911f056c56a5f346"
ANCHOR = b"\t-- Build import/export\n"
BACKUP = "ImportTab.lua.before-auto-refresh-0.26.0.bak"


def _read(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024 * 1024
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Expected a regular local file: {path.name}")
    return path.read_bytes()


def _hash(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def patched(original):
    if _hash(original) != TAB_SHA256:
        raise ValueError("Expected the original ImportTab.lua from PoB 2 v0.26.0.")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    anchor = ANCHOR.replace(b"\n", newline)
    if original.count(anchor) != 1:
        raise ValueError("Unexpected line endings in ImportTab.lua.")
    snippet = Path(__file__).with_suffix(".lua").read_text("utf8").strip("\n").encode()
    return original.replace(anchor, snippet.replace(b"\n", newline) + newline * 2 + anchor)


def _replace(path, before, after):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if _read(path) != before:
            raise ValueError("PoB changed during installation. Please retry.")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def configure(root, action):
    if action not in {"install", "status", "remove"}:
        raise ValueError("Invalid action.")
    folder = root / "Classes"
    for path in (*reversed(folder.parents), folder):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Select a local PoB installation without links.")
    tab, backup = folder / "ImportTab.lua", folder / BACKUP
    current = _read(tab)
    clean = _hash(current) == TAB_SHA256
    if clean and action != "install":
        return "Auto-refresh is not installed."
    if action == "install":
        if (b'<Version number="0.26.0"' not in _read(root / "manifest.xml")
                or _hash(_read(folder / "PoEAPI.lua")) != API_SHA256):
            raise ValueError("This option requires Windows PoB 2 v0.26.0.")
    if clean:
        updated = patched(current)
        try:
            with backup.open("xb") as stream:
                stream.write(current)
        except FileExistsError:
            pass
        if _read(backup) != current:
            raise ValueError("The existing backup differs. No files replaced.")
        _replace(tab, current, updated)
        return f"Installed. Backup: {backup}\nRestart PoB 2 and select Auto-refresh (3 min) in Character Import."
    if not backup.exists():
        raise ValueError("Unrecognized ImportTab.lua. No files replaced.")
    original = _read(backup)
    updated = patched(original)
    installed = _hash(current)
    if installed in (SNAPSHOT_SHA256, EDITOR_SHA256, LAST_EVENT_SHA256, QUEST_STATS_ONLY_SHA256):
        if action == "install":
            _replace(tab, current, updated)
            return "Updated. Restart PoB 2 and select Sync editor in Character Import."
        if action == "status":
            if installed in (EDITOR_SHA256, LAST_EVENT_SHA256, QUEST_STATS_ONLY_SHA256):
                return "An earlier Sync editor is installed. Run pob-refresh.cmd to update."
            return "Snapshot-only auto-refresh is installed. Run pob-refresh.cmd to add Sync editor."
    elif updated != current:
        raise ValueError("Unrecognized ImportTab.lua. No files replaced.")
    if action == "remove":
        _replace(tab, current, original)
        return "Original ImportTab.lua restored. Restart PoB 2."
    return "Auto-refresh is installed."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--remove", dest="action", action="store_const", const="remove")
    group.add_argument("--status", dest="action", action="store_const", const="status")
    args = parser.parse_args()
    try:
        root = Path(os.environ.get("APPDATA", "")) / "Path of Building Community (PoE2)"
        if sys.platform != "win32" or not root.is_absolute() or root.drive.startswith("\\"):
            raise ValueError("A local Windows installation of PoB 2 is required.")
        print(configure(root, args.action or "install"))
    except (OSError, ValueError) as error:
        parser.exit(1, f"PoB 2: {error}\n")


if __name__ == "__main__":
    main()
