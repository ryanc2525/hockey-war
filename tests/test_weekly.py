"""
scripts/weekly.py, the one-command weekly refresh (Autonomous Run 3).

No real notebook runs here (except the two marked `local`, which run copies of notebooks 36 and 37 into /tmp and
expect "already exists"). The rest use a throwaway git repo laid out like this one, with tiny fake notebooks that
print the real notebooks' key lines, and point the runner at it with the add-only --repo option.

The throwaway repo never pushes: repo A plays GitHub, repo B is a clone of A (so B's origin/main is A's main).
Tests that start a notebook kernel skip cleanly where nbclient or ipykernel isn't installed (GitHub's CI).
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("weekly", ROOT / "scripts" / "weekly.py")
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}
TODAY = "2026-12-14"
EVIDENCE = "2026-12-13"


def kernels_available():
    return importlib.util.find_spec("nbclient") is not None and importlib.util.find_spec("ipykernel") is not None


needs_kernel = pytest.mark.skipif(not kernels_available(), reason="nbclient/ipykernel not installed (CI)")


def git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


# ---------------------------------------------------------------------------
# Fake notebooks
# ---------------------------------------------------------------------------
KERNELSPEC = {"display_name": "hockey", "language": "python", "name": "python3"}
LANGUAGE_INFO = {"name": "python", "version": "3.12.15", "mimetype": "text/x-python", "file_extension": ".py"}


def notebook(*sources, ids=False):
    """A notebook in Jupyter's file format: a markdown cell, then one code cell per source. ids=False: no cell ids
    (nbformat 4.4), so a test can check that none get added."""
    cells = [{"cell_type": "markdown", "metadata": {}, "source": ["# fake\n"]}]
    for i, src in enumerate(sources):
        cells.append({"cell_type": "code", "execution_count": 7, "metadata": {"tags": ["keep"]},
                      "outputs": [{"name": "stdout", "output_type": "stream", "text": ["old output\n"]}],
                      "source": src.splitlines(True)})
    if ids:
        for i, c in enumerate(cells):
            c["id"] = f"cell-{i}"
    nb = {"cells": cells, "metadata": {"kernelspec": KERNELSPEC, "language_info": LANGUAGE_INFO},
          "nbformat": 4, "nbformat_minor": 5 if ids else 4}
    return W.notebook_json(nb)


def marker(key):
    return f'open("../data/order.txt", "a").write("{key}\\n")\n'


GOOD = {
    "29": marker("29") + 'print("Today 2026-12-14: evidence through 2026-12-13, forecast from 2026-12-14.")\n'
                         'print("4a. Playing for a different NHL team than the roster + logged trades say: 0")\n'
                         'print("Saved the entry ../data/forecast_log/2026-12-13 (1,350 players, 32 teams)")\n'
                         'print("Saved the public snapshot ../app_data/forecast/2026-12-13: players.csv 194 KB")\n'
                         'open("../app_data/forecast_new.txt", "w").write("x")\n',
    "35": marker("35") + 'print("app_data/cards.csv: 812 rows for 2026-27, 4,738 other rows unchanged")\n',
    "36": marker("36") + 'print("Public: app_data/grading/2026-12-13")\n',
    "37": marker("37") + 'print("47 goalies with 300+ shots against: Pearson r = 0.988, Spearman = 0.988")\n'
                         'print("PUBLISH GSAx: True (needs r >= 0.8)")\n',
}

DRIFT_29 = marker("29") + (
    'print("4a. Playing for a different NHL team than the roster + logged trades say: 1 (THE SAVE IS BLOCKED until '
    'each one is logged or acknowledged)")\n'
    'print(" playerId           name team_now roster_team first_game_with_team_now")\n'
    'print("  8475765  Vladislav Taras      WSH         MIN               2026-12-05")\n'
    'print("4b. On no NHL roster (warning only): 0")\n'
    'print("Not saved: 1 roster change(s) need a decision first (section 3, list 4a). Add each to '
    'trades_2026-27.csv or to drift_ack_2026-27.csv, then run again.")\n')

FILES = {
    ".gitignore": "logs/\ndata/\n__pycache__/\n*.pyc\n",          # like the real one
    "pytest.ini": "[pytest]\ntestpaths = tests\nmarkers =\n    local: x\n    private: x\naddopts = -p no:cacheprovider\n",
    "tests/test_ok.py": "def test_ok():\n    assert True\n",
    "src/public_names.py": (
        "from pathlib import Path\n"
        "def profile_dirs(root):\n    return [Path(root) / 'data']\n"
        "def export_names(ids, dirs, out):\n"
        "    Path(out).write_text('playerId,name,variants\\n' + ''.join(f'{i},P{i},\\n' for i in ids))\n"),
    "src/public_headshots.py": "def page_players(app_data):\n    return [1, 2, 3]\n",
    "app_data/names.csv": "playerId,name,variants\n1,P1,\n",
    "app_data/forecast/2026-12-06/teams.csv": "team\n",
    "data/README.md": "private\n",
}


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """(A, B): A plays GitHub, B (a clone) is the working folder the runner is pointed at."""
    monkeypatch.setenv("HOCKEY_TODAY", TODAY)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")               # the fake notebooks' kernels and fake pytest
    monkeypatch.setattr(sys, "dont_write_bytecode", True)            # run_names imports the fake src/ in this process
    a, b = tmp_path / "github", tmp_path / "hockey-war"
    a.mkdir()
    git(a, "init", "-q", "-b", "main")
    for rel, text in FILES.items():
        (a / rel).parent.mkdir(parents=True, exist_ok=True)
        (a / rel).write_text(text)
    (a / "notebooks").mkdir()
    for key, name in [("29", "29_weekly_refresh.ipynb"), ("35", "35_almanac_2026-27.ipynb"),
                      ("36", "36_forecast_grading.ipynb"), ("37", "37_goalie_stats.ipynb")]:
        (a / "notebooks" / name).write_text(notebook(GOOD[key]))
    git(a, "add", "-A")
    git(a, "add", "-f", "data/README.md")
    git(a, "commit", "-q", "-m", "start")
    subprocess.run(["git", "clone", "-q", str(a), str(b)], check=True, env=GIT_ENV)
    return a, b


def set_notebook(repo, key, *sources, commit=True, **kw):
    name = {s.key: s.notebook for s in W.STEPS}[key]
    (repo / "notebooks" / name).write_text(notebook(*sources, **kw))
    if commit:
        git(repo, "commit", "-q", "-am", f"nb {key}")


def push_free_sync(a, b):
    """Make A (GitHub) equal to B again without any push: A fetches B's main."""
    git(a, "fetch", "-q", str(b), "main:refs/remotes/b/main")
    git(a, "merge", "-q", "--ff-only", "refs/remotes/b/main")
    git(b, "fetch", "-q", "origin")


class Calls:
    def __init__(self):
        self.caffeinate = 0
        self.asked = 0


def run(repo, *argv, answers=("y",), jupyter=(), steps_keys=None, gh_runs=150, calls=None, expected_python=None):
    """Call weekly.main on the throwaway repo. Returns (exit code, printed text)."""
    calls = calls or Calls()
    answers = list(answers)

    def input_fn(prompt):
        calls.asked += 1
        if not answers:
            raise EOFError
        return answers.pop(0)

    def caffeinate():
        calls.caffeinate += 1
        return "Keeping the Mac awake (test)."

    now = datetime.now(timezone.utc)
    fake = json.dumps([{"createdAt": (now - timedelta(hours=i)).isoformat().replace("+00:00", "Z"),
                        "event": "schedule", "conclusion": "success"} for i in range(gh_runs)])
    steps = [s for s in W.STEPS if steps_keys is None or s.key in steps_keys]
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = W.main(["--repo", str(repo), "--no-fetch", *argv], input_fn=input_fn,
                      jupyter_check=lambda: list(jupyter), expected_python=expected_python or sys.executable,
                      gh=lambda args: fake, caffeinate=caffeinate, steps=steps)
    return code, buf.getvalue()


def order(repo):
    p = repo / "data" / "order.txt"            # data/ is gitignored, like the real one
    return p.read_text().split() if p.exists() else []


def snapshot(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(repo).parts}


# ---------------------------------------------------------------------------
# The happy path
# ---------------------------------------------------------------------------
@needs_kernel
def test_steps_run_in_order_and_report(repos):
    a, b = repos
    calls = Calls()
    code, text = run(b, calls=calls)
    assert code == 0, text
    assert order(b) == ["29", "35", "36", "37"]                  # names isn't a notebook; it wrote names.csv
    assert (b / "app_data" / "names.csv").read_text().count("\n") == 4
    assert calls.caffeinate == 1 and calls.asked == 1
    for key in ["29", "35", "names", "36", "37", "tests", "report"]:
        assert f"  {key:<6} OK" in text, key
    assert "Saved the entry ../data/forecast_log/2026-12-13" in text          # key lines shown
    assert "PUBLISH GSAx: True" in text and "1 passed" in text
    assert "Keep-awake, last 7 days: 150 runs" in text and "WARNING: fewer than" not in text
    # the commit list: only app_data/ and notebooks/ files, then the message
    listed = text.split("Files to commit")[1].split("Suggested commit message")[0]
    assert "notebooks/29_weekly_refresh.ipynb" in listed and "app_data/names.csv" in listed
    assert "app_data/forecast_new.txt" in listed and "order.txt" not in text
    assert f"Weekly refresh {TODAY} (games through 2026-12-06): " in text
    assert "git push" in text and "Actions tab" in text
    assert (b / "logs" / f"weekly_{TODAY}.log").exists()
    state = json.loads((b / "logs" / "weekly_state.json").read_text())
    assert set(state["done"]) == {"29", "35", "names", "36", "37"} and state["started"] == TODAY
    assert git(b, "log", "--oneline").count("\n") == 0              # nothing committed by the runner


@needs_kernel
def test_saved_notebook_keeps_its_metadata_and_adds_no_ids(repos):
    """Ryan's addition 2: byte-identical apart from outputs and execution counts."""
    a, b = repos
    path = b / "notebooks" / "36_forecast_grading.ipynb"
    before = path.read_text()
    code, text = run(b, "--from", "36", steps_keys=["36"])
    assert code == 0, text
    after = path.read_text()
    assert after != before                                           # the outputs did change

    def strip(t):
        nb = json.loads(t)
        for c in nb["cells"]:
            if c["cell_type"] == "code":
                c["outputs"], c["execution_count"] = [], None
        return W.notebook_json(nb)

    assert strip(after) == strip(before)
    nb = json.loads(after)
    assert nb["metadata"]["kernelspec"] == KERNELSPEC and nb["metadata"]["language_info"] == LANGUAGE_INFO
    assert nb["nbformat_minor"] == 4 and not any("id" in c for c in nb["cells"])
    out = nb["cells"][1]["outputs"]
    assert out == [{"name": "stdout", "output_type": "stream", "text": ["Public: app_data/grading/2026-12-13\n"]}]
    assert nb["cells"][1]["execution_count"] == 1 and nb["cells"][1]["metadata"] == {"tags": ["keep"]}


@needs_kernel
def test_cell_ids_kept_when_present(repos):
    a, b = repos
    set_notebook(b, "36", GOOD["36"], ids=True)
    push_free_sync(a, b)
    code, text = run(b, "--from", "36", steps_keys=["36"])
    assert code == 0, text
    nb = json.loads((b / "notebooks" / "36_forecast_grading.ipynb").read_text())
    assert [c["id"] for c in nb["cells"]] == ["cell-0", "cell-1"]


# ---------------------------------------------------------------------------
# Failures, translated
# ---------------------------------------------------------------------------
@needs_kernel
def test_drift_fails_step_29_and_leaves_the_notebook_alone(repos):
    """Ryan's addition 1: "Not saved" / THE SAVE IS BLOCKED = FAILED, notebook not saved, nothing later runs."""
    a, b = repos
    set_notebook(b, "29", DRIFT_29)
    push_free_sync(a, b)
    nb29 = (b / "notebooks" / "29_weekly_refresh.ipynb").read_bytes()
    code, text = run(b)
    assert code == 1
    assert order(b) == ["29"]                                        # 35, 36, 37 never ran
    assert "  29     FAILED" in text and "Stopped at step 29" in text
    assert (b / "notebooks" / "29_weekly_refresh.ipynb").read_bytes() == nb29
    assert "did NOT save" in text and "Vladislav Taras" in text
    assert "data/trades_2026-27.csv" in text and "data/drift_ack_2026-27.csv" in text
    assert "W1,2026-12-05,8475765,Vladislav Taras,MIN,WSH," in text      # a ready-made example row
    assert f"weekly_{TODAY}_29_failed.ipynb" in text and (b / "logs" / f"weekly_{TODAY}_29_failed.ipynb").exists()
    assert f"Then run the same command again" in text
    state = json.loads((b / "logs" / "weekly_state.json").read_text())
    assert state["attempted"] and "29" not in state["done"]
    assert "Saved the entry" not in text                             # key lines hidden: the explanation says it all


@needs_kernel
def test_rerun_after_a_drift_block_is_allowed(repos, monkeypatch):
    """Notebook 29 rewrites app_data/ files even when the save is blocked, so a plain rerun (the next day, too) must
    not be refused for those changes; a change outside app_data/ and notebooks/ still is."""
    a, b = repos
    set_notebook(b, "29", DRIFT_29 + 'open("../app_data/names.csv", "a").write("9,P9,\\n")\n')
    push_free_sync(a, b)
    code, _ = run(b, steps_keys=["29", "35"])
    assert code == 1 and git(b, "status", "--porcelain") != ""
    set_notebook(b, "29", GOOD["29"], commit=False)                  # stands in for "logged the trade"
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-15")                 # rerun on Tuesday: still the same week
    code, text = run(b, steps_keys=["29", "35"])
    assert code == 0, text
    assert order(b) == ["29", "29", "35"]
    (b / "src" / "stray.py").write_text("x = 1\n")
    code, text = run(b, steps_keys=["29", "35"])
    assert code == 2 and "src/stray.py" in text


def test_week_window():
    import tempfile as tf
    d = Path(tf.mkdtemp()) / "weekly_state.json"
    W.save_state(d, {"started": "2026-12-14", "attempted": True, "done": {"29": {"finished": "2026-12-14T09:00:00"}}})
    assert W.load_state(d, "2026-12-18")["done"]                     # 4 days later: same week
    assert W.load_state(d, "2026-12-19") == {"started": "2026-12-19", "attempted": False, "done": {}}
    assert W.load_state(d, "2026-12-13")["done"] == {}               # a date before the start: fresh


@needs_kernel
def test_not_saved_because_it_already_exists_is_ok(repos):
    a, b = repos
    set_notebook(b, "29", marker("29") + 'print("Not saved: the entry for 2026-12-13 already exists (one entry per '
                                         'evidence date, never overwritten).")\n')
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["29", "35"])
    assert code == 0, text
    assert order(b) == ["29", "35"]


@needs_kernel
def test_incomplete_day_says_run_later(repos):
    a, b = repos
    set_notebook(b, "29", marker("29") + 'raise RuntimeError("Stopping before anything runs: days not complete yet '
                                         '(a game wasn\'t final): [\'2026-12-13\']. Run the notebook again later.")\n')
    push_free_sync(a, b)
    code, text = run(b)
    assert code == 1 and order(b) == ["29"]
    assert "Wait a few hours, then run the same command again" in text


@needs_kernel
def test_unknown_error_shows_last_30_lines(repos):
    a, b = repos
    set_notebook(b, "35", marker("35") + "for i in range(60):\n    print(f'line {i}')\n", "raise ValueError('boom 42')\n")
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["29", "35", "36"])
    assert code == 1 and order(b) == ["29", "35"]
    assert "The last 30 lines of the real error" in text and "ValueError: boom 42" in text
    assert "Running it again won't fix this by itself" in text and f"logs/weekly_{TODAY}.log" in text


@needs_kernel
def test_cause_comes_from_the_error_not_the_cell_code(repos):
    """The failing cell's code mentions "days not complete yet" and the printout mentions an HTTP error, but the
    error itself is a KeyError: that's "unexpected", not "run later" or "a download failed"."""
    a, b = repos
    set_notebook(b, "29", marker("29") + 'print("skaters26-27.csv FAILED, kept old  HTTP Error 503")\n'
                                         '# problems.append("days not complete yet"; "final games without a boxscore")\n'
                                         '{}["goal_check"]\n')
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["29"])
    assert code == 1
    assert "Something unexpected went wrong" in text and "KeyError" in text
    assert "Wait a few hours" not in text and "A download failed" not in text


@needs_kernel
def test_network_error_is_recognized(repos):
    a, b = repos
    set_notebook(b, "35", marker("35") + 'import urllib.error\nraise urllib.error.URLError("nodename nor servname '
                                         'provided, or not known")\n')
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["35"])
    assert code == 1 and "A download failed" in text and "Then run the same command again" in text


@needs_kernel
def test_moneypuck_and_gsax_problems_are_warnings(repos):
    a, b = repos
    set_notebook(b, "29", GOOD["29"] + 'print("WARNING: at least one MoneyPuck file wasn\'t updated; the old file is '
                                       'used (see the reason above).")\n', commit=False)
    set_notebook(b, "37", marker("37") + 'print("PUBLISH GSAx: False (needs r >= 0.8)")\n', commit=False)
    git(b, "commit", "-q", "-am", "warnings")
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["29", "37"])
    assert code == 0, text
    assert order(b) == ["29", "37"]
    assert "WARNING: MoneyPuck's files didn't update this week" in text and "published without GSAx" in text


# ---------------------------------------------------------------------------
# Rerunning, --from, --plan
# ---------------------------------------------------------------------------
@needs_kernel
def test_plain_rerun_resumes_where_it_stopped(repos):
    a, b = repos
    set_notebook(b, "36", marker("36") + "raise ValueError('not yet')\n")
    push_free_sync(a, b)
    code, _ = run(b, steps_keys=["29", "35", "names", "36", "37"])
    assert code == 1 and order(b) == ["29", "35", "36"]
    set_notebook(b, "36", GOOD["36"], commit=False)                  # "the fix": changes under notebooks/ allowed
    code, text = run(b, steps_keys=["29", "35", "names", "36", "37"])
    assert code == 0, text
    assert order(b) == ["29", "35", "36", "36", "37"]                 # 29 and 35 not run twice
    assert "29     skipped (finished earlier this week" in text
    assert "(outside app_data/ and notebooks/; this is a rerun)" in text


@needs_kernel
def test_from_starts_at_the_step(repos):
    a, b = repos
    code, text = run(b, "--from", "36", steps_keys=["29", "35", "names", "36", "37"])
    assert code == 0, text
    assert order(b) == ["36", "37"]
    assert "29     skipped (before --from)" in text


def test_plan_executes_nothing(repos):
    a, b = repos
    before = snapshot(b)
    calls = Calls()
    code, text = run(b, "--plan", calls=calls)
    assert code == 0
    assert snapshot(b) == before and not (b / "logs").exists()
    assert calls.asked == 0 and calls.caffeinate == 0
    assert "PASS  On branch main" in text and "Nothing was run (--plan)" in text
    for i, s in enumerate(W.STEPS, 1):
        assert f"  {i}. [{s.key}] {s.title}" in text
    assert W.QUESTION.strip() in text


def test_from_unknown_step_is_refused():
    with pytest.raises(SystemExit):
        W.parse_args(["--from", "34"])


# ---------------------------------------------------------------------------
# Checks before anything runs
# ---------------------------------------------------------------------------
def refused(repo, argv=(), **kw):
    before = snapshot(repo)
    code, text = run(repo, *argv, **kw)
    assert code == 2, text
    assert "Stopped before running anything" in text and order(repo) == []
    assert snapshot(repo).keys() - before.keys() <= {f"logs/weekly_{TODAY}.log"}
    return text


def test_refuses_dirty_tree(repos):
    a, b = repos
    (b / "src" / "new_module.py").write_text("x = 1\n")
    text = refused(b)
    assert "FAIL  No uncommitted changes: 1 changed file(s): src/new_module.py" in text


def test_python_cache_files_never_count_as_changes(repos):
    """Dec 15, 2026: src/__pycache__/*.pyc files blocked a rerun in a folder without a __pycache__ ignore rule."""
    a, b = repos
    (b / ".gitignore").write_text("logs/\ndata/\n")                  # no __pycache__ rule
    git(b, "commit", "-q", "-am", "no cache rule")
    push_free_sync(a, b)
    (b / "src" / "__pycache__").mkdir()
    (b / "src" / "__pycache__" / "public_names.cpython-312.pyc").write_bytes(b"x")
    (b / "stray.pyc").write_bytes(b"x")
    assert len(W.status_paths(b)) == 2                               # git does see them
    checks = W.preflight(b, fetch=False, jupyter_check=list, expected_python=sys.executable)
    assert all(c.ok for c in checks), checks
    (b / "src" / "new_module.py").write_text("x = 1\n")              # a real change still blocks
    c = next(c for c in W.preflight(b, fetch=False, jupyter_check=list, expected_python=sys.executable)
             if c.name.startswith("No uncommitted"))
    assert not c.ok and c.detail == "1 changed file(s): src/new_module.py"


def test_refuses_app_data_changes_on_a_fresh_week(repos):
    a, b = repos
    (b / "app_data" / "names.csv").write_text("changed\n")
    assert "FAIL  No uncommitted changes" in refused(b)


def test_from_on_a_fresh_week_still_refuses_old_changes(repos):
    """--from alone isn't a rerun: last week's uncommitted outputs must not slip into this week's commit."""
    a, b = repos
    (b / "app_data" / "names.csv").write_text("last week, never committed\n")
    assert "FAIL  No uncommitted changes" in refused(b, argv=("--from", "36"))


def test_refuses_wrong_branch(repos):
    a, b = repos
    git(b, "switch", "-q", "-c", "side")
    text = refused(b)
    assert "FAIL  On branch main: you're on side" in text and "git switch main" in text


def test_refuses_running_jupyter(repos):
    a, b = repos
    text = refused(b, jupyter=[("server", "process 1: jupyter-lab")])
    assert W.JUPYTER_MESSAGE in text


def test_refuses_running_notebook_kernel(repos):
    a, b = repos
    text = refused(b, jupyter=[("kernel", "process 2: python -m ipykernel_launcher -f k.json")])
    assert "FAIL  Jupyter is closed: a notebook kernel is running" in text and "Shut Down" in text


def test_refuses_behind_origin(repos):
    a, b = repos
    (a / "README.md").write_text("new on GitHub\n")
    git(a, "add", "README.md")
    git(a, "commit", "-q", "-m", "on github")
    checks = W.preflight(b, fetch=True, jupyter_check=list, expected_python=sys.executable)   # fetch from A: offline
    c = next(c for c in checks if c.name == "Up to date with GitHub")
    assert not c.ok and "GitHub has 1 commit(s) you don't" in c.detail and "Pull" in c.fix


def test_refuses_ahead_of_origin(repos):
    a, b = repos
    (b / "README.md").write_text("not pushed\n")
    git(b, "add", "README.md")
    git(b, "commit", "-q", "-m", "local")
    text = refused(b)
    assert "you have 1 commit(s) GitHub doesn't" in text and "Push them first" in text


def test_refuses_wrong_python(repos):
    a, b = repos
    text = refused(b, expected_python="/opt/anaconda3/envs/hockey/bin/python-not-this-one")
    assert "FAIL  Running the hockey Python" in text and W.COMMAND in text


def test_stale_jupyter_file_is_ignored(monkeypatch):
    """A leftover `jupyter server list` entry whose port doesn't answer isn't a running Jupyter."""
    monkeypatch.setattr(W.shutil, "which", lambda name: "/fake/jupyter")

    class P:
        def __init__(self, out):
            self.stdout = out

    def fake_run(cmd, **kw):
        if cmd[0] == "ps":
            return P("")
        return P(json.dumps({"url": "http://localhost:1/", "hostname": "localhost", "port": 1}) + "\n")

    monkeypatch.setattr(W.subprocess, "run", fake_run)
    assert W.find_jupyter() == []
    monkeypatch.setattr(W, "port_open", lambda h, p: True)
    assert W.find_jupyter() == [("server", "jupyter server list: http://localhost:1/")]


# ---------------------------------------------------------------------------
# The question
# ---------------------------------------------------------------------------
def test_answer_no_prints_the_checklist_and_runs_nothing(repos):
    a, b = repos
    code, text = run(b, answers=["n"])
    assert code == 0 and order(b) == []
    assert "data/sit_out_2026-27.csv" in text and "FIRST GAME with the new team" in text
    assert "Then run this again" in text


def test_three_unclear_answers_stop_without_the_checklist(repos):
    a, b = repos
    code, text = run(b, answers=["maybe", "dunno", "?"])
    assert code == 2 and order(b) == [] and "No clear answer, so nothing ran" in text
    assert "FIRST GAME" not in text


def test_no_answer_possible_stops(repos):
    a, b = repos
    code, text = run(b, answers=[])
    assert code == 2 and order(b) == [] and "needs you at the keyboard" in text


@needs_kernel
def test_unclear_answer_asks_again_and_yes_skips(repos):
    a, b = repos
    calls = Calls()
    code, text = run(b, answers=["maybe", "Y"], steps_keys=["36"], calls=calls)
    assert code == 0 and calls.asked == 2 and "Please type y or n." in text
    calls = Calls()
    code, text = run(b, "--yes", "--from", "37", answers=[], steps_keys=["37"], calls=calls)
    assert code == 0 and calls.asked == 0 and "Question skipped (--yes)" in text


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------
def test_commit_list_keeps_app_data_and_notebooks_and_flags_data(repos):
    a, b = repos
    (b / "app_data" / "forecast" / "2026-12-13").mkdir(parents=True)
    (b / "app_data" / "forecast" / "2026-12-13" / "players.csv").write_text("x\n")
    (b / "app_data" / "grading" / "2026-12-13").mkdir(parents=True)
    (b / "app_data" / "grading" / "2026-12-13" / "summary.csv").write_text("x\n")
    (b / "notebooks" / "36_forecast_grading.ipynb").write_text("{}\n")
    (b / "src" / "helper.py").write_text("x = 1\n")
    (b / "data" / "README.md").write_text("changed\n")                # allowed: never flagged
    (b / "data" / "secret.csv").write_text("private\n")               # ignored, untracked: not shown
    lines, flagged = W.commit_report(b, TODAY, EVIDENCE)
    text = "\n".join(lines)
    listed = text.split("Files to commit (3):")[1].split("Changed but NOT")[0]
    assert listed.split() == ["app_data/forecast/2026-12-13/players.csv", "app_data/grading/2026-12-13/summary.csv",
                              "notebooks/36_forecast_grading.ipynb"]
    assert "  src/helper.py" in text and "  data/README.md" in text and "secret" not in text
    assert flagged == [] and "STOP" not in text
    assert f"Weekly refresh {TODAY} (games through 2026-12-13): forecast, grading" in text
    git(b, "add", "-f", "data/secret.csv")                            # a private file got tracked by mistake
    lines, flagged = W.commit_report(b, TODAY, EVIDENCE)
    text = "\n".join(lines)
    assert flagged == ["data/secret.csv"] and "STOP: git is set to include a file from data/" in text
    assert "Next:" not in text and "Suggested commit message" not in text and "Don't commit yet" in text
    lines, _ = W.commit_report(b, TODAY, EVIDENCE, tests_ok=False)
    assert "Next:" not in "\n".join(lines)


def test_partial_files_are_never_in_the_commit_list(repos):
    a, b = repos
    (b / "app_data" / "names.csv.partial").write_text("x\n")
    (b / "app_data" / "names.csv").write_text("changed\n")
    lines, _ = W.commit_report(b, TODAY, EVIDENCE)
    text = "\n".join(lines)
    assert text.split("Files to commit (1):")[1].split("Changed but NOT")[0].split() == ["app_data/names.csv"]
    assert "  app_data/names.csv.partial" in text.split("Changed but NOT")[1]


@needs_kernel
def test_stop_box_means_exit_1_and_no_next_steps(repos):
    a, b = repos
    (b / "data" / "leak.csv").write_text("private\n")
    git(b, "add", "-f", "data/leak.csv")
    git(b, "commit", "-q", "-m", "oops")
    push_free_sync(a, b)
    code, text = run(b, steps_keys=["36", "report"])
    assert code == 1
    assert "STOP: git is set to include a file from data/" in text and "Next:" not in text
    assert "Finished, but see the STOP box above: don't commit yet." in text


def test_keep_awake_report():
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)

    def fake(n, old=0):
        rows = [{"createdAt": (now - timedelta(hours=i)).isoformat().replace("+00:00", "Z"), "event": "schedule",
                 "conclusion": "success"} for i in range(n)]
        rows += [{"createdAt": (now - timedelta(days=9)).isoformat().replace("+00:00", "Z"), "event": "schedule",
                  "conclusion": "success"}] * old
        return lambda args: json.dumps(rows)

    lines = W.keep_awake_report(gh=fake(30, old=200), now=now)
    assert lines[0].startswith("Keep-awake, last 7 days: 30 runs") and "WARNING: fewer than 100" in lines[1]
    lines = W.keep_awake_report(gh=fake(160), now=now)
    assert len(lines) == 1 and "160 runs" in lines[0]

    def broken(args):
        raise RuntimeError("gh: not logged in")

    assert "Couldn't ask GitHub" in W.keep_awake_report(gh=broken, now=now)[0]


def test_keep_awake_run_in_progress_is_not_a_failure():
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    rows = [{"createdAt": (now - timedelta(hours=i)).isoformat().replace("+00:00", "Z"), "event": "schedule",
             "status": "completed", "conclusion": "success"} for i in range(1, 150)]
    rows.append({"createdAt": now.isoformat().replace("+00:00", "Z"), "event": "schedule", "status": "in_progress",
                 "conclusion": ""})
    lines = W.keep_awake_report(gh=lambda args: json.dumps(rows), now=now)
    assert len(lines) == 1, lines


def test_keep_awake_report_asks_read_only():
    seen = []
    W.keep_awake_report(gh=lambda args: seen.append(args) or "[]")
    assert seen[0][:2] == ["run", "list"] and "--workflow" in seen[0] and "keep_awake.yml" in seen[0]


# ---------------------------------------------------------------------------
# Keeping the Mac awake (Ryan's addition 3)
# ---------------------------------------------------------------------------
def test_caffeinate_missing_is_a_note(monkeypatch):
    monkeypatch.setattr(W.shutil, "which", lambda name: None)
    assert W.start_caffeinate().startswith("Note: caffeinate isn't available")


def test_caffeinate_command(monkeypatch):
    started = []
    monkeypatch.setattr(W.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(W.shutil, "which", lambda name: "/usr/bin/caffeinate")
    monkeypatch.setattr(W.subprocess, "Popen", lambda cmd, **kw: started.append(cmd))
    assert "Keeping the Mac awake" in W.start_caffeinate()
    assert started == [["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())]]


@needs_kernel
def test_run_continues_when_caffeinate_is_missing(repos):
    a, b = repos
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = W.main(["--repo", str(b), "--no-fetch", "--yes"], jupyter_check=list, expected_python=sys.executable,
                      caffeinate=lambda: "Note: caffeinate isn't available here (test).",
                      steps=[s for s in W.STEPS if s.key == "36"])
    assert code == 0 and "Note: caffeinate isn't available" in buf.getvalue() and order(b) == ["36"]


# ---------------------------------------------------------------------------
# The real repo: --plan only, and copies of notebooks 36 and 37
# ---------------------------------------------------------------------------
def test_plan_on_the_real_repo_changes_nothing():
    before = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
    mtimes = {p: p.stat().st_mtime_ns for p in (ROOT / "notebooks").glob("*.ipynb")}
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "weekly.py"), "--plan", "--no-fetch"],
                       capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    assert "Checks before anything runs" in p.stdout and "Nothing was run (--plan)" in p.stdout
    assert all(f"[{s.key}]" in p.stdout for s in W.STEPS)
    after = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
    assert after == before
    assert mtimes == {p: p.stat().st_mtime_ns for p in (ROOT / "notebooks").glob("*.ipynb")}


def newest(folder):
    d = sorted(p.name for p in Path(folder).iterdir() if p.is_dir() and not p.name.startswith(".")) \
        if Path(folder).exists() else []
    return d[-1] if d else None


def tree_times(*folders):
    return {p: p.stat().st_mtime_ns for f in folders for p in Path(f).rglob("*")}


@pytest.mark.local
@pytest.mark.private
@needs_kernel
@pytest.mark.parametrize("name, done_folder, expect", [
    ("36_forecast_grading.ipynb", "grading", "already exists; nothing was written"),
    ("37_goalie_stats.ipynb", "goalies", "Not written (the folder already exists)"),
])
def test_real_notebook_copy_reports_already_exists(name, done_folder, expect):
    """Notebooks 36 and 37 run as copies (output to /tmp, the tracked notebook untouched). Skipped unless this
    week's dated folder already exists, so the run can never write one."""
    from conftest import need
    need(ROOT / "data" / "forecast_log", ROOT / "data" / "goalies26-27.csv")
    if done_folder == "grading":
        target = ROOT / "app_data" / "grading" / newest(ROOT / "data" / "forecast_log")
    else:
        through = json.loads((ROOT / "app_data" / "cards_in_progress.json").read_text())["through"]
        target = ROOT / "app_data" / "goalies" / through
    if not target.exists():
        pytest.skip(f"{target.relative_to(ROOT)} doesn't exist yet: running the notebook would write it")
    src = ROOT / "notebooks" / name
    before_nb = src.read_bytes()
    before = tree_times(ROOT / "data", ROOT / "app_data")
    run = W.execute_notebook(src, cwd=src.parent)
    out_dir = Path(tempfile.mkdtemp(prefix="run3_nb_", dir="/tmp"))
    (out_dir / name).write_text(W.notebook_json(run.merged), encoding="utf-8")
    assert run.ok, run.error[-3000:]
    assert expect in run.text
    assert src.read_bytes() == before_nb
    assert tree_times(ROOT / "data", ROOT / "app_data") == before
