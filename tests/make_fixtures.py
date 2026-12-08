"""
Saves the bit-for-bit fixture: data/test_fixtures/run_scenario_small.npz (private; data/test_fixtures/ is gitignored).

Run ONCE, from the committed simulator code, before any change:
    /opt/anaconda3/envs/hockey/bin/python tests/make_fixtures.py
It refuses to overwrite an existing fixture, because the whole point is to remember what the code produced then.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scenarios  # noqa: E402

if __name__ == "__main__":
    if scenarios.FIXTURE.exists():
        sys.exit(f"{scenarios.FIXTURE} already exists; not overwriting it.")
    missing = [str(p) for p in scenarios.NEEDED if not p.exists()]
    if missing:
        sys.exit(f"missing private files: {missing}")
    arrays = scenarios.run_all()
    scenarios.FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(scenarios.FIXTURE, **arrays)
    print(f"saved {len(arrays)} arrays to {scenarios.FIXTURE}")
