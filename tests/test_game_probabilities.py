"""
simulate.game_probabilities gives each game's chances exactly (no simulation). Two checks:
  1. the chances add up: home win + away win = 1, and regulation + overtime pieces fit together;
  2. they match a big simulation of the same game (simulate_game) within random noise.
"""
import json

import numpy as np
import pytest

from conftest import APP_DATA

import simulate as S


@pytest.fixture(scope="module")
def game_settings(public_bundle):
    return public_bundle["game"]


EDGES = [-1.0, -0.3, 0.0, 0.25, 0.8]


def test_chances_sum_to_one(game_settings):
    p = S.game_probabilities(np.array(EDGES), game_settings)
    assert np.allclose(p["home_win"] + p["away_win"], 1.0, atol=1e-12)
    assert np.allclose(p["home_reg"] + p["away_reg"] + p["ot"], 1.0, atol=1e-12)
    assert ((p["home_win"] > 0) & (p["home_win"] < 1)).all()
    assert np.all(np.diff(p["home_win"]) > 0)          # a bigger home edge always means a better home chance


@pytest.mark.parametrize("edge", EDGES)
def test_chances_match_a_big_simulation(game_settings, edge):
    n = 400_000
    p = S.game_probabilities(edge, game_settings)
    # simulate_game applies a_s x (home skater - away skater); this puts exactly `edge` on the home side
    hg, ag, ot, home_won = S.simulate_game(edge / game_settings["a_s"], 0.0, 0.0, 0.0, game_settings, n=n, seed=17)
    for simulated, exact in [(home_won.mean(), p["home_win"][0]), (ot.mean(), p["ot"][0])]:
        se = np.sqrt(exact * (1 - exact) / n)
        assert abs(simulated - exact) < 4 * se, (edge, simulated, exact, se)
