# Weekly refresh, automation, grading and tests

Read before touching refresh, public_forecast, grading, auto_roster, scripts/, the GitHub workflows, tests/ or notebooks 29, 35 and 36. Rules and the short map are in CLAUDE.md.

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
  old file (a failed .partial.csv stays; never deleted). See the MoneyPuck permission in CLAUDE.md, rule 5.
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

- tests/ + pytest.ini (Autonomous Run 1): markers private (needs data/; need(...) skips cleanly) and local (git
  archive copy with no data/, runs the public tier in a subprocess; allows only the tracked data/README.md). conftest
  points HOCKEY_STANDINGS_URL at tests/fixtures/standings.json (made-up teams) before any page import, so no test calls
  the NHL. Pages are tested through app.py + switch_page (test_app_pages.run_page). Bit for bit: tests/make_fixtures.py
  wrote data/test_fixtures/run_scenario_small.npz (gitignored) from the committed code BEFORE any change and refuses
  to overwrite; tests/scenarios.py replays it. test_private_update_cache rebuilds every update cache like refresh.py.
  test_notebook29_guard fails if notebook 29 loses its PF/PS/PH export calls. CI: .github/workflows/tests.yml,
  python-version "3.12", pip install -r requirements.txt pytest, pytest -m "not private and not local".
  Run all: /opt/anaconda3/envs/hockey/bin/python -m pytest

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
  29, notebook 35 (Almanac 2026-27), the names.csv refresh command (PN.export_names, in docs/site.md), notebook 36, notebook 37
  (goalie stats), then the tests, and lists the files to commit: app_data/forecast/, app_data/simulator/,
  app_data/headshots.csv, app_data/cards.csv and the other Almanac files (shot_grid.csv, shot_totals.csv,
  shot_cells.csv, goal_cells.csv, shot_cells.json, cards_in_progress.json), app_data/names.csv, app_data/grading/,
  app_data/goalies/ and the executed notebooks. Ryan commits in VS Code, pushes, and checks the Actions tab.
- Branch auto-run-1: Autonomous Run 1 (tests/CI, notebooks 33 and 36, names fix, keep-awake, docs). RUN_LOG.md is
  its plain-English record (decisions, installs, next steps, study guide).
