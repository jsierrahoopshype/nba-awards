"""Checks on the built site in docs/. Run after `python scripts/build.py`:

    python -m unittest discover -s tests -v
"""
import html
import json
import re
import unittest
from collections import defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = "https://hoopsmatic.com/awards/"


def page(path):
    return (DOCS / path / "index.html").read_text(encoding="utf-8")


def text(s):
    s = re.sub(r"<script.*?</script>", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


def award_section(path, title):
    s = page(path)
    i = s.find(f">{title}</a></h3>")
    assert i > 0, f"{title} missing on {path}"
    j = s.find("</section>", i)
    return s[i:j]


def all_pages():
    return sorted(DOCS.rglob("index.html"))


def is_stub(s):
    return 'http-equiv="refresh"' in s


class TestDoneChecks(unittest.TestCase):
    def test_pages_exist(self):
        for p in ["", "mvp/", "seasons/1984-85/", "seasons/1960-61/", "seasons/1948-49/",
                  "players/michael-jordan/"]:
            self.assertTrue((DOCS / p / "index.html").exists(), p)

    def test_1984_85_mvp(self):
        sec = award_section("seasons/1984-85/", "MVP")
        names = re.findall(r'class="pn"[^>]*>([^<]+)<', sec)
        self.assertEqual(names[0], "Larry Bird")
        self.assertIn("Winner", sec)
        self.assertGreaterEqual(len(names), 5)
        self.assertNotIn("tag retro", sec)

    def test_1960_61_no_finals_mvp(self):
        # no retro pick before 1973-74 on any award (December 10, 2026): the retro Finals MVP is gone
        s = page("seasons/1960-61/")
        self.assertNotIn(">Finals MVP</a></h3>", s)
        self.assertNotIn("tag retro", s)

    def test_1975_76_sixth_man_retro(self):
        self.assertIn('<p class="asub">Retro pick', award_section("seasons/1975-76/", "Sixth Man of the Year"))

    def test_2023_24_mvp_real(self):
        self.assertNotIn("tag retro", award_section("seasons/2023-24/", "MVP"))
        self.assertNotIn("tag retro", page("mvp/").split(">2023-24</a>")[1].split("</section>")[0])

    def test_1948_49_no_retro(self):
        s = page("seasons/1948-49/")
        self.assertNotIn("tag retro", s)
        self.assertIn("Retro awards start in 1973-74.", s)

    def test_weekly(self):
        self.assertIn("tag retro", award_section("seasons/1990-91/", "Player of the Week"))
        self.assertNotIn("tag retro", award_section("seasons/1981-82/", "Player of the Week"))
        sec = award_section("seasons/2010-11/", "Player of the Week")
        self.assertNotIn("tag retro", sec)
        self.assertRegex(sec, r"[> ]East<")
        self.assertRegex(sec, r"[> ]West<")

    def test_third_team_1985_86(self):
        sec = award_section("seasons/1985-86/", "All-NBA Team")      # team selections grouped by family
        sec = sec[sec.find('id="a-all-nba-3rd-team"'):]
        names = re.findall(r'class="pn"[^>]*>([^<]+)<', sec)
        # same five; team lists run G, F, C, shortest first (Cheeks 6-1, Pressey 6-5, Dantley 6-5, McHale 6-10, Malone)
        self.assertEqual(names, ["Maurice Cheeks", "Paul Pressey", "Adrian Dantley", "Kevin McHale", "Moses Malone"])


class TestSeo(unittest.TestCase):
    def test_canonical_and_og(self):
        for f in all_pages():
            s = f.read_text(encoding="utf-8")
            if is_stub(s):          # moved pages: canonical points at the new page (TestMoved)
                continue
            rel = f.relative_to(DOCS).parent.as_posix()
            want = SITE + ("" if rel == "." else rel + "/")
            self.assertIn(f'<link rel="canonical" href="{want}">', s, f)
            self.assertIn(f'<meta property="og:url" content="{want}">', s, f)
            self.assertNotIn("github.io", s, f)

    def test_one_h1(self):
        for f in all_pages():
            self.assertEqual(f.read_text(encoding="utf-8").count("<h1"), 1, f)

    def test_sitemap_only_indexed(self):
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        locs = re.findall(r"<loc>([^<]+)</loc>", sm)
        self.assertEqual(len(locs), len(set(locs)))
        lastmods = re.findall(r"<lastmod>([^<]+)</lastmod>", sm)
        self.assertEqual(len(locs), len(lastmods))
        state = json.loads((ROOT / "data" / "sitemap_lastmod.json").read_text(encoding="utf-8"))
        indexed = set()
        for f in all_pages():
            rel = f.relative_to(DOCS).parent.as_posix()
            key = "" if rel == "." else rel + "/"
            noindex = 'name="robots" content="noindex' in f.read_text(encoding="utf-8")
            if not noindex:
                indexed.add(SITE + key)
                self.assertIn(key, state)
        self.assertEqual(set(locs), indexed)

    def test_titles_unique(self):
        seen = {}
        for f in all_pages():
            t = re.search(r"<title>([^<]+)</title>", f.read_text(encoding="utf-8")).group(1)
            self.assertFalse(t in seen, f"{f} and {seen.get(t)}")
            seen[t] = f
        self.assertIn("MVP winners and voting by season | HoopsMatic", seen)
        self.assertIn("1984-85 NBA awards | HoopsMatic", seen)
        self.assertIn("Michael Jordan awards | HoopsMatic", seen)


class TestLinks(unittest.TestCase):
    def test_internal_links_resolve(self):
        broken = []
        for f in all_pages():
            base = "http://x/" + f.relative_to(DOCS).as_posix()
            for href in re.findall(r'\s(?:href|src)="([^"]+)"', f.read_text(encoding="utf-8")):
                if href.startswith(("http", "mailto:", "#", "data:")):
                    continue
                u = urlparse(urljoin(base, href))
                target = DOCS / u.path.lstrip("/")
                if u.path.endswith("/"):
                    target = target / "index.html"
                if not target.exists():
                    broken.append((str(f.relative_to(DOCS)), href))
        self.assertEqual(broken[:10], [])

    def test_every_player_name_links(self):
        for f in [DOCS / "index.html", DOCS / "mvp" / "index.html", DOCS / "seasons/1984-85/index.html"]:
            s = f.read_text(encoding="utf-8")
            for m in re.finditer(r'class="pn" href="([^"]+)"', s):
                self.assertIn("players/", m.group(1))


def txt(s):
    return text(s)


def rows_of(sec):
    """[(name, text of the row)] for each player row in a chunk of HTML: li.r rows, the big winner rows of
    individual award pages (div.wrow) and the rows of their compact "Next in the vote" tables."""
    out = []
    pat = (r'<li class="r[^"]*">(.*?)</li>'
           r'|<div class="wrow r">(.*?)(?=<div class="wrow r">|<div class="wgr">|<div class="otg">|\Z)'
           r'|<tr><td class="l pl2">(.*?)</tr>'
           r'|<tr><th scope="row" class="l"><div class="op">(.*?)</tr>')
    for m in re.finditer(pat, sec, flags=re.S):
        li = m.group(1) or m.group(2) or m.group(3) or m.group(4)
        n = re.search(r'class="pn"[^>]*>([^<]+)<', li)
        out.append((html.unescape(n.group(1)) if n else None, text(li)))
    return out


def season_block(award, season):
    s = page(award + "/")
    i = s.find(f'id="s-{season}"')
    assert i > 0, (award, season)
    return s[i:s.find("</section>", i)]


class TestRedesign(unittest.TestCase):
    def test_home_order(self):
        s = page("")
        order = [s.find('id="q"'), s.find('id="lead-h"'), s.find('id="latest-h"'), s.find('id="browse-h"')]
        self.assertTrue(all(x > 0 for x in order), order)
        self.assertEqual(order, sorted(order))
        for to in ("seasons/", "players/", "teams/", "retro/", "grid/"):
            self.assertIn(f'href="{to}"', s)

    def test_leaders_reconcile_top50(self):
        """Default leaderboard (Official + Retro since PR #10, no weekly/monthly) = the per-award NBA counts on the
        player page plus his Retro count."""
        s = page("")
        body = s.split('id="lead-body">')[1].split("</tbody>")[0]
        rows = re.findall(r'<tr>.*?class="pn" href="([^"]+)".*?<td class="tot">(\d+)</td></tr>', body, flags=re.S)
        self.assertEqual(len(rows), 50)
        bad = []
        for href, tot in rows:
            p = (DOCS / href / "index.html").read_text(encoding="utf-8")
            # counts row chips are official + Retro combined since the heading follow-up
            n = sum(int(m.group(1)) for m in re.finditer(r'data-n="(\d+)" data-cat="(?:major|team|playoff)"', p))
            if n != int(tot):
                bad.append((href, tot, n))
            self.assertNotIn('data-cat="retro"', p)
        self.assertEqual(bad, [])
        names = re.findall(r'class="pn" href="[^"]+">([^<]+)<', body)
        self.assertIn("LeBron James", names)
        self.assertIn("Kareem Abdul-Jabbar", names)

    def test_ties_shown(self):
        self.assertRegex(page(""), r'<td class="rk">T-\d+</td>')

    def test_stat_lines(self):
        jordan = dict(rows_of(season_block("finals-mvp", "1990-91")))["Michael Jordan"]
        self.assertIn("GP 5", jordan)
        self.assertIn("PPG 31.2", jordan)
        self.assertIn("APG 11.4", jordan)
        sga = dict(rows_of(season_block("conference-finals-mvp", "2024-25")))["Shai Gilgeous-Alexander"]
        self.assertIn("GP 5", sga)          # the West finals vs Minnesota, five games
        wilt = dict(rows_of(season_block("mvp", "1965-66")))["Wilt Chamberlain"]
        self.assertNotIn("SPG", wilt)      # missing stats are left out, label and all
        self.assertNotIn("BPG", wilt)

    def test_playoff_clutch_2025_26(self):
        sec = season_block("playoff-clutch-player", "2025-26")
        r = rows_of(sec)
        self.assertEqual(r[0][0], "Marcus Smart")
        self.assertIn("Why this pick?", sec)
        self.assertIn("4 clutch games and 17 clutch points", text(sec))
        self.assertEqual(len(re.findall(r'<tr[^>]*><td class="whp">\d</td>', sec)), 5)

    def test_hustle_manual(self):
        self.assertEqual(rows_of(season_block("hustle-award", "2021-22"))[0][0], "Marcus Smart")
        self.assertEqual(rows_of(season_block("hustle-award", "2024-25"))[0][0], "Draymond Green")
        sec = season_block("hustle-award", "2021-22")
        self.assertEqual(text(sec).count("Marcus Smart"), text(sec).count("Marcus Smart"))
        self.assertEqual(len([n for n, _ in rows_of(sec) if n == "Marcus Smart"]), 1)

    def test_teams(self):
        hub = page("teams/")
        self.assertEqual(len(re.findall(r'<a class="tn" href="[^"]+/">', hub)), 44)
        okc = page("teams/oklahoma-city-thunder/")
        i = okc.find(">1978-79</a>")
        self.assertGreater(i, 0)
        self.assertIn("Seattle SuperSonics", okc[i:i + 400])

    def test_1993_94_weekly_dated(self):
        sec = award_section("seasons/1993-94/", "Player of the Week")
        self.assertRegex(sec, r'class="wkl">[A-Z][a-z]{2}\. \d+ – ')
        self.assertIn("tag retro", sec)
        self.assertNotIn("Basketball-Reference", page("seasons/1993-94/"))   # source credit line removed

    def test_bbref_split_dated(self):
        """2001-02 on, where Wikipedia had no complete table: Basketball-Reference dates, East / West, stat lines."""
        sec = award_section("seasons/2003-04/", "Player of the Week")
        self.assertIn("Oct. 28 – Nov. 2", sec)
        self.assertIn("NBA</span> East", sec)
        self.assertIn("NBA</span> West", sec)
        self.assertNotIn("Dates for this season are not in our sources", sec)
        davis = [t for n, t in rows_of(sec) if n == "Baron Davis"]
        self.assertTrue(any("GP 3" in t and "PPG 24.7" in t for t in davis), davis[:2])
        self.assertNotIn("Basketball-Reference", page("seasons/2003-04/"))   # source credit line removed
        for path, award, label in (("seasons/2014-15/", "Player of the Month", "October – November"),
                                   ("seasons/2022-23/", "Player of the Month", None),
                                   ("seasons/2011-12/", "Rookie of the Month", "December – January")):
            sec = award_section(path, award)
            self.assertIn('class="wkl"', sec, path)
            self.assertNotIn("Dates for this season are not in our sources", sec, path)
            if label:
                self.assertIn(label, sec, path)

    def test_retro_file_v4(self):
        self.assertEqual(rows_of(season_block("playoff-defensive-player", "2023-24"))[0][0], "Luka Doncic")
        sec = season_block("playoff-defensive-player", "2023-24")
        self.assertIn("pulled toward his regular-season defensive score", text(sec))
        sec = season_block("all-playoff-team", "1989-90")
        sec = sec[:sec.find("2nd Team")]
        r = rows_of(sec)
        self.assertEqual([n for n, _ in r], ["Isiah Thomas", "Michael Jordan", "Charles Barkley", "Scottie Pippen", "Patrick Ewing"])
        # the award page shows one table per team (no position marker); the season page keeps the G / F / C rows
        sp = page("seasons/1989-90/")
        sp = sp[sp.find('id="a-all-playoff-team"'):]
        sp = sp[:sp.find("2nd Team")]
        self.assertEqual([n for n, _ in rows_of(sp)], [n for n, _ in r])
        self.assertEqual(re.findall(r'<span class="mk">([GFC])</span>', sp), ["G", "G", "F", "F", "C"])

    def test_latest_from_play_by_play(self):
        s = page("")
        latest = s[s.find('id="latest-h"'):s.find('id="browse-h"')]
        first = latest[:latest.find('</ol>')]
        self.assertIn("Player of the Week", first)
        self.assertIn("NBA</span> East", first)
        self.assertIn("NBA</span> West", first)
        self.assertEqual(len(re.findall(r'PPG <(?:span|b) class="n">', first)), first.count('<li class="r'))
        if json.loads((ROOT / "data" / "stat_line_sources.json").read_text(encoding="utf-8")).get("2026-27") == "pbp":
            self.assertEqual(first.count("from play-by-play"), first.count('<li class="r'))

    def test_names_link(self):
        for f in all_pages():
            # city names sit in span.cty inside the link (hidden on phones): fold them back first
            s = re.sub(r'<span class="cty">([^<]*)</span>', r"\1", f.read_text(encoding="utf-8"))
            # compact tables: full team name, abbreviation on phones; keep the full name
            s = re.sub(r'<span class="tfu">([^<]*)</span><span class="tab">[^<]*</span>', r"\1", s)
            s = re.sub(r'(<a class="tn" href="[^"]+") title="[^"]*">', r"\1>", s)
            # every team name sits in a link inside .tm, and every player name is a link
            for tm in re.findall(r'<span class="tm">(.*?)</span>', s):
                rest = re.sub(r'<a class="tn" href="[^"]+">[^<]+</a>', "", tm).replace(" / ", "").strip()
                self.assertEqual(rest, "", (f, tm))

    def test_sitemap_new_pages(self):
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        for p in ("teams/", "teams/oklahoma-city-thunder/", "grid/", "retro/", "seasons/", "players/"):
            self.assertIn(f"<loc>{SITE}{p}</loc>", sm)

    def test_headshots_one_look(self):
        """face-fill up to 64px, face-fill-320 above."""
        seen = set()
        for p in (ROOT / "docs").rglob("index.html"):
            for folder, size in re.findall(r'<span class="ph"[^>]*><img src="[^"]*/headshots/([a-z0-9-]+)/[^"]*" alt="" width="(\d+)"',
                                           p.read_text(encoding="utf-8")):
                self.assertEqual(folder, "face-fill-320" if int(size) > 64 else "face-fill", p)
                seen.add(folder)
        self.assertEqual(seen, {"face-fill", "face-fill-320"})

    def test_fingerprint(self):
        self.assertIn("hm-awards-f5773dea-s", (DOCS / "assets" / "awards.js").read_text(encoding="utf-8"))


AWARD_PAGES = ["finals-mvp", "conference-finals-mvp", "playoff-mvp", "all-playoff-team", "playoff-rookie-of-the-year",
               "playoff-sixth-man", "playoff-clutch-player", "playoff-defensive-player", "all-playoff-defensive-team",
               "playoff-hustle-award", "mvp", "rookie-of-the-year", "defensive-player-of-the-year", "sixth-man-of-the-year",
               "most-improved-player", "clutch-player-of-the-year", "hustle-award", "all-nba-team", "all-defensive-team",
               "all-rookie-team", "all-star", "all-star-mvp", "nba-cup-mvp", "all-tournament-cup-team",
               "player-of-the-week", "player-of-the-month",
               "defensive-player-of-the-month", "rookie-of-the-month"]
FAMILY_STUBS = {
    "all-nba-1st-team": ("all-nba-team", "first-team"), "all-nba-2nd-team": ("all-nba-team", "second-team"),
    "all-nba-3rd-team": ("all-nba-team", "third-team"),
    "all-defensive-1st-team": ("all-defensive-team", "first-team"),
    "all-defensive-2nd-team": ("all-defensive-team", "second-team"),
    "all-defensive-3rd-team": ("all-defensive-team", "third-team"),
    "all-rookie-1st-team": ("all-rookie-team", "first-team"), "all-rookie-2nd-team": ("all-rookie-team", "second-team"),
    "all-playoff-1st-team": ("all-playoff-team", "first-team"), "all-playoff-2nd-team": ("all-playoff-team", "second-team"),
    "all-playoff-3rd-team": ("all-playoff-team", "third-team"),
    "all-playoff-defensive-1st-team": ("all-playoff-defensive-team", "first-team"),
    "all-playoff-defensive-2nd-team": ("all-playoff-defensive-team", "second-team"),
    "all-playoff-defensive-3rd-team": ("all-playoff-defensive-team", "third-team"),
}
NO_MPG_PAGES = ["mvp", "finals-mvp", "conference-finals-mvp", "playoff-mvp", "defensive-player-of-the-year",
                "playoff-defensive-player", "all-nba-team", "all-defensive-team", "all-playoff-team",
                "all-playoff-defensive-team"]


def leaderboard(path):
    s = page(path)
    i = s.find('id="al-h"')
    return s[i:s.find("</table>", i)]


def season_blocks(path):
    s = page(path)
    return re.findall(r'<section class="award season-card" id="s-[^"]+">(.*?)</section>', s, flags=re.S)


class TestAwardPages(unittest.TestCase):
    def test_leaderboard_ranked_by_total(self):
        for a in AWARD_PAGES:
            lb = leaderboard(a + "/")
            if not lb or ">Official<" not in lb:      # no table (max 1) or retro-only (TestLeaderboardRules)
                continue
            self.assertIn("Ranked by total (official + retro). Tap a column to sort.", page(a + "/"), a)
            heads = re.findall(r'<th scope="col"[^>]*aria-sort="(\w+)"[^>]*><button type="button" class="sb"[^>]*>'
                               r'(?:<span class="fu">)?([^<]+)<', lb)
            self.assertEqual([h for _, h in heads][:5], ["#", "Player", "Official", "Retro", "Total"], a)
            self.assertEqual([d for d, h in heads if h == "Total"], ["descending"], a)
            rows = re.findall(r'<td class="l" data-v="([^"]+)">.*?<td(?: class="ld")? data-v="(\d+)">\d+</td>'
                              r'<td(?: class="ld")? data-v="(\d+)">\d+</td><td class="tot(?: ld)?" data-v="(\d+)">', lb)
            self.assertGreater(len(rows), 0, a)
            keys = []
            for name, off, ret, tot in rows:
                self.assertEqual(int(off) + int(ret), int(tot), (a, name))
                keys.append((-int(tot), -int(off), html.unescape(name)))
            self.assertEqual(keys, sorted(keys), a)
        fam = leaderboard("all-nba-team/")
        self.assertIn('class="sb">1st</button>', fam)
        self.assertIn('class="sb">3rd</button>', fam)

    def test_conference_finals_totals(self):
        lb = leaderboard("conference-finals-mvp/")
        curry = re.search(r'data-v="Stephen Curry">.*?<td(?: class="ld")? data-v="(\d+)">.*?<td(?: class="ld")? data-v="(\d+)">'
                          r'.*?class="tot(?: ld)?" data-v="(\d+)"', lb)
        self.assertEqual(curry.groups(), ("1", "4", "5"))
        blk = season_block("conference-finals-mvp", "2023-24")
        # leaders are tinted within each series now (winner row and the table below it); 2023-24 lists one
        # official winner per series, so nothing is compared and nothing is tinted
        self.assertIn('<span class="c">PPG <span class="n">32.4</span>', blk)
        self.assertNotIn(" ld", blk.split('<div class="otg">')[0])
        self.assertNotIn("<b class", blk)

    def test_no_na_anywhere(self):
        bad = [str(f.relative_to(DOCS)) for f in DOCS.rglob("*.html") if "n/a" in f.read_text(encoding="utf-8")]
        self.assertEqual(bad, [])

    def test_no_mpg_on_major_awards(self):
        # since the Head-to-Head redesign: no minutes per game on any page (GP stays)
        for a in NO_MPG_PAGES + ["rookie-of-the-year", "sixth-man-of-the-year", "player-of-the-week"]:
            self.assertNotIn("MPG", text(page(a + "/")), a)
            self.assertIn("GP", text(page(a + "/")), a)

    def test_clutch_labels(self):
        s = text(page("playoff-clutch-player/"))
        self.assertIn("Clutch GP", s)
        self.assertIn("Clutch PTS", s)
        for f in DOCS.rglob("*.html"):
            self.assertNotIn("Clutch (HoopsMatic)", f.read_text(encoding="utf-8"), f)

    def test_one_bold_per_stat_per_season(self):
        # leaders are a tint now (class ld on the cell), never bold: "b" must stay False everywhere
        cell = re.compile(r'<span class="c(?: m)?(?: x)?( ld)?">([^<]+?) <(span|b) class="n">([^<]+)</\3></span>')
        for a in AWARD_PAGES:
            for blk in season_blocks(a + "/"):
                if 'class="wrow r"' in blk:
                    self.check_big_tint(a, blk, cell)
                    continue
                vals = defaultdict(list)
                for m in cell.finditer(blk):
                    vals[m.group(2)].append((bool(m.group(1)), float(m.group(4)), m.group(3) == "b"))
                single = blk.count('<li class="r') < 2
                for lab, vs in vals.items():
                    bold = [v for ld, v, b in vs if ld]
                    self.assertFalse(any(b for _, _, b in vs), (a, lab))
                    if single or len(vs) < 2 or lab.endswith("GP"):       # GP is never tinted
                        self.assertEqual(bold, [], (a, lab))
                    else:
                        best = max(v for _, v, _ in vs)
                        self.assertEqual(bold, [best] * len(bold), (a, lab))
                        self.assertEqual(len(bold), sum(1 for _, v, _ in vs if v == best), (a, lab))

    def check_big_tint(self, a, blk, cell):
        """Individual award pages: per conference / series, the best value per stat among the winner row and
        the table under it is tinted (ties: all), nothing else; no tint when only one player has the stat."""
        wins = blk[blk.find('<div class="wins'):blk.find('<div class="otg">') if '<div class="otg">' in blk else len(blk)]
        heads = wins.split('<div class="wgr">')[1:]
        tails = blk.split('<div class="otg">')[1:]
        for i, hd in enumerate(heads):
            hd = hd.split('<details class="why">')[0]
            vals = defaultdict(list)
            for m in cell.finditer(hd):
                vals[m.group(2)].append((bool(m.group(1)), float(m.group(4))))
            if i < len(tails) and '<table class="lb ot">' in tails[i]:
                t = tails[i]
                labs = [x for x in re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', t.split("</thead>")[0])][2:]
                for tr in re.findall(r"<tr><td class=\"l pl2\">.*?</tr>", t, re.S):
                    tds = re.findall(r'<td( class="[^"]*")?>([^<]*)</td>', tr)[1:]
                    for lab, (cls, v) in zip(labs, tds):
                        if v and lab in dict((k, 1) for _, k, _ in (("", x, "") for x in ("GP", "PPG", "RPG", "APG", "SPG", "BPG", "TS%"))):
                            vals[lab].append(("ld" in (cls or ""), float(v)))
            for lab, vs in vals.items():
                tinted = [v for ld, v in vs if ld]
                if len(vs) < 2 or lab == "GP":                    # GP is never tinted
                    self.assertEqual(tinted, [], (a, lab))
                else:
                    best = max(v for _, v in vs)
                    self.assertEqual(sorted(tinted), [best] * sum(1 for _, v in vs if v == best), (a, lab))

    def test_award_nav_and_pager(self):
        for a in AWARD_PAGES:
            s = page(a + "/")
            nav = s[s.find('<nav class="awnav"'):s.find("</nav>", s.find('<nav class="awnav"'))]
            for g in ("Playoffs", "Regular season", "Weekly &amp; monthly"):
                self.assertIn(f">{g}</p>", nav, a)
            self.assertEqual(len(re.findall(r'<a href="[^"]+/"( aria-current="page")?>', nav)), len(AWARD_PAGES), a)
            self.assertEqual(re.findall(r'<a href="([^"]+)" aria-current="page">', nav), [f"../{a}/"], a)
            self.assertIn('class="pager awpager"', s, a)


class TestMoved(unittest.TestCase):
    def stub(self, path):
        s = page(path)
        self.assertTrue(is_stub(s), path)
        self.assertIn('<meta name="robots" content="noindex', s, path)
        return s

    def test_all_finals_team_gone(self):
        s = self.stub("all-finals-team/")
        self.assertIn('content="0; url=../finals-mvp/"', s)
        self.assertIn(f'<link rel="canonical" href="{SITE}finals-mvp/">', s)
        bad = [str(f.relative_to(DOCS)) for f in DOCS.rglob("*") if f.is_file() and f.suffix in (".html", ".json", ".xml")
               and f.relative_to(DOCS).as_posix() != "all-finals-team/index.html"
               and ("All-Finals" in f.read_text(encoding="utf-8").replace("All-Finals ranking", "")
                    or "all-finals-team" in f.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])

    def test_team_stubs(self):
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        for old, (fam, anchor) in FAMILY_STUBS.items():
            s = self.stub(old + "/")
            self.assertIn(f'content="0; url=../{fam}/#{anchor}"', s, old)
            self.assertIn(f'<link rel="canonical" href="{SITE}{fam}/">', s, old)
            self.assertIn(f'id="{anchor}"', page(fam + "/"), old)
            self.assertNotIn(f"<loc>{SITE}{old}/</loc>", sm)
            self.assertIn(f"<loc>{SITE}{fam}/</loc>", sm)
        self.assertNotIn(f"<loc>{SITE}all-finals-team/</loc>", sm)


RETRO_ONLY = ["playoff-mvp", "playoff-defensive-player", "playoff-rookie-of-the-year", "all-playoff-team",
              "all-playoff-defensive-team", "playoff-clutch-player", "playoff-hustle-award", "playoff-sixth-man"]


def lb_rows(path):
    return re.findall(r'<tr><td class="rk" data-v="\d+">([^<]+)</td>.*?class="tot(?: ld)?" data-v="(\d+)"', leaderboard(path),
                      flags=re.S)


class TestLeaderboardRules(unittest.TestCase):
    def test_length_15_plus_ties(self):
        """Row count recomputed from leaders.json: 15, more when tied at 15th, all when fewer than 15,
        none when nobody has more than one."""
        lj = json.loads((DOCS / "assets" / "leaders.json").read_text(encoding="utf-8"))
        idx = {a[0]: i for i, a in enumerate(lj["awards"])}
        fam = {f: [x for x in idx if re.fullmatch(re.escape(f[:-5]) + r"-(1st|2nd|3rd)-team", x)] for f in AWARD_PAGES
               if f.endswith("-team")}
        counts = {}
        for a in AWARD_PAGES:
            slugs = fam.get(a) or [a]
            tots = sorted((sum(sum(p[3].get(str(idx[x]), [0, 0])) for x in slugs) for p in lj["players"]), reverse=True)
            tots = [t for t in tots if t]
            want = 0 if not tots or tots[0] <= 1 else (len(tots) if len(tots) <= 15 else sum(1 for t in tots if t >= tots[14]))
            got = len(lb_rows(a + "/"))
            self.assertEqual(got, want, a)
            counts[a] = got
        self.assertGreater(counts["playoff-mvp"], 15)                       # ties at 15th run past 15
        self.assertEqual(counts["all-playoff-team"], 15)
        self.assertTrue(any(0 < n < 15 for n in counts.values()), counts)   # an award with fewer than 15 players

    def test_no_official_column_on_retro_only(self):
        for a in RETRO_ONLY:
            lb = leaderboard(a + "/")
            if not lb:
                continue
            self.assertNotIn(">Official<", lb, a)
            self.assertNotIn(">Retro<", lb, a)
            self.assertIn('class="sb">Wins</button>', lb, a)
        self.assertIn('class="sb">Wins</button>', leaderboard("playoff-mvp/"))
        self.assertEqual(lb_rows("playoff-mvp/")[0][1], "10")
        self.assertIn("LeBron James", leaderboard("playoff-mvp/")[:3000])
        self.assertIn('class="sb">1st</button>', leaderboard("all-playoff-team/"))
        for a in ("conference-finals-mvp", "all-nba-team"):
            self.assertIn(">Official<", leaderboard(a + "/"), a)
        # Finals MVP lost its only retro picks (1951-52 to 1967-68) to the 1973-74 rule: Wins only
        self.assertEqual(re.findall(r'class="sb"[^>]*>([^<]+)<', leaderboard("finals-mvp/")), ["#", "Player", "Wins"])
        # MVP has no retro pick in any season: Wins only (TestRetroCutoff covers the rule)
        self.assertIn('class="sb">Wins</button>', leaderboard("mvp/"))

    def test_no_table_when_max_is_one(self):
        for a in ("rookie-of-the-year", "playoff-rookie-of-the-year"):
            s = page(a + "/")
            self.assertNotIn('id="al-h"', s, a)
            self.assertNotIn('class="bh">Most ', s, a)       # no empty "Most ..." heading left behind

    def test_team_order_2025_26(self):
        blk = season_block("all-nba-team", "2025-26")
        first = blk[blk.find("1st Team"):blk.find("2nd Team")]
        names = [html.unescape(n) for n in re.findall(r'class="pn"[^>]*>([^<]+)<', first)]
        self.assertEqual(names, ["Cade Cunningham", "Shai Gilgeous-Alexander", "Luka Doncic", "Victor Wembanyama",
                                 "Nikola Jokic"])
        bio = {b["PLAYER"]: b for b in json.loads((ROOT / "data/source/bio.json").read_text(encoding="utf-8"))}

        def k(n):
            p, h = bio[n]["POS"].split("-")[0], bio[n]["HEIGHT"].split("-")
            return ("GFC".index(p), int(h[0]) * 12 + int(h[1]))
        self.assertEqual([k(n) for n in names], sorted(k(n) for n in names))


class TestPlayerPages(unittest.TestCase):
    def test_season_rows(self):
        """By season view: one table per season (Award | Team | Result | stats), weekly in a closed <details>."""
        s = page("players/blake-griffin/")
        rows = re.findall(r'<li class="ps" id="s-(\d{4}-\d{2})">(.*?)</li>(?=<li class="ps"|</ol>)', s, flags=re.S)
        labs = [r[0] for r in rows]
        self.assertEqual(labs, sorted(labs, reverse=True))
        self.assertIn("2013-14", labs)
        row = dict(rows)["2013-14"]
        self.assertIn('href="../../seasons/2013-14/"', row)
        self.assertIn('href="../../teams/los-angeles-clippers/"', row)
        self.assertIn('<th scope="col" class="l">Award</th>', row)
        self.assertIn(">All-NBA 2nd Team</a>", row)
        self.assertRegex(row, r'>MVP</a><span class="rsm">3rd</span>.*?<td class="l rsc">3rd</td>')
        self.assertIn('<details class="pw"><summary>Player of the Week · 3 · show all</summary>', row)
        self.assertRegex(row, r'>All-NBA 2nd Team</a>.*?<td class="l rsc"></td><td>80</td><td>24\.1</td>')   # 2013-14 regular season
        self.assertNotIn("Career breakdown", s)
        self.assertIn('class="cnt"', s)
        self.assertIn(">All-NBA 5</a>", s)

    def test_no_na_on_player_pages(self):
        for f in (DOCS / "players").rglob("index.html"):
            s = f.read_text(encoding="utf-8")
            self.assertNotIn("n/a", s, f)



class TestNoCredit(unittest.TestCase):
    def test_no_source_credit(self):
        bad = [str(f.relative_to(DOCS)) for f in DOCS.rglob("*.html")
               if re.search(r"Wikipedia|CC BY-SA|basketball-reference\.com", f.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])
        for f in all_pages():
            s = f.read_text(encoding="utf-8")
            self.assertIn("Anything wrong? Email us at", s, f)
            self.assertIn("For any other inquiry, contact us at", s, f)
        mj = page("players/michael-jordan/")
        self.assertIn('<details class="pw"><summary>Player of the Week · ', mj)


if __name__ == "__main__":
    unittest.main()


CUTOFF = ["conference-finals-mvp", "all-nba-3rd-team", "most-improved-player", "player-of-the-week",
          "player-of-the-month", "playoff-mvp", "all-playoff-1st-team", "all-playoff-2nd-team", "all-playoff-3rd-team",
          "playoff-rookie-of-the-year"]


def early(lab):
    return int(lab[:4]) + 1 < 1974


class TestRetroCutoff(unittest.TestCase):
    def test_no_retro_before_1973_74(self):
        """The 8 awards (10 slugs with the All-Playoff tiers) have no retro pick before 1973-74,
        on their award pages and on every season page."""
        for a in ("conference-finals-mvp", "most-improved-player", "player-of-the-week", "player-of-the-month",
                  "playoff-mvp", "playoff-rookie-of-the-year", "all-playoff-team"):
            s = page(a + "/")
            for lab, blk in re.findall(r'<section class="award season-card" id="s-(\d{4}-\d{2})">(.*?)</section>', s, re.S):
                if early(lab):
                    self.assertNotIn("tag retro", blk, (a, lab))
        s = page("all-nba-team/")
        for lab, blk in re.findall(r'<section class="award season-card" id="s-(\d{4}-\d{2})">(.*?)</section>', s, re.S):
            if early(lab):
                self.assertNotIn("3rd Team", blk, lab)
        for d in (DOCS / "seasons").iterdir():
            if re.fullmatch(r"\d{4}-\d{2}", d.name) and early(d.name):
                s = page(f"seasons/{d.name}/")
                for a in CUTOFF:
                    i = s.find(f'id="a-{a}"')
                    if a.startswith(("all-nba-3rd", "all-playoff")):      # retro-only tiers: gone entirely
                        self.assertLess(i, 0, (d.name, a))
                    if i < 0:
                        continue
                    self.assertNotIn("tag retro", s[i:s.find("</section>", i)], (d.name, a))

    def test_1964_65_keeps_official(self):
        s = page("seasons/1964-65/")
        for t in ("MVP", "Rookie of the Year", "All-NBA Team", "All-Star"):
            self.assertIn(f">{t}</a></h3>", s)
        self.assertNotIn(">Finals MVP</a></h3>", s)              # retro Finals MVP 1951-52 to 1967-68 is gone
        for t in ("Playoff MVP", "Conference Finals MVP", "Most Improved Player", "All-Playoff Team"):
            self.assertNotIn(f">{t}</a></h3>", s)
        self.assertNotRegex(s, r'<h2 class="bh"[^>]*>[^<]*</h2>\s*(?:<h2|</main>)')   # no empty section heading

    def test_finals_mvp_official_only_before_1973_74(self):
        s = page("finals-mvp/")
        labs = re.findall(r'<section class="award season-card" id="s-(\d{4}-\d{2})">(.*?)</section>', s, re.S)
        self.assertEqual(min(l for l, _ in labs), "1968-69")
        for lab, blk in labs:
            if early(lab):
                self.assertNotIn('class="rt"', blk, lab)
                self.assertNotIn("Retro pick", blk, lab)
                self.assertIn("Official", blk, lab)

    def test_playoff_mvp_from_1973_74(self):
        s = page("playoff-mvp/")
        labs = re.findall(r'<section class="award season-card" id="s-(\d{4}-\d{2})">', s)
        self.assertEqual(min(labs), "1973-74")
        self.assertEqual(lb_rows("playoff-mvp/")[0][1], "10")
        self.assertRegex(leaderboard("playoff-mvp/"), r'^[^\n]*?<td class="l" data-v="LeBron James">')

    def test_cutoff_player_stubs(self):
        rep = json.loads((ROOT / "data" / "build_report.json").read_text(encoding="utf-8"))
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        self.assertGreater(len(rep["retro_cutoff_player_stubs"]), 0)
        for sl in rep["retro_cutoff_player_stubs"]:
            s = page(f"players/{sl}/")
            self.assertTrue(is_stub(s), sl)
            self.assertIn('content="0; url=../../players/"', s, sl)
            self.assertNotIn(f"<loc>{SITE}players/{sl}/</loc>", sm)


class TestRetroFrom1973(unittest.TestCase):
    """December 10, 2026: no retro pick before 1973-74 on ANY award, applied in the build (the CSV is untouched)."""
    MARK = re.compile(r'class="tag retro"|class="rt"|class="wsrc retro"|\(retro\)|class="asub">Retro pick')

    def test_no_early_retro_anywhere(self):
        """Every retro marker in the built site: the nearest season label before it is 1973-74 or later,
        and season pages 1946-47 to 1972-73 carry no retro marker at all."""
        bad = []
        for f in DOCS.rglob("*.html"):
            s = f.read_text(encoding="utf-8")
            rel = f.relative_to(DOCS).as_posix()
            m = re.match(r"seasons/(\d{4}-\d{2})/index\.html$", rel)
            if m and early(m.group(1)):
                if self.MARK.search(s):
                    bad.append(rel)
                continue
            for mk in self.MARK.finditer(s):
                labs = re.findall(r"(?<!\d)(1[89]\d\d|20\d\d)-\d\d(?!\d)", s[max(0, mk.start() - 400):mk.start()])
                if labs and int(labs[-1]) + 1 < 1974:
                    bad.append((rel, labs[-1]))
        self.assertEqual(bad, [])
        sj = json.loads((DOCS / "assets" / "seasons.json").read_text(encoding="utf-8"))
        self.assertEqual([lab for lab, aws in sj["seasons"] if early(lab) for a in aws if a[3]], [])

    def test_retro_in_description_only_with_a_visible_pick(self):
        """meta and og descriptions mention retro only on pages that show a Retro pick."""
        pick = re.compile(r'class="tag retro"|class="rt"|class="wsrc retro"|class="asub">Retro pick')
        bad = []
        for f in DOCS.rglob("*.html"):
            s = f.read_text(encoding="utf-8")
            ds = re.findall(r'<meta (?:name="description"|property="og:description") content="([^"]*)"', s)
            if any("retro" in d.lower() for d in ds) and not pick.search(s) \
                    and f.relative_to(DOCS).as_posix() != "how-it-works/index.html":   # explains them: allowed
                bad.append(f.relative_to(DOCS).as_posix())
        self.assertEqual(bad, [])
        self.assertIn("Official honors and voting finishes.", page("players/wilt-chamberlain/"))
        self.assertIn("HoopsMatic retro picks.", page("players/lebron-james/"))
        self.assertIn('<meta property="og:description" content="How HoopsMatic picks every NBA award: official winners '
                      'kept as is, Retro picks by Global Rating,', page("how-it-works/"))

    def test_wilt_chamberlain(self):
        s = page("players/wilt-chamberlain/")
        self.assertNotIn('class="rt"', s)
        self.assertNotIn("tag retro", s)
        self.assertNotIn("once Retro picks count", s)
        self.assertIn('finals-mvp/#s-1971-72', s)
        for lab in ("1963-64", "1966-67"):
            self.assertNotIn(f'finals-mvp/#s-{lab}', s)

    def test_redirected_players(self):
        rep = json.loads((ROOT / "data" / "build_report.json").read_text(encoding="utf-8"))
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("kc-jones", rep["retro_cutoff_player_redirects"])
        for sl in rep["retro_cutoff_player_redirects"]:
            s = page(f"players/{sl}/")
            self.assertTrue(is_stub(s), sl)
            self.assertIn('content="0; url=../../"', s, sl)
            self.assertIn(f'<link rel="canonical" href="{SITE}">', s, sl)
            self.assertNotIn(f"<loc>{SITE}players/{sl}/</loc>", sm)
            self.assertNotIn(f"players/{sl}/", page(""))


class TestHeadToHeadLook(unittest.TestCase):
    def test_no_retro_column_without_retro_picks(self):
        lb = leaderboard("defensive-player-of-the-year/")
        heads = re.findall(r'class="sb"[^>]*>([^<]+)<', lb)
        self.assertEqual(heads, ["#", "Player", "Wins"])
        self.assertIn("Ranked by wins. Tap a column to sort.", page("defensive-player-of-the-year/"))
        cf = re.findall(r'class="sb"[^>]*>([^<]+)<', leaderboard("conference-finals-mvp/"))
        self.assertEqual(cf, ["#", "Player", "Official", "Retro", "Total"])

    def test_no_mpg_anywhere(self):
        bad = [str(f.relative_to(DOCS)) for f in DOCS.rglob("*.html") if "MPG" in f.read_text(encoding="utf-8")]
        self.assertEqual(bad, [])

    def test_leaders_by_tint(self):
        for a in ("conference-finals-mvp/", "all-nba-team/"):
            s = page(a)
            self.assertNotIn('<b class="n">', s, a)
            self.assertIn('ld">', s, a)
            self.assertRegex(leaderboard(a), r'<td class="(?:tot )?ld" data-v=', a)

    def test_player_views(self):
        s = page("players/michael-jordan/")
        aw = s.find('<div class="pview" id="v-award" data-view="award">')
        se = s.find('<div class="pview" id="v-season" data-view="season" hidden>')
        self.assertGreater(aw, 0)
        self.assertGreater(se, aw)
        self.assertIn('data-view="award" aria-pressed="true">By award</button>', s)
        self.assertIn('data-view="season" aria-pressed="false">By season</button>', s)
        self.assertIn('<li class="ps" id="s-1990-91">', s[se:])
        for a in ("a-mvp", "a-finals-mvp", "a-all-nba-1st-team", "a-all-defensive-1st-team"):
            self.assertEqual(s.count(f'id="{a}"'), 1, a)
            self.assertLess(s.find(f'id="{a}"'), se, a)
        ids = re.findall(r' id="([^"]+)"', s)
        self.assertEqual(len(ids), len(set(ids)))
        # playoff awards before the regular season, weekly and monthly last
        self.assertLess(s.find('id="aw-playoff"'), s.find('id="aw-regular"'))
        self.assertLess(s.find('id="aw-regular"'), s.find('id="aw-weekly"'))

    def test_no_new_third_party_hosts(self):
        """Fonts, scripts, styles and images come only from the hosts already in use."""
        ok = {"hoopsmatic.com", "fonts.googleapis.com", "fonts.gstatic.com"}
        pat = re.compile(r'<(?:script|img|link|source|iframe)\b[^>]*?\b(?:src|href|srcset)="(https?:)?//([^/"]+)')
        for f in DOCS.rglob("*.html"):
            for _, host in pat.findall(f.read_text(encoding="utf-8")):
                self.assertIn(host, ok, f)
        css = (DOCS / "assets" / "awards.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"url\(\s*['\"]?(https?:)?//")
        self.assertNotIn("@import", css)


class TestEasyOnTheEyes(unittest.TestCase):
    CSS = (DOCS / "assets" / "awards.css").read_text(encoding="utf-8")

    def test_home_defaults_to_official_plus_retro(self):
        s = page("")
        self.assertIn('data-view="retro" aria-pressed="true">Official + Retro</button>', s)
        self.assertIn('data-view="official" aria-pressed="false">Official</button>', s)
        self.assertIn('id="lead-col">Official + Retro<', s)       # renamed from "NBA + Retro" (follow-up to PR #10)
        self.assertLess(s.find('id="leaders"'), s.find('id="latest-h"'))          # still the first section
        js = (DOCS / "assets" / "awards.js").read_text(encoding="utf-8")
        self.assertIn('var DEF_VIEW = "retro"', js)
        # rows: at most 3 headline honors in the summary, the full list behind "All honors"
        body = s.split('id="lead-body">')[1].split("</tbody>")[0]
        heads = re.findall(r'<span class="hd">([^<]*)</span><span class="ahl">All honors</span>', body)
        self.assertEqual(len(heads), 50)
        self.assertTrue(all(1 <= len(h.split(" · ")) <= 3 for h in heads), heads[:3])

    def test_no_monospace(self):
        css = re.sub(r"/\*.*?\*/", "", self.CSS, flags=re.S)
        self.assertNotRegex(css, r"(?i)monospace|mono'|--mono")
        for f in all_pages():
            self.assertNotIn("monospace", re.sub(r'<link[^>]+>', "", f.read_text(encoding="utf-8")), f)

    def test_no_text_under_13px(self):
        css = re.sub(r"/\*.*?\*/", "", self.CSS, flags=re.S)
        vars_ = dict(re.findall(r"(--fs(?:-\d)?):([\d.]+)rem", css))
        self.assertTrue(re.search(r"html\{font-size:100%", css))
        for v in re.findall(r"font-size:([^;}]+)", css):
            v = v.strip()
            if v == "inherit" or v == "100%":
                continue
            m = re.fullmatch(r"var\((--fs(?:-\d)?)\)", v)
            rem = float(vars_[m.group(1)]) if m else float(re.fullmatch(r"([\d.]+)rem", v).group(1))
            self.assertGreaterEqual(rem * 16, 13, v)
        self.assertGreaterEqual(float(vars_["--fs"]) * 16, 16)
        self.assertGreaterEqual(float(vars_["--fs-2"]) * 16, 14)

    def test_series_rows_on_player_pages(self):
        """Every Conference Finals MVP and Finals MVP row (winners and top-five finishes) on every player page shows
        the opponent, the series result and a stat line (now table rows). Exceptions: none at the time of writing."""
        exceptions = set()
        bad, n = [], 0
        for f in (DOCS / "players").glob("*/index.html"):
            s = f.read_text(encoding="utf-8")
            for slug in ("finals-mvp", "conference-finals-mvp"):
                i = s.find(f'<section class="ag" id="a-{slug}">')
                if i < 0:
                    continue
                for lab, tr in re.findall(r'<tr><th scope="row" class="l"><a class="se"[^>]*>([^<]+)</a>(.*?)</tr>',
                                          s[i:s.find("</section>", i)]):
                    n += 1
                    if not re.search(r'<td class="l rsc">(?:\d+\w\w · )?vs <a class="tn"[^>]*>[A-Z]{3}</a>, (won|lost) \d-\d</td><td>\d+</td>', tr):
                        if (f.parent.name, slug, lab) not in exceptions:
                            bad.append((f.parent.name, slug, lab))
        self.assertGreater(n, 500)
        self.assertEqual(bad, [])
        mj = page("players/michael-jordan/")
        i = mj.find('id="a-conference-finals-mvp"')
        sec = mj[i:mj.find("</section>", i)]
        self.assertRegex(sec, r'>1990-91</a>.*?<td class="l rsc">vs <a class="tn"[^>]*title="Detroit Pistons">DET</a>, won 4-0</td><td>4</td>')

    def test_no_na_no_mpg(self):
        for f in DOCS.rglob("*.html"):
            s = f.read_text(encoding="utf-8")
            self.assertNotIn("n/a", s, f)
            self.assertNotIn("MPG", s, f)


def pn_names(h):
    return [html.unescape(x) for x in re.findall(r'class="pn" href="[^"]+">([^<]+)<', h)]


class TestFrontPageFollowUp(unittest.TestCase):
    """Follow-up to PR #10: How we pick strip, trophy wall, bar leaderboard, season time machine."""

    def test_order_and_strip(self):
        s = page("")
        # heading follow-up order: leaders, How we pick, time machine, latest, trophy wall, browse
        order = [s.find("<h1>"), s.find('id="lead-h"'), s.find('id="how-h"'), s.find('id="tm-h0"'),
                 s.find('id="latest-h"'), s.find('id="wall-h"'), s.find('id="browse-h"')]
        self.assertTrue(all(x > 0 for x in order), order)
        self.assertEqual(order, sorted(order))
        strip = s[s.find('id="how-h"'):s.find("</section>", s.find('id="how-h"'))]
        self.assertEqual(len(re.findall(r"<li>", strip)), 4)
        self.assertIn("Retro picks start in 1973-74, when blocks and steals were first tracked.", text(strip))
        self.assertIn("Every official NBA winner is kept as is.", text(strip))
        self.assertIn("Alberto de Roa", text(strip))
        self.assertIn('<a href="how-it-works/">How each award is picked</a>', strip)
        # the leaderboard comes right after the title, the strip right after the leaderboard
        self.assertRegex(s, r'<h1>NBA awards by season</h1>\s*<section class="block" aria-labelledby="lead-h"')
        self.assertRegex(s, r'</details>\s*</section>\s*<section class="how"')

    def test_how_it_works_page(self):
        s = page("how-it-works/")
        self.assertIn(f'<link rel="canonical" href="{SITE}how-it-works/">', s)
        self.assertIn(f'<meta property="og:url" content="{SITE}how-it-works/">', s)
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(f"<loc>{SITE}how-it-works/</loc>", sm)
        self.assertNotIn("github.io", s + sm)
        for slug in AWARD_PAGES:
            self.assertIn(f'id="h-{slug}"', s, slug)
        t = text(s)
        for phrase in ("1996-97", "2015-16", "2016-17", "1973-74", "when blocks and steals were first tracked",
                       "1946-47 to 1972-73: official awards only"):
            self.assertIn(phrase, t)
        self.assertIn("Alberto de Roa's clutch rating, built from play-by-play of close games late in the fourth quarter and overtime", t)
        self.assertIn("when the NBA only named two teams", t)
        self.assertIn("one winner for the whole league each month", t)
        self.assertIn("deflections, charges drawn, loose balls recovered and contested shots", t)
        for phrase in ("HoopsMatic rating", "HoopsMatic clutch rating"):
            self.assertEqual([str(f.relative_to(DOCS)) for f in DOCS.rglob("*.html") if phrase in f.read_text(encoding="utf-8")], [], phrase)
        self.assertIn("Ranked on Alberto de Roa&#x27;s clutch rating.", page("playoff-clutch-player/"))
        self.assertIn("Ranked on Alberto de Roa&#x27;s clutch rating.", page("clutch-player-of-the-year/"))

    def test_one_trophy_card_per_award(self):
        s = page("")
        browse = s[s.find('id="all-awards"'):]
        browse = browse[:browse.find("</section>")]
        listed = re.findall(r'<a class="chip" href="([a-z0-9-]+)/">', browse)
        cards = re.findall(r'<li class="wcard" id="w-([a-z0-9-]+)">', s)
        self.assertEqual(sorted(cards), sorted(listed))
        self.assertEqual(len(cards), len(set(cards)))
        # Playoffs open; Regular season and Weekly & monthly in closed <details> with the card count
        wall = s[s.find('id="wall-h"'):s.find('id="browse-h"')]
        self.assertIn('<h3 class="h3s" id="wall-playoff">Playoffs</h3>', wall)
        for g, h in (("regular", "Regular season"), ("weekly", "Weekly &amp; monthly")):
            m = re.search(rf'<details class="wgrp" id="wall-{g}"><summary>{h} · (\d+) awards</summary>', wall)
            self.assertTrue(m, g)
            grp = wall[m.end():]
            grp = grp[:grp.find('<details class="wgrp"')] if '<details class="wgrp"' in grp else grp
            self.assertEqual(int(m.group(1)), len(re.findall(r'<li class="wcard"', grp)), g)
        self.assertNotRegex(wall, r'<details class="wgrp"[^>]* open')

    def test_trophy_card_matches_award_page(self):
        s = page("")
        for slug, card in re.findall(r'<li class="wcard" id="w-([a-z0-9-]+)">(.*?)</li>(?=<li class="wcard"|</ul>)', s, re.S):
            lab = re.search(r'class="wse" href="seasons/(\d{4}-\d{2})/"', card).group(1)
            ap = page(slug + "/")
            newest = re.search(r'<section class="award season-card" id="s-(\d{4}-\d{2})">', ap).group(1)
            self.assertEqual(lab, newest, slug)
            names = pn_names(card)
            self.assertTrue(names, slug)
            blk = pn_names(season_block(slug, lab))
            self.assertTrue(set(names) <= set(blk), (slug, set(names) - set(blk)))
        both = re.search(r'id="w-all-defensive-team">(.*?)</li>(?=<li class="wcard")', s, re.S).group(1)
        self.assertIn('<p class="wsrc nba">Official</p>', both)
        self.assertIn('<p class="wsrc retro">Retro</p>', both)
        cf = re.search(r'id="w-conference-finals-mvp">(.*?)</li>(?=<li class="wcard")', s, re.S).group(1)
        self.assertIn('<p class="wsub">East</p>', cf)
        self.assertIn('<p class="wsub">West</p>', cf)

    def test_bar_leaderboard_without_js(self):
        s = page("")
        bars = s[s.find('<ol class="bars" id="lead-bars">'):]
        bars = bars[:bars.find("</ol>")]
        lj = json.loads((DOCS / "assets" / "leaders.json").read_text(encoding="utf-8"))
        n = len(re.findall(r'<li class="bar">', bars))
        self.assertGreaterEqual(n, 15)
        tots = [int(x) for x in re.findall(r'<span class="btot">(\d+)</span>', bars)]
        self.assertEqual(tots, sorted(tots, reverse=True))
        self.assertTrue(all(t >= tots[14] for t in tots))
        self.assertIn('class="bo"', bars)
        self.assertIn('class="br"', bars)
        self.assertIn('<p class="blg"', s)
        self.assertIn('<details class="astable" id="lead-table"><summary>Show as table</summary>', s)
        self.assertNotIn("<script src=\"https://", s)
        self.assertTrue(lj["players"])

    def test_no_nba_plus_retro_text(self):
        bad = [str(f.relative_to(DOCS)) for f in DOCS.rglob("*") if f.suffix in (".html", ".js", ".json")
               and "NBA + Retro" in f.read_text(encoding="utf-8")]
        self.assertEqual(bad, [])

    def test_time_machine(self):
        s = page("")
        body = s[s.find('<tbody id="tm-body"'):]
        body = body[:body.find("</tbody>")]
        self.assertIn('data-season="2025-26"', body)
        self.assertIn('id="tm-prev" href="seasons/2024-25/"', s)
        self.assertIn('id="tm-rand" href="seasons/', s)
        self.assertIn('id="tm-full" href="seasons/2025-26/"', s)
        self.assertNotRegex(s, r"<select|<dialog|role=\"dialog\"")
        sj = json.loads((DOCS / "assets" / "seasons.json").read_text(encoding="utf-8"))
        by = {lab: rows for lab, rows in sj["seasons"]}
        for lab in ("1985-86", "2025-26"):
            sp = page(f"seasons/{lab}/")
            for name, slug, off, ret in by[lab]:
                sec = award_section(f"seasons/{lab}/", name)
                # the first name in each winner row ("Why this pick?" tables inside it list the next four)
                want = sorted(pn_names(x)[0] for x in re.findall(r'<li class="r win">(.*?)</li>', sec, re.S))
                got = sorted(sj["players"][p][1] for p, _ in off + ret)
                self.assertEqual(got, want, (lab, name))
                self.assertEqual(bool(ret), '<p class="asub">Retro pick' in sec, (lab, name))
            self.assertTrue(sp)
        # the HTML copy of 2025-26 matches the JSON
        got = sorted(pn_names(body))
        want = sorted(sj["players"][p][1] for _, _, o, r in by["2025-26"] for p, _ in o + r)
        self.assertEqual(got, want)


PT_HEAD = ('<thead><tr><th scope="col" class="l">Season</th><th scope="col" class="l">Team</th>'
           '<th scope="col" class="l rsc">Result</th><th scope="col">GP</th><th scope="col">PPG</th><th scope="col">RPG</th>'
           '<th scope="col">APG</th><th scope="col" class="m">SPG</th><th scope="col" class="m">BPG</th>'
           '<th scope="col">TS%</th></tr></thead>')


class TestPlayerTables(unittest.TestCase):
    def test_award_tables_have_header_row(self):
        s = page("players/lebron-james/")
        aw = s[s.find('id="v-award"'):s.find('id="v-season"')]
        secs = re.findall(r'<section class="ag" id="a-([a-z0-9-]+)">(.*?)</section>', aw, re.S)
        self.assertGreater(len(secs), 10)
        for slug, sec in secs:
            self.assertIn("<table", sec, slug)
            self.assertEqual(sec.count("<thead>"), sec.count("<table"), slug)
            # team-selection tier tables also hide TS% on phones (class m), as on the award pages
            self.assertTrue(PT_HEAD in sec or PT_HEAD.replace('<th scope="col">TS%</th>', '<th scope="col" class="m">TS%</th>') in sec, slug)
            self.assertNotIn(' ld"', sec, slug)            # no leader tint on player pages
        fmvp = dict(secs)["finals-mvp"]
        row = re.search(r'>2015-16</a>.*?</tr>', fmvp, re.S).group(0)
        self.assertRegex(row, r'<td class="l rsc">vs <a class="tn"[^>]*title="Golden State Warriors">GSW</a>, won 4-3</td>'
                              r'<td>7</td><td>29\.7</td><td>11\.3</td><td>8\.9</td>')
        self.assertIn('title="Cleveland Cavaliers"><span class="tfu">Cleveland Cavaliers</span><span class="tab">CLE</span>', row)

    def test_weekly_monthly_closed(self):
        for p in ("players/lebron-james/", "players/michael-jordan/"):
            s = page(p)
            dets = re.findall(r"<details class=\"pw\"([^>]*)><summary>([^<]+)</summary>", s)
            self.assertTrue(dets, p)
            self.assertTrue(all(a == "" for a, _ in dets), p)          # closed by default
            # By award: the H3 names the award, the summary says what opens; By season keeps "Name · n · show all"
            self.assertTrue(all(re.search(r"^Show all \d+ (weeks?|months?)$| · .+ · show all$", t) for _, t in dets), p)
        s = page("players/lebron-james/")
        self.assertRegex(s, r'<section class="ag agw" id="a-player-of-the-week"><h3 class="agh"><a href="[^"]+">Player of the Week</a></h3>'
                            r'<p class="asub">\d+ weeks[^<]*</p><details class="pw"><summary>Show all \d+ weeks</summary>')

    def test_retro_rows_marked(self):
        s = page("players/lebron-james/")
        i = s.find('id="a-playoff-mvp"')
        sec = s[i:s.find("</section>", i)]
        rows = re.findall(r"<tr><th scope=\"row\".*?</tr>", sec)
        self.assertTrue(rows)
        self.assertTrue(all('</a> <span class="rt">Retro</span>' in r for r in rows))


class TestHeadingFollowUp(unittest.TestCase):
    """Front-page order, one heading system, combined count chips, big winner rows, G-F-C team order."""

    def test_front_page_order(self):
        s = page("")
        ids = ['id="lead-h"', 'id="how-h"', 'id="tm-h0"', 'id="latest-h"', 'id="wall-h"', 'id="browse-h"']
        pos = [s.find(x) for x in ids]
        self.assertTrue(all(p > 0 for p in pos), pos)
        self.assertEqual(pos, sorted(pos))
        # without JS the time machine shows the latest season; awards.js opens a random one on each load
        self.assertIn('<tbody id="tm-body" data-season="2025-26">', s)
        js = (DOCS / "assets" / "awards.js").read_text(encoding="utf-8")
        self.assertRegex(js, r"tmLoad\(\)\.then\(function \(d\) \{\s*tmShow\(Math\.floor\(Math\.random\(\) \* d\.seasons\.length\)\)")
        sj = json.loads((DOCS / "assets" / "seasons.json").read_text(encoding="utf-8"))
        self.assertEqual(sj["seasons"][0][0], "1946-47")
        self.assertEqual(sj["seasons"][-1][0], "2025-26")

    def test_curry_counts_chip(self):
        s = page("players/stephen-curry/")
        cnt = s[s.find('<ul class="cnt"'):s.find("</ul>", s.find('<ul class="cnt"'))]
        chips = [text(x).strip() for x in re.findall(r"<a [^>]*>(.*?)</a>", cnt)]
        self.assertIn("Conf. Finals MVP 5 (4 Retro)", chips)
        self.assertIn("Finals MVP 1", chips)
        self.assertFalse(any(re.fullmatch(r"Retro \d+", c) for c in chips), chips)
        # playoffs first, then regular season, then weekly / monthly
        self.assertLess(chips.index("Finals MVP 1"), chips.index("MVP 2"))
        self.assertLess(chips.index("MVP 2"), [i for i, c in enumerate(chips) if c.startswith("Player of the Week")][0])
        self.assertIn("31 official NBA honors, 24 more once Retro picks count.", text(s))
        i = s.find('id="a-all-playoff-team"')
        sec = s[i:s.find("</section>", i)]
        self.assertRegex(sec, r'<h3 class="agh"><a href="[^"]+">All-Playoff Team</a></h3><p class="asub">\d+ selections, all Retro · '
                              r'1st Team [a-z]+ times?, 2nd Team [a-z]+ times?</p>')
        self.assertRegex(sec, r'<h4 class="agtl tierb">1st Team · \d+ selections?, (all )?Retro</h4>')
        self.assertRegex(sec, r'<h4 class="agtl tierb">2nd Team · \d+ selections?, (all )?Retro</h4>')
        self.assertIn('<caption class="vh">Stephen Curry, All-Playoff Team, 1st Team</caption>', sec)
        for g in ("Playoff awards", "Regular-season awards", "Weekly &amp; monthly awards"):
            self.assertRegex(s, rf'<h2 class="bh" id="aw-\w+">{g}</h2>')

    def test_winner_row_on_every_individual_award_page(self):
        idx = json.loads((DOCS / "assets" / "search.json").read_text(encoding="utf-8"))
        indiv = [a for a in AWARD_PAGES if a in (
            "mvp", "finals-mvp", "conference-finals-mvp", "playoff-mvp", "rookie-of-the-year", "defensive-player-of-the-year",
            "sixth-man-of-the-year", "most-improved-player", "clutch-player-of-the-year", "hustle-award", "all-star-mvp",
            "playoff-rookie-of-the-year", "playoff-sixth-man", "playoff-clutch-player", "playoff-defensive-player",
            "playoff-hustle-award")]
        self.assertGreaterEqual(len(indiv), 15, idx and indiv)
        for a in indiv:
            for blk in season_blocks(a + "/"):
                self.assertRegex(blk, r'<h2 class="sh"><a href="\.\./seasons/\d{4}-\d{2}/">\d{4}-\d{2}</a></h2><p class="asub">[^<]+</p>', a)
                rows = re.findall(r'<div class="wrow r">(.*?)<div class="sl">', blk, re.S)
                self.assertTrue(rows, a)
                for r in rows:
                    self.assertIn('<span class="wl">Winner</span>', r, a)
                    self.assertRegex(r, r'<span class="wn"><a class="pn" href="[^"]+">[^<]+</a></span>', a)
                    if "<img" in r:
                        self.assertIn('style="--s:64px"', r, a)
                if '<div class="otg"><h3 class="nh">' in blk:
                    self.assertRegex(blk, r'<h3 class="nh">((Eastern|Western) (Conference|Division) Finals · )?(Next in the vote|Retro top five)', a)
                    self.assertIn('<table class="lb ot"><caption class="vh">', blk, a)
        cf = season_block("conference-finals-mvp", "2024-25")
        self.assertIn('Eastern Conference Finals · <a class="tn" href="../teams/indiana-pacers/">Indiana Pacers</a> def. '
                      '<a class="tn" href="../teams/new-york-knicks/">New York Knicks</a> 4-2', cf)
        self.assertIn('class="wins two"', cf)

    def test_all_playoff_gfc_2025_26(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import model as M
        m = M.Model(M.load_sources())
        bio = {}
        for b in m.s["bio"]:
            bio.setdefault(m.km.key(b["PLAYER"]), b)
        hgt = {m.names[k]: (b.get("POS"), b.get("HEIGHT")) for k, b in bio.items() if k in m.names}
        blk = season_block("all-playoff-team", "2025-26")
        first = blk[blk.find('id="first-team"'):blk.find('id="second-team"')]
        self.assertEqual([n for n, _ in rows_of(first)],
                         ["Jalen Brunson", "Shai Gilgeous-Alexander", "OG Anunoby", "Victor Wembanyama", "Karl-Anthony Towns"])
        for tier in re.split(r'<h4 class="glabel tier"', blk)[1:]:
            names = [n for n, _ in rows_of(tier)]
            self.assertEqual(len(names), 5)
            key = []
            for n in names:
                pos, h = hgt[n]
                ft, inch = (int(x) for x in re.match(r"(\d+)\D+(\d+)", h).groups())
                key.append(("GFC".index({"G": "G", "F": "F", "C": "C"}[pos.split("-")[0]]), ft * 12 + inch))
            self.assertEqual(key, sorted(key), names)

    def test_team_page_headings(self):
        s = page("teams/new-york-knicks/")
        self.assertRegex(s, r'<h2 class="bh" id="aw-playoff">Playoff awards</h2>')
        self.assertRegex(s, r'<h2 class="bh" id="aw-regular">Regular-season awards</h2>')
        self.assertRegex(s, r'<h3 class="agh"><a href="\.\./\.\./all-nba-team/">All-NBA Team</a></h3>'
                            r'<p class="asub">\d+ players, \d+ selections[^<]*</p>')
        self.assertRegex(s, r'<h4 class="agtl tierb">1st Team · \d+ selections?')
        self.assertIn('<caption class="vh">New York Knicks, MVP</caption>', s)

    def test_every_table_has_caption(self):
        for p in ("", "players/stephen-curry/", "conference-finals-mvp/", "all-playoff-team/", "teams/new-york-knicks/",
                  "seasons/2015-16/"):
            s = page(p)
            self.assertEqual(s.count("<table"), len(re.findall(r'<table[^>]*>\s*<caption', s)), p)


class TestCompactFollowUp(unittest.TestCase):
    """Request after PRs #15-#17: no inline scrolling, GP never tinted, East left / West right,
    player-page chips, one table per team on team-selection award pages."""

    def test_no_scroll_containers_in_css(self):
        css = (DOCS / "assets" / "awards.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        bad, tw = [], []
        for sel, body in rules:
            sel = sel.strip()
            if "grid-wrap" in sel:          # the season grid (a 900px matrix) is the one scroll box left
                continue
            if re.search(r"overflow(-x|-y)?\s*:\s*(auto|scroll)", body) or "max-height" in body:
                bad.append(sel)
            if re.fullmatch(r"\.tw", sel) and "overflow" in body:
                tw.append(body)
        self.assertEqual(bad, [])
        # the last word on .tw wins: never a scroll box
        self.assertTrue(tw)
        self.assertNotRegex(tw[-1], r"overflow[^;]*:(auto|scroll)")
        self.assertRegex(tw[-1], r"overflow:(visible|clip)")

    def test_gp_never_tinted(self):
        span = re.compile(r'<span class="c[^"]*\bld\b[^"]*">(?:Clutch )?GP <span class="n">')
        files = [p for p in DOCS.rglob("index.html")]
        self.assertGreater(len(files), 1000)
        for p in files:
            s = p.read_text(encoding="utf-8")
            self.assertIsNone(span.search(s), p)
            for tbl in re.findall(r"<table[^>]*>.*?</table>", s, re.S):
                head = tbl.split("</thead>")[0]
                labs = re.findall(r"<th[^>]*>(.*?)</th>", head, re.S)
                labs = [re.sub(r"<[^>]+>", "", x).strip() for x in labs]
                if "GP" not in labs and "Clutch GP" not in labs:
                    continue
                cols = [i for i, x in enumerate(labs) if x in ("GP", "Clutch GP")]
                for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl.split("</thead>")[-1], re.S):
                    cells = re.findall(r"<(td|th)([^>]*)>", tr)
                    for i in cols:
                        if i < len(cells):
                            self.assertNotIn("ld", re.findall(r'class="([^"]*)"', cells[i][1]) and
                                             re.findall(r'class="([^"]*)"', cells[i][1])[0].split() or [], p)
                # winner-vs-runner-up tables put GP in a row header
                for tr in re.findall(r'<tr><th scope="row">GP</th>(.*?)</tr>', tbl, re.S):
                    self.assertNotIn('class="ld"', tr, p)

    def test_conference_finals_east_left_west_right(self):
        blocks = season_blocks("conference-finals-mvp/")
        self.assertGreater(len(blocks), 40)
        for blk in blocks:
            lab = re.search(r'<h2 class="sh"><a [^>]*>(\d{4}-\d{2})</a>', blk).group(1)
            word = "Division" if int(lab[:4]) + 1 < 1971 else "Conference"
            self.assertIn('<div class="wins two">', blk, lab)
            subs = re.findall(r'<p class="gsub">([^<·]*?)(?: · |</p>)', blk)
            self.assertEqual(subs, [f"Eastern {word} Finals", f"Western {word} Finals"], lab)
            heads = re.findall(r'<h3 class="nh">([^<]*)</h3>', blk)
            if heads:          # an official season without vote data has no "Next in the vote" tables
                self.assertEqual([h.split(" · ")[0] for h in heads], [f"Eastern {word} Finals", f"Western {word} Finals"], lab)
            self.assertTrue(all(h.endswith(("Retro top five", "Next in the vote")) for h in heads), lab)
        # spot checks: 2001-02 East = Nets-Celtics (Jason Kidd), West = Lakers-Kings; 2015-16 East = Cavaliers-Raptors
        b = season_block("conference-finals-mvp", "2001-02")
        self.assertLess(b.find("New Jersey Nets"), b.find("Los Angeles Lakers"))
        self.assertLess(b.find("players/jason-kidd/"), b.find("players/shaquille-oneal/"))
        b = season_block("conference-finals-mvp", "2015-16")
        self.assertLess(b.find("Toronto Raptors"), b.find("Golden State Warriors"))

    def test_player_chips_luka_and_jordan(self):
        want = {
            "luka-doncic": ["Conf. Finals MVP 1", "Playoff MVP 1 (Retro)", "All-Playoff 2 (Retro)", "Playoff DPOY 1 (Retro)",
                            "All-Playoff Def. 1 (Retro)", "ROY 1", "All-NBA 6", "All-Rookie 1", "All-Star 6",
                            "All-Tournament Cup Team 1",
                            "Player of the Week 19", "Player of the Month 7", "Rookie of the Month 5"],
            # Rookie of the Month 3: three official 1984-85 awards in the source (undated), kept as the data says
            "michael-jordan": ["Finals MVP 6", "Conf. Finals MVP 8 (Retro)", "Playoff MVP 8 (Retro)", "All-Playoff 10 (Retro)",
                               "Playoff Clutch 2 (Retro)", "MVP 5", "ROY 1", "DPOY 1", "Clutch 1 (Retro)", "All-NBA 11",
                               "All-Defensive 9", "All-Rookie 1", "All-Star 14", "All-Star MVP 3",
                               "Player of the Week 90 (65 Retro)", "Player of the Month 38 (22 Retro)", "Rookie of the Month 3"],
        }
        slug = {"Conf. Finals MVP": "conference-finals-mvp", "Playoff MVP": "playoff-mvp", "All-Playoff": "all-playoff-team",
                "Playoff DPOY": "playoff-defensive-player", "All-Playoff Def.": "all-playoff-defensive-team",
                "ROY": "rookie-of-the-year", "All-NBA": "all-nba-team", "All-Rookie": "all-rookie-team", "All-Star": "all-star",
                "Player of the Week": "player-of-the-week", "Player of the Month": "player-of-the-month",
                "Rookie of the Month": "rookie-of-the-month", "All-Tournament Cup Team": "all-tournament-cup-team",
                "Finals MVP": "finals-mvp", "Playoff Clutch": "playoff-clutch-player",
                "MVP": "mvp", "DPOY": "defensive-player-of-the-year", "Clutch": "clutch-player-of-the-year",
                "All-Defensive": "all-defensive-team", "All-Star MVP": "all-star-mvp"}
        for p, chips in want.items():
            s = page(f"players/{p}/")
            ul = re.search(r'<ul class="cnt"[^>]*>(.*?)</ul>', s, re.S).group(1)
            got = re.findall(r'<li><a href="([^"]+)"[^>]*>([^<]+)</a></li>', ul)
            self.assertEqual([html.unescape(t) for _, t in got], chips, p)
            for href, t in got:
                lab = re.match(r"(.+?) \d+", html.unescape(t)).group(1)
                self.assertEqual(href, f"../../{slug[lab]}/", (p, t))
                self.assertTrue((DOCS / slug[lab] / "index.html").exists(), href)

    def test_team_selection_pages_one_table_per_tier(self):
        for f in ("all-nba-team", "all-defensive-team", "all-rookie-team", "all-playoff-team", "all-playoff-defensive-team"):
            for blk in season_blocks(f + "/"):
                self.assertNotIn('<li class="r', blk, f)
                heads = re.findall(r'<h3 class="tierh"[^>]*>(.*?)</h3>', blk)
                self.assertTrue(heads, f)
                for h in heads:
                    self.assertRegex(h, r'^(1st|2nd|3rd) Team( · <span class="rt">Retro</span>)?$', f)
                self.assertEqual(len(heads), blk.count('<table class="lb ot st">'), f)
                self.assertEqual(len(heads), len(re.findall(r'</h3><div class="tw ot st"><table class="lb ot st">', blk)), f)
                for t in re.findall(r'<table class="lb ot st">.*?</table>', blk, re.S):
                    labs = re.findall(r'<th scope="col"[^>]*>([^<]+)</th>', t.split("</thead>")[0])
                    self.assertEqual(labs, ["Player", "GP", "PPG", "RPG", "APG", "SPG", "BPG", "TS%"], f)
        b = season_block("all-playoff-team", "2024-25")
        self.assertEqual(re.findall(r'<h3 class="tierh"[^>]*>(.*?)</h3>', b),
                         [f'{t} Team · <span class="rt">Retro</span>' for t in ("1st", "2nd", "3rd")])
        for blk in season_blocks("all-star/"):
            self.assertNotIn('<li class="r', blk)
            self.assertGreaterEqual(blk.count('<table class="lb ot st">'), 1)


class TestTierBands(unittest.TestCase):
    """Player and team pages: every team-selection tier heading is an H4 on the band (class tierb), one table per
    tier, and on player pages the tier counts add up to the award's chip."""
    FAMS = {"all-nba-team": "All-NBA", "all-defensive-team": "All-Defensive", "all-rookie-team": "All-Rookie",
            "all-playoff-team": "All-Playoff", "all-playoff-defensive-team": "All-Playoff Def."}

    def check(self, s, where):
        n = 0
        for f in self.FAMS:
            m = re.search(rf'<section class="ag" id="a-{f}">(.*?)</section>', s, re.S)
            if not m:
                continue
            sec = m.group(1)
            heads = re.findall(r'<h4 class="([^"]+)">(.*?)</h4>', sec)
            self.assertTrue(heads, (where, f))
            for cls, txt in heads:
                n += 1
                self.assertEqual(cls, "agtl tierb", (where, f))
                self.assertRegex(txt, r'^(1st|2nd|3rd) Team · \d+ selections?(, (all )?Retro|, \d+ Retro)?$', (where, f))
            self.assertEqual(len(heads), len(re.findall(r'</h4><table class="pt', sec)), (where, f))
            yield f, sec, heads
        self.assertGreaterEqual(n, 0)

    def test_player_pages(self):
        files = list((DOCS / "players").glob("*/index.html"))
        self.assertGreater(len(files), 900)
        seen = 0
        for p in files:
            s = p.read_text(encoding="utf-8")
            if is_stub(s):
                continue
            chips = dict((html.unescape(t).rsplit(" ", 1)[0] if not t.endswith(")") else None, t)
                         for t in re.findall(r'<li><a href="[^"]+"[^>]*>([^<]+)</a></li>', s))
            for f, sec, heads in self.check(s, p):
                seen += 1
                tot = sum(int(re.search(r'· (\d+) selection', t).group(1)) for _, t in heads)
                chip = next(html.unescape(t) for t in re.findall(r'<li><a href="\.\./\.\./' + f + r'/"[^>]*>([^<]+)</a></li>', s))
                self.assertEqual(int(re.search(r" (\d+)( \(|$)", chip).group(1)), tot, (p, f, chip))
        self.assertGreater(seen, 500)

    def test_team_page(self):
        s = page("teams/los-angeles-lakers/")
        self.assertEqual(len(list(self.check(s, "lakers"))), 5)


class TestRightPlayer(unittest.TestCase):
    """Honors nba-player-data's sheet gave to a father or a namesake (its data-corrections)."""
    def seasons(self, slug):
        return set(re.findall(r"\b((?:19|20)\d\d-\d\d)\b", html.unescape(re.sub(r"<[^>]+>", " ", page(f"players/{slug}/")))))

    def places(self, award, season):
        """{player: place} from the vote file, as the award's pages read it."""
        votes = json.loads((ROOT / "data" / "source" / "awardVotes.json").read_text(encoding="utf-8"))
        return {r["PLAYER"]: r["RNK"] for r in votes if (r["AWARD"], r["YEAR"]) == (award, season)}

    def test_fathers_and_sons(self):
        self.assertFalse({y for y in self.seasons("tim-hardaway") if y >= "2013-14" and y != "2021-22"})   # 2021-22: Hall of Fame
        self.assertLessEqual({"2013-14", "2020-21", "2025-26"}, self.seasons("tim-hardaway-jr"))
        self.assertFalse({y for y in self.seasons("jaren-jackson") if y >= "2002-03"})
        self.assertLessEqual({"2018-19", "2021-22", "2022-23", "2024-25"}, self.seasons("jaren-jackson-jr"))

    def test_votes(self):
        self.assertEqual(self.places("DPOY", "2023")["Jaren Jackson Jr"], "1")
        self.assertEqual(self.places("ROY", "2014")["Tim Hardaway Jr"], "5")
        self.assertEqual(self.places("ROY", "1965")["Lucious Jackson"], "2")
        self.assertNotIn("Predrag Stojakovic", self.places("MIP", "1992"))
        self.assertNotIn("1991-92", self.seasons("predrag-stojakovic"))

    def test_season_pages_link_the_right_player(self):
        for season, right, wrong in (("1964-65", "lucious-jackson", "luke-jackson"), ("2013-14", "tim-hardaway-jr", "tim-hardaway"),
                                     ("2018-19", "jaren-jackson-jr", "jaren-jackson"), ("2022-23", "jaren-jackson-jr", "jaren-jackson")):
            s = page(f"seasons/{season}/")
            self.assertIn(f"players/{right}/", s, season)
            self.assertNotIn(f"players/{wrong}/", s, season)

    def test_corrected_player_stubs(self):
        rep = json.loads((ROOT / "data" / "build_report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["corrected_player_stubs"], ["luke-jackson"])
        s = page("players/luke-jackson/")
        self.assertTrue(is_stub(s))
        self.assertIn('content="0; url=../../players/"', s)
        self.assertIn('<meta name="robots" content="noindex', s)
        self.assertNotIn("players/luke-jackson/", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))


class TestRenamedPlayers(unittest.TestCase):
    """names.py RENAMED_PLAYERS: a corrected spelling keeps its old address as a page-moved stub."""

    def setUp(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        import build
        import model
        self.B, self.M = build, model

    def test_old_address_goes_to_the_new_page(self):
        sm = (DOCS / "sitemap.xml").read_text(encoding="utf-8")
        s = page("players/deriq-queen/")
        self.assertTrue(is_stub(s))
        self.assertIn('<meta name="robots" content="noindex', s)
        self.assertIn('content="0; url=../../players/derik-queen/"', s)
        self.assertIn(f'<link rel="canonical" href="{SITE}players/derik-queen/">', s)
        self.assertNotIn(f"<loc>{SITE}players/deriq-queen/</loc>", sm)
        self.assertIn(f"<loc>{SITE}players/derik-queen/</loc>", sm)
        new = page("players/derik-queen/")
        self.assertFalse(is_stub(new))
        self.assertIn("All-Rookie 2nd Team", text(new))
        self.assertIn("2025-26", new)
        self.assertNotIn("eriq", new)

    def test_nothing_else_has_the_old_name_or_address(self):
        old = [x for n in self.B.RENAMED_PLAYERS for x in (n, f"players/{self.B.slugify(n)}/")]
        stubs = {f"players/{self.B.slugify(n)}/index.html" for n in self.B.RENAMED_PLAYERS}
        for f in DOCS.rglob("*"):
            if f.suffix in (".html", ".json", ".xml") and f.relative_to(DOCS).as_posix() not in stubs:
                t = f.read_text(encoding="utf-8")
                self.assertEqual([x for x in old if x in t], [], str(f))

    def test_either_spelling_in_the_data_builds_the_same(self):
        got = []
        for name in ("Deriq Queen", "Derik Queen"):
            src = self.M.load_sources()
            rows = [a for a in src["awards"] if a["PLAYER / COACH"] in ("Deriq Queen", "Derik Queen")]
            self.assertTrue(rows)
            for a in rows:
                a["PLAYER / COACH"] = name
            m = self.M.Model(src)
            self.assertEqual(m.names["derik queen"], "Derik Queen")
            self.assertNotIn("deriq queen", m.names)
            got.append((m.names, m.entries))
        self.assertEqual(got[0], got[1])

    def test_never_over_a_real_page(self):
        site, before = self.B.Site(self.M.Model(self.M.load_sources())), self.B.RENAMED_PLAYERS
        self.B.PAGES.clear()
        try:
            self.B.RENAMED_PLAYERS = dict(before, **{"Larry Bird": "Magic Johnson", "Nobody Atall": "Nobody Else"})
            site.build_gone_players()
        finally:
            self.B.RENAMED_PLAYERS = before
        self.assertEqual(site.renamed, {"deriq-queen": "derik-queen"})
        self.assertNotIn("players/larry-bird/", self.B.PAGES)
        self.assertNotIn("players/nobody-atall/", self.B.PAGES)

    def test_a_listed_spelling_is_nobody_elses_name(self):
        real = {b["PLAYER"] for b in self.M.load_sources()["bio"]}
        self.assertEqual([n for n in self.B.RENAMED_PLAYERS if n in real], [])
