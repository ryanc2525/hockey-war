"""scripts/notify.py: phone notifications. Every test uses a fake sender; nothing here reaches ntfy."""
import importlib.util
import json
import stat
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("notify", ROOT / "scripts" / "notify.py")
N = importlib.util.module_from_spec(spec)
spec.loader.exec_module(N)


class Fake:
    def __init__(self, status=200, error=None):
        self.calls, self.status, self.error = [], status, error

    def __call__(self, url, data, headers):
        self.calls.append((url, data.decode(), headers))
        if self.error:
            raise self.error
        return self.status


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "conf" / "ntfy.json"
    N.setup(path)
    return path


def test_setup_makes_a_private_random_topic_once(tmp_path):
    path = tmp_path / "a" / "b" / "ntfy.json"
    topic, created = N.setup(path)
    assert created and N.TOPIC.fullmatch(topic) and len(topic) == len("hockeywar-") + 20
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    before = path.read_bytes()
    assert N.setup(path) == (topic, False) and path.read_bytes() == before       # never overwritten
    assert N.new_topic() != N.new_topic()


def test_send_posts_title_priority_and_text(config):
    f = Fake()
    assert N.send("Weekly refresh", "Games through Dec 20\nRäty moved", post=f, path=config) == ""
    url, text, headers = f.calls[0]
    assert url == f"https://ntfy.sh/{N.read_topic(config)}" and "Räty moved" in text
    assert headers["Title"] == "Weekly refresh" and headers["Priority"] == "default"
    N.send("Failed", "x", high=True, post=f, path=config)
    assert f.calls[1][2]["Priority"] == "high"


@pytest.mark.parametrize("error, words", [
    (urllib.error.URLError("offline"), "couldn't be reached"), (TimeoutError(), "couldn't be reached"),
    (urllib.error.HTTPError("https://ntfy.sh/secret", 429, "busy", {}, None), "error 429")])
def test_send_never_raises_and_never_shows_the_topic(config, error, words):
    reason = N.send("t", "m", post=Fake(error=error), path=config)
    assert words in reason and N.read_topic(config) not in reason


def test_send_without_setup_or_with_a_broken_file(tmp_path):
    f = Fake()
    assert "aren't set up" in N.send("t", "m", post=f, path=tmp_path / "none.json")
    for text in ["not json", "[]", json.dumps({"topic": "../x"}), json.dumps({"topic": 5})]:
        (tmp_path / "bad.json").write_text(text)
        assert "aren't set up" in N.send("t", "m", post=f, path=tmp_path / "bad.json")
    assert f.calls == []


def test_long_messages_are_cut_at_a_line(config):
    f = Fake()
    N.send("t", "\n".join(f"line {i} é" for i in range(2000)), post=f, path=config)
    text = f.calls[0][1]
    assert len(text.encode()) <= N.MAX_BYTES and text.endswith("... (the rest is in the log)")


def test_commands(tmp_path, capsys):
    path, f = tmp_path / "ntfy.json", Fake()
    assert N.main(["show"], path=path) == 1 and N.main(["test"], path=path, post=f) == 1
    assert N.main(["setup"], path=path) == 0
    out = capsys.readouterr().out
    assert N.read_topic(path) in out and "Subscribe" in out
    assert N.main(["test"], path=path, post=f) == 0
    assert f.calls[0][1] == "Test from hockey-war setup"


def test_no_topic_is_in_the_repo():
    """The topic must never be committed: no file git tracks (or would add) contains something shaped like one."""
    import subprocess
    p = subprocess.run(["git", "-C", str(ROOT), "grep", "-lE", "--untracked", "hockeywar-[a-z0-9]{20}"],
                       capture_output=True, text=True)
    assert p.stdout == ""
