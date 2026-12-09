"""
Every stat the site shows has a plain-language help entry (src/public_help.py, Autonomous Run 2 step 1).

How: the pages are run with HOCKEY_HELP_STRICT=1, which makes public_help.with_help (and the Latest forecast's
column_help) raise on any table header without an entry, and then every table's column settings are read back
from Streamlit and must carry help text. The card and compare labels are checked from player_card's own row lists
(and again on the rendered card in tests/test_card_html.py). The goalie stats are checked in tests/test_goalies.py.
"""
import json
import os
import re

import pytest

import player_card as PC
import public_help as H
from conftest import DATA, ROOT, need
from test_app_pages import run_page


@pytest.fixture(autouse=True)
def strict(monkeypatch):
    monkeypatch.setenv("HOCKEY_HELP_STRICT", "1")


def assert_every_table_has_help(at):
    assert not at.exception, [e.value for e in at.exception]
    seen = 0
    for d in at.dataframe:
        cfg = json.loads(d.proto.columns or "{}")
        cols = d.value.data.columns if hasattr(d.value, "data") and hasattr(d.value.data, "columns") else d.value.columns
        for c in cols:
            assert cfg.get(str(c), {}).get("help"), f"no hover help on column {c!r} (table {list(cols)})"
            seen += 1
    return seen


def test_card_and_compare_labels_have_help():
    labels = [lab for _, rows in PC.SECTIONS for _, lab, _, _ in rows]
    labels += [lab for col, lab, _ in PC.EDGE_ROWS if col not in PC.HIDDEN_ROWS]
    labels += ["WAR", "GP", "G", "A", "P", "TOI/GP", "Percentile", "Unblocked shots",
               "Goals per unblocked attempt", "Attacking half", "Offensive zone shots", "Shot map"]
    missing = [lab for lab in labels if not H.help_for(lab, "card")]
    assert not missing


def test_help_texts_are_plain():
    for k, v in H.HELP.items():
        assert v and v.strip() == v, k
        assert "—" not in v, f"em dash in {k}"


def test_with_help_strict_raises_and_keeps_settings():
    import streamlit as st
    cfg = H.with_help(["Player", "G"], {"G": st.column_config.NumberColumn("G", format="%d")}, context="sim")
    assert cfg["G"]["type_config"]["format"] == "%d" and cfg["G"]["help"] == H.HELP["sim:G"]
    with pytest.raises(KeyError):
        H.with_help(["Player", "not a stat"], strict=True)


def test_almanac_and_latest_forecast_tables():
    at = run_page("app_pages/almanac.py")
    assert_every_table_has_help(at)
    at = run_page("app_pages/forecast.py")
    assert assert_every_table_has_help(at) > 20        # Standings is HTML; Team, Players and the report card are tables


def test_latest_forecast_goalies_view():
    at = run_page("app_pages/forecast.py")
    at.radio(key="lf_pos").set_value("Goalies").run()
    assert assert_every_table_has_help(at) > 5


def test_simulator_one_season_and_many():
    at = run_page("app_pages/forecast.py")
    if not any(r.key == "sim_mode" for r in at.radio):
        pytest.skip("no simulator bundle")
    modes = at.radio(key="sim_mode").options
    at.radio(key="sim_mode").set_value(modes[0]).run()
    at.button(key="sim_run").click().run()
    assert any(s.value == "Final standings" for s in at.subheader)
    assert_every_table_has_help(at)
    at.radio(key="sim_mode").set_value(modes[1]).run()
    at.button(key="sim_run").click().run()
    assert any(s.value.startswith("Standings: averages") for s in at.subheader)
    assert_every_table_has_help(at)


def test_franchise_tables():
    at = run_page("app_pages/franchise.py")
    if not any(b.key == "fr_play" for b in at.button):
        pytest.skip("no simulator bundle")
    assert_every_table_has_help(at)                        # Lines tab: scratched / available
    at.button(key="fr_play").click().run()
    assert_every_table_has_help(at)                        # Season tab: standings, leaders, goalies
    boxes = [b for b in at.button if b.key and b.key.startswith("fr_box_")]
    if boxes:
        boxes[-1].click().run()                            # a box score (a simulated game)
        assert_every_table_has_help(at)
    at.button(key="fr_impact").click().run()
    assert_every_table_has_help(at)


@pytest.mark.private
def test_franchise_progression_tables():
    need(DATA / "ratings_2026-27.csv")
    at = run_page("app_pages/franchise.py")
    at.button(key="fr_play").click().run()
    at.button(key="fr_prog_btn").click().run()
    assert_every_table_has_help(at)


def test_every_dataframe_call_goes_through_help():
    """No page calls st.dataframe without the help settings (a static check of the source, for tables the runs above
    can't reach)."""
    for page in ["simulator.py", "franchise.py"]:
        src = (ROOT / "app_pages" / page).read_text()
        assert not re.search(r"\b(st|col|c)\.dataframe\(", src), page
    src = (ROOT / "app_pages" / "latest_forecast.py").read_text()
    for m in re.finditer(r"st\.dataframe\((.*?)\n", src):
        assert "column_config" in src[m.start():m.start() + 400]
