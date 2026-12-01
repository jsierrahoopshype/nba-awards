"""One-off: turn the cached Wikipedia season wikitext (see fetch_wikipedia_raw.py)
into data/real_weekly_monthly.json.

Usage: python scripts/parse_wikipedia_weekly.py <cache_dir>

Output shape:
{
  "source": "...", "fetched": "YYYY-MM-DD",
  "seasons": {
    "1990-91": {
      "week":  [{"label": "Nov. 12 – Nov. 18", "start": "1990-11-12", "end": "1990-11-18",
                 "player": "Clyde Drexler", "team": "Portland Trail Blazers"}, ...],
      "month": [{"label": "November", "months": ["1990-11"], "player": "...", "team": "..."}, ...]
    }, ...
  },
  "report": {"1990-91": {"week": 23, "month": 6}, ...}
}
"""
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def link_text(s):
    """'[[A (basketball)|A]]' -> 'A', '[[B]]' -> 'B'."""
    m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", s)
    if not m:
        return None
    return (m.group(2) or m.group(1)).strip()


def links(s):
    return [(m.group(2) or m.group(1)).strip()
            for m in re.finditer(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", s)]


def strip_markup(s):
    s = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    # {{sortname|First|Last|optional link}} -> [[First Last]]
    s = re.sub(r"\{\{sortname\|([^|}]+)\|([^|}]+)(?:\|[^}]*)?\}\}",
               lambda m: f"[[{m.group(1).strip()} {m.group(2).strip()}]]", s, flags=re.I)
    s = re.sub(r"\{\{[^}]*\}\}", "", s)
    s = re.sub(r"^\s*(align|style|class)=[^|]*\|", "", s)
    s = re.sub(r"'''?", "", s)
    return s.strip()


def section(text, title_re):
    m = re.search(r"^(=+)\s*" + title_re + r"\s*\1\s*$", text, flags=re.M | re.I)
    if not m:
        return None
    rest = text[m.end():]
    nxt = re.search(r"^=+[^=].*?=+\s*$", rest, flags=re.M)
    return rest[: nxt.start()] if nxt else rest


def table_rows(sec):
    """Yield the cell lists of each data row of the first wikitable."""
    if not sec or "{|" not in sec:
        return []
    body = sec[sec.index("{|"): sec.index("|}") if "|}" in sec else len(sec)]
    rows = []
    for chunk in re.split(r"^\|-.*$", body, flags=re.M)[1:]:
        cells = []
        for line in chunk.strip().splitlines():
            line = line.strip()
            if line.startswith("!"):
                cells = None
                break
            if line.startswith("|"):
                for c in line[1:].split("||"):
                    cells.append(strip_markup(c))
            elif cells:
                cells[-1] += " " + line
        if cells:
            rows.append(cells)
    return rows


def md(tok, y0):
    """'Nov. 12' -> date in the right calendar year of the season y0-(y0+1)."""
    m = re.match(r"([A-Za-z]+)\.?\s*(\d{1,2})", tok.strip())
    if not m:
        return None
    mon = MONTHS.get(m.group(1)[:3].lower())
    if not mon:
        return None
    yr = y0 if mon >= 9 else y0 + 1
    try:
        return date(yr, mon, int(m.group(2)))
    except ValueError:
        return None


def parse_range(label, y0):
    parts = re.split(r"\s*[–—-]\s*", label)
    if len(parts) != 2:
        return None, None
    a = md(parts[0], y0)
    b_tok = parts[1]
    if re.fullmatch(r"\d{1,2}", b_tok.strip()) and a:  # "Nov. 2 – 11"
        b = a.replace(day=int(b_tok))
    else:
        b = md(b_tok, y0)
    return a, b


def parse_player_cell(cells):
    txt = " ".join(cells[1:])
    ls = links(txt)
    if not ls:
        # plain text "Name (Team)"
        m = re.match(r"([^()]+)\(([^)]+)\)", txt)
        return (m.group(1).strip(), m.group(2).strip()) if m else (txt.strip() or None, None)
    player = ls[0]
    team = ls[1] if len(ls) > 1 else None
    return player, team


def parse_season(text, y0):
    out = {"week": [], "month": []}
    for cells in table_rows(section(text, r"Players? of the week")):
        if len(cells) < 2:
            continue
        label = re.sub(r"\s+", " ", cells[0]).strip()
        a, b = parse_range(label, y0)
        p, t = parse_player_cell(cells)
        if not p:
            continue
        out["week"].append({"label": label, "start": a.isoformat() if a else None,
                            "end": b.isoformat() if b else None, "player": p, "team": t})
    for cells in table_rows(section(text, r"Players? of the month")):
        if len(cells) < 2:
            continue
        label = re.sub(r"\s+", " ", cells[0]).strip()
        mons = []
        for tok in re.split(r"[/–—-]|\band\b", label):
            k = tok.strip()[:3].lower()
            if k in MONTHS:
                mo = MONTHS[k]
                mons.append(f"{y0 if mo >= 9 else y0 + 1}-{mo:02d}")
        p, t = parse_player_cell(cells)
        if not p:
            continue
        out["month"].append({"label": label, "months": mons, "player": p, "team": t})
    return out


def main():
    cache = Path(sys.argv[1])
    seasons, report = {}, {}
    for y0 in range(1983, 2001):
        key = f"{y0}-{str(y0 + 1)[-2:]}"
        f = cache / f"{key}.wikitext"
        if not f.exists():
            report[key] = {"week": 0, "month": 0, "error": "page not downloaded"}
            continue
        s = parse_season(f.read_text(encoding="utf-8"), y0)
        seasons[key] = s
        report[key] = {"week": len(s["week"]), "month": len(s["month"])}
    out = {
        "source": "Wikipedia season pages (https://en.wikipedia.org/wiki/<season>_NBA_season), "
                  "'Player of the week' and 'Player of the month' tables. CC BY-SA.",
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "seasons": seasons,
        "report": report,
    }
    (ROOT / "data" / "real_weekly_monthly.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in report.items():
        print(k, v)


if __name__ == "__main__":
    main()
