"""Signature sneakers line on the player pages: wording, who gets it, and what happens without the file.
Run after `python scripts/build.py`."""
import html
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build as B  # noqa: E402
import model as M  # noqa: E402
import sneakers as SN  # noqa: E402

DOCS = ROOT / "docs"
FILE = ROOT / "data" / "source" / "sneakers.json"
LINE = re.compile(r'<p class="sig">Signature sneakers: <a href="([^"]+)">([^<]+)</a></p>')


def row(n=1, brand="Nike", done=True, **k):
    return dict(dict(PLAYER="A B", BRAND=brand, NUMBER_OF_SHOES=n, DONE=done, SLUG="a-b"), **k)


def line(slug):
    m = LINE.findall((DOCS / "players" / slug / "index.html").read_text(encoding="utf-8"))
    return [(u, html.unescape(t)) for u, t in m]


class TestWording(unittest.TestCase):
    def test_text(self):
        for r, want in ((row(24), "24 signature models with Nike"),
                        (row(5, "Jordan", False), "At least 5 signature models with Jordan"),
                        (row(1, "Converse"), "1 signature model with Converse"),
                        (row(1, "PONY", False), "At least 1 signature model with PONY"),
                        (row(21, "adidas, Nike"), "21 signature models with adidas and Nike"),
                        (row(4, "Nike, AND1, adidas, ANTA"), "4 signature models with Nike, AND1, adidas and ANTA")):
            self.assertEqual(SN.text(r), want)

    def test_only_confirmed_models_with_a_page(self):
        self.assertTrue(SN.usable([row()]))
        for bad in (row(0), row(SLUG=""), row(SLUG=None), row(SLUG="../x"), row(SLUG='a"b'), row("3"), row(brand="")):
            self.assertEqual(SN.usable([bad]), {}, bad)
        self.assertEqual(SN.usable({"error": 1}), {})


class TestLastGoodCopy(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.f = Path(self.d.name) / "sneakers.json"
        self.rows = [row(PLAYER=f"P {i}", SLUG=f"p-{i}", COULD_BE=9, SECONDARY=2, FIRST_YEAR=1999) for i in range(9)]
        SN.refresh(self.f, lambda u: json.dumps(self.rows).encode())
        self.before = self.f.read_text()

    def test_saved_without_the_fields_we_never_show(self):
        self.assertEqual(len(SN.load(self.f)), 9)
        self.assertEqual(set(json.loads(self.before)[0]), set(SN.FIELDS))

    def test_a_missing_broken_or_shrunken_file_keeps_the_copy(self):
        def down(u):
            raise OSError("down")
        for get in (down, lambda u: b"<html>404</html>", lambda u: b"[]", lambda u: b'{"a":1}',
                    lambda u: json.dumps(self.rows[:3]).encode()):
            self.assertIn("keeping the last good copy", SN.refresh(self.f, get))
            self.assertEqual(self.f.read_text(), self.before)

    def test_no_copy_at_all(self):
        self.assertEqual(SN.load(Path(self.d.name) / "none.json"), {})


class TestPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = SN.load(FILE)
        cls.site = B.Site(M.Model(M.load_sources()))

    def test_everyone_with_both_pages_has_the_line_and_nobody_else(self):
        want = {self.site.slug[self.site.m.km.key(n)]: (SN.url(r), SN.text(r)) for n, r in self.rows.items()
                if self.site.m.km.key(n) in self.site.P}
        self.assertGreater(len(want), 100)
        got = {}
        for f in DOCS.rglob("index.html"):
            s = f.read_text(encoding="utf-8")
            if "signature-sneakers" in s or 'class="sig"' in s:
                self.assertEqual(f.parent.parent, DOCS / "players", f)
                lines = line(f.parent.name)
                self.assertEqual(len(lines), 1, f)
                got[f.parent.name] = lines[0]
        self.assertEqual(got, want)

    def test_known_pages(self):
        r = self.rows
        self.assertEqual(line("lebron-james"), [(SN.PAGE + "player/lebron-james/", SN.text(r["LeBron James"]))])
        self.assertEqual(line("shaquille-oneal"), [(SN.PAGE + "player/shaquille-o-neal/", SN.text(r["Shaquille O'Neal"]))])
        self.assertEqual(line("tim-duncan") != [], "Tim Duncan" in r)
        self.assertEqual(line("nikola-jokic") != [], any(n.startswith("Nikola Jok") for n in r))

    def test_the_line_sits_under_the_honors(self):
        s = (DOCS / "players" / "lebron-james" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(s, r'</ul>\n<p class="sig">.*</p>\n<div class="toggle pvt"')
        self.assertNotIn("neaker", s[:s.index("</head>")])

    def test_shared_names(self):
        key = self.site.m.km.key
        for full, other in (("Dee Brown (1968)", "Dee Brown (1984)"), ("Larry Johnson (1969)", "Larry Johnson (1954)")):
            self.assertIn(key(full), self.site.sneakers)
            self.assertNotIn(key(other), self.site.sneakers)
            self.assertNotEqual(key(full), key(other))

    def test_a_namesake_page_gets_nothing(self):
        # honors on the page, but none in a season the man with the shoes played: another player's page
        s, k = self.site, self.site.m.km.key("LeBron James")
        pst = s.m.s["pst"]
        try:
            s.m.s["pst"] = [t for t in pst if t[0] != "LeBron James"] + [["LeBron James", 1950, "CLE"]]
            self.assertNotIn(k, s._sneakers())
        finally:
            s.m.s["pst"] = pst
        self.assertIn(k, s._sneakers())

    def test_without_the_file_the_pages_are_built_without_the_line(self):
        load = SN.load
        try:
            SN.load = lambda p: load(Path("/nonexistent/sneakers.json"))
            self.assertEqual(self.site._sneakers(), {})
        finally:
            SN.load = load


if __name__ == "__main__":
    unittest.main()
