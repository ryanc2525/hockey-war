"""
Almanac cards for a season in progress (notebook 35), refreshed weekly after notebook 29.

The cards are built with the same code as finished seasons (war_model, player_card, edge_data), with three
in-progress options (add-only, chosen by Ryan on Dec 3, 2026):
  - replacement levels from the last full season (2025-26), because this season's own replacement groups are tiny;
  - "qualified" at 200 five-on-five minutes x (median team games so far / 82), capped at 200;
  - no win probability (Clutch) section yet: it needs every shot's expected goals, see notebook 35.

The shot map comes from the NHL's own play-by-play (xg.game_shots, notebook 34's parser), folded and counted into
the same 5 ft cells as notebook 12's MoneyPuck-based map. Counts only.

    import almanac_season as AS
    through, games = AS.through_date(skaters, results)
    grid, totals = AS.shot_tables(AS.parse_new_games(...))
    AS.export_season(cards, grid, totals, meta, APP_DATA, raw_columns)

Public files written (app_data/, tracked): cards.csv, shot_grid.csv, shot_totals.csv (only the in-progress season's
rows are replaced; every other line stays byte for byte) and cards_in_progress.json. Everything else stays in data/.
"""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

import xg
from player_card import (app_columns, check_app_table, shot_cell, MIN_EV_TOI, SHOT_X)

SEASON = 2026                       # MoneyPuck start year: 2026 = 2026-27
GAMES_IN_SEASON = 84                # 2026-27 schedule
OPENING_NIGHT = "2026-09-29"         # same as season.OPENING_NIGHT
FULL_SEASON_GAMES = 82              # the 200-minute threshold was set on 82-game seasons
PENALTY_SHOTS = True                # keep penalty shots on the map (to be confirmed by step 3 of notebook 35)
CLUTCH_NOTE = "Added after the season: win probability needs every shot's expected goals."
KEY = ["playerId", "season"]
GRID_COLS = ["playerId", "season", "gx", "gy", "shots", "goals"]
TOTALS_COLS = ["playerId", "season", "unblocked_shots", "unblocked_goals", "oz_shots"]
META_KEYS = {"season": int, "season_label": str, "through": str, "team_games": int, "games_in_season": int,
             "min_ev_toi": float, "min_ev_toi_full": int, "clutch_note": str, "built": str}


# ---------------------------------------------------------------------------
# 1. How far the season has gone
# ---------------------------------------------------------------------------
def team_games(results, through):
    """Final games per team on or before a date (results = edge_data.score_day_results)."""
    r = results[results["final"].astype(bool) & (results["date"] <= through)]
    return pd.concat([r["home"], r["away"]]).value_counts()


def through_date(skaters_raw, results, min_exact=28, max_ahead=2):
    """
    The last date MoneyPuck's season file covers. Each team's most games played (any of its skaters, 'all' rows) is
    compared with its final games in the NHL's daily scores, date by date: the answer is the earliest date where at
    least min_exact of 32 teams match exactly and no team is more than max_ahead games ahead (a traded player can
    have played more games than his new team). Returns (date, the teams' games through that date).
    Raises ValueError if no date fits (usually: the daily scores aren't saved through MoneyPuck's date yet).
    """
    a = skaters_raw[skaters_raw["situation"] == "all"]
    mp = a.groupby("team")["games_played"].max()
    for d in sorted(results.loc[results["final"].astype(bool), "date"].unique()):
        gp = team_games(results, d).reindex(mp.index).fillna(0)
        if (mp == gp).sum() >= min_exact and (mp - gp).max() <= max_ahead:
            return d, gp.astype(int)
    raise ValueError("MoneyPuck's file doesn't match the saved NHL scores on any date. Save the daily scores "
                     "through yesterday first (run notebook 29, or step 1 of notebook 35).")


def qualify_minutes(games):
    """5v5 minutes to qualify after `games` team games: 200 x games / 82, capped at 200 (rounded to 0.1)."""
    return round(MIN_EV_TOI * min(1.0, games / FULL_SEASON_GAMES), 1)


# ---------------------------------------------------------------------------
# 2. Shot map from the NHL play-by-play
# ---------------------------------------------------------------------------
def code_hash(*modules):
    """sha256 of source files (the saved 2025-26 validation is redone if the parser or this module change)."""
    h = hashlib.sha256()
    for m in modules:
        h.update(Path(m.__file__).read_bytes())
    return h.hexdigest()


def game_rows(raw_dir, game_id):
    """One game's unblocked attempts from xg.game_shots, only the columns the map needs."""
    with gzip.open(xg.pbp_path(raw_dir, game_id), "rt") as f:
        rows = xg.game_shots(json.load(f))
    cols = ["game_id", "season", "event_id", "period", "event", "goal", "shooter_id", "x", "y", "penalty_shot"]
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


def parse_games(raw_dir, game_ids, cache_path=None):
    """Every listed game's shots. With cache_path (a private parquet), games already parsed are read from it and only
    new games are parsed; the cache is rewritten with the new games added (never with fewer games)."""
    game_ids = [int(g) for g in game_ids]
    old = pd.read_parquet(cache_path) if cache_path is not None and Path(cache_path).exists() else None
    done = set(old["game_id"].unique()) if old is not None else set()
    new = [game_rows(raw_dir, g) for g in game_ids if g not in done]
    parts = ([old] if old is not None else []) + new
    shots = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if cache_path is not None and new:
        cache_path = Path(cache_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_suffix(".partial.parquet")
        shots.to_parquet(tmp, index=False)
        os.replace(tmp, cache_path)
    print(f"Play-by-play shots: {len(done):,} games from the cache, {len(new):,} parsed now")
    return shots[shots["game_id"].isin(game_ids)].reset_index(drop=True)


def shot_tables(shots, penalty_shots=True):
    """The shot map's two tables in notebook 12's columns. Same fold as notebook 12 (x = |x|, y flips with it), same
    5 ft cells, offensive zone = 25 <= x <= 100. Shots with no shooter are dropped (as in notebook 12)."""
    s = shots[shots["shooter_id"].notna() & (shots["shooter_id"] != 0)].copy()
    if not penalty_shots:
        s = s[s["penalty_shot"] != 1]
    s["playerId"] = s["shooter_id"].astype("int64")
    s["season"] = s["season"].astype("int64")
    side = np.sign(s["x"]).replace(0, 1)
    s["fx"], s["fy"] = s["x"].abs(), s["y"] * side
    oz = s[(s["fx"] >= SHOT_X[0]) & (s["fx"] <= SHOT_X[1])].copy()
    oz["gx"], oz["gy"] = shot_cell(oz["fx"], oz["fy"])
    grid = oz.groupby(KEY + ["gx", "gy"]).agg(shots=("goal", "size"), goals=("goal", "sum")).reset_index()
    totals = s.groupby(KEY).agg(unblocked_shots=("goal", "size"), unblocked_goals=("goal", "sum")).reset_index()
    totals = totals.merge(oz.groupby(KEY).size().rename("oz_shots").reset_index(), on=KEY, how="left")
    totals["oz_shots"] = totals["oz_shots"].fillna(0).astype(int)
    for t in (grid, totals):
        for c in t.columns:
            t[c] = t[c].astype("int64")
    return grid[GRID_COLS], totals[TOTALS_COLS]


# Pass margins for the 2025-26 validation (play-by-play map vs. the existing MoneyPuck-based map)
MARGINS = {"oz_total_rel_diff": 0.01,         # offensive-zone shots within 1% overall
           "cells_exact_min": 0.97,           # player-cell counts identical
           "cells_within1_min": 0.995,        # player-cell counts within 1 shot
           "cells_one_map_max": 0.01,         # player-cells present in only one of the two maps
           "players_within2_min": 0.95}       # per-player unblocked shot totals within 2


def compare_maps(grid_new, totals_new, grid_ref, totals_ref):
    """The validation numbers and whether each passes its margin (MARGINS)."""
    g = grid_ref.set_index(KEY + ["gx", "gy"])[["shots"]].join(
        grid_new.set_index(KEY + ["gx", "gy"])[["shots"]], how="outer", lsuffix="_ref", rsuffix="_new").fillna(0)
    d = (g["shots_new"] - g["shots_ref"]).abs()
    t = totals_ref.set_index(KEY)[["unblocked_shots"]].join(totals_new.set_index(KEY)[["unblocked_shots"]],
                                                           how="outer", lsuffix="_ref", rsuffix="_new").fillna(0)
    td = (t["unblocked_shots_new"] - t["unblocked_shots_ref"]).abs()
    oz_ref, oz_new = grid_ref["shots"].sum(), grid_new["shots"].sum()
    out = {"oz_shots_ref": int(oz_ref), "oz_shots_new": int(oz_new),
           "oz_total_rel_diff": float(abs(oz_new / oz_ref - 1)),
           "player_cells": int(len(g)),
           "cells_exact": float((d == 0).mean()), "cells_within1": float((d <= 1).mean()),
           "cells_one_map": float(((g["shots_ref"] == 0) | (g["shots_new"] == 0)).mean()),
           "goals_ref": int(grid_ref["goals"].sum()), "goals_new": int(grid_new["goals"].sum()),
           "players": int(len(t)), "players_within2": float((td <= 2).mean()), "players_max_diff": int(td.max())}
    out["pass"] = {
        "oz_total_rel_diff": out["oz_total_rel_diff"] <= MARGINS["oz_total_rel_diff"],
        "cells_exact": out["cells_exact"] >= MARGINS["cells_exact_min"],
        "cells_within1": out["cells_within1"] >= MARGINS["cells_within1_min"],
        "cells_one_map": out["cells_one_map"] <= MARGINS["cells_one_map_max"],
        "players_within2": out["players_within2"] >= MARGINS["players_within2_min"]}
    out["passed"] = all(out["pass"].values())
    return out


# ---------------------------------------------------------------------------
# 3. Hockey check
# ---------------------------------------------------------------------------
def team_war_vs_gd(cards, results, through):
    """Each team's summed skater WAR (MoneyPuck's team = his current team) next to its goal differential in final
    games through the date. Shootout winners get +1 goal in the daily scores; that goal is removed here."""
    r = results[results["final"].astype(bool) & (results["date"] <= through)].copy()
    so = r["last_period"] == "SO"
    hw = so & (r["home_goals"] > r["away_goals"])
    aw = so & (r["away_goals"] > r["home_goals"])
    r.loc[hw, "home_goals"] -= 1
    r.loc[aw, "away_goals"] -= 1
    home = pd.DataFrame({"team": r["home"], "gf": r["home_goals"], "ga": r["away_goals"]})
    away = pd.DataFrame({"team": r["away"], "gf": r["away_goals"], "ga": r["home_goals"]})
    gd = pd.concat([home, away]).groupby("team").agg(gp=("gf", "size"), gf=("gf", "sum"), ga=("ga", "sum"))
    gd["goal_diff"] = gd["gf"] - gd["ga"]
    war = cards.groupby("team")["war"].sum().rename("skater_war")
    t = gd.join(war).reset_index().sort_values("skater_war", ascending=False)
    return t, float(t["skater_war"].corr(t["goal_diff"]))


# ---------------------------------------------------------------------------
# 4. Checks and export (public files)
# ---------------------------------------------------------------------------
def check_shot_tables(grid, totals):
    """Allowlist: exactly notebook 12's columns, whole numbers only."""
    if list(grid.columns) != GRID_COLS or list(totals.columns) != TOTALS_COLS:
        raise ValueError(f"shot tables: columns {list(grid.columns)} / {list(totals.columns)}, "
                         f"allowed {GRID_COLS} / {TOTALS_COLS}")
    for name, t in (("shot_grid", grid), ("shot_totals", totals)):
        if not all(pd.api.types.is_integer_dtype(t[c]) for c in t.columns):
            raise ValueError(f"{name}: every column must be a whole number")
    return True


def check_meta(meta):
    """Allowlist for app_data/cards_in_progress.json: exactly META_KEYS, each of its type."""
    if set(meta) != set(META_KEYS):
        raise ValueError(f"cards_in_progress.json: keys {sorted(meta)}, allowed {sorted(META_KEYS)}")
    for k, typ in META_KEYS.items():
        ok = isinstance(meta[k], typ) or (typ is float and isinstance(meta[k], int))
        if not ok or isinstance(meta[k], bool):
            raise ValueError(f"cards_in_progress.json: {k} must be {typ.__name__}")
    return True


def _replace_season(path, new_lines, season):
    """The file's text with this season's lines replaced by new_lines (CSV lines without a header). Every other line
    is kept byte for byte, in its place. Returns (text, number of other-season lines kept)."""
    text = Path(path).read_text()
    lines = text.splitlines(keepends=True)
    df = pd.read_csv(io.StringIO(text))
    if len(df) != len(lines) - 1:
        raise ValueError(f"{Path(path).name}: rows and lines don't line up; refusing to edit it line by line")
    keep = [lines[0]] + [ln for ln, s in zip(lines[1:], df["season"]) if s != season]
    if keep[-1] and not keep[-1].endswith("\n"):
        keep[-1] += "\n"
    return "".join(keep) + "".join(new_lines), len(keep) - 1


def _csv_lines(df):
    return df.to_csv(index=False, header=False, lineterminator="\n").splitlines(keepends=True)


def export_season(cards, grid, totals, meta, app_dir, raw_columns, slim_copy_path, shots=None):
    """
    Write the in-progress season to the public app files, only after every check passes in memory:
      - cards: notebook 09's slim-table path (player_card.export_app_table, by season) writes the private copy
        slim_copy_path; its lines replace this season's lines in app_data/cards.csv;
      - shot_grid.csv and shot_totals.csv: this season's lines replaced;
      - cards_in_progress.json: the meta (allowlist-checked).
    Names: accent-damaged MoneyPuck names get the NHL spelling from app_dir/names.csv when it exists (public_names).
    Checks: check_app_table (no raw MoneyPuck column), check_shot_tables, check_meta, and every other season's rows
    unchanged (lines byte for byte, and the parsed tables equal). Files are written to .partial first and moved into
    place (os.replace). Returns a small report.
    shots (add-only, Autonomous Run 2): this season's play-by-play shot rows (parse_games). When given, the 3 ft shot
    map files (app_data/shot_cells.csv, goal_cells.csv, shot_cells.json; src/shot_cells.py) get this season's rows
    replaced too, after their own check (squares add up to the play-by-play counts exactly; other seasons
    unchanged). shots=None (the default) does exactly what this function did before.
    """
    from player_card import export_app_table
    from public_names import load_names
    app_dir = Path(app_dir)
    season = int(meta["season"])
    # NHL spellings for accent-damaged MoneyPuck names (Autonomous Run 1, step 3): app_data/names.csv if it exists
    names = load_names(app_dir / "names.csv")
    slim = export_app_table(cards, slim_copy_path, by_season=True, names=names)   # notebook 09's path, private copy
    check_app_table(slim, raw_columns)
    check_shot_tables(grid, totals)
    check_meta(meta)
    if set(slim["season"]) != {season} or set(grid["season"]) != {season} or set(totals["season"]) != {season}:
        raise ValueError("the new rows must all be the in-progress season")
    slim_lines = Path(slim_copy_path).read_text().splitlines(keepends=True)[1:]
    texts, report = {}, {}
    for name, lines in (("cards.csv", slim_lines), ("shot_grid.csv", _csv_lines(grid)),
                        ("shot_totals.csv", _csv_lines(totals))):
        path = app_dir / name
        old = pd.read_csv(path)
        text, kept = _replace_season(path, lines, season)
        new = pd.read_csv(io.StringIO(text))
        if list(new.columns) != list(old.columns):
            raise ValueError(f"{name}: columns changed")
        before = old[old["season"] != season].reset_index(drop=True)
        after = new[new["season"] != season].reset_index(drop=True)
        pd.testing.assert_frame_equal(before, after, check_exact=True)     # every other season unchanged
        if name == "cards.csv":
            check_app_table(new, raw_columns)
        elif name == "shot_grid.csv":
            check_shot_tables(new, totals)
        else:
            check_shot_tables(grid, new)
        texts[name] = text
        report[name] = {"other_season_rows_kept": kept, "season_rows": len(lines), "rows": len(new)}
    texts["cards_in_progress.json"] = json.dumps(meta, indent=1) + "\n"
    if shots is not None:                                                  # the 3 ft map: built and checked first
        import shot_cells as SC
        s_shots = shots[shots["season"] == season]
        if len(s_shots) != len(shots):
            raise ValueError("the shot rows must all be the in-progress season")
        c_new, g_new, m_new = SC.build_cells(s_shots, {season: meta["through"]})
        SC.check_shot_cells(c_new, g_new, m_new, SC.pbp_counts(s_shots))
        merged = SC.merge_season(app_dir, season, c_new, g_new, m_new["seasons"][str(season)])   # checked, unwritten
    for name, text in texts.items():                                       # every check passed: write
        tmp = app_dir / (name + ".partial")
        tmp.write_text(text)
        os.replace(tmp, app_dir / name)
    if shots is not None:
        c, g, m = SC.replace_season(app_dir, season, c_new, g_new, m_new["seasons"][str(season)], merged=merged)
        report["shot_cells.csv"] = {"season_rows": len(c_new), "rows": len(c),
                                    "other_season_rows_kept": int((c["season"] != season).sum())}
        report["goal_cells.csv"] = {"season_rows": len(g_new), "rows": len(g),
                                    "other_season_rows_kept": int((g["season"] != season).sum())}
    return report
