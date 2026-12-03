"""
The public "Latest forecast" view: the first thing on the Forecast page, and the only Forecast view on the live site.

It reads ONLY app_data/forecast/<evidence date>/ (players.csv, teams.csv, meta.json): the weekly snapshots that
notebook 29 exports with src/public_forecast.py and that are committed to GitHub. Nothing from data/ (private) is
ever read. Every file is checked against public_forecast's allowlists when it's loaded; an entry with a file that
fails is skipped, with a warning, so nothing unchecked reaches the page.

Three views (app_pages/forecast.py calls show_latest()):
  - Standings: each division, points so far and projected, the 10th-90th range, playoff, division and Presidents'
    odds, and the change since the previous entry (named by its date);
  - Team: a team's playoff odds and projected points across every entry, and its roster;
  - Players: a sortable leaderboard of projected season points (skaters; goalie projections aren't published).

Only pandas, altair (it comes with Streamlit), public_forecast and public_headshots (pandas only) are imported, so
it runs on the live site, which has no data/ folder and no scipy. The roster and leaderboard show each player's photo
from app_data/headshots.csv (checked on load like the snapshots); a player without a photo gets the silhouette.
"""

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent            # the project folder (this file is in app_pages/)
SNAP_ROOT = ROOT / "app_data" / "forecast"
HEADSHOTS_PATH = ROOT / "app_data" / "headshots.csv"   # NHL photo URL or the silhouette
GITHUB_URL = "https://github.com/ryanc2525/hockey-war/tree/main/app_data/forecast"
DEFAULT_TEAM = "DET"
CREDIT = "Player stats from MoneyPuck.com and the NHL."
# The 2026-27 alignment (the snapshots don't carry divisions; checked against the simulator's table locally)
DIVISIONS = {"Atlantic": ["BOS", "BUF", "DET", "FLA", "MTL", "OTT", "TBL", "TOR"],
             "Metropolitan": ["CAR", "CBJ", "NJD", "NYI", "NYR", "PHI", "PIT", "WSH"],
             "Central": ["CHI", "COL", "DAL", "MIN", "NSH", "STL", "UTA", "WPG"],
             "Pacific": ["ANA", "CGY", "EDM", "LAK", "SEA", "SJS", "VAN", "VGK"]}
POSITIONS = {"Forwards": ["C", "L", "R"], "Defensemen": ["D"], "Goalies": ["G"]}

# Page-scoped style (class prefix lf-), with see-through colors so it reads in the light and the dark theme
CSS = """
<style>
[data-testid="stMainBlockContainer"] {max-width:1200px;}   /* this page only: the standings need the room */
.lf-table {width:100%; border-collapse:collapse; font-size:0.86rem; margin-bottom:0.6rem;}
.lf-table th {text-align:right; font-weight:600; opacity:0.7; padding:4px 6px; border-bottom:1px solid rgba(128,128,128,0.4);
              white-space:nowrap;}
.lf-table td {text-align:right; padding:4px 6px; border-bottom:1px solid rgba(128,128,128,0.15); white-space:nowrap;}
.lf-table th.l, .lf-table td.l {text-align:left;}
.lf-table th.grp {text-align:center; border-bottom:1px solid rgba(128,128,128,0.4);}
.lf-table {table-layout:fixed;}                       /* same column widths in every division's table */
.lf-team {font-weight:700;}
.lf-bar {position:relative; width:110px; height:12px; display:inline-block; vertical-align:middle;}
.lf-bar .rng {position:absolute; top:3px; height:6px; border-radius:3px; background:rgba(66,133,244,0.45);}
.lf-bar .avg {position:absolute; top:0; width:2px; height:12px; background:currentColor;}
.lf-up {color:#2E9E44; font-weight:700;} .lf-down {color:#E0453A; font-weight:700;} .lf-flat {opacity:0.5;}
</style>
"""


# ---------------------------------------------------------------------------
# Loading: every snapshot folder, each file checked against the allowlists
# ---------------------------------------------------------------------------
def _pf():
    """src/public_forecast.py: the allowlists and the check (pandas only, safe on the live site)."""
    if str(ROOT / "src") not in sys.path:
        sys.path.append(str(ROOT / "src"))
    import public_forecast
    return public_forecast


def _ph():
    """src/public_headshots.py: the silhouette and the headshots check (pandas only)."""
    _pf()                                                # puts src/ on the path
    import public_headshots
    return public_headshots


@st.cache_data(show_spinner=False)
def load_headshots(stamp):
    """playerId -> photo (an NHL URL or the built-in silhouette). The file is checked against its allowlist first;
    if it's missing or fails, every player gets the silhouette."""
    PH = _ph()
    try:
        h = pd.read_csv(HEADSHOTS_PATH)
        PH.check_public_headshots(h)
    except (ValueError, OSError):
        return {}
    return h.set_index("playerId")["headshot"].to_dict()


def photos(ids):
    """A Photo column for st.dataframe: each player's photo, the silhouette if he isn't in the file."""
    shots = load_headshots(HEADSHOTS_PATH.stat().st_mtime if HEADSHOTS_PATH.exists() else 0)
    return ids.map(shots).fillna(_ph().SILHOUETTE)


PHOTO = {"Photo": st.column_config.ImageColumn("", width="small")}
PHOTO_ROW = 42                                           # rows tall enough to see a face


def _stamp():
    """The snapshot files' modification times: part of the cache key, so a new entry is picked up."""
    return tuple(sorted((str(p), p.stat().st_mtime) for p in SNAP_ROOT.glob("*/*"))) if SNAP_ROOT.exists() else ()


@st.cache_data(show_spinner=False)
def load_entries(stamp):
    """
    Every snapshot folder, oldest first: {date: {"players", "teams", "meta"}}, plus a list of skipped entries
    (folder, reason). An entry is kept only if all three files are there and each passes public_forecast's check
    (its allowlist and the raw-stat word guard).
    """
    PF = _pf()
    entries, skipped = {}, []
    for name in PF.snapshots(SNAP_ROOT):
        d = SNAP_ROOT / name
        missing = [f for f in PF.FILES if not (d / f).exists()]
        if missing:
            skipped.append((name, f"missing {', '.join(missing)}"))
            continue
        try:
            players = pd.read_csv(d / "players.csv")
            teams = pd.read_csv(d / "teams.csv")
            meta = json.loads((d / "meta.json").read_text())
            PF.check_public(players.columns, PF.PLAYER_COLS, f"{name}/players.csv")
            PF.check_public(teams.columns, PF.TEAM_COLS, f"{name}/teams.csv")
            PF.check_public(meta.keys(), PF.META_KEYS, f"{name}/meta.json")
        except (ValueError, OSError) as e:
            skipped.append((name, str(e)))
            continue
        entries[name] = {"players": players, "teams": teams, "meta": meta}
    return entries, skipped


def nice(day):
    """'2026-11-30' -> 'Nov 30, 2026'; short=True style is used for column headers."""
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}, {d.year}"


def short(day):
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def _arrow(x, digits, unit=""):
    """A colored change: green up, red down, gray when it rounds to 0."""
    if pd.isna(x):
        return "<span class='lf-flat'>-</span>"
    r = round(float(x), digits)
    if r == 0:
        return f"<span class='lf-flat'>{0:.{digits}f}{unit}</span>"
    cls, sign = ("lf-up", "▲") if r > 0 else ("lf-down", "▼")
    return f"<span class='{cls}'>{sign} {abs(r):.{digits}f}{unit}</span>"


# ---------------------------------------------------------------------------
# The view
# ---------------------------------------------------------------------------
def show_latest():
    st.markdown(CSS, unsafe_allow_html=True)
    entries, skipped = load_entries(_stamp())
    for name, why in skipped:
        st.warning(f"The snapshot {name} isn't shown: it failed the public data check ({why}).")
    if not entries:
        st.info("No public forecast snapshot is available yet.")
        return
    dates = list(entries)                                   # oldest first
    latest = dates[-1]
    prev = dates[-2] if len(dates) > 1 else None
    E = entries[latest]
    st.subheader(f"Forecast as of games through {nice(latest)}")
    st.markdown(f"Updated weekly. Each entry uses real games through its date, is published on "
                f"[GitHub]({GITHUB_URL}) before the next day's games, and is never edited afterward.")
    st.caption(CREDIT)

    standings_tab, team_tab, players_tab = st.tabs(["Standings", "Team", "Players"])
    with standings_tab:
        show_standings(E, entries[prev] if prev else None, prev)
    with team_tab:
        show_team(entries, latest)
    with players_tab:
        show_players(E)
    with st.expander("What this is and isn't"):
        m = E["meta"]
        sit = ", ".join(s["name"] for s in m["sit_out"]) or "nobody"
        st.markdown(f"""
- **A simulation, not a promise.** Each entry plays the rest of the 2026-27 season
  {m['settings']['seasons_simulated']:,} times, with every real result so far locked in. The numbers are averages and
  ranges over those seasons.
- **Full health is assumed.** Lineups are fixed and nobody gets hurt in a simulated season, so a regular plays every
  remaining game and totals run a little high.
- **Skaters update in-season; goalies don't.** Each skater's projection learns from his real goals and assists so
  far. A goalie update was tested and made team predictions worse, so it's off.
- **Trades and sit-outs reflect real news as of the entry.** This entry: trades {', '.join(m['trades_applied'])};
  sitting out: {sit}.
- **OVR is the preseason rating** and doesn't change week to week.
- **Accuracy grading comes later,** once there are enough entries to grade.
- **The entries so far:** {', '.join(short(d) for d in dates)} (games through each date). Nov 9 and Nov 10 were
  published later, on Nov 16, from the private log; Nov 9 is a backfill. Every snapshot is on
  [GitHub]({GITHUB_URL}).
""")


def show_standings(E, P, prev):
    t = E["teams"].set_index("team")
    old = P["teams"].set_index("team") if P is not None else None
    lo, hi = float(t["points_p10"].min()) - 5, float(t["points_p90"].max()) + 5     # one points scale for every bar
    since = f"since {short(prev)}" if prev else ""
    st.caption("Projected points: the average over the simulated seasons. The bar runs from the 10th to the 90th "
               "percentile (8 seasons in 10 land inside it); the tick is the average."
               + (f" Changes are since the previous entry, games through {nice(prev)}." if prev else ""))
    for conf, divs in [("Eastern", ["Atlantic", "Metropolitan"]), ("Western", ["Central", "Pacific"])]:
        st.markdown(f"**{conf} Conference**")
        for div in divs:
            d = t.loc[[x for x in DIVISIONS[div] if x in t.index]].sort_values("points", ascending=False)
            rows = []
            for team, r in d.iterrows():
                left = (r["points_p10"] - lo) / (hi - lo) * 100
                width = (r["points_p90"] - r["points_p10"]) / (hi - lo) * 100
                avg = (r["points"] - lo) / (hi - lo) * 100
                bar = (f"<span class='lf-bar' title='10th to 90th: {r['points_p10']:.0f} to {r['points_p90']:.0f}'>"
                       f"<span class='rng' style='left:{left:.1f}%; width:{width:.1f}%'></span>"
                       f"<span class='avg' style='left:{avg:.1f}%'></span></span>")
                dp = r["points"] - old.loc[team, "points"] if old is not None and team in old.index else float("nan")
                dpo = r["playoff_pct"] - old.loc[team, "playoff_pct"] if old is not None and team in old.index else float("nan")
                rows.append(f"<tr><td class='l lf-team'>{team}</td><td>{int(r['real_gp'])}</td><td>{int(r['real_points'])}</td>"
                            f"<td><b>{r['points']:.1f}</b></td><td class='l'>{bar} {r['points_p10']:.0f}-{r['points_p90']:.0f}</td>"
                            f"<td>{r['playoff_pct']:.1f}%</td><td>{r['division_pct']:.1f}%</td><td>{r['presidents_pct']:.1f}%</td>"
                            + (f"<td>{_arrow(dp, 1)}</td><td>{_arrow(dpo, 1, ' pts')}</td>" if old is not None else "")
                            + "</tr>")
            group = (f"<tr><th colspan='8'></th><th class='grp' colspan='2'>Change {since}</th></tr>"
                     if old is not None else "")
            head = (group + "<tr><th class='l'>" + div + "</th><th>GP</th><th>Points so far</th><th>Projected points</th>"
                    "<th class='l'>10th to 90th</th><th>Playoffs</th><th>Division</th><th>Presidents'</th>"
                    + ("<th>Points</th><th>Playoff %</th>" if old is not None else "") + "</tr>")
            widths = [7, 5, 9, 10, 21, 8, 8, 9] + ([10, 13] if old is not None else [])
            cols = "<colgroup>" + "".join(f"<col style='width:{w}%'>" for w in widths) + "</colgroup>"
            st.markdown(f"<table class='lf-table'>{cols}{head}{''.join(rows)}</table>", unsafe_allow_html=True)


def show_team(entries, latest):
    import altair as alt
    teams = sorted(entries[latest]["teams"]["team"])
    team = st.selectbox("Team", teams, index=teams.index(DEFAULT_TEAM), key="lf_team")
    hist = pd.DataFrame([{"entry": pd.Timestamp(d), "Playoff %": e["teams"].set_index("team").loc[team, "playoff_pct"],
                          "Projected points": e["teams"].set_index("team").loc[team, "points"],
                          "Entry": "backfilled" if e["meta"]["backfilled"] else "published"}
                         for d, e in entries.items() if team in set(e["teams"]["team"])])
    c1, c2 = st.columns(2)
    # Fixed y-axes, the same for every team: teams can be compared, and a small change doesn't look like a cliff
    for col, y, domain in [(c1, "Playoff %", [0, 100]), (c2, "Projected points", [50, 130])]:
        base = alt.Chart(hist).encode(x=alt.X("entry:T", title="Games through", axis=alt.Axis(format="%b %d")),
                                      y=alt.Y(f"{y}:Q", scale=alt.Scale(domain=domain)))
        chart = base.mark_line(color="#4285F4") + base.mark_point(size=70, color="#4285F4").encode(
            fill=alt.Fill("Entry:N", scale=alt.Scale(domain=["published", "backfilled"], range=["#4285F4", "transparent"])),
            tooltip=[alt.Tooltip("entry:T", title="Games through"), alt.Tooltip(f"{y}:Q", format=".1f"), "Entry"])
        col.markdown(f"**{team}: {y.lower()} by entry**")
        col.altair_chart(chart.properties(height=220), width="stretch")
    st.caption("One point per weekly entry. Hollow points are backfilled (rebuilt later from the same evidence).")

    p = entries[latest]["players"]
    r = p[(p["team"] == team) & (p["position"] != "G")].sort_values("season_p", ascending=False)
    rng = lambda c: r[f"{c}_p10"].round().astype("Int64").astype(str) + "-" + r[f"{c}_p90"].round().astype("Int64").astype(str)
    show = pd.DataFrame({"Photo": photos(r["playerId"]), "Player": r["name"], "Pos": r["position"], "Age": r["age"].round().astype("Int64"),
                         "Preseason OVR": r["ovr"], "GP": r["gp"], "G": r["g"], "A": r["a"], "P": r["g"] + r["a"],
                         "Proj G": r["season_g"].round(1), "G range": rng("season_g"),
                         "Proj A": r["season_a"].round(1), "A range": rng("season_a"),
                         "Proj P": r["season_p"].round(1), "P range": rng("season_p"),
                         "P/60 preseason": r["pre_p60"].round(2), "P/60 updated": r["upd_p60"].round(2)})
    st.markdown(f"**{team} skaters** (as of games through {nice(latest)})")
    st.dataframe(show, hide_index=True, width="stretch", column_config=PHOTO, row_height=PHOTO_ROW)
    st.caption("GP, G, A, P: real games so far. Proj: the projected full season (real so far + the simulated rest), "
               "with its 10th to 90th range. P/60: points per 60 minutes, preseason vs. updated with this season's games.")
    g = p[(p["team"] == team) & (p["position"] == "G")].sort_values("gp", ascending=False)
    if len(g):
        st.markdown(f"**{team} goalies**")
        st.dataframe(pd.DataFrame({"Photo": photos(g["playerId"]), "Goalie": g["name"], "Age": g["age"].round().astype("Int64"),
                                   "Preseason OVR": g["ovr"], "GP": g["gp"]}), hide_index=True, width="stretch",
                     column_config=PHOTO, row_height=PHOTO_ROW)
        st.caption("Goalie projections aren't published yet.")


def show_players(E):
    p = E["players"]
    c1, c2, c3 = st.columns([2, 2, 2])
    teams = c1.multiselect("Team", sorted(p["team"].dropna().unique()), placeholder="All teams", key="lf_teams")
    pos = c2.radio("Position", ["Skaters", "Forwards", "Defensemen", "Goalies"], horizontal=True, key="lf_pos")
    name = c3.text_input("Search a name", key="lf_name", placeholder="e.g. Raymond")
    d = p.copy()
    if teams:
        d = d[d["team"].isin(teams)]
    keep = POSITIONS["Forwards"] + POSITIONS["Defensemen"] if pos == "Skaters" else POSITIONS[pos]
    d = d[d["position"].isin(keep)]
    if name.strip():
        d = d[d["name"].str.contains(name.strip(), case=False, regex=False)]
    if pos == "Goalies":
        st.caption("Goalie projections aren't published yet.")
        d = d.sort_values(["gp", "ovr"], ascending=False)
        st.dataframe(pd.DataFrame({"Photo": photos(d["playerId"]), "Player": d["name"], "Team": d["team"],
                                   "Preseason OVR": d["ovr"], "GP": d["gp"]}),
                     hide_index=True, width="stretch", height=560, column_config=PHOTO, row_height=PHOTO_ROW)
        return
    d = d.sort_values("season_p", ascending=False)
    table = pd.DataFrame({"Photo": photos(d["playerId"]), "Player": d["name"], "Team": d["team"], "Pos": d["position"], "Preseason OVR": d["ovr"],
                          "GP": d["gp"], "P so far": d["g"] + d["a"], "Proj P": d["season_p"].round(1),
                          "P 10th": d["season_p_p10"].round().astype("Int64"), "P 90th": d["season_p_p90"].round().astype("Int64")})
    st.caption(f"{len(table):,} players. Click a column header to sort. Proj P = real points so far + the simulated "
               "rest; 10th and 90th: 8 seasons in 10 land between them.")
    st.dataframe(table, hide_index=True, width="stretch", height=560, column_config=PHOTO, row_height=PHOTO_ROW)
