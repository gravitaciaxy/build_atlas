"""Verify and pack frozen RePoE tables. Run with python -m tools.fetch_item_data."""
import argparse
import gzip
import subprocess
from poegraph.game_items import ARCHIVE, BASE, BLOBS, checked, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached",action="store_true")
    args = parser.parse_args()
    ARCHIVE.mkdir(exist_ok=True)
    for name in BLOBS:
        cache=ROOT/".cache"/f"repoe-{name}.json"
        cache.parent.mkdir(exist_ok=True)
        if not args.cached:
            subprocess.run(["curl.exe","--fail","--retry","2","--max-time","90","-o",str(cache),
                            BASE+name+".json"],check=True)
        raw=cache.read_bytes()
        rows=checked(name,raw)
        target=ARCHIVE/f"{name}.json.gz"
        tmp=target.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(raw,compresslevel=7,mtime=0))
        tmp.replace(target)
        print(name,len(rows))


if __name__=="__main__":
    main()
