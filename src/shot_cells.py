"""
Shot-map cells from the NHL play-by-play (Autonomous Run 2, step 3): two public, sparse count tables.

  app_data/shot_cells.csv   playerId, season, gx, gy, attempts   (unblocked shot attempts from each 3 ft square)
  app_data/goal_cells.csv   playerId, season, gx, gy, goals      (goals from each square; only squares with a goal)
  app_data/shot_cells.json  source, cell_ft, grid, seasons {season: {through, games, attempts, goals, players}},
                            penalty_shots, built

Source: ONLY the NHL's own play-by-play (data/pbp_raw/<season>/<gameId>.json.gz, read through xg.game_shots, the
parser notebooks 34 and 35 use). MoneyPuck's shot file is never read here: with 3 ft squares a square holding one
shot pins one shot's location, so building these from MoneyPuck's data would republish it (Ryan, Dec 9, 2026).

Orientation: xg.game_shots's. Every shot is turned so the shooting team attacks the net at (+89, 0); +y is the
shooter's left (checked with Ovechkin's 2021-22 shots in notebook 38). The whole rink is kept, so a player-season's
squares add up to all his unblocked attempts (shootouts never count; penalty shots do, like the 2026-27 cards).

Squares: 3 ft x 3 ft, starting at x = -100 and y = -42.5. The NHL records whole feet, so every square holds exactly
3 x 3 possible spots (2.5 ft squares would alternate between 2 and 3). gx = floor((x + 100) / 3) in 0..66,
gy = floor((y + 42.5) / 3) in 0..28.

    import shot_cells as SC
    shots = SC.parse_seasons(raw_dir, [2021, ..., 2025]) + the 2026 cache
    cells, goals, meta = SC.build_cells(shots, through={...})
    SC.check_shot_cells(cells, goals, meta, counts=SC.pbp_counts(shots))
    SC.write_cells(cells, goals, meta, app_dir)

Standard library + pandas/numpy only.
"""
import glob
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

CELL_FT = 3.0
X0, Y0 = -100.0, -42.5
NX, NY = 67, 29                                     # squares along the rink's length and width
SOURCE = "NHL play-by-play"
CELL_COLS = ["playerId", "season", "gx", "gy", "attempts"]
GOAL_COLS = ["playerId", "season", "gx", "gy", "goals"]
META_KEYS = {"source", "cell_ft", "grid", "seasons", "penalty_shots", "built"}
SEASON_KEYS = {"through", "games", "attempts", "goals", "players"}
KEY = ["playerId", "season"]
FILES = {"cells": "shot_cells.csv", "goals": "goal_cells.csv", "meta": "shot_cells.json"}
# Words that would mean MoneyPuck's shot file got in (its column names); none may appear in a column or meta key
MONEYPUCK_WORDS = ["xgoal", "xcord", "ycord", "arenaadjusted", "shotid", "moneypuck", "shooterplayerid", "shotwas",
                   "danger", "flurry", "rebound", "xfroze", "xplay", "xshot", "shooterleft", "goalieidforshot"]


# ---------------------------------------------------------------------------
# 1. Reading the play-by-play (read-only)
# ---------------------------------------------------------------------------
def parse_seasons(raw_dir, seasons):
    """Every saved regular-season game's unblocked attempts for these seasons, in xg.game_shots's orientation
    (almanac_season.game_rows: game_id, season, event_id, period, event, goal, shooter_id, x, y, penalty_shot).
    Nothing is written."""
    import almanac_season as AS
    parts = []
    for season in seasons:
        ids = sorted(int(Path(p).name.split(".")[0]) for p in glob.glob(str(Path(raw_dir) / str(season) / "*.json.gz")))
        ids = [g for g in ids if (g // 10_000) % 100 == 2]                 # regular season only (02xxxx)
        parts.append(AS.parse_games(raw_dir, ids))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def game_dates(raw_dir, season):
    """{game_id: 'YYYY-MM-DD'} for every saved regular-season game of a season (the play-by-play's gameDate)."""
    import gzip
    out = {}
    for p in sorted(glob.glob(str(Path(raw_dir) / str(season) / "*.json.gz"))):
        gid = int(Path(p).name.split(".")[0])
        if (gid // 10_000) % 100 != 2:
            continue
        with gzip.open(p, "rt") as f:
            out[gid] = json.load(f)["gameDate"]
    return out


def _shooters(shots):
    s = shots[shots["shooter_id"].notna() & (shots["shooter_id"] != 0)].copy()
    s["playerId"] = s["shooter_id"].astype("int64")
    s["season"] = s["season"].astype("int64")
    s["goal"] = s["goal"].astype("int64")
    return s


def cell_of(x, y):
    """Square (gx, gy) for rink feet in xg.game_shots's orientation (clipped to the rink)."""
    gx = np.clip(np.floor((np.asarray(x, dtype=float) - X0) / CELL_FT), 0, NX - 1).astype("int64")
    gy = np.clip(np.floor((np.asarray(y, dtype=float) - Y0) / CELL_FT), 0, NY - 1).astype("int64")
    return gx, gy


def pbp_counts(shots):
    """Unblocked attempts and goals per player-season straight from the play-by-play rows (what the cells must
    add up to)."""
    s = _shooters(shots)
    return s.groupby(KEY).agg(attempts=("goal", "size"), goals=("goal", "sum")).reset_index()


# ---------------------------------------------------------------------------
# 2. Counting
# ---------------------------------------------------------------------------
def build_cells(shots, through, games=None):
    """
    The two count tables and the meta dict from play-by-play shot rows.
    through: {season: 'YYYY-MM-DD'} (the last game date counted); games: {season: number of games counted}
    (default: counted from the rows' game_id).
    """
    s = _shooters(shots)
    s["gx"], s["gy"] = cell_of(s["x"], s["y"])
    grp = s.groupby(KEY + ["gx", "gy"]).agg(attempts=("goal", "size"), goals=("goal", "sum")).reset_index()
    cells = grp[CELL_COLS].astype("int64").sort_values(KEY + ["gx", "gy"]).reset_index(drop=True)
    goals = grp[grp["goals"] > 0][GOAL_COLS].astype("int64").sort_values(KEY + ["gx", "gy"]).reset_index(drop=True)
    seasons = {}
    for season, d in s.groupby("season"):
        n_games = (games or {}).get(int(season), int(shots.loc[shots["season"] == season, "game_id"].nunique()))
        seasons[str(int(season))] = {"through": str(through[int(season)]), "games": int(n_games),
                                     "attempts": int(len(d)), "goals": int(d["goal"].sum()),
                                     "players": int(d["playerId"].nunique())}
    meta = {"source": SOURCE, "cell_ft": CELL_FT, "grid": {"x0": X0, "y0": Y0, "nx": NX, "ny": NY},
            "seasons": seasons, "penalty_shots": True,
            "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    return cells, goals, meta


# ---------------------------------------------------------------------------
# 3. The allowlist check (public files)
# ---------------------------------------------------------------------------
def check_shot_cells(cells, goals, meta, counts=None):
    """
    Raises ValueError unless the three public pieces are exactly what this module writes:
      - exact columns, whole numbers, squares inside the grid, no duplicate squares, attempts >= 1;
      - every goal square is also an attempt square with at least as many attempts;
      - meta: exact keys, source = "NHL play-by-play" (nothing else is allowed), 3 ft squares, per-season totals
        equal to the tables' own sums;
      - no column or meta key that looks like a MoneyPuck shot-file column;
      - counts (optional, the play-by-play's own per player-season attempts and goals, from pbp_counts): every
        player-season's squares add up to them EXACTLY, and every player-season in counts is in the tables.
    """
    if list(cells.columns) != CELL_COLS:
        raise ValueError(f"shot_cells columns must be {CELL_COLS}, got {list(cells.columns)}")
    if list(goals.columns) != GOAL_COLS:
        raise ValueError(f"goal_cells columns must be {GOAL_COLS}, got {list(goals.columns)}")
    names = [c.lower() for c in list(cells.columns) + list(goals.columns)] + [k.lower() for k in meta]
    for n in names:
        for w in MONEYPUCK_WORDS:
            if w in n.replace("_", ""):
                raise ValueError(f"{n!r} looks like a MoneyPuck shot-file column")
    for t, what in [(cells, "shot_cells"), (goals, "goal_cells")]:
        for c in t.columns:
            if not pd.api.types.is_integer_dtype(t[c]):
                raise ValueError(f"{what}.{c} must be whole numbers")
        if ((t["gx"] < 0) | (t["gx"] >= NX) | (t["gy"] < 0) | (t["gy"] >= NY)).any():
            raise ValueError(f"{what}: a square outside the grid")
        if t.duplicated(KEY + ["gx", "gy"]).any():
            raise ValueError(f"{what}: a square listed twice")
    if (cells["attempts"] < 1).any() or (goals["goals"] < 1).any():
        raise ValueError("empty squares must not be listed")
    m = goals.merge(cells, on=KEY + ["gx", "gy"], how="left")
    if m["attempts"].isna().any() or (m["goals"] > m["attempts"]).any():
        raise ValueError("a goal square without at least as many attempts")
    if set(meta) != META_KEYS:
        raise ValueError(f"meta keys must be {sorted(META_KEYS)}, got {sorted(meta)}")
    if meta["source"] != SOURCE:
        raise ValueError(f"source must be {SOURCE!r}: these files are built only from the NHL play-by-play")
    if float(meta["cell_ft"]) != CELL_FT or meta["grid"] != {"x0": X0, "y0": Y0, "nx": NX, "ny": NY}:
        raise ValueError("unexpected grid")
    if meta["penalty_shots"] is not True:
        raise ValueError("penalty_shots must be true")
    seasons = sorted(int(s) for s in cells["season"].unique())
    if sorted(int(s) for s in meta["seasons"]) != seasons:
        raise ValueError("meta seasons differ from the table's seasons")
    for s, d in meta["seasons"].items():
        if set(d) != SEASON_KEYS:
            raise ValueError(f"season {s}: keys must be {sorted(SEASON_KEYS)}")
        c, g = cells[cells["season"] == int(s)], goals[goals["season"] == int(s)]
        if (int(c["attempts"].sum()), int(g["goals"].sum()), int(c["playerId"].nunique())) != \
                (d["attempts"], d["goals"], d["players"]):
            raise ValueError(f"season {s}: meta totals differ from the tables")
    if counts is not None:
        a = cells.groupby(KEY)["attempts"].sum().rename("cell_attempts")
        g = goals.groupby(KEY)["goals"].sum().rename("cell_goals")
        both = counts.set_index(KEY).join(a, how="outer").join(g, how="outer").fillna(0)
        bad = both[(both["attempts"] != both["cell_attempts"]) | (both["goals"] != both["cell_goals"])]
        if len(bad):
            raise ValueError(f"{len(bad)} player-seasons whose squares don't add up to the play-by-play counts, "
                             f"e.g. {bad.head(3).reset_index().to_dict('records')}")
    return True


# ---------------------------------------------------------------------------
# 4. Reading and writing
# ---------------------------------------------------------------------------
def read_cells(app_dir):
    """(cells, goals, meta) from app_dir, checked; raises ValueError / OSError if missing or failing."""
    app_dir = Path(app_dir)
    cells = pd.read_csv(app_dir / FILES["cells"])
    goals = pd.read_csv(app_dir / FILES["goals"])
    meta = json.loads((app_dir / FILES["meta"]).read_text())
    check_shot_cells(cells, goals, meta)
    return cells, goals, meta


def write_cells(cells, goals, meta, app_dir, counts=None):
    """Check, write each file as .partial then rename, read back and check again."""
    check_shot_cells(cells, goals, meta, counts)
    app_dir = Path(app_dir)
    texts = {"cells": cells.to_csv(index=False), "goals": goals.to_csv(index=False),
             "meta": json.dumps(meta, indent=1, sort_keys=True) + "\n"}
    for k, text in texts.items():
        path = app_dir / FILES[k]
        tmp = path.with_name(path.name + ".partial")
        tmp.write_text(text)
        os.replace(tmp, path)
    back = read_cells(app_dir)
    if not (back[0].equals(cells) and back[1].equals(goals) and back[2] == meta):
        raise ValueError("the files read back differ from what was written")
    return {k: app_dir / f for k, f in FILES.items()}


def merge_season(app_dir, season, cells_new, goals_new, season_meta):
    """The tables replace_season would write, built and checked WITHOUT writing: (cells, goals, meta, kept cells,
    kept goals). almanac_season.export_season calls it before writing anything, so a failure leaves every file as
    it was."""
    cells, goals, meta = read_cells(app_dir)
    keep_c = cells[cells["season"] != season].reset_index(drop=True)
    keep_g = goals[goals["season"] != season].reset_index(drop=True)
    c = pd.concat([keep_c, cells_new], ignore_index=True).sort_values(KEY + ["gx", "gy"]).reset_index(drop=True)
    g = pd.concat([keep_g, goals_new], ignore_index=True).sort_values(KEY + ["gx", "gy"]).reset_index(drop=True)
    meta = {**meta, "seasons": {**meta["seasons"], str(int(season)): season_meta},
            "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    c, g = c.astype("int64"), g.astype("int64")
    check_shot_cells(c, g, meta)
    return c, g, meta, keep_c, keep_g


def replace_season(app_dir, season, cells_new, goals_new, season_meta, merged=None):
    """The weekly update (notebook 35 via almanac_season.export_season): replace one season's rows and its meta
    entry; every other season's squares and goals stay exactly the same (checked after writing). merged = a
    merge_season result already checked by the caller."""
    c, g, meta, keep_c, keep_g = merged or merge_season(app_dir, season, cells_new, goals_new, season_meta)
    write_cells(c, g, meta, app_dir)
    after = read_cells(app_dir)
    if not after[0][after[0]["season"] != season].reset_index(drop=True).equals(keep_c.astype("int64")):
        raise ValueError("another season's squares changed")
    if not after[1][after[1]["season"] != season].reset_index(drop=True).equals(keep_g.astype("int64")):
        raise ValueError("another season's goals changed")
    return after


def league_cells(cells, goals, season):
    """The league map for a season: every player's squares added up."""
    c = cells[cells["season"] == season].groupby(["gx", "gy"])["attempts"].sum().reset_index()
    g = goals[goals["season"] == season].groupby(["gx", "gy"])["goals"].sum().reset_index()
    return c, g
