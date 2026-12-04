"""
Expected goals (xG) from NHL play-by-play (notebook 34; research only, nothing else uses it).

    import xg
    xg.download_pbp(range(2021, 2026), DATA / "pbp_raw")          # resumable, about 75-80 minutes from scratch
    shots = xg.build_shots(DATA / "pbp_raw", handedness)          # one row per unblocked shot attempt
    X = xg.feature_frame(shots)                                   # the model inputs

Source: the NHL's public play-by-play (api-web.nhle.com/v1/gamecenter/<id>/play-by-play). The raw files stay
private in data/pbp_raw/ (gitignored); only summary metrics and charts may be published.

Unblocked shot attempts = shots on goal, missed shots and goals (MoneyPuck's definition; blocked shots don't count
because the shooter's location isn't recorded the same way). Every feature uses only the shot itself and what
happened before it in the game, never anything after.
"""
import gzip
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from edge_data import fetch_url

PBP_URL = "https://api-web.nhle.com/v1/gamecenter/{game_id}/play-by-play"
GAMES_PER_SEASON = 1312                      # 32 teams x 82 / 2, every season 2021-22 to 2025-26
SHOT_TYPES = ("shot-on-goal", "missed-shot", "goal")
ATTEMPTS = SHOT_TYPES + ("blocked-shot",)
NET_X = 89.0                                 # the goal line is 89 feet from center ice
REBOUND_SECONDS = 3


# ---------------------------------------------------------------------------
# 1. Download (resumable: a game is saved only when its request succeeds)
# ---------------------------------------------------------------------------
def game_ids(season):
    """Regular-season game ids of a season: 2025 -> 2025020001 ... 2025021312."""
    return [season * 1_000_000 + 20_000 + n for n in range(1, GAMES_PER_SEASON + 1)]


def pbp_path(raw_dir, game_id):
    return Path(raw_dir) / str(game_id // 1_000_000) / f"{game_id}.json.gz"


def download_pbp(seasons, raw_dir, pause=0.3, log_every=250):
    """Save every regular-season game's play-by-play (gzipped JSON). Games already saved are skipped; failures are
    listed and simply tried again on the next run. Returns (downloaded, failed, seconds)."""
    todo = [g for s in seasons for g in game_ids(s) if not pbp_path(raw_dir, g).exists()]
    print(f"{len(todo):,} games to download (about {len(todo) * (pause + 0.4) / 60:.0f} minutes)")
    clock, done, failed = time.time(), 0, []
    for i, g in enumerate(todo, 1):
        data = fetch_url(PBP_URL.format(game_id=g), g)
        if not data or "plays" not in data:
            failed.append(g)
        else:
            p = pbp_path(raw_dir, g)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wt") as f:
                json.dump(data, f)
            tmp.rename(p)                                  # a half-written file never looks finished
            done += 1
        if i % log_every == 0 or i == len(todo):
            print(f"  {i:,} / {len(todo):,} ({(time.time() - clock) / 60:.1f} min)", flush=True)
        time.sleep(pause)
    return done, failed, time.time() - clock


def download_pbp_games(game_ids, raw_dir, pause=0.3, log_every=50):
    """Add-only (notebook 35): save the play-by-play of the listed games only, e.g. a season in progress's final games
    (game_ids() assumes 1,312 games; 2026-27 has 1,344, and unplayed games must not be saved). Same safety as
    download_pbp: games already saved are skipped, a game is written to a temporary file and renamed only when complete,
    failures are listed and tried again on the next run. Returns (downloaded, failed, seconds)."""
    todo = [int(g) for g in game_ids if not pbp_path(raw_dir, int(g)).exists()]
    print(f"{len(todo):,} new games to download (about {len(todo) * (pause + 0.4) / 60:.1f} minutes)")
    clock, done, failed = time.time(), 0, []
    for i, g in enumerate(todo, 1):
        data = fetch_url(PBP_URL.format(game_id=g), g)
        if not data or "plays" not in data or data.get("gameState") not in ("OFF", "FINAL"):
            failed.append(g)                               # not available or not final yet: not saved
        else:
            p = pbp_path(raw_dir, g)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            with gzip.open(tmp, "wt") as f:
                json.dump(data, f)
            tmp.rename(p)
            done += 1
        if i % log_every == 0 or i == len(todo):
            print(f"  {i:,} / {len(todo):,} ({(time.time() - clock) / 60:.1f} min)", flush=True)
        time.sleep(pause)
    return done, failed, time.time() - clock


def load_game(raw_dir, game_id):
    with gzip.open(pbp_path(raw_dir, game_id), "rt") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 2. One row per unblocked shot attempt, with everything known before the shot
# ---------------------------------------------------------------------------
def _secs(t):
    m, s = t.split(":")
    return int(m) * 60 + int(s)


def game_shots(g):
    """
    Every unblocked attempt of one game (shootouts excluded), with the game state just before it.
    Coordinates are turned so the shooting team always attacks the net at (+89, 0): the NHL's
    homeTeamDefendingSide says which end the home team defends each period ("left" = the x < 0 end).
    """
    home, away = g["homeTeam"]["id"], g["awayTeam"]["id"]
    team_of = {r["playerId"]: r["teamId"] for r in g.get("rosterSpots", [])}
    plays = sorted(g["plays"], key=lambda p: p["sortOrder"])
    rows = []
    score = {home: 0, away: 0}
    last_attempt = {home: None, away: None}          # (game seconds, period, raw x, raw y) of each team's last attempt
    last_out = {home: None, away: None}              # game seconds of the last event outside each team's attacking zone
    side_by_period = {}
    for p in plays:
        per = p["periodDescriptor"]
        if per["periodType"] == "SO":
            break
        period = per["number"]
        if p.get("homeTeamDefendingSide") in ("left", "right"):
            side_by_period[period] = p["homeTeamDefendingSide"]
        t = (period - 1) * 1200 + _secs(p["timeInPeriod"])
        d = p.get("details", {}) or {}
        x, y = d.get("xCoord"), d.get("yCoord")
        kind = p["typeDescKey"]
        # Which team took this attempt (a blocked shot's shooter, from the roster)
        shooter = d.get("shootingPlayerId", d.get("scoringPlayerId"))
        team = team_of.get(shooter, d.get("eventOwnerTeamId")) if kind in ATTEMPTS else d.get("eventOwnerTeamId")
        side = side_by_period.get(period)

        def attack_sign(tm):
            """+1 if team tm attacks the x > 0 net this period, -1 if the x < 0 net, None if unknown."""
            if side is None or tm is None:
                return None
            home_attacks_right = side == "left"
            return 1 if (tm == home) == home_attacks_right else -1

        if kind in SHOT_TYPES and x is not None and y is not None and team in (home, away):
            opp = away if team == home else home
            code = p.get("situationCode") or ""
            sgn = attack_sign(team)
            if sgn is None:                            # missing side: offensive-zone shots sit near the attacked net
                sgn = 1 if x >= 0 else -1
            xn, yn = sgn * x, sgn * y
            if len(code) == 4:
                ag, ask, hsk, hg = int(code[0]), int(code[1]), int(code[2]), int(code[3])
                own_sk, opp_sk = (hsk, ask) if team == home else (ask, hsk)
                opp_goalie = ag if team == home else hg
                own_goalie = hg if team == home else ag
            else:
                own_sk = opp_sk = opp_goalie = own_goalie = np.nan
            prev = last_attempt[team]
            same_per = prev is not None and prev[1] == period
            rows.append({
                "game_id": g["id"], "season": g["id"] // 1_000_000, "event_id": p["eventId"], "sort_order": p["sortOrder"],
                "period": period, "period_secs": _secs(p["timeInPeriod"]), "game_secs": t,
                "event": kind, "goal": int(kind == "goal"), "shooter_id": shooter, "team_id": team,
                "is_home": int(team == home), "x": xn, "y": yn, "shot_type": d.get("shotType") or "unknown",
                "own_skaters": own_sk, "opp_skaters": opp_sk, "empty_net": int(opp_goalie == 0) if opp_goalie == opp_goalie else 0,
                "own_goalie_pulled": int(own_goalie == 0) if own_goalie == own_goalie else 0,
                "penalty_shot": int(own_sk == 1 and opp_sk == 0),
                "score_diff": score[team] - score[opp],
                "since_last_attempt": (t - prev[0]) if prev is not None else np.nan,
                "last_attempt_dist": float(np.hypot(x - prev[2], y - prev[3])) if same_per and prev[2] is not None and prev[3] is not None else np.nan,
                "since_out_of_zone": (t - last_out[team]) if last_out[team] is not None else np.nan,
            })
        # Update the state AFTER the shot's row is written, so a row only sees what happened before it
        if kind == "goal":
            score[home], score[away] = d.get("homeScore", score[home]), d.get("awayScore", score[away])
        if kind in ATTEMPTS and team in (home, away):
            last_attempt[team] = (t, period, x, y)
        if x is not None:
            for tm in (home, away):
                sg = attack_sign(tm)
                if sg is not None and sg * x <= 25:        # the puck was outside tm's attacking zone (blue line at 25 ft)
                    last_out[tm] = t
    return rows


def build_shots(raw_dir, seasons, handedness=None):
    """Every saved game's unblocked attempts, plus distance, angle and the shooter's handedness (if given:
    playerId -> 'L' / 'R'). Shootouts are never included; penalty shots are flagged (penalty_shot = 1)."""
    rows = []
    for s in seasons:
        for f in sorted((Path(raw_dir) / str(s)).glob("*.json.gz")):
            with gzip.open(f, "rt") as fh:
                rows += game_shots(json.load(fh))
    d = pd.DataFrame(rows)
    d["distance"] = np.hypot(NET_X - d["x"], d["y"])
    d["angle"] = np.degrees(np.arctan2(d["y"].abs(), NET_X - d["x"]))          # 0 = straight on, > 90 = behind the net
    if handedness is not None:
        d["hand"] = d["shooter_id"].map(handedness).fillna("unknown")
    return d


def handedness(*profile_dirs):
    """playerId -> 'L' or 'R' (shootsCatches) from saved NHL profiles (no download)."""
    out = {}
    for d in profile_dirs:
        for f in Path(d).glob("*.json"):
            pid = int(f.stem)
            if pid not in out:
                h = json.loads(f.read_text()).get("shootsCatches")
                if h in ("L", "R"):
                    out[pid] = h
    return out


# ---------------------------------------------------------------------------
# 3. Model inputs
# ---------------------------------------------------------------------------
NUMERIC = ["distance", "angle", "since_last_attempt", "last_attempt_dist", "rebound", "since_out_of_zone", "rush",
           "score_diff", "period_secs", "is_home", "empty_net", "off_wing"]
CATEGORICAL = ["shot_type", "strength", "period_label", "hand"]
REBOUND_CAP, RUSH_CAP, RUSH_SECONDS = 300.0, 120.0, 4


def feature_frame(shots):
    """
    The model inputs, one row per shot (penalty shots should be removed first). Long gaps are capped (a 5-minute
    gap means the same as a 10-minute one); a missing value (no earlier attempt in the game) gets the cap.
    """
    s = shots
    f = pd.DataFrame(index=s.index)
    f["distance"], f["angle"] = s["distance"], s["angle"]
    f["since_last_attempt"] = s["since_last_attempt"].fillna(REBOUND_CAP).clip(upper=REBOUND_CAP)
    f["last_attempt_dist"] = s["last_attempt_dist"].fillna(200.0).clip(upper=200.0)
    f["rebound"] = (s["since_last_attempt"] <= REBOUND_SECONDS).astype(int)
    f["since_out_of_zone"] = s["since_out_of_zone"].fillna(RUSH_CAP).clip(upper=RUSH_CAP)
    f["rush"] = (s["since_out_of_zone"] <= RUSH_SECONDS).astype(int)
    f["score_diff"] = s["score_diff"].clip(-3, 3)
    f["period_secs"] = s["period_secs"]
    f["is_home"], f["empty_net"] = s["is_home"], s["empty_net"]
    hand = s["hand"] if "hand" in s else pd.Series("unknown", index=s.index)
    # Off wing: facing the net (+x), a player's left is +y. A left shot from the right side (y < 0) or a right shot
    # from the left side (y > 0) is on his off wing, with his stick on the inside.
    f["off_wing"] = (((hand == "L") & (s["y"] < 0)) | ((hand == "R") & (s["y"] > 0))).astype(int)
    # A missing shot type happens only on goals in the NHL feed (72 shots in 2021-26, every one a goal), so "unknown"
    # would tell the model the answer. Missing types become the most common type, wrist, which carries no such hint.
    f["shot_type"] = s["shot_type"].replace("unknown", "wrist")
    own, opp = s["own_skaters"], s["opp_skaters"]
    # The shooter's side vs. the other side, in skaters. A pulled goalie (6 skaters) is its own case, not a power play.
    pulled = s["own_goalie_pulled"] == 1 if "own_goalie_pulled" in s else pd.Series(False, index=s.index)
    f["strength"] = np.select([own.isna(), pulled, own > opp, own < opp], ["unknown", "extra attacker", "power play", "shorthanded"],
                              (own.fillna(0).astype(int).astype(str) + "v" + opp.fillna(0).astype(int).astype(str)))
    f["period_label"] = np.where(s["period"] >= 4, "OT", s["period"].astype(str))
    f["hand"] = hand
    for c in CATEGORICAL:
        f[c] = f[c].astype("category")
    return f


def one_hot(f, columns=None):
    """Categories as yes/no columns (for the logistic regression and the single tree). columns: the training
    frame's columns, so the validation and test frames line up."""
    x = pd.get_dummies(f, columns=CATEGORICAL, dtype=float)
    return x if columns is None else x.reindex(columns=columns, fill_value=0.0)


# ---------------------------------------------------------------------------
# 4. Scoring: log loss, Brier score, AUC, with a bootstrap by game
# ---------------------------------------------------------------------------
def scores(y, p, w=None):
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return {"log_loss": log_loss(y, p, sample_weight=w), "brier": brier_score_loss(y, p, sample_weight=w),
            "auc": roc_auc_score(y, p, sample_weight=w)}


def bootstrap(game, y, preds, n=1000, seed=34, reference=None):
    """
    Resample whole games n times (a game's shots stay together) and score every model on each resample.
    preds: {name: probabilities}. Returns (per-model 2.5th / 97.5th percentiles, and with reference, the paired
    differences model minus reference: mean and 2.5th / 97.5th percentiles).
    """
    rng = np.random.default_rng(seed)
    games, inv = np.unique(np.asarray(game), return_inverse=True)
    y = np.asarray(y)
    draws = {k: [] for k in preds}
    for _ in range(n):
        counts = np.bincount(rng.integers(0, len(games), len(games)), minlength=len(games))
        w = counts[inv].astype(float)
        for k, p in preds.items():
            draws[k].append(scores(y, p, w))
    rng_tab = {k: pd.DataFrame(v).quantile([0.025, 0.975]) for k, v in draws.items()}
    diffs = None
    if reference is not None:
        ref = pd.DataFrame(draws[reference])
        diffs = {k: (pd.DataFrame(v) - ref) for k, v in draws.items() if k != reference}
        diffs = {k: pd.DataFrame({"mean": d.mean(), "lo": d.quantile(0.025), "hi": d.quantile(0.975)}) for k, d in diffs.items()}
    return rng_tab, diffs


def calibration(y, p, bins=12):
    """Predicted vs. actual goal rate in bins of equal size (by predicted probability)."""
    d = pd.DataFrame({"y": np.asarray(y), "p": np.asarray(p)})
    d["bin"] = pd.qcut(d["p"].rank(method="first"), bins, labels=False)
    return d.groupby("bin").agg(predicted=("p", "mean"), actual=("y", "mean"), shots=("y", "size"))


# ---------------------------------------------------------------------------
# 5. MoneyPuck's xG on the same shots (private shot data, notebook 11)
# ---------------------------------------------------------------------------
def match_moneypuck(shots, mp):
    """
    MoneyPuck's xGoal for each of our shots: same season, game (MoneyPuck keeps the last 5 digits of the NHL id),
    period, game second and shooter; ties (same shooter, same second) are paired in order.
    Returns our shots with mp_xg (NaN when unmatched).
    """
    a = shots.copy()
    a["mp_game"] = a["game_id"] % 100_000
    a["k"] = a.groupby(["season", "mp_game", "period", "game_secs", "shooter_id"]).cumcount()
    b = mp[mp["isPlayoffGame"] == 0][["season", "game_id", "period", "time", "shooterPlayerId", "xGoal", "goal"]].copy()
    b = b.rename(columns={"game_id": "mp_game", "time": "game_secs", "shooterPlayerId": "shooter_id", "xGoal": "mp_xg",
                          "goal": "mp_goal"})
    b = b.sort_values(["season", "mp_game", "game_secs"], kind="stable")
    b["k"] = b.groupby(["season", "mp_game", "period", "game_secs", "shooter_id"]).cumcount()
    out = a.merge(b, on=["season", "mp_game", "period", "game_secs", "shooter_id", "k"], how="left")
    return out.drop(columns=["k"])
