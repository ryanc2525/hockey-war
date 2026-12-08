"""
Box scores (boxscore.split_story): a simulated season's goals and assists are handed out game by game.
Checks: every total stays exact, a scorer never assists his own goal, and a goal's two assists are two different
players. Uses the public bundle, so it runs on GitHub too.
"""
import numpy as np
import pandas as pd
import pytest

import boxscore as BX
import franchise as FR


@pytest.fixture(scope="module")
def story_and_split(public_inputs):
    story = FR.story(public_inputs, "DET", n_games=12, seed=5)
    return story, BX.split_story(story, seed=9)


def test_goal_totals_are_exact(story_and_split):
    story, split = story_and_split
    sim = BX.story_games(story)
    goals = split["goals"]
    pg = split["player_games"]
    simulated = pg[(pg["kind"] == "simulated") & (pg["position"] != "G")]
    for side in ["home", "away"]:
        gf = sim.set_index("game_id")[f"{side}_gf"]
        team = sim.set_index("game_id")[side]
        per_game = goals.groupby(["game_id", "team"]).size()
        got = [per_game.get((g, team[g]), 0) for g in sim["game_id"]]
        assert got == gf.astype(int).tolist()                       # every game: goal list = team goals
        player_sum = simulated.groupby(["game_id", "team"])["g"].sum()
        assert [player_sum.get((g, team[g]), 0) for g in sim["game_id"]] == got   # player lines = team goals
    rs = story["range_skaters"].set_index("playerId")
    season_g = simulated.groupby("playerId")["g"].sum().reindex(rs.index, fill_value=0)
    season_a = simulated.groupby("playerId")["a"].sum().reindex(rs.index, fill_value=0)
    assert (season_g == rs["sim_g"].astype(int)).all()               # every player's goal total is exact
    exact = [t for t, how in split["assists_how"].items() if how != "impossible"]
    sel = rs["team"].isin(exact)
    assert (season_a[sel] == rs.loc[sel, "sim_a"].astype(int)).all()  # and his assist total


def test_scorer_never_assists_himself_and_assisters_differ(story_and_split):
    _, split = story_and_split
    g = split["goals"]
    assert len(g) > 0
    for col in ["assist1", "assist2"]:
        has = g[col].notna()
        assert (g.loc[has, col] != g.loc[has, "scorer"]).all()
    both = g["assist1"].notna() & g["assist2"].notna()
    assert (g.loc[both, "assist1"] != g.loc[both, "assist2"]).all()
    assert not (g["assist1"].isna() & g["assist2"].notna()).any()   # a second assist needs a first


@pytest.mark.parametrize("seed", range(20))
def test_assign_assists_rules_on_random_inputs(seed):
    rng = np.random.default_rng(seed)
    players = list(range(1, 9))
    scorer = rng.choice(players, size=rng.integers(5, 30))
    assists = {p: int(rng.integers(0, 6)) for p in players}
    total = sum(assists.values())
    if total > 2 * len(scorer):                                       # more assists than slots: trim
        for p in players:
            assists[p] = min(assists[p], 1)
    mix = {"p0": 0.1, "p1": 0.3, "p2": 0.6}
    out, how, moved = BX.assign_assists(scorer, assists, mix, rng)
    for j, who in out.items():
        assert len(who) <= 2
        assert scorer[j] not in who
        assert len(set(who)) == len(who)
    if how != "impossible":
        given = pd.Series([p for who in out.values() for p in who]).value_counts()
        for p, a in assists.items():
            assert given.get(p, 0) == a
