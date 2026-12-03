"""Stat lines for every winner and listed candidate, from the public aderoa/nba-boxscores
game logs (data/<season end year>/games.ndjson and boxscores.ndjson; gameId prefix 002 =
regular season, 004 = playoffs, 005 = play-in, left out).

    python scripts/fetch_boxscores.py [cache_dir]      # download (cached, ~400 MB)
    python scripts/stats.py [cache_dir]                # -> data/stat_lines.json, data/season_openers.json

build.py reads only data/stat_lines.json, so the site builds without the cache.

A line is a list of totals in the order of FIELDS. A total is null when any game in the
sample lacks that number (minutes: a game with 0 minutes but a stat is unknown minutes), and steals, blocks and turnovers are always null before 1983-84
(incomplete there), so the site shows "n/a" instead of a 0. A line is left out entirely when
the player can't be matched to one box score id for that season, or the sample has no games:
the site then shows "not available", never a substitute sample.
"""
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as M  # noqa: E402
import scopes as S  # noqa: E402
import re  # noqa: E402
from names import base_key, ALIASES  # noqa: E402
from teams import abbr_name  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = ROOT / "cache" / "boxscores"
FIELDS = ["gp", "min", "pts", "reb", "ast", "stl", "blk", "fgm", "fga", "ftm", "fta", "tov"]
FULL_DEF_FROM = 1984                 # 1983-84: first season with complete steals / blocks / turnovers
NUM = ("min", "pts", "reb", "ast", "stl", "blk", "fgm", "fga", "ftm", "fta", "tov")


class Season:
    def __init__(self, se, cache, pbp_cache=None):
        self.se = se
        self.src = None                       # "boxscores" | "pbp" (play-by-play) | None
        self.games = defaultdict(list)        # pid -> [row]
        self.names = defaultdict(dict)        # name key -> {pid: set(team names)}
        self.series = defaultdict(set)        # frozenset(team codes) -> {(date, gid)}
        self.team_games = defaultdict(list)   # team code -> [(date, gid)] regular season
        self.opener = None
        self.ok = False
        gf, bf = cache / f"{se}-games.ndjson", cache / f"{se}-boxscores.ndjson"
        if gf.exists() and bf.exists() and gf.stat().st_size >= 100:
            # nba-boxscores has the season: always preferred
            self.src = "boxscores"
            game_rows = (json.loads(line) for line in gf.open(encoding="utf-8"))
            box_rows = (json.loads(line) for line in bf.open(encoding="utf-8"))
        else:
            # not in nba-boxscores yet: the same rows built from the public play-by-play
            import pbp_stats
            pb = pbp_stats.games(pbp_cache, se) if pbp_cache else None
            if not pb or not pb["rows"]:
                return
            self.src = "pbp"
            game_rows, box_rows = pb["games"], pb["rows"]
        self.ok = True
        for g in game_rows:
            t = g["gameId"][:3]
            if t == "004":
                self.series[frozenset((g["home"], g["away"]))].add((g["date"], g["gameId"]))
            elif t == "002":
                for c in (g["home"], g["away"]):
                    self.team_games[c].append((g["date"], g["gameId"]))
                if not self.opener or g["date"] < self.opener:
                    self.opener = g["date"]
        for c in self.team_games:
            self.team_games[c].sort()
        self.finals = None
        if self.series:
            last = max((d, gid, pair) for pair, gs in self.series.items() for d, gid in gs)
            self.finals = last[2]
        for r in box_rows:
            t = r["gameId"][:3]
            if t not in ("002", "004"):
                continue
            pid = r.get("personId")
            if pid is None:
                continue
            self.games[pid].append(r)
            bk = base_key(r["name"])
            self.names[ALIASES.get(bk, bk)].setdefault(pid, set()).add(abbr_name(r["team"], se) or r["team"])

    # -- who is who -------------------------------------------------------------
    def pid_for(self, pkey, name, teams, head_stem):
        if head_stem and head_stem.split("-")[0].isdigit():
            pid = int(head_stem.split("-")[0])
            if pid in self.games:
                return pid
        bk = base_key(name)
        cands = dict(self.names.get(ALIASES.get(bk, bk), {}))
        if not cands:
            cands = dict(self.names.get(re.sub(r" \d{4}$", "", pkey), {}))
        if len(cands) == 1:
            return next(iter(cands))
        if len(cands) > 1 and teams:
            hit = [p for p, ts in cands.items() if ts & set(teams)]
            if len(hit) == 1:
                return hit[0]
        if not cands and teams:
            # nickname vs. given name ("Tommy" / "Tom" Heinsohn, "Peja" / "Predrag"): same team
            # that season and same last name, then the same first initial when that is not enough
            parts = bk.split()
            if len(parts) >= 2:
                last, ini = parts[-1], parts[0][:1]
                pool = {p: n for n, ps in self.names.items() if n.split()[-1:] == [last]
                        for p, ts in ps.items() if ts & set(teams)}
                if len(pool) == 1:
                    return next(iter(pool))
                pool = {p: n for p, n in pool.items() if n[:1] == ini}
                if len(pool) == 1:
                    return next(iter(pool))
        return None

    # -- samples ------------------------------------------------------------------
    def sample(self, pid, scope):
        rows = self.games.get(pid, [])
        kind = scope.split(":")[0]
        if kind == "rs":
            return [r for r in rows if r["gameId"].startswith("002")]
        if kind == "po":
            return [r for r in rows if r["gameId"].startswith("004")]
        po = sorted((r for r in rows if r["gameId"].startswith("004")), key=lambda r: r["date"])
        if kind == "fin":
            return [r for r in po if self.finals and frozenset((r["team"], r["opp"])) == self.finals]
        if kind == "cf":
            if not self.finals or not any(frozenset((r["team"], r["opp"])) == self.finals for r in po):
                return []
            order = []
            for r in po:
                pr = frozenset((r["team"], r["opp"]))
                if pr != self.finals and pr not in order:
                    order.append(pr)
            return [r for r in po if order and frozenset((r["team"], r["opp"])) == order[-1]]
        if kind == "ser":
            a, b = scope.split(":", 2)[2].split("|")
            want = {a, b}
            return [r for r in po if {abbr_name(r["team"], self.se), abbr_name(r["opp"], self.se)} == want]
        if kind == "win":
            _, s, e = scope.split(":")
            return [r for r in rows if r["gameId"].startswith("002") and s <= r["date"] <= e]
        if kind == "mon":
            months = set(scope.split(":", 2)[2].split("+"))
            return [r for r in rows if r["gameId"].startswith("002") and r["date"][:7] in months]
        if kind == "first":
            n = int(scope.split(":")[2])
            out = []
            for r in rows:
                if not r["gameId"].startswith("002"):
                    continue
                tg = [gid for _, gid in self.team_games.get(r["team"], [])][:n]
                if r["gameId"] in tg:
                    out.append(r)
            return out
        return []


def played(r):
    return (r.get("min") or 0) > 0 or any((r.get(k) or 0) > 0 for k in ("pts", "reb", "ast", "fga", "fta"))


def totals(rows, se):
    rows = [r for r in rows if played(r)]
    if not rows:
        return None
    out = [len(rows)]
    for f in NUM:
        if f in ("stl", "blk", "tov") and se < FULL_DEF_FROM:
            out.append(None)
            continue
        vals = [r.get(f) for r in rows]
        if f == "min" and any(not v for v in vals):
            # old box scores write 0 for unknown minutes: one such game makes MPG unknown
            out.append(None)
            continue
        out.append(None if any(v is None for v in vals) else sum(vals))
    return out


def requests(m):
    """Every (scope, player key, season end) the site shows a line for."""
    out = set()
    for slug, by in m.entries.items():
        aw = M.BY_SLUG[slug]
        for se, ent in by.items():
            if aw["kind"] == "periodic":
                for d in ent.get("dated", []):
                    sc = S.week_scope(d.get("start"), d.get("end")) or S.month_scope(se, d.get("months"))
                    if sc:
                        out.add((sc, d["real"]["key"], se))
                    if d.get("retro"):
                        sc2 = S.csv_period_scope(se, d["retro"].get("period"))
                        if sc2:
                            out.add((sc2, d["retro"]["key"], se))
                for d in ent.get("dated2", []):
                    sc = S.week_scope(d.get("start"), d.get("end")) or S.month_scope(se, d.get("months"))
                    for side in ("east", "west", "other"):
                        for r in d.get(side, []):
                            if sc:
                                out.add((sc, r["key"], se))
                for d in ent.get("retro_only", []):
                    for c in ("east", "west"):
                        if d.get(c):
                            sc = S.csv_period_scope(se, d[c].get("period"))
                            if sc:
                                out.add((sc, d[c]["key"], se))
                continue
            for g in ent["groups"]:
                sc = S.award_scope(slug, se, g)
                for r in g["rows"]:
                    out.add((sc, r["key"], se))
                    if slug == "most-improved-player":
                        out.add((f"rs:{se - 1}", r["key"], se - 1))
                    if slug in ("mvp",):
                        pass
    return out


def row_teams(m):
    """(player key, season end) -> team names on the rows shown (for the play-by-play team check)."""
    out = defaultdict(set)
    for slug, by in m.entries.items():
        for se, ent in by.items():
            rows = [r for g in ent.get("groups", []) for r in g["rows"]]
            rows += [r for d in ent.get("dated2", []) for c in ("east", "west", "other") for r in d.get(c, [])]
            rows += [d["real"] for d in ent.get("dated", [])]
            for r in rows:
                for t in (r.get("team") or "").split(" / "):
                    if t:
                        out[(r["key"], se)].add(t)
    return out


def main():
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CACHE
    pbp_cache = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "cache" / "pbp"
    m = M.Model(M.load_sources())
    rteams = row_teams(m)
    sources, pbp_unmatched, pbp_team_mismatch = {}, defaultdict(list), defaultdict(list)
    reqs = requests(m)
    by_season = defaultdict(list)
    for sc, k, se in reqs:
        by_season[se].append((sc, k))
    # player -> teams that season (names), from the model rows
    lines, openers, unmatched = {}, {}, defaultdict(int)
    Season_ok = {}
    for se in sorted(by_season):
        S_ = Season(se, cache, pbp_cache)
        Season_ok[se] = S_.ok
        if S_.src:
            sources[M.season_label(se)] = S_.src
        if S_.opener:
            openers[M.season_label(se)] = S_.opener
        if not S_.ok:
            continue
        pids = {}
        for sc, k in by_season[se]:
            if sc.startswith("na:"):
                continue
            if k not in pids:
                teams = m.csv_teams(k, se) or sorted(rteams.get((k, se), ()))
                pids[k] = S_.pid_for(k, m.names[k], teams, m.heads.get(k))
                if S_.src == "pbp":
                    # play-by-play names a player by id + name only: check the team too
                    if pids[k] is None:
                        pbp_unmatched[M.season_label(se)].append(m.names[k])
                    else:
                        played_for = {abbr_name(r["team"], se) for r in S_.games[pids[k]]}
                        want = set(teams)
                        if want and not (want & played_for):
                            pbp_team_mismatch[M.season_label(se)].append(
                                f"{m.names[k]}: shown {sorted(want)}, play-by-play {sorted(played_for)}")
                            pids[k] = None
            pid = pids[k]
            if pid is None:
                unmatched[M.season_label(se)] += 1
                continue
            t = totals(S_.sample(pid, sc), se)
            if t:
                lines[S.key(sc, k)] = t
        print(M.season_label(se), len(by_season[se]), "requests")
    # seasons not in the cache keep the lines already committed (the nightly job only
    # downloads the current season)
    done = {se for se in by_season if Season_ok.get(se)}
    old_file = ROOT / "data" / "stat_lines.json"
    if old_file.exists():
        old = json.loads(old_file.read_text(encoding="utf-8"))
        mine = {S.key(sc, k) for se in done for sc, k in by_season[se]}
        wanted = {S.key(sc, k) for sc, k, se in reqs}
        for k, v in old.items():
            if k not in mine and k in wanted and k not in lines:
                lines[k] = v
        oo = ROOT / "data" / "season_openers.json"
        if oo.exists():
            for k, v in json.loads(oo.read_text(encoding="utf-8")).items():
                openers.setdefault(k, v)
    (ROOT / "data" / "stat_lines.json").write_text(
        "{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v)}" for k, v in sorted(lines.items()))
        + "\n}\n", encoding="utf-8")
    (ROOT / "data" / "season_openers.json").write_text(json.dumps(openers, indent=0, sort_keys=True) + "\n",
                                                        encoding="utf-8")
    # which source each season's lines came from; the build labels "pbp" lines "from play-by-play"
    sf = ROOT / "data" / "stat_line_sources.json"
    prev = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    prev.update(sources)
    sf.write_text(json.dumps(dict(sorted(prev.items())), indent=0) + "\n", encoding="utf-8")
    print("lines", len(lines), "requests", len(reqs), "unmatched player-seasons", sum(unmatched.values()))
    (ROOT / "data" / "stat_lines_report.json").write_text(json.dumps(
        dict(lines=len(lines), requests=len(reqs), unmatched_by_season=dict(sorted(unmatched.items())),
             play_by_play_unmatched_names=dict(pbp_unmatched), play_by_play_team_mismatches=dict(pbp_team_mismatch),
             built=date.today().isoformat()), indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
