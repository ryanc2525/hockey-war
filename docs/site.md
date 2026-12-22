# The Streamlit site: app.py, pages, shared public helpers

Read before touching app.py, app_pages/, app_data/simulator/, headshots, names, search, hover help or requirements.txt. Rules and the short map are in CLAUDE.md.

- app.py: Streamlit app, three pages: Almanac, Forecast, Franchise (st.navigation; st.set_page_config only here). Never recomputes WAR.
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

  - latest_forecast.shown_as(df, texts): a Styler that shows "50 (40-60)" text but keeps the number, so headers sort
    numerically. Roster and leaderboard open sorted by points so far, then projected points.

- requirements.txt: what app.py needs for Streamlit Community Cloud, pinned to the hockey env (scipy added for
  the live Simulator and Franchise pages).

- src/public_names.py + app_data/names.csv (TRACKED, playerId, name, variants from the saved NHL profiles): display
  fix for MoneyPuck's accent damage ("Sttzle", "Stutzle" -> Stützle). fix_name replaces a name only if it equals an
  ACCENTED NHL spelling with its accented letters deleted or folded; real name differences (Mitch/Mitchell) stay.
  Applied at load time in almanac.py (load_cards), forecast.py (+ private profiles, local), franchise.py
  (Progression). player_card.export_app_table(names=None) is add-only; almanac_season.export_season passes names.csv,
  so notebook 35 writes NHL spellings into new rows. Search lists (Almanac, local Forecast) add
  PN.search_alias, the plain-letter spelling, so "Stutzle" still finds "Tim Stützle". Allowlist: str.isalpha letters + space - ' . ( ). Refresh with
  PN.export_names(PH.page_players("app_data"), PN.profile_dirs(ROOT), "app_data/names.csv") when new players appear.
