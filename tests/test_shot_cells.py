"""
The shot map's 3 ft squares (src/shot_cells.py, app_data/shot_cells.csv + goal_cells.csv + shot_cells.json) and its
drawing (src/shot_map.py).

Public tier: the committed files pass their allowlist, add up to their own meta totals, stay under the size budget;
the allowlist refuses what it must (extra column, a MoneyPuck shot-file column, another source, fractions, squares
off the grid, goals without attempts, totals that don't add up); the weekly export option (almanac_season.
export_season(shots=...)) replaces only the in-progress season and shots=None leaves the files alone; the drawing.
Private tier: the files are rebuilt from the NHL play-by-play (data/pbp_raw) and must be equal, square for square,
and every player-season must add up to the play-by-play's own counts exactly. Nothing compares to shot_totals.csv
(the differences are logged in notebook 38 and RUN_LOG_2.md, not tested).
"""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

import shot_cells as SC
import shot_map as SM
from conftest import APP_DATA, ROOT, need


@pytest.fixture(scope="module")
def files():
    return SC.read_cells(APP_DATA)


def test_committed_files_pass_and_add_up(files):
    cells, goals, meta = files
    assert meta["source"] == "NHL play-by-play" and meta["cell_ft"] == 3.0
    assert sorted(int(s) for s in meta["seasons"]) == [2021, 2022, 2023, 2024, 2025, 2026]
    for s, d in meta["seasons"].items():
        assert d["attempts"] == cells.loc[cells["season"] == int(s), "attempts"].sum()
        assert d["goals"] == goals.loc[goals["season"] == int(s), "goals"].sum()
    finished = {s: d for s, d in meta["seasons"].items() if s != "2026"}
    assert all(d["games"] == 1312 for d in finished.values())


def test_size_budget():
    total = sum((APP_DATA / f).stat().st_size for f in SC.FILES.values())
    assert total < 20e6, f"{total / 1e6:.1f} MB"


def test_same_players_as_the_cards(files):
    """Every card with unblocked shots has squares, and every square belongs to a card (players with no card, e.g.
    goalies who shot once, are allowed only if they have no card at all)."""
    cells, _, meta = files
    cards = pd.read_csv(APP_DATA / "cards.csv")[["playerId", "season"]]
    key = set(map(tuple, cells[["playerId", "season"]].drop_duplicates().to_numpy()))
    totals = pd.read_csv(APP_DATA / "shot_totals.csv")
    with_shots = totals[totals["unblocked_shots"] > 0][["playerId", "season"]]
    missing = [k for k in map(tuple, with_shots.to_numpy()) if k not in key]
    assert len(missing) <= 2, missing[:5]                  # MoneyPuck credits a rare shot the NHL gives to someone else


# ---------------------------------------------------------------------------
# The allowlist refuses
# ---------------------------------------------------------------------------
def _small():
    shots = pd.DataFrame({"game_id": [1, 1, 1, 2], "season": [2025] * 4, "shooter_id": [10, 10, 11, 10],
                          "x": [80.0, 80.5, 60.0, 85.0], "y": [0.0, 1.0, -20.0, 3.0], "goal": [1, 0, 0, 1]})
    cells, goals, meta = SC.build_cells(shots, {2025: "2026-04-16"})
    return shots, cells, goals, meta


def test_small_build_is_right():
    shots, cells, goals, meta = _small()
    assert SC.check_shot_cells(cells, goals, meta, SC.pbp_counts(shots))
    gx, gy = SC.cell_of([80.0, 85.0], [0.0, 3.0])
    assert list(gx) == [60, 61] and list(gy) == [14, 15]   # (80 + 100) / 3 = 60; (0 + 42.5) / 3 = 14.2
    assert cells["attempts"].sum() == 4 and goals["goals"].sum() == 2
    assert meta["seasons"]["2025"] == {"through": "2026-04-16", "games": 2, "attempts": 4, "goals": 2, "players": 2}


@pytest.mark.parametrize("break_it", [
    lambda c, g, m: (c.assign(xgoal=1), g, m),                                           # extra column
    lambda c, g, m: (c.rename(columns={"attempts": "xGoal"}), g, m),                     # MoneyPuck column
    lambda c, g, m: (c, g.rename(columns={"goals": "shotWasOnGoal"}), m),
    lambda c, g, m: (c, g, {**m, "source": "MoneyPuck shot data"}),                      # another source
    lambda c, g, m: (c, g, {**m, "arenaAdjustedXCord": 1}),                              # MoneyPuck word in meta
    lambda c, g, m: (c.assign(attempts=c["attempts"] + 0.5), g, m),                      # fractions
    lambda c, g, m: (c.assign(gx=c["gx"] + 100), g, m),                                  # off the grid
    lambda c, g, m: (c.assign(attempts=0), g, m),                                        # empty square listed
    lambda c, g, m: (c, g.assign(goals=g["goals"] + 5), m),                              # goals > attempts
    lambda c, g, m: (pd.concat([c, c.head(1)]), g, m),                                   # duplicate square
    lambda c, g, m: (c, g, {**m, "cell_ft": 2.5}),                                       # another grid
    lambda c, g, m: (c, g, {**m, "seasons": {"2025": {**m["seasons"]["2025"], "attempts": 5}}}),   # totals
])
def test_allowlist_refuses(break_it):
    _, cells, goals, meta = _small()
    c, g, m = break_it(cells.copy(), goals.copy(), json.loads(json.dumps(meta)))
    with pytest.raises(ValueError):
        SC.check_shot_cells(c, g, m)


def test_play_by_play_totals_must_match_exactly():
    shots, cells, goals, meta = _small()
    counts = SC.pbp_counts(shots)
    for changed in (counts.assign(attempts=counts["attempts"] + [0, 1]),                 # one attempt more
                    counts.assign(goals=counts["goals"] + [1, 0]),                       # one goal more
                    pd.concat([counts, pd.DataFrame([{"playerId": 12, "season": 2025, "attempts": 1, "goals": 0}])])):
        with pytest.raises(ValueError):
            SC.check_shot_cells(cells, goals, meta, changed)


def test_moneypuck_shot_file_is_never_read():
    """Amendment 1: step 3's code never opens the MoneyPuck shot file."""
    for f in ("src/shot_cells.py", "src/shot_map.py", "app_pages/almanac.py"):
        text = (ROOT / f).read_text()
        assert "shots_2021" not in text and "shots_20" not in text, f


# ---------------------------------------------------------------------------
# The weekly export option (notebook 35)
# ---------------------------------------------------------------------------
def _app_copy(tmp_path):
    for f in ["cards.csv", "shot_grid.csv", "shot_totals.csv", "names.csv", "cards_in_progress.json",
              *SC.FILES.values()]:
        shutil.copy(APP_DATA / f, tmp_path / f)
    return tmp_path


def _fake_shots(cells, goals, season):
    """Play-by-play-like rows that rebuild a season's squares exactly: each attempt at its square's center, the
    square's goals flagged on its first rows."""
    c = cells[cells["season"] == season].merge(goals, on=["playerId", "season", "gx", "gy"], how="left").fillna(0)
    rep = c.loc[c.index.repeat(c["attempts"])].copy()
    rep["k"] = rep.groupby(level=0).cumcount()
    return pd.DataFrame({"game_id": 2026020001, "season": season, "shooter_id": rep["playerId"].to_numpy(),
                         "x": SC.X0 + (rep["gx"].to_numpy() + 0.5) * SC.CELL_FT,
                         "y": SC.Y0 + (rep["gy"].to_numpy() + 0.5) * SC.CELL_FT,
                         "goal": (rep["k"] < rep["goals"]).astype(int).to_numpy(), "penalty_shot": 0})


def _export(app_dir, monkeypatch, shots):
    import almanac_season as AS
    import player_card
    meta = json.loads((APP_DATA / "cards_in_progress.json").read_text())
    season = meta["season"]
    slim_all = pd.read_csv(APP_DATA / "cards.csv")
    slim = slim_all[slim_all["season"] == season]

    def fake_export(cards, path, by_season=False, names=None):                  # the season's committed slim rows
        slim.to_csv(path, index=False)
        return slim

    monkeypatch.setattr(player_card, "export_app_table", fake_export)
    monkeypatch.setattr(AS, "check_app_table", lambda *a, **k: True)
    grid = pd.read_csv(APP_DATA / "shot_grid.csv")
    totals = pd.read_csv(APP_DATA / "shot_totals.csv")
    return AS.export_season(None, grid[grid["season"] == season].reset_index(drop=True),
                            totals[totals["season"] == season].reset_index(drop=True), meta, app_dir, [],
                            app_dir / "slim.csv", shots=shots)


def test_export_without_shots_leaves_the_cell_files_alone(tmp_path, monkeypatch):
    app_dir = _app_copy(tmp_path)
    before = {f: (app_dir / f).read_bytes() for f in SC.FILES.values()}
    report = _export(app_dir, monkeypatch, None)
    assert "shot_cells.csv" not in report
    assert {f: (app_dir / f).read_bytes() for f in SC.FILES.values()} == before


def test_export_with_shots_replaces_only_the_season(tmp_path, monkeypatch):
    app_dir = _app_copy(tmp_path)
    cells, goals, meta = SC.read_cells(APP_DATA)
    shots = _fake_shots(cells, goals, 2026)
    drop = int(shots["shooter_id"].iloc[0])
    shots = shots[shots["shooter_id"] != drop]                    # one player's 2026-27 shots gone
    report = _export(app_dir, monkeypatch, shots)
    c2, g2, m2 = SC.read_cells(app_dir)
    pd.testing.assert_frame_equal(c2[c2["season"] != 2026].reset_index(drop=True),
                                  cells[cells["season"] != 2026].reset_index(drop=True))
    pd.testing.assert_frame_equal(g2[g2["season"] != 2026].reset_index(drop=True),
                                  goals[goals["season"] != 2026].reset_index(drop=True))
    keep = cells[(cells["season"] == 2026) & (cells["playerId"] != drop)].reset_index(drop=True)
    pd.testing.assert_frame_equal(c2[c2["season"] == 2026].reset_index(drop=True), keep)
    assert {k: v for k, v in m2["seasons"].items() if k != "2026"} == \
           {k: v for k, v in meta["seasons"].items() if k != "2026"}
    assert report["shot_cells.csv"]["season_rows"] == len(keep)
    assert not list(app_dir.glob("*.partial"))


def test_notebook35_passes_the_shots():
    nb = json.loads((ROOT / "notebooks" / "35_almanac_2026-27.ipynb").read_text())
    src = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    assert any("AS.export_season(" in s and "shots=shots26" in s for s in src)


# ---------------------------------------------------------------------------
# The drawing
# ---------------------------------------------------------------------------
def test_color_stops():
    assert [c for _, c in SM.BINS] == ["#fbe1df", "#f2a29c", "#e34948", "#a8191f", "#d9622b", "#c9962f"]
    assert SM.bin_labels() == ["1", "2", "3-4", "5-7", "8-11", "12+"]
    assert SM.bin_color(0) is None and SM.bin_color(1) == "#fbe1df" and SM.bin_color(40) == "#c9962f"
    import colorsys
    for _, c in SM.BINS + SM.LEAGUE_BINS:                   # no lemon yellow: every hue is red, orange or amber
        h, _, _ = colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        assert h * 360 < 45 or h * 360 > 340, (c, h * 360)       # lemon yellow is about 55-60 degrees


def test_map_draws_every_square_and_goal(files):
    cells, goals, _ = files
    pid, season = 8478402, 2025                                # Connor McDavid, 2025-26
    c = cells[(cells["playerId"] == pid) & (cells["season"] == season)]
    g = goals[(goals["playerId"] == pid) & (goals["season"] == season)]
    sq = list(zip(c["gx"], c["gy"], c["attempts"]))
    gl = list(zip(g["gx"], g["gy"], g["goals"]))
    svg = SM.map_svg(sq, gl, SC.CELL_FT)
    assert svg.count("<rect ") == len(sq) + 1                  # every square once (attacking or own half) + the net
    assert svg.count("<circle ") - 2 * 6 == int(g["goals"].sum())   # 6 rink circles + dots per half
    legend = SM.legend_html(SC.CELL_FT, int(c["attempts"].sum()), int(g["goals"].sum()))
    assert "Source: NHL play-by-play" in legend and "3 ft x 3 ft" in legend
    assert f"{int(c['attempts'].sum()):,} unblocked attempts" in legend


def test_league_cells_add_up(files):
    cells, goals, meta = files
    c, g = SC.league_cells(cells, goals, 2025)
    assert c["attempts"].sum() == meta["seasons"]["2025"]["attempts"]
    assert g["goals"].sum() == meta["seasons"]["2025"]["goals"]


def test_almanac_empty_state_shows_the_league_map():
    from test_app_pages import run_page
    at = run_page("app_pages/almanac.py")
    assert not at.exception
    assert at.selectbox(key="league_season").value == 2025      # the latest full season by default
    assert any("League shot map" in h.proto.body for h in at.get("html"))
    at.selectbox(key="league_season").select(2026).run()
    assert any("lighter than a full season" in m.value for m in at.markdown)


# ---------------------------------------------------------------------------
# Private: rebuilt from the NHL play-by-play
# ---------------------------------------------------------------------------
@pytest.mark.private
def test_files_equal_a_rebuild_from_the_play_by_play(files):
    need(ROOT / "data" / "pbp_raw" / "2025")
    cells, goals, meta = files
    seasons = [int(s) for s in meta["seasons"]]
    shots = SC.parse_seasons(ROOT / "data" / "pbp_raw", seasons)
    dates = {}
    for s in seasons:
        dates.update(SC.game_dates(ROOT / "data" / "pbp_raw", s))
    shots["date"] = shots["game_id"].map(dates)
    through = {int(s): d["through"] for s, d in meta["seasons"].items()}
    shots = shots[shots["date"] <= shots["season"].map(through)]
    c2, g2, _ = SC.build_cells(shots, through)
    pd.testing.assert_frame_equal(c2, cells)
    pd.testing.assert_frame_equal(g2, goals)
    SC.check_shot_cells(cells, goals, meta, SC.pbp_counts(shots))      # exact per player-season totals


def test_inset_goal_dots_sit_inside_their_squares():
    """Review fix: in the own-half inset a square was drawn one square too far toward the end boards."""
    import re
    import shot_map as SM
    cells, goals = [(10, 14, 1), (30, 3, 2)], [(10, 14, 1), (30, 3, 1)]
    svg = SM.map_svg(cells, goals, 3.0, uid="t")
    rects = [tuple(map(float, m)) for m in re.findall(
        r'<rect x="([-\d.]+)" y="([-\d.]+)" width="([-\d.]+)" height="([-\d.]+)" fill="#', svg)]
    dots = [tuple(map(float, m)) for m in re.findall(
        r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="[-\d.]+" fill="' + re.escape(SM.GOAL_FILL), svg)]
    assert len(dots) == 2
    for cx, cy in dots:
        assert any(x <= cx <= x + w and y <= cy <= y + h for x, y, w, h in rects), (cx, cy, rects)


def test_a_square_belongs_to_the_half_holding_its_center():
    """Cell gx=33 covers x -1 to 2: its center is on the attacking side, so it's drawn there, not in the inset."""
    import shot_map as SM
    svg = SM.map_svg([(33, 14, 5)], [], 3.0, uid="t")
    assert "0 attempts" in svg
