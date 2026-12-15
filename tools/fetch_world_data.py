"""Download or revalidate the pinned RePoE 1.0.0.4 world table."""
import argparse
import gzip
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poegraph.world_data import ARCHIVE, SOURCE, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, help="Local copy of the exact JSON source")
    args = parser.parse_args()
    if args.file:
        raw = args.file.read_bytes()
    else:
        with urlopen(SOURCE, timeout=30) as response:
            raw = response.read(4 * 1024 * 1024)
    areas = records(raw)
    with tempfile.NamedTemporaryFile(dir=ARCHIVE.parent, delete=False) as out:
        path = Path(out.name)
        out.write(gzip.compress(raw, mtime=0))
    try:
        path.replace(ARCHIVE)
    finally:
        path.unlink(missing_ok=True)
    print(ARCHIVE, len(areas), "retained records")


if __name__ == "__main__":
    main()
