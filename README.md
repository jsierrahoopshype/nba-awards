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
python scripts/fetch_wikipedia_modern.py cache/wiki [current]   # 2001-02 on (or only this season)
python scripts/parse_wikipedia_modern.py cache/wiki             # -> data/wiki_modern.json
python scripts/fetch_boxscores.py cache/boxscores               # aderoa/nba-boxscores, ~400 MB, not committed
python scripts/pbp_stats.py fetch cache/pbp <season end year>   # play-by-play for a season nba-boxscores lacks (needs pyarrow)
python scripts/stats.py cache/boxscores cache/pbp               # -> data/stat_lines.json, data/series_context.json, data/season_openers.json
python scripts/build.py           # writes docs/, data/sitemap_lastmod.json, data/build_report.json
python -m unittest discover -s tests -v
```

build.py reads only committed files, so CI can rebuild and check docs/ has not drifted.

Only the Python standard library is used.

## Data

| File | What it is |
|---|---|
| `data/source/awards.json` | Real winners (nba-player-data). Its TEAM column is unreliable, so teams come from the files below. |
| `data/source/awardVotes.json` | Real vote finishes (RNK). `Sixth` is read as `Sixth Man`. |
| `data/source/bio.json` | Player roster, used to check every name matches a real player. |
| `data/source/player-headshots.json` | Name -> headshot id. Shown from the transparent `face-fill` set on light grey (the `face2` files have a dark background baked in). |
| `data/source/sneakers.json` | Signature Sneakers, the players with a confirmed model: name, brands, number of models, whether his history is complete, page address (`scripts/sneakers.py`). One line under the honors on his player page. If nba-player-data's file can't be read, the committed copy stays. |
| `data/source/player_season_teams.json` | Player, season, franchise code, cut down from nba-player-data `rsStats.json`. Source of each player's team(s) that season. |
| `data/raw/gr_historical_awards_3.csv` | Global Rating retro lists (unchanged upload). Holds Alberto's 4th version (`gr_historical_awards_4.csv`, December 3, 2026) under the old name: Playoff Defensive Player, All-Playoff (Defensive) teams and All-Defensive teams re-picked; All-Playoff and All-Defensive teams are now by position (NOTE "G; by position"), shown next to each name. |
| `data/raw/All-NBA_Global_Rating_-_All-NBA_3rd_Teams_1.csv` | Verified retro All-NBA 3rd Teams 1951-52 to 1987-88 (unchanged upload). |
| `data/real_weekly_monthly.json` | Dated Player of the Week / Month 1983-84 to 2000-01 from Wikipedia (CC BY-SA). One-off pull: `scripts/fetch_wikipedia_raw.py` then `scripts/parse_wikipedia_weekly.py`. |
| `data/bbref_weekly_monthly.json` | From Basketball-Reference's award pages (pow, pom, rom: one request each), `scripts/parse_bbref_weekly.py`. `seasons`: dated Player of the Week / Month for the six seasons Wikipedia lacks (weekly 1991-92, 1993-94, 1994-95, 1998-99, 1999-00, 2000-01; monthly 1991-92, 1993-94, 1994-95). `split`: East / West as published, for the 2001-02-on seasons Wikipedia has no complete table for (weekly 2001-02 to 2006-07, monthly 2014-15 and 2022-23, Rookie of the Month 2011-12); used only when as complete as awards.json. |
| `data/wiki_modern.json` | Dated East/West Players of the Week, Players / Rookies / Defensive Players of the Month, 2001-02 on, from Wikipedia season pages. The nightly job refreshes the current season; `updated` is the day a season's rows last changed (shown as "Updated" under Latest awards). A season where Wikipedia lists fewer winners than awards.json uses Basketball-Reference's list if that is complete, else the awards.json list (undated). |
| `data/manual_awards.json` | Real awards missing from awards.json (Hustle 2021-22 Marcus Smart, 2024-25 Draymond Green; NBA.com). Merged only when awards.json lacks the row. |
| `data/stat_line_sources.json` | Where each season's lines came from: `boxscores` (aderoa/nba-boxscores) or `pbp` (Ramiro Bentes' public play-by-play, `scripts/pbp_stats.py`, for seasons nba-boxscores doesn't have yet; labeled "from play-by-play" on the site). nba-boxscores replaces play-by-play automatically once it has the season. |
| `data/series_context.json` | Per (sample, player): team, series opponent and result for Finals / conference finals / one series, or how far the team went for the full postseason. Rounds come from the bracket (the Finals hold the last game; a series sits one round before its winner's next series), not the gameId round digit, which is 0 or mixed in many seasons. Rows the box scores can't place are listed in `data/stat_lines_report.json` (`series_not_found`). |
| `data/clutch_lines.json` | Clutch-only lines (last 5:00 of the fourth or overtime, score within five) for Clutch Player of the Year (`cl:<se>`) and Playoff Clutch Player (`pcl:<se>`), 1996-97 on, from Ramiro Bentes' public play-by-play: `scripts/clutch_stats.py`, run by the `clutch-lines` workflow (by hand) and for the current season by the nightly job. Blocks / steals are null for seasons whose play-by-play does not record them (blocks 2017-18 to 2021-22 regular season). `data/clutch_lines_report.json` compares the clutch games and points with Alberto's CSV notes. |
| `data/stat_lines.json` | Totals per (sample, player) from aderoa/nba-boxscores, see `scripts/scopes.py` for the samples (regular season, playoffs, Finals, one series, one week or month). Steals, blocks and turnovers are null before 1983-84; any missing number makes that stat n/a. |
| `data/voting_results.json` | Official NBA voting results pages, 2013-14 on, each checked by hand. |
| `data/search_aliases.json` | Nicknames for the search box (SGA, Shaq, MJ, Sonics...). |
| `data/sitemap_lastmod.json` | Content hash + lastmod per sitemap URL. A URL's lastmod only moves when its page changes. |
| `data/build_report.json` | Page counts, unmatched names, Wikipedia coverage, notes. |
| `data/team_corrections.json` | Every row where awards.json's TEAM disagreed with the season data, and what is shown instead. |

## Merge rules

Real always wins; retro only fills gaps, and is tagged "Retro".

- Individual awards: real winner(s) + the next four by RNK (ties at the cut kept). No vote data = winner only.
- Retro individual awards show places 1-5 with the winner marked; retro team awards show the five.
- All-NBA 3rd Team from the verified file (1951-52 to 1987-88; shown from 1973-74, see the cutoff below). The file's Finals MVP 1951-52 to 1967-68 (All-Finals Team No. 1) is cut by the same rule.
  The All-Finals Team itself is not a public award: no page, counts or listings (`HIDDEN` in build.py); `all-finals-team/` is a noindex stub to Finals MVP.
- Conference Finals MVP 1951-52 to 2020-21 from every series list ("Division Finals MVP" before 1970-71); real East/West Finals MVP from 2021-22.
- Most Improved 1952-53 to 1984-85, Sixth Man 1974-75 to 1981-82, Clutch 1996-97 to 2021-22, Hustle 2015-16,
  Defensive Player of the Month 2016-17 to 2023-24, All-Star 1998-99 ("All-Star after 25 games", starters and reserves).
- Player of the Week / Month 1983-84 to 2000-01: each dated real winner gets the other conference's No. 1 for the same
  week/month as Retro. Seasons Wikipedia has no table for show the real winners undated, with no retro.
- Retro-only awards (all seasons in the file): Playoff MVP, All-Playoff 1st/2nd/3rd, Playoff Rookie of the Year,
  Playoff Sixth Man, Playoff Clutch Player, Playoff Defensive Player, All-Playoff Defensive 1st/2nd/3rd, Playoff Hustle Award,
  All-Defensive 3rd Team ("real teams kept", 2016-17 to 2025-26).
- Retro cutoff (`RETRO_CUTOFF` in build.py, applied once to the model before any page is built): no retro pick on
  ANY award before 1973-74, the first season blocks and steals were tracked (December 10, 2026; it widened the
  December 2 cutoff, `RETRO_FROM_2026_12_02`, from ten awards to all). Alberto's CSV is not edited; the filter is in
  the build. Official NBA winners are never removed, so 1946-47 to 1972-73 show official awards only, and the retro
  Finals MVP 1951-52 to 1967-68 (All-Finals ranking) is gone. Player pages left with no listing become noindex stubs:
  those from the December 2 cutoff point at `players/` (`retro_cutoff_player_stubs` in `data/build_report.json`);
  those from the 1973-74 rule point at the section root, and the hoopsmatic.com Worker 301s their URL to `/awards/`
  (`retro_cutoff_player_redirects`; the Worker keeps its own copy of that list, `AWARDS_GONE_PLAYERS`).
- A player page left with nothing because its honors were somebody else's (corrected in nba-player-data) becomes a noindex
  stub to `players/` too: add it to `CORRECTED_PLAYERS` in build.py (`corrected_player_stubs` in the report).
- A player whose name was misspelled: one line in `RENAMED_PLAYERS` (names.py), old spelling to right spelling. The site shows
  the right name whichever one the awards data has, and his old address becomes a noindex stub to his page, never in the
  sitemap and never over a real page (`renamed_player_stubs` in the report).

## Pages

- Team selections are one page per family (`all-nba-team/`, `all-defensive-team/`, `all-rookie-team/`, `all-playoff-team/`,
  `all-playoff-defensive-team/`), 1st/2nd/3rd sections per season. Each old per-team URL is a noindex stub with a meta refresh
  to the family page (`#first-team`, `#second-team`, `#third-team`: the newest season's team) and a canonical to it.
- Award leaderboards: Official / Retro / Total, ranked by Total, then Official, then name; every header sorts (awards.js).
  An award with no retro pick in any season, or no official winner in any season, shows # / Player / Wins only.
  The leading value in each number column gets a light tint.
- Stat lines leave out a missing stat (label and value). No minutes per game anywhere. In each season block the best
  value per stat gets a light background tint, not bold (ties: all; one player listed: none).
- Player pages open grouped by award (playoffs, regular season, weekly and monthly); a By award / By season switch
  swaps views in place and keeps `?view=season` in the URL. Without JS the By award view shows. Every honor is a
  compact row: season, team that season, the context (series opponent and result for Finals and conference finals
  honors, how far the team went for playoff honors) and the stat line for that sample.
- Look: DM Sans (served from hoopsmatic.com/fonts) over the system sans-serif stack, no monospace; body 16px,
  secondary 14px, nothing under 13px; every text color at least 4.5:1; Retro is the word in small muted text.

## Counting honors

Career accolade leaders count one honor per player per award, season and week/month. Co-winners each get one,
East and West weekly winners each count, vote finishes and retro places 2-5 never count. The default view is
Official + Retro without weekly/monthly awards (rendered in the HTML); "Official" and "Biggest Retro gains" are the
other views. Each row shows at most 3 headline honors; the full breakdown sits behind "All honors".

## Nightly

`.github/workflows/nightly.yml` runs at 06:20 UTC (and by hand from the Actions tab): downloads the sources, rebuilds,
tests, and commits only if `docs/` changed.

## SEO

Indexed: main page, award pages, season pages, the two hubs, and player pages for anyone with at least one real or
retro award other than the weekly/monthly ones. Every other player page has `noindex, follow` and stays out of
`docs/sitemap.xml`.
