# Hockey WAR: context for Claude

Repo: github.com/ryanc2525/hockey-war (public). Live site: https://hockey-almanac.streamlit.app/
- Almanac: single-season WAR for NHL skaters (v0.4) and Baseball Savant-style player cards, 2021-22 to 2026-27.
- Forecast: 2026-27 projections, OVR ratings, season simulator and Franchise page. Live, updated weekly.

This file loads in every chat, so keep it short. Module detail goes in docs/, not here.

## Rules
1. Read the docs/ file for the area you're changing (table below) and the src/ files involved, then explain the plan
   before writing code. README.md is the public write-up: open it only for the methods/results story or to edit it.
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

## Where the detail is
Open only the file the task needs. If a task crosses areas, open each one.

| Working on | Read |
|---|---|
| WAR model, cards, shot maps, cards.csv | docs/almanac.md |
| app.py, any page in app_pages/, app_data/simulator/, headshots, names, search, hover help | docs/site.md |
| Projections, OVR, simulator, lineups, trades, franchise engine, progression, box scores, goalies | docs/forecast.md |
| Weekly refresh, weekly.py, --auto, roster moves, notifications, grading, tests, CI | docs/weekly.md |
| Notebooks 33, 34, 39 (research only) | docs/research.md |

RUN_LOG*.md and RESEARCH_39.md are history (why a decision was made). Don't read them unless asked.
When a module changes, update its entry in docs/ in the same piece of work.

## Easy to break
- Never overwrite: data/cards_2025-26.csv (notebook 10's reference), data/trades_2026-27.csv and
  data/roster_overrides.csv (hand-kept; the weekly script adds rows to trades), anything in data/forecast_log/,
  the dated folders in app_data/forecast/, app_data/grading/ and app_data/goalies/, and data/test_fixtures/.
- The OVR scale (ratings.py) is LOCKED, and the in-season update settings (data/forecast_log/settings.json) are frozen.
- season = start year (2025 = 2025-26). Show season_label, never the integer.
- app.py never recomputes WAR. The live site has no data/ folder and about 1 GB of memory, so public pages may read
  only app_data/ (plus the one live NHL standings call).
- Test pages through app.py + switch_page, not the page file alone.
- Notebook order: 20 after 22; 27 after a notebook 26 REFRESH; 37 after 35.
- Changing a code cell in notebooks 15, 18, 20, 24, 28, 29, 33, 34, 37 or 39 hides its note on the private learning site.

## Weekly refresh
Runs by itself Mondays at 10:00 (launchd, `scripts/weekly.py --auto`) and commits and pushes only if everything passes.
The folder must be on a clean, pushed main by then. Claude never runs --auto or --auto-check.
By hand (Ryan): `/opt/anaconda3/envs/hockey/bin/python scripts/weekly.py`

## Environment
Mac. Always use the conda env Python: /opt/anaconda3/envs/hockey/bin/python
Run the app: /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py
Run the tests: /opt/anaconda3/envs/hockey/bin/python -m pytest

## Working with Ryan
Ryan is a beginner building a portfolio project. Explain what you're doing and why in
plain language, one step at a time.
