"""
Accent-blind search (src/public_search.py, Autonomous Run 2 step 1): the matching rule, then every page's player
search, run the way Streamlit runs it (AppTest through app.py).

"stu", "stutzle", "Stü" and "STÜTZLE" must all find Tim Stützle, "lafreniere" must find Alexis Lafrenière, and the
list must show the real spelling (with the accent), never a plain-letter alias.
"""
import pytest

import public_search as PS
from conftest import APP_DATA, DATA, need
from test_app_pages import run_page

STUTZLE_QUERIES = ["stu", "stutzle", "Stü", "STÜTZLE"]
STUTZLE, LAFRENIERE = 8482116, 8482109


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("query", STUTZLE_QUERIES + ["tim stu", "STUTZLE TIM", "  stü  "])
def test_queries_find_stutzle(query):
    assert PS.matches(query, "Tim Stützle")


def test_fold_removes_accents_on_both_sides():
    assert PS.fold("STÜTZLE") == PS.fold("stutzle") == "stutzle"
    assert PS.fold("Alexis Lafrenière") == "alexis lafreniere"
    assert PS.matches("lafreniere", "Alexis Lafrenière")
    assert PS.matches("Lafrenière", "Alexis Lafreniere")          # an accented query finds a plain name too
    assert PS.matches("nygard", "Michael Brandsegg-Nygård")
    assert PS.matches("maatta", "Olli Määttä")


def test_non_matches_and_empty_query():
    assert not PS.matches("stx", "Tim Stützle")
    assert not PS.matches("tim zz", "Tim Stützle")                 # every word must match
    assert PS.matches("", "Tim Stützle") and PS.matches("   ", "anyone")
    names = {1: "Tim Stützle", 2: "Tim Stone", 3: "Connor McDavid"}
    assert PS.filter_options("", list(names), names.get) == [1, 2, 3]   # empty search: the whole list, same order
    assert PS.filter_options("tim st", list(names), names.get) == [1, 2]
    assert PS.filter_options("zzz", list(names), names.get) == []


# ---------------------------------------------------------------------------
# Every page
# ---------------------------------------------------------------------------
def _search(at, key, query):
    at.text_input(key=f"{key}_q").input(query).run()
    assert not at.exception, [e.value for e in at.exception]
    return at.selectbox(key=key)


def _labels(box):
    return [str(o) for o in box.options]


@pytest.mark.parametrize("query", STUTZLE_QUERIES)
def test_almanac_search(query):
    at = run_page("app_pages/almanac.py")
    box = _search(at, "a_player", query)
    labels = _labels(box)
    assert any(l.startswith("Tim Stützle  (OTT") for l in labels), labels[:5]
    assert not any("Stutzle" in l for l in labels)                       # the real spelling only, no alias
    assert all(PS.matches(query, l) for l in labels)                      # nothing that doesn't match


def test_almanac_search_lafreniere_no_match_and_pick():
    at = run_page("app_pages/almanac.py")
    box = _search(at, "a_player", "lafreniere")
    assert any(l.startswith("Alexis Lafrenière") for l in _labels(box))
    at.text_input(key="a_player_q").input("qqqzzz").run()
    assert not at.exception
    assert not [b for b in at.selectbox if b.key == "a_player"]           # no list when nothing matches
    assert any("No player matches" in c.value for c in at.caption)
    box = _search(at, "a_player", "stutzle")                              # a single match is picked for you
    assert box.value == STUTZLE
    assert any(b.label == "Season" for b in at.selectbox)


def test_compare_search():
    at = run_page("app_pages/almanac.py")
    _search(at, "a_player", "mcdavid")
    at.toggle(key="compare").set_value(True).run()
    for query in STUTZLE_QUERIES:
        box = _search(at, "b_player", query)
        assert any(l.startswith("Tim Stützle  (OTT") for l in _labels(box))
    box = _search(at, "b_player", "lafreniere")
    assert any(l.startswith("Alexis Lafrenière") for l in _labels(box))


@pytest.mark.parametrize("query", STUTZLE_QUERIES + ["lafreniere"])
def test_latest_forecast_leaderboard_search(query):
    at = run_page("app_pages/forecast.py")
    at.text_input(key="lf_name").input(query).run()
    assert not at.exception, [e.value for e in at.exception]
    want = "Alexis Lafrenière" if query == "lafreniere" else "Tim Stützle"
    tables = [d.value for d in at.dataframe if "So far" in getattr(d.value, "columns", [])]   # the leaderboard
    assert tables and any(want in set(t["Player"]) for t in tables)
    assert all(PS.matches(query, n) for t in tables for n in t["Player"])


def test_latest_forecast_leaderboard_no_match():
    at = run_page("app_pages/forecast.py")
    at.text_input(key="lf_name").input("qqqzzz").run()
    assert not at.exception
    assert any("No player matches" in c.value for c in at.caption)


@pytest.mark.private
@pytest.mark.parametrize("query", STUTZLE_QUERIES + ["lafreniere"])
def test_forecast_players_tab_search(query):
    need(DATA / "forecast_table_2026-27.csv")
    at = run_page("app_pages/forecast.py")
    box = _search(at, "forecast_player", query)
    want = "Alexis Lafrenière" if query == "lafreniere" else "Tim Stützle"
    assert any(l.startswith(want) for l in _labels(box)), _labels(box)[:5]
    # the real spellings only ("Tommy Lafreniere" is a different player, whose NHL name has no accent)
    assert not any("Tim Stutzle" in l or "Alexis Lafreniere" in l for l in _labels(box))


@pytest.mark.parametrize("query", STUTZLE_QUERIES)
def test_franchise_picker_search(query):
    at = run_page("app_pages/franchise.py")
    if not any(b.key == "fr_team" for b in at.selectbox):
        pytest.skip("Franchise page has no bundle here")
    at.selectbox(key="fr_team").set_value("OTT").run()
    assert not at.exception, [e.value for e in at.exception]
    keys = [t.key for t in at.text_input if t.key and t.key.startswith("fr_pick_F") and t.key.endswith("_q")]
    assert keys
    hits = 0
    for k in keys[:3]:                                  # Stützle can't be offered in his own slot; 3 slots cover it
        at.text_input(key=k).input(query).run()
        assert not at.exception, [e.value for e in at.exception]
        boxes = [b for b in at.selectbox if b.key == k[:-2]]
        if not boxes:                                   # nobody matches in this slot (his own): the no-match note shows
            assert any("No player matches" in c.value for c in at.caption)
            continue
        labels = _labels(boxes[0])
        assert not any("Stutzle" in l for l in labels)
        hits += any(l.startswith("Tim Stützle (") for l in labels)
    assert hits >= 2
