"""Download the public nba-player-data files the build reads into data/source/.
No keys or tokens. Used by the nightly GitHub Action and by hand."""
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/jsierrahoopshype/nba-player-data/main/"
FILES = ["awards.json", "awardVotes.json", "bio.json", "player-headshots.json"]
OUT = Path(__file__).resolve().parent.parent / "data" / "source"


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
