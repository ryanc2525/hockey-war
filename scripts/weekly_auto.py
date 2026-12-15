"""
The hands-off weekly refresh: `scripts/weekly.py --auto` (Autonomous Run 5). launchd starts it every Monday at 10:00
(scripts/schedule/). By hand, the same command works any day:

    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --auto
    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --auto-check    # only tests the setup

In order:
  1. wait for the internet (the Mac may have just woken up), then message Ryan's phone: started;
  2. weekly.py's usual checks, then the roster step (src/auto_roster.py), then weekly.py's usual steps and tests;
  3. only if every step and every test passed: commit exactly the files the report lists, and push main to GitHub
     (a plain push, never forced);
  4. rebuild the private project website (a failure there is only a warning);
  5. message Ryan's phone: done, or what failed and what to do.

If anything fails, nothing is committed. The unfinished files stay where they are, and their fingerprints are saved in
logs/weekly_auto.json: the next --auto run may build on exactly those files. Any other changed file stops it, because
then somebody is working in the folder. Only the files a weekly refresh is known to write (WEEKLY_FILES) can be committed.

A message that can't be sent is saved in logs/unsent_messages.json. The hourly keep-awake job calls watch(), which sends
it later, and also notices a refresh that died, hangs, or never started on a Monday.

This file only calls weekly.py's functions (W); weekly.py without --auto never loads it.
"""
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import traceback
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE_SCRIPT = ROOT.parent / "hockey-learning" / "build_site.sh"
AUTO_COMMAND = "/opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --auto"
AGAIN = f"open Terminal on your Mac and paste these two lines:\ncd ~/Documents/hockey-war\n{AUTO_COMMAND}"
HELP = ("On your Mac, start a Claude session in the hockey-war folder and say: \"The weekly refresh stopped. Read {LOG} and "
        "tell me what to do.\" Don't change anything first.")            # failure_message fills in {LOG}


def wait_or_again(how_long=""):
    """For problems that usually go away by themselves."""
    return ("Nothing is broken and you don't have to do anything: next Monday's run tries again. If you don't want to wait "
            f"until then, {f'wait {how_long} first, then ' if how_long else ''}{AGAIN}")


WAIT_OR_AGAIN = wait_or_again()
GH = "/opt/homebrew/bin/gh"
NEEDED_HOSTS = ("github.com", "api-web.nhle.com")
MAX_FILE = 95 * 1024 * 1024        # GitHub refuses files over 100 MB

# Everything a weekly refresh writes into the public repo. Any other new or changed file stops the run: nobody looks at
# the list before it's published. (If a notebook ever gets a new public file, add it here.)
DAY = r"\d{4}-\d{2}-\d{2}"
WEEKLY_FILES = re.compile("|".join([
    r"notebooks/(29_weekly_refresh|35_almanac_2026-27|36_forecast_grading|37_goalie_stats)\.ipynb",
    r"app_data/(cards|shot_grid|shot_totals|shot_cells|goal_cells|names|headshots)\.csv",
    r"app_data/(shot_cells|cards_in_progress)\.json",
    rf"app_data/forecast/{DAY}/(players\.csv|teams\.csv|meta\.json)",
    rf"app_data/grading/{DAY}/(summary\.csv|meta\.json)",
    rf"app_data/goalies/{DAY}/(goalies\.csv|meta\.json)",
    r"app_data/simulator/(players|schedule|scoring|real_games|trades|sit_out)\.csv",
    r"app_data/simulator/(settings|scoring)\.json",
    r"app_data/simulator/updated/current/(bonus\.json|meta\.json|draws\.npz|evidence/(real_games|results)\.csv)",
]))


class Interrupted(BaseException):
    """macOS asked the script to quit (a shutdown or restart). Not an Exception, so nothing can swallow it."""


class Stop(Exception):
    """The run can't go on. where, cause and todo go to the phone, in plain words."""

    def __init__(self, where, cause, todo):
        super().__init__(cause)
        self.where, self.cause, self.todo = where, cause, todo


# ---------------------------------------------------------------------------
# 1. The outside world (each one is replaced by a fake in the tests)
# ---------------------------------------------------------------------------
def load_notify():
    spec = importlib.util.spec_from_file_location("notify", Path(__file__).resolve().parent / "notify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def online(hosts=NEEDED_HOSTS):
    for h in hosts:
        try:
            socket.create_connection((h, 443), timeout=10).close()
        except OSError:
            return False
    return True


def roster_step(repo, logs, today):
    """src/auto_roster.py on the real files."""
    sys.path.insert(0, str(repo / "src"))
    try:
        import auto_roster
        return auto_roster.run(repo / "data", logs, today)
    finally:
        sys.path.remove(str(repo / "src"))


def build_site(script=SITE_SCRIPT):
    """Rebuild the private website. Returns "" or a short reason."""
    if not Path(script).exists():
        return f"{script} isn't there"
    try:
        p = subprocess.run(["/bin/bash", str(script)], capture_output=True, text=True, errors="replace", timeout=1800)
    except Exception as e:                                      # never turn a published refresh into a failure
        return type(e).__name__
    if p.returncode != 0:
        last = [l for l in (p.stdout + p.stderr).splitlines() if l.strip()][-1:]
        return (last[0][:200] if last else f"exit code {p.returncode}")
    return ""


# ---------------------------------------------------------------------------
# 2. Commit and push
# ---------------------------------------------------------------------------
def git_run(repo, *args, timeout=600, stdin=None):
    """A git command that can never stop to ask a question (there's nobody at the keyboard). The saved GitHub login
    comes from the macOS keychain, as usual; if that fails, git also tries the gh tool's login."""
    cmd = ["git", "-C", str(repo)]
    if Path(GH).exists():
        cmd += ["-c", f"credential.helper=!{GH} auth git-credential"]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    for k in ("GIT_ASKPASS", "SSH_ASKPASS"):                   # VS Code's own login window, if started from its terminal
        env.pop(k, None)
    try:
        p = subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout, env=env, input=stdin)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)


def changed_files(W, repo):
    """Changed and new files, without Python's caches. Raises Stop if git can't say."""
    paths = W.status_paths(repo)
    if paths is None:
        raise Stop("Commit", "git couldn't list this week's files", HELP)
    return sorted(p for p in paths if not W.is_python_cache(p))


def notebook_code(text):
    """A notebook's cells without their results."""
    return [(c.get("cell_type"), "".join(c.get("source", []))) for c in json.loads(text)["cells"]]


def files_to_commit(W, repo, start_head, written=None):
    """
    This week's files, after the last safety checks. Raises Stop if anything looks different from a normal week.
    written: fingerprints taken right after the last step that writes files; nothing may have changed since (the tests
    take about 10 minutes).
    """
    _, branch = W.git(repo, "branch", "--show-current")
    _, head = W.git(repo, "rev-parse", "HEAD")
    if branch != "main" or head != start_head:
        raise Stop("Commit", "the project folder was switched to another branch or got a new commit while the refresh "
                   "was running", f"In VS Code, click the branch name at the bottom left and pick main. Then {AGAIN}")
    paths = changed_files(W, repo)
    commit = [p for p in paths if WEEKLY_FILES.fullmatch(p)]
    other = [p for p in paths if p not in commit]
    if other:
        raise Stop("Commit", "files that aren't part of the weekly refresh appeared or changed while it was running: "
                   + ", ".join(other[:5]), "If they're yours, move them out of the hockey-war folder, or commit and "
                   f"push only those files (not the app_data/ and notebooks/ ones). Then {AGAIN}")
    gone = [p for p in commit if not (repo / p).exists()]
    if gone:
        raise Stop("Commit", "a file that should only be updated has disappeared: " + ", ".join(gone[:5]),
                   HELP)
    now = fingerprints(W, repo)
    edited = [p for p in commit if written is not None and now.get(p) != written.get(p)]
    for p in commit:
        if p.endswith(".ipynb"):
            code, old = W.git(repo, "show", f"HEAD:{p}")
            if code != 0 or notebook_code(old) != notebook_code((repo / p).read_text(encoding="utf-8")):
                edited.append(p)
    if edited:
        raise Stop("Commit", "somebody edited this week's files while the refresh was running: "
                   + ", ".join(sorted(set(edited))[:5]), "If that was you, undo the edit in VS Code (Source Control > "
                   f"right-click the file > Discard Changes). Then {AGAIN}")
    big = [p for p in commit if (repo / p).stat().st_size > MAX_FILE]
    if big:
        raise Stop("Commit", "a file is too big for GitHub: " + ", ".join(big), HELP)
    return commit


def commit_files(repo, paths, message):
    """Stage exactly these files, check that exactly these are staged, commit. Returns the new commit's short id."""
    names = "".join(p + "\0" for p in paths)
    bad = Stop("Commit", "git couldn't save this week's files as a commit", HELP)
    code, _, err = git_run(repo, "--literal-pathspecs", "add", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=names)
    _, staged, _ = git_run(repo, "diff", "--cached", "--name-only", "--no-renames", "-z")
    exact = code == 0 and sorted(x for x in staged.split("\0") if x) == sorted(paths)
    if exact:
        code, _, err = git_run(repo, "commit", "-q", "-m", message)
        if code == 0:
            return git_run(repo, "rev-parse", "--short", "HEAD")[1].strip()
    git_run(repo, "restore", "--staged", "--", ".")             # back to unstaged; the files themselves stay as they are
    bad.detail = err if exact else f"staged files differ from the list: {staged!r} {err}"
    raise bad


def push(repo, commit, sleep=time.sleep, tries=3):
    """Plain push of main to origin. Network trouble is retried; a rejection is not."""
    for i in range(tries):
        code, out, err = git_run(repo, "push", "origin", "refs/heads/main:refs/heads/main")
        if code == 0:
            return
        text = out + err
        if re.search(r"\[rejected\]|\[remote rejected\]|non-fast-forward|fetch first", text):
            s = Stop("Push", "GitHub has a newer version than this Mac, so it refused the upload. This week's files are "
                     f"committed on your Mac (commit {commit}) but not on GitHub",
                     "In VS Code: Source Control > ... > Pull, then Push. If it mentions a conflict, stop and ask Claude.")
            break
        if re.search(r"Authentication failed|could not read Username|Permission|403|Invalid username", text):
            s = Stop("Push", "GitHub didn't accept this Mac's saved login. This week's files are committed on your Mac "
                     f"(commit {commit}) but not on GitHub", "Open VS Code, press Sync Changes and sign in to GitHub if it "
                     "asks. That sends the commit too.")
            break
        s = Stop("Push", f"the upload to GitHub didn't go through. This week's files are committed on your Mac (commit "
                 f"{commit}) but not on GitHub", "When your internet works, press Sync Changes in VS Code. That sends it.")
        if i + 1 < tries:
            sleep(60)
    s.detail = text
    raise s


# ---------------------------------------------------------------------------
# 3. The recorder weekly.py reports to
# ---------------------------------------------------------------------------
class Auto:
    def __init__(self, out, do_roster, remember=lambda: None):
        self.out, self.do_roster, self.remember = out, do_roster, remember
        self.failed_checks, self.warnings, self.roster_lines, self.new_callups = [], [], [], []
        self.tests = self.keep_awake = ""
        self.failure = None                                     # the Stop to report
        self.started_steps = False                              # the checks passed: from here on, changed files are ours
        self.ran, self.written = [], None
        self.on_step, self.prints = (lambda: None), (lambda: None)

    def before_steps(self, will_run):
        """The roster step, only when notebook 29 is going to run (its forecast must use the same files)."""
        self.out("Automatic run: no question.")
        self.started_steps = True
        if "29" not in will_run:
            self.out("[roster] skipped (notebook 29 already finished this week)")
            return True
        self.out("[roster] This week's games, then roster changes and the sit-out list ...")
        t0, buf = time.time(), io.StringIO()
        try:
            with redirect_stdout(buf):
                res = self.do_roster()
        except Exception as e:
            self.failure = roster_failure(e)
            self.out.log_only(buf.getvalue() + traceback.format_exc())
            self.out(f"  roster FAILED  {(time.time() - t0) / 60:.1f} min")
            self.out(f"    {self.failure.cause}")
            self.out(f"    What to do: {self.failure.todo}")
            self.out("\nStopped at the roster step. Nothing after it ran.")
            return False
        self.out.log_only(buf.getvalue())
        self.roster_lines, self.new_callups = res.lines(), [f"{c['name']} ({c['team']})" for c in res.new_callups]
        self.warnings += res.warnings
        self.out(f"  roster OK  {(time.time() - t0) / 60:.1f} min")
        for line in self.roster_lines or ["No roster changes."]:
            self.out("    " + line)
        if res.callups:
            self.out(f"    On no NHL roster in our files (call-ups, not in the forecast): "
                     + ", ".join(f"{c['name']} ({c['team']})" for c in res.callups))
        for w in res.warnings:
            self.out("    WARNING: " + w)
        self.out("    Copies of both files from before: " + ", ".join(f"logs/{p.name}" for p in res.backups))
        self.out()
        return True

    def report_lines(self, lines):
        """weekly.py's report without its "Next: in VS Code ..." steps: here the script commits."""
        cut = next((i for i, l in enumerate(lines) if l.startswith("Next: ")), len(lines))
        return lines[:cut]

    def record(self, step, ok, lines, warnings, run):
        self.on_step()
        self.remember()                                         # so a power cut after this step leaves nothing unexplained
        self.ran.append(step.key)
        if step.kind in ("notebook", "names"):
            self.written = self.prints()
        self.warnings += warnings
        if step.kind == "tests":
            self.tests = lines[0] if lines else ""
        if step.kind == "report" and lines:
            m = re.search(r"last 7 days: (\d+) runs", lines[0])
            self.keep_awake = m.group(1) if m else "unknown"
        if not ok and self.failure is None:
            self.failure = step_failure(step, lines, run)


def roster_failure(e):
    kind = type(e).__name__                                     # by name: the module is loaded only when it runs
    if kind == "NeedsRyan":
        many = "a player needs" if len(e.problems) == 1 else f"{len(e.problems)} players need"
        return Stop("Roster changes", f"{many} a decision from you, and nothing was changed",
                    "\n\n".join(f"{p.name} (player id {p.playerId}) {p.why}.\n{p.todo}" for p in e.problems)
                    + f"\n\nThen {AGAIN}\n\nNot sure? {HELP}")
    if kind == "NotReady":
        return Stop("Roster changes", "a recent game isn't final at the NHL yet, or its boxscore is missing",
                    wait_or_again("a few hours"))
    return Stop("Roster changes", f"an unexpected error ({kind}: {str(e)[:150]})", HELP)


def step_failure(step, lines, run):
    """weekly.py's long explanation (in the log) as one plain line and one thing to do."""
    text = "\n".join(lines)
    where = step.title
    if step.kind == "tests":
        return Stop(where, "some of the automatic checks failed, so nothing was published", HELP)
    if "did NOT save this week's forecast" in text:
        return Stop(where, "a player is on a different team than your files say", HELP)
    if "isn't final yet" in text:
        return Stop(where, "a recent game isn't final at the NHL yet, or its boxscore is missing", wait_or_again("a few hours"))
    if "needs every game's play-by-play" in text:
        return Stop(where, "the NHL hasn't posted the details of every game yet", wait_or_again("an hour"))
    if "A download failed" in text:
        return Stop(where, "a download failed (the internet dropped, or the NHL's site didn't answer)",
                    wait_or_again("a few minutes"))
    if "A cell ran for more than" in text:
        return Stop(where, "one part ran for over an hour and was stopped (usually a stuck download)", WAIT_OR_AGAIN)
    if run is not None and run.error_kind == "setup" and str(run.error).startswith("AssertionError"):
        return Stop(where, "it was interrupted (the Mac was shut down or restarted?)", WAIT_OR_AGAIN)
    if "stopped unexpectedly" in text:
        return Stop(where, "it stopped halfway (the Mac ran out of memory, or went to sleep)", WAIT_OR_AGAIN)
    line = (run.error_line or run.error) if run is not None else (lines[0] if lines else "")
    return Stop(where, f"an unexpected error ({str(line).strip().splitlines()[0][:150] if str(line).strip() else 'see the log'})",
                HELP)


def checks_failure(checks, leftovers_changed):
    """The first failed check in plain words, with one thing to do (weekly.py's own fix texts name its by-hand command)."""
    c = checks[0]
    where = "Checks before starting"
    detail = f": {c.detail}" if c.detail else ""
    if "git status didn't work" in c.detail or "no origin/main" in c.detail:
        return Stop(where, "git didn't work in the project folder", HELP)
    if c.name.startswith("No uncommitted changes"):
        if leftovers_changed or "app_data/" in c.detail or "notebooks/" in c.detail:
            return Stop(where, "there are changed files from a refresh that didn't finish, or a notebook somebody edited"
                        + detail, "Don't commit, push or discard them. " + HELP)
        return Stop(where, "files you were working on aren't on GitHub yet" + detail,
                    f"Commit and push them in VS Code (or ask Claude). Then {AGAIN}")
    if c.name == "On branch main":
        return Stop(where, f"the project folder isn't on the main branch ({c.detail})",
                    f"In VS Code, click the branch name at the bottom left and pick main. Then {AGAIN}")
    if c.name == "Up to date with GitHub":
        if "reach GitHub" in c.detail:
            return Stop(where, "GitHub couldn't be reached", wait_or_again("a few minutes"))
        if "split" in c.detail:
            return Stop(where, "this Mac and GitHub each have commits the other one doesn't",
                        "Don't run it again yet. On your Mac, start a Claude session in the hockey-war folder and say: \"My "
                        "main and GitHub's main have split. Help me bring them together.\"")
        if "GitHub has" in c.detail:
            return Stop(where, "GitHub has changes that this Mac doesn't have yet",
                        f"In VS Code: Source Control > ... > Pull. Then {AGAIN}")
        return Stop(where, "this Mac has a commit that isn't on GitHub yet", f"In VS Code, press Sync Changes. Then {AGAIN}")
    if c.name == "Jupyter is closed":
        return Stop(where, "a notebook is still open on your Mac", "Close every notebook tab in VS Code, and quit Jupyter if "
                    f"it's open. Then {AGAIN}")
    return Stop(where, f"it was started with the wrong Python{detail}", AGAIN[0].upper() + AGAIN[1:])


# ---------------------------------------------------------------------------
# 4. What carries over to the next run
# ---------------------------------------------------------------------------
def fingerprints(W, repo):
    """{path: sha256} of the changed files under app_data/ and notebooks/."""
    out = {}
    for p in W.status_paths(repo) or []:
        if W.in_commit_folders(p) and (repo / p).is_file():
            out[p] = hashlib.sha256((repo / p).read_bytes()).hexdigest()
    return out


def read_memory(path):
    try:
        m = json.loads(Path(path).read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def monday(day):
    d = date.fromisoformat(day)
    return d - timedelta(days=d.weekday())


def unfinished(W, repo):
    """What a failed run leaves for the next one: only files a refresh writes, never somebody's own new file."""
    return {p: h for p, h in fingerprints(W, repo).items() if WEEKLY_FILES.fullmatch(p)}


def starting_state(W, repo, memory, weekly_state, today):
    """
    What weekly.py should consider done. Normally a fresh week, whatever was run by hand before. If the last automatic
    run failed and its files are exactly as it left them: allowed to build on them, skipping finished steps only if it
    was this same week (Monday to Sunday). Returns (state, leftovers were changed by somebody).
    """
    fresh = {"started": today, "attempted": False, "done": {}}
    changed = [p for p in (W.status_paths(repo) or []) if not W.is_python_cache(p) and W.in_commit_folders(p)]
    left = memory.get("leftovers") or {}
    if not changed or not left:
        return fresh, False
    if fingerprints(W, repo) != left:
        return fresh, True
    if monday(memory.get("started", "2000-01-03")) == monday(today) and weekly_state.get("started") == memory.get("started"):
        return {**weekly_state, "attempted": True}, False
    return {**fresh, "attempted": True}, False


# ---------------------------------------------------------------------------
# 5. The messages
# ---------------------------------------------------------------------------
def detroit_line(W, repo):
    import csv
    newest = W.newest_forecast(repo)
    try:
        with open(repo / "app_data" / "forecast" / newest / "teams.csv", encoding="utf-8") as f:
            d = next(r for r in csv.DictReader(f) if r["team"] == "DET")
        return f"Detroit: {float(d['points']):.1f} projected points, {float(d['playoff_pct']):.1f}% playoff chance."
    except (OSError, StopIteration, KeyError, ValueError, TypeError):
        return "Detroit: the numbers couldn't be read (see the live site)."


def local_keep_awake(repo, now=None):
    """Runs of this Mac's own keep-awake job in the last 7 days (scripts/schedule/keep_awake_local.py), or None."""
    now = now or datetime.now()
    try:
        runs = json.loads((repo / "logs" / "keep_awake_state.json").read_text(encoding="utf-8"))["runs"]
        return sum(1 for r in runs if now - datetime.fromisoformat(r) <= timedelta(days=7))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def success_message(W, repo, auto, commit, n_files, site_problem):
    lines = ["One thing to check: compare the roster change below with the news." if auto.roster_lines
             else "All good, nothing you need to do.", "",
             f"Games through {W.newest_forecast(repo)}.", detroit_line(W, repo), "Tests: all passed.",
             f"Sent to GitHub: {n_files} files (commit {commit}). The live site updates in a few minutes." if commit
             else "Nothing new to send to GitHub.",
             f"Project website rebuilt: {'no' if site_problem else 'yes'}."]
    mac = local_keep_awake(repo)
    lines.append("Visits that kept the live site awake, last 7 days: " + (f"{mac} from this Mac, " if mac is not None else "")
                 + f"{auto.keep_awake or 'unknown'} from GitHub.")
    if auto.roster_lines:
        lines += ["", "Changed automatically:", *(f"- {l}" for l in auto.roster_lines)]
    notes = list(auto.warnings)
    if auto.new_callups:
        notes.append("New call-ups who aren't in the forecast: " + ", ".join(auto.new_callups) + ". Nothing to do.")
    if site_problem:
        notes.append(f"The project website wasn't rebuilt ({site_problem}). The refresh itself is fine. To try again, "
                     "double-click open_site.command in the hockey-learning folder.")
    notes.append("Long injuries and suspensions aren't noticed automatically. If somebody will be out for long, ask Claude to "
                 "add the player to the sit-out list.")
    lines += ["", "Good to know:", *(f"- {n}" for n in notes)]
    return "\n".join(lines)


def failure_message(stop, roster_lines, log_name, published=False):
    lines = [f"Where: {stop.where}", f"What happened: {stop.cause}.",
             "This week's numbers did reach GitHub, so the live site is fine." if published
             else "The live site still shows last week's numbers.", "", f"What to do: {stop.todo}"]
    if stop.where not in ("Push", "Checks before starting", "Before starting") and not published:
        lines += ["", "VS Code will show changed files. Leave them: don't commit or discard them. The next run uses them."]
    if roster_lines:
        lines += ["", "Already changed in your files (kept):", *(f"- {l}" for l in roster_lines)]
    return "\n".join(lines + ["", f"Log: ~/Documents/hockey-war/{log_name}"]).replace("{LOG}", log_name)


# ---------------------------------------------------------------------------
# 6. The run
# ---------------------------------------------------------------------------
def wait_until_online(is_online, sleep, minutes=10):
    for i in range(minutes * 4 + 1):
        if is_online():
            return True
        sleep(15)
    return False


def other_refresh():
    """Is weekly.py already running in a terminal? (Two at once would write the same files.)"""
    try:
        rows = subprocess.run(["/bin/ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    for row in rows.splitlines():
        pid, _, command = row.strip().partition(" ")
        words = command.split()
        if words and "python" in words[0].lower() and int(pid) != os.getpid() \
                and any(w.endswith("scripts/weekly.py") or w == "weekly.py" for w in words[1:3]) \
                and not {"--plan", "--auto-check"} & set(words):
            return True
    return False


def keep_message(logs, title, message, high):
    """Save a message that couldn't be sent; watch() sends it later."""
    path = logs / "unsent_messages.json"
    try:
        waiting = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        waiting = []
    waiting.append({"title": title, "message": message, "high": high, "when": f"{datetime.now():%a %b %d, %H:%M}"})
    write_json(path, waiting[-10:])


def write_json(path, value):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def is_running(logs):
    """Does an automatic refresh hold the lock right now?"""
    try:
        with open(logs / "weekly_auto.lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True


def watch(logs, send, now=None, log=print):
    """
    Called every hour by keep_awake_local.py when the Mac is online. Covers what the refresh can't report itself:
    messages that couldn't be sent, a refresh that died (a power cut) or hangs, and a Monday without any refresh.
    Each one is reported once.
    """
    now = now or datetime.now()
    path = logs / "weekly_auto.json"

    waiting_path = logs / "unsent_messages.json"
    try:
        waiting = json.loads(waiting_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        waiting = []
    while waiting:
        m = waiting[0]
        problem = send(m["title"], f"(From {m['when']}. It couldn't be sent then.)\n\n{m['message']}", m["high"])
        if problem:
            log(f"an earlier message still can't be sent: {problem}")
            return
        waiting.pop(0)
        write_json(waiting_path, waiting)

    def once(key, value, title, message):
        memory = read_memory(path)
        if memory.get(key) != value and not send(title, message, True):
            write_json(path, {**read_memory(path), key: value})
            log(f"phone message sent: {title}")

    memory = read_memory(path)
    began, running = memory.get("running"), is_running(logs)
    if began and not running:
        once("told_died", began, "Weekly refresh STOPPED",
             f"What happened: the refresh that started at {began[11:16]} on {began[:10]} ended without finishing (a power cut or "
             "a restart?).\n\n"
             f"What to do: {WAIT_OR_AGAIN}\n\nLog: ~/Documents/hockey-war/logs/weekly_{began[:10]}.log")
    elif began and now - datetime.fromisoformat(began) > timedelta(hours=3):
        once("told_slow", began, "Weekly refresh is taking too long",
             f"What happened: it started at {began[11:16]} and is still running after 3 hours. It usually takes 25 to 40 "
             "minutes.\n\nWhat to do: restart the Mac, then " + AGAIN)

    due = datetime.combine(now.date() - timedelta(days=now.weekday()), datetime.min.time()).replace(hour=12)
    if now < due:
        due -= timedelta(days=7)
    known = [d for d in (memory.get("last_run"), memory.get("installed")) if d]
    if known and max(known) < due.date().isoformat() and not running:
        once("told_missed", due.date().isoformat(), "Weekly refresh didn't run",
             "What happened: there was no automatic refresh this week. The Mac was probably off or asleep on Monday at "
             f"10:00.\n\nWhat to do: {AGAIN}")


def main(W, args, jupyter_check=None, expected_python=None, python=None, gh=None, caffeinate=None, steps=None,
         send=None, is_online=online, do_roster=None, site=None, sleep=time.sleep):
    """send(title, message, high) -> "" or a reason. The keyword arguments after `steps` are fakes in the tests; with
    --repo (tests only) they must all be given, so a test can never message, download or rebuild for real."""
    if args.from_step:
        print("--auto always decides for itself where to start: use --from without --auto.")
        return 2
    repo = Path(args.repo).resolve() if args.repo else ROOT
    if repo != ROOT and None in (send, do_roster, site):
        print("--auto works only on the real project folder.")
        return 2
    logs, today = repo / "logs", W.today_iso()
    send = send or load_notify().send
    if args.auto_check:
        return setup_check(W, repo, send, site_script=SITE_SCRIPT)
    do_roster = do_roster or (lambda: roster_step(repo, logs, today))
    site = site or build_site
    logs.mkdir(parents=True, exist_ok=True)
    lock = open(logs / "weekly_auto.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("An automatic refresh is already running. Wait for its message.")
        return 2

    out = W.Out(logs / f"weekly_{today}.log")
    log_name = f"logs/weekly_{today}.log"
    memory_path = logs / "weekly_auto.json"
    auto = Auto(out, do_roster, lambda: W.save_state(
        memory_path, {**read_memory(memory_path), "leftovers": unfinished(W, repo)}))
    W.save_state(memory_path, {**read_memory(memory_path), "last_run": date.today().isoformat(),
                               "running": datetime.now().isoformat(timespec="seconds")})
    commit, published = "", False

    def tell(title, message, high=False):
        problem = send(title, message, high)
        if problem:
            sleep(5)
            problem = send(title, message, high)
        out.log_only(f"--- phone message: {title} ---\n{message}\n--- end ---")
        if problem:
            out(f"Note: the phone message \"{title}\" wasn't sent: {problem}.")
            if title != "Weekly refresh started":
                keep_message(logs, title, message, high)
                out("It's saved, and the hourly keep-awake job will send it.")

    def stopped(signum, frame):
        raise Interrupted

    old_handler = signal.getsignal(signal.SIGTERM)
    auto.on_step = lambda: signal.signal(signal.SIGTERM, stopped)   # again after each step: notebooks reset it
    auto.on_step()
    auto.prints = lambda: fingerprints(W, repo)

    code = 1
    try:
        if repo == ROOT and other_refresh():
            raise Stop("Before starting", "weekly.py is already running in a terminal", "Let it finish, or close that "
                       f"terminal. Then {AGAIN}")
        if not wait_until_online(is_online, sleep):
            raise Stop("Before starting", "no internet connection for 10 minutes", WAIT_OR_AGAIN)
        tell("Weekly refresh started", "Usually done in 25 to 40 minutes. You'll get another message either way. Please "
             "leave the Mac open and don't work in the hockey-war folder until then.")
        state_path = logs / "weekly_state.json"
        memory = read_memory(memory_path)
        state, edited = starting_state(W, repo, memory, W.load_state(state_path, today), today)
        start_head = W.git(repo, "rev-parse", "HEAD")[1]
        W.save_state(memory_path, {**memory, "started": state["started"], "leftovers": memory.get("leftovers") or {}})
        all_steps = steps or W.STEPS
        nb_dir = Path(args.notebook_dir).resolve() if args.notebook_dir else repo / "notebooks"
        ran = W._run(args, repo, nb_dir, all_steps, [s.key for s in all_steps], today, W.evidence_for(today), logs,
                     state_path, state, out, None, jupyter_check, expected_python, python, gh, caffeinate, auto=auto)
        if auto.failed_checks:
            raise checks_failure(auto.failed_checks, edited)
        if auto.failure:
            raise auto.failure
        if ran != 0:
            raise Stop("Report", "git is set to publish a private file from data/ (the STOP box in the log)",
                       "Don't commit or push anything. " + HELP)
        if "29" in auto.ran and W.newest_forecast(repo) != W.evidence_for(today):
            raise Stop("Notebook 29", f"it ran without an error, but there's no new public forecast for {W.evidence_for(today)}",
                       HELP)
        paths = files_to_commit(W, repo, start_head, auto.written)
        if paths:
            message = W.commit_message(paths, today, W.newest_forecast(repo) or W.evidence_for(today))
            commit = commit_files(repo, paths, message)
            out(f"Committed {len(paths)} files: {commit} {message}")
            push(repo, commit, sleep)
            published = True
            out("Pushed main to GitHub.")
        else:
            out("Nothing changed, so there was nothing to commit.")
        try:
            site_problem = site()
        except Exception as e:
            site_problem = type(e).__name__
        out("Project website rebuilt." if not site_problem else f"WARNING: the project website wasn't rebuilt: {site_problem}")
        tell("Weekly refresh done", success_message(W, repo, auto, commit, len(paths), site_problem))
        code = 0
    except Stop as s:
        out()
        out(f"STOPPED at: {s.where}. {s.cause}.")
        out("This was an automatic run, so ignore any command suggested above.")
        out("What to do: " + s.todo.replace("{LOG}", log_name))
        if getattr(s, "detail", ""):
            out.log_only(str(s.detail))
        tell("Weekly refresh STOPPED", failure_message(s, auto.roster_lines, log_name, published), high=True)
    except Interrupted:
        out("STOPPED from outside (a shutdown or restart?).")
        if published:
            s = Stop("After the upload", "the Mac was shut down or restarted before the refresh could finish", "Nothing.")
        elif commit:
            s = Stop("Push", f"the Mac was shut down or restarted during the upload to GitHub (commit {commit})",
                     "Open VS Code and press Sync Changes. That sends it if it wasn't sent yet.")
        else:
            s = Stop("The refresh itself", "it was interrupted (the Mac was shut down or restarted?)", WAIT_OR_AGAIN)
        tell("Weekly refresh STOPPED", failure_message(s, auto.roster_lines, log_name, published), high=True)
    except BaseException as e:                                  # a bug in this script, Ctrl+C: still tell Ryan
        out.log_only(traceback.format_exc())
        out(f"STOPPED by an unexpected error: {type(e).__name__}: {e}")
        s = Stop("The refresh itself", f"an unexpected error ({type(e).__name__}: {str(e)[:150]})",
                 HELP)
        tell("Weekly refresh STOPPED", failure_message(s, auto.roster_lines, log_name, published), high=True)
    finally:
        # Until the checks have passed, this run has touched nothing: keep the older fingerprints, so a file of yours is
        # never taken for one of ours.
        m = read_memory(memory_path)
        m.pop("running", None)
        if auto.started_steps:
            m["leftovers"] = {} if code == 0 else unfinished(W, repo)
        W.save_state(memory_path, m)
        signal.signal(signal.SIGTERM, old_handler or signal.SIG_DFL)
        out.close()
        lock.close()
    return code


# ---------------------------------------------------------------------------
# 7. --auto-check: can the scheduled run work on this Mac?
# ---------------------------------------------------------------------------
def setup_check(W, repo, send, site_script=SITE_SCRIPT):
    """Runs no notebook, changes no project file, commits nothing. Meant to be started by launchd (install.sh does it),
    because launchd needs its own permission to read the Documents folder."""
    results = []

    def check(name, problem, fix, needed=True):
        results.append((name, problem, fix, needed))
        print(f"  {'PASS' if not problem else 'FAIL' if needed else 'NOTE (Monday still works)'}  {name}"
              + (f": {problem}" if problem else ""), flush=True)
        if problem:
            print(f"        To do: {fix}.", flush=True)

    print("Checking that the Monday refresh can run on this Mac:", flush=True)
    problem = ""
    try:
        (repo / "data" / "trades_2026-27.csv").read_bytes()
        (repo / "logs").mkdir(exist_ok=True)
        (repo / "logs" / "auto_check.txt").write_text(datetime.now().isoformat(timespec="seconds") + "\n")
    except OSError as e:
        problem = f"{type(e).__name__}: {e}"
    check("Can read and write the project folder", problem,
          "System Settings > Privacy & Security > Files and Folders: allow Python to use the Documents folder")
    _, branch = W.git(repo, "branch", "--show-current")
    check("The project is on branch main", "" if branch == "main" else f"it's on {branch or 'an unknown branch'}",
          "In a terminal: git switch main")
    code, _, err = git_run(repo, "push", "--dry-run", "origin", "refs/heads/main:refs/heads/main", timeout=120)
    behind = code != 0 and re.search(r"\[rejected\]|non-fast-forward|fetch first", err)
    check("Can sign in to GitHub (nothing was sent)",
          "" if code == 0 else "signed in, but GitHub has newer commits than this Mac" if behind
          else (err.strip().splitlines() or ["no answer"])[0][:150],
          "In a terminal: cd ~/Documents/hockey-war && git pull" if behind
          else "Open VS Code, press Sync Changes and sign in to GitHub")
    try:
        W.run_gh(["auth", "status"])
        problem = ""
    except Exception as e:
        problem = str(e)[:150]
    check("The gh tool works (it counts keep-awake visits)", problem, "In a terminal: gh auth login", needed=False)
    check("The project website's build script is there", "" if Path(site_script).exists() else f"{site_script} is missing",
          "Ask Claude to check the hockey-learning folder", needed=False)
    bad = [(n, p, f) for n, p, f, needed in results if p and needed]
    notes = "".join(f"\n\nNot urgent: {n}: {p}. To do: {f}." for n, p, f, needed in results if p and not needed)
    if bad:
        text = "\n".join(f"- {n}: {p}\n  To do: {f}." for n, p, f in bad) + "\nThen, in Terminal: bash ~/Documents/hockey-war/scripts/schedule/install.sh" + notes
        note = send("Setup check: something to fix", text, True)
    else:
        note = send("Setup check passed", "The weekly refresh is ready: it runs by itself every Monday at 10:00. You'll get "
                    "a message when it starts and when it's done." + notes, False)
    check("Can message your phone", note, f"In Terminal: {AUTO_COMMAND.split()[0]} "
          "~/Documents/hockey-war/scripts/notify.py setup, then subscribe in the ntfy app")
    if not bad and not note:                                    # from now on, watch() knows Mondays should have a refresh
        path = repo / "logs" / "weekly_auto.json"
        write_json(path, {**read_memory(path), "installed": date.today().isoformat()})
    print("Ready." if not bad and not note else "Not ready yet: fix the FAIL lines above.", flush=True)
    return 0 if not bad and not note else 1
