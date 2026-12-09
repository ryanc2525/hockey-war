"""
NHL spellings of player names: app_data/names.csv (tracked in git), and the display-time fix that uses it.

The problem. MoneyPuck's files drop accented letters: "Tim Sttzle" for Tim Stützle, "Michael Brandsegg-Nygrd" for
Brandsegg-Nygård (older seasons have "Tim Stutzle", with the accent removed instead). The Almanac cards are built from
MoneyPuck, so they showed those spellings. The NHL's own profiles have the right ones.

The fix, at display time (frozen public files are never rewritten):
  - names.csv holds, for every player a page lists, the NHL's name (first + last, from the saved NHL profiles) and
    "variants": the other spellings in the profile (the NHL stores some names in several languages, e.g. Finnish
    "Määttä" next to the default "Maatta"), joined with "|".
  - fix_name replaces a MoneyPuck name with the NHL name ONLY when the MoneyPuck name is accent damage: it equals
    one of the NHL spellings with its accented letters deleted ("Sttzle") or with the accents removed ("Stutzle").
    Every other name is left exactly as it is, including real differences such as "Mitchell Marner" vs. the NHL's
    "Mitch Marner": this fix is about broken letters, not about which first name to use.

Only NHL data (ids and names) is published. pandas and the standard library only, so the app imports it on the
live site.

    import public_names as PN
    PN.export_names(PH.page_players(ROOT / "app_data"), [DATA / "current_raw" / "players", DATA / "bio_raw",
                    DATA / "prospect_raw"], ROOT / "app_data" / "names.csv")
"""
import json
import os
import unicodedata
from pathlib import Path

import pandas as pd

COLUMNS = ["playerId", "name", "variants"]
ALLOWED_PUNCTUATION = set(" -'.()")            # every other character must be a letter (any language);
                                               # parentheses: the NHL writes some nicknames, "Anthony (AJ) Spellacy"
SEP = "|"
# Letters that Unicode doesn't split into "plain letter + accent", folded by hand
FOLD_EXTRA = {"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
              "œ": "oe", "Œ": "OE", "ı": "i"}


# ---------------------------------------------------------------------------
# 1. Building the public table from the saved NHL profiles (private, data/)
# ---------------------------------------------------------------------------
def _clean(s):
    return " ".join(str(s).split())            # trims and collapses spaces (Blümel's profile has "Matěj ")


def profile_names(profile):
    """(name, variants) from one NHL profile: name = default first + last; variants = every distinct full spelling
    the profile has (one per language key, missing parts filled with the default)."""
    first, last = profile.get("firstName") or {}, profile.get("lastName") or {}
    name = _clean(f"{first.get('default', '')} {last.get('default', '')}")
    keys = set(first) | set(last)
    spellings = {_clean(f"{first.get(k, first.get('default', ''))} {last.get(k, last.get('default', ''))}")
                 for k in keys}
    return name, sorted(s for s in spellings if s and s != name)


def build_names(player_ids, profile_dirs):
    """The public table for these players: the first folder that has a player's profile wins (current profiles
    first, as public_headshots does). Players with no saved profile are left out (their pages keep the
    MoneyPuck spelling)."""
    want = set(int(p) for p in player_ids)
    rows, seen = [], set()
    for d in profile_dirs:
        for f in sorted(Path(d).glob("*.json")):
            pid = int(f.stem)
            if pid not in want or pid in seen:
                continue
            name, variants = profile_names(json.loads(f.read_text()))
            if name:
                rows.append({"playerId": pid, "name": name, "variants": SEP.join(variants)})
                seen.add(pid)
    out = pd.DataFrame(rows, columns=COLUMNS).sort_values("playerId").reset_index(drop=True)
    out["playerId"] = out["playerId"].astype("int64")
    return out


def _bad_chars(text):
    return sorted({c for c in str(text) if not (c.isalpha() or c in ALLOWED_PUNCTUATION)})


def check_public_names(df, page_ids=None):
    """
    The allowlist for names.csv: exactly the columns playerId, name, variants; whole-number ids, one row each;
    every name and variant made of letters (any alphabet: å, ö, ü, ě pass, via str.isalpha) plus space, hyphen,
    apostrophe, period and parentheses; and, if page_ids is given, only players some page lists. Raises ValueError; returns True.
    """
    if isinstance(df, (str, Path)):
        df = pd.read_csv(df, keep_default_na=False, dtype={"name": str, "variants": str})
    if list(df.columns) != COLUMNS:
        raise ValueError(f"names.csv: columns {list(df.columns)}, allowed {COLUMNS}")
    if not pd.api.types.is_integer_dtype(df["playerId"]) or df["playerId"].duplicated().any():
        raise ValueError("names.csv: playerId must be whole numbers, one row per player")
    if (df["name"].astype(str).str.strip() == "").any():
        raise ValueError("names.csv: a name is blank")
    for col in ["name", "variants"]:
        for v in df[col].astype(str):
            parts = v.split(SEP) if col == "variants" else [v]
            bad = sorted({c for p in parts for c in _bad_chars(p)})
            if bad:
                raise ValueError(f"names.csv: {col} {v!r} has characters that aren't letters: {bad}")
    if page_ids is not None:
        extra = sorted(set(df["playerId"]) - set(int(i) for i in page_ids))
        if extra:
            raise ValueError(f"names.csv: {len(extra)} players no page lists, e.g. {extra[:5]}")
    return True


def export_names(player_ids, profile_dirs, out_path):
    """Build, check, and write app_data/names.csv (a temporary file first, then one rename). The table is rebuilt
    from scratch each time (it isn't a frozen file): a later run adds new players. Returns the table."""
    t = build_names(player_ids, profile_dirs)
    check_public_names(t, page_ids=player_ids)
    out_path = Path(out_path)
    tmp = out_path.with_name(out_path.name + ".partial")
    t.to_csv(tmp, index=False)
    check_public_names(tmp, page_ids=player_ids)          # what was written reads back and passes too
    os.replace(tmp, out_path)
    return t


# ---------------------------------------------------------------------------
# 2. The display-time fix (the pages use this)
# ---------------------------------------------------------------------------
def fold(text):
    """Accents removed: "Stützle" -> "Stutzle", "Nygård" -> "Nygard"."""
    text = "".join(FOLD_EXTRA.get(c, c) for c in str(text))
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def search_alias(name):
    """For search lists: "  ·  Tim Stutzle" if the name has accented letters, else "". Streamlit's search box matches
    only what the label shows, so this keeps "Stutzle" finding "Tim Stützle" (Autonomous Run 1, review fix)."""
    plain = fold(name)
    return f"  ·  {plain}" if plain != str(name) else ""


def strip_accented(text):
    """Accented letters deleted, the way MoneyPuck's files lose them: "Stützle" -> "Sttzle"."""
    return "".join(c for c in str(text) if ord(c) < 128)


def is_accent_damage(mp_name, nhl_name, variants=()):
    """True if mp_name is an NHL spelling that HAS accented letters, with those letters deleted or their accents
    removed, and isn't already the NHL name. Everything else is False: real differences (Mitchell/Mitch,
    Alex/Alexander), and a plain alternative spelling in the profile (some list "Cameron" next to "Cam")."""
    mp = _clean(mp_name)
    if not mp or mp == _clean(nhl_name):
        return False
    for v in [nhl_name, *variants]:
        if fold(v) == v:                        # no accents in this spelling: nothing could have been lost
            continue
        if mp in (_clean(strip_accented(v)), _clean(fold(v))):
            return True
    return False


def load_names(path):
    """names.csv as {playerId: (name, [variants])}, allowlist-checked. {} if the file is missing (the pages then show
    the names they have)."""
    path = Path(path)
    if not path.exists():
        return {}
    t = pd.read_csv(path, keep_default_na=False, dtype={"name": str, "variants": str})
    check_public_names(t)
    return {int(p): (n, [v for v in str(vs).split(SEP) if v]) for p, n, vs in zip(t["playerId"], t["name"], t["variants"])}


def fix_name(mp_name, player_id, names):
    """The NHL spelling if mp_name is accent damage of it, else mp_name unchanged. names: load_names' dict."""
    hit = names.get(int(player_id)) if pd.notna(player_id) else None
    if hit is None or not isinstance(mp_name, str):
        return mp_name
    nhl, variants = hit
    return nhl if is_accent_damage(mp_name, nhl, variants) else mp_name


def fix_names(df, names, name_col="name", id_col="playerId"):
    """A copy of df with fix_name applied to every row's name. Other columns are untouched."""
    out = df.copy()
    if names and len(out):
        out[name_col] = [fix_name(n, p, names) for n, p in zip(out[name_col], out[id_col])]
    return out


def local_names(player_ids, profile_dirs):
    """For pages that only run locally (the Forecast Players and Teams tabs, Franchise progression): the same
    {playerId: (name, [variants])} built straight from the private NHL profiles, for players names.csv doesn't
    list (prospects no public page shows). Nothing is written. {} if no profile folder exists (the live site)."""
    dirs = [Path(d) for d in profile_dirs if Path(d).exists()]
    if not dirs:
        return {}
    t = build_names(player_ids, dirs)
    return {int(p): (n, [v for v in str(vs).split(SEP) if v]) for p, n, vs in zip(t["playerId"], t["name"], t["variants"])}


def profile_dirs(root):
    """The three saved NHL profile folders (private, data/), current profiles first."""
    d = Path(root) / "data"
    return [d / "current_raw" / "players", d / "bio_raw", d / "prospect_raw"]
