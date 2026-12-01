"""One-off: download the wikitext of the 1983-84 .. 2000-01 NBA season pages
from the Wikipedia API (no key) into a cache folder, slowly and politely.

Usage: python scripts/fetch_wikipedia_raw.py <cache_dir>
Then: python scripts/parse_wikipedia_weekly.py <cache_dir>  -> data/real_weekly_monthly.json
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "HoopsMaticAwardsBuild/1.0 (https://hoopsmatic.com/awards/; one-off data pull)"
API = "https://en.wikipedia.org/w/api.php"


def season_title(y):
    return f"{y}–{str(y + 1)[-2:]} NBA season"


def fetch(title):
    q = urllib.parse.urlencode({"action": "parse", "page": title, "prop": "wikitext",
                                "format": "json", "formatversion": "2", "redirects": "1",
                                "maxlag": "5"})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))["parse"]["wikitext"]


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    wait = 30
    for y in range(1983, 2001):
        f = out / f"{y}-{str(y + 1)[-2:]}.wikitext"
        if f.exists() and f.stat().st_size > 1000:
            continue
        for attempt in range(12):
            try:
                f.write_text(fetch(season_title(y)), encoding="utf-8")
                print("ok", f.name, flush=True)
                wait = 30
                time.sleep(5)
                break
            except urllib.error.HTTPError as e:
                ra = e.headers.get("Retry-After")
                w = int(ra) if (ra and ra.isdigit()) else wait
                print("http", e.code, f.name, "sleep", w, flush=True)
                time.sleep(w)
                wait = min(wait * 2, 600)
            except Exception as e:  # network hiccup
                print("err", f.name, e, flush=True)
                time.sleep(wait)
        else:
            print("gave up", f.name, flush=True)


if __name__ == "__main__":
    main()
