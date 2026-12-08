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
