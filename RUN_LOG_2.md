# Autonomous Run 2: what was done, and why

This file is the plain-English record of Autonomous Run 2, written for Ryan to read after the run. Everything
here happened on the branch `auto-run-2`, made from `main` at 69903f0 (which already holds Run 1). Nothing was
pushed, and `main` was not touched.

Contents:
0. Start check and Ryan's amendments
1. Step 1: accent-blind search and the help dictionary
2. Step 2: the Almanac card in HTML
3. Step 3: shot maps
4. Step 4: Compare
5. Step 5: goalie stats
6. Step 6: sorting
7. Step 7: docs
8. Step 8: visual check and independent reviews
9. Decisions made without Ryan
10. Installs
11. What isn't finished
12. Ryan's next steps
13. Learn it later

## 0. Start check and Ryan's amendments

- Dec 9, 2026: `main` was clean and equal to `origin/main` (both 69903f0); `git fetch --dry-run` showed nothing
  new on GitHub. `auto-run-1` was already merged into `main`, so Run 2 starts from Run 1's work.
- The full test suite passed before any change: 114 passed in 2 minutes 48 seconds.
- `.claude/launch.json` (the app launcher the browser preview uses) already existed, and
  `git check-ignore -v` confirmed it is ignored (`.gitignore` line 29, `.claude/`), so it can't end up in a commit.
- The stash `stash@{0}` from before Run 1 was left alone.

Ryan's three amendments to the plan (they override anything else in this file):

1. **Shot map data comes only from the NHL play-by-play.** The new files `app_data/shot_cells.csv` and
   `app_data/goal_cells.csv` are built for every season (2021-22 to 2026-27) from the NHL play-by-play
   (`data/pbp_raw/`, read through `xg.game_shots`, which turns every shot so the shooting team attacks the net at
   (+89, 0), with xg.py's penalty-shot flag). `data/shots_2021-2025.parquet` (MoneyPuck's shot file) is not read
   anywhere in step 3. Why: with cells of 2.5 to 3 feet, a cell holding one shot pins the location of a single
   MoneyPuck shot, which would amount to republishing MoneyPuck's shot-level data. The checker
   (`check_shot_cells`) compares cell totals to the NHL play-by-play counts per player-season, exactly, and never
   to `shot_totals.csv`. The differences against `shot_totals.csv` (the MoneyPuck-based totals the card's numbers
   use) are measured and written in this log, not tested. The map's legend shows its own totals and
   "Source: NHL play-by-play".
2. **Goalie totals get a second check against the NHL:** one read-only NHL API call for the current 2026-27
   goalie season totals, compared through the latest boxscore date for every goalie with 5 or more games. The
   response is not saved in any tracked file. The Nov 10 club stats comparison stays as another check.
3. **launch.json** must be ignored by git before it is used (it is; see above).

## 1. Step 1: accent-blind search and the help dictionary

**The problem.** Streamlit's own search inside a dropdown matches only the exact letters of a label, so typing
"Stutzle" couldn't find "Tim Stützle". Run 1 worked around it by adding the plain spelling after the name in the
list ("Tim Stützle (OTT, C) · Tim Stutzle"). It worked, but it looked odd, and the Latest forecast's name box and
the Franchise pickers didn't have it.

**What was built**

- `src/public_search.py` (standard library + Streamlit, safe for the live site):
  - `fold(text)`: Unicode NFKD (splits "ü" into "u" plus an accent mark), drop the accent marks, then casefold (a
    stronger lowercase). A few letters NFKD can't split (ø, ł, æ, ß, ...) are mapped first with Run 1's
    `public_names.FOLD_EXTRA`, so "nygard" finds "Nygård" and "maatta" finds "Määttä".
  - `matches(query, text)`: every word of the query must appear in the folded text, so "tim stu" works too.
  - `player_search(...)`: a search box ("Type part of a name") that filters the list below it. Empty search: the
    whole list in the page's order (Streamlit's own type-to-search still works inside it). No match: a short note
    ("No player matches ... accents and capitals don't matter") and no list. Exactly one match: it is picked for
    you. Names always show their real accents; only the matching ignores them.
- Used on every player search: the Almanac (first player), Compare (second player), the local Forecast Players tab,
  the Latest forecast leaderboard's name box (it already was a text box; it now matches with `matches`, and shows
  the no-match note), and the Franchise page's swap and replace pickers (inside the pencil and X menus; the menu
  keys are unchanged, so their styling still applies).
- The " · Tim Stutzle" alias is gone from every page. `public_names.search_alias` itself stays in src/ (add-only
  rule) but no page calls it now.
- `src/public_help.py`: the site's one help dictionary. The Latest forecast's 29 entries, the points-per-game text
  and the report card's texts moved there unchanged (the page reads them from there). New plain-language entries
  for every card row, the card header and shot panel, every Simulator and Franchise table column and metric, the
  local ratings table, and the goalie stats (step 5). Labels that mean different things in different places get a
  context: "G" on the Latest forecast is goals so far, "sim:G" is goals in a simulated season, "card:Goals" is goals
  per 60 minutes at 5-on-5.
  - `help_for(label, context)` finds the entry; `with_help(columns, config, context)` adds hover text to a table's
    column settings and keeps any formatting already there.
  - Every Simulator and Franchise table now goes through a small `_table` helper, and every metric through
    `_metric`, so they all get hover text; the local Forecast ratings table too.
  - Test switch: with `HOCKEY_HELP_STRICT=1` a header without an entry raises an error instead of showing no help.

**Tests**

- `tests/test_search.py` (24 tests): the rule ("stu", "stutzle", "Stü", "STÜTZLE", "tim stu", an accented query
  finding a plain name, non-matches, the empty query); on each page, run like Streamlit runs it: the Almanac and
  Compare (the four Stützle queries, "lafreniere", the no-match note, a single match picked for you), the Latest
  forecast leaderboard (the four queries and "lafreniere", and the no-match note), the local Forecast Players tab
  (private tier) and a Franchise picker (Ottawa). Each also checks that the list shows the real spelling and no
  plain-letter alias.
- Run 1's `test_almanac_search_finds_stutzle_by_plain_letters` was replaced by a stricter version: typing
  "Stutzle" leaves only labels with "Tim Stützle", and no label carries the alias any more.
- `tests/test_help.py` (9 tests): every card and compare label has an entry; with the strict switch on, the
  Almanac, the Latest forecast (Team, Players, Goalies, report card), a one-season and a 10,000-season Simulator run,
  the Franchise page (lines, a played season, a box score, the lineup impact) and, privately, the Progression tab
  run without error, and every table header Streamlit receives carries help text; a source check that no
  Simulator or Franchise table bypasses the helper.

**Decisions**

- The search box sits above a list (two widgets) rather than replacing the list, because Streamlit's dropdown can't
  take a custom matching rule. The label of the list stays fixed while it filters, so Streamlit keeps the user's
  pick when the query changes and the pick still matches.
- The "Players sitting out" multiselects on the Simulator and Franchise pages were left as they are: they list one
  team's players at a time (or a short list), and Ryan's list names the searches, not these.
- In the Franchise pickers a single match is not picked automatically (picking there swaps players at once, so it
  waits for a click).

## 2. Step 2: the Almanac card in HTML

**What was built**

- `src/card_html.py` (pandas + standard library, safe for the live site): the card as one block of HTML with its
  own CSS, shown with `st.html`. It replaces the matplotlib picture on the Almanac page; `player_card.draw_card` is
  untouched and still used by the notebooks.
  - Header across the top: photo (the same gray circle and NHL photo or silhouette as before), name, team ·
    position · season · age, draft, the GP G A P TOI/GP line, the in-progress note, WAR and the two ranks, and the
    small-sample note for players under the minutes line. The old page showed the name twice (photo strip and card);
    now once.
  - Two columns, up to about 1,400 px wide: left = the shot map with its totals, then Skating and shot (NHL EDGE)
    and Clutch; right = Value, Scoring, Playmaking, Defense, Stuff. Under 900 px wide the columns stack (mobile
    isn't optimized, but it doesn't break).
  - Percentile bars in the card's blue-to-red scale. `percentile_color` rebuilds matplotlib's colormap in plain
    Python (a 256-color table between #2a78d6, #f0efec and #e34948), and a test checks it gives the same color as
    `player_card.DIVERGING` at every percentile from 0 to 100.
  - Gray rows, the "(style)", "(team context)", "(pre-2024-25)" and "(not repeatable)" notes, the faint card for
    players under the minutes line, the in-progress note and the Clutch note ("Added after the season...") all work
    as before.
  - Every label (rows, header stats, WAR, ranks, draft, the shot panel, "Percentiles") has a hover tooltip from the
    shared help dictionary. The tooltips are CSS (a dark box on hover or keyboard focus), not the browser's slow
    native one.
  - `src/shot_map.py`: the shot map as an SVG drawing (no matplotlib), embedded as an image because Streamlit's
    `st.html` removes inline SVG. Step 3 gives it its new data, colors and squares; in step 2 it drew the old 5 ft
    cells.
- `app_pages/almanac.py`: the search, the pick list and the season sit side by side in one row; the page is wider
  (1,440 px) only on this page; the card is `st.html(card_html(...))`. The page no longer imports matplotlib.

**Proof that the numbers didn't change** (`tests/test_card_html.py`, public tier, about 40 seconds):

- For 240 player-seasons (48 per finished season, seeded) and every one of the 812 player-seasons of 2026-27, the
  test draws the old matplotlib card, reads every piece of text on it, and checks that:
  1. every number on the old card (values, percentiles, WAR, ranks, the stat line, TOI as m:ss, the shot panel,
     the notes) appears on the HTML card at least as often;
  2. row by row, matched by label, the value and the percentile are the same text (22 rows, 25 when Clutch shows).
- Faint cards and missing values ("–") are covered, and a negative test shows the check fails if one percentile or
  one value is changed.
- AppTest opens the Almanac page and shows the card for 10 varied player-seasons: McDavid 2025-26 (star),
  Seider 2025-26 (defenseman), Makar 2021-22, Ovechkin 2021-22, Stützle 2026-27 (accented name, season in progress),
  Lafrenière 2022-23, Schaefer 2026-27 (rookie defenseman), Demidov 2026-27 (rookie forward), Lafferty 2025-26 (14
  shots, low volume) and Celebrini 2024-25 (rookie season).
- Screenshots at 1440 x 900 (plus a full-length version of each): `/tmp/run2_shots/step2_<player>_<season>.png`.
  Before-pictures of the old card: `/tmp/run2_shots/before_*.png`.

**Decisions**

- The map sits top-left and the Value rows top-right, so the two things a visitor looks at first are both above
  the fold at 1440 x 900.
- Tooltips use a `data-tip` attribute and CSS rather than the `title` attribute, to avoid showing two tooltips at
  once. An `aria-label` carries the same text for screen readers.
- The shot map is an `<img>` with an SVG data URI: Streamlit's HTML sanitizer strips `<svg>` from `st.html`, but
  keeps images (the same trick the photos use with CSS backgrounds).
- The Almanac reloads the new src modules (public_help, public_search, shot_map, card_html) on every run, like it
  already did for player_card and compare, so a pushed change shows up without restarting the live app.
