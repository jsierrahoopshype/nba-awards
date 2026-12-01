"""Checks on the built site in docs/. Run after `python scripts/build.py`:

    python -m unittest discover -s tests -v
"""
import html
import json
import re
import unittest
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
        self.assertNotIn("tag-retro", sec)

    def test_1960_61_finals_mvp_retro(self):
        sec = award_section("seasons/1960-61/", "Finals MVP")
        self.assertIn("tag-retro", sec)
        self.assertEqual(len(re.findall(r'class="pn"', sec)), 5)

    def test_1975_76_sixth_man_retro(self):
        self.assertIn("tag-retro", award_section("seasons/1975-76/", "Sixth Man of the Year"))

    def test_2023_24_mvp_real(self):
        self.assertNotIn("tag-retro", award_section("seasons/2023-24/", "MVP"))
        self.assertNotIn("tag-retro", page("mvp/").split(">2023-24</a>")[1].split("</section>")[0])

    def test_1948_49_no_retro(self):
        s = page("seasons/1948-49/")
        self.assertNotIn("tag-retro", s)
        self.assertIn("Retro awards start in 1951-52.", s)

    def test_weekly(self):
        self.assertIn("tag-retro", award_section("seasons/1990-91/", "Player of the Week"))
        self.assertNotIn("tag-retro", award_section("seasons/1981-82/", "Player of the Week"))
        sec = award_section("seasons/2010-11/", "Player of the Week")
        self.assertNotIn("tag-retro", sec)
        self.assertIn(">East<", sec)
        self.assertIn(">West<", sec)

    def test_third_team_1985_86(self):
        names = re.findall(r'class="pn"[^>]*>([^<]+)<', award_section("seasons/1985-86/", "All-NBA 3rd Team"))
        self.assertEqual(names, ["Paul Pressey", "Maurice Cheeks", "Kevin McHale", "Adrian Dantley", "Moses Malone"])


class TestSeo(unittest.TestCase):
    def test_canonical_and_og(self):
        for f in all_pages():
            s = f.read_text(encoding="utf-8")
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
            for href in re.findall(r'(?:href|src)="([^"]+)"', f.read_text(encoding="utf-8")):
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


if __name__ == "__main__":
    unittest.main()
