"""
One shared dictionary of plain-language definitions, for every stat the site shows (Autonomous Run 2, step 1).

Written for readers who don't follow hockey. Every page takes its hover text (table headers, card labels, compare
rows, goalie stats) from here, so a stat means the same thing everywhere and a test can check that nothing on the
site is missing an explanation.

The Latest forecast entries (HELP, PPG_HELP, the report card's ACC_HELP and METHOD_HELP) moved here unchanged from
app_pages/latest_forecast.py.

Some labels mean different things in different places ("G" is goals so far on the Latest forecast, but simulated
goals on the Simulator). Those get a context: help_for("G", "sim") looks up "sim:G" first, then "G".

Safe for the live site: standard library only.
"""

# ---------------------------------------------------------------------------
# Latest forecast (moved unchanged from app_pages/latest_forecast.py)
# ---------------------------------------------------------------------------
HELP = {
    "Record": "Wins, regulation losses and overtime or shootout losses (W-L-OTL) in the real NHL standings right now",
    "Pts": "Points in the real NHL standings right now",
    "GP": "Games played",
    "Points so far": "Points earned in the games played so far (as of the forecast date)",
    "Projected points": "Average final points over the simulated seasons (real points so far + the simulated rest)",
    "10th to 90th": "8 simulated seasons in 10 end between these point totals",
    "Playoffs": "Odds this team makes the playoffs (top 3 in its division or one of 2 wild cards in its conference)",
    "Division": "Odds this team finishes first in its division",
    "Presidents'": "Odds this team wins the Presidents' Trophy, given to the team with the most regular-season points",
    "Points change": "Change in projected final points since the previous weekly forecast",
    "Playoff % change": "Change in playoff odds since the previous weekly forecast, in percentage points",
    "Player": "Player name",
    "Goalie": "Goalie name",
    "Team": "The player's team",
    "Pos": "Position: C center, L left wing, R right wing, D defenseman, G goalie",
    "Age": "Age this season",
    "Preseason OVR": "Overall rating before the season (higher is better), from this site's model",
    "G": "Goals scored so far this season",
    "A": "Assists so far this season",
    "P": "Points so far this season (goals + assists)",
    "So far": "Goals, assists and points so far this season (G-A-P)",
    "Proj G": "Projected total goals at the end of the season (real so far + the simulated rest)",
    "Proj A": "Projected total assists at the end of the season (real so far + the simulated rest)",
    "Proj P": "Projected total points (goals + assists) at the end of the season",
    "G range": "8 simulated seasons in 10 end between these goal totals",
    "A range": "8 simulated seasons in 10 end between these assist totals",
    "P range": "8 simulated seasons in 10 end between these point totals",
}
PPG_HELP = ("Points per game. Analysts often use points per 60 minutes of ice time instead; this is the same rate "
            "converted to a typical game for this player. Computed as points per 60 x his minutes per game / 60, with "
            "minutes per game from the NHL's average ice time for him (a typical rookie's minutes if he has no NHL "
            "average yet).")
HELP["Pts/game (preseason)"] = PPG_HELP + " Preseason: as projected before the season."
HELP["Pts/game (updated)"] = PPG_HELP + " Updated: with this season's real goals and assists."

# The report card ("How accurate has this been?"), moved unchanged
ACC_HELP = {
    "log_loss": "How surprised the method was by the real results, on average: a confident miss costs a lot, a "
                "cautious one a little. Lower is better. Calling every game 50/50 scores 0.693.",
    "brier": "The average squared gap between the home team's win chance and what happened (1 if the home team won, "
             "in overtime or a shootout too, 0 if not). Lower is better. Calling every game 50/50 scores 0.250.",
    "hit_rate": "How often the team the method gave the better chance actually won. Higher is better.",
    "team_points_rmse": "For each team: its real standings points in the games since the entry, minus the points the "
                        "method expected from those same games. This is the typical size of that miss over the 32 "
                        "teams, in standings points. Lower is better.",
}
METHOD_HELP = {
    "forecast": "This site's weekly forecast: each player's rating updated with his real goals and assists so far, "
                "and each team's strength updated with its results so far.",
    "preseason": "The same simulation with the players' preseason ratings and the preseason team strengths. The "
                 "rosters (trades, players sitting out) and the real results so far are the entry's own.",
    "pace": "Each team's points percentage so far, turned into a win chance for each game (the log5 formula), plus "
            "home ice. It knows nothing about players.",
    "home_ice": "Every team equal; only home ice counts. The simplest possible guess.",
}
HELP.update({
    "grading:Method": "What each method knows is listed below the table",
    "grading:Games": "Real games played since the entry that this score uses",
    "grading:Minus the forecast": "This method's score minus the weekly forecast's, on the same resamples, with its 95% "
                                  "range. If the range includes 0, the two can't be told apart yet.",
    "grading:95% interval": "Bootstrap range: the score recomputed on 2,000 random resamples of the {unit}. A wide range "
                            "means there are still too few games to pin the score down.",
    "Photo": "The player's NHL photo",
})

# ---------------------------------------------------------------------------
# Goalie stats (Latest forecast Team and Players views; Autonomous Run 2, step 5)
# ---------------------------------------------------------------------------
SMALL_SAMPLE = " Small samples are noisy: a goalie with only a few games can look very good or very bad by luck."
HELP.update({
    "GS": "Games started: games he was in net when the game began",
    "W": "Wins: games his team won while he was the goalie of record",
    "L": "Losses in regulation (60 minutes) while he was the goalie of record",
    "OTL": "Losses in overtime or a shootout while he was the goalie of record (worth 1 standings point to his team)",
    "W-L-OTL": "His wins, regulation losses and overtime or shootout losses as the goalie of record",
    "Saves": "Shots on goal he stopped",
    "Shots against": "Shots on goal he faced (saves + goals on shots; the NHL counts a rare goal, like an own goal, as "
                     "a goal against without a shot)",
    "GA": "Goals against: goals scored on him",
    "SV%": "Save percentage: the share of shots on goal he stopped (saves / shots against). This season's league "
           "average is in the note under the table." + SMALL_SAMPLE,
    "GAA": "Goals against average: goals scored on him per 60 minutes he played. Lower is better, but it also "
           "depends a lot on his team's defense." + SMALL_SAMPLE,
    "GSAx": "Goals saved above expected: how many goals he kept out compared with an average goalie facing the same "
            "shots, using this site's expected-goals model (each shot's chance of going in from its distance, angle, "
            "shot type, rebounds and more). Above 0 = better than average." + SMALL_SAMPLE,
})

# ---------------------------------------------------------------------------
# The Almanac player card (labels as the card shows them; context "card")
# ---------------------------------------------------------------------------
PER60 = " Per 60 minutes of 5-on-5 play (both teams at full strength), so players with different ice time compare fairly."
HELP.update({
    "card:WAR": "Wins Above Replacement: how many extra wins he was worth compared with a replacement-level player "
                "(the kind of player any team could call up from the minors) in the same minutes.",
    "card:GP": "Games played this season",
    "card:G": "Goals (all situations)",
    "card:A": "Assists (all situations)",
    "card:P": "Points: goals + assists (all situations)",
    "card:TOI/GP": "Average ice time per game, in minutes:seconds",
    "card:Rank": "His rank by total WAR this season among players at his position, and among all skaters",
    "card:Draft": "Where he was picked in the NHL draft (undrafted players signed as free agents)",
    "card:Total WAR": "Wins Above Replacement: how many extra wins he was worth compared with a replacement-level "
                      "player (one any team could call up from the minors) in the same minutes. Offensive + defensive "
                      "+ other.",
    "card:Offensive WAR": "The part of his WAR from creating goals: shooting, finishing and setting up teammates.",
    "card:Defensive WAR": "The part of his WAR from preventing goals: how many fewer dangerous chances his team "
                          "allows with him on the ice than without him.",
    "card:Other WAR (pen + FO)": "The part of his WAR from penalties (drawing them minus taking them) and faceoffs.",
    "card:Goals": "Goals scored." + PER60,
    "card:Expected goals": "The goals an average shooter would score from his shots, based on each shot's distance, "
                           "angle and type. It measures how many good chances he gets." + PER60,
    "card:Shots on goal": "Shots that reached the goalie or went in." + PER60,
    "card:Finishing (G minus xG)": "Goals minus expected goals: more than 0 means he scored more than an average "
                                   "shooter would from the same chances." + PER60,
    "card:Primary assists": "The last pass (or touch) before a teammate's goal." + PER60,
    "card:All assists": "First and second assists on teammates' goals." + PER60,
    "card:Points": "Goals + assists." + PER60,
    "card:xGA/60 vs. team on bench": "How many fewer expected goals (dangerous chances, weighted by how likely each is "
                                     "to go in) the other team gets per 60 minutes with him on the ice than with him "
                                     "on the bench. More than 0 = his team defends better with him out there.",
    "card:On-ice xGA/60": "Expected goals against per 60 minutes with him on the ice. Mostly reflects his team and "
                          "his role, so it's shown for context, not rated.",
    "card:Hits": "Body checks he delivered." + PER60 + " A style stat: it describes how he plays, not how much he "
                 "helps.",
    "card:Blocked shots": "Opponents' shots he blocked with his body." + PER60 + " A style stat, not rated.",
    "card:Takeaways": "Times he took the puck away from an opponent." + PER60 + " Mostly tracks how often he is near "
                      "the puck, so it's a style stat.",
    "card:Giveaways": "Times he gave the puck away." + PER60 + " Players who carry the puck a lot (often stars) have "
                      "more, so it's a style stat.",
    "card:Takeaway share": "Takeaways / (takeaways + giveaways): whether his turnovers go his team's way. Rated only "
                           "from 2024-25 on, when the NHL changed how these are recorded.",
    "card:Penalties drawn (all)": "Penalties the other team took against him, in all situations, per 60 minutes. "
                                  "Each one gives his team a power play.",
    "card:Win probability added": "How much his goals changed his team's chance of winning, added up over the season "
                                  "(a tying goal late in a close game counts much more than a goal in a blowout).",
    "card:Expected WPA (from his shots)": "The win probability his shots were worth on average, given the moments he "
                                          "took them, before knowing whether they went in.",
    "card:Clutch vs. his own finishing": "Win probability added minus what his usual finishing would produce from "
                                         "the same shots. It doesn't repeat from season to season, so it's shown, not "
                                         "rated.",
    "card:Top skating speed (mph)": "His fastest skating speed this season, from the NHL's player tracking (EDGE).",
    "card:Bursts over 20 mph (per 60)": "How often he skates faster than 20 mph, per 60 minutes on the ice (NHL EDGE).",
    "card:Top shot speed (mph)": "His hardest shot this season, from the NHL's puck tracking (EDGE).",
    "card:Offensive zone time (EV)": "The share of his even-strength time spent in the offensive zone (hidden for "
                                     "now: it mostly reflects his team).",
    "card:Percentile": "Where he ranks among qualified players at his position this season: 90 means better than 90% "
                       "of them. Red = better, blue = worse, gray = style or team context (not a rating).",
    "card:Unblocked shots": "Shots on goal + missed shots + goals (shots that weren't blocked), all situations.",
    "card:Goals per unblocked attempt": "Goals / unblocked shot attempts (shots on goal + misses + goals). The NHL's "
                                        "shooting % divides by shots on goal only, so it reads higher.",
    "card:Attacking half": "Unblocked attempts from the half of the rink he attacks (the big map); the rest came from "
                           "his own half (the small map).",
    "card:Offensive zone shots": "Unblocked shots taken from inside the offensive zone (past the blue line).",
    "card:Shot map": "Where he shot from: each 3 ft square is colored by how many unblocked shot attempts he took from "
                     "there (the same colors for every player and season), and each goal is a dot. From the NHL's "
                     "play-by-play.",
})

# ---------------------------------------------------------------------------
# Simulator and Franchise tables (simulated seasons; context "sim")
# ---------------------------------------------------------------------------
HELP.update({
    "sim:Seed": "Playoff seed: 1-3 in the division, or the conference's first and second wild card (WC1, WC2)",
    "sim:Team": "Team",
    "sim:GP": "Games played (real games so far + simulated games, where both are shown)",
    "sim:W": "Wins",
    "sim:w": "Wins as the goalie of record",
    "sim:L": "Losses in regulation",
    "sim:OTL": "Losses in overtime or a shootout (worth 1 point)",
    "sim:PTS": "Standings points: 2 for a win, 1 for an overtime or shootout loss",
    "sim:GD": "Goal differential: goals scored minus goals allowed",
    "sim:G": "Goals in the simulated season (real goals so far included, where shown)",
    "sim:A": "Assists in the simulated season (real assists so far included, where shown)",
    "sim:P": "Points (goals + assists) in the simulated season",
    "sim:Real GP": "Real games played before the start date",
    "sim:Real G": "Real goals before the start date",
    "sim:Real A": "Real assists before the start date",
    "sim:Real P": "Real points before the start date",
    "sim:Sim GP": "Simulated games from the start date on",
    "sim:Sim G": "Simulated goals from the start date on",
    "sim:Sim A": "Simulated assists from the start date on",
    "sim:Sim P": "Simulated points from the start date on",
    "sim:Role": "Starter or backup: the backup starts the second night of back-to-backs and some other games",
    "sim:GAA": "Goals against average: goals allowed per 60 minutes (empty-net goals and shootouts left out; each start "
               "counts as 60 minutes)",
    "sim:Points": "Average final standings points over the simulated seasons",
    "sim:10th": "1 simulated season in 10 ends at or below this",
    "sim:90th": "1 simulated season in 10 ends at or above this",
    "sim:Playoffs %": "Share of simulated seasons in which the team makes the playoffs",
    "sim:Division %": "Share of simulated seasons in which the team wins its division",
    "sim:Presidents' %": "Share of simulated seasons in which the team has the league's most points",
    "sim:Avg rank": "Average league rank over the simulated seasons (1 = most points)",
    "sim:G 10th": "1 simulated season in 10 ends at or below this many goals",
    "sim:G 90th": "1 simulated season in 10 ends at or above this many goals",
    "sim:A 10th": "1 simulated season in 10 ends at or below this many assists",
    "sim:A 90th": "1 simulated season in 10 ends at or above this many assists",
    "sim:P 10th": "1 simulated season in 10 ends at or below this many points",
    "sim:P 90th": "1 simulated season in 10 ends at or above this many points",
    "sim:OVR": "Overall rating (higher is better), from this site's model",
    "sim:Call-up": "Yes if he starts the season outside the NHL roster (a call-up from the minors)",
    "sim:#": "Goal number in the simulated game (the engine has no goal times)",
    "sim:Scorer": "Who scored",
    "sim:Assist": "First assist",
    "sim:Assist 2": "Second assist",
    "sim:GA": "Goals against in this game (empty-net goals and shootouts left out)",
    "sim:Dec": "Decision: W win, L regulation loss, O overtime or shootout loss",
    "sim:Min": "Minutes played in this game",
    "sim:Change": "Change in OVR from now to next season",
    "sim:Aging part": "What his rating does with a season exactly at his projection (age, experience, his oldest season "
                      "leaving the three-season window)",
    "sim:Season part": "How this simulated season moved his rating",
    "sim:Season": "His simulated season line",
    "sim:Note": "Why his number may be special (no NHL minutes, a prospect, real games only, left the projection)",
    "sim:OVR now": "His overall rating today",
    "sim:Expected change": "Average change in OVR over the simulated seasons",
    "sim:% +3 or more": "Share of simulated seasons in which his OVR rises by 3 or more",
    "sim:% -3 or worse": "Share of simulated seasons in which his OVR falls by 3 or more",
    "sim:Projected points": "Average final standings points over the simulated seasons with your lineup; the change "
                            "is versus the model's own lineup, with twice its standard error (changes inside it are noise)",
    "sim:Playoffs": "Share of simulated seasons in which the team makes the playoffs",
    "sim:Record": "Wins, regulation losses and overtime or shootout losses (W-L-OTL) in this simulated season",
    "sim:Pace per 84": "Points so far scaled to a full 84-game season",
    "sim:GF-GA": "Goals for and goals against in this simulated season",
    "sim:Points (average)": "Average final standings points over the simulated seasons",
    "sim:Range (10th to 90th)": "8 simulated seasons in 10 end between these point totals",
    "sim:Player": "Player name",
    "sim:Goalie": "Goalie name",
    "sim:Pos": "Position: C center, L left wing, R right wing, D defenseman, G goalie",
    "sim:Age": "Age this season",
})

# ---------------------------------------------------------------------------
# The local Forecast page's ratings table (context "ratings"; local only)
# ---------------------------------------------------------------------------
HELP.update({
    "ratings:NHL / prospect": "NHL: played NHL minutes in the last three seasons. Prospect: hasn't yet.",
    "ratings:Status (opening night)": "Where he was on opening night: NHL roster, off the active roster, AHL, unsigned "
                                      "draft rights, ...",
    "ratings:2025-26 team": "His team last season",
    "ratings:OVR": "Overall rating (higher is better), EA NHL-style, from this site's projection",
    "ratings:WAR (full-time)": "Projected WAR if he played a full-time role's minutes",
    "ratings:WAR/60": "Projected WAR per 60 minutes on the ice",
    "ratings:WAR at 2025-26 min": "Projected WAR if he plays as many minutes as he did in 2025-26",
    "ratings:2025-26 min": "Minutes he played in 2025-26",
    "ratings:Draft": "The year he was drafted",
    "ratings:Pick": "His overall pick number in the draft",
    "ratings:2025-26 league": "The league he played in last season",
    "ratings:GP": "Games played in 2025-26",
    "ratings:Pts": "Points (goals + assists) in 2025-26",
})


def help_for(label, context=None):
    """The hover text for a label: context-specific first ("sim:G"), then the plain label, then the label without a
    trailing "(...)" ("Pts/game (updated)" has its own entry, "10th to 90th (points)" falls back to "10th to 90th").
    None if there is none."""
    label = str(label)
    keys = ([f"{context}:{label}", f"{context}:{label.split(' (')[0]}"] if context else []) + [label, label.split(" (")[0]]
    for k in keys:
        if k in HELP:
            return HELP[k]
    return None


def with_help(columns, config=None, context=None, strict=False):
    """
    st.dataframe column settings with a hover description on every column.
    columns: the table's column names (a DataFrame works too); config: existing settings to keep (each one is a dict,
    help is added to it); a column with no settings gets a plain Column with help. strict=True raises KeyError for a
    column with no entry (the tests use it); the pages pass strict=False, so a missing entry never breaks a page.
    """
    import os
    import streamlit as st
    strict = strict or os.environ.get("HOCKEY_HELP_STRICT") == "1"      # the tests turn this on
    cfg = dict(config or {})
    names = list(columns.columns) if hasattr(columns, "columns") else list(columns)
    for c in names:
        current = cfg.get(c)
        shown = current.get("label") if isinstance(current, dict) and current.get("label") else c   # what the header says
        tip = help_for(shown, context)
        if tip is None:
            if strict:
                raise KeyError(f"no help entry for column {shown!r} (context {context!r})")
            continue
        if current is None:
            cfg[c] = st.column_config.Column(help=tip)
        elif isinstance(current, dict) and not current.get("help"):
            cfg[c] = {**current, "help": tip}
    return cfg
