"""Clutch-only stat lines for the two clutch awards (Clutch Player of the Year, Playoff Clutch Player),
from Ramiro Bentes' public NBA play-by-play (the same files scripts/pbp_stats.py reads; 1996-97 on).

    python scripts/clutch_stats.py <pbp_cache_dir> [first season end year] [last season end year]
        downloads any missing pbp_<regular|playoffs>_<year>.parquet into the cache, then writes
        data/clutch_lines.json and data/clutch_lines_report.json

Clutch = the NBA's definition: the last five minutes of the fourth quarter or any overtime, with the score
within five points. An event counts when it happens in that window and the margin before it (margin_before)
is five or less; minutes count for the part of each event's time (secs_played) inside the window.

Lines use the stats.FIELDS order (gp, min, pts, reb, ast, stl, blk, fgm, fga, ftm, fta, tov), so build.py
shows them like every other line. Keys: "cl:<se>#<player key>" (regular season) and "pcl:<se>#<player key>"
(playoffs). Seasons not in the cache keep the lines already committed.

Needs pyarrow (only for reading the parquet files).
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as M  # noqa: E402
import scopes as S  # noqa: E402
import pbp_stats as P  # noqa: E402
import stats as ST  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "clutch_lines.json"
REPORT = ROOT / "data" / "clutch_lines_report.json"
WINDOW = 2580          # 43:00 elapsed = 5:00 left in the fourth
MARGIN = 5
CSV_LIST = {"cl": "Clutch Player of the Year", "pcl": "Playoff Clutch Player"}


def clutch_games(path):
    """{pid: totals dict} for one parquet file, plus a quality report.

    Columns used: period, secs_game (game time elapsed at the event), margin_before (score margin before the
    event), secs_played (time the event covers, ending at the event), shot_pts (points scored: a missed free
    throw is 0), player1/2/3. Steals ride on the turnover row and blocks on the missed-shot row (player3, or
    player2 in older seasons), so they are read from there."""
    import pyarrow.parquet as pq
    cols = ["game_id", "number_event", "msg_type", "period", "secs_game", "margin_before", "hs", "vs",
            "secs_played", "description", "shot_pts", "player1_name", "player2_name", "player3_name",
            "lineup_home", "lineup_away"]
    t = pq.read_table(path, columns=cols).to_pylist()
    by = defaultdict(list)
    for i, ev in enumerate(t):
        by[ev["game_id"]].append((ev["number_event"], i, ev))
    per = defaultdict(lambda: dict(games=set(), secs=0.0, pts=0, reb=0, ast=0, stl=0, blk=0, fgm=0, fga=0,
                                   ftm=0, fta=0, tov=0))
    games, no_margin, clutch_games_n = 0, 0, 0
    blk_seen = stl_seen = 0          # does this file record blocks / steals at all (2017-18 to 2021-22: no blocks)
    for gid, evs in by.items():
        if not gid.startswith(("002", "004")):
            continue
        games += 1
        evs.sort(key=lambda x: (x[0] if x[0] is not None else 10 ** 9, x[1]))
        prev_margin, any_clutch = 0, False

        def L(field, gid=gid):
            pid, _ = P._pid(field)
            if not pid:
                return None
            d = per[pid]
            d["games"].add(gid)
            return d

        for _, _, ev in evs:
            per_ = int(ev["period"] or 0)
            at = float(ev["secs_game"] or 0)
            mb = ev["margin_before"]
            if mb is None:
                no_margin += 1
                mb = prev_margin
            if ev["hs"] is not None and ev["vs"] is not None:
                prev_margin = ev["hs"] - ev["vs"]          # score after this event = margin before the next
            m, desc = int(ev["msg_type"] or 0), (ev["description"] or "").lower()
            blk_seen += (m == 2 and "block" in desc) or m == 92
            stl_seen += (m == 5 and "steal" in desc) or m == 95
            if per_ < 4 or abs(mb) > MARGIN:
                continue
            if per_ == 4 and at < WINDOW:
                continue
            any_clutch = True
            secs = float(ev["secs_played"] or 0)
            inside = secs if per_ >= 5 else min(secs, at - WINDOW)
            if inside > 0:
                for side in ("lineup_home", "lineup_away"):
                    for pid, _ in P._lineup(ev[side]):
                        d = per[pid]
                        d["secs"] += inside
                        d["games"].add(gid)
            pts = int(ev["shot_pts"] or 0)
            if m in (1, 2):
                p = L(ev["player1_name"])
                if p:
                    p["fga"] += 1
                    if m == 1:
                        p["fgm"] += 1
                        p["pts"] += pts
                        a = L(ev["player2_name"])
                        if a:
                            a["ast"] += 1
                if m == 2 and "block" in desc:
                    b = L(ev["player3_name"]) or L(ev["player2_name"])
                    if b:
                        b["blk"] += 1
            elif m == 3:
                p = L(ev["player1_name"])
                if p:
                    p["fta"] += 1
                    if pts:
                        p["ftm"] += 1
                        p["pts"] += pts
            elif m == 4:
                p = L(ev["player1_name"])
                if p:
                    p["reb"] += 1
            elif m == 5:
                p = L(ev["player1_name"])
                if p:
                    p["tov"] += 1
                if "steal" in desc:
                    st = L(ev["player3_name"]) or L(ev["player2_name"])
                    if st:
                        st["stl"] += 1
            elif m == 95:                                   # 2025-26 on: the steal is its own event
                st = L(ev["player1_name"])
                if st:
                    st["stl"] += 1
            # m == 92 (2025-26 block event) is skipped: the blocked shot (m == 2) already names the blocker
        clutch_games_n += any_clutch
    if not blk_seen or not stl_seen:                   # not recorded in this file: unknown, never 0
        for d in per.values():
            d["blk"] = d["blk"] if blk_seen else None
            d["stl"] = d["stl"] if stl_seen else None
    return per, dict(games=games, games_with_clutch_time=clutch_games_n, events_without_margin=no_margin,
                     blocks_recorded=blk_seen > 0, steals_recorded=stl_seen > 0)


def totals(d):
    played = d["secs"] > 0 or any(d[k] for k in ("pts", "reb", "ast", "fga", "fta"))
    if not played:
        return None
    return [len(d["games"]), round(d["secs"] / 60, 2), d["pts"], d["reb"], d["ast"], d["stl"], d["blk"],
            d["fgm"], d["fga"], d["ftm"], d["fta"], d["tov"]]


def note_numbers(r):
    import re
    m = re.search(r"(\d+) clutch game\(s\), (\d+) clutch points", (r or {}).get("NOTE") or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def main():
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "cache" / "pbp"
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 1997
    last = int(sys.argv[3]) if len(sys.argv) > 3 else 2026
    m = M.Model(M.load_sources())
    want = defaultdict(list)                      # se -> [(scope, key)]
    for sc, k, se in ST.requests(m):
        if sc.split(":")[0] in CSV_LIST and first <= se <= last:
            want[se].append((sc, k))
    rteams = ST.row_teams(m)
    csv = {}
    for (se, lst), rows in m.lists.items():
        for r in rows:
            csv[(lst, se, m.km.key(r["PLAYER_NAME"]))] = r
    lines, report, done = {}, {}, set()
    gp_diff, pts_diff, exact = [], [], 0
    empty = cache / "_no_boxscores"
    for se in sorted(want):
        cache.mkdir(parents=True, exist_ok=True)
        if not all((cache / f"pbp_{k}_{se}.parquet").exists() for k in ("regular", "playoffs")):
            try:
                P.fetch(cache, se)
            except Exception as ex:      # one season failing never stops the rest
                report[M.season_label(se)] = dict(error=str(ex))
                continue
        by_kind, rep = {}, {}
        for kind, pre in (("regular", "cl"), ("playoffs", "pcl")):
            f = cache / f"pbp_{kind}_{se}.parquet"
            if f.exists():
                by_kind[pre], rep[kind] = clutch_games(f)
        if not by_kind:
            continue
        done.add(se)
        # who is who: the same matching stats.py uses, on the play-by-play rows
        season = ST.Season(se, empty, cache)
        unmatched = []
        for sc, k in want[se]:
            pre = sc.split(":")[0]
            teams = m.csv_teams(k, se) or sorted(rteams.get((k, se), ()))
            pid = season.pid_for(k, m.names[k], teams, m.heads.get(k)) if season.ok else None
            if pid is None:
                unmatched.append(m.names[k])
                continue
            d = by_kind.get(pre, {}).get(pid)
            t = totals(d) if d else None
            if not t:
                continue
            lines[S.key(sc, k)] = t
            g, p = note_numbers(csv.get((CSV_LIST[pre], se, k)))
            if g is not None:
                gp_diff.append(t[0] - g)
                pts_diff.append(t[2] - p)
                exact += t[0] == g and t[2] == p
        rep["requests"], rep["unmatched"] = len(want[se]), unmatched
        report[M.season_label(se)] = rep
        print(M.season_label(se), json.dumps(rep), flush=True)
    if OUT.exists():
        wanted = {S.key(sc, k) for se in want for sc, k in want[se]}
        for k, v in json.loads(OUT.read_text(encoding="utf-8")).items():
            se = int(k.split(":")[1].split("#")[0])
            if se not in done and k in wanted and k not in lines:
                lines[k] = v
    OUT.write_text("{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v)}"
                                      for k, v in sorted(lines.items())) + "\n}\n", encoding="utf-8")

    def summ(x):
        return dict(n=len(x), mean=round(statistics.mean(x), 2) if x else None,
                    median=statistics.median(x) if x else None,
                    abs_mean=round(statistics.mean(abs(v) for v in x), 2) if x else None,
                    within_2=sum(abs(v) <= 2 for v in x))
    summary = dict(lines=len(lines), vs_alberto_note=dict(exact_gp_and_pts=exact, gp_minus_alberto=summ(gp_diff),
                                                          pts_minus_alberto=summ(pts_diff)))
    REPORT.write_text(json.dumps(dict(summary=summary, seasons=report), indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(json.dumps(summary))




def probe(cache, se):
    """Print how steals and blocks appear in one season's play-by-play (debugging only)."""
    import pyarrow.parquet as pq
    from collections import Counter
    f = cache / f"pbp_regular_{se}.parquet"
    if not f.exists():
        P.fetch(cache, se)
    keep = ["msg_type", "act_type", "description", "player1_name", "player2_name", "player3_name", "action_type",
            "sub_type", "descriptor", "qualifiers"]
    t = pq.read_table(f, columns=keep).to_pylist()
    for word in ("blk", "block", "stl", "steal"):
        hits = [r for r in t if word in (r["description"] or "").lower()
                or word in str(r.get("action_type") or "").lower() or word in str(r.get("sub_type") or "").lower()]
        print("WORD", word, len(hits), Counter(r["msg_type"] for r in hits).most_common(5))
        for r in hits[:3]:
            print("ROW", se, json.dumps({k: (v if isinstance(v, (int, float, str, type(None))) else str(v))
                                         for k, v in r.items()}, ensure_ascii=False)[:600])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "probe":
        probe(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
