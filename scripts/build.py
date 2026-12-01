"""Build the HoopsMatic NBA Awards section into docs/.

    python scripts/build.py

Served by GitHub Pages from docs/ and, through the HoopsMatic Worker, at
https://hoopsmatic.com/awards/. Every internal link is relative, so the same
files work under /nba-awards/ and /awards/.
"""
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as M  # noqa: E402
from names import slugify  # noqa: E402
from sitemap_lastmod import load_state, dump_state, update_state, render_sitemap, now_iso  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = "https://hoopsmatic.com/awards/"
OG_IMAGE = "https://hoopsmatic.com/og-images/hoopsmatic.jpg"
HEADSHOT = "https://hoopsmatic.com/img/nba-headshots/players/headshots/face-fill/{}.webp"
RETRO_NOTE = ("Retro picks come from Global Rating, HoopsMatic's player rating, for seasons "
              "before an award existed or for awards the NBA never gave.")
NOTE_MARK = "<!--retro-note-->"
WIKI_CREDIT = ('<p class="credit">Real weekly and monthly winners 1983-84 to 2000-01: '
               '<a href="https://en.wikipedia.org/">Wikipedia</a> '
               '(<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA</a>)</p>')
BUILD_ID = "awards-2026-12-01"

PAGES = {}        # path ("" or "mvp/") -> html
INDEXED = []      # paths in the sitemap, in order


def e(s):
    return escape(str(s), quote=True)


def ordinal(n):
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def rel(frm, to):
    """Relative URL from page path `frm` to page path `to` (both '' or 'x/y/')."""
    up = "../" * frm.count("/")
    return (up + to) or "./"


# ---------------------------------------------------------------------------
class Site:
    def __init__(self, m):
        self.m = m
        self.seasons = sorted({se for s in m.entries.values() for se in s} | set(range(M.FIRST_SEASON, 2027)))
        self._players()

    # -- players -------------------------------------------------------------
    def _players(self):
        m = self.m
        P = defaultdict(lambda: dict(wins=defaultdict(list), finishes=defaultdict(list),
                                     periodic=defaultdict(lambda: defaultdict(lambda: [0, 0])),
                                     wiki=False))
        for slug, by in m.entries.items():
            aw = M.BY_SLUG[slug]
            for se, ent in by.items():
                retro = ent["src"] == "retro"
                if aw["kind"] == "periodic":
                    for d in ent.get("dated", []):
                        P[d["real"]["key"]]["periodic"][slug][se][0] += 1
                        P[d["real"]["key"]]["wiki"] = True
                        if d["retro"]:
                            P[d["retro"]["key"]]["periodic"][slug][se][1] += 1
                    for u in ent.get("undated", []):
                        P[u["key"]]["periodic"][slug][se][0] += u["count"]
                    for r in ent.get("retro_only", []):
                        for c in ("east", "west"):
                            if r[c]:
                                P[r[c]["key"]]["periodic"][slug][se][1] += 1
                    continue
                for g in ent["groups"]:
                    for r in g["rows"]:
                        item = dict(se=se, retro=retro, place=r.get("place"), label=g["label"])
                        (P[r["key"]]["wins"] if r["win"] else P[r["key"]]["finishes"])[slug].append(item)
        self.P = P
        used = {}
        self.slug = {}
        for key in sorted(P, key=lambda k: (m.names[k], k)):
            s = slugify(m.names[key])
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

    def ppath(self, key):
        return f"players/{self.slug[key]}/"

    def plink(self, key, frm, cls="pn"):
        return f'<a class="{cls}" href="{rel(frm, self.ppath(key))}">{e(self.m.names[key])}</a>'

    def head_img(self, key, size=40, lazy=True):
        stem = self.m.heads.get(key)
        if not stem:
            return ""
        ld = ' loading="lazy"' if lazy else ' fetchpriority="high"'
        return (f'<img class="hs" src="{HEADSHOT.format(e(stem))}" alt="" width="{size}" height="{size}"'
                f'{ld} decoding="async" onerror="this.remove()">')

    # -- page shell ----------------------------------------------------------
    def page(self, path, title, desc, body, indexed=True, credit=False, script=None, h1=None):
        canon = SITE + path
        robots = "" if indexed else '<meta name="robots" content="noindex, follow">\n'
        if NOTE_MARK in body:
            body = body.replace(NOTE_MARK, f'<p class="note">{e(RETRO_NOTE)}</p>', 1).replace(NOTE_MARK, "")
        css = rel(path, "assets/awards.css")
        js = f'<script src="{rel(path, "assets/" + script)}" defer></script>\n' if script else ""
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
{body}
</main>
<footer class="aw-footer">
{WIKI_CREDIT if credit else ""}<div class="aw-contact">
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

    # -- small renderers -----------------------------------------------------
    def tag(self):
        return '<span class="tag-retro">Retro</span>'

    def li(self, r, frm, mark="", cls=""):
        team = f'<span class="tm">{e(r["team"])}</span>' if r.get("team") else ""
        mk = f'<span class="mk">{mark}</span>' if mark else ""
        c = f' class="{cls}"' if cls else ""
        return (f'<li{c}>{self.head_img(r["key"])}<span class="who">{self.plink(r["key"], frm)}{team}</span>'
                f'{mk}</li>')

    def rows_html(self, aw, ent, g, frm):
        out = []
        indiv = aw["kind"] in ("indiv", "series")
        for r in g["rows"]:
            if indiv:
                mark = "Winner" if r["win"] else ordinal(r["place"])
                cls = "win" if r["win"] else ""
            else:
                mark = e(r.get("pos") or "")
                if aw["kind"] == "allstar" and r.get("note"):
                    mark = e(r["note"].split(";")[0].capitalize())
                cls = ""
            out.append(self.li(r, frm, mark, cls))
        return "".join(out)

    def block_body(self, aw, se, ent, frm):
        """HTML of one award for one season (no heading)."""
        parts = []
        if aw["kind"] == "periodic":
            return self.periodic_body(aw, se, ent, frm)
        for g in ent["groups"]:
            if g["label"]:
                parts.append(f'<p class="glabel">{e(g["label"])}</p>')
            parts.append(f'<ol class="plist">{self.rows_html(aw, ent, g, frm)}</ol>')
        if ent["src"] == "real" and aw["kind"] == "indiv" and aw.get("votes") and not ent.get("votes"):
            parts.append('<p class="small">No voting results on record for this season.</p>')
        return "".join(parts)

    def periodic_body(self, aw, se, ent, frm):
        parts = []
        if ent.get("dated"):
            items = []
            for d in ent["dated"]:
                rows = self.li(d["real"], frm, "Real" + (f' · {d["real"]["conf"]}' if d["real"].get("conf") else ""), "win")
                if d["retro"]:
                    rows += self.li(d["retro"], frm, f'{self.tag()} {d["retro"]["conf"]}', "retro")
                items.append(f'<li class="wk"><span class="wkl">{e(d["label"])}</span><ol class="plist">{rows}</ol></li>')
            parts.append(f'<ol class="weeks">{"".join(items)}</ol>')
        if ent.get("undated"):
            und = ent["undated"]
            split = any(u.get("conf") for u in und)
            groups = [("East", [u for u in und if u.get("conf") == "East"]),
                      ("West", [u for u in und if u.get("conf") == "West"]),
                      ("", [u for u in und if u.get("conf") not in ("East", "West")])] if split else [("", und)]
            for lab, us in groups:
                if not us:
                    continue
                if lab:
                    parts.append(f'<p class="glabel">{lab}</p>')
                rows = "".join(self.li(u, frm, f'×{u["count"]}' if u["count"] > 1 else "") for u in us)
                parts.append(f'<ol class="plist">{rows}</ol>')
        if ent.get("retro_only"):
            items = []
            for d in ent["retro_only"]:
                rows = "".join(self.li(d[c], frm, c.capitalize()) for c in ("east", "west") if d[c])
                items.append(f'<li class="wk"><span class="wkl">{e(d["label"])}</span><ol class="plist">{rows}</ol></li>')
            parts.append(f'<ol class="weeks">{"".join(items)}</ol>')
        return "".join(parts)

    def has_retro(self, ent):
        return ent["src"] in ("retro", "mixed") and (ent["src"] == "retro" or any(d.get("retro") for d in ent.get("dated", [])))

    def award_title(self, aw, se=None):
        if aw["slug"] == "conference-finals-mvp" and se and se < 1971:
            return "Division Finals MVP"
        return aw["name"]

    # -- pages ---------------------------------------------------------------
    def build_all(self):
        self.build_seasons()
        self.build_awards()
        self.build_players()
        self.build_seasons_hub()
        self.build_players_hub()
        self.build_main()
        self.build_404()

    def build_seasons(self):
        m = self.m
        for i, se in enumerate(self.seasons):
            lab = M.season_label(se)
            path = f"seasons/{lab}/"
            secs = {"playoff": [], "regular": []}
            credit = False
            heads = []
            for aw in M.AWARDS:
                ent = m.entries[aw["slug"]].get(se)
                if not ent:
                    continue
                if ent.get("wiki"):
                    credit = True
                retro = self.has_retro(ent)
                t = f'<a href="{rel(path, aw["slug"] + "/")}">{e(self.award_title(aw, se))}</a>'
                secs[aw["sec"]].append(
                    f'<section class="award"><div class="ahead"><h3>{t}</h3>{self.tag() if retro else ""}</div>'
                    f'{NOTE_MARK if retro else ""}{self.block_body(aw, se, ent, path)}</section>')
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
            body = [f'<a class="back" href="{rel(path, "")}">← All NBA awards</a>',
                    f'<h1>{lab} NBA awards</h1>']
            intro = f"Every NBA award for the {lab} season, playoff awards first, then the regular season."
            if se < M.RETRO_START:
                intro += " Retro awards start in 1951-52."
            body.append(f'<p class="subtitle">{e(intro)}</p>')
            body.append(f'<nav class="pager" aria-label="Seasons">{"".join(nav)}</nav>')
            for sec, h in (("playoff", "Playoff awards"), ("regular", "Regular season awards")):
                if secs[sec]:
                    body.append(f'<h2 id="{sec}">{h}</h2>' + "".join(secs[sec]))
            if not secs["playoff"] and not secs["regular"]:
                body.append('<p class="empty">No awards on record for this season yet.</p>')
            desc = (f"{lab} NBA awards: " + "; ".join(heads) + ". " if heads else f"{lab} NBA awards. ") + \
                "All winners, voting finishes and retro picks, playoff awards first."
            self.page(path, f"{lab} NBA awards", desc, "\n".join(body), credit=credit)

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

    def build_awards(self):
        m = self.m
        for aw in M.AWARDS:
            path = f"{aw['slug']}/"
            by = m.entries[aw["slug"]]
            if not by:
                continue
            real = sorted(se for se, x in by.items() if x["src"] in ("real", "mixed"))
            retro = sorted(se for se, x in by.items() if self.has_retro(x))
            span = []
            if real:
                span.append(f"real winners {M.season_label(real[0])} to {M.season_label(real[-1])}")
            if retro:
                span.append(f"retro picks {M.season_label(retro[0])} to {M.season_label(retro[-1])}")
            blocks = []
            credit = False
            for se in sorted(by, reverse=True):
                ent = by[se]
                credit |= bool(ent.get("wiki"))
                lab = M.season_label(se)
                r = self.has_retro(ent)
                blocks.append(
                    f'<section class="award season-card"><div class="ahead"><h2><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></h2>'
                    f'{self.tag() if r else ""}</div>{NOTE_MARK if r else ""}{self.block_body(aw, se, ent, path)}</section>')
            h = self.award_heading(aw)
            lead = {
                "indiv": "Each season shows the winner" + (" and the next four in the voting." if aw.get("votes") else "."),
                "series": "Each season shows the most valuable player of each conference or division final.",
                "team": "Each season shows the full team.",
                "allstar": "Each season shows every player selected.",
                "periodic": "Each season shows the No. 1 for every week or month, East and West.",
            }[aw["kind"]]
            intro = f"{aw['name']}: " + ", ".join(span) + ". " + lead
            if aw["slug"] == "conference-finals-mvp":
                intro += " Series before 1970-71 were Division Finals."
            body = [f'<a class="back" href="{rel(path, "")}">← All NBA awards</a>', f"<h1>{e(h)}</h1>",
                    f'<p class="subtitle">{e(intro)}</p>', "".join(blocks)]
            desc = f"{h}: {', '.join(span)}. Newest season first, from HoopsMatic."
            self.page(path, h, desc, "\n".join(body), credit=credit)

    def build_players(self):
        m = self.m
        for key, p in self.P.items():
            path = self.ppath(key)
            name = m.names[key]
            secs = {"playoff": [], "regular": []}
            for aw in M.AWARDS:
                slug = aw["slug"]
                if aw["kind"] == "periodic":
                    per = p["periodic"].get(slug)
                    if not per:
                        continue
                    rows = []
                    for se in sorted(per):
                        rl, rt = per[se]
                        lab = M.season_label(se)
                        rows.append(f'<tr><th scope="row"><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></th>'
                                    f'<td>{rl or "–"}</td><td>{rt or "–"}</td></tr>')
                    retro = any(v[1] for v in per.values())
                    secs["regular"].append(
                        f'<section class="award"><div class="ahead"><h3><a href="{rel(path, slug + "/")}">{e(aw["name"])}</a></h3>'
                        f'{self.tag() if retro else ""}</div>{NOTE_MARK if retro else ""}'
                        f'<table class="tot"><thead><tr><th scope="col">Season</th><th scope="col">Real</th>'
                        f'<th scope="col">Retro</th></tr></thead><tbody>{"".join(rows)}</tbody></table></section>')
                    continue
                wins = p["wins"].get(slug, [])
                fins = p["finishes"].get(slug, [])
                if not wins and not fins:
                    continue
                parts = []
                retro = any(i["retro"] for i in wins + fins)
                if wins:
                    parts.append('<p class="lbl">' + ("Won" if aw["kind"] in ("indiv", "series") else "Selected") + "</p>"
                                 + self.chips(wins, path))
                if fins:
                    parts.append('<p class="lbl">Other top-five finishes</p>' + self.chips(fins, path, place=True))
                secs[aw["sec"]].append(
                    f'<section class="award"><div class="ahead"><h3><a href="{rel(path, slug + "/")}">{e(aw["name"])}</a></h3>'
                    f'{self.tag() if retro else ""}</div>{NOTE_MARK if retro else ""}{"".join(parts)}</section>')
            summ = f"{p['real']} real award{'s' if p['real'] != 1 else ''}"
            if p["retro"]:
                summ += f", {p['retro']} more once retro awards count"
            summ += ". Weekly and monthly awards are counted per season below."
            head = (f'<div class="phead">{self.head_img(key, 96, lazy=False)}<div><h1>{e(name)} awards</h1>'
                    f'<p class="subtitle">{e(summ)}</p></div></div>')
            body = [f'<a class="back" href="{rel(path, "")}">← All NBA awards</a>', head]
            for sec, h in (("playoff", "Playoff awards"), ("regular", "Regular season awards")):
                if secs[sec]:
                    body.append(f"<h2>{h}</h2>" + "".join(secs[sec]))
            wins_txt = self.win_summary(p)
            desc = f"{name}'s NBA awards by season" + (f": {wins_txt}." if wins_txt else ".") + \
                " Real awards, voting finishes and HoopsMatic retro picks."
            self.page(path, f"{name} awards", desc, "\n".join(body), indexed=p["indexed"], credit=p["wiki"])

    def win_summary(self, p):
        parts = []
        for aw in M.AWARDS:
            n = len([i for i in p["wins"].get(aw["slug"], []) if not i["retro"]])
            if n:
                parts.append(f"{n}x {aw['name']}")
        return ", ".join(parts[:4])

    def chips(self, items, path, place=False):
        out = []
        for i in sorted(items, key=lambda x: x["se"]):
            lab = M.season_label(i["se"])
            extra = f' <span class="pl">{ordinal(i["place"])}</span>' if place and i.get("place") else ""
            t = ' <span class="tag-retro">Retro</span>' if i["retro"] else ""
            out.append(f'<li><a class="chip" href="{rel(path, f"seasons/{lab}/")}">{lab}{extra}{t}</a></li>')
        return f'<ul class="chips">{"".join(out)}</ul>'

    def build_seasons_hub(self):
        path = "seasons/"
        dec = defaultdict(list)
        for se in sorted(self.seasons, reverse=True):
            lab = M.season_label(se)
            dec[f"{(se - 1) // 10 * 10}s"].append(f'<li><a class="chip" href="{rel(path, f"seasons/{lab}/")}">{lab}</a></li>')
        body = [f'<a class="back" href="{rel(path, "")}">← All NBA awards</a>', f"<h1>Every NBA awards season, {M.season_label(self.seasons[0])} to {M.season_label(self.seasons[-1])}</h1>",
                f'<p class="subtitle">Every season from {M.season_label(self.seasons[0])} to '
                f'{M.season_label(self.seasons[-1])}, newest first.</p>']
        for d, items in dec.items():
            body.append(f'<h2>{d}</h2><ul class="chips">{"".join(items)}</ul>')
        self.page(path, f"Every NBA awards season, {M.season_label(self.seasons[0])} to {M.season_label(self.seasons[-1])}",
                  f"NBA award winners for every season from {M.season_label(self.seasons[0])} to "
                  f"{M.season_label(self.seasons[-1])}, with voting and retro picks.", "\n".join(body))

    def build_players_hub(self):
        path = "players/"
        m = self.m
        keys = sorted((k for k, p in self.P.items() if p["indexed"]), key=lambda k: (m.names[k].split()[-1:], m.names[k]))
        groups = defaultdict(list)
        for k in keys:
            last = m.names[k].split()[-1] if m.names[k].split() else m.names[k]
            groups[(M_letter(last))].append(f'<li>{self.plink(k, path)}</li>')
        body = [f'<a class="back" href="{rel(path, "")}">← All NBA awards</a>', "<h1>NBA award winners A to Z</h1>",
                f'<p class="subtitle">{len(keys)} players with at least one real or retro award, by last name.</p>']
        for letter in sorted(groups):
            body.append(f'<h2>{letter}</h2><ul class="names">{"".join(groups[letter])}</ul>')
        self.page(path, "NBA award winners A to Z",
                  f"{len(keys)} NBA players with at least one real or retro award, A to Z, each with a page of awards by season.",
                  "\n".join(body))

    # -- main page -----------------------------------------------------------
    def build_main(self):
        m = self.m
        path = ""
        cols = [a for a in M.AWARDS if a.get("grid")]
        # On this day: every season with a headline, picked client-side by UTC date
        otd = []
        for se in self.seasons:
            items = []
            for slug in ("finals-mvp", "playoff-mvp", "mvp", "rookie-of-the-year",
                         "defensive-player-of-the-year", "sixth-man-of-the-year"):
                ent = m.entries[slug].get(se)
                if not ent or not ent.get("groups"):
                    continue
                for r in [r for g in ent["groups"] for r in g["rows"] if r["win"]][:2]:
                    items.append([M.BY_SLUG[slug]["name"], m.names[r["key"]], self.ppath(r["key"]),
                                  1 if ent["src"] == "retro" else 0, self.slug_img(r["key"])])
            if len(items) < 2:
                ent = m.entries["all-nba-1st-team"].get(se)
                if ent:
                    for r in ent["groups"][0]["rows"][:5]:
                        items.append(["All-NBA 1st Team", m.names[r["key"]], self.ppath(r["key"]), 0,
                                      self.slug_img(r["key"])])
            if items:
                otd.append([M.season_label(se), items])
        default = next(x for x in reversed(otd) if any(i[0] == "MVP" for i in x[1]))
        otd_html = self.otd_html(default, path)

        # grid
        head = "".join(f'<th scope="col">{e(c["name"])}</th>' for c in cols)
        trs = []
        for se in sorted(self.seasons, reverse=True):
            lab = M.season_label(se)
            cells = []
            any_cell = False
            for c in cols:
                ent = m.entries[c["slug"]].get(se)
                if not ent:
                    cells.append('<td class="na">–</td>')
                    continue
                ws = [r for g in ent["groups"] for r in g["rows"] if r["win"]]
                any_cell = True
                t = ' <span class="tag-retro">Retro</span>' if ent["src"] == "retro" else ""
                cells.append("<td>" + "<br>".join(self.plink(r["key"], path) for r in ws) + t + "</td>")
            if not any_cell:
                continue
            trs.append(f'<tr><th scope="row"><a href="{rel(path, f"seasons/{lab}/")}">{lab}</a></th>{"".join(cells)}</tr>')
        grid = (f'<div class="grid-wrap" role="region" aria-labelledby="grid-h" tabindex="0"><table class="grid">'
                f'<thead><tr><th scope="col">Season</th>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>')

        # résumé leaders
        rows = []
        lead = sorted(((p["retro"], p["real"], k) for k, p in self.P.items() if p["retro"]),
                      key=lambda x: (-x[0], -(x[0] + x[1]), m.names[x[2]]))[:50]
        for n, (gain, real, k) in enumerate(lead, 1):
            rows.append(f'<tr><td class="rk">{n}</td><td class="nm">{self.head_img(k, 32)}{self.plink(k, path)}</td>'
                        f'<td>{real}</td><td>{real + gain}</td><td class="gain">+{gain}</td></tr>')
        resume = ('<div class="table-wrap"><table class="lb"><thead><tr><th scope="col">#</th>'
                  '<th scope="col" class="left">Player</th><th scope="col">Real</th><th scope="col">Real + retro</th>'
                  f'<th scope="col">Gain</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')

        alist = []
        for sec, h in (("playoff", "Playoff awards"), ("regular", "Regular season awards")):
            li = "".join(f'<li><a class="chip" href="{rel(path, a["slug"] + "/")}">{e(a["name"])}</a></li>'
                         for a in M.AWARDS if a["sec"] == sec and m.entries[a["slug"]])
            alist.append(f'<h3>{h}</h3><ul class="chips">{li}</ul>')

        nseason = len(self.seasons)
        body = f"""<h1>NBA awards by season</h1>
<p class="subtitle">Every NBA award from {M.season_label(self.seasons[0])} to {M.season_label(self.seasons[-1])}: winners, the next four in the voting, and HoopsMatic retro picks for seasons before an award existed and for awards the NBA never gave.</p>
<section class="block" aria-labelledby="otd-h">
<h2 id="otd-h">On this day</h2>
<div id="otd" class="otd" aria-live="polite">{otd_html}</div>
<script type="application/json" id="otd-data">{json.dumps(otd, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")}</script>
</section>
<section class="block" aria-labelledby="grid-h">
<h2 id="grid-h">Award winners by season</h2>
<p class="small">Playoff awards first. Scroll the table sideways for more awards.</p>
{NOTE_MARK}{grid}
</section>
<section class="block" aria-labelledby="res-h">
<h2 id="res-h">Retro résumé leaders</h2>
<p class="small">Players who gain the most awards once retro awards count. Season awards and team selections only; weekly and monthly awards are left out.</p>
{resume}
</section>
<section class="block" aria-labelledby="all-h">
<h2 id="all-h">All awards</h2>
{"".join(alist)}
<p class="more"><a class="btn" href="{rel(path, "seasons/")}">All {nseason} seasons</a> <a class="btn" href="{rel(path, "players/")}">Award winners A to Z</a></p>
</section>"""
        self.page(path, "NBA awards by season", f"Every NBA award winner from {M.season_label(self.seasons[0])} "
                  f"to {M.season_label(self.seasons[-1])}: MVP, Finals MVP, All-NBA and more, with voting and retro picks.",
                  body, script="awards.js")

    def slug_img(self, key):
        return self.m.heads.get(key) or ""

    def otd_html(self, item, path):
        lab, items = item
        lis = []
        for name, pname, ppath, retro, stem in items:
            img = (f'<img class="hs" src="{HEADSHOT.format(e(stem))}" alt="" width="40" height="40" decoding="async" '
                   f'onerror="this.remove()">') if stem else ""
            t = ' <span class="tag-retro">Retro</span>' if retro else ""
            lis.append(f'<li>{img}<span class="who"><a class="pn" href="{rel(path, ppath)}">{e(pname)}</a>'
                       f'<span class="tm">{e(name)}</span></span><span class="mk">{t}</span></li>')
        return (f'<p class="otd-season"><a class="btn" href="{rel(path, f"seasons/{lab}/")}">{lab} season</a></p>'
                f'<ol class="plist">{"".join(lis)}</ol>')

    def build_404(self):
        PAGES["404.html"] = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found | HoopsMatic</title><meta name="robots" content="noindex">
<link rel="icon" href="https://hoopsmatic.com/favicon.svg" type="image/svg+xml">
<style>body{{font-family:'DM Sans',-apple-system,BlinkMacSystemFont,sans-serif;background:#f5f5f7;color:#1d1d1f;margin:0;padding:3rem 1rem;text-align:center}}a{{color:#2563eb;display:inline-block;min-height:44px;line-height:44px}}</style>
</head><body><main><h1>Page not found</h1><p>This NBA awards page doesn't exist.</p>
<p><a href="https://hoopsmatic.com/awards/">Go to all NBA awards</a></p></main></body></html>
"""


def M_letter(last):
    c = (last[:1] or "#").upper()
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
    # sitemap with content-hash lastmod
    state_file = ROOT / "data" / "sitemap_lastmod.json"
    state = load_state(state_file)
    entries = [(p, hashlib.sha256(PAGES[p].encode("utf-8")).hexdigest()[:16]) for p in INDEXED]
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
            "award": len([a for a in M.AWARDS if m.entries[a["slug"]]]),
            "season": len(site.seasons),
            "player_indexed": npl,
            "player_noindex": len(site.P) - npl,
            "sitemap_urls": len(INDEXED),
        },
        "names": {"distinct_players": len(m.names), "unmatched_count": len(unmatched), "unmatched": unmatched},
        "weekly_monthly_no_retro_match": m.unmatched_periods,
        "wikipedia_seasons": m.s["wiki"].get("report", {}),
        "notes": m.notes,
        "team_corrections_count": len(m.team_fixes),
        "team_unverified_hidden": m.unverified_teams,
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
