"""
Sorting on the Latest forecast page (Autonomous Run 2, step 6).

The team roster and the Players leaderboard open sorted by real points so far, then projected points; every
"50 (40-60)" column (and the leaderboard's "So far" G-A-P) holds a NUMBER and only shows text, through a pandas
Styler (latest_forecast.shown_as), so clicking a header sorts by the number. Checked in the browser by clicking
headers (RUN_LOG_2.md, step 6); here: the default order for Detroit and 3 more teams, the columns' number types,
and the text each cell shows.
"""
import re
import sys

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from app_pages.latest_forecast import shown_as, proj_text            # noqa: E402

TEAMS = ["DET", "BOS", "EDM", "NSH"]
RANGE = re.compile(r"^\d+(\.\d)? \(\d+-\d+\)$")


def _non_increasing(pairs):
    pairs = [(a, -np.inf if pd.isna(b) else b) for a, b in pairs]
    return all(pairs[i] >= pairs[i + 1] for i in range(len(pairs) - 1))


def _roster(at):
    return [d.value for d in at.dataframe if "Proj P" in getattr(d.value, "columns", []) and "Pos" in d.value.columns
            and "Team" not in d.value.columns][0]


@pytest.mark.parametrize("team", TEAMS)
def test_roster_default_order_and_numbers(team):
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    at.selectbox(key="lf_team").select(team).run()
    assert not at.exception
    t = _roster(at)
    assert len(t) >= 15
    assert _non_increasing(list(zip(t["P"], t["Proj P"]))), t[["Player", "P", "Proj P"]].head(10)
    assert (t["P"] == t["G"] + t["A"]).all()
    for c in ["Proj G", "Proj A", "Proj P"]:
        assert pd.api.types.is_float_dtype(t[c]), c                 # a number, so it sorts as a number


def test_leaderboard_default_order_and_numbers():
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    t = [d.value for d in at.dataframe if "So far" in getattr(d.value, "columns", [])][0]
    assert len(t) > 500
    assert _non_increasing(list(zip(t["So far"], t["Proj P"])))
    for c in ["So far", "Proj G", "Proj A", "Proj P"]:
        assert pd.api.types.is_numeric_dtype(t[c]), c


def test_shown_as_keeps_numbers_and_shows_text():
    df = pd.DataFrame({"Player": ["A", "B", "C"], "Proj P": [76.8, 7.2, 50.3]}, index=[10, 11, 12])
    texts = {"Proj P": pd.Series(["77 (64-91)", "7 (4-10)", "50 {x} (41-60)"], index=df.index)}
    sty = shown_as(df, texts)
    assert sty.data["Proj P"].tolist() == [76.8, 7.2, 50.3]                     # the numbers stay
    out = sty.to_html()
    for t in ["77 (64-91)", "7 (4-10)", "50 {x} (41-60)"]:                     # the text shows (braces kept)
        assert t in out
    order = df.sort_values("Proj P", ascending=False)["Player"].tolist()
    assert order == ["A", "C", "B"]                                              # by number: 76.8, 50.3, 7.2
    assert df.sort_values("Proj P")["Player"].tolist()[0] == "B"                 # smallest number first: 7.2
    assert sorted(texts["Proj P"])[0].startswith("50")                          # as text, "50 ..." would come first


def test_every_range_cell_reads_like_50_40_60():
    snaps = sorted((ROOT / "app_data" / "forecast").iterdir())
    p = pd.read_csv(snaps[-1] / "players.csv")
    sk = p[(p["position"] != "G") & p["season_p"].notna()]
    for c in ["season_g", "season_a", "season_p"]:
        for digits in (0, 1):
            txt = proj_text(sk, c, digits)
            assert txt.map(lambda s: bool(RANGE.match(s))).all(), txt[~txt.map(lambda s: bool(RANGE.match(s)))].head()
            mid = txt.str.split(" ").str[0].astype(float)
            assert np.allclose(mid, sk[c].round(digits))
            lo = txt.str.extract(r"\((\d+)-")[0].astype(int)
            hi = txt.str.extract(r"-(\d+)\)")[0].astype(int)
            assert (lo <= hi).all()


def test_no_projection_shows_a_dash():
    """Polish pass: a skater with no projection shows "–" in the Proj columns (not None), and the number stays empty."""
    d = pd.DataFrame({"season_p": [50.2, np.nan], "season_p_p10": [40.0, np.nan], "season_p_p90": [60.4, np.nan]})
    txt = proj_text(d, "season_p")
    assert list(txt) == ["50 (40-60)", "–"]
    sty = shown_as(pd.DataFrame({"Proj P": d["season_p"]}), {"Proj P": txt})
    assert "–" in sty.to_html() and sty.data["Proj P"].isna().tolist() == [False, True]


def test_tables_show_a_dash_for_empty_cells():
    """Streamlit draws an empty number cell as "None" (Styler text and na_rep are ignored there, checked in the
    browser); the tables pass placeholder="–" instead, so the number columns still sort by number."""
    from test_app_pages import run_page
    at = run_page("app_pages/forecast.py")
    roster = [d for d in at.dataframe if "Proj P" in getattr(d.value, "columns", []) and "Pos" in d.value.columns]
    goalies = [d for d in at.dataframe if "SV%" in getattr(d.value, "columns", [])]
    assert roster and goalies
    for d in roster + goalies:
        assert d.proto.placeholder == "–"
