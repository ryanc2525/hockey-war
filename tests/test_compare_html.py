"""
Compare (Autonomous Run 2, step 4): card_html.compare_html and the Almanac's Compare switch.

The marker (bold value + a small triangle) goes on the higher percentile, compared as shown (whole numbers); a tie
gets none; gray rows never get one. Lower-is-better stats: player_card.percentile_in turns them around, so a
LOWER value gets the HIGHER percentile and the marker follows the percentile. Checked on a made-up "low" row and on
the real data (every row's percentile moves the right way with its value).
"""
import re

import numpy as np
import pandas as pd
import pytest
from scipy.stats import spearmanr

import card_html as CH
import player_card as PC
from conftest import APP_DATA


@pytest.fixture(scope="module")
def cards():
    return pd.read_csv(APP_DATA / "cards.csv")


def test_marker_higher_tie_and_missing():
    assert CH.marker("80", "35", "high") == "a"
    assert CH.marker("35", "80", "high") == "b"
    assert CH.marker("50", "50", "high") is None                  # tie as shown
    assert CH.marker("50", None, "high") is None                  # missing
    for gray in ("style", "context", "era"):
        assert CH.marker("90", "10", gray) is None                # gray rows: never marked


def test_marker_lower_is_better():
    """A made-up lower-is-better stat (say, giveaways as a rating): the player with FEWER gets the higher percentile,
    and the marker goes to him."""
    pool = np.array([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0])
    low_a, low_b = PC.percentile_in(np.array([1.0, 4.0]), pool, "low")
    assert low_a > low_b                                          # 1.0 per 60 beats 4.0 per 60
    assert CH.marker(f"{low_a:.0f}", f"{low_b:.0f}", "low") == "a"
    high_a, high_b = PC.percentile_in(np.array([1.0, 4.0]), pool, "high")
    assert CH.marker(f"{high_a:.0f}", f"{high_b:.0f}", "high") == "b"
    # rounding: 50.4 and 49.6 both show as 50 -> no marker
    assert CH.marker(f"{50.4:.0f}", f"{49.6:.0f}", "high") is None


def test_every_row_points_the_right_way(cards):
    """On the real cards, within each season and position: higher-is-better rows rise with their value, the one
    lower-is-better row (On-ice xGA/60, team context) falls with its value."""
    q = cards[cards["qualified"].astype(bool)]
    rows = [(c, d) for _, rs in PC.SECTIONS for c, _, d, _ in rs if d != "style"]
    for col, direction in rows:
        for (season, pos), d in q.groupby(["season", "pos_group"]):
            d = d[[col, f"pct_{col}"]].dropna()
            if len(d) < 30:
                continue
            rho = spearmanr(d[col], d[f"pct_{col}"]).statistic
            assert (rho > 0.95) if direction == "high" else (rho < -0.95), (col, season, pos, rho)


def _pair(cards, a_name, a_season, b_name, b_season):
    a = cards[(cards["name"].str.contains(a_name)) & (cards["season"] == a_season)].iloc[0]
    b = cards[(cards["name"].str.contains(b_name)) & (cards["season"] == b_season)].iloc[0]
    return a, b


def test_compare_html_rows(cards):
    a, b = _pair(cards, "McDavid", 2025, "Lafferty", 2025)
    h = CH.compare_html(a, b, "2025-26", "2025-26", "x.png", "y.png")
    rows = re.findall(r'data-col="([^"]+)" data-a="([^"]*)" data-b="([^"]*)" data-a-pct="([^"]*)" '
                      r'data-b-pct="([^"]*)" data-win="([^"]*)"', h)
    want = [r for sec in CH.card_rows(a) for r in sec["rows"]]
    assert [r[0] for r in rows] == [r["col"] for r in want]       # every card row, card order
    for (col, va, vb, pa, pb, win), ra, rb in zip(rows, want, [r for sec in CH.card_rows(b) for r in sec["rows"]]):
        assert (va, vb, pa, pb) == (ra["value_text"], rb["value_text"], ra["pct_text"] or "", rb["pct_text"] or "")
        assert win == (CH.marker(pa, pb, ra["direction"]) or "")
    assert h.count('class="cmp-up"') == sum(1 for r in rows if r[5])
    assert 'data-col="war"' in h and re.search(r'data-col="war"[^>]*data-win="a"', h)   # McDavid's WAR wins
    assert re.search(r'data-col="hits_60"[^>]*data-win=""', h)    # a style row is never marked
    assert h.count("cmp-photo") >= 2 and "x.png" in h and "y.png" in h   # both photos


def test_compare_different_seasons_and_in_progress(cards):
    a, b = _pair(cards, "Stützle|Sttzle|Stutzle", 2026, "Stützle|Sttzle|Stutzle", 2025)
    h = CH.compare_html(a, b, "2026-27 (in progress)", "2025-26", "x.png", "y.png",
                        clutch_notes=("Added after the season.", None))
    assert "2026-27 (in progress)" in h and "2025-26" in h
    assert "Added after the season." in h
    assert re.search(r'data-col="wpa" data-a="–"', h)             # no Clutch value yet for 2026-27


# ---------------------------------------------------------------------------
# The Almanac page: 5 pairs
# ---------------------------------------------------------------------------
PAIRS = [  # (a query, a season, b query, b season)
    ("mcdavid", "2025-26", "draisaitl", "2025-26"),
    ("makar", "2021-22", "quinn hughes", "2025-26"),
    ("stutzle", "2026-27", "stutzle", "2025-26"),
    ("schaefer", "2026-27", "seider", "2021-22"),
    ("lafferty", "2025-26", "mcdavid", "2025-26"),
]


def _choose(at, prefix, query, season):
    at.text_input(key=f"{prefix}_player_q").input(query).run()
    box = at.selectbox(key=f"{prefix}_player")
    if box.value is None:
        box.select_index(0).run()
    pid = at.selectbox(key=f"{prefix}_player").value
    sbox = at.selectbox(key=f"{prefix}_season_{pid}")
    labels = [str(o) for o in sbox.options]                      # AppTest lists the shown labels
    sbox.select_index(next(i for i, l in enumerate(labels) if l.startswith(season))).run()


@pytest.mark.parametrize("a_q,a_s,b_q,b_s", PAIRS)
def test_almanac_compare_pairs(a_q, a_s, b_q, b_s):
    from test_app_pages import run_page
    at = run_page("app_pages/almanac.py")
    _choose(at, "a", a_q, a_s)
    at.toggle(key="compare").set_value(True).run()
    _choose(at, "b", b_q, b_s)
    assert not at.exception, [e.value for e in at.exception]
    bodies = [h.proto.body for h in at.get("html")]
    cmp = [x for x in bodies if 'class="hc cmp"' in x]
    assert len(cmp) == 1 and not [x for x in bodies if 'class="hc"' in x or 'class="hc hc-faint"' in x]
    assert a_s in cmp[0] and b_s in cmp[0]
    assert cmp[0].count('class="cmp-row"') == 25


def test_compare_switch_is_above_the_card():
    """The Compare switch comes before the card on the page."""
    from test_app_pages import run_page
    at = run_page("app_pages/almanac.py")
    _choose(at, "a", "mcdavid", "2025-26")
    order = []

    def walk(node):
        kids = getattr(node, "children", None)
        for c in (kids.values() if isinstance(kids, dict) else []):
            if type(c).__name__ == "Toggle":
                order.append("toggle")
            elif type(c).__name__ == "UnknownElement" and 'class="hc' in getattr(c.proto, "html", c.proto).body:
                order.append("card")
            walk(c)
    walk(at.main)
    assert order == ["toggle", "card"]


# ---------------------------------------------------------------------------
# Polish pass: different seasons need the better raw value too
# ---------------------------------------------------------------------------
def test_marker_needs_the_better_value_across_seasons():
    assert CH.marker("89", "82", "high", 95.8, 97.8) is None              # higher percentile, lower value: no mark
    assert CH.marker("89", "82", "high", 99.0, 97.8) == "a"               # both agree
    assert CH.marker("89", "82", "low", 2.0, 3.0) == "a"                  # lower is better, lower value
    assert CH.marker("89", "82", "low", 4.0, 3.0) is None
    assert CH.marker("89", "82", "high", 97.8, 97.8) is None              # equal values
    assert CH.marker("89", "82", "high", float("nan"), 97.8) is None
    assert CH.marker("89", "82", "high") == "a"                           # same season: unchanged


def _rows(h):
    return {m.group(1): m.group(2) for m in re.finditer(r'data-col="([^"]+)" [^>]*data-win="([ab]?)"', h)}


def test_schaefer_2026_vs_seider_2021_top_shot_speed_has_no_marker(cards):
    a = cards[(cards["playerId"] == 8485366) & (cards["season"] == 2026)].iloc[0]       # Matthew Schaefer (D)
    b = cards[(cards["name"] == "Moritz Seider") & (cards["season"] == 2021)].iloc[0]
    assert a["shot_speed"] < b["shot_speed"] and a["pct_shot_speed"] > b["pct_shot_speed"]   # the case in question
    h = CH.compare_html(a, b, "2026-27", "2021-22", "", "")
    rows = _rows(h)
    assert rows["shot_speed"] == ""
    ra = {x["col"]: x for s in CH.card_rows(a) for x in s["rows"]}
    rb = {x["col"]: x for s in CH.card_rows(b) for x in s["rows"]}
    for col, win in rows.items():                                         # every mark agrees with the raw values
        if win:
            x, y = ra[col], rb[col]
            better_a = x["value"] > y["value"] if x["direction"] == "high" else x["value"] < y["value"]
            assert better_a == (win == "a"), col
    assert "when the seasons differ the mark also needs the better value" in h


def test_same_season_compare_is_unchanged(cards):
    a = cards[(cards["name"] == "Connor McDavid") & (cards["season"] == 2025)].iloc[0]
    b = cards[(cards["name"] == "Leon Draisaitl") & (cards["season"] == 2025)].iloc[0]
    rows = _rows(CH.compare_html(a, b, "2025-26", "2025-26", "", ""))
    ra = {x["col"]: x for s in CH.card_rows(a) for x in s["rows"]}
    rb = {x["col"]: x for s in CH.card_rows(b) for x in s["rows"]}
    for col, win in rows.items():
        x, y = ra[col], rb[col]
        direction = "era" if "era" in (x["direction"], y["direction"]) else x["direction"]
        assert win == (CH.marker(x["pct_text"], y["pct_text"], direction) or ""), col


def test_vs_sits_between_the_players(cards):
    a = cards[(cards["name"] == "Connor McDavid") & (cards["season"] == 2025)].iloc[0]
    b = cards[(cards["name"] == "Leon Draisaitl") & (cards["season"] == 2025)].iloc[0]
    h = CH.compare_html(a, b, "2025-26", "2025-26", "", "")
    i_a, i_vs, i_b = h.index("Connor McDavid"), h.index('class="cmp-vs"'), h.index("Leon Draisaitl")
    assert i_a < i_vs < i_b
