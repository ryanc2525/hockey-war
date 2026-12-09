"""
Almanac page: search any NHL skater, pick a season, and see his card.
Turn on Compare to put a second player-season next to him in a stat-by-stat table.

app.py runs this page (it's the default page); start the app with
    /opt/anaconda3/envs/hockey/bin/python -m streamlit run app.py

Reads the slim public card table (app_data/cards.csv, written by notebooks 10 and 35) only, plus
app_data/cards_in_progress.json (notebook 35) for the season in progress: its picker label, card label, small-sample
note, scaled qualifying minutes and the Clutch note. No WAR math, no NHL API calls.
season = MoneyPuck start year (2025 = 2025-26); the app shows season_label.
"""

import importlib
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent    # the project folder (this file is in app_pages/)
sys.path.append(str(ROOT / "src"))          # so "from player_card import ..." works, like in the notebooks
import player_card
import compare
importlib.reload(player_card)               # pick up pushed changes to src/ without rebooting the app
importlib.reload(compare)                   # after player_card, because compare imports from it
import public_help as _ph, public_search as _ps, shot_map as _sm, shot_cells as _sc, card_html as _ch
for _m in (_ph, _ps, _sm, _sc, _ch):              # card_html imports the other three, so it goes last
    importlib.reload(_m)
from compare import compare_notes                     # the notes above a comparison (the table is card_html's)
from public_headshots import SILHOUETTE                  # the built-in silhouette (no photo)
import public_names as PN                                # NHL spellings (MoneyPuck drops accented letters)
import public_search as PS                               # accent-blind search ("stutzle" finds Stützle)
import card_html as CH                                   # the HTML card (Run 2); draw_card stays for the notebooks
import shot_map as SM                                    # the shot map as an SVG drawing
import shot_cells as SC                                  # its 3 ft squares, from the NHL play-by-play (notebook 38)

CARDS_PATH = ROOT / "app_data" / "cards.csv"
SHOT_CELLS_PATH = ROOT / "app_data" / SC.FILES["cells"]     # 3 ft squares from the NHL play-by-play (notebook 38)
SHOT_TOTALS_PATH = ROOT / "app_data" / "shot_totals.csv"    # unblocked shots and goals per player-season
HEADSHOTS_PATH = ROOT / "app_data" / "headshots.csv"        # NHL photo URL or the silhouette (notebook 29)
IN_PROGRESS_PATH = ROOT / "app_data" / "cards_in_progress.json"   # the season in progress (notebook 35)
NAMES_PATH = ROOT / "app_data" / "names.csv"                # NHL spellings by playerId (public_names.py)


def mtime(path):
    """Last-modified time of a file. Passed to the cached loaders so new data (after a push) is read again."""
    return path.stat().st_mtime


@st.cache_data
def load_cards(cards_mtime, totals_mtime, names_mtime=None):
    """Read the card table once; Streamlit reruns this script on every click, so cache it.
    Returns every player-season (with shot-map totals), plus one row per player for the search list.
    The mtimes aren't used inside; they're part of the cache key, so a changed file is read again."""
    cards = pd.read_csv(CARDS_PATH)
    cards = PN.fix_names(cards, PN.load_names(NAMES_PATH))     # "Tim Sttzle" -> "Tim Stützle"; nothing else changes
    totals = pd.read_csv(SHOT_TOTALS_PATH)
    cards = cards.merge(totals, on=["playerId", "season"], how="left")
    shot_cols = ["unblocked_shots", "unblocked_goals", "oz_shots"]
    cards[shot_cols] = cards[shot_cols].fillna(0)                 # no unblocked shots that season
    latest = cards.sort_values("season").groupby("playerId").tail(1).set_index("playerId")   # most recent season
    players = latest[["name", "team", "position"]].copy()
    players["total_war"] = cards.groupby("playerId")["war"].sum()
    players = players.sort_values("total_war", ascending=False)
    return cards, players


@st.cache_data
def load_shot_cells(cells_mtime):
    """The shot map's squares (attempts and goals) indexed by (playerId, season), checked by shot_cells.read_cells.
    (None, None, None) if the files are missing or fail the check: then the card shows a note instead of the map.
    cells_mtime is part of the cache key (see load_cards)."""
    try:
        cells, goals, meta = SC.read_cells(ROOT / "app_data")
    except (ValueError, OSError):
        return None, None, None
    return (cells.set_index(["playerId", "season"]).sort_index(),
            goals.set_index(["playerId", "season"]).sort_index(), meta)


@st.cache_data
def load_headshots(headshots_mtime):
    """playerId -> NHL photo URL (or the built-in silhouette). Empty if the file isn't there."""
    if not HEADSHOTS_PATH.exists():
        return {}
    return pd.read_csv(HEADSHOTS_PATH).set_index("playerId")["headshot"].to_dict()


@st.cache_data
def load_in_progress(meta_mtime):
    """The season in progress (notebook 35's cards_in_progress.json), allowlist-checked, or None (no such season,
    or the file fails the check: then its cards show like any other season's)."""
    if not IN_PROGRESS_PATH.exists():
        return None
    import almanac_season
    try:
        meta = json.loads(IN_PROGRESS_PATH.read_text())
        almanac_season.check_meta(meta)
    except (ValueError, OSError):
        return None
    return meta


def in_progress(season):
    """True if this season is the one in progress."""
    return live is not None and int(season) == live["season"]


def short_date(iso):
    """'2026-12-01' -> 'Dec 1'."""
    d = pd.Timestamp(iso)
    return f"{d:%b} {d.day}"


def season_text(row):
    """The season as the card shows it: '2025-26', or '2026-27 (in progress, through Dec 1)'."""
    if in_progress(row["season"]):
        return f"{row['season_label']} (in progress, through {short_date(live['through'])})"
    return row["season_label"]


def squares(table, player_id, season):
    """One player-season's squares as [(gx, gy, count)] (empty if none)."""
    if (player_id, season) not in table.index:
        return []
    t = table.loc[[(player_id, season)]]
    return list(zip(t["gx"].astype(int), t["gy"].astype(int), t.iloc[:, -1].astype(int)))


def photo_url(row):
    """The player's NHL photo URL, or the built-in silhouette."""
    url = headshots.get(int(row["playerId"]))
    return url if isinstance(url, str) and url else SILHOUETTE


def map_html(row):
    """The shot map (SVG) and its legend for one player-season, or a note if the map files aren't there."""
    if shot_cells is None:
        return '<p class="hc-note">The shot map isn\'t available right now.</p>'
    pid, season = int(row["playerId"]), int(row["season"])
    cells, goals = squares(shot_cells, pid, season), squares(goal_cells, pid, season)
    svg = SM.map_svg(cells, goals, SC.CELL_FT, uid=f"p{pid}s{season}", faint=not bool(row["qualified"]),
                     title=f"Shot map: {row['name']}, {row['season_label']}")
    t = panel_totals(row)
    return (SM.as_img(svg, f"Shot map: {row['name']}, {row['season_label']}")
            + SM.legend_html(SC.CELL_FT, t["shots"], t["goals"], source=SC.SOURCE))


def panel_totals(row):
    """The shot panel's numbers from the same NHL play-by-play squares the map draws (so the two always agree):
    attempts, goals, and attempts from the attacking half (a square's half = the half holding its center, as on the
    map). None if the map files aren't there (the panel then shows the card table's counts)."""
    if shot_cells is None:
        return None
    pid, season = int(row["playerId"]), int(row["season"])
    cells, goals = squares(shot_cells, pid, season), squares(goal_cells, pid, season)
    attack = sum(n for gx, gy, n in cells if SC.X0 + (gx + 0.5) * SC.CELL_FT >= 0)
    return {"shots": sum(c[2] for c in cells), "goals": sum(c[2] for c in goals), "attack": attack}


def league_map():
    """Before a player is picked: the whole league's shot map for a season (every player's squares added up)."""
    if shot_cells is None:
        return
    seasons = sorted((int(x) for x in cell_meta["seasons"]), reverse=True)
    full = [x for x in seasons if not in_progress(x)]
    st.subheader("Where the whole league shoots from")
    map_col, text_col = st.columns([1.1, 1])
    season = text_col.selectbox("League season", seasons, index=seasons.index(full[0]) if full else 0,
                                key="league_season",
                                format_func=lambda x: cards.loc[cards["season"] == x, "season_label"].iloc[0]
                                + (" (in progress)" if in_progress(x) else ""))
    c, g = SC.league_cells(shot_cells.reset_index(), goal_cells.reset_index(), season)
    cells = list(zip(c["gx"], c["gy"], c["attempts"]))
    info = cell_meta["seasons"][str(season)]
    svg = SM.map_svg(cells, [], SC.CELL_FT, SM.LEAGUE_BINS, uid=f"league{season}", own_label="Own half",
                     title=f"League shot map, {season}")
    legend = SM.legend_html(SC.CELL_FT, info["attempts"], info["goals"], SM.LEAGUE_BINS, league=True, source=SC.SOURCE)
    map_col.html(f"<style>{SM.LEGEND_CSS}</style><div style='max-width:640px'>{SM.as_img(svg, 'League shot map')}"
                 f"{legend}</div>")
    partial = (" The season is still being played, so the colors are lighter than a full season's (the color scale "
               "is the same for every season).") if in_progress(season) else ""
    text_col.markdown(
        f"Every unblocked shot attempt by every NHL skater: {info['games']:,} games, through "
        f"{short_date(info['through'])}. Each square is 3 ft x 3 ft; the warmer the color (pale pink, red, deep red, "
        f"then orange and amber for the busiest squares), the more attempts came from there.{partial} Goals aren't drawn one by one here (there are {info['goals']:,}).\n\n"
        "The orange and amber area right in front of the net is the **slot**, where most goals come from. The two "
        "deep red patches "
        "farther out are the faceoff circles, a favorite spot for one-timers.\n\n"
        "Pick a player above to see his own map, with every goal he scored.")


def pick(prefix, label):
    """Player search, then a season picker with only his seasons, side by side. Returns his card row, or None."""
    c_search, c_pick, c_season = st.columns([2, 3, 2])
    # Show team and position (from his latest season) next to each name, so players with the same name can be told apart.
    # The search ignores accents and capitals (public_search), so "stutzle" finds "Tim Stützle".
    player_id = PS.player_search(
        label,
        options=list(players.index),
        format_func=lambda pid: f"{players.at[pid, 'name']}  ({players.at[pid, 'team']}, {players.at[pid, 'position']})",
        key=f"{prefix}_player",
        placeholder="Type part of a name, e.g. Seider or stutzle",
        pick_label="Pick a player" if prefix == "a" else "Pick the second player",
        pick_placeholder="Or pick from the list (sorted by total WAR)",
        container=(c_search, c_pick),
    )
    if player_id is None:
        return None
    seasons = cards[cards["playerId"] == player_id].sort_values("season", ascending=False).set_index("season")
    season = c_season.selectbox(
        "Season",
        options=seasons.index,                              # only the seasons he played, newest first
        format_func=lambda s: seasons.at[s, "season_label"] + (" (in progress)" if in_progress(s) else ""),
        key=f"{prefix}_season_{player_id}",                 # a new player starts at his newest season
    )
    row = seasons.loc[season].copy()
    row["season"] = season
    return row


cards, players = load_cards(mtime(CARDS_PATH), mtime(SHOT_TOTALS_PATH),
                             mtime(NAMES_PATH) if NAMES_PATH.exists() else None)
shot_cells, goal_cells, cell_meta = load_shot_cells(mtime(SHOT_CELLS_PATH) if SHOT_CELLS_PATH.exists() else 0)
headshots = load_headshots(mtime(HEADSHOTS_PATH) if HEADSHOTS_PATH.exists() else 0)
live = load_in_progress(mtime(IN_PROGRESS_PATH) if IN_PROGRESS_PATH.exists() else 0)
labels = cards.drop_duplicates("season").sort_values("season")
span = f"{labels['season_label'].iloc[0]} to {labels['season_label'].iloc[-1]}"
if in_progress(labels["season"].iloc[-1]):
    span += " (in progress)"

st.html("<style>[data-testid='stMainBlockContainer'] {max-width:1440px;}</style>")   # this page: room for the card
st.title("Hockey WAR player cards")
st.caption(f"{span} NHL skaters. Type a name to search. Data: MoneyPuck.com, NHL EDGE, NHL play-by-play.")

def extras(row):
    """The in-progress season's notes and minutes line for a card (empty for finished seasons)."""
    if not in_progress(row["season"]):
        return {}
    return {"season_note": f"Season in progress, through {short_date(live['through'])}. "
                           f"Small samples; numbers will move.",
            "min_ev_toi": live["min_ev_toi"], "clutch_note": live["clutch_note"]}


a = pick("a", "Player")
if a is None:
    st.info(f"Pick a player to see his card. The list is sorted by total WAR from {span}, highest first.")
    league_map()
else:
    b = None
    # Compare sits above the card (Run 2): switch it on, pick a second player-season, and the comparison replaces
    # the card. A toggle (not a button) stays on across reruns.
    if st.toggle("Compare with another player", key="compare"):
        b = pick("b", "Compare with")
        if b is not None and b["playerId"] == a["playerId"] and b["season"] == a["season"]:
            st.info("That's the same player and season on both sides. Pick a different player or season to compare.")
            b = None
    if b is None:
        st.html(CH.card_html(a, season_text(a), photo_url(a), map_html=map_html(a), shot_totals=panel_totals(a),
                             **extras(a)))
    else:
        ea, eb = extras(a), extras(b)
        st.html(CH.compare_html(
            a, b, season_text(a), season_text(b), photo_url(a), photo_url(b), notes=compare_notes(a, b),
            min_ev_toi=(ea.get("min_ev_toi", player_card.MIN_EV_TOI), eb.get("min_ev_toi", player_card.MIN_EV_TOI)),
            clutch_notes=(ea.get("clutch_note"), eb.get("clutch_note"))))
