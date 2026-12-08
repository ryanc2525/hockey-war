"""
Notebook 33 (RESEARCH ONLY: nothing else in the project imports this file): a Bayesian hierarchical model of
skater true talent, compared with notebook 15 (the 3-season blend) and notebook 18 (the player-specific prior).

The question. Notebook 15 pulls every skater toward his position's average by a fixed amount (1,500 minutes of
"average player"), and notebook 18 pulls him toward his own expected level (pre-NHL scoring, draft pick, age,
experience). Both amounts were picked by trying settings on a backtest. A Bayesian hierarchical model estimates
how much to pull from the data itself, gives every prediction a full uncertainty range, and treats aging and
season-to-season noise in one model. Does that predict next season better?

Everything here is scored exactly like notebook 18 (cell 10): the same target seasons, the same players
(300+ minutes in the target season and a season the year before), the same error (minutes-weighted RMSE of
GAR/60). WAR/60 is GAR/60 divided by 6 (goals per win), so the ranking is the same on either scale.

The model, for one target season T, fit on the three seasons before it (the same window notebook 15 uses):

    y[i, s] = theta[i] + aging_g(age[i, s]) + season[s] + noise,   noise sd = sqrt(a_g + b_g / minutes[i, s])

    y        a skater's GAR/60 in one season
    theta    his true talent (at age 27), one per player
    aging_g  a quadratic in (age - 27) per position group (F, D): population-level
    season   a small league-wide shift per season (they sum to zero)
    noise    shrinks as his minutes grow (b_g / minutes: sampling luck) but never below a_g (real year-to-year
             change), the shape notebook 17 found

Talent is pulled toward a group level (partial pooling). Two variants:

    "regression" (main):  theta[i] ~ Normal(mu_g + X[i] . beta_g + Mundlak terms, sigma_g)
        X = the same player information notebook 18's prior uses: pre-NHL NHLe points per game, log draft
        pick, an undrafted flag, NHL experience (development.PRIOR_INPUTS). Age is not in X: the aging term
        carries it.
    "pooling":            theta[i] ~ Normal(mu_g + Mundlak terms, sigma_g)

The "Mundlak terms" (the player's average age, and average squared age, over his seasons in the window) keep
the aging curve honest: without them, the model would learn aging from the fact that older players in the
league are better on average (the weak ones already retired), not from how the same player changes as he ages.

Prediction for season T: theta[i] + aging_g(age at T), with season T's shift set to 0 (the average).
80% range: the 10th and 90th percentile of a simulated season at the player's actual minutes in T.
"""
from pathlib import Path
import time
import warnings

import numpy as np
import pandas as pd

from forecast import history_table, backtest, add_age, GOALS_PER_WIN
from edge_data import build_bio_table
from nhle import load_profiles
from development import (training_nhle, best_nhle, skater_features, fit_prior, apply_prior, eligible, candidates,
                         fit_rows, TARGETS, AGING, SK_WEIGHTS, SK_REG, PRIOR_INPUTS, EXP_CAP)

TRAIN_END = 2017
TRAIN = [t for t in TARGETS if t <= TRAIN_END]      # 2009-11, 2013-17 (2012 is a short season)
TEST = [t for t in TARGETS if t > TRAIN_END]        # 2018, 2021-25 (2019, 2020 short)
MIN_TARGET_TOI = 300                                # who is scored (notebook 18)
MIN_FIT_TOI = 0                                     # fit rows: every season with ice time (> 0 minutes;
                                                    # the noise term makes tiny seasons count for little)
CENTER_AGE = 27
AGE_LO, AGE_HI = 20, 37                             # ages outside this range use the edge value (forecast.py)
NHLE_RULE = "last2"                                 # notebook 18's pre-NHL summary
PRIOR_WEIGHT = 1500                                 # notebook 18's chosen prior weight (version a)
GROUPS = ["F", "D"]
X_INPUTS = ["nhle_ppg", "log_pick", "undrafted", "experience"]   # PRIOR_INPUTS without age

# Expected baselines (notebook 18 cell 10, test seasons): asserted before any comparison
NB15_TEST_RMSE = 0.27318
NB18_TEST_RMSE = 0.26653
BASELINE_TOL = 1e-4

# Prior scales. "width" multiplies the scales of the talent spread, the X coefficients and the aging terms,
# so width 0.33 is a narrow (more skeptical) prior and width 3 a wide (more permissive) one.
PRIOR = {"mu_sd": 0.5, "sigma_sd": 0.5, "beta_sd": 0.2, "age1_sd": 0.05, "age2_sd": 0.01, "mund1_sd": 0.1,
         "mund2_sd": 0.01, "season_sd": 0.1, "a_sd": 0.3, "b_sd": 100.0}
WIDTH_KEYS = ["sigma_sd", "beta_sd", "age1_sd", "age2_sd"]


# ---------------------------------------------------------------------------
# 1. Inputs and notebook 18's baselines (rebuilt with the same functions)
# ---------------------------------------------------------------------------
def load_inputs(data_dir):
    """The same files notebook 18 reads. Returns a dict."""
    d = Path(data_dir)
    history = history_table(pd.read_csv(d / "war_by_season_2008_2025.csv"), pd.read_csv(d / "goalie_war_2008_2025.csv"))
    return {"history": history, "skaters": history[history["group"] != "G"],
            "bios": build_bio_table(d / "bio_raw", 2026), "profiles": load_profiles(d / "bio_raw"),
            "careers": pd.read_csv(d / "career_totals.csv")}


def build_features(inp, train_end=TRAIN_END):
    """Notebook 18 cells 5 and 7: NHLe factors fit through train_end only, then the prior inputs for every skater
    the projection covers (every target season, and 2026) and every skater-season used for fitting."""
    history, skaters = inp["history"], inp["skaters"]
    f_train, m_train = training_nhle(inp["careers"], train_end)
    nhle_train = best_nhle(inp["careers"], f_train, m_train, rule=NHLE_RULE)
    pairs = pd.concat([candidates(history, TARGETS + [2026]),
                       skaters[skaters["season"].isin(TARGETS)][["playerId", "season", "group"]]]
                      ).drop_duplicates(["playerId", "season"])
    return skater_features(pairs, history, inp["bios"], inp["profiles"], nhle_train)


def baselines(inp, feat):
    """
    Notebook 18 cell 10, for notebook 15's settings and notebook 18's chosen version (a, 1,500 minutes), on the
    training and test target seasons. Returns {"nb15": {"train", "test"}, "nb18": {"train", "test"}, "prior": the
    fitted prior}. Each frame: season, playerId, group, pred, actual (GAR/60), toi, age, experience.
    Note: nb18's prior is fit on the training seasons, so its training-season predictions are in-sample.
    """
    history, skaters, bios = inp["history"], inp["skaters"], inp["bios"]
    train_rows = fit_rows(history, feat, TRAIN)
    model = fit_prior(train_rows[eligible(train_rows, "a")], PRIOR_INPUTS)
    info = feat[["playerId", "season", "age", "experience"]]

    def cand(targets):
        return candidates(history, targets).merge(feat.drop(columns="group"), on=["playerId", "season"], how="left")

    def priors(c):
        el = c[eligible(c, "a")]
        return el[["playerId", "season"]].assign(prior_gar_60=apply_prior(el, model).to_numpy())

    def run(targets, pr=None, reg=None):
        b = backtest(skaters, targets, SK_WEIGHTS, SK_REG, MIN_TARGET_TOI, bios, aging=AGING, priors=pr, prior_reg=reg)
        return b.merge(info, on=["playerId", "season"], how="left")

    out = {"nb15": {}, "nb18": {}, "prior": model}
    for period, tg in [("train", TRAIN), ("test", TEST)]:
        out["nb15"][period] = run(tg)
        out["nb18"][period] = run(tg, priors(cand(tg)), PRIOR_WEIGHT)
    return out


def wrmse(actual, pred, toi):
    """Minutes-weighted root mean squared error (forecast.rmse, on arrays)."""
    return float(np.sqrt(np.average((np.asarray(actual) - np.asarray(pred)) ** 2, weights=np.asarray(toi))))


def scored(b):
    """Notebook 18's "all" error: rows with a known age (age > 0)."""
    return b[b["age"] > 0]


def check_baselines(base):
    """Assert that the rebuilt test errors are notebook 18's (0.27318 and 0.26653, to 1e-4)."""
    got15 = wrmse(*[scored(base["nb15"]["test"])[c] for c in ["actual", "pred", "toi"]])
    got18 = wrmse(*[scored(base["nb18"]["test"])[c] for c in ["actual", "pred", "toi"]])
    assert abs(got15 - NB15_TEST_RMSE) < BASELINE_TOL, got15
    assert abs(got18 - NB18_TEST_RMSE) < BASELINE_TOL, got18
    return got15, got18


# ---------------------------------------------------------------------------
# 2. The data for one target season
# ---------------------------------------------------------------------------
def target_data(inp, feat, target, min_fit_toi=MIN_FIT_TOI, season_effect="fixed"):
    """
    Everything one fit needs, for target season `target`:
      rows: one per skater-season in target-3 .. target-1 (more than min_fit_toi minutes): player index, season index,
        group, GAR/60, minutes, age (a missing birth date: CENTER_AGE, so aging cancels for him);
      players: one per skater, with his group (his latest), X inputs at the target season (standardized), his
        average age terms (Mundlak) and his age at the target season;
      target: the scored players (300+ minutes in the target, a season in target-1) with actual GAR/60 and minutes.
    season_effect:
      "fixed" (the default): each season's league level (minutes-weighted GAR/60 of every skater that season) is
        measured from the data and subtracted before fitting; the prediction adds back the window's average level.
      "free": a season shift is a model parameter instead. Within one player, age and season move together (he is
        one year older every season), so the model can't tell aging from a league-wide drift; notebook 33 shows
        what that does to the aging curve.
    """
    if season_effect not in ("fixed", "free"):
        raise ValueError(season_effect)
    sk, bios = inp["skaters"], inp["bios"]
    win = sk[sk["season"].between(target - 3, target - 1) & (sk["toi"] > min_fit_toi)]
    win = add_age(win, bios).sort_values(["playerId", "season"]).reset_index(drop=True)
    win["age_c"] = win["age"].clip(AGE_LO, AGE_HI).fillna(CENTER_AGE) - CENTER_AGE
    win["y"] = win["gar"] / win["toi"] * 60
    league = win.groupby("season").apply(lambda d: np.average(d["y"], weights=d["toi"]), include_groups=False)
    level = float(league.mean()) if season_effect == "fixed" else 0.0
    if season_effect == "fixed":
        win["y"] = win["y"] - win["season"].map(league)
    players = win.groupby("playerId").agg(group=("group", "last"), mean_age=("age_c", "mean"),
                                          mean_age2=("age_c", lambda s: float((s ** 2).mean())))
    players = players.reset_index()
    tf = feat[feat["season"] == target].drop(columns="group")
    players = players.merge(tf, on="playerId", how="left")
    age_t = add_age(players[["playerId"]].assign(season=target, group="F"), bios)["age"]
    players["age_target_c"] = age_t.clip(AGE_LO, AGE_HI).fillna(CENTER_AGE).to_numpy() - CENTER_AGE
    players["experience"] = players["experience"].fillna(0).clip(upper=EXP_CAP)
    players["undrafted"] = players["undrafted"].fillna(1.0)
    players["log_pick"] = players["log_pick"].fillna(0.0)
    # Missing NHLe: the group's minutes-weighted average (development._design's rule)
    mins = win.groupby("playerId")["toi"].sum()
    players["mins"] = players["playerId"].map(mins).to_numpy()
    for g in GROUPS:
        sel = players["group"] == g
        has = sel & players["nhle_ppg"].notna()
        fill = float(np.average(players.loc[has, "nhle_ppg"], weights=players.loc[has, "mins"])) if has.any() else 0.0
        players.loc[sel & players["nhle_ppg"].isna(), "nhle_ppg"] = fill
    X = players[X_INPUTS].astype(float)
    sd = X.std().replace(0, 1.0)
    players[[f"z_{c}" for c in X_INPUTS]] = ((X - X.mean()) / sd).to_numpy()

    pidx = pd.Series(np.arange(len(players)), index=players["playerId"])
    seasons = sorted(win["season"].unique())
    rows = pd.DataFrame({"p": win["playerId"].map(pidx).to_numpy(),
                         "s": win["season"].map({s: k for k, s in enumerate(seasons)}).to_numpy(),
                         "g": (win["group"] == "D").astype(int).to_numpy(), "y": win["y"].to_numpy(),
                         "toi": win["toi"].to_numpy(), "age_c": win["age_c"].to_numpy()})
    tgt = sk[(sk["season"] == target) & (sk["toi"] >= MIN_TARGET_TOI)
             & sk["playerId"].isin(sk.loc[sk["season"] == target - 1, "playerId"])]
    tgt = pd.DataFrame({"season": target, "playerId": tgt["playerId"].to_numpy(), "group": tgt["group"].to_numpy(),
                        "actual": (tgt["gar"] / tgt["toi"] * 60).to_numpy(), "toi": tgt["toi"].to_numpy()})
    tgt["p"] = tgt["playerId"].map(pidx).to_numpy()
    if tgt["p"].isna().any():
        raise ValueError(f"{target}: {int(tgt['p'].isna().sum())} scored players are missing from the fit window")
    players["g"] = (players["group"] == "D").astype(int)
    return {"target": target, "rows": rows, "players": players, "scored": tgt, "seasons": seasons,
            "season_effect": season_effect, "league_level": league, "level": level}


# ---------------------------------------------------------------------------
# 3. The model
# ---------------------------------------------------------------------------
def build_model(td, variant="regression", width=1.0):
    """The PyMC model for one target season (see the module docstring). variant: "regression" or "pooling"."""
    import pymc as pm
    if variant not in ("regression", "pooling"):
        raise ValueError(variant)
    P = {k: v * (width if k in WIDTH_KEYS else 1.0) for k, v in PRIOR.items()}
    r, pl = td["rows"], td["players"]
    gp = pl["g"].to_numpy()
    coords = {"group": GROUPS, "player": pl["playerId"].to_numpy(), "season": td["seasons"],
              "x": X_INPUTS, "obs": np.arange(len(r))}
    with pm.Model(coords=coords) as m:
        mu = pm.Normal("mu", 0.2 - td["level"], P["mu_sd"], dims="group")
        sigma = pm.HalfNormal("sigma", P["sigma_sd"], dims="group")
        mund1 = pm.Normal("mund1", 0.0, P["mund1_sd"], dims="group")
        mund2 = pm.Normal("mund2", 0.0, P["mund2_sd"], dims="group")
        level = mu[gp] + mund1[gp] * pl["mean_age"].to_numpy() + mund2[gp] * pl["mean_age2"].to_numpy()
        if variant == "regression":
            beta = pm.Normal("beta", 0.0, P["beta_sd"], dims=("group", "x"))
            Z = pl[[f"z_{c}" for c in X_INPUTS]].to_numpy()
            level = level + (Z * beta[gp]).sum(axis=1)
        eps = pm.Normal("eps", 0.0, 1.0, dims="player")                  # non-centered: easier for the sampler
        theta = pm.Deterministic("theta", level + sigma[gp] * eps, dims="player")
        age1 = pm.Normal("age1", 0.0, P["age1_sd"], dims="group")
        age2 = pm.Normal("age2", 0.0, P["age2_sd"], dims="group")
        sqrt_a = pm.HalfNormal("sqrt_a", P["a_sd"], dims="group")
        b = pm.HalfNormal("b", P["b_sd"], dims="group")
        g = r["g"].to_numpy()
        a_c = r["age_c"].to_numpy()
        mean = theta[r["p"].to_numpy()] + age1[g] * a_c + age2[g] * a_c ** 2
        if td["season_effect"] == "free":
            season = pm.ZeroSumNormal("season_shift", P["season_sd"], dims="season")
            mean = mean + season[r["s"].to_numpy()]
        sd = pm.math.sqrt(sqrt_a[g] ** 2 + b[g] / r["toi"].to_numpy())
        pm.Normal("y", mean, sd, observed=r["y"].to_numpy(), dims="obs")
    return m


def fit(model, method="nuts", draws=1000, tune=1000, chains=4, seed=0, advi_steps=30000):
    """
    method "nuts": the No-U-Turn sampler (exact up to Monte Carlo error; 4 chains, so R-hat can be checked).
    method "advi": a fast approximation (mean-field variational inference); draws come from the fitted
    approximation, so R-hat and divergences don't apply.
    Returns (idata, seconds).
    """
    import pymc as pm
    clock = time.time()
    with model, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if method == "nuts":
            idata = pm.sample(draws=draws, tune=tune, chains=chains, cores=chains, random_seed=seed,
                              progressbar=False, target_accept=0.9, compute_convergence_checks=False)
        elif method == "advi":
            approx = pm.fit(n=advi_steps, method="advi", random_seed=seed, progressbar=False)
            idata = approx.sample(draws * chains, random_seed=seed)
        else:
            raise ValueError(method)
    return idata, time.time() - clock


def diagnostics(idata, method="nuts"):
    """Largest R-hat, smallest bulk and tail ESS (over the population-level parameters and every theta), and the
    number of divergent transitions. ADVI: not applicable (NaN)."""
    import arviz as az
    if method != "nuts":
        return {"rhat_max": np.nan, "ess_bulk_min": np.nan, "ess_tail_min": np.nan, "divergences": np.nan}
    names = [v for v in ["mu", "sigma", "beta", "mund1", "mund2", "age1", "age2", "season_shift", "sqrt_a", "b", "theta"]
             if v in idata.posterior]
    s = az.summary(idata, var_names=names, kind="diagnostics")
    return {"rhat_max": float(s["r_hat"].max()), "ess_bulk_min": float(s["ess_bulk"].min()),
            "ess_tail_min": float(s["ess_tail"].min()),
            "divergences": int(idata.sample_stats["diverging"].sum())}


def _draws(idata, name):
    """Posterior draws as an array: (chain x draw) flattened first."""
    x = idata.posterior[name].to_numpy()
    return x.reshape(-1, *x.shape[2:])


def aging_slope(idata, td):
    """Per draw and group: the average yearly aging change (the curve's slope) over the window's players, weighted
    by minutes (draws x 2). Notebook 15 subtracts the same kind of average from its curve ("centering"): players
    who keep their jobs tend to regress after the lucky season that kept them in the league, which makes every
    age look like a decline."""
    r = td["rows"]
    a1, a2 = _draws(idata, "age1"), _draws(idata, "age2")
    out = np.zeros((a1.shape[0], 2))
    for g in (0, 1):
        sel = (r["g"] == g).to_numpy()
        w = r.loc[sel, "toi"].to_numpy()
        mean_age = np.average(r.loc[sel, "age_c"], weights=w)          # the slope of a quadratic at the mean age
        out[:, g] = a1[:, g] + 2 * a2[:, g] * mean_age
    return out


def predict(idata, td, seed=0, center_aging=True):
    """
    For every scored player in td: the prediction (posterior mean of theta + aging at his target age, GAR/60) and
    an 80% range for his actual season (10th-90th percentile of one simulated season per draw, at his real
    minutes in the target season). Returns the scored table with pred, lo80, hi80.
    """
    rng = np.random.default_rng(seed)
    sc = td["scored"].copy()
    pl = td["players"]
    p = sc["p"].astype(int).to_numpy()
    g = pl["g"].to_numpy()[p]
    a_t = pl["age_target_c"].to_numpy()[p]
    theta = _draws(idata, "theta")[:, p]
    age1, age2 = _draws(idata, "age1")[:, g], _draws(idata, "age2")[:, g]
    mean = td["level"] + theta + age1 * a_t + age2 * a_t ** 2      # draws x players (back on the GAR/60 scale)
    if center_aging:                                               # remove the average slope over the years ahead
        mean = mean - aging_slope(idata, td)[:, g] * (a_t - pl["mean_age"].to_numpy()[p])
    sqrt_a, b = _draws(idata, "sqrt_a")[:, g], _draws(idata, "b")[:, g]
    sd = np.sqrt(sqrt_a ** 2 + b / sc["toi"].to_numpy())
    sim = mean + sd * rng.standard_normal(mean.shape)
    sc["pred"] = mean.mean(0)
    sc["lo80"], sc["hi80"] = np.percentile(sim, 10, axis=0), np.percentile(sim, 90, axis=0)
    return sc.drop(columns="p")


def posterior_predictive(idata, td, seed=0):
    """For the fit rows: the observed GAR/60 and one replicated season per draw (posterior predictive check).
    Returns (rows with y and the 10th/50th/90th percentile of the replicates, one replicated data set per draw for
    the first 200 draws)."""
    rng = np.random.default_rng(seed)
    r = td["rows"]
    g, p, s = r["g"].to_numpy(), r["p"].to_numpy(), r["s"].to_numpy()
    a_c = r["age_c"].to_numpy()
    theta = _draws(idata, "theta")[:, p]
    mean = theta + _draws(idata, "age1")[:, g] * a_c + _draws(idata, "age2")[:, g] * a_c ** 2
    if "season_shift" in idata.posterior:
        mean = mean + _draws(idata, "season_shift")[:, s]
    sd = np.sqrt(_draws(idata, "sqrt_a")[:, g] ** 2 + _draws(idata, "b")[:, g] / r["toi"].to_numpy())
    rep = mean + sd * rng.standard_normal(mean.shape)
    out = r.assign(rep_p10=np.percentile(rep, 10, 0), rep_p50=np.percentile(rep, 50, 0),
                   rep_p90=np.percentile(rep, 90, 0))
    return out, rep[:200]


def run_target(inp, feat, target, variant="regression", width=1.0, method="nuts", seed=0, season_effect="fixed",
               center_aging=True, **fit_kw):
    """One walk-forward step: data, model, fit, predictions, diagnostics. Returns (predictions, info, idata, td)."""
    td = target_data(inp, feat, target, season_effect=season_effect)
    model = build_model(td, variant, width)
    idata, secs = fit(model, method=method, seed=seed + target, **fit_kw)
    pred = predict(idata, td, seed=seed + target, center_aging=center_aging)
    info = {"target": target, "variant": variant, "width": width, "method": method, "seconds": round(secs, 1),
            "players": len(td["players"]), "rows": len(td["rows"]), "scored": len(pred), **diagnostics(idata, method)}
    return pred, info, idata, td


# ---------------------------------------------------------------------------
# 4. Scoring: errors, bootstrap, coverage, stacking
# ---------------------------------------------------------------------------
def boot_diff(a, b, n_boot=2000, seed=0):
    """
    Bootstrap by player: resample players (all of a player's target seasons together), and recompute
    RMSE(a) - RMSE(b) each time. a, b: frames with playerId, season, actual, pred, toi for the SAME rows.
    Returns (difference, 2.5th percentile, 97.5th percentile). Negative = a has the lower error.
    """
    key = ["playerId", "season"]
    m = a[key + ["actual", "pred", "toi"]].merge(b[key + ["pred"]], on=key, suffixes=("_a", "_b"))
    if len(m) != len(a) or len(m) != len(b):
        raise ValueError("the two predictions don't cover the same rows")
    ids = m["playerId"].to_numpy()
    uniq, inv = np.unique(ids, return_inverse=True)
    rng = np.random.default_rng(seed)
    w, ea, eb = m["toi"].to_numpy(), (m["actual"] - m["pred_a"]).to_numpy() ** 2, (m["actual"] - m["pred_b"]).to_numpy() ** 2
    # per player sums, then resample players with replacement
    W = np.bincount(inv, weights=w)
    A = np.bincount(inv, weights=w * ea)
    B = np.bincount(inv, weights=w * eb)
    k = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    counts = np.apply_along_axis(np.bincount, 1, k, minlength=len(uniq))
    diffs = np.sqrt(counts @ A / (counts @ W)) - np.sqrt(counts @ B / (counts @ W))
    point = np.sqrt(A.sum() / W.sum()) - np.sqrt(B.sum() / W.sum())
    return float(point), float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))


def stack_weight(a, b):
    """The blend weight w in [0, 1] for w x a + (1 - w) x b that minimizes minutes-weighted squared error on the
    rows given (the training seasons). Closed form, then clipped to [0, 1]."""
    key = ["playerId", "season"]
    m = a[key + ["actual", "pred", "toi"]].merge(b[key + ["pred"]], on=key, suffixes=("_a", "_b"))
    d = (m["pred_a"] - m["pred_b"]).to_numpy()
    r = (m["actual"] - m["pred_b"]).to_numpy()
    w = m["toi"].to_numpy()
    return float(np.clip(np.sum(w * d * r) / np.sum(w * d * d), 0.0, 1.0))


def blend(a, b, w):
    """w x a + (1 - w) x b, on the same rows."""
    key = ["playerId", "season"]
    m = a[key + ["group", "actual", "toi", "pred"]].merge(b[key + ["pred"]], on=key, suffixes=("_a", "_b"))
    return m.assign(pred=w * m["pred_a"] + (1 - w) * m["pred_b"]).drop(columns=["pred_a", "pred_b"])


def nb18_coverage(inp, base, feat):
    """
    80% range coverage for notebook 18's model, built the way notebook 17 builds ranges (development.calibrate:
    the "scaled" version, ranges from training-season misses by age group, scaled to each player's minutes),
    using notebook 18's misses. Caveat: nb18's prior was fit on the training seasons, so the training misses
    are in-sample and the ranges come out a little narrow. Returns the per-row table (season, playerId, group,
    inside) for the test seasons.
    """
    from development import calibrate, age_bucket
    res = pd.concat([base["nb18"]["train"], base["nb18"]["test"]], ignore_index=True)
    res = res[res["age"] > 0].copy()
    res["residual"] = (res["actual"] - res["pred"]) / GOALS_PER_WIN
    res["age_bucket"] = age_bucket(res["age"]).to_numpy()
    cal = calibrate(res[["playerId", "season", "group", "age_bucket", "toi", "residual"]], train_end=TRAIN_END)
    return cal[["playerId", "season", "group"]].assign(inside=cal["scaled|10-90"].astype(bool))


# ---------------------------------------------------------------------------
# 5. Helpers for the notebook: every target season, and the 2026-27 ranking
# ---------------------------------------------------------------------------
def walk_forward(inp, feat, targets, variant="regression", width=1.0, method="nuts", seed=0, verbose=True, **fit_kw):
    """
    run_target for every target season (each fit only on the three seasons before its target). Keeps the
    predictions both with and without aging centering (center_aging), so the choice can be made on training
    seasons without refitting. Returns (predictions, info): predictions has pred, lo80, hi80 (centered) and
    pred_raw, lo80_raw, hi80_raw (not centered).
    """
    preds, infos = [], []
    for t in targets:
        td = target_data(inp, feat, t)
        idata, secs = fit(build_model(td, variant, width), method=method, seed=seed + t, **fit_kw)
        c = predict(idata, td, seed=seed + t, center_aging=True)
        r = predict(idata, td, seed=seed + t, center_aging=False)[["pred", "lo80", "hi80"]].add_suffix("_raw")
        preds.append(pd.concat([c, r], axis=1))
        info = {"target": t, "variant": variant, "width": width, "method": method, "seconds": round(secs, 1),
                "players": len(td["players"]), "rows": len(td["rows"]), "scored": len(c), **diagnostics(idata, method)}
        infos.append(info)
        if verbose:
            print(f"  {t}: {info['seconds']:5.1f} s, R-hat max {info['rhat_max']:.3f}, "
                  f"divergences {info['divergences']}", flush=True)
    return pd.concat(preds, ignore_index=True), pd.DataFrame(infos)


def use_centering(preds, centered):
    """The prediction columns for one choice: centered=True keeps pred/lo80/hi80, False takes the _raw ones."""
    out = preds[["season", "playerId", "group", "actual", "toi"]].copy()
    sfx = "" if centered else "_raw"
    for c in ["pred", "lo80", "hi80"]:
        out[c] = preds[c + sfx].to_numpy()
    return out


def predict_all(idata, td, center_aging=True):
    """Every player in the fit window: the expected GAR/60 for the target season (posterior mean, the same formula
    as predict) and the posterior standard deviation of it. Used for the 2026-27 ranking."""
    pl = td["players"]
    g = pl["g"].to_numpy()
    a_t = pl["age_target_c"].to_numpy()
    mean = (td["level"] + _draws(idata, "theta") + _draws(idata, "age1")[:, g] * a_t
            + _draws(idata, "age2")[:, g] * a_t ** 2)
    if center_aging:
        mean = mean - aging_slope(idata, td)[:, g] * (a_t - pl["mean_age"].to_numpy())
    mins = td["rows"].groupby("p")["toi"].sum()
    return pl[["playerId", "group"]].assign(pred=mean.mean(0), pred_sd=mean.std(0),
                                            window_minutes=mins.reindex(range(len(pl))).to_numpy())
