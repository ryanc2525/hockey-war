"""
Keep the live site awake from this Mac (Autonomous Run 5). launchd runs this every hour while the Mac is awake
(com.hockeywar.keepawake.plist, installed by install.sh).

Why: GitHub's hourly keep-awake schedule really ran about once a day (9 scheduled runs in the 7 days before Dec 15,
2026). That workflow stays as a backup.

It starts scripts/keep_awake.py (unchanged) and remembers the result in logs/keep_awake_state.json. Ryan's phone gets
ONE message, at the 3rd failure in a row. No internet on the Mac doesn't count as a failure: that says nothing about
the site. Everything goes to logs/keep_awake.log.

It also looks after the weekly refresh once an hour (weekly_auto.py: watch): it sends messages that couldn't be sent, and
tells Ryan about a refresh that died, hangs, or never started on a Monday.
"""
import importlib.util
import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = "https://hockey-almanac.streamlit.app/"
FAILS_BEFORE_MESSAGE = 3
KEEP_DAYS = 8                # how long successful runs are remembered (the weekly message counts 7 days)


def visit():
    """(ok, last line) from scripts/keep_awake.py."""
    try:
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "keep_awake.py")], capture_output=True, text=True,
                           timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"failed: {type(e).__name__}"
    lines = [l for l in (p.stdout + p.stderr).splitlines() if l.strip()]
    return p.returncode == 0, lines[-1][:300] if lines else f"exit code {p.returncode}"


def online():
    """Two well-known sites that aren't Streamlit: if neither answers, the Mac is offline."""
    for host in ("github.com", "www.apple.com"):
        try:
            socket.create_connection((host, 443), timeout=10).close()
            return True
        except OSError:
            continue
    return False


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def phone(title, message, high=True):
    return load_script("notify").send(title, message, high)


def load(path):
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
        return {"fails": int(s["fails"]), "runs": list(s["runs"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"fails": 0, "runs": []}


def main(logs=ROOT / "logs", do_visit=visit, is_online=online, send=phone, now=None):
    now = now or datetime.now()
    logs.mkdir(exist_ok=True)
    path, state = logs / "keep_awake_state.json", load(logs / "keep_awake_state.json")
    ok, line = do_visit()
    note = ""
    if ok:
        state["fails"] = 0
        state["runs"].append(now.isoformat(timespec="seconds"))
    elif not is_online():
        note = " (the Mac is offline, so this doesn't count)"
    else:
        state["fails"] += 1
        note = f" (failure {state['fails']} in a row)"
        if state["fails"] == FAILS_BEFORE_MESSAGE:
            problem = send("Live site isn't waking up",
                           f"Your Mac tried to open the site {FAILS_BEFORE_MESSAGE} hours in a row and it didn't load.\n\n"
                           f"What to do: open {SITE} yourself. If you see \"Yes, get this app back up!\", press it. If it "
                           "shows an error: open share.streamlit.io, sign in, click the three dots next to hockey-almanac, then Reboot.\n"
                           "You won't get this message again until the site has worked once.\n\n"
                           "Log: ~/Documents/hockey-war/logs/keep_awake.log")
            note += f"; phone message not sent: {problem}" if problem else "; phone message sent"
    state["runs"] = [r for r in state["runs"] if now - datetime.fromisoformat(r) <= timedelta(days=KEEP_DAYS)]
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    lines = [line + note]
    if ok or is_online():
        try:
            load_script("weekly_auto").watch(logs, send, now, lines.append)
        except Exception as e:
            lines.append(f"looking after the weekly refresh failed: {type(e).__name__}: {e}")
    with open(logs / "keep_awake.log", "a", encoding="utf-8") as f:
        f.writelines(f"{now:%Y-%m-%d %H:%M} {l}\n" for l in lines)
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
