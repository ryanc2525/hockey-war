# Hockey WAR: context for Claude

## Project
Repo: github.com/ryanc2525/hockey-war. Single-season WAR model for NHL skaters (v0.4)
plus Baseball Savant-style player cards ("Almanac"). A projection side ("Forecast") comes later.
- src/war_model.py: WAR model
- src/player_card.py: percentiles and draw_card (returns a matplotlib figure)
- src/edge_data.py: NHL EDGE and player profile downloads
- data/cards_<label>.csv: full card table per season (gitignored). data/cards_2025-26.csv is the
  fixed reference for notebook 10's regression check; never overwrite it.
- notebooks/01–10: how it was built, step by step
- app.py: Streamlit app, two pages (st.navigation; st.set_page_config only here). Never recomputes WAR.
  One live NHL API call only (Ryan's choice, Dec 2, 2026): the Latest forecast Standings' "Today" record
  (api-web.nhle.com/v1/standings/now, st.cache_data ttl 1 hour, 5 s timeout; on failure the columns hide with a note).
  - app_pages/almanac.py (default page): search a player, pick a season, see his card. Reads app_data/ only
    (2021-22 to 2025-26). A photo strip (photo_header: photo over the silhouette as CSS backgrounds, name, team,
    position, season) sits above the card, from app_data/headshots.csv.
  - app_pages/forecast.py: tabs Latest forecast, Players (OVR view + leaderboard), Teams, Simulator. Players and
    Teams read data/forecast_table_2026-27.csv (notebook 20, gitignored), so they're local only. Without the file
    (live site) the page shows two tabs, Latest forecast and Simulator, plus a note, then stops.
    HOCKEY_FORECAST_TABLE overrides the path. The Simulator tab is app_pages/simulator.py (a module now, not a page:
    show_simulator()).
- forecast.current_projections(): the 2026-27 projection for every player (nb18 skaters, nb21 goalies and
  goalie prospects, nb19 skater prospects, nb22 new players). ratings.py: OVR scale, skater and goalie
  anchors, LOCKED.
- Notebook 22: 2026-27 opening-night teams and statuses (data/rosters_2026-27.csv) from an NHL API snapshot in
  data/current_raw/ (gitignored). Hand-kept, never overwritten: data/trades_2026-27.csv (in-season trades; the
  baseline undoes them, the simulator applies them) and data/roster_overrides.csv (overrides win).
  Notebook 20 must run after 22. The 2026-27 schedule has 84 games.
- src/lineups.py + notebook 23 (simulator step 1): who dresses (12 F with 4 natural centers, 6 D, 2 G) and
  minutes by slot. Coach score = w x usage + (1 - w) x projection; the backtest picked w, the rookie rule and
  the usage lookback per group (settings live in the notebook). Writes data/lineups_2026-27.csv (baseline: no
  trades applied, disputes play) and adds the in-season trades T2-T6 to data/trades_2026-27.csv if missing.
  Notebook 23 runs after 22 and reads data/current_raw/standings_2026-11-06.json (context only).
- src/simulate.py + notebook 24 (simulator step 2): game model (Poisson "normal" goals + a late pulled-goalie
  table + OT/SO tilt), vectorized notebook 17 draws (pools centered), seeded season engine. Backtest vs. real
  standings: alone it does NOT beat "last season pulled 1/3 to average"; a 40/60 blend with it does. lineups.py
  options (defaults = notebook 23): pick_lineup(tiered=True) for call-up tiers, assign_minutes(own_weight=...)
  for blended minutes. Past results: data/schedule_raw/ (NHL API club schedules 2008-09 to 2020-21, gitignored);
  2021-22 on from the shot data.
- Notebook 25 (simulator step 3a): coefficient fits {all seasons, 2011-12 on, recency half-life 4} x team
  ingredient {none, level blend 40/60, residual = last season's real minus simulated points, shrunk 0.4}, every
  season scored on fits from earlier seasons only. STEP 3 DEFAULT (Ryan's choice): all seasons + residual
  (lambda 0.4). The level blend scored slightly better (13.02 vs. 13.23 test, within noise) but keeps only 40% of
  a roster move; the residual keeps it all. simulate.py options (defaults = notebook 24): fit_game_model(weights=...),
  simulate_season(bonus={team: normal goals per game}).
- src/season.py + notebook 26 (simulator step 3): the 2026-27 runner. run_scenario(bundle, start_date, trade_ids,
  sit_out, n_sims, seed): real schedule, real results before start_date locked in, trades default to those dated
  on or before it, lineups fixed at the start date (full health), backup goalie starts back-to-back second
  nights + evenly spread games to 30 of 84, league-wide draws (same player luck across scenarios), team bonus,
  playoffs = top 3 per division + 2 wild cards (tiebreaks points, RW, ROW, random). simulate_games(goalie_idx=...)
  is add-only. Notebook 26 rebuilds notebook 25's settings (asserted) and saves the bundle
  data/simulator_2026-27/ (players.csv, schedule.csv, settings.json; gitignored). 2026-27 schedules live in
  data/schedule_raw/2026-27/ (a subfolder, so notebooks 24-25's schedule_games glob doesn't see them);
  REFRESH = True in notebook 26 re-downloads them (33 NHL calls). "Today" = the schedule files' download stamp.
- src/scoring.py + notebook 27 (stat lines): goals/60 and assists/60 projected like notebook 15 (3 seasons,
  age on, 500 regression minutes, via forecast.project on a rate table with gar = count); rookies/prospects:
  NHLe x 60 / rookie minutes, shrunk 0.5 toward the rookie average. Scoring moves with the notebook 17 draw:
  m = exp(0.18 z) / pool mean (k fit on training seasons for 80% coverage). Team goals split season-level
  (multinomial) by g60 x m x minutes, assists by a60 x m x minutes at the real 0/1/2 mix. Goalies get the
  decision and GA (no empty-net or shootout goals) of their starts; no save %. run_scenario(stat_lines=True)
  uses its own random stream (standings unchanged); season_lines() = real so far (boxscores) + simulated.
  Notebook 27 adds scoring.csv, scoring.json, real_games.csv to the bundle; boxscores in
  data/schedule_raw/2026-27/boxscores/ (only new games download), club totals in data/current_raw/club_stats/
  (cross-check). After a notebook 26 REFRESH, rerun notebook 27.
- src/inseason.py + notebook 28 (in-season learning, level 1): per-player importance weighting (particle filter).
  Prior = 3,000 notebook 17 guesses z per player; evidence = goals/assists so far (Poisson at rate x exp(k z) x
  minutes), goalie GSAx so far (as WAR/60, goalie luck fit), optional skater WAR so far. Two versions: "whole"
  (z carried) and "split" (talent t = z x sqrt(a) updated, fresh luck b / rest minutes for the remaining games).
  DEFAULT: whole (picked on training, a near tie; Ryan kept it). Adopted: skater G/A update + team bonus update;
  goalie update not adopted (hurt team predictions).
  Team bonus += g / (g + g0) x (points gap per game) / beta, g0 measured. Adopted only if it beats preseason
  AND pace on test seasons (backtest after 10/20/40 games, 2013-14 to 2017-18 train, 2018-19 + 2021-22 to
  2025-26 test; goalies 2021-25 only, from the raw shot zip's goalieIdForShot). Skater WAR evidence is never
  the default (not testable). run_scenario(updated={"playerId", "z", "bonus"}) is add-only. Past boxscores
  (first 40 games per team) in data/schedule_raw/boxscores_past/; forecast log in data/forecast_log/
  (updated_projections_<date>.csv, both versions).
- src/refresh.py + notebook 29 (weekly refresh): run once a week. Downloads only new daily scores
  (/v1/score/<date> -> data/schedule_raw/2026-27/days/, a day saved only when all its games are final) and new
  boxscores; checks (every final game has a boxscore, boxscore goals vs. scores, MoneyPuck file dates warn
  after 7 days, roster drift: a different NHL team BLOCKS the save until logged in trades_2026-27.csv (waiver
  claim = one-player row, id W1...) or acknowledged in data/drift_ack_2026-27.csv; no-roster call-ups warn only).
  Reruns notebook 28's update with FROZEN settings (data/forecast_log/settings.json, saved once; g0 and beta at
  full precision) and the reality scenario (start today, trades dated <= evidence date, sit-outs from
  data/sit_out_2026-27.csv). Evidence = through yesterday; HOCKEY_TODAY overrides "today" for tests. Postponed
  games are moved into the rest of the season (84 checked). Step 1b (refresh.download_moneypuck, add-only section 8)
  downloads MoneyPuck's two 2026-27 season files into data/skaters26-27.csv and data/goalies26-27.csv: one request
  each, skipped if the file is already from today, .partial.csv first, replaced (os.replace) only if complete and
  it has every old column, season 2026, the 5 situations, >= 90% of the old rows; any failure warns and keeps the
  old file (a failed .partial.csv stays; never deleted). See the MoneyPuck permission in Rules.
  Saves data/forecast_log/<evidence date>/ (players.csv,
  teams.csv, metadata.json with commit, uncommitted flag, sha256 of src modules used, backfilled flag; evidence/),
  all or nothing, never overwritten. Entry 2026-11-09 = notebook 28's file converted (numbers unchanged, rest-of-
  season and team columns recomputed and listed in metadata). The bundle files are never rewritten.
- Update cache (notebook 29's last cell, refresh.build_update_cache): per entry, data/simulator_2026-27/updated/
  <evidence date>/ (draws.npz = every pool player's 4,000 rest-of-season draws, float64 compressed; bonus.json;
  evidence/ copied from the entry; meta.json with the bundle sha256). Rebuilt from the entry's evidence with the
  frozen settings and saved only if it reproduces players.csv to 1e-9 and teams.csv exactly (default-version
  columns; the skater WAR version isn't cached). Never writes in data/forecast_log/. "whole" draws don't depend
  on minutes, so the app reuses them for any lineup; the team bonus stays the entry's. 2026-11-10 built.
- Public Forecast snapshot (notebook 29's cell 21, src/public_forecast.py): per entry, app_data/forecast/
  <evidence date>/ (players.csv, teams.csv, meta.json; TRACKED, about 195 KB a week). Built only from the log
  entry + data/forecast_table_2026-27.csv (preseason OVR, position, age); never changes the entry. gp/g/a come
  from the entry's evidence/real_games.csv (includes goalies; equal to the entry for skaters). season_g/a = real
  + rest (10th/90th shift by the real count). Teams' preseason vs. updated = team_bonus_pre/upd (goals per
  game). Checked in memory before writing: allowlist + raw-stat-word guard, and every number equal to the entry
  (copied columns bit for bit, built columns to their formula). Never overwritten. 2026-11-09, -10, -15 exported.
- src/franchise.py + notebook 30 (franchise-mode engine, no UI yet): load_inputs (the simulator switch's rules),
  lineup overrides (table team, slot, playerId; slots F1-F12, D1-D6, G1, G2; slot number = rank; a team lists all
  20; optional goalie_share {team: share} rebuilds that team's backup games), game_range (next N games for a team,
  an end date, or the rest of the season; every team plays the window; seeds/odds only for a full season),
  story (one seeded season: game log, record, standings, lines two ways = range only and season to date via
  season_lines, draws table for notebook 31) and projection (10,000). Minutes rule "moved" (Ryan's, default):
  players who changed LINE (F1-F3 = line 1 ... F10-F12) or PAIR (D1-D2, D3-D4, D5-D6), or weren't dressed, get
  100% slot minutes, others keep the 75/25 blend, then F/D totals rescaled; "blend" and "slot" kept for comparison.
  Minutes follow a "minutes rank" (notebook 32): unmoved players keep their baseline rank, moved ones take the
  unit's remaining ranks in coach order (Franchise page; was slot order in notebook 32), so reordering inside a line or pair changes nobody's minutes (all rules). No chemistry. Errors block (slots, duplicates, not in the team's pool, goalie <->
  skater, share outside 0-1); warnings don't (< 4 centers, out of position, call-ups). Add-only options:
  run_scenario(lineups=, keep_games=, keep_z=, update_shift=) and assign_minutes(own_weight_by_player=); defaults
  checked bit for bit against the committed versions. A story passes its seed as update_shift, and so does the
  Simulator tab for one season with the update on (so "Simulate again" re-rolls updated players; 10,000 unchanged). Reserved path for saved overrides:
  data/franchise_lineups_2026-27.csv (ignored; a data/ subfolder would not be). Notebook 30 writes nothing.
- src/progression.py + notebook 31 (season-end OVR progression): the new rating = the same projection run one season
  later with the simulated 2026-27 season added to history (dressed players: minutes = real so far + simulated,
  WAR/60 = the story's season_war60 for the whole season; real WAR so far isn't used). load_engine builds once
  (about 20 s warm): nb18's prior (development.nb18_skater_model, new) + D shift, nb21's goalie model + shift, nb19's
  models + NHLe fill, the aging curve, all FROZEN. project_season(E, target, extra) = NHL path (season in the last
  three) or prospect path (same pre-NHL stats, nothing after 2025-26; project_skater_prospects(season=) is add-only),
  then nb20's rating rule. reproduce_today: exact for all 2,503 players. story_progression (full-season story only):
  change + aging part (season at projection: age, experience, window roll, prior) + season part; flags for no NHL
  minutes, prospects (no new season), real games only, left the projection. progression_many uses straight-line maps
  (lineups fixed -> rating linear in season WAR/60; checked vs. direct) and franchise.play(keep_z=True) (add-only).
  Calibration: real_ratings/real_changes on real history (same frozen engine), real_prospect_changes (draft lists from
  2019). Prospects with no NHL minutes (Ryan's rule, adopted): OVR before + the real average change of a prospect
  year by age group (18-19, 20-21, 22-23, 24+) and position, from 2024-25 and 2025-26 (E["expected_dev"], built in
  load_engine), flagged "expected development, not simulated"; rating WAR/60 follows via the inverse scale (D: their
  d_rank_prior). The engine's own number stays in engine_ovr_after. Calibration verdict: spread matches real history,
  average about 0.4 OVR too high (season part; not tuned). Reserved path data/progression_2026-27.csv (ignored).
  Notebook 31 writes nothing.
- src/boxscore.py + notebook 32 (box scores, engine only): split_story(story, seed) = per-game player lines and goal
  list for a one-season story: each player's range goals shuffled into his team's games (both totals exact; same
  statistics as goal by goal, fixed lineups), assists 0-2 per goal from notebook 27's mix given the team total,
  never the scorer, two different players (random fill, max-flow fallback, "impossible" handling counted); starting
  goalies' GA (no SO/empty-net) and decision; real games before the start use real_games (no goal list).
  run_scenario keeps home_en/away_en per game with keep_games + stat_lines (add-only). box_score(split, game_id).
  simulate.game_probabilities(edge, settings) (add-only): exact home/away/OT chances (Poisson-built Skellam + late
  table + OT logistic). win_probabilities(inputs, team, ...) = chances per game averaged over the same 10,000 draws
  (+ "at projection"); check_against_runs. calendar(games, team, month, probs); season_games for projection mode.
  No periods, goal times, shots, +/-. Reserved path data/box_scores_2026-27.csv (ignored). Notebook 32 writes nothing.
- src/xg.py + notebook 34 (expected goals, RESEARCH ONLY: nothing else uses it): NHL play-by-play
  (api-web gamecenter/<id>/play-by-play) for 2021-22 to 2025-26 regular seasons, saved gzipped in data/pbp_raw/
  (gitignored; resumable download_pbp, 0.3 s pause, about 80 min from scratch). build_shots = unblocked attempts
  (shots, misses, goals), periods 1-4, shootouts out, penalty shots flagged (situation 1010/0101) and excluded;
  coordinates turned toward the net at (+89, 0) with homeTeamDefendingSide; features only from the shot and earlier
  events (rebound/rush clocks and score updated after a row is written; rush zones from coordinates, blue lines
  25 ft). Shot table private in data/xg/shots_pbp.parquet (gitignored). Models: logistic (distance + angle),
  logistic (all), one decision tree (depth chosen 3-5), LightGBM (pip; sklearn too, notebook only, not in
  requirements.txt). Train 2021-23, choose on 2024-25, test once on 2025-26; every metric on all shots and on
  goalie-in-net shots (the verdict's set); bootstrap by game. MoneyPuck benchmark: match_moneypuck by season, game
  (last 5 digits), period, game second, shooter. Never publish raw play-by-play. feature_frame: a blank shot type
  (only ever on goals) becomes "wrist" (leak guard). Result: boosting > logistic beyond noise, MoneyPuck still ahead;
  NHL recording drifts (more attempts logged within 10 ft each season, lower goal rate there), so models trained on
  older seasons run ~5% high on 2025-26; retraining with the newest season closes about half the gap (check 5b).
- app_pages/latest_forecast.py: the public "Latest forecast" view, the Forecast page's first tab locally and the
  only Forecast view on the live site (forecast.py shows it before its private-file check/st.stop). Reads ONLY
  app_data/forecast/<date>/; every file passes public_forecast.check_public (allowlist + raw-stat word guard) on
  load, or its entry is skipped with a warning. Views: Standings (by division; HTML tables with a 10th-90th bar;
  "How points work" note; live "Today" W-L-OTL + Pts group from the NHL standings API (see app.py above;
  HOCKEY_STANDINGS_URL overrides it, for tests) set apart from the "Forecast (games through <date>)" group; team logos
  from the API's own logo URL (dark/light by st.context.theme) as CSS backgrounds; "Change since <previous entry
  date>"; hover text = title attributes from HELP), Team (playoff % by entry, backfilled hollow; points path chart:
  solid real points by game number from app_data/simulator/updated/current/evidence/results.csv (allowlist-checked;
  win 2, OT/SO loss 1), dashed to game 84 at projected points, shaded 10th-90th; drawn only if it ends exactly at
  teams.csv real_gp/real_points, checked for all 32 teams; roster with "50 (40-60)" Proj G/A/P text columns,
  pre-sorted by projected points), Players (leaderboard: So far G-A-P text, numeric Proj G/A/P + text ranges;
  skaters by default; Goalies = GP + preseason OVR only, "Goalie projections aren't published yet"). Hover help on
  every st.dataframe header via column_help (HELP dict, written for non-hockey fans). DIVISIONS is a constant
  (checked against the bundle). Imports only pandas, altair, public_forecast, public_headshots, public_grading, public_simulator,
  public_goalies, public_help, public_search (allowlist only) and the standard library, so it runs without data/ (tested on a copy of the repo with no data
  folder). Page-scoped CSS widens the Forecast page to 1200 px.
- app_pages/simulator.py: the Forecast page's Simulator tab (local AND live): play one season (standings with seeds,
  leaders, team stat lines, Simulate again) or run 10,000 (odds, player ranges). Reads the bundle +
  data/trades_2026-27.csv, imports season.py only after the files check (the live site has no scipy).
  HOCKEY_SIMULATOR_DIR overrides the bundle path. Streamlit doesn't reload this module on edit: restart the app.
  Switch "Use 2026-27 results so far" (newest update cache, refresh.load_update_cache; refused if the bundle
  changed): enabled only for start >= the entry's start (date max = that start), default ON; ON = entry's real
  results + updated draws + updated bonus. OFF at dates <= the bundle's download day = the old code path exactly;
  OFF after it = the entry's real results with preseason ratings. No cache: switch hidden with a note.
  Live site: BUNDLE_DIR = data/simulator_2026-27/ if it exists, else app_data/simulator/ (PUBLIC = the folder has its
  own trades.csv; then trades, sit-outs and updated/current/ come from it). N_MANY = 10,000 locally, 5,000 on the live
  site (memory, measured: Projection's estimated peak about 1,010 MB at 10,000 vs 860 MB at 5,000; Community Cloud has
  about 1 GB), shown in LIVE_NOTE on both pages. The engine works in batches of 1,000 seasons (season.py,
  boxscore.py): that fixed working memory (about 300 MB) is most of the peak, not the season count.
- app_pages/franchise.py: the Franchise page (local AND live, from the Simulator's BUNDLE_DIR; app.py's third nav entry; same NEEDED files check as the
  Simulator, whose helpers it imports). Setup: team (DET), start + the Simulator's switch rules (default latest
  results, update on), range (rest of season / next N / to a date), trades (default dated <= start), sit-outs
  (default data/sit_out_2026-27.csv). Buttons: Play season (FR.story + BX.split_story), Simulate again (seed + 1),
  Projection (FR.projection keep_team_games + BX.win_probabilities). Runs cached with st.cache_resource by every
  input incl. the lineup tuple ((slot, playerId), ...; None = model lineup). Tabs: Lines (cards LW/C/RW by slot;
  the model lineup is reordered inside lines for display, minutes unchanged; pencil = swap/replace, X = scratch +
  replace; warnings; Update impact = paired_change vs model lineup), Calendar (month grid, story results or win %,
  Box button -> st.dialog from BX.box_score), Season (everything summed from the split; equals the engine's
  standings and season_lines), Progression (full-season story only; PG.load_engine cached once, ~20 s;
  Expected changes = progression_many). main() runs under __name__ == "__main__" (tests import the module).
  Test through app.py (AppTest + switch_page): testing the page file alone puts app_pages/ on sys.path, and then
  `import franchise` / `import forecast` find the pages instead of src/. run_scenario(keep_team_games=team) is
  add-only (n_sims x the team's games, int8 points), also on franchise.play/projection.
  Review fixes: page-scoped CSS widens only this page (set_page_config stays in app.py); trades (and sit-outs > 3) in
  expanders; fixed-height cards, one-line names with tooltips, small pencil/X (keyed popovers fr_ed_/fr_xx_); points
  slot only after a Projection; goalies show "about N% of starts" + a starter note when the backup's OVR is higher;
  calendar tiles are the box-score buttons (fr_box_<game_id>, border colored via .st-key-* CSS); Pace hidden for a
  full season; Progression teams = team_now(): opening-night team, then the to_team of the latest in-effect trade
  (Larkin MTL; Dach, Montembeault, Hage DET). Headshots: app_data/headshots.csv (public, below); shown as CSS
  backgrounds over an inline SVG silhouette, so a failed URL leaves the silhouette, never a broken image.
  Live site: N_SIMS = SIM.N_MANY (5,000), KEEP_RUNS = 4 saved runs per kind (12 locally); run_probs keeps only
  win_probabilities' "games" table (the page uses nothing else; the full run was about 130 MB per cached entry).
  Progression shows "Progression runs locally for now" when its private files (data/war_by_season..., goalie WAR,
  career totals, ratings) are missing: its engine refits on 18 seasons of MoneyPuck-based history.
- src/public_simulator.py + app_data/simulator/ (TRACKED, about 12 MB, overwritten each week, never deleted): the
  public simulator bundle, exported by notebook 29's last cell (EXPORT_PUBLIC switch) from the private bundle and the
  newest update cache (both only read; the private bundle and the live weekly forecast never change). Files:
  players.csv (usage_last/gp_last dropped; toi_input, toi_rule, coach_score, key1 and settings.json's slots rebuilt
  from the NHL's avgToi in the saved profiles, nhl_usage_table; natural_center kept as a derived yes/no), schedule.csv,
  settings.json, scoring.csv/json, real_games.csv, trades.csv, sit_out.csv, updated/current/ (draws.npz in a lossless
  compact encoding: each player's unique values + a uint16 index, decoded by refresh.load_update_cache add-only;
  bonus.json; evidence/; meta.json without the local path, bundle_sha256 of the public files). Three checks before
  writing: procedure check (the rebuild with MoneyPuck usage reproduces the private values to 1e-12), bit-for-bit
  copies + exact draws, allowlist + raw-stat word guard (check_public_simulator). Measured vs private (Detroit,
  start 2026-12-01, seed 26, 10,000, update on): 77.99 vs 77.86 points, 6.22% vs 5.88% playoffs; all teams within
  0.13 points and 0.52 playoff points; tolerance |points| <= 0.5, |playoff %| <= 1.0. With the private players.csv
  and settings.json swapped in, identical.
- src/public_headshots.py + app_data/headshots.csv (TRACKED): playerId, headshot for every player any page lists
  (page_players: cards.csv, every forecast snapshot, the simulator pool). headshot = the NHL URL from the saved
  profiles (current_raw/players first) if one HEAD request says 200, an image and no redirect (the NHL redirects a
  missing photo to a generic placeholder), else SILHOUETTE (a base64 SVG data URI). Answers remembered in
  data/headshot_checks.csv (ignored; network errors not remembered). check_public_headshots = the allowlist.
  Shown on the Almanac header, the Forecast roster and leaderboard (st.column_config.ImageColumn, sortable table
  kept), the Franchise cards. The 2026-27 NHL photos are cut-outs with a transparent background, so the Almanac and
  Franchise show ONE CSS background image (photo or silhouette, no layering) on gray #A5A8AC (the backdrop of the
  NHL's older opaque photos), background-size 115% auto, anchored center top; a failed URL leaves the gray circle.
- Autonomous Run 2 (branch auto-run-2, RUN_LOG_2.md):
  - src/public_search.py: accent-blind search (fold = NFKD, drop marks, casefold; every query word must match),
    player_search(...) = text box + filtered selectbox; container may be a (search place, list place) tuple. Used on
    the Almanac, Compare, local Forecast Players, Latest forecast leaderboard, Franchise pickers.
  - src/public_help.py: the ONE hover-help dictionary (HELP, help_for); latest_forecast.HELP = PH.HELP. Every table
    header and card label must resolve to an entry (tests/test_help.py, HOCKEY_HELP_STRICT=1).
  - src/card_html.py: the Almanac card in HTML (card_html; colors equal player_card.DIVERGING) and compare_html
    (both players, a small up-triangle + bold on the higher whole-number percentile; none on ties or gray rows).
    draw_card stays (notebooks; tests/test_card_html.py checks the HTML shows the same numbers, 1,052 cards).
  - src/shot_map.py (SVG map, embedded as an img data URI because st.html strips inline SVG) + src/shot_cells.py +
    notebook 38: app_data/shot_cells.csv, goal_cells.csv, shot_cells.json (TRACKED), 3 ft squares for every player-
    season, ONLY from NHL play-by-play in xg.game_shots's orientation (never data/shots_2021-2025.parquet).
    check_shot_cells: exact columns, source "NHL play-by-play", no MoneyPuck words, totals equal the play-by-play
    counts exactly. Fixed color bins for all players (league map: its own bins). almanac_season.export_season(
    shots=...) (add-only) rewrites only the 2026-27 rows; notebook 35 passes shots=shots26.
  - src/goalie_stats.py (boxscore GP, GS, W-L-OTL, saves, shots against, GA, SV%, GAA; nhl_summary_rows/compare for
    the NHL check), src/goalie_xg.py (notebook 34's LightGBM retrained on 2021-25, applied to 2026-27 shots a goalie
    faced; GSAx = k x xGA - GA, k = league goals / xG), src/public_goalies.py (allowlist, write once, read_latest) +
    notebook 37 -> app_data/goalies/<through>/ (goalies.csv, meta.json; TRACKED, never overwritten). GSAx is
    published only if Pearson r >= 0.8 vs MoneyPuck's (300+ shots, private check; MoneyPuck numbers never printed or
    saved). Dec 7: r = 0.988, published. The Latest forecast Team view and Players > Goalies show them
    (HOCKEY_GOALIES_DIR overrides the folder, for tests); without a folder the old caption shows.
  - latest_forecast.shown_as(df, texts): a Styler that shows "50 (40-60)" text but keeps the number, so headers sort
    numerically. Roster and leaderboard open sorted by points so far, then projected points.
- app_data/cards.csv: slim public card table (committed), one row per player per season, written
  by notebook 10 via player_card.export_app_table(by_season=True). Only columns the card draws;
  no raw MoneyPuck situation stats. (Notebook 09 wrote the earlier 2025-26-only version.)
- player_card.build_season_cards: full card table for one season (same steps as notebook 08).
- season = start year (MoneyPuck convention): 2025 = 2025-26. Display season_label, never the integer.
- player_card.HIDDEN_ROWS: card rows that are computed but not drawn (currently oz_pct_ev).
- requirements.txt: what app.py needs for Streamlit Community Cloud, pinned to the hockey env (scipy added for
  the live Simulator and Franchise pages).
- tests/ + pytest.ini (Autonomous Run 1): markers private (needs data/; need(...) skips cleanly) and local (git
  archive copy with no data/, runs the public tier in a subprocess; allows only the tracked data/README.md). conftest
  points HOCKEY_STANDINGS_URL at tests/fixtures/standings.json (made-up teams) before any page import, so no test calls
  the NHL. Pages are tested through app.py + switch_page (test_app_pages.run_page). Bit for bit: tests/make_fixtures.py
  wrote data/test_fixtures/run_scenario_small.npz (gitignored) from the committed code BEFORE any change and refuses
  to overwrite; tests/scenarios.py replays it. test_private_update_cache rebuilds every update cache like refresh.py.
  test_notebook29_guard fails if notebook 29 loses its PF/PS/PH export calls. CI: .github/workflows/tests.yml,
  python-version "3.12", pip install -r requirements.txt pytest, pytest -m "not private and not local".
  Run all: /opt/anaconda3/envs/hockey/bin/python -m pytest
- src/bayes_talent.py + notebook 33 (RESEARCH ONLY, nothing imports it): PyMC hierarchical model of skater talent,
  walk-forward on nb18's targets (train 2009-11, 2013-17; test 2018, 2021-25; next-season GAR/60, minutes-weighted RMSE
  on nb18's 3,818 test rows; baselines rebuilt and asserted: nb15 0.27318, nb18 0.26653). theta ~ N(mu_g + X beta_g,
  sigma_g) with X = nb18's prior inputs (NHLe ppg, log pick, undrafted, experience; NHLe refit through 2017); "pooling"
  variant without X. League level per season FIXED from the data (a free season effect is confounded with age);
  Mundlak terms (player mean age, age^2); aging centered like nb15 (chosen on training). NUTS 4 x 1000. Result: 0.2697
  test (worse than nb18, +0.0032 [+0.0016, +0.0047]); stacking weight 0; better 80% coverage (0.784 vs 0.770).
  2009 target doesn't converge (one-season window; documented). Needs pymc 6.4 + arviz 1.3 (hockey env only).
- src/young_players.py + notebook 39 + RESEARCH_39.md (Research Run 4, branch auto-run-4; RESEARCH ONLY, exploratory,
  nothing imports it; reads data/, writes nothing): young players vs. draft pedigree. Plan pre-registered in notebook
  section 0 (commit d77dd29) before any code. Rookie = first NHL season with 40+ GP (24/34/28 in 2012/2019/2020), age
  <= 25 on Feb 1, from career_totals NHL rows; tiers top 10 / 11-end of round 1 / rounds 2-3 / rounds 4+ / undrafted.
  Part 1: year 2 GAR/60 on nb18's test rows (bayes_talent.baselines, checked): repeat, draft only, nb18, nb18 + rookie
  finishing luck (no gain); breakout = z > 1.2816 vs nb18 (luck_fit miss size), (d)'s flag has no skill. Part 2: no
  slump beyond regression (nb18 miss vs other <= 25). Part 3: OLS of next TOI/GP and next GAR/60 (standardized within
  F/D, same rows) on current performance + log pick + controls; compare log-pick coefficients (A) and exchange rates
  (B), bootstrap by player; key sensitivity = nb15 walk-forward talent as the control (never nb18: its prior has draft
  position). Recommended full study: part 3. Never prints MoneyPuck columns per player. Tests: tests/test_young_players.py
  (synthetic, public tier).
- src/public_names.py + app_data/names.csv (TRACKED, playerId, name, variants from the saved NHL profiles): display
  fix for MoneyPuck's accent damage ("Sttzle", "Stutzle" -> Stützle). fix_name replaces a name only if it equals an
  ACCENTED NHL spelling with its accented letters deleted or folded; real name differences (Mitch/Mitchell) stay.
  Applied at load time in almanac.py (load_cards), forecast.py (+ private profiles, local), franchise.py
  (Progression). player_card.export_app_table(names=None) is add-only; almanac_season.export_season passes names.csv,
  so notebook 35 writes NHL spellings into new rows. Search lists (Almanac, local Forecast) add
  PN.search_alias, the plain-letter spelling, so "Stutzle" still finds "Tim Stützle". Allowlist: str.isalpha letters + space - ' . ( ). Refresh with
  PN.export_names(PH.page_players("app_data"), PN.profile_dirs(ROOT), "app_data/names.csv") when new players appear.
- src/grading.py + notebook 36 (forecast grading, weekly, last in the weekly routine below): per entry with an update cache, rebuilds
  the per-game chances with BX.win_probabilities (entry seed, n_sims, trades, sit-outs) and ASSERTS the replay gives
  the entry's teams.csv points exactly; preseason rival = same call with updated=None ("Preseason ratings, with the
  entry's rosters"); pace = log5 of points % + home ice; home ice = game_probabilities(0) (54.1%). Log loss, Brier,
  hit rate per game (bootstrap by game) and team points RMSE (bootstrap by TEAM), 2,000 resamples, 95%, paired diff
  vs the forecast. 2026-11-09 (no cache): team points only. Results from the newest entry's evidence/results.csv.
  Writes app_data/grading/<results through>/ (summary.csv + meta.json, TRACKED, never overwritten) via
  src/public_grading.py (pandas only: allowlist, write_grading, read_latest, intervals_overlap) and the private
  data/grading/<date>/games.csv (ignored). The Latest forecast page's "How accurate has this been?" expander reads
  the newest folder (hidden with a note if none); "Too few games to tell yet" when the forecast's interval overlaps
  a rival's.
- scripts/keep_awake.py + .github/workflows/keep_awake.yml: Playwright (pinned 1.65.3) visits the live site every
  hour (cron "17 * * * *" since Run 3; was "23 */4 * * *", which got only 2 of ~12 scheduled runs Dec 8-10) + manual
  run, and clicks "Yes, get this app back up!" if it is asleep. Works only after a push; GitHub pauses schedules
  after 60 days without repo activity and may skip runs (weekly.py's report counts them, warns under 100 in 7 days).
- scripts/weekly.py (Autonomous Run 3, branch auto-run-3, RUN_LOG_3.md): the weekly routine in one command,
  `/opt/anaconda3/envs/hockey/bin/python scripts/weekly.py`. Preflight (stops on any FAIL): branch main, tree clean
  (on a rerun within the same week, i.e. after an earlier try started steps, changes under app_data/ and notebooks/
  are allowed; --from alone doesn't loosen it), git fetch + main
  == origin/main, no Jupyter (ps for jupyter lab/notebook/server or ipykernel_launcher, plus `jupyter server list`
  entries whose port answers; a stale runtime file is ignored), sys.executable = the hockey python. Then the y/n
  question about data/sit_out_2026-27.csv and data/trades_2026-27.csv ("n" prints a checklist, exits 0). Steps:
  29, 35, names (RUN_LOG.md section 3's PN.export_names call, run from the repo folder), 36, 37, tests
  (pytest -m "not local"), report. Notebooks run with nbclient (papermill isn't installed), kernel python3, cwd =
  notebooks/, cell timeout 1 h; on success ONLY each code cell's outputs and execution_count are copied into the
  notebook's own JSON (metadata, kernelspec, language_info, cell ids or their absence unchanged; written indent 1,
  ensure_ascii False, trailing newline, atomic replace via logs/). On failure the notebook is untouched and the run
  copy goes to logs/weekly_<date>_<step>_failed.ipynb. Notebook 29 counts as FAILED when it prints "THE SAVE IS
  BLOCKED" or a "Not saved" line other than "already exists" (drift; note cell 23 still rewrites app_data/simulator/
  and headshots.csv after a blocked save, hence the rerun rule above). Causes are read ONLY from the error's
  ename/evalue (CellExecutionError), never the cell code or printout. Translations: drift (players, rows for
  trades/drift_ack, next T/W ids), day not complete, network, 37's "run notebook 35 first", timeout, dead kernel,
  else the last 30 error lines; warnings only: MoneyPuck "FAILED, kept old", "PUBLISH GSAx: False". Finished
  steps are remembered in logs/weekly_state.json ({started, attempted, done}; valid for 5 days after "started", so a
  Tuesday rerun continues Monday's week; plain rerun resumes; --from STEP reruns from there). Unknown errors, names
  and setup failures say "ask for help, share the log". nbclient coalesce_streams=True (one stream per cell).
  Report (read-only): keep-awake runs in 7 days via gh (in-progress runs aren't failures), the files to commit (only
  app_data/ and notebooks/, never *.partial), a loud STOP if data/ (except data/README.md) is tracked or changed
  (then no "Next:" steps and exit 1; also none when the tests failed), a suggested message "Weekly refresh <date> (games
  through <newest forecast entry>): ...". Never git add/commit/push. macOS: caffeinate -i -w <pid> on a real run.
  Flags: --plan (runs nothing, asks nothing, writes nothing), --from {29,35,names,36,37,tests,report}, --yes and
  --repo/--notebook-dir/--no-fetch (tests only). Log: logs/weekly_<date>.log (logs/ gitignored). Kernel stderr goes
  to the log. HOCKEY_TODAY works like notebook 29's. Tests: tests/test_weekly.py (throwaway git repos, no push:
  A plays GitHub, B is its clone; fake notebooks; kernel tests skip without nbclient/ipykernel, as in CI; the two
  `local` + private tests run real notebooks 36/37 on the real data with the executed copy written to /tmp, skipped
  if the dated folder is missing, and check data/ and app_data/ file times are unchanged).
- Hands-off Mondays (Autonomous Run 5, branch auto-run-5, RUN_LOG_5.md): `scripts/weekly.py --auto` ->
  scripts/weekly_auto.py. Order: lock (logs/weekly_auto.lock), wait up to 10 min for the internet, "started" message,
  weekly.py's preflight, the roster step, the usual steps and tests, then commit + plain push of main ONLY if everything
  passed (files_to_commit: still on main and the same HEAD, only paths matching WEEKLY_FILES (a notebook
    with a NEW public file needs it added there, or the run stops), no edits after the last writing step, notebook code
    equal to HEAD's, no deletions, no file over 95 MB; commit_files: the staged set must equal the list), then hockey-learning/build_site.sh (failure = warning), then
  the success message. Any failure: nothing committed, a high-priority message (where, what happened, what to do, log).
  THE ONE EXCEPTION to rule 3: this script commits and pushes by itself, started by launchd or Ryan. Claude never runs
  --auto or --auto-check. Resume: logs/weekly_auto.json keeps fingerprints of a failed auto run's files; the next --auto
  builds on them only if unchanged, and skips finished steps only in the same Monday-to-Sunday week. --from with --auto is
  refused. weekly.py's hooks are add-only (`_run(auto=None)`); tests/test_weekly_auto.py compares its output with commit
  583f8be's.
  - src/auto_roster.py: downloads the new score days and boxscores itself (notebook 29 then finds them saved), calls
    refresh.roster_drift unchanged. Clean move (one change of team, on an NHL roster, in the bundle, no earlier trades
    row) -> a row with id A1, A2, ... and note "auto-logged from NHL boxscores ..."; a sit-out player who has played after
    his `since` is removed (never added). Anything unclear = NeedsRyan, no file changed. No-roster call-ups only warn
    (Ryan's choice, Dec 15). Copies of both files go to logs/backup_*. It sees only players who have PLAYED for the new
    team. A player with two applied trades crashes lineups.apply_trades (known), so a second move stops instead.
  - watch() (weekly_auto.py) is called every hour by keep_awake_local.py: resends logs/unsent_messages.json, and reports a
    refresh that died, hangs, or never ran on a Monday, once each (memory in logs/weekly_auto.json).
  - scripts/notify.py: ntfy; the topic is only in ~/.config/hockey-war/ntfy.json (setup/show/test). Never put it in a
    log, a commit or a doc. send() returns a reason, never raises.
  - scripts/schedule/: launchd jobs com.hockeywar.weekly (Mon 10:00), .stayawake (Mon 09:55, caffeinate 15 min),
    .keepawake (hourly at :47, keep_awake_local.py around the unchanged keep_awake.py; one message at the 3rd failure in
    a row), .check (no schedule, --auto-check). install.sh [--uninstall] is for Ryan only. launchd's own logs:
    ~/Library/Logs/hockey-war/. The folder must be on a clean main on Mondays.
  - Private website: ~/Documents/hockey-learning (its own local git, env hockey-docs), build_site.sh; it only reads this
    repo. Changing a code cell of notebooks 15, 18, 20, 24, 28, 29, 33, 34, 37 or 39 hides that cell's note there until
    the note is updated.
- WEEKLY ROUTINE (by itself on Mondays with --auto; this is the by-hand version):
  `/opt/anaconda3/envs/hockey/bin/python scripts/weekly.py`, which runs, in this order: notebook
  29, notebook 35 (Almanac 2026-27), the names.csv refresh command (PN.export_names above), notebook 36, notebook 37
  (goalie stats), then the tests, and lists the files to commit: app_data/forecast/, app_data/simulator/,
  app_data/headshots.csv, app_data/cards.csv and the other Almanac files (shot_grid.csv, shot_totals.csv,
  shot_cells.csv, goal_cells.csv, shot_cells.json, cards_in_progress.json), app_data/names.csv, app_data/grading/,
  app_data/goalies/ and the executed notebooks. Ryan commits in VS Code, pushes, and checks the Actions tab.
- Branch auto-run-1: Autonomous Run 1 (tests/CI, notebooks 33 and 36, names fix, keep-awake, docs). RUN_LOG.md is
  its plain-English record (decisions, installs, next steps, study guide).

## Environment
Mac. Always use the conda env Python: /opt/anaconda3/envs/hockey/bin/python
Run the app: /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py

## Working with Ryan
Ryan is a beginner building a portfolio project. Explain what you're doing and why in
plain language, one step at a time.

## Rules
1. Read README.md and the relevant src/ files first, and explain the plan before writing code.
2. Ask before installing anything.
3. Never delete files, never run git push, never commit. Ryan reviews and commits in VS Code.
   The one exception is the script `scripts/weekly.py --auto`, which commits and pushes by itself when Ryan's Mac (or
   Ryan) runs it. Claude never starts it.
4. Never publish raw MoneyPuck data (season or shot-level columns such as xG, shots, Corsi/Fenwick,
   on-ice stats, TOI splits) or anything in data/; data/ stays private (gitignored). Public (tracked)
   data is only app_data/: the slim card table (cards.csv, shot_grid.csv, shot_totals.csv, as before)
   and the Forecast snapshot app_data/forecast/<evidence date>/, built by src/public_forecast.py
   (export_public), whose check fails on any other column. Ryan's decision: derived Forecast outputs
   (projections, OVR, team odds) and real NHL game stats may be public. Also public: the simulator bundle
   app_data/simulator/ (src/public_simulator.py, its own allowlist; model outputs and NHL data only, ice time from
   the NHL, never MoneyPuck) and app_data/headshots.csv (src/public_headshots.py: playerId + NHL photo URL or the
   built-in silhouette; no image files). Also app_data/names.csv (src/public_names.py: playerId + NHL name
   spellings) and app_data/grading/<date>/ (src/public_grading.py: forecast scores, game counts, intervals only).
   Also app_data/shot_cells.csv, goal_cells.csv, shot_cells.json (src/shot_cells.py: counts per 3 ft square from
   NHL play-by-play only) and app_data/goalies/<date>/ (src/public_goalies.py: NHL boxscore stats + our GSAx).
   Forecast allowlist:
   - players.csv: playerId, name, team, position, age, ovr, gp, g, a, rest_g, rest_g_p10, rest_g_p90,
     rest_a, rest_a_p10, rest_a_p90, rest_p, rest_p_p10, rest_p_p90, season_g, season_g_p10,
     season_g_p90, season_a, season_a_p10, season_a_p90, season_p, season_p_p10, season_p_p90,
     pre_p60, upd_p60
   - teams.csv: team, real_gp, real_points, points, points_p10, points_p90, playoff_pct, division_pct,
     presidents_pct, team_bonus_pre, team_bonus_upd
   - meta.json: evidence_through, run_date, backfilled, sit_out, trades_applied, settings, git_commit,
     exported, ovr_note
   Ryan allows private, temporary analysis copies in Claude's cloud workspace (never published).
5. MoneyPuck permission (written, email reply to Ryan, Dec 1, 2026): a script may download ONLY
   seasonSummary/2026/regular/skaters.csv and goalies.csv, once a week, non-commercial, with credit shown
   (notebook 29 step 1b). Nothing else on MoneyPuck (shot files, other seasons, other pages) may be downloaded
   automatically without asking MoneyPuck first. The files stay private in data/ (rule 4 unchanged).
