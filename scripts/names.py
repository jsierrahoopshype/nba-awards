"""One player key across every source: awards.json, awardVotes.json, bio.json,
player-headshots.json, the Global Rating CSVs and Wikipedia.

Key = lower-case ASCII, accents and punctuation stripped, "Jr"/"Jr." dropped
(unless the roster has both "X" and "X Jr." as different players), and the
CSV's disambiguation year "(1969)" dropped (unless the CSV uses one name for
several players).
"""
import re
import unicodedata

# Players whose name was misspelled and is now right: "old spelling": "right spelling". One line per player does it all,
# whichever spelling the awards data has: every source's rows count as his, the site shows the right name, and his old
# page address is a page-moved stub to the new one (Site.build_gone_players). Only for a spelling that is nobody else's name.
RENAMED_PLAYERS = {
    "Deriq Queen": "Derik Queen",      # December 28, 2026: awards.json, All-Rookie Second Team 2025-26
}

# Spelling differences between sources that the key alone can't bridge.
# key -> canonical key (both already normalised).
ALIASES = {
    "nene hilario": "nene",
    "ron artest": "metta world peace",
    "metta sandiford artest": "metta world peace",
    "world peace metta": "metta world peace",
    "mo williams": "maurice williams",
    "penny hardaway": "anfernee hardaway",
    "anfernee penny hardaway": "anfernee hardaway",
    "lloyd free": "world b free",
    "keith wilkes": "jamaal wilkes",
    "chris jackson": "mahmoud abdul rauf",
    "lew alcindor": "kareem abdul jabbar",
    "akeem olajuwon": "hakeem olajuwon",
    "j j redick": "jj redick",
    "lafayette lever": "fat lever",
    "eric floyd": "sleepy floyd",
    "c j mccollum": "cj mccollum",
    "lou williams": "louis williams",
    # Wikipedia spellings (1983-84 to 2000-01 weekly tables)
    "bobby hansen": "bob hansen",
    "clifford r robinson": "clifford robinson",
    # Wikipedia spellings (2001-02 on, dated weekly / monthly tables)
    "dennis schroder": "dennis schroeder",
    "hedo turkoglu": "hidayet turkoglu",
    "j r smith": "smith",                # the key "JR Smith" already gets (the Jr rule drops "jr")
    "kevin knox ii": "kevin knox",
    "o j mayo": "oj mayo",
    "peja stojakovic": "predrag stojakovic",
    "r j hampton": "rj hampton",
    "v j edgecombe": "vj edgecombe",
}

_JR = re.compile(r"\b(jr|jnr)\b\.?", re.I)
_YEAR = re.compile(r"\s*\((\d{4})\)\s*$")


def ascii_fold(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def base_key(name, keep_jr=False):
    s = ascii_fold(name or "").lower()
    s = _YEAR.sub("", s)
    s = s.replace("&", " and ")
    s = re.sub(r"[.'`’,]", "", s)        # J.R. -> jr, O'Neal -> oneal
    s = re.sub(r"[-_/]", " ", s)
    if not keep_jr:
        s = _JR.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


ALIASES.update({base_key(old): base_key(new) for old, new in RENAMED_PLAYERS.items()})


def csv_year(name):
    m = _YEAR.search(name or "")
    return m.group(1) if m else None


def strip_year(name):
    return _YEAR.sub("", name or "").strip()


class KeyMaker:
    """Builds keys with the Jr / year collision rules applied."""

    def __init__(self, roster_names, csv_names):
        # names whose Jr form and plain form are both real, different players
        plain = {base_key(n) for n in roster_names if not _JR.search(ascii_fold(n))}
        self.jr_split = {base_key(n) for n in roster_names
                         if _JR.search(ascii_fold(n)) and base_key(n) in plain}
        # CSV names used with two different disambiguation years
        years = {}
        for n in csv_names:
            y = csv_year(n)
            if y:
                years.setdefault(base_key(n), set()).add(y)
        self.year_split = {k for k, ys in years.items() if len(ys) > 1}

    def key(self, name):
        k = base_key(name)
        if k in self.jr_split and _JR.search(ascii_fold(name or "")):
            k = base_key(name, keep_jr=True)
        if k in self.year_split and csv_year(name):
            k = f"{k} {csv_year(name)}"
        return ALIASES.get(k, k)


def slugify(s):
    s = ascii_fold(s).lower()
    s = re.sub(r"[.'`’]", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "player"
