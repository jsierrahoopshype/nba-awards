"""One-off: dated Player of the Week / Player of the Month winners for the six seasons
Wikipedia has no table for, from Basketball-Reference's award pages.

    curl -A "<polite UA>" https://www.basketball-reference.com/awards/pow.html -o <dir>/pow.html
    (wait a few seconds)
    curl -A "<polite UA>" https://www.basketball-reference.com/awards/pom.html -o <dir>/pom.html
    python scripts/parse_bbref_weekly.py <dir>   -> data/bbref_weekly_monthly.json

Two requests in total, one at a time. Only these seasons are kept:
weekly 1991-92, 1993-94, 1994-95, 1998-99, 1999-00, 2000-01; monthly 1991-92, 1993-94, 1994-95.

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
    OUT.write_text(json.dumps(dict(
        source="Basketball-Reference, https://www.basketball-reference.com/awards/pow.html and pom.html",
        fetched=date.today().isoformat(), seasons=seasons, report=report), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
