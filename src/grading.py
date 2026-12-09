"""
Grading the weekly forecast against what really happened (notebook 36). Private computing: reads the simulator
bundle, the update caches and the forecast log (never writes in any of them), and returns tables that
public_grading.py checks before anything is written to app_data/grading/.

The idea in plain words: every weekly entry gave a win chance for every game still to come. Now that some of
those games have been played, we score those chances, and score three simple rivals on the same games:
  forecast   the entry itself (updated ratings and team bonus), rebuilt exactly from its update cache;
  preseason  "Preseason ratings, with the entry's rosters": the same run (same trades, sit-outs, real results so
             far) with the players' preseason ratings and the preseason team bonus;
  pace       each team's points percentage so far, turned into a win chance with the log5 formula, plus home ice;
  home_ice   every team equal, only home ice counts (the game model's chance at a strength edge of 0).
Per game: log loss and Brier score of the home team's win chance (overtime and shootout wins count) and the hit
rate (did the favorite win). Per team: the RMSE of real points minus expected points over the games since.
Intervals: bootstrap (2,000 resamples, 95%) over games for the per-game scores, over teams for the team RMSE.

    import grading as G
    out = G.grade(ROOT)          # every entry in the forecast log against the newest entry's results
"""
import json
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import boxscore as BX
import refresh as R
import season as SE
import simulate as S

LABELS = {"forecast": "Weekly forecast (updated ratings)",
          "preseason": "Preseason ratings, with the entry's rosters",
          "pace": "Pace (points percentage so far)",
          "home_ice": "Home ice only (every team equal)"}
METRIC_LABELS = {"log_loss": "Log loss per game", "brier": "Brier score per game",
                 "hit_rate": "Favorite won (share of games)", "team_points_rmse": "Team points error (RMSE)"}
LOWER_IS_BETTER = {"log_loss": True, "brier": True, "hit_rate": False, "team_points_rmse": True}
N_BOOT = 2000
SEED = 36
INTERVAL = 0.95
CLIP = 1e-6                     # keep log loss finite (no method here ever says 0 or 1)
PACE_CLIP = (0.05, 0.95)        # a team's points percentage, kept off 0 and 1 for log5


# ---------------------------------------------------------------------------
# 1. Real results
# ---------------------------------------------------------------------------
def load_results(entry_dir):
    """The newest entry's real results (evidence/results.csv): one row per final game with home_won (overtime and
    shootout included) and the points each team got (win 2, overtime or shootout loss 1, regulation loss 0)."""
    r = pd.read_csv(Path(entry_dir) / "evidence" / "results.csv")
    r = r[r["final"].astype(bool)].copy()
    r["home_won"] = (r["home_goals"] > r["away_goals"]).astype(int)
    extra = r["last_period"].isin(["OT", "SO"]).astype(int)
    r["home_pts"] = 2 * r["home_won"] + extra * (1 - r["home_won"])
    r["away_pts"] = 2 * (1 - r["home_won"]) + extra * r["home_won"]
    return r


def record_before(results, start):
    """Games played and points per team before `start` (what the pace rival knows)."""
    r = results[results["date"] < start]
    gp = pd.concat([r["home"], r["away"]]).value_counts()
    pts = pd.concat([r.groupby("home")["home_pts"].sum(), r.groupby("away")["away_pts"].sum()]).groupby(level=0).sum()
    return pd.DataFrame({"gp": gp, "points": pts}).fillna(0)


# ---------------------------------------------------------------------------
# 2. Each method's chances for the games after an entry
# ---------------------------------------------------------------------------
def home_ice(settings):
    """The game model's chances for two equal teams (edge 0): home win, and the chance the game goes past regulation."""
    p = S.game_probabilities(np.array([0.0]), settings)
    return float(p["home_win"][0]), float(p["ot"][0])


def _chances(inputs, meta, team="DET"):
    wp = BX.win_probabilities(inputs, team, n_sims=meta["n_sims"], seed=meta["seed"], sit_out=meta["sit_out"],
                              trade_ids=meta["trades_applied"])
    return wp["games"], wp["run"]


def entry_chances(bundle, bundle_dir, cache_dir, entry_dir):
    """
    The forecast and preseason chances for every game after one entry, rebuilt from its update cache with the
    entry's seed, simulation count, trades and sit-outs. Checks first that the rebuilt forecast run gives the
    entry's teams.csv points exactly (proof that the inputs are the entry's own); raises if not.
    Returns (games table with p_forecast, p_preseason and both methods' expected points, the cache meta).
    """
    Bn, upd, meta = R.load_update_cache(cache_dir, bundle, bundle_dir)
    base = {"bundle": Bn, "start": meta["start"], "ratings": "grading", "cache_meta": meta}
    g_f, run_f = _chances({**base, "updated": upd}, meta)
    old = pd.read_csv(Path(entry_dir) / "teams.csv", **R.EXACT).set_index("team")
    new = run_f["table"].set_index("team")["points"].reindex(old.index)
    if not (new.to_numpy() == old["points"].to_numpy()).all():
        raise ValueError(f"{meta['evidence_through']}: the rebuilt forecast doesn't give the entry's points "
                         f"(largest gap {float((new - old['points']).abs().max()):.2e}); grading stopped")
    g_p, _ = _chances({**base, "updated": None}, meta)
    if not (g_p["game_id"].to_numpy() == g_f["game_id"].to_numpy()).all():
        raise ValueError("forecast and preseason runs cover different games")
    out = g_f[["game_id", "date", "home", "away"]].copy()
    for name, g in [("forecast", g_f), ("preseason", g_p)]:
        out[f"p_{name}"] = g["home_win"].to_numpy()
        # expected points: a win is 2, a loss past regulation 1 (home loses past regulation = away_win - away_reg)
        out[f"xh_{name}"] = 2 * g["home_win"].to_numpy() + (g["away_win"] - g["away_reg"]).to_numpy()
        out[f"xa_{name}"] = 2 * g["away_win"].to_numpy() + (g["home_win"] - g["home_reg"]).to_numpy()
    return out, meta


def match_games(played, chances, entry=""):
    """Each played game with the entry's chances for it. Matched on game_id only: a postponed game keeps its id but
    the refresh moves it to a new date. Raises if a played game has no chance, or its teams differ."""
    g = played.merge(chances.rename(columns={"date": "date_sim", "home": "home_sim", "away": "away_sim"}),
                     on="game_id", how="left", validate="one_to_one")
    if g["p_forecast"].isna().any():
        raise ValueError(f"{entry}: {int(g['p_forecast'].isna().sum())} played games have no forecast chance")
    if not ((g["home"] == g["home_sim"]) & (g["away"] == g["away_sim"])).all():
        raise ValueError(f"{entry}: a played game's teams differ from the simulated game with the same id")
    return g.drop(columns=["date_sim", "home_sim", "away_sim"])


def add_baselines(games, record, h0, ot0):
    """Pace and home ice. Pace: log5 of the two points percentages, then home ice added on the log-odds scale
    (logit p = logit log5 + logit h0). Both baselines give a loss past regulation the league chance ot0, split so
    the expected points of a game add to 2 + ot0 like the game model's."""
    g = games.copy()
    pct = (record["points"] / (2 * record["gp"]).where(record["gp"] > 0)).fillna(0.5).clip(*PACE_CLIP)
    a, b = g["home"].map(pct).fillna(0.5).to_numpy(), g["away"].map(pct).fillna(0.5).to_numpy()
    l5 = a * (1 - b) / (a * (1 - b) + b * (1 - a))
    logit = np.log(l5 / (1 - l5)) + np.log(h0 / (1 - h0))
    g["p_pace"] = 1 / (1 + np.exp(-logit))
    g["p_home_ice"] = h0
    for m in ["pace", "home_ice"]:
        p = g[f"p_{m}"].to_numpy()
        g[f"xh_{m}"] = 2 * p + ot0 * (1 - p)
        g[f"xa_{m}"] = 2 * (1 - p) + ot0 * p
    return g


# ---------------------------------------------------------------------------
# 3. Scores and bootstrap intervals
# ---------------------------------------------------------------------------
def game_scores(p, y):
    """Per game: log loss, Brier score, and 1 if the favorite won (0.5 for a 50/50 call)."""
    q = np.clip(p, CLIP, 1 - CLIP)
    ll = -(y * np.log(q) + (1 - y) * np.log(1 - q))
    br = (p - y) ** 2
    hit = np.where(p == 0.5, 0.5, ((p > 0.5) == (y == 1)).astype(float))
    return {"log_loss": ll, "brier": br, "hit_rate": hit}


def team_gaps(home_idx, away_idx, real_h, real_a, xh, xa, n_teams):
    """Each team's real points minus expected points over the graded games."""
    return np.bincount(home_idx, real_h - xh, n_teams) + np.bincount(away_idx, real_a - xa, n_teams)


def score_entry(g, methods, n_boot=N_BOOT, seed=SEED, interval=INTERVAL):
    """Every metric for every method on one entry's graded games, with bootstrap intervals over games and the
    paired difference to the forecast (same resamples). g needs home_won, home_pts, away_pts and each method's
    p_, xh_, xa_ columns."""
    y = g["home_won"].to_numpy()
    teams = np.array(sorted(set(g["home"]) | set(g["away"])))
    hi_, ai_ = np.searchsorted(teams, g["home"].to_numpy()), np.searchsorted(teams, g["away"].to_numpy())
    rh, ra = g["home_pts"].to_numpy(float), g["away_pts"].to_numpy(float)
    n = len(g)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    counts = np.stack([np.bincount(i, minlength=n) for i in idx]).astype(float)       # n_boot x n games
    # the team metric resamples teams, not games: summing a game resample per team counts some games twice and
    # inflates every team's gap, so the interval would sit above the estimate
    t_idx = np.random.default_rng(seed + 1).integers(0, len(teams), size=(n_boot, len(teams)))
    per = {m: game_scores(g[f"p_{m}"].to_numpy(), y) for m in methods if f"p_{m}" in g}
    q = [(1 - interval) / 2, 1 - (1 - interval) / 2]
    rows, boot = [], {}
    for m in methods:
        for k in ["log_loss", "brier", "hit_rate"]:
            if m not in per:
                continue
            boot[(m, k)] = (per[m][k].mean(), counts @ per[m][k] / n)
        gap = team_gaps(hi_, ai_, rh, ra, g[f"xh_{m}"].to_numpy(), g[f"xa_{m}"].to_numpy(), len(teams))
        boot[(m, "team_points_rmse")] = (float(np.sqrt(np.mean(gap ** 2))), np.sqrt(np.mean(gap[t_idx] ** 2, axis=1)))
    for (m, k), (v, b) in boot.items():
        lo, hi = np.quantile(b, q)
        if m != "forecast" and ("forecast", k) in boot:
            v0, b0 = boot[("forecast", k)]
            d, (d_lo, d_hi) = v - v0, np.quantile(b - b0, q)
        else:
            d = d_lo = d_hi = np.nan
        rows.append({"method": m, "metric": k, "value": v, "lo": lo, "hi": hi, "n_games": n, "n_teams": len(teams),
                     "diff": d, "diff_lo": d_lo, "diff_hi": d_hi})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4. Everything: every entry against the newest results
# ---------------------------------------------------------------------------
def team_rate_games(games, entry_dir, record, ot0):
    """For an entry without an update cache (the backfilled 2026-11-09): team points only. Expected points per game
    = the entry's projected points left / games left; pace = points so far / games so far; home ice = (2 + ot0) / 2."""
    t = pd.read_csv(Path(entry_dir) / "teams.csv", **R.EXACT).set_index("team")
    rate = (t["points"] - t["real_points"]) / (SE.GAMES_PER_TEAM - t["real_gp"])
    pace = (record["points"] / record["gp"]).reindex(t.index)
    g = games.copy()
    for m, r in [("forecast", rate), ("pace", pace)]:
        g[f"xh_{m}"], g[f"xa_{m}"] = g["home"].map(r).to_numpy(), g["away"].map(r).to_numpy()
    g["xh_home_ice"] = g["xa_home_ice"] = (2 + ot0) / 2
    return g


def grade(root, n_boot=N_BOOT, seed=SEED, verbose=True):
    """
    Grade every forecast log entry on the games after it, using the newest entry's real results.
    Returns {"summary": public table (public_grading.COLUMNS), "meta": public meta, "games": private per-game table}.
    """
    root = Path(root)
    log, bundle_dir = root / "data" / "forecast_log", root / "data" / "simulator_2026-27"
    entries = sorted(d.name for d in log.iterdir() if d.is_dir() and (d / "metadata.json").exists())
    newest = entries[-1]
    through = json.loads((log / newest / "metadata.json").read_text())["evidence_through"]
    results = load_results(log / newest)
    B = SE.load_bundle(bundle_dir, root / "data" / "trades_2026-27.csv")
    h0, ot0 = home_ice(B["game"])
    summaries, per_game = [], []
    for e in entries:
        m = json.loads((log / e / "metadata.json").read_text())
        start = m["start"]
        played = results[(results["date"] >= start) & (results["date"] <= through)]
        rec = record_before(results, start)
        cache = bundle_dir / "updated" / e
        if len(played) == 0:
            summaries.append(pd.DataFrame([{"entry": e, "method": "forecast", "metric": k, "value": np.nan, "lo": np.nan,
                                            "hi": np.nan, "n_games": 0, "n_teams": 0, "diff": np.nan, "diff_lo": np.nan,
                                            "diff_hi": np.nan} for k in METRIC_LABELS]))
            if verbose:
                print(f"{e}: no games played since; graded as 0 games")
            continue
        if cache.exists():
            ch, _ = entry_chances(B, bundle_dir, cache, log / e)
            g = match_games(played, ch, e)
            g = add_baselines(g, rec, h0, ot0)
            methods = ["forecast", "preseason", "pace", "home_ice"]
            kind = "rebuilt from the update cache"
        else:
            g = team_rate_games(played, log / e, rec, ot0)
            methods = ["forecast", "pace", "home_ice"]
            kind = "team points only (no update cache; backfilled entry)"
        s = score_entry(g, methods, n_boot, seed)
        s.insert(0, "entry", e)
        summaries.append(s)
        per_game.append(g.assign(entry=e))
        if verbose:
            print(f"{e}: {len(g)} games, {kind}")
    summary = pd.concat(summaries, ignore_index=True)[["entry", "method", "metric", "value", "lo", "hi", "n_games",
                                                       "n_teams", "diff", "diff_lo", "diff_hi"]]
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    meta = {"results_through": through, "created": datetime.now().strftime("%Y-%m-%d"), "entries": entries,
            "n_boot": n_boot, "interval": INTERVAL, "seed": seed, "labels": LABELS, "metric_labels": METRIC_LABELS,
            "lower_is_better": LOWER_IS_BETTER,
            "notes": ["Real results from the NHL, through results_through.",
                      "Home win includes overtime and shootout wins.",
                      "Intervals: bootstrap, 2,000 resamples, 95%: over games for per-game scores, over teams for team points. diff = method minus forecast, paired.",
                      "The 2026-11-09 entry (backfilled, no update cache) is graded on team points only.",
                      "Pace and home ice give a loss past regulation the game model's league chance."],
            "git_commit": commit}
    return {"summary": summary, "meta": meta, "games": pd.concat(per_game, ignore_index=True) if per_game else None}


def save_games(out, root):
    """The private per-game table (every method's chances and expected points) to data/grading/<results through>/
    games.csv. Refuses to overwrite. data/grading/ is gitignored."""
    d = Path(root) / "data" / "grading" / out["meta"]["results_through"]
    if (d / "games.csv").exists():
        raise FileExistsError(f"{d / 'games.csv'} already exists; never overwritten")
    d.mkdir(parents=True, exist_ok=True)
    out["games"].to_csv(d / "games.csv", index=False)
    return d / "games.csv"


def calibration(games, entry, bins=(0, 0.4, 0.5, 0.6, 1.0)):
    """For one entry: games grouped by the forecast's home win chance, with the average chance and the real home win
    share in each group (a calibrated forecast has the two close)."""
    g = games[games["entry"] == entry]
    cut = pd.cut(g["p_forecast"], list(bins), include_lowest=True)
    return (g.groupby(cut, observed=True)
             .agg(games=("home_won", "size"), forecast_chance=("p_forecast", "mean"), home_won=("home_won", "mean"))
             .reset_index().rename(columns={"p_forecast": "chance group"}))
