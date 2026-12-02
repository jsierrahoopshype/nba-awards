"""One-off: dated Player of the Week / Player of the Month winners for the six seasons
Wikipedia has no table for, from Basketball-Reference's award pages, plus (East / West, as
published) the 2001-02-on seasons whose Wikipedia table is missing or incomplete.

    curl -A "<polite UA>" https://www.basketball-reference.com/awards/pow.html -o <dir>/pow.html
    (wait a few seconds)
    curl -A "<polite UA>" https://www.basketball-reference.com/awards/pom.html -o <dir>/pom.html
    python scripts/parse_bbref_weekly.py <dir>   -> data/bbref_weekly_monthly.json

    (wait a few seconds)
    curl -A "<polite UA>" https://www.basketball-reference.com/awards/rom.html -o <dir>/rom.html

One request per page, one at a time. Only these seasons are kept:
weekly 1991-92, 1993-94, 1994-95, 1998-99, 1999-00, 2000-01; monthly 1991-92, 1993-94, 1994-95
("seasons"), and East / West ("split"): weekly 2001-02 to 2006-07, monthly 2014-15 and 2022-23,
Rookie of the Month 2011-12. The build uses a split list only when it is at least as complete
as the awards.json list it replaces.

A split season's first month is published under its main month ("November", or "January" in the
2011-12 lockout season) but covers opening night on, so its window takes in the month(s) before
it back to opening night (the label then reads "October – November"), as on Wikipedia.

Basketball-Reference gives each weekly award the Sunday that ended the week. The window
is that Sunday and the six days before it; the first award of a season instead starts on
the season's opening night (filled in by the build from the box score schedule, see
stats.py), which is how the league published the first week.
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bbref_weekly_monthly.json"
WEEK_SEASONS = ["1991-92", "1993-94", "1994-95", "1998-99", "1999-00", "2000-01"]
MONTH_SEASONS = ["1991-92", "1993-94", "1994-95"]
MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                                    "Nov", "Dec"], 1)}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def groups(html):
    """season label -> html chunk of that season's grid."""
    out = {}
    parts = re.split(r"<h3>(\d{4}-\d{2})</h3>", html)
    for i in range(1, len(parts) - 1, 2):
        out[parts[i]] = parts[i + 1]
    return out


def year_for(month, season):
    y0 = int(season[:4])
    return y0 if month >= 8 else y0 + 1


def clean(name):
    return re.sub(r"\s+", " ", name.replace("&#39;", "'").replace("&amp;", "&")).strip()


def weekly(chunk, season):
    rows = []
    for d, name in re.findall(r"<strong>([A-Z][a-z]{2} \d{1,2})</strong>\s*<br>\s*<a[^>]*>([^<]+)</a>", chunk):
        mon, day = d.split()
        end = date(year_for(MON[mon], season), MON[mon], int(day))
        rows.append(dict(end=end.isoformat(), player=clean(name)))
    rows.sort(key=lambda r: r["end"])
    out = []
    for i, r in enumerate(rows):
        end = date.fromisoformat(r["end"])
        start = end - timedelta(days=6)
        out.append(dict(start=start.isoformat(), end=r["end"], player=r["player"], team="",
                        first=(i == 0), src="Basketball-Reference"))
    return out


def monthly(chunk, season):
    out = []
    for title, body in re.findall(r'<div class="gridtitle">(\w+)</div>(.*?)</div>\s*</p>', chunk, re.S):
        for name in re.findall(r"<a[^>]*>([^<]+)</a>", body):
            m = MONTHS.index(title) + 1
            y = year_for(m, season)
            out.append(dict(label=title, months=[f"{y}-{m:02d}"], player=clean(name), team="",
                            src="Basketball-Reference"))
    return out


SPLIT = {"week": ("pow.html", ["2001-02", "2002-03", "2003-04", "2004-05", "2005-06", "2006-07"]),
         "month": ("pom.html", ["2014-15", "2022-23"]),
         "rookie": ("rom.html", ["2011-12"])}
OPENERS = ROOT / "data" / "season_openers.json"


def conf_people(block):
    """East / West winners in one week or month block ('data-desc="November Eastern"')."""
    out = dict(east=[], west=[], other=[])
    for desc, name in re.findall(r'<a data-desc="[^"]*?(Eastern|Western)?"[^>]*>([^<]+)</a>', block):
        side = {"Eastern": "east", "Western": "west"}.get(desc, "other")
        out[side].append(dict(player=clean(name), team=""))
    return out


def weekly_split(chunk, season, opener):
    items = []
    for d, block in re.findall(r"<strong>([A-Z][a-z]{2} \d{1,2})</strong>(.*?)(?=<strong>[A-Z][a-z]{2} \d|</div>)", chunk, re.S):
        mon, day = d.split()
        end = date(year_for(MON[mon], season), MON[mon], int(day))
        items.append(dict(end=end, **conf_people(block)))
    items.sort(key=lambda x: x["end"])
    out = []
    for i, it in enumerate(items):
        start = it["end"] - timedelta(days=6)
        if i == 0 and opener and start - timedelta(days=10) <= date.fromisoformat(opener) <= it["end"]:
            start = date.fromisoformat(opener)          # first award: opening night to that Sunday
        out.append(dict(start=start.isoformat(), end=it["end"].isoformat(), label=fmt_label(start, it["end"]),
                        east=it["east"], west=it["west"], other=it["other"], src="Basketball-Reference"))
    return out


def monthly_split(chunk, season, opener):
    out = []
    for title, body in re.findall(r'<div class="gridtitle">(\w+)</div>(.*?)</div>\s*</p>', chunk, re.S):
        ppl = conf_people(body)
        if not any(ppl.values()):
            continue
        m = MONTHS.index(title) + 1
        months, label = [f"{year_for(m, season)}-{m:02d}"], title
        if not out and opener and opener[:7] < months[0]:
            # first award of the season: opening night on (October – November, December – January)
            o = date.fromisoformat(opener)
            first = [f"{o.year}-{o.month:02d}"]
            while first[-1] < months[0]:
                y, mo = map(int, first[-1].split("-"))
                nxt = f"{y + (mo == 12)}-{1 if mo == 12 else mo + 1:02d}"
                if nxt >= months[0]:
                    break
                first.append(nxt)
            months = first + months
            label = f"{MONTHS[o.month - 1]} – {title}"
        out.append(dict(label=label, months=months, src="Basketball-Reference", **ppl))
    return out


def fmt_label(a, b):
    f = lambda x: x.strftime("%b. %-d").replace("May.", "May")   # noqa: E731
    return f"{f(a)} – {f(b)}"


def main():
    d = Path(sys.argv[1])
    pw = groups((d / "pow.html").read_text(encoding="utf-8"))
    pm = groups((d / "pom.html").read_text(encoding="utf-8"))
    seasons = {}
    for s in WEEK_SEASONS:
        seasons.setdefault(s, {})["week"] = weekly(pw.get(s, ""), s)
    for s in MONTH_SEASONS:
        seasons.setdefault(s, {})["month"] = monthly(pm.get(s, ""), s)
    report = {s: {k: len(v) for k, v in x.items()} for s, x in seasons.items()}
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    openers = json.loads(OPENERS.read_text(encoding="utf-8")) if OPENERS.exists() else {}
    split = {}
    for kind, (fname, labs) in SPLIT.items():
        if not (d / fname).exists():
            continue
        grid = groups((d / fname).read_text(encoding="utf-8"))
        for s in labs:
            fn = weekly_split if kind == "week" else monthly_split
            rows = fn(grid.get(s, ""), s, openers.get(s))
            if rows:
                split.setdefault(s, {})[kind] = rows
    split_report = {s: {k: sum(len(r[c]) for r in v for c in ("east", "west", "other")) for k, v in x.items()}
                    for s, x in split.items()}
    OUT.write_text(json.dumps(dict(
        source="Basketball-Reference, https://www.basketball-reference.com/awards/pow.html, pom.html and rom.html",
        fetched=old.get("fetched", date.today().isoformat()), seasons=seasons, report=report,
        split_fetched=date.today().isoformat(), split=split, split_report=split_report),
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report), json.dumps(split_report))


if __name__ == "__main__":
    main()
