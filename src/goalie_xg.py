"""
Goals saved above expected (GSAx) for 2026-27 goalies, from our own expected-goals model (Autonomous Run 2, step 5;
notebook 37). Private build; only the final GSAx per goalie can become public (public_goalies.py), and only if it
passes the correlation check in notebook 37.

The model is notebook 34's chosen gradient boosting (LightGBM: 15 leaves, learning rate 0.03, 760 trees,
min_child_samples 200, subsample 0.8 every round, colsample 0.8, seed 34) with notebook 34's features and leak guard
(xg.feature_frame), retrained on 2021-22 to 2025-26 (every non-penalty unblocked attempt, as in notebook 34), then
applied to 2026-27 attempts with a goalie in net (no empty net, no penalty shots).

Which goalie: the play-by-play's details.goalieInNetId on each shot. goalie_rows walks the same events as
xg.game_shots (xg.py is unchanged), and the two are checked to line up row by row (same event ids, same order).

League scale: our model was trained on older seasons and the NHL's recording drifts (notebook 34 found ~5% too many
expected goals on 2025-26). One factor k = league goals / league expected goals on 2026-27's goalie-in-net attempts
puts the league total right; GSAx = k x expected goals against - goals against (on those attempts), so the league's
GSAx adds up to 0.

    import goalie_xg as GX
    train = xg.build_shots(raw, range(2021, 2026), hands)        # as notebook 34
    model = GX.fit(train)
    shots = GX.season_shots(raw, 2026, hands, through="2026-12-07")
    table, k = GX.gsax(model, shots)

Needs lightgbm (hockey env only; not on the live site, which never runs this).
"""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

import xg

PARAMS = dict(n_estimators=760, learning_rate=0.03, num_leaves=15, min_child_samples=200, subsample=0.8,
              subsample_freq=1, colsample_bytree=0.8, random_state=34, verbose=-1)   # notebook 34's choice


def goalie_rows(g):
    """(event_id, goalieInNetId or None) for exactly the events xg.game_shots turns into rows, in the same order:
    unblocked attempts (shot-on-goal, missed-shot, goal) with coordinates, by one of the two teams, before any
    shootout."""
    home, away = g["homeTeam"]["id"], g["awayTeam"]["id"]
    team_of = {r["playerId"]: r["teamId"] for r in g.get("rosterSpots", [])}
    out = []
    for p in sorted(g["plays"], key=lambda p: p["sortOrder"]):
        if p["periodDescriptor"]["periodType"] == "SO":
            break
        d = p.get("details", {}) or {}
        kind = p["typeDescKey"]
        if kind not in xg.SHOT_TYPES or d.get("xCoord") is None or d.get("yCoord") is None:
            continue
        shooter = d.get("shootingPlayerId", d.get("scoringPlayerId"))
        team = team_of.get(shooter, d.get("eventOwnerTeamId"))
        if team in (home, away):
            out.append((p["eventId"], d.get("goalieInNetId")))
    return out


def season_shots(raw_dir, season, hands=None, through=None, dates=None):
    """One season's unblocked attempts exactly as xg.build_shots makes them (same columns, distance, angle,
    handedness), plus goalie_id (the goalie in net) and date. through: keep games on or before this date
    (dates = {game_id: 'YYYY-MM-DD'}, read from the files if not given)."""
    rows, goalies = [], []
    for f in sorted((Path(raw_dir) / str(season)).glob("*.json.gz")):
        with gzip.open(f, "rt") as fh:
            g = json.load(fh)
        if through is not None and g["gameDate"] > through:
            continue
        r = xg.game_shots(g)
        gr = goalie_rows(g)
        if [x["event_id"] for x in r] != [e for e, _ in gr]:
            raise ValueError(f"game {g['id']}: goalie rows don't line up with xg.game_shots")
        for x, (_, gid) in zip(r, gr):
            x["goalie_id"] = gid
            x["date"] = g["gameDate"]
        rows += r
    d = pd.DataFrame(rows)
    d["distance"] = np.hypot(xg.NET_X - d["x"], d["y"])                          # as xg.build_shots
    d["angle"] = np.degrees(np.arctan2(d["y"].abs(), xg.NET_X - d["x"]))
    if hands is not None:
        d["hand"] = d["shooter_id"].map(hands).fillna("unknown")
    return d


def fit(train_shots):
    """Notebook 34's boosting, fit on every non-penalty attempt of the training shots (xg.build_shots rows)."""
    import lightgbm as lgb
    s = train_shots[train_shots["penalty_shot"] == 0]
    model = lgb.LGBMClassifier(**PARAMS)
    model.fit(xg.feature_frame(s), s["goal"])
    return model


def faced(shots):
    """The attempts a goalie faced: goalie in net (not an empty net), not a penalty shot, a known goalie."""
    return shots[(shots["empty_net"] == 0) & (shots["penalty_shot"] == 0) & shots["goalie_id"].notna()].copy()


def gsax(model, shots):
    """Per goalie: attempts faced, goals against, expected goals against (raw and scaled) and GSAx, from the faced
    attempts; and the league scale factor k."""
    s = faced(shots)
    s["xg"] = model.predict_proba(xg.feature_frame(s))[:, 1]
    k = float(s["goal"].sum() / s["xg"].sum())
    t = s.groupby(s["goalie_id"].astype("int64")).agg(attempts=("goal", "size"), ga_pbp=("goal", "sum"),
                                                        xga_raw=("xg", "sum")).reset_index()
    t = t.rename(columns={"goalie_id": "playerId"})
    t["xga"] = k * t["xga_raw"]
    t["gsax"] = t["xga"] - t["ga_pbp"]
    return t.sort_values("gsax", ascending=False).reset_index(drop=True), k


def check_against(ours, theirs, min_shots, shots_col="shots_against"):
    """Pearson and Spearman correlation of our GSAx with another GSAx (column 'gsax_other') for goalies with at
    least min_shots shots against; plus each goalie's rank in both."""
    m = ours.merge(theirs, on="playerId", how="inner")
    m = m[m[shots_col] >= min_shots].copy()
    m["rank"] = m["gsax"].rank(ascending=False, method="min").astype(int)
    m["rank_other"] = m["gsax_other"].rank(ascending=False, method="min").astype(int)
    m["rank_gap"] = (m["rank"] - m["rank_other"]).abs()
    r = float(np.corrcoef(m["gsax"], m["gsax_other"])[0, 1])
    rho = float(m[["gsax", "gsax_other"]].rank().corr().iloc[0, 1])
    return m.sort_values("rank").reset_index(drop=True), r, rho
