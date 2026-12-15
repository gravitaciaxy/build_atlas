"""Refresh the bundled public catalogue, or replace private PoB references."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poegraph.guide_sources import Catalogue, from_pob
from poegraph.market_data import atomic_write
from poegraph.meta_sync import refresh
from poegraph.passive_meta import LOCAL, SNAPSHOT, TREE_VERSION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--refresh", action="store_true", help="Discover and update supported public guides")
    mode.add_argument("--pob", nargs="+", type=Path, help="Replace local sample from PoB exports")
    args = parser.parse_args()
    if args.refresh:
        data, _, status = refresh(json.loads(SNAPSHOT.read_text("utf8")), manual=True)
        print(status)
        destination = SNAPSHOT
    else:
        catalogue = Catalogue()
        today = datetime.now(timezone.utc).date().isoformat()
        guides = {}
        for path in args.pob:
            row = from_pob(catalogue, path.read_text("utf8"), today)
            guides[row["skill"], tuple(row["nodes"])] = row
        data = dict(treeVersion=TREE_VERSION, league="", date=today, guides=list(guides.values()))
        destination = LOCAL
    atomic_write(destination, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    print(f"{len(data['guides'])} trees saved")


if __name__ == "__main__":
    main()
