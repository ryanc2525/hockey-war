"""
Guard for notebook 29 (the weekly refresh).

On Dec 8, 2026 its section 12 (the public simulator and headshots export) was lost once to a stale Jupyter save
and had to be restored. This test fails if the notebook ever again loses a code cell that calls:
    public_forecast.export_public, public_simulator.export_public_simulator, public_headshots.export_headshots.
It reads the code (with Python's own parser), so it finds the calls whatever short name the module is imported
as (PF, PS, PH today).
"""
import ast
import json
import re

from conftest import ROOT

NOTEBOOK = ROOT / "notebooks" / "29_weekly_refresh.ipynb"
REQUIRED = [("public_forecast", "export_public"), ("public_simulator", "export_public_simulator"),
            ("public_headshots", "export_headshots")]


def _code_cells():
    nb = json.loads(NOTEBOOK.read_text())
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            src = "".join(cell["source"])
            # IPython lines (%magic, !shell) aren't Python; blank them so the parser can read the rest
            yield "\n".join("" if re.match(r"\s*[%!]", line) else line for line in src.splitlines())


def _calls(cells):
    """Every (module, function) called as alias.function(...), with aliases from the notebook's imports."""
    trees = [ast.parse(src) for src in cells]
    alias = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    alias[a.asname or a.name] = a.name
    found = set()
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id in alias:
                found.add((alias[node.func.value.id], node.func.attr))
    return found


def test_notebook29_still_exports_the_public_files():
    found = _calls(list(_code_cells()))
    missing = [f"{m}.{f}" for m, f in REQUIRED if (m, f) not in found]
    assert not missing, f"notebook 29 lost the cell(s) calling {missing}; restore them from git history"


def test_guard_notices_a_missing_cell():
    cells = [c for c in _code_cells() if "export_headshots" not in c]
    found = _calls(cells)
    assert ("public_headshots", "export_headshots") not in found
