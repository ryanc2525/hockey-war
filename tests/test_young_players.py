"""src/young_players.py (notebook 39, research only): the rookie rule, draft tiers, flag metrics, the bootstrap
and the part 3 regressions, on small made-up data (public tier: no data/ needed)."""
import numpy as np
import pandas as pd
import pytest

import young_players as YP


def _careers(rows):
    return pd.DataFrame(rows, columns=["playerId", "season", "league", "gp", "group"]).assign(
        goals=0, assists=0, points=0)


def _bios(rows):
    return pd.DataFrame(rows, columns=["playerId", "birth_date", "draft_overall", "draft_round"])


def test_rookie_rule_prorates_short_seasons_and_caps_age():
    careers = _careers([
        (1, 2010, "NHL", 10, "F"), (1, 2011, "NHL", 45, "F"),      # rookie 2011, 10 games before
        (2, 2012, "NHL", 24, "D"),                                    # 24 of 48 games: a rookie season
        (3, 2012, "NHL", 23, "F"), (3, 2013, "NHL", 39, "F"),      # never 40 (or 24 in 2012)
        (4, 2015, "NHL", 60, "F"),                                    # too old (26 on Feb 1, 2016)
        (5, 2015, "AHL", 70, "F"), (5, 2016, "NHL", 82, "F"),      # AHL games don't count
        (6, 2026, "NHL", 50, "F"),                                    # after the last complete season
    ])
    bios = _bios([(1, "1990-05-01", 5, 1), (2, "1992-01-15", np.nan, np.nan), (3, "1993-03-01", 40, 2),
                  (4, "1989-12-01", 100, 4), (5, "1995-06-01", 15, 1), (6, "2005-01-01", 1, 1)])
    r = YP.rookie_table(careers, bios).set_index("playerId")
    assert sorted(r.index) == [1, 2, 5]
    assert r.loc[1, "rookie_season"] == 2011 and r.loc[1, "prior_gp"] == 10
    assert r.loc[2, "rookie_season"] == 2012 and r.loc[2, "tier"] == "undrafted" and r.loc[2, "undrafted"] == 1
    assert r.loc[5, "rookie_season"] == 2016 and r.loc[5, "tier"] == "11 to end of round 1"
    assert r.loc[1, "rookie_age"] == 21                     # Feb 1, 2012, born May 1990
    assert r.loc[1, "log_pick"] == pytest.approx(np.log(5))


@pytest.mark.parametrize("pick,rnd,tier", [(1, 1, "top 10"), (10, 1, "top 10"), (11, 1, "11 to end of round 1"),
                                           (32, 1, "11 to end of round 1"), (33, 2, "rounds 2-3"),
                                           (96, 3, "rounds 2-3"), (97, 4, "rounds 4+"), (201, 7, "rounds 4+"),
                                           (np.nan, np.nan, "undrafted")])
def test_draft_tier(pick, rnd, tier):
    assert YP.draft_tier(pick, rnd) == tier


def test_auc_and_average_precision_known_values():
    y = np.array([0, 0, 1, 1])
    assert YP.auc(y, [0.1, 0.4, 0.35, 0.8]) == pytest.approx(0.75)
    assert YP.auc(y, [0.1, 0.2, 0.3, 0.4]) == pytest.approx(1.0)
    assert YP.average_precision(y, [0.1, 0.4, 0.35, 0.8]) == pytest.approx((1 + 2 / 3) / 2)
    m = YP.flag_metrics(y, [0.1, 0.4, 0.35, 0.8], threshold=0.3)
    assert m["n_flagged"] == 3 and m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(1.0)
    assert m["base_rate"] == 0.5


def test_boot_stat_resamples_players_and_brackets_the_point():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"playerId": np.repeat(np.arange(200), 2), "x": rng.normal(1.0, 1.0, 400)})
    pt, lo, hi, failed = YP.boot_stat(df, lambda f: f["x"].mean(), n_boot=300, seed=1)
    assert failed == 0 and lo[0] < pt[0] < hi[0]
    assert 0.6 < pt[0] < 1.4


def test_anchoring_fit_recovers_known_coefficients():
    rng = np.random.default_rng(3)
    n = 3000
    df = pd.DataFrame({"playerId": np.arange(n), "group": rng.choice(["F", "D"], n),
                       "perf": rng.normal(0, 1, n), "log_pick": np.log(rng.integers(1, 220, n)),
                       "age": rng.integers(19, 26, n).astype(float), "year": rng.integers(1, 4, n),
                       "season": rng.integers(2010, 2015, n)})
    df["undrafted"] = 0.0
    df["D"] = (df["group"] == "D").astype(float)
    df["y"] = 0.5 * df["perf"] - 0.2 * df["log_pick"] + rng.normal(0, 0.1, n)
    c = YP.anchoring_fit(df, "perf", ["y"], standardize=False)["y"]
    assert c["perf"] == pytest.approx(0.5, abs=0.01)
    assert c["log_pick"] == pytest.approx(-0.2, abs=0.01)


def test_standardize_within_groups():
    z = YP.standardize_within([1.0, 2.0, 3.0, 10.0, 20.0, 30.0], ["F", "F", "F", "D", "D", "D"])
    assert np.allclose(z, [-1, 0, 1, -1, 0, 1])
