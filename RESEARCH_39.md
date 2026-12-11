# Research Run 4: the young-player question (a scouting report)

**Exploratory, not a final study.** This is a first look, written to decide what to study properly. Every number
below is copied from [`notebooks/39_young_players.ipynb`](notebooks/39_young_players.ipynb) as saved (a fresh
nbconvert run). The code is in [`src/young_players.py`](src/young_players.py). Nothing else in the project uses either
one, and the live site and forecast are unchanged.

Branch `auto-run-4`, started from `main` at `31bf2c3` (equal to `origin/main`). Nothing was pushed or merged. The
analysis plan was committed **before any analysis code existed** (commit `d77dd29`, notebook section 0), so the git
history shows what was planned before the results were seen.

Contents:
1. The question, and why it matters
2. What has already been studied (literature review)
3. Feasibility: is the data there?
4. First-look results, part by part
5. Marco Kasper and Emmitt Finnie (illustrations only)
6. The hockey check
7. Which part should become the full study?
8. Decisions made without Ryan
9. Limitations
10. Independent review
11. Learn it later (interview questions)
12. Commits and how to check this run

## 1. The question, and why it matters

**When a young player's results disagree with his draft pedigree, how much should we believe the results?**

- **For a team**, this is a daily decision. Does a top-10 pick who struggles in year 2 keep his minutes? Does a
  7th-rounder who plays well get promoted, or is his good year treated as luck? If coaches lean on draft position
  more than the evidence supports (anchoring), minutes go to the wrong players. If they ignore it when it carries
  real information, they overreact to noise.
- **For this project**, the forecast (notebook 18) already blends a player's results with an expected level built
  from his draft position and pre-NHL scoring. This run asks whether that blend is right for rookies, whether
  second-year players need special treatment, and whether real NHL ice time (which the simulator copies) is itself
  bent by draft position.

The three parts:

1. **Prediction.** How well can year 2 be predicted from a rookie season? Which rookie stats are signal and which
   are luck? Can a breakout be flagged in advance?
2. **The sophomore slump.** Do second-year players fall short of a projection that already includes regression to
   the mean? Do high and low picks differ?
3. **Anchoring.** Given current performance, does draft position predict next season's ice time more strongly than
   it predicts next season's performance?

The motivating cases are two Detroit forwards: **Marco Kasper** (a top-10 pick: strong rookie year, step back in
year 2, partial recovery so far in year 3) and **Emmitt Finnie** (a 7th-round pick who made the team as a rookie
and is better in year 2). Two players are illustrations, not evidence.


## 2. What has already been studied (literature review)

How the sources were checked: every source below was opened on the web during the run (Dec 11, 2026). For each,
the title, authors, venue and the claim made here were compared with the page itself. "Checked from" says which page
was read. Where only an abstract could be read (paywalls), the report says so and makes no claim beyond the abstract.
Sources that could not be opened are listed at the end as **not verified** and are not used as evidence.

### Part 3 first: anchoring and sunk costs (the best-studied part)

- **Staw, B. M., and Hoang, H. (1995).** "Sunk Costs in the NBA: Why Draft Order Affects Playing Time and Survival
  in Professional Basketball." *Administrative Science Quarterly* 40(3), 474-494.
  [doi.org/10.2307/2393794](https://doi.org/10.2307/2393794) (JSTOR). Checked from the article's own text in a
  copy at [gwern.net](https://www.gwern.net/doc/psychology/cognitive-bias/sunk-cost/1995-hoang.pdf) (the JSTOR link
  resolves but blocked the automated reader). Sample: 241 players taken in the first two rounds of the 1980-1986 NBA
  drafts who received contracts and played at least two years. Performance was controlled with three indices built by factor analysis ("scoring", "toughness",
  "quickness"), plus injuries, trade status and position. Finding: higher picks got more playing time and stayed in
  the league longer, even after those controls. This is the classic reference, confirmed exactly.
- **Camerer, C. F., and Weber, R. A. (1999).** "The econometrics and behavioral economics of escalation of
  commitment: a re-examination of Staw and Hoang's NBA data." *Journal of Economic Behavior & Organization* 39(1),
  59-82. [IDEAS record](https://ideas.repec.org/a/eee/jeborg/v39y1999i1p59-82.html). Checked from the abstract. After
  testing alternative, rational explanations, the escalation effect "persists, although it is weaker", in both size and how long it lasts.
- **Leeds, D. M., Leeds, M. A., and Motomura, A. (2015).** "Are Sunk Costs Irrelevant? Evidence from Playing Time
  in the National Basketball Association." *Economic Inquiry* 53(2), 1305-1316.
  [IDEAS record](https://ideas.repec.org/a/bla/ecinqu/v53y2015i2p1305-1316.html); working paper:
  [IZA DP 7801](https://iza.org/publications/dp/7801). Checked from the abstracts. A regression discontinuity design
  (players just above vs. just below a draft cutoff, like the end of the lottery or of round 1), with time lost to
  injury and suspension accounted for. Finding: teams give no more time to highly drafted players. A design built to separate cause from correlation, and it finds no anchoring in the NBA.
- **Keefer, Q. A. W. (2017).** "The Sunk-Cost Fallacy in the National Football League." *Journal of Sports
  Economics* 18(3), 282-297. [IDEAS record](https://ideas.repec.org/a/sae/jospec/v18y2017i3p282-297.html). Checked
  from the abstract. A regression discontinuity at the round 1 / round 2 cutoff: a 10% higher salary cap value means
  about 2.7 more games started, for players who are no more productive. In the NFL, unlike the NBA study above, the
  effect shows up.
- **Hendricks, W., DeBrock, L., and Koenker, R. (2003).** "Uncertainty, Hiring, and Subsequent Performance: The NFL
  Draft." *Journal of Labor Economics* 21(4), 857-886.
  [IDEAS record](https://ideas.repec.org/a/ucp/jlabec/v21y2003i4p857-886.html). Checked from the abstract. Background
  for the "draft position carries real information" side: the paper models draft choices under uncertainty
  (statistical discrimination and option value). The abstract gives no draft-performance coefficient, so none is
  claimed here.
- **The NHL: Farah, L., and Baker, J. (2021).** "Eliminating buyer's remorse: An examination of the sunk cost fallacy
  in the National Hockey League draft." *Scandinavian Journal of Medicine & Science in Sports* 31(6), 1363-1370.
  [doi.org/10.1111/sms.13948](https://doi.org/10.1111/sms.13948) (the publisher's page refused the automated reader);
  abstract checked at the [LIDA record](https://lida.sport-iat.de/twm/Record/4070235?lng=en). The same study is a
  chapter ("Chapter Four: Eliminating Buyer's Remose [sic]...") of Farah's 2022 York University dissertation,
  [Evaluating the Efficacy of Talent Identification and Development in the National Hockey League Entry Draft](https://yorkspace.library.yorku.ca/items/6fdb8015-4a20-431d-a4df-9b9ccd380f8f),
  whose PDF text was read. Sample: forwards taken in the first two rounds of the 2007-2014 drafts who played at
  least one NHL game in their first five years (N = 219). Outcome: 5-on-5 ice time per game. Controls: relative
  expected goals for and against, relative shooting and save %, giveaways, takeaways, penalties, injury and team
  changes. Finding: a second-round pick played 0.74 fewer minutes per game than a first-round pick (95% interval 0.39
  to 1.08 minutes), and draft round added 3.1% of explained variance. **This is the one NHL test of draft-position
  anchoring the search found.**

**What is still open in the NHL.** Farah and Baker cover forwards from the first two rounds only, with
same-season performance as the control. The search found no NHL study that (1) includes defensemen, later rounds
and undrafted players, (2) compares how strongly draft position predicts **next** season's ice time with how
strongly it predicts **next** season's performance (the Camerer and Weber point: a high pick may simply be better,
and coaches may know it), or (3) uses a multi-season, regressed measure of skill as the control. That gap is what
part 3 of this notebook probes. (The search was broad but not exhaustive; "found none" is not "none exist".)

### Part 1: predicting young players, signal vs. luck

- **Shooting percentages swing a lot from season to season (team and on-ice).** JFresh, "Percentage Luck in Hockey, Explained" (Nov 14,
  2020), [jfresh.substack.com](https://jfresh.substack.com/p/percentage-luck-in-hockey-explained). Checked from the
  page. Team shooting and save % have "weak repeatability from one year to another"; of 138 skaters above an 11%
  on-ice shooting % in ten years, only five repeated it. It also shows individual 5-on-5 shooting % being projected well back toward average.
- **Aging and development.** EvolvingWild (Hockey Graphs), "A New Look at Aging Curves for NHL Skaters", parts
  [1](https://hockey-graphs.com/2017/03/23/a-new-look-at-aging-curves-for-nhl-skaters-part-1/) and
  [2](https://hockey-graphs.com/2017/04/10/a-new-look-at-aging-curves-for-nhl-skaters-part-2/) (March and April
  2017). Checked from the pages. With the delta method, skaters plateau from about 22 to 25; after a correction for
  players who leave the league (survivorship), the peak is around 24-25.
- **Draft position predicts careers, with diminishing returns.** Tingling, P., Masri, K., and Martell, M. (2011),
  "Does order matter? An empirical analysis of NHL draft decisions." *Sport, Business and Management* 1(2), 155-171,
  [Emerald](https://www.emerald.com/insight/content/doi/10.1108/20426781111146754/full/html) (abstract checked).
  Earlier picks do "significantly and substantially better" (160+ games as success), but the edge fades beyond about
  the first 100 picks. Schuckers, M. E. (2011), "A Value Pick Chart for the National Hockey League",
  [PDF](https://myslu.stlawu.edu/~msch/sports/Schuckers_NHL_Draft.pdf) (text checked): value of each pick from games
  played, 1988-1997 drafts. Schuckers, M., and Argeris, S. (2014), "You Can Beat the Market: Estimating the Return on
  Investment for National Hockey League (NHL) Team Scouting using a Draft Value Pick Chart for the NHL",
  [arXiv 1411.5754](https://arxiv.org/abs/1411.5754) (abstract checked).
- **Prospect models.** "Prospect Cohort Success - Evaluation of Results" (Hockey Graphs, Sept 21, 2015, posted as
  "money puck", with Josh Weissbock), [hockey-graphs.com](https://hockey-graphs.com/2015/09/21/prospect-cohort-success-evaluation-of-results/):
  a prospect's chance of 200+ NHL games from the share of similar past prospects (age, height, scoring, league) who
  got there. Schulte, O., Liu, Y., and Li, C. (2018), "Model Trees for Identifying Exceptional Players in the NHL
  Draft", [arXiv 1802.08765](https://arxiv.org/abs/1802.08765) (abstract checked).
- **Public player-value models.** Evolving-Hockey's WAR (J. and L. Younggren, "Wins Above Replacement: The Process
  (Part 2)", 2019, reposted 2021, [evolving-hockey.com](https://evolving-hockey.com/blog/wins-above-replacement-the-process-part-2/)):
  long-term RAPM ratings predicted from box-score-style rates, then turned into WAR. MoneyPuck's
  [about page](https://moneypuck.com/about.htm) describes its expected goals model (gradient boosting) and a season
  simulator; it describes no player projections or rookie work.

**What is still open.** Public work shows shooting % is mostly luck and draft position predicts careers. The search
found no public, out-of-sample test of whether adding a rookie's finishing luck to a talent model that already
regresses to the mean (and already uses draft position) improves year 2 predictions, or of whether "breakouts" can
be flagged before they happen.

### Part 2: the sophomore slump

- **Baseball.** Gleeman, A., "The Sophomore Slump" (The Hardball Times, first published March 23, 2004),
  [tht.fangraphs.com](https://tht.fangraphs.com/the-sophomore-slump/) (checked): of 114 Rookie of the Year winners,
  64% declined in year 2 (Win Shares). Szymborski, D., "Sophomore Slumps Aren't a Thing" (FanGraphs, Sept 13, 2024),
  [blogs.fangraphs.com](https://blogs.fangraphs.com/sophomore-slumps-arent-a-thing) (page opened; only part of its
  text could be read): argues that second-year declines are regression to the mean, not a special effect.
- **Hockey.** The search found no peer-reviewed NHL study, only articles. The most data-based one (Last Word on
  Sports, 2015) is gone from the web (HTTP 410), so it is not used.

**What is still open.** Whether NHL sophomores fall short of a projection that already includes regression, and
whether that differs by draft tier, which this notebook tests. The baseball answer (no slump beyond regression)
is the prior expectation.

### Not verified (not used as evidence)

- Dom Luszczyszyn's GSVA model (The Athletic): no methodology page found; paywalled.
- TopDownHockey (Patrick Bacon): no page of his own came up in the searches.
- TSN, "Have we been looking at on-ice shooting percentage the wrong way?": the link returns HTTP 404.
- Last Word on Sports, "No evidence of sophomore slump" (2015): HTTP 410.
- NHL team analytics talks on young players: none found with a checkable source.

## 3. Feasibility: is the data there?

All of it comes from files already on Ryan's computer. Nothing was downloaded for the analysis.

**The rookie rule.** A rookie season is a skater's first NHL season with 40 or more games (24 in the 48-game
2012-13 season, 34 in 2019-20, 28 in the 56-game 2020-21), at age 25 or under on February 1 of that season. The
first NHL season comes from the NHL profiles' career rows, which go back before 2008, so a player whose first
season in the WAR history wasn't really his first isn't miscounted.

| Count (notebook section 2) | Number |
|---|---|
| Rookie seasons, 2008-09 to 2025-26 | 1,205 (805 forwards, 400 defensemen) |
| Rookies whose year 2 is complete (rookie season up to 2024-25) | 1,139 |
| ... with a year 2 in the NHL | 1,081 |
| ... with 300+ minutes in year 2 | 929 (part 1 scores 787 of them: those whose year 2 is one of notebook 18's target seasons, which leave out the short 2012-13, 2019-20 and 2020-21) |
| Rookies whose year 3 is complete (rookie season up to 2023-24) | 1,087 |
| ... with a year 3 in the NHL | 967 |
| Stricter rule (25 or fewer NHL games before the rookie season) | 921 of 1,205 |

By draft tier: top 10: 174; pick 11 to the end of round 1: 258; rounds 2-3: 358; rounds 4+: 287; undrafted: 128.

| What each part needs | Available? |
|---|---|
| Draft round, overall pick, undrafted | Yes, from the NHL profiles (every player in the WAR history has one; no draft record = undrafted) |
| Ice time per game | Yes (all situations, from the WAR table) |
| Shooting %, expected goals, on-ice shooting % | Yes, from the MoneyPuck season files (used only inside aggregates; coverage 97% to 100% of skater-seasons) |
| Points | Yes, NHL points from the profiles |
| A talent model to compare with | Yes: notebook 18 and notebook 15, rebuilt and matched to their reported test errors to 1e-4 (notebook 15: 0.27318; notebook 18: 0.26653) |
| **Linemate quality** | **No.** There is no shift data in `data/`. Part 3 uses a team-level stand-in (the team's same-position GAR) |
| Injuries, contracts, waiver status, coach changes | No |

**Sample size per part** (from the notebook):

- Part 1: 787 year 2 rows (478 training, 309 test: 203 forwards, 106 defensemen). Test breakouts: 31.
- Part 2: the same 309 test sophomores, against 1,015 other players aged 25 or under; 787 sophomores over all
  seasons in the secondary check.
- Part 3: 2,519 player-seasons (1,002 players), years 1-3, current seasons 2008-09 to 2024-25; 2,880 rows for the
  survival model.

The planning-time count (1,414) didn't use the age rule; with it the count is 1,205.

## 4. First-look results, part by part

### Part 1: predicting year 2

**Four predictions, the same 309 test rookies** (year 2 GAR/60, minutes-weighted error; lower is better; the
interval is for the difference from notebook 18, from resampling players 2,000 times):

| Method | Test error | Minus notebook 18 (95% interval) |
|---|---|---|
| (a) Repeat the rookie year | 0.322 | +0.034 (+0.014 to +0.053) |
| (b) Draft position only | 0.326 | +0.038 (+0.020 to +0.057) |
| **(c) Notebook 18 (the live model)** | **0.288** | |
| (d) Notebook 18 + rookie finishing luck | 0.292 | +0.004 (-0.000 to +0.008) |
| (d2) (d) + on-ice finishing luck (exploratory) | 0.293 | +0.004 (-0.000 to +0.009) |

- Notebook 18 beats both simple rules beyond noise: blending results with pedigree beats either one alone.
- **The luck adjustment didn't help.** Its coefficients have the expected sign (rookies who scored above their
  expected goals get pulled down: -0.141 for forwards, -0.466 for defensemen), but on test seasons it is no better
  and slightly worse. A likely reason: notebook 18 already regresses a rookie's GAR/60 heavily, so the luck is
  mostly removed already. On training seasons (in-sample) it looked like a small gain (0.261 vs 0.265), a reminder
  of why the test seasons matter.
- The stricter rookie rule (section 8b) gives the same picture: (a) +0.038 (+0.016 to +0.059), (b) +0.034 (+0.012
  to +0.060), (d) +0.002 (-0.003 to +0.007), on 230 test rows.

**Which rookie stats repeat?** Correlation from year 1 to year 2 (both seasons 300+ minutes), by position. The
pooled table in the notebook mixes forwards and defensemen, which inflates shooting % (0.51 pooled vs. 0.23 for
forwards alone), so the by-position table (added after the first run) is the one to read:

| Stat | Forward rookies (n = 602) | Forward veterans 26-30 | Defense rookies (n = 320) | Defense veterans |
|---|---|---|---|---|
| Shots on goal per 60 | 0.74 (0.70 to 0.77) | 0.81 | 0.74 (0.68 to 0.79) | 0.79 |
| Expected goals per 60 | 0.60 (0.54 to 0.65) | 0.72 | 0.68 (0.62 to 0.74) | 0.74 |
| Ice time per game | 0.72 (0.67 to 0.76) | 0.87 | 0.64 (0.56 to 0.70) | 0.83 |
| Points per 60 | 0.57 (0.51 to 0.62) | 0.74 | 0.61 (0.53 to 0.69) | 0.70 |
| GAR/60 | 0.38 (0.31 to 0.45) | 0.46 | 0.32 (0.21 to 0.41) | 0.39 |
| Shooting % | 0.23 (0.16 to 0.31) | 0.37 | 0.22 (0.11 to 0.33) | 0.19 |
| On-ice shooting % (5-on-5) | 0.21 (0.14 to 0.28) | 0.32 | 0.20 (0.08 to 0.30) | 0.14 |
| Finishing (goals minus xG) per 60 | 0.23 (0.15 to 0.31) | 0.28 | 0.08 (-0.04 to 0.19) | 0.08 |

Plain reading: **shot volume and shot quality are real** for rookies (about 0.6 to 0.75), **shooting % and on-ice
shooting % are mostly luck** (about 0.2), and a defenseman's finishing is close to pure noise. Rookies repeat a bit
less than veterans on almost everything, and ice time much less (0.72 vs 0.87 for forwards): a rookie's role is
still being decided.

**Breakouts.** A breakout is a year 2 above the top of notebook 18's own 80% range (z above 1.2816, where the miss
size depends on minutes). The rate was 8.2% on training seasons (39 of 478) and 10.0% on test seasons (31 of 309),
close to the 10% a calibrated model should give. Below the bottom of the range: 13.4% and 12.9%, so misses on the
low side are a little more common than they should be.

**Can (d) flag them in advance? No.** On test seasons:

| Score | Estimate (95% interval) |
|---|---|
| AUC (0.5 = coin flip) | 0.493 (0.373 to 0.622) |
| Average precision (base rate 0.100) | 0.129 (0.073 to 0.213) |
| Rookies flagged (probability 0.20 or more) | 2 of 309; neither broke out (precision 0, recall 0) |
| Brier skill score (above 0 = better than the base rate) | -0.010 (-0.045 to +0.014) |

(d)'s probabilities only ranged from 0.013 to 0.224, and the calibration table shows no pattern (the lowest
quintile actually had the highest breakout rate, 14.5%). The precision and recall intervals aren't meaningful: with
2 flags, 266 of 2,000 resamples had no flag or no breakout and were dropped. **A null result:** with these inputs,
breakouts look unpredictable beyond what notebook 18 already knows.

### Part 2: the sophomore slump

Notebook 18's miss on year 2 rows is "observed change minus predicted change", the slump beyond regression to the
mean. Negative = year 2 came in below the model. The comparison group is every other player aged 25 or under in the
same seasons.

**Primary (notebook 18, test seasons, minutes-weighted mean miss in GAR/60):**

| Tier | Sophomores | Sophomore miss (95%) | Difference vs. other young players (95%) |
|---|---|---|---|
| **All** | 309 | -0.019 (-0.051 to +0.013) | **-0.008 (-0.045 to +0.029)** |
| Top 10 | 50 | -0.051 (-0.133 to +0.025) | -0.073 (-0.162 to +0.014) |
| 11 to end of round 1 | 79 | -0.063 (-0.128 to +0.004) | -0.034 (-0.109 to +0.042) |
| Rounds 2-3 | 99 | +0.035 (-0.019 to +0.092) | +0.068 (+0.007 to +0.129) |
| Rounds 4+ | 56 | +0.020 (-0.047 to +0.083) | +0.010 (-0.072 to +0.088) |
| Undrafted | 25 | -0.107 (-0.239 to +0.033) | -0.050 (-0.202 to +0.100) |

- **No sophomore slump beyond regression to the mean**, overall. The point estimate is small and the interval
  includes zero comfortably. The stricter rookie rule gives the same answer (-0.007, -0.051 to +0.035).
- One tier of five (rounds 2-3) has an interval that just excludes zero, in the "better than expected" direction.
  With five tiers tested, the chance that at least one excludes zero by luck alone is roughly one in four (if they
  were independent), so on its own this is not a finding. In the secondary check below, the same tier's sophomores
  fall short of notebook 15 instead (-0.044, -0.083 to -0.004), though no more than other young players in that tier.
- **Secondary (notebook 15, which has no draft input, all seasons, 787 sophomores):** overall -0.018 (-0.037 to
  +0.004). By tier, top-10 sophomores beat notebook 15 (+0.061, +0.008 to +0.111) and undrafted ones fell short
  (-0.099, -0.167 to -0.029), but other young players in the same tiers show the same pattern (the differences all
  include zero). That is pedigree carrying information for all young players, which is exactly what notebook 18's
  prior was built to fix, not a sophomore effect.

**The hidden slump: who doesn't get a year 2.** The 300-minute rule drops rookies who are sent down. Share of
rookies (rookie seasons 2008-09 to 2024-25) under 300 NHL minutes in year 2: top 10: 10.9%; 11 to end of round 1:
14.7%; rounds 2-3: 21.5%; rounds 4+: 21.5%; undrafted: 20.7% (all: 18.4%). Not in the NHL at all in year 2: 3.0% to
8.3% by tier. So top picks are about half as likely to lose their spot. Whether that is because they are better or
because they are protected is part 3's question.

Raw changes (descriptive, all seasons, plain averages): GAR/60 changed by -0.039 on average while notebook 18
predicted +0.011 (unweighted; the minutes-weighted miss above is the fair test). Ice time per game went up for every
tier (+0.37 minutes for undrafted to +1.12 for picks 11-32).

### Part 3: anchoring

Two models on the same 2,519 rows, the same inputs (current performance, log(pick) and an undrafted flag, age,
defenseman, year-in-league and season dummies). Outcomes standardized within F and D. **Negative log(pick)
coefficient = earlier picks get more.**

| | Main: current GAR/60 control | **Notebook 15 talent control (more trustworthy)** |
|---|---|---|
| (A) log(pick), next-season **ice time** model | -0.107 (-0.155 to -0.055) | -0.101 (-0.150 to -0.051) |
| (A) log(pick), next-season **GAR/60** model | -0.033 (-0.071 to +0.007) | -0.026 (-0.067 to +0.013) |
| (A) difference (ice time minus performance) | **-0.074 (-0.130 to -0.018)** | **-0.075 (-0.131 to -0.019)** |
| (B) exchange rate, ice time model | -0.095 (-0.141 to -0.049) | -0.037 (-0.056 to -0.018) |
| (B) exchange rate, performance model | -0.027 (-0.061 to +0.006) | -0.009 (-0.023 to +0.004) |
| (B) difference | **-0.067 (-0.118 to -0.018)** | **-0.028 (-0.049 to -0.008)** |

In minutes: with the same current GAR/60, the model predicts about **0.75 more minutes per game** next season for a
pick-10 player than for a pick-100 player (0.71 with the notebook 15 control). That is an association, not a measured
cause. Next season's GAR/60 barely depends on draft position
once current performance is known.

**Why the notebook 15 version is the one to trust more (errors-in-variables).** One season of GAR/60 measures
skill with a lot of noise (its year-to-year correlation for rookies is only about 0.3 to 0.4). When the control
misses part of a player's real skill, that missing skill doesn't vanish: draft position, which is related to skill,
picks some of it up. So a noisy control makes draft position look more important than it is, in both models. Notebook
15's projection blends up to three seasons and pulls toward the average, with no draft input, so it measures skill
with less noise. (Notebook 18's projection was never used as a control: its prior contains draft position, so it
would absorb exactly the effect being measured.)

What actually changed with the better control: **the log(pick) coefficients barely moved** (-0.107 to -0.101 and
-0.033 to -0.026), and the gap between the models stayed the same (-0.074 vs -0.075). So the main result is not an
artifact of a noisy control, at least not one that notebook 15's smoother measure fixes. The exchange rates (B)
shrink, but only because notebook 15's talent numbers have a narrower spread than single-season GAR/60, so each unit
is "worth more" (its coefficient is 2.76 to 3.03 instead of 1.13 to 1.21). Exchange rates are in units of the control,
so they compare models within a version, not across versions. Within each version the ice time rate is about 3.5 times (main) and
4.1 times (notebook 15 control) the performance rate, and the difference excludes zero in both.

**Sensitivities (all from the notebook):**

| Version | (A) difference (95%) | (B) difference (95%) |
|---|---|---|
| 1. Add current ice time per game | -0.012 (-0.056 to +0.030) | -0.040 (-0.101 to +0.016) |
| 2. Points per 60 instead of GAR/60 | -0.029 (-0.076 to +0.017) | -0.047 (-0.106 to +0.010) |
| 4. Add team depth | -0.070 (-0.124 to -0.015) | -0.062 (-0.111 to -0.013) |
| 6 + 1. Notebook 15 control + current ice time (extra, beyond the plan) | -0.014 (-0.056 to +0.029) | -0.018 (-0.042 to +0.007) |
| Stricter rookie rule, main | -0.090 (-0.153 to -0.035) | -0.080 (-0.137 to -0.029) |
| Stricter rookie rule, notebook 15 control | -0.091 (-0.151 to -0.034) | -0.033 (-0.055 to -0.012) |

- **The big one is current ice time.** Once this season's ice time is in the model, draft position adds almost
  nothing for next season's ice time (log(pick) -0.025, -0.050 to +0.001), and the gap is within noise. So the extra
  minutes for high picks are mostly **already there now** and carry forward. That doesn't rule out anchoring: it may
  happen when a player first arrives (his first coach decides his role partly by pedigree) rather than being renewed
  each season. Current ice time is a "bad control" for that question, because it is partly the result of the very
  bias being measured. Separating the two needs a study of rookies' first role, which a full study could do.
- **With points instead of GAR/60** (what coaches and fans see most), the gap is smaller and within noise. Draft
  position predicts next season's points/60 too (-0.040, -0.074 to -0.005), so some of the "extra" ice time matches
  real scoring that GAR/60 doesn't credit the same way.
- **Draft tiers** (vs. rounds 4+): the effect is **almost entirely top-10 picks**: +0.358 SD of ice time (+0.174 to
  +0.545) vs +0.088 SD of performance (-0.047 to +0.215), difference +0.271 (+0.072 to +0.481). Other tiers'
  differences are small and include zero. Same with the notebook 15 control (difference +0.273, +0.053 to +0.476).
- **Team depth** changes nothing much.
- **Survival (does he stay in the NHL next season?):** (the notebook 15 version of this model is an extra beyond the
  plan; both agree) draft position doesn't predict it once performance is known
  (log(pick) +0.003, -0.009 to +0.015; base rate 87.5%). Unlike Staw and Hoang's NBA result, there is no sign here
  that high picks are kept around longer for the same play. (Part 2's dropout table shows top picks do keep their
  spot more often, but this model says their play explains it.)

**What this is and isn't.** It is observational. Draft position predicts next season's ice time more than next
season's GAR/60, given current GAR/60, for top-10 picks especially; that holds with a better skill measure, but not
once current ice time or points are used. The confounders that could explain it without any bias: role and
deployment (power-play time is inside this ice time, and high picks may get more of it), team depth
(only a rough stand-in here), injuries, coach changes, contracts and waivers (entry-level and waiver-exempt players
can be sent down cheaply), what coaches see that GAR/60 misses (and GAR/60's defense measure is weak), and the
selection of who plays 20+ games. **This first look does not show that anchoring exists.** It shows a pattern
worth a proper test.

## 5. Marco Kasper and Emmitt Finnie (illustrations only)

**Two players can't tell us anything general.** These lines show how the methods behave on the cases that
motivated the question. Stats are NHL stats (from the NHL profiles; 2026-27 from the NHL boxscores, Detroit games
through Dec 5); GAR/60 is this project's model output.

**Marco Kasper** (2022 draft, #8 overall; tier "top 10"; rookie season 2024-25, 1 NHL game before):

| Season | GP | G | A | P | TOI/GP | GAR/60 |
|---|---|---|---|---|---|---|
| 2022-23 | 1 | 0 | 0 | 0 | 14.98 | -3.317 (one game: meaningless) |
| 2024-25 (year 1) | 77 | 19 | 18 | 37 | 15.45 | 0.233 |
| 2025-26 (year 2) | 81 | 9 | 10 | 19 | 13.80 | -0.152 |
| 2026-27 so far (year 3) | 12 | 1 | 3 | 4 | 14.20 | 0.727 (small sample) |

What each method said for his year 2 (2025-26 is a test season, so these were predicted from 2024-25 and earlier):
(a) 0.233, (b) 0.401, (c) 0.251, (d) 0.253; actual -0.152. That is z = -1.355, **below the bottom of notebook 18's
80% range**: by part 1's rule, a slump of the kind that happens to about 13% of rookies. His breakout probability
from (d) was 0.100, the base rate. In part 3's ice time model (in minutes), his 2024-25 predicted 14.84 minutes per
game for 2025-26; he played 13.79. From his 2025-26, the model predicts 14.21 for 2026-27; so far he is at 14.20.
His 2026-27 projection (GAR/60): preseason 0.176, updated through Dec 7 0.125.

**Emmitt Finnie** (2023 draft, #201 overall, round 7; tier "rounds 4+"; rookie season 2025-26, no NHL games before):

| Season | GP | G | A | P | TOI/GP | GAR/60 |
|---|---|---|---|---|---|---|
| 2025-26 (year 1) | 82 | 13 | 17 | 30 | 15.50 | 0.188 |
| 2026-27 so far (year 2) | 29 | 11 | 5 | 16 | 18.23 | 0.405 (partial season, 529 minutes) |

His year 2 is still being played: (a) 0.188, (b) 0.130, (c) notebook 18's preseason 0.255, (d) 0.296; the weekly
update through Dec 7 has him at 0.288, and so far he is at 0.405. Part 3's ice time model predicted 13.62 minutes per
game for 2026-27 from his rookie season; he is playing 18.23. Notice that notebook 18 already projected him above his
rookie GAR/60 (0.255 vs 0.188), and above the draft-only rule (0.130): the model didn't hold his draft slot against
him much. **Where they sit:** Kasper is one of part 2's "top 10" sophomores below the model, the tier whose point
estimate is most negative (-0.073 vs other young players) but within noise; Finnie is getting far more ice time than
the model predicts for a rookie with his numbers: one 7th-rounder whose coach is not holding his draft slot against
him, which by itself says nothing about anchoring in general.

## 6. The hockey check

Biggest year 2 surprises vs. notebook 18 (all seasons; z = miss divided by the expected miss at his minutes):

- **Breakouts:** Mason Marchment (2021-22, z 3.63), Ondrej Kase (2017-18), Jackson LaCombe (2024-25), Tyler Johnson
  (2014-15), Jordan Eberle (2011-12), Markus Nutivaara (2017-18), Drew Doughty (2009-10), Jordan Kyrou (2021-22),
  Timo Meier (2018-19), Jake Walman (2022-23).
- **Slumps:** Calen Addison (2023-24, z -2.92), Cole Sillinger (2022-23), Zack MacEwen (2021-22), Tanner Jeannot
  (2022-23), Phillip Di Giuseppe (2016-17), Klas Dahlbeck (2016-17), Lauri Korpikoski (2009-10), Jamie McGinn
  (2010-11), Matt Beleskey (2010-11), Ryan Strome (2015-16).

These pass the smell test. Marchment's 47-point season in Florida, Tyler Johnson on the "Triplets" line, Eberle's
76 points, Doughty's Norris-finalist year 2, Kyrou's 75 points and Meier's 30-goal season are well-known breakouts.
Sillinger (31 points to 11), Jeannot (41 to 18, the year after his 24-goal rookie season) and Strome (50 to 28) are
textbook sophomore slumps. The lists mix stars and depth players, because z is scaled by minutes, and some names
are "years 2" by this run's rule rather than by the Calder Trophy's (for example, a player who had a short first
stint before his first 40-game season). The method finds real hockey stories, so its z scale measures something fans would call a breakout or a slump.
(That is a check on the yardstick, not evidence for or against the null results.)

## 7. Which part should become the full study?

| | Novelty (given the literature) | Feasibility with this data | Interview value | First look |
|---|---|---|---|---|
| **Part 3: anchoring** | **High.** One NHL study (Farah and Baker 2021): forwards, rounds 1-2, same-season control. Nobody found comparing future ice time with future performance across all picks, with a regressed skill control | Good sample (2,519 rows); missing shift, injury and contract data | **High.** A classic psychology result (Staw and Hoang) tested with modern methods; errors-in-variables, bad controls, causal design | A pattern (top-10 picks) that survives a better skill control but not current ice time or points |
| Part 1: prediction | Low. Shooting % luck and regression are well known | Good | Medium | Luck adjustment and breakout flag: clear nulls |
| Part 2: slump | Medium. No peer-reviewed NHL study found, but baseball already says "regression" | Good | Medium (a clean regression-to-the-mean story) | Null overall; a survivorship angle (dropouts) |

**Recommendation: Part 3 becomes the full study.** It is the most novel, it fits a psychology degree, and the
first look found something that is neither clearly real nor clearly nothing, which is the best reason to study it
properly. Parts 1 and 2 are good, honest nulls; they belong in the project as "tested, not adopted" notes.

**What the full study would need:**

1. **A design closer to causal.** A regression discontinuity at a draft cutoff (pick 10/11, or round 1/2), as
   Leeds, Leeds and Motomura and Keefer did: players just on either side are nearly identical in talent, so a jump in
   ice time at the cutoff would be hard to explain without anchoring. Hockey's thin samples near any one cutoff may
   need many draft years.
2. **The first role.** A rookie's first-season ice time (or first 20 games), modeled against pre-NHL information
   (NHLe, age, draft position), to test anchoring at arrival, where this first look suggests it might live.
3. **Better ice time and performance data.** 5-on-5 ice time separate from power play and penalty kill; shift
   data for linemate and opponent quality (the NHL's shift charts; a new download, so it needs Ryan's OK and a
   check of the terms); injuries (games missed); contract and waiver status.
4. **A measurement-error model** instead of a single control: a latent-skill model (for example a Bayesian model
   like notebook 33's) whose uncertainty flows into the comparison.
5. **Team-season fixed effects** for depth and coaching, and coach-change events.
6. **A real pre-registration** of the final model and one primary test, with a correction for multiple tests.


## 8. Decisions made without Ryan

Each: the choice, the alternatives, and why.

1. **Rookie rule: first NHL season with 40+ games (prorated for short seasons), age 25 or under.** Alternatives: the
   exact Calder rule (25 or fewer earlier games, 6 or fewer in each of two earlier seasons, under 26), the first
   season in the WAR history, a 20-game cutoff. Why: 40 games means a real role; the age cap keeps "young players"
   young (it drops, for example, European veterans arriving at 27); the career rows from the NHL profiles avoid
   counting a 2008-09 veteran as a rookie. The Calder-like "25 or fewer earlier games" was run as the planned
   sensitivity (section 8b), with the same conclusions.
2. **Draft tiers: top 10, 11 to end of round 1, rounds 2-3, rounds 4+, undrafted.** Alternatives: fixed pick
   ranges, round by round. Why: round 1 had 30 to 32 picks over these years, so "rest of round 1" by round is
   cleaner than a fixed number; the tiers match the ones Ryan named.
3. **Model (c) is notebook 18, rebuilt with notebook 33's functions and checked to 1e-4.** Alternative: refit it here.
   Why: reuse, read-only, and the comparison is only fair against exactly the reported model. Its prior is fit on
   training seasons, so its training predictions are partly in-sample; all part 1 scores are on test seasons.
4. **Luck adjustment (d): rookie finishing = (goals minus expected goals) per 60, all situations, one coefficient per
   position group, no intercept, minutes-weighted, fit on training seasons.** Alternatives: shooting % minus league
   average, a shrunk shooting talent model. Why: it is the plan's "shooting % vs expected-goals-based finishing" in the
   units GAR uses; no intercept so (d) can't win by fixing a general bias that has nothing to do with luck.
5. **Breakout = z above 1.2816 (the top of notebook 18's 80% range), miss size sqrt(a + b / minutes) fit on
   training year 2 rows.** Alternatives: a fixed GAR/60 jump, the top 10% by rank. Why: fixed in advance, fair to
   players with few minutes (whose seasons swing more), and it ties to the project's own ranges. Expected base rate
   10%; observed 8.2% (train) and 10.0% (test).
6. **Flag threshold: probability 0.20 (twice the base rate).** Alternative: choose it on training seasons. Why: fixed
   in advance; AUC, average precision and the Brier score don't depend on a threshold anyway.
7. **Part 2 primary = notebook 18 on test seasons; secondary = notebook 15 on all seasons.** Why: on training
   seasons notebook 18's draft coefficient was fit on these same players, which would hide a tier pattern; notebook 15
   has no draft input at all.
8. **Part 3: the same rows for both models (20+ games now and next season); outcomes standardized within F and D;
   unweighted least squares; bootstrap by player refitting both models together.** Alternatives: weighting by minutes,
   seemingly unrelated regressions, separate rows per model. Why: a fair comparison needs identical rows and inputs;
   the joint bootstrap gives an honest interval for the difference.
9. **Comparison (B), the exchange rate, alongside (A).** Why: next season's GAR/60 is much noisier than ice time, and
   standardizing a noisy outcome shrinks every coefficient, so (A) alone tilts toward "anchoring". (B) cancels that.
10. **Notebook 15's walk-forward talent as the key sensitivity control (Ryan's addition); never notebook 18's.** As
    Ryan specified: notebook 18's prior contains draft position.
11. **Added after the first run:** the signals table by position (pooling F and D inflated shooting % from about
    0.23 to 0.51; the project learned this once before), and the standard deviations and minutes translation in
    section 6 of the notebook. Both are labeled in the notebook. Also added after the first run, because it was in
    the plan but had been left out of the first draft of the code: the stricter-rookie-rule sensitivity (section 8b).
    Nothing else changed between the first run and the saved run; the earlier outputs are identical.
12. **Disclosure:** while planning (before the plan was written), simple counts of rookies and draft tiers were
    looked at. No outcome was looked at.
13. **Kasper and Finnie lines from NHL sources** (profiles, boxscores); their 2026-27 GAR/60 so far and projections
    from the newest weekly forecast entry (Dec 7). Finnie's (c) is the preseason projection
    (`forecast.current_projections`, asserted equal to the forecast entry's value).
14. **Tests: the public tier plus the new test file, not the private or local tiers.** Why: the local tier runs
    notebooks 36 and 37 (this run must not execute notebooks 01-38), and a private test rebuilds update caches; the new
    module touches nothing they cover.
15. **Literature checking.** Pages were opened through a web-reading helper (a subagent that only reads pages). Two
    PDFs (Staw and Hoang, Farah's thesis) came back as raw PDF bytes and were saved by the web tool in this session's
    tool folder outside the repo; no PDF library is installed, so their text was pulled out with a 20-line script
    (zlib) rather than installing anything. Nothing was saved in the repo.
16. **Charts inline only** (no image files), and doc additions: a CLAUDE.md entry, a README row for notebook 39,
    and two existing README lines updated ("01-38" to "01-39" in the repo tree, and the research module list).
17. **The Farah and Baker details** (N = 219, 0.74 minutes, 3.1%) come from the dissertation chapter of the same
    title; the journal version is paywalled, and only its abstract was read.

## 9. Limitations

- **Observational.** Part 3 can show a pattern, not a cause. See the confounders in section 4.
- **GAR/60 is noisy, and its defense part is weak** (README). Notebook 15's smoother control helps with noise, not
  with what GAR/60 can't see.
- **Ice time is all situations.** Power-play and penalty-kill roles are mixed in; 5-on-5 ice time would be cleaner.
- **Missing data:** no linemates or opponents (no shift data), no injuries, contracts, waiver status or coach
  changes. Team depth is a rough stand-in (final team only, as in the WAR table).
- **Selection:** part 2 and part 3 only see players who played enough. The dropout table shows this matters most for
  later picks.
- **Small test samples for breakouts** (31 test breakouts): even a real but weak signal could be missed.
- **Many comparisons.** Five tiers, several sensitivities: a few intervals will exclude zero by chance (part 2's
  rounds 2-3 is the likely example).
- **MoneyPuck's expected goals** drive the finishing measures; another xG model could shift them slightly.
- **2026-27 is partial.** Kasper's and Finnie's 2026-27 numbers are early-season values.
- **The rookie rule** can call a player's year 2 something other than his Calder year 2.

## 10. Independent review

A fresh reviewer (a subagent that wrote none of this, read-only, told not to run any notebook) checked the branch
on Dec 11, 2026, after commit `5a1f063`, against five questions.

**What it checked and found in order:**

- **Citations:** it opened 13 sources. Titles, authors, years, venues and findings matched for Staw and Hoang (from
  the PDF's text: 241 players, 1980-1986 drafts, the three performance indices), Camerer and Weber, Leeds, Leeds and
  Motomura, Keefer, Farah and Baker (abstract), Farah's dissertation (the 3.1% and the sample size), Tingling, Masri
  and Martell, Schuckers, Schuckers and Argeris, both Hockey Graphs aging posts, JFresh, Gleeman and Szymborski. It
  could not find the 0.74-minute figure in its own text extraction of the dissertation; this run's extraction has it
  ("decreased playing time by 0.74 minutes per game", with the 95% interval -1.08 to -0.39).
- **Numbers:** every number in sections 3 to 8 matched the saved notebook. No mismatches. It also reproduced the
  planning-time count (1,414).
- **Plan vs. what ran:** section 0 is byte-identical to the plan commit `d77dd29`; every planned analysis ran; no
  cutoff changed.
- **Overclaiming:** everything is labeled exploratory, nulls are reported plainly, and "This first look does not show
  that anchoring exists" is stated.
- **Hard limits:** `main` equals `origin/main` (`31bf2c3`); all commits are only on `auto-run-4`; nothing under
  `data/` or `app_data/` changed; `src/` add-only; notebooks 01-38 untouched; no em dashes; no write calls in the new
  code; no per-player MoneyPuck columns printed. The new tests pass. Code checks (rookie rule, age, draft coding, the
  breakout formula, the bootstrap, signs, the notebook 15 control's seasons) found no bug.

**Verdict:** 0 must-fix, 3 should-fix, about 9 nits; "sound".

**Fixed after the review (all of them):**

1. *Should-fix:* section 8b (the stricter-rookie-rule sensitivity) was added after the first run but wasn't labeled
   that way in the notebook. Now labeled in the notebook's section 8b and listed in section 9. The notebook was rerun
   fresh; every output is identical.
2. *Should-fix:* this section was a placeholder. Filled in.
3. *Should-fix:* wording that sounded causal: "a pick-10 player gets 0.75 more minutes" is now "the model predicts",
   called an association; the Finnie sentence no longer reads anchoring into one player; the hockey check is now
   described as a check on the yardstick, not on the nulls.
4. *Nits:* "rebuilt exactly" now says "matched to 1e-4" (report and notebook), with notebook 15's and 18's errors
   labeled; "3.5 to 4" is now "3.5 and 4.1"; the five-tier multiple-testing sentence is more precise and mentions the
   secondary table's rounds 2-3 result; the 929 vs 787 rows are explained; Staw and Hoang's sample filter ("received
   contracts and played at least two years") is added; an example not in Camerer and Weber's abstract is removed;
   "best-designed" (a judgement) is reworded; the JFresh heading now matches what the page covers; the extras beyond
   the plan ("6 + 1", the notebook 15 survival model) are labeled in the report; the two edited README lines are
   disclosed in Decisions.

## 11. Learn it later (interview questions)

**Part 1: prediction**
1. Why does a model that "regresses to the mean" predict year 2 better than simply repeating the rookie year, and
   what decides how hard to regress?
2. A rookie shot 20% on 100 shots. Why is his shooting % a weak signal, and how would you estimate how much of it
   is skill (hint: the year-to-year correlation, or a beta-binomial model)?
3. Your breakout flag has an AUC of 0.6 but a precision of 15%. Is that useful to a team? What does the base rate
   have to do with it?

**Part 2: the sophomore slump**
1. Explain regression to the mean with a coin-flip example, and why it makes almost any group selected for a great
   year 1 look worse in year 2.
2. Why is "observed change minus predicted change" a better slump test than "observed change", and what does the
   300-minute filter do to it (survivorship)?
3. If high picks beat their projections in year 2 while low picks don't, name two explanations that aren't
   psychology.

**Part 3: anchoring**
1. Staw and Hoang (1995) found high picks got more minutes after controlling for performance. Why might that be
   rational rather than a bias (Camerer and Weber's point), and how does comparing an ice time model with a
   performance model address it?
2. What is errors-in-variables bias? Why does a noisy performance control push real skill into the draft
   coefficient, and why does a three-season, regressed control help?
3. Observational data can't prove anchoring. Describe a design that gets closer to causal (regression discontinuity
   at a draft cutoff, as Leeds, Leeds and Motomura and Keefer did), and what it would need in hockey.

## 12. Commits and how to check this run

All on branch `auto-run-4` (nothing pushed, nothing merged):

1. `d77dd29` the pre-registered plan (notebook 39, markdown only).
2. `f676fee` `src/young_players.py` and `tests/test_young_players.py` (made-up data only, runs on GitHub).
3. `2168faa` and `4b34e22` the notebook's code and outputs (fresh nbconvert runs).
4. `5a1f063` this report, the CLAUDE.md entry and the README rows.
5. The review fixes (the last commit on the branch).

To check it yourself:

```bash
git log --oneline main..auto-run-4
```

```bash
git diff main..auto-run-4 --stat
```

```bash
/opt/anaconda3/envs/hockey/bin/python -m pytest tests/test_young_players.py -q
```

To rerun the notebook without changing the saved copy (about 2 minutes):

```bash
cd ~/Documents/hockey-war/notebooks && /opt/anaconda3/envs/hockey/bin/jupyter nbconvert --to notebook --execute --output-dir /tmp/nb39-check 39_young_players.ipynb
```

**Ryan's next steps:** read section 7 and decide whether part 3 becomes the full study; if it does, the first new
data it needs (shift charts, injuries) is a new download and needs your OK. Review the branch in VS Code and commit
or merge as you like.
