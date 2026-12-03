"""Per-player game lines from Ramiro Bentes' public NBA play-by-play
(https://github.com/ramirobentes/nba_data, release "pbp": pbp_regular_<season end year>.parquet and
pbp_playoffs_<season end year>.parquet, updated daily), for seasons aderoa/nba-boxscores doesn't have yet.

    python scripts/pbp_stats.py fetch <cache_dir> <season end year>    # download the parquet files
    python scripts/pbp_stats.py check <cache_dir> <season end year>    # self-check against the running totals

stats.py calls games(cache_dir, season_end) when <year>-boxscores.ndjson is missing; the rows have the
same fields as nba-boxscores rows, so every sample (week, month, series...) works the same way.
Needs pyarrow (the only non-stdlib dependency, used only here).

From each event: made / missed shots (msg 1 / 2: player1 shooter, player2 assist on a make; "3PT" in the
description), free throws (msg 3; "MISS" = missed), rebounds (msg 4, player rebounds only), turnovers
(msg 5), blocks (msg 92), steals (msg 95). Minutes: secs_played of every event, credited to the ten
players in lineup_home / lineup_away at that event. Players appear as "<personId> <Name>".
"""
import json
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

URL = "https://github.com/ramirobentes/nba_data/releases/download/pbp/pbp_{}_{}.parquet"
COLS = ["game_id", "game_date", "team_home", "team_away", "msg_type", "team_abb", "description", "shot_pts",
        "player1_name", "player2_name", "lineup_home", "lineup_away", "secs_played"]


def fetch(cache, se):
    cache.mkdir(parents=True, exist_ok=True)
    for kind in ("regular", "playoffs"):
        req = urllib.request.Request(URL.format(kind, se), headers={"User-Agent": "hoopsmatic-awards-build"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print("not published:", kind, se)
                continue
            raise
        if data[:4] != b"PAR1":
            raise ValueError(f"{kind} {se}: not a parquet file")
        (cache / f"pbp_{kind}_{se}.parquet").write_bytes(data)
        print("ok", kind, se, len(data))


def _pid(s):
    m = re.match(r"\s*(\d+)\s+(.+?)\s*$", s or "")
    return (int(m.group(1)), m.group(2)) if m else (None, None)


def _lineup(s):
    return [p for p in (_pid(x) for x in (s or "").split(",")) if p[0]]


def games(cache, se):
    """{'rows': [nba-boxscores-shaped rows], 'games': [games.ndjson-shaped rows]} or None."""
    files = [(k, cache / f"pbp_{k}_{se}.parquet") for k in ("regular", "playoffs")]
    files = [(k, f) for k, f in files if f.exists()]
    if not files:
        return None
    import pyarrow.parquet as pq                      # only needed for play-by-play seasons
    rows_out, games_out = [], []
    for kind, f in files:
        t = pq.read_table(f, columns=COLS).to_pylist()
        by = defaultdict(list)
        for ev in t:
            by[ev["game_id"]].append(ev)
        for gid, evs in by.items():
            if not gid.startswith(("002", "004")):
                continue
            home, away = evs[0]["team_home"], evs[0]["team_away"]
            date = str(evs[0]["game_date"])
            line = defaultdict(lambda: dict(secs=0.0, pts=0, reb=0, ast=0, stl=0, blk=0, tov=0, fgm=0, fga=0,
                                            tpm=0, tpa=0, ftm=0, fta=0, team=None, name=None, ev=0))
            score = {home: 0, away: 0}

            def who(field, team=None):
                pid, name = _pid(field)
                if pid:
                    L = line[pid]
                    L["name"] = L["name"] or name
                    if team and not L["team"]:
                        L["team"] = team
                    return L
                return None

            for ev in evs:
                secs = ev["secs_played"] or 0
                for side, team in (("lineup_home", home), ("lineup_away", away)):
                    for pid, name in _lineup(ev[side]):
                        L = line[pid]
                        L["secs"] += secs
                        L["name"] = L["name"] or name
                        L["team"] = L["team"] or team
                m, desc, tm = ev["msg_type"], ev["description"] or "", ev["team_abb"]
                if m in (1, 2):
                    p = who(ev["player1_name"], tm)
                    if p:
                        three = "3PT" in desc
                        p["fga"] += 1
                        p["tpa"] += three
                        if m == 1:
                            p["fgm"] += 1
                            p["tpm"] += three
                            p["pts"] += int(ev["shot_pts"] or (3 if three else 2))
                            a = who(ev["player2_name"], tm)
                            if a:
                                a["ast"] += 1
                elif m == 3:
                    p = who(ev["player1_name"], tm)
                    if p:
                        p["fta"] += 1
                        if not desc.startswith("MISS"):
                            p["ftm"] += 1
                            p["pts"] += 1
                elif m == 4:
                    p = who(ev["player1_name"], tm)
                    if p:
                        p["reb"] += 1
                elif m == 5:
                    p = who(ev["player1_name"], tm)
                    if p:
                        p["tov"] += 1
                elif m == 92:
                    p = who(ev["player1_name"], tm)
                    if p:
                        p["blk"] += 1
                elif m == 95:
                    p = who(ev["player1_name"], tm)
                    if p:
                        p["stl"] += 1
            for pid, L in line.items():
                team = L["team"]
                if team not in (home, away):
                    continue
                opp = away if team == home else home
                score[team] += L["pts"]
                rows_out.append(dict(gameId=gid, date=date, sy=se, team=team, opp=opp, homeGame=int(team == home),
                                     personId=pid, name=L["name"], min=round(L["secs"] / 60, 2),
                                     fgm=L["fgm"], fga=L["fga"], tpm=L["tpm"], tpa=L["tpa"], ftm=L["ftm"],
                                     fta=L["fta"], oreb=None, dreb=None, reb=L["reb"], ast=L["ast"], stl=L["stl"],
                                     blk=L["blk"], tov=L["tov"], pf=None, pts=L["pts"], pm=None, src="pbp"))
            games_out.append(dict(gameId=gid, date=date, sy=se, home=home, away=away,
                                  homeScore=score[home], awayScore=score[away]))
    return dict(rows=rows_out, games=games_out)


def check(cache, se):
    """Compare each player's season totals with the running totals the descriptions carry
    ("(12 PTS)", "(Off:1 Def:3)", "(2 AST)", "(1 STL)", "(1 BLK)", "(3 TO)"), per game."""
    import pyarrow.parquet as pq
    g = games(cache, se)
    mine = {(r["gameId"], r["personId"]): r for r in g["rows"]}
    last = {}
    t = pq.read_table(cache / f"pbp_regular_{se}.parquet", columns=COLS).to_pylist()
    pats = [("pts", r"\((\d+) PTS\)"), ("ast", r"\((\d+) AST\)"), ("stl", r"\((\d+) STL\)"),
            ("blk", r"\((\d+) BLK\)"), ("tov", r"\((\d+) TO\)")]
    for ev in t:
        d = ev["description"] or ""
        for field, who in (("player1_name", 1), ("player2_name", 2)):
            pid, _ = _pid(ev[field])
            if not pid:
                continue
            for k, rx in pats:
                if k == "ast" and who != 2:
                    continue
                if k != "ast" and who != 1:
                    continue
                m = re.search(rx, d)
                if m:
                    last[(ev["game_id"], pid, k)] = int(m.group(1))
            if who == 1 and ev["msg_type"] == 4:
                m = re.search(r"Off:(\d+) Def:(\d+)", d)
                if m:
                    last[(ev["game_id"], pid, "reb")] = int(m.group(1)) + int(m.group(2))
    bad = [(k, v, mine.get((k[0], k[1]), {}).get(k[2])) for k, v in last.items()
           if mine.get((k[0], k[1]), {}).get(k[2]) != v]
    teams = defaultdict(float)
    for r in g["rows"]:
        teams[(r["gameId"], r["team"])] += r["min"]
    mins = sorted(round(v) for v in teams.values())
    print(json.dumps(dict(games=len(g["games"]), player_games=len(g["rows"]), checked=len(last),
                          mismatches=len(bad), sample=bad[:8], team_minutes_min_max=[mins[0], mins[-1]])))


if __name__ == "__main__":
    cmd, cache, se = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])
    {"fetch": fetch, "check": check}[cmd](cache, se)
