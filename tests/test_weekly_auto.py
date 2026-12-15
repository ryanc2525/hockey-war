"""
The hands-off refresh: scripts/weekly.py --auto (scripts/weekly_auto.py) and the schedule files (scripts/schedule/).

Nothing here is real: fake notebooks, a throwaway git repo whose "GitHub" is a bare repo in the same temporary folder,
a fake phone, a fake roster step, a fake website build and a fake launchctl. The real repo is never committed to or
pushed from, and no message is sent.
"""
import importlib.util
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import test_weekly as TW
from test_weekly import (DRIFT_29, EVIDENCE, FILES, GOOD, ROOT, TODAY, W, git, marker, needs_kernel, notebook, order,
                         snapshot)

A = W._auto_module()
SCHEDULE = ROOT / "scripts" / "schedule"
TEAMS = "team,points,playoff_pct\nBUF,90.0,50.0\nDET,71.34,0.81\n"
NAMES = {s.key: s.notebook for s in W.STEPS if s.notebook}
STEPS_FAST = ["29", "35", "names", "36", "37", "report"]          # without the (slow) fake pytest run
SAVES_ENTRY = ('import os\nfrom datetime import date, timedelta\n'
               'd = f\'../app_data/forecast/{date.fromisoformat(os.environ["HOCKEY_TODAY"]) - timedelta(days=1)}\'\n'
               f'os.makedirs(d, exist_ok=True)\nopen(d + "/teams.csv", "w").write({TEAMS!r})\n')
GOOD = {k: v.replace("forecast_new.txt", "cards.csv") for k, v in GOOD.items()}


class Roster:
    """Stands in for auto_roster.Result."""
    def __init__(self, moves=(), callups=(), warnings=()):
        self.moves, self.callups, self.new_callups, self.warnings, self.backups = moves, callups, callups, list(warnings), []

    def lines(self):
        return list(self.moves)


class NeedsRyan(Exception):
    def __init__(self, problems):
        super().__init__("x")
        self.problems = problems


class NotReady(Exception):
    pass


class Phone:
    def __init__(self, down=False):
        self.sent, self.down, self.tries = [], down, 0

    def __call__(self, title, message, high=False):
        self.tries += 1
        if self.down:
            return "ntfy couldn't be reached (URLError)"
        self.sent.append((title, message, high))
        return ""

    @property
    def titles(self):
        return [t for t, _, _ in self.sent]


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """(bare, b): bare plays GitHub, b is Ryan's folder."""
    monkeypatch.setenv("HOCKEY_TODAY", TODAY)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    for k, v in TW.GIT_ENV.items():
        if k.startswith("GIT_"):
            monkeypatch.setenv(k, v)
    monkeypatch.setattr(A, "GH", "/nonexistent/gh")                 # tests never use a saved login
    bare, b = tmp_path / "github.git", tmp_path / "hockey-war"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "clone", "-q", str(bare), str(b)], check=True, stderr=subprocess.DEVNULL)
    git(b, "switch", "-q", "-c", "main")
    for rel, text in FILES.items():
        (b / rel).parent.mkdir(parents=True, exist_ok=True)
        (b / rel).write_text(text)
    (b / "notebooks").mkdir()
    for key, name in NAMES.items():
        (b / "notebooks" / name).write_text(notebook(GOOD[key] + (SAVES_ENTRY if key == "29" else "")))
    git(b, "add", "-A")
    git(b, "add", "-f", "data/README.md")
    git(b, "commit", "-q", "-m", "start")
    sync(b)
    return bare, b


def sync(b):
    """Put b's main into the bare repo and refresh origin/main."""
    git(b, "push", "-q", "-u", "origin", "main")
    git(b, "fetch", "-q", "origin")


def set_nb(b, key, *sources):
    (b / "notebooks" / NAMES[key]).write_text(notebook(*sources))
    git(b, "commit", "-q", "-am", f"nb {key}")
    sync(b)


def auto(b, *argv, phone=None, roster=None, site="", steps=STEPS_FAST, online=True, jupyter=(), hooks=None):
    """(exit code, printed text, phone)."""
    phone = phone or Phone()

    def do_roster():
        if isinstance(roster, Exception):
            raise roster
        return roster or Roster()

    fake = json.dumps([{"createdAt": (datetime.now(timezone.utc) - timedelta(hours=i)).isoformat().replace("+00:00", "Z"),
                        "event": "schedule", "conclusion": "success"} for i in range(9)])
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = W.main(["--repo", str(b), "--auto", *argv], jupyter_check=lambda: list(jupyter),
                      expected_python=sys.executable, gh=lambda args: fake, caffeinate=lambda: "awake (test)",
                      steps=[s for s in W.STEPS if s.key in steps], input_fn=lambda p: pytest.fail("it asked a question"),
                      auto_hooks={"send": phone, "is_online": lambda: online, "do_roster": do_roster,
                                  "site": lambda: site, "sleep": lambda s: None, **(hooks or {})})
    return code, buf.getvalue(), phone


def heads(bare, b):
    return git(bare, "rev-parse", "main"), git(b, "rev-parse", "main")


def nothing_published(bare, b, before):
    assert heads(bare, b) == before
    assert git(b, "diff", "--cached", "--name-only") == ""           # nothing left staged either


# ---------------------------------------------------------------------------
# A good week
# ---------------------------------------------------------------------------
@needs_kernel
def test_good_week_commits_exactly_the_files_and_pushes(repos):
    bare, b = repos
    before = heads(bare, b)
    (b / "logs").mkdir()
    (b / "logs" / "keep_awake_state.json").write_text(json.dumps(
        {"fails": 0, "runs": [datetime.now().isoformat(), (datetime.now() - timedelta(days=9)).isoformat()]}))
    roster = Roster(["Roster: Anna Able DET to NYR (first game 2026-12-12, saved as A1)"],
                    [{"name": "B. Steeves", "team": "NJD", "playerId": 1, "first_game": "2026-12-09"}])
    code, text, phone = auto(b, roster=roster, steps=STEPS_FAST + ["tests"])
    assert code == 0, text
    assert order(b) == ["29", "35", "36", "37"]
    remote, local = heads(bare, b)
    assert remote == local != before[1] and git(b, "rev-list", "--count", f"{before[1]}..main") == "1"
    files = git(b, "show", "--name-only", "--format=%s", "main").splitlines()
    assert files[0] == f"Weekly refresh {TODAY} (games through {EVIDENCE}): forecast, Almanac, names"
    assert sorted(files[2:]) == sorted(["app_data/forecast/2026-12-13/teams.csv", "app_data/cards.csv",
                                        "app_data/names.csv", *(f"notebooks/{n}" for n in NAMES.values())])
    assert git(b, "status", "--porcelain") == ""
    assert phone.titles == ["Weekly refresh started", "Weekly refresh done"]
    msg = phone.sent[1][1]
    for words in ["Games through 2026-12-13.", "Detroit: 71.3 projected points, 0.8% playoff chance.", "Tests: all passed", "One thing to check",
                  "Sent to GitHub: 7 files", "Project website rebuilt: yes.", "1 from this Mac, 9 from GitHub",
                  "Anna Able DET to NYR", "B. Steeves (NJD)"]:
        assert words in msg, (words, msg)
    assert not phone.sent[1][2]                                       # normal priority
    assert "Next: in VS Code" not in text and "that's yours to do" not in text
    assert json.loads((b / "logs" / "weekly_auto.json").read_text())["leftovers"] == {}


@needs_kernel
def test_warnings_still_commit_and_are_in_the_message(repos):
    bare, b = repos
    set_nb(b, "29", GOOD["29"] + SAVES_ENTRY + 'print("WARNING: at least one MoneyPuck file wasn\'t updated; the old file is used")\n')
    set_nb(b, "37", marker("37") + 'print("PUBLISH GSAx: False (needs r >= 0.8)")\n')
    code, text, phone = auto(b, roster=Roster(warnings=["Bo Baker has an unreadable since date"]),
                             site="mkdocs isn't there")
    assert code == 0, text
    assert len(set(heads(bare, b))) == 1
    msg = phone.sent[-1][1]
    assert "MoneyPuck's files didn't update" in msg and "published without GSAx" in msg and "Bo Baker" in msg
    assert "Project website rebuilt: no." in msg and "The refresh itself is fine" in msg


@needs_kernel
def test_nothing_new_means_no_commit(repos):
    bare, b = repos
    code, text, phone = auto(b, steps=["report"])
    assert code == 0 and "Nothing new to send to GitHub." in phone.sent[-1][1]
    assert git(b, "rev-list", "--count", "main") == "1"


@needs_kernel
def test_phone_unreachable_never_stops_the_run(repos):
    bare, b = repos
    phone = Phone(down=True)
    code, text, _ = auto(b, phone=phone, steps=["36", "report"])
    assert code == 0 and len(set(heads(bare, b))) == 1
    assert phone.tries == 4                                           # each message is tried twice
    log = (b / "logs" / f"weekly_{TODAY}.log").read_text()
    assert "wasn't sent: ntfy couldn't be reached" in log and "--- phone message: Weekly refresh done ---" in log


# ---------------------------------------------------------------------------
# Failures: nothing is committed, and the phone says what to do
# ---------------------------------------------------------------------------
FAILS = [
    ("29", DRIFT_29, "different team than your files say", "start a Claude session"),
    ("29", 'raise RuntimeError("Stopping before anything runs: days not complete yet")\n', "isn't final", "Nothing is broken"),
    ("35", 'import urllib.error\nraise urllib.error.URLError("x")\n', "a download failed", "Nothing is broken"),
    ("36", 'raise ValueError("boom 42")\n', "ValueError: boom 42", "start a Claude session"),
    ("37", 'raise RuntimeError("run notebook 35 first")\n', "details of every game", "Nothing is broken"),
]


@needs_kernel
@pytest.mark.parametrize("key, source, cause, todo", FAILS)
def test_a_failed_step_commits_nothing(repos, key, source, cause, todo):
    bare, b = repos
    set_nb(b, key, source)
    before = heads(bare, b)
    code, text, phone = auto(b)
    assert code == 1
    nothing_published(bare, b, before)
    title, msg, high = phone.sent[-1]
    assert title == "Weekly refresh STOPPED" and high
    assert cause in msg and todo in msg and f"logs/weekly_{TODAY}.log" in msg and "What to do:" in msg
    assert f"Notebook {key}" in msg


@needs_kernel
def test_failed_tests_commit_nothing(repos):
    bare, b = repos
    (b / "tests" / "test_ok.py").write_text("def test_ok():\n    assert False\n")
    git(b, "commit", "-q", "-am", "broken test")
    sync(b)
    before = heads(bare, b)
    code, text, phone = auto(b, steps=["36", "tests", "report"])
    assert code == 1
    nothing_published(bare, b, before)
    assert "automatic checks failed" in phone.sent[-1][1] and "tests/test_ok.py::test_ok" in text


@needs_kernel
def test_stop_box_commits_nothing(repos):
    bare, b = repos
    (b / "data" / "leak.csv").write_text("private\n")
    git(b, "add", "-f", "data/leak.csv")
    git(b, "commit", "-q", "-m", "oops")
    sync(b)
    before = heads(bare, b)
    code, text, phone = auto(b, steps=["36", "report"])
    assert code == 1
    nothing_published(bare, b, before)
    assert "private file" in phone.sent[-1][1] and "Don't commit or push anything" in phone.sent[-1][1]


def test_unclear_roster_stops_before_notebook_29(repos):
    bare, b = repos
    before = heads(bare, b)
    p = W.SimpleNamespace(playerId=5, name="Ed Eng", why="moved again", todo="add this row to data/drift_ack_2026-27.csv")
    code, text, phone = auto(b, roster=NeedsRyan([p]))
    assert code == 1 and order(b) == []
    nothing_published(bare, b, before)
    msg = phone.sent[-1][1]
    assert "Ed Eng (player id 5) moved again" in msg and "drift_ack" in msg and "weekly.py --auto" in msg
    code, text, phone = auto(b, roster=NotReady("days not complete yet"))
    assert code == 1 and "isn't final" in phone.sent[-1][1] and "Nothing is broken" in phone.sent[-1][1]
    code, text, phone = auto(b, roster=KeyError("x"))
    assert code == 1 and "unexpected error (KeyError" in phone.sent[-1][1]


@pytest.mark.parametrize("kw, words", [
    ({"jupyter": [("server", "process 1: jupyter-lab")]}, "notebook is still open"), ({"online": False}, "no internet")])
def test_checks_that_stop_before_anything(repos, kw, words):
    bare, b = repos
    before = heads(bare, b)
    code, text, phone = auto(b, **kw)
    assert code == 1 and order(b) == []
    nothing_published(bare, b, before)
    assert words in phone.sent[-1][1]
    assert phone.titles == (["Weekly refresh STOPPED"] if "online" in kw else ["Weekly refresh started", "Weekly refresh STOPPED"])


def test_uncommitted_work_stops_it(repos):
    bare, b = repos
    (b / "src" / "mine.py").write_text("x = 1\n")
    code, text, phone = auto(b)
    assert code == 1 and order(b) == [] and "src/mine.py" in phone.sent[-1][1]


@needs_kernel
def test_rejected_push_stops_and_keeps_the_commit_here(repos, tmp_path):
    """GitHub gets a new commit while the refresh runs: plain push, rejected, never forced."""
    bare, b = repos
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(bare), str(other)], check=True)

    def someone_else_pushes():
        (other / "README.md").write_text("edited on GitHub\n")
        git(other, "add", "README.md")
        git(other, "commit", "-q", "-m", "from elsewhere")
        git(other, "push", "-q", "origin", "main")
        return Roster()

    code, text, phone = auto(b, steps=["29", "report"], hooks={"do_roster": someone_else_pushes})
    assert code == 1
    assert git(bare, "log", "-1", "--format=%s", "main") == "from elsewhere"                    # GitHub's version won
    assert git(b, "log", "-1", "--format=%s", "main").startswith("Weekly refresh")             # ours is kept locally
    msg = phone.sent[-1][1]
    assert "GitHub has a newer version" in msg and "Pull, then Push" in msg and "rebuilt" not in msg
    code, text, phone = auto(b)                                       # the next run refuses until that's sorted out
    assert code == 1 and "each have commits" in phone.sent[-1][1]


@needs_kernel
def test_push_retries_network_trouble(repos, monkeypatch):
    bare, b = repos
    real, waits = A.git_run, []
    results = [(1, "", "fatal: unable to access 'https://github.com/': Could not resolve host: github.com")]

    def flaky(repo, *args, **kw):
        return results.pop() if args[0] == "push" and results else real(repo, *args, **kw)

    monkeypatch.setattr(W, "_auto_module", lambda: A)                 # the patched module, not a fresh copy
    monkeypatch.setitem(W.main.__globals__, "_auto_module", lambda: A)
    monkeypatch.setattr(A, "git_run", flaky)
    code, text, phone = auto(b, steps=["36", "report"], hooks={"sleep": waits.append})
    assert code == 0 and waits == [60] and len(set(heads(bare, b))) == 1
    results[:] = [(128, "", "fatal: Authentication failed for 'https://github.com/'")]
    set_nb(b, "37", GOOD["37"] + "# new\n")
    code, text, phone = auto(b, steps=["37", "report"])
    assert code == 1 and "didn't accept this Mac's saved login" in phone.sent[-1][1]
    assert "fatal: Authentication failed" in (b / "logs" / f"weekly_{TODAY}.log").read_text()


@needs_kernel
@pytest.mark.parametrize("extra, words", [
    ('open("../src/surprise.py", "w").write("x = 1")\n', "src/surprise.py"),
    ('import subprocess\nsubprocess.run(["git", "switch", "-q", "-c", "side"], check=True)\n', "switched to another branch"),
    ('import os\nos.remove("../app_data/forecast/2026-12-06/teams.csv")\n', "has disappeared"),
    ('open("../app_data/skaters26-27.csv", "w").write("raw")\n', "app_data/skaters26-27.csv"),
    ('open("Untitled.ipynb", "w").write("{}")\n', "notebooks/Untitled.ipynb"),
    ('f = open("../app_data/cards.csv", "wb")\nf.truncate(96 * 1024 * 1024)\nf.close()\n', "too big for GitHub"),
])
def test_surprises_before_the_commit_stop_it(repos, extra, words):
    bare, b = repos
    set_nb(b, "36", GOOD["36"] + extra)
    before = heads(bare, b)
    code, text, phone = auto(b, steps=["36", "report"])
    assert code == 1
    nothing_published(bare, b, before)
    assert words in phone.sent[-1][1]


def test_commit_refuses_if_the_staged_list_differs(repos):
    bare, b = repos
    (b / "app_data" / "names.csv").write_text("new\n")
    (b / "src" / "extra.py").write_text("x = 1\n")
    git(b, "add", "src/extra.py")                                     # something already staged by somebody
    with pytest.raises(Exception) as e:
        A.commit_files(b, ["app_data/names.csv"], "m")
    assert "couldn't save" in str(e.value) and "src/extra.py" in e.value.detail
    assert git(b, "rev-list", "--count", "main") == "1" and git(b, "diff", "--cached", "--name-only") == ""
    assert (b / "src" / "extra.py").exists() and (b / "app_data" / "names.csv").read_text() == "new\n"


# ---------------------------------------------------------------------------
# The next run after a failure
# ---------------------------------------------------------------------------
@needs_kernel
def test_the_same_week_continues_where_it_stopped(repos, monkeypatch):
    bare, b = repos
    flag = b / "logs" / "fixed"                                       # the "problem" is outside the notebook, like a bad download
    set_nb(b, "36", marker("36") + 'import os\nassert os.path.exists("../logs/fixed"), "URLError"\n')
    assert auto(b)[0] == 1 and order(b) == ["29", "35", "36"]
    flag.write_text("")
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-15")
    code, text, phone = auto(b)
    assert code == 0, text
    assert order(b) == ["29", "35", "36", "36", "37"] and "[roster] skipped" in text
    assert len(set(heads(bare, b))) == 1


@needs_kernel
def test_the_next_monday_heals_by_itself(repos, monkeypatch):
    """Last week's unfinished files are untouched: allowed, and every step runs again."""
    bare, b = repos
    set_nb(b, "36", marker("36") + 'import os\nassert os.path.exists("../logs/fixed"), "URLError"\n')
    assert auto(b)[0] == 1
    (b / "logs" / "fixed").write_text("")
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-21")
    code, text, phone = auto(b)
    assert code == 0, text
    assert order(b) == ["29", "35", "36", "29", "35", "36", "37"] and len(set(heads(bare, b))) == 1


@needs_kernel
def test_leftovers_changed_by_hand_stop_the_next_run(repos, monkeypatch):
    bare, b = repos
    set_nb(b, "36", 'raise ValueError("x")\n')
    assert auto(b)[0] == 1
    (b / "app_data" / "names.csv").write_text("edited by hand\n")
    before = heads(bare, b)
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-21")
    for _ in range(2):                                                # and it stays refused: a refusal forgets nothing
        code, text, phone = auto(b)
        assert code == 1 and "Don't commit, push or discard" in phone.sent[-1][1]
    nothing_published(bare, b, before)
    assert order(b) == ["29", "35"]


@needs_kernel
def test_a_hand_run_earlier_in_the_week_doesnt_make_monday_skip(repos, monkeypatch):
    """weekly.py remembers finished steps for 5 days; a Thursday run by hand must not empty Monday's run."""
    bare, b = repos
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-17")
    assert TW.run(b, steps_keys=["29", "36"])[0] == 0
    git(b, "add", "-A")
    git(b, "commit", "-q", "-m", "by hand")
    sync(b)
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-21")
    code, text, phone = auto(b, steps=["29", "36", "report"])
    assert code == 0 and order(b) == ["29", "36", "29", "36"]


@needs_kernel
def test_an_offline_monday_never_adopts_your_own_files(repos, monkeypatch):
    bare, b = repos
    (b / "notebooks" / "40_wip.ipynb").write_text("{}")
    before = heads(bare, b)
    assert auto(b, online=False)[0] == 1
    assert not json.loads((b / "logs" / "weekly_auto.json").read_text()).get("leftovers")
    monkeypatch.setenv("HOCKEY_TODAY", "2026-12-21")
    assert auto(b)[0] == 1 and order(b) == []
    nothing_published(bare, b, before)


@needs_kernel
def test_edits_after_the_last_step_stop_the_commit(repos):
    bare, b = repos
    (b / "tests" / "test_ok.py").write_text('def test_ok():\n    open("app_data/names.csv", "a").write("edit")\n')
    git(b, "commit", "-q", "-am", "t")
    sync(b)
    before = heads(bare, b)
    code, text, phone = auto(b, steps=["names", "tests", "report"])
    assert code == 1 and "somebody edited" in phone.sent[-1][1], text
    nothing_published(bare, b, before)


@needs_kernel
def test_website_crash_after_the_upload_is_only_a_note(repos):
    bare, b = repos
    code, text, phone = auto(b, steps=["36", "report"], hooks={"site": lambda: 1 / 0})
    assert code == 0 and "ZeroDivisionError" in phone.sent[-1][1] and len(set(heads(bare, b))) == 1


@needs_kernel
def test_a_shutdown_after_a_notebook_still_sends_a_message(repos):
    import signal
    bare, b = repos
    code, text, phone = auto(b, steps=["36", "report"], hooks={"site": lambda: os.kill(os.getpid(), signal.SIGTERM)})
    assert code == 1 and "did reach GitHub" in phone.sent[-1][1]


def test_watch_resends_and_notices_dead_and_missed_runs(tmp_path):
    phone, now = Phone(), datetime(2026, 12, 21, 13, 0)
    A.keep_message(tmp_path, "Weekly refresh STOPPED", "no internet", True)
    A.write_json(tmp_path / "weekly_auto.json", {"installed": "2026-12-16", "running": "2026-12-18T10:00:00"})
    for _ in range(2):
        A.watch(tmp_path, phone, now, lambda s: None)
    assert phone.titles == ["Weekly refresh STOPPED", "Weekly refresh STOPPED", "Weekly refresh didn't run"]
    A.write_json(tmp_path / "weekly_auto.json", {"installed": "2026-12-16", "last_run": "2026-12-21"})
    A.watch(tmp_path, phone, now, lambda s: None)
    assert len(phone.sent) == 3


# ---------------------------------------------------------------------------
# The flags
# ---------------------------------------------------------------------------
def test_auto_refuses_from_and_a_fake_repo_without_fakes(repos, capsys):
    bare, b = repos
    assert W.main(["--repo", str(b), "--auto", "--from", "36"]) == 2
    assert W.main(["--repo", str(b), "--auto"]) == 2
    assert W.main(["--repo", str(b), "--auto-check"]) == 2
    assert "only on the real project folder" in capsys.readouterr().out
    assert not (b / "logs").exists()


def test_auto_plan_runs_nothing(repos):
    bare, b = repos
    before = snapshot(b)
    assert TW.run(b, "--plan", "--auto")[0] == 0
    assert snapshot(b) == before


def test_a_second_automatic_run_at_the_same_time_is_refused(repos):
    import fcntl
    bare, b = repos
    (b / "logs").mkdir()
    with open(b / "logs" / "weekly_auto.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        code, text, phone = auto(b)
    assert code == 2 and "already running" in text and phone.sent == []


def test_setup_check(repos, monkeypatch, capsys):
    bare, b = repos
    (b / "data" / "trades_2026-27.csv").write_text("trade_id\n")
    site, phone, before = b / "data" / "build_site.sh", Phone(), heads(bare, b)
    site.write_text("")
    ns = W.SimpleNamespace(git=W.git, run_gh=lambda args: "ok")
    assert A.setup_check(ns, b, phone, site_script=site) == 0
    assert phone.titles == ["Setup check passed"] and "Ready." in capsys.readouterr().out
    (b / "README.md").write_text("x\n")                               # a local commit: the dry run must not send it
    git(b, "add", "README.md")
    git(b, "commit", "-q", "-m", "not sent")
    assert A.setup_check(ns, b, phone, site_script=site) == 0 and heads(bare, b)[0] == before[0]
    git(b, "remote", "set-url", "origin", str(bare) + "-gone")
    assert A.setup_check(ns, b, phone, site_script=b / "nope.sh") == 1
    title, msg, high = phone.sent[-1]
    assert high and "Can sign in to GitHub" in msg and "build script" in msg and "Not ready yet" in capsys.readouterr().out
    assert A.setup_check(ns, b, Phone(down=True), site_script=site) == 1
    out = capsys.readouterr().out
    assert "FAIL  Can sign in to GitHub" in out and "To do: Open VS Code" in out
    git(b, "remote", "set-url", "origin", str(bare))
    assert A.setup_check(ns, b, phone, site_script=b / "nope.sh") == 0           # the website isn't needed on Mondays
    assert "Not urgent" in phone.sent[-1][1] and "NOTE (Monday still works)" in capsys.readouterr().out


def base_weekly(tmp_path):
    """weekly.py as it was before Autonomous Run 5 (commit 583f8be), or None (GitHub's CI has no history)."""
    p = subprocess.run(["git", "-C", str(ROOT), "show", "583f8be:scripts/weekly.py"], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    (tmp_path / "old_weekly.py").write_text(p.stdout)
    spec = importlib.util.spec_from_file_location("old_weekly", tmp_path / "old_weekly.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["old_weekly"] = mod                                   # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


@needs_kernel
def test_without_auto_nothing_changed(tmp_path, monkeypatch):
    """The same fake weeks with the old and the new weekly.py: same exit code, same text, same files."""
    import re
    old = base_weekly(tmp_path)
    if old is None:
        pytest.skip("commit 583f8be isn't in this checkout")
    monkeypatch.setenv("HOCKEY_TODAY", TODAY)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    seen = {}
    for label, mod in [("old", old), ("new", W)]:
        monkeypatch.setattr(TW, "W", mod)
        home = tmp_path / label
        home.mkdir()
        gh, b = home / "github", home / "hockey-war"
        gh.mkdir()
        git(gh, "init", "-q", "-b", "main")
        for rel, text in FILES.items():
            (gh / rel).parent.mkdir(parents=True, exist_ok=True)
            (gh / rel).write_text(text)
        (gh / "notebooks").mkdir()
        for key, name in NAMES.items():
            (gh / "notebooks" / name).write_text(notebook(GOOD[key]))
        git(gh, "add", "-A")
        git(gh, "add", "-f", "data/README.md")
        subprocess.run(["git", "-C", str(gh), "commit", "-q", "-m", "start"], check=True, env={
            **TW.GIT_ENV, "GIT_AUTHOR_DATE": "2026-12-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-01T00:00:00Z"})
        subprocess.run(["git", "clone", "-q", str(gh), str(b)], check=True)
        plan = TW.run(b, "--plan")
        no = TW.run(b, answers=["n"])
        good = TW.run(b)
        again = TW.run(b, "--from", "37")
        texts = [re.sub(r"\d+\.\d+ ?(min|s)\b", "T", re.sub(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d\d:\d\d", "T", t))
                 .replace(str(home), "HOME") for _, t in (plan, no, good, again)]
        files = {k: v for k, v in snapshot(b).items() if not k.startswith("logs/")}
        seen[label] = ([c for c, _ in (plan, no, good, again)], texts, files)
    assert seen["old"][0] == seen["new"][0] == [0, 0, 0, 0]
    for x, y in zip(seen["old"][1], seen["new"][1]):
        assert x == y
    assert seen["old"][2] == seen["new"][2]


# ---------------------------------------------------------------------------
# The schedule: plists, installer, the Mac's own keep-awake
# ---------------------------------------------------------------------------
JOBS = {"weekly": ["weekly.py", "--auto"], "keepawake": ["keep_awake_local.py"], "check": ["weekly.py", "--auto-check"]}


@pytest.mark.parametrize("job", JOBS)
def test_plists(job):
    p = plistlib.loads((SCHEDULE / f"com.hockeywar.{job}.plist").read_bytes())
    args = p["ProgramArguments"]
    assert p["Label"] == f"com.hockeywar.{job}" and args[0] == W.HOCKEY_PYTHON
    assert [Path(args[1]).name, *args[2:]] == JOBS[job]
    prefix = "/Users/ryancampbell/Documents/hockey-war/"
    assert args[1].startswith(prefix) and (ROOT / args[1][len(prefix):]).exists()
    for k in ("StandardOutPath", "StandardErrorPath"):
        assert p[k].startswith("/Users/ryancampbell/Library/Logs/hockey-war/")        # not in Documents (see RUN_LOG_5.md)
    assert "/usr/bin" in p["EnvironmentVariables"]["PATH"] and "/opt/homebrew/bin" in p["EnvironmentVariables"]["PATH"]
    when = p.get("StartCalendarInterval")
    assert when == {"weekly": {"Weekday": 1, "Hour": 10, "Minute": 0}, "keepawake": {"Minute": 47}, "check": None}[job]
    assert "RunAtLoad" not in p


def test_stay_awake_plist():
    """Between the 09:55 wake and the 10:00 start, the Mac must not fall back asleep."""
    p = plistlib.loads((SCHEDULE / "com.hockeywar.stayawake.plist").read_bytes())
    assert p["Label"] == "com.hockeywar.stayawake" and p["ProgramArguments"] == ["/usr/bin/caffeinate", "-i", "-t", "900"]
    assert p["StartCalendarInterval"] == {"Weekday": 1, "Hour": 9, "Minute": 55}


@pytest.fixture
def installer(tmp_path):
    """install.sh with a fake launchctl, a fake home folder and a copy of the schedule folder on branch main."""
    if sys.platform != "darwin" or not Path("/Users/ryancampbell/Documents/hockey-war").exists():
        pytest.skip("only on Ryan's Mac (paths in the job files)")
    repo, home = tmp_path / "repo", tmp_path / "home"
    shutil.copytree(SCHEDULE, repo / "scripts" / "schedule", ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (home / ".config" / "hockey-war").mkdir(parents=True)
    (home / ".config" / "hockey-war" / "ntfy.json").write_text("{}")
    fake = tmp_path / "launchctl"
    fake.write_text(f'#!/bin/bash\necho "$@" >> "{tmp_path}/calls"\n'
                    f'case "$1 $2" in kickstart*check) cat "{tmp_path}/answer" >> "{home}/Library/Logs/hockey-war/check.log";; esac\n'
                    'exit 0\n')
    fake.chmod(0o755)

    def go(*args, answer="Ready.\n"):
        (tmp_path / "answer").write_text(answer)
        (tmp_path / "calls").write_text("")
        p = subprocess.run(["bash", str(repo / "scripts" / "schedule" / "install.sh"), *args], capture_output=True,
                           text=True, timeout=60, env={**os.environ, "HOME": str(home), "LAUNCHCTL": str(fake),
                                                       "HOCKEY_INSTALL_WAIT": "2"})
        return p.returncode, p.stdout + p.stderr, (tmp_path / "calls").read_text()

    return go, repo, home


def test_installer_good_and_uninstall(installer):
    go, repo, home = installer
    code, text, calls = go()
    assert code == 0, text
    agents = sorted(p.name for p in (home / "Library" / "LaunchAgents").iterdir())
    assert agents == ["com.hockeywar.check.plist", "com.hockeywar.keepawake.plist",
                      "com.hockeywar.stayawake.plist", "com.hockeywar.weekly.plist"]
    assert calls.count("bootstrap") == 4 and "kickstart" in calls and "com.hockeywar.weekly" in calls
    assert not any("kickstart" in c and "weekly" in c for c in calls.splitlines())      # never starts a real refresh
    assert "All set" in text and "launchctl list | grep hockeywar" in text and "click ALLOW" in text
    code, text, calls = go("--uninstall")
    assert code == 0 and calls.count("bootout") == 4 and not list((home / "Library" / "LaunchAgents").iterdir())


def test_installer_refuses_and_explains(installer):
    go, repo, home = installer
    code, text, _ = go(answer="python: can't open file '/x': [Errno 1] Operation not permitted\n")
    assert code == 1 and "Privacy & Security" in text
    code, text, _ = go(answer="Not ready yet: fix the FAIL lines above.\n")
    assert code == 1 and "Monday's run would fail" in text
    code, text, _ = go(answer="")
    assert code == 1 and "didn't finish" in text
    (home / ".config" / "hockey-war" / "ntfy.json").rename(home / "gone.json")
    code, text, calls = go()
    assert code == 1 and "notify.py setup" in text and calls == ""
    git(repo, "switch", "-q", "-c", "auto-run-5")
    code, text, calls = go()
    assert code == 1 and "not main" in text and calls == ""


spec = importlib.util.spec_from_file_location("keep_awake_local", SCHEDULE / "keep_awake_local.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


def test_local_keep_awake_messages_once_at_the_third_failure(tmp_path):
    phone, t0 = [], datetime(2026, 12, 21, 8, 47)
    send = lambda title, msg: phone.append((title, msg)) or ""

    def visit(ok, hour, online=True):
        return K.main(tmp_path, lambda: (ok, "awake already" if ok else "failed: no app"), lambda: online, send,
                      t0 + timedelta(hours=hour))

    assert visit(True, 0) == 0
    assert [visit(False, h) for h in (1, 2)] == [1, 1] and phone == []
    visit(False, 3, online=False)                                     # the Mac is offline: doesn't count either way
    assert phone == []
    visit(False, 4)
    assert len(phone) == 1 and "Yes, get this app back up!" in phone[0][1]
    for h in range(5, 9):
        visit(False, h)
    assert len(phone) == 1                                            # not every hour
    visit(True, 9)
    for h in range(10, 13):
        visit(False, h)
    assert len(phone) == 2                                            # a new outage, a new message
    visit(True, 24 * 9)
    state = json.loads((tmp_path / "keep_awake_state.json").read_text())
    assert state["fails"] == 0 and len(state["runs"]) == 1            # old runs are forgotten
    assert "failure 1 in a row" in (tmp_path / "keep_awake.log").read_text()
