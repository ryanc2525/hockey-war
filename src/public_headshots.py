"""
Player headshots for every page: app_data/headshots.csv (tracked in git), two columns, playerId and headshot.

headshot is either
  - the NHL's own photo URL (https://assets.nhle.com/mugs/nhl/...), read from the NHL profiles already saved on disk
    (edge_data.headshot_table; no profile download here), or
  - SILHOUETTE: a small built-in drawing (an SVG stored inside the text as a "data URI"), for players without a photo.

Each URL is checked once with a light request (HEAD: the server answers without sending the image). A photo counts
as good only if the server answers 200 with an image and no redirect: the NHL redirects a missing photo to a generic
placeholder, and we show our own silhouette instead, so the fallback looks the same on every page. The answers are
remembered in a private file (data/headshot_checks.csv), so later weeks only check new URLs. Network errors aren't
remembered (that URL is tried again next time) and get the silhouette for now.

No image files are stored: the photos stay on the NHL's servers. Only NHL data (ids and URLs) is published.

    import public_headshots as PH
    PH.export_headshots(PH.page_players(ROOT / "app_data"), [DATA / "current_raw" / "players", DATA / "bio_raw",
                        DATA / "prospect_raw"], DATA / "headshot_checks.csv", ROOT / "app_data" / "headshots.csv")
"""
import base64
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

# The silhouette: the same drawing the Franchise cards use under every photo
SILHOUETTE_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 40 40'><circle cx='20' cy='15' r='8' "
                  "fill='#8FA3BF'/><path d='M4 40c0-9 7-15 16-15s16 6 16 15z' fill='#8FA3BF'/></svg>")
SILHOUETTE = "data:image/svg+xml;base64," + base64.b64encode(SILHOUETTE_SVG.encode()).decode()

COLUMNS = ["playerId", "headshot"]
URL_RE = re.compile(r"^https://assets\.nhle\.com/mugs/nhl/(latest|\d{8})/([A-Z]{3}/)?\d+\.png$")
CHECK_COLS = ["url", "ok", "status", "final_url", "bytes", "checked"]
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}     # as edge_data (the NHL refuses Python's)


def page_players(app_data):
    """Every playerId a page lists: the Almanac cards, every Forecast snapshot, the simulator pool."""
    app_data = Path(app_data)
    ids = set(pd.read_csv(app_data / "cards.csv", usecols=["playerId"])["playerId"])
    for f in sorted(app_data.glob("forecast/*/players.csv")):
        ids |= set(pd.read_csv(f, usecols=["playerId"])["playerId"])
    sim = app_data / "simulator" / "players.csv"
    if sim.exists():
        ids |= set(pd.read_csv(sim, usecols=["playerId"])["playerId"])
    return sorted(int(i) for i in ids)


def profile_urls(player_ids, profile_dirs):
    """playerId -> the profile's headshot URL (the first folder that has the player wins; current profiles first).
    Players with no saved profile or no URL get NaN."""
    import edge_data
    urls = edge_data.headshot_table(profile_dirs).set_index("playerId")["headshot"]
    return pd.DataFrame({"playerId": list(player_ids), "url": urls.reindex(list(player_ids)).to_numpy()})


def check_url(url, timeout=20):
    """One light request (HEAD). ok = 200, an image, and no redirect (a redirect = the NHL's generic placeholder).
    status "error" = no answer (network trouble): not remembered, tried again next time."""
    row = {"url": url, "ok": False, "status": "error", "final_url": "", "bytes": 0,
           "checked": datetime.now().isoformat(timespec="seconds")}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS, method="HEAD"), timeout=timeout) as r:
            row.update(status=str(r.status), final_url=r.url, bytes=int(r.headers.get("Content-Length") or 0))
            row["ok"] = (r.status == 200 and r.url == url
                         and (r.headers.get("Content-Type") or "").startswith("image/"))
    except urllib.error.HTTPError as e:
        row["status"] = str(e.code)
    except Exception:
        pass
    return row


def check_urls(urls, checks_path, pause=0.2, save_every=50, verbose=True):
    """Each URL's check, from the remembered answers (checks_path) or one new request each (pause seconds apart).
    New definite answers are appended to checks_path as they come in (every save_every), so a stopped run resumes."""
    checks_path = Path(checks_path)
    old = pd.read_csv(checks_path, dtype={"status": str}) if checks_path.exists() else pd.DataFrame(columns=CHECK_COLS)
    known = old.drop_duplicates("url", keep="last").set_index("url")
    todo = [u for u in dict.fromkeys(urls) if u not in known.index]
    if verbose:
        print(f"Headshot URLs: {len(set(urls)):,}; already checked {len(set(urls)) - len(todo):,}; new {len(todo):,}")
    new, pending = [], []

    def save():
        keep = [r for r in pending if r["status"] != "error"]
        if keep:
            pd.DataFrame(keep, columns=CHECK_COLS).to_csv(checks_path, mode="a", index=False,
                                                         header=not checks_path.exists())
        pending.clear()

    for i, u in enumerate(todo, 1):
        r = check_url(u)
        new.append(r)
        pending.append(r)
        if i % save_every == 0:
            save()
            if verbose:
                print(f"  checked {i:,} of {len(todo):,}")
        time.sleep(pause)
    save()
    out = pd.concat([known.reset_index()[CHECK_COLS], pd.DataFrame(new, columns=CHECK_COLS)], ignore_index=True)
    return out.drop_duplicates("url", keep="last").set_index("url")


def build_headshots(player_ids, profile_dirs, checks_path, pause=0.2, verbose=True):
    """The public table (playerId, headshot) and a small report. A missing URL or a failed check -> SILHOUETTE."""
    t = profile_urls(player_ids, profile_dirs)
    has = t["url"].notna()
    checks = check_urls(t.loc[has, "url"].tolist(), checks_path, pause=pause, verbose=verbose)
    ok = t["url"].map(checks["ok"]).fillna(False).astype(bool)
    out = pd.DataFrame({"playerId": t["playerId"].astype("int64"), "headshot": t["url"].where(ok, SILHOUETTE)})
    status = t.loc[has, "url"].map(checks["status"])
    report = {"players": len(t), "photo": int(ok.sum()), "no_url": int((~has).sum()),
              "placeholder_or_failed": int((has & ~ok).sum()),
              "network_errors": int((status == "error").sum())}
    return out, report


def check_public_headshots(df):
    """The allowlist: exactly the columns playerId, headshot; one row per player; every headshot an NHL photo URL
    or the built-in silhouette. Fails loudly (ValueError) on anything else."""
    if isinstance(df, (str, Path)):
        df = pd.read_csv(df)
    if list(df.columns) != COLUMNS:
        raise ValueError(f"headshots.csv: columns {list(df.columns)}, allowed {COLUMNS}")
    if not pd.api.types.is_integer_dtype(df["playerId"]) or df["playerId"].duplicated().any():
        raise ValueError("headshots.csv: playerId must be whole numbers, one row per player")
    bad = df.loc[~(df["headshot"].eq(SILHOUETTE) | df["headshot"].astype(str).str.match(URL_RE)), "headshot"]
    if len(bad):
        raise ValueError(f"headshots.csv: {len(bad)} values aren't an NHL photo URL or the silhouette, "
                         f"e.g. {str(bad.iloc[0])[:80]}")
    return True


def export_headshots(player_ids, profile_dirs, checks_path, out_path, pause=0.2, verbose=True):
    """Build, check in memory, write app_data/headshots.csv only if the check passes, then check the file on disk."""
    df, report = build_headshots(player_ids, profile_dirs, checks_path, pause=pause, verbose=verbose)
    check_public_headshots(df)
    out_path = Path(out_path)
    df.to_csv(out_path, index=False)
    check_public_headshots(out_path)
    report["bytes"] = out_path.stat().st_size
    if verbose:
        print(f"Wrote {out_path.name}: {report['players']:,} players, {report['photo']:,} NHL photos, "
              f"{report['no_url'] + report['placeholder_or_failed']:,} silhouettes "
              f"({report['no_url']} no URL, {report['placeholder_or_failed']} placeholder or failed, "
              f"{report['network_errors']} network errors), {report['bytes'] / 1e3:.0f} KB")
    return report
