"""
Private tier (needs data/): the simulator's default results have not changed, bit for bit.

tests/make_fixtures.py saved three small fixed-seed runs from the committed code BEFORE Autonomous Run 1 changed
anything (data/test_fixtures/run_scenario_small.npz). Rerunning them now must give exactly the same arrays. Any
add-only option added later must leave the defaults alone, and this is the proof.
"""
import hashlib
import json

import numpy as np
import pytest

from conftest import need
import scenarios

pytestmark = pytest.mark.private


def test_run_scenario_defaults_match_the_saved_fixture():
    need(scenarios.FIXTURE, *scenarios.NEEDED)
    saved = np.load(scenarios.FIXTURE, allow_pickle=True)   # our own file: text columns (names, teams) are object arrays
    now = scenarios.run_all()
    assert sorted(saved.files) == sorted(now)
    different = [k for k in now if not np.array_equal(saved[k], now[k])]
    assert not different, f"changed: {different}"


def test_bundle_files_match_the_update_caches_record():
    """The private bundle is never rewritten: its files still hash to what every cache recorded."""
    caches = sorted(p for p in (scenarios.BUNDLE / "updated").iterdir() if p.is_dir()) \
        if (scenarios.BUNDLE / "updated").exists() else []
    need(*[c / "meta.json" for c in caches] or [scenarios.BUNDLE / "updated"])
    for c in caches:
        recorded = json.loads((c / "meta.json").read_text())["bundle_sha256"]
        for name, sha in recorded.items():
            assert hashlib.sha256((scenarios.BUNDLE / name).read_bytes()).hexdigest() == sha, (c.name, name)
