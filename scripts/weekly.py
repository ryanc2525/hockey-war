"""
The weekly refresh in one command (Autonomous Run 3).

    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py            # the real thing
    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --plan     # checks + the steps, runs nothing
    /opt/anaconda3/envs/hockey/bin/python scripts/weekly.py --from 36  # start again at a given step

What it does, in order:
  1. Checks first (stops with a plain-English fix if one fails): on branch main, no uncommitted changes, main equal
     to GitHub's main, Jupyter closed, the hockey Python running.
  2. Asks once whether data/sit_out_2026-27.csv and data/trades_2026-27.csv are up to date.
  3. Runs the weekly routine: notebook 29, notebook 35, the names.csv refresh, notebook 36, notebook 37. Each
     notebook runs top to bottom in its own folder and is saved with its new outputs, as if you ran it in Jupyter.
  4. Runs the tests (pytest -m "not local").
  5. Reports: keep-awake's runs in the last 7 days, the exact files to commit and a suggested commit message.

What it never does: git add, commit or push; delete anything; change a notebook that failed (the partly run copy
goes to logs/ instead). Everything it prints is also saved in logs/weekly_<date>.log (logs/ is gitignored).

Rerunning is safe: finished steps are remembered for the week (logs/weekly_state.json, for 5 days after the first
try), so the same command starts where it stopped. --from STEP starts at that step and reruns everything after it.

Test-only options (add-only): --repo, --notebook-dir, --no-fetch, --yes; and main(...)'s keyword arguments.

--auto (Autonomous Run 5) is the Monday 10:00 version: no question, an automatic roster step before notebook 29, and,
only if everything passed, a commit and a push, with messages to Ryan's phone. It lives in scripts/weekly_auto.py and
calls this file's functions. --auto-check tests that setup without running anything. Without those two flags, nothing
in this file behaves differently.
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import textwrap
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
HOCKEY_PYTHON = "/opt/anaconda3/envs/hockey/bin/python"
COMMAND = f"{HOCKEY_PYTHON} scripts/weekly.py"
GITHUB_REPO = "ryanc2525/hockey-war"
JUPYTER_MESSAGE = "Close Jupyter (File > Shut Down) first: an open old copy can overwrite a notebook"
QUESTION = ("Did you update data/sit_out_2026-27.csv and data/trades_2026-27.csv for this week's news? (y/n) ")
CELL_TIMEOUT = 3600          # seconds per notebook cell (the slowest cells download for a few minutes)
STARTUP_TIMEOUT = 120        # seconds for the notebook kernel to start
KEEP_AWAKE_MIN = 100         # fewer keep-awake runs than this in 7 days = warning (hourly would be about 168)
COMMIT_FOLDERS = ("app_data/", "notebooks/")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


# ---------------------------------------------------------------------------
# The steps
# ---------------------------------------------------------------------------
@dataclass
class Step:
    key: str                 # what --from takes
    title: str
    kind: str                # "notebook", "names", "tests", "report"
    notebook: str = ""       # file name in notebooks/
    takes: str = ""          # rough time, for the progress line
    keep: tuple = ()         # patterns of the lines worth showing from the notebook's own printout


STEPS = [
    Step("29", "Notebook 29: weekly forecast refresh", "notebook", "29_weekly_refresh.ipynb", "about 5 to 10 minutes",
         (r"^Today \d", r"^Sitting out", r"26-27\.csv\s+(downloaded|skipped|FAILED)", r"^WARNING", r"^1\. Every day",
          r"^4a\.", r"^Updated [\d,]+ players", r"^Saved the entry", r"^Not saved", r"^Saved the update cache",
          r"^(An entry|The update cache|The public snapshot) .*already exists", r"^Saved the public snapshot", r"^Public simulator bundle", r"^Wrote headshots",
          r"^- (This run used|Detroit now|Teams:)")),
    Step("35", "Notebook 35: Almanac 2026-27 cards and shot maps", "notebook", "35_almanac_2026-27.ipynb",
         "about 5 to 15 minutes; it downloads NHL EDGE data",
         (r"^2026-27 through", r"^Check 1 passed", r"^Cross-check", r"^app_data/", r"^Nothing under data/ is tracked",
          r"^WARNING")),
    Step("names", "names.csv refresh (NHL name spellings)", "names", "", "a few seconds"),
    Step("36", "Notebook 36: forecast grading", "notebook", "36_forecast_grading.ipynb", "about 1 minute",
         (r"^Results through", r"already exists; nothing was written", r"^Public:", r"^Newest published report card")),
    Step("37", "Notebook 37: goalie stats and GSAx", "notebook", "37_goalie_stats.ipynb", "about 1 to 2 minutes",
         (r"^Stats through", r"Pearson r =", r"^PUBLISH GSAx", r"^Wrote", r"^Not written")),
    Step("tests", "Tests (the ones GitHub runs, plus the private ones)", "tests", "", "about 10 minutes"),
    Step("report", "Report: keep-awake and the files to commit", "report", "", "a few seconds"),
]
STEP_KEYS = [s.key for s in STEPS]
REMEMBERED = {"notebook", "names"}            # steps a rerun skips once they finished this week
WEEK_DAYS = 5                                 # a rerun within this many days of the first try continues that week
WRAP = 110                                    # screen width for the script's own messages


# ---------------------------------------------------------------------------
# Printing to the screen and the log at once
# ---------------------------------------------------------------------------
class Out:
    def __init__(self, log_path=None):
        self.log_path = Path(log_path) if log_path else None
        self.f = None
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.f = open(self.log_path, "a", encoding="utf-8")
            self.f.write(f"\n===== {datetime.now().isoformat(timespec='seconds')} =====\n")

    def __call__(self, text="", screen=True):
        if screen:
            print(text, flush=True)
        if self.f:
            self.f.write(text + "\n")
            self.f.flush()

    def log_only(self, text):
        self(text, screen=False)

    def close(self):
        if self.f:
            self.f.close()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def git(repo, *args, timeout=60, strip=True):
    """Run a read-only git command; returns (exit code, output)."""
    try:
        p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout)
        text = p.stdout + p.stderr
        return p.returncode, text.strip() if strip else text
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def today_iso():
    """Today, or HOCKEY_TODAY (tests only, the same switch notebook 29 uses)."""
    return os.environ.get("HOCKEY_TODAY") or date.today().isoformat()


def evidence_for(today):
    """Notebook 29's evidence date: yesterday."""
    return (date.fromisoformat(today) - timedelta(days=1)).isoformat()


def minutes(seconds):
    return f"{seconds / 60:.1f} min"


def wrap(text, first="", rest=None):
    """The script's own long messages, wrapped for a terminal (notebook lines and tables are never wrapped)."""
    return textwrap.wrap(text, WRAP, initial_indent=first, subsequent_indent=first if rest is None else rest,
                         break_long_words=False, break_on_hyphens=False) or [first]


def status_paths(repo):
    """Changed and untracked files (gitignored ones left out), as repo-relative paths."""
    code, out = git(repo, "status", "--porcelain=v1", "-uall", "-z", strip=False)   # the leading space matters
    if code != 0:
        return None
    paths, items, i = [], out.split("\0"), 0
    while i < len(items):
        item = items[i]
        if len(item) > 3:
            paths.append(item[3:])
            if "R" in item[:2] or "C" in item[:2]:     # a rename or copy: the old path follows
                i += 1
        i += 1
    return paths


def in_commit_folders(path):
    return path.startswith(COMMIT_FOLDERS)


def is_python_cache(path):
    """Python's own cache files (__pycache__/, *.pyc): never part of the project, so never an uncommitted change."""
    return path.endswith(".pyc") or "__pycache__" in path.split("/")


def is_flagged_data(path):
    return path.startswith("data/") and path != "data/README.md"


# ---------------------------------------------------------------------------
# 1. Checks before anything runs
# ---------------------------------------------------------------------------
@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    fix: str = ""


def find_jupyter():
    """Running Jupyter servers and notebook kernels: [(kind, description)], kind "server" or "kernel"."""
    found, me = [], os.getpid()
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit() or int(parts[0]) == me:
            continue
        cmd = parts[1]
        if re.search(r"jupyter[-_ ]?(lab|notebook|server)\b|jupyterlab|jupyter_server|notebook\.app", cmd):
            found.append(("server", f"process {parts[0]}: {cmd[:90]}"))
        elif "ipykernel_launcher" in cmd or "ipykernel.kernelapp" in cmd:
            found.append(("kernel", f"process {parts[0]}: {cmd[:90]}"))
    exe = shutil.which("jupyter")
    if exe:
        try:
            listing = subprocess.run([exe, "server", "list", "--json"], capture_output=True, text=True, timeout=20)
            for line in listing.stdout.splitlines():
                if line.strip().startswith("{"):
                    info = json.loads(line)
                    url = info.get("url", "a Jupyter server")
                    # A Jupyter that wasn't shut down cleanly leaves its file behind, and its old process number can
                    # be reused by another program; so only a server whose port actually answers counts.
                    if port_open(info.get("hostname") or "localhost", info.get("port")) and \
                            not any(url in d for _, d in found):
                        found.append(("server", f"jupyter server list: {url}"))
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    return found


def port_open(host, port):
    import socket
    try:
        with socket.create_connection((host, int(port)), timeout=1):
            return True
    except (OSError, TypeError, ValueError):
        return False


def preflight(repo, fetch=True, resuming=False, jupyter_check=find_jupyter, python=None,
              expected_python=HOCKEY_PYTHON):
    """Every check before the run. Nothing here changes a file (git fetch only updates what git knows about GitHub)."""
    checks = []
    code, branch = git(repo, "branch", "--show-current")
    checks.append(Check("On branch main", code == 0 and branch == "main",
                        f"you're on {branch or 'no branch'}" if branch != "main" else "",
                        "Switch to main: click the branch name at the bottom left of VS Code and pick main "
                        "(or type: git switch main). Then run this again."))

    paths = status_paths(repo)
    if paths is None:
        checks.append(Check("No uncommitted changes", False, "git status didn't work here",
                            f"Run this from the hockey-war folder: cd ~/Documents/hockey-war, then {COMMAND}"))
    else:
        paths = [p for p in paths if not is_python_cache(p)]
        blocking = [p for p in paths if not (resuming and in_commit_folders(p))]
        allowed = len(paths) - len(blocking)
        name = "No uncommitted changes" + (" (outside app_data/ and notebooks/; this is a rerun)" if resuming else "")
        detail = ""
        if blocking:
            detail = f"{len(blocking)} changed file(s): " + ", ".join(blocking[:8]) + (" ..." if len(blocking) > 8 else "")
        elif allowed:
            detail = f"{allowed} file(s) changed by this week's earlier run (kept)"
        checks.append(Check(name, not blocking, detail,
                            "If these are app_data/ or notebooks/ files from an earlier run of this script that "
                            f"stopped, don't commit them: start again at the step that stopped, e.g. {COMMAND} "
                            "--from 29. If they're last week's refresh, commit and push it first. Anything else: "
                            "commit it, or ask for help if you don't know what it is (VS Code's Discard Changes "
                            "can't be undone)."))

    fetch_note = ""
    if fetch:
        code, out = git(repo, "fetch", "--quiet", "origin", timeout=120)
        if code != 0:
            checks.append(Check("Up to date with GitHub", False, "couldn't reach GitHub: " + out.splitlines()[-1][:120]
                                if out else "couldn't reach GitHub",
                                "Check your internet connection (the refresh needs it too), then run this again."))
            fetch = None
    else:
        fetch_note = " (not fetched: compared with what git last saw)"
    if fetch is not None:
        code, out = git(repo, "rev-list", "--left-right", "--count", "main...origin/main")
        if code != 0:
            checks.append(Check("Up to date with GitHub", False, "no origin/main to compare with",
                                "This folder isn't connected to GitHub as expected. Run this from ~/Documents/hockey-war."))
        else:
            ahead, behind = (int(x) for x in out.split())
            _, head = git(repo, "rev-parse", "--short", "main")
            if ahead == 0 and behind == 0:
                checks.append(Check("Up to date with GitHub", True, f"main = origin/main ({head}){fetch_note}"))
            elif behind and not ahead:
                checks.append(Check("Up to date with GitHub", False, f"GitHub has {behind} commit(s) you don't",
                                    "Get them first: in VS Code, Source Control > ... > Pull (or type: git pull). "
                                    "Then run this again."))
            elif ahead and not behind:
                checks.append(Check("Up to date with GitHub", False, f"you have {ahead} commit(s) GitHub doesn't",
                                    "Push them first (VS Code's Sync Changes button, or type: git push), so last "
                                    "week's refresh is live. Then run this again."))
            else:
                checks.append(Check("Up to date with GitHub", False,
                                    f"main and GitHub's main have split ({ahead} here, {behind} there)",
                                    "Don't run the refresh yet: ask for help to bring the two together."))

    running = (jupyter_check or find_jupyter)()
    servers = [d for kind, d in running if kind == "server"]
    kernels = [d for kind, d in running if kind == "kernel"]
    if servers:
        checks.append(Check("Jupyter is closed", False, "; ".join(servers[:3]),
                            JUPYTER_MESSAGE + ". (If a notebook stays open there, saving it later would erase this "
                            "week's new results.) Then run this again."))
    elif kernels:
        checks.append(Check("Jupyter is closed", False, "a notebook kernel is running: " + "; ".join(kernels[:3]),
                            "A notebook is open somewhere. Close every notebook tab in VS Code (that shuts its "
                            "Python down); in Jupyter use File > Shut Down. If a notebook stays open, saving it later "
                            "would erase this week's new results. Then run this again."))
    else:
        checks.append(Check("Jupyter is closed", True))

    python = python or sys.executable
    same = Path(python).resolve() == Path(expected_python).resolve()
    checks.append(Check("Running the hockey Python", same, "" if same else f"this is {python}",
                        f"Start it with the hockey Python: {COMMAND}"))
    return checks


def show_checks(out, checks):
    out("Checks before anything runs")
    for c in checks:
        out(f"  {'PASS' if c.ok else 'FAIL'}  {c.name}" + (f": {c.detail}" if c.detail else ""))
        if not c.ok and c.fix:
            for line in wrap("What to do: " + c.fix, "        ", "                    "):
                out(line)


# ---------------------------------------------------------------------------
# 2. The question
# ---------------------------------------------------------------------------
CHECKLIST = f"""
OK, nothing ran. Update these two files first (both are in data/, private; open them in VS Code):

  1. data/sit_out_2026-27.csv: everyone who will miss a long stretch (long-term injury, suspension, holdout,
     unsigned). Columns: playerId,name,reason,since. Take out players who are back.
  2. data/trades_2026-27.csv: every trade and waiver claim since last week, one row per player who moved.
     Columns: trade_id,date,playerId,name,from_team,to_team,note
       trade_id: T<next number> for a trade (everyone in one trade shares it), W<next number> for a waiver claim.
       date: the player's FIRST GAME with the new team (not the day of the trade).
     Example: W6,2026-12-05,8478402,Some Player,MIN,WSH,"waiver claim Dec 3; date = first game with WSH"

Where to look: the NHL's transactions and injury news (nhl.com/news) and the teams' injury reports.
A playerId is the number at the end of the player's nhl.com page address (nhl.com/player/...-8478402).
If notebook 29 later says a player is on a different team and it's not a real move you want modeled, you can
list the player in data/drift_ack_2026-27.csv instead (playerId,name,note).

Then run this again: {COMMAND}
"""


def ask(input_fn, out):
    """True = go ahead, False = stop (checklist shown), None = no answer possible, "unclear" = 3 unclear answers."""
    out("(If nothing changed this week, the two files are up to date: answer y.)")
    for _ in range(3):
        try:
            answer = input_fn(QUESTION)
        except EOFError:
            return None
        out.log_only(QUESTION + str(answer))
        a = str(answer).strip().lower()
        if a in ("y", "yes"):
            return True
        if a in ("n", "no"):
            return False
        out("Please type y or n.")
    return "unclear"


# ---------------------------------------------------------------------------
# 3. Running a notebook
# ---------------------------------------------------------------------------
@dataclass
class NotebookRun:
    ok: bool                 # every cell ran without an error
    text: str                # everything the cells printed (and the error, if any)
    error: str               # "" or the error's text
    error_kind: str          # "", "cell", "timeout", "kernel", "setup"
    merged: dict             # the notebook's own JSON with the new outputs
    error_line: str = ""     # the error's name and message only ("RuntimeError: ..."), never the cell's code


def _plain(output):
    """A cell output as nbformat would write it: transient fields dropped, text split into lines, keys sorted."""
    from nbformat.v4.rwbase import split_lines
    import nbformat
    out = json.loads(json.dumps(output))
    out.pop("transient", None)
    nb = nbformat.from_dict({"cells": [{"cell_type": "code", "source": "", "outputs": [out]}]})
    split_lines(nb)
    return json.loads(json.dumps(nb["cells"][0]["outputs"][0], sort_keys=True))


def merge_outputs(raw, executed):
    """The notebook's own JSON (raw), with only each code cell's outputs and execution count taken from the run.
    Metadata, kernelspec, language_info, cell ids (or their absence) and sources stay exactly as they were."""
    cells = executed["cells"]
    if len(cells) != len(raw["cells"]):
        raise RuntimeError("the notebook's cells changed while it ran")
    merged = json.loads(json.dumps(raw))
    for mine, ran in zip(merged["cells"], cells):
        src = ran["source"] if isinstance(ran["source"], str) else "".join(ran["source"])
        own = mine["source"] if isinstance(mine["source"], str) else "".join(mine["source"])
        if src != own or mine["cell_type"] != ran["cell_type"]:
            raise RuntimeError("the notebook's cells changed while it ran")
        if mine["cell_type"] == "code":
            mine["outputs"] = [_plain(o) for o in ran.get("outputs", [])]
            mine["execution_count"] = ran.get("execution_count")
    return merged


def notebook_json(nb_dict):
    """Jupyter's own file format (checked: the project's notebooks round-trip byte for byte)."""
    return json.dumps(nb_dict, indent=1, ensure_ascii=False) + "\n"


def printed_text(nb):
    """Everything the cells printed, in order (streams and errors; tables shown with display() left out)."""
    parts = []
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        for o in cell.get("outputs", []):
            if o.get("output_type") == "stream":
                t = o.get("text", "")
                parts.append(t if isinstance(t, str) else "".join(t))
            elif o.get("output_type") == "error":
                parts.append(ANSI.sub("", "\n".join(o.get("traceback", []))) + "\n")
    return "".join(parts)


def execute_notebook(path, cwd=None, timeout=CELL_TIMEOUT, kernel_stderr=None):
    """Run a notebook top to bottom (like Restart & Run All) in its own folder with the python3 kernel.
    Returns a NotebookRun; never writes a file. The kernel's own messages (not the cells' output) go to
    kernel_stderr (the log) instead of the screen."""
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        import nbformat
        from nbclient import NotebookClient
        from nbclient.exceptions import CellExecutionError, CellTimeoutError, DeadKernelError
    except ImportError as e:
        return NotebookRun(False, "", f"nbclient isn't installed in this Python ({e})", "setup", raw)
    nb = nbformat.reads(json.dumps(raw), as_version=4)  # a copy, lines joined the way the kernel client expects
    for cell in nb.cells:                               # a clean start, so old outputs can't be mistaken for new
        if cell.cell_type == "code":
            cell.outputs, cell.execution_count = [], None
    client = NotebookClient(nb, timeout=timeout, startup_timeout=STARTUP_TIMEOUT, kernel_name="python3",
                            record_timing=False, coalesce_streams=True,     # one stream per cell, like Jupyter saves
                            resources={"metadata": {"path": str(cwd or path.parent)}})
    error, kind, line = "", "", ""
    try:
        client.execute(stderr=kernel_stderr if kernel_stderr is not None else subprocess.DEVNULL)
    except CellTimeoutError as e:
        error, kind = str(e), "timeout"
    except DeadKernelError as e:
        error, kind = str(e), "kernel"
    except CellExecutionError as e:
        error, kind, line = ANSI.sub("", str(e)), "cell", f"{e.ename}: {e.evalue}"
    except Exception as e:                              # the kernel didn't start, and the like
        error, kind = "".join(traceback.format_exception_only(type(e), e)).strip(), "setup"
        line = error
    text = printed_text(nb)
    return NotebookRun(not error, text, error, kind, merge_outputs(raw, nb), line)


def write_atomic(target, text, scratch_dir):
    """Write to a scratch file first, then one rename, so a notebook is never left half written."""
    scratch_dir.mkdir(parents=True, exist_ok=True)
    tmp = scratch_dir / (Path(target).name + ".partial")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)


# ---------------------------------------------------------------------------
# 4. Reading a step's result: key lines, warnings, failures in plain English
# ---------------------------------------------------------------------------
def key_lines(step, text):
    pats = [re.compile(p) for p in step.keep]
    lines = [line.rstrip() for line in text.splitlines() if any(p.search(line.strip()) for p in pats)]
    return [l if len(l) <= 150 else l[:146] + " ..." for l in lines]          # the log keeps the whole line


def drift_block(text):
    """Notebook 29's list 4a (the blocking roster changes): the heading and its table lines."""
    lines, grab = [], False
    for line in text.splitlines():
        if line.startswith("4a."):
            grab = True
            lines.append(line.rstrip())
            continue
        if grab:
            if line.startswith(("4b.", "    Acknowledged")) or not line.strip():
                break
            lines.append(line.rstrip())
    return lines


def drift_players(table_lines):
    """[(playerId, name, team_now, roster_team, first_game)] from list 4a's printed table."""
    rows = []
    for line in table_lines[1:]:
        t = line.split()
        if len(t) >= 5 and t[0].isdigit() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", t[-1]):
            rows.append((t[0], " ".join(t[1:-3]), t[-3], t[-2], t[-1]))
    return rows


def next_ids(trades_csv):
    """The next free trade and waiver ids in data/trades_2026-27.csv, e.g. ("T10", "W6")."""
    nums = {"T": 0, "W": 0}
    try:
        for line in Path(trades_csv).read_text(encoding="utf-8").splitlines()[1:]:
            m = re.match(r"([TW])(\d+),", line)
            if m:
                nums[m.group(1)] = max(nums[m.group(1)], int(m.group(2)))
    except OSError:
        pass
    return f"T{nums['T'] + 1}", f"W{nums['W'] + 1}"


def judge(step, run, repo, log_name="logs/weekly_<date>.log"):
    """(ok, warnings, explanation lines, show_key_lines) for a notebook step."""
    warnings, text = [], run.text
    if "WARNING: at least one MoneyPuck file" in text or "WARNING: refresh the MoneyPuck files" in text:
        warnings.append("MoneyPuck's files didn't update this week (the old ones were kept). The run goes on and "
                        "there's nothing to do; if this shows two weeks in a row, ask for help.")
    if re.search(r"PUBLISH GSAx: False", text):
        warnings.append("Our goalie GSAx didn't match MoneyPuck's closely enough this week, so the goalie stats were "
                        "published without GSAx (the page says so). The run goes on; nothing to do.")

    resume = [f"Then run the same command again: {COMMAND}",
              f"(it skips the steps that already finished and starts at {step.key}. To redo a step that already "
              f"finished: {COMMAND} --from <step>)"]
    ask_help = ["Running it again won't fix this by itself. Don't change anything; ask for help and share the log",
                f"({log_name}). After the fix, run the same command again: {COMMAND}"]

    if step.key == "29":
        blocked = "THE SAVE IS BLOCKED" in text
        not_saved = [l for l in text.splitlines() if l.startswith("Not saved") and "already exists" not in l]
        if blocked or not_saved:
            table = drift_block(text)
            players = drift_players(table)
            t_id, w_id = next_ids(repo / "data" / "trades_2026-27.csv")
            lines = ["Notebook 29 did NOT save this week's forecast: some players are playing for a different team than",
                     "your files say (notebook 29's list 4a). Nothing after notebook 29 ran, and notebook 29 itself",
                     "was left as it was."]
            if table:
                lines += ["", *("    " + l for l in table)]
            if not_saved and not table:
                lines += ["", *("    " + l for l in not_saved)]
            lines += ["", "For each player above, do ONE of these (both files are in data/; open them in VS Code):",
                      "  a) A real trade or waiver claim: add a row to data/trades_2026-27.csv",
                      "       trade_id,date,playerId,name,from_team,to_team,note",
                      f"     trade_id = {t_id} for a new trade (everyone in it shares the id), {w_id} for a waiver claim;",
                      "     date = the player's first game with the new team."]
            if players:
                pid, name, now, was, first = players[0]
                lines.append(f"     For example: {w_id},{first},{pid},{name},{was},{now},\"waiver claim; date = "
                             f"first game with {now}\"")
            lines += ["  b) Not a move you want modeled (a data mix-up, a short loan): add a row to "
                      "data/drift_ack_2026-27.csv",
                      "       playerId,name,note",
                      "", *resume]
            return False, warnings, lines, False

    if run.ok:
        return True, warnings, [], True

    # Only the error's own name and message decide the cause: the full error text also holds the failing cell's code
    # (notebook 29's checks cell contains the words "days not complete yet"), and the printout can hold an earlier,
    # harmless download message.
    err = run.error_line
    if "days not complete yet" in err or "final games without a boxscore" in err:
        return False, warnings, [
            "A game from last night isn't final yet, or the NHL hasn't posted its boxscore. Nothing was saved.",
            f"Wait a few hours, then run the same command again: {COMMAND}"], True
    if "run notebook 35 first" in err:
        return False, warnings, [
            "Notebook 37 needs every game's play-by-play, and some are missing (the NHL may not have posted a late",
            f"game yet). Wait an hour, then run: {COMMAND} --from 35",
            "(that reruns 35, names, 36 and 37, about 20 minutes)"], True
    if re.search(r"URLError|ConnectionError|ConnectTimeout|ReadTimeout|Max retries|Name or service not known|"
                 r"nodename nor servname|Temporary failure in name resolution|Network is unreachable|HTTP Error 5\d\d",
                 err):
        return False, warnings, ["The error, last lines:", *("    " + l for l in last_lines(run.error, 8)), "",
                                 "A download failed: the internet connection dropped, or the NHL's site didn't answer.",
                                 "Nothing is broken; check your connection and wait a few minutes.", *resume], True
    if run.error_kind == "timeout":
        return False, warnings, [f"A cell ran for more than {CELL_TIMEOUT // 60} minutes and was stopped (usually a "
                                 "download that hung).", *resume], True
    if run.error_kind == "kernel":
        return False, warnings, ["The notebook's Python stopped unexpectedly (out of memory, or the Mac went to sleep).",
                                 "Close other big programs.", *resume], True
    if run.error_kind == "setup":
        return False, warnings, ["The notebook couldn't start: " + run.error,
                                 "Don't install anything yourself.", *ask_help], True
    return False, warnings, ["Something unexpected went wrong. The last 30 lines of the real error:", "",
                             *("    " + l for l in last_lines(run.error or text, 30)), "",
                             "Nothing after this step ran. The notebook itself was left as it was; the partly run copy",
                             "is in logs/ (open it to see every output).", *ask_help], True


def last_lines(text, n):
    lines = [l.rstrip() for l in ANSI.sub("", text).splitlines() if l.strip()]
    return lines[-n:]


# ---------------------------------------------------------------------------
# 5. The non-notebook steps
# ---------------------------------------------------------------------------
@contextmanager
def working_dir(path):
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def run_names(repo):
    """RUN_LOG.md section 3's command, as a Python call (run from the repo folder, exactly as written there)."""
    before = names_count(repo / "app_data" / "names.csv")
    src = str(repo / "src")
    mods = ("public_names", "public_headshots")
    saved = {m: sys.modules.pop(m) for m in mods if m in sys.modules}     # import this repo's own copies
    sys.path.insert(0, src)
    try:
        with working_dir(repo):
            import public_names as PN, public_headshots as PH
            PN.export_names(PH.page_players('app_data'), PN.profile_dirs(Path('.')), 'app_data/names.csv')
    finally:
        sys.path.remove(src)
        for m in mods:
            sys.modules.pop(m, None)
        sys.modules.update(saved)
    after = names_count(repo / "app_data" / "names.csv")
    return [f"app_data/names.csv: {after:,} players ({after - before:+,} since before this step)"]


def names_count(path):
    try:
        return max(0, len(Path(path).read_text(encoding="utf-8").splitlines()) - 1)
    except OSError:
        return 0


def run_tests(repo):
    """(ok, summary lines, full output)."""
    cmd = [sys.executable, "-m", "pytest", "-m", "not local", "-q", "-p", "no:cacheprovider"]
    try:
        p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=3 * 3600)
        full = p.stdout + p.stderr
        ok = p.returncode == 0
    except subprocess.TimeoutExpired as e:
        full, ok = str(e), False
    lines = [l for l in full.splitlines() if re.search(r"\d+ (passed|failed|errors?)\b|no tests ran", l)]
    summary = [lines[-1].strip("= ")] if lines else last_lines(full, 3)
    failed = [l for l in full.splitlines() if l.startswith(("FAILED", "ERROR"))][:20]
    return ok, summary + failed, full


def run_gh(args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else "gh failed")
    return p.stdout


def keep_awake_report(gh=None, now=None):
    """Lines about keep-awake's runs in the last 7 days (read-only gh)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    args = ["run", "list", "-R", GITHUB_REPO, "--workflow", "keep_awake.yml", "--limit", "400",
            "--created", f">={since:%Y-%m-%d}", "--json", "createdAt,event,status,conclusion"]
    try:
        runs = json.loads((gh or run_gh)(args))
    except Exception as e:
        return [f"Couldn't ask GitHub about keep-awake ({str(e)[:100]}). Check by hand: the repo's Actions tab > "
                "keep-awake."]
    recent = [r for r in runs if datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) >= since]
    sched = [r for r in recent if r.get("event") == "schedule"]
    good = [r for r in recent if r.get("conclusion") == "success"]
    lines = [f"Keep-awake, last 7 days: {len(recent)} runs ({len(sched)} on schedule, {len(good)} succeeded; "
             "hourly would be about 168)."]
    if len(recent) < KEEP_AWAKE_MIN:
        lines += wrap(f"WARNING: fewer than {KEEP_AWAKE_MIN}. If the hourly schedule was merged less than 7 days "
                      "ago, a low count is expected: check again next week. Otherwise open the repo's Actions tab > "
                      "keep-awake: if it says the workflow is disabled, click Enable. (GitHub skips scheduled runs "
                      "when it's busy, and turns schedules off after 60 days without a commit.)", "  ")
    bad = [r for r in recent if r.get("status", "completed") == "completed" and r.get("conclusion") != "success"]
    if bad:
        lines.append(f"  {len(bad)} run(s) didn't succeed: open them on the Actions tab to see why.")
    return lines


def commit_report(repo, today, evidence, tests_ok=True):
    """(lines, flagged) : the files to commit, warnings about data/, the suggested message. The "Next:" steps show
    only when nothing is flagged and the tests passed."""
    paths = status_paths(repo) or []
    commit = sorted(p for p in paths if in_commit_folders(p) and not p.endswith(".partial"))
    flagged = sorted(p for p in paths if is_flagged_data(p))
    code, tracked = git(repo, "ls-files", "data")
    flagged += sorted(p for p in tracked.splitlines() if code == 0 and is_flagged_data(p) and p not in flagged)
    other = sorted(p for p in paths if p not in commit and not is_flagged_data(p))
    lines = []
    if flagged:
        lines += ["", "!" * 78,
                  "!!  STOP: git is set to include a file from data/, which must stay private:",
                  *(f"!!    {p}" for p in flagged),
                  "!!  Don't commit anything this week until that's fixed: ask for help.",
                  "!" * 78]
    lines += ["", f"Files to commit ({len(commit)}):" if commit else "Nothing to commit under app_data/ or notebooks/."]
    lines += [f"  {p}" for p in commit]
    if other:
        lines += ["", "Changed but NOT part of the weekly commit (leave these unstaged; ask if you don't know what they are):",
                  *(f"  {p}" for p in other)]
    if commit and not flagged and tests_ok:
        lines += ["", "Suggested commit message:", "  " + commit_message(commit, today, newest_forecast(repo) or evidence),
                  "", "Next: in VS Code's Source Control panel, stage exactly the files listed above, paste the message,",
                  "and commit. Then push (the Sync Changes button, or: git push) and open the repo's Actions tab on",
                  "GitHub: the \"tests\" run for your push should turn green. The live site updates itself a few",
                  "minutes after the push."]
    elif commit:
        lines += ["", "Don't commit yet: fix what's marked above first (ask for help if you're unsure)."]
    return lines, flagged


def newest_forecast(repo):
    d = repo / "app_data" / "forecast"
    dates = sorted(p.name for p in d.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name)) \
        if d.exists() else []
    return dates[-1] if dates else None


def commit_message(paths, today, evidence):
    parts = []
    has = lambda *prefixes: any(p.startswith(prefixes) for p in paths)
    if has("app_data/forecast/", "app_data/simulator/"):
        parts.append("forecast")
    if has("app_data/cards", "app_data/shot_", "app_data/goal_cells"):
        parts.append("Almanac")
    if has("app_data/names.csv"):
        parts.append("names")
    if has("app_data/headshots.csv"):
        parts.append("headshots")
    if has("app_data/grading/"):
        parts.append("grading")
    if has("app_data/goalies/"):
        parts.append("goalie stats")
    if not parts:
        parts.append("notebook outputs")
    return f"Weekly refresh {today} (games through {evidence}): {', '.join(parts)}"


# ---------------------------------------------------------------------------
# 6. Keeping the Mac awake (macOS caffeinate)
# ---------------------------------------------------------------------------
def start_caffeinate():
    """Start `caffeinate -i -w <this pid>`: the Mac can't idle-sleep until this script ends. Returns a message."""
    exe = shutil.which("caffeinate") if platform.system() == "Darwin" else None
    if not exe:
        return ("Note: caffeinate isn't available here, so keep the computer awake yourself while this runs "
                "(plugged in, lid open).")
    try:
        subprocess.Popen([exe, "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        return f"Note: caffeinate didn't start ({e}), so keep the Mac awake yourself while this runs (lid open)."
    return "Keeping the Mac awake until this finishes (caffeinate). Keep the lid open."


# ---------------------------------------------------------------------------
# 7. The run
# ---------------------------------------------------------------------------
def load_state(path, today):
    """This week's state: the run started less than WEEK_DAYS days ago (a run stopped on Monday and rerun on
    Tuesday is still the same week). Otherwise a fresh week."""
    try:
        s = json.loads(Path(path).read_text(encoding="utf-8"))
        age = (date.fromisoformat(today) - date.fromisoformat(s["started"])).days
        if 0 <= age < WEEK_DAYS:
            return s
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"started": today, "attempted": False, "done": {}}


def save_state(path, state):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".partial")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="weekly.py", description="The weekly refresh in one command: checks, notebooks 29, 35, the names.csv "
        "refresh, 36, 37, the tests, then the list of files to commit. Never commits or pushes (only --auto, the "
        "Monday schedule's version, does). By hand you only need --plan and --from; --repo, --notebook-dir, "
        "--no-fetch and --yes are for the tests.")
    p.add_argument("--plan", action="store_true", help="show the checks and the steps, run nothing")
    p.add_argument("--from", dest="from_step", choices=STEP_KEYS, metavar="STEP",
                   help="start at this step and rerun everything after it: " + ", ".join(STEP_KEYS))
    p.add_argument("--auto", action="store_true", help="the scheduled version: no question, logs clear roster moves, "
                   "commits and pushes if everything passes, and messages your phone")
    p.add_argument("--auto-check", action="store_true", help="check that --auto can work on this Mac (runs no notebook, "
                   "commits nothing) and message your phone")
    p.add_argument("--yes", action="store_true", help="tests only: skip the question")
    p.add_argument("--repo", help="tests only: another git folder laid out like this one")
    p.add_argument("--notebook-dir", help="tests only: take the notebooks from this folder")
    p.add_argument("--no-fetch", action="store_true", help="tests only: don't ask GitHub (compare with what git last saw)")
    return p.parse_args(argv)


def _auto_module():
    """scripts/weekly_auto.py, loaded only for --auto and --auto-check."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("weekly_auto", Path(__file__).resolve().parent / "weekly_auto.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None, *, input_fn=input, jupyter_check=None, expected_python=HOCKEY_PYTHON, python=None, gh=None,
         caffeinate=start_caffeinate, steps=None, auto_hooks=None):
    args = parse_args(argv)
    if (args.auto or args.auto_check) and not args.plan:
        return _auto_module().main(SimpleNamespace(**globals()), args,
                                   jupyter_check=jupyter_check, expected_python=expected_python, python=python, gh=gh,
                                   caffeinate=caffeinate, steps=steps or STEPS, **(auto_hooks or {}))
    repo = Path(args.repo).resolve() if args.repo else ROOT
    nb_dir = Path(args.notebook_dir).resolve() if args.notebook_dir else repo / "notebooks"
    steps = steps or STEPS
    keys = [s.key for s in steps]
    today = today_iso()
    evidence = evidence_for(today)
    logs = repo / "logs"
    state_path = logs / "weekly_state.json"
    state = load_state(state_path, today)
    out = Out(None if args.plan else logs / f"weekly_{today}.log")
    try:
        return _run(args, repo, nb_dir, steps, keys, today, evidence, logs, state_path, state, out, input_fn,
                    jupyter_check, expected_python, python, gh, caffeinate)
    finally:
        out.close()


def _run(args, repo, nb_dir, steps, keys, today, evidence, logs, state_path, state, out, input_fn, jupyter_check,
         expected_python, python, gh, caffeinate, auto=None):
    """auto: None, or weekly_auto's recorder (--auto): it is told each result, replaces the question and runs the
    roster step. With None, everything is exactly as before."""
    if args.from_step and args.from_step not in keys:
        out(f"--from {args.from_step}: no such step here. Steps: {', '.join(keys)}")
        return 2
    weekday = date.fromisoformat(today).strftime("%a")
    out(f"Weekly refresh, {weekday} {today} (games through {evidence})" + ("  [PLAN: nothing will run]" if args.plan else ""))
    if not args.plan:
        out(f"Log: {out.log_path.relative_to(repo) if out.log_path.is_relative_to(repo) else out.log_path}")
        out(caffeinate())
    out()

    resuming = bool(state.get("attempted"))      # an earlier try this week (not --from alone: that could be last week's)
    checks = preflight(repo, fetch=not args.no_fetch, resuming=resuming, jupyter_check=jupyter_check,
                       python=python, expected_python=expected_python)
    show_checks(out, checks)
    failed_checks = [c for c in checks if not c.ok]
    if auto is not None:
        auto.failed_checks = failed_checks
    out()

    start = keys.index(args.from_step) if args.from_step else 0
    plan = []
    for i, s in enumerate(steps):
        if i < start:
            plan.append((s, "skipped (before --from)"))
        elif not args.from_step and s.kind in REMEMBERED and s.key in state["done"]:
            when = datetime.fromisoformat(state["done"][s.key]["finished"]).strftime("%a %H:%M")
            plan.append((s, f"skipped (finished earlier this week, {when})"))
        else:
            plan.append((s, "will run"))

    if args.plan:
        out("The question it will ask first:")
        out("  " + QUESTION.strip())
        out()
        out("The steps:")
        for i, (s, what) in enumerate(plan, 1):
            out(f"  {i}. [{s.key}] {s.title} ({s.takes}): {what}")
        out()
        out("Nothing was run (--plan). " + ("Fix the FAIL items above before the real run." if failed_checks
                                           else f"Ready: {COMMAND}"))
        return 0

    if failed_checks:
        out("Stopped before running anything: fix the item(s) marked FAIL above (each says what to do), then run "
            "this again.")
        return 2

    if auto is not None:
        if not auto.before_steps([s.key for s, what in plan if what == "will run"]):
            return 1
    elif args.yes:
        out("Question skipped (--yes).")
    else:
        answer = ask(input_fn, out)
        if answer is None:
            out("No answer: this needs you at the keyboard. Run it in a terminal and type y or n.")
            return 2
        if answer == "unclear":
            out("No clear answer, so nothing ran. Run it again and type y or n.")
            return 2
        if not answer:
            out(CHECKLIST.rstrip())
            return 0
    out()
    state["attempted"] = True                    # from here on, a rerun this week continues this one
    save_state(state_path, state)
    log_name = str(out.log_path.relative_to(repo)) if out.log_path.is_relative_to(repo) else str(out.log_path)

    results = []
    run_failed = False
    flagged = []
    for i, (s, what) in enumerate(plan, 1):
        if what != "will run":
            out(f"[{i}/{len(plan)}] {s.key:<6} {what}")
            results.append((s.key, what.split(" ")[0], 0.0))
            continue
        out(f"[{i}/{len(plan)}] {s.title} ({s.takes}) ...")
        t0 = time.time()
        ok, lines, warnings, run = True, [], [], None
        if s.kind == "notebook":
            path = nb_dir / s.notebook
            if not path.exists():
                ok, lines = False, [f"Notebook not found: {path}"]
            else:
                run = execute_notebook(path, cwd=path.parent, kernel_stderr=out.f)
                out.log_only(f"--- everything {s.notebook} printed ---\n{run.text}--- end ---")
                if run.error:
                    out.log_only(f"--- error ---\n{run.error}\n--- end ---")
                ok, warnings, explain, show = judge(s, run, repo, log_name)
                lines = key_lines(s, run.text) if show else []
                if ok:
                    write_atomic(path, notebook_json(run.merged), logs)
                else:
                    copy = logs / f"weekly_{today}_{s.key}_failed.ipynb"
                    write_atomic(copy, notebook_json(run.merged), logs)
                    lines += ([""] if lines else []) + \
                        [f"(This run's copy of the notebook, with every output: "
                         f"{copy.relative_to(repo) if copy.is_relative_to(repo) else copy})", ""] + explain
        elif s.kind == "names":
            try:
                lines = run_names(repo)
            except Exception as e:
                ok = False
                lines = ["The names.csv refresh failed. The last lines of the real error:",
                         *("    " + l for l in last_lines(traceback.format_exc(), 30)),
                         "names.csv was left as it was (it's written to a temporary file first).",
                         "Running it again won't fix this by itself. Don't change anything; ask for help and share "
                         "the log", f"({log_name}). After the fix, run the same command again: {COMMAND}"]
                out.log_only(traceback.format_exc())
        elif s.kind == "tests":
            ok, lines, full = run_tests(repo)
            out.log_only(f"--- pytest output ---\n{full}\n--- end ---")
            if not ok:
                lines += ["Some tests failed: don't commit this week's files yet. Ask for help and share the log",
                          f"({log_name}, it has the full test output). After the fix: {COMMAND} --from tests"]
        elif s.kind == "report":
            lines = keep_awake_report(gh=gh)
            more, flagged = commit_report(repo, today, evidence, tests_ok=not run_failed)
            lines += more if auto is None else auto.report_lines(more)
        if auto is not None:
            auto.record(s, ok, lines, warnings, run)
        secs = time.time() - t0
        out(f"  {s.key:<6} {'OK' if ok else 'FAILED'}  {minutes(secs)}")
        for line in lines:
            out("    " + line if line else "")
        for w in warnings:
            for line in wrap("WARNING: " + w, "    ", "             "):
                out(line)
        results.append((s.key, "OK" if ok else "FAILED", secs))
        if ok and s.kind in REMEMBERED:
            state["done"][s.key] = {"finished": datetime.now().isoformat(timespec="seconds"), "minutes": round(secs / 60, 1)}
            save_state(state_path, state)
        if not ok and s.kind == "tests":
            run_failed = True                  # the report still runs, so the list of files is there
        elif not ok:
            out()
            out(f"Stopped at step {s.key}. Nothing after it ran.")
            return 1
        out()

    out("Summary: " + ", ".join(f"{k} {st}" + (f" ({minutes(sec)})" if st in ("OK", "FAILED") else "")
                                for k, st, sec in results))
    if run_failed:
        out("Finished, but the tests failed: don't commit yet.")
        return 1
    if flagged:
        out("Finished, but see the STOP box above: don't commit yet.")
        return 1
    if auto is not None:
        out("Every step finished and passed.")
        return 0
    out("Finished. Nothing was committed or pushed: that's yours to do (see above).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
