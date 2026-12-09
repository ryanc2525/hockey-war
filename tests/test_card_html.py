"""
The HTML card (src/card_html.py) shows exactly the numbers the old matplotlib card (player_card.draw_card) shows.

For a seeded sample of 240 player-seasons across all seasons, plus every 2026-27 player, the old card is drawn (not
saved) and every piece of text on it is read back:
  1. every number on the old card (values, percentiles, ranks, WAR, the stat line, TOI m:ss, the shot panel,
     the notes) appears on the HTML card at least as often (number tokens, compared as multisets);
  2. row by row: each rated row's value text and percentile on the old card equal the HTML row's (matched by
     the row's label, not by position).
Then the Almanac page itself shows the card for 10 varied player-seasons (AppTest).

ONE DOCUMENTED EXCEPTION (Ryan's polish pass, RUN_LOG_2.md): the shot panel's numbers (unblocked attempts, goals,
goals per attempt, the attacking-half line and the small-sample note) now come from the NHL play-by-play squares the
map draws (app_data/shot_cells.csv, goal_cells.csv), as the Almanac passes them, so the panel always agrees with the
map. The old card's panel used MoneyPuck's counts. Exactly those panel tokens are taken out of both multisets, and
the HTML panel is checked against the play-by-play totals instead; every other number is checked as before.
"""
import functools
import json
import re
from collections import Counter
from html.parser import HTMLParser

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

import card_html as CH
import player_card as PC
import public_names as PN
from conftest import APP_DATA

TOKEN = re.compile(r"\d+:\d\d|[+\-−]?\d[\d,]*(?:\.\d+)?%?")


class _Text(HTMLParser):
    """Visible text only: no tags, no attributes (tooltips live in attributes), no <style>."""

    def __init__(self):
        super().__init__()
        self.out, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        self._skip += tag == "style"

    def handle_endtag(self, tag):
        self._skip -= tag == "style"

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def visible_text(h):
    p = _Text()
    p.feed(h)
    return " ".join(p.out)


@pytest.fixture(scope="module")
def tables():
    cards = pd.read_csv(APP_DATA / "cards.csv")
    cards = PN.fix_names(cards, PN.load_names(APP_DATA / "names.csv"))
    totals = pd.read_csv(APP_DATA / "shot_totals.csv")
    cards = cards.merge(totals, on=["playerId", "season"], how="left")
    cols = ["unblocked_shots", "unblocked_goals", "oz_shots"]
    cards[cols] = cards[cols].fillna(0)
    grid = pd.read_csv(APP_DATA / "shot_grid.csv").set_index(["playerId", "season"]).sort_index()
    live = json.loads((APP_DATA / "cards_in_progress.json").read_text())
    return cards, grid, live


def _args(row, live):
    """season text and in-progress notes, as the Almanac page builds them."""
    if int(row["season"]) == live["season"]:
        d = pd.Timestamp(live["through"])
        text = f"{row['season_label']} (in progress, through {d:%b} {d.day})"
        extra = {"season_note": f"Season in progress, through {d:%b} {d.day}. Small samples; numbers will move.",
                 "min_ev_toi": live["min_ev_toi"], "clutch_note": live["clutch_note"]}
        return text, extra
    return row["season_label"], {}


def _old_card(row, grid, live):
    text, extra = _args(row, live)
    key = (int(row["playerId"]), int(row["season"]))
    g = grid.loc[[key]].reset_index(drop=True) if key in grid.index else grid.iloc[:0].reset_index(drop=True)
    fig = PC.draw_card(row, text, shot_grid=g, **extra)
    texts = [(t.get_position(), t.get_text(), t.get_horizontalalignment()) for t in fig.axes[0].texts]
    plt.close(fig)
    return texts


def _old_rows(texts):
    """{base label: (value text, percentile text or None)} for every rated row: a label at x = 0.04 with a value
    right-aligned at x = 0.96 on the same line (a two-line label sits 0.065 in above its row)."""
    rows = {}
    for (x, y), s, ha in texts:
        if abs(x - 0.04) > 1e-9:
            continue
        near = [(abs(ty - y), tx, t, tha) for (tx, ty), t, tha in texts if abs(ty - y) <= 0.07]
        vals = sorted(n for n in near if abs(n[1] - 0.96) < 1e-9 and n[3] == "right")
        if not vals:
            continue
        pcts = sorted(n for n in near if 0.3 < n[1] < 0.9 and n[3] == "center")
        rows[s.split("  (")[0]] = (vals[0][2], pcts[0][2] if pcts else None)
    return rows


@functools.lru_cache(maxsize=1)
def _cells():
    import shot_cells as SC
    cells, goals, _ = SC.read_cells(APP_DATA)
    return (cells.groupby(["playerId", "season"]), goals.groupby(["playerId", "season"]))


def pbp_totals(row):
    """The panel's numbers as the Almanac computes them (almanac.panel_totals): from the play-by-play squares."""
    import shot_cells as SC
    cells, goals = _cells()
    key = (int(row["playerId"]), int(row["season"]))
    c = cells.get_group(key) if key in cells.groups else None
    g = goals.get_group(key) if key in goals.groups else None
    shots = 0 if c is None else int(c["attempts"].sum())
    attack = 0 if c is None else int(c.loc[SC.X0 + (c["gx"] + 0.5) * SC.CELL_FT >= 0, "attempts"].sum())
    return {"shots": shots, "goals": 0 if g is None else int(g["goals"].sum()), "attack": attack}


def _panel_tokens(parts):
    return Counter(t for k in ["shots", "goals", "pct", "oz", "small"] if parts[k] for t in TOKEN.findall(parts[k]))


def _check(row, grid, live):
    texts = _old_card(row, grid, live)
    text, extra = _args(row, live)
    totals = pbp_totals(row)
    h = CH.card_html(row, text, "https://example.com/p.png", map_html="", shot_totals=totals, **extra)
    shown = visible_text(h)
    old_tokens = Counter(t for _, s, _ in texts for t in TOKEN.findall(s)) - _panel_tokens(CH.shot_panel_parts(row))
    new_parts = CH.shot_panel_parts(row, totals)
    new_tokens = Counter(TOKEN.findall(shown)) - _panel_tokens(new_parts)
    missing = old_tokens - new_tokens
    assert not missing, f"{row['name']} {row['season_label']}: numbers missing from the HTML card: {dict(missing)}"
    # the documented exception: the panel shows the play-by-play totals (the map's own)
    nums = re.search(r'class="hc-shotnums">(.*?)</div></div>', h).group(1)
    shown_nums = re.findall(r"<b>([^<]+)</b>", nums)
    pct = f"{totals['goals'] / totals['shots']:.1%}" if totals["shots"] else CH.DASH
    assert shown_nums == [str(totals["shots"]), str(totals["goals"]), pct], (row["name"], shown_nums, totals)
    new_rows = {m.group(1): (m.group(2), m.group(3) or None)
                for m in re.finditer(r'data-col="([^"]+)" data-value="([^"]*)" data-pct="([^"]*)"', h)}
    labels = {col: lab for _, rows in PC.SECTIONS for col, lab, _, _ in rows}
    labels.update({col: lab for col, lab, _ in PC.EDGE_ROWS})
    old = _old_rows(texts)
    checked = 0
    for col, (val, pct) in new_rows.items():
        assert labels[col] in old, f"{labels[col]} not on the old card"
        assert old[labels[col]] == (val, pct), (row["name"], row["season_label"], col, old[labels[col]], (val, pct))
        checked += 1
    clutch_rows = 0 if extra.get("clutch_note") else 3
    assert checked == 22 + clutch_rows                       # every rated row (19 + 3 EDGE, + 3 Clutch when shown)
    return checked


def test_colors_equal_matplotlib():
    import matplotlib.colors as mc
    for p in range(0, 101):
        assert CH.percentile_color(p) == mc.to_hex(PC.DIVERGING(p / 100))


def test_sample_of_player_seasons_all_seasons(tables):
    cards, grid, live = tables
    done = cards[cards["season"] != live["season"]]
    sample = pd.concat([d.sample(48, random_state=26) for _, d in done.groupby("season")])
    assert len(sample) >= 200 and sample["season"].nunique() == 5
    for _, row in sample.iterrows():
        _check(row, grid, live)


def test_every_2026_27_player(tables):
    cards, grid, live = tables
    now = cards[cards["season"] == live["season"]]
    assert len(now) > 700
    for _, row in now.iterrows():
        _check(row, grid, live)


def test_unqualified_and_missing_values(tables):
    """Faint cards (below the minutes line) and rows with no value ('–') come through the same way."""
    cards, grid, live = tables
    faint = cards[~cards["qualified"].astype(bool)].head(15)
    gaps = cards[cards["pct_top_speed"].isna()].head(15)
    for _, row in pd.concat([faint, gaps]).iterrows():
        _check(row, grid, live)
    h = CH.card_html(faint.iloc[0], faint.iloc[0]["season_label"], "x.png")
    assert "hc-faint" in h


# ---------------------------------------------------------------------------
# The Almanac page shows the card for 10 varied player-seasons
# ---------------------------------------------------------------------------
PLAYERS = [  # (query, season label, what it covers)
    ("mcdavid", "2025-26", "star forward"),
    ("seider", "2025-26", "defenseman"),
    ("makar", "2021-22", "defenseman, first season"),
    ("ovechkin", "2021-22", "veteran, 2021-22"),
    ("stutzle", "2026-27", "accented name, season in progress"),
    ("lafreniere", "2022-23", "accented name"),
    ("schaefer", "2026-27", "rookie defenseman, 2026-27"),
    ("demidov", "2026-27", "rookie forward, 2026-27"),
    ("lafferty", "2025-26", "low volume"),
    ("celebrini", "2024-25", "rookie season"),
]


@pytest.mark.parametrize("query,season,what", PLAYERS)
def test_almanac_page_shows_the_card(query, season, what):
    from test_app_pages import run_page
    at = run_page("app_pages/almanac.py")
    at.text_input(key="a_player_q").input(query).run()
    box = at.selectbox(key="a_player")
    if box.value is None:                                  # several matches: the first (highest career WAR)
        box.select(box.options[0]).run() if isinstance(box.options[0], (int, np.integer)) else box.select_index(0).run()
    season_box = [b for b in at.selectbox if b.label == "Season"][0]
    labels = [str(o) for o in season_box.options]
    assert any(l.startswith(season) for l in labels), (what, labels)
    season_box.select_index(next(i for i, l in enumerate(labels) if l.startswith(season))).run()
    assert not at.exception, [e.value for e in at.exception]
    cards = [h for h in at.get("html") if 'class="hc' in h.proto.body]
    assert len(cards) == 1, what
    body = cards[0].proto.body
    assert 'data-col="war"' in body and "sm-svg" in body
    assert season in body
    # polish pass: the panel's numbers are the map's own totals (the legend), and no "MoneyPuck's count" note
    nums = re.findall(r"<b>([^<]+)</b>", re.search(r'class="hc-shotnums">(.*?)</div></div>', body).group(1))
    legend = re.search(r"This map: ([\d,]+) unblocked attempts? and ([\d,]+) goals?", body)
    assert nums[:2] == [legend.group(1), legend.group(2)], (what, nums, legend.group(0))
    assert "Goals per unblocked attempt" in body and "Shooting %" not in body
    assert "MoneyPuck's count" not in body
    if season == "2026-27":                                             # the in-progress season
        assert re.search(r"Season in progress, through [A-Z][a-z]{2} \d+\.", body) and "team games" not in body


def test_the_check_catches_a_wrong_number(tables, monkeypatch):
    """The comparison is not vacuous: a card that shows one percentile off by one, or one value changed, fails."""
    cards, grid, live = tables
    row = cards[(cards["season"] == 2025) & cards["qualified"].astype(bool)].iloc[0]
    real = CH.card_html
    for change in [lambda h: h.replace('data-pct="', 'data-pct="1', 1),
                   lambda h: re.sub(r'(<div class="hc-val">)([^<]+)', lambda m: m.group(1) + "9" + m.group(2), h, 1)]:
        monkeypatch.setattr(CH, "card_html", lambda *a, _c=change, **k: _c(real(*a, **k)))
        with pytest.raises(AssertionError):
            _check(row, grid, live)
    monkeypatch.setattr(CH, "card_html", real)
    _check(row, grid, live)
