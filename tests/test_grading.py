"""
The forecast report card (notebook 36): the public files pass their allowlist, the check catches what it should,
a report card is never overwritten, and (private) the published numbers are exactly what src/grading.py computes
from the private log, with each entry's chances rebuilt to the entry's own points.
"""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

import public_grading as PG
from conftest import APP_DATA, DATA, ROOT, need

GRADING = APP_DATA / "grading"


def published():
    dirs = PG.grading_dirs(GRADING)
    if not dirs:
        pytest.skip("no report card published yet")
    return dirs


def test_every_published_report_card_passes_the_check():
    for d in published():
        summary, meta = PG.read_grading(d)
        assert meta["results_through"] == d.name
        assert set(summary["method"]) <= set(PG.METHODS)


def test_read_latest_is_the_newest_folder():
    dirs = published()
    _, meta = PG.read_latest(GRADING)
    assert meta["results_through"] == dirs[-1].name


def test_scores_have_games_and_intervals():
    summary, _ = PG.read_grading(published()[-1])
    graded = summary[summary["n_games"] > 0]
    assert len(graded) > 0
    assert (graded["lo"] <= graded["value"] + 1e-12).all() and (graded["value"] <= graded["hi"] + 1e-12).all()
    base = graded[graded["method"] != "forecast"]
    assert base["diff"].notna().all() and (base["diff_lo"] <= base["diff_hi"]).all()


@pytest.fixture
def good():
    s, m = PG.read_grading(published()[-1])
    return s.copy(), json.loads(json.dumps(m))


@pytest.mark.parametrize("change", ["extra_column", "raw_stat_column", "unknown_method", "unknown_metric",
                                    "bad_entry", "fractional_games", "meta_key", "duplicate_row"])
def test_the_check_refuses(good, change):
    s, m = good
    if change == "extra_column":
        s["player"] = "x"
    elif change == "raw_stat_column":
        s["xgoals"] = 1.0
    elif change == "unknown_method":
        s.loc[0, "method"] = "moneypuck"
    elif change == "unknown_metric":
        s.loc[0, "metric"] = "corsi"
    elif change == "bad_entry":
        s.loc[0, "entry"] = "last week"
    elif change == "fractional_games":
        s["n_games"] = s["n_games"] + 0.5
    elif change == "meta_key":
        m["shots"] = 1
    elif change == "duplicate_row":
        s = pd.concat([s, s.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError):
        PG.check_public_grading(s, m)


def test_write_never_overwrites(good, tmp_path):
    s, m = good
    folder = PG.write_grading(s, m, tmp_path)
    assert sorted(p.name for p in folder.iterdir()) == sorted(PG.FILES)
    s2, m2 = PG.read_grading(folder)
    assert s2.shape == s.shape and m2 == m
    with pytest.raises(FileExistsError):
        PG.write_grading(s, m, tmp_path)


def test_read_latest_skips_a_folder_that_fails(good, tmp_path):
    s, m = good
    PG.write_grading(s, m, tmp_path)
    bad = tmp_path / "2999-01-01"
    bad.mkdir()
    s.assign(xgoals=1.0).to_csv(bad / "summary.csv", index=False)
    (bad / "meta.json").write_text(json.dumps({**m, "results_through": "2999-01-01"}))
    _, got = PG.read_latest(tmp_path)
    assert got["results_through"] == m["results_through"]
    assert PG.read_latest(tmp_path / "missing") is None


@pytest.mark.parametrize("a,b,expected", [((0, 1), (0.5, 2), True), ((0, 1), (1, 2), True), ((0, 1), (1.1, 2), False),
                                          ((2, 3), (0, 1), False)])
def test_intervals_overlap(a, b, expected):
    assert PG.intervals_overlap(*a, *b) is expected


def test_latest_forecast_page_shows_the_report_card():
    published()
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    assert not at.exception
    assert "How accurate has this been?" in [e.label for e in at.expander]


def test_report_card_explains_the_coin_flip_scores():
    published()
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    assert not at.exception
    line = [m for m in at.markdown if "coin flip" in m.value]
    assert len(line) == 1
    assert "0.693 log loss" in line[0].value and "0.250 Brier" in line[0].value
    assert "close to coin flips" in line[0].value
    assert "0.693" in line[0].help and "0.250" in line[0].help


# ---------------------------------------------------------------------------
# Private: the published numbers are the code's numbers
# ---------------------------------------------------------------------------
@pytest.mark.private
def test_published_report_card_matches_a_fresh_grading():
    need(DATA / "forecast_log", DATA / "simulator_2026-27" / "updated", DATA / "trades_2026-27.csv")
    import grading as G
    out = G.grade(ROOT, verbose=False)          # also checks each rebuilt entry against its own teams.csv points
    folder = GRADING / out["meta"]["results_through"]
    if not folder.exists():
        pytest.skip(f"no report card published for results through {out['meta']['results_through']} yet")
    old, meta = PG.read_grading(folder)
    new = out["summary"]
    assert list(new.columns) == list(old.columns) and len(new) == len(old)
    for c in ["entry", "method", "metric", "n_games", "n_teams"]:
        assert (new[c].to_numpy() == old[c].to_numpy()).all(), c
    for c in PG.NUM_COLS:
        a, b = new[c].to_numpy(float), old[c].to_numpy(float)
        assert np.allclose(a, b, rtol=1e-12, atol=1e-15, equal_nan=True), c
    assert meta["entries"] == out["meta"]["entries"]


# ---------------------------------------------------------------------------
# Matching played games to a forecast's chances (no data needed)
# ---------------------------------------------------------------------------
def _games():
    played = pd.DataFrame({"game_id": [1, 2], "date": ["2026-12-01", "2026-12-20"], "home": ["DET", "BOS"],
                           "away": ["TOR", "MTL"], "home_won": [1, 0]})
    chances = pd.DataFrame({"game_id": [1, 2, 3], "date": ["2026-12-01", "2026-12-02", "2026-12-03"],
                            "home": ["DET", "BOS", "NYR"], "away": ["TOR", "MTL", "NJD"], "p_forecast": [0.6, 0.5, 0.4]})
    return played, chances


def test_match_games_keeps_a_postponed_game():
    import grading as G
    played, chances = _games()                        # game 2 was postponed from Dec 2 to Dec 20
    g = G.match_games(played, chances)
    assert list(g["p_forecast"]) == [0.6, 0.5] and list(g["date"]) == ["2026-12-01", "2026-12-20"]


def test_match_games_refuses_missing_or_different_games():
    import grading as G
    played, chances = _games()
    with pytest.raises(ValueError, match="no forecast chance"):
        G.match_games(played, chances[chances["game_id"] != 2])
    with pytest.raises(ValueError, match="teams differ"):
        G.match_games(played, chances.assign(home=["DET", "NYR", "NYR"]))
