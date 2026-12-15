"""
The automatic roster step of the weekly refresh (Autonomous Run 5; scripts/weekly.py --auto runs it before notebook 29).

Notebook 29 refuses to save when a player is playing for another NHL team than the roster file + the trades log say
(its list 4a). By hand, Ryan then adds a row to data/trades_2026-27.csv. This module does that for the clear cases:

  1. download the new score days and boxscores (the same two functions and folders notebook 29 uses, so notebook 29
     finds them already saved);
  2. find the roster changes with refresh.roster_drift, the function behind list 4a (the rule isn't rewritten here);
  3. one clear move -> a new row in the trades log, id A1, A2, ... ("A" = added automatically);
  4. anything unclear -> change NOTHING and say who and what to do (NeedsRyan);
  5. players on no NHL roster (call-ups, list 4b) are only reported, as in notebook 29 (Ryan's choice, Dec 15, 2026),
     unless one has played for two or more NHL teams;
  6. take a player off data/sit_out_2026-27.csv once he has played after his "since" date. Nobody is ever added.

Both files are copied to logs/ first. Lines that don't change stay byte for byte the same.

Why a second move stops: lineups.apply_trades can't apply two rows for one player (it raises an error), and changing his
old row would change how earlier forecast entries are replayed.
"""
import calendar
import csv
import io
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

import edge_data as E
import refresh as R
from season import OPENING_NIGHT

TRADES, SIT_OUT, ACK = "trades_2026-27.csv", "sit_out_2026-27.csv", "drift_ack_2026-27.csv"
ROSTERS, BUNDLE_PLAYERS = "rosters_2026-27.csv", "simulator_2026-27/players.csv"
TRADE_COLS = ["trade_id", "date", "playerId", "name", "from_team", "to_team", "note"]
AUTO_NOTE = "auto-logged from NHL boxscores (first game with new team); trade or waiver not known"


class NotReady(RuntimeError):
    """Last night's games aren't all final, or a boxscore is missing: try again later."""


class NeedsRyan(RuntimeError):
    """At least one roster change isn't clear. Nothing was changed. .problems: a list of Problem."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("; ".join(f"{p.name}: {p.why}" for p in problems))


@dataclass
class Problem:
    playerId: int
    name: str
    why: str            # what is unclear
    todo: str           # what Ryan should do


@dataclass
class Result:
    moves: list = field(default_factory=list)       # dicts with TRADE_COLS
    returned: list = field(default_factory=list)    # dicts: playerId, name, since, first_game
    callups: list = field(default_factory=list)     # dicts: playerId, name, team, first_game (everyone on list 4b)
    new_callups: list = field(default_factory=list)  # the ones whose first game was in the last 7 days
    warnings: list = field(default_factory=list)    # plain sentences
    backups: list = field(default_factory=list)     # paths

    def lines(self):
        """What changed, in plain English (for the log and the phone)."""
        out = [f"Roster: {m['name']} {m['from_team']} to {m['to_team']} (first game {m['date']}, saved as {m['trade_id']})"
               for m in self.moves]
        out += [f"Back from the sit-out list: {r['name']} (played {r['first_game']}). Hurt again? Ask Claude to put the player back" for r in self.returned]
        return out


# ---------------------------------------------------------------------------
# 1. This week's games (the same downloads as notebook 29, section 2)
# ---------------------------------------------------------------------------
def weekly_boxscores(data_dir, evidence):
    """Download what's new and return every player-game line through `evidence`. Raises NotReady if a day isn't
    complete or a boxscore is missing (notebook 29 would stop for the same reason)."""
    raw = Path(data_dir) / "schedule_raw" / "2026-27"
    not_saved = E.download_score_days(R.day_range(OPENING_NIGHT, evidence), raw / "days")
    results = E.score_day_results(raw / "days")
    final_ids = results.loc[results["final"] & (results["date"] <= evidence), "game_id"].tolist()
    failed = E.download_boxscores(final_ids, raw / "boxscores")
    box = E.boxscore_lines(raw / "boxscores")
    box = box[box["game_id"].isin(final_ids)]
    missing, _ = R.missing_boxscores(results, box, evidence)
    empty = [d for d in R.day_range(OPENING_NIGHT, evidence) if (raw / "days" / f"{d}.json").exists()
             and "games" not in json.loads((raw / "days" / f"{d}.json").read_text(encoding="utf-8"))]
    if empty:                                           # a 404 from the NHL is saved as a day without games: never trust it
        raise RuntimeError(f"the saved NHL scores for {empty} are empty, so games could be missing")
    if not_saved:
        raise NotReady(f"days not complete yet (a game wasn't final, or the NHL's site didn't answer): {not_saved}")
    if failed or len(missing):
        raise NotReady(f"final games without a boxscore: {sorted(set(failed) | set(missing['game_id']))}")
    return box


# ---------------------------------------------------------------------------
# 2. Which roster changes are clear
# ---------------------------------------------------------------------------
def played(box, player_id, through):
    """One player's real games (ice time above 0) through a date, in order."""
    b = box[(box["playerId"] == player_id) & (box["date"] <= through) & (box["toi"] > 0)]
    return b.sort_values(["date", "game_id"])


def team_runs(games):
    """The teams he has played for, in order, with the first and last date: [("BUF", first, last), ("NYR", ...)]."""
    runs = []
    for d, t in zip(games["date"], games["team"]):
        if runs and runs[-1][0] == t:
            runs[-1] = (t, runs[-1][1], d)
        else:
            runs.append((t, d, d))
    return runs


def next_id(trades, letter="A"):
    nums = [int(m.group(1)) for x in trades["trade_id"].astype(str) if (m := re.fullmatch(letter + r"(\d+)", x))]
    return max(nums, default=0) + 1


def csv_row(values):
    """One CSV line without its line break; a field is quoted only when it needs to be."""
    f = io.StringIO()
    csv.writer(f, lineterminator="").writerow(values)
    return f.getvalue()


def paste(file, values):
    """How to add a row by hand, with the row alone on its line so it can be copied."""
    return (f"On your Mac, open data/{file} in VS Code, go to the end of the last line, press Enter, paste this, and save:\n"
            f"{csv_row(values)}")


def find_moves(box, rosters, trades, bundle_ids, ack_ids, evidence):
    """(moves, callups, problems). moves: rows for the trades log. Reads only."""
    blocking, offroster, _ = R.roster_drift(box, rosters, trades, evidence, ack_ids)
    full_name = rosters.drop_duplicates("playerId").set_index("playerId")["name"]
    nhl = set(rosters["team_opening_night"].dropna())
    logged = trades.groupby("playerId")["trade_id"].last()
    moves, problems, number = [], [], next_id(trades)
    waiver, trade = next_id(trades, "W"), f"T{next_id(trades, 'T')}"

    for r in blocking.itertuples():
        pid = int(r.playerId)
        name = full_name.get(pid, r.name)
        runs = team_runs(played(box, pid, evidence))
        teams = [t for t, _, _ in runs]
        now, first = runs[-1][0], runs[-1][1]
        accept = paste(ACK, [pid, name, f"plays for {now} since {first}; not modeled yet"]) \
            + f"\nThe forecast then keeps counting the player for {r.roster_team}."
        by_hand = "Check the move on nhl.com first. " \
            + paste(TRADES, [f"W{waiver}", first, pid, name, r.roster_team, now, f"date = first game with {now}"]) \
            + f"\nIf it was a trade, not a waiver claim, write {trade} instead of W{waiver}."
        if pid in logged.index:
            problems.append(Problem(pid, name, f"moved again (already in the trades file as {logged[pid]}, now plays "
                                               f"for {now}). The simulator can't handle two moves of one player yet", accept))
        elif pid not in bundle_ids:
            problems.append(Problem(pid, name, f"plays for {now}, but the forecast doesn't know this player", accept))
        elif now not in nhl:
            problems.append(Problem(pid, name, f"the boxscores list team {now}, which isn't one of the 32 NHL teams", accept))
        elif teams not in ([now], [r.roster_team, now]):
            problems.append(Problem(pid, name, f"more than one move: the boxscores show {' then '.join(teams)}, and the "
                                               f"roster file says {r.roster_team}", by_hand))
            waiver += 1
        elif first < OPENING_NIGHT or first != r.first_game_with_team_now or (len(runs) == 2 and runs[0][2] >= first):
            problems.append(Problem(pid, name, f"the dates don't fit: last game with {teams[0]} on {runs[0][2]}, first "
                                               f"game with {now} on {first}", by_hand))
            waiver += 1
        else:
            moves.append(dict(zip(TRADE_COLS, [f"A{number}", first, pid, name, r.roster_team, now, AUTO_NOTE])))
            number += 1

    callups = []
    for r in offroster.itertuples():
        pid = int(r.playerId)
        runs = team_runs(played(box, pid, evidence))
        callups.append({"playerId": pid, "name": full_name.get(pid, r.name), "team": r.team_now, "first_game": runs[0][1]})
        if len({t for t, _, _ in runs}) > 1 and pid not in set(ack_ids):
            problems.append(Problem(pid, callups[-1]["name"],
                                    f"is on no NHL roster in our files and has played for {' then '.join(t for t, _, _ in runs)}",
                                    paste(ACK, [pid, callups[-1]["name"], "on no roster; two NHL teams; not modeled"])
                                    + "\nThe forecast then goes on without this player."))
    return moves, callups, problems


# ---------------------------------------------------------------------------
# 3. Who is back from the sit-out list
# ---------------------------------------------------------------------------
def since_date(text):
    """The last day that "since" can mean: 2026-11-05 -> itself; 2026-11 -> 2026-11-30. None if it isn't a date.
    (A month alone counts from its end, so a game played before the absence is never taken for a comeback.)"""
    text = str(text).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}", text):
            y, m = int(text[:4]), int(text[5:])
            return date(y, m, calendar.monthrange(y, m)[1]).isoformat()
        return date.fromisoformat(text).isoformat()
    except (ValueError, calendar.IllegalMonthError):
        return None


def find_returned(box, sit_out, evidence):
    """(returned, warnings): listed players with a game after their "since" date."""
    back, warnings = [], []
    for r in sit_out.itertuples():
        cutoff = since_date(r.since)
        if cutoff is None:
            warnings.append(f"{r.name} is on the sit-out list with an unreadable \"since\" date ({r.since}), so the "
                            f"refresh can't tell when the player is back. Write it as 2026-12-05 in data/{SIT_OUT}.")
            continue
        g = played(box, int(r.playerId), evidence)
        g = g[g["date"] > cutoff]
        if len(g):
            back.append({"playerId": int(r.playerId), "name": r.name, "since": r.since, "first_game": g["date"].iloc[0]})
    return back, warnings


# ---------------------------------------------------------------------------
# 4. Changing the two files
# ---------------------------------------------------------------------------
def with_rows(text, rows):
    """The file's text plus new lines at the end (adds the missing line break the hand-edited file may lack)."""
    if not rows:
        return text
    end = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith("\n"):
        text += end
    return text + "".join(csv_row([m[c] for c in TRADE_COLS]) + end for m in rows)


def without_players(text, ids):
    """The file's text minus the lines of these playerIds; every other line is unchanged."""
    if not ids:
        return text
    lines = text.splitlines(keepends=True)
    col = next(csv.reader([lines[0]])).index("playerId")
    keep = [lines[0]]
    for line in lines[1:]:
        cells = next(csv.reader([line]), [])
        if not (len(cells) > col and cells[col].strip() in {str(i) for i in ids}):
            keep.append(line)
    return "".join(keep)


def read_text(path):
    return Path(path).read_bytes().decode("utf-8")        # bytes, so line endings stay as they are


def write_atomic(path, text, scratch):
    """Written to logs/ first, then one rename, so the file is never half written (and no stray file lands in data/)."""
    tmp = Path(scratch) / (Path(path).name + ".partial")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


def run(data_dir, logs_dir, today, boxscores=weekly_boxscores, stamp=None):
    """
    The whole step. Returns a Result; raises NotReady or NeedsRyan with neither file changed.
    boxscores(data_dir, evidence) -> player-game lines: the tests pass a fake, so nothing is downloaded.
    """
    data_dir, logs_dir = Path(data_dir), Path(logs_dir)
    evidence = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    tpath, spath = data_dir / TRADES, data_dir / SIT_OUT
    box = boxscores(data_dir, evidence)

    logs_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now().strftime("%Y-%m-%d_%H%M%S")
    res = Result()
    for p in (tpath, spath):
        if p.exists():
            copy = logs_dir / f"backup_{stamp}_{p.name}"
            shutil.copy2(p, copy)
            res.backups.append(copy)

    trades = pd.read_csv(tpath)
    rosters = pd.read_csv(data_dir / ROSTERS)
    bundle_ids = set(pd.read_csv(data_dir / BUNDLE_PLAYERS, usecols=["playerId"])["playerId"])
    ack = pd.read_csv(data_dir / ACK)["playerId"].tolist() if (data_dir / ACK).exists() else []
    sit = pd.read_csv(spath, dtype={"since": str}) if spath.exists() else pd.DataFrame(columns=["playerId", "name", "since"])

    res.moves, res.callups, problems = find_moves(box, rosters, trades, bundle_ids, ack, evidence)
    if problems:
        raise NeedsRyan(problems)
    res.returned, res.warnings = find_returned(box, sit, evidence)
    week_ago = (date.fromisoformat(evidence) - timedelta(days=6)).isoformat()
    res.new_callups = [c for c in res.callups if c["first_game"] >= week_ago]

    # Build both new texts and check them in memory before either file is touched
    old_t = read_text(tpath)
    new_t = with_rows(old_t, res.moves)
    old_s = read_text(spath) if spath.exists() else ""
    new_s = without_players(old_s, [r["playerId"] for r in res.returned])
    if new_t != old_t:
        after = pd.read_csv(io.StringIO(new_t))
        left, _, _ = R.roster_drift(box, rosters, after, evidence, ack)
        if list(after.columns) != TRADE_COLS or len(after) != len(trades) + len(res.moves) \
                or not after.iloc[:len(trades)].equals(trades) or len(left):
            raise RuntimeError(f"the new rows for data/{TRADES} didn't read back correctly; nothing was changed")
    if new_s != old_s and len(pd.read_csv(io.StringIO(new_s))) != len(sit) - len(res.returned):
        raise RuntimeError(f"data/{SIT_OUT} didn't read back correctly; nothing was changed")
    if new_t != old_t:
        write_atomic(tpath, new_t, logs_dir)
    if new_s != old_s:
        try:
            write_atomic(spath, new_s, logs_dir)
        except OSError:
            if new_t != old_t:
                write_atomic(tpath, old_t, logs_dir)        # all or nothing
            raise
    return res
