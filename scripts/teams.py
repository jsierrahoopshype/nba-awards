"""Season-aware NBA franchise names for the team codes used in the Global
Rating CSV, plus clean-up of the franchise names that come from awards.json.

season_end = the calendar year a season ends (1984-85 -> 1985).
"""

# code -> [(first_season_end, last_season_end, name)]
ABBR = {
    "ATL": [(1969, 9999, "Atlanta Hawks")],
    "BAL": [(1948, 1955, "Baltimore Bullets")],
    "BKN": [(2013, 9999, "Brooklyn Nets")],
    "BLT": [(1964, 1973, "Baltimore Bullets")],
    "BOS": [(1947, 9999, "Boston Celtics")],
    "BUF": [(1971, 1978, "Buffalo Braves")],
    "CAP": [(1974, 1974, "Capital Bullets")],
    "CHA": [(2005, 2014, "Charlotte Bobcats"), (2015, 9999, "Charlotte Hornets")],
    "CHH": [(1989, 2002, "Charlotte Hornets")],
    "CHI": [(1967, 9999, "Chicago Bulls")],
    "CHP": [(1962, 1962, "Chicago Packers")],
    "CHZ": [(1963, 1963, "Chicago Zephyrs")],
    "CIN": [(1958, 1972, "Cincinnati Royals")],
    "CLE": [(1971, 9999, "Cleveland Cavaliers")],
    "DAL": [(1981, 9999, "Dallas Mavericks")],
    "DEN": [(1977, 9999, "Denver Nuggets")],
    "DET": [(1958, 9999, "Detroit Pistons")],
    "FTW": [(1949, 1957, "Fort Wayne Pistons")],
    "GOS": [(1972, 9999, "Golden State Warriors")],
    "GSW": [(1972, 9999, "Golden State Warriors")],
    "HOU": [(1972, 9999, "Houston Rockets")],
    "IND": [(1977, 9999, "Indiana Pacers")],
    "INO": [(1950, 1953, "Indianapolis Olympians")],
    "KCK": [(1973, 1975, "Kansas City-Omaha Kings"), (1976, 1985, "Kansas City Kings")],
    "LAC": [(1985, 9999, "Los Angeles Clippers")],
    "LAL": [(1961, 9999, "Los Angeles Lakers")],
    "MEM": [(2002, 9999, "Memphis Grizzlies")],
    "MIA": [(1989, 9999, "Miami Heat")],
    "MIH": [(1952, 1955, "Milwaukee Hawks")],
    "MIL": [(1969, 9999, "Milwaukee Bucks")],
    "MIN": [(1990, 9999, "Minnesota Timberwolves")],
    "MNL": [(1949, 1960, "Minneapolis Lakers")],
    "NJN": [(1978, 2012, "New Jersey Nets")],
    "NOH": [(2003, 2005, "New Orleans Hornets"), (2006, 2007, "New Orleans/Oklahoma City Hornets"),
            (2008, 2013, "New Orleans Hornets")],
    "NOK": [(2006, 2007, "New Orleans/Oklahoma City Hornets")],
    "NOJ": [(1975, 1979, "New Orleans Jazz")],
    "NOP": [(2014, 9999, "New Orleans Pelicans")],
    "NYK": [(1947, 9999, "New York Knicks")],
    "NYN": [(1977, 1977, "New York Nets")],
    "OKC": [(2009, 9999, "Oklahoma City Thunder")],
    "ORL": [(1990, 9999, "Orlando Magic")],
    "PHI": [(1964, 9999, "Philadelphia 76ers")],
    "PHL": [(1964, 9999, "Philadelphia 76ers")],
    "PHW": [(1947, 1962, "Philadelphia Warriors")],
    "PHX": [(1969, 9999, "Phoenix Suns")],
    "POR": [(1971, 9999, "Portland Trail Blazers")],
    "ROC": [(1949, 1957, "Rochester Royals")],
    "SAC": [(1986, 9999, "Sacramento Kings")],
    "SAN": [(1977, 9999, "San Antonio Spurs")],
    "SAS": [(1977, 9999, "San Antonio Spurs")],
    "SDC": [(1979, 1984, "San Diego Clippers")],
    "SDR": [(1968, 1971, "San Diego Rockets")],
    "SEA": [(1968, 2008, "Seattle SuperSonics")],
    "SFW": [(1963, 1971, "San Francisco Warriors")],
    "STL": [(1956, 1968, "St. Louis Hawks")],
    "SYR": [(1950, 1963, "Syracuse Nationals")],
    "TOR": [(1996, 9999, "Toronto Raptors")],
    "UTA": [(1980, 9999, "Utah Jazz")],
    "UTH": [(1980, 9999, "Utah Jazz")],
    "VAN": [(1996, 2001, "Vancouver Grizzlies")],
    "WAS": [(1975, 1997, "Washington Bullets"), (1998, 9999, "Washington Wizards")],
}

# Typos / variants seen in awards.json TEAM values.
TEAM_FIX = {
    "Atlanta Haws": "Atlanta Hawks",
    "Cincinnati Royasl": "Cincinnati Royals",
    "Baltimore Bullets (BAA)": "Baltimore Bullets",
}


def abbr_name(code, season_end):
    code = (code or "").strip()
    for lo, hi, name in ABBR.get(code, []):
        if lo <= season_end <= hi:
            return name
    spans = ABBR.get(code)
    if spans:  # outside the listed span: nearest one
        return min(spans, key=lambda s: min(abs(season_end - s[0]), abs(season_end - s[1])))[2]
    return None


def codes_to_names(codes, season_end):
    out = []
    for c in (codes or "").split("/"):
        n = abbr_name(c, season_end)
        if n and n not in out:
            out.append(n)
    return out


def clean_team(name):
    name = (name or "").strip()
    return TEAM_FIX.get(name, name)


# Franchise codes used by nba-player-data's rsStats.json (one code per franchise,
# whatever it was called that season) -> the name it played under.
FRANCHISE = {
    "AND": [(1950, 1950, "Anderson Packers")],
    "ATL": [(1950, 1951, "Tri-Cities Blackhawks"), (1952, 1955, "Milwaukee Hawks"),
            (1956, 1968, "St. Louis Hawks"), (1969, 9999, "Atlanta Hawks")],
    "BAL": [(1948, 1955, "Baltimore Bullets")],
    "BKN": [(1977, 1977, "New York Nets"), (1978, 2012, "New Jersey Nets"), (2013, 9999, "Brooklyn Nets")],
    "BOS": [(1947, 9999, "Boston Celtics")],
    "CHA": [(1989, 2002, "Charlotte Hornets"), (2005, 2014, "Charlotte Bobcats"), (2015, 9999, "Charlotte Hornets")],
    "CHI": [(1967, 9999, "Chicago Bulls")],
    "CHS": [(1947, 1950, "Chicago Stags")],
    "CLE": [(1971, 9999, "Cleveland Cavaliers")],
    "CLR": [(1947, 1947, "Cleveland Rebels")],
    "DAL": [(1981, 9999, "Dallas Mavericks")],
    "DEN": [(1977, 9999, "Denver Nuggets")],
    "DET": [(1949, 1957, "Fort Wayne Pistons"), (1958, 9999, "Detroit Pistons")],
    "DNN": [(1950, 1950, "Denver Nuggets")],
    "DTF": [(1947, 1947, "Detroit Falcons")],
    "GSW": [(1947, 1962, "Philadelphia Warriors"), (1963, 1971, "San Francisco Warriors"),
            (1972, 9999, "Golden State Warriors")],
    "HOU": [(1968, 1971, "San Diego Rockets"), (1972, 9999, "Houston Rockets")],
    "IND": [(1977, 9999, "Indiana Pacers")],
    "INJ": [(1949, 1949, "Indianapolis Jets")],
    "INO": [(1950, 1953, "Indianapolis Olympians")],
    "LAC": [(1971, 1978, "Buffalo Braves"), (1979, 1984, "San Diego Clippers"), (1985, 9999, "Los Angeles Clippers")],
    "LAL": [(1949, 1960, "Minneapolis Lakers"), (1961, 9999, "Los Angeles Lakers")],
    "MEM": [(1996, 2001, "Vancouver Grizzlies"), (2002, 9999, "Memphis Grizzlies")],
    "MIA": [(1989, 9999, "Miami Heat")],
    "MIL": [(1969, 9999, "Milwaukee Bucks")],
    "MIN": [(1990, 9999, "Minnesota Timberwolves")],
    "NOP": [(2003, 2005, "New Orleans Hornets"), (2006, 2007, "New Orleans/Oklahoma City Hornets"),
            (2008, 2013, "New Orleans Hornets"), (2014, 9999, "New Orleans Pelicans")],
    "NYK": [(1947, 9999, "New York Knicks")],
    "OKC": [(1968, 2008, "Seattle SuperSonics"), (2009, 9999, "Oklahoma City Thunder")],
    "ORL": [(1990, 9999, "Orlando Magic")],
    "PHI": [(1950, 1963, "Syracuse Nationals"), (1964, 9999, "Philadelphia 76ers")],
    "PHX": [(1969, 9999, "Phoenix Suns")],
    "PIT": [(1947, 1947, "Pittsburgh Ironmen")],
    "POR": [(1971, 9999, "Portland Trail Blazers")],
    "PRO": [(1947, 1949, "Providence Steamrollers")],
    "SAC": [(1949, 1957, "Rochester Royals"), (1958, 1972, "Cincinnati Royals"),
            (1973, 1975, "Kansas City-Omaha Kings"), (1976, 1985, "Kansas City Kings"), (1986, 9999, "Sacramento Kings")],
    "SAS": [(1977, 9999, "San Antonio Spurs")],
    "SHE": [(1950, 1950, "Sheboygan Red Skins")],
    "STB": [(1947, 1950, "St. Louis Bombers")],
    "TOH": [(1947, 1947, "Toronto Huskies")],
    "TOR": [(1996, 9999, "Toronto Raptors")],
    "UTA": [(1975, 1979, "New Orleans Jazz"), (1980, 9999, "Utah Jazz")],
    "WAS": [(1962, 1962, "Chicago Packers"), (1963, 1963, "Chicago Zephyrs"), (1964, 1973, "Baltimore Bullets"),
            (1974, 1974, "Capital Bullets"), (1975, 1997, "Washington Bullets"), (1998, 9999, "Washington Wizards")],
    "WSC": [(1947, 1951, "Washington Capitols")],
}


def franchise_name(code, season_end):
    for lo, hi, name in FRANCHISE.get((code or "").strip(), []):
        if lo <= season_end <= hi:
            return name
    return None


# ---------------------------------------------------------------------------
# Franchise pages: one page per franchise, under the slug of its current (or, for a
# defunct franchise, its last) name. Every season keeps the name it played under.
def _slug(s):
    import re
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace(".", "")).strip("-")


FRANCHISE_SLUG = {code: _slug(spans[-1][2]) for code, spans in FRANCHISE.items()}
for _c, _s in list(FRANCHISE_SLUG.items()):        # a defunct franchise sharing an active one's name
    if FRANCHISE[_c][-1][1] != 9999 and list(FRANCHISE_SLUG.values()).count(_s) > 1:
        FRANCHISE_SLUG[_c] = f"{_s}-{FRANCHISE[_c][0][0] - 1}-{str(FRANCHISE[_c][-1][1])[-2:]}"
FRANCHISE_NOW = {code: spans[-1][2] for code, spans in FRANCHISE.items()}
ACTIVE = {code for code, spans in FRANCHISE.items() if spans[-1][1] == 9999}
_BY_NAME = {}
for _code, _spans in FRANCHISE.items():
    for _lo, _hi, _name in _spans:
        _BY_NAME.setdefault(_name, []).append((_lo, _hi, _code))


def franchise_of(name, season_end):
    """Franchise code for a team name as it was that season (None if unknown)."""
    spans = _BY_NAME.get(clean_team(name))
    if not spans:
        return None
    for lo, hi, code in spans:
        if lo <= season_end <= hi:
            return code
    return min(spans, key=lambda s: min(abs(season_end - s[0]), abs(season_end - s[1])))[2]


# Eastern Division (to 1969-70) / Eastern Conference (from 1970-71), by franchise code and season end
# year, inclusive spans. Every franchise not listed, and every season outside a listed span, is West.
# Covers the moves that matter for the Conference Finals: Warriors west from 1962-63, Royals east
# 1962-63 to 1971-72, Bullets east from 1967-68, Hawks east from 1970-71, Bucks east 1968-69 to
# 1969-70 and from 1980-81, Bulls east from 1980-81, Rockets east 1972-73 to 1979-80, Spurs east
# 1976-77 to 1979-80, Pistons east from 1978-79, Pacers east from 1979-80, Heat east from 1989-90,
# Hornets (now Pelicans) east 1988-89 to 2003-04.
EAST = {
    "BOS": [(0, 9999)], "NYK": [(0, 9999)], "PHI": [(0, 9999)], "BKN": [(0, 9999)],
    "CLE": [(0, 9999)], "ORL": [(0, 9999)], "TOR": [(0, 9999)], "CHA": [(0, 9999)],
    "ATL": [(1971, 9999)], "CHI": [(1981, 9999)], "DET": [(1979, 9999)], "GSW": [(0, 1962)],
    "HOU": [(1973, 1980)], "IND": [(1980, 9999)], "MIA": [(1990, 9999)],
    "MIL": [(1969, 1970), (1981, 9999)], "NOP": [(1989, 2004)], "SAC": [(1963, 1972)],
    "SAS": [(1977, 1980)], "WAS": [(1968, 9999)],
}


def conference(name, season_end):
    """'East' or 'West' for a team name in a season (division before 1970-71); None if unknown."""
    code = franchise_of(name, season_end)
    if not code:
        return None
    return "East" if any(a <= season_end <= b for a, b in EAST.get(code, [])) else "West"
