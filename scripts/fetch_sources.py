"""Download the public nba-player-data files the build reads into data/source/.
No keys or tokens. Used by the nightly GitHub Action and by hand."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import sneakers

BASE = "https://raw.githubusercontent.com/jsierrahoopshype/nba-player-data/main/"
FILES = ["awards.json", "awardVotes.json", "bio.json", "player-headshots.json"]
OUT = Path(__file__).resolve().parent.parent / "data" / "source"


HEADSHOT = "https://hoopsmatic.com/img/nba-headshots/players/headshots/face-fill/{}.webp"


def check_headshots():
    """data/source/headshot_check.json: headshot id -> whether the face-fill file exists.
    Only ids not checked before are requested, so a nightly run makes a handful of requests."""
    f = OUT / "headshot_check.json"
    try:
        known = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    stems = set(json.loads((OUT / "player-headshots.json").read_text(encoding="utf-8")).values())
    new = sorted(s for s in stems if s not in known)
    for stem in new[:300]:
        req = urllib.request.Request(HEADSHOT.format(stem), method="HEAD",
                                     headers={"User-Agent": "hoopsmatic-awards-build"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                known[stem] = r.status == 200 and r.headers.get("Content-Type", "").startswith("image/")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                known[stem] = False
        except OSError:
            pass                                   # network hiccup: try again next run
    f.write_text("{\n" + ",\n".join(f"{json.dumps(k)}:{json.dumps(v)}" for k, v in sorted(known.items())) + "\n}\n",
                 encoding="utf-8")
    print("headshots checked:", len(new), "new")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        req = urllib.request.Request(BASE + name, headers={"User-Agent": "hoopsmatic-awards-build"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
        data = json.loads(raw.decode("utf-8"))          # refuse to save anything that isn't JSON
        if not data:
            sys.exit(f"{name}: empty, keeping the previous copy")
        # stable formatting so a nightly run only diffs when the data changes
        (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
        print("ok", name, len(data))
    print(sneakers.refresh(OUT / "sneakers.json"))      # never stops the build: the committed copy stays
    check_headshots()
    # rsStats.json is 15 MB; keep only player, season and franchise code
    req = urllib.request.Request(BASE + "rsStats.json", headers={"User-Agent": "hoopsmatic-awards-build"})
    with urllib.request.urlopen(req, timeout=300) as r:
        rs = json.loads(r.read().decode("utf-8"))
    slim = sorted({(x["PLAYER"], int(x["YEAR"]), x["TEAM"]) for x in rs if x.get("PLAYER") and x.get("TEAM")},
                  key=lambda t: (t[1], t[0], t[2]))
    if len(slim) < 20000:
        sys.exit("rsStats.json looks truncated, keeping the previous copy")
    (OUT / "player_season_teams.json").write_text(
        "[\n" + ",\n".join(json.dumps(list(t), ensure_ascii=False) for t in slim) + "\n]\n", encoding="utf-8")
    print("ok player_season_teams.json", len(slim))


if __name__ == "__main__":
    main()
