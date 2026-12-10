# Autonomous Run 3: what was done, and why

This file is the plain-English record of Autonomous Run 3, written for Ryan to read after the run. Everything
here happened on the branch `auto-run-3`, made from `main` at 2831988 (which already holds Runs 1 and 2). Nothing
was pushed, and `main` was not touched.

Contents:
0. Start check and Ryan's additions
1. Step 1: scripts/weekly.py
2. Step 2: tests
3. Step 3: keep-awake
4. Step 4: docs
5. Step 5: independent reviews
6. Decisions made without Ryan
7. Installs
8. What isn't finished
9. Monday walkthrough (Dec 14)
10. Ryan's next steps
11. Learn it later

## 0. Start check and Ryan's additions

- Dec 10, 2026: `git fetch`, then `main` was clean and equal to `origin/main` (both 2831988; `git ls-remote` showed
  GitHub's main at 2831988 too). Run 2 had been merged and pushed, so its work is already in `main`.
- No Jupyter or notebook kernel was running.
- The full test suite passed before any change: **242 passed in 9 minutes 2 seconds**.
- `git stash list` was empty (Run 1's old stash is gone).

Ryan's three additions to the plan (they override anything else here):

1. In step 29, a "Not saved" line (or list 4a's "THE SAVE IS BLOCKED") makes the step FAILED: notebook 29 is not
   saved in place, no later step runs, and the drift message shows. Tested with a fake notebook.
2. Saving an executed notebook keeps its `metadata.kernelspec` and `language_info` unchanged and adds no cell ids
   where it had none. Tested: byte-identical apart from outputs and execution counts.
3. On a Mac, a real run starts `caffeinate -i -w <the script's process number>`, so the Mac can't go to sleep
   mid-refresh. If caffeinate isn't there, one line says so and the run continues.

## 1. Step 1: scripts/weekly.py

**What it is.** Your weekly routine as one command:

    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py

**What it does, in order**

1. **Checks** (each prints PASS or FAIL; any FAIL stops before anything runs, with "What to do" under it):
   - on branch `main`;
   - no uncommitted changes (on a rerun of the same week, changes under `app_data/` and `notebooks/` are allowed,
     because they are the earlier run's own output);
   - `git fetch`, then `main` equals `origin/main` (behind: pull first; ahead: push last week's commit first);
   - Jupyter is closed, with your exact message: "Close Jupyter (File > Shut Down) first: an open old copy can
     overwrite a notebook". It also catches a notebook kernel left running by VS Code (its own message);
   - the hockey Python is the one running.
2. **The question:** "Did you update data/sit_out_2026-27.csv and data/trades_2026-27.csv for this week's news?
   (y/n)". "n" prints a checklist (what each file holds, the row format, where to look, the drift-ack file) and
   stops without running anything. Anything else asks again. `--yes` skips the question (tests only).
3. **The steps**, each on one line with OK or FAILED and the minutes, followed by the key lines the notebook itself
   printed:

   | Step | What runs | Key lines shown |
   |---|---|---|
   | 29 | notebook 29 | dates, MoneyPuck table, check 1, list 4a, players updated, "Saved the entry", the summary bullets, update cache, public snapshot, simulator bundle, headshots |
   | 35 | notebook 35 | through date, check 1, the cross-check, each `app_data/` file's rows, "Nothing under data/ is tracked" |
   | names | RUN_LOG.md section 3's exact `PN.export_names(...)` call, from the repo folder | players in names.csv and how many were added |
   | 36 | notebook 36 | results through, "Public: ..." or "already exists", the check |
   | 37 | notebook 37 | through date, Pearson r, "PUBLISH GSAx: True/False", "Wrote" or "Not written" |
   | tests | `pytest -m "not local"` | the summary line, and any FAILED tests |
   | report | keep-awake count, files to commit, message | |

4. **The report** (read-only): keep-awake's runs in the last 7 days from `gh run list` (a warning under 100;
   hourly would be about 168), the exact files to commit (only under `app_data/` and `notebooks/`), a loud STOP
   box if anything under `data/` is tracked or changed (except `data/README.md`), other changed files listed
   separately as "not part of the weekly commit", and a suggested message, e.g. `Weekly refresh 2026-12-14 (games
   through 2026-12-13): forecast, Almanac, names, headshots, grading, goalie stats`. Then the reminder: commit in
   VS Code, push, check the Actions tab.

**How a notebook runs.** With nbclient (the library Jupyter's own "run all" uses), the `python3` kernel (the hockey
Python), in the notebooks/ folder, every cell allowed an hour. Every code cell starts empty, like "Restart & Run
All", so an old output can never be mistaken for a new one. On success, only each code cell's outputs and
execution count are copied into the notebook's own file; everything else (metadata, kernel name, cell ids or their
absence, the code) stays exactly as it was, written in Jupyter's own format (checked: the project's notebooks
round-trip byte for byte). The file is written to `logs/` first, then moved into place in one step. On failure the
notebook is not touched, and the partly run copy is saved as `logs/weekly_<date>_<step>_failed.ipynb` so you can
open it and see every output.

**Failures, in plain English.** Every failure ends with the exact command to continue.

| What happened | What it says |
|---|---|
| Roster drift (notebook 29 printed "THE SAVE IS BLOCKED" or "Not saved: N roster change(s)") | FAILED. The 4a table, then for each player: add a row to `data/trades_2026-27.csv` (row format, the next free T and W numbers, a ready-made example row from the first player) or to `data/drift_ack_2026-27.csv`; then run again |
| A game through yesterday isn't final, or a boxscore is missing | Nothing was saved; normal on a game morning; run again in a few hours |
| Download failed (no internet, the NHL's site didn't answer) | Check the connection, wait, run again; the error's last lines |
| Notebook 37: play-by-play missing | Run notebook 35 again: `--from 35` |
| A cell ran over an hour / the notebook's Python died | What usually causes it, then run again |
| Anything else | The last 30 lines of the real error |
| MoneyPuck download failed | WARNING only: the old file was kept |
| GSAx didn't pass its check | WARNING only: goalie stats published without GSAx |

"Not saved: the entry for ... already exists" (a rerun of a week that already saved) is fine: nothing to do.

**Rerunning.** Each finished step is written to `logs/weekly_state_<evidence date>.json`. Running the same command
again skips those ("skipped (finished earlier this week ...)") and starts at the step that failed. `--from STEP`
starts at that step and reruns it and everything after it (STEP is 29, 35, names, 36, 37, tests or report).
Why this is safe: notebook 29 never overwrites an entry, an update cache or a public snapshot (it says "already
exists"); notebooks 36 and 37 never overwrite their dated folders; notebook 35 is different, it **replaces** the
2026-27 rows in place, and for the same date that gives the same rows (it downloads only what's new); names.csv is
rebuilt from scratch each time.

**Other options:** `--plan` prints the checks and the steps (and which would be skipped) and runs nothing: no
question, no caffeinate, no log, no file written. `--repo`, `--notebook-dir` and `--no-fetch` exist only for the
tests.

**Logs.** Everything printed, plus everything each notebook printed, the full pytest output and the kernel's own
messages, goes to `logs/weekly_<date>.log`. `logs/` is in `.gitignore` (checked: `git check-ignore -v` gives
`.gitignore:51:logs/` for the log, the state file and a failed copy).

**What it never does:** git add, commit or push; delete a file; change anything in `src/`; download from MoneyPuck
by itself (notebook 29 does that, as before).

## 2. Step 2: tests

`tests/test_weekly.py`, 33 tests. No real notebook runs except the last two.

- **A throwaway git repo for each test, with no push.** Repo A plays GitHub; repo B is a clone of A, so B's
  `origin/main` is A's main. "Behind GitHub" = a new commit in A. Repo B has tiny fake notebooks with the real file
  names that print the real notebooks' key lines (and write their step to an ignored file, to check the order),
  fake `public_names`/`public_headshots` modules, and one trivial test, so the whole run works end to end.
- **What's covered:** the 7 steps run in order and report; a saved notebook is byte-identical apart from outputs
  and execution counts (custom kernelspec and language_info, no cell ids) and ids are kept when present; drift fails
  step 29, leaves the notebook byte for byte as it was, runs nothing later and shows the player, both files and a
  ready-made row; "already exists" is OK; an incomplete day says to run later; an unknown error shows the last 30
  lines; MoneyPuck and GSAx problems are warnings; a plain rerun resumes (29 and 35 not run twice); `--from`;
  `--plan` changes no file and asks nothing; refusals: uncommitted change, app_data changes on a fresh week, wrong
  branch, Jupyter server, notebook kernel, behind GitHub, ahead of GitHub, wrong Python; a stale `jupyter server
  list` file is ignored; the question (n, no answer, an unclear answer, `--yes`); the commit list (only app_data/
  and notebooks/, data/README.md never flagged, a tracked data/ file flagged); the keep-awake count and warning;
  caffeinate (the exact command, missing = note, the run continues).
- **Tests that start a notebook kernel skip cleanly** where nbclient or ipykernel isn't installed (GitHub's CI
  installs only requirements.txt and pytest). requirements.txt and the CI workflow are unchanged.
- **Real dry checks:**
  - `--plan --no-fetch` on the real repo (public test): exits 0, prints the checks and all 7 steps, and git status
    and every notebook's file time are unchanged.
  - Notebooks 36 and 37 run as copies (marked `local` and private, so neither the weekly run nor CI runs them;
    skipped unless their dated folder already exists, so they can never write): both say "already exists"
    (36: "app_data/grading/2026-12-07 already exists; nothing was written"; 37: "Not written (the folder already
    exists)", with PUBLISH GSAx: True, r = 0.988). Also run once by hand exactly as Ryan's prompt says:
    `jupyter nbconvert --to notebook --execute --output-dir /tmp/run3_nb notebooks/36_...` and `37_...`
    (61 s and 28 s). `find data app_data -newer <marker>` listed nothing afterwards.
- **Full suite:** see section 5 for the final count.

## 3. Step 3: keep-awake

- **Evidence** (`gh run list -R ryanc2525/hockey-war --workflow keep_awake.yml`, Dec 10): three runs since the
  Dec 8 push: Dec 9 00:57 UTC (started by hand), Dec 9 17:59 UTC (schedule), Dec 10 08:53 UTC (schedule). That's
  **2 scheduled runs** where every 4 hours would have given about 12. The gap between the hand-started run and the
  first scheduled one was 17 hours, more than Streamlit's 12-hour sleep limit.
- **Change:** `.github/workflows/keep_awake.yml` now runs every hour at minute 17 (`cron: "17 * * * *"`), and
  "Run workflow" (workflow_dispatch) is kept. The comment at the top explains why. The YAML parses
  (`yaml.safe_load`). Public repos don't pay for Actions minutes.
- **Caveat:** GitHub may still delay or skip scheduled runs (it does when it's busy), and it pauses schedules after
  60 days without a commit. The weekly report now counts the runs of the last 7 days and warns under 100. The first
  report after pushing will still include old every-4-hours days, so it may warn once.
- It only starts running hourly after you push it to `main` on GitHub.

## 4. Step 4: docs

- **README.md:** a new "Weekly refresh" section (the one command, what it does, what it never does, `--plan`,
  `--from`, caffeinate, logs) with the keep-awake change; the Testing bullets mention the runner's tests and the
  notebook copies; the repo structure lists `scripts/weekly.py` and `logs/`.
- **CLAUDE.md:** a `scripts/weekly.py` entry (checks, steps, how notebooks are saved, failures, state file, report,
  flags, tests), the keep-awake entry (hourly, the evidence), and the WEEKLY ROUTINE is now the one command.
- **No em dashes** in any file this run changed (checked with grep).

## 5. Step 5: independent reviews

(Filled in after the reviews.)

## 6. Decisions made without Ryan

| # | Decision | Options considered | Why |
|---|---|---|---|
| 1 | nbclient runs the notebooks | papermill; `jupyter nbconvert --inplace` | papermill isn't installed (installing needs your OK); nbclient is what nbconvert uses inside, and the Python API lets the runner keep the notebook's own file and read every output |
| 2 | Only outputs and execution counts are copied back into the notebook's own JSON | let nbformat rewrite the file | nbformat can add cell ids and change metadata (your addition 2); this way nothing else can change |
| 3 | On failure the notebook isn't touched; the run copy goes to logs/ | save the failed run in place | The tracked notebook keeps last week's good outputs; nothing half-finished can get committed |
| 4 | Finished steps remembered per week (logs/weekly_state_<evidence date>.json); a plain rerun resumes | always rerun everything | Rerunning notebook 29 after it saved would replace its outputs with "already exists" lines and hide what the week's run did |
| 5 | On a rerun (same week, or `--from`) changes under app_data/ and notebooks/ don't block the check | always require a clean tree | Otherwise a rerun after a failure would always stop, because the earlier steps' outputs aren't committed yet |
| 6 | A VS Code notebook kernel (ipykernel) also blocks, with its own message | only Jupyter servers | An open notebook in VS Code can overwrite a file just like Jupyter can |
| 7 | A `jupyter server list` entry counts only if its port answers | trust the list | On Dec 10 the list showed a server on port 8889 that wasn't running: a leftover file whose old process number had been reused by another program. The file was left alone (never delete files) |
| 8 | Kernel messages (like "running over TCP without encryption") go to the log, not the screen | show them | They aren't errors and would confuse; the log keeps them |
| 9 | "Games through" in the commit message = the newest app_data/forecast/ folder | yesterday's date | It's the date the forecast actually covers, even if notebook 29 didn't save a new one |
| 10 | The tests step runs `pytest -m "not local"` and the report still runs if tests fail (exit 1, "don't commit yet") | stop before the report | You still see the file list and keep-awake count, with a clear "don't commit" |
| 11 | The notebook 36/37 copy tests are marked `local` + private and skip unless the dated folder exists | run them every week | Run weekly before notebook 37, the copy of 37 would WRITE the new goalie folder; the guard makes that impossible |
| 12 | Kernel tests skip without nbclient/ipykernel; requirements.txt and CI unchanged | add them to requirements.txt or CI | requirements.txt is the live site's install list; the logic tests (checks, report, --plan) still run in CI |
| 13 | Messages say "the player's first game" | "his first game" | Neutral wording |
| 14 | Key lines longer than 150 characters are shortened on screen (the log keeps them whole) | show them whole | notebook 35's cards_in_progress.json line is very long |
| 15 | Exit codes: 0 done or "n", 1 a step or the tests failed, 2 a check failed or no answer | | Lets a later script tell them apart |

## 7. Installs

None. nbclient 0.11.0, nbformat 5.11.1 and ipykernel 7.3.0 were already in the hockey env; papermill was not
installed and isn't needed.

## 8. What isn't finished

- **The real weekly run hasn't happened yet** (hard limit: no notebooks 01-35 executed, no writes to data/ or
  app_data/). The runner was tested on fake notebooks that print the real notebooks' lines, and notebooks 36 and 37
  ran as copies. Your Dec 14 run is the first real one; read its output carefully.
- **Keep-awake's hourly schedule starts only after you push.** The first weekly report may warn because the 7 days
  include the old schedule.
- **Notebook 35 replaces rather than refuses** (see section 1). That's safe for reruns, but it isn't a frozen file
  like the forecast entries.

## 9. Monday walkthrough (Dec 14)

1. **Before you start:** save and close any notebook in VS Code, and in Jupyter use File > Shut Down. Plug in the
   Mac and keep the lid open (caffeinate keeps it from going to sleep on its own, but closing the lid still sleeps).
2. **Update the two files** in VS Code if anything happened this week: `data/sit_out_2026-27.csv` (long-term
   absences) and `data/trades_2026-27.csv` (trades and waiver claims; date = the first game with the new team).
3. **Open a terminal** (VS Code: Terminal > New Terminal) and go to the project:

       cd ~/Documents/hockey-war
       git switch main
       git pull

4. **Look first (optional):**

       /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --plan

   Every check should say PASS, and all 7 steps "will run".
5. **Run it:**

       /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py

   Type `y` at the question. It takes about 20 to 35 minutes (notebook 35's downloads and the tests are the slow
   parts).

**What a good run looks like** (made on a throwaway copy whose notebooks print exactly what yours printed on
Dec 8, so the dates are last week's; yours will say 2026-12-13 and Monday's numbers):

    Weekly refresh, Mon 2026-12-14 (games through 2026-12-13)
    Log: logs/weekly_2026-12-14.log
    Keeping the Mac awake until this finishes (caffeinate). Keep the lid open.

    Checks before anything runs
      PASS  On branch main
      PASS  No uncommitted changes
      PASS  Up to date with GitHub: main = origin/main (5131579)
      PASS  Jupyter is closed
      PASS  Running the hockey Python

    Did you update data/sit_out_2026-27.csv and data/trades_2026-27.csv for this week's news? (y/n) y

    [1/7] Notebook 29: weekly forecast refresh (about 5 to 10 minutes) ...
      29     OK  6.1 min
        Today 2026-12-08: evidence through 2026-12-07, forecast from 2026-12-08.
        Sitting out: Simon Edvinsson. Roster changes acknowledged: 0.
        skaters26-27.csv downloaded                3995        4060
        goalies26-27.csv downloaded                 395         405
        1. Every day through 2026-12-07 is complete and every final game has a boxscore. Postponed so far: 0
        4a. Playing for a different NHL team than the roster + logged trades say: 0
        Updated 1,348 players and 32 team bonuses in 31 seconds (median effective sample size 2943 of 3,000)
        Saved the entry ../data/forecast_log/2026-12-07 (1,348 players, 32 teams)
        - This run used every game through 2026-12-07: 485 games in all, 50 more than the previous entry.
        - Teams: NJD rose most (+7.0 projected points), DET fell most (-5.8).
        - Detroit now projects to 72.0 points (10th to 90th: 60 to 85) with a 1.7% playoff chance, ...
        Saved the update cache ../data/simulator_2026-27/updated/2026-12-07
        Saved the public snapshot ../app_data/forecast/2026-12-07: players.csv 194 KB, ...
        Public simulator bundle: games through 2026-12-07, 12.4 MB. ...
        Wrote headshots.csv: 1,894 players, 1,847 NHL photos, 47 silhouettes ...

    [2/7] Notebook 35: Almanac 2026-27 cards and shot maps (about 5 to 15 minutes; it downloads NHL EDGE data) ...
      35     OK  11.4 min
        2026-27 through 2026-12-07: 30 team games (median; 27 to 33) of 84
        Check 1 passed: all 940 rows of 2025-26 are byte for byte the same as app_data/cards.csv.
        Cross-check vs. MoneyPuck: 40,447 vs. 40,437 unblocked shots; players within 2: 100.0% (largest difference 2)
        app_data/cards.csv: 812 rows for 2026-27, 4,738 other rows unchanged
        ...
        Nothing under data/ is tracked.

    [3/7] names.csv refresh (NHL name spellings) (a few seconds) ...
      names  OK  0.1 min
        app_data/names.csv: 1,901 players (+7 since before this step)

    [4/7] Notebook 36: forecast grading (about 1 minute) ...
      36     OK  1.0 min
        Results through 2026-12-13; ... graded entry-games in all
        Public: app_data/grading/2026-12-13
        Newest published report card passes the check: True | results through 2026-12-13

    [5/7] Notebook 37: goalie stats and GSAx (about 1 to 2 minutes) ...
      37     OK  1.2 min
        Stats through 2026-12-13
        ... goalies with 300+ shots against: Pearson r = 0.98..., ...
        PUBLISH GSAx: True (needs r >= 0.8)
        Wrote ../app_data/goalies/2026-12-13

    [6/7] Tests (pytest -m "not local") (about 10 minutes) ...
      tests  OK  9.0 min
        2xx passed in 540.00s (0:09:00)

    [7/7] Report: keep-awake and the files to commit (a few seconds) ...
      report OK  0.0 min
        Keep-awake, last 7 days: ... runs (... on schedule, ... succeeded; hourly would be about 168).

        Files to commit (...):
          app_data/cards.csv
          ...
          notebooks/37_goalie_stats.ipynb

        Suggested commit message:
          Weekly refresh 2026-12-14 (games through 2026-12-13): forecast, Almanac, names, headshots, grading, goalie stats

        Next: in VS Code's Source Control panel, stage exactly the files listed above, ...

    Summary: 29 OK (6.1 min), 35 OK (11.4 min), names OK (0.1 min), 36 OK (1.0 min), 37 OK (1.2 min), tests OK (9.0 min), report OK (0.0 min)
    Finished. Nothing was committed or pushed: that's yours to do (see above).

(The minutes and the "..." numbers above are illustrations; the lines are the real ones.)

6. **If it stops,** read the lines under FAILED: they say what happened and what to do. The most likely one is a
   roster change:

        29     FAILED  4.8 min
          Notebook 29 did NOT save this week's forecast: some players are playing for a different team than
          your files say (notebook 29's list 4a). ...
              4a. Playing for a different NHL team than the roster + logged trades say: 1 (THE SAVE IS BLOCKED ...)
               playerId           name team_now roster_team first_game_with_team_now
                8475765  Vladislav Taras      WSH         MIN               2026-12-05
          For each player above, do ONE of these ...
             For example: W6,2026-12-05,8475765,Vladislav Taras,MIN,WSH,"waiver claim; date = first game with WSH"
          Then run the same command again: /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py

   Fix the file, then run the same command again. It starts where it stopped.
7. **Commit:** in VS Code's Source Control panel, stage exactly the files the report lists, paste the suggested
   message, commit, then push (Sync Changes). Open the repo's Actions tab: the "tests" run for your push should
   turn green, and keep-awake should show a run about every hour.

## 10. Ryan's next steps

1. **Review what the run did.**

       cd ~/Documents/hockey-war
       git log --oneline main..auto-run-3
       git diff --stat main..auto-run-3

2. **Try it without running anything** (on the branch, the checks will say FAIL for the branch, which is right):

       /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --plan

3. **Run the tests.**

       /opt/anaconda3/envs/hockey/bin/python -m pytest

4. **Push the branch and open a pull request**, then merge it on GitHub before Monday, so `main` has the script and
   the hourly keep-awake:

       git push -u origin auto-run-3

   Then open a pull request on GitHub. After merging, in the terminal: `git switch main`, then `git pull`.
5. **Monday Dec 14:** section 9.

## 11. Learn it later

1. **`scripts/weekly.py`**
   - Why check that `main` equals `origin/main` before a refresh, and what does `git rev-list --left-right --count`
     tell you?
   - Why copy only outputs back into a notebook's JSON instead of letting a library rewrite the file?
   - Why write a file somewhere else first and then rename it (`os.replace`)?
   - How does the state file make a rerun resume, and why is that safer than rerunning everything?
   - Why can a process number from an old file belong to a different program now?
2. **`tests/test_weekly.py`**
   - How do you test git checks without touching GitHub (a clone of a local repo plays "origin")?
   - Why use fake notebooks that print the real notebooks' lines?
   - What does "byte-identical apart from outputs" mean, and how is it tested?
   - Why must a test that runs a real notebook prove it can't write anything first?
3. **`.github/workflows/keep_awake.yml`**
   - What is a cron expression, and what does `17 * * * *` mean?
   - Why can GitHub skip scheduled runs, and how do you measure how often it did?
