"""
src/auto_roster.py: the automatic roster step. Everything here works on temporary files with made-up players; the
real data/trades_2026-27.csv and sit_out_2026-27.csv are never opened for writing, and nothing is downloaded.
"""
import json
import os
import shutil
import subprocess
import sys

import pandas as pd
import pytest

import auto_roster as AR
import lineups as L
import public_simulator as PS
import season as SE
from conftest import APP_DATA, ROOT

TODAY, EVIDENCE = "2026-12-21", "2026-12-20"
TEAMS = ["BUF", "CGY", "DET", "MIN", "NYR", "SEA", "WSH"]
PEOPLE = [(1, "Anna Able", "DET"), (2, "Bo Baker", "BUF"), (3, "Cy Cole", "NYR"), (4, "Di Dahl", "MIN"),
          (5, "Ed Eng", "SEA"), (6, "Flo \"Fly\" Fox, Jr.", "WSH"), (7, "Gil Gray", "CGY"), (9, "No Bundle", "CGY")]
TRADES = ("trade_id,date,playerId,name,from_team,to_team,note\n"
          "T1,2026-10-23,5,Ed Eng,WSH,SEA,\n"
          "W6,2026-12-11,7,Gil Gray,MIN,CGY,\"waiver claim, Dec 7\"")             # no line break at the end, like the real file
SIT = "playerId,name,reason,since\n4,Di Dahl,knee,2026-11\n2,Bo Baker,unsigned,2026-09-29\n"


def games(*rows):
    """(playerId, date, team[, minutes]) -> player-game lines."""
    out = []
    for i, (pid, d, team, *toi) in enumerate(rows):
        out.append({"game_id": 2026020001 + i, "date": d, "team": team, "playerId": pid, "name": f"P. {pid}",
                    "toi": toi[0] if toi else 15.0})
    return pd.DataFrame(out)


BASE = [(1, "2026-12-01", "DET"), (3, "2026-12-01", "NYR"), (5, "2026-12-01", "SEA"), (7, "2026-12-12", "CGY")]


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "data"
    (d / "simulator_2026-27").mkdir(parents=True)
    r = pd.DataFrame(PEOPLE, columns=["playerId", "name", "team_opening_night"])
    r.loc[r["playerId"] == 5, "team_opening_night"] = "WSH"
    r.loc[r["playerId"] == 7, "team_opening_night"] = "MIN"
    r.to_csv(d / "rosters_2026-27.csv", index=False)
    r[r["playerId"] != 9][["playerId", "name"]].to_csv(d / "simulator_2026-27" / "players.csv", index=False)
    (d / "trades_2026-27.csv").write_text(TRADES)
    (d / "sit_out_2026-27.csv").write_text(SIT)
    (d / "drift_ack_2026-27.csv").write_text("playerId,name,note\n")
    return d


def step(folder, *rows):
    return AR.run(folder, folder.parent / "logs", TODAY, boxscores=lambda d, e: games(*BASE, *rows), stamp="S")


def unchanged(folder):
    return (folder / "trades_2026-27.csv").read_text() == TRADES and (folder / "sit_out_2026-27.csv").read_text() == SIT


def stops(folder, *rows):
    with pytest.raises(AR.NeedsRyan) as e:
        step(folder, *rows)
    assert unchanged(folder)
    return e.value.problems


def test_no_changes(folder):
    res = step(folder)
    assert unchanged(folder) and res.moves == [] and res.returned == [] and res.lines() == []
    names = sorted(p.name for p in (folder.parent / "logs").iterdir())
    assert names == ["backup_S_sit_out_2026-27.csv", "backup_S_trades_2026-27.csv"]           # always backed up
    assert (folder.parent / "logs" / names[1]).read_text() == TRADES


def test_one_clean_move_adds_a_row(folder):
    res = step(folder, (1, "2026-12-15", "NYR"), (1, "2026-12-17", "NYR"))
    text = (folder / "trades_2026-27.csv").read_text()
    assert text == TRADES + "\nA1,2026-12-15,1,Anna Able,DET,NYR," + AR.AUTO_NOTE + "\n"       # old bytes kept
    assert res.lines() == ["Roster: Anna Able DET to NYR (first game 2026-12-15, saved as A1)"]
    assert (folder / "sit_out_2026-27.csv").read_text() == SIT
    again = AR.run(folder, folder.parent / "logs", TODAY, stamp="S2",
                   boxscores=lambda d, e: games(*BASE, (1, "2026-12-15", "NYR")))
    assert again.moves == [] and (folder / "trades_2026-27.csv").read_text() == text           # a rerun adds nothing
    assert not list(folder.glob("*.partial"))


def test_waiver_style_move_without_a_game_for_the_old_team(folder):
    """Claimed before ever playing for the roster team: only the new team shows up in the boxscores."""
    res = step(folder, (6, "2026-12-18", "BUF"))
    assert [m["trade_id"] for m in res.moves] == ["A1"]
    t = pd.read_csv(folder / "trades_2026-27.csv")
    assert t.iloc[-1]["name"] == 'Flo "Fly" Fox, Jr.' and t.iloc[-1]["from_team"] == "WSH"      # commas and quotes survive


def test_two_players_get_their_own_ids(folder):
    res = step(folder, (1, "2026-12-15", "NYR"), (3, "2026-12-16", "DET"))
    assert [(m["trade_id"], m["playerId"]) for m in res.moves] == [("A1", 1), ("A2", 3)]
    t = pd.read_csv(folder / "trades_2026-27.csv")
    assert AR.next_id(t) == 3 and AR.next_id(t, "W") == 7 and AR.next_id(t, "T") == 2


def test_two_moves_stop(folder):
    p, = stops(folder, (1, "2026-12-05", "MIN"), (1, "2026-12-15", "NYR"))
    assert p.name == "Anna Able" and "DET then MIN then NYR" in p.why
    assert "W7,2026-12-15,1,Anna Able,DET,NYR," in p.todo


def test_rows_to_paste_stand_alone_with_their_own_numbers(folder):
    a, c = stops(folder, (1, "2026-12-05", "MIN"), (1, "2026-12-15", "NYR"), (3, "2026-12-06", "DET"), (3, "2026-12-16", "BUF"))
    rows = [next(l for l in p.todo.splitlines() if l.startswith("W")) for p in (a, c)]
    assert rows == ["W7,2026-12-15,1,Anna Able,DET,NYR,date = first game with NYR",
                    "W8,2026-12-16,3,Cy Cole,NYR,BUF,date = first game with BUF"]
    assert "write T2 instead of W7" in a.todo


def test_a_player_already_in_the_trades_file_stops(folder):
    p, = stops(folder, (5, "2026-12-15", "BUF"))
    assert "moved again" in p.why and "T1" in p.why
    assert "drift_ack_2026-27.csv" in p.todo and "5,Ed Eng," in p.todo
    (folder / "drift_ack_2026-27.csv").write_text("playerId,name,note\n5,Ed Eng,ok\n")         # what the message says to do
    assert step(folder, (5, "2026-12-15", "BUF")).moves == []


def test_why_a_second_row_would_break_the_simulator():
    """The reason for the rule above: lineups.apply_trades can't apply two rows for one player."""
    players = pd.DataFrame({"playerId": [5], "team": ["WSH"]})
    two = pd.DataFrame({"trade_id": ["T1", "A1"], "playerId": [5, 5], "to_team": ["SEA", "BUF"]})
    with pytest.raises(Exception, match="uniquely valued"):
        L.apply_trades(players, two, ["T1", "A1"])


def test_one_unclear_player_blocks_the_clear_ones_too(folder):
    problems = stops(folder, (1, "2026-12-15", "NYR"), (5, "2026-12-15", "BUF"), (4, "2026-12-16", "MIN"))
    assert [p.playerId for p in problems] == [5]


def test_not_in_the_bundle_stops(folder):
    p, = stops(folder, (9, "2026-12-15", "BUF"))
    assert "the forecast doesn't know this player" in p.why


def test_unknown_team_code_stops(folder):
    p, = stops(folder, (1, "2026-12-15", "XXX"))
    assert "isn't one of the 32 NHL teams" in p.why


def test_date_conflict_stops(folder):
    p, = stops(folder, (1, "2026-12-15", "DET"), (1, "2026-12-15", "NYR"))
    assert "the dates don't fit" in p.why


def test_callups_are_reported_not_stopped(folder):
    """Ryan's choice (Dec 15, 2026): a player on no roster is a warning, as in notebook 29."""
    res = step(folder, (77, "2026-11-01", "DET"), (78, "2026-12-18", "BUF"))
    assert [c["playerId"] for c in res.callups] == [77, 78] and [c["playerId"] for c in res.new_callups] == [78]
    assert unchanged(folder)


def test_callup_with_two_nhl_teams_stops(folder):
    p, = stops(folder, (77, "2026-11-01", "DET"), (77, "2026-12-18", "BUF"))
    assert "DET then BUF" in p.why and "drift_ack" in p.todo
    (folder / "drift_ack_2026-27.csv").write_text("playerId,name,note\n77,P. 77,ok\n")
    assert step(folder, (77, "2026-11-01", "DET"), (77, "2026-12-18", "BUF")).moves == []


def test_sit_out_removed_after_a_game(folder):
    res = step(folder, (2, "2026-12-19", "BUF"))
    assert (folder / "sit_out_2026-27.csv").read_text() == "playerId,name,reason,since\n4,Di Dahl,knee,2026-11\n"
    assert res.lines() == ["Back from the sit-out list: Bo Baker (played 2026-12-19). Hurt again? Ask Claude to put the player back"]
    assert (folder / "trades_2026-27.csv").read_text() == TRADES


def test_sit_out_month_counts_from_its_end_and_dressed_without_playing_doesnt_count(folder):
    assert step(folder, (4, "2026-11-03", "MIN"), (2, "2026-12-19", "BUF", 0.0)).returned == []
    assert [r["playerId"] for r in step(folder, (4, "2026-12-02", "MIN")).returned] == [4]
    assert AR.since_date("2026-11") == "2026-11-30" and AR.since_date("2026-12-05") == "2026-12-05"
    assert AR.since_date("early Nov") is None and AR.since_date("nan") is None and AR.since_date("2026-13") is None


def test_unreadable_since_keeps_the_player_and_warns(folder):
    (folder / "sit_out_2026-27.csv").write_text("playerId,name,reason,since\n2,Bo Baker,x,soon\n")
    res = step(folder, (2, "2026-12-19", "BUF"))
    assert res.returned == [] and "Bo Baker" in res.warnings[0] and "2026-12-05" in res.warnings[0]


def test_games_after_yesterday_dont_count(folder):
    assert step(folder, (1, TODAY, "NYR")).moves == []


def test_not_ready_changes_nothing(folder, monkeypatch):
    monkeypatch.setattr(AR.E, "download_score_days", lambda dates, raw: ["2026-12-20"])
    monkeypatch.setattr(AR.E, "score_day_results", lambda raw: pd.DataFrame(
        {"game_id": [1], "date": ["2026-12-19"], "final": [True]}))
    monkeypatch.setattr(AR.E, "download_boxscores", lambda ids, raw: [])
    monkeypatch.setattr(AR.E, "boxscore_lines", lambda raw: games(*BASE).assign(game_id=1))
    with pytest.raises(AR.NotReady, match="days not complete yet"):
        AR.run(folder, folder.parent / "logs", TODAY)
    assert unchanged(folder)


# ---------------------------------------------------------------------------
# An "A" row everywhere the trades file goes (Ryan's addition, Dec 15, 2026)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def bundle_with_a_row(tmp_path_factory):
    """A copy of the public simulator bundle whose trades.csv has one more row, made by the module's own code."""
    d = tmp_path_factory.mktemp("bundle") / "simulator"
    shutil.copytree(APP_DATA / "simulator", d)
    trades = pd.read_csv(d / "trades.csv")
    players = pd.read_csv(d / "players.csv")
    p = players[players["in_pool"] & (players["team"] == "DET") & ~players["playerId"].isin(trades["playerId"])].iloc[0]
    through = json.loads((d / "updated" / "current" / "meta.json").read_text())["evidence_through"]
    row = dict(zip(AR.TRADE_COLS, ["A1", through, int(p["playerId"]), p["name"], "DET", "SEA", AR.AUTO_NOTE]))
    (d / "trades.csv").write_bytes(AR.with_rows(AR.read_text(d / "trades.csv"), [row]).encode())
    return d, row


def test_public_bundle_check_accepts_an_a_row(bundle_with_a_row):
    d, row = bundle_with_a_row
    assert "trades.csv" in PS.check_public_simulator(d)
    t = pd.read_csv(d / "trades.csv")
    assert t.iloc[-1]["trade_id"] == "A1" and t.iloc[-1]["note"] == AR.AUTO_NOTE


def test_export_with_an_a_row_passes_the_check(bundle_with_a_row, tmp_path, monkeypatch):
    """export_public_simulator itself (its write and its checks) with an A row in the trades file. Building the other
    files needs the private data, so they come from the published bundle; trades.csv is read from disk as always."""
    d, row = bundle_with_a_row

    def build(bundle_dir, cache_dir, trades_path, sit_out_path, data_dir):
        files = {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()}
        files["trades.csv"] = open(trades_path, "rb").read()
        return files, {}

    monkeypatch.setattr(PS, "build_public", build)
    PS.export_public_simulator(None, None, d / "trades.csv", None, None, tmp_path / "out")
    assert b"\nA1," in (tmp_path / "out" / "trades.csv").read_bytes()
    assert PS.check_public_simulator(tmp_path / "out")


@pytest.mark.private
def test_real_export_with_an_a_row(tmp_path):
    """The whole export from the private files, written to a temporary folder, with an A row added to a copy of the
    trades file."""
    from conftest import DATA, need
    import refresh as R
    need(DATA / "simulator_2026-27" / "updated", DATA / "trades_2026-27.csv", DATA / "war_by_season_2008_2025.csv",
         DATA / "goalie_war_2008_2025.csv", DATA / "bio_raw", DATA / "current_raw" / "players", DATA / "prospect_raw")
    trades = pd.read_csv(DATA / "trades_2026-27.csv")
    players = pd.read_csv(DATA / "simulator_2026-27" / "players.csv")
    p = players[players["in_pool"] & (players["team"] == "DET") & ~players["playerId"].isin(trades["playerId"])].iloc[0]
    row = dict(zip(AR.TRADE_COLS, [f"A{AR.next_id(trades)}", EVIDENCE, int(p["playerId"]), p["name"], "DET", "SEA", AR.AUTO_NOTE]))
    copy = tmp_path / "trades.csv"
    copy.write_bytes(AR.with_rows(AR.read_text(DATA / "trades_2026-27.csv"), [row]).encode())
    PS.export_public_simulator(DATA / "simulator_2026-27", R.newest_cache(DATA / "simulator_2026-27" / "updated"), copy,
                               DATA / "sit_out_2026-27.csv", DATA, tmp_path / "out")
    assert pd.read_csv(tmp_path / "out" / "trades.csv").iloc[-1]["trade_id"] == row["trade_id"]


def test_simulator_moves_the_player(bundle_with_a_row):
    d, row = bundle_with_a_row
    B = SE.load_bundle(d, d / "trades.csv")
    start = json.loads((d / "updated" / "current" / "meta.json").read_text())["start"]
    ids = SE.default_trades(B["trades"], start)
    assert "A1" in ids
    lu = SE.scenario_lineups(B, ids).set_index("playerId")
    assert lu.loc[row["playerId"], "team"] == "SEA"


PAGES = """
import sys
sys.path.insert(0, {tests!r})
from test_app_pages import run_page
out = []
for page, start, pick in [("app_pages/forecast.py", "sim_start", "sim_trades_"), ("app_pages/franchise.py", None, "fr_trades_")]:
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    if start:                                          # the Simulator opens at an earlier date: go to the latest results
        at.button(key="sim_latest").click()
        at.run()
        assert not at.exception, [e.value for e in at.exception]
    box = [m for m in at.multiselect if str(m.key).startswith(pick)][0]
    assert any(o.startswith("A1, ") for o in box.options), box.options
    assert "A1" in str(box.value), box.value
    out.append(page)
at.button(key="fr_play").click()                       # the Franchise page also plays a season with it
at.run()
assert not at.exception, [e.value for e in at.exception]
print("PAGES OK", out)
"""


def test_simulator_and_franchise_pages_show_an_a_row(bundle_with_a_row):
    """In a fresh Python (the pages read HOCKEY_SIMULATOR_DIR once, when first imported)."""
    d, row = bundle_with_a_row
    env = {**os.environ, "HOCKEY_SIMULATOR_DIR": str(d), "PYTHONPATH": str(ROOT / "src")}
    p = subprocess.run([sys.executable, "-c", PAGES.format(tests=str(ROOT / "tests"))], capture_output=True, text=True,
                       timeout=600, cwd=ROOT, env=env)
    assert p.returncode == 0 and "PAGES OK" in p.stdout, p.stdout[-2000:] + p.stderr[-4000:]
