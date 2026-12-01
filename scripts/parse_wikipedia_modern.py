"""Turn the cached Wikipedia season wikitext (scripts/fetch_wikipedia_modern.py) for 2001-02 on into
data/wiki_modern.json: Players of the Week, Players / Rookies / Defensive Players of the Month,
East and West, with their published dates.

    python scripts/parse_wikipedia_modern.py <cache_dir>

Output:
{"source": "...",
 "seasons": {"2010-11": {"week": [{"label": "Nov. 1 – Nov. 7", "start": "2010-11-01", "end": "2010-11-07",
                                   "east": [{"player": "Dwight Howard", "team": "Orlando Magic"}], "west": [...]}],
                         "month": [{"label": "October – November", "months": ["2010-10", "2010-11"], ...}],
                         "rookie": [...], "defense": [...]}},
 "updated": {"2026-27": "2026-12-02"},   # day the season's parsed rows last changed
 "hash": {"2026-27": "..."}}
A season already in the file is kept when its page is not in the cache (the nightly job only
fetches the current season).
"""
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "wiki_modern.json"
MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
KINDS = [("defense", r"defensive players? of the month"), ("rookie", r"rookies? of the month"),
         ("month", r"players? of the month"), ("week", r"players? of the week")]


def sections(text):
    """kind -> section body, from === headings."""
    out = {}
    heads = list(re.finditer(r"^(=+)\s*([^=\n]+?)\s*\1\s*$", text, flags=re.M))
    for i, h in enumerate(heads):
        title = h.group(2).strip().lower()
        body = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        for kind, rx in KINDS:
            if re.fullmatch(rx, title) and kind not in out:
                out[kind] = body
                break
    return out


def clean(s):
    s = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\{\{\s*nowrap\s*\|([^{}]*)\}\}", r"\1", s, flags=re.I)   # keep the text inside
    s = re.sub(r"\{\{(?:Hs|hs|sort)\|[^}|]*\}\}", "", s)
    s = re.sub(r"^\s*(?:align|style|class|rowspan|colspan|scope)\s*=\s*\"?[^|\"]*\"?\s*\|(?!\|)", "", s)
    return s.strip()


def people(cell):
    out = []
    for part in re.split(r"<br\s*/?>", cell, flags=re.I):
        part = part.strip()
        if not part:
            continue
        name = None
        m = re.search(r"\{\{sortname\|([^|}]+)\|([^|}]+)(?:\|([^|}]*))?[^}]*\}\}", part, flags=re.I)
        if m:
            name = f"{m.group(1).strip()} {m.group(2).strip()}"
        else:
            m = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", part)
            if m and "(" not in part[:m.start()]:      # a link inside the brackets is the team
                name = (m.group(2) or m.group(1)).strip()
            else:
                m = None
        rest = part[m.end():] if m else ""
        if not name:
            # a repeat winner written as plain text: "Giannis Antetokounmpo (Milwaukee Bucks) <small>(2/6)</small>"
            plain = re.sub(r"<small>.*?</small>|<[^>]+>|\{\{[^}]*\}\}|'{2,}", "", part).strip()
            mm = re.match(r"([^()\[\]{}|]+?)\s*(\(.*)?$", plain)
            if not mm or not re.search(r"[A-Za-z]", mm.group(1)):
                continue
            name, rest = mm.group(1).strip(), mm.group(2) or ""
        tm = (re.search(r"\(\s*\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", rest)
              or re.search(r"\(\s*([^()\[\]]+?)\s*\)", rest))
        team = (tm.group(1).strip() if tm else "")
        out.append(dict(player=re.sub(r"\s+", " ", name), team=team))
    return out


def rows(body):
    if "{|" not in body:
        return [], []
    tbl = body[body.index("{|"): body.index("|}", body.index("{|")) if "|}" in body[body.index("{|"):] else len(body)]
    header, data = [], []
    for chunk in re.split(r"^\|-.*$", tbl, flags=re.M)[1:]:
        cells, is_head = [], False
        for line in chunk.strip().splitlines():
            line = line.rstrip()
            if line.startswith("!"):
                is_head = True
                cells += [clean(c) for c in re.split(r"!!|\|\|", line[1:])]
            elif line.startswith("|") and not line.startswith("|}"):
                cells += [clean(c) for c in line[1:].split("||")]
            elif cells:
                cells[-1] += " " + line
        if is_head and not data:
            header = [re.sub(r"<[^>]+>|\[\[|\]\]", "", c).lower() for c in cells]
        elif cells:
            data.append(cells)
    return header, data


def parse_dates(label, y0):
    """'Oct 26 – 31' / 'Dec. 27 – Jan. 2' / 'October 22–28' -> (start, end) in season y0-(y0+1)."""
    txt = re.sub(r"[.,]", " ", label.lower())
    toks = re.findall(r"[a-z]+|\d+", txt)
    parts = []
    cur = None
    for t in toks:
        if t[:3] in MON and not t.isdigit():
            cur = MON[t[:3]]
        elif t.isdigit() and cur and int(t) <= 31:
            parts.append((cur, int(t)))
    if len(parts) < 2:
        return None, None
    def d(mo, dy):
        return date(y0 if mo >= 8 else y0 + 1, mo, dy)
    try:
        a, b = d(*parts[0]), d(*parts[-1])
    except ValueError:
        return None, None
    if b < a or (b - a).days > 16:
        return None, None
    return a.isoformat(), b.isoformat()


def parse_months(label, y0):
    ms = []
    for t in re.findall(r"[a-z]+", label.lower()):
        if t[:3] in MON:
            mo = MON[t[:3]]
            ms.append(f"{y0 if mo >= 8 else y0 + 1}-{mo:02d}")
    return ms


def fmt_label(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    f = lambda x: x.strftime("%b. %-d").replace("May.", "May")   # noqa: E731
    return f"{f(a)} – {f(b)}"


def parse_season(text, lab):
    y0 = int(lab[:4])
    out = {}
    for kind, body in sections(text).items():
        header, data = rows(body)
        if not data:
            continue
        ei = next((i for i, h in enumerate(header) if "east" in h), None)
        wi = next((i for i, h in enumerate(header) if "west" in h), None)
        pi = next((i for i, h in enumerate(header) if "player" in h or "rookie" in h), None)
        items = []
        for cells in data:
            if not cells:
                continue
            lab0 = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\{\{[^}]*\}\}", "", cells[0])).strip()
            item = dict(east=[], west=[], other=[])
            if kind == "week":
                s, e2 = parse_dates(lab0, y0)
                if not s:
                    continue
                item.update(start=s, end=e2, label=fmt_label(s, e2))
            else:
                ms = parse_months(lab0, y0)
                if not ms:
                    continue
                item.update(months=ms, label=lab0.replace("–", "–"))
            if ei is not None and wi is not None and len(cells) > max(ei, wi):
                item["east"] = people(cells[ei])
                item["west"] = people(cells[wi])
            elif pi is not None and len(cells) > pi:
                item["other"] = people(cells[pi])
            if item["east"] or item["west"] or item["other"]:
                items.append(item)
        if items:
            out[kind] = items
    return out


def main():
    cache = Path(sys.argv[1])
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    seasons = dict(old.get("seasons", {}))
    updated = dict(old.get("updated", {}))
    hashes = dict(old.get("hash", {}))
    today = date.today().isoformat()
    for f in sorted(cache.glob("*.wikitext")):
        lab = f.stem
        if int(lab[:4]) < 2001:
            continue
        parsed = parse_season(f.read_text(encoding="utf-8"), lab)
        if not parsed:
            continue
        h = hashlib.sha256(json.dumps(parsed, sort_keys=True).encode()).hexdigest()[:16]
        if hashes.get(lab) != h:
            updated[lab] = today
            hashes[lab] = h
        seasons[lab] = parsed
    OUT.write_text(json.dumps(dict(
        source="Wikipedia season pages (https://en.wikipedia.org/wiki/<season>_NBA_season): Players of the week, "
               "Players / Rookies / Defensive Players of the month. CC BY-SA.",
        seasons=dict(sorted(seasons.items())), updated=dict(sorted(updated.items())),
        hash=dict(sorted(hashes.items()))), ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(json.dumps({k: {kk: len(vv) for kk, vv in v.items()} for k, v in sorted(seasons.items())}))


if __name__ == "__main__":
    main()
