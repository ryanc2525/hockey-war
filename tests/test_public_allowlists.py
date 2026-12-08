"""
Every public (tracked) data file passes its allowlist check, and each check really does refuse bad input.

Why: the live site may only show model outputs and NHL data, never raw MoneyPuck columns (CLAUDE.md rule 4).
The checks in src/public_*.py are the guard; these tests run them over every file in app_data/ and make sure
they fail when they should.
"""
import json

import pandas as pd
import pytest

from conftest import APP_DATA

import public_forecast as PF
import public_headshots as PH
import public_simulator as PS

FORECAST_DIRS = [APP_DATA / "forecast" / name for name in PF.snapshots(APP_DATA / "forecast")]


def test_there_are_forecast_snapshots():
    assert len(FORECAST_DIRS) >= 1


@pytest.mark.parametrize("folder", FORECAST_DIRS, ids=lambda p: p.name)
def test_forecast_snapshot_passes_allowlist(folder):
    assert sorted(p.name for p in folder.iterdir()) == sorted(PF.FILES)
    players = pd.read_csv(folder / "players.csv")
    teams = pd.read_csv(folder / "teams.csv")
    meta = json.loads((folder / "meta.json").read_text())
    assert PF.check_public(players.columns, PF.PLAYER_COLS, "players.csv")
    assert PF.check_public(teams.columns, PF.TEAM_COLS, "teams.csv")
    assert PF.check_public(meta.keys(), PF.META_KEYS, "meta.json")
    assert len(teams) == 32 and players["playerId"].is_unique


def test_forecast_check_refuses_extra_and_raw_stat_columns():
    with pytest.raises(ValueError, match="not on the allowlist"):
        PF.check_public(["playerId", "name", "secret"], PF.PLAYER_COLS, "players.csv")
    with pytest.raises(ValueError, match="raw-stat words"):
        PF.check_public(["playerId", "ixG"], PF.PLAYER_COLS + ["ixG"], "players.csv")   # even if allowlisted


def test_public_simulator_bundle_passes_allowlist():
    files = PS.check_public_simulator(APP_DATA / "simulator")
    assert "players.csv" in files and "updated/current/draws.npz" in files


def test_public_simulator_check_refuses_extra_file_and_column():
    folder = APP_DATA / "simulator"
    files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
             and not p.name.startswith(".")}
    with pytest.raises(ValueError, match="unexpected files"):
        PS.check_public_simulator({**files, "extra.csv": b"a\n1\n"})
    players = pd.read_csv(folder / "players.csv")
    players["icetime"] = 1.0
    with pytest.raises(ValueError):
        PS.check_public_simulator({**files, "players.csv": players.to_csv(index=False).encode()})


def test_draws_encoding_round_trips_exactly():
    import numpy as np
    rng = np.random.default_rng(0)
    z = rng.choice(rng.normal(size=50), size=(30, 400))       # few unique values per player, like the real draws
    back = PS.decode_draws(*PS.encode_draws(z))
    assert np.array_equal(back, z)


def test_headshots_pass_allowlist():
    assert PH.check_public_headshots(APP_DATA / "headshots.csv")


def test_headshots_check_refuses_bad_url_and_extra_column():
    h = pd.read_csv(APP_DATA / "headshots.csv")
    bad = h.copy()
    bad.loc[0, "headshot"] = "https://example.com/photo.png"
    with pytest.raises(ValueError, match="aren't an NHL photo URL"):
        PH.check_public_headshots(bad)
    with pytest.raises(ValueError, match="columns"):
        PH.check_public_headshots(h.assign(name="x"))


def test_cards_table_passes_allowlist():
    import player_card as PC
    cards = pd.read_csv(APP_DATA / "cards.csv")
    assert PC.check_app_table(cards)
    with pytest.raises(ValueError):
        PC.check_app_table(cards.assign(xGoalsFor=0.0))
