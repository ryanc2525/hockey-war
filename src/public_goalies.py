"""
The public 2026-27 goalie stats: one folder per weekly run, app_data/goalies/<through date>/ with goalies.csv and
meta.json, tracked in git so the live site's Latest forecast page can show them (Autonomous Run 2, step 5).

What may be public: the NHL's own boxscore totals per goalie (GP, GS, W, L, OTL, saves, shots against, goals
against, SV%, GAA), his name and team, and GSAx from OUR expected-goals model (src/goalie_xg.py), only when notebook
37's check against MoneyPuck passed. No MoneyPuck number is ever written here (the check's result stays in the
notebook and the run log). Built by notebook 37 (src/goalie_stats.py + src/goalie_xg.py, private); this module only
checks, writes and reads.

pandas and the standard library only, so the Latest forecast page can import it on the live site.

    import public_goalies as PGo
    PGo.write_goalies(table, meta, ROOT / "app_data" / "goalies")       # never overwrites
    got = PGo.read_latest(ROOT / "app_data" / "goalies")                # (through, table, meta) or None
"""
import json
import math
from pathlib import Path

import pandas as pd

COLUMNS = ["playerId", "name", "team", "gp", "gs", "w", "l", "otl", "saves", "shots_against", "ga", "sv_pct", "gaa",
           "gsax"]
INT_COLS = ["playerId", "gp", "gs", "w", "l", "otl", "saves", "shots_against", "ga"]
META_KEYS = ["through", "games", "built", "source", "gsax_published", "gsax_note", "git_commit"]
FILES = ["goalies.csv", "meta.json"]
SOURCE = "NHL boxscores (stats) and NHL play-by-play (GSAx, our own expected-goals model)"
# Words from MoneyPuck's goalie file (and raw shot-level stats) that must never appear in a column or meta key
FORBIDDEN_WORDS = ["xgoal", "flurry", "danger", "rebound", "unblocked", "corsi", "fenwick", "moneypuck", "icetime",
                   "freeze", "playstopped", "ongoal", "playcontinued", "xonGoal".lower(), "toi"]
NAME_CHARS = set(" -'.()")
TEAMS = {"ANA", "BOS", "BUF", "CAR", "CBJ", "CGY", "CHI", "COL", "DAL", "DET", "EDM", "FLA", "LAK", "MIN", "MTL", "NJD",
         "NSH", "NYI", "NYR", "OTT", "PHI", "PIT", "SEA", "SJS", "STL", "TBL", "TOR", "UTA", "VAN", "VGK", "WPG", "WSH"}


def _is_date(s):
    return isinstance(s, str) and len(s) == 10 and s[4] == "-" and s[7] == "-" and s.replace("-", "").isdigit()


def check_public_goalies(table, meta):
    """Raise ValueError unless goalies.csv and meta.json are exactly what may be public."""
    if list(table.columns) != COLUMNS:
        raise ValueError(f"goalies.csv: columns must be exactly {COLUMNS}, got {list(table.columns)}")
    if list(meta) != META_KEYS and sorted(meta) != sorted(META_KEYS):
        raise ValueError(f"goalies meta.json: keys must be {META_KEYS}, got {sorted(meta)}")
    for n in list(table.columns) + list(meta):
        low = n.lower().replace("_", "")
        bad = [w for w in FORBIDDEN_WORDS if w in low]
        if bad:
            raise ValueError(f"goalies: {n!r} contains a raw-stat word {bad}")
    if not _is_date(meta["through"]) or meta["source"] != SOURCE:
        raise ValueError("goalies meta.json: through must be a date and source must be the NHL")
    if not isinstance(meta["gsax_published"], bool):
        raise ValueError("goalies meta.json: gsax_published must be true or false")
    if meta["gsax_published"] != bool(table["gsax"].notna().any()):
        raise ValueError("goalies: GSAx values present exactly when gsax_published is true")
    for c in INT_COLS:
        v = pd.to_numeric(table[c], errors="coerce")
        if v.isna().any() or (v < 0).any() or (v != v.round()).any():
            raise ValueError(f"goalies.csv: {c} must be whole numbers >= 0")
    if not table["playerId"].is_unique:
        raise ValueError("goalies.csv: one row per goalie")
    if not set(table["team"]) <= TEAMS:
        raise ValueError(f"goalies.csv: unknown teams {sorted(set(table['team']) - TEAMS)}")
    for n in table["name"]:
        if not isinstance(n, str) or not n.strip() or not all(ch.isalpha() or ch in NAME_CHARS for ch in n):
            raise ValueError(f"goalies.csv: unexpected name {n!r}")
    t = table
    # Not "saves + GA = shots against": the NHL sometimes counts a goal that wasn't a shot (an own goal, say), so a
    # few goalies have GA above shots against minus saves.
    if ((t["gs"] > t["gp"]) | (t["w"] + t["l"] + t["otl"] > t["gp"]) | (t["saves"] > t["shots_against"])
            | (t["ga"] < t["shots_against"] - t["saves"])).any():
        raise ValueError("goalies.csv: GS <= GP, W + L + OTL <= GP, saves <= shots against and GA >= shots against "
                         "- saves must hold")
    sv = (t["saves"] / t["shots_against"].where(t["shots_against"] > 0)).round(3)
    if not ((t["sv_pct"] - sv).abs().fillna(0) < 1e-9).all() or (t["sv_pct"].isna() != sv.isna()).any():
        raise ValueError("goalies.csv: sv_pct must be saves / shots against, rounded to 3 decimals")
    gaa = t["gaa"].dropna()                                       # no upper bound: 1 goal in 45 s of relief is 80.00
    if (gaa < 0).any() or (gaa != gaa.round(2)).any():
        raise ValueError("goalies.csv: gaa must be a goals-per-60 number with 2 decimals")
    gsax = t["gsax"].dropna()                                     # blank for a goalie who faced no shot we could rate
    if meta["gsax_published"] and (gsax != gsax.round(1)).any():
        raise ValueError("goalies.csv: gsax has 1 decimal")
    return True


def write_goalies(table, meta, out_root):
    """Check, then write app_data/goalies/<through>/ at once (a temporary folder, then one rename). Refuses if the
    folder already exists. Returns the folder."""
    check_public_goalies(table, meta)
    out_root = Path(out_root)
    final = out_root / meta["through"]
    if final.exists():
        raise FileExistsError(f"{final} already exists; goalie folders are never overwritten")
    tmp = out_root / f".{meta['through']}.partial"
    if tmp.exists():
        raise FileExistsError(f"{tmp} is left over from a failed run; look at it, then remove it by hand")
    tmp.mkdir(parents=True)
    table.to_csv(tmp / "goalies.csv", index=False)
    (tmp / "meta.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    t2, m2 = _read(tmp, check_name=False)
    if not t2.equals(pd.read_csv(tmp / "goalies.csv")) or m2 != meta:
        raise ValueError("read-back differs")
    tmp.rename(final)
    return final


def _read(folder, check_name=True):
    folder = Path(folder)
    if sorted(p.name for p in folder.iterdir()) != sorted(FILES):
        raise ValueError(f"{folder}: files must be exactly {FILES}")
    table = pd.read_csv(folder / "goalies.csv")
    meta = json.loads((folder / "meta.json").read_text())
    check_public_goalies(table, meta)
    if check_name and meta["through"] != folder.name:
        raise ValueError(f"{folder}: the folder name must be the through date")
    return table, meta


def folders(root):
    """Every goalie folder's name (a date), oldest first; hidden or partial folders are skipped."""
    root = Path(root)
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and _is_date(p.name))


def read_latest(root):
    """(through, table, meta) for the newest folder that passes its check, or None. A folder that fails is
    skipped (the next newest is tried)."""
    for name in reversed(folders(root)):
        try:
            table, meta = _read(Path(root) / name)
        except (ValueError, OSError, KeyError):
            continue
        return name, table, meta
    return None


def public_table(stats, names, gsax=None):
    """The public table from goalie_stats.season_table (stats), {playerId: name} and optionally goalie_xg's table
    (playerId, gsax). Rounded as shown: SV% 3 decimals, GAA 2, GSAx 1."""
    t = stats.copy()
    t["name"] = t["playerId"].map(names)
    t["sv_pct"] = (t["saves"] / t["shots_against"].where(t["shots_against"] > 0)).round(3)
    t["gaa"] = t["gaa"].round(2)
    if gsax is not None:
        t = t.merge(gsax[["playerId", "gsax"]], on="playerId", how="left")
        t["gsax"] = t["gsax"].round(1)
    else:
        t["gsax"] = math.nan
    return t[COLUMNS].reset_index(drop=True)
