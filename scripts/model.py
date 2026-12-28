"""Merge real awards (awards.json, awardVotes.json, Wikipedia weekly/monthly)
with Global Rating retro picks into one award x season model.

Rules (real always wins, retro only fills gaps) are documented in README.md.
"""
import csv
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from names import KeyMaker, RENAMED_PLAYERS, strip_year, base_key
from teams import codes_to_names, clean_team, franchise_name

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

FIRST_SEASON, RETRO_START = 1947, 1952          # season end years


def season_label(end):
    return f"{end - 1}-{str(end)[-2:]}"


def season_end(label):
    return int(label[:4]) + 1


# ---------------------------------------------------------------------------
# Award catalogue (order = display order; playoff awards first)
# ---------------------------------------------------------------------------
A = []


def award(slug, name, sec, kind, **kw):
    A.append(dict(slug=slug, name=name, sec=sec, kind=kind, **kw))


P, R = "playoff", "regular"
award("finals-mvp", "Finals MVP", P, "indiv", real="Finals MVP",
      retro=dict(list="All-Finals Team", rng=(1952, 1968)), grid=True)
award("conference-finals-mvp", "Conference Finals MVP", P, "series")
award("playoff-mvp", "Playoff MVP", P, "indiv", retro=dict(list="Playoff MVP"), grid=True)
award("all-finals-team", "All-Finals Team", P, "team", retro=dict(list="All-Finals Team"))
for n, o in (("1st", "1st"), ("2nd", "2nd"), ("3rd", "3rd")):
    award(f"all-playoff-{n}-team", f"All-Playoff {o} Team", P, "team",
          retro=dict(list=f"All-Playoff {o} Team"))
award("playoff-rookie-of-the-year", "Playoff Rookie of the Year", P, "indiv",
      retro=dict(list="Playoff Rookie of the Year"))
award("playoff-sixth-man", "Playoff Sixth Man", P, "indiv", retro=dict(list="Playoff Sixth Man"))
award("playoff-clutch-player", "Playoff Clutch Player", P, "indiv",
      retro=dict(list="Playoff Clutch Player"))
award("playoff-defensive-player", "Playoff Defensive Player", P, "indiv",
      retro=dict(list="Playoff Defensive Player"))
for n in ("1st", "2nd", "3rd"):
    award(f"all-playoff-defensive-{n}-team", f"All-Playoff Defensive {n} Team", P, "team",
          retro=dict(list=f"All-Playoff Defensive {n} Team"))
award("playoff-hustle-award", "Playoff Hustle Award", P, "indiv", retro=dict(list="Playoff Hustle Award"))

award("mvp", "MVP", R, "indiv", real="Most Valuable Player", votes="MVP", grid=True)
award("rookie-of-the-year", "Rookie of the Year", R, "indiv", real="Rookie of the Year",
      votes="ROY", grid=True)
award("defensive-player-of-the-year", "Defensive Player of the Year", R, "indiv",
      real="Defensive Player of the Year", votes="DPOY", grid=True)
award("sixth-man-of-the-year", "Sixth Man of the Year", R, "indiv", real="Sixth Man of the Year",
      votes="Sixth Man", retro=dict(list="Sixth Man of the Year", rng=(1975, 1982)), grid=True)
award("most-improved-player", "Most Improved Player", R, "indiv", real="Most Improved Player",
      votes="MIP", retro=dict(list="Most Improved Player", rng=(1953, 1985)), grid=True)
award("clutch-player-of-the-year", "Clutch Player of the Year", R, "indiv",
      real="Clutch Player of the Year", votes="Clutch",
      retro=dict(list="Clutch Player of the Year", rng=(1997, 2022)), grid=True)
award("hustle-award", "Hustle Award", R, "indiv", real="Hustle Award", votes="Hustle",
      retro=dict(list="Hustle Award", rng=(2016, 2016)))
award("all-nba-1st-team", "All-NBA 1st Team", R, "team", real="All-NBA First Team")
award("all-nba-2nd-team", "All-NBA 2nd Team", R, "team", real="All-NBA Second Team")
award("all-nba-3rd-team", "All-NBA 3rd Team", R, "team", real="All-NBA Third Team",
      retro=dict(file="third", rng=(1952, 1988)))
award("all-defensive-1st-team", "All-Defensive 1st Team", R, "team", real="All-Defensive First Team")
award("all-defensive-2nd-team", "All-Defensive 2nd Team", R, "team", real="All-Defensive Second Team")
award("all-defensive-3rd-team", "All-Defensive 3rd Team", R, "team",
      retro=dict(list="All-Defensive 3rd Team, real teams kept", rng=(2017, 2026)))
award("all-rookie-1st-team", "All-Rookie 1st Team", R, "team", real="All-Rookie First Team")
award("all-rookie-2nd-team", "All-Rookie 2nd Team", R, "team", real="All-Rookie Second Team")
award("all-star", "All-Star", R, "allstar", real="All-Star")
award("all-star-mvp", "All-Star MVP", R, "indiv", real="All-Star MVP")
award("nba-cup-mvp", "NBA Cup MVP", R, "indiv", real="NBA Cup MVP")
award("all-tournament-cup-team", "All-Tournament Cup Team", R, "team", real="All-Tournament Cup Team")
award("player-of-the-week", "Player of the Week", R, "periodic", real="Player of the Week",
      wiki="week", csv="Player of the Week", modern="week")
award("player-of-the-month", "Player of the Month", R, "periodic", real="Player of the Month",
      wiki="month", csv="Player of the Month", modern="month")
award("defensive-player-of-the-month", "Defensive Player of the Month", R, "periodic",
      real="Defensive Player of the Month", csv="Defensive Player of the Month", retro_rng=(2017, 2024),
      modern="defense")
award("rookie-of-the-month", "Rookie of the Month", R, "periodic", real="Rookie of the Month", modern="rookie")

AWARDS = A
BY_SLUG = {a["slug"]: a for a in A}
PERIODIC = {a["slug"] for a in A if a["kind"] == "periodic"}
WIKI_RANGE = (1984, 2001)


# ---------------------------------------------------------------------------
def load_sources():
    src = DATA / "source"
    awards = json.loads((src / "awards.json").read_text(encoding="utf-8"))
    votes = json.loads((src / "awardVotes.json").read_text(encoding="utf-8"))
    for v in votes:
        if v["AWARD"] == "Sixth":
            v["AWARD"] = "Sixth Man"
    bio = json.loads((src / "bio.json").read_text(encoding="utf-8"))
    heads = json.loads((src / "player-headshots.json").read_text(encoding="utf-8"))
    with open(DATA / "raw" / "gr_historical_awards_3.csv", encoding="utf-8-sig", newline="") as f:
        gr = list(csv.DictReader(f))
    with open(DATA / "raw" / "All-NBA_Global_Rating_-_All-NBA_3rd_Teams_1.csv",
              encoding="utf-8-sig", newline="") as f:
        third = list(csv.DictReader(f))
    hc = src / "headshot_check.json"
    if hc.exists():   # keep only headshots whose face-fill file exists
        ok = json.loads(hc.read_text(encoding="utf-8"))
        heads = {n: s for n, s in heads.items() if ok.get(s)}
    pst = json.loads((src / "player_season_teams.json").read_text(encoding="utf-8"))
    wpath = DATA / "real_weekly_monthly.json"
    wiki = json.loads(wpath.read_text(encoding="utf-8")) if wpath.exists() else {"seasons": {}}
    # Basketball-Reference fills the seasons Wikipedia has no weekly / monthly table for
    # (only those seasons, only the kinds Wikipedia lacks there).
    bpath = DATA / "bbref_weekly_monthly.json"
    bb_split = {}
    if bpath.exists():
        bb = json.loads(bpath.read_text(encoding="utf-8"))
        bb_split = bb.get("split", {})
        for lab, kinds in bb.get("seasons", {}).items():
            ws = wiki.setdefault("seasons", {}).setdefault(lab, {})
            for kind, rows in kinds.items():
                if not ws.get(kind) and rows:
                    ws[kind] = [dict(r, label=r.get("label") or week_label(r["start"], r["end"]))
                                for r in rows]
    # Real awards missing from awards.json (data/manual_awards.json): merged only when
    # awards.json has no row for that award, season and player.
    mpath = DATA / "manual_awards.json"
    if mpath.exists():
        have = {(a["AWARD"], a["YEAR"], base_key(a["PLAYER / COACH"])) for a in awards}
        for r in json.loads(mpath.read_text(encoding="utf-8")).get("rows", []):
            if (r["AWARD"], r["YEAR"], base_key(r["PLAYER / COACH"])) not in have:
                awards.append({k: r[k] for k in ("PLAYER / COACH", "AWARD", "YEAR", "TEAM")})
    modern = {}
    mp = DATA / "wiki_modern.json"
    if mp.exists():
        modern = json.loads(mp.read_text(encoding="utf-8"))
    op = DATA / "season_openers.json"
    openers = json.loads(op.read_text(encoding="utf-8")) if op.exists() else {}
    return dict(awards=awards, votes=votes, bio=bio, heads=heads, gr=gr, third=third, wiki=wiki, pst=pst,
                modern=modern, openers=openers, bb_split=bb_split)


def week_label(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    f = lambda d: d.strftime("%b. %-d").replace("May.", "May")   # noqa: E731
    return f"{f(a)} – {f(b)}"


class Model:
    def __init__(self, s):
        self.s = s
        roster = [b["PLAYER"] for b in s["bio"]]
        self.km = KeyMaker(roster + [a["PLAYER / COACH"] for a in s["awards"]],
                           [r["PLAYER_NAME"] for r in s["gr"]] + [t[0] for t in s["pst"]])
        self.names = {}            # key -> display name (first good source wins)
        self.name_src = defaultdict(set)
        self.roster_keys = {base_key(n) for n in roster} | {self.km.key(n) for n in roster}
        self.heads = {}
        for n, stem in s["heads"].items():
            self.heads.setdefault(self.km.key(n), stem)
        self.team_fixes = []
        self.unverified_teams = 0
        self.notes = []            # build notes for the report
        # entries[slug][season_end] = entry dict
        self.entries = defaultdict(dict)
        self.wiki_seasons = set()
        self._index_csv()
        self._real()
        self._retro()
        self._periodic()

    # -- names ---------------------------------------------------------------
    def rkey(self, name, se=None):
        key = self.km.key(name)
        if se is not None and key in self.km.year_split:
            cands = self.year_variants.get(key, {}).get(se, [])
            if len(cands) == 1:
                key = cands[0]
        return key

    def k(self, name, source, se=None):
        key = self.km.key(name)
        if se is not None and key in self.km.year_split:
            # plain "Larry Johnson" in a season: the one of the same-name players who played then
            cands = self.year_variants.get(key, {}).get(se, [])
            if len(cands) == 1:
                key = cands[0]
        if key not in self.names:
            self.names[key] = RENAMED_PLAYERS.get(strip_year(name), strip_year(name))
        self.name_src[key].add(source)
        return key

    # -- CSV index -----------------------------------------------------------
    def _index_csv(self):
        self.lists = defaultdict(list)          # (season_end, LIST) -> rows
        self.ps_teams = defaultdict(set)         # (key, season_end) -> set(codes)
        self.conf = defaultdict(dict)            # season_end -> {key: 'East'|'West'}
        self.team_conf = defaultdict(dict)       # season_end -> {franchise name: 'East'|'West'}
        for r in self.s["gr"]:
            se = season_end(r["SEASON"])
            self.lists[(se, r["LIST"])].append(r)
            key = self.km.key(r["PLAYER_NAME"])
            for c in r["TEAMS"].split("/"):
                if c:
                    self.ps_teams[(key, se)].add(c)
            if r["LIST"].endswith("(East)") or r["LIST"].endswith("(West)"):
                cf = "East" if r["LIST"].endswith("(East)") else "West"
                self.conf[se].setdefault(key, cf)
                if "/" not in r["TEAMS"]:
                    for tn in codes_to_names(r["TEAMS"], se):
                        self.team_conf[se].setdefault(tn, cf)
        # player-season -> franchise names, from nba-player-data rsStats.json
        self.rs_teams = defaultdict(list)
        self.year_variants = defaultdict(lambda: defaultdict(list))
        for name, se, code in self.s["pst"]:
            yk = self.km.key(name)
            bk = base_key(name)
            if yk != bk and yk not in self.year_variants[bk][se]:
                self.year_variants[bk][se].append(yk)
            n = franchise_name(code, se)
            k = (self.km.key(name), se)
            if n and n not in self.rs_teams[k]:
                self.rs_teams[k].append(n)
        for rows in self.lists.values():
            rows.sort(key=lambda r: (r["PERIOD"], int(r["PLACE"] or 0)))

    def csv_teams(self, key, se):
        """Teams a player played for in a season: rsStats.json first, the GR CSV codes second."""
        if self.rs_teams.get((key, se)):
            return list(self.rs_teams[(key, se)])
        codes = "/".join(sorted(self.ps_teams.get((key, se), ())))
        return codes_to_names(codes, se)

    def real_team(self, key, se, team, label):
        """awards.json TEAM, kept only when the season data confirms it (it is wrong in ~40% of
        the rows we can check). Otherwise the season's team(s) from rsStats / the GR CSV."""
        team = clean_team(team)
        known = self.csv_teams(key, se)
        if known and team in known:
            return team
        if known and team:
            fixed = " / ".join(known)
            self.team_fixes.append(dict(player=self.names.get(key), season=season_label(se),
                                        award=label, awards_json=team or "(blank)", shown=fixed))
            return fixed
        if known:
            return " / ".join(known)
        if team:
            self.unverified_teams += 1
        return ""

    def row(self, name, source, se, team=None, codes=None, **kw):
        key = self.k(name, source, se)
        if codes is not None:
            t = " / ".join(codes_to_names(codes, se)) or " / ".join(self.csv_teams(key, se))
        else:
            t = self.real_team(key, se, team, kw.get("label", ""))
        kw.pop("label", None)
        return dict(key=key, team=t, **kw)

    # -- real ----------------------------------------------------------------
    def _real(self):
        by = defaultdict(list)
        for a in self.s["awards"]:
            by[(a["AWARD"], int(a["YEAR"]))].append(a)
        vby = defaultdict(list)
        for v in self.s["votes"]:
            vby[(v["AWARD"], int(v["YEAR"]))].append(v)
        self.vby = vby
        for aw in AWARDS:
            if aw["kind"] in ("indiv", "team", "allstar") and aw.get("real"):
                years = {y for (n, y) in by if n == aw["real"]}
                if aw.get("votes"):
                    years |= {y for (n, y) in vby if n == aw["votes"]
                              and any(v["RNK"] == "1" for v in vby[(n, y)])}
                for se in sorted(years):
                    rows = []
                    winners = by.get((aw["real"], se), [])
                    if not winners and aw.get("votes"):   # e.g. Hustle 2021-22 missing in awards.json
                        winners = [{"PLAYER / COACH": v["PLAYER"], "TEAM": ""}
                                   for v in vby[(aw["votes"], se)] if v["RNK"] == "1"]
                        self.notes.append(f"{aw['name']} {season_label(se)}: winner taken from "
                                          f"awardVotes.json (missing in awards.json)")
                    wkeys = set()
                    for w in winners:
                        r = self.row(w["PLAYER / COACH"], "awards.json", se, team=w["TEAM"],
                                     win=True, place=1, label=aw["name"])
                        wkeys.add(r["key"])
                        rows.append(r)
                    if aw["kind"] == "indiv" and aw.get("votes"):
                        rest = sorted((v for v in vby.get((aw["votes"], se), [])
                                       if self.rkey(v["PLAYER"], se) not in wkeys),
                                      key=lambda v: int(v["RNK"]))
                        if len(rest) > 4:   # keep ties at the cut
                            cut = int(rest[3]["RNK"])
                            rest = [v for v in rest if int(v["RNK"]) <= cut]
                        for v in rest:
                            rows.append(self.row(v["PLAYER"], "awardVotes.json", se,
                                                 team=self._team_guess(v["PLAYER"], se, by),
                                                 win=False, place=int(v["RNK"]), label=aw["name"]))
                    self.entries[aw["slug"]][se] = dict(src="real", groups=[dict(label=None, rows=rows)],
                                                        votes=bool(aw.get("votes") and len(rows) > len(winners)))
        # Conference Finals MVP (real 2021-22 on)
        for se in sorted({y for (n, y) in by if n in ("EC Finals MVP", "WC Finals MVP")}):
            groups = []
            for code, lab in (("EC Finals MVP", "Eastern Conference Finals MVP"),
                              ("WC Finals MVP", "Western Conference Finals MVP")):
                rows = [self.row(w["PLAYER / COACH"], "awards.json", se, team=w["TEAM"], win=True, place=1,
                                 label="Conference Finals MVP") for w in by.get((code, se), [])]
                if rows:
                    groups.append(dict(label=lab, rows=rows))
            self.entries["conference-finals-mvp"][se] = dict(src="real", groups=groups)
        self.by = by

    def _team_guess(self, name, se, by):
        key = self.rkey(name, se)
        known = self.csv_teams(key, se)
        if known:
            return " / ".join(known)
        for (n, y), rows in by.items():
            if y == se:
                for r in rows:
                    if self.km.key(r["PLAYER / COACH"]) == key and r["TEAM"]:
                        return clean_team(r["TEAM"])
        return ""

    # -- retro ---------------------------------------------------------------
    def _retro_rows(self, rows, se, team_kind):
        out = []
        for r in rows[:5] if not team_kind == "allstar" else rows:
            place = int(r["PLACE"])
            row = self.row(r["PLAYER_NAME"], "Global Rating CSV", se, codes=r["TEAMS"],
                           win=(team_kind != "indiv") or place == 1, place=place,
                           note=r["NOTE"] if team_kind == "allstar" else None, csv=r)
            if team_kind == "team" and "by position" in (r.get("NOTE") or ""):
                row["pos"] = r["NOTE"].split(";")[0].strip()      # "G; by position" -> G
            out.append(row)
        return out

    def _retro(self):
        last = max(season_end(r["SEASON"]) for r in self.s["gr"])
        for aw in AWARDS:
            rt = aw.get("retro")
            if not rt:
                continue
            lo, hi = rt.get("rng", (RETRO_START, last))
            for se in range(max(lo, RETRO_START), hi + 1):
                if se in self.entries[aw["slug"]]:
                    continue                       # real wins
                if rt.get("file") == "third":
                    rows = [r for r in self.s["third"] if season_end(r["SEASON"]) == se]
                    if not rows:
                        continue
                    out = []
                    for r in rows:
                        key = self.k(r["PLAYER"], "All-NBA 3rd Teams CSV", se)
                        out.append(dict(key=key, team=" / ".join(self.csv_teams(key, se)), win=True,
                                        place=None, pos=r["POS"]))
                    self.entries[aw["slug"]][se] = dict(src="retro", groups=[dict(label=None, rows=out)])
                    continue
                rows = self.lists.get((se, rt["list"]))
                if not rows:
                    continue
                kind = aw["kind"]
                self.entries[aw["slug"]][se] = dict(
                    src="retro", groups=[dict(label=None, rows=self._retro_rows(rows, se, kind))])
        # Conference / Division Finals MVP, 1951-52 .. 2020-21
        for (se, lst), rows in sorted(self.lists.items()):
            if not lst.startswith("Conference Finals MVP (") or se > 2021:
                continue
            if self.entries["conference-finals-mvp"].get(se, {}).get("src") == "real":
                continue
            a, b = lst[lst.index("(") + 1:-1].split("-")
            na, nb = (" / ".join(codes_to_names(c, se)) or c for c in (a, b))
            kind = "Division Finals MVP" if se < 1971 else "Conference Finals MVP"
            e = self.entries["conference-finals-mvp"].setdefault(se, dict(src="retro", groups=[]))
            e["groups"].append(dict(label=f"{kind}: {na} vs. {nb}", pair=[na, nb],
                                    rows=self._retro_rows(rows, se, "indiv")))
        # All-Star 1998-99 (no game played): "All-Star after 25 games"
        if 1999 not in self.entries["all-star"]:
            groups = []
            for conf in ("East", "West"):
                rows = [r for r in self.lists.get((1999, f"All-Star after 25 games ({conf})"), [])
                        if not r["NOTE"].startswith("next best")]
                if rows:
                    groups.append(dict(label=conf, rows=self._retro_rows(rows, 1999, "allstar")))
            if groups:
                self.entries["all-star"][1999] = dict(src="retro", groups=groups)

    # -- weekly / monthly ----------------------------------------------------
    def _csv_periods(self, se, base):
        out = {}
        for conf in ("East", "West"):
            for r in self.lists.get((se, f"{base} ({conf})"), []):
                out.setdefault(r["PERIOD"], {}).setdefault(conf, []).append(r)
        return out

    def _undated(self, aw, se):
        rows = self.by.get((aw["real"], se), [])
        agg = {}
        for w in rows:
            key = self.k(w["PLAYER / COACH"], "awards.json", se)
            team = self.real_team(key, se, w["TEAM"], aw["name"])
            a = agg.setdefault(key, dict(key=key, team=team, count=0))
            a["count"] += 1
            if se >= 2002:   # East and West winners since 2001-02
                a["conf"] = self.conf.get(se, {}).get(key) or \
                    next((self.team_conf.get(se, {}).get(t) for t in team.split(" / ")
                          if self.team_conf.get(se, {}).get(t)), None)
        return sorted(agg.values(), key=lambda x: (-x["count"], self.names[x["key"]]))

    def _periodic(self):
        wiki = self.s["wiki"].get("seasons", {})
        modern = self.s.get("modern", {}).get("seasons", {})
        openers = self.s.get("openers", {})
        self.unmatched_periods = []
        for aw in AWARDS:
            if aw["kind"] != "periodic":
                continue
            real_years = {y for (n, y) in self.by if n == aw["real"]}
            years = set(real_years)
            if aw.get("retro_rng"):
                years |= set(range(aw["retro_rng"][0], aw["retro_rng"][1] + 1))
            if aw.get("wiki"):
                years |= {season_end(k) for k, v in wiki.items() if v.get(aw["wiki"])}
            mkind = aw.get("modern")
            if mkind:
                years |= {season_end(k) for k, v in modern.items() if v.get(mkind)}
            for se in sorted(years):
                lab = season_label(se)
                e = dict(src="real", dated=[], undated=[], retro_only=[], dated2=[])
                wrows = wiki.get(lab, {}).get(aw.get("wiki") or "", [])
                mrows = modern.get(lab, {}).get(mkind or "", [])
                n_real = len(self.by.get((aw["real"], se), []))

                def count(rows):
                    return sum(len(w.get(c, [])) for w in rows for c in ("east", "west", "other"))
                use_bb = False
                if mrows and count(mrows) < n_real:
                    mrows = []           # Wikipedia's table is missing winners awards.json has
                if not mrows and mkind:
                    # Basketball-Reference's dated East / West list, used only when at least as complete
                    brows = self.s.get("bb_split", {}).get(lab, {}).get(mkind, [])
                    if brows and count(brows) >= n_real:
                        mrows, use_bb = brows, True
                if not mrows and n_real and mkind and se > WIKI_RANGE[1] and \
                        (modern.get(lab, {}).get(mkind) or self.s.get("bb_split", {}).get(lab, {}).get(mkind)):
                    self.notes.append(f"{aw['name']} {lab}: no dated list as complete as awards.json "
                                      f"({n_real}); kept awards.json (undated)")
                if mkind and se > WIKI_RANGE[1] and mrows:
                    # 2001-02 on: East and West winners with their published dates
                    # (Wikipedia, or Basketball-Reference where Wikipedia is missing or incomplete)
                    e["bbref" if use_bb else "wiki"] = True
                    for w in mrows:
                        item = dict(label=w["label"], start=w.get("start"), end=w.get("end"),
                                    months=w.get("months"), east=[], west=[], other=[])
                        for side in ("east", "west", "other"):
                            for p in w.get(side, []):
                                key = self.k(p["player"], "Wikipedia", se)
                                team = clean_team(p.get("team", ""))
                                known = self.csv_teams(key, se)
                                if not team and len(known) > 1:
                                    # no team in the source (Basketball-Reference) and traded that
                                    # season: awards.json's team when the season data confirms it
                                    aj = [clean_team(r["TEAM"]) for r in self.by.get((aw["real"], se), [])
                                          if self.km.key(r["PLAYER / COACH"]) == key and clean_team(r["TEAM"]) in known]
                                    if aj:
                                        team = Counter(aj).most_common(1)[0][0]
                                if known and team not in known:
                                    team = " / ".join(known) if not team else team
                                item[side].append(dict(key=key, team=team or " / ".join(known), win=True,
                                                       conf=side.capitalize() if side != "other" else None))
                        e["dated2"].append(item)
                    self.entries[aw["slug"]][se] = e
                    continue
                if aw.get("wiki") and WIKI_RANGE[0] <= se <= WIKI_RANGE[1] and wrows:
                    self.wiki_seasons.add(se)
                    e["src"] = "mixed"
                    e["wiki"] = True
                    if any(w.get("src") == "Basketball-Reference" for w in wrows):
                        e["bbref"] = True
                    periods = self._csv_periods(se, aw["csv"])
                    for w in wrows:
                        if w.get("first") and openers.get(lab) and openers[lab] < w["start"]:
                            # the first award of the season covers opening night to that Sunday
                            w = dict(w, start=openers[lab], label=week_label(openers[lab], w["end"]))
                        key = self.k(w["player"], "Wikipedia", se)
                        real = dict(key=key, team=clean_team(w["team"]) or " / ".join(self.csv_teams(key, se)),
                                    win=True)
                        per = self._match_period(aw["wiki"], w, periods)
                        retro, conf = None, None
                        if per:
                            conf = self._conf_of(key, se, periods[per]) or \
                                self.team_conf.get(se, {}).get(real["team"])
                            if conf:
                                other = "West" if conf == "East" else "East"
                                cand = [r for r in periods[per].get(other, []) if r["PLACE"] == "1"]
                                if cand:
                                    retro = self.row(cand[0]["PLAYER_NAME"], "Global Rating CSV", se,
                                                     codes=cand[0]["TEAMS"], win=True)
                                    retro["conf"] = other
                                    retro["period"] = per
                                    retro["csv"] = cand[0]
                        if not retro:
                            self.unmatched_periods.append(dict(award=aw["name"], season=lab,
                                                               period=w["label"], player=w["player"],
                                                               reason="no CSV period" if not per else "conference unknown"))
                        real["conf"] = conf
                        e["dated"].append(dict(label=w["label"], real=real, retro=retro, start=w.get("start"),
                                               end=w.get("end"), months=w.get("months")))
                elif se in real_years:
                    e["undated"] = self._undated(aw, se)
                elif aw.get("retro_rng") and aw["retro_rng"][0] <= se <= aw["retro_rng"][1]:
                    periods = self._csv_periods(se, aw["csv"])
                    if not periods:
                        continue
                    e["src"] = "retro"
                    for per in sorted(periods):
                        item = dict(label=month_label(per), east=None, west=None, period=per)
                        for conf in ("East", "West"):
                            c = [r for r in periods[per].get(conf, []) if r["PLACE"] == "1"]
                            if c:
                                item[conf.lower()] = self.row(c[0]["PLAYER_NAME"], "Global Rating CSV", se,
                                                              codes=c[0]["TEAMS"], win=True)
                                item[conf.lower()]["csv"] = c[0]
                                item[conf.lower()]["period"] = per
                        e["retro_only"].append(item)
                else:
                    continue
                self.entries[aw["slug"]][se] = e

    def _match_period(self, kind, w, periods):
        if not periods:
            return None
        keys = sorted(periods)
        if kind == "week":
            if not w.get("end"):
                return None
            end = date.fromisoformat(w["end"])
            monday = (end - timedelta(days=end.weekday())).isoformat()
            if monday in periods:
                return monday
            prior = [p for p in keys if p <= w["end"]]
            return prior[-1] if prior else None
        for m in reversed(w.get("months") or []):
            if m in periods:
                return m
        return None

    def _conf_of(self, key, se, per_rows):
        for conf in ("East", "West"):
            if any(self.km.key(r["PLAYER_NAME"]) == key for r in per_rows.get(conf, [])):
                return conf
        return self.conf.get(se, {}).get(key)


def month_label(per):
    y, m = per.split("-")
    return date(int(y), int(m), 1).strftime("%B %Y")
