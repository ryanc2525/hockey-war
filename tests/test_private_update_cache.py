"""
Private tier (needs data/): every update cache (data/simulator_2026-27/updated/<date>/) still reproduces its
forecast log entry (data/forecast_log/<date>/), using only the entry's saved evidence and the frozen settings.

These are the same steps as refresh.build_update_cache, but nothing is written: the rebuilt numbers are compared
with the entry's players.csv (to 1e-9) and teams.csv (exactly), and the rebuilt draws and team bonus with the
cache's own files (exactly). About 30 seconds per entry.
"""
import json

import numpy as np
import pandas as pd
import pytest

from conftest import DATA, need

pytestmark = pytest.mark.private

LOG = DATA / "forecast_log"
BUNDLE = DATA / "simulator_2026-27"
TRADES = DATA / "trades_2026-27.csv"
CACHES = sorted(p.name for p in (BUNDLE / "updated").iterdir() if p.is_dir() and not p.name.startswith(".")) \
    if (BUNDLE / "updated").exists() else []


@pytest.fixture(scope="module")
def frozen():
    need(LOG / "settings.json", DATA / "dev_residuals.csv", DATA / "dev_ranges.csv", TRADES, BUNDLE / "settings.json")
    import refresh as R
    import simulate as S
    settings = R.load_settings(LOG / "settings.json")
    fit = S.draw_inputs(pd.read_csv(DATA / "dev_residuals.csv"), pd.read_csv(DATA / "dev_ranges.csv"),
                        center_pools=True)["fit"]
    return settings, fit


@pytest.mark.parametrize("date", CACHES or ["none"])
def test_update_cache_reproduces_its_entry(frozen, date):
    need(LOG / date / "metadata.json", BUNDLE / "updated" / date / "draws.npz")
    import refresh as R
    import season as SE
    settings, fit = frozen
    entry = LOG / date
    meta = json.loads((entry / "metadata.json").read_text())
    assert meta["settings"] == settings
    through, start = meta["evidence_through"], meta["start"]
    B = SE.load_bundle(BUNDLE, TRADES)
    results, real_games = R.read_evidence(entry)
    Bn = R.with_evidence(B, results, real_games, through, start)
    trades = list(meta["trades_applied"])
    sit = [int(s["playerId"]) for s in meta["sit_out"]]
    lineup = R.reality_lineup(Bn, trades, sit)
    P, left = R.player_table(Bn, lineup, start, None)
    U, Z = R.player_update(P, settings, fit, B["pools"])
    bonus, runs = R.team_bonus_update(Bn, B, start, trades, sit, P, Z, left, settings)
    updated = {"playerId": P["playerId"].to_numpy(), "z": Z, "bonus": bonus.to_dict()}
    run = SE.run_scenario(Bn, start_date=start, trade_ids=trades, sit_out=sit, n_sims=meta["n_sims"],
                          seed=meta["seed"], stat_lines=True, updated=updated)
    lines, _ = SE.season_lines(run, Bn)
    players = R.player_entry(P, U, U, runs["bonus0"], bonus, through, settings, lines, lines).set_index("playerId")
    teams = R.team_entry(run, run, runs["bonus0"], bonus).set_index("team")

    old_p = pd.read_csv(entry / "players.csv", **R.EXACT).set_index("playerId")
    old_t = pd.read_csv(entry / "teams.csv", **R.EXACT).set_index("team")
    assert set(players.index) == set(old_p.index) and set(teams.index) == set(old_t.index)
    for c in R.PLAYER_CHECK:
        new, old = players[c].reindex(old_p.index), old_p[c]
        assert (new.isna() == old.isna()).all(), c
        assert float((new - old).abs().fillna(0).max()) <= 1e-9, c
    for c in R.TEAM_CHECK:
        assert (teams[c].reindex(old_t.index).to_numpy() == old_t[c].to_numpy()).all(), c

    cache = BUNDLE / "updated" / date
    with np.load(cache / "draws.npz") as f:
        assert np.array_equal(f["playerId"], updated["playerId"])
        assert np.array_equal(f["z"], Z)
    saved_bonus = json.loads((cache / "bonus.json").read_text())
    assert saved_bonus == {t: float(v) for t, v in updated["bonus"].items()}
