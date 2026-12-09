"""
2026-27 goalie stats (Autonomous Run 2, step 5): src/public_goalies.py (the public allowlist), app_data/goalies/,
the Latest forecast page's goalie tables, and (private) the build from the NHL's boxscores and play-by-play.
"""
import json
import os
import shutil

import pandas as pd
import pytest

import public_goalies as PGo
from conftest import APP_DATA, ROOT, need

GOALIES = APP_DATA / "goalies"


@pytest.fixture(scope="module")
def latest():
    got = PGo.read_latest(GOALIES)
    assert got is not None
    return got


def test_committed_folder_passes(latest):
    through, table, meta = latest
    assert PGo.folders(GOALIES) and through == PGo.folders(GOALIES)[-1]
    assert meta["through"] == through and meta["source"] == PGo.SOURCE
    assert len(table) >= 60 and (table["gp"] >= 5).sum() >= 5
    if meta["gsax_published"]:
        assert table["gsax"].notna().all()
        assert abs(table["gsax"].sum()) < 0.05 * len(table)         # adds up to 0 before rounding


# ---------------------------------------------------------------------------
# The allowlist refuses
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("break_it", [
    lambda t, m: (t.assign(xGoals=1.0), m),                                     # extra (MoneyPuck) column
    lambda t, m: (t.rename(columns={"gsax": "xgoals_minus_goals"}), m),
    lambda t, m: (t, {**m, "moneypuck_r": 0.98}),                               # MoneyPuck number in meta
    lambda t, m: (t, {**m, "gsax_published": False}),                           # GSAx shown when not published
    lambda t, m: (t.assign(sv_pct=t["sv_pct"] + 0.01), m),                      # SV% not saves / shots
    lambda t, m: (t.assign(saves=t["shots_against"] + 1), m),                   # more saves than shots
    lambda t, m: (t.assign(gs=t["gp"] + 1), m),                                 # more starts than games
    lambda t, m: (t.assign(team="XXX"), m),                                     # unknown team
    lambda t, m: (t.assign(name="<script>"), m),                                # not a name
    lambda t, m: (t.assign(gp=t["gp"] + 0.5), m),                               # fractions
    lambda t, m: (pd.concat([t, t.head(1)]), m),                                # a goalie twice
    lambda t, m: (t, {**m, "source": "MoneyPuck.com"}),                         # another source
])
def test_allowlist_refuses(latest, break_it):
    _, table, meta = latest
    t, m = break_it(table.copy(), dict(meta))
    with pytest.raises(ValueError):
        PGo.check_public_goalies(t, m)


def test_write_never_overwrites_and_reader_skips_bad_folders(latest, tmp_path):
    through, table, meta = latest
    out = PGo.write_goalies(table, meta, tmp_path)
    assert out.name == through and sorted(p.name for p in out.iterdir()) == sorted(PGo.FILES)
    with pytest.raises(FileExistsError):
        PGo.write_goalies(table, meta, tmp_path)
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]      # no temporary folder left
    bad = tmp_path / "2099-01-01"                                             # a newer folder that fails its check
    bad.mkdir()
    table.assign(xGoals=1).to_csv(bad / "goalies.csv", index=False)
    (bad / "meta.json").write_text(json.dumps({**meta, "through": "2099-01-01"}))
    assert PGo.read_latest(tmp_path)[0] == through


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
def _cols(at, needed):
    return [list(d.value.columns) for d in at.dataframe if needed in getattr(d.value, "columns", [])]


def test_team_view_goalie_table(latest):
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    assert not at.exception
    cols = _cols(at, "SV%")
    assert cols, "no goalie stats table on the Team view"
    c = cols[0]
    for rate in ["SV%", "GAA"] + (["GSAx"] if latest[2]["gsax_published"] else []):
        assert rate in c
    assert c.index("GP") == c.index("SV%") - 1                                # GP right before the rate stats
    caps = [x.value for x in at.caption]
    assert any("small samples are noisy" in x for x in caps)
    assert not any(x == "Goalie projections aren't published yet." for x in caps)


def test_players_goalies_view(latest):
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    at.radio(key="lf_pos").set_value("Goalies").run()
    assert not at.exception
    tables = [d.value for d in at.dataframe if "SV%" in getattr(d.value, "columns", []) and "Team" in d.value.columns]
    assert tables
    t = tables[0]
    played = t[t["GP"] > 0]
    assert len(played) == (latest[1]["gp"] > 0).sum() or len(played) <= (latest[1]["gp"] > 0).sum()
    if "GSAx" in t.columns:
        assert list(played["GSAx"]) == sorted(played["GSAx"], reverse=True)    # sorted by GSAx
    wall = latest[1].set_index("name").loc["Jesper Wallstedt"] if "Jesper Wallstedt" in set(latest[1]["name"]) else None
    if wall is not None:
        row = t[t["Player"] == "Jesper Wallstedt"].iloc[0]
        assert (row["GP"], row["Saves"], row["SV%"]) == (wall["gp"], wall["saves"], wall["sv_pct"])


def test_without_goalie_stats_the_old_note_shows(tmp_path, monkeypatch):
    from test_app_pages import run_page
    monkeypatch.setenv("HOCKEY_GOALIES_DIR", str(tmp_path / "none"))
    at = run_page("app_pages/forecast.py")
    assert not at.exception
    assert any(x.value == "Goalie projections aren't published yet." for x in at.caption)
    assert not _cols(at, "SV%")


# ---------------------------------------------------------------------------
# Private: the build
# ---------------------------------------------------------------------------
@pytest.mark.private
def test_basic_stats_equal_the_boxscores(latest):
    box = ROOT / "data" / "schedule_raw" / "2026-27" / "boxscores"
    need(box)
    import goalie_stats as GS
    through, table, meta = latest
    lines = GS.game_lines(box, through)
    assert lines["game_id"].nunique() == meta["games"]
    stats = GS.season_table(lines)
    played = lines[lines["toi_sec"] > 0]
    sums = played.groupby("playerId")[["saves", "shots_against", "ga"]].sum()
    t = table.set_index("playerId")
    for c in ["saves", "shots_against", "ga"]:
        assert (t[c] == sums.loc[t.index, c]).all()
    assert (t["gp"] == played.groupby("playerId").size().loc[t.index]).all()
    s = stats.set_index("playerId").loc[t.index]
    for c in ["gs", "w", "l", "otl"]:
        assert (t[c] == s[c]).all()


@pytest.mark.private
def test_basic_stats_match_the_nhl_totals(latest):
    through, table, _ = latest
    f = ROOT / "data" / "current_raw" / f"goalie_summary_through_{through}.json"
    need(f)
    import goalie_stats as GS
    nhl = GS.nhl_summary_rows(json.loads(f.read_text()))
    m, _ = GS.compare(table, nhl)
    five = m[m["gp"] >= 5]
    assert int(five["match"].sum()) >= 5 and five["match"].mean() > 0.95


@pytest.mark.private
def test_gsax_rebuild(latest):
    need(ROOT / "data" / "pbp_raw" / "2025", ROOT / "data" / "pbp_raw" / "2026")
    pytest.importorskip("lightgbm")
    import goalie_xg as GX
    import xg
    through, table, meta = latest
    if not meta["gsax_published"]:
        pytest.skip("GSAx not published")
    D = ROOT / "data"
    hands = xg.handedness(D / "bio_raw", D / "prospect_raw", D / "current_raw" / "players")
    model = GX.fit(xg.build_shots(D / "pbp_raw", range(2021, 2026), hands))
    shots = GX.season_shots(D / "pbp_raw", 2026, hands, through=through)
    g, k = GX.gsax(model, shots)
    assert 0.9 < k < 1.1
    assert abs(g["gsax"].sum()) < 1e-6
    mine = table.set_index("playerId")["gsax"]
    again = g.set_index("playerId")["gsax"].round(1).reindex(mine.index)
    assert ((mine - again).abs() <= 0.1 + 1e-9).all()


# ---------------------------------------------------------------------------
# Review fixes (RUN_LOG_2.md, section 8)
# ---------------------------------------------------------------------------
def test_blank_gsax_and_a_short_relief_pass(latest):
    """A goalie who faced no rated shot has a blank GSAx; 1 goal in 45 s of relief is a GAA of 80.00. Both are real."""
    _, table, meta = latest
    t = table.copy()
    t.loc[t.index[0], "gsax"] = float("nan")
    t.loc[t.index[1], "gaa"] = 80.0
    assert PGo.check_public_goalies(t, meta)


def test_goalie_pool_adds_call_ups_and_uses_the_latest_team(latest):
    import sys
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app_pages.latest_forecast import goalie_pool, goalie_table
    through, table, meta = latest
    a, b = table.iloc[0], table.iloc[1]
    p = pd.DataFrame({"playerId": [a["playerId"], 1], "name": [a["name"], "Skater One"], "team": ["XXX", "DET"],
                      "age": [25.0, 22.0], "ovr": [80, 70], "gp": [3, 3], "position": ["G", "C"]})
    pool = goalie_pool(p, (through, table, meta))
    assert pool.set_index("playerId").loc[a["playerId"], "team"] == a["team"]     # stats team wins (latest)
    assert b["playerId"] in set(pool["playerId"])                                  # not in the entry: still listed
    assert 1 not in set(pool["playerId"])                                          # skaters never
    t = goalie_table(pool, (through, table, meta))
    assert len(t) == len(table) and (t["GP"] > 0).sum() == (table["gp"] > 0).sum()
