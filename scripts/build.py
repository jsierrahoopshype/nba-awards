"""Build the HoopsMatic NBA Awards section into docs/.

    python scripts/build.py

Served by GitHub Pages from docs/ and, through the HoopsMatic Worker, at
https://hoopsmatic.com/awards/. Every internal link is relative, so the same
files work under /nba-awards/ and /awards/.

Reads only committed files (data/source, data/raw, data/*.json), so CI can rebuild and
check that docs/ is up to date. Stat lines come from data/stat_lines.json (scripts/stats.py).
"""
import hashlib
import json
import re
import shutil
import sys
from collections import defaultdict, Counter
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as M  # noqa: E402
import scopes as SC  # noqa: E402
import sneakers as SN  # noqa: E402
import teams as T  # noqa: E402
from names import RENAMED_PLAYERS, slugify, ascii_fold  # noqa: E402
from sitemap_lastmod import load_state, dump_state, update_state, render_sitemap, now_iso  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DATA = ROOT / "data"
SITE = "https://hoopsmatic.com/awards/"
OG_IMAGE = "https://hoopsmatic.com/og-images/hoopsmatic.jpg"
HEADSHOT = "https://hoopsmatic.com/img/nba-headshots/players/headshots/face-fill/{}.webp"
HEADSHOT_320 = HEADSHOT.replace("/face-fill/", "/face-fill-320/")  # same names, for faces over 64px
BUILD_ID = "awards-2026-12-02"
FIRST_LABEL, LAST_LABEL = "1946-47", "2026-27"

PAGES = {}        # path ("" or "mvp/") -> html
# A Retro pick a visitor can see on the page: the Retro tag, the Retro word in a row or winner line, or a
# "Retro pick" award subtitle. A meta / og description may say "retro" only when the body matches this
# (Site.page refuses to build a page that breaks the rule).
# The one exception: how-it-works/ explains Retro picks without showing any, so its description may say so.
RETRO_DESC_OK = {"how-it-works/"}
RETRO_SHOWN = re.compile(r'class="tag retro"|class="rt"|class="wsrc retro"|class="asub">Retro pick')
INDEXED = []      # paths in the sitemap, in order

# All-Finals Team: no longer a public award. The model keeps building it (its place 1 was the retro
# Finals MVP 1951-52 to 1967-68, now cut by RETRO_CUTOFF), but no page,
# count or link shows it. Its old URL is a noindex stub pointing at Finals MVP.
HIDDEN = {"all-finals-team"}
AW = [a for a in M.AWARDS if a["slug"] not in HIDDEN]
HIDDEN_TO = {"all-finals-team": ("Finals MVP", "finals-mvp/", "")}

# Retro picks start in 1973-74 (end year 1974), the first season blocks and steals were tracked: no retro
# pick before it on ANY award (December 10, 2026; before that only the ten awards in RETRO_FROM_2026_12_02).
# Official NBA winners are never touched. Alberto's CSV is not edited: the cut is applied once, to the
# model's entries, in Site.__init__, so every page, count, leaderboard and JSON file follows it.
RETRO_CUTOFF = 1974
# The first, narrower cutoff (December 2, 2026). Players it removed keep their noindex stub to players/;
# players removed by the wider rule get a stub to the section root and a 301 from the Worker.
RETRO_FROM_2026_12_02 = (
    "conference-finals-mvp", "all-nba-3rd-team", "most-improved-player", "player-of-the-week",
    "player-of-the-month", "playoff-mvp", "all-playoff-1st-team", "all-playoff-2nd-team",
    "all-playoff-3rd-team", "playoff-rookie-of-the-year")
RETRO_FROM = {a["slug"]: RETRO_CUTOFF for a in M.AWARDS if a["slug"] not in HIDDEN}

# Pages left with nothing because their only honors belonged to somebody else (nba-player-data's
# data-corrections). While he has no honor of his own, the old URL is a noindex stub to players/.
CORRECTED_PLAYERS = {"luke-jackson": "Luke Jackson"}      # December 28, 2026: Lucious Jackson's 1964-65

# Team selections shown as one page per family, 1st / 2nd / 3rd sections per season.
FAMILIES = [
    ("all-nba-team", "All-NBA Team", ["all-nba-1st-team", "all-nba-2nd-team", "all-nba-3rd-team"]),
    ("all-defensive-team", "All-Defensive Team",
     ["all-defensive-1st-team", "all-defensive-2nd-team", "all-defensive-3rd-team"]),
    ("all-rookie-team", "All-Rookie Team", ["all-rookie-1st-team", "all-rookie-2nd-team"]),
    ("all-playoff-team", "All-Playoff Team", ["all-playoff-1st-team", "all-playoff-2nd-team", "all-playoff-3rd-team"]),
    ("all-playoff-defensive-team", "All-Playoff Defensive Team",
     ["all-playoff-defensive-1st-team", "all-playoff-defensive-2nd-team", "all-playoff-defensive-3rd-team"]),
]
FAMILY_OF = {s: f for f, _, ms in FAMILIES for s in ms}
FAMILY_NAME = {f: n for f, n, _ in FAMILIES}
FAMILY_MEMBERS = {f: ms for f, _, ms in FAMILIES}


def tier_of(slug):
    """'all-nba-2nd-team' -> ('2nd', 'second-team', '2nd Team')"""
    t = re.search(r"-(1st|2nd|3rd)-team$", slug).group(1)
    return t, {"1st": "first", "2nd": "second", "3rd": "third"}[t] + "-team", f"{t} Team"


# NO_MPG: kept for reference only. Minutes per game are no longer shown anywhere in the section.
NO_MPG = {"mvp", "finals-mvp", "conference-finals-mvp", "playoff-mvp", "defensive-player-of-the-year",
          "playoff-defensive-player"} | {s for f in ("all-nba-team", "all-defensive-team", "all-playoff-team",
                                                     "all-playoff-defensive-team") for s in FAMILY_MEMBERS[f]}
STATS = (("gp", "GP", 0), ("ppg", "PPG", 0), ("rpg", "RPG", 0), ("apg", "APG", 0),
         ("spg", "SPG", 1), ("bpg", "BPG", 1), ("ts", "TS%", 1))


# low-priority columns left out on phones (no table scrolls sideways). TS% goes too: with it the
# Player column (headshot + longest name) does not fit 390px without scrolling.
PHONE_DROP = {"spg", "bpg", "ts"}

POS1 = {"G": "G", "F": "F", "C": "C", "PG": "G", "SG": "G", "GF": "G", "SF": "F", "PF": "F", "FC": "F"}
SUFFIX = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}


def last_name(name):
    parts = [w for w in name.split() if w.lower() not in SUFFIX]
    return ascii_fold(parts[-1] if parts else name).lower()


FAMILY_SHORT = {"all-nba-team": "All-NBA", "all-defensive-team": "All-Defensive", "all-rookie-team": "All-Rookie",
                "all-playoff-team": "All-Playoff", "all-playoff-defensive-team": "All-Playoff Def."}


def page_slug(slug):
    """URL slug of the page that shows award `slug` (its family page for team selections)."""
    return FAMILY_OF.get(slug, slug)


def award_pages():
    """Public award pages in display order: dicts with slug, name, sec, members (family) or None."""
    out, done = [], set()
    for a in AW:
        f = FAMILY_OF.get(a["slug"])
        if f:
            if f not in done:
                done.add(f)
                out.append(dict(slug=f, name=FAMILY_NAME[f], sec=a["sec"], kind="family", members=FAMILY_MEMBERS[f]))
            continue
        out.append(dict(slug=a["slug"], name=a["name"], sec=a["sec"], kind=a["kind"], members=None))
    return out


def nav_group(p):
    if p["kind"] == "periodic":
        return "weekly"
    return "playoff" if p["sec"] == "playoff" else "regular"


NAV_GROUPS = (("playoff", "Playoffs"), ("regular", "Regular season"), ("weekly", "Weekly & monthly"))

CATS = [("major", "Major individual awards"), ("team", "Team selections"), ("playoff", "Playoff awards"),
        ("weekly", "Weekly/Monthly")]
DEFAULT_CATS = ("major", "team", "playoff")
SHORT = {
    "finals-mvp": "Finals MVP", "conference-finals-mvp": "Conf. Finals MVP", "playoff-mvp": "Playoff MVP",
    "all-finals-team": "All-Finals", "all-playoff-1st-team": "All-Playoff 1st", "all-playoff-2nd-team": "All-Playoff 2nd",
    "all-playoff-3rd-team": "All-Playoff 3rd", "playoff-rookie-of-the-year": "Playoff ROY",
    "playoff-sixth-man": "Playoff 6MOY", "playoff-clutch-player": "Playoff Clutch",
    "playoff-defensive-player": "Playoff DPOY", "all-playoff-defensive-1st-team": "All-Playoff Def. 1st",
    "all-playoff-defensive-2nd-team": "All-Playoff Def. 2nd", "all-playoff-defensive-3rd-team": "All-Playoff Def. 3rd",
    "playoff-hustle-award": "Playoff Hustle", "mvp": "MVP", "rookie-of-the-year": "ROY",
    "defensive-player-of-the-year": "DPOY", "sixth-man-of-the-year": "6MOY", "most-improved-player": "MIP",
    "clutch-player-of-the-year": "Clutch", "hustle-award": "Hustle", "all-nba-1st-team": "All-NBA 1st",
    "all-nba-2nd-team": "All-NBA 2nd", "all-nba-3rd-team": "All-NBA 3rd", "all-defensive-1st-team": "All-Def. 1st",
    "all-defensive-2nd-team": "All-Def. 2nd", "all-defensive-3rd-team": "All-Def. 3rd",
    "all-rookie-1st-team": "All-Rookie 1st", "all-rookie-2nd-team": "All-Rookie 2nd", "all-star": "All-Star",
    "all-star-mvp": "All-Star MVP", "nba-cup-mvp": "NBA Cup MVP",
    "all-tournament-cup-team": "All-Tournament Cup Team",
    "player-of-the-week": "Player of the Week",
    "player-of-the-month": "Player of the Month", "defensive-player-of-the-month": "Def. Player of the Month",
    "rookie-of-the-month": "Rookie of the Month",
}
# Player-page count chips: this order and these labels (award page slug, label); zeros are skipped.
CHIP_ORDER = (
    ("finals-mvp", "Finals MVP"), ("conference-finals-mvp", "Conf. Finals MVP"), ("playoff-mvp", "Playoff MVP"),
    ("all-playoff-team", "All-Playoff"), ("playoff-clutch-player", "Playoff Clutch"),
    ("playoff-defensive-player", "Playoff DPOY"), ("all-playoff-defensive-team", "All-Playoff Def."),
    ("playoff-rookie-of-the-year", "Playoff ROY"), ("playoff-sixth-man", "Playoff Sixth Man"),
    ("playoff-hustle-award", "Playoff Hustle"),
    ("mvp", "MVP"), ("rookie-of-the-year", "ROY"), ("defensive-player-of-the-year", "DPOY"),
    ("sixth-man-of-the-year", "Sixth Man"), ("most-improved-player", "MIP"), ("clutch-player-of-the-year", "Clutch"),
    ("hustle-award", "Hustle"), ("all-nba-team", "All-NBA"), ("all-defensive-team", "All-Defensive"),
    ("all-rookie-team", "All-Rookie"), ("all-star", "All-Star"), ("all-star-mvp", "All-Star MVP"),
    ("nba-cup-mvp", "NBA Cup MVP"), ("all-tournament-cup-team", "All-Tournament Cup Team"),
    ("player-of-the-week", "Player of the Week"), ("player-of-the-month", "Player of the Month"),
    ("rookie-of-the-month", "Rookie of the Month"), ("defensive-player-of-the-month", "Defensive Player of the Month"),
)


def award_label(slug):
    """By season Award column: team selections spell the tier ('All-NBA 1st Team'), others keep SHORT."""
    f = FAMILY_OF.get(slug)
    return f"{FAMILY_SHORT[f]} {tier_of(slug)[2]}" if f else SHORT[slug]


def chip_text(lab, a, b):
    """'All-NBA 6', 'Playoff MVP 1 (Retro)' (all Retro), 'Player of the Week 90 (65 Retro)' (some Retro)."""
    return f"{lab} {a + b}" + (" (Retro)" if b and not a else f" ({b} Retro)" if b else "")


# Home leaderboard rows: at most 3 headline honors, picked in this order (team families summed).
HEADLINE = [(lab, FAMILY_MEMBERS.get(sl) or [sl]) for lab, sl in (
    ("Finals MVP", "finals-mvp"), ("MVP", "mvp"), ("DPOY", "defensive-player-of-the-year"), ("All-NBA", "all-nba-team"),
    ("Playoff MVP", "playoff-mvp"), ("Conf. Finals MVP", "conference-finals-mvp"), ("ROY", "rookie-of-the-year"),
    ("6MOY", "sixth-man-of-the-year"), ("MIP", "most-improved-player"), ("Clutch", "clutch-player-of-the-year"),
    ("All-Defensive", "all-defensive-team"), ("All-Playoff", "all-playoff-team"), ("All-Star MVP", "all-star-mvp"),
    ("All-Star", "all-star"), ("All-Rookie", "all-rookie-team"), ("Playoff DPOY", "playoff-defensive-player"),
    ("All-Playoff Def.", "all-playoff-defensive-team"), ("Playoff ROY", "playoff-rookie-of-the-year"),
    ("Playoff 6MOY", "playoff-sixth-man"), ("Playoff Clutch", "playoff-clutch-player"),
    ("Playoff Hustle", "playoff-hustle-award"), ("Hustle", "hustle-award"), ("Player of the Week", "player-of-the-week"),
    ("Player of the Month", "player-of-the-month"), ("Def. Player of the Month", "defensive-player-of-the-month"),
    ("Rookie of the Month", "rookie-of-the-month"))]
LEAD_DEFAULT = "retro"        # the home leaderboard opens on Official + Retro

RANKED_ON = {
    "rate x games share in the window": "Global Rating per game, multiplied by the share of his team's games he played in that window",
    "PO_GR_ABS": "total playoff Global Rating (rating per game times games played)",
    "GR_LINEAR": "season Global Rating",
    "PO_GR_ABS (that series only)": "total Global Rating in that series only",
    "PO_GR_ABS (Finals only)": "total Global Rating in the Finals only",
    "defensive score, that month only": "defensive score for that month only",
    "rate x availability": "Global Rating per game, multiplied by the share of games he was available for",
    "defensive score": "season defensive score",
    "defensive score, drawn to his season, x sqrt(games/most games)":
        "defensive score in these games, pulled toward his regular-season defensive score, then multiplied by "
        "the square root of his games divided by the most games anyone on the list played",
    "gain in per-game rating": "gain in per-game Global Rating over his best earlier season",
    "clutch rating": "Alberto de Roa's clutch rating",
    "rating, All-NBA Global Rating sheet": "rating from the All-NBA Global Rating sheet",
    "hustle score": "hustle score",
    "rating with games": "Global Rating over the first 25 team games",
}
SCOPE_WORDS = {"rs": "regular season (all teams combined)", "po": "full postseason", "fin": "Finals games only",
               "cf": "that conference or division final only", "ser": "that series only",
               "first": "his team's first 25 games", "na": "not in the box score data (All-Star game)"}
STAT_SRC = {}     # season label -> "boxscores" | "pbp" (data/stat_line_sources.json)
VOTE_PAGES = {}   # season end -> official NBA voting results URL (data/voting_results.json, verified links only)


def e(s):
    return escape(str(s), quote=True)


# 3-letter team abbreviations (player-page tables on phones). teams.ABBR first, season-aware; codes there
# that only repeat another code's name are skipped; the BAA / early-NBA teams it lacks come from here.
ABBR_ALIASES = {"GOS", "PHL", "SAN", "UTH", "NOK"}
ABBR_EXTRA = {"Anderson Packers": "AND", "Chicago Stags": "CHS", "Cleveland Rebels": "CLR", "Detroit Falcons": "DTF",
              "Indianapolis Jets": "INJ", "Pittsburgh Ironmen": "PIT", "Providence Steamrollers": "PRO",
              "Sheboygan Red Skins": "SHE", "St. Louis Bombers": "STB", "Toronto Huskies": "TRH",
              "Tri-Cities Blackhawks": "TRI", "Washington Capitols": "WSC"}
_ABBR_BY_NAME = defaultdict(list)
for _c, _sp in T.ABBR.items():
    if _c not in ABBR_ALIASES:
        for _lo, _hi, _n in _sp:
            _ABBR_BY_NAME[_n].append((_lo, _hi, _c))


def team_abbr(name, se):
    name = T.clean_team(name)
    spans = _ABBR_BY_NAME.get(name)
    if spans:
        for lo, hi, c in spans:
            if lo <= se <= hi:
                return c
        return spans[0][2]
    return ABBR_EXTRA.get(name) or re.sub(r"[^A-Z]", "", name.upper())[:3]


# "How each award is picked" (how-it-works/): plain words for what decides each Retro pick, from the
# RANKED_ON and NOTE columns of the retro file. No formulas.
HOW_DECIDES = {
    "conference-finals-mvp": "The most total Global Rating in that conference final, counting only the games of that "
                             "series.",
    "playoff-mvp": "The most total Global Rating over the whole postseason, so playing well in more games counts.",
    "all-playoff-team": "The highest total Global Rating over the whole postseason, in most seasons picked by "
                        "position (two guards, two forwards and a center per team).",
    "playoff-rookie-of-the-year": "Among rookies who played in the playoffs: Global Rating per game, weighted by how "
                                  "many of his team's playoff games he was available for.",
    "playoff-sixth-man": "Among players who came off the bench in more playoff games than they started: Global Rating "
                         "per game, weighted by how many of his team's playoff games he was available for.",
    "playoff-clutch-player": "The best clutch rating in the playoffs, Alberto de Roa's clutch rating, built from play-by-play of close games late in the fourth quarter and overtime.",
    "playoff-defensive-player": "The best defensive score in the playoffs, balanced against his regular-season "
                                "defensive score, with more weight for more playoff games.",
    "all-playoff-defensive-team": "The same playoff defensive score as Playoff Defensive Player, in most seasons picked by position.",
    "playoff-hustle-award": "The best hustle score in the playoffs, built from hustle stats such as deflections, charges drawn, loose balls recovered and contested shots.",
    "sixth-man-of-the-year": "The best season Global Rating among players who came off the bench in more games than "
                             "they started.",
    "most-improved-player": "The biggest jump in per-game Global Rating over his own best earlier season.",
    "clutch-player-of-the-year": "The best clutch rating of the season, Alberto de Roa's clutch rating, built from play-by-play of close games late in the fourth quarter and overtime.",
    "hustle-award": "The best hustle score of the season, built from hustle stats such as deflections, charges drawn, loose balls recovered and contested shots.",
    "all-nba-team": ("3rd Team before 1988-89, when the NBA only named two teams: the next best Global Rating seasons after "
                     "the official 1st and 2nd Team players, picked by position (two guards, two forwards, one center)."),
    "all-defensive-team": "3rd Team from 2016-17: the next best season defensive scores after the official 1st and "
                          "2nd Team players, by position like that year's teams.",
    "all-star": "1998-99 only (the lockout season had no All-Star Game): Global Rating over each team's first "
                "25 games, starters and reserves by conference.",
    "player-of-the-week": "Global Rating per game that week, weighted by the share of his team's games he played. "
                          "Beside each official winner, the other conference's No. 1.",
    "player-of-the-month": "Global Rating per game that month, weighted by the share of his team's games he played. "
                           "Beside each official winner, the other conference's No. 1.",
    "defensive-player-of-the-month": "The best defensive score that month, in each conference.",
}
HOW_LIMITS = {
    "conference-finals-mvp": "Retro picks start in 1973-74.",
    "playoff-mvp": "Retro picks start in 1973-74.",
    "all-playoff-team": "Retro picks start in 1973-74.",
    "playoff-rookie-of-the-year": "Retro picks start in 1973-74.",
    "playoff-clutch-player": "Clutch numbers come from play-by-play, which starts in 1996-97.",
    "playoff-defensive-player": "Playoff defensive scores start in 2015-16.",
    "all-playoff-defensive-team": "Playoff defensive scores start in 2015-16.",
    "playoff-hustle-award": "Hustle numbers start in 2015-16.",
    "clutch-player-of-the-year": "Clutch numbers come from play-by-play, which starts in 1996-97.",
    "most-improved-player": "Retro picks start in 1973-74.",
    "all-nba-team": "Retro 3rd Teams start in 1973-74.",
    "all-defensive-team": "Regular-season retro defense starts in 2016-17.",
    "defensive-player-of-the-month": "Regular-season retro defense starts in 2016-17.",
    "player-of-the-week": "Until 2000-01 the NBA named one winner for the whole league each week. The Retro pick is the best "
                          "player that week from the other conference. Retro picks cover 1983-84 to 2000-01, the seasons "
                          "with dated official winners.",
    "player-of-the-month": "Until 2000-01 the NBA named one winner for the whole league each month. The Retro pick is the best "
                          "player that month from the other conference. Retro picks cover 1983-84 to 2000-01, the seasons "
                          "with dated official winners.",
    "hustle-award": "Hustle numbers start in 2015-16.",
}
STRIP_POINTS = (
    "Every official NBA winner is kept as is.",
    "Retro picks fill seasons before an award existed and awards the NBA never gave: Playoff MVP, All-Playoff Teams, "
    "and playoff clutch, defense, rookie, sixth man and hustle awards.",
    "Retro winners are chosen by Global Rating, an all-in-one player rating built from box scores (clutch from "
    "play-by-play), made by Alberto de Roa.",
    "Retro picks start in 1973-74, when blocks and steals were first tracked.",
)
TM_KINDS = ("indiv", "series")        # the time machine: one row per individual award
TM_NONE = "No individual awards this season. Team selections are on the full season page."

# One heading system on player, team, award and season pages: H2 group, H3 award + one-line subtitle,
# H4 team tier. Group ids keep the old anchors.
GROUP_H2 = (("playoff", "Playoff awards"), ("regular", "Regular-season awards"), ("weekly", "Weekly & monthly awards"))
# what the stat line covers, in the award subtitle ("4 wins · regular-season stats that year")
SCOPE_SUB = {"rs": "regular-season stats that year", "po": "stats are from that whole postseason",
             "fin": "stats are from the Finals only", "cf": "stats are from that series only",
             "ser": "stats are from that series only", "first": "stats are from his team's first 25 games",
             "win": "stats are from that week only", "mon": "stats are from that month only",
             "cl": "clutch stats only (last five minutes of the fourth or overtime, score within five)",
             "pcl": "playoff clutch stats only (last five minutes of the fourth or overtime, score within five)"}
# what a Retro pick is ranked on, in a few words ("Retro pick · Global Rating")
BASIS_SHORT = {
    "PO_GR_ABS": "total playoff Global Rating", "GR_LINEAR": "Global Rating",
    "PO_GR_ABS (that series only)": "Global Rating in that series", "PO_GR_ABS (Finals only)": "Global Rating in the Finals",
    "rate x availability": "Global Rating per game and availability", "defensive score": "defensive score",
    "defensive score, drawn to his season, x sqrt(games/most games)": "playoff defensive score",
    "gain in per-game rating": "Global Rating gain", "clutch rating": "Alberto de Roa's clutch rating",
    "rating, All-NBA Global Rating sheet": "Global Rating", "hustle score": "hustle score",
    "rating with games": "Global Rating over the first 25 games",
}
_TIMES = {1: "once", 2: "twice", 3: "three times", 4: "four times", 5: "five times", 6: "six times",
          7: "seven times", 8: "eight times", 9: "nine times", 10: "ten times"}


def times(n):
    return _TIMES.get(n, f"{n} times")


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def tint(h, keys):
    """Leader tint (class ld) on the stat-line cells of `keys` (gp, ppg, ...) in one stat line."""
    labs = {lab for k, lab, _ in STATS if k in keys and k != "gp"}      # GP is never tinted
    if not labs:
        return h
    return CELL.sub(lambda m: (f'<span class="{m.group(1)} ld">{m.group(2)} <span class="n">{m.group(3)}</span></span>'
                               if m.group(2) in labs else m.group(0)), h)


def caption(text):
    return f'<caption class="vh">{e(text)}</caption>'


def ordinal(n):
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def rel(frm, to):
    """Relative URL from page path `frm` to page path `to` (both '' or 'x/y/')."""
    up = "../" * frm.count("/")
    return (up + to) or "./"


def cat_of(aw):
    if aw["kind"] == "periodic":
        return "weekly"
    if aw["sec"] == "playoff":
        return "playoff"
    if aw["kind"] in ("team", "allstar"):
        return "team"
    return "major"


def fold(s):
    return re.sub(r"[^a-z0-9 ]+", " ", ascii_fold(s).lower()).strip()


def rank_labels(vals):
    """[10, 9, 9, 7] -> ['1', 'T-2', 'T-2', '4']"""
    out, cnt = [], Counter(vals)
    for i, v in enumerate(vals):
        r = vals.index(v) + 1
        out.append(f"T-{r}" if cnt[v] > 1 else str(r))
    return out


# ---------------------------------------------------------------------------
class Site:
    def __init__(self, m):
        self.m = m
        # hidden awards leave the site entirely (counts, player and season pages, search, leaders.json)
        self.hidden = {s: m.entries.pop(s, {}) for s in HIDDEN}
        self.cut = self._retro_cutoff(m)
        # position and height for team-list order: nba-player-data bio first, Alberto's NOTE (row "pos") second
        self.bio = {}
        for b in m.s["bio"]:
            self.bio.setdefault(m.km.key(b["PLAYER"]), b)
        self.pos_missing, self.height_missing = set(), set()
        self.apages = [p for p in award_pages() if any(m.entries[s] for s in (p["members"] or [p["slug"]]))]
        self.apage_by_slug = {p["slug"]: p for p in award_pages()}
        missing = {p["slug"] for p in self.apages} - {sl for sl, _ in CHIP_ORDER}
        if missing:      # every award page needs a place in the player-page chip order
            raise SystemExit(f"CHIP_ORDER is missing {sorted(missing)}")
        self.seasons = sorted({se for s in m.entries.values() for se in s} | set(range(M.FIRST_SEASON, 2027)))
        self.lines = json.loads((DATA / "stat_lines.json").read_text(encoding="utf-8")) \
            if (DATA / "stat_lines.json").exists() else {}
        # clutch-only lines for the two clutch awards (scripts/clutch_stats.py, from play-by-play)
        if (DATA / "clutch_lines.json").exists():
            self.lines.update(json.loads((DATA / "clutch_lines.json").read_text(encoding="utf-8")))
        sp = DATA / "stat_line_sources.json"
        if sp.exists():
            STAT_SRC.update(json.loads(sp.read_text(encoding="utf-8")))
        vp = DATA / "voting_results.json"
        if vp.exists():
            VOTE_PAGES.update({int(k): v for k, v in json.loads(vp.read_text(encoding="utf-8")).get("links", {}).items()})
        # series opponent / result and playoff exit per stat-line key (scripts/stats.py, from the box scores)
        cp = DATA / "series_context.json"
        self.ctx = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
        self.clutch = {}
        for (se, lst), rows in m.lists.items():
            if lst in ("Clutch Player of the Year", "Playoff Clutch Player"):
                for r in rows:
                    self.clutch[(lst, se, m.km.key(r["PLAYER_NAME"]))] = r
        self._players()
        self._honors()
        self.sneakers = self._sneakers()

    @staticmethod
    def _retro_cutoff(m):
        """Drop retro picks before RETRO_FROM. Returns {slug: dict(seasons, picks, keys)}, where keys
        are every player listed in a dropped pick (their pages may have to become stubs)."""
        cut = {}
        for slug, frm in RETRO_FROM.items():
            by = m.entries.get(slug, {})
            out = dict(seasons=0, picks=0, keys=set())
            for se in [se for se in by if se < frm]:
                ent = by[se]
                if M.BY_SLUG[slug]["kind"] == "periodic":
                    for d in ent.get("dated", []):
                        if d.get("retro"):
                            out["picks"] += 1
                            out["keys"].add(d["retro"]["key"])
                            d["retro"] = None
                    for d in ent.pop("retro_only", []):
                        for c in ("east", "west"):
                            if d.get(c):
                                out["picks"] += 1
                                out["keys"].add(d[c]["key"])
                    ent["retro_only"] = []
                    if ent["src"] == "retro" or not (ent.get("dated") or ent.get("dated2") or ent.get("undated")):
                        del by[se]
                        out["seasons"] += 1
                    elif ent["src"] == "mixed":
                        ent["src"] = "real"
                    continue
                if ent["src"] != "retro":
                    continue      # official winners, and seasons that mix them in, stay as they are
                for g in ent["groups"]:
                    for r in g["rows"]:
                        out["keys"].add(r["key"])
                        out["picks"] += 1 if r["win"] else 0
                del by[se]
                out["seasons"] += 1
            cut[slug] = out
        return cut

    def _sneakers(self):
        """Player key -> his row in sneakers.json. Matched by name and years: the key keeps the birth year of players who
        share a name, and one of the page's honors has to fall in a season he played (his seasons are listed under his own
        name, birth year included), so a namesake's page never gets the link."""
        played, out = defaultdict(set), {}
        for name, se, _ in self.m.s["pst"]:
            played[name].add(se)
        for name, row in SN.load(DATA / "source" / "sneakers.json").items():
            p = self.P.get(self.m.km.key(name))
            if not p:
                continue
            on = {i["se"] for kind in ("wins", "finishes") for lst in p[kind].values() for i in lst}
            on |= {se for by in p["periodic"].values() for se in by}
            if on & played[name]:
                out[self.m.km.key(name)] = row
        return out

    # -- players -------------------------------------------------------------
    def _players(self):
        m = self.m
        P = defaultdict(lambda: dict(wins=defaultdict(list), finishes=defaultdict(list),
                                     periodic=defaultdict(lambda: defaultdict(lambda: [0, 0])),
                                     pdates=defaultdict(lambda: defaultdict(list)),   # slug -> se -> [(label, retro)]
                                     wiki=False))
        for slug, by in m.entries.items():
            aw = M.BY_SLUG[slug]
            for se, ent in by.items():
                retro = ent["src"] == "retro"
                if aw["kind"] == "periodic":
                    src = "bbref" if ent.get("bbref") else "wiki"
                    # pdates items: (label, retro, stat-line scope, team) for the player page rows
                    for d in ent.get("dated", []):
                        sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                        P[d["real"]["key"]]["periodic"][slug][se][0] += 1
                        P[d["real"]["key"]]["pdates"][slug][se].append((d["label"], False, sc, d["real"].get("team")))
                        P[d["real"]["key"]][src] = True
                        if d["retro"]:
                            P[d["retro"]["key"]]["periodic"][slug][se][1] += 1
                            P[d["retro"]["key"]]["pdates"][slug][se].append(
                                (d["label"], True, SC.csv_period_scope(se, d["retro"].get("period")), d["retro"].get("team")))
                    for d in ent.get("dated2", []):
                        sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                        for side in ("east", "west", "other"):
                            for r in d.get(side, []):
                                P[r["key"]]["periodic"][slug][se][0] += 1
                                P[r["key"]]["pdates"][slug][se].append((d["label"], False, sc, r.get("team")))
                                P[r["key"]][src] = True
                    for u in ent.get("undated", []):
                        P[u["key"]]["periodic"][slug][se][0] += u["count"]
                    for r in ent.get("retro_only", []):
                        for c in ("east", "west"):
                            if r[c]:
                                P[r[c]["key"]]["periodic"][slug][se][1] += 1
                                P[r[c]["key"]]["pdates"][slug][se].append(
                                    (r["label"], True, SC.csv_period_scope(se, r[c].get("period")), r[c].get("team")))
                    continue
                for g in ent["groups"]:
                    for r in g["rows"]:
                        item = dict(se=se, retro=retro, place=r.get("place"), label=g["label"], team=r.get("team"),
                                    scope=SC.award_scope(slug, se, g))
                        (P[r["key"]]["wins"] if r["win"] else P[r["key"]]["finishes"])[slug].append(item)
        self.P = P
        used = {}
        self.slug = {}
        gone = {k for c in self.cut.values() for k in c["keys"]}
        for key in sorted(set(P) | gone, key=lambda k: (m.names[k], k)):   # dropped players keep their slot,
            s = slugify(m.names[key])                                         # so nobody else's URL moves
            if s in used:
                n = 2
                while f"{s}-{n}" in used:
                    n += 1
                s = f"{s}-{n}"
            used[s] = key
            self.slug[key] = s
        for key, p in P.items():
            p["real"] = sum(1 for lst in p["wins"].values() for i in lst if not i["retro"])
            p["retro"] = sum(1 for lst in p["wins"].values() for i in lst if i["retro"])
            p["indexed"] = (p["real"] + p["retro"]) > 0

    def _honors(self):
        """counts[key][slug] = [nba, retro]: one honor per award, season and period (co-winners
        each get one, East and West each count). Vote finishes and retro places 2-5 never count."""
        C = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        seen = set()
        team_h = defaultdict(list)          # franchise code -> [(key, slug, se, retro, team name, scope, label, row)]
        season_h = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0])))

        def add(key, slug, se, retro, tag, team="", scope=None, label=None, row=None):
            sig = (key, slug, se, tag)
            if sig in seen:
                return
            seen.add(sig)
            C[key][slug][1 if retro else 0] += 1
            season_h[se][key][slug][1 if retro else 0] += 1
            for tn in [t for t in (team or "").split(" / ") if t]:
                code = T.franchise_of(tn, se)
                if code:
                    team_h[code].append((key, slug, se, retro, tn, scope, label, row))

        for slug, by in self.m.entries.items():
            aw = M.BY_SLUG[slug]
            for se, ent in by.items():
                if aw["kind"] == "periodic":
                    for d in ent.get("dated", []):
                        sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                        add(d["real"]["key"], slug, se, False, d["label"], d["real"].get("team"), sc, d["label"])
                        if d["retro"]:
                            add(d["retro"]["key"], slug, se, True, d["label"], d["retro"].get("team"),
                                SC.csv_period_scope(se, d["retro"].get("period")), d["label"])
                    for d in ent.get("dated2", []):
                        sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                        for side in ("east", "west", "other"):
                            for r in d.get(side, []):
                                add(r["key"], slug, se, False, d["label"] + side, r.get("team"), sc, d["label"])
                    unit = "month" if "month" in slug else "week"
                    for u in ent.get("undated", []):
                        for i in range(u["count"]):
                            add(u["key"], slug, se, False, f"u{i}", u.get("team"), None, f"Date not on record ({unit})")
                    for d in ent.get("retro_only", []):
                        for c in ("east", "west"):
                            if d[c]:
                                add(d[c]["key"], slug, se, True, d["label"] + c, d[c].get("team"),
                                    SC.csv_period_scope(se, d[c].get("period")), d["label"])
                    continue
                for g in ent["groups"]:
                    for r in g["rows"]:
                        if r["win"]:
                            add(r["key"], slug, se, ent["src"] == "retro", g["label"] or "", r.get("team"),
                                SC.award_scope(slug, se, g), None, r)
        self.C = C
        self.team_h = team_h
        self.season_h = season_h

    def total(self, key, mode="official", cats=DEFAULT_CATS):
        nba = retro = 0
        for slug, (a, b) in self.C[key].items():
            if cat_of(M.BY_SLUG[slug]) in cats:
                nba += a
                retro += b
        return {"official": nba, "retro": nba + retro, "gains": retro}[mode], nba, retro

    # -- links ---------------------------------------------------------------
    def ppath(self, key):
        return f"players/{self.slug[key]}/"

    def plink(self, key, frm, cls="pn", anchor=""):
        return f'<a class="{cls}" href="{rel(frm, self.ppath(key))}{anchor}">{e(self.m.names[key])}</a>'

    def tlink(self, name, se, frm):
        code = T.franchise_of(name, se)
        if not code:
            return e(name)
        return f'<a class="tn" href="{rel(frm, "teams/" + T.FRANCHISE_SLUG[code] + "/")}">{e(name)}</a>'

    def teams_html(self, team, se, frm):
        if not team:
            return ""
        return '<span class="tm">' + " / ".join(self.tlink(t, se, frm) for t in team.split(" / ")) + "</span>"

    def head_img(self, key, size=32, lazy=True):
        stem = self.m.heads.get(key)
        if not stem:
            return ""
        ld = ' loading="lazy"' if lazy else ' fetchpriority="high"'
        sz = "" if size == 32 else f' style="--s:{size}px"'
        return (f'<span class="ph"{sz}><img src="{(HEADSHOT_320 if size > 64 else HEADSHOT).format(e(stem))}" alt="" width="{size}" '
                f'height="{size}"{ld} onerror="this.parentNode.remove()"></span>')

    # -- stat lines ------------------------------------------------------------
    def line(self, scope, key):
        if not scope or scope.startswith("na:"):
            return None
        return self.lines.get(SC.key(scope, key))

    @staticmethod
    def rates(t, se):
        """t = totals in stats.FIELDS order -> dict of display values (None = n/a)."""
        gp, mn, pts, reb, ast, stl, blk, fgm, fga, ftm, fta, tov = t
        def per(x):
            return None if x is None else x / gp
        ts = None
        if pts is not None and fga is not None and fta is not None and (fga + 0.44 * fta) > 0:
            ts = pts / (2 * (fga + 0.44 * fta)) * 100
        return dict(gp=gp, mpg=per(mn), ppg=per(pts), rpg=per(reb), apg=per(ast), spg=per(stl), bpg=per(blk), ts=ts)

    def statrow_values(self, scope, key):
        t = self.line(scope, key)
        return self.rates(t, 0) if t else None

    def stat_html(self, vals, extra=None, lead=frozenset(), scope=None, pbp=False, no_mpg=False):
        """The stat line under a name: GP, PPG, RPG, APG, SPG, BPG, TS% (no minutes per game anywhere). On a phone only GP,
        PPG, RPG and APG show until "More stats" is tapped (cells marked m). vals None -> not available.
        A missing stat (None) is left out, label and all.
        Values are plain; mark_leaders() bolds the best value per stat in a season block."""
        ex = "".join(f'<span class="c x">{e(k)} <span class="n">{e(v)}</span></span>' for k, v in (extra or []))
        if scope and scope.startswith("na:"):
            return f'<div class="sl">{ex}<span class="na">Stats not in the box score data</span></div>'
        if not vals:
            return f'<div class="sl">{ex}<span class="na">Stat line not available</span></div>'
        out, more = [], False
        for k, lab, m in STATS:
            v = vals.get(k)
            if v is None:
                continue
            txt = str(v) if k == "gp" else f"{v:.1f}"
            more |= bool(m)
            out.append(f'<span class="c{" m" if m else ""}">{lab} <span class="n">{txt}</span></span>')
        src = '<span class="src">from play-by-play</span>' if pbp else ""
        btn = '<button class="mst" aria-expanded="false">More stats</button>' if more else ""
        return f'<div class="sl">{ex}{"".join(out)}{src}{btn}</div>'

    def extras(self, slug, se, row):
        key = row["key"]
        if slug == "most-improved-player":
            out = []
            now, prev = self.line(f"rs:{se}", key), self.line(f"rs:{se - 1}", key)
            if now and prev and now[2] is not None and prev[2] is not None:
                d = now[2] / now[0] - prev[2] / prev[0]
                out.append(("PPG change", f"{d:+.1f}"))
            csv = row.get("csv")
            if csv and csv.get("RANKED_ON") == "gain in per-game rating":
                out.append(("Global Rating change", f"+{float(csv['VALUE']):.2f}"))
            return out or None
        if slug in ("clutch-player-of-the-year", "playoff-clutch-player"):
            lst = "Clutch Player of the Year" if slug == "clutch-player-of-the-year" else "Playoff Clutch Player"
            t = self.line(SC.award_scope(slug, se), key)
            if t and t[2] is not None:
                # the line itself is clutch-only (GP = clutch games), so only the clutch points total is added
                return [("Clutch PTS", str(t[2]))]
            r = row.get("csv") or self.clutch.get((lst, se, key))
            g, p = clutch_numbers(r)
            if g is not None:
                return [("Clutch GP", str(g)), ("Clutch PTS", str(p))]
            return None
        return None

    # -- row renderers ---------------------------------------------------------
    def tag(self, retro):
        return '<span class="tag retro">Retro</span>' if retro else '<span class="tag nba">NBA</span>'

    def row_html(self, r, frm, se, scope, mark="", win=False, extra=None, lead=frozenset(), why="", slug=None):
        vals = None if scope is None else self.statrow_values(scope, r["key"])
        mk = f'<span class="mk">{mark}</span>' if mark else ""
        return (f'<li class="r{" win" if win else ""}"><div class="rh">{self.head_img(r["key"])}'
                f'<div class="who">{self.plink(r["key"], frm)}{self.teams_html(r.get("team"), se, frm)}</div>{mk}</div>'
                f'{self.stat_html(vals, extra, lead, scope, STAT_SRC.get(M.season_label(se)) == "pbp", slug in NO_MPG)}{why}</li>')

    def leaders_of(self, rows, se, scope_of):
        """Stat keys where each row leads the listed names (bold)."""
        vals = {id(r): self.statrow_values(scope_of(r), r["key"]) for r in rows}
        lead = defaultdict(set)
        if sum(1 for v in vals.values() if v) < 2:
            return lead
        for k in ("ppg", "rpg", "apg", "spg", "bpg", "ts"):     # GP is never tinted
            have = [v[k] for v in vals.values() if v and v.get(k) is not None]
            if len(have) < 2:          # nothing to compare: no tint (same rule as mark_leaders)
                continue
            best = max(have)
            for r in rows:
                v = vals[id(r)]
                if v and v.get(k) is not None and round(v[k], 1) == round(best, 1):
                    lead[id(r)].add(k)
        return lead

    def why_html(self, r, se):
        """'Why this pick?' under a Retro winner: Alberto's fields, described, plus the next four."""
        csv = r.get("csv")
        if not csv:
            return ""
        rows = self.m.lists.get((se, csv["LIST"]), [])
        rows = [x for x in rows if x["PERIOD"] == csv["PERIOD"]][:5]
        basis = RANKED_ON.get(csv["RANKED_ON"], csv["RANKED_ON"])
        name = self.m.names[r["key"]]
        txt = [f"Ranked on {basis}."]
        val = csv["VALUE"]
        bits = []
        if csv.get("GP"):
            bits.append(f"{csv['GP']} games")
        g, p = clutch_numbers(csv)
        if g is not None:
            bits.append(f"{g} clutch games and {p} clutch points")
        txt.append(f"{name}: {val}" + (f", over {', '.join(bits)}" if bits else "") + ".")
        if csv.get("PERIOD") and len(csv["PERIOD"]) in (7, 10):
            txt.append(f"Period: {period_words(csv['PERIOD'])}.")
        note = csv.get("NOTE", "")
        if note and g is None:
            txt.append(f"Note: {note}.")
        clutch = any(clutch_numbers(x)[0] is not None for x in rows)
        head = "<th scope=\"col\" class=\"whp\">Place</th><th scope=\"col\" class=\"l\">Player</th><th scope=\"col\">Value</th>" \
               "<th scope=\"col\">GP</th>" + \
               ("<th scope=\"col\">Clutch GP</th><th scope=\"col\">Clutch PTS</th>" if clutch else "")
        trs = []
        for x in rows:
            k = self.m.rkey(x["PLAYER_NAME"], se)
            nm = self.plink(k, self._frm) if k in self.P else e(M.strip_year(x["PLAYER_NAME"]))
            cg, cp = clutch_numbers(x)
            trs.append(f'<tr{" class=\"win\"" if x["PLACE"] == "1" else ""}><td class="whp">{e(x["PLACE"])}</td><td class="l">{nm}</td>'
                       f'<td>{e(x["VALUE"])}</td><td>{e(x["GP"] or "–")}</td>'
                       + (f'<td>{"–" if cg is None else cg}</td><td>{"–" if cp is None else cp}</td>' if clutch else "")
                       + "</tr>")
        tbl = (f'<div class="tw" role="region" aria-label="How the top five compared" tabindex="0"><table class="lb sm">'
               f'{caption(f"{M.season_label(se)}: how the top five compared")}'
               f'<thead><tr>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>') if len(rows) > 1 else ""
        return (f'<details class="why"><summary>Why this pick?</summary><div class="wb"><p>{e(" ".join(txt))}</p>'
                f'{"<p>How the next four compared on the same numbers:</p>" if len(rows) > 1 else ""}{tbl}</div></details>')

    # -- award blocks ------------------------------------------------------------
    def block_body(self, aw, se, ent, frm, vs=False, bold=True, scope_line=True):
        """One award, one season. bold=False leaves leader bolding to the caller (family blocks)."""
        self._frm = frm
        self._slug = aw["slug"]
        if aw["kind"] == "periodic":
            h = self.periodic_body(aw, se, ent, frm)
            return mark_leaders(h) if bold else h
        parts = []
        indiv = aw["kind"] in ("indiv", "series")
        retro = ent["src"] == "retro"
        sc0 = SC.award_scope(aw["slug"], se, ent["groups"][0] if ent["groups"] else None)
        if scope_line:
            parts.append(f'<p class="scope">Stat lines: {e(SCOPE_WORDS.get(sc0.split(":")[0], ""))}</p>')
        for g in ent["groups"]:
            if g["label"]:
                lab = e(g["label"])
                if g.get("pair"):
                    kind = g["label"].split(":")[0]
                    lab = f'{e(kind)}: {self.tlink(g["pair"][0], se, frm)} vs. {self.tlink(g["pair"][1], se, frm)}'
                elif aw["slug"] == "conference-finals-mvp":
                    lab = e(g["label"])
                parts.append(f'<p class="glabel">{lab}</p>')
            sc_of = lambda r, g=g: SC.award_scope(aw["slug"], se, g)   # noqa: E731
            lis = []
            for r in (self.team_order(g["rows"]) if aw["slug"] in FAMILY_OF else g["rows"]):
                if indiv:
                    mark = ("Winner" if r["win"] else ordinal(r["place"]))
                    if not r["win"] and ent["src"] == "real":
                        mark = f"{ordinal(r['place'])} in voting"
                else:
                    mark = e(r.get("pos") or "")
                    if aw["kind"] == "allstar" and r.get("note"):
                        mark = e(r["note"].split(";")[0].capitalize())
                why = self.why_html(r, se) if (retro and r["win"] and indiv) else ""
                lis.append(self.row_html(r, frm, se, sc_of(r), mark, win=r["win"] and indiv,
                                         extra=self.extras(aw["slug"], se, r), why=why, slug=aw["slug"]))
            parts.append(f'<ol class="plist">{"".join(lis)}</ol>')
            if vs and indiv:
                parts.append(self.vs_html(aw, se, g, frm, retro))
        if ent["src"] == "real" and aw["kind"] == "indiv" and aw.get("votes"):
            if not ent.get("votes"):
                parts.append('<p class="small">No voting results on record for this season.</p>')
            elif se >= 2014:
                url = VOTE_PAGES.get(se)
                if url:
                    parts.append(f'<p class="small">Full ballots: <a href="{e(url)}" rel="noopener">official NBA '
                                 f'voting results</a></p>')
        h = "".join(parts)
        return mark_leaders(h) if bold else h

    def team_order(self, rows):
        """Guards, then forwards, then centers (first listed position: G-F is G, F-C is F); shortest first
        within a position, then last name. No known position: last, by last name."""
        def key(r):
            b = self.bio.get(r["key"]) or {}
            pos = POS1.get((b.get("POS") or "").split("-")[0].strip().upper()) or \
                POS1.get((r.get("pos") or "").split("-")[0].strip().upper())
            hm = re.match(r"\s*(\d+)\D+(\d+)", b.get("HEIGHT") or "")
            h = int(hm.group(1)) * 12 + int(hm.group(2)) if hm else None
            if not pos:
                self.pos_missing.add(r["key"])
            if h is None:
                self.height_missing.add(r["key"])
            name = self.m.names[r["key"]]
            return ("GFC".index(pos) if pos else 3, h if (h is not None and pos) else 999, last_name(name), name)
        return sorted(rows, key=key)

    def vs_html(self, aw, se, g, frm, retro):
        rows = g["rows"]
        w = next((r for r in rows if r["win"]), None)
        ru = next((r for r in rows if not r["win"] and r.get("place") == 2), None)
        if not w or not ru:
            return ""
        sc = SC.award_scope(aw["slug"], se, g)
        a, b = self.statrow_values(sc, w["key"]), self.statrow_values(sc, ru["key"])
        if not a or not b:
            return ""
        lab = M.season_label(se)
        gid = f"vs-{lab}" + (f"-{slugify(g['label'])}" if g.get("label") else "")
        trs = []
        for k, name, _ in STATS:
            va, vb = a.get(k), b.get(k)
            if va is None or vb is None:          # missing stat: leave the row out
                continue
            fa = str(va) if k == "gp" else f"{va:.1f}"
            fb = str(vb) if k == "gp" else f"{vb:.1f}"
            ca = ' class="ld"' if k != "gp" and round(va, 1) > round(vb, 1) else ""    # GP is never tinted
            cb = ' class="ld"' if k != "gp" and round(vb, 1) > round(va, 1) else ""
            trs.append(f'<tr><th scope="row">{name}</th><td{ca}>{fa}</td><td{cb}>{fb}</td></tr>')
        place2 = "Retro No. 2" if retro else "Vote rank 2"
        return (f'<details class="vs" id="{gid}"><summary>Winner vs runner-up</summary><div class="vb">'
                f'<div class="tw" role="region" aria-label="Winner vs runner-up, {e(lab)}" tabindex="0"><table class="lb sm">'
                f'{caption(f"{lab}: winner vs runner-up")}'
                f'<thead><tr><th scope="col">{e(SC.describe(sc))}</th><th scope="col">{self.plink(w["key"], frm)}<small>Winner</small></th>'
                f'<th scope="col">{self.plink(ru["key"], frm)}<small>{place2}</small></th></tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div>'
                f'<p class="small"><a class="share" href="#{gid}">Share this comparison</a></p></div></details>')

    def periodic_body(self, aw, se, ent, frm):
        parts = []
        if ent.get("dated") or ent.get("dated2") or ent.get("retro_only"):
            parts.append('<p class="scope">Stat lines: regular-season games in the dates shown</p>')
        if ent.get("dated"):
            items = []
            for d in ent["dated"]:
                sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                rows = self.row_html(d["real"], frm, se, sc, self.tag(False) + (f' {e(d["real"]["conf"])}' if d["real"].get("conf") else ""), True)
                if d["retro"]:
                    sc2 = SC.csv_period_scope(se, d["retro"].get("period"))
                    rows += self.row_html(d["retro"], frm, se, sc2, f'{self.tag(True)} {e(d["retro"]["conf"])}', False,
                                          why=self.why_html(d["retro"], se))
                items.append(f'<li class="wk"><p class="wkl">{e(d["label"])}</p><ol class="plist">{rows}</ol></li>')
            parts.append(f'<ol class="weeks">{"".join(items)}</ol>')
        if ent.get("dated2"):
            items = []
            for d in reversed(ent["dated2"]):
                sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                rows = ""
                for side in ("east", "west", "other"):
                    for r in d.get(side, []):
                        rows += self.row_html(r, frm, se, sc, self.tag(False) + (f" {side.capitalize()}" if side != "other" else ""), True)
                items.append(f'<li class="wk"><p class="wkl">{e(d["label"])}</p><ol class="plist">{rows}</ol></li>')
            parts.append(f'<ol class="weeks">{"".join(items)}</ol>')
        if ent.get("undated"):
            und = ent["undated"]
            split = any(u.get("conf") for u in und)
            groups = [("East", [u for u in und if u.get("conf") == "East"]),
                      ("West", [u for u in und if u.get("conf") == "West"]),
                      ("", [u for u in und if u.get("conf") not in ("East", "West")])] if split else [("", und)]
            parts.append('<p class="small">Dates for this season are not in our sources, so no stat lines are shown.</p>')
            for lab, us in groups:
                if not us:
                    continue
                if lab:
                    parts.append(f'<p class="glabel">{lab}</p>')
                rows = "".join(self.row_html(u, frm, se, None, self.tag(False) + (f' ×{u["count"]}' if u["count"] > 1 else ""))
                               .replace('<div class="sl"><span class="na">Stat line not available</span></div>', "")
                               for u in us)
                parts.append(f'<ol class="plist">{rows}</ol>')
        if ent.get("retro_only"):
            items = []
            for d in ent["retro_only"]:
                rows = ""
                for c in ("east", "west"):
                    if d[c]:
                        sc = SC.csv_period_scope(se, d[c].get("period"))
                        rows += self.row_html(d[c], frm, se, sc, f"{self.tag(True)} {c.capitalize()}", True,
                                              why=self.why_html(d[c], se))
                items.append(f'<li class="wk"><p class="wkl">{e(d["label"])}</p><ol class="plist">{rows}</ol></li>')
            parts.append(f'<ol class="weeks">{"".join(items)}</ol>')
        return "".join(parts)

    def has_retro(self, ent):
        return ent["src"] in ("retro", "mixed") and (ent["src"] == "retro" or any(d.get("retro") for d in ent.get("dated", [])))

    def src_tags(self, ent):
        if ent["src"] == "retro":
            return self.tag(True)
        if self.has_retro(ent):
            return self.tag(False) + self.tag(True)
        return self.tag(False)

    def award_title(self, aw, se=None):
        if aw["slug"] == "conference-finals-mvp" and se and se < 1971:
            return "Division Finals MVP"
        return aw["name"]

    # -- headings: subtitles ------------------------------------------------------
    def basis_sub(self, aw, ent):
        """How one season of one award was decided: 'Official vote', 'Retro pick · Global Rating', ..."""
        if aw["kind"] == "periodic":
            if ent["src"] == "retro":
                return "Retro picks"
            return "Official, with Retro picks" if self.has_retro(ent) else "Official"
        if aw["kind"] in ("team", "allstar"):
            return "Retro picks" if ent["src"] == "retro" else "Official selections"
        if ent["src"] == "retro":
            ws = [r for g in ent["groups"] for r in g["rows"] if r["win"]]
            b = next((r["csv"]["RANKED_ON"] for r in ws if r.get("csv")), None)
            word = "Retro picks" if len(ws) > 1 else "Retro pick"
            return word + (f" · {BASIS_SHORT.get(b) or RANKED_ON.get(b, b)}" if b else "")
        return "Official vote" if aw.get("votes") else "Official"

    def family_sub(self, p, se):
        off, ret = [], []
        for s in p["members"]:
            ent = self.m.entries[s].get(se)
            if ent:
                (ret if ent["src"] == "retro" else off).append(tier_of(s)[0])

        def j(xs):
            return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
        if off and ret:
            return f"{j(off)} Team official, {j(ret)} Team Retro"
        return "Retro picks" if ret else "Official selections"

    @staticmethod
    def scope_sub(scope):
        return SCOPE_SUB.get((scope or "").split(":")[0], "")

    def series_ctx(self, aw, se, g, frm):
        """'Eastern Conference Finals · Indiana Pacers def. New York Knicks 4-2' (from the box scores), or ''."""
        if aw["slug"] not in ("conference-finals-mvp", "finals-mvp"):
            return ""
        sc = SC.award_scope(aw["slug"], se, g)
        lab = g.get("label") or ""
        if aw["slug"] == "finals-mvp":
            name = "NBA Finals"
        else:
            name = self.cf_series(se, g) or \
                (lab.split(":")[0] if ":" in lab else lab).replace(" MVP", "").strip() or "Conference Finals"
        w = next((r for r in g["rows"] if r["win"]), None)
        c = self.ctx.get(SC.key(sc, w["key"])) if w else None
        res = ""
        if c and c.get("o"):
            t = c.get("t") or (w.get("team") or "").split(" / ")[0]
            a, b, x, y = (t, c["o"], c["w"], c["l"]) if c["w"] > c["l"] else (c["o"], t, c["l"], c["w"])
            res = f"{self.tlink(a, se, frm)} def. {self.tlink(b, se, frm)} {x}-{y}"
        elif g.get("pair"):
            res = f"{self.tlink(g['pair'][0], se, frm)} vs. {self.tlink(g['pair'][1], se, frm)}"
        return f"{e(name)} · {res}" if res else e(name)

    @staticmethod
    def cf_side(se, g):
        """'East' or 'West' for one Conference Finals MVP group: from the label (official seasons) or
        from the conference of the two teams (Retro seasons; teams.conference)."""
        lab = g.get("label") or ""
        if lab.startswith("Eastern"):
            return "East"
        if lab.startswith("Western"):
            return "West"
        sides = {T.conference(t, se) for t in (g.get("pair") or [])}
        return sides.pop() if len(sides) == 1 else None

    def cf_series(self, se, g):
        """'Eastern Conference Finals' / 'Western Division Finals' (Division Finals before 1970-71), or ''."""
        side = self.cf_side(se, g)
        if not side:
            return ""
        return f"{'Eastern' if side == 'East' else 'Western'} {'Division' if se < 1971 else 'Conference'} Finals"

    def cf_groups(self, aw, se, groups):
        """Conference Finals MVP groups East first, then West (every season); other awards unchanged."""
        if aw["slug"] != "conference-finals-mvp" or len(groups) < 2:
            return list(groups)
        order = {"East": 0, "West": 1}
        sides = [self.cf_side(se, g) for g in groups]
        if sorted(x or "" for x in sides) != ["East", "West"]:
            raise SystemExit(f"conference-finals-mvp {M.season_label(se)}: cannot tell East from West: {sides}")
        return [g for _, g in sorted(zip(sides, groups), key=lambda x: order[x[0]])]

    @staticmethod
    def group_short(g):
        lab = g.get("label") or ""
        if lab.startswith("Eastern"):
            return "East"
        if lab.startswith("Western"):
            return "West"
        if g.get("pair"):
            return f"{g['pair'][0]} vs. {g['pair'][1]}"
        return lab.split(":")[-1].strip()

    # -- award pages: the winner stands out -------------------------------------------
    def winner_row(self, aw, r, se, sc, frm, retro, lead):
        """64px headshot, 20px name, 'Winner' (and 'Retro'), team that season, then the stat line."""
        vals = self.statrow_values(sc, r["key"]) if sc else None
        sl = self.stat_html(vals, self.extras(aw["slug"], se, r), scope=sc, pbp=STAT_SRC.get(M.season_label(se)) == "pbp")
        # phones: GP PPG RPG APG TS% on one line, SPG and BPG left out (no "More stats" button here)
        sl = sl.replace('<button class="mst" aria-expanded="false">More stats</button>', "") \
               .replace('<span class="c m">TS% ', '<span class="c">TS% ')
        sl = tint(sl, lead)
        why = self.why_html(r, se) if retro else ""
        lbl = '<span class="wl">Winner</span>' + (' · <span class="rt">Retro</span>' if retro else "")
        return (f'<div class="wrow r">{self.head_img(r["key"], 64)}<div class="wwho"><span class="wl1"><span class="wlb">{lbl}</span> '
                f'<span class="wn">{self.plink(r["key"], frm)}</span></span>{self.teams_html(r.get("team"), se, frm)}</div>{sl}{why}</div>')

    def others_table(self, aw, rows, se, sc, frm, leads, cap, real):
        """The other finishers: Place | Player (32px headshot, team under the name) | GP ... TS% (+ extras)."""
        ext = {id(r): (self.extras(aw["slug"], se, r) or []) for r in rows}
        xl = []
        for r in rows:
            for k, _ in ext[id(r)]:
                if k not in xl:
                    xl.append(k)
        th = ('<th scope="col" class="l pl2">Place</th><th scope="col" class="l">Player</th>'
              + "".join(f'<th scope="col"{" class=" + chr(34) + "m" + chr(34) if k in PHONE_DROP else ""}>{lab}</th>' for k, lab, m in STATS)
              + "".join(f'<th scope="col" class="m">{e(x)}</th>' for x in xl))
        trs = []
        for r in rows:
            v = self.statrow_values(sc, r["key"]) if sc and not sc.startswith("na:") else None
            ld = leads.get(id(r), set())
            tds = []
            for k, lab, m in STATS:
                x = v.get(k) if v else None
                cls = " ".join(c for c in ("m" if k in PHONE_DROP else "", "ld" if k in ld and x is not None else "") if c)
                tds.append(f'<td{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>'
                           f'{"" if x is None else (x if k == "gp" else f"{x:.1f}")}</td>')
            xv = dict(ext[id(r)])
            tds += [f'<td class="m">{e(xv.get(x, ""))}</td>' for x in xl]
            pl = ordinal(r["place"]) if r.get("place") else ""
            trs.append(f'<tr><td class="l pl2">{pl}</td><th scope="row" class="l"><div class="op">{self.head_img(r["key"], 32)}'
                       f'<div class="opw">{self.plink(r["key"], frm)}<span class="opm">{f"<span class={chr(34)}plm{chr(34)}>{pl} · </span>" if pl else ""}'
                       f'{self.team_span(r.get("team"), se, frm)}</span></div></div></th>'
                       f'{"".join(tds)}</tr>')
        return (f'<div class="tw ot"><table class="lb ot">{caption(cap)}<thead><tr>{th}</tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div>')

    def team_span(self, team, se, frm):
        """Team under a name in a compact table: full name, 3-letter abbreviation on phones (CSS); always linked."""
        if not team:
            return ""
        out = []
        for t in team.split(" / "):
            inner = f'<span class="tfu">{e(t)}</span><span class="tab">{e(team_abbr(t, se))}</span>'
            code = T.franchise_of(t, se)
            out.append(f'<a class="tn" href="{rel(frm, "teams/" + T.FRANCHISE_SLUG[code] + "/")}" title="{e(t)}">{inner}</a>'
                       if code else inner)
        return '<span class="tm">' + " / ".join(out) + "</span>"

    def big_body(self, aw, se, ent, frm):
        """Individual award pages: per conference / series, one big winner row, then the other finishers
        in a compact table under 'Next in the vote' or 'Retro top five'. East and West winners sit side
        by side on wide screens."""
        self._frm = frm
        self._slug = aw["slug"]
        retro = ent["src"] == "retro"
        lab = M.season_label(se)
        sc0 = SC.award_scope(aw["slug"], se, ent["groups"][0] if ent["groups"] else None)
        parts = [f'<p class="scope">Stat lines: {e(SCOPE_WORDS.get(sc0.split(":")[0], ""))}</p>']
        multi = len(ent["groups"]) > 1
        heads, tails = [], []
        for g in self.cf_groups(aw, se, ent["groups"]):
            sc = SC.award_scope(aw["slug"], se, g)
            ws = [r for r in g["rows"] if r["win"]]
            rest = [r for r in g["rows"] if not r["win"]]
            leads = self.leaders_of(g["rows"], se, lambda r, sc=sc: sc)
            cx = self.series_ctx(aw, se, g, frm)
            cards = "".join(self.winner_row(aw, r, se, sc, frm, retro, leads.get(id(r), set())) for r in ws)
            heads.append(f'<div class="wgr">{f"<p class={chr(34)}gsub{chr(34)}>{cx}</p>" if cx else ""}{cards}</div>')
            tail = ""
            if rest:
                word = "Retro top five" if retro else "Next in the vote"
                series = self.cf_series(se, g) if multi and aw["slug"] == "conference-finals-mvp" else ""
                short = self.group_short(g) if multi and not series else ""
                cap = f"{lab} {self.award_title(aw, se)}{', ' + (series or short) if (series or short) else ''}: {word.lower()}"
                head = f"{e(series)} · {word}" if series else f'{word}{" · " + e(short) if short else ""}'
                tail += (f'<h3 class="nh">{head}</h3>'
                         + self.others_table(aw, rest, se, sc, frm, leads, cap, not retro))
            tail += self.vs_html(aw, se, g, frm, retro)
            if tail:
                tails.append(f'<div class="otg">{tail}</div>')
        parts.append(f'<div class="wins{" two" if multi else ""}">{"".join(heads)}</div>')
        parts += tails
        if ent["src"] == "real" and aw["kind"] == "indiv" and aw.get("votes"):
            if not ent.get("votes"):
                parts.append('<p class="small">No voting results on record for this season.</p>')
            elif se >= 2014:
                url = VOTE_PAGES.get(se)
                if url:
                    parts.append(f'<p class="small">Full ballots: <a href="{e(url)}" rel="noopener">official NBA '
                                 f'voting results</a></p>')
        return "".join(parts)

    # -- page shell ----------------------------------------------------------
    def page(self, path, title, desc, body, indexed=True, credit=False, bbref=False, scripts=("awards.js",),
             data=None):
        if "retro" in desc.lower() and not RETRO_SHOWN.search(body) and path not in RETRO_DESC_OK:
            raise SystemExit(f"{path or '/'}: description mentions retro picks, but the page shows none")
        canon = SITE + path
        robots = "" if indexed else '<meta name="robots" content="noindex, follow">\n'
        css = rel(path, "assets/awards.css")
        js = "".join(f'<script src="{rel(path, "assets/" + s)}" defer></script>\n' for s in scripts)
        root = rel(path, "")
        cr = ""          # no source credit line on the pages (removed Dec 2026); data and dates unchanged
        search = f"""<form class="srch" role="search" action="{root}" onsubmit="return false">
<label for="q" class="vh">Search players, awards, seasons or teams</label>
<input id="q" type="search" name="q" placeholder="Search players, awards, seasons or teams" autocomplete="off" spellcheck="false" enterkeyhint="go" aria-controls="q-res" aria-describedby="q-hint">
<p id="q-hint" class="vh">Results appear below as you type. Use the arrow keys and Enter.</p>
</form>
<div id="q-res" class="qres" data-root="{root}" aria-live="polite" hidden></div>"""
        dj = f'<script type="application/json" id="page-data">{json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")}</script>\n' if data else ""
        html = f"""<!doctype html>
<html lang="en">
<head>
<!-- HoopsMatic NBA Awards. (c) 2026 Jorge Sierra / HoopsMatic.com, https://hoopsmatic.com
     Original work. Unauthorized copying, reproduction, redistribution or derivative use of this
     code, its text, or its design is prohibited. build-id: {BUILD_ID} -->
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} | HoopsMatic</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canon)}">
{robots}<meta property="og:type" content="website">
<meta property="og:site_name" content="HoopsMatic">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canon)}">
<meta property="og:image" content="{OG_IMAGE}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#f5f5f7">
<link rel="icon" href="https://hoopsmatic.com/favicon.ico" sizes="48x48">
<link rel="icon" href="https://hoopsmatic.com/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="https://hoopsmatic.com/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{css}">
{js}</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<main class="container narrow" id="main">
{search}
{body}
</main>
{dj}<footer class="aw-footer">
{cr}<div class="aw-contact">
<p>Anything wrong? Email us at <a href="mailto:hoopsmatic@hoopsmatic.com">hoopsmatic@hoopsmatic.com</a></p>
<p>For any other inquiry, contact us at <a href="mailto:ads@hoopsmatic.com">ads@hoopsmatic.com</a></p>
</div>
</footer>
</body>
</html>
"""
        PAGES[path] = html
        if indexed:
            INDEXED.append(path)

    def back(self, path, to="", label="All NBA awards"):
        return f'<a class="back" href="{rel(path, to)}">← {label}</a>'

    # -- pages ---------------------------------------------------------------
    def build_all(self):
        self.build_seasons()
        self.build_awards()
        self.build_players()
        self.build_gone_players()
        self.build_teams()
        self.build_seasons_hub()
        self.build_players_hub()
        self.build_grid()
        self.build_retro_hub()
        self.build_how()
        self.build_main()
        self.build_404()
        self.write_assets()

    SECTIONS = [("playoffs", "Playoff awards"), ("regular-season", "Regular-season awards"),
                ("weekly-monthly", "Weekly & monthly awards")]

    def sec_of(self, aw):
        c = cat_of(aw)
        return {"playoff": "playoffs", "major": "regular-season", "team": "team-selections",
                "weekly": "weekly-monthly"}[c]

    def build_seasons(self):
        m = self.m
        for i, se in enumerate(self.seasons):
            lab = M.season_label(se)
            path = f"seasons/{lab}/"
            secs = defaultdict(list)
            credit = bbref = False
            heads = []
            for pg in self.apages:
                if pg["members"]:            # team selections: one section per family, a label per team
                    html, es = self.family_block(pg, se, path, lambda s: f"a-{s}")
                    if es:
                        t = f'<a href="{rel(path, pg["slug"] + "/")}#s-{lab}">{e(pg["name"])}</a>'
                        first = next(s for s in pg["members"] if m.entries[s].get(se))
                        sub = " · ".join(x for x in (self.family_sub(pg, se), self.scope_sub(SC.award_scope(first, se))) if x)
                        sec = self.sec_of(M.BY_SLUG[pg["members"][0]])
                        if sec == "team-selections":       # team selections now sit in Regular-season awards;
                            sec = "regular-season"         # the old #team-selections anchor stays on the first one
                            if not any('id="team-selections"' in x for x in secs[sec]):
                                html = '<span id="team-selections" class="anc"></span>' + html
                        secs[sec].append(
                            f'<section class="award" id="a-{pg["slug"]}"><div class="ahead"><h3>{t}</h3><p class="asub">{e(sub)}</p></div>'
                            f'{html}</section>')
                    continue
                aw = M.BY_SLUG[pg["slug"]]
                ent = m.entries[aw["slug"]].get(se)
                if not ent:
                    continue
                credit |= bool(ent.get("wiki"))
                bbref |= bool(ent.get("bbref"))
                t = f'<a href="{rel(path, aw["slug"] + "/")}#s-{lab}">{e(self.award_title(aw, se))}</a>'
                ssub = ("stats are for the dates shown" if aw["kind"] == "periodic"
                        else self.scope_sub(SC.award_scope(aw["slug"], se, ent["groups"][0] if ent.get("groups") else None)))
                sub = " · ".join(x for x in (self.basis_sub(aw, ent), ssub) if x)
                sec = self.sec_of(aw)
                if sec == "team-selections":
                    sec = "regular-season"
                secs[sec].append(
                    f'<section class="award" id="a-{aw["slug"]}"><div class="ahead"><h3>{t}</h3><p class="asub">{e(sub)}</p></div>'
                    f'{self.block_body(aw, se, ent, path)}</section>')
                if aw["slug"] in ("mvp", "finals-mvp", "rookie-of-the-year") and ent.get("groups"):
                    w = [m.names[r["key"]] for g in ent["groups"] for r in g["rows"] if r["win"]][:1]
                    if w:
                        heads.append(f'{aw["name"]} {w[0]}' + (" (retro)" if ent["src"] == "retro" else ""))
            nav = []
            if i > 0:
                p = M.season_label(self.seasons[i - 1])
                nav.append(f'<a class="btn" href="{rel(path, f"seasons/{p}/")}" rel="prev">← {p}</a>')
            if i < len(self.seasons) - 1:
                n = M.season_label(self.seasons[i + 1])
                nav.append(f'<a class="btn" href="{rel(path, f"seasons/{n}/")}" rel="next">{n} →</a>')
            body = [self.back(path), f'<h1>{lab} NBA awards</h1>']
            intro = f"Every NBA award for the {lab} season: playoff awards, regular-season awards, team selections and weekly and monthly honors."
            if se < RETRO_CUTOFF:
                intro += " Retro awards start in 1973-74."
            body.append(f'<p class="subtitle">{e(intro)}</p>')
            body.append(f'<nav class="pager" aria-label="Seasons">{"".join(nav)}</nav>')
            jumps = "".join(f'<li><a class="chip" href="#{k}">{e(h)}</a></li>' for k, h in self.SECTIONS if secs.get(k))
            if jumps:
                body.append(f'<nav aria-label="On this page"><ul class="chips jump">{jumps}</ul></nav>')
            body.append(self.season_leaders(se, path))
            for k, h in self.SECTIONS:
                if secs.get(k):
                    body.append(f'<h2 id="{k}" class="bh">{e(h)}</h2>' + "".join(secs[k]))
            if not secs:
                body.append('<p class="empty">No awards on record for this season yet.</p>')
            desc = (f"{lab} NBA awards: " + "; ".join(heads) + ". " if heads else f"{lab} NBA awards. ") + \
                ("All winners with stat lines, voting finishes and retro picks." if RETRO_SHOWN.search("\n".join(body))
                 else "All winners with stat lines and voting finishes.")
            self.page(path, f"{lab} NBA awards", desc, "\n".join(body), credit=credit, bbref=bbref)

    def season_leaders(self, se, path):
        rows = []
        for key, by in self.season_h[se].items():
            nba = sum(v[0] for s, v in by.items())
            retro = sum(v[1] for s, v in by.items())
            if nba + retro:
                rows.append((nba, retro, key))
        rows.sort(key=lambda x: (-x[0], -x[1], self.m.names[x[2]]))
        rows = rows[:10]
        if not rows:
            return ""
        ranks = rank_labels([r[0] for r in rows])
        trs = []
        for rk, (nba, retro, key) in zip(ranks, rows):
            parts = []
            for slug, (a, b) in sorted(self.season_h[se][key].items(), key=lambda x: [a["slug"] for a in AW].index(x[0])):
                if a:
                    parts.append(f'{SHORT[slug]}{f" ×{a}" if a > 1 else ""}')
                if b:
                    parts.append(f'{SHORT[slug]}{f" ×{b}" if b > 1 else ""} <span class="tag retro">Retro</span>')
            trs.append(f'<tr><td class="rk">{rk}</td><td class="l">{self.head_img(key, 24)}{self.plink(key, path)}'
                       f'<small>{", ".join(parts)}</small></td><td>{nba}</td><td>{retro}</td></tr>')
        return (f'<section class="block" aria-labelledby="sl-h"><h2 id="sl-h" class="bh">Season accolade leaders</h2>'
                f'<p class="small">Honors won this season, weekly and monthly included. NBA = official; Retro = HoopsMatic picks.</p>'
                f'<div class="tw" role="region" aria-labelledby="sl-h" tabindex="0"><table class="lb">{caption(M.season_label(se) + " season accolade leaders")}<thead><tr><th scope="col">#</th>'
                f'<th scope="col" class="l">Player</th><th scope="col">NBA</th><th scope="col">Retro</th></tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div></section>')

    def award_heading(self, aw):
        if aw["kind"] == "periodic":
            return f"{aw['name']} winners by season"
        if aw["kind"] in ("team", "allstar"):
            return f"{aw['name']} selections by season"
        if aw.get("votes"):
            return f"{aw['name']} winners and voting by season"
        if not aw.get("real") and aw["slug"] != "conference-finals-mvp":
            return f"{aw['name']} retro picks by season"
        return f"{aw['name']} winners by season"

    def award_leaders(self, slugs, name, path, word, anchor):
        """Leaderboard for one award page: # / Player / Official / Retro / Total (+ 1st / 2nd / 3rd counts on
        family pages). Ranked by Total, then Official, then name. Every header is a sort button (awards.js);
        without JS the table is already in Total order."""
        tiers = [s for s in slugs if FAMILY_OF.get(s)] if len(slugs) > 1 else []
        cnt = {}
        for k, by in self.C.items():
            for s in slugs:
                if s not in by:
                    continue
                a, b = by[s]
                if a or b:
                    c = cnt.setdefault(k, [0, 0, Counter()])
                    c[0] += a
                    c[1] += b
                    c[2][s] += a + b
        rows = sorted(((a + b, a, b, k, c) for k, (a, b, c) in cnt.items()),
                      key=lambda x: (-x[0], -x[1], self.m.names[x[3]]))
        if not rows or rows[0][0] <= 1:        # nobody has more than one: no "Most ..." table at all
            return ""
        top = rows[:15]
        if len(rows) > 15:                     # 15 players, plus everyone tied at 15th
            top = [r for r in rows if r[0] >= top[-1][0]]
        ranks = rank_labels([r[0] for r in top])
        h = f"Most {name} {word}"
        # retro-only award (no official winner in any season, worked out from the data): # / Player / Wins
        retro_only = not any(x["src"] in ("real", "mixed") for sl in slugs for x in self.m.entries[sl].values())
        # no retro pick anywhere (worked out from the counts): official wins only, so # / Player / Wins too
        no_retro = not retro_only and not any(c[1] for c in cnt.values())
        wins_only = retro_only or no_retro

        def th(label, first="descending", typ="num", sort="none", cls="", short=""):
            # family tables have 8 columns: on phones the long headers shorten (full word stays the button's name)
            inner = (f'<span class="fu">{label}</span><span class="ab" aria-hidden="true">{short}</span>'
                     if short and tiers else label)
            aria = f' aria-label="{label}"' if short and tiers else ""
            return (f'<th scope="col"{cls} aria-sort="{sort}" data-first="{first}" data-type="{typ}">'
                    f'<button type="button" class="sb"{aria}>{inner}</button></th>')
        if wins_only:
            head = (th("#", "ascending") + th("Player", "ascending", "text", cls=' class="l"') + th("Wins", sort="descending")
                    + "".join(th(tier_of(s)[0]) for s in tiers))
        else:
            head = (th("#", "ascending") + th("Player", "ascending", "text", cls=' class="l"') + th("Official", short="Off.")
                    + th("Retro", short="Ret.") + th("Total", sort="descending", short="Tot.")
                    + "".join(th(tier_of(s)[0]) for s in tiers))
        # the leading value in each number column gets a light tint (class ld), the Head-to-Head way
        cols = [[r[0] for r in top]] if wins_only else [[r[1] for r in top], [r[2] for r in top], [r[0] for r in top]]
        cols += [[r[4][s] for r in top] for s in tiers]
        best = [max(c) if c and max(c) > 0 else None for c in cols]

        def td(j, v, cls=""):
            c = " ".join(x for x in (cls, "ld" if v == best[j] else "") if x)
            return f'<td{f" class=\"{c}\"" if c else ""} data-v="{v}">{v}</td>'
        trs = []
        for i, (rk, (t, a, b, k, c)) in enumerate(zip(ranks, top)):
            vals = [t] if wins_only else [a, b, t]
            nums = "".join(td(j, v, "tot" if j == len(vals) - 1 else "") for j, v in enumerate(vals))
            nums += "".join(td(len(vals) + j, c[s]) for j, s in enumerate(tiers))
            trs.append(f'<tr><td class="rk" data-v="{i}">{rk}</td><td class="l" data-v="{e(self.m.names[k])}">'
                       f'{self.head_img(k, 24)}{self.plink(k, path, anchor="#a-" + anchor)}</td>{nums}</tr>')
        note = ("Ranked by wins (Retro picks: the NBA never gave this award). Tap a column to sort." if retro_only
                else "Ranked by wins. Tap a column to sort." if no_retro
                else "Ranked by total (official + retro). Tap a column to sort.")
        return (f'<section class="block" aria-labelledby="al-h"><h2 id="al-h" class="bh">{e(h)}</h2>'
                f'<p class="small">{note}</p>'
                f'<div class="tw" role="region" aria-labelledby="al-h" tabindex="0"><table class="lb sortable{' fam' if tiers else ''}">{caption(h)}'
                f'<thead><tr>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table></div></section>')

    def award_nav(self, path, cur):
        """Every award page, as wrapping links grouped Playoffs / Regular season / Weekly & monthly."""
        out = []
        for g, h in NAV_GROUPS:
            lis = []
            for p in self.apages:
                if nav_group(p) != g:
                    continue
                here = p["slug"] == cur
                lis.append(f'<li><a href="{rel(path, p["slug"] + "/")}"{" aria-current=\"page\"" if here else ""}>'
                           f'{e(p["name"])}</a></li>')
            if lis:
                out.append(f'<p class="awg" id="awg-{g}">{e(h)}</p><ul class="awl" aria-labelledby="awg-{g}">{"".join(lis)}</ul>')
        return f'<nav class="awnav" aria-label="All awards">{"".join(out)}</nav>'

    def award_pager(self, path, cur):
        i = [p["slug"] for p in self.apages].index(cur)
        nav = []
        if i > 0:
            p = self.apages[i - 1]
            nav.append(f'<a class="btn" href="{rel(path, p["slug"] + "/")}" rel="prev">← {e(p["name"])}</a>')
        if i < len(self.apages) - 1:
            p = self.apages[i + 1]
            nav.append(f'<a class="btn nx" href="{rel(path, p["slug"] + "/")}" rel="next">{e(p["name"])} →</a>')
        return f'<nav class="pager awpager" aria-label="Previous and next award">{"".join(nav)}</nav>'

    def family_block(self, p, se, frm, tier_id):
        """All teams of one family in one season: (html, entries). tier_id(member slug) -> id for the
        tier label. Leaders are bolded across the whole season (every team together)."""
        parts, ents = [], []
        for s in p["members"]:
            ent = self.m.entries[s].get(se)
            if not ent:
                continue
            if not ents:
                sc0 = SC.award_scope(s, se)
                parts.append(f'<p class="scope">Stat lines: {e(SCOPE_WORDS.get(sc0.split(":")[0], ""))}</p>')
            ents.append(ent)
            tid = tier_id(s)
            src = '<span class="rt">Retro</span>' if ent["src"] == "retro" else "Official"
            parts.append(f'<h4 class="glabel tier"{f" id={chr(34)}{tid}{chr(34)}" if tid else ""}>{tier_of(s)[2]} · '
                         f'{src}</h4>' + self.block_body(M.BY_SLUG[s], se, ent, frm, bold=False, scope_line=False))
        return mark_leaders("".join(parts)), ents

    def sel_table(self, rows, se, frm, leads, cap, scope_of, note_of=lambda r: ""):
        """One team (or one All-Star roster) as one table: Player (32px headshot, name, team under it
        in 14px) | GP | PPG | RPG | APG | SPG | BPG | TS%. SPG and BPG drop on phones."""
        th = ('<th scope="col" class="l">Player</th>'
              + "".join(f'<th scope="col"{" class=" + chr(34) + "m" + chr(34) if k in PHONE_DROP else ""}>{lab}</th>'
                        for k, lab, _ in STATS))
        trs = []
        for r in rows:
            sc = scope_of(r)
            v = self.statrow_values(sc, r["key"]) if sc and not sc.startswith("na:") else None
            ld = leads.get(id(r), set())
            tds = []
            for k, _, _ in STATS:
                x = v.get(k) if v else None
                cls = " ".join(c for c in ("m" if k in PHONE_DROP else "", "ld" if k in ld and x is not None else "") if c)
                tds.append(f'<td{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>'
                           f'{"" if x is None else (x if k == "gp" else f"{x:.1f}")}</td>')
            note = note_of(r)
            trs.append(f'<tr><th scope="row" class="l"><div class="op">{self.head_img(r["key"], 32)}'
                       f'<div class="opw">{self.plink(r["key"], frm)}<span class="opm">{self.team_span(r.get("team"), se, frm)}'
                       f'{" · " + e(note) if note else ""}</span></div></div></th>{"".join(tds)}</tr>')
        return (f'<div class="tw ot st"><table class="lb ot st">{caption(cap)}<thead><tr>{th}</tr></thead>'
                f'<tbody>{"".join(trs)}</tbody></table></div>')

    def family_tables(self, p, se, frm, tier_id):
        """Team-selection award pages: one table per team, under an H3 band '1st Team' ('1st Team · Retro').
        Guards, forwards, centers, then height (team_order). Leader tint across the whole season, never GP."""
        parts, ents, tiers = [], [], []
        for s in p["members"]:
            ent = self.m.entries[s].get(se)
            if not ent:
                continue
            if not ents:
                sc0 = SC.award_scope(s, se)
                parts.append(f'<p class="scope">Stat lines: {e(SCOPE_WORDS.get(sc0.split(":")[0], ""))}</p>')
            ents.append(ent)
            rows = [r for g in ent["groups"] for r in g["rows"]]
            tiers.append((s, ent, self.team_order(rows)))
        allr = [(r, s) for s, _, rows in tiers for r in rows]
        scope = {id(r): SC.award_scope(s, se) for r, s in allr}
        leads = self.leaders_of([r for r, _ in allr], se, lambda r: scope[id(r)])
        lab = M.season_label(se)
        for s, ent, rows in tiers:
            tid = tier_id(s)
            name = tier_of(s)[2]
            rt = ' · <span class="rt">Retro</span>' if ent["src"] == "retro" else ""
            parts.append(f'<h3 class="tierh"{f" id={chr(34)}{tid}{chr(34)}" if tid else ""}>{name}{rt}</h3>'
                         + self.sel_table(rows, se, frm, leads, f"{lab} {p['name']}, {name}"
                                          + (" (Retro)" if rt else ""), lambda r: scope[id(r)]))
        return "".join(parts), ents

    def allstar_tables(self, aw, se, ent, frm):
        """All-Star award page: every roster group as one table (same columns as the team selections)."""
        sc0 = SC.award_scope(aw["slug"], se, ent["groups"][0] if ent["groups"] else None)
        parts = [f'<p class="scope">Stat lines: {e(SCOPE_WORDS.get(sc0.split(":")[0], ""))}</p>']
        lab = M.season_label(se)
        allr = [(r, g) for g in ent["groups"] for r in g["rows"]]
        scope = {id(r): SC.award_scope(aw["slug"], se, g) for r, g in allr}
        leads = self.leaders_of([r for r, _ in allr], se, lambda r: scope[id(r)])
        for g in ent["groups"]:
            if g.get("label"):
                parts.append(f'<h3 class="tierh">{e(g["label"])}</h3>')
            parts.append(self.sel_table(g["rows"], se, frm, leads,
                                        f"{lab} {aw['name']}" + (f", {g['label']}" if g.get("label") else ""),
                                        lambda r: scope[id(r)],
                                        lambda r: (r.get("note") or "").split(";")[0].capitalize()))
        return "".join(parts)

    def tags_for(self, ents):
        nba = any(x["src"] in ("real", "mixed") for x in ents)
        retro = any(self.has_retro(x) for x in ents)
        return (self.tag(False) if nba else "") + (self.tag(True) if retro else "")

    def page_seasons(self, p):
        slugs = p["members"] or [p["slug"]]
        return {se for s in slugs for se in self.m.entries[s]}

    def build_awards(self):
        m = self.m
        for pg in self.apages:
            path = f"{pg['slug']}/"
            slugs = pg["members"] or [pg["slug"]]
            ents = [(s, se, x) for s in slugs for se, x in m.entries[s].items()]
            real = sorted({se for _, se, x in ents if x["src"] in ("real", "mixed")})
            retro = sorted({se for _, se, x in ents if self.has_retro(x)})
            span = []
            if real:
                span.append(f"NBA winners {M.season_label(real[0])} to {M.season_label(real[-1])}"
                            if not pg["members"] else f"NBA selections {M.season_label(real[0])} to {M.season_label(real[-1])}")
            if retro:
                span.append(f"retro picks {M.season_label(retro[0])} to {M.season_label(retro[-1])}")
            credit = any(x.get("wiki") for _, _, x in ents)
            bbref = any(x.get("bbref") for _, _, x in ents)
            blocks = []
            if pg["members"]:
                seen = set()

                def tid(s, lab=None):
                    a = tier_of(s)[1]
                    if a in seen:
                        return f"s-{lab}-{a}"
                    seen.add(a)
                    return a
                for se in sorted(self.page_seasons(pg), reverse=True):
                    lab = M.season_label(se)
                    html, es = self.family_tables(pg, se, path, lambda s, lab=lab: tid(s, lab))
                    blocks.append(
                        f'<section class="award season-card" id="s-{lab}"><div class="ahead"><h2 class="sh"><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></h2>'
                        f'<p class="asub">{e(self.family_sub(pg, se))}</p></div>{html}</section>')
                names = ", ".join(tier_of(s)[2] for s in slugs if m.entries[s])
                h = f"{pg['name']} selections by season"
                intro = f"{pg['name']} ({names}): " + ", ".join(span) + ". Each season shows every team."
                word = "selections"
            else:
                aw = M.BY_SLUG[pg["slug"]]
                by = m.entries[aw["slug"]]
                for se in sorted(by, reverse=True):
                    ent = by[se]
                    lab = M.season_label(se)
                    big = aw["kind"] in ("indiv", "series")
                    blocks.append(
                        f'<section class="award season-card" id="s-{lab}"><div class="ahead"><h2 class="sh"><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></h2>'
                        f'<p class="asub">{e(self.basis_sub(aw, ent))}</p></div>'
                        f'{self.big_body(aw, se, ent, path) if big else self.allstar_tables(aw, se, ent, path) if aw["kind"] == "allstar" else self.block_body(aw, se, ent, path, vs=True)}</section>')
                h = self.award_heading(aw)
                lead = {
                    "indiv": ("Each season shows the winner" + (" and the next four in the voting (vote rank only)." if aw.get("votes") else "."))
                    if aw.get("real") else "Each season shows the Retro top five; No. 1 is the pick.",
                    "series": "Each season shows the most valuable player of each conference or division final.",
                    "team": "Each season shows the full team.",
                    "allstar": "Each season shows every player selected.",
                    "periodic": "Each season shows every week or month with the winners' stat lines for that window.",
                }[aw["kind"]]
                intro = f"{aw['name']}: " + ", ".join(span) + ". " + lead
                if aw["slug"] == "conference-finals-mvp":
                    intro += " Series before 1970-71 were Division Finals."
                word = "selections" if aw["kind"] in ("team", "allstar") else "wins"
            body = [self.back(path), f"<h1>{e(h)}</h1>", f'<p class="subtitle">{e(intro)}</p>',
                    self.award_nav(path, pg["slug"]),
                    self.award_leaders(slugs, pg["name"], path, word, pg["slug"])]
            if pg["members"]:
                jump = "".join(f'<li><a class="chip" href="#{tier_of(s)[1]}">{tier_of(s)[2]}</a></li>'
                               for s in slugs if m.entries[s])
                body.append(f'<nav aria-label="Teams"><ul class="chips jump">{jump}</ul></nav>')
            body += [f'<h2 class="bh" id="by-season">Year by year</h2>', "".join(blocks), self.award_pager(path, pg["slug"])]
            desc = f"{h}: {', '.join(span)}. Newest season first, with stat lines, from HoopsMatic."
            self.page(path, h, desc, "\n".join(body), credit=credit, bbref=bbref)
        # old URLs: team selections now live on their family page; All-Finals Team is gone
        for s, f in FAMILY_OF.items():
            self.stub(f"{s}/", M.BY_SLUG[s]["name"], FAMILY_NAME[f], f"{f}/", "#" + tier_of(s)[1])
        for s, (name, to, anchor) in HIDDEN_TO.items():
            self.stub(f"{s}/", M.BY_SLUG[s]["name"], name, to, anchor)

    def stub(self, path, old, new, to, anchor):
        """noindex page with a meta refresh and a canonical to where the content lives now."""
        canon = SITE + to
        dest = rel(path, to) + anchor
        PAGES[path] = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(old)}: page moved | HoopsMatic</title>
<meta name="robots" content="noindex, follow">
<meta http-equiv="refresh" content="0; url={e(dest)}">
<link rel="canonical" href="{e(canon)}">
<meta property="og:url" content="{e(canon)}">
<link rel="icon" href="https://hoopsmatic.com/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{rel(path, "assets/awards.css")}">
</head>
<body>
<main class="container narrow" id="main">
<h1>{e(old)}: page moved</h1>
<p class="subtitle">This page is now <a href="{e(dest)}">{e(new)}</a>.</p>
</main>
<footer class="aw-footer">
<div class="aw-contact">
<p>Anything wrong? Email us at <a href="mailto:hoopsmatic@hoopsmatic.com">hoopsmatic@hoopsmatic.com</a></p>
<p>For any other inquiry, contact us at <a href="mailto:ads@hoopsmatic.com">ads@hoopsmatic.com</a></p>
</div>
</footer>
</body>
</html>
"""

    def build_players(self):
        """Compact player page: headshot, H1, one-line summary, a wrapping row of honor counts, then one row
        per season (newest first): season, team(s) that season, every honor as a small label (Retro in text),
        vote and retro top-five finishes, weekly / monthly counts with dates in an inline <details>, and a
        short regular-season stat line (GP, PPG, RPG, APG; missing stats left out)."""
        m = self.m
        order = [a["slug"] for a in AW]
        for key, p in self.P.items():
            path = self.ppath(key)
            name = m.names[key]
            self._frm = path
            C = self.C.get(key, {})
            # -- counts row: official + Retro combined per award, Retro noted; playoffs, regular season, weekly
            tot, chips = [0, 0], []
            for slug, lab in CHIP_ORDER:
                pg = self.apage_by_slug[slug]
                slugs = pg["members"] or [pg["slug"]]
                a = sum(C[s][0] for s in slugs if s in C)
                b = sum(C[s][1] for s in slugs if s in C)
                cat = cat_of(M.BY_SLUG[slugs[0]])
                if cat != "weekly":
                    tot[0] += a
                    tot[1] += b
                if a + b:
                    chips.append(f'<li><a href="{rel(path, pg["slug"] + "/")}" data-n="{a + b}" data-cat="{cat}">'
                                 f'{e(chip_text(lab, a, b))}</a></li>')
            cnt = (f'<ul class="cnt" aria-label="Career honors, official and Retro combined">{"".join(chips)}</ul>'
                   if chips else "")
            by_award = self.player_by_award(key, p, path)
            # -- By season: one table per season (Award | Team | Result | stats), weekly / monthly in <details>
            items = self.player_by_season(key, p, path)
            summ = f'<span data-total="nba">{tot[0]}</span> official NBA honor{"s" if tot[0] != 1 else ""}'
            if tot[1]:
                summ += f", {tot[1]} more once Retro picks count"
            summ += "."
            head = (f'<div class="phead">{self.head_img(key, 72, lazy=False)}<div><h1>{e(name)} awards</h1>'
                    f'<p class="subtitle">{summ}</p></div></div>')
            body = [self.back(path), head, cnt]
            if key in self.sneakers:
                sn = self.sneakers[key]
                body.append(f'<p class="sig">Signature sneakers: <a href="{e(SN.url(sn))}">{e(SN.text(sn))}</a></p>')
            if items:
                # two views of the same honors. By award is the default and the only one without JS;
                # awards.js shows the switch, swaps views in place and keeps ?view=season in the URL.
                body.append('<div class="toggle pvt" role="group" aria-label="View" hidden>'
                            '<button type="button" data-view="award" aria-pressed="true">By award</button>'
                            '<button type="button" data-view="season" aria-pressed="false">By season</button></div>')
                body.append(f'<div class="pview" id="v-award" data-view="award">{by_award}</div>')
                body.append(f'<div class="pview" id="v-season" data-view="season" hidden>'
                            f'<h2 class="bh" id="seasons">Season by season</h2><ol class="psl">{"".join(items)}</ol></div>')
            wins_txt = self.win_summary(key)
            desc = f"{name}'s NBA awards by season" + (f": {wins_txt}." if wins_txt else ".") + \
                (" Official honors, voting finishes and HoopsMatic retro picks." if RETRO_SHOWN.search("\n".join(body))
                 else " Official honors and voting finishes.")
            self.page(path, f"{name} awards", desc, "\n".join(body), indexed=p["indexed"], credit=p["wiki"],
                      bbref=p.get("bbref", False))

    # -- player-page tables ---------------------------------------------------------------
    def team_cell(self, team, se, frm):
        """Full team name on wide screens, 3-letter abbreviation on phones (CSS); always linked, full name in title."""
        out = []
        for t in [x for x in (team or "").split(" / ") if x]:
            inner = f'<span class="tfu">{e(t)}</span><span class="tab">{e(team_abbr(t, se))}</span>'
            code = T.franchise_of(t, se)
            if code:
                out.append(f'<a class="tn tc" href="{rel(frm, "teams/" + T.FRANCHISE_SLUG[code] + "/")}" title="{e(t)}">{inner}</a>')
            else:
                out.append(f'<span class="tc" title="{e(t)}">{inner}</span>')
        return " / ".join(out)

    def result_html(self, key, scope, se, frm, place=None):
        """'vs BOS, won 4-2', 'lost in conf. finals', '2nd' (vote or Retro finish), or nothing."""
        bits = []
        if place and place != 1:
            bits.append(ordinal(place))
        c = self.ctx.get(SC.key(scope, key)) if scope else None
        kind = scope.split(":")[0] if scope else ""
        if c:
            if kind in ("fin", "cf", "ser") and c.get("o"):
                o, w, l = c["o"], c["w"], c["l"]
                code = T.franchise_of(o, se)
                ab = e(team_abbr(o, se))
                opp = (f'<a class="tn" href="{rel(frm, "teams/" + T.FRANCHISE_SLUG[code] + "/")}" title="{e(o)}">{ab}</a>'
                       if code else ab)
                bits.append(f'vs {opp}, {"won" if w > l else "lost"} {w}-{l}')
            elif kind == "po" and c.get("x"):
                bits.append(e(c["x"]))
        return " · ".join(bits)

    def stat_cells(self, key, scope, phone_ts=True):
        """phone_ts False: TS% hides on phones too (team-page tables, which carry a Player column)."""
        v = self.statrow_values(scope, key) if scope and not scope.startswith("na:") else None
        out = []
        for k, lab, _ in STATS:
            x = v.get(k) if v else None
            cls = ' class="m"' if k in ("spg", "bpg") or (k == "ts" and not phone_ts) else ""
            out.append(f"<td{cls}>{'' if x is None else (x if k == 'gp' else f'{x:.1f}')}</td>")
        return "".join(out)

    def ptr(self, first, team, mid, key, scope, se, path, phone_ts=True):
        """One table row. mid None: no middle column (weekly tables in the By season view). The middle text
        also sits under the first cell, shown on phones only, so it wraps under the season there."""
        rsm = f'<span class="rsm">{mid}</span>' if mid else ""
        midc = "" if mid is None else f'<td class="l rsc">{mid}</td>'
        return (f'<tr><th scope="row" class="l">{first}{rsm}</th><td class="l tmc">{self.team_cell(team, se, path)}</td>'
                f'{midc}{self.stat_cells(key, scope, phone_ts)}</tr>')

    @staticmethod
    def ptable(first, mid, rows, cap="", tier=False):
        """tier: a team-selection tier table (player pages): TS% hides on phones too, as on the award pages."""
        th = f'<th scope="col" class="l">{first}</th><th scope="col" class="l">Team</th>'
        if mid is not None:
            th += f'<th scope="col" class="l rsc">{mid}</th>'
        th += "".join(f'<th scope="col"{" class=" + chr(34) + "m" + chr(34) if k in ("spg", "bpg") or (tier and k == "ts") else ""}>{lab}</th>'
                      for k, lab, _ in STATS)
        return f'<table class="pt{" ptier" if tier else ""}">{caption(cap) if cap else ""}<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table>'

    def season_cell(self, se, retro, href):
        lab = M.season_label(se)
        rt = ' <span class="rt">Retro</span>' if retro else ""
        return f'<a class="se" href="{href}">{lab}</a>{rt}'

    def award_rows(self, key, items, pg, path, fin=False, phone_ts=True):
        """fin: vote / Retro top-five finishes, whose place goes in Result (a winner's list place never does)."""
        out = []
        for it in sorted(items, key=lambda i: (-i["se"], i.get("place") or 0)):
            se, sc = it["se"], it.get("scope")
            first = self.season_cell(se, it["retro"], f'{rel(path, pg + "/")}#s-{M.season_label(se)}')
            out.append(self.ptr(first, self.row_team(key, se, sc, it.get("team")),
                                self.result_html(key, sc, se, path, it.get("place") if fin else None), key, sc, se, path,
                                phone_ts))
        return out

    def periodic_items(self, key, p, slug):
        """[(se, label, retro, scope, team)] newest season first, dates in order; undated seasons as one row."""
        out = []
        by = p["periodic"].get(slug, {})
        unit = "month" if "month" in slug else "week"
        for se in sorted(by, reverse=True):
            ds = p["pdates"].get(slug, {}).get(se, [])
            for d in ds:
                out.append((se, d[0], d[1], d[2], d[3]))
            und = by[se][0] - sum(1 for d in ds if not d[1])
            if und > 0:
                tm = " / ".join(self.m.rs_teams.get((key, se), []))
                out.append((se, f"{und} {unit}{'s' if und > 1 else ''}, dates not on record", False, None, tm))
        return out

    def periodic_details(self, key, p, slug, path, with_season=True, se_only=None):
        aw = M.BY_SLUG[slug]
        items = [x for x in self.periodic_items(key, p, slug) if se_only is None or x[0] == se_only]
        if not items:
            return ""
        unit = "Month" if "month" in slug else "Week"
        if se_only is None:
            a = sum(v[0] for v in p["periodic"][slug].values())
            b = sum(v[1] for v in p["periodic"][slug].values())
        else:
            a, b = p["periodic"][slug][se_only]
        n = f"{a} official, {b} Retro" if a and b else f"{b} Retro" if b else str(a)
        rows = []
        for se, lab, retro, sc, team in items:
            if with_season:
                first = self.season_cell(se, retro, f'{rel(path, slug + "/")}#s-{M.season_label(se)}')
                rows.append(self.ptr(first, team, e(lab), key, sc, se, path))
            else:
                first = e(lab) + (' <span class="rt">Retro</span>' if retro else "")
                rows.append(self.ptr(first, team, None, key, sc, se, path))
        cap = f"{self.m.names[key]}, {aw['name']}" + (f", {M.season_label(se_only)}" if se_only else "")
        tbl = self.ptable("Season", unit, rows, cap) if with_season else self.ptable(unit, None, rows, cap)
        link = (f'<p class="pwl"><a href="{rel(path, slug + "/")}">Every {e(aw["name"])} season</a></p>'
                if with_season else "")
        # By award: the H3 above names the award, so the summary only says what opens
        summ = f"Show all {plural(a + b, unit.lower())}" if with_season else f"{e(aw['name'])} · {n} · show all"
        return (f'<details class="pw"><summary>{summ}</summary>'
                f'<div class="pwb">{link}{tbl}</div></details>')

    def player_by_award(self, key, p, path):
        """By award view. H2 groups (Playoff awards, Regular-season awards, Weekly & monthly awards); per award an
        H3 (link) with a one-line subtitle (combined count, official / Retro split, what the stats cover), H4 per
        team tier, then a table: Season | Team | Result | GP | PPG | RPG | APG | SPG | BPG | TS%. Vote and Retro
        top-five finishes get their own table. Weekly and monthly honors sit in a closed <details> per award.
        Ids a-<page> and a-<member> keep old #a-<award> links working."""
        C = self.C.get(key, {})
        name = self.m.names[key]

        def split(n, a, b, word):
            if not n:
                return []
            if b == n:
                return [f"{plural(n, word)}, all Retro"]
            return [plural(n, word)] + ([f"{a} official, {b} Retro"] if b else [])

        def fin_word(fin):
            allr, anyr = all(i["retro"] for i in fin), any(i["retro"] for i in fin)
            return "Retro top five" if allr else "Voting finishes" if not anyr else "Voting and Retro finishes"

        def wins(slug, pg, cap, tier=False):
            w = p["wins"].get(slug, [])
            return self.ptable("Season", "Result", self.award_rows(key, w, pg, path, phone_ts=not tier), cap, tier) if w else ""

        def finishes(slug, pg, cap, tier=False):
            fin = p["finishes"].get(slug, [])
            if not fin:
                return ""
            word = fin_word(fin)
            return (f'<p class="agf">{word}</p>'
                    + self.ptable("Season", "Result", self.award_rows(key, fin, pg, path, fin=True, phone_ts=not tier),
                                  f"{cap}, {word.lower()}", tier))

        groups = {"playoff": [], "regular": [], "weekly": []}
        for pg in self.apages:
            slugs = pg["members"] or [pg["slug"]]
            has = [s for s in slugs if s in C or any(p[k].get(s) for k in ("wins", "finishes", "periodic"))]
            if not has:
                continue
            a = sum(C[s][0] for s in slugs if s in C)
            b = sum(C[s][1] for s in slugs if s in C)
            cat = cat_of(M.BY_SLUG[slugs[0]])
            link = f'<h3 class="agh"><a href="{rel(path, pg["slug"] + "/")}">{e(pg["name"])}</a></h3>'
            if cat == "weekly":
                d = self.periodic_details(key, p, pg["slug"], path)
                if d:
                    unit = "month" if "month" in pg["slug"] else "week"
                    sub = " · ".join(split(a + b, a, b, unit) + [SCOPE_SUB["mon" if unit == "month" else "win"]])
                    groups["weekly"].append(f'<section class="ag agw" id="a-{pg["slug"]}">{link}'
                                            f'<p class="asub">{e(sub)}</p>{d}</section>')
                continue
            n = a + b
            fam = bool(pg["members"])
            word = "selection" if fam or pg["kind"] == "allstar" else "win"
            bits = split(n, a, b, word)
            fin = [i for s in slugs for i in p["finishes"].get(s, [])]
            if fin:
                bits.append(plural(len(fin), {"Retro top five": "Retro top-five finish", "Voting finishes": "voting finish",
                                              "Voting and Retro finishes": "voting or Retro finish"}[fin_word(fin)])
                            .replace("finishs", "finishes"))
            if fam:
                tiers = [f"{tier_of(s)[2]} {times(sum(C[s]))}" for s in has if s in C and sum(C[s])]
                if tiers:
                    bits.append(", ".join(tiers))
            else:
                kinds = Counter((i.get("scope") or "").split(":")[0] for s in slugs
                                for i in p["wins"].get(s, []) + p["finishes"].get(s, []))
                ph = SCOPE_SUB.get(kinds.most_common(1)[0][0], "") if kinds else ""
                if ph:
                    bits.append(ph)
            head = link + (f'<p class="asub">{e(" · ".join(bits))}</p>' if bits else "")
            if fam:
                inner = ""
                for s in has:
                    ta, tb = C[s] if s in C else (0, 0)
                    tn = ta + tb
                    tl = tier_of(s)[2]
                    note = (f" · {plural(tn, 'selection')}"
                            + ((", Retro" if tn == 1 else ", all Retro") if tb == tn else f", {tb} Retro" if tb else "")
                            if tn else "")
                    cap = f"{name}, {pg['name']}, {tl}"
                    inner += (f'<div class="agt" id="a-{s}"><h4 class="agtl tierb">{tl}{note}</h4>'
                              + wins(s, pg["slug"], cap, True) + finishes(s, pg["slug"], cap, True) + "</div>")
            else:
                cap = f"{name}, {pg['name']}"
                inner = wins(pg["slug"], pg["slug"], cap) + finishes(pg["slug"], pg["slug"], cap)
            sec = "playoff" if cat == "playoff" else "regular"
            groups[sec].append(f'<section class="ag" id="a-{pg["slug"]}">{head}{inner}</section>')
        out = []
        for sec, title in GROUP_H2:
            if groups[sec]:
                out.append(f'<h2 class="bh" id="aw-{sec}">{e(title)}</h2>{"".join(groups[sec])}')
        return "".join(out)

    def player_by_season(self, key, p, path):
        """By season view: per season, a table Award | Team | Result | stats (wins first, then finishes, in
        award order), then the weekly / monthly honors of that season, each in a closed <details>."""
        m = self.m
        order = [a["slug"] for a in AW]
        rows = defaultdict(list)          # se -> [(order, kind, slug, item)]
        team_of = {}
        for kind, src in ((0, p["wins"]), (1, p["finishes"])):
            for slug, items in src.items():
                for it in items:
                    rows[it["se"]].append((order.index(slug), kind, slug, it))
                    team_of.setdefault(it["se"], it.get("team"))
        per = defaultdict(list)
        for slug, by in p["periodic"].items():
            for se, (a, b) in by.items():
                if a or b:
                    per[se].append(slug)
        out = []
        for se in sorted(set(rows) | set(per), reverse=True):
            lab = M.season_label(se)
            tm = " / ".join(m.rs_teams.get((key, se), [])) or team_of.get(se) or ""
            trs = []
            for o, kind, slug, it in sorted(rows.get(se, []), key=lambda x: (x[1], x[0])):
                sc = it.get("scope")
                first = (f'<a class="se" href="{rel(path, page_slug(slug) + "/")}#s-{lab}">{e(award_label(slug))}</a>'
                         + (' <span class="rt">Retro</span>' if it["retro"] else ""))
                trs.append(self.ptr(first, self.row_team(key, se, sc, it.get("team")),
                                    self.result_html(key, sc, se, path, it.get("place") if kind else None), key, sc, se, path))
            tbl = self.ptable("Award", "Result", trs, f"{m.names[key]}, {lab} awards") if trs else ""
            dets = "".join(self.periodic_details(key, p, s, path, with_season=False, se_only=se)
                           for s in sorted(per.get(se, []), key=order.index))
            out.append(f'<li class="ps" id="s-{lab}"><h3 class="psh"><a class="se" href="{rel(path, f"seasons/{lab}/")}">{lab}</a>'
                       f'{self.teams_s(tm, se, path)}</h3>{tbl}{dets}</li>')
        return out

    # -- honor rows: season · team · context · stat line ---------------------------------
    def tlink_s(self, name, se, frm):
        """Team link whose city drops on phones (span.cty), so a row stays within two lines."""
        nick = "Trail Blazers" if name.endswith("Trail Blazers") else name.rsplit(" ", 1)[-1]
        city = name[:-len(nick)].strip()
        inner = f'<span class="cty">{e(city)} </span>{e(nick)}' if city else e(name)
        code = T.franchise_of(name, se)
        if not code:
            return inner
        return f'<a class="tn" href="{rel(frm, "teams/" + T.FRANCHISE_SLUG[code] + "/")}">{inner}</a>'

    def teams_s(self, team, se, frm):
        if not team:
            return ""
        return '<span class="tm">' + " / ".join(self.tlink_s(t, se, frm) for t in team.split(" / ")) + "</span>"

    def ctx_html(self, key, scope, se, frm):
        """Series opponent and result (Finals, conference / division finals), or how far the team went
        (full postseason). Nothing for the regular season or when the box scores don't say."""
        if not scope:
            return ""
        c = self.ctx.get(SC.key(scope, key))
        kind = scope.split(":")[0]
        if not c:
            return ""
        if kind in ("fin", "cf", "ser") and c.get("o"):
            w, l = c["w"], c["l"]
            return (f'<span class="cx">vs {self.tlink_s(c["o"], se, frm)}, {"won" if w > l else "lost"} {w}-{l}</span>')
        if kind == "po" and c.get("x"):
            return f'<span class="cx">Playoffs: {e(c["x"])}</span>'
        return ""

    def hs_html(self, key, scope):
        """GP, PPG, RPG, APG, SPG, BPG, TS% for that sample; missing stats left out (no MPG)."""
        v = self.statrow_values(scope, key) if scope and not scope.startswith("na:") else None
        if not v:
            return ""
        out = []
        for k, lab, more in STATS:
            x = v.get(k)
            if x is not None:
                cls = ' class="m"' if k in ("spg", "bpg") else ""
                out.append(f'<span{cls}>{lab} <b>{x if k == "gp" else f"{x:.1f}"}</b></span>')
        return f'<span class="hs">{"".join(out)}</span>' if out else ""

    def row_team(self, key, se, scope, team):
        c = self.ctx.get(SC.key(scope, key)) if scope else None
        if c and c.get("t"):
            return c["t"]
        return team or " / ".join(self.m.rs_teams.get((key, se), []))

    def hrow(self, key, it, pg, path, mark):
        se, lab = it["se"], M.season_label(it["se"])
        place = f'<span class="fpl">{ordinal(it["place"])}</span>' if it.get("place") and it.get("place") != 1 else ""
        rt = '<span class="rt">Retro</span>' if mark and it["retro"] else ""
        sc = it.get("scope")
        return (f'<li><a class="se" href="{rel(path, pg + "/")}#s-{lab}">{lab}</a>{place}{rt}'
                f'{self.teams_s(self.row_team(key, se, sc, it.get("team")), se, path)}'
                f'{self.ctx_html(key, sc, se, path)}{self.hs_html(key, sc)}</li>')

    def prow(self, key, d, se, path, mark):
        """One week or month: dates, team, stat line for that window."""
        label, retro, sc, team = d
        rt = '<span class="rt">Retro</span>' if mark and retro else ""
        return (f'<li><span class="dt">{e(label)}</span>{rt}{self.teams_s(team or "", se, path)}'
                f'{self.hs_html(key, sc)}</li>')

    def hon(self, label, retro, cls=""):
        rt = ' <span class="rt">Retro</span>' if retro else ""
        return f'<li class="hn{" " + cls if cls else ""}{" ret" if retro else ""}">{e(label)}{rt}</li>'

    def hon_periodic(self, name, n, retro, dates, key=None, se=None, path=""):
        lab = e(name) + (f" ×{n}" if n > 1 else "") + (' <span class="rt">Retro</span>' if retro else "")
        if not dates:
            return f'<li class="hn{" ret" if retro else ""}">{lab}</li>'
        return (f'<li class="hn wkd{" ret" if retro else ""}"><details><summary>{lab}</summary>'
                f'<ul class="hrs">{"".join(self.prow(key, d, se, path, False) for d in dates)}</ul></details></li>')

    def short_line(self, key, se):
        v = self.statrow_values(f"rs:{se}", key)
        if not v:
            return ""
        out = []
        for k, lab in (("gp", "GP"), ("ppg", "PPG"), ("rpg", "RPG"), ("apg", "APG")):
            x = v.get(k)
            if x is not None:
                out.append(f'<span>{lab} {x if k == "gp" else f"{x:.1f}"}</span>')
        return f'<p class="pst">{"".join(out)}</p>' if out else ""

    def build_gone_players(self):
        """Players whose only listing was a hidden award (All-Finals Team) or a retro pick dropped by
        RETRO_FROM no longer get a page. Those dropped by the first cutoff (RETRO_FROM_2026_12_02) keep their
        noindex stub to the A to Z list; those dropped by the wider 1973-74 rule get a noindex stub to the
        section root, and the hoopsmatic.com Worker 301s their URL there (gone_players_301, listed in
        data/build_report.json as retro_cutoff_player_redirects)."""
        self.gone_players, self.gone_players_301 = [], []
        first = {k for s in RETRO_FROM_2026_12_02 for k in self.cut.get(s, {}).get("keys", ())}
        later = {k for s, c in self.cut.items() if s not in RETRO_FROM_2026_12_02 for k in c["keys"]}
        for key in sorted((first | later) - set(self.P), key=lambda k: self.slug[k]):
            if key in later:
                self.stub(self.ppath(key), f"{self.m.names[key]} awards", "NBA awards", "", "")
                self.gone_players_301.append(self.slug[key])
            else:
                self.stub(self.ppath(key), f"{self.m.names[key]} awards", "NBA award winners A to Z", "players/", "")
                self.gone_players.append(self.slug[key])
        taken = {self.slug[k] for k in self.P}
        self.gone_corrected = [sl for sl in sorted(CORRECTED_PLAYERS) if sl not in taken and f"players/{sl}/" not in PAGES]
        for sl in self.gone_corrected:
            self.stub(f"players/{sl}/", f"{CORRECTED_PLAYERS[sl]} awards", "NBA award winners A to Z", "players/", "")
        # a corrected spelling: the old address goes straight to his page, unless it is a real page itself
        self.renamed = {}
        for old, new in sorted(RENAMED_PLAYERS.items()):
            was, now = slugify(old), slugify(new)
            if was not in taken and f"players/{was}/" not in PAGES and now in taken:
                self.stub(f"players/{was}/", f"{old} awards", f"{new} awards", f"players/{now}/", "")
                self.renamed[was] = now
        for by in self.hidden.values():
            for ent in by.values():
                for g in ent.get("groups", []):
                    for r in g["rows"]:
                        if r["key"] in self.P:
                            continue
                        sl = slugify(self.m.names[r["key"]])
                        if sl in taken or f"players/{sl}/" in PAGES:
                            continue
                        self.stub(f"players/{sl}/", f"{self.m.names[r['key']]} awards", "NBA award winners A to Z",
                                  "players/", "")

    def win_summary(self, key):
        parts = []
        for aw in AW:
            n = self.C.get(key, {}).get(aw["slug"], [0, 0])[0]
            if n and aw["kind"] != "periodic":
                parts.append(f"{n}x {aw['name']}")
        return ", ".join(parts[:4])

    def chips(self, items, path, slug, place=False):
        out = []
        for i in sorted(items, key=lambda x: x["se"]):
            lab = M.season_label(i["se"])
            extra = f' <span class="pl">{ordinal(i["place"])}</span>' if place and i.get("place") else ""
            t = ' <span class="tag retro">Retro</span>' if i["retro"] else ""
            out.append(f'<li><a class="chip" href="{rel(path, f"{slug}/")}#s-{lab}">{lab}{extra}{t}</a></li>')
        return f'<ul class="chips">{"".join(out)}</ul>'

    # -- teams -----------------------------------------------------------------
    def build_teams(self):
        order = [a["slug"] for a in AW]
        hub_active, hub_old = [], []
        for code in sorted(T.FRANCHISE, key=lambda c: T.FRANCHISE_NOW[c]):
            slug = T.FRANCHISE_SLUG[code]
            path = f"teams/{slug}/"
            now = T.FRANCHISE_NOW[code]
            spans = T.FRANCHISE[code]
            if slug != slugify(now):          # a defunct franchise that shares an active one's name
                now = f"{now} ({M.season_label(spans[0][0])}{'' if spans[0][0] == spans[-1][1] else ' to ' + M.season_label(spans[-1][1])})"
            names = ", ".join(f"{n} ({M.season_label(lo)}{'' if hi == 9999 else ' to ' + M.season_label(hi)}"
                              + (" on" if hi == 9999 else "") + ")" for lo, hi, n in spans)
            hs = self.team_h.get(code, [])
            cnt = defaultdict(lambda: [0, 0])
            for key, s, se, retro, tn, *_ in hs:
                if cat_of(M.BY_SLUG[s]) != "weekly":
                    cnt[key][1 if retro else 0] += 1
            lead = sorted(((a, b, k) for k, (a, b) in cnt.items()), key=lambda x: (-x[0], -x[1], self.m.names[x[2]]))[:15]
            ranks = rank_labels([x[0] for x in lead])
            trs = "".join(f'<tr><td class="rk">{rk}</td><td class="l">{self.head_img(k, 24)}{self.plink(k, path)}</td>'
                          f'<td>{a}</td><td>{b}</td></tr>' for rk, (a, b, k) in zip(ranks, lead))
            body = [self.back(path, "teams/", "All teams"), f"<h1>{e(now)} awards</h1>",
                    f'<p class="subtitle">Every NBA honor won while playing for this franchise. Names by season: {e(names)}.</p>']
            if trs:
                body.append(f'<section class="block" aria-labelledby="tl-h"><h2 id="tl-h" class="bh">Career accolade leaders</h2>'
                            f'<p class="small">Honors won with this franchise, weekly and monthly left out. A player traded mid-season counts for each team he played for that season.</p>'
                            f'<div class="tw" role="region" aria-labelledby="tl-h" tabindex="0"><table class="lb">{caption(now + ", career accolade leaders")}<thead><tr><th scope="col">#</th>'
                            f'<th scope="col" class="l">Player</th><th scope="col">NBA</th><th scope="col">Retro</th></tr></thead>'
                            f'<tbody>{trs}</tbody></table></div></section>')
            body.append(self.team_awards(hs, path, now))
            if not hs:
                body.append('<p class="empty">No honors on record for this franchise.</p>')
            self.page(path, f"{now} awards", f"Every NBA award won by {now} players, by season, with career accolade leaders.",
                      "\n".join(body))
            li = (f'<li><a class="tn" href="{rel("teams/", path)}">{e(now)}</a>'
                  f'<small>{e(names)}</small></li>')
            (hub_active if code in T.ACTIVE else hub_old).append(li)
        body = [self.back("teams/"), "<h1>NBA awards by team</h1>",
                f'<p class="subtitle">All {len(T.FRANCHISE)} franchises, current and defunct. A franchise that moved has one page under its current name; each season keeps the name it played under.</p>',
                f'<h2 class="bh">Current franchises</h2><ul class="tlist">{"".join(hub_active)}</ul>',
                f'<h2 class="bh">Defunct franchises</h2><ul class="tlist">{"".join(hub_old)}</ul>']
        self.page("teams/", "NBA awards by team", "NBA award winners for every franchise, current and defunct, with career accolade leaders.",
                  "\n".join(body))

    def team_row(self, h, path, mid=None):
        """Season | Player (headshot, name, that season's team name under it) | [mid] | GP ... TS%. On phones the
        Season column hides and the season (and the week / month) sit on the line under the name instead."""
        key, slug, se, retro, tn, sc, label, _ = h
        lab = M.season_label(se)
        href = f'{rel(path, page_slug(slug) + "/")}#s-{lab}'
        rt = ' <span class="rt">Retro</span>' if retro else ""
        first = f'<a class="se" href="{href}">{lab}</a>{rt}'
        sm = f'<span class="tsm"><a class="se" href="{href}">{lab}</a>{rt} · {mid + " · " if mid else ""}</span>'
        midc = "" if mid is None else f'<td class="l rsc">{mid}</td>'
        return (f'<tr><th scope="row" class="l tsc">{first}</th><td class="l"><div class="op">{self.head_img(key, 32)}'
                f'<div class="opw">{self.plink(key, path)}<span class="opm">{sm}{self.team_span(tn, se, path)}</span></div></div></td>'
                f'{midc}{self.stat_cells(key, sc, phone_ts=False)}</tr>')

    @staticmethod
    def team_table(mid, rows, cap):
        th = '<th scope="col" class="l tsc">Season</th><th scope="col" class="l">Player</th>'
        if mid is not None:
            th += f'<th scope="col" class="l rsc">{mid}</th>'
        th += "".join(f'<th scope="col"{" class=" + chr(34) + "m" + chr(34) if k in ("spg", "bpg", "ts") else ""}>{lab}</th>'
                      for k, lab, _ in STATS)
        return f'<table class="pt tt">{caption(cap)}<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table>'

    def team_awards(self, hs, path, team):
        """Team page honors in the same heading system as player pages: H2 group, H3 award with
        '7 players, 9 selections', H4 per team tier, then a table, newest season first. Team selections are
        ordered guards, forwards, centers within a season. Weekly and monthly sit in a closed <details>."""
        by = defaultdict(list)
        for h in hs:
            by[h[1]].append(h)
        out = []
        for g, title in GROUP_H2:
            secs = []
            for pg in self.apages:
                if nav_group(pg) != g:
                    continue
                slugs = pg["members"] or [pg["slug"]]
                rows = [h for s in slugs for h in by.get(s, [])]
                if not rows:
                    continue
                fam = bool(pg["members"])
                word = "selection" if fam or pg["kind"] == "allstar" else "win"
                unit = ("month" if "month" in pg["slug"] else "week") if g == "weekly" else None
                nret = sum(1 for h in rows if h[3])
                sub = f"{plural(len({h[0] for h in rows}), 'player')}, {plural(len(rows), unit or word)}"
                if nret:
                    sub += " · all Retro" if nret == len(rows) else f" · {nret} Retro"
                head = (f'<h3 class="agh"><a href="{rel(path, pg["slug"] + "/")}">{e(pg["name"])}</a></h3>'
                        f'<p class="asub">{e(sub)}</p>')

                def ordered(rs):
                    out_, byse = [], defaultdict(list)
                    for h in rs:
                        byse[h[2]].append(h)
                    for se in sorted(byse, reverse=True):
                        hh = byse[se]
                        if fam:          # guards, forwards, centers; shortest first; then last name
                            pos = {id(r): r for r in self.team_order([dict(h[7] or {}, key=h[0], _h=h) for h in hh])}
                            hh = [r["_h"] for r in pos.values()]
                        out_ += hh
                    return out_
                if fam:
                    inner = ""
                    for s in slugs:
                        rs = by.get(s, [])
                        if not rs:
                            continue
                        tl = tier_of(s)[2]
                        nr = sum(1 for h in rs if h[3])
                        note = f" · {plural(len(rs), 'selection')}" + (
                            (", Retro" if len(rs) == 1 else ", all Retro") if nr == len(rs) else f", {nr} Retro" if nr else "")
                        inner += (f'<div class="agt" id="a-{s}"><h4 class="agtl tierb">{tl}{note}</h4>'
                                  + self.team_table(None, [self.team_row(h, path) for h in ordered(rs)],
                                                    f"{team}, {pg['name']}, {tl}") + "</div>")
                elif unit:
                    trs = [self.team_row(h, path, e(h[6] or "")) for h in ordered(rows)]
                    inner = (f'<details class="pw"><summary>Show all {plural(len(rows), unit)}</summary><div class="pwb">'
                             + self.team_table(unit.capitalize(), trs, f"{team}, {pg['name']}") + "</div></details>")
                else:
                    inner = self.team_table(None, [self.team_row(h, path) for h in ordered(rows)], f"{team}, {pg['name']}")
                secs.append(f'<section class="ag{" agw" if unit else ""}" id="a-{pg["slug"]}">{head}{inner}</section>')
            if secs:
                out.append(f'<h2 class="bh" id="aw-{g}">{e(title)}</h2>{"".join(secs)}')
        return "".join(out)

    def build_seasons_hub(self):
        path = "seasons/"
        dec = defaultdict(list)
        for se in sorted(self.seasons, reverse=True):
            lab = M.season_label(se)
            dec[f"{(se - 1) // 10 * 10}s"].append(f'<li><a class="chip" href="{rel(path, f"seasons/{lab}/")}">{lab}</a></li>')
        a, b = M.season_label(self.seasons[0]), M.season_label(self.seasons[-1])
        body = [self.back(path), f"<h1>Every NBA awards season, {a} to {b}</h1>",
                f'<p class="subtitle">Every season from {a} to {b}, newest first.</p>']
        for d, items in dec.items():
            body.append(f'<h2 class="bh">{d}</h2><ul class="chips">{"".join(items)}</ul>')
        self.page(path, f"Every NBA awards season, {a} to {b}",
                  f"NBA award winners for every season from {a} to {b}, with voting finishes and stat lines.", "\n".join(body))

    def build_players_hub(self):
        path = "players/"
        m = self.m
        keys = sorted((k for k, p in self.P.items() if p["indexed"]), key=lambda k: (m.names[k].split()[-1:], m.names[k]))
        groups = defaultdict(list)
        for k in keys:
            last = m.names[k].split()[-1] if m.names[k].split() else m.names[k]
            groups[M_letter(last)].append(f'<li>{self.plink(k, path)}</li>')
        jump = "".join(f'<li><a class="chip" href="#l-{x}">{x}</a></li>' for x in sorted(groups))
        body = [self.back(path), "<h1>NBA award winners A to Z</h1>",
                f'<p class="subtitle">{len(keys)} players with at least one official or retro award, by last name.</p>',
                f'<nav aria-label="Letters"><ul class="chips jump">{jump}</ul></nav>']
        for letter in sorted(groups):
            body.append(f'<h2 class="bh" id="l-{letter}">{letter}</h2><ul class="names">{"".join(groups[letter])}</ul>')
        self.page(path, "NBA award winners A to Z",
                  f"{len(keys)} NBA award winners, A to Z, each with a page of awards by season.",
                  "\n".join(body))

    def build_grid(self):
        m = self.m
        path = "grid/"
        cols = [a for a in AW if a.get("grid")]
        head = "".join(f'<th scope="col">{e(c["name"])}</th>' for c in cols)
        trs = []
        for se in sorted(self.seasons, reverse=True):
            lab = M.season_label(se)
            cells, any_cell = [], False
            for c in cols:
                ent = m.entries[c["slug"]].get(se)
                if not ent:
                    cells.append('<td class="dash">–</td>')
                    continue
                ws = [r for g in ent["groups"] for r in g["rows"] if r["win"]]
                any_cell = True
                cells.append("<td>" + "<br>".join(self.plink(r["key"], path) for r in ws)
                             + (' <span class="tag retro">Retro</span>' if ent["src"] == "retro" else "") + "</td>")
            if any_cell:
                trs.append(f'<tr><th scope="row"><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></th>{"".join(cells)}</tr>')
        grid = (f'<div class="tw grid-wrap" role="region" aria-labelledby="grid-h" tabindex="0"><table class="grid">{caption("Season grid: every major award winner")}'
                f'<thead><tr><th scope="col">Season</th>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>')
        body = [self.back(path), '<h1 id="grid-h">Season grid: every major award winner</h1>',
                '<p class="subtitle">One row per season, playoff awards first. Retro marks a HoopsMatic pick for a season before the award existed. Scroll the table sideways for more awards.</p>',
                grid]
        self.page(path, "Season grid: every major award winner",
                  "Every MVP, Finals MVP, Playoff MVP, Rookie, DPOY, Sixth Man, Most Improved and Clutch winner, one row per season.",
                  "\n".join(body))

    def build_retro_hub(self):
        path = "retro/"
        rows = []
        for aw in AW:
            by = self.m.entries[aw["slug"]]
            retro = sorted(se for se, x in by.items() if self.has_retro(x))
            if not retro:
                continue
            bases = Counter()
            for se in retro:
                ent = by[se]
                for g in ent.get("groups", []):
                    for r in g["rows"]:
                        if r.get("csv"):
                            bases[r["csv"]["RANKED_ON"]] += 1
                for d in ent.get("dated", []):
                    if d.get("retro") and d["retro"].get("csv"):
                        bases[d["retro"]["csv"]["RANKED_ON"]] += 1
                for d in ent.get("retro_only", []):
                    for c in ("east", "west"):
                        if d.get(c) and d[c].get("csv"):
                            bases[d[c]["csv"]["RANKED_ON"]] += 1
            how = "; ".join(RANKED_ON.get(b, b) for b, _ in bases.most_common()) or \
                "the verified All-NBA Global Rating sheet"
            kind = {"indiv": "Top five shown, No. 1 is the pick.", "series": "Top five per series, No. 1 is the pick.",
                    "team": "Five players selected.", "allstar": "Starters and reserves, by conference.",
                    "periodic": "The other conference's No. 1 beside each NBA winner, or both conferences where the NBA gave none."}[aw["kind"]]
            rows.append(f'<li class="retro-item"><h3><a href="{rel(path, page_slug(aw["slug"]) + "/")}">{e(aw["name"])}</a> {self.tag(True)}</h3>'
                        f'<p><b>Seasons:</b> {M.season_label(retro[0])} to {M.season_label(retro[-1])} ({len(retro)} seasons)</p>'
                        f'<p><b>Picked on:</b> {e(how)}.</p><p class="small">{e(kind)}</p></li>')
        body = [self.back(path), "<h1>Retro Picks: how every retro award was chosen</h1>",
                f'<p class="subtitle">Retro picks come from Global Rating, HoopsMatic\'s player rating, for seasons before an award existed '
                f'or for awards the NBA never gave. Official NBA results always win; retro only fills the gaps. The picks are shown exactly as made.</p>',
                f'<ul class="retro-list">{"".join(rows)}</ul>']
        self.page(path, "Retro Picks: how every retro award was chosen",
                  "Every HoopsMatic retro NBA award: which seasons it covers and what each pick is based on.", "\n".join(body))

    # -- main page -----------------------------------------------------------
    def leader_rows(self, mode="official", cats=DEFAULT_CATS, n=50):
        rows = []
        for key in self.C:
            t, nba, retro = self.total(key, mode, cats)
            if t > 0:
                rows.append((t, nba, retro, key))
        rows.sort(key=lambda x: (-x[0], -x[1], self.m.names[x[3]]))
        return rows[:n] if n else rows

    def leaders_html(self, path, mode=LEAD_DEFAULT, cats=DEFAULT_CATS):
        """Rows: headshot, name, total. Under the name, at most 3 headline honors in one line; the full
        breakdown sits in an inline <details> ("All honors"). awards.js draws the same rows."""
        order = [a["slug"] for a in AW]
        rows = self.leader_rows(mode, cats)
        ranks = rank_labels([r[0] for r in rows])
        trs = []
        for rk, (t, nba, retro, key) in zip(ranks, rows):
            def n_of(slug):
                if slug not in self.C[key] or cat_of(M.BY_SLUG[slug]) not in cats:
                    return 0
                a, b = self.C[key][slug]
                return {"official": a, "retro": a + b, "gains": b}[mode]
            parts = [f'<a href="{rel(path, self.ppath(key))}#a-{slug}">{n_of(slug)} {e(SHORT[slug])}</a>'
                     for slug in sorted(self.C[key], key=order.index) if n_of(slug)]
            head = [f"{sum(n_of(x) for x in sl)} {lab}" for lab, sl in HEADLINE if sum(n_of(x) for x in sl)][:3]
            trs.append(f'<tr><td class="rk">{rk}</td><td class="l">{self.head_img(key, 32)}{self.plink(key, path)}'
                       f'<details class="ah"><summary><span class="hd">{e(" · ".join(head))}</span>'
                       f'<span class="ahl">All honors</span></summary><p class="bd">{" · ".join(parts)}</p></details></td>'
                       f'<td class="tot">{t}</td></tr>')
        return "".join(trs)

    # -- front page: How we pick, trophy wall, bar leaderboard, season time machine ---------------
    def strip_html(self, path):
        lis = "".join(f"<li>{e(t)}</li>" for t in STRIP_POINTS)
        return (f'<section class="how" aria-labelledby="how-h"><h2 id="how-h" class="hh">How we pick</h2>'
                f'<ol class="howl">{lis}</ol>'
                f'<p class="howa"><a href="{rel(path, "how-it-works/")}">How each award is picked</a></p></section>')

    def latest_season_of(self, pg):
        return max(self.page_seasons(pg))

    def wall_columns(self, pg, se):
        """[(source 'Official'|'Retro', [(sublabel, [(key, team, scope)])])] for one award page and season.
        Team selections: the first tier of each source (1st Team, or the Retro 3rd Team). Weekly/monthly:
        the latest week or month, East and West."""
        cols = {"Official": [], "Retro": []}
        if pg["members"]:
            for s in pg["members"]:
                ent = self.m.entries[s].get(se)
                if not ent:
                    continue
                src = "Retro" if ent["src"] == "retro" else "Official"
                if cols[src]:
                    continue
                g = ent["groups"][0]
                rows = self.team_order(g["rows"])
                cols[src].append((tier_of(s)[2], [(r["key"], r.get("team"), SC.award_scope(s, se, g)) for r in rows]))
        else:
            aw = M.BY_SLUG[pg["slug"]]
            ent = self.m.entries[aw["slug"]][se]
            if aw["kind"] == "periodic":
                if ent.get("dated2"):
                    d = ent["dated2"][-1]
                    sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                    for side in ("east", "west", "other"):
                        rs = d.get(side, [])
                        if rs:
                            cols["Official"].append(((side.capitalize() + " · " if side != "other" else "") + d["label"],
                                                     [(r["key"], r.get("team"), sc) for r in rs]))
                elif ent.get("dated"):
                    d = ent["dated"][-1]
                    sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
                    cols["Official"].append((d["label"], [(d["real"]["key"], d["real"].get("team"), sc)]))
                    if d.get("retro"):
                        cols["Retro"].append((d["label"], [(d["retro"]["key"], d["retro"].get("team"),
                                                            SC.csv_period_scope(se, d["retro"].get("period")))]))
                elif ent.get("retro_only"):
                    d = ent["retro_only"][-1]
                    for c in ("east", "west"):
                        if d.get(c):
                            cols["Retro"].append((f"{c.capitalize()} · {d['label']}", [
                                (d[c]["key"], d[c].get("team"), SC.csv_period_scope(se, d[c].get("period")))]))
            else:
                src = "Retro" if ent["src"] == "retro" else "Official"
                for g in ent["groups"]:
                    ws = [r for r in g["rows"] if r["win"]]
                    if not ws:
                        continue
                    lab = ""
                    if aw["slug"] == "conference-finals-mvp" and g.get("label"):
                        lab = "East" if g["label"].startswith("Eastern") else "West" if g["label"].startswith("Western") \
                            else g["label"].split(":")[-1].strip()
                    elif g.get("label") in ("East", "West"):
                        lab = g["label"]
                    cols[src].append((lab, [(r["key"], r.get("team"), SC.award_scope(aw["slug"], se, g)) for r in ws]))
        return [(k, v) for k, v in cols.items() if v]

    def mini_line(self, key, scope):
        v = self.statrow_values(scope, key) if scope and not scope.startswith("na:") else None
        if not v:
            return ""
        out = [f"{lab} {v[k]:.1f}" for k, lab in (("ppg", "PPG"), ("rpg", "RPG"), ("apg", "APG")) if v.get(k) is not None]
        return f'<span class="ml">{" · ".join(out)}</span>' if out else ""

    def wall_person(self, key, team, scope, se, path):
        tm = (f'<span class="wt">{" / ".join(self.tlink(t, se, path) for t in team.split(" / "))}</span>'
              if team else "")
        return (f'<li class="wp">{self.head_img(key, 40)}<div class="wpw">{self.plink(key, path)}{tm}'
                f'{self.mini_line(key, scope)}</div></li>')

    def trophy_wall(self, path):
        out = []
        for g, h in NAV_GROUPS:
            cards = []
            for pg in self.apages:
                if nav_group(pg) != g:
                    continue
                se = self.latest_season_of(pg)
                lab = M.season_label(se)
                cols = self.wall_columns(pg, se)
                body = []
                for src, groups in cols:
                    inner = []
                    for sub, people in groups:
                        many = len(people) > 5
                        lis = "".join(self.wall_person(k, t, sc, se, path) for k, t, sc in people[:5])
                        more = ""
                        if many:
                            rest = "".join(self.wall_person(k, t, sc, se, path) for k, t, sc in people[5:])
                            more = (f'<details class="wmore"><summary>All {len(people)} players</summary>'
                                    f'<ul class="wpl">{rest}</ul></details>')
                        inner.append((f'<p class="wsub">{e(sub)}</p>' if sub else "") + f'<ul class="wpl">{lis}</ul>{more}')
                    cls = "retro" if src == "Retro" else "nba"
                    body.append(f'<div class="wcol"><p class="wsrc {cls}">{src}</p>{"".join(inner)}</div>')
                name = self.award_title(M.BY_SLUG[(pg["members"] or [pg["slug"]])[0]], se) if not pg["members"] else pg["name"]
                cards.append(
                    f'<li class="wcard" id="w-{pg["slug"]}"><div class="whead"><h4><a href="{rel(path, pg["slug"] + "/")}">'
                    f'{e(name)}</a></h4><a class="wse" href="{rel(path, f"seasons/{lab}/")}">{lab}</a></div>'
                    f'<div class="wbody{" two" if len(body) > 1 else ""}">{"".join(body)}</div>'
                    f'<p class="wall-link"><a href="{rel(path, pg["slug"] + "/")}">Every {e(pg["name"])} season</a></p></li>')
            if not cards:
                continue
            if g == "playoff":            # Playoffs stay open; the other groups are closed inline <details>
                out.append(f'<h3 class="h3s" id="wall-{g}">{e(h)}</h3><ul class="wall">{"".join(cards)}</ul>')
            else:
                out.append(f'<details class="wgrp" id="wall-{g}"><summary>{e(h)} · {len(cards)} awards</summary>'
                           f'<ul class="wall">{"".join(cards)}</ul></details>')
        return (f'<section class="block" aria-labelledby="wall-h" id="trophies"><h2 id="wall-h" class="bh">Trophy wall</h2>'
                f'<p class="small">Each award\'s most recent season, official and Retro. Tap an award for every season.</p>'
                f'{"".join(out)}</section>')

    def bar_top(self, rows):
        """15 rows, plus everyone tied with the 15th."""
        if len(rows) <= 15:
            return rows
        cut = rows[14][0]
        return [r for r in rows if r[0] >= cut]

    def bars_html(self, path, mode=LEAD_DEFAULT, cats=DEFAULT_CATS):
        rows = self.bar_top(self.leader_rows(mode, cats, n=0))
        top = rows[0][0] if rows else 1
        ranks = rank_labels([r[0] for r in rows])
        lis = []
        for rk, (t, nba, retro, key) in zip(ranks, rows):
            a = nba if mode != "gains" else 0
            b = retro if mode != "official" else 0
            segs = ""
            if a:
                segs += f'<span class="bo" style="width:{a / top * 100:.2f}%"></span>'
            if b:
                segs += f'<span class="br" style="width:{b / top * 100:.2f}%"></span>'
            words = ", ".join(x for x in ((f"{a} official" if a else ""), (f"{b} Retro" if b else "")) if x)
            lis.append(f'<li class="bar"><span class="brk">{rk}</span>{self.head_img(key, 40)}<div class="bmain">'
                       f'{self.plink(key, path)}<span class="btrack" role="img" aria-label="{e(words)}">{segs}</span></div>'
                       f'<span class="btot">{t}</span></li>')
        return "".join(lis)

    def tm_seasons(self):
        """Every season from the first (1946-47) to the latest with a core individual award, oldest first.
        The NBA Cup MVP is left out of this cutoff so a mid-season Cup-only season (e.g. a 2026-27 with
        only the Cup awarded so far) does not become the home-page default; it still shows in the rows of
        any in-range season that has it, and on its own award and season pages.
        Seasons before the first individual award show a one-line note instead of rows."""
        have = [se for se in self.seasons
                if any(self.m.entries[p["slug"]].get(se) for p in self.apages
                       if not p["members"] and p["kind"] in TM_KINDS and p["slug"] != "nba-cup-mvp")]
        return [se for se in self.seasons if se <= have[-1]]

    def tm_rows(self, se):
        """[(award name, award page slug, [(key, team)] official, [(key, team)] retro)]"""
        rows = []
        for p in self.apages:
            if p["members"] or p["kind"] not in TM_KINDS:
                continue
            ent = self.m.entries[p["slug"]].get(se)
            if not ent:
                continue
            ws = [(r["key"], r.get("team") or "") for g in ent["groups"] for r in g["rows"] if r["win"]]
            if not ws:
                continue
            rt = ent["src"] == "retro"
            rows.append((self.award_title(M.BY_SLUG[p["slug"]], se), p["slug"], [] if rt else ws, ws if rt else []))
        return rows

    def tm_cell(self, people, se, path):
        if not people:
            return "<td></td>"
        lis = "".join(f'<li>{self.head_img(k, 32)}<span class="tmw">{self.plink(k, path)}'
                      f'{(" <span class=" + chr(34) + "wt" + chr(34) + ">" + " / ".join(self.tlink(x, se, path) for x in t.split(" / ")) + "</span>") if t else ""}'
                      f'</span></li>' for k, t in people)
        return f'<td><ul class="tmp">{lis}</ul></td>'

    def tm_random_for(self, se, ses):
        # stable "Random season" link for visitors without JS (changes with the season shown, never per build)
        i = int(hashlib.sha256(str(se).encode()).hexdigest(), 16) % len(ses)
        return ses[i] if ses[i] != se else ses[(i + 1) % len(ses)]

    def time_machine(self, path):
        ses = self.tm_seasons()
        se = ses[-1]
        lab = M.season_label(se)
        rows = "".join(f'<tr><th scope="row" class="l"><a href="{rel(path, slug + "/")}#s-{lab}">{e(name)}</a></th>'
                       f'{self.tm_cell(o, se, path)}{self.tm_cell(r, se, path)}</tr>' for name, slug, o, r in self.tm_rows(se)) \
            or f'<tr><td colspan="3" class="l tmnone">{e(TM_NONE)}</td></tr>'
        prev = M.season_label(ses[-2])
        rnd = M.season_label(self.tm_random_for(se, ses))
        return (f'<section class="block" aria-labelledby="tm-h0" id="time-machine">'
                f'<h2 id="tm-h0" class="bh">Season time machine</h2>'
                f'<p class="small">One season at a time: every individual award, official and Retro. Team selections and weekly honors are on the full season page.</p>'
                f'<div class="tmnav" data-root="{rel(path, "")}">'
                f'<a class="btn" id="tm-prev" href="{rel(path, f"seasons/{prev}/")}">← Previous season</a>'
                f'<a class="btn" id="tm-next" href="#time-machine" hidden>Next season →</a>'
                f'<a class="btn" id="tm-rand" href="{rel(path, f"seasons/{rnd}/")}">Random season</a></div>'
                f'<h3 class="tmh" id="tm-h" aria-live="polite">{lab}</h3>'
                f'<div class="tw"><table class="lb tmt">{caption("Season time machine: individual awards, official and Retro")}<thead><tr><th scope="col" class="l">Award</th>'
                f'<th scope="col" class="l">Official</th><th scope="col" class="l">Retro</th></tr></thead>'
                f'<tbody id="tm-body" data-season="{lab}">{rows}</tbody></table></div>'
                f'<p class="tmfull"><a id="tm-full" href="{rel(path, f"seasons/{lab}/")}">Full season page</a></p></section>')

    def tm_json(self):
        """assets/seasons.json for the time machine: players [slug, name, headshot], seasons
        [label, [[award name, award slug, [[player, team, team slug]] official, [...] retro]]]."""
        pidx, players = {}, []

        def pl(k):
            if k not in pidx:
                pidx[k] = len(players)
                players.append([self.slug[k], self.m.names[k], self.m.heads.get(k) or ""])
            return pidx[k]

        def people(se, ps):
            out = []
            for k, t in ps:
                tl = []
                for x in [y for y in t.split(" / ") if y]:
                    code = T.franchise_of(x, se)
                    tl.append([x, T.FRANCHISE_SLUG[code] if code else ""])
                out.append([pl(k), tl])
            return out
        seasons = []
        for se in self.tm_seasons():
            seasons.append([M.season_label(se), [[n, s, people(se, o), people(se, r)] for n, s, o, r in self.tm_rows(se)]])
        return dict(players=players, seasons=seasons, none=TM_NONE)

    def build_how(self):
        path = "how-it-works/"
        items = []
        for g, h in NAV_GROUPS:
            lis = []
            for pg in self.apages:
                if nav_group(pg) != g:
                    continue
                slugs = pg["members"] or [pg["slug"]]
                ents = [(s, se, x) for s in slugs for se, x in self.m.entries[s].items()]
                real = sorted({se for _, se, x in ents if x["src"] in ("real", "mixed")})
                retro = sorted({se for _, se, x in ents if self.has_retro(x)})
                parts = []
                def span(lo, hi):
                    a, b = M.season_label(lo), M.season_label(hi)
                    return f"{a} only" if lo == hi else f"{a} to {b}"
                word = "selections" if pg["members"] or pg["slug"] == "all-star" else "winners"
                if real:
                    parts.append(f"<p><b>Official:</b> NBA {word} {span(real[0], real[-1])}, "
                                 f"kept as the NBA named them.</p>")
                else:
                    parts.append("<p><b>Official:</b> the NBA has never given this award.</p>")
                if retro:
                    parts.append(f"<p><b>Retro picks:</b> {span(retro[0], retro[-1])} "
                                 f"({len(retro)} season{'s' if len(retro) != 1 else ''}).</p>")
                    dec = HOW_DECIDES.get(pg["slug"], "")
                    if dec:
                        parts.append(f"<p><b>What decides it:</b> {e(dec)}</p>")
                else:
                    parts.append("<p><b>Retro picks:</b> none. Only official winners are shown.</p>")
                if retro and HOW_LIMITS.get(pg["slug"]):
                    parts.append(f'<p><b>Data limits:</b> {e(HOW_LIMITS[pg["slug"]])}</p>')
                lis.append(f'<li class="retro-item" id="h-{pg["slug"]}"><h3><a href="{rel(path, pg["slug"] + "/")}">'
                           f'{e(pg["name"])}</a></h3>{"".join(parts)}</li>')
            items.append(f'<h2 class="bh">{e(h)}</h2><ul class="retro-list">{"".join(lis)}</ul>')
        intro = ("Every official NBA winner is kept as is. Retro picks fill seasons before an award existed and awards "
                 "the NBA never gave. They come from Global Rating, an all-in-one player rating built from box scores "
                 "(clutch from play-by-play), made by Alberto de Roa.")
        rules = ("<ul class=\"howr\"><li>Clutch numbers start in 1996-97, when play-by-play starts.</li>"
                 "<li>Playoff defensive awards start in 2015-16; regular-season retro defense starts in 2016-17.</li>"
                 "<li>Retro picks start in 1973-74, when blocks and steals were first tracked, on every award.</li>"
                 "<li>1946-47 to 1972-73: official awards only.</li></ul>")
        body = [self.back(path), "<h1>How each award is picked</h1>", f'<p class="subtitle">{e(intro)}</p>',
                f'<h2 class="bh">Data limits</h2>{rules}'] + items
        self.page(path, "How each award is picked",
                  "How HoopsMatic picks every NBA award: official winners kept as is, Retro picks by Global Rating, "
                  "which seasons each award covers and the limits of the data.", "\n".join(body))

    def build_main(self):
        path = ""
        filt ="".join(f'<button type="button" class="tg" data-cat="{k}" aria-pressed="{"true" if k in DEFAULT_CATS else "false"}">{e(h)}</button>'
                       for k, h in CATS)
        views = "".join(f'<button type="button" class="tg" data-view="{k}" aria-pressed="{"true" if k == LEAD_DEFAULT else "false"}">{h}</button>'
                        for k, h in (("official", "Official"), ("retro", "Official + Retro"), ("gains", "Biggest Retro gains")))
        scope = (f"Counts NBA honors from {FIRST_LABEL} to {LAST_LABEL} covered in this section: MVP, Finals MVP, "
                 f"Conference Finals MVP, Rookie of the Year, Defensive Player, Sixth Man, Most Improved, Clutch and Hustle awards, "
                 f"All-Star MVP, All-NBA, All-Defensive, All-Rookie and All-Star selections, and (when selected) weekly and monthly "
                 f"awards. Excludes championships, statistical titles, coach awards, Hall of Fame and other honors, and vote finishes.")
        latest, updated = self.latest_html(path)
        browse = "".join(f'<li><a class="chip big" href="{rel(path, to)}">{h}</a></li>' for h, to in (
            ("Awards", "#all-awards"), ("Seasons", "seasons/"), ("Players", "players/"), ("Teams", "teams/"),
            ("Retro Picks", "retro/"), ("Season grid", "grid/")))
        alist = []
        for sec, h in (("playoff", "Playoff awards"), ("regular", "Regular season awards")):
            li = "".join(f'<li><a class="chip" href="{rel(path, a["slug"] + "/")}">{e(a["name"])}</a></li>'
                         for a in self.apages if a["sec"] == sec)
            alist.append(f'<h3 class="h3s">{h}</h3><ul class="chips">{li}</ul>')
        legend = ('<p class="blg" aria-hidden="true"><span class="sw bo"></span>Official'
                  '<span class="sw br"></span>Retro</p>')
        body = f"""<h1>NBA awards by season</h1>
<section class="block" aria-labelledby="lead-h" id="leaders">
<h2 id="lead-h" class="bh">Career accolade leaders</h2>
<div class="toggle" role="group" aria-label="Count">{views}</div>
<div class="toggle" role="group" aria-label="Award types">{filt}</div>
<p class="small" id="lead-scope">{e(scope)}</p>
{legend}
<ol class="bars" id="lead-bars">{self.bars_html(path)}</ol>
<details class="astable" id="lead-table"><summary>Show as table</summary>
<div class="tw" role="region" aria-labelledby="lead-h" tabindex="0"><table class="lb lead">{caption("Career accolade leaders")}<thead><tr><th scope="col">#</th><th scope="col" class="l">Player</th><th scope="col" id="lead-col">Official + Retro</th></tr></thead>
<tbody id="lead-body">{self.leaders_html(path)}</tbody></table></div>
<p class="small">Ties share a rank (T-3). Open "All honors" for every count; each links to that player's list of those honors.</p>
</details>
</section>
{self.strip_html(path)}
{self.time_machine(path)}
<section class="block" aria-labelledby="latest-h">
<h2 id="latest-h" class="bh">Latest awards</h2>
{latest}
</section>
{self.trophy_wall(path)}
<section class="block" aria-labelledby="browse-h">
<h2 id="browse-h" class="bh">Browse</h2>
<ul class="chips browse">{browse}</ul>
<div id="all-awards">{"".join(alist)}</div>
</section>"""
        self.page(path, "NBA awards by season", f"Every NBA award winner from {FIRST_LABEL} to {LAST_LABEL}: career accolade leaders, "
                  f"latest awards, MVP, Finals MVP, All-NBA and more, with stat lines and retro picks.", body,
                  scripts=("awards.js",), credit=bool(updated))

    def latest_html(self, path):
        """Newest published real awards: dated rows of the current season (Wikipedia, nightly)."""
        modern = self.m.s.get("modern", {})
        updated = (modern.get("updated") or {}).get(LAST_LABEL)
        items = []
        se = int(LAST_LABEL[:4]) + 1
        for slug in ("player-of-the-week", "player-of-the-month", "rookie-of-the-month", "defensive-player-of-the-month"):
            ent = self.m.entries[slug].get(se)
            if not ent or not ent.get("dated2"):
                continue
            d = ent["dated2"][-1]
            sc = SC.week_scope(d.get("start"), d.get("end")) or SC.month_scope(se, d.get("months"))
            rows = ""
            for side in ("east", "west", "other"):
                for r in d.get(side, []):
                    rows += self.row_html(r, path, se, sc, self.tag(False) + (f" {side.capitalize()}" if side != "other" else ""), True)
            items.append(f'<li class="wk"><p class="wkl"><a href="{rel(path, slug + "/")}#s-{LAST_LABEL}">{e(M.BY_SLUG[slug]["name"])}</a>'
                         f' · {e(d["label"])}</p><ol class="plist">{rows}</ol></li>')
        for aw in AW:      # season awards, once announced for the current season
            if aw["kind"] in ("indiv", "series", "team") and aw.get("real"):
                ent = self.m.entries[aw["slug"]].get(se)
                if ent and ent["src"] == "real":
                    w = [r for g in ent["groups"] for r in g["rows"] if r["win"]]
                    rows = "".join(self.row_html(r, path, se, SC.award_scope(aw["slug"], se), self.tag(False), True, slug=aw["slug"])
                                   for r in w)
                    items.append(f'<li class="wk"><p class="wkl"><a href="{rel(path, page_slug(aw["slug"]) + "/")}">{e(aw["name"])}</a> · {LAST_LABEL}</p>'
                                 f'<ol class="plist">{rows}</ol></li>')
        if not items:
            return ('<p class="small">No dated awards for the current season in our sources yet. '
                    f'See <a href="{rel(path, "player-of-the-week/")}">Player of the Week</a> for every season.</p>', updated)
        up = f'<p class="small upd">Updated {e(updated)}. Stat lines are for the dates shown.</p>' \
            if updated else ""
        return f'{up}<ol class="weeks latest">{"".join(items)}</ol>', updated

    def build_404(self):
        PAGES["404.html"] = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found | HoopsMatic</title><meta name="robots" content="noindex">
<link rel="icon" href="https://hoopsmatic.com/favicon.svg" type="image/svg+xml">
<style>body{font-family:'DM Sans',-apple-system,BlinkMacSystemFont,sans-serif;background:#f5f5f7;color:#1d1d1f;margin:0;padding:3rem 1rem;text-align:center}a{color:#1d1d1f;text-decoration:underline;display:inline-block;min-height:44px;line-height:44px}</style>
</head><body><main><h1>Page not found</h1><p>This NBA awards page doesn't exist.</p>
<p><a href="https://hoopsmatic.com/awards/">Go to all NBA awards</a></p></main></body></html>
"""

    # -- client data -------------------------------------------------------------
    def write_assets(self):
        order = [a["slug"] for a in AW]
        players = []
        for key, by in self.C.items():
            counts = {order.index(s): v for s, v in by.items() if v[0] or v[1]}
            if counts:
                players.append([self.slug[key], self.m.names[key], self.m.heads.get(key) or "",
                                {str(k): v for k, v in sorted(counts.items())}])
        players.sort(key=lambda p: p[0])
        idx = {a["slug"]: i for i, a in enumerate(AW)}
        self.leaders_json = dict(awards=[[a["slug"], SHORT[a["slug"]], cat_of(a)] for a in AW], players=players,
                                 head=[[lab, [idx[x] for x in sl if x in idx]] for lab, sl in HEADLINE])
        # search index: players, awards, seasons, teams
        aliases = json.loads((DATA / "search_aliases.json").read_text(encoding="utf-8")) \
            if (DATA / "search_aliases.json").exists() else {}
        pl = []
        for key, p in self.P.items():
            t = self.total(key, "retro", ("major", "team", "playoff", "weekly"))[0]
            pl.append([self.m.names[key], self.ppath(key), fold(self.m.names[key]), t,
                       [fold(a) for a in aliases.get("players", {}).get(self.m.names[key], [])]])
        pl.sort(key=lambda x: -x[3])
        aws = [[a["name"], a["slug"] + "/", fold(a["name"]),
                [fold(x) for s in (a["members"] or []) + [a["slug"]] for x in aliases.get("awards", {}).get(s, [])]]
               for a in self.apages]
        ss = [[M.season_label(se), f"seasons/{M.season_label(se)}/"] for se in sorted(self.seasons, reverse=True)]
        tm = []
        for code in T.FRANCHISE:
            names = sorted({n for _, _, n in T.FRANCHISE[code]})
            tm.append([T.FRANCHISE_NOW[code], f"teams/{T.FRANCHISE_SLUG[code]}/", [fold(n) for n in names],
                       [fold(x) for x in aliases.get("teams", {}).get(code, [])]])
        # which seasons each award has, so "2026 playoff clutch" can jump to that season's block
        have = {a["slug"]: sorted(M.season_label(se) for se in self.page_seasons(a)) for a in self.apages}
        self.search_json = dict(p=pl, a=aws, s=ss, t=tm, have=have)
        self.seasons_json = self.tm_json()


CELL = re.compile(r'<span class="(c(?: m)?(?: x)?)">([^<]+?) <span class="n">([^<]+)</span></span>')


def _num(t):
    try:
        return float(t)
    except ValueError:
        return None


def mark_leaders(h):
    """Tint the best value per stat among the players listed in one season block (ties: all): class ld,
    a light background, no bold (the Head-to-Head way). Nothing is marked when only one player is listed
    or only one has that stat."""
    if h.count('<li class="r') < 2:
        return h
    vals = defaultdict(list)
    for m in CELL.finditer(h):
        v = _num(m.group(3))
        if v is not None:
            vals[m.group(2)].append(v)
    best = {k: max(v) for k, v in vals.items() if len(v) >= 2 and not k.endswith("GP")}   # GP (and Clutch GP) never tinted

    def sub(m):
        v = _num(m.group(3))
        if v is None or best.get(m.group(2)) != v:
            return m.group(0)
        return f'<span class="{m.group(1)} ld">{m.group(2)} <span class="n">{m.group(3)}</span></span>'
    return CELL.sub(sub, h)


def clutch_numbers(r):
    if not r:
        return None, None
    m = re.search(r"(\d+) clutch game\(s\), (\d+) clutch points", r.get("NOTE") or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def period_words(per):
    from datetime import date, timedelta
    if len(per) == 10:
        d = date.fromisoformat(per)
        return f"week of {d.strftime('%b. %-d, %Y')} to {(d + timedelta(days=6)).strftime('%b. %-d, %Y')}"
    return M.month_label(per)


def M_letter(last):
    c = (ascii_fold(last)[:1] or "#").upper()
    return c if c.isalpha() else "#"


# ---------------------------------------------------------------------------
def write_site(site):
    if DOCS.exists():
        for p in DOCS.iterdir():
            if p.name in ("assets", "CNAME"):
                continue
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    for path, html in PAGES.items():
        f = DOCS / (path if path.endswith(".html") else path + "index.html")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8")
    (DOCS / "assets").mkdir(exist_ok=True)
    for name, obj in (("leaders.json", site.leaders_json), ("search.json", site.search_json),
                      ("seasons.json", site.seasons_json)):
        (DOCS / "assets" / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    state_file = ROOT / "data" / "sitemap_lastmod.json"
    state = load_state(state_file)
    # the photo's folder is decoration: hashed as face-fill, so a sharper file moves no date
    entries = [(p, hashlib.sha256(PAGES[p].replace("/face-fill-320/", "/face-fill/").encode("utf-8")).hexdigest()[:16])
               for p in INDEXED]
    lastmods, new_state = update_state(entries, state, now_iso())
    (DOCS / "sitemap.xml").write_text(render_sitemap([p for p, _ in entries], lastmods), encoding="utf-8")
    if new_state != state:
        state_file.write_text(dump_state(new_state), encoding="utf-8")


def write_report(site):
    m = site.m
    unmatched = sorted(m.names[k] for k in m.names if k not in m.roster_keys)
    npl = sum(1 for p in site.P.values() if p["indexed"])
    report = {
        "pages": {
            "award": len(site.apages),
            "season": len(site.seasons),
            "player_indexed": npl,
            "player_noindex": len(site.P) - npl,
            "team": len(T.FRANCHISE),
            "hubs": 6,
            "sitemap_urls": len(INDEXED),
        },
        "names": {"distinct_players": len(m.names), "unmatched_count": len(unmatched), "unmatched": unmatched},
        "weekly_monthly_no_retro_match": m.unmatched_periods,
        "wikipedia_seasons": m.s["wiki"].get("report", {}),
        "modern_wikipedia_seasons": {k: {kk: len(vv) for kk, vv in v.items()} for k, v in
                                     m.s.get("modern", {}).get("seasons", {}).items()},
        "notes": m.notes,
        "team_corrections_count": len(m.team_fixes),
        "team_order_no_position": sorted(m.names[k] for k in site.pos_missing),
        "team_order_no_height": sorted(m.names[k] for k in site.height_missing),
        "team_unverified_hidden": m.unverified_teams,
        "retro_cutoff": {slug: dict(retro_from=M.season_label(RETRO_FROM[slug]), seasons_removed=c["seasons"],
                                    winning_picks_removed=c["picks"]) for slug, c in site.cut.items()},
        "retro_cutoff_player_stubs": getattr(site, "gone_players", []),
        "retro_cutoff_player_redirects": getattr(site, "gone_players_301", []),
        "corrected_player_stubs": getattr(site, "gone_corrected", []),
        "renamed_player_stubs": getattr(site, "renamed", {}),
    }
    (ROOT / "data" / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                                     encoding="utf-8")
    fixes = sorted(m.team_fixes, key=lambda f: (f["season"], f["award"], f["player"] or ""))
    (ROOT / "data" / "team_corrections.json").write_text(
        json.dumps(fixes, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return report


def main():
    m = M.Model(M.load_sources())
    site = Site(m)
    site.build_all()
    write_site(site)
    rep = write_report(site)
    print(json.dumps(rep["pages"]), "unmatched names:", rep["names"]["unmatched_count"])


if __name__ == "__main__":
    main()
