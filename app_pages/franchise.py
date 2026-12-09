"""
Franchise page: set a team's lineup, play a season (or many), click any game
for its box score, and see how every player's rating moves at season's end.

Four tabs, all on top of the engine that notebooks 30-32 built and checked (nothing here is a new model):
  - Lines:       a lineup builder (src/franchise.py: overrides, minutes, warnings, the impact of a change);
  - Calendar:    a month grid of games, with a box score for each (src/boxscore.py);
  - Season:      record, standings, leaders and goalie lines, all summed from the box scores;
  - Progression: next season's OVR for every player after a full season (src/progression.py).

Like the Simulator tab, it reads the private bundle in data/ (notebooks 26-27, plus notebook 29's update caches)
when it's there, and otherwise the public bundle in app_data/simulator/ (notebook 29's last cell), so it also runs
on the live site. The Progression tab needs the private data (its engine refits the rating models from real
history), so on the live site it says it runs locally for now.

Design notes for a reader new to Streamlit:
  - Streamlit reruns this whole file on every click. So anything slow (a season, 10,000 seasons, the progression
    engine) runs only when you press its button, and its result is cached: the same inputs come back instantly.
  - Your edited lineup lives in st.session_state (memory that survives reruns), so it stays while you click around.
  - The box score dialog and the Season tab read the same per-game table (boxscore.split_story), so a game you
    click and the season totals can never disagree.
"""

import calendar as cal
import os
import sys
from datetime import date
from pathlib import Path


import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent             # the project folder (this file is in app_pages/)


def _metric(where, label, *args, **kw):
    """st.metric with its hover description from the site's help dictionary (context "sim")."""
    if str(ROOT / "src") not in sys.path:
        sys.path.append(str(ROOT / "src"))
    import public_help
    return where.metric(label, *args, help=public_help.help_for(label, "sim"), **kw)

def _table(where, data, column_config=None, **kw):
    """st.dataframe with a hover description on every column header, from the site's one help dictionary
    (src/public_help.py; simulated-season meanings, context "sim")."""
    if str(ROOT / "src") not in sys.path:
        sys.path.append(str(ROOT / "src"))
    import public_help
    cols = data.data.columns if hasattr(data, "data") and hasattr(data.data, "columns") else data.columns   # a Styler too
    return where.dataframe(data, column_config=public_help.with_help(cols, column_config, context="sim"), **kw)

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
from app_pages import simulator as SIM                    # the Simulator's file checks and loaders (light imports only)

SIT_OUT_PATH = SIM.SIT_OUT_PATH                          # data/ locally, the public bundle's copy on the live site
N_SIMS = SIM.N_MANY                                       # 10,000 locally; fewer on the live site (memory)
KEEP_RUNS = 4 if SIM.PUBLIC else 12                      # saved runs per kind (the live site has about 1 GB)
PROGRESSION_FILES = [ROOT / "data" / f for f in ["war_by_season_2008_2025.csv", "goalie_war_2008_2025.csv",
                                                  "career_totals.csv", "ratings_2026-27.csv"]]
RANGES = ["Rest of season", "Next N games", "To a date"]
MONTHS = [(2026, 10), (2026, 11), (2026, 12), (2027, 1), (2027, 2), (2027, 3), (2027, 4)]
F_LABELS, D_LABELS = ["LW", "C", "RW"], ["LD", "RD"]
CALLUP = "AHL/ECHL (NHL contract)"
NO_CHEMISTRY = ("Moving a player to another line changes his ice time; linemates don't affect each other "
                "(no chemistry in the model).")
NOT_IN_BOX = "No periods, goal times, shots, saves or penalties: the engine doesn't simulate them."

# Page-scoped style: these classes exist only on this page (prefix fr-), so other pages are untouched. The first rule
# widens this page only: app.py keeps the centered layout for the whole app (set_page_config lives only there).
CSS = """
<style>
[data-testid="stMainBlockContainer"] {max-width:1400px;}
.fr-card {background:#0B1F3A; border-bottom:4px solid #C8102E; border-radius:6px; padding:6px 10px 6px 6px;
          color:#FFFFFF; display:flex; align-items:center; gap:8px; height:66px; box-sizing:border-box;}
.fr-photo {width:44px; height:44px; flex:0 0 44px; border-radius:50%; background-color:#A5A8AC;
           background-size:115% auto; background-position:center top; background-repeat:no-repeat;}
.fr-text {flex:1 1 auto; min-width:0;}
.fr-name {font-weight:800; text-transform:uppercase; font-size:0.84rem; letter-spacing:0.02em; display:block;
          white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.fr-note {color:#F2C94C; font-size:0.66rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
[class*="st-key-fr_ed_"] button, [class*="st-key-fr_xx_"] button {padding:0 4px; min-height:30px; height:30px;}
.fr-badge {background:#C8102E; color:#FFFFFF; font-size:0.68rem; font-weight:700; padding:1px 6px;
           border-radius:3px; margin-right:6px; vertical-align:middle;}
.fr-name {font-weight:800; text-transform:uppercase; font-size:0.86rem; letter-spacing:0.02em;}
.fr-sub {color:#B8C4D6; font-size:0.72rem; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.fr-pts {text-align:right; font-weight:800; font-size:1.05rem; line-height:1.0;}
.fr-pts span {display:block; font-size:0.62rem; font-weight:400; color:#B8C4D6;}
.fr-row {font-weight:700; font-size:0.8rem; opacity:0.65; margin:10px 0 2px 0; text-transform:uppercase;}
/* Calendar days: see-through colors, so they read in the light and the dark theme */
.fr-day {border:1px solid rgba(128,128,128,0.35); border-radius:5px; padding:4px 5px; min-height:70px;
         font-size:0.74rem; background:rgba(128,128,128,0.06);}
.fr-day.fr-off {background:transparent; border-style:dashed; opacity:0.45;}
.fr-dnum {font-weight:700; opacity:0.65;}
.fr-opp {font-weight:800; font-size:0.82rem;}
.fr-W {color:#2E9E44; font-weight:800;} .fr-L {color:#E0453A; font-weight:800;} .fr-OTL {color:#D69E2E; font-weight:800;}
.fr-real {opacity:0.65; font-size:0.66rem;}
[class*="st-key-fr_box_"] button {min-height:78px; width:100%; justify-content:flex-start; text-align:left;
                                   padding:4px 6px; line-height:1.25;}
[class*="st-key-fr_box_"] button p {font-size:0.74rem; margin:0;}
.fr-weekhead {display:grid; grid-template-columns:repeat(7, 1fr); gap:1rem;}
@media (max-width: 640px) {.fr-weekhead, .fr-day.fr-off {display:none;}}
</style>
"""


# The built-in silhouette (src/public_headshots.py), for a player missing from app_data/headshots.csv. Players without
# an NHL photo already have it in the file (each URL was checked when the file was written).
if str(ROOT / "src") not in sys.path:
    sys.path.append(str(ROOT / "src"))
from public_headshots import SILHOUETTE
import public_search as PS                                # accent-blind player search ("stutzle" finds Stützle)
HEADSHOTS_PATH = ROOT / "app_data" / "headshots.csv"     # public (src/public_headshots.py): NHL URL or a built-in silhouette


def photo_html(url):
    """The photo frame: one image (the NHL photo or the silhouette) as a CSS background on a gray circle, zoomed 15% and
    anchored to the top. A background never shows a broken-image icon: if a photo fails, the gray circle stays."""
    # Unquoted url(...): the NHL URLs have no spaces or quotes, and the silhouette is base64 (no spaces or quotes)
    img = url if isinstance(url, str) and url else SILHOUETTE
    return f'<div class="fr-photo" style="background-image:url({img})"></div>'


@st.cache_data(show_spinner=False)
def headshots(mtime):
    """playerId -> NHL headshot URL (or the built-in silhouette), from app_data/headshots.csv (notebook 29)."""
    if not HEADSHOTS_PATH.exists():
        return {}
    return pd.read_csv(HEADSHOTS_PATH).set_index("playerId")["headshot"].to_dict()


def team_now(teams, trades, trade_ids):
    """Each player's team after the trades in effect (the rule the lineups use): his opening-night team, then the
    to_team of his latest in-effect trade. teams: playerId -> opening-night team. Covers prospects too (Hage)."""
    t = trades[trades["trade_id"].isin(trade_ids)].sort_values(["date", "trade_id"])
    moved = t.groupby("playerId")["to_team"].last()
    out = pd.Series(teams).copy()
    hit = out.index.isin(moved.index)
    out[hit] = moved.reindex(out.index[hit]).to_numpy()
    return out


# ---------------------------------------------------------------------------
# Loading and running (each cached by its inputs)
# ---------------------------------------------------------------------------
def _src():
    """The engine modules, imported only once the files are there (the live site never gets this far)."""
    SIM._season()                                          # puts src/ on the path
    import boxscore as BX
    import franchise as FR
    import season as SE
    return FR, BX, SE


@st.cache_resource(show_spinner=False, max_entries=8)
def get_inputs(stamp, start, use_update, cache_root, cache_stamp):
    """franchise.load_inputs (the simulator switch's rules). cache_root: the folder of update caches (its newest
    is used); cache_stamp only makes a rebuilt cache load again. Cached as a resource: it holds the bundle."""
    FR, _, _ = _src()
    return FR.load_inputs(SIM.BUNDLE_DIR, SIM.TRADES_PATH, start, use_update=use_update,
                          cache_root=Path(cache_root) if cache_root else None)


@st.cache_resource(show_spinner=False, max_entries=16)
def get_base(ikey, trade_ids, sit_out):
    """All 32 model lineups for these inputs, trades and sit-outs."""
    FR, _, _ = _src()
    return FR.base_lineups(get_inputs(*ikey), list(trade_ids), list(sit_out))


def _overrides(team, lineup):
    """The lineup tuple ((slot, playerId), ...) as franchise's override table; None = the model lineup."""
    if lineup is None:
        return None
    return pd.DataFrame([{"team": team, "slot": s, "playerId": p} for s, p in lineup])


def _range(rng):
    """('Rest of season',) / ('Next N games', n) / ('To a date', 'YYYY-MM-DD') -> (n_games, end_date)."""
    if rng[0] == RANGES[1]:
        return int(rng[1]), None
    if rng[0] == RANGES[2]:
        return None, rng[1]
    return None, None


@st.cache_resource(show_spinner=False, max_entries=KEEP_RUNS)
def run_story(ikey, team, rng, trade_ids, sit_out, lineup, seed):
    """One season (franchise.story) and its box scores (boxscore.split_story)."""
    FR, BX, _ = _src()
    n, end = _range(rng)
    s = FR.story(get_inputs(*ikey), team, n, end, list(trade_ids), list(sit_out), _overrides(team, lineup), seed=seed)
    return {"story": s, "split": BX.split_story(s, seed=seed)}


@st.cache_resource(show_spinner=False, max_entries=KEEP_RUNS)
def run_projection(ikey, team, rng, trade_ids, sit_out, lineup, seed):
    """10,000 seasons (franchise.projection, keeping this team's game-by-game points for the band)."""
    FR, _, _ = _src()
    n, end = _range(rng)
    return FR.projection(get_inputs(*ikey), team, n, end, list(trade_ids), list(sit_out), _overrides(team, lineup),
                         n_sims=N_SIMS, seed=seed, keep_team_games=team)


@st.cache_resource(show_spinner=False, max_entries=KEEP_RUNS)
def run_probs(ikey, team, rng, trade_ids, sit_out, lineup, seed):
    """Pre-game win probabilities for every game in the range (boxscore.win_probabilities, same seed)."""
    _, BX, _ = _src()
    n, end = _range(rng)
    wp = BX.win_probabilities(get_inputs(*ikey), team, n_sims=N_SIMS, seed=seed, sit_out=list(sit_out),
                              trade_ids=list(trade_ids), overrides=_overrides(team, lineup), n_games=n, end_date=end)
    return {"games": wp["games"]}       # the page shows only this table; the full run (about 130 MB) isn't kept


@st.cache_resource(show_spinner=False)
def get_engine():
    """The progression engine (notebook 31), built once per app session: about 15-20 seconds."""
    SIM._season()
    import progression as PG
    return PG.load_engine(ROOT / "data")


@st.cache_resource(show_spinner=False, max_entries=8)
def run_progression(skey):
    """Every player's 2027-28 OVR after the story with these inputs (the story itself is cached)."""
    import progression as PG
    return PG.story_progression(get_engine(), run_story(*skey)["story"])


@st.cache_resource(show_spinner=False, max_entries=8)
def run_progression_many(ikey, team, trade_ids, sit_out, lineup, seed):
    """Expected OVR change and the chance of +3 / -3 over 10,000 full seasons (notebook 31)."""
    import progression as PG
    return PG.progression_many(get_engine(), get_inputs(*ikey), team, n_sims=N_SIMS, seed=seed, sit_out=list(sit_out),
                               trade_ids=list(trade_ids), overrides=_overrides(team, lineup))["table"]


# ---------------------------------------------------------------------------
# The lineup table (what the Lines tab edits)
# ---------------------------------------------------------------------------
def display_order(table, base):
    """The model lineup with each forward line shown as LW / C / RW: the natural center in the middle card, a
    left winger on the left, a right winger on the right. Since notebook 32, reordering inside a line changes
    nobody's minutes, so this is only how the cards are laid out."""
    info = base.drop_duplicates("playerId").set_index("playerId")
    t = table.copy()
    for k in range(4):
        slots = [f"F{3 * k + i}" for i in (1, 2, 3)]
        rows = t[t["slot"].isin(slots)].set_index("slot").loc[slots]
        ids = list(rows["playerId"])
        centers = [p for p in ids if bool(info["natural_center"].get(p, False))] or \
                  [p for p in ids if info["position"].get(p) == "C"] or [ids[1]]
        c = centers[0]
        wings = [p for p in ids if p != c]
        wings = sorted(wings, key=lambda p: {"L": 0, "R": 2}.get(info["position"].get(p), 1))
        for s, p in zip(slots, [wings[0], c, wings[1]]):
            t.loc[t["slot"] == s, ["playerId", "name", "position"]] = [p, info["name"][p], info["position"][p]]
    return t


def as_tuple(table):
    return tuple((s, int(p)) for s, p in zip(table["slot"], table["playerId"]))


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------
def main():
    if not all(p.exists() for p in SIM.NEEDED):
        st.info("Franchise mode runs locally for now. It needs the season inputs built by notebooks 26 and 27, which "
                "aren't on the live site yet. The Almanac works as usual.")
        return
    FR, BX, SE = _src()
    st.markdown(CSS, unsafe_allow_html=True)
    st.title("Franchise")
    stamp = SIM.file_stamp()
    B = SIM.load(stamp)

    # ---- The newest update cache (the Simulator switch's rules) ----
    last_day = date.fromisoformat(B["schedule_downloaded"][:10])
    cache_dir, meta = SIM.latest_cache(), None
    cache_root, cache_stamp = None, None
    if cache_dir is not None:
        loaded = SIM.load_update(stamp, str(cache_dir), (cache_dir / "draws.npz").stat().st_mtime)
        if not isinstance(loaded, str):
            meta = loaded[2]
            cache_root, cache_stamp = str(SIM.UPDATED_DIR), (cache_dir / "draws.npz").stat().st_mtime
    latest_start = date.fromisoformat(meta["start"]) if meta else last_day
    max_day = max(last_day, latest_start)

    # ---- Setup ----
    teams = sorted(B["divisions"]["team"])
    if "fr_start" not in st.session_state:
        st.session_state["fr_start"] = latest_start               # default: start from the latest results
    c1, c2 = st.columns(2)
    team = c1.selectbox("Team", teams, index=teams.index(SIM.DEFAULT_TEAM), key="fr_team")
    start = c2.date_input("Start date", min_value=SIM.OPENING_NIGHT, max_value=max_day, key="fr_start",
                          help="Real results before this date are locked in; the rest is simulated.")
    start_str = start.isoformat()
    use_update = False
    if meta:
        through = date.fromisoformat(meta["evidence_through"])
        label = f"Use 2026-27 results so far (updated through {through:%b} {through.day})"
        if start >= latest_start:
            use_update = st.toggle(label, value=True, key=f"fr_use_{start_str}")
        else:
            st.toggle(label, value=False, disabled=True, key="fr_use_disabled")
            st.caption(f"Off for start dates before {latest_start:%b} {latest_start.day}: the update has already "
                       "seen games this run would simulate.")
    if start > last_day and not meta:
        st.error("No update cache has the real results for this start date. Run notebook 29, or pick an earlier date.")
        return
    ikey = (stamp, start_str, use_update, cache_root if meta else None, cache_stamp if meta else None)
    try:
        inputs = get_inputs(*ikey)
        FR.check_start(inputs["bundle"], start_str)
    except ValueError as e:
        st.error(str(e))
        return
    Bi = inputs["bundle"]

    sched = Bi["schedule"]
    mine = sched[((sched["home"] == team) | (sched["away"] == team)) & (sched["date"] >= start_str)]
    r1, r2 = st.columns([2, 1])
    rmode = r1.radio("Range", RANGES, horizontal=True, key="fr_range")
    if rmode == RANGES[1]:
        n = r2.number_input("Games", 1, max(len(mine), 1), min(10, max(len(mine), 1)), key="fr_n")
        rng = (rmode, int(n))
    elif rmode == RANGES[2]:
        last = date.fromisoformat(sched["date"].max())
        d = r2.date_input("Through", value=last, min_value=start, max_value=last, key="fr_end")
        rng = (rmode, d.isoformat())
    else:
        rng = (rmode,)
    trades = Bi["trades"]
    labels = {tid: SIM.trade_label(t) for tid, t in trades.groupby("trade_id", sort=True)}
    tkey = f"fr_trades_{start_str}"
    n_tr = len(st.session_state.get(tkey, SE.default_trades(trades, start_str)))
    with st.expander(f"Trades in effect: {n_tr} (edit)"):
        chosen = st.multiselect("Trades in effect", list(labels), default=SE.default_trades(trades, start_str),
                                format_func=labels.get, key=tkey,
                                help="Default: every trade made on or before the start date.")
    pool = Bi["players"][Bi["players"]["in_pool"]].sort_values(["team", "name"])
    who = {p: f"{nm} ({t}, {pos})" for p, nm, t, pos in zip(pool["playerId"], pool["name"], pool["team"], pool["position"])}
    default_sit = [p for p in (pd.read_csv(SIT_OUT_PATH)["playerId"] if SIT_OUT_PATH.exists() else []) if p in who]
    n_sit = len(st.session_state.get("fr_sit", default_sit))
    # A short list stays in view; a long one folds into an expander like the trades
    box = st.expander(f"Players sitting out: {n_sit} (edit)") if n_sit > 3 else st.container()
    with box:
        sit = st.multiselect("Players sitting out", list(who), default=default_sit, format_func=who.get, key="fr_sit",
                             help="Default: the weekly forecast's sit-out list (data/sit_out_2026-27.csv).")
    trade_ids, sit_out = tuple(sorted(chosen)), tuple(sorted(int(p) for p in sit))

    # ---- The lineup state: the model lineup until you edit it ----
    base = get_base(ikey, trade_ids, sit_out)
    model_table = display_order(FR.lineup_table(base, team), base)
    lkey = (team, ikey, trade_ids, sit_out)
    if st.session_state.get("fr_lines_key") != lkey:
        if "fr_lines_key" in st.session_state:
            st.session_state["fr_lines_note"] = "The model lineup came back, because the team, date, trades or sit-outs changed."
        st.session_state["fr_lines_key"] = lkey
        st.session_state["fr_table"] = model_table
    table = st.session_state["fr_table"]
    lineup = None if as_tuple(table) == as_tuple(model_table) else as_tuple(table)    # None = the model lineup
    seed = int(st.session_state.setdefault("fr_seed", 0))
    rkey = (ikey, team, rng, trade_ids, sit_out, lineup)

    # ---- Buttons ----
    def again():
        st.session_state["fr_seed"] += 1
        st.session_state["fr_play_now"] = True

    b1, b2, b3, b4 = st.columns([1.2, 1.3, 1.2, 1])
    play = b1.button("Play season", type="primary", key="fr_play")
    b2.button("Simulate again", on_click=again, key="fr_again")
    proj = b3.button("Projection", key="fr_proj_btn", help=f"{N_SIMS:,} seasons and every game's win probability, about 20 seconds.")
    b4.markdown(f"Seed **{seed}**")
    if SIM.PUBLIC and N_SIMS != 10000:
        st.caption(SIM.LIVE_NOTE)
    if play or st.session_state.pop("fr_play_now", False):
        with st.spinner("Playing the season..."):
            st.session_state["fr_story"] = {"key": rkey + (seed,), "res": run_story(*rkey, seed)}
    if proj:
        with st.spinner(f"Simulating {N_SIMS:,} seasons and every game's chances (about 20 seconds the first time)..."):
            st.session_state["fr_projection"] = {"key": rkey + (seed,), "res": run_projection(*rkey, seed),
                                                 "probs": run_probs(*rkey, seed)}
    story_state = st.session_state.get("fr_story")
    proj_state = st.session_state.get("fr_projection")
    ratings = inputs["ratings"]
    st.markdown(f"**Ratings:** {ratings}. **Start:** {start_str}. **Range:** {' '.join(str(x) for x in rng)}. "
                f"**Trades:** {', '.join(trade_ids) or 'none'}. **Sitting out:** "
                f"{', '.join(who[p].split(' (')[0] for p in sit_out) or 'nobody'}. **Lineup:** "
                f"{'model' if lineup is None else 'your edits'}.")
    for name, state in [("season", story_state), ("projection", proj_state)]:
        if state and state["key"][:-1] != rkey:
            st.warning(f"The controls or the lineup changed since the shown {name}. Press "
                       f"**{'Play season' if name == 'season' else 'Projection'}** to update it.")
    with st.expander("How it works"):
        st.markdown(f"""
- **Play season** plays one possible season with your lineup (seeded: the same inputs and seed always give the
  same season; **Simulate again** picks a new seed). Real games before the start date are locked in.
- **Projection** plays the same choices {N_SIMS:,} times: the range of outcomes and every game's win chance
  (about 20 seconds the first time; the same inputs come back instantly).
- **Lineups stay fixed** for the whole range, at full health. {NO_CHEMISTRY}
- **Box scores** split each player's simulated goals and assists across his team's games (notebook 32). {NOT_IN_BOX}
- **Progression** re-runs the projection one season later with the simulated season added (notebook 31).
""")

    tabs = st.tabs(["Lines", "Calendar", "Season", "Progression"])
    with tabs[0]:
        lines_tab(FR, Bi, base, team, model_table, lineup, rkey, seed, proj_state)
    with tabs[1]:
        calendar_tab(BX, Bi, team, start_str, story_state, proj_state, rkey)
    with tabs[2]:
        season_tab(team, story_state, proj_state, rkey, rng[0] == RANGES[0])
    with tabs[3]:
        progression_tab(team, story_state, rkey, rng, ikey, trade_ids, sit_out, lineup, seed, Bi["trades"])


# ---------------------------------------------------------------------------
# 1. Lines
# ---------------------------------------------------------------------------
def spot_name(slot):
    """F4 -> 'Line 2 LW', D3 -> 'Pair 2 LD', G1 -> 'starting goalie'."""
    g, n = slot[0], int(slot[1:])
    if g == "F":
        return f"Line {(n - 1) // 3 + 1} {F_LABELS[(n - 1) % 3]}"
    if g == "D":
        return f"Pair {(n - 1) // 2 + 1} {D_LABELS[(n - 1) % 2]}"
    return "starting goalie" if n == 1 else "backup goalie"


def card_html(badge, row, minutes, pts, pts_label, url=None, note=""):
    """One player card. Goalies show their share of starts instead of minutes; pts=None hides the points slot
    (no Projection yet); note: one short extra line (the starter card)."""
    if row["group"] == "G":
        usage = f"about {minutes / 60:.0%} of starts"
    else:
        usage = f"{minutes:.1f} min"
    sub = f"{int(row['age'])} yrs &middot; OVR {int(row['ovr'])} &middot; {usage}"
    extra = f"<div class='fr-note' title='{note}'>{note}</div>" if note else ""
    right = f"<div class='fr-pts'>{pts}<span>{pts_label}</span></div>" if pts is not None else ""
    return (f"<div class='fr-card'>{photo_html(url)}<div class='fr-text'>"
            f"<span class='fr-name' title='{row['name']}'><span class='fr-badge'>{badge}</span>{row['name']}</span>"
            f"<div class='fr-sub'>{sub}</div>{extra}</div>{right}</div>")


def lines_tab(FR, B, base, team, model_table, lineup, rkey, seed, proj_state):
    if "fr_lines_note" in st.session_state:
        st.info(st.session_state.pop("fr_lines_note"))
    table = st.session_state["fr_table"]
    info = base[base["team"] == team].drop_duplicates("playerId").set_index("playerId")
    # Minutes and warnings for the current table, straight from the engine (instant, no simulation)
    try:
        lu, _, warnings = FR.apply_overrides(base, B, None if lineup is None else _overrides(team, lineup))
        errors = []
    except ValueError as e:
        lu, warnings, errors = base, [], [str(e)]
    mins = lu[lu["team"] == team].set_index("playerId")["minutes_per_game"]

    # Projected points on the cards: from the last Projection, if it was run with exactly this lineup
    pts = {}
    if proj_state and proj_state["key"][:-1] == rkey:
        p = proj_state["res"]
        pts.update(p["team_skaters"]["season"].set_index("playerId")["p"].round().astype(int).to_dict())
        pts.update({k: f"{v:.0f}" for k, v in p["team_goalies"]["season"].set_index("playerId")["w"].to_dict().items()})

    def apply(change):
        st.session_state["fr_table"] = change(st.session_state["fr_table"])

    def on_pick(slot, key):
        """A choice in a card's pencil or X menu: swap with a dressed player, or dress a scratched one."""
        pid = st.session_state.get(key)
        if pid is None:
            return
        t = st.session_state["fr_table"]
        mine = int(t.loc[t["slot"] == slot, "playerId"].iloc[0])
        if pid in set(t["playerId"]):
            other = t.loc[t["playerId"] == pid, "slot"].iloc[0]
            apply(lambda x: FR.swap_slots(x, team, slot, other))
        else:
            apply(lambda x: FR.replace(x, team, mine, pid, base))
        st.session_state[key] = None                      # empty the menu again

    dressed = set(table["playerId"])
    pool = info.reset_index()

    def options(group_is_goalie, undressed_only):
        d = pool[(pool["group"] == "G") == group_is_goalie]
        if undressed_only:
            d = d[~d["playerId"].isin(dressed)]
        return list(d.sort_values(["ovr", "proj_war_60"], ascending=False)["playerId"])

    def label(pid):
        r = info.loc[pid]
        where = table.loc[table["playerId"] == pid, "slot"]
        tag = where.iloc[0] if len(where) else ("call-up" if r["status"] == CALLUP else "scratched")
        return f"{r['name']} ({r['position']}, OVR {int(r['ovr'])}, {tag})"

    shots = headshots(HEADSHOTS_PATH.stat().st_mtime if HEADSHOTS_PATH.exists() else 0)
    g_ovr = {s: int(info.loc[int(table.loc[table["slot"] == s, "playerId"].iloc[0]), "ovr"]) for s in ["G1", "G2"]}
    starter_note = "Starter chosen by last season's workload and projection" if g_ovr["G2"] > g_ovr["G1"] else ""

    def card(slot, badge):
        pid = int(table.loc[table["slot"] == slot, "playerId"].iloc[0])
        r = info.loc[pid]
        # The card takes most of the width; its pencil and X sit tight on the right (stacked under it on a phone)
        c_card, c_icons = st.columns([9, 1], gap="small", vertical_alignment="center")
        shown_pts = pts.get(pid, "0") if pts else None              # no Projection yet: no points slot at all
        c_card.markdown(card_html(badge, r, float(mins.get(pid, 0.0)), shown_pts,
                                  "proj W" if r["group"] == "G" else "proj P", shots.get(pid),
                                  starter_note if slot == "G1" else ""), unsafe_allow_html=True)
        is_g = r["group"] == "G"
        with c_icons.popover("", icon=":material/edit:", key=f"fr_ed_{slot}",
                             help="Change: swap with a dressed player or dress someone else"):
            k = f"fr_pick_{slot}"
            PS.player_search("Search a player", [p for p in options(is_g, False) if p != pid], label, key=k,
                             placeholder="Type part of a name", on_change=on_pick, args=(slot, k),
                             pick_label=f"Put in {spot_name(slot)} (a dressed player swaps places)",
                             pick_placeholder="Pick a player")
        with c_icons.popover("", icon=":material/close:", key=f"fr_xx_{slot}",
                             help=f"Scratch {r['name']} and pick a replacement"):
            k = f"fr_x_{slot}"
            PS.player_search("Search a player", options(is_g, True), label, key=k, placeholder="Type part of a name",
                             on_change=on_pick, args=(slot, k), pick_label=f"Scratch {r['name']} and dress:",
                             pick_placeholder="Pick a replacement")

    st.caption(NO_CHEMISTRY)
    st.markdown("<div class='fr-row'>Forwards</div>", unsafe_allow_html=True)
    for k in range(4):
        st.markdown(f"<div class='fr-row'>Line {k + 1}</div>", unsafe_allow_html=True)
        for col, lab, i in zip(st.columns(3), F_LABELS, (1, 2, 3)):
            with col:
                card(f"F{3 * k + i}", lab)
    st.markdown("<div class='fr-row'>Defencemen</div>", unsafe_allow_html=True)
    for k in range(3):
        st.markdown(f"<div class='fr-row'>Pair {k + 1}</div>", unsafe_allow_html=True)
        for col, lab, i in zip(st.columns(2), D_LABELS, (1, 2)):
            with col:
                card(f"D{2 * k + i}", lab)
    st.markdown("<div class='fr-row'>Goaltenders</div>", unsafe_allow_html=True)
    g1, g2 = st.columns(2)
    with g1:
        st.markdown("<div class='fr-row'>Starting goalie</div>", unsafe_allow_html=True)
        card("G1", "G")
    with g2:
        st.markdown("<div class='fr-row'>Backup goalie</div>", unsafe_allow_html=True)
        card("G2", "G")
    st.caption("How the model orders goalies (notebook 23): half his games per 82 in his last NHL season, half his "
               "projection, each compared across the league. It doesn't count 2026-27 starts. The starter plays about "
               f"{SIM_share(B):.0%} of games; the backup starts the second night of back-to-backs. Use the pencil to "
               "change the order.")

    for e in errors:
        st.error(e)
    if warnings:
        st.markdown("**Things to know about this lineup**")
        for w in warnings:
            st.markdown(f"- {w}")
    extras = pool[~pool["playerId"].isin(dressed)].sort_values(["group", "ovr"], ascending=[True, False])
    st.markdown("**Scratched / available**")
    _table(st, pd.DataFrame({"Player": extras["name"], "Pos": extras["position"], "Age": extras["age"].astype(int),
                               "OVR": extras["ovr"].astype(int),
                               "Call-up": np.where(extras["status"] == CALLUP, "yes", "")}),
                 hide_index=True, width="stretch")
    c1, c2 = st.columns(2)
    if c1.button("Reset to model lineup", key="fr_reset"):
        st.session_state["fr_table"] = model_table
        st.rerun()

    # ---- Impact: this lineup vs. the model lineup, 10,000 seasons each, same seed ----
    st.markdown(f"**Impact of your lineup** ({N_SIMS:,} seasons each, same seed, so player luck is shared)")
    if c2.button("Update impact", key="fr_impact"):
        with st.spinner(f"Simulating both lineups {N_SIMS:,} times..."):
            a = run_projection(*rkey[:-1], None, seed)
            b = a if lineup is None else run_projection(*rkey, seed)
            st.session_state["fr_impact_res"] = {"key": rkey + (seed,), "d": FR.paired_change(a, b, team),
                                                 "a": a["team_range"], "b": b["team_range"]}
    imp = st.session_state.get("fr_impact_res")
    if not imp:
        st.caption("Press Update impact to compare this lineup with the model lineup.")
        return
    if imp["key"][:-1] != rkey:
        st.caption("The lineup changed since the last impact. Press Update impact.")
    d, a, b = imp["d"], imp["a"], imp["b"]
    pa = "final_points" if "final_points" in a else "points"
    m1, m2 = st.columns(2)
    _metric(m1, "Projected points", f"{b[pa]:.1f}", f"{d['points']:+.2f} (± {d['points_2se']:.2f})")
    if "playoff_pct" in d:
        _metric(m2, "Playoffs", f"{b['playoff_pct']:.1f}%", f"{d['playoff_pct']:+.2f} pts (± {d['playoff_pct_2se']:.2f})")
    st.caption(f"Model lineup: {a[pa]:.1f} points" + (f", playoffs {a['playoff_pct']:.1f}%." if "playoff_pct" in a else ".")
               + " ± is twice the standard error of the season-by-season difference: changes inside it are noise.")


def SIM_share(B):
    return float(B["share"])


# ---------------------------------------------------------------------------
# 2. Calendar
# ---------------------------------------------------------------------------
@st.dialog("Box score", width="large")
def box_dialog(split, game_id):
    """The click on a game: everything comes from boxscore.box_score, the same table the Season tab sums."""
    import boxscore as BX
    b = BX.box_score(split, game_id)
    st.subheader(b["score"])
    st.caption(f"{b['date']} ({b['kind']} game)")
    if b["kind"] == "real":
        st.info("Real game: NHL boxscores don't pair goals with assists, so there's no goal list.")
    else:
        g = b["goals"].rename(columns={"team": "Team", "goal_no": "#", "scorer_name": "Scorer",
                                       "assist1_name": "Assist", "assist2_name": "Assist 2"})
        st.markdown("**Goals** (the engine has no goal times, so these aren't in game order)")
        _table(st, g.fillna(""), hide_index=True, width="stretch")
    st.markdown("**Goalies**")
    _table(st, b["goalies"].rename(columns={"team": "Team", "name": "Goalie", "ga": "GA", "decision": "Dec",
                                              "minutes": "Min"}).round({"Min": 1}),
                 hide_index=True, width="stretch")
    for t in b["skaters"]["team"].unique():
        s = b["skaters"][b["skaters"]["team"] == t]
        st.markdown(f"**{t} skaters**")
        _table(st, s.drop(columns="team").rename(columns={"name": "Player", "position": "Pos", "g": "G", "a": "A",
                                                            "p": "P", "minutes": "Min"}).round({"Min": 1}),
                     hide_index=True, width="stretch")
    st.caption(b["note"])


def calendar_tab(BX, B, team, start, story_state, proj_state, rkey):
    c1, c2 = st.columns(2)
    names = [f"{cal.month_name[m]} {y}" for y, m in MONTHS]
    first = next((i for i, (y, m) in enumerate(MONTHS) if f"{y}-{m:02d}" == start[:7]), 0)
    pick = c1.selectbox("Month", names, index=first, key="fr_month")
    y, m = MONTHS[names.index(pick)]
    mode = c2.radio("Show", ["This season (story)", "Projection (win %)"], horizontal=True, key="fr_cal_mode")
    month = f"{y}-{m:02d}"
    allg = BX.calendar(BX.season_games(B, start), team, month)          # every game of the month, with real results
    split = None
    if mode.startswith("This"):
        if not story_state or story_state["key"][:-1] != rkey:
            st.info("Press **Play season** to fill the calendar with results.")
        else:
            split = story_state["res"]["split"]
            res = BX.calendar(split["games"], team, month).set_index("game_id")
            allg["result"] = allg["game_id"].map(res["result"]).fillna(allg.get("result", pd.Series("", index=allg.index)))
            allg["record"] = allg["game_id"].map(res["record"])
            allg["kind"] = allg["game_id"].map(res["kind"]).fillna("not in range")
    else:
        if not proj_state or proj_state["key"][:-1] != rkey:
            st.info("Press **Projection** to see every game's win chance.")
        else:
            wp = BX.calendar(BX.season_games(B, start), team, month, probs=proj_state["probs"]["games"]).set_index("game_id")
            allg["win_pct"] = allg["game_id"].map(wp["win_pct"])
            allg["ot_pct"] = allg["game_id"].map(wp["ot_pct"])
    by_day = {int(d[8:10]): r for d, r in zip(allg["date"], allg.to_dict("records"))}
    tile_css = []
    # Weekday headers as one row (hidden on a phone, where the days stack one per line)
    st.markdown("<div class='fr-weekhead'>" + "".join(f"<span class='fr-dnum'>{n}</span>" for n in
                ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) + "</div>", unsafe_allow_html=True)
    for week in cal.monthcalendar(y, m):
        for col, day in zip(st.columns(7), week):
            with col:
                if day == 0:
                    continue
                g = by_day.get(day)
                if g is None:
                    st.markdown(f"<div class='fr-day fr-off'><span class='fr-dnum'>{day}</span></div>", unsafe_allow_html=True)
                    continue
                opp = ("vs " if g["home_away"] == "home" else "@ ") + g["opponent"]
                res = g.get("result") or ""
                res = res if isinstance(res, str) else ""
                kind = res.split()[0] if res else ""
                win = g.get("win_pct")
                pct = f"Win {win:.0f}%" if isinstance(win, float) and not np.isnan(win) else ""
                real = g["kind"] == "real"
                if split is not None and g["kind"] in ("real", "simulated"):
                    # The tile itself is the button that opens the box score; its border shows the result
                    key = f"fr_box_{g['game_id']}"
                    color = {"W": "#2E9E44", "L": "#E0453A", "OTL": "#D69E2E"}.get(kind, "rgba(128,128,128,0.5)")
                    tile_css.append(f".st-key-{key} button {{border:2px {'dashed' if real else 'solid'} {color};}}")
                    label = f"**{day}**  \n**{opp}**  \n{res or pct}" + ("  \nreal" if real else "")
                    if st.button(label, key=key, width="stretch", help="Open the box score"):
                        box_dialog(split, g["game_id"])
                else:
                    line = f"<span class='fr-{kind}'>{res}</span>" if res else pct
                    tag = "<div class='fr-real'>real</div>" if real else ""
                    st.markdown(f"<div class='fr-day'><span class='fr-dnum'>{day}</span><div class='fr-opp'>{opp}</div>"
                                f"<div>{line}</div>{tag}</div>", unsafe_allow_html=True)
    if tile_css:                                   # one border color per game tile (Streamlit tags keyed buttons st-key-<key>)
        st.markdown("<style>" + "\n".join(tile_css) + "</style>", unsafe_allow_html=True)
    st.caption("Click a game for its box score. Border: green win, red regulation loss, amber overtime or shootout "
               "loss; dashed = a real game. Team abbreviations only. " + NOT_IN_BOX)


# ---------------------------------------------------------------------------
# 3. Season (everything summed from the box scores)
# ---------------------------------------------------------------------------
def season_totals(split):
    """Team standings, skater lines and goalie lines summed from the per-game tables (the box scores)."""
    g = split["games"].dropna(subset=["home_score"])
    rows = []
    for side, other in [("home", "away"), ("away", "home")]:
        won = g[f"{side}_score"] > g[f"{other}_score"]
        rows.append(pd.DataFrame({"team": g[side], "w": won.astype(int), "otl": (~won & g["ot"]).astype(int),
                                  "l": (~won & ~g["ot"]).astype(int)}))
    st_ = pd.concat(rows).groupby("team").sum()
    st_["gp"] = st_["w"] + st_["l"] + st_["otl"]
    st_["points"] = 2 * st_["w"] + st_["otl"]
    pg = split["player_games"].sort_values(["date", "game_id"])
    sk = pg[pg["position"] != "G"].groupby("playerId").agg(name=("name", "last"), team=("team", "last"),
                                                           position=("position", "last"), gp=("game_id", "size"),
                                                           g=("g", "sum"), a=("a", "sum"))
    sk["p"] = sk["g"] + sk["a"]
    gk = pg[pg["position"] == "G"].groupby("playerId").agg(
        name=("name", "last"), team=("team", "last"), gp=("game_id", "size"),
        w=("decision", lambda x: int((x == "W").sum())), l=("decision", lambda x: int((x == "L").sum())),
        otl=("decision", lambda x: int((x == "OTL").sum())), ga=("ga", "sum"), minutes=("minutes", "sum"))
    gk["gaa"] = np.where(gk["minutes"] > 0, gk["ga"] / gk["minutes"].where(gk["minutes"] > 0, 1) * 60, np.nan)
    return st_, sk.reset_index(), gk.reset_index()


def season_tab(team, story_state, proj_state, rkey, full_season):
    if not story_state or story_state["key"][:-1] != rkey:
        st.info("Press **Play season** to see the season.")
        return
    import altair as alt
    story, split = story_state["res"]["story"], story_state["res"]["split"]
    standings, sk, gk = season_totals(split)
    me = standings.loc[team]
    pg = split["player_games"]
    gf = int(pg[(pg["team"] == team) & (pg["position"] != "G")]["g"].sum())
    ga = int(pg[(pg["opponent"] == team) & (pg["position"] != "G")]["g"].sum())
    cols = st.columns(3 if full_season else 4)       # a full season's pace equals its points, so it's left out
    _metric(cols[0], "Record", f"{me['w']}-{me['l']}-{me['otl']}")
    _metric(cols[1], "Points", f"{me['points']}")
    if not full_season:
        _metric(cols[2], "Pace per 84", f"{me['points'] / me['gp'] * 84:.0f}")
    _metric(cols[-1], "GF-GA", f"{gf}-{ga}")
    st.caption(f"{story['season_label'].capitalize()}. GF and GA count goals players scored, so a shootout win is in "
               "the score but not in GF. Everything on this tab is added up from the box scores.")

    # Points by game: the story, and the projection's average and 10th-90th band
    tg = split["games"][((split["games"]["home"] == team) | (split["games"]["away"] == team))].dropna(subset=["home_score"])
    home = tg["home"] == team
    won = np.where(home, tg["home_score"] > tg["away_score"], tg["away_score"] > tg["home_score"])
    pts = np.where(won, 2, tg["ot"].astype(int))
    line = pd.DataFrame({"game": np.arange(1, len(tg) + 1), "points": np.cumsum(pts), "what": "this season"})
    layers = []
    if proj_state and proj_state["key"][:-1] == rkey and "team_games" in proj_state["res"]["run"]:
        tgp = proj_state["res"]["run"]["team_games"]["points"]
        n_real = int((tg["kind"] == "real").sum())
        real_pts = int(pts[:n_real].sum())
        cum = real_pts + np.cumsum(tgp, axis=1)
        band = pd.DataFrame({"game": n_real + np.arange(1, cum.shape[1] + 1), "mean": cum.mean(0),
                             "p10": np.percentile(cum, 10, axis=0), "p90": np.percentile(cum, 90, axis=0)})
        layers.append(alt.Chart(band).mark_area(opacity=0.25, color="#8FA3BF").encode(x="game", y="p10", y2="p90"))
        layers.append(alt.Chart(band).mark_line(color="#8FA3BF", strokeDash=[4, 3]).encode(x="game", y="mean"))
    layers.append(alt.Chart(line).mark_line(color="#C8102E").encode(
        x=alt.X("game", title="Game"), y=alt.Y("points", title="Points")))
    st.altair_chart(alt.layer(*layers), width="stretch")
    st.caption(f"Red: this season. Gray (after Projection): the {N_SIMS:,}-season average and its 10th to 90th range.")

    st.subheader("Standings")
    divs = story["standings"].set_index("team")
    st_ = standings.join(divs[["division"] + (["seed"] if "seed" in divs else [])])
    if "seed" in divs:
        assert (divs["points"].reindex(st_.index) == st_["points"]).all()   # the engine's table = the box scores
    for tab, div in zip(st.tabs(sorted(st_["division"].unique())), sorted(st_["division"].unique())):
        with tab:
            d = st_[st_["division"] == div].sort_values(["points", "w"], ascending=False).reset_index()
            cols = (["seed"] if "seed" in d else []) + ["team", "gp", "w", "l", "otl", "points"]
            _table(st, d[cols].rename(columns={"seed": "Seed", "team": "Team", "gp": "GP", "w": "W", "l": "L",
                                                 "otl": "OTL", "points": "PTS"}), hide_index=True, width="stretch")
    if "seed" not in divs:
        st.caption("Seeds appear only for a full season.")

    st.subheader("Leaders")
    for title, d in [(f"{team}", sk[sk["team"] == team]), ("League", sk)]:
        st.markdown(f"**{title}**")
        cols = st.columns(3)
        for c, (stat, nm) in zip(cols, [("p", "Points"), ("g", "Goals"), ("a", "Assists")]):
            top = d.sort_values([stat, "p"], ascending=False).head(10)
            _table(c, pd.DataFrame({"Player": (top["name"] + (" (" + top["team"] + ")" if title == "League" else "")).to_numpy(),
                                      nm[0]: top[stat].astype(int).to_numpy()}), hide_index=True, width="stretch")
    st.subheader("Goalies")
    g = gk[gk["team"] == team].sort_values("gp", ascending=False)
    _table(st, g[["name", "gp", "w", "l", "otl", "gaa"]].rename(columns={"name": "Goalie", "gp": "GP", "w": "W", "l": "L",
                                                                           "otl": "OTL", "gaa": "GAA"}).round({"GAA": 2}),
                 hide_index=True, width="stretch")
    st.caption("GAA leaves out empty-net goals and shootouts; a simulated start counts as 60 minutes.")


# ---------------------------------------------------------------------------
# 4. Progression
# ---------------------------------------------------------------------------
def arrow(row):
    ch = row["change"]
    if pd.isna(ch):
        return f"{row['ovr_before']} → left"
    sign = "▲" if ch > 0 else ("▼" if ch < 0 else "=")
    return f"{row['ovr_before']} → {row['ovr_after']}  {sign} {int(ch):+d}"


def color_change(v):
    if pd.isna(v):
        return ""
    return "color: #2E7D32; font-weight: 700" if v > 0 else ("color: #C62828; font-weight: 700" if v < 0 else "color: #8A94A6")


@st.cache_data(show_spinner=False)
def progression_names(ids):
    """NHL spellings for the progression tables (their names come from the ratings file, built from MoneyPuck,
    which drops accented letters): app_data/names.csv plus the private profiles (this tab is local only)."""
    import public_names as PN
    return {**PN.local_names(ids, PN.profile_dirs(ROOT)), **PN.load_names(ROOT / "app_data" / "names.csv")}


def fix_progression_names(t):
    """A copy of a progression table with accent-damaged names fixed ("Tim Sttzle" -> "Tim Stützle"); nothing else
    changes."""
    import public_names as PN
    return PN.fix_names(t, progression_names(tuple(sorted(int(p) for p in t["playerId"]))))


def progression_tab(team, story_state, rkey, rng, ikey, trade_ids, sit_out, lineup, seed, trades):
    if not all(p.exists() for p in PROGRESSION_FILES):
        st.info("Progression runs locally for now. Its engine refits the rating models from 18 seasons of real "
                "history, which isn't on the live site. Lines, Calendar and Season work here as usual.")
        return
    if rng[0] != RANGES[0]:
        st.info("Progression needs a full season: set the range to Rest of season and press Play season.")
        return
    if not story_state or story_state["key"][:-1] != rkey:
        st.info("Press **Play season** first: progression reads that season.")
        return
    st.caption("Next season's OVR = the same projection that made today's ratings, run one season later with this "
               "simulated season added (notebook 31). The first run builds the engine, about 15 to 20 seconds.")
    if st.button("Compute progression", key="fr_prog_btn"):
        st.session_state["fr_prog_on"] = True
    if not st.session_state.get("fr_prog_on"):
        return
    with st.spinner("Building the progression engine and re-projecting every player..."):
        t = run_progression(story_state["key"])
    t = fix_progression_names(t)
    t["team"] = team_now(t.set_index("playerId")["team"], trades, trade_ids).to_numpy()   # after the trades in effect
    d = t[t["team"] == team].copy()
    d = d.sort_values(["ovr_after", "ovr_before"], ascending=False)
    d["OVR"] = d.apply(arrow, axis=1)
    show = d[["name", "position", "age", "OVR", "change", "aging_part", "season_part", "season_line", "flag"]].rename(
        columns={"name": "Player", "position": "Pos", "age": "Age", "change": "Change", "aging_part": "Aging part",
                 "season_part": "Season part", "season_line": "Season", "flag": "Note"})
    st.markdown(f"**{team}** (its organization after the trades in effect)")
    _table(st, show.style.map(color_change, subset=["Change"]).format(
        {"Aging part": "{:+.1f}", "Season part": "{:+.1f}", "Age": "{:.0f}", "Change": lambda v: "" if pd.isna(v) else f"{int(v):+d}"}),
        hide_index=True, width="stretch")
    st.caption("Aging part: what his rating does with a season exactly at his projection (age, experience, his oldest "
               "season leaving the three-season window). Season part: how this season moved it. They add up to the "
               "exact change; the whole-number change can differ by rounding.")
    import progression as PG
    up, down = PG.risers_fallers(t, 10)
    c1, c2 = st.columns(2)
    for c, title, x in [(c1, "League risers", up), (c2, "League fallers", down)]:
        c.markdown(f"**{title}**")
        _table(c, pd.DataFrame({"Player": (x["name"] + " (" + x["team"] + ")").to_numpy(), "OVR": x.apply(arrow, axis=1).to_numpy()}),
                    hide_index=True, width="stretch")
    if st.button("Expected changes (10,000 seasons)", key="fr_prog_many"):
        with st.spinner("10,000 seasons of progression (about 12 seconds)..."):
            st.session_state["fr_prog_many_res"] = {"key": rkey + (seed,),
                                                "t": run_progression_many(ikey, team, trade_ids, sit_out, lineup, seed)}
    pm = st.session_state.get("fr_prog_many_res")
    if pm and pm["key"][:-1] == rkey:
        m = fix_progression_names(pm["t"])
        m = m.assign(team=team_now(m.set_index("playerId")["team"], trades, trade_ids).to_numpy())
        m = m[(m["team"] == team)].sort_values("expected_exact_change", ascending=False)
        st.markdown(f"**{team}: expected change over 10,000 seasons**")
        _table(st, m[["name", "position", "age", "ovr_before", "expected_change", "pct_up3", "pct_down3"]].rename(
            columns={"name": "Player", "position": "Pos", "age": "Age", "ovr_before": "OVR now", "expected_change": "Expected change",
                     "pct_up3": "% +3 or more", "pct_down3": "% -3 or worse"}).round(1), hide_index=True, width="stretch")


if __name__ == "__main__":       # Streamlit runs a page as "__main__"; importing this file (tests) doesn't run it
    main()
