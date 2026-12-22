# Research-only notebooks (33, 34, 39)

Read before touching xg, bayes_talent or young_players. goalie_xg.py (docs/forecast.md) reuses notebook 34's model. Rules and the short map are in CLAUDE.md.

- src/xg.py + notebook 34 (expected goals, RESEARCH ONLY: nothing else uses it): NHL play-by-play
  (api-web gamecenter/<id>/play-by-play) for 2021-22 to 2025-26 regular seasons, saved gzipped in data/pbp_raw/
  (gitignored; resumable download_pbp, 0.3 s pause, about 80 min from scratch). build_shots = unblocked attempts
  (shots, misses, goals), periods 1-4, shootouts out, penalty shots flagged (situation 1010/0101) and excluded;
  coordinates turned toward the net at (+89, 0) with homeTeamDefendingSide; features only from the shot and earlier
  events (rebound/rush clocks and score updated after a row is written; rush zones from coordinates, blue lines
  25 ft). Shot table private in data/xg/shots_pbp.parquet (gitignored). Models: logistic (distance + angle),
  logistic (all), one decision tree (depth chosen 3-5), LightGBM (pip; sklearn too, notebook only, not in
  requirements.txt). Train 2021-23, choose on 2024-25, test once on 2025-26; every metric on all shots and on
  goalie-in-net shots (the verdict's set); bootstrap by game. MoneyPuck benchmark: match_moneypuck by season, game
  (last 5 digits), period, game second, shooter. Never publish raw play-by-play. feature_frame: a blank shot type
  (only ever on goals) becomes "wrist" (leak guard). Result: boosting > logistic beyond noise, MoneyPuck still ahead;
  NHL recording drifts (more attempts logged within 10 ft each season, lower goal rate there), so models trained on
  older seasons run ~5% high on 2025-26; retraining with the newest season closes about half the gap (check 5b).

- src/bayes_talent.py + notebook 33 (RESEARCH ONLY, nothing imports it): PyMC hierarchical model of skater talent,
  walk-forward on nb18's targets (train 2009-11, 2013-17; test 2018, 2021-25; next-season GAR/60, minutes-weighted RMSE
  on nb18's 3,818 test rows; baselines rebuilt and asserted: nb15 0.27318, nb18 0.26653). theta ~ N(mu_g + X beta_g,
  sigma_g) with X = nb18's prior inputs (NHLe ppg, log pick, undrafted, experience; NHLe refit through 2017); "pooling"
  variant without X. League level per season FIXED from the data (a free season effect is confounded with age);
  Mundlak terms (player mean age, age^2); aging centered like nb15 (chosen on training). NUTS 4 x 1000. Result: 0.2697
  test (worse than nb18, +0.0032 [+0.0016, +0.0047]); stacking weight 0; better 80% coverage (0.784 vs 0.770).
  2009 target doesn't converge (one-season window; documented). Needs pymc 6.4 + arviz 1.3 (hockey env only).
- src/young_players.py + notebook 39 + RESEARCH_39.md (Research Run 4, branch auto-run-4; RESEARCH ONLY, exploratory,
  nothing imports it; reads data/, writes nothing): young players vs. draft pedigree. Plan pre-registered in notebook
  section 0 (commit d77dd29) before any code. Rookie = first NHL season with 40+ GP (24/34/28 in 2012/2019/2020), age
  <= 25 on Feb 1, from career_totals NHL rows; tiers top 10 / 11-end of round 1 / rounds 2-3 / rounds 4+ / undrafted.
  Part 1: year 2 GAR/60 on nb18's test rows (bayes_talent.baselines, checked): repeat, draft only, nb18, nb18 + rookie
  finishing luck (no gain); breakout = z > 1.2816 vs nb18 (luck_fit miss size), (d)'s flag has no skill. Part 2: no
  slump beyond regression (nb18 miss vs other <= 25). Part 3: OLS of next TOI/GP and next GAR/60 (standardized within
  F/D, same rows) on current performance + log pick + controls; compare log-pick coefficients (A) and exchange rates
  (B), bootstrap by player; key sensitivity = nb15 walk-forward talent as the control (never nb18: its prior has draft
  position). Recommended full study: part 3. Never prints MoneyPuck columns per player. Tests: tests/test_young_players.py
  (synthetic, public tier).
