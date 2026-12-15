"""
Push notifications to Ryan's phone for the automatic weekly refresh (Autonomous Run 5).

They go through ntfy (https://ntfy.sh), a free service: whoever knows a "topic" name can read its messages, so the
topic is a long random name that works like a password. It lives only in ~/.config/hockey-war/ntfy.json, never in this
(public) repo and never in a log.

    /opt/anaconda3/envs/hockey/bin/python scripts/notify.py setup    # once: makes the random topic and shows it
    /opt/anaconda3/envs/hockey/bin/python scripts/notify.py show     # shows it again
    /opt/anaconda3/envs/hockey/bin/python scripts/notify.py test     # sends "Test from hockey-war setup"

Standard library only. send() never raises: if ntfy can't be reached, it returns a reason and the caller carries on.
"""
import argparse
import json
import os
import re
import secrets
import string
import sys
import urllib.error
import urllib.request
from pathlib import Path

SERVER = "https://ntfy.sh"
CONFIG = Path.home() / ".config" / "hockey-war" / "ntfy.json"
TOPIC = re.compile(r"hockeywar-[a-z0-9]{20}")
TEST_MESSAGE = "Test from hockey-war setup"
TIMEOUT = 20                 # seconds
MAX_BYTES = 3800             # ntfy turns a message over 4,096 bytes into an attachment, so keep it shorter
PYTHON = "/opt/anaconda3/envs/hockey/bin/python"


# ---------------------------------------------------------------------------
# The topic
# ---------------------------------------------------------------------------
def new_topic():
    """"hockeywar-" + 20 random letters and digits (about 103 bits: nobody can guess it)."""
    return "hockeywar-" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(20))


def setup(path=CONFIG):
    """Create the config file once; an existing one is kept as it is. Returns (topic, created)."""
    path = Path(path)
    if path.exists():
        return read_topic(path), False
    path.parent.mkdir(parents=True, exist_ok=True)
    topic = new_topic()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # readable only by this user
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"topic": topic}, f, indent=1)
    return topic, True


def read_topic(path=CONFIG):
    """The saved topic, or None if there's no usable one."""
    try:
        topic = json.loads(Path(path).read_text(encoding="utf-8")).get("topic", "")
    except (OSError, ValueError, AttributeError):
        return None
    return topic if isinstance(topic, str) and TOPIC.fullmatch(topic) else None


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------
def http_post(url, data, headers):
    """The one network call. Tests pass a fake instead."""
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method="POST"),
                                timeout=TIMEOUT) as r:
        return r.status


def shorten(text):
    """At most MAX_BYTES, cut at the end of a line."""
    if len(text.encode()) <= MAX_BYTES:
        return text
    cut = text.encode()[:MAX_BYTES - 40].decode(errors="ignore")
    return (cut.rsplit("\n", 1)[0] if "\n" in cut else cut) + "\n... (the rest is in the log)"


def send(title, message, high=False, path=CONFIG, post=None):
    """Send one notification. Returns "" if it went out, else a short reason (which never contains the topic)."""
    topic = read_topic(path)
    if topic is None:
        return f"notifications aren't set up (run: {PYTHON} scripts/notify.py setup)"
    headers = {"Title": title.encode("ascii", "replace").decode(),       # HTTP headers are ASCII only
               "Priority": "high" if high else "default", "Content-Type": "text/plain; charset=utf-8"}
    try:
        status = (post or http_post)(f"{SERVER}/{topic}", shorten(message).encode("utf-8"), headers)
    except urllib.error.HTTPError as e:
        return f"ntfy answered with error {e.code}"
    except Exception as e:                               # offline, a timeout, anything: never stop the refresh
        return f"ntfy couldn't be reached ({type(e).__name__})"
    return "" if 200 <= int(status) < 300 else f"ntfy answered with status {status}"


# ---------------------------------------------------------------------------
# The commands
# ---------------------------------------------------------------------------
def how_to_subscribe(topic):
    return (f"Your private topic: {topic}\n\n"
            "On your phone: install the free app \"ntfy\" (App Store or Google Play), tap +, type the topic exactly as\n"
            "above, and tap Subscribe. (Leave \"Use another server\" off.) Allow notifications when it asks.\n"
            "Treat the topic like a password: anyone who has it can read these messages.\n\n"
            f"Then check it: {PYTHON} scripts/notify.py test")


def main(argv=None, path=CONFIG, post=None):
    p = argparse.ArgumentParser(prog="notify.py", description="Phone notifications for the weekly refresh (ntfy).")
    p.add_argument("command", choices=["setup", "show", "test"],
                   help="setup: make the private topic (once). show: show it again. test: send a test message.")
    cmd = p.parse_args(argv).command
    if cmd == "setup":
        topic, created = setup(path)
        if topic is None:
            print(f"{path} exists but holds no usable topic. Don't delete it; ask Claude to look at it.")
            return 1
        print("Made a new private topic.\n" if created else "Already set up (the topic was kept).\n")
        print(how_to_subscribe(topic))
        return 0
    if cmd == "show":
        topic = read_topic(path)
        print(how_to_subscribe(topic) if topic else f"Not set up yet. Run: {PYTHON} scripts/notify.py setup")
        return 0 if topic else 1
    problem = send("Hockey WAR", TEST_MESSAGE, path=path, post=post)
    print(f"Not sent: {problem}." if problem else
          "Sent. It should reach your phone within a few seconds. If it doesn't: check that the topic in the app is\n"
          f"exactly the one from {PYTHON} scripts/notify.py show")
    return 1 if problem else 0


if __name__ == "__main__":
    sys.exit(main())
