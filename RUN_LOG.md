# Autonomous Run 1: what was done, and why

This file is the plain-English record of Autonomous Run 1, written for Ryan to read after the run. Everything
here happened on the branch `auto-run-1`. Nothing was pushed, and `main` was not touched.

Contents:
0. Before the run: the stashed notebooks
1. Step 1: tests and CI
2. Step 2: the Bayesian talent model (notebook 33)
3. Step 3: the name-spelling fix
4. Step 4: forecast grading (notebook 36)
5. Step 5: keeping the live site awake
6. Step 6: docs
7. Step 7: independent review
8. Decisions made without Ryan
9. Installs
10. What isn't finished
11. Ryan's next steps
12. Learn it later

## 0. Before the run: the stashed notebooks

The run had to start from a clean `main`. Three notebooks had small changes that Jupyter made on its own when
they were opened, and nothing in their code or outputs had changed:

- `notebooks/05_multi_season.ipynb`: the kernel's display name changed from "Python 3" to "hockey", and a
  `language_info` block was added.
- `notebooks/16_nhle.ipynb` and `notebooks/28_inseason_update.ipynb`: each cell got an `"id"` field.

On Ryan's instruction, another session stashed them (put them aside without losing them):

    git stash push -m "pre-run-1 notebook noise (05, 16, 28)" -- notebooks/05_multi_season.ipynb notebooks/16_nhle.ipynb notebooks/28_inseason_update.ipynb

That is `stash@{0}`, "On main: pre-run-1 notebook noise (05, 16, 28)". The run never applied, popped or
dropped it. To deal with it later:

- See it: `git stash list`
- Get the changes back (on `main`): `git stash apply stash@{0}`
- Or throw them away if you don't want them: `git stash drop stash@{0}`

## 1. Step 1: tests and CI

**What was built, and why.** Until now, the project checked itself inside notebooks: an `assert` here, a
"matches to 1e-9" there. That works, but nothing reran those checks automatically. Automated tests are a set of
small programs that rerun the important checks in seconds, every time, so a change that breaks something is
caught at once. CI ("continuous integration") means GitHub runs the tests by itself on every push.

The tests come in three tiers, because some of them need private files:

- **Public tests** use only files git tracks. They are what GitHub runs, and they match the live site's
  situation (no `data/` folder).
- **Private tests** (marked `@pytest.mark.private`) need `data/`. When a file is missing they skip with a short
  note instead of failing, so they are harmless on GitHub.
- **Local tests** (marked `@pytest.mark.local`) need this git checkout. There is one: it copies the tracked
  files to a temporary folder and runs the public tests there.

**Files**

| File | What it tests |
|---|---|
| `pytest.ini` | settings: where the tests are, the two markers |
| `tests/conftest.py` | shared setup: puts `src/` on the import path, points the live standings at a fake file, `need()` for private files |
| `tests/fixtures/standings.json` | made-up NHL standings, so no test calls the NHL |
| `tests/test_public_allowlists.py` | every public file passes its allowlist (forecast snapshots, simulator bundle, headshots, cards), and each check refuses bad input |
| `tests/test_game_probabilities.py` | the exact game chances add up to 1 and match 400,000 simulated games |
| `tests/test_standings.py` | points (win 2, OT loss 1), the playoff format (3 per division + 2 wild cards), the tiebreaks |
| `tests/test_franchise_checks.py` | all 7 blocking lineup errors and all 3 warnings on the Franchise page |
| `tests/test_boxscore.py` | box scores: totals exact, nobody assists his own goal, two different assisters |
| `tests/test_notebook29_guard.py` | notebook 29 still calls all three public exports (the Dec 8 lost-cell problem) |
| `tests/test_app_pages.py` | every page loads without an error (Streamlit's AppTest) |
| `tests/scenarios.py`, `tests/make_fixtures.py` | three small fixed-seed simulator runs, saved once before any change |
| `tests/test_private_bitforbit.py` | private: those runs still give exactly the same numbers; the bundle files are unchanged |
| `tests/test_private_update_cache.py` | private: every update cache still reproduces its forecast log entry |
| `tests/test_public_copy.py` | local: the public tests pass on a copy of the tracked files with no `data/` |
| `.github/workflows/tests.yml` | GitHub runs the public tests on every push and pull request |

The bit-for-bit fixture (`data/test_fixtures/run_scenario_small.npz`, private and gitignored) was saved first,
before anything was installed or changed, from the committed code. That's what makes it proof: any later change
that moves a simulator number by even the last decimal fails `test_private_bitforbit.py`.

**How to check it**

    /opt/anaconda3/envs/hockey/bin/python -m pytest                                    # everything
    /opt/anaconda3/envs/hockey/bin/python -m pytest -m "not private and not local"     # what GitHub runs
    /opt/anaconda3/envs/hockey/bin/python -m pytest -m private                         # only the private ones

**Results**

- Public and private tests: 69 passed in about 100 seconds (the four update-cache rebuilds take most of it).
  At the end of the run, with steps 2 to 4 and both reviews' fixes: 113 passed (all tiers; see section 7).
- Local tier: the public tests on a `git archive` copy with no private data: passed (about 9 seconds).
- Fresh virtual environment (the live site's situation): `/tmp/run1-venv`, made with the hockey Python
  (3.12.15) and only `requirements.txt` plus pytest, from PyPI. Run on a `git archive HEAD` copy in
  `/tmp/run1-copy`: **63 passed, 4 deselected** (the private ones) in 27 seconds. The versions pip installed
  match the hockey env exactly (numpy 2.5.3, pandas 3.0.6, scipy 1.18.1, streamlit 1.64.0, matplotlib 3.11.2).

To repeat the fresh-venv check yourself:

    /opt/anaconda3/envs/hockey/bin/python -m venv /tmp/my-venv
    /tmp/my-venv/bin/pip install -r requirements.txt pytest
    mkdir /tmp/my-copy && git archive HEAD | tar -x -C /tmp/my-copy
    cd /tmp/my-copy && /tmp/my-venv/bin/python -m pytest -m "not private and not local"

**Two things to know**

- `data/README.md` is tracked by git (it explains the folder), so the "no data" copy has exactly that one file
  in `data/`. The local test allows it and nothing else.
- The bit-for-bit fixture stores text columns (names, teams) as Python objects, so the test loads it with
  `allow_pickle=True`. That's safe here because it is our own file, made by `tests/make_fixtures.py`.

## 2. Step 2: the Bayesian talent model (notebook 33)

**The question.** Notebooks 15 and 18 estimate each skater's true talent by blending his last three seasons and
pulling him toward an expected level. How hard to pull was tuned by backtest. The textbook alternative is a
**Bayesian hierarchical model**, where the pull is learned from the data: players are assumed to come from a
group (forwards or defensemen), and the model estimates the group's spread at the same time as every player's
talent. Does it predict next season better?

**What was built**

- `src/bayes_talent.py` (research only; nothing in the app or the forecast imports it) and
  `notebooks/33_bayesian_talent.ipynb` (a beginner explanation before every code cell).
- **Same test as notebook 18, checked first.** The notebook rebuilds notebook 15's and notebook 18's test errors
  by calling their own functions and stops unless they match: 0.27318 and 0.26653 (they did, to 1e-4). Same
  target (next season's GAR/60, which is WAR/60 times 6), same rows (300+ minutes in the target season and a
  season the year before: 3,818 test player-seasons), same metric (minutes-weighted RMSE), same seasons (train
  targets 2009-11 and 2013-17, test 2018 and 2021-25).
- **The model**, fit separately for every target season on the three seasons before it (walk-forward, so it
  never sees the future):
  - GAR/60 of player i in season s = league level of season s + talent of i + aging(age) + noise;
  - noise has a part that shrinks with minutes (sampling luck) and a floor (real year-to-year change), the shape
    notebook 17 found;
  - talent ~ Normal(group center + player information x beta, sigma). The player information is notebook 18's
    (pre-NHL scoring translated by NHLe, log draft pick, undrafted, NHL experience), with NHLe factors refit on
    training seasons only, like notebook 18. That is the main ("regression") version. A second ("pooling")
    version leaves the player information out (Ryan's amendment 1);
  - aging: a quadratic curve per group, centered at 27, plus the player's average age in the window in the group
    center (a "Mundlak" term), so the curve is learned from how the same player changes.
- **Sampler:** NUTS (PyMC's default), 4 chains of 1,000 draws after 1,000 warm-up steps, for all 28 main fits
  (14 targets x 2 versions) and every extra fit. Each fit took 7 to 22 seconds, so ADVI was never needed for
  speed (amendment 2 is covered by the side-by-side comparison below).

**Results** (notebook 33 as saved: a fresh run of 10.6 minutes; the first fresh run took 11.1)

| Model | Train error | Test error | vs. notebook 18 (95% interval) | vs. notebook 15 |
|---|---|---|---|---|
| Notebook 15 | 0.2587 | 0.2732 | +0.0067 (+0.0049 to +0.0084) | |
| Notebook 18 (live) | 0.2515 | 0.2665 | | -0.0067 |
| Bayes, regression (main) | 0.2538 | 0.2697 | +0.0032 (+0.0016 to +0.0047) | -0.0035 (-0.0057 to -0.0013) |
| Bayes, pooling | 0.2571 | 0.2727 | +0.0062 (+0.0041 to +0.0083) | -0.0004 (-0.0020 to +0.0011) |
| Average (Bayes + nb18) | 0.2521 | 0.2671 | +0.0006 (-0.0002 to +0.0014) | |
| Stacked (w = 0.00) | 0.2515 | 0.2665 | 0 | |

Intervals: bootstrap over players, 2,000 resamples. The independent review's fresh rerun repeated every saved number
exactly. An earlier version of the notebook gave 0.2696 for the main model, with the same conclusions.

- **80% ranges:** the main model's caught 78.4% of test seasons (forwards 78.5%, defensemen 78.2%); notebook 18
  with notebook 17's ranges caught 77.0% (defensemen 75.1%). Pooling: 78.5%.
- **Sampler checks:** all 6 test fits and 7 of 8 training fits passed (R-hat at most 1.010, bulk ESS at least
  856, no divergences). The 2009-10 target failed in both versions (R-hat 1.07 and 1.14; 1.23 in the first run). Its window has a single season, so each
  player has one row, and the model can't separate "talents are spread out" from "one season is noisy". A
  longer warm-up (3,000 steps) only got R-hat to 1.08, so it's the data, not the sampler. Section 9b of the
  notebook redoes the two training-season choices without 2009-10 and gets the same answers.
- **Posterior predictive check** (2025-26 fit, in-sample): the 10-90 ranges hold 82% to 93% of real seasons by
  minutes band, a little wide in-sample; out of sample (above) they are right at 80%.
- **Prior sensitivity:** priors 1/3 and 3 times as wide change test error by at most 0.0001 and coverage by
  at most 0.004.
- **NUTS vs. ADVI on 2025-26:** NUTS error 0.2557 (coverage 79.4%) in 12.2 s; ADVI 0.3175 (coverage 98.1%) in
  5.6 s. The approximation was twice as fast and much worse (its ranges far too wide).
- **Hockey check** (fit on 2023-24 to 2025-26, ranked for 2026-27): McDavid, Matthews, Draisaitl, Caufield,
  Pastrnak, MacKinnon, Kucherov, Kaprizov, Jack Hughes, Robertson at the top. No fringe player in the top 20
  (smallest 3-season minutes 3,297). The top 15 are all forwards; the top defensemen are Makar, Dahlin, Quinn Hughes,
  Fox and Werenski. Defensemen sit lower on this scale, as in the WAR model itself (regulars: forwards average
  0.043 WAR/60, defensemen 0.014).

**Verdict: not adopted.** It beats notebook 15 but loses to notebook 18 beyond noise, and a stacking weight fit
on training seasons puts 0% on it. Nearly all of notebook 18's gain over notebook 15 comes from the player
information, not from the Bayesian method (the pooling version is no better than notebook 15). Its real
strength is calibrated ranges, which is a candidate for later.

**Decisions**

- **League level fixed per season from the data.** The first version let each season have a free shift, and the
  aging curve came out as nonsense (forwards peaking at 21, test error 0.296). Inside a three-season window, a
  player is one year older every season, so "the league got better" and "players improve with age" can't be
  separated. Fixing the level from the data (minutes-weighted league GAR/60 per season) solved it. The free
  version is kept as an option and shown in notebook section 4.
- **Age is not in the player information X** (it is already in the aging curve and the Mundlak term), so it
  isn't counted twice.
- **Centering the aging curve** (removing the average yearly change, as notebook 15 does) was chosen on training
  seasons only: 0.2538 centered vs. 0.2541 not.
- **Disclosure:** while debugging, single fits on 2025-26 (a test season) were looked at; that is how the aging
  problem was found. The fixes came from the model's logic, and every choice in the notebook is made on training
  seasons, but the test seasons were not perfectly untouched during development.
- **Install:** PyMC 6.4.0 and ArviZ 1.3.0 from conda-forge into the hockey env (see section 9).

**How to check it:** open the notebook, or rerun it (about 11 minutes):

    mkdir -p /tmp/nb33-check
    cd ~/Documents/hockey-war/notebooks
    /opt/anaconda3/envs/hockey/bin/jupyter nbconvert --to notebook --execute --output-dir /tmp/nb33-check 33_bayesian_talent.ipynb

  (`--output-dir` writes the rerun to /tmp, so the committed notebook isn't changed.)

## 3. Step 3: the name-spelling fix

**The problem.** MoneyPuck's files drop accented letters, so the Almanac showed "Tim Sttzle" (and "Tim Stutzle" for
older seasons), "Michael Brandsegg-Nygrd", "Jani Hakanp" and so on. The NHL's own profiles have the right
spellings. The Forecast snapshots and the simulator files already used NHL names; the broken ones came only from
the MoneyPuck-based tables: `app_data/cards.csv` (public), and the private `data/forecast_table_2026-27.csv` and
`data/ratings_2026-27.csv` (Forecast Players/Teams tabs, Franchise Progression).

**What was built**

- `app_data/names.csv` (new public file, 1,894 players, 47 KB): `playerId, name, variants`. `name` is the NHL
  first + last name from the saved NHL profiles; `variants` are other spellings the profile stores (some names
  come in several languages, e.g. the Finnish "Olli Määttä" next to the default "Olli Maatta"). Built by
  `src/public_names.py` (`export_names`) for every player a page lists (`public_headshots.page_players`). Only NHL
  data. Its allowlist (`check_public_names`) allows exactly those three columns, one row per player, only
  players a page lists, and names made of letters from any alphabet (`str.isalpha`, so å, ö, ü, ě pass) plus
  space, hyphen, apostrophe, period and parentheses.
- **The display-time rule** (`public_names.fix_name`): a name is replaced with the NHL name only if it is accent
  damage: it equals an NHL spelling that has accented letters, with those letters deleted ("Sttzle") or with the
  accents removed ("Stutzle"). Every other name stays exactly as it is. That matters, because about 49 players have
  a genuinely different name in MoneyPuck (Mitchell Marner vs. the NHL's Mitch Marner, Alex vs. Alexander Kerfoot);
  those are a choice of name, not broken letters, so they were left alone.
- The pages map names when they load their tables, so the frozen public files are never rewritten:
  - `app_pages/almanac.py` (`load_cards`): the search list and the card header;
  - `app_pages/forecast.py` (`load_forecast`, local only): uses names.csv plus the private NHL profiles, because
    this tab lists about 900 prospects no public page shows (6 of them had broken names, e.g. "Ales Cech");
  - `app_pages/franchise.py` (Progression tables, local only): the same.
- **Exporter, for future weeks:** `player_card.export_app_table` gained an optional `names=` argument (default
  `None` = byte for byte the old output, tested), and `almanac_season.export_season` now passes
  `app_data/names.csv` when it exists. So **Ryan's next notebook 35 run writes NHL spellings into the 2026-27 rows
  of cards.csv** automatically. Older seasons' rows are never rewritten; the display fix covers them.

**Results**

- 19 players changed, 32 (player, spelling) pairs across the three tables, and every one is an accent fix,
  e.g. Tim Sttzle / Tim Stutzle -> Tim Stützle, Michael Brandsegg-Nygrd -> Michael Brandsegg-Nygård, Olli Mtt ->
  Olli Maatta, Matj  Blmel -> Matěj Blümel, Juraj Slafkovsk -> Juraj Slafkovský. Plus 6 prospects on the local
  Forecast tab (Jakub Vaněček, Vladimír Dravecký, Max Pšenička, Vojtěch Hradec, Štěpán Hoch, Aleš Čech).
- `tests/test_names.py`, 18 tests: the allowlist (including Stützle, Brandsegg-Nygård and a Scandinavian name),
  the rule on 9 examples, before/after over every name (each change is an accent fix, every other name and every
  other column unchanged), the exporter default unchanged, and AppTest on all three pages: each shows
  "Tim Stützle" and "Brandsegg-Nygård", and none shows any accent-damaged spelling as a whole name.
- Full suite after the change: 87 passed.

**How to check it**

    /opt/anaconda3/envs/hockey/bin/python -m pytest tests/test_names.py -v

**Keeping names.csv current.** New players (call-ups, a new season's cards) need a row. A missing row just keeps
MoneyPuck's spelling, so nothing breaks. To refresh it (after notebook 29, which saves the NHL profiles):

    cd ~/Documents/hockey-war
    /opt/anaconda3/envs/hockey/bin/python -c "import sys; sys.path.insert(0, 'src'); from pathlib import Path; import public_names as PN, public_headshots as PH; PN.export_names(PH.page_players('app_data'), PN.profile_dirs(Path('.')), 'app_data/names.csv')"

## 4. Step 4: forecast grading (notebook 36)

**The question.** Every weekly entry gave a win chance for every game still to come. Some of those games have now
been played. Is the forecast any good, and is it better than simple guesses?

**What was built**

- `src/grading.py` (private computing, used by notebook 36):
  - For every entry that has an update cache (Nov 10, Nov 15, Nov 30), it replays the simulation with the entry's
    own seed, number of seasons (10,000), trades and sit-outs, through `boxscore.win_probabilities` (the same
    per-game chances the Franchise calendar shows). **Before using it, it checks that the replay gives exactly the
    projected points the entry published** (all 32 teams, bit for bit), and stops if not. All three matched.
  - Three rivals on the same games:
    - "Preseason ratings, with the entry's rosters": the same call with `updated=None`, so the same trades,
      sit-outs and real results so far, but preseason player ratings and the preseason team bonus;
    - "Pace": each team's points percentage so far, turned into a win chance with the log5 formula, plus home ice
      on the log-odds scale;
    - "Home ice only": every team equal (the game model's chance at a strength edge of 0, which is 54.1% for the
      home team).
  - Scores per game: log loss, Brier score and hit rate of the home team's win chance (overtime and shootout wins
    count). Per team: RMSE of real points minus expected points over the games since.
  - 95% bootstrap intervals with 2,000 resamples, and the paired difference to the forecast on the same resamples.
  - The Nov 9 entry was backfilled and has no update cache, so its per-game chances can't be rebuilt. It is
    graded on team points only, from its projected points per remaining game. The Dec 7 entry has no games after
    it yet and shows as 0 games.
- `src/public_grading.py` (pandas only, safe for the live site): the allowlist (exact columns `entry, method,
  metric, value, lo, hi, n_games, n_teams, diff, diff_lo, diff_hi`; known methods and metrics only; dates as
  entries; whole numbers of games; the raw-stat word guard from public_forecast), `write_grading` (temporary
  folder, read back, check again, then rename; refuses to overwrite), `read_latest`, `intervals_overlap`.
- `app_data/grading/2026-12-07/` (new public folder, 2 files, about 10 KB): `summary.csv` and `meta.json`. Only
  scores, game counts and intervals. Never overwritten. The private per-game table is in
  `data/grading/2026-12-07/games.csv` (gitignored).
- `notebooks/36_forecast_grading.ipynb`: the grading with a beginner explanation before every code cell, a "which
  differences are real" table, a calibration check, the reading of the results, and the publish cell. Runs fresh
  in 0.8 minutes.
- The Latest forecast page (`app_pages/latest_forecast.py`) gained a **"How accurate has this been?"** expander
  under the tabs: pick an entry and a score; a table shows each method's score, its 95% interval, the number of
  games, and the difference to the forecast with its interval. Every header has hover help written for
  non-hockey fans. When the forecast's interval overlaps another method's, a "Too few games to tell yet" note
  names them (Ryan's rule). If there is no report card, the expander says so and shows nothing else. The "What
  this is and isn't" line "Accuracy grading comes later" now points to the new section.
- `tests/test_grading.py`, 19 tests (18 public, 1 private): the published files pass the check; intervals contain
  the score; the check refuses 8 kinds of bad change; writing never overwrites; `read_latest` skips a folder that
  fails; the page shows the expander; and (private) a fresh grading equals the published numbers to 1e-12.

**Results (games through Dec 7, 2026)**

| Entry | Games | Forecast log loss | Preseason | Pace | Home ice only |
|---|---|---|---|---|---|
| Nov 10 | 193 | 0.689 (0.652 to 0.726) | 0.688 | 0.722 | 0.706 |
| Nov 15 | 155 | 0.682 (0.641 to 0.726) | 0.678 | 0.723 | 0.700 |
| Nov 30 | 50 | 0.592 (0.526 to 0.667) | 0.628 | 0.613 | 0.703 |

- The forecast is clearly better than home ice only on Nov 30 (difference 0.111, interval 0.034 to 0.178) and
  clearly better than pace on Nov 15 (0.042, interval 0.007 to 0.080).
- Against the preseason ratings there is **no clear difference yet**. On Nov 30 the forecast is ahead (0.592 vs
  0.628) but the paired interval (-0.013 to 0.080) includes 0.
- Calibration (Nov 10 entry): home teams won 44% of the 193 games since, while the model gives two equal teams 54%
  at home (51% over the whole season so far). That is 2.8 standard errors below the model's 54% (2.0 below the season's 51%), worth watching, not yet a
  reason to change anything.

**Decisions**

- Team points RMSE intervals resample **teams**, not games. Resampling games and summing per team counts some
  games twice, which makes every team's miss bigger; in a first try every interval sat entirely above its own
  estimate (3.68 with interval 3.88 to 5.92). The per-game scores resample games, as planned.
- The "too few games to tell yet" note follows Ryan's wording: it shows when the forecast's interval overlaps a
  rival's. The table also shows the paired difference, which is a sharper test; notebook 36 section 4 lists
  which paired differences leave out 0.
- Pace and home ice get the league's overtime chance for their expected points (the game model's 22.0% at an
  even edge), so their expected points per game add to 2.22, like the game model's.
- The page reads only `app_data/grading/`, so it works on the live site. Notebook 29 was not changed.

**How to check it**

    /opt/anaconda3/envs/hockey/bin/python -m pytest tests/test_grading.py -v

**Every week, after notebook 29:** run notebook 36 (top to bottom), then commit `app_data/grading/`. It grades
every entry against the newest results, so the intervals narrow as games pile up. Each run writes a new dated
folder and never changes an old one; the page shows the newest.

## 5. Step 5: keeping the live site awake

(Step 5 ran in a helper agent while step 2's model was being built, so it was committed before step 2.)

**What was built, and why.** Streamlit Community Cloud puts a free app to sleep when nobody visits it for
12 hours (the docs' "App hibernation" section:
https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app). The next visitor then sees a
"Yes, get this app back up!" button and has to wait. A recruiter clicking your link might give up. So a small
robot visits the site regularly.

**Files**

- `scripts/keep_awake.py`: opens https://hockey-almanac.streamlit.app/ in a headless (invisible) Chrome using
  Playwright. If the app is up, it prints "awake already". If the sleep page shows, it clicks the wake button
  and waits for the app ("was asleep, clicked wake, now up"). Otherwise it prints "failed: ..." and exits with
  code 1. It only visits and clicks that one button.
- `.github/workflows/keep_awake.yml`: GitHub runs the script every 4 hours (at minute 23, UTC), and you can
  also start it by hand from the Actions tab ("Run workflow").

**Results**

- Local run against the live site: `Visiting https://hockey-almanac.streamlit.app/` then `awake already`
  (exit code 0, about 5 seconds). The site was awake, so the click-to-wake path has not been seen on a real
  sleeping app yet. A run against a made-up address printed `failed: Page.goto: net::ERR_NAME_NOT_RESOLVED`
  and exited with 1, as it should.
- The YAML file parses (`yaml.safe_load`).

**How to check it**

    /opt/anaconda3/envs/hockey/bin/python scripts/keep_awake.py

**Important:** the workflow does nothing until you push it to `main` on GitHub. Also, GitHub turns off
scheduled workflows after 60 days with no commits to the repo; any commit (or the Actions tab) turns it back
on.

## 6. Step 6: docs

- **README.md:** a "What this project shows" line under the status; notebook 33's result (table, "not adopted")
  in Forecast Phase 1; notebook 36's report card in Accuracy; the Bayesian model under "Tested and not
  adopted"; seven new rows in Methods (hierarchical regression, posterior checks and ADVI, ensembles, gradient
  boosting for expected goals, scoring rules for the live forecast, software testing); "Planned" keeps only what
  isn't done; a Testing section; notebook rows 33 to 36 (34 and 35 were missing); Limitations, Roadmap, Tools and
  the repo structure brought up to date. Every number was copied from the saved notebook outputs. Two outdated
  lines were corrected (decision 16).
- **CLAUDE.md:** entries for the tests, bayes_talent, public_names, grading/public_grading, the keep-awake
  workflow and this branch, in the existing style; rule 4's public list now names app_data/names.csv and
  app_data/grading/; the Latest forecast entry lists public_grading among its imports.
- **RUN_LOG.md:** this file.

## 7. Step 7: independent review

### Review 1

An independent reviewer (a separate agent that wrote none of this code) checked the branch on Dec 8, 2026, at
commit 26696cf. It changed nothing except this section. Scratch files are in `/tmp/review1/`.

| Check | Result | Evidence |
|---|---|---|
| 1. Full test suite | PASS | `/opt/anaconda3/envs/hockey/bin/python -m pytest -q` gave `107 passed in 164.62s`: 0 failed, 0 skipped. By tier (`--co -m ...`): 98 public, 8 private, 1 local. |
| 2. No forbidden path touched; git hygiene | PASS | `git diff --name-status main..auto-run-1`: 39 files, none under data/, app_data/forecast/ or app_data/simulator/. `git rev-parse main origin/main`: both 2a25ef1. `git ls-files data/`: only data/README.md. `git check-ignore -v`: data/test_fixtures and data/grading are ignored by .gitignore lines 48 and 49. `find` found no protected file (forecast log, bundle, trades, sit-outs, overrides, cards_2025-26) changed after main's last commit. One note: step 1 has three commits (finding 13). |
| 3. No MoneyPuck or raw data in tracked files | PASS | Every checker passed (`/tmp/review1/check_allowlists.py`): check_public on all 5 forecast snapshots, check_public_simulator (13 files), check_public_headshots, check_app_table on cards.csv (5,550 rows), check_public_names with page ids, read_grading on 2026-12-07. The new tracked files are names.csv (NHL names only), grading summary.csv and meta.json (scores only), a made-up standings fixture, and notebooks 33 and 36, whose outputs contain no MoneyPuck column names (searched for xGoals, icetime, Corsi, Fenwick, OnIce and others: 0 hits). `git diff main..auto-run-1 -- requirements.txt` is empty. |
| 4. Bit-for-bit defaults | PASS | `pytest tests/test_private_bitforbit.py tests/test_private_update_cache.py -v`: 6 passed (fixture match, bundle hashes, 4 update caches). Only two existing src files changed: player_card.export_app_table gained `names=None` (add-only; `test_export_app_table_default_is_unchanged` proves the default writes the same bytes), and almanac_season.export_season now always passes names.csv (an intended step 3 change, but untested; finding 8). No simulator, forecast or public-export file changed. |
| 5. Every page loads after a restart | PASS | Started `streamlit run app.py --server.headless true --server.port 8599`: `/`, `/forecast`, `/franchise` and `/_stcore/health` all returned 200. `pytest tests/test_app_pages.py -v`: 4 passed. An extra AppTest of the new accuracy section (switching to the Nov 9 entry after choosing another score) raised no error. Server stopped with `pkill -f "server.port 8599"`. |
| 6. Notebooks 33 and 36 run fresh | PASS | Both run as copies with `jupyter nbconvert --execute --output-dir /tmp/review1`. Notebook 36: 48 s, every output identical to the saved one except the run time (0.7 vs 0.8 minutes); the publish cell found the folder already there and wrote nothing. Notebook 33: 9.8 minutes, every number identical to the saved outputs (test errors, intervals, coverage, R-hat, ESS, stacking weight, hockey check); only fit times changed. |
| 7. Hockey checks in notebook 33 | PASS | Saved and fresh: top 15 are McDavid, Matthews, Draisaitl, Caufield, Pastrnak, MacKinnon, Kucherov, Kaprizov, Jack Hughes, Robertson, Guenther, Tage Thompson, Kyrou, Wyatt Johnston, Reinhart. Smallest 3-season minutes in the top 20: 3,297 (no one under 1,000). Top defensemen: Makar, Dahlin, Quinn Hughes, Fox, Werenski. Regulars: forwards average 0.043 WAR/60, defensemen 0.014. |
| 8. README and RUN_LOG numbers match the notebooks | PARTIAL | Every number in README's notebook 33 table and Methods rows, the notebook 36 table, and RUN_LOG sections 2 and 4 matches the saved outputs (also checked: 19 players and 32 name pairs plus 6 prospects, 18 and 19 tests, names.csv 1,894 rows and 47 KB). Exceptions: CLAUDE.md still has the first run's numbers (finding 1), "about 2.5 standard errors" doesn't match the data (finding 2), and two small wording slips (findings 3 and 4). No em dash in RUN_LOG.md, README.md or the text of notebooks 33 and 36. |

### Findings

1. **Should fix.** `CLAUDE.md:263-264`: the bayes_talent entry says "Result: 0.2696 test (worse than nb18, +0.0031
   [+0.0016, +0.0046])". The saved notebook, README and RUN_LOG all say 0.2697 and +0.0032 (+0.0016 to +0.0047).
   CLAUDE.md kept the first run's numbers. It matters because CLAUDE.md is what future sessions trust.
2. **Should fix.** `RUN_LOG.md:313` and notebook 36 cell 11 ("What it says so far"): "about 2.5 standard errors".
   Home teams won 85 of 193 games (44.0%). Against the model's 54.1% that is 2.8 standard errors; against the
   season's real 51.3% it is 2.0. Neither is 2.5. The conclusion (worth watching, no change yet) still holds, but
   the number should be one of the two, with what it's compared to.
3. **Note.** `README.md:219` and notebook 36 cell 11: "3 to 14 games per team". The Nov 30 entry has 2 to 4 games per
   team (data/grading/2026-12-07/games.csv), so the range is 2 to 14.
4. **Note.** `RUN_LOG.md:139` and `RUN_LOG.md:405`: "Each fit took 9 to 22 seconds". The saved notebook has pooling
   fits of 8.4 s; the review's fresh run went down to 7.1 s. Say "about 7 to 22 seconds".
5. **Note.** `RUN_LOG.md:153-154` says a rerun of notebook 33 can move the last digit. The review's fresh run gave
   exactly the same numbers. Not wrong, just good news worth recording.
6. **Should fix (not urgent; no effect today).** `src/grading.py:229` merges each entry's chances with the real
   results on game_id, date, home and away, and stops if any played game has no chance. When a game is postponed,
   refresh.py moves it to a new date in the rest of the season, so the entry's date and the real date won't match,
   and notebook 36 will stop with "played games have no forecast chance". No game has been postponed yet (all 485
   are "OK"). Merging on game_id alone (then checking home and away) would avoid it.
7. **Note.** `app_pages/latest_forecast.py:436-443`: the "Too few games to tell yet" box can contradict the table
   next to it. For Nov 15, the box lists Pace (the 95% intervals overlap), while the "Minus the forecast" column
   shows +0.042 (+0.007 to +0.080), which leaves out 0, and the README says the forecast clearly beats pace that
   week. This follows Ryan's rule (decision 14), but a visitor could be confused. A wording such as "the intervals
   overlap; see the last column for the sharper paired test" would fix it.
8. **Note.** `src/almanac_season.py:253-255`: export_season now always uses app_data/names.csv when it exists. That
   is the intended step 3 change (it falls inside the name-spelling exception), but it is not an opt-in argument
   and no test runs export_season. Its first real use will be Ryan's next notebook 35 run. A small test on a
   temporary app folder would cover it.
9. **Note.** `src/public_grading.py:41`: check_public_grading checks meta.json's keys but not its free-text values
   (notes, labels) for raw-stat words. They are written by code today, so the risk is low. Also, meta.json's
   git_commit is 254ffdc (step 3), because the grading ran before its own code was committed; unlike the forecast
   log, there is no "uncommitted" flag.
10. **Note.** `tests/test_grading.py:124`: the private "matches a fresh grading" test skips (it doesn't fail) once
    the newest results are past the newest report card, so it stops checking after each notebook 29 run until
    notebook 36 is run.
11. **Note.** `RUN_LOG.md:199`: the "How to check it" command uses `--inplace`, which rewrites the committed
    notebook (at least its timings) and leaves a changed file to commit or discard. `--output-dir /tmp/...` checks
    the same thing without touching the repo.
12. **Note (not tested).** The Almanac now shows "Tim Stützle". Whether typing "Stutzle" in the search box still
    finds him depends on Streamlit's search, which this review didn't check in a browser.
13. **Note.** Step 1 has three commits (a821220, cef8aa1, 9607006), not one, and the steps were committed in the
    order 1, 5, 3, 4, 2, 6. Both are explained in this file; nothing is wrong.
14. **Note (environment, not code).** `pkill -f "streamlit run"` did not stop a server already running on port 8501
    (started through the Claude app). The review's own server on port 8599 started and stopped normally.

No must-fix problems were found: the tests pass, the live numbers are unchanged bit for bit, and nothing private
is tracked.

### Fixes after review 1

| Finding | What was done |
|---|---|
| 1. CLAUDE.md had the first run's numbers | Now 0.2697 and +0.0032 [+0.0016, +0.0047], like the notebook, README and this log |
| 2. "about 2.5 standard errors" | Recomputed: 85 home wins in 193 games is 2.8 standard errors below the model's 54% (2.0 below the season's 51%). Fixed in notebook 36's reading and section 4 (text only; no code cell changed) |
| 3. "3 to 14 games per team" | "2 to 14" in the README and notebook 36 |
| 4. "9 to 22 seconds" | "7 to 22" in sections 2 and 8 |
| 5. "a rerun can move the last digit" | Rewritten: the review's rerun repeated every number; an earlier version of the notebook gave 0.2696. Same in notebook 33's verdict (text only) |
| 6. Grading merge would stop on a postponed game | `src/grading.py` now matches played games to the forecast by `game_id` only, then checks that home and away agree. The private test that a fresh grading equals the published report card still passes, so no number moved |
| 7. The overlap note could contradict the paired column | The note still follows Ryan's rule, and now adds, when it applies, that the "Minus the forecast" column already leaves out 0 for a method (e.g. Pace on Nov 15), so that difference is unlikely to be luck |
| 8. export_season's names.csv use had no test | Two tests in `tests/test_names.py`: with names.csv the exporter gets its names, without it gets {} (the old output); a spy stops the export, so nothing is written |
| 9. meta.json free text not word-guarded; git_commit is step 3's | Left as is: the text is written by `grading.py` itself (fixed labels and notes), and the published folder can't be rewritten. Noted here; the next weekly run records the commit that has the grading code |
| 10. The private grading test skips when there's no new report card | Kept: it's the intended reminder to run notebook 36; section 11 lists it in the weekly routine |
| 11. `--inplace` in the check command | Now writes to /tmp with `--output-dir` |
| 12. Plain-letter search ("Stutzle") | **A real problem the review's question uncovered:** after the names fix, typing "Stutzle" found nothing (Streamlit's search matches only the label). New `public_names.search_alias` adds the plain-letter spelling after an accented name in the Almanac and local Forecast search lists ("Tim Stützle (OTT, C) · Tim Stutzle"). Checked in the browser; two new tests |
| 13, 14 | Notes only (commit order is documented; the 8501 server was the Claude app's preview) |

Full suite after the fixes: 111 passed (all tiers).

### Review 2

A second independent reviewer (another separate agent that wrote none of this code) checked the branch on Dec 8,
2026, at commit d3a7877 (after the review 1 fixes). It changed nothing except this subsection. Scratch files are in
`/tmp/review2/`. Notebook 33 was not rerun this time (review 1 already did, with identical numbers); instead git
confirmed that none of its code cells changed.

| Check | Result | Evidence |
|---|---|---|
| 1. Full test suite | PASS | `/opt/anaconda3/envs/hockey/bin/python -m pytest -q` gave `111 passed in 164.48s`: 0 failed, 0 skipped. By tier (`--co -m private` / `-m local`): 8 private, 1 local, so 102 public (review 1 had 98; the 4 new ones are the 2 export_season cases, search_alias and the Almanac "Stutzle" search). The private "published report card equals a fresh grading" test ran (it did not skip). |
| 2. No forbidden path touched; git hygiene | PASS | `git diff --name-status main..auto-run-1`: 39 files; none under data/, app_data/forecast/ or app_data/simulator/, and none of trades, sit-outs, roster overrides or cards_2025-26. `git ls-files data/`: only data/README.md. `git rev-parse main origin/main`: both 2a25ef1 (local refs; no fetch). `git status`: clean before this edit. `find -mmin -90` on every protected path: no file changed during the review (the newest files, names.csv and the grading folders, are from the run itself, before the review started). data/grading and data/test_fixtures are ignored (.gitignore lines 49 and 48). |
| 3. Allowlists and requirements | PASS | `/tmp/review2/check_allowlists.py`: check_public on all 5 forecast snapshots (each folder holds exactly players.csv, teams.csv, meta.json), check_public_simulator (13 files), check_public_headshots (1,894 rows), check_app_table on cards.csv (5,550 rows, against MoneyPuck's 154-column skaters header), check_public_names with the page ids (1,894 rows), read_grading on 2026-12-07 (55 rows). The grading meta.json text also has none of the raw-stat words. `git diff main..auto-run-1 -- requirements.txt`: empty. |
| 4. Bit for bit | PASS | `pytest tests/test_private_bitforbit.py tests/test_private_update_cache.py -v`: 6 passed. `git diff --name-status main..auto-run-1 -- src/`: only almanac_season.py and player_card.py are existing files (both unchanged since review 1, which checked them); bayes_talent, grading, public_grading and public_names are new. `git diff 26696cf..auto-run-1 -- src/` touches only grading.py and public_names.py (new files on this branch). |
| 5. Pages after a clean restart | PASS | `streamlit run app.py --server.headless true --server.port 8598`: `/`, `/forecast`, `/franchise`, `/_stcore/health` all 200. `pytest tests/test_app_pages.py -v`: 4 passed. Extra AppTests: every entry x every score of "How accurate has this been?" ran without an error, and the new paired sentence appears for Nov 10 hit rate, Nov 15 log loss and Brier, and Nov 30 team points; the Forecast search list shows "Tim Stützle  (OTT, C, NHL)  ·  Tim Stutzle". Stopped with `pkill -f "server.port 8598"` (the 8501 server kept running). |
| 6. Notebooks 36 and 33 | PASS | Notebook 36 run fresh as a copy (`--output-dir /tmp/review2`, exit 0): every code cell's output identical to the saved one, including the run time line and the calibration picture. This also proves the new game_id merge gives the same grades. The publish cell found app_data/grading/2026-12-07 and wrote nothing. Notebook 33: comparing the 26696cf version with the branch tip (nbformat), all 17 code cells have the same source, outputs and execution counts; only markdown cell 35 changed. Same for notebook 36 (7 code cells identical; only markdown cell 11 changed). |
| 7. Fixes after review 1 | PASS | All 14 rows checked in the files. grading.py merges on game_id only, then raises if home or away differ. search_alias is used in app_pages/almanac.py:145 and app_pages/forecast.py:94. tests/test_names.py has the 4 new tests (22 in all). CLAUDE.md:263-264 says 0.2697 and +0.0032 [+0.0016, +0.0047]. "2 to 14" is in README.md:219 and notebook 36; "7 to 22" in sections 2 and 8; `--output-dir` in section 2. Recomputed from data/grading/2026-12-07/games.csv: 85 home wins in 193 games since the Nov 10 entry (44.0%); against 54.1% that is (0.541 - 0.440) / sqrt(0.541 x 0.459 / 193) = 2.80 standard errors; against the season's 51.3% (485 games in the public results file) it is 2.0. Games per team: Nov 10 entry 10 to 14, Nov 15 8 to 11, Nov 30 2 to 4. |
| 8. README numbers and em dashes | PARTIAL | README's notebook 33 table and Methods rows: every number found in the saved outputs. README's notebook 36 table matches summary.csv except one rounding slip (finding 1). No em dash in RUN_LOG.md, README.md, or the text and outputs of notebooks 33 and 36. |

### Findings (review 2)

1. **Note.** `README.md:216` and `RUN_LOG.md:309`: the Nov 15 "Pace" log loss is shown as 0.724. The real value is
   0.72346 (app_data/grading/2026-12-07/summary.csv), so it should be 0.723. It was rounded twice: the notebook
   prints 0.7235, and that was rounded again to 0.724. No conclusion changes.
2. **Note.** `src/grading.py:229-236`: the postponed-game fix (merge on game_id, then check home and away) is right,
   and the fresh notebook 36 run shows it changes no grade. But no test covers the case it was written for (same
   id, different date) or the new "teams differ" error. A small test with a made-up played table and chances table
   would prove both before the first real postponement.
3. **Note.** `app_pages/latest_forecast.py:441-450`: the new sentence says the "Minus the forecast" range leaves out 0
   for a method, but not who is ahead, and it still sits under the heading "Too few games to tell yet". For the
   Nov 10 hit rate it names "Home ice only", where the forecast is the better one; a visitor has to read the sign in
   the table to know that. Adding "(the forecast is better)" or "(worse)" would make it clear. No test covers this
   new branch (the review's AppTest showed it renders without errors).
4. **Note.** `app_pages/franchise.py:500-507`: the Franchise page's swap and replace pickers show accented names
   without the plain-letter alias, so typing "Stutzle" there finds nothing. This is not new (the simulator bundle
   already had NHL spellings on main) and the lists are one team's players, so it matters little; search_alias
   could be added to its label the same way.

No must-fix or should-fix problems were found: all 111 tests pass, the live numbers are unchanged bit for bit,
every public file passes its allowlist, and every review 1 fix is really in the files.

### Fixes after review 2

Review 2 found nothing that had to be fixed; its four notes were handled like this:

| Note | What was done |
|---|---|
| 1. Pace log loss on Nov 15 shown as 0.724 | Rounded once from 0.72346: 0.723 in the README, section 4 and notebook 36's reading (text only) |
| 2. No test for the postponed-game match | The match is now its own function, `grading.match_games`, with two public tests: a game moved to a new date keeps its chance, and a missing game or different teams stop the grading |
| 3. The page note didn't say who is ahead | It now names the method and says whether the forecast is ahead or behind (e.g. hit rate on Nov 10: "Home ice only (the forecast is ahead)") |
| 4. Franchise pickers have no plain-letter alias | Left as is (true before the run, one team's list); listed in section 10 |

Full suite after these fixes: **113 passed** (all tiers: public, private and the no-data copy), in 2 minutes 41 seconds.

## 8. Decisions made without Ryan

Every choice the run made on its own, with the options and the reason. (Step-specific decisions are also in
each step's section.)

| # | Decision | Options considered | Why |
|---|---|---|---|
| 1 | CI uses `python-version: "3.12"` | the exact "3.12.15"; "3.x" | Ryan's note: the minor version is what must match the hockey env (3.12.15); an exact patch may not exist on GitHub's runners, and "3.x" could jump to 3.13 |
| 2 | The no-data copy test allows exactly `data/README.md` | allow nothing; untrack the file | The file is tracked on purpose (it explains the folder); untracking would change main |
| 3 | The bit-for-bit fixture is loaded with `allow_pickle=True` | save text columns as fixed-width strings | It's our own file; changing how it's saved would mean regenerating it after changes, which defeats its purpose |
| 4 | `.gitignore` gains `data/test_fixtures/` and `data/grading/` | rely on the existing patterns | data/ is ignored by file patterns, not as a whole folder, so new subfolders could have been tracked by accident |
| 5 | Playwright pinned to 1.65.3 in the keep-awake workflow | unpinned | The version tested locally; an unpinned upgrade could break the selector silently |
| 6 | Keep-awake runs every 4 hours (cron "23 */4 * * *") | every 12 hours; hourly | Streamlit sleeps apps after 12 hours without traffic; 4 hours leaves room for GitHub's delayed or skipped scheduled runs without wasting minutes. Minute 23 avoids the top-of-hour rush |
| 7 | Names: parentheses allowed in names.csv | letters, space, - ' . only | One real NHL name has them ("Anthony (AJ) Spellacy") |
| 8 | Names: only accented NHL spellings count for the fix | any spelling the profile stores | The looser rule turned "Cameron" into "Cam" through a plain variant; that's a different name, not broken letters |
| 9 | Notebook 33: league level fixed per season | free season effect | A free effect is confounded with age inside a 3-season window (section 2) |
| 10 | Notebook 33: NUTS for every fit, ADVI only in the comparison | ADVI for speed | Fits took 7 to 22 seconds, so speed wasn't a problem, and ADVI was much worse |
| 11 | Notebook 33: 2009-10 kept, documented, choices rechecked without it | drop it; force convergence | Dropping it would quietly change the training set notebook 18 uses; it can't converge with one season of data |
| 12 | Grading: team points intervals resample teams | resample games (the plan) | Resampling games inflates each team's miss; the first try put every interval above its own estimate |
| 13 | Grading: Nov 9 graded on team points only | skip it; approximate its per-game chances | It has no update cache, so its per-game chances can't be rebuilt exactly; an approximation would be graded as if it were the forecast |
| 14 | Grading: the "too few games" note uses interval overlap | the paired difference | Ryan's wording; the paired difference is shown beside it as the sharper test |
| 15 | Report card folder named by results date, never overwritten | overwrite a single file | Same rule as the forecast log: a published grade never changes |
| 16 | README: corrected "Local only" and "It runs on my computer for now" | leave them | They were out of date (the live site has the simulator and Franchise page) and contradicted CLAUDE.md |

## 9. Installs (hockey env only; requirements.txt unchanged)

Before and after every install the run saved `pip list` and checked that numpy 2.5.3, pandas 3.0.6, scipy 1.18.1,
matplotlib 3.11.2 and streamlit 1.64.0 did not change (they didn't), and the bit-for-bit test passed after each.

- **pip** (with a constraints file pinning the core packages): pytest 9.2.0, nbconvert 7.17.2, nbclient 0.11.0,
  nbformat 5.11.1, PyYAML 6.0.4, plus their small helpers (pluggy, iniconfig, bleach, mistune, tinycss2, ...).
- **conda-forge:** pymc 6.4.0, arviz 1.3.0 (with arviz-base/plots/stats), pytensor 3.3.8, xarray 2026.12.0,
  numba 0.67.0, llvmlite 0.49.0, graphviz and compilers. One repair: conda first mixed pytensor 3.3.2 (from the
  defaults channel) with pytensor-base 3.3.8, and `import pymc` failed. A full conda fix would have changed numpy
  and BLAS, so instead only pytensor-base was reinstalled from conda-forge with `--no-deps`. Side effect:
  certifi, openssl and ca-certificates were updated.
- **pip (step 5):** playwright 1.65.3 and greenlet 3.5.6, plus Playwright's Chromium in
  `~/Library/Caches/ms-playwright`.

Leftovers outside the repo that can be removed whenever you like (nothing uses them):
`/tmp/run1-venv`, `/tmp/run1-copy`, `/tmp/keepawake_probe/`, and the scratch scripts in
`/private/tmp/claude-501/s/153773530682/scratchpad/` (the notebook builders `make_nb33.py` and `make_nb36.py` are
there too; the notebooks themselves are the real record).

## 10. What isn't finished

- **The weekly grading is manual.** Notebook 36 has to be run after notebook 29 each week (notebook 29 was not
  changed, by design). Adding it to notebook 29 would be a small change for Ryan to decide.
- **The Bayesian model's better ranges are not used anywhere.** Trying them in place of notebook 17's ranges would
  be a separate project.
- **The Franchise page's swap and replace pickers have no plain-letter alias** (review 2, note 4): typing "Stutzle"
  there finds nothing. This was already so before the run, and each list holds only one team's players.
- **names.csv needs a refresh when new players appear** (command in section 3). A missing row only means
  MoneyPuck's spelling shows.
- **The keep-awake workflow and CI only start after a push.** Nothing was pushed.
- **The stash** `stash@{0}` (section 0) is still there, untouched.

## 11. Ryan's next steps

1. **Review what the run did.**

       cd ~/Documents/hockey-war
       git log --oneline main..auto-run-1
       git diff --stat main..auto-run-1

   Then open the diff in VS Code (Source Control, or `git diff main..auto-run-1 -- <file>`).
2. **Run the tests.**

       /opt/anaconda3/envs/hockey/bin/python -m pytest                                  # everything
       /opt/anaconda3/envs/hockey/bin/python -m pytest -m "not private and not local"   # what GitHub runs

3. **Look at the app.**

       pkill -f "streamlit run"
       /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py

   Forecast page: open "How accurate has this been?" under the tabs. Almanac: search "Stützle".
4. **Merge and push when you're happy.**

       git switch main
       git merge auto-run-1
       git push

   After the push, check the Actions tab on GitHub: "tests" should go green, and you can start "keep awake" once
   by hand (Run workflow) to see it work.
5. **Every week, in this order:**
   1. notebook 29 (scores, boxscores, MoneyPuck files, forecast entry, public exports);
   2. notebook 35 (the 2026-27 Almanac cards);
   3. the names.csv refresh command (section 3), so new players get NHL spellings;
   4. notebook 36 (grading).

   Then commit `app_data/forecast/`, `app_data/simulator/`, `app_data/headshots.csv`, `app_data/cards.csv` and the
   other Almanac files (`app_data/shot_grid.csv`, `app_data/shot_totals.csv`, `app_data/cards_in_progress.json`),
   `app_data/names.csv` and `app_data/grading/`.
6. **The stash:** decide whether to keep or drop the notebook metadata changes (section 0).

## 12. Learn it later

A suggested order, from the simplest idea to the most technical, with three questions per file that an
interviewer could ask. Try answering out loud before looking at the code.

1. **`pytest.ini`, `tests/conftest.py`**
   - Why split tests into public, private and local tiers instead of one suite?
   - What does `need()` do, and why skip instead of fail when a private file is missing?
   - Why does conftest set `HOCKEY_STANDINGS_URL` before any page is imported?
2. **`.github/workflows/tests.yml`**
   - What does CI give you that running tests by hand doesn't?
   - Why pin the Python minor version but not the patch?
   - Why does CI run only the public tier?
3. **`tests/test_public_allowlists.py`, `tests/test_notebook29_guard.py`**
   - What is an allowlist, and why is it safer than a blocklist for keeping MoneyPuck data private?
   - Why test that a check *refuses* bad input, not only that good input passes?
   - The guard test reads notebook 29 without running it. How, and what bug does it prevent?
4. **`tests/make_fixtures.py`, `tests/test_private_bitforbit.py`**
   - What is a regression test, and why must the fixture be saved before any change?
   - Why compare with exact equality instead of "close enough"?
   - What would you do if this test failed after an intentional model change?
5. **`tests/test_game_probabilities.py`, `tests/test_boxscore.py`**
   - How can you test a random simulation? (Hint: standard errors.)
   - Why 4 standard errors and not 2?
   - What is a property test (e.g. "nobody assists his own goal")?
6. **`src/public_names.py`**
   - Why fix names at display time instead of rewriting cards.csv?
   - How does the rule tell "Sttzle" (broken) from "Mitch" vs. "Mitchell" (a real difference)?
   - Why use `str.isalpha` in the allowlist instead of a list of allowed letters?
7. **`scripts/keep_awake.py`, `.github/workflows/keep_awake.yml`**
   - Why does a free hosting service put apps to sleep, and what does the script do about it?
   - Why use a real browser (Playwright) instead of a simple web request?
   - What is a cron expression? Read "23 */4 * * *" out loud.
8. **`src/grading.py`, `src/public_grading.py`, notebook 36**
   - What is a proper scoring rule, and why is log loss one?
   - Why compare against baselines like "home ice only"? What would it mean to lose to one?
   - Why rebuild each entry and check its points exactly before grading it?
9. **`src/bayes_talent.py`, notebook 33**
   - What does "hierarchical" mean here, and how does partial pooling differ from notebook 15's fixed shrinkage?
   - Why did a free season effect break the aging curve, and how did fixing the league level solve it?
   - The Bayesian model lost to notebook 18. Why is that still worth showing in a portfolio?
