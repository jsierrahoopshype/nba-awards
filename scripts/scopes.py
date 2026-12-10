"""Which games a stat line covers, for every row the site shows.

Both scripts/stats.py (which computes the lines from the box score cache and writes
data/stat_lines.json) and scripts/build.py (which only reads that file) call these
functions, so the keys always agree.

Scope strings:
  rs:<se>                regular season (traded players: every team combined)
  po:<se>                full postseason
  fin:<se>               the Finals series only
  cf:<se>                the player's own series just before his Finals (conference / division finals)
  ser:<se>:<A>|<B>       one series, between franchises A and B (names as shown that season)
  win:<start>:<end>      regular-season games between two dates, inclusive
  mon:<se>:<YYYY-MM>+..  regular-season games in those calendar months
  first:<se>:<n>         the first n games his team played (1998-99 "All-Star after 25 games")
  na:<why>               not in the box score data (All-Star game)
  cl:<se>                regular-season clutch only (last 5:00 of the 4th / overtime, within 5), scripts/clutch_stats.py
  pcl:<se>               playoff clutch only, same definition
"""
from datetime import date, timedelta

PLAYOFF_ALL = {"playoff-mvp", "all-playoff-1st-team", "all-playoff-2nd-team", "all-playoff-3rd-team",
               "playoff-rookie-of-the-year", "playoff-sixth-man", "playoff-clutch-player",
               "playoff-defensive-player", "all-playoff-defensive-1st-team", "all-playoff-defensive-2nd-team",
               "all-playoff-defensive-3rd-team", "playoff-hustle-award"}
FINALS = {"finals-mvp", "all-finals-team"}
# the clutch awards show clutch-only lines (data/clutch_lines.json), never the full season / postseason
CLUTCH = {"clutch-player-of-the-year": "cl", "playoff-clutch-player": "pcl"}


def key(scope, pkey):
    return f"{scope}#{pkey}"


def award_scope(slug, se, group=None):
    """Scope of a season-long award row (not weekly / monthly)."""
    if slug in CLUTCH:
        return f"{CLUTCH[slug]}:{se}"
    if slug in FINALS:
        return f"fin:{se}"
    if slug == "conference-finals-mvp":
        if group and group.get("pair"):
            return f"ser:{se}:{group['pair'][0]}|{group['pair'][1]}"
        return f"cf:{se}"
    if slug in PLAYOFF_ALL:
        return f"po:{se}"
    if slug == "all-star-mvp":
        return "na:allstar"
    if slug == "all-star" and se == 1999 and group and group.get("label") in ("East", "West"):
        return "first:1999:25"
    return f"rs:{se}"


def week_scope(start, end):
    return f"win:{start}:{end}" if start and end else None


def month_scope(se, months):
    return f"mon:{se}:" + "+".join(sorted(months)) if months else None


def csv_period_scope(se, period):
    """Retro weekly / monthly picks: Alberto's PERIOD ('1990-10-29' = that Monday's week,
    '1990-11' = that month)."""
    if not period:
        return None
    if len(period) == 10:
        d = date.fromisoformat(period)
        return f"win:{period}:{(d + timedelta(days=6)).isoformat()}"
    return f"mon:{se}:{period}"


def describe(scope):
    """Plain words for the sample a line covers."""
    kind = scope.split(":")[0]
    return {"rs": "Regular season", "po": "Playoffs", "fin": "Finals", "cf": "That series",
            "ser": "That series", "win": "That week", "mon": "That month", "first": "First 25 games",
            "na": "Not in the box score data",
            "cl": "Clutch", "pcl": "Playoff clutch"}.get(kind, "")
