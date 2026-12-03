"""
The public simulator bundle: app_data/simulator/ (tracked in git), so the live site can run the Simulator tab and
the Franchise page.

Ryan's rule: the public repo may hold model outputs and NHL data only; never raw MoneyPuck numbers, never anything
in data/. The private bundle (data/simulator_2026-27/, notebooks 26-27) and the newest update cache (notebook 29)
are read, never changed. One thing in them is built from MoneyPuck: last season's ice time per game, which sets
each player's minutes and coach score (notebook 23) and the league's minutes by lineup rank. Here it's rebuilt
from the NHL's own ice time (avgToi in the saved NHL profiles), which matches MoneyPuck's within half a second per
game for 99% of players. Everything else is copied bit for bit.

Before writing anything, three checks run in memory, and any failure stops the export:
  1. the procedure check: the same rebuild with MoneyPuck's ice time gives back the private numbers exactly
     (so the only difference is where the ice time comes from);
  2. every copied file is byte for byte the private one, and the draws decode to the private draws exactly;
  3. the allowlist: every file, column and key is on the lists below, and no name sounds like a raw MoneyPuck stat.

    import public_simulator as PS
    PS.export_public_simulator(DATA / "simulator_2026-27", DATA / "simulator_2026-27" / "updated" / "2026-11-30",
                               DATA / "trades_2026-27.csv", DATA / "sit_out_2026-27.csv", DATA, ROOT / "app_data" / "simulator")
"""
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 1. The allowlists
# ---------------------------------------------------------------------------
PLAYER_COLS = ["playerId", "name", "position", "team", "status", "group", "proj_war_60", "d_rank_prior",
               "natural_center", "in_pool", "toi_input", "toi_rule", "coach_score", "key1", "key2", "key3", "age",
               "draft_overall", "ovr", "pool_id"]
GAME_COLS = ["game_id", "date", "team", "playerId", "name", "position", "group", "goals", "assists", "toi",
             "goals_against", "decision"]                                     # NHL boxscores
CSV_COLS = {
    "players.csv": PLAYER_COLS,
    "schedule.csv": ["game_id", "date", "home", "away", "played", "home_goals", "away_goals", "last_period"],
    "scoring.csv": ["playerId", "g60", "a60", "source"],
    "real_games.csv": GAME_COLS,
    "trades.csv": ["trade_id", "date", "playerId", "name", "from_team", "to_team", "note"],
    "sit_out.csv": ["playerId", "name", "reason", "since"],
    "updated/current/evidence/real_games.csv": GAME_COLS,
    "updated/current/evidence/results.csv": ["game_id", "date", "home", "away", "home_goals", "away_goals",
                                             "last_period", "final", "schedule_state"],
}
JSON_KEYS = {
    "settings.json": ["season", "schedule_downloaded", "game", "late", "bonus", "slots", "share", "so_share",
                      "divisions", "draws", "lambda", "tiered", "own_weight"],
    "scoring.json": ["k", "mix", "picks", "rookie_shrink", "boxscores_through"],
    "updated/current/meta.json": ["evidence_through", "start", "version", "trades_applied", "sit_out", "seed",
                                  "n_sims", "draws", "built", "bundle_sha256", "exported", "ice_time"],
    "updated/current/bonus.json": None,                                        # team codes, checked separately
}
NPZ_ARRAYS = {"updated/current/draws.npz": ["playerId", "values", "offsets", "index"]}
FILES = list(CSV_COLS) + list(JSON_KEYS) + list(NPZ_ARRAYS)
# A second guard: names that sound like raw MoneyPuck stats are refused even if added to an allowlist by mistake.
# (Model WAR projections and NHL boxscore ice time are allowed: model outputs and NHL data.)
RAW_WORDS = ["xg", "xgoal", "corsi", "fenwick", "onice", "on_ice", "office", "off_ice", "icetime", "shift",
             "gamescore", "unblocked", "rebound", "danger", "flurry", "moneypuck", "usage", "_last", "i_f_"]
EXACT = {"float_precision": "round_trip"}

# Notebook 23's lineup choices (its printed "Settings used for 2026-27"), needed to rebuild the coach scores
COACH = {"F": (0.75, "R1"), "D": (0.75, "R1"), "G": (0.5, "R1")}
LOOKBACK = {"F": 2, "D": 1, "G": 2}
RECENT = [2023, 2024, 2025]
SEASON = 2026
REBUILT = ["toi_input", "toi_rule", "coach_score", "key1", "key2", "key3"]


def check_names(names, allowed, what):
    """Raise ValueError if a name isn't on the allowlist or sounds like a raw MoneyPuck stat."""
    names = list(names)
    extra = [n for n in names if allowed is not None and n not in allowed]
    risky = [n for n in names if any(w in str(n).lower() for w in RAW_WORDS)]
    if extra or risky:
        raise ValueError(f"{what}: not allowed in the public simulator bundle: "
                         + "; ".join(x for x in [f"not on the allowlist {extra}" if extra else "",
                                                 f"raw-stat words {risky}" if risky else ""] if x))
    return True


def check_public_simulator(files):
    """
    The allowlist check. files: {published path: bytes} (in memory) or a folder on disk. Every file must be on
    FILES, every CSV column / JSON key / npz array on its list, the team bonus keyed by 32 team codes.
    Raises ValueError on anything else; returns the list of files checked.
    """
    if not isinstance(files, dict):
        root = Path(files)
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
    unknown = [f for f in files if f not in FILES]
    missing = [f for f in FILES if f not in files]
    if unknown or missing:
        raise ValueError(f"public simulator bundle: unexpected files {unknown}, missing files {missing}")
    for f, b in files.items():
        if f in CSV_COLS:
            check_names(pd.read_csv(io.BytesIO(b), nrows=0).columns, CSV_COLS[f], f)
        elif f in JSON_KEYS:
            keys = json.loads(b).keys()
            if JSON_KEYS[f] is None:
                if len(keys) != 32 or not all(len(k) == 3 and k.isupper() for k in keys):
                    raise ValueError(f"{f}: expected 32 team codes, got {list(keys)[:5]}...")
            else:
                check_names(keys, JSON_KEYS[f], f)
        else:
            with np.load(io.BytesIO(b)) as z:
                check_names(z.files, NPZ_ARRAYS[f], f)
    return sorted(files)


# ---------------------------------------------------------------------------
# 2. NHL ice time from the saved profiles (no download)
# ---------------------------------------------------------------------------
def _seconds(t):
    """'20:11' -> 1211 (None when the NHL has no ice time, as before 1997-98)."""
    if not t or ":" not in str(t):
        return None
    m, s = str(t).split(":")
    return int(m) * 60 + int(s)


def nhl_usage_table(profile_dirs):
    """
    The same table as lineups.usage_table, built from the NHL's season totals in the saved player profiles
    (regular season, NHL only): one row per player-season, a traded player's teams combined under his last team.
    Skaters: all_toi = avgToi x games, usage = minutes per game. Goalies: usage = games per 82.
    profile_dirs: folders of <playerId>.json; the first folder that has a player wins (put the newest first).
    """
    from lineups import FULL_GAMES, season_games
    rows, seen = [], set()
    for d in profile_dirs:
        for f in sorted(Path(d).glob("*.json")):
            pid = int(f.stem)
            if pid in seen:
                continue
            seen.add(pid)
            j = json.loads(f.read_text())
            pos = j.get("position")
            name = f"{j.get('firstName', {}).get('default', '')} {j.get('lastName', {}).get('default', '')}".strip()
            for s in j.get("seasonTotals", []):
                if s.get("leagueAbbrev") != "NHL" or s.get("gameTypeId") != 2:
                    continue
                sec = _seconds(s.get("avgToi"))
                gp = s.get("gamesPlayed", 0) or 0
                rows.append({"playerId": pid, "season": s["season"] // 10000, "seq": s.get("sequence", 0),
                             "name": name, "team": s.get("teamName", {}).get("default"), "position": pos,
                             "games_played": gp, "toi": None if sec is None else sec * gp / 60})
    n = pd.DataFrame(rows).sort_values(["playerId", "season", "seq"])
    u = (n.groupby(["playerId", "season"])
         .agg(name=("name", "last"), team=("team", "last"), position=("position", "last"),
              games_played=("games_played", "sum"), all_toi=("toi", lambda x: x.sum(min_count=1)))
         .reset_index())
    u["group"] = np.where(u["position"] == "G", "G", np.where(u["position"] == "D", "D", "F"))
    sk = u["group"] != "G"
    u["usage"] = np.where(sk, u["all_toi"] / u["games_played"].where(u["games_played"] > 0),
                          u["games_played"] * FULL_GAMES / season_games(u["season"]))
    u["fo_60"] = np.nan
    return u[["playerId", "season", "name", "team", "position", "group", "games_played", "all_toi", "usage", "fo_60"]]


# ---------------------------------------------------------------------------
# 3. Rebuilding the minutes from a usage table (notebook 23's steps)
# ---------------------------------------------------------------------------
def rebuild_minutes(players, settings, usage, experience):
    """
    players.csv and settings.json with every ice-time input rebuilt from `usage` (lineups.usage_table's columns):
    each pool player's usage (with notebook 23's lookback), the rookie defaults, toi_input / toi_rule /
    coach_score / key1-3 (lineups.coach_scores with notebook 23's choices), the league's minutes by lineup rank
    (slots) and the starter's share. Returns (players without usage_last / gp_last, settings, rookie defaults).
    """
    import lineups as L
    defaults = L.rookie_defaults(usage, experience, RECENT)
    p = players.copy()
    pool = p[p["in_pool"]].copy()
    pool["usage_last"] = L.usage_by_group(usage, pool, SEASON, LOOKBACK)
    scored = L.coach_scores(pool.drop(columns=REBUILT), COACH, defaults)
    for c in REBUILT:
        p.loc[pool.index, c] = scored[c].to_numpy()
    slots = L.scaled_slots(L.slot_minutes(usage, RECENT), L.team_minutes(usage, RECENT)).reset_index()
    st = dict(settings)
    st["slots"] = [{"group": r["group"], "rank": int(r["rank"]), "raw": float(r["raw"]),
                    "scaled": float(r["scaled"])} for _, r in slots.iterrows()]      # NaN beyond the dressed ranks, as in the private file
    st["share"] = float(L.starter_share(usage, RECENT)[1])
    return p.drop(columns=[c for c in ["usage_last", "gp_last"] if c in p]), st, defaults


def _same(a, b, tol=0.0):
    """Two columns equal (NaN = NaN); numbers within tol."""
    a, b = pd.Series(a).reset_index(drop=True), pd.Series(b).reset_index(drop=True)
    numeric = pd.api.types.is_numeric_dtype
    if not (numeric(a) and numeric(b)) or pd.api.types.is_bool_dtype(a):
        return bool(((a.astype(object) == b.astype(object)) | (a.isna() & b.isna())).all())
    a, b = a.astype(float).to_numpy(), b.astype(float).to_numpy()
    with np.errstate(invalid="ignore"):                                          # inf - inf
        return bool(np.all((a == b) | (np.abs(a - b) <= tol) | (np.isnan(a) & np.isnan(b))))


def _slots(slots):
    return pd.DataFrame(slots).set_index(["group", "rank"])[["raw", "scaled"]]


def _slots_equal(a, b):
    a, b = _slots(a), _slots(b)
    return a.index.equals(b.index) and _same(a["raw"], b["raw"]) and _same(a["scaled"], b["scaled"])


def procedure_check(players, settings, mp_usage, experience, tol=1e-12):
    """Check 1: rebuilding with MoneyPuck's ice time (what notebook 23 used) gives back the private numbers.
    Coach scores to 1e-12 (the private CSV rounds the last digit); slots and the starter's share exactly."""
    p2, s2, _ = rebuild_minutes(players, settings, mp_usage, experience)
    bad = [c for c in REBUILT if not _same(p2[c], players[c], tol)]
    if not _slots_equal(s2["slots"], settings["slots"]):
        bad.append("slots")
    if s2["share"] != settings["share"]:
        bad.append("share")
    if bad:
        raise ValueError(f"procedure check failed: rebuilding with MoneyPuck ice time doesn't give back {bad}")
    return True


# ---------------------------------------------------------------------------
# 4. The draws, stored compactly and losslessly
# ---------------------------------------------------------------------------
def encode_draws(z):
    """Each player's draws are resampled from a few hundred values: store those values once (float64) and a
    uint16 index per draw. Exact; about 30% smaller than the float64 matrix."""
    values, index, offsets = [], np.empty(z.shape, np.uint16), [0]
    for i, row in enumerate(z):
        u, inv = np.unique(row, return_inverse=True)
        values.append(u)
        index[i] = inv
        offsets.append(offsets[-1] + len(u))
    return np.concatenate(values), np.array(offsets, dtype=np.int64), index


def decode_draws(values, offsets, index):
    """The inverse of encode_draws: the full players x draws matrix, bit for bit."""
    return np.vstack([values[offsets[i]:offsets[i + 1]][index[i]] for i in range(len(index))])


# ---------------------------------------------------------------------------
# 5. The export
# ---------------------------------------------------------------------------
def _csv(df):
    return df.to_csv(index=False).encode()


def _json(obj):
    return (json.dumps(obj, indent=1) + "\n").encode()


def build_public(bundle_dir, cache_dir, trades_path, sit_out_path, data_dir):
    """
    Every public file as bytes, {published path: bytes}, plus a report. Runs checks 1 and 2; check 3 (the
    allowlist) runs in export_public_simulator. Reads only.
    """
    from forecast import history_table
    from nhle import load_profiles
    from development import experience
    import lineups as L

    b, c, d = Path(bundle_dir), Path(cache_dir), Path(data_dir)
    players = pd.read_csv(b / "players.csv", **EXACT)
    settings = json.loads((b / "settings.json").read_text())

    # The inputs notebook 23 used (private, read here only to check and to know who was a rookie)
    sw, gw = pd.read_csv(d / "war_by_season_2008_2025.csv"), pd.read_csv(d / "goalie_war_2008_2025.csv")
    history = history_table(sw, gw)
    exp = experience(history, load_profiles(d / "bio_raw"), history[["playerId", "season"]])
    mp_usage = L.usage_table(sw, gw, pd.DataFrame(columns=["playerId", "season", "fo_60"]))
    procedure_check(players, settings, mp_usage, exp)                               # check 1

    nhl = nhl_usage_table([d / "current_raw" / "players", d / "bio_raw", d / "prospect_raw"])
    pub_players, pub_settings, defaults = rebuild_minutes(players, settings, nhl, exp)
    pub_players = pub_players[PLAYER_COLS]

    out = {"players.csv": _csv(pub_players), "settings.json": _json(pub_settings)}
    for f in ["schedule.csv", "scoring.csv", "scoring.json", "real_games.csv"]:
        out[f] = (b / f).read_bytes()                                               # copied bit for bit
    out["trades.csv"] = Path(trades_path).read_bytes()
    out["sit_out.csv"] = Path(sit_out_path).read_bytes()
    for f in ["evidence/real_games.csv", "evidence/results.csv", "bonus.json"]:
        out[f"updated/current/{f}"] = (c / f).read_bytes()

    with np.load(c / "draws.npz") as z:
        ids, draws = z["playerId"], z["z"]
    values, offsets, index = encode_draws(draws)
    if not np.array_equal(decode_draws(values, offsets, index), draws):              # check 2 (draws)
        raise ValueError("the compact draws don't decode to the private draws")
    buf = io.BytesIO()
    np.savez_compressed(buf, playerId=ids, values=values, offsets=offsets, index=index)
    out["updated/current/draws.npz"] = buf.getvalue()

    meta = json.loads((c / "meta.json").read_text())
    pub_meta = {k: meta[k] for k in ["evidence_through", "start", "version", "trades_applied", "sit_out", "seed",
                                     "n_sims", "built"]}
    pub_meta["draws"] = dict(meta["draws"], encoding="unique values + uint16 index (lossless)")
    from refresh import BUNDLE_FILES
    pub_meta["bundle_sha256"] = {f: hashlib.sha256(out[f]).hexdigest() for f in BUNDLE_FILES}
    pub_meta["exported"] = datetime.now().isoformat(timespec="seconds")
    pub_meta["ice_time"] = ("Players' minutes, coach scores and the league's minutes by lineup rank are rebuilt from "
                            "the NHL's own ice time (avgToi in the NHL player profiles).")
    out["updated/current/meta.json"] = _json(pub_meta)

    # Check 2: the copied files are the private ones, byte for byte (they were read straight from disk above);
    # the rebuilt players.csv differs from the private one only in the rebuilt columns.
    for col in [x for x in PLAYER_COLS if x not in REBUILT]:
        if not _same(pub_players[col], players[col]):
            raise ValueError(f"players.csv: column {col} changed, but only {REBUILT} may")

    pool = players["in_pool"]
    sk, gk = pool & (players["group"] != "G"), pool & (players["group"] == "G")
    diff = (pub_players.loc[sk, "toi_input"] - players.loc[sk, "toi_input"]).abs() * 60      # skaters: seconds per game
    gdiff = (pub_players.loc[gk, "toi_input"] - players.loc[gk, "toi_input"]).abs()          # goalies: games per 82
    report = {"files": {f: len(v) for f, v in sorted(out.items())},
              "total_bytes": sum(len(v) for v in out.values()),
              "toi_input_seconds_diff": {"median": float(diff.median()), "p99": float(diff.quantile(0.99)),
                                         "max": float(diff.max())},
              "goalie_games_per_82_diff": {"median": float(gdiff.median()), "max": float(gdiff.max())},
              "toi_rule_changed": int((pub_players.loc[pool, "toi_rule"] != players.loc[pool, "toi_rule"]).sum()),
              "rookie_defaults": {"private": {g: float(players.loc[pool & (players["toi_rule"] == "R1") & (players["group"] == g), "toi_input"].iloc[0])
                                              for g in "FDG"},
                                  "public": {g: float(v) for g, v in defaults.items()}},
              "share": {"private": settings["share"], "public": pub_settings["share"]},
              "slots_max_minutes_diff": float(np.nanmax(np.abs(_slots(pub_settings["slots"])["scaled"]
                                                               - _slots(settings["slots"])["scaled"]))),
              "evidence_through": meta["evidence_through"]}
    return out, report


def export_public_simulator(bundle_dir, cache_dir, trades_path, sit_out_path, data_dir, out_dir):
    """Build in memory, run all three checks, then write app_data/simulator/ (the files overwrite last week's;
    nothing is deleted). Returns the report."""
    out, report = build_public(bundle_dir, cache_dir, trades_path, sit_out_path, data_dir)
    check_public_simulator(out)                                                      # check 3
    root = Path(out_dir)
    for f, data in out.items():
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    if check_public_simulator(root) != sorted(out):                                  # what's on disk, again
        raise ValueError(f"{root} holds files other than the export's")
    return report
