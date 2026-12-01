"""Download the wikitext of NBA season pages from the Wikipedia API (no key), one at a time,
a few seconds apart, into a cache folder.

    python scripts/fetch_wikipedia_modern.py <cache_dir> [first_start_year] [last_start_year]

Defaults: 2001-02 to the current season. The nightly job passes `current` (only this season).
Then: python scripts/parse_wikipedia_modern.py <cache_dir>  -> data/wiki_modern.json
"""
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

UA = "HoopsMaticAwardsBuild/1.0 (https://hoopsmatic.com/awards/; nightly data pull)"
RAW = "https://en.wikipedia.org/w/index.php"


def current_start_year(today=None):
    t = today or date.today()
    return t.year if t.month >= 8 else t.year - 1


def season_title(y):
    return f"{y}–{str(y + 1)[-2:]} NBA season"


def fetch(title):
    # index.php?action=raw: the plain wikitext (the API endpoint is often rate-limited for CI ranges)
    q = urllib.parse.urlencode({"title": title, "action": "raw"})
    req = urllib.request.Request(f"{RAW}?{q}", headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=60) as r:
        text = r.read().decode("utf-8")
    if len(text) < 1000 or "NBA" not in text:
        raise ValueError("short or unexpected page")
    return text


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    cur = current_start_year()
    if len(sys.argv) > 2 and sys.argv[2] == "current":
        lo = hi = cur
    else:
        lo = int(sys.argv[2]) if len(sys.argv) > 2 else 2001
        hi = int(sys.argv[3]) if len(sys.argv) > 3 else cur
    for y in range(lo, hi + 1):
        f = out / f"{y}-{str(y + 1)[-2:]}.wikitext"
        if y < cur and f.exists() and f.stat().st_size > 1000:
            continue                       # past seasons do not change; the current one is refetched
        wait = 20
        for attempt in range(8):
            try:
                f.write_text(fetch(season_title(y)), encoding="utf-8")
                print("ok", f.name)
                break
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, KeyError, ValueError) as e:
                print("retry", f.name, e)
                time.sleep(wait)
                wait = min(wait * 2, 300)
        time.sleep(8)


if __name__ == "__main__":
    main()
