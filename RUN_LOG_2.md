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
14. Polish pass (Ryan's 7 requests, after the reviews)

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

## 3. Step 3: shot maps

**Diagnosis of the old map** (matplotlib, `player_card._shot_map`, still used by the notebooks):

- It blurred the counts (a Gaussian, 1 square wide) and then divided by the player's own busiest square
  (`dens / dens.max()`). So the darkest color meant "his busiest spot", whether that spot had 4 shots or 40: a
  14-shot player looked as hot as McDavid, and the blur spread color into squares he never shot from.
- Squares were 5 ft, covering only the offensive zone, with no own-half view and no legend.
- The colormap ran from pale to a lemon yellow at the top.

**The new map** (`src/shot_map.py`, an SVG drawing, no matplotlib):

- Half-rink view (center line to the end boards, net at the top, the shooter's left on screen left), plus a small
  inset of his own half, and a legend underneath (color bins, square size, goal marker, the map's own totals,
  "Source: NHL play-by-play").
- 3 ft squares drawn edge to edge (a quarter-pixel overlap, crisp edges), no blur: an empty square stays empty.
- Every goal is its own dot (dark center, white ring: readable on white and on dark red); several goals in one
  square are nudged apart.
- **Colors** by how many unblocked attempts came from a square, the same bins for every player and season:

  | attempts | hex | share of player squares (all seasons) |
  |---|---|---|
  | 1 | #fbe1df (pale pink) | 77.3% |
  | 2 | #f2a29c (light red) | 15.3% |
  | 3-4 | #e34948 (red) | 6.0% |
  | 5-7 | #a8191f (deep red) | 1.2% |
  | 8-11 | #d9622b (orange) | 0.20% |
  | 12+ | #c9962f (muted amber) | 0.04% (about 1 square in 2,500) |

  The league map (every player added up) has its own bins with the same colors: 1-24, 25-99, 100-249, 250-599,
  600-1,199, 1,200+ (amber = 0.22% of league squares in full seasons). A test checks that no color is in the
  yellow hue range.
- **League map**: before a player is picked, the Almanac shows "Where the whole league shoots from", with a season
  choice (default: the latest full season, 2025-26). For 2026-27 it says the colors are lighter because the
  season is still being played (the scale is the same for every season, on purpose).

**The data** (Ryan's amendment 1: only the NHL play-by-play):

- New `src/shot_cells.py` and new notebook 38 (`notebooks/38_shot_cells.ipynb`, run fresh in 27 seconds). They
  read `data/pbp_raw/<season>/` for 2021-22 to 2026-27 through `xg.game_shots` (the same parser and orientation as
  notebooks 34 and 35, read-only), count unblocked attempts and goals per player, season and 3 ft square, and
  write three new tracked files:
  - `app_data/shot_cells.csv` (playerId, season, gx, gy, attempts): 445,267 rows, 9.2 MB;
  - `app_data/goal_cells.csv` (playerId, season, gx, gy, goals): 39,853 rows, 0.8 MB;
  - `app_data/shot_cells.json`: source "NHL play-by-play", the grid, and each season's through date, games,
    attempts, goals and players.
- `data/shots_2021-2025.parquet` (MoneyPuck's shot file) is not read anywhere in step 3; a test checks the step 3
  code doesn't name it. `shot_grid.csv` and `shot_totals.csv` are untouched.
- 2026-27 stops at the cards' date (Dec 7, 485 games), so the map and the card cover the same games.
- Orientation check in notebook 38: 97.7% of attempts are in the attacking half, and Ovechkin's 2021-22 attempts
  lean to his left (+y), busiest at the top of the left faceoff circle.
- **Why 3 ft, not 2.5 ft**: the NHL records whole feet, so a 3 ft square always holds 3 x 3 possible spots, while
  2.5 ft squares alternate between 2 and 3 (a striped look on busy maps). Sizes were close (9.8 vs 9.2 MB).
- **The allowlist** (`shot_cells.check_shot_cells`): exact columns, whole numbers, squares on the grid, no
  duplicates or empty squares, goals never more than attempts, meta keys exact, source must be "NHL play-by-play",
  no MoneyPuck shot-file column names (xGoal, xCord, shotWasOnGoal, arenaAdjusted..., and so on) in any column or
  meta key, meta totals equal the tables. With the play-by-play counts given, every player-season's squares must add
  up to the play-by-play's own attempts and goals **exactly** (5,502 player-seasons, all exact).

**Differences from `shot_totals.csv`** (logged, not tested; the numbers above the map still come from
shot_totals, which is MoneyPuck's count for 2021-22 to 2025-26 and the play-by-play's for 2026-27). Play-by-play
minus shot_totals, per player-season:

| season | player-seasons | differ | mean | mean of abs | max abs | goals differ | goals max abs |
|---|---|---|---|---|---|---|---|
| 2021-22 | 992 | 108 | +0.14 | 0.32 | 47 | 27 | 2 |
| 2022-23 | 941 | 97 | +0.04 | 0.20 | 27 | 23 | 2 |
| 2023-24 | 908 | 179 | +0.06 | 0.23 | 4 | 18 | 2 |
| 2024-25 | 913 | 309 | +0.10 | 0.46 | 6 | 30 | 2 |
| 2025-26 | 937 | 341 | +0.09 | 0.52 | 8 | 15 | 1 |
| 2026-27 | 811 | 0 | 0 | 0 | 0 | 0 | 0 |

The big gaps are name mix-ups between players who share a last name on the same team: Seth and Caleb Jones (CHI,
47 attempts in 2021-22 and 27 in 2022-23) and Jack and Erik Johnson (16 in 2021-22). The NHL's ids are used. When
a card's map totals differ from the numbers above it, the legend says so ("The totals above the map use
MoneyPuck's count, which can differ by a shot or two").

**Weekly**: `almanac_season.export_season(..., shots=None)` gained an add-only `shots` argument. With it, the
in-progress season's rows of the three new files are replaced (built and checked against the play-by-play counts
before anything is written; other seasons checked unchanged). Notebook 35's export cell now passes
`shots=shots26` (a source edit only; notebook 35 was NOT run). Ryan's next notebook 35 run refreshes the 2026-27
squares. One side effect to know: notebook 35's saved 2025-26 parser check is keyed on a hash of `xg.py` and
`almanac_season.py`, so the next run redoes that check once (about 10 seconds, nothing changes).

**Tests** (`tests/test_shot_cells.py`): the committed files pass and add up, the size budget (under 20 MB), 12
refusal cases, exact play-by-play totals (an off-by-one attempt or goal fails), the export with and without
`shots` (a copy of app_data; the in-progress season replaced, every other season equal), notebook 35's call, the
colors, the drawing (every square and goal drawn once), the league map on the empty Almanac. Private: the files
equal a fresh rebuild from `data/pbp_raw`, square for square, with exact per player-season totals.

**Screenshots**: before `/tmp/run2_shots/before_{mcdavid_2025-26, seider_2025-26, lafferty_2025-26,
stutzle_2026-27}.png` and `before_almanac_empty.png`; after `/tmp/run2_shots/after_*.png` for the same four players
(each with a `_full.png`) and `after_league_map.png`. Checked: McDavid's map is dense around the net with an amber
square in the slot; Lafferty's (14 attempts) is a few pale squares, no longer as dark as a star's; the league map
shows the slot and the faceoff circles.

## 4. Step 4: Compare

**What changed**

- The switch ("Compare with another player") now sits **above** the card, right under the player and season
  pickers; the second player's search, pick list and season sit in a row under it. The comparison replaces the
  card while it's on (as before).
- New `card_html.compare_html` (the comparison is built from the card's own pieces: the same percentile bars,
  colors, tooltips, gray rows, suffixes and notes). The header shows **both photos**, names, team, position,
  season, age, the stat line, WAR and rank. Every rated card row (25, the same as the card, including NHL EDGE and
  Clutch) shows both values and both percentile bars.
- **The marker**: the value in bold and a small red ▲ on the higher percentile, compared as shown (whole numbers).
  Equal percentiles get no mark. Gray rows (style, team context, and takeaways/giveaways across the 2024-25 change)
  are never marked.
- **Lower-is-better stats**: `player_card.percentile_in` already turns them around (a lower value gets a higher
  percentile), so "higher percentile = better" holds for every rated row, and the marker follows the percentile.
  The card has no rated lower-is-better row today (On-ice xGA/60 is lower-is-better but gray, team context), so a
  test uses a made-up "low" row, and another checks on the real cards that every row's percentile moves the right
  way with its value within each season and position (Spearman above 0.95 or below -0.95).
- Seasons can differ (each player is compared with qualified players at his own position in his own season; the
  existing notes still show for different positions, the 2024-25 tracking change and small samples). A 2026-27
  player's Clutch rows show "–" with the in-progress note.
- `src/compare.py` is unchanged (add-only rule); the page now uses only its `compare_notes`.

**Tests** (`tests/test_compare_html.py`): the marker on higher, lower and tied percentiles, missing values and gray
rows; the made-up lower-is-better row; the real data's directions; every row of the HTML against the card's own
rows; different seasons and the in-progress Clutch note; AppTest loads 5 pairs (McDavid vs Draisaitl 2025-26,
Makar 2021-22 vs Quinn Hughes 2025-26, Stützle 2026-27 vs Stützle 2025-26, Schaefer 2026-27 vs Seider 2021-22,
Lafferty vs McDavid 2025-26) and checks the switch comes before the card.

**Screenshots**: `/tmp/run2_shots/step4_*.png` (plus `_full.png`), all 5 pairs.

**Decision**: the header stat line (GP, G, A, P, TOI/GP) isn't marked: those have no percentile, and the marker
rule is "higher percentile". The old table bolded the higher goal, assist and point totals; now the stat line sits
in each player's header.

## 5. Step 5: goalie stats

**Result: GSAx passed its check and is published.** Pearson r = **0.988** between our GSAx and MoneyPuck's (47
goalies with 300+ shots against, through Dec 7), Spearman 0.988; no goalie ranked more than 10 places from
MoneyPuck's rank (the largest gap is 2). League scale factor k = **0.9948**.

**What was built**

- `src/goalie_stats.py` (private build): per goalie, from the saved NHL boxscores
  (`data/schedule_raw/2026-27/boxscores/`) through the Almanac's date (Dec 7, 485 games): GP (time on ice above
  0:00), GS, W-L-OTL (decisions W, L, O), saves, shots against, goals against, SV% (saves / shots against) and GAA
  (goals x 60 / minutes). A traded goalie's team is his latest one; his totals include both teams.
- `src/goalie_xg.py` (private build): notebook 34's chosen LightGBM (15 leaves, rate 0.03, 760 trees, its other
  settings, seed 34), trained exactly as in notebook 34 on 566,545 non-penalty attempts from 2021-22 to 2025-26 with
  `xg.feature_frame` (its leak guard included), applied to the 40,052 attempts of 2026-27 that a goalie faced (goalie
  in net, no penalty shots). The goalie is the play-by-play's `goalieInNetId`; `goalie_rows` walks the same events
  as `xg.game_shots` and the two are checked to line up event by event (xg.py is unchanged, so notebook 35's parser
  hash is unchanged). GSAx = k x expected goals against - goals against; it adds up to 0 over the league.
- `src/public_goalies.py` (pandas only, used by the page): the allowlist (exact columns playerId, name, team, gp, gs,
  w, l, otl, saves, shots_against, ga, sv_pct, gaa, gsax; exact meta keys; whole-number counts; GS <= GP;
  W + L + OTL <= GP; saves <= shots against; SV% equal to saves / shots against; NHL team codes; plain-letter names;
  a word guard against MoneyPuck goalie-file words such as xGoals, flurry, danger, rebound, unblocked, icetime,
  freeze; GSAx present exactly when meta says it's published), `write_goalies` (a temporary folder, read back,
  checked, then one rename; never overwrites), `read_latest` (skips a folder that fails).
- Notebook 37 (`notebooks/37_goalie_stats.ipynb`, run fresh with nbconvert, about 1 minute): builds the stats,
  checks them, trains the model, computes GSAx, runs the private MoneyPuck check, decides, writes
  `app_data/goalies/2026-12-07/` (goalies.csv for 81 goalies, meta.json). Weekly, after notebook 36. It downloads
  nothing unless `FETCH_NHL = True`. Notebook 29 is unchanged.
- The page (`app_pages/latest_forecast.py`): the Team view's goalie table and the Players tab's Goalies view now show
  GS, W-L-OTL, saves, shots against, GP, SV%, GAA and GSAx, with GP right before the rate stats, and every header's
  hover text (SV%, GAA, GSAx) ends with "Small samples are noisy...". The Goalies view lists goalies who played,
  sorted by GSAx, then the rest. The caption "Goalie projections aren't published yet." is replaced only in those two
  places (by a note on the stats, their date and source, small samples, and "The forecast doesn't project goalie
  stats."). Without a goalie folder the page shows exactly what it showed before (tested).

**Checks of the basic stats**

- Against the NHL stats API (amendment 2: one read-only request,
  `api.nhle.com/stats/rest/en/goalie/summary`, aggregated over games through Dec 7, saved privately in
  `data/current_raw/goalie_summary_through_2026-12-07.json`, never tracked): of the 67 goalies with 5+ GP, **65 are
  identical** in GP, GS, W, L, OTL, saves, shots against, GA and minutes. Two differ by 1-2 shots and saves (Juuse
  Saros 570/623 vs the NHL's 572/625, and playerId 8477968 316/364 vs 317/364): almost surely scoring changes the NHL
  made after our boxscores were saved. GA, wins and minutes still match.
- Against the club stats notebook 29 saved on Nov 10 (per goalie per team, games before that day): **76 of 76
  identical**.
- Found while checking: in 5 games the NHL counts a goal against that isn't a shot on goal (an own goal, for
  example), so "saves + GA = shots against" doesn't always hold. The allowlist checks saves <= shots against and
  GA >= shots against - saves instead, and the Shots against hover text says so.

**Hockey check** (top and bottom 5 by our GSAx, 300+ shots): top Wallstedt (MIN), Hofer (STL), Sorokin (NYI), Fowler
(MTL), Ullmark (OTT); bottom Vejmelka (UTA), Gibson (DET), Cossa (UTA), Allen (NJD), Dostal (ANA). Each is within
2 places of MoneyPuck's rank. GSAx and SV% agree (r = 0.91), with GSAx adjusting for shot difficulty. Because both
GSAx numbers subtract the same goals, the correlation is partly shared; the expected goals against alone correlate
at r = 0.996, so the two models agree on shot difficulty too.

**Privacy**: no MoneyPuck number is in any public file. Notebook 37's outputs (tracked) show our numbers and the
ranks only; MoneyPuck's own GSAx values are never printed (an early run printed them; that cell was changed and the
notebook rerun before anything was committed).

**Housekeeping**: the first notebook 37 run hit a bug in my read-back check (it compared the temporary folder's
name with the date) and left `app_data/goalies/.2026-12-07.partial`. I moved it out of the repo to the session
scratchpad (`/private/tmp/claude-501/s/379872192569/scratchpad/leftover/`), not deleted, fixed the check, and reran.

**Tests** (`tests/test_goalies.py`): the committed folder passes and adds up; 12 refusal cases; never overwrite and
skip a bad newer folder; the Team view's goalie table (GP right before SV%, the small-sample note, the old caption
gone), the Goalies view (sorted by GSAx, Wallstedt's numbers equal the file), and the page without goalie stats
(old caption back). Private: the stats equal summed boxscore lines; 5+ goalies match the NHL's totals exactly; the
GSAx rebuild from the play-by-play gives the published numbers.

## 6. Step 6: sorting

**What changed** (`app_pages/latest_forecast.py`):

- The team roster and the Players leaderboard now open sorted by **real points so far, then projected season
  points** (both descending).
- Every "50 (40-60)" column holds the projected **number** and only *shows* the text, through a pandas Styler
  (`shown_as`: one fixed format string per cell, braces escaped, so pandas never treats the text as data). Streamlit
  sorts a styled table by the underlying numbers, so clicking "Proj P" now sorts 77, 60, 50, 48, ... instead of as
  text. The leaderboard's "So far" (G-A-P) works the same way: it shows "18-51-69" and sorts by points (69).
- The leaderboard's separate "G range", "A range", "P range" text columns are folded into "Proj G", "Proj A",
  "Proj P" ("42.0 (35-49)"), the same style as the roster (which shows whole numbers, "29 (23-36)"), so there is no
  text-only range column left to sort wrongly.
- The roster caption that warned "the Proj columns are text, so clicking their headers sorts them as text" is gone;
  the captions say what the tables are sorted by.

**Checked in the browser**: clicking the roster's "Proj P" header (Detroit) sorts ascending 0, then the players with
no projection, and descending 77, 60, 50, 48, 41, 38, 31 (Raymond, DeBrincat, Arvidsson, Seider, Finnie, Copp,
Compher), which is the numeric order (as text, "7 (4-10)" in Proj G would sort above "60"). Screenshot of the
leaderboard: `/tmp/run2_shots/step6_leaderboard_default.png`.

**Tests** (`tests/test_sorting.py`): the roster's default order for DET, BOS, EDM and NSH and the leaderboard's;
Proj and So far columns are number types; `shown_as` keeps the numbers and shows the text; every range text from
the newest snapshot reads "N (lo-hi)" with N equal to the rounded projection and lo <= hi.

**Note**: skaters with no projection (a few depth players in a snapshot) show "None" in the Proj columns, as
Streamlit draws an empty number; before, they showed "<NA> (<NA>-<NA>)".

## 7. Step 7: docs

- **README.md**: the new card picture (`images/cards/almanac_card_mcdavid_2025-26.png`, the step 2 screenshot of
  the live Almanac), the Player cards bullets (HTML card, the new shot map and why it uses only NHL play-by-play,
  Compare, accent-blind search), a "Goalie stats (notebook 37)" section with the GSAx check (r = 0.988, published),
  two Methods rows (GSAx; shot squares), notebook rows 37 and 38, the Data list (NHL play-by-play), the Testing
  tiers, and the repo structure (new src/ modules, notebooks 01-38). The Almanac line now mentions 2026-27 so far.
- **CLAUDE.md**: an "Autonomous Run 2" block listing the new modules and files, rule 4's public list gains the shot
  squares and the goalie folder, Latest forecast's allowed imports gain public_goalies, public_help, public_search,
  and the weekly routine is now 29, 35, names refresh, 36, 37 (with the new files to commit).
- **Em dashes**: none in any file this branch changed. CLAUDE.md's own title had one from before this run
  ("Hockey WAR", an em dash, "context for Claude"); it is now a colon. tests/test_help.py contains the character only inside
  the check that the help texts have none.

## 8. Step 8: visual check and reviews

**Screenshots** (Playwright, Chromium, 1440 x 900, app restarted first so every page runs the committed code):
`/tmp/run2_shots/step8/` has each view plus a `_full` copy. Streamlit scrolls inside its own container, so the
`_full` copies show the first screen too; the earlier step folders hold the long card and Compare shots.

| View | File | Checked |
|---|---|---|
| Almanac, empty (league map) | almanac_empty_league_map | Title, search + pick, the league map for 2025-26 with its own legend and note; 0 errors |
| Almanac, "stutzle" typed | almanac_search_stutzle | Finds Tim Stützle (shown with ü), season 2026-27 in progress, Compare switch above the card, the HTML card with photo, the shot map and percentile rows |
| Latest forecast: Standings | forecast_latest_standings | Unchanged by this run; loads |
| Latest forecast: Team (DET) | forecast_latest_team | Charts unchanged; skaters table sorted by points so far; goalie stats table with GP before SV% |
| Latest forecast: Players (skaters) | forecast_latest_players_skaters | Sorted McDavid 69, Draisaitl 56, Kaprizov 51 ...; "So far" G-A-P; "Proj" columns "42.0 (35-49)" |
| Latest forecast: Players (goalies) | forecast_latest_players_goalies | 80 goalies, sorted by GSAx (Wallstedt +14.0, Hofer +13.5, Sorokin +13.3); GP before SV%, GAA, GSAx; the caption explains GSAx and small samples |
| Forecast (local): Players, Teams | forecast_local_players, forecast_local_teams | Load (private tabs) |
| Simulator: setup, one season | forecast_simulator_setup, forecast_simulator_one_season | Run works; standings render |
| Franchise: Lines, Play season, Calendar, Season, Progression | franchise_* | All load; Play season ran; 0 errors |

Every view: 0 Streamlit exceptions. **Mobile (375 px)**: the Almanac with a card (`/tmp/run2_shots/step8/m/`)
stacks the search, pick and season boxes, then the card's header; nothing overflows. The earlier steps' 375 px
checks of Compare and the Forecast tables are in their sections.

**Independent reviews.** Two fresh subagents that wrote no code, read-only, each with its own checklist.

*Review 1 (code and rules)*: public tests 213 passed; no test on main weakened (the only removed asserts were the
old plain-letter alias check, replaced by a stricter one); no protected path, src add-only, requirements.txt
unchanged, no MoneyPuck numbers in public files or notebook outputs, allowlists called before writing and on load.
Findings and what was done:

| # | Finding | Done |
|---|---|---|
| 1 | Bug: one goalie with no GSAx (blank) failed the whole goalie check (NaN != NaN) | Fixed: blanks allowed; test |
| 2 | Bug (drawing): in the own-half inset, squares were drawn one square too far toward the end boards, so goal dots sat outside their squares | Fixed (both halves use the square's top-left corner); test that every goal dot sits inside a square |
| 2b | The square from x -1 to 2 counted as "own half" while its goals counted as attacking | Fixed: a square belongs to the half holding its center (squares, goals and the inset count agree); test |
| 3 | A backslash inside an f-string expression needs Python 3.12 | Fixed (CI and the hockey env are 3.12, but it now works on 3.11 too) |
| 4 | Weekly export: the shot squares were merged and checked after the card files were written; goals of other seasons weren't compared | Fixed: `shot_cells.merge_season` builds and checks first, before anything is written; `replace_season` also compares goals |
| 5 | GAA capped at 60 would block a real 1-goal, 45-second relief appearance | Fixed: no upper bound; test |
| 6 | Goalie lists came from the forecast entry: a call-up (C. Black, FLA, 1 GP) was missing and a goalie traded after the entry kept his old team | Fixed: `goalie_pool` = entry goalies + stats-only goalies, team = his latest; test. The Goalies view now says 81 |
| 7 | With exactly one search match, clearing the pick was undone on every rerun | Fixed: the single match is picked once per query |
| - | An em dash in this log (quoting CLAUDE.md's old title) | Fixed |

*Review 2 (the site, desktop and mobile)*: 0 broken, 5 confusing, 8 polish. It confirmed search, the card,
tooltips, the faint card, the map legend and source, the league map, Compare's marker rules, the goalie tables,
the small-sample note, the default sort and numeric sorting by clicking (Proj G: 56.0, 53.0, 49.9, ...), no em
dashes, 0 errors, and that README's numbers match the site. (The app stopped answering halfway: the desktop app
stopped the preview server during a pause; it was restarted afterwards.) Findings and what was done:

| Finding | Done |
|---|---|
| League map text said "darker = more", but the busiest squares are orange and amber | Fixed: "the warmer the color (pale pink, red, deep red, then orange and amber...)", "the orange and amber area ... is the slot" |
| SV% hover said "league average around .900"; this season it's .891 | Fixed: the hover points to the note, and the note shows this season's league SV% (.891) |
| "80 goalies have played" left out a call-up | Fixed (review 1, #6): 81 |
| Unplayed goalies showed "None"; SV% showed 0.915 | Fixed: `goalie_view` shows ".915", "2.21", "+14.0" and a dash for no games; numbers kept for sorting. Preseason OVR shown as whole numbers (blank for a call-up) |
| Map inset labels in a serif font | Fixed: Helvetica/Arial |
| On mobile, Value came after the shot map | Fixed: under 900 px the rated column comes first (screenshot `/tmp/run2_shots/step8/fixes/m/card_value_first.png`) |
| The size key's red square looked like a seventh color | Fixed: an outlined white square |
| README: colors list missed "light red for 2"; "GP beside every rate stat"; Franchise "local for now" | Fixed |
| "Season in progress: 30 of 84 team games" next to GP 32 | Changed later, in the polish pass (section 14). At first **not changed**: The note's wording is the old card's (the plan kept it exactly) and its number comes from the Almanac's in-progress file, which this run doesn't rewrite; noted for Ryan |
| "Shooting %" is goals per unblocked shot, not the NHL's shots-on-goal version | Renamed later, in the polish pass (section 14). At first **not changed**: It's the old card's label, checked by the equality test; the hover explains it. Worth renaming in a later card change |
| Faint dots hard to read; Compare bars small at 375 px; mixed-case "Shot map" header; Clutch note wording; ▲ on 29% vs 29% (percentiles 76 vs 75); leaderboard one decimal vs roster whole numbers; a center-ice goal dot half outside the border | **Not changed** (polish, logged for later). The ▲ follows the percentiles (76 vs 75), as Ryan's rule says |

## 9. Decisions made without Ryan

Every choice the run made on its own, with the options and the reason. (Each step's section has more detail.)

| # | Decision | Options considered | Why |
|---|---|---|---|
| 1 | Search = a text box above a filtered list | replace the list; a custom component | Streamlit's dropdown can't take a custom matching rule; a custom component adds an install |
| 2 | Sit-out multiselects keep Streamlit's own typing filter | the new search | They list one team (or a short list); Ryan's list named the player searches |
| 3 | Franchise pickers never auto-pick a single match | auto-pick like the Almanac | Picking there swaps players at once; it should wait for a click |
| 4 | One help dictionary (`src/public_help.py`); latest_forecast keeps `HELP = PH.HELP` | move every reference | Old references keep working; nothing else changes |
| 5 | The card's map is an `<img>` holding SVG | inline SVG; matplotlib PNG | st.html strips inline SVG; a PNG would blur and be heavier |
| 6 | Tooltips by CSS (`data-tip`) + `aria-label` | the `title` attribute | `title` shows a second, unstyled tooltip; aria-label keeps screen readers working |
| 7 | `draw_card` kept, and the HTML card tested against it | retire it | Notebooks use it; it is the reference the equality test needs |
| 8 | Shot squares 3 ft | 2.5 ft | The NHL records whole feet: 3 ft squares hold the same 9 spots each, 2.5 ft squares stripe; sizes were close |
| 9 | Fixed color bins (1, 2, 3-4, 5-7, 8-11, 12+), amber only at 12+ | per-player scaling; a blur | One scale means one meaning for every player; amber is about 1 square in 2,500 |
| 10 | League map before a player is picked, default the latest full season | the in-progress season | A full season shows the familiar pattern; the in-progress choice adds a note |
| 11 | Map totals can differ from the card's MoneyPuck totals; a note says so (replaced in the polish pass, section 14: the panel now uses the map's own totals) | force them equal | They are different sources (amendment 1); the note shows only when they differ |
| 12 | Compare marks whole-number percentiles (what's shown) | raw percentiles | A mark on "88 vs 88" would look like a bug |
| 13 | GSAx on shots a goalie faced (goalie in net, no penalty shots, no empty net) | every unblocked attempt | Empty-net goals aren't the goalie's; penalty shots were never in notebook 34's model |
| 14 | One league scale factor k = goals / xG | none; per-team factors | Ryan's rule; it removes the drift notebook 34 found (newer seasons log more close attempts) |
| 15 | Goalie check rule: saves <= shots and GA >= shots - saves | saves + GA = shots | 5 real NHL games count a goal without a shot |
| 16 | A traded goalie's team = his latest | split rows per team | One row per goalie matches the leaderboard; totals still include both teams |
| 17 | Goalie folder named by the Almanac's "through" date, never overwritten | overwrite one file | Same rule as every published entry |
| 18 | Notebook 37 shows MoneyPuck ranks only, never its values | print both | The notebook is tracked (public) |
| 19 | Sorting through a pandas Styler (numbers kept, text shown) | separate numeric columns | Checked in the browser: Streamlit sorts the numbers; one column reads better |
| 20 | Leaderboard's G/A/P range columns folded into Proj G/A/P | keep both | No text-only column left that sorts wrongly |
| 21 | CLAUDE.md's pre-existing em dash in its title replaced | leave it | Ryan's "no em dashes anywhere" |
| 22 | The stray `.2026-12-07.partial` folder moved to the scratchpad, not deleted | delete it | Rule: never delete files |

## 10. Installs

None. lightgbm, scikit-learn and Playwright with Chromium were already in the hockey env from earlier work.
requirements.txt is unchanged: the live site needs only pandas and the standard library for every new page feature
(the shot map and card are plain HTML and SVG text; goalie stats are a CSV).

## 11. What isn't finished

- **The weekly routine has a new last step**: notebook 37 must run after 36 each week, or the goalie stats stop at
  Dec 7 (the page shows their date, so they never look current when they aren't).
- **Notebook 35 has not been rerun** (hard limit: notebooks 01-36 aren't executed). Its export cell now passes
  `shots=shots26`, so your next weekly run also refreshes the 2026-27 shot squares. Until then they're through
  Dec 7, built by notebook 38.
- **Goalie projections** are still not published; the page says so.
- **The GSAx check** is on 47 goalies after about 30 games. It's worth re-reading notebook 37's check each week for
  the first month (it decides publishing again every week and logs the result).

## 12. Ryan's next steps

1. **Review what the run did.**

       cd ~/Documents/hockey-war
       git log --oneline main..auto-run-2
       git diff --stat main..auto-run-2

2. **Run the tests.**

       /opt/anaconda3/envs/hockey/bin/python -m pytest                                  # everything
       /opt/anaconda3/envs/hockey/bin/python -m pytest -m "not private and not local"   # what GitHub runs

3. **Look at the app.**

       pkill -f "streamlit run"
       /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py

   Almanac: type "stutzle", look at the map, turn on Compare. Forecast > Latest forecast: Team (DET) and
   Players > Goalies; click "Proj P" to sort.
4. **Merge and push when you're happy.**

       git switch main
       git merge auto-run-2
       git push

5. **Every week, in this order:** notebook 29, notebook 35, the names.csv refresh, notebook 36, **notebook 37**.
   Then commit `app_data/forecast/`, `app_data/simulator/`, `app_data/headshots.csv`, `app_data/cards.csv`,
   `app_data/shot_grid.csv`, `app_data/shot_totals.csv`, `app_data/shot_cells.csv`, `app_data/goal_cells.csv`,
   `app_data/shot_cells.json`, `app_data/cards_in_progress.json`, `app_data/names.csv`, `app_data/grading/` and
   `app_data/goalies/`.
6. **The stash** `stash@{0}` is still there, untouched (Run 1, section 0).

## 13. Learn it later

From the simplest idea to the most technical, three questions per new file that an interviewer could ask. Try
answering out loud before looking at the code.

1. **`src/public_search.py`**
   - What does Unicode NFKD normalization do, and why does dropping "combining marks" turn "ü" into "u"?
   - Why must every word of the query match, rather than the whole query as one string?
   - Why is `casefold` better than `lower` for search?
2. **`src/public_help.py`**
   - Why keep every hover description in one dictionary instead of next to each table?
   - How does the strict test mode catch a column added later without help text?
   - How would you write help text for someone who has never watched hockey?
3. **`tests/test_search.py`, `tests/test_help.py`**
   - Why test the search through the real page (AppTest) and not only the `fold` function?
   - What does an environment switch like `HOCKEY_HELP_STRICT` buy you in a test?
   - What's a source check, and when is reading the code in a test justified?
4. **`src/card_html.py`**
   - How do you prove a rewritten card shows exactly the old card's numbers (the multiset test)?
   - Why escape names before putting them into HTML?
   - Why compare whole-number percentiles for the Compare marker?
5. **`tests/test_card_html.py`, `tests/test_compare_html.py`**
   - Why test on a seeded random sample plus every 2026-27 card, rather than a few hand-picked players?
   - How does the test check that "higher percentile = better" holds for every row (Spearman sign)?
   - What is a negative test, and why include one in an equality test?
6. **`src/shot_map.py`**
   - Why fixed color bins for every player instead of scaling to each player's busiest square?
   - Why was the Gaussian blur misleading for low-volume players?
   - Why draw SVG instead of a matplotlib image?
7. **`src/shot_cells.py`, notebook 38**
   - Why can a 3 ft square with one shot count as "shot-level data", and why does that matter for MoneyPuck's terms?
   - How do you check that every player-season's squares add up to the play-by-play exactly?
   - Why turn every shot toward the same net, and how is that checked?
8. **`tests/test_shot_cells.py`**
   - Which refusal cases does the allowlist need (extra column, wrong source, MoneyPuck words)?
   - How do you test a weekly export without touching the real files (a copy and a fake writer)?
   - Why a file-size budget in a test?
9. **`src/goalie_stats.py`**
   - How are GP, GS and W-L-OTL read from a boxscore, and what is a "decision"?
   - Why do saves + goals against not always equal shots against?
   - How do you check your totals against the NHL's own, and what do 2 small mismatches tell you?
10. **`src/goalie_xg.py`, notebook 37**
    - What is GSAx, and why scale expected goals so the league's expected equals its real goals?
    - Why retrain on all five seasons for 2026-27 instead of using notebook 34's test model?
    - Why does a high correlation with MoneyPuck partly come for free, and how did you check that it wasn't only that?
11. **`src/public_goalies.py`, `tests/test_goalies.py`**
    - Why write to a temporary folder and rename it at the end?
    - Why should the reader skip a newer folder that fails its check instead of crashing?
    - How does the page fall back when no goalie stats exist?
12. **`app_pages/latest_forecast.py` (`shown_as`), `tests/test_sorting.py`**
    - Why did "50 (40-60)" sort wrongly before, and how does a Styler fix it?
    - Why sort by points so far first and projected points second?
    - How do you test a sort order that Streamlit applies in the browser?

## 14. Polish pass (Ryan's 7 requests, after the reviews)

Ryan asked for seven changes before the merge, with the same rules as the run. All seven are done.

1. **Compare marker across seasons.** When the two seasons differ, the ▲ and bold go to the higher whole-number
   percentile only if that player also has the better raw value, using the row's direction (higher is better, or
   lower is better). Equal raw values get no mark. Same-season compares are unchanged (tested row by row for
   McDavid vs Draisaitl 2025-26). `card_html.marker(..., a_value=None, b_value=None)`: the new arguments are used
   only when the seasons differ. The footer adds: "when the seasons differ the mark also needs the better value
   itself (a higher percentile in a different season isn't enough)". **The case Ryan named:** Matthew Schaefer
   2026-27 vs Moritz Seider 2021-22, top shot speed: 95.8 mph at the 89th percentile vs 97.8 mph at the 82nd. Before,
   Schaefer got the mark; now neither does (tested). The same rule also removes the marks on Defensive WAR (-0.16 at
   the 21st vs -0.20 at the 33rd). There is also a Reid Schaefer (NSH, forward); the test picks Matthew by playerId.
2. **Shot panel from the play-by-play.** The card's Unblocked shots, Goals and the goals rate are now the totals
   of the same NHL play-by-play squares the map draws (`almanac.panel_totals`, passed as
   `card_html(..., shot_totals=...)`), so the panel, the map and its legend always agree. The note "The totals
   above the map use MoneyPuck's count, which can differ by a shot or two" is gone. The panel's second line was
   "Offensive zone: 89 of 90 shots" (MoneyPuck's count). Its denominator is now the play-by-play total, and
   offensive-zone counts can't be read exactly from 3 ft squares (the blue line at 25 ft falls inside a square), so
   the line is now **"Attacking half: 424 of 425 attempts"**, counted with the map's own rule (a square belongs to
   the half holding its center). It always equals the total minus the small map's count. The small-sample note
   uses the play-by-play total too. Without the square files (they're tracked, so this shouldn't happen), the panel
   falls back to the card table's counts, as before. **The equality test's documented exception**
   (tests/test_card_html.py docstring): exactly the panel's tokens (attempts, goals, the rate, the attacking-half
   line, the small-sample note) are taken out of both the old card's and the HTML card's number lists. The HTML
   panel is then checked against the play-by-play totals. Every other number on all 1,052 cards is checked as
   before. The Almanac page test also checks that the panel equals the map legend, and that the MoneyPuck note is
   gone.
3. **"Shooting %" renamed to "Goals per unblocked attempt"**, with new hover text: "Goals / unblocked shot attempts
   (shots on goal + misses + goals). The NHL's shooting % divides by shots on goal only, so it reads higher." The
   old card (`player_card.draw_card`, used by the notebooks) keeps its own label; it's not part of the site.
4. **In-progress note:** "Season in progress: 30 of 84 team games." is now "Season in progress, through Dec 7.
   Small samples; numbers will move." (`almanac.extras`; the equality test builds the same note).
5. **"vs." between the two players** in the Compare header, just left of the second player (it was at the far
   left, and hidden on mobile). It shows on mobile too, smaller. Tested: the order in the HTML is player A, "vs.",
   player B.
6. **Dashes for no projection.** Streamlit draws an empty number cell as "None" and ignores a Styler's text there.
   I checked this in the browser on a scratch page: per-cell text, `na_rep` and a column format all still showed
   "None". Streamlit 1.64's `st.dataframe(placeholder=...)` is the setting for empty cells. The roster, the
   leaderboard and both goalie tables now pass `placeholder="–"`, so the columns stay numbers and still sort by
   number. Checked in the browser: Detroit's players with no projection (Lagesson, Shine, Bryson, ...) show "–" in
   Proj G/A/P, and goalies who haven't played show "–" in SV%, GAA and GSAx. `proj_text` also returns "–" for them.
   Tests: the tables carry the placeholder, and `proj_text` gives "–". The scratch launcher entry was taken back
   out of `.claude/launch.json` (ignored by git).
7. **Less space above the titles.** app.py sets the main block's top padding to 3.5rem on every page (Streamlit's
   default is about 6rem): the Almanac title moved from about 175 px to about 100 px from the top at 1440 x 900,
   with the same 1 rem gap below the top menu.

**Screenshots** (1440 x 900, plus `_full` copies), `/tmp/run2_shots/polish/`:
- `mcdavid_2025-26.png` (panel 425 attempts, 48 goals, 11.3% "Goals per unblocked attempt", "Attacking half: 424 of
  425 attempts", title higher);
- `schaefer_2026-27_vs_seider_2021-22.png` and `schaefer_vs_seider_lower.png` (vs. between the players; top shot
  speed and Defensive WAR unmarked);
- `team_det.png`, `team_det_tall.png`, `team_det_goalies.png` (the Team view; "–" for the goalies with no games).

**Tests**: 6 new (marker with raw values; the Schaefer vs Seider case; same-season unchanged; "vs." placement;
the dash placeholder; `proj_text`'s dash) plus the page check in the card test. The equality test was changed only
by the documented exception above.
