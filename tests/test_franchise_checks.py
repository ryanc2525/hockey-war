"""
The Franchise page's lineup checks (franchise.check_overrides): every blocking error and every warning.

Errors stop a run (a lineup the simulator can't play); warnings let it go ahead (a strange but legal lineup).
Uses the public bundle (app_data/simulator/), so it runs on GitHub too.
"""
import pandas as pd
import pytest

import franchise as FR
import lineups as L

TEAM = "DET"


@pytest.fixture(scope="module")
def base(public_inputs):
    lu = FR.base_lineups(public_inputs)
    return lu, FR.lineup_table(lu, TEAM)


def _check(lu, table, **kw):
    return FR.check_overrides(lu, table, **kw)


def _set(table, slot, player_id):
    t = table.copy()
    t.loc[t["slot"] == slot, "playerId"] = player_id
    return t


def test_unchanged_lineup_has_no_errors_or_warnings(base):
    lu, t = base
    errors, warnings = _check(lu, t)
    assert errors == [] and warnings == []


def test_not_a_team(base):
    lu, t = base
    errors, _ = _check(lu, t.assign(team="ZZZ"))
    assert errors == ["ZZZ: not a team"]


def test_missing_or_doubled_slot(base):
    lu, t = base
    errors, _ = _check(lu, t[t["slot"] != "F7"])
    assert any("needs F1-F12, D1-D6, G1 and G2 once each; missing ['F7']" in e for e in errors)
    errors, _ = _check(lu, pd.concat([t, t[t["slot"] == "D2"]]))
    assert any("extra or twice ['D2']" in e for e in errors)


def test_player_listed_twice(base):
    lu, t = base
    f1 = t.loc[t["slot"] == "F1", "playerId"].iloc[0]
    errors, _ = _check(lu, _set(t, "F2", f1))
    assert any(e.startswith(f"{TEAM}: listed twice") for e in errors)


def test_player_from_another_team(base):
    lu, t = base
    other = lu[(lu["team"] == "TOR") & lu["dressed"] & (lu["group"] == "F")].iloc[0]
    errors, _ = _check(lu, _set(t, "F12", other["playerId"]))
    assert any(f"isn't in {TEAM}'s pool (he's TOR's)" in e for e in errors)


def test_player_not_in_any_pool(base):
    lu, t = base
    errors, _ = _check(lu, _set(t, "F12", 1))
    assert any("(not a pool player)" in e for e in errors)


def test_player_sitting_out(public_inputs, base):
    _, t = base
    f1 = int(t.loc[t["slot"] == "F1", "playerId"].iloc[0])
    lu_sit = FR.base_lineups(public_inputs, sit_out=[f1])
    errors, _ = FR.check_overrides(lu_sit, t, players=public_inputs["bundle"]["players"])
    assert any("(he's sitting out)" in e for e in errors)


def test_goalie_and_skater_cannot_trade_slots(base):
    lu, t = base
    t2 = FR.swap_slots(t, TEAM, "F1", "G1")
    errors, _ = _check(lu, t2)
    assert sum("goalies and skaters can't trade slots" in e for e in errors) == 2


def test_start_share_errors(base):
    lu, t = base
    errors, _ = _check(lu, t, goalie_share={"ZZZ": 0.5})
    assert errors == ["ZZZ: not a team (start share)"]
    errors, _ = _check(lu, t, goalie_share={TEAM: 1.5})
    assert errors == [f"{TEAM}: start share 1.5 must be between 0 and 1"]


def test_out_of_position_warning(base):
    lu, t = base
    errors, warnings = _check(lu, FR.swap_slots(t, TEAM, "F12", "D6"))
    assert errors == []
    assert sum("plays out of position" in w for w in warnings) == 2


def test_too_few_centers_warning(base):
    lu, t = base
    pool = lu.drop_duplicates("playerId").set_index("playerId")
    t2 = t.copy()
    centers = [s for s, p in zip(t["slot"], t["playerId"]) if s.startswith("F") and bool(pool.at[p, "natural_center"])]
    assert len(centers) >= L.N_CENTERS
    for slot, d_slot in zip(centers, ["D1", "D2", "D3", "D4", "D5", "D6"]):
        t2 = FR.swap_slots(t2, TEAM, slot, d_slot)
    _, warnings = _check(lu, t2)
    assert any("natural centers among the forwards" in w for w in warnings)


def test_call_up_warning(base):
    lu, t = base
    mine = lu[(lu["team"] == TEAM) & ~lu["dressed"] & lu["status"].isin(L.AHL_STATUSES) & (lu["group"] == "D")]
    assert len(mine), "Detroit should have an AHL defenseman in its pool"
    errors, warnings = _check(lu, _set(t, "D6", mine["playerId"].iloc[0]))
    assert errors == []
    assert any(w.startswith(f"{TEAM}: call-ups dressed:") for w in warnings)


def test_apply_overrides_refuses_an_error(public_inputs, base):
    lu, t = base
    with pytest.raises(ValueError, match="can't be used"):
        FR.apply_overrides(lu, public_inputs["bundle"], t.assign(team="ZZZ"))
