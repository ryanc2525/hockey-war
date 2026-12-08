"""
Small, fixed-seed simulator runs used by the bit-for-bit test (tests/test_private_bitforbit.py) and by
tests/make_fixtures.py, which saved their results once, from the committed code, before anything else changed.

Each scenario returns a dict of plain numpy arrays, so the test can compare them with np.array_equal.
Needs the PRIVATE bundle (data/simulator_2026-27/) and data/trades_2026-27.csv. Reads only; writes nothing.
"""
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

BUNDLE = ROOT / "data" / "simulator_2026-27"
TRADES = ROOT / "data" / "trades_2026-27.csv"
CACHE = BUNDLE / "updated" / "2026-11-30"
FIXTURE = ROOT / "data" / "test_fixtures" / "run_scenario_small.npz"
NEEDED = [BUNDLE / "players.csv", BUNDLE / "schedule.csv", BUNDLE / "settings.json", BUNDLE / "scoring.csv",
          BUNDLE / "scoring.json", TRADES, CACHE / "draws.npz"]


def _table_arrays(prefix, table, out):
    """Every numeric column of a result table, as float arrays named <prefix>.<column>."""
    for col in table.columns:
        values = table[col]
        if values.dtype.kind in "biuf":
            out[f"{prefix}.{col}"] = values.to_numpy(dtype=float)
        else:
            out[f"{prefix}.{col}"] = values.astype(str).to_numpy()


def run_all():
    """Three small runs with every default left alone except n_sims and seed. Returns {name: array}."""
    import season as SE
    import refresh as R

    out = {}
    B = SE.load_bundle(BUNDLE, TRADES)

    # 1. Opening night, preseason ratings, the defaults (team results only).
    r = SE.run_scenario(B, n_sims=300, seed=7)
    out["opening.points"] = r["points"]
    _table_arrays("opening.table", r["table"], out)

    # 2. Opening night with stat lines (goals and assists per skater, goalie decisions).
    r = SE.run_scenario(B, n_sims=200, seed=11, stat_lines=True)
    out["stats.points"] = r["points"]
    _table_arrays("stats.skaters", r["skaters"], out)
    _table_arrays("stats.goalies", r["goalies"], out)

    # 3. From the 2026-11-30 update cache: real results locked in, updated draws and team bonus.
    Bn, upd, meta = R.load_update_cache(CACHE, B, BUNDLE)
    r = SE.run_scenario(Bn, start_date=meta["start"], trade_ids=meta["trades_applied"],
                        sit_out=[int(s) if not isinstance(s, dict) else int(s["playerId"]) for s in meta["sit_out"]],
                        n_sims=200, seed=28, stat_lines=True, updated=upd)
    out["updated.points"] = r["points"]
    _table_arrays("updated.table", r["table"], out)
    _table_arrays("updated.skaters", r["skaters"], out)
    return out
