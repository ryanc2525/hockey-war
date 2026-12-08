"""
Local tier: the live site's situation, checked from this computer.

Makes a copy of exactly what git tracks at HEAD (git archive), checks it has no data (only data/README.md), and runs the public
tests there in a fresh Python process. So every page must load, and every public test pass, with only the tracked
files, as on Streamlit Community Cloud and GitHub. (Commit first: the copy is HEAD, not the working tree.)
"""
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import pytest

from conftest import ROOT

pytestmark = pytest.mark.local


def test_public_tier_passes_on_a_copy_without_data():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    with tempfile.TemporaryDirectory(prefix="hockey-public-") as tmp:
        tar_path = Path(tmp) / "head.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(tar_path), "HEAD"], cwd=ROOT, check=True)
        copy = Path(tmp) / "repo"
        with tarfile.open(tar_path) as t:
            t.extractall(copy, filter="data")
        # git tracks one file in data/, its README (what the folder holds and where it comes from). Nothing else.
        tracked_data = sorted(p.relative_to(copy).as_posix() for p in (copy / "data").rglob("*") if p.is_file()) \
            if (copy / "data").exists() else []
        assert tracked_data in ([], ["data/README.md"]), f"tracked files in data/: {tracked_data}"
        assert (copy / "tests" / "conftest.py").exists(), "commit the tests first: the copy is HEAD"
        env = {k: v for k, v in os.environ.items() if not k.startswith("HOCKEY_")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-m", "not private and not local"],
                           cwd=copy, env=env, capture_output=True, text=True, timeout=1800)
        assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
        assert " passed" in r.stdout
