"""
2026-27 goalie stats from the NHL's own boxscores (Autonomous Run 2, step 5; notebook 37). Private build: it reads
data/schedule_raw/2026-27/boxscores/ (saved by notebook 29); the public table is written by public_goalies.py.

Per goalie, every regular-season game through a date:
  GP   games he played in (time on ice above 0:00)
  GS   games he started (the boxscore's "starter")
  W, L, OTL  his decisions ("W", "L", "O" = an overtime or shootout loss)
  saves, shots_against, ga   the boxscore's own totals (no empty-net goals: he wasn't in net; no shootout goals)
  sv_pct = saves / shots_against;  gaa = ga x 60 / minutes played (the NHL's definitions)
  team = his team in his latest game (a traded goalie shows his new team; his stats include both teams)

    import goalie_stats as GS
    lines = GS.game_lines(box_dir, through="2026-12-07")
    table = GS.season_table(lines)
    GS.compare_nhl(table_or_lines, nhl_rows)       # checks against the NHL's own season totals

Standard library + pandas only.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

LINE_COLS = ["game_id", "date", "team", "playerId", "short_name", "toi_sec", "starter", "decision",
             "shots_against", "saves", "ga"]
TABLE_COLS = ["playerId", "team", "gp", "gs", "w", "l", "otl", "saves", "shots_against", "ga", "toi_sec",
              "sv_pct", "gaa"]


def _secs(t):
    m, s = str(t or "0:00").split(":")
    return int(m) * 60 + int(s)


def game_lines(box_dir, through, season_prefix=2026):
    """One row per goalie per finished regular-season game on or before `through` ('YYYY-MM-DD')."""
    rows = []
    for f in sorted(Path(box_dir).glob("*.json")):
        b = json.loads(f.read_text())
        if int(b.get("gameType", 0)) != 2 or b.get("gameState") not in ("OFF", "FINAL") or b["gameDate"] > through:
            continue
        if int(b["id"]) // 1_000_000 != season_prefix:
            continue
        for side in ("homeTeam", "awayTeam"):
            team = b[side]["abbrev"]
            for g in b["playerByGameStats"][side].get("goalies", []):
                rows.append({"game_id": int(b["id"]), "date": b["gameDate"], "team": team,
                             "playerId": int(g["playerId"]), "short_name": g["name"]["default"],
                             "toi_sec": _secs(g.get("toi")), "starter": bool(g.get("starter", False)),
                             "decision": g.get("decision") or "", "shots_against": int(g.get("shotsAgainst", 0)),
                             "saves": int(g.get("saves", 0)), "ga": int(g.get("goalsAgainst", 0))})
    return pd.DataFrame(rows, columns=LINE_COLS)


def season_table(lines):
    """The season totals per goalie (only goalies who played), sorted by GP then saves."""
    played = lines[lines["toi_sec"] > 0]
    g = played.groupby("playerId")
    t = pd.DataFrame({
        "gp": g.size(),
        "gs": g["starter"].sum(),
        "w": g["decision"].apply(lambda d: int((d == "W").sum())),
        "l": g["decision"].apply(lambda d: int((d == "L").sum())),
        "otl": g["decision"].apply(lambda d: int((d == "O").sum())),
        "saves": g["saves"].sum(), "shots_against": g["shots_against"].sum(), "ga": g["ga"].sum(),
        "toi_sec": g["toi_sec"].sum(),
    }).reset_index()
    latest = played.sort_values(["date", "game_id"]).groupby("playerId").tail(1).set_index("playerId")["team"]
    t["team"] = t["playerId"].map(latest)
    t["sv_pct"] = np.where(t["shots_against"] > 0, t["saves"] / t["shots_against"].where(t["shots_against"] > 0, 1), np.nan)
    t["gaa"] = t["ga"] * 3600 / t["toi_sec"]
    for c in ["gp", "gs", "w", "l", "otl", "saves", "shots_against", "ga", "toi_sec"]:
        t[c] = t[c].astype("int64")
    return t[TABLE_COLS].sort_values(["gp", "saves"], ascending=False).reset_index(drop=True)


def full_names(ids, names_csv=None, profile_dirs=(), fallback=None):
    """playerId -> full NHL name: app_data/names.csv first, then saved NHL profiles (firstName + lastName), then
    `fallback` (the boxscore's short name)."""
    out = {}
    if names_csv is not None and Path(names_csv).exists():
        n = pd.read_csv(names_csv)
        out.update(dict(zip(n["playerId"].astype(int), n["name"])))
    for pid in ids:
        if int(pid) in out:
            continue
        for d in profile_dirs:
            p = Path(d) / f"{int(pid)}.json"
            if p.exists():
                j = json.loads(p.read_text())
                out[int(pid)] = f"{j['firstName']['default']} {j['lastName']['default']}"
                break
    return {int(p): out.get(int(p), (fallback or {}).get(int(p), str(p))) for p in ids}


# ---------------------------------------------------------------------------
# Checks against the NHL's own totals
# ---------------------------------------------------------------------------
CHECK_COLS = ["gp", "gs", "w", "l", "otl", "saves", "shots_against", "ga"]


def nhl_summary_rows(payload):
    """The NHL stats API's goalie summary (api.nhle.com/stats/rest/en/goalie/summary) as a table in our columns."""
    d = pd.DataFrame(payload["data"])
    return pd.DataFrame({"playerId": d["playerId"].astype(int), "gp": d["gamesPlayed"], "gs": d["gamesStarted"],
                         "w": d["wins"], "l": d["losses"], "otl": d["otLosses"], "saves": d["saves"],
                         "shots_against": d["shotsAgainst"], "ga": d["goalsAgainst"], "toi_sec": d["timeOnIce"]})


def club_stats_rows(club_dir):
    """The NHL's per-team goalie totals saved by notebook 29 (data/current_raw/club_stats/<TEAM>.json), one row per
    goalie per team, with the download date."""
    rows = []
    for f in sorted(Path(club_dir).glob("*.json")):
        j = json.loads(f.read_text())
        for g in j.get("goalies", []):
            rows.append({"team": f.stem, "playerId": int(g["playerId"]), "gp": g["gamesPlayed"],
                         "gs": g["gamesStarted"], "w": g["wins"], "l": g["losses"], "otl": g["overtimeLosses"],
                         "saves": g["saves"], "shots_against": g["shotsAgainst"], "ga": g["goalsAgainst"],
                         "toi_sec": g["timeOnIce"], "downloaded": j.get("_downloaded")})
    return pd.DataFrame(rows)


def compare(ours, theirs, key=("playerId",), cols=CHECK_COLS):
    """Side by side on `key`; returns (merged table with a 'match' column, number of rows that differ)."""
    key = list(key)
    m = ours[key + list(cols)].merge(theirs[key + list(cols)], on=key, how="outer", suffixes=("", "_nhl"))
    m["match"] = np.all([m[c].fillna(-1).to_numpy() == m[f"{c}_nhl"].fillna(-1).to_numpy() for c in cols], axis=0)
    return m, int((~m["match"]).sum())
