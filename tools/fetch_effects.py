"""Fetch only the locked public RePoE effects and skill gem tables."""
import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from poegraph.external_effects import REVISION, VERSION, DIGESTS, MANIFEST, archive, verify

REMOTE = f"https://raw.githubusercontent.com/repoe-fork/poe2/{REVISION}/"


def download(name):
    url = REMOTE + name
    # Prefer the OS trust store on Windows. The URI is from the pinned list above.
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if shell:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command",
                            "$ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; "
                            f"Invoke-WebRequest -UseBasicParsing -Uri '{url}' -TimeoutSec 90 -OutFile raw"],
                           cwd=tmp, check=True, timeout=100)
            return (Path(tmp) / "raw").read_bytes()
    with urlopen(url, timeout=90) as r:
        return r.read(40 * 1024 * 1024)


def refresh(cached=False):
    if not cached and download("exported-version.txt").decode("utf8").strip() != VERSION:
        raise ValueError("Unexpected RePoE release")
    manifest = {"version": VERSION, "revision": REVISION, "tables": {}}
    outputs = {}
    for table in DIGESTS:
        if cached:
            path = ROOT / ".cache" / f"repoe-{VERSION}-{table}.json"
            raw = path.read_bytes()
            stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        else:
            raw = download(f"data/{table}.json")
            stamp = datetime.now(timezone.utc)
        verify(table, raw)
        manifest["tables"][table] = {"observed_utc": stamp.isoformat(timespec="seconds"),
                                     "sha256": DIGESTS[table]}
        outputs[archive(table)] = gzip.compress(raw, compresslevel=7, mtime=0)
        print(table, len(raw), "bytes", DIGESTS[table])
    outputs[MANIFEST] = (json.dumps(manifest, indent=2) + "\n").encode()
    for path, data in outputs.items():
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true", help="Read previously fetched .cache/repoe-*.json")
    refresh(parser.parse_args().cached)
