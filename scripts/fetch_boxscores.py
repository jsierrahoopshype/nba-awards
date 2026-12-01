"""Download the public aderoa/nba-boxscores game logs into a cache folder (not committed).

    python scripts/fetch_boxscores.py [cache_dir] [first_end_year] [last_end_year]

Defaults: cache/boxscores, every season 1947 to the current one. Files already in the cache are
kept, except the current season's, which is downloaded again. A season the repo doesn't have yet
(404) is skipped. One request at a time.
"""
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

BASE = "https://raw.githubusercontent.com/aderoa/nba-boxscores/main/data/{}/{}.ndjson"
ROOT = Path(__file__).resolve().parent.parent


def current_end_year(t=None):
    t = t or date.today()
    return t.year + 1 if t.month >= 8 else t.year


def main():
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "cache" / "boxscores"
    cur = current_end_year()
    lo = int(sys.argv[2]) if len(sys.argv) > 2 else 1947
    hi = int(sys.argv[3]) if len(sys.argv) > 3 else cur
    cache.mkdir(parents=True, exist_ok=True)
    for y in range(lo, hi + 1):
        for f in ("games", "boxscores"):
            out = cache / f"{y}-{f}.ndjson"
            if out.exists() and out.stat().st_size > 100 and y < cur - 1:
                continue
            req = urllib.request.Request(BASE.format(y, f), headers={"User-Agent": "hoopsmatic-awards-build"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    print("not published yet:", y, f)
                    break
                raise
            out.write_bytes(data)
            print("ok", out.name, len(data))


if __name__ == "__main__":
    main()
