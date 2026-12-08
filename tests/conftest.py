"""
Shared setup for every test.

Two tiers:
  - public tests use only files git tracks (what GitHub and the live site have);
  - private tests (@pytest.mark.private) need data/; they call need(...) and skip cleanly when a file is missing.
Run everything:          /opt/anaconda3/envs/hockey/bin/python -m pytest
Run the public tier:     /opt/anaconda3/envs/hockey/bin/python -m pytest -m "not private and not local"
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
APP_DATA = ROOT / "app_data"
DATA = ROOT / "data"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# src/ first, so `import franchise` finds src/franchise.py (not the page app_pages/franchise.py)
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# No test ever calls the NHL: the Latest forecast's live "Today" record reads a small made-up file instead.
# This has to happen before any page module is imported (they read it once, at import).
os.environ["HOCKEY_STANDINGS_URL"] = (FIXTURES / "standings.json").as_uri()


def need(*paths):
    """Skip the calling test (cleanly) if any of these files or folders is missing."""
    missing = [str(Path(p).relative_to(ROOT)) if str(p).startswith(str(ROOT)) else str(p)
               for p in paths if not Path(p).exists()]
    if missing:
        pytest.skip(f"private files missing: {missing}")


@pytest.fixture(scope="session")
def public_bundle():
    """The public simulator bundle (app_data/simulator/), loaded once."""
    import season as SE
    d = APP_DATA / "simulator"
    return SE.load_bundle(d, d / "trades.csv")


@pytest.fixture(scope="session")
def public_inputs():
    """Franchise inputs from the public bundle, with its update cache, from the cache's own start date."""
    import json
    import franchise as FR
    d = APP_DATA / "simulator"
    start = json.loads((d / "updated" / "current" / "meta.json").read_text())["start"]
    return FR.load_inputs(d, d / "trades.csv", start, use_update=True, cache_root=d / "updated")
