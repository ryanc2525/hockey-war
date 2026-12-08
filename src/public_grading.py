"""
The public forecast report card: one small folder per grading run, app_data/grading/<results through>/ with
summary.csv and meta.json, tracked in git so the live site can show "How accurate has this been?".

What may be public: only scores of the weekly forecast (and of simple baselines) against real NHL results, the
number of games behind each score, and bootstrap intervals. No player rows, no ratings inputs, nothing from
MoneyPuck. Every column, method, metric and meta key is on an allowlist below; the raw-stat word guard from
public_forecast also applies. The private computing lives in src/grading.py (notebook 36).

pandas and the standard library only (plus public_forecast's guard), so the Latest forecast page can import it.

    import public_grading as PG
    got = PG.read_latest(ROOT / "app_data" / "grading")      # None if there is no grading yet
"""
import json
import math
from pathlib import Path

import pandas as pd

import public_forecast as PF

# ---------------------------------------------------------------------------
# 1. The allowlists
# ---------------------------------------------------------------------------
COLUMNS = ["entry", "method", "metric", "value", "lo", "hi", "n_games", "n_teams", "diff", "diff_lo", "diff_hi"]
METHODS = ["forecast", "preseason", "pace", "home_ice"]
METRICS = ["log_loss", "brier", "hit_rate", "team_points_rmse"]
META_KEYS = ["results_through", "created", "entries", "n_boot", "interval", "seed", "labels", "metric_labels",
             "lower_is_better", "notes", "git_commit"]
FILES = ["summary.csv", "meta.json"]
INT_COLS = ["n_games", "n_teams"]
NUM_COLS = ["value", "lo", "hi", "diff", "diff_lo", "diff_hi"]
DATE_CHARS = set("0123456789-")


def _is_date(s):
    return isinstance(s, str) and len(s) == 10 and set(s) <= DATE_CHARS and s[4] == "-" and s[7] == "-"


def check_public_grading(summary, meta):
    """Raise ValueError unless summary.csv and meta.json are exactly what may be public."""
    PF.check_public(summary.columns, COLUMNS, "grading summary.csv")
    if list(summary.columns) != COLUMNS:
        raise ValueError(f"grading summary.csv: columns must be exactly {COLUMNS}")
    PF.check_public(meta.keys(), META_KEYS, "grading meta.json")
    bad_m = sorted(set(summary["method"]) - set(METHODS))
    bad_k = sorted(set(summary["metric"]) - set(METRICS))
    if bad_m or bad_k:
        raise ValueError(f"grading summary.csv: unknown methods {bad_m} or metrics {bad_k}")
    if not all(_is_date(e) for e in summary["entry"]):
        raise ValueError("grading summary.csv: every entry must be a YYYY-MM-DD date")
    for c in INT_COLS:
        v = pd.to_numeric(summary[c], errors="coerce")
        if v.isna().any() or (v < 0).any() or (v != v.round()).any():
            raise ValueError(f"grading summary.csv: {c} must be whole numbers >= 0")
    for c in NUM_COLS:
        v = pd.to_numeric(summary[c], errors="coerce")
        if summary[c].notna().any() and v[summary[c].notna()].isna().any():
            raise ValueError(f"grading summary.csv: {c} must be numbers")
    if summary.duplicated(["entry", "method", "metric"]).any():
        raise ValueError("grading summary.csv: one row per entry, method and metric")
    if not _is_date(meta.get("results_through")):
        raise ValueError("grading meta.json: results_through must be a date")
    if set(meta.get("labels", {})) - set(METHODS) or set(meta.get("metric_labels", {})) - set(METRICS):
        raise ValueError("grading meta.json: labels only for known methods and metrics")
    return True


# ---------------------------------------------------------------------------
# 2. Writing (never overwrites) and reading
# ---------------------------------------------------------------------------
def write_grading(summary, meta, out_root):
    """Check, then write app_data/grading/<results_through>/ all at once (a temporary folder, then one rename).
    Refuses if the folder already exists. Returns the folder."""
    check_public_grading(summary, meta)
    out_root = Path(out_root)
    final = out_root / meta["results_through"]
    if final.exists():
        raise FileExistsError(f"{final} already exists; grading folders are never overwritten")
    tmp = out_root / f".{meta['results_through']}.partial"
    tmp.mkdir(parents=True, exist_ok=False)
    summary.to_csv(tmp / "summary.csv", index=False)
    (tmp / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    # read back and check again before the rename
    s2, m2 = pd.read_csv(tmp / "summary.csv"), json.loads((tmp / "meta.json").read_text())
    check_public_grading(s2, m2)
    tmp.rename(final)
    return final


def grading_dirs(root):
    root = Path(root)
    if not root.exists():
        return []
    return sorted(d for d in root.iterdir() if d.is_dir() and _is_date(d.name))


def read_grading(folder):
    """One grading folder, checked. Raises ValueError if a file is missing or fails the allowlist."""
    folder = Path(folder)
    names = sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))
    if names != sorted(FILES):
        raise ValueError(f"{folder.name}: files must be exactly {FILES}, found {names}")
    summary = pd.read_csv(folder / "summary.csv")
    meta = json.loads((folder / "meta.json").read_text())
    check_public_grading(summary, meta)
    return summary, meta


def read_latest(root):
    """The newest grading folder that passes the check: (summary, meta), or None if there is none."""
    for d in reversed(grading_dirs(root)):
        try:
            return read_grading(d)
        except ValueError:
            continue
    return None


def intervals_overlap(a_lo, a_hi, b_lo, b_hi):
    """True when two intervals share any value (Ryan's rule for the 'too few games to tell yet' note)."""
    vals = [a_lo, a_hi, b_lo, b_hi]
    if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals):
        return True
    return not (a_hi < b_lo or b_hi < a_lo)
