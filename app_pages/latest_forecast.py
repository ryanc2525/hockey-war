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
  - Players: a sortable leaderboard of projected season points (skaters; goalie projections aren't published, but the
    Goalies view and the Team view's goalie table show this season's real stats from app_data/goalies/<date>/,
    notebook 37, read through public_goalies.read_latest, which checks the allowlist).

A fourth section, "How accurate has this been?", reads the newest app_data/grading/<results date>/ folder (notebook 36,
src/grading.py) through public_grading.read_latest, which checks it against its allowlist; hidden with a note if
there is none.

Only pandas, altair (it comes with Streamlit), public_forecast, public_headshots, public_grading, public_goalies (pandas
only), public_help and public_search (standard library) are imported, so
it runs on the live site, which has no data/ folder and no scipy. Two more public files are read: app_data/headshots.csv
(photos) and the public simulator bundle's real results (app_data/simulator/updated/current/evidence/results.csv,
for the Team view's points path), each checked against its allowlist on load. The one live call: the Standings'
"Today" record comes from the NHL's standings API, cached for an hour (hidden with a note if the API fails). The roster and leaderboard show each player's photo
from app_data/headshots.csv (checked on load like the snapshots); a player without a photo gets the silhouette.
"""

import html
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent            # the project folder (this file is in app_pages/)
SNAP_ROOT = ROOT / "app_data" / "forecast"
GRADING_ROOT = ROOT / "app_data" / "grading"            # notebook 36's report card (public_grading.py)
GOALIES_ROOT = ROOT / "app_data" / "goalies"            # notebook 37's goalie stats (HOCKEY_GOALIES_DIR overrides)
HEADSHOTS_PATH = ROOT / "app_data" / "headshots.csv"   # NHL photo URL or the silhouette
RESULTS_PATH = ROOT / "app_data" / "simulator" / "updated" / "current" / "evidence" / "results.csv"   # real scores
RESULTS_KEY = "updated/current/evidence/results.csv"   # its name in public_simulator's allowlist
MINUTES_PATH = ROOT / "app_data" / "simulator" / "players.csv"   # toi_input: minutes per game (NHL avgToi or rookie default)
STANDINGS_URL = os.environ.get("HOCKEY_STANDINGS_URL") or "https://api-web.nhle.com/v1/standings/now"
EASTERN = ZoneInfo("America/New_York")
GAMES = 84                                              # games per team in 2026-27
LOGO_RE = re.compile(r"^https://assets\.nhle\.com/logos/nhl/svg/[A-Z]{3}(_[a-z]+)?_(light|dark)\.svg$")   # e.g. WSH_secondary_light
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
.lf-table th[title] {cursor:help; text-decoration:underline dotted rgba(128,128,128,0.6); text-underline-offset:3px;}
.lf-logo {display:inline-block; width:20px; height:20px; margin-right:6px; vertical-align:middle;
          background-size:contain; background-repeat:no-repeat; background-position:center;}
.lf-live {background:rgba(66,133,244,0.08);}           /* the live "Today" columns, set apart from the forecast */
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


def _pgr():
    """src/public_grading.py: the report card's allowlist, check and reader (pandas only)."""
    _pf()
    import public_grading
    return public_grading


def _pgo():
    """src/public_goalies.py: the goalie stats' allowlist, check and reader (pandas only)."""
    _pf()
    import public_goalies
    return public_goalies


def goalies_root():
    """app_data/goalies/, or the folder in HOCKEY_GOALIES_DIR (the tests use it). Read at call time."""
    return Path(os.environ.get("HOCKEY_GOALIES_DIR") or GOALIES_ROOT)


def _goalies_stamp():
    """Changes when a goalie folder is added (part of load_goalies' cache key)."""
    root = goalies_root()
    if not root.exists():
        return (str(root),)
    return (str(root),) + tuple(sorted((p.name, p.stat().st_mtime) for p in root.iterdir()))


@st.cache_data(show_spinner=False)
def load_goalies(stamp):
    """The newest goalie folder that passes public_goalies' check: (through, table, meta), or None. stamp[0] is the
    folder."""
    return _pgo().read_latest(stamp[0])


BLANK = "\u2013"           # shown in an empty number cell (no projection, no games); Streamlit's own would be "None"


def shown_as(df, texts):
    """A Styler that keeps every column's number (so clicking a header sorts by the number) but SHOWS the given text
    in some cells: texts = {column: Series of display text, same index as df}. The text goes in as a fixed format
    string per cell ("50 (40-60)", "10-12-22"), so pandas never sees it as data. Braces in the text are escaped."""
    sty = df.style
    for idx in df.index:
        fmt = {c: str(t.loc[idx]).replace("{", "{{").replace("}", "}}") for c, t in texts.items()}
        sty = sty.format(fmt, subset=pd.IndexSlice[[idx], list(texts)])
    return sty


def proj_text(d, c, digits=0):
    """'50 (40-60)': the projected season total, then the 10th to 90th range, as shown in the tables."""
    whole = lambda x: x.round().astype("Int64").astype(str)
    mid = d[c].round(digits).map(lambda v: f"{v:.{digits}f}")
    text = mid + " (" + whole(d[f"{c}_p10"]) + "-" + whole(d[f"{c}_p90"]) + ")"
    return text.where(d[c].notna(), "\u2013")                   # a dash for a player with no projection


def goalie_pool(p, stats):
    """Every goalie to list: the forecast entry's goalies (name, age, preseason OVR) plus any goalie in the stats who
    isn't in the entry (a call-up; no OVR). Team = the stats' team (his latest) when he has played, else the entry's,
    so a goalie traded after the entry shows with his new team."""
    g = p[p["position"] == "G"][["playerId", "name", "team", "age", "ovr", "gp"]].copy()
    st_ = stats[1].set_index("playerId")
    g["team"] = g["playerId"].map(st_["team"]).fillna(g["team"])
    new = stats[1][~stats[1]["playerId"].isin(g["playerId"])]
    extra = pd.DataFrame({"playerId": new["playerId"], "name": new["name"], "team": new["team"],
                          "age": float("nan"), "ovr": float("nan"), "gp": new["gp"]})
    return pd.concat([g, extra], ignore_index=True) if len(extra) else g.reset_index(drop=True)


def goalie_table(g, stats):
    """The goalie rows (from the forecast entry: name, age, preseason OVR) with this season's stats joined on
    playerId. GP sits right before the rate stats (SV%, GAA, GSAx): small samples are noisy. Returns (table, number
    columns, decimals)."""
    have_gsax = bool(stats[2]["gsax_published"])
    st_ = stats[1].set_index("playerId")
    rows = g.assign(**{c: g["playerId"].map(st_[c]) for c in ["gs", "w", "l", "otl", "saves", "shots_against", "ga",
                                                             "sv_pct", "gaa", "gsax", "gp"]})
    rec = (rows["w"].fillna(0).astype(int).astype(str) + "-" + rows["l"].fillna(0).astype(int).astype(str) + "-"
           + rows["otl"].fillna(0).astype(int).astype(str))
    t = pd.DataFrame({"Photo": photos(rows["playerId"]), "Goalie": rows["name"], "Team": rows["team"],
                      "Age": rows["age"].round().astype("Int64"),
                      "Preseason OVR": rows["ovr"].round().astype("Int64"),       # blank for a call-up
                      "GS": rows["gs"].fillna(0).astype("Int64"), "W-L-OTL": rec,
                      "Saves": rows["saves"].fillna(0).astype("Int64"),
                      "Shots against": rows["shots_against"].fillna(0).astype("Int64"),
                      "GP": rows["gp"].fillna(0).astype("Int64"), "SV%": rows["sv_pct"], "GAA": rows["gaa"]})
    if have_gsax:
        t["GSAx"] = rows["gsax"]
    return t


def goalie_config(t):
    """Column settings: numbers right-aligned with hover help. The rate stats get no format here: goalie_view shows
    them (a column_config format would override the Styler's text)."""
    return column_help(t, numbers=["Age", "Preseason OVR", "GS", "Saves", "Shots against", "GP", "SV%", "GAA",
                                   "GSAx"])


def goalie_view(t):
    """The table as shown: SV% like hockey writes it (.915), GAA with 2 decimals, GSAx with a sign (+14.0), and a dash
    for a goalie who hasn't played. The numbers stay underneath, so the headers still sort by number."""
    blank = "\u2013"
    texts = {}
    if "SV%" in t.columns:
        texts["SV%"] = t["SV%"].map(lambda v: blank if pd.isna(v) else f"{v:.3f}".lstrip("0"))
    if "GAA" in t.columns:
        texts["GAA"] = t["GAA"].map(lambda v: blank if pd.isna(v) else f"{v:.2f}")
    if "GSAx" in t.columns:
        texts["GSAx"] = t["GSAx"].map(lambda v: blank if pd.isna(v) else f"{v:+.1f}")
    return shown_as(t, texts)


def goalie_note(stats):
    """The caption under a goalie table (it replaces "Goalie projections aren't published yet." where the stats
    show)."""
    through, table, meta = stats
    shots = table["shots_against"].sum()
    league = f" League save percentage this season: {table['saves'].sum() / shots:.3f}.".replace(" 0.", " .") if shots else ""
    gsax = (" GSAx (goals saved above expected) comes from this site's own expected-goals model, built from the NHL's "
            "play-by-play; above 0 = better than an average goalie facing the same shots.") if meta["gsax_published"] else ""
    return (f"This season's real stats, through {nice(through)} (NHL boxscores).{league}{gsax} GP sits next to the rate stats "
            "(SV%, GAA, GSAx) because small samples are noisy: a few games can make a goalie look very good or very bad. "
            "The forecast doesn't project goalie stats.")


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


PHOTO = {"Photo": st.column_config.ImageColumn("", width="small", help="The player's NHL photo")}


def _phelp():
    """src/public_help.py: the site's one help dictionary (standard library only)."""
    _pf()                                                # puts src/ on the path
    import public_help
    return public_help


def _psearch():
    """src/public_search.py: accent-blind name matching (standard library only)."""
    _pf()
    import public_search
    return public_search


# Hover descriptions, written for readers who don't follow hockey. They live in src/public_help.py now (one shared
# dictionary for the whole site, Autonomous Run 2); these names stay so the rest of this file reads the same.
HELP = _phelp().HELP
PPG_HELP = _phelp().PPG_HELP


def column_help(df, numbers=(), one_decimal=()):
    """st.dataframe column settings: the photo column plus a hover description on every other header.
    numbers: right-aligned number columns; one_decimal: numbers always shown with one decimal (54.0, not 54)."""
    cfg = dict(PHOTO)
    for c in df.columns:
        if c == "Photo":
            continue
        tip = _phelp().help_for(c)
        if tip is None and os.environ.get("HOCKEY_HELP_STRICT") == "1":       # the tests: every header needs help
            raise KeyError(f"no help entry for column {c!r}")
        if c in one_decimal:
            cfg[c] = st.column_config.NumberColumn(c, help=tip, format="%.1f")
        elif c in numbers:
            cfg[c] = st.column_config.NumberColumn(c, help=tip)
        else:
            cfg[c] = st.column_config.Column(c, help=tip)
    return cfg


@st.cache_data(ttl=3600, show_spinner=False)
def live_standings(url):
    """
    Today's real record for every team, from the NHL's standings API: {"teams": {abbrev: {w, l, otl, pts, gp, logo}},
    "fetched": UTC time}. Cached for an hour, so the NHL is asked at most once an hour for everyone. A failure raises
    (Streamlit doesn't cache errors), so the next page load tries again.
    """
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (hockey-war Streamlit app)"})
    with urllib.request.urlopen(req, timeout=5) as r:
        data = json.load(r)
    teams = {}
    for x in data["standings"]:
        abbrev = str(x["teamAbbrev"]["default"])
        if not re.fullmatch(r"[A-Z]{3}", abbrev):
            continue
        logo = str(x.get("teamLogo") or "")
        teams[abbrev] = {"w": int(x["wins"]), "l": int(x["losses"]), "otl": int(x["otLosses"]),
                         "pts": int(x["points"]), "gp": int(x["gamesPlayed"]),
                         "logo": logo if LOGO_RE.match(logo) else ""}
    if len(teams) < 32:
        raise ValueError(f"the NHL standings had {len(teams)} teams")
    return {"teams": teams, "fetched": datetime.now(timezone.utc).isoformat()}


def today_record():
    """live_standings(), or None if the NHL can't be reached right now."""
    try:
        return live_standings(STANDINGS_URL)
    except Exception:
        return None


def fetched_label(iso):
    """'2026-12-03T00:46:00+00:00' -> 'Dec 2, 7:46 PM ET'."""
    t = datetime.fromisoformat(iso).astimezone(EASTERN)
    return f"{t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'} ET"


def logo_html(team, live):
    """A small team logo (the NHL's own SVG, dark or light to match the theme) as a CSS background: if it fails to
    load, it's just blank space. None when the live standings aren't available."""
    url = live["teams"].get(team, {}).get("logo", "") if live else ""
    if not url:
        return ""
    try:
        dark = st.context.theme.type == "dark"
    except Exception:
        dark = False
    if dark:
        url = url.replace("_light.svg", "_dark.svg")
    return f"<span class='lf-logo' style='background-image:url({url})'></span>"


@st.cache_data(show_spinner=False)
def load_minutes(stamp):
    """playerId -> minutes per game (toi_input) from the public simulator bundle, checked against public_simulator's
    allowlist. Skaters only (a goalie's toi_input is games per 82). Empty if the file is missing or fails the check."""
    if not MINUTES_PATH.exists():
        return pd.Series(dtype=float)
    _pf()
    import public_simulator as PS
    try:
        s = pd.read_csv(MINUTES_PATH)
        PS.check_names(s.columns, PS.CSV_COLS["players.csv"], "players.csv")
    except (ValueError, OSError):
        return pd.Series(dtype=float)
    s = s[s["position"] != "G"]
    return s.set_index("playerId")["toi_input"].astype(float)


@st.cache_data(show_spinner=False)
def load_results(stamp):
    """The public simulator bundle's real game results (game_id, date, home, away, scores, last_period, final),
    checked against public_simulator's allowlist. None if the file is missing or fails the check."""
    if not RESULTS_PATH.exists():
        return None
    _pf()
    import public_simulator as PS
    try:
        r = pd.read_csv(RESULTS_PATH)
        PS.check_names(r.columns, PS.CSV_COLS[RESULTS_KEY], RESULTS_KEY)
    except (ValueError, OSError):
        return None
    return r


def points_path(results, team, through):
    """A team's real points after each game, game by game, through a date (win 2, OT or shootout loss 1)."""
    r = results[(results["final"].astype(bool)) & (results["date"] <= through)
                & ((results["home"] == team) | (results["away"] == team))].sort_values(["date", "game_id"])
    home = r["home"] == team
    mine = r["home_goals"].where(home, r["away_goals"])
    theirs = r["away_goals"].where(home, r["home_goals"])
    pts = (mine > theirs) * 2 + ((mine < theirs) & r["last_period"].isin(["OT", "SO"])) * 1
    return pd.DataFrame({"Game": range(len(r) + 1), "Points": [0] + pts.cumsum().astype(int).tolist()})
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
# How accurate has this been? (notebook 36's report card)
# ---------------------------------------------------------------------------
ACC_HELP = _phelp().ACC_HELP          # moved unchanged to src/public_help.py
METHOD_HELP = _phelp().METHOD_HELP
COIN_FLIP_LINE = ("**What a good score looks like.** A coin flip (calling every game 50/50) scores 0.693 log loss "
                  "and 0.250 Brier. Single NHL games are close to coin flips, so even good models beat those numbers "
                  "only by a little.")
COIN_FLIP_HELP = ("In hockey the better team wins a single game only a bit more than half the time: goals are rare "
                  "and bounces matter. So scores just under 0.693 log loss or 0.250 Brier are normal even for a good "
                  "forecast. Compare the methods with each other, not with zero.")


def _grading_stamp():
    return tuple(sorted((str(p), p.stat().st_mtime) for p in GRADING_ROOT.glob("*/*"))) if GRADING_ROOT.exists() else ()


@st.cache_data(show_spinner=False)
def load_grading(stamp):
    """The newest report card that passes public_grading's check: (summary, meta), or None."""
    return _pgr().read_latest(GRADING_ROOT)


def _fmt(metric, x, sign=False):
    if pd.isna(x):
        return "-"
    if metric == "hit_rate":
        return f"{100 * x:+.1f} pts" if sign else f"{100 * x:.1f}%"
    digits = 2 if metric == "team_points_rmse" else 3
    return f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"


def accuracy_table(rows, metric, labels):
    """One metric for one entry: every method's score, its 95% interval, the games behind it, and the paired
    difference to the weekly forecast."""
    unit = "teams" if metric == "team_points_rmse" else "games"
    out = pd.DataFrame({
        "Method": [labels.get(m, m) for m in rows["method"]],
        "Score": [_fmt(metric, v) for v in rows["value"]],
        "95% interval": [f"{_fmt(metric, a)} to {_fmt(metric, b)}" for a, b in zip(rows["lo"], rows["hi"])],
        "Games": rows["n_games"].astype(int).to_numpy(),
        "Minus the forecast": ["-" if pd.isna(d) else f"{_fmt(metric, d, True)} ({_fmt(metric, a, True)} to {_fmt(metric, b, True)})"
                               for d, a, b in zip(rows["diff"], rows["diff_lo"], rows["diff_hi"])],
    })
    H = _phelp().help_for                                  # the same texts as before, now in src/public_help.py
    cfg = {"Method": st.column_config.TextColumn("Method", help=H("Method", "grading")),
           "Score": st.column_config.TextColumn("Score", help=ACC_HELP[metric]),
           "95% interval": st.column_config.TextColumn("95% interval",
                                                       help=H("95% interval", "grading").format(unit=unit)),
           "Games": st.column_config.NumberColumn("Games", help=H("Games", "grading")),
           "Minus the forecast": st.column_config.TextColumn("Minus the forecast", help=H("Minus the forecast", "grading"))}
    return out, cfg


def show_accuracy():
    with st.expander("How accurate has this been?"):
        got = load_grading(_grading_stamp())
        if got is None:
            st.caption("The forecast hasn't been graded yet. Grades are published once real games have been played "
                       "after a weekly entry.")
            return
        S, M = got
        labels, mlabels = M["labels"], M["metric_labels"]
        graded = S[S["n_games"] > 0]
        if graded.empty:
            st.caption("No games have been played after any weekly entry yet.")
            return
        st.markdown(f"Each weekly entry gave a win chance for every game still to come. Here those chances are scored "
                    f"against the real results through **{nice(M['results_through'])}**, next to three simpler ways "
                    "of guessing on the same games. Early in the season there are few games behind each score, so "
                    "the ranges are wide.")
        st.markdown(COIN_FLIP_LINE, help=COIN_FLIP_HELP)
        n_by_entry = graded.groupby("entry")["n_games"].max()
        entries = list(n_by_entry.index)
        c1, c2 = st.columns([1, 2])
        e = c1.selectbox("Weekly entry", entries, index=len(entries) - 1, key="lf_acc_entry",
                         format_func=lambda d: f"{nice(d)} ({n_by_entry[d]} games since)")
        rows_e = graded[graded["entry"] == e]
        metrics = [k for k in mlabels if k in set(rows_e["metric"])]
        k = c2.radio("Score", metrics, horizontal=True, key="lf_acc_metric", format_func=lambda k: mlabels[k],
                     help="Hover a column name in the table for what each score means")
        rows = rows_e[rows_e["metric"] == k].set_index("method").reindex([m for m in labels if m in set(rows_e["method"])]).reset_index()
        table, cfg = accuracy_table(rows, k, labels)
        st.dataframe(table, hide_index=True, width="stretch", column_config=cfg)
        st.caption(ACC_HELP[k])
        f = rows[rows["method"] == "forecast"].iloc[0]
        others = rows[rows["method"] != "forecast"]
        overlap = [labels[m] for m, lo, hi in zip(others["method"], others["lo"], others["hi"])
                   if _pgr().intervals_overlap(f["lo"], f["hi"], lo, hi)]
        if overlap:
            lower_better = M["lower_is_better"][k]
            paired = [f"{labels[m]} (the forecast is {'ahead' if (lo > 0) == lower_better else 'behind'})"
                      for m, lo, hi in zip(others["method"], others["diff_lo"], others["diff_hi"])
                      if labels[m] in overlap and (lo > 0 or hi < 0)]
            note = ("**Too few games to tell yet.** The forecast's 95% interval overlaps those of: "
                    + "; ".join(overlap) + ". With more games the intervals will narrow.")
            if paired:
                note += (" The \"Minus the forecast\" column is the sharper test, because it compares the two on the "
                         "same games: its range already leaves out 0 for " + "; ".join(paired) + ", so that "
                         "difference is unlikely to be luck, even though the intervals overlap.")
            st.info(note)
        if e == "2026-11-09":
            st.caption("Nov 9 is a backfilled entry without the saved inputs needed to rebuild its game-by-game "
                       "chances, so it is graded on team points only.")
        st.markdown("\n".join(f"- **{labels[m]}**: {METHOD_HELP[m]}" for m in labels if m in set(rows["method"])))
        st.caption(f"Graded by notebook 36 on {nice(M['created'])}. Overtime and shootout wins count as wins. "
                   "Intervals: bootstrap over games (over teams for team points), 2,000 resamples.")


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
        show_standings(E, entries[prev] if prev else None, prev, latest)
    with team_tab:
        show_team(entries, latest)
    with players_tab:
        show_players(E)
    show_accuracy()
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
- **Accuracy is graded weekly** in "How accurate has this been?" above. With a few weeks of games, most
  differences between methods are still inside the noise.
- **The entries so far:** {', '.join(short(d) for d in dates)} (games through each date). Nov 9 and Nov 10 were
  published later, on Nov 16, from the private log; Nov 9 is a backfill. Every snapshot is on
  [GitHub]({GITHUB_URL}).
""")


def _th(label, cls="", span=1):
    """A header cell with its hover description (title attribute)."""
    tip = HELP.get(label, "")
    attrs = (f" class='{cls}'" if cls else "") + (f" colspan='{span}'" if span > 1 else "")
    attrs += f" title=\"{html.escape(tip, quote=True)}\"" if tip else ""
    return f"<th{attrs}>{html.escape(label)}</th>"


def show_standings(E, P, prev, latest):
    t = E["teams"].set_index("team")
    old = P["teams"].set_index("team") if P is not None else None
    live = today_record()
    lo, hi = float(t["points_p10"].min()) - 5, float(t["points_p90"].max()) + 5     # one points scale for every bar
    st.caption("**How points work:** a win is worth 2 points, an overtime or shootout loss 1, a regulation loss 0. "
               "Teams are ranked by points.")
    if live:
        st.caption(f"**Today** is the NHL's real standings, fetched {fetched_label(live['fetched'])} (refreshed at most "
                   f"once an hour). **Forecast** columns are from the weekly forecast, built from games through "
                   f"{nice(latest)}, so its games played and points so far can trail today's.")
    else:
        st.caption("Today's records couldn't be loaded from the NHL right now, so only the forecast is shown "
                   f"(games through {nice(latest)}).")
    st.caption("Projected points: the average over the simulated seasons. The bar runs from the 10th to the 90th "
               "percentile (8 seasons in 10 land inside it); the tick is the average. Hover over a column name for "
               "what it means." + (f" Changes are since the previous entry, games through {nice(prev)}." if prev else ""))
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
                today = ""
                if live:
                    rec = live["teams"].get(team)
                    today = (f"<td class='lf-live'>{rec['w']}-{rec['l']}-{rec['otl']}</td><td class='lf-live'><b>{rec['pts']}</b></td>"
                             if rec else "<td class='lf-live'>-</td><td class='lf-live'>-</td>")
                rows.append(f"<tr><td class='l lf-team'>{logo_html(team, live)}{team}</td>{today}"
                            f"<td>{int(r['real_gp'])}</td><td>{int(r['real_points'])}</td>"
                            f"<td><b>{r['points']:.1f}</b></td><td class='l'>{bar} {r['points_p10']:.0f}-{r['points_p90']:.0f}</td>"
                            f"<td>{r['playoff_pct']:.1f}%</td><td>{r['division_pct']:.1f}%</td><td>{r['presidents_pct']:.1f}%</td>"
                            + (f"<td>{_arrow(dp, 1)}</td><td>{_arrow(dpo, 1, ' pts')}</td>" if old is not None else "")
                            + "</tr>")
            group = ("<tr><th></th>"
                     + (f"<th class='grp lf-live' colspan='2'>Today (NHL, {fetched_label(live['fetched'])})</th>" if live else "")
                     + f"<th class='grp' colspan='7'>Forecast (games through {short(latest)})</th>"
                     + (f"<th class='grp' colspan='2'>Change since {short(prev)}</th>" if old is not None else "")
                     + "</tr>")
            head = ("<tr><th class='l'>" + div + "</th>"
                    + (_th("Record", "lf-live") + _th("Pts", "lf-live") if live else "")
                    + "".join(_th(x) for x in ["GP", "Points so far", "Projected points"]) + _th("10th to 90th", "l")
                    + "".join(_th(x) for x in ["Playoffs", "Division", "Presidents'"])
                    + (_th("Points change").replace(">Points change<", ">Points<")
                       + _th("Playoff % change").replace(">Playoff % change<", ">Playoff %<") if old is not None else "")
                    + "</tr>")
            widths = ([9] + ([8, 5] if live else []) + [4, 7, 10, 17, 7, 7, 8] + ([7, 10] if old is not None else []))
            total = sum(widths)
            cols = "<colgroup>" + "".join(f"<col style='width:{w / total * 100:.1f}%'>" for w in widths) + "</colgroup>"
            st.markdown(f"<table class='lf-table'>{cols}{group}{head}{''.join(rows)}</table>", unsafe_allow_html=True)


def path_chart(team, row, through):
    """
    The team's season path: real points by game number (solid), then a dashed line to game 84 at the projected final
    points, with the 10th-90th range shaded. The real line is drawn only if it ends exactly at the snapshot's games
    played and points so far; otherwise just the projection, with a note.
    """
    import altair as alt
    gp, real, proj = int(row["real_gp"]), int(row["real_points"]), float(row["points"])
    results = load_results(RESULTS_PATH.stat().st_mtime if RESULTS_PATH.exists() else 0)
    path = points_path(results, team, through) if results is not None else None
    ok = path is not None and len(path) - 1 == gp and int(path["Points"].iloc[-1]) == real
    band = pd.DataFrame({"Game": [gp, GAMES], "low": [real, float(row["points_p10"])], "high": [real, float(row["points_p90"])]})
    ahead = pd.DataFrame({"Game": [gp, GAMES], "Points": [real, proj]})
    top = max(130, float(row["points_p90"]) + 5)
    x = alt.X("Game:Q", title="Game number", scale=alt.Scale(domain=[0, GAMES]))
    y_scale = alt.Scale(domain=[0, top])
    layers = [
        alt.Chart(band).mark_area(color="#4285F4", opacity=0.3).encode(
            x=x, y=alt.Y("low:Q", title="Points", scale=y_scale), y2="high:Q",
            tooltip=[alt.Tooltip("Game:Q"), alt.Tooltip("low:Q", title="10th", format=".0f"),
                     alt.Tooltip("high:Q", title="90th", format=".0f")]),
        alt.Chart(ahead).mark_line(color="#4285F4", strokeDash=[6, 4], strokeWidth=2).encode(x=x, y=alt.Y("Points:Q", scale=y_scale)),
        alt.Chart(ahead.tail(1)).mark_point(color="#4285F4", size=60, filled=True).encode(
            x=x, y=alt.Y("Points:Q", scale=y_scale),
            tooltip=[alt.Tooltip("Points:Q", title="Projected final points", format=".1f")]),
    ]
    if ok:
        layers.append(alt.Chart(path).mark_line(color="#4285F4", strokeWidth=2.5).encode(
            x=x, y=alt.Y("Points:Q", scale=y_scale),
            tooltip=[alt.Tooltip("Game:Q"), alt.Tooltip("Points:Q", title="Real points")]))
    else:
        layers.append(alt.Chart(ahead.head(1)).mark_point(color="#4285F4", size=60, filled=True).encode(
            x=x, y=alt.Y("Points:Q", scale=y_scale), tooltip=[alt.Tooltip("Points:Q", title="Real points so far")]))
    return alt.layer(*layers).properties(height=220), ok


def show_team(entries, latest):
    import altair as alt
    teams = sorted(entries[latest]["teams"]["team"])
    team = st.selectbox("Team", teams, index=teams.index(DEFAULT_TEAM), key="lf_team")
    hist = pd.DataFrame([{"entry": pd.Timestamp(d), "Playoff %": e["teams"].set_index("team").loc[team, "playoff_pct"],
                          "Entry": "backfilled" if e["meta"]["backfilled"] else "published"}
                         for d, e in entries.items() if team in set(e["teams"]["team"])])
    c1, c2 = st.columns(2)
    # Playoff odds by entry: a fixed 0-100 axis, the same for every team
    base = alt.Chart(hist).encode(x=alt.X("entry:T", title="Games through", axis=alt.Axis(format="%b %d")),
                                  y=alt.Y("Playoff %:Q", scale=alt.Scale(domain=[0, 100])))
    chart = base.mark_line(color="#4285F4") + base.mark_point(size=70, color="#4285F4").encode(
        fill=alt.Fill("Entry:N", scale=alt.Scale(domain=["published", "backfilled"], range=["#4285F4", "transparent"])),
        tooltip=[alt.Tooltip("entry:T", title="Games through"), alt.Tooltip("Playoff %:Q", format=".1f"), "Entry"])
    c1.markdown(f"**{team}: playoff % by entry**")
    c1.altair_chart(chart.properties(height=220), width="stretch")
    row = entries[latest]["teams"].set_index("team").loc[team]
    path, ok = path_chart(team, row, latest)
    c2.markdown(f"**{team}: points path** (real through {short(latest)}, then projected)")
    c2.altair_chart(path, width="stretch")
    c1.caption("One point per weekly entry. Hollow points are backfilled (rebuilt later from the same evidence).")
    c2.caption(f"Solid: real points after each game. Dashed: from today to game {GAMES} at the projected "
               f"{row['points']:.1f} points; the shaded band holds 8 simulated seasons in 10."
               + ("" if ok else " (The game-by-game real results for this date aren't available, so only the "
                                "projection is drawn.)"))

    p = entries[latest]["players"]
    r = p[(p["team"] == team) & (p["position"] != "G")].copy()
    r["so_far_p"] = r["g"] + r["a"]
    r = r.sort_values(["so_far_p", "season_p"], ascending=False)          # points so far, then projected points
    show = pd.DataFrame({"Photo": photos(r["playerId"]), "Player": r["name"], "Pos": r["position"],
                         "Age": r["age"].round().astype("Int64"), "Preseason OVR": r["ovr"], "GP": r["gp"],
                         "G": r["g"], "A": r["a"], "P": r["so_far_p"],
                         "Proj G": r["season_g"], "Proj A": r["season_a"], "Proj P": r["season_p"]})
    proj = {"Proj G": proj_text(r, "season_g"), "Proj A": proj_text(r, "season_a"), "Proj P": proj_text(r, "season_p")}
    minutes = load_minutes(MINUTES_PATH.stat().st_mtime if MINUTES_PATH.exists() else 0)
    mpg = r["playerId"].map(minutes)
    ppg = []
    if mpg.notna().any():                      # no public minutes: the two columns are left out
        show["Pts/game (preseason)"] = (r["pre_p60"] * mpg / 60).round(2)
        show["Pts/game (updated)"] = (r["upd_p60"] * mpg / 60).round(2)
        ppg = ["Pts/game (preseason)", "Pts/game (updated)"]
    st.markdown(f"**{team} skaters** (as of games through {nice(latest)})")
    cfg = column_help(show, numbers=["Age", "Preseason OVR", "GP", "G", "A", "P"])
    for c in ppg:                              # always two decimals (1.00, not 1)
        cfg[c] = st.column_config.NumberColumn(c, help=HELP[c], format="%.2f")
    st.dataframe(shown_as(show, proj), hide_index=True, placeholder=BLANK, width="stretch", row_height=PHOTO_ROW, column_config=cfg)
    st.caption("G, A, P: real goals, assists and points so far. Proj: \"50 (40-60)\" means a projected 50 by the end of "
               "the season, with 8 simulated seasons in 10 between 40 and 60. Sorted by points so far, then projected "
               "points; click a header to sort (the Proj columns sort by the projected number). Pts/game: points per "
               "game, preseason vs. updated with this season's games. Hover over a column name for more.")
    g = p[(p["team"] == team) & (p["position"] == "G")].sort_values("gp", ascending=False)
    stats = load_goalies(_goalies_stamp())
    if stats is not None:
        pool = goalie_pool(p, stats)
        g = pool[pool["team"] == team]
    if len(g) and stats is not None:
        st.markdown(f"**{team} goalies**")
        gt = goalie_table(g, stats).drop(columns=["Team"]).sort_values(["GP", "Saves"], ascending=False)
        st.dataframe(goalie_view(gt), hide_index=True, placeholder=BLANK, width="stretch", row_height=PHOTO_ROW,
                     column_config=goalie_config(gt))
        st.caption(goalie_note(stats))
    elif len(g):
        st.markdown(f"**{team} goalies**")
        gt = pd.DataFrame({"Photo": photos(g["playerId"]), "Goalie": g["name"], "Age": g["age"].round().astype("Int64"),
                           "Preseason OVR": g["ovr"], "GP": g["gp"]})
        st.dataframe(gt, hide_index=True, width="stretch", row_height=PHOTO_ROW,
                     column_config=column_help(gt, numbers=["Age", "Preseason OVR", "GP"]))
        st.caption("Goalie projections aren't published yet.")


def show_players(E):
    p = E["players"]
    c1, c2, c3 = st.columns([2, 2, 2])
    teams = c1.multiselect("Team", sorted(p["team"].dropna().unique()), placeholder="All teams", key="lf_teams")
    pos = c2.radio("Position", ["Skaters", "Forwards", "Defensemen", "Goalies"], horizontal=True, key="lf_pos")
    name = c3.text_input("Search a name", key="lf_name", placeholder="e.g. Raymond or stutzle")
    d = p.copy()
    if teams:
        d = d[d["team"].isin(teams)]
    keep = POSITIONS["Forwards"] + POSITIONS["Defensemen"] if pos == "Skaters" else POSITIONS[pos]
    d = d[d["position"].isin(keep)]
    if name.strip():
        d = d[[_psearch().matches(name, n) for n in d["name"]]]      # accents and capitals don't matter
        if d.empty:
            st.caption(f"No player matches \u201c{name.strip()}\u201d. Try part of the last name (accents and capitals "
                       "don't matter).")
            return
    if pos == "Goalies":
        stats = load_goalies(_goalies_stamp())
        if stats is None:
            st.caption("Goalie projections aren't published yet.")
            d = d.sort_values(["gp", "ovr"], ascending=False)
            gt = pd.DataFrame({"Photo": photos(d["playerId"]), "Player": d["name"], "Team": d["team"],
                               "Preseason OVR": d["ovr"], "GP": d["gp"]})
            st.dataframe(gt, hide_index=True, width="stretch", height=560, row_height=PHOTO_ROW,
                         column_config=column_help(gt, numbers=["Preseason OVR", "GP"]))
            return
        d = goalie_pool(p, stats)                                    # call-ups too; team = his latest
        if teams:
            d = d[d["team"].isin(teams)]
        if name.strip():
            d = d[[_psearch().matches(name, n) for n in d["name"]]]
        gt = goalie_table(d, stats)
        played = gt[gt["GP"] > 0]
        sort = ["GSAx", "GP"] if "GSAx" in gt.columns else ["SV%", "GP"]
        gt = pd.concat([played.sort_values(sort, ascending=False), gt[gt["GP"] == 0]])
        st.caption(f"{int((gt['GP'] > 0).sum())} goalies have played this season, sorted by "
                   f"{'GSAx' if 'GSAx' in gt.columns else 'save percentage'}. Click a column header to sort. "
                   + goalie_note(stats))
        gt = gt.rename(columns={"Goalie": "Player"})
        st.dataframe(goalie_view(gt), hide_index=True, placeholder=BLANK, width="stretch", height=560, row_height=PHOTO_ROW,
                     column_config=goalie_config(gt))
        return
    d = d.assign(so_far_p=d["g"] + d["a"]).sort_values(["so_far_p", "season_p"], ascending=False)
    table = pd.DataFrame({"Photo": photos(d["playerId"]), "Player": d["name"], "Team": d["team"], "Pos": d["position"],
                          "Preseason OVR": d["ovr"], "GP": d["gp"], "So far": d["so_far_p"],
                          "Proj G": d["season_g"], "Proj A": d["season_a"], "Proj P": d["season_p"]})
    texts = {"So far": d["g"].astype(str) + "-" + d["a"].astype(str) + "-" + d["so_far_p"].astype(str),
             "Proj G": proj_text(d, "season_g", 1), "Proj A": proj_text(d, "season_a", 1),
             "Proj P": proj_text(d, "season_p", 1)}
    st.caption(f"{len(table):,} players, sorted by points so far, then projected points. Click a column header to sort "
               "(every column sorts by its number). So far: real goals, assists and points (G-A-P; sorts by points). "
               "Proj: the projected season total (real so far + the simulated rest), then the range 8 simulated "
               "seasons in 10 end inside. Hover over a column name for more.")
    st.dataframe(shown_as(table, texts), hide_index=True, placeholder=BLANK, width="stretch", height=560, row_height=PHOTO_ROW,
                 column_config=column_help(table, numbers=["Preseason OVR", "GP", "So far", "Proj G", "Proj A",
                                                           "Proj P"]))
