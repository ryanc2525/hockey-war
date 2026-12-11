"""
Notebook 39 (RESEARCH ONLY, exploratory, not a final study): young players whose results disagree with their
draft pedigree. Nothing else in the project imports this file. It only reads data/ and writes nothing.

Three parts (the plan is written out, before any result, in notebook 39's section 0):
  1. Prediction: how well can year 2 be predicted from a rookie season? Which rookie signals repeat? Can a
     breakout (year 2 well above notebook 18's projection) be flagged in advance?
  2. The sophomore slump: is year 2 worse than notebook 18's projection (which already includes regression to
     the mean)? By draft tier.
  3. Anchoring: does draft position predict next season's ice time more than it predicts next season's
     performance, given current performance?

Reused, read-only: bayes_talent (notebook 18's walk-forward predictions, rebuilt and checked), forecast (notebook
15's projection), development (the miss-size fit), edge_data (draft details), nhle (profiles).

Conventions: season = start year (2025 = 2025-26). GAR/60 = goals above replacement per 60 minutes (WAR/60 x 6).
Draft: log_pick = log(overall pick), 0 for undrafted, with an undrafted flag (notebook 18's coding).
"""
from pathlib import Path
import json

import numpy as np
import pandas as pd
from scipy.stats import norm

from forecast import project, aging_curve, GOALS_PER_WIN
from development import luck_fit, expected_sd, AGING, SK_WEIGHTS, SK_REG

# ---------------------------------------------------------------------------
# Settings (all fixed in notebook 39's pre-registered plan)
# ---------------------------------------------------------------------------
LAST_SEASON = 2025                                   # last complete season (2025-26)
ROOKIE_GP = {2012: 24, 2019: 34, 2020: 28}           # 40 games, prorated for short seasons
REGULAR_GP = {2012: 12, 2019: 17, 2020: 14}          # 20 games, prorated (part 3)
MAX_ROOKIE_AGE = 25                                  # age on Feb 1 of the rookie season
MAX_PRIOR_GP_SENS = 25                               # sensitivity: at most 25 NHL games before the rookie season
MIN_TOI = 300                                        # minutes for a scored season (notebook 18)
BREAKOUT_Z = 1.2816                                  # top of the model's 80% range
FLAG_P = 0.20                                        # flag threshold: twice the expected 10% base rate
N_BOOT = 2000
TIERS = ["top 10", "11 to end of round 1", "rounds 2-3", "rounds 4+", "undrafted"]
VET_AGES = (26, 30)                                  # comparison group in the signals table


def rookie_min_gp(season):
    return ROOKIE_GP.get(int(season), 40)


def regular_min_gp(season):
    return REGULAR_GP.get(int(season), 20)


def draft_tier(overall, rnd):
    """Draft tier from overall pick and round (NaN pick = undrafted)."""
    if pd.isna(overall):
        return "undrafted"
    if overall <= 10:
        return "top 10"
    if rnd == 1:
        return "11 to end of round 1"
    if rnd in (2, 3):
        return "rounds 2-3"
    return "rounds 4+"


# ---------------------------------------------------------------------------
# 1. Tables
# ---------------------------------------------------------------------------
def nhl_seasons(careers, last_season=LAST_SEASON):
    """NHL regular-season GP, G, A, P per skater-season, from the NHL profiles' career rows."""
    c = careers[(careers["league"] == "NHL") & (careers["group"] != "G") & (careers["season"] <= last_season)]
    return c.groupby(["playerId", "season"], as_index=False)[["gp", "goals", "assists", "points"]].sum()


def rookie_table(careers, bios, max_age=MAX_ROOKIE_AGE, last_season=LAST_SEASON):
    """
    One row per skater: his rookie season = first NHL season with 40+ games (prorated), if he was max_age or
    younger on Feb 1 of that season. Columns: playerId, rookie_season, prior_gp (NHL games before it),
    rookie_age, draft_overall, draft_round, undrafted, log_pick, tier.
    """
    n = nhl_seasons(careers, last_season).sort_values(["playerId", "season"])
    n["prior_gp"] = n.groupby("playerId")["gp"].cumsum() - n["gp"]
    n["full"] = n["gp"] >= n["season"].map(rookie_min_gp)
    first = n[n["full"]].groupby("playerId").head(1)[["playerId", "season", "prior_gp"]]
    first = first.rename(columns={"season": "rookie_season"})
    b = bios[["playerId", "birth_date", "draft_overall", "draft_round"]].copy()
    r = first.merge(b, on="playerId", how="left")
    birth = pd.to_datetime(r["birth_date"], errors="coerce")
    after_feb1 = (birth.dt.month > 2) | ((birth.dt.month == 2) & (birth.dt.day > 1))
    r["rookie_age"] = r["rookie_season"] + 1 - birth.dt.year - after_feb1.astype(int)
    r = r[r["rookie_age"] <= max_age].copy()
    r["undrafted"] = r["draft_overall"].isna().astype(float)
    r["log_pick"] = np.log(r["draft_overall"].fillna(1.0))
    r["tier"] = [draft_tier(o, k) for o, k in zip(r["draft_overall"], r["draft_round"])]
    return r.drop(columns="birth_date").reset_index(drop=True)


def moneypuck_features(mp):
    """
    Per skater-season, from MoneyPuck season files (used in aggregates only, never printed per player):
    shots_60, ixg_60, sh_pct, fin_60 ((goals - xG) per 60, all situations), oish_pct and oifin_60 (on-ice
    goals for minus on-ice xG for, per 60, at 5-on-5).
    """
    cols = ["icetime", "I_F_goals", "I_F_xGoals", "I_F_shotsOnGoal", "OnIce_F_goals", "OnIce_F_xGoals",
            "OnIce_F_shotsOnGoal"]
    a = mp[mp["situation"] == "all"].groupby(["playerId", "season"])[cols].sum()
    e = mp[mp["situation"] == "5on5"].groupby(["playerId", "season"])[cols].sum()
    out = pd.DataFrame(index=a.index)
    m_all = a["icetime"] / 60
    out["shots_60"] = a["I_F_shotsOnGoal"] / m_all * 60
    out["ixg_60"] = a["I_F_xGoals"] / m_all * 60
    out["sh_pct"] = a["I_F_goals"] / a["I_F_shotsOnGoal"].replace(0, np.nan)
    out["fin_60"] = (a["I_F_goals"] - a["I_F_xGoals"]) / m_all * 60
    e = e.reindex(a.index)
    m_ev = e["icetime"] / 60
    out["oish_pct"] = e["OnIce_F_goals"] / e["OnIce_F_shotsOnGoal"].replace(0, np.nan)
    out["oifin_60"] = (e["OnIce_F_goals"] - e["OnIce_F_xGoals"]) / m_ev.replace(0, np.nan) * 60
    return out.replace([np.inf, -np.inf], np.nan).reset_index()


def season_table(war, careers, mp_feat, bios):
    """
    One row per skater-season (2008-09 to 2025-26): playerId, season, name, team, group, gp, toi, gar, gar_60,
    toi_gp, points, points_60 (NHL points / minutes), age, and the MoneyPuck features.
    """
    w = war.rename(columns={"all_toi": "toi", "pos_group": "group", "games_played": "gp"})
    w = w[["playerId", "season", "name", "team", "group", "gp", "toi", "gar"]].copy()
    w["gar_60"] = w["gar"] / w["toi"] * 60
    w["toi_gp"] = w["toi"] / w["gp"]
    pts = nhl_seasons(careers)[["playerId", "season", "points"]]
    w = w.merge(pts, on=["playerId", "season"], how="left")
    w["points_60"] = w["points"] / w["toi"] * 60
    birth = pd.to_datetime(w["playerId"].map(bios.set_index("playerId")["birth_date"]), errors="coerce")
    after_feb1 = (birth.dt.month > 2) | ((birth.dt.month == 2) & (birth.dt.day > 1))
    w["age"] = w["season"] + 1 - birth.dt.year - after_feb1.astype(float)
    return w.merge(mp_feat, on=["playerId", "season"], how="left")


# ---------------------------------------------------------------------------
# 2. Bootstrap helpers (resample players, all of a player's rows together)
# ---------------------------------------------------------------------------
def player_index(ids):
    """List of row-index arrays, one per player."""
    ids = np.asarray(ids)
    order = np.argsort(ids, kind="stable")
    uniq, start = np.unique(ids[order], return_index=True)
    return np.split(order, start[1:])


def boot_stat(df, fn, n_boot=N_BOOT, seed=0, id_col="playerId"):
    """
    Bootstrap by player. fn(frame) -> float or 1-D array. Returns (point, lo, hi) arrays (2.5th and 97.5th
    percentiles). Resamples that make fn fail or return NaN are dropped (count in the 4th output).
    """
    groups = player_index(df[id_col].to_numpy())
    point = np.atleast_1d(np.asarray(fn(df), dtype=float))
    rng = np.random.default_rng(seed)
    vals, failed = [], 0
    for _ in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[i] for i in pick])
        try:
            v = np.atleast_1d(np.asarray(fn(df.iloc[idx]), dtype=float))
        except (np.linalg.LinAlgError, ValueError, ZeroDivisionError):
            failed += 1
            continue
        if np.isnan(v).any():
            failed += 1
            continue
        vals.append(v)
    vals = np.array(vals)
    return point, np.percentile(vals, 2.5, axis=0), np.percentile(vals, 97.5, axis=0), failed


def wmean(x, w):
    return float(np.average(np.asarray(x, dtype=float), weights=np.asarray(w, dtype=float)))


def wrmse(actual, pred, w):
    return float(np.sqrt(np.average((np.asarray(actual) - np.asarray(pred)) ** 2, weights=np.asarray(w))))


def wls_fit(y, X, w=None):
    """Least squares (weighted if w is given). Returns coefficients."""
    X, y = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
    if w is None:
        return np.linalg.lstsq(X, y, rcond=None)[0]
    sw = np.sqrt(np.asarray(w, dtype=float))
    return np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)[0]


# ---------------------------------------------------------------------------
# 3. Part 1: prediction
# ---------------------------------------------------------------------------
def year2_rows(rookies, nb18, seasons):
    """
    Notebook 18 rows (season, playerId, group, pred, actual, toi, ...) that are a rookie's year 2: the target
    season = rookie season + 1. Adds the rookie season's GAR/60, minutes, draft fields, tier and the rookie
    season's finishing features.
    """
    r = rookies.assign(season=rookies["rookie_season"] + 1)
    y2 = nb18.merge(r, on=["playerId", "season"], how="inner")
    y1 = seasons.rename(columns={"season": "rookie_season"})
    keep = ["playerId", "rookie_season", "gar_60", "toi", "toi_gp", "points_60", "fin_60", "oifin_60"]
    y1 = y1[keep].rename(columns={c: f"y1_{c}" for c in keep[2:]})
    return y2.merge(y1, on=["playerId", "rookie_season"], how="left")


def fit_draft_only(train):
    """(b): per group, minutes-weighted least squares of year 2 GAR/60 on log_pick and undrafted."""
    models = {}
    for g, d in train.groupby("group"):
        X = np.column_stack([np.ones(len(d)), d["log_pick"], d["undrafted"]])
        models[g] = wls_fit(d["actual"], X, d["toi"])
    return models


def predict_draft_only(models, df):
    out = np.full(len(df), np.nan)
    for g, beta in models.items():
        m = (df["group"] == g).to_numpy()
        d = df[m]
        out[m] = np.column_stack([np.ones(len(d)), d["log_pick"], d["undrafted"]]) @ beta
    return out


def fit_luck(train, features):
    """(d): per group, minutes-weighted least squares of (c)'s miss on the rookie luck features (no intercept,
    missing features as 0). Returns {group: coefficients}."""
    models = {}
    for g, d in train.groupby("group"):
        X = d[features].fillna(0.0).to_numpy()
        models[g] = wls_fit(d["actual"] - d["pred"], X, d["toi"])
    return models


def predict_luck(models, df, features):
    adj = np.zeros(len(df))
    for g, beta in models.items():
        m = (df["group"] == g).to_numpy()
        adj[m] = df.loc[m, features].fillna(0.0).to_numpy() @ beta
    return df["pred"].to_numpy() + adj


def signal_pairs(seasons, rookies, min_toi=MIN_TOI, vet_ages=VET_AGES):
    """Season-to-next pairs (both seasons min_toi+ minutes): rookies (year 1 -> year 2) and veterans (aged
    vet_ages in the first season). Returns a frame with group label 'rookies' / 'veterans', playerId and
    <stat>_1, <stat>_2 for every stat in SIGNALS."""
    s = seasons[seasons["toi"] >= min_toi]
    nxt = s.assign(season=s["season"] - 1)
    p = s.merge(nxt, on=["playerId", "season"], suffixes=("_1", "_2"))
    rk = p.merge(rookies[["playerId", "rookie_season"]], left_on=["playerId", "season"],
                 right_on=["playerId", "rookie_season"], how="inner").assign(sample="rookies")
    vet = p[p["age_1"].between(*vet_ages)].assign(sample="veterans")
    return pd.concat([rk, vet], ignore_index=True)


SIGNALS = {"shots_60": "Shots on goal per 60", "ixg_60": "Expected goals per 60 (own shots)",
           "toi_gp": "Ice time per game", "points_60": "Points per 60", "gar_60": "GAR/60",
           "sh_pct": "Shooting %", "oish_pct": "On-ice shooting % (5-on-5)",
           "fin_60": "Finishing per 60 (goals - xG)"}


def signal_table(pairs, n_boot=N_BOOT, seed=1):
    """Pearson correlation season 1 -> season 2 per stat and sample, with bootstrap 95% intervals by player."""
    rows = []
    for sample, d in pairs.groupby("sample"):
        for stat, label in SIGNALS.items():
            dd = d[[f"{stat}_1", f"{stat}_2", "playerId"]].dropna()
            fn = lambda f, s=stat: np.corrcoef(f[f"{s}_1"], f[f"{s}_2"])[0, 1]
            pt, lo, hi, _ = boot_stat(dd, fn, n_boot, seed)
            rows.append({"stat": label, "sample": sample, "n": len(dd), "r": pt[0], "lo": lo[0], "hi": hi[0]})
    t = pd.DataFrame(rows)
    return t.pivot(index="stat", columns="sample", values=["n", "r", "lo", "hi"]).reindex(list(SIGNALS.values()))


def miss_sd_fit(train, pred_col="pred"):
    """Per group: miss variance = a + b / minutes (development.luck_fit) on training rows."""
    return luck_fit(train.assign(residual=train["actual"] - train[pred_col]))


def breakout_z(df, fit, pred_col="pred"):
    return (df["actual"] - df[pred_col]).to_numpy() / expected_sd(fit, df["group"], df["toi"])


def breakout_prob(df, fit_c, fit_d, pred_d):
    """P(year 2 - (c) > BREAKOUT_Z x sd_c) if year 2 ~ Normal(pred_d, sd_d)."""
    sd_c = expected_sd(fit_c, df["group"], df["toi"])
    sd_d = expected_sd(fit_d, df["group"], df["toi"])
    shift = np.asarray(pred_d) - df["pred"].to_numpy()
    return 1 - norm.cdf((BREAKOUT_Z * sd_c - shift) / sd_d)


def auc(y, p):
    """Area under the ROC curve (rank formula; ties get average ranks)."""
    y, p = np.asarray(y, dtype=bool), np.asarray(p, dtype=float)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return np.nan
    ranks = pd.Series(p).rank().to_numpy()
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def average_precision(y, p):
    y, p = np.asarray(y, dtype=bool), np.asarray(p, dtype=float)
    if y.sum() == 0:
        return np.nan
    order = np.argsort(-p, kind="stable")
    hits = y[order]
    prec = np.cumsum(hits) / np.arange(1, len(hits) + 1)
    return float(prec[hits].mean())


def flag_metrics(y, p, threshold=FLAG_P):
    """Base rate, AUC, average precision, precision and recall at threshold, Brier skill vs the base rate."""
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    base = y.mean()
    flag = p >= threshold
    prec = y[flag].mean() if flag.any() else np.nan
    rec = (flag & (y == 1)).sum() / y.sum() if y.sum() else np.nan
    brier = np.mean((p - y) ** 2)
    brier_ref = np.mean((base - y) ** 2)
    return {"base_rate": base, "auc": auc(y, p), "avg_precision": average_precision(y, p), "n_flagged": int(flag.sum()),
            "precision": prec, "recall": rec, "brier": brier, "brier_skill": 1 - brier / brier_ref}


def calibration_table(y, p, bins=5):
    d = pd.DataFrame({"y": np.asarray(y, dtype=float), "p": np.asarray(p, dtype=float)})
    d["bin"] = pd.qcut(d["p"].rank(method="first"), bins, labels=[f"Q{i + 1}" for i in range(bins)])
    return d.groupby("bin", observed=True).agg(n=("y", "size"), mean_predicted=("p", "mean"), observed=("y", "mean"))


# ---------------------------------------------------------------------------
# 4. Part 2: the sophomore slump
# ---------------------------------------------------------------------------
def slump_table(df, comparison, n_boot=N_BOOT, seed=2):
    """
    Minutes-weighted mean miss (actual - pred) for sophomores (df) by tier and overall, each with a bootstrap 95%
    interval by player, and the difference vs the comparison rows (other players 25 or under, same seasons).
    """
    rows = []
    both = pd.concat([df.assign(_soph=1.0), comparison.assign(_soph=0.0)], ignore_index=True)
    both["miss"] = both["actual"] - both["pred"]

    def diff(f):
        s, c = f[f["_soph"] == 1], f[f["_soph"] == 0]
        return [wmean(s["miss"], s["toi"]), wmean(c["miss"], c["toi"]),
                wmean(s["miss"], s["toi"]) - wmean(c["miss"], c["toi"])]

    for tier in ["all"] + TIERS:
        f = both if tier == "all" else both[both["tier"] == tier]
        n_s = int((f["_soph"] == 1).sum())
        if n_s < 5:
            rows.append({"tier": tier, "n_sophomores": n_s})
            continue
        pt, lo, hi, _ = boot_stat(f, diff, n_boot, seed)
        rows.append({"tier": tier, "n_sophomores": n_s, "n_comparison": int((f["_soph"] == 0).sum()),
                     "sophomore_miss": pt[0], "lo": lo[0], "hi": hi[0], "comparison_miss": pt[1],
                     "difference": pt[2], "diff_lo": lo[2], "diff_hi": hi[2]})
    return pd.DataFrame(rows)


def dropouts(rookies, seasons, min_toi=MIN_TOI, last_season=LAST_SEASON):
    """Share of rookies (rookie season <= last_season - 1) with under min_toi minutes in year 2, by tier."""
    r = rookies[rookies["rookie_season"] <= last_season - 1]
    y2 = seasons[["playerId", "season", "toi"]].rename(columns={"season": "y2", "toi": "y2_toi"})
    d = r.assign(y2=r["rookie_season"] + 1).merge(y2, on=["playerId", "y2"], how="left")
    d["below"] = d["y2_toi"].fillna(0) < min_toi
    d["absent"] = d["y2_toi"].isna()
    t = d.groupby("tier").agg(rookies=("below", "size"), below_300=("below", "mean"), not_in_nhl=("absent", "mean"))
    t.loc["all"] = [len(d), d["below"].mean(), d["absent"].mean()]
    return t.reindex(TIERS + ["all"])


# ---------------------------------------------------------------------------
# 5. Part 3: anchoring
# ---------------------------------------------------------------------------
def nb15_talent(skaters, bios, outcome_seasons):
    """
    Notebook 15's walk-forward projection (GAR/60) for each outcome season t, built from seasons t-3..t-1 only,
    aging curve fit without season t (as forecast.backtest does). No draft input. Rows: playerId, season = t - 1
    (the current season it summarizes), nb15_gar_60.
    """
    out = []
    for t in outcome_seasons:
        curve = aging_curve(skaters, bios, exclude_season=t, center=True)[1]
        p = project(skaters, bios, t, SK_WEIGHTS, SK_REG, AGING, curve)
        out.append(pd.DataFrame({"playerId": p.index, "season": t - 1,
                                 "nb15_gar_60": p["proj_war_60"].to_numpy() * GOALS_PER_WIN}))
    return pd.concat(out, ignore_index=True)


def anchoring_rows(rookies, seasons, last_season=LAST_SEASON):
    """
    Player-seasons in years 1-3 (rookie season = year 1), current season 20+ games (prorated), current season
    <= last_season - 1. Adds next season's gp, toi_gp, gar_60, points_60 and plays_next (20+ games next season).
    """
    r = rookies[rookies["rookie_season"] <= last_season - 1]
    rows = pd.concat([r.assign(season=r["rookie_season"] + k, year=k + 1) for k in range(3)], ignore_index=True)
    rows = rows[rows["season"] <= last_season - 1]
    cur = seasons.drop(columns=["name"])
    rows = rows.merge(cur, on=["playerId", "season"], how="inner")
    rows = rows[rows["gp"] >= rows["season"].map(regular_min_gp)]
    nxt = seasons[["playerId", "season", "gp", "toi", "toi_gp", "gar_60", "points_60"]].copy()
    nxt["season"] -= 1
    rows = rows.merge(nxt, on=["playerId", "season"], how="left", suffixes=("", "_next"))
    rows["plays_next"] = (rows["gp_next"].fillna(0) >= (rows["season"] + 1).map(regular_min_gp)).astype(float)
    rows["D"] = (rows["group"] == "D").astype(float)
    return rows.reset_index(drop=True)


def team_depth(seasons):
    """Team's same-position GAR in a season, minus the player's own (final team, as in the WAR table)."""
    tot = seasons.groupby(["team", "season", "group"])["gar"].transform("sum")
    return seasons[["playerId", "season"]].assign(team_depth=(tot - seasons["gar"]).to_numpy())


def standardize_within(y, group):
    y = pd.Series(np.asarray(y, dtype=float))
    g = pd.Series(np.asarray(group))
    return ((y - y.groupby(g).transform("mean")) / y.groupby(g).transform("std")).to_numpy()


def design(df, perf_col, draft="log_pick", extra=()):
    """Inputs for part 3: constant, performance, draft, age, D, year dummies, season dummies, extras.
    Returns (X, names)."""
    cols = {"const": np.ones(len(df)), "perf": df[perf_col].to_numpy(dtype=float)}
    if draft == "log_pick":
        cols["log_pick"] = df["log_pick"].to_numpy(dtype=float)
        cols["undrafted"] = df["undrafted"].to_numpy(dtype=float)
    else:                                                      # tiers, reference "rounds 4+"
        for t in TIERS:
            if t != "rounds 4+":
                cols[f"tier: {t}"] = (df["tier"] == t).to_numpy(dtype=float)
    cols["age"] = df["age"].to_numpy(dtype=float)
    cols["D"] = df["D"].to_numpy(dtype=float)
    for k in (2, 3):
        cols[f"year {k}"] = (df["year"] == k).to_numpy(dtype=float)
    seasons = sorted(df["season"].unique())
    for s in seasons[1:]:
        cols[f"season {s}"] = (df["season"] == s).to_numpy(dtype=float)
    for e in extra:
        cols[e] = df[e].to_numpy(dtype=float)
    return np.column_stack(list(cols.values())), list(cols.keys())


def anchoring_fit(df, perf_col, outcomes, draft="log_pick", extra=(), standardize=True):
    """
    One least squares model per outcome, the same inputs. Returns {outcome: Series of coefficients}.
    Outcomes are standardized within F/D (z units) when standardize=True.
    """
    X, names = design(df, perf_col, draft, extra)
    out = {}
    for o in outcomes:
        y = standardize_within(df[o], df["group"]) if standardize else df[o].to_numpy(dtype=float)
        out[o] = pd.Series(wls_fit(y, X), index=names)
    return out


def anchoring_compare(df, perf_col, toi_col="toi_gp_next", perf_next_col="gar_60_next", extra=(), n_boot=N_BOOT,
                      seed=3):
    """
    (A) log_pick coefficients in the ice time model and the performance model, and their difference;
    (B) exchange rates log_pick / perf in each model, and their difference. Bootstrap by player, both models
    refit together. Returns a DataFrame (point, lo, hi) and the bootstrap failure count.
    """
    def stats(f):
        c = anchoring_fit(f, perf_col, [toi_col, perf_next_col], extra=extra)
        bt, bp = c[toi_col], c[perf_next_col]
        return [bt["log_pick"], bp["log_pick"], bt["log_pick"] - bp["log_pick"],
                bt["perf"], bp["perf"],
                bt["log_pick"] / bt["perf"], bp["log_pick"] / bp["perf"],
                bt["log_pick"] / bt["perf"] - bp["log_pick"] / bp["perf"],
                bt["undrafted"], bp["undrafted"]]

    names = ["A: log_pick, ice time model", "A: log_pick, performance model", "A: difference (ice time - performance)",
             "current performance, ice time model", "current performance, performance model",
             "B: exchange rate, ice time model", "B: exchange rate, performance model",
             "B: difference (ice time - performance)", "undrafted, ice time model", "undrafted, performance model"]
    pt, lo, hi, failed = boot_stat(df, stats, n_boot, seed)
    return pd.DataFrame({"estimate": pt, "lo": lo, "hi": hi}, index=names), failed


def tier_compare(df, perf_col, toi_col="toi_gp_next", perf_next_col="gar_60_next", n_boot=N_BOOT, seed=4):
    """Sensitivity 3: tier coefficients (vs rounds 4+) in both models, and the difference, with intervals."""
    tiers = [t for t in TIERS if t != "rounds 4+"]

    def stats(f):
        c = anchoring_fit(f, perf_col, [toi_col, perf_next_col], draft="tiers")
        bt, bp = c[toi_col], c[perf_next_col]
        return ([bt[f"tier: {t}"] for t in tiers] + [bp[f"tier: {t}"] for t in tiers]
                + [bt[f"tier: {t}"] - bp[f"tier: {t}"] for t in tiers])

    pt, lo, hi, failed = boot_stat(df, stats, n_boot, seed)
    k = len(tiers)
    rows = []
    for i, t in enumerate(tiers):
        rows.append({"tier (vs rounds 4+)": t, "ice time": pt[i], "it_lo": lo[i], "it_hi": hi[i],
                     "performance": pt[k + i], "pf_lo": lo[k + i], "pf_hi": hi[k + i],
                     "difference": pt[2 * k + i], "d_lo": lo[2 * k + i], "d_hi": hi[2 * k + i]})
    return pd.DataFrame(rows), failed


def survival_fit(df, perf_col, n_boot=N_BOOT, seed=5):
    """Sensitivity 5: linear probability model of plays_next (not standardized). log_pick, undrafted, perf, B."""
    def stats(f):
        c = anchoring_fit(f, perf_col, ["plays_next"], standardize=False)["plays_next"]
        return [c["log_pick"], c["undrafted"], c["perf"], c["log_pick"] / c["perf"]]

    pt, lo, hi, failed = boot_stat(df, stats, n_boot, seed)
    names = ["log_pick", "undrafted", "current performance", "exchange rate (log_pick / performance)"]
    return pd.DataFrame({"estimate": pt, "lo": lo, "hi": hi}, index=names), failed


# ---------------------------------------------------------------------------
# 6. Illustrations (NHL-sourced lines)
# ---------------------------------------------------------------------------
def _clock_to_minutes(s):
    if not isinstance(s, str) or ":" not in s:
        return np.nan
    m, sec = s.split(":")
    return int(m) + int(sec) / 60


def nhl_line(profile_path, real_games=None, player_id=None, through_season=LAST_SEASON):
    """
    Year-by-year NHL regular-season line from a saved NHL profile (GP, G, A, P, TOI per game), seasons up to
    through_season; plus the 2026-27 season so far from the NHL boxscores (real_games) if given.
    """
    d = json.loads(Path(profile_path).read_text())
    rows = []
    for s in d.get("seasonTotals", []):
        if s.get("leagueAbbrev") != "NHL" or s.get("gameTypeId") != 2:
            continue
        season = int(str(s["season"])[:4])
        if season > through_season:
            continue
        rows.append({"season": season, "GP": s.get("gamesPlayed"), "G": s.get("goals"), "A": s.get("assists"),
                     "P": s.get("points"), "TOI/GP": _clock_to_minutes(s.get("avgToi")), "source": "NHL profile"})
    t = pd.DataFrame(rows).groupby("season", as_index=False).agg(
        GP=("GP", "sum"), G=("G", "sum"), A=("A", "sum"), P=("P", "sum"), **{"TOI/GP": ("TOI/GP", "mean")},
        source=("source", "first")) if rows else pd.DataFrame()
    if real_games is not None and player_id is not None:
        g = real_games[real_games["playerId"] == player_id]
        if len(g):
            t = pd.concat([t, pd.DataFrame([{"season": through_season + 1, "GP": len(g), "G": int(g["goals"].sum()),
                                             "A": int(g["assists"].sum()),
                                             "P": int(g["goals"].sum() + g["assists"].sum()),
                                             "TOI/GP": g["toi"].mean(),
                                             "source": f"NHL boxscores through {g['date'].max()}"}])],
                          ignore_index=True)
    return t
