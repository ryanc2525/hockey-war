"""
The standings rules (season.py), on small made-up tables where the right answer is known:
  - points: a win is 2, an overtime or shootout loss is 1, a regulation loss is 0;
  - playoffs: the top 3 of each division plus 2 wild cards per conference; ties broken by points, then
    regulation wins (RW), then regulation + overtime wins (ROW).
"""
import numpy as np
import pandas as pd

import season as SE


def test_points_rule_on_a_tiny_schedule():
    s = pd.DataFrame({
        "date": ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-09"],
        "home": ["AAA", "BBB", "AAA", "CCC", "AAA"],
        "away": ["BBB", "CCC", "CCC", "AAA", "BBB"],
        "home_goals": [3, 2, 1, 4, 5], "away_goals": [1, 3, 2, 3, 0],
        "last_period": ["REG", "OT", "SO", "REG", "REG"], "played": [True, True, True, True, True]})
    t = SE.real_so_far(s, "2026-10-05")                 # the Oct 9 game is after the start: not counted
    # AAA: beat BBB in regulation (2), lost to CCC in a shootout (1), lost to CCC in regulation (0)
    assert t.loc["AAA", ["gp", "wins", "otl", "points", "rw", "row"]].tolist() == [3, 1, 1, 3, 1, 1]
    # BBB: lost to AAA (0), lost to CCC in overtime (1)
    assert t.loc["BBB", ["gp", "wins", "otl", "points"]].tolist() == [2, 0, 1, 1]
    # CCC: OT win (2, counts in ROW, not RW), shootout win (2, neither), regulation win (2, both)
    assert t.loc["CCC", ["gp", "wins", "otl", "points", "rw", "row"]].tolist() == [3, 3, 0, 6, 1, 2]
    assert t["gd"].sum() == 0


def _league():
    """Two conferences x two divisions x 5 teams = 20 made-up teams."""
    rows = []
    for c in ["East", "West"]:
        for d in [c + "1", c + "2"]:
            rows += [{"team": f"{d}_{k}", "division": d, "conference": c} for k in range(5)]
    return pd.DataFrame(rows)


def test_playoff_format_top3_per_division_plus_two_wild_cards():
    div = _league()
    teams = div["team"].to_numpy()
    rng = np.random.default_rng(3)
    pts = rng.integers(60, 120, size=(200, len(teams))).astype(float)
    zeros = np.zeros_like(pts)
    rank, div_win, playoff, pres, seed = SE.rank_seasons(teams, div, pts, zeros, zeros, rng, seeds=True)
    assert (playoff.sum(1) == 16).all()               # 2 conferences x (3 + 3 + 2)
    assert (div_win.sum(1) == 4).all() and (pres.sum(1) == 1).all()
    for c in ["East", "West"]:
        cols = (div["conference"] == c).to_numpy()
        s = seed[:, cols]
        for k in [1, 2, 3]:
            assert ((s == k).sum(1) == 2).all()        # one per division
        for k in [4, 5]:
            assert ((s == k).sum(1) == 1).all()        # wild cards: one each per conference
        # every wild card has at least as many points as every non-playoff team in its conference
        p = pts[:, cols]
        wc_min = np.where(np.isin(s, [4, 5]), p, np.inf).min(1)
        out_max = np.where(s == 0, p, -np.inf).max(1)
        assert (wc_min >= out_max).all()
    assert ((seed > 0) == playoff).all()


def test_tiebreaks_points_then_rw_then_row():
    div = _league()
    teams = div["team"].to_numpy()
    pts = np.full((1, len(teams)), 80.0)
    rw = np.zeros_like(pts)
    row = np.zeros_like(pts)
    a, b, c = 0, 1, 2                                  # three teams of East1, all on 80 points
    pts[0, [a, b, c]] = 100
    rw[0, a], rw[0, b], rw[0, c] = 30, 30, 31          # c wins on regulation wins
    row[0, a], row[0, b] = 35, 36                      # then b beats a on ROW
    rank, *_ = SE.rank_seasons(teams, div, pts, rw, row, np.random.default_rng(0))
    assert rank[0, c] < rank[0, b] < rank[0, a]
