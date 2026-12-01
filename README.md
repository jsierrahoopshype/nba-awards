# nba-awards

HoopsMatic NBA Awards: every NBA award by season, real winners plus Global Rating
"retro" picks for seasons before an award existed and for awards the NBA never gave.

- Live (after the Worker step): https://hoopsmatic.com/awards/
- GitHub Pages: https://jsierrahoopshype.github.io/nba-awards/ (served from `docs/` on `main`)

Every link inside the site is relative, so the same files work under `/nba-awards/` and `/awards/`.
canonical, og:url and the sitemap always point at `https://hoopsmatic.com/awards/...`.
The shared HoopsMatic nav and footer are added by the hoopsmatic.com Worker, as in the
other sections; pages carry their own footer, which hides itself when the Worker's footer is present.

## Build

```
python scripts/fetch_sources.py   # refresh data/source/ from nba-player-data (no keys)
python scripts/build.py           # writes docs/, data/sitemap_lastmod.json, data/build_report.json
python -m unittest discover -s tests -v
```

Only the Python standard library is used.

## Data

| File | What it is |
|---|---|
| `data/source/awards.json` | Real winners (nba-player-data). Its TEAM column is unreliable, so teams come from the files below. |
| `data/source/awardVotes.json` | Real vote finishes (RNK). `Sixth` is read as `Sixth Man`. |
| `data/source/bio.json` | Player roster, used to check every name matches a real player. |
| `data/source/player-headshots.json` | Name -> headshot id. Shown from the transparent `face-fill` set on light grey (the `face2` files have a dark background baked in). |
| `data/source/player_season_teams.json` | Player, season, franchise code, cut down from nba-player-data `rsStats.json`. Source of each player's team(s) that season. |
| `data/raw/gr_historical_awards_3.csv` | Global Rating retro lists (unchanged upload). |
| `data/raw/All-NBA_Global_Rating_-_All-NBA_3rd_Teams_1.csv` | Verified retro All-NBA 3rd Teams 1951-52 to 1987-88 (unchanged upload). |
| `data/real_weekly_monthly.json` | Dated Player of the Week / Month 1983-84 to 2000-01 from Wikipedia (CC BY-SA). One-off pull: `scripts/fetch_wikipedia_raw.py` then `scripts/parse_wikipedia_weekly.py`. |
| `data/sitemap_lastmod.json` | Content hash + lastmod per sitemap URL. A URL's lastmod only moves when its page changes. |
| `data/build_report.json` | Page counts, unmatched names, Wikipedia coverage, notes. |
| `data/team_corrections.json` | Every row where awards.json's TEAM disagreed with the season data, and what is shown instead. |

## Merge rules

Real always wins; retro only fills gaps, and is tagged "Retro".

- Individual awards: real winner(s) + the next four by RNK (ties at the cut kept). No vote data = winner only.
- Retro individual awards show places 1-5 with the winner marked; retro team awards show the five.
- All-NBA 3rd Team 1951-52 to 1987-88 from the verified file. Finals MVP 1951-52 to 1967-68 = All-Finals Team No. 1 (2-5 shown).
- Conference Finals MVP 1951-52 to 2020-21 from every series list ("Division Finals MVP" before 1970-71); real East/West Finals MVP from 2021-22.
- Most Improved 1952-53 to 1984-85, Sixth Man 1974-75 to 1981-82, Clutch 1996-97 to 2021-22, Hustle 2015-16,
  Defensive Player of the Month 2016-17 to 2023-24, All-Star 1998-99 ("All-Star after 25 games", starters and reserves).
- Player of the Week / Month 1983-84 to 2000-01: each dated real winner gets the other conference's No. 1 for the same
  week/month as Retro. Seasons Wikipedia has no table for show the real winners undated, with no retro.
- Retro-only awards (all seasons in the file): Playoff MVP, All-Playoff 1st/2nd/3rd, All-Finals Team, Playoff Rookie of the Year,
  Playoff Sixth Man, Playoff Clutch Player, Playoff Defensive Player, All-Playoff Defensive 1st/2nd/3rd, Playoff Hustle Award,
  All-Defensive 3rd Team ("real teams kept", 2016-17 to 2025-26).
- 1946-47 to 1950-51: real awards only.

## Nightly

`.github/workflows/nightly.yml` runs at 06:20 UTC (and by hand from the Actions tab): downloads the sources, rebuilds,
tests, and commits only if `docs/` changed.

## SEO

Indexed: main page, award pages, season pages, the two hubs, and player pages for anyone with at least one real or
retro award other than the weekly/monthly ones. Every other player page has `noindex, follow` and stays out of
`docs/sitemap.xml`.
