"""
The Almanac player card as HTML (Autonomous Run 2, step 2). It replaces the matplotlib image on the Almanac page;
player_card.draw_card stays as it is for the notebooks.

Every number and percentile comes from the card table exactly as draw_card shows it: the same columns, the same
format strings (player_card.SECTIONS / EDGE_ROWS), the same rounding. tests/test_card_html.py draws the old card for
200+ player-seasons and every 2026-27 player and checks that the HTML shows the same numbers.

Layout: a photo header across the top, then two columns (up to about 1,400 px wide): the shot map and the
skating/Clutch rows on the left, the rating rows on the right. Every label has a hover tooltip from the site's help
dictionary (public_help, context "card"). Percentile colors use draw_card's blue-to-red scale, reproduced here
without matplotlib (percentile_color; tested equal to player_card.DIVERGING at every percentile).

Compare (step 4) uses the same pieces: card_rows() and the row and header components.

Standard library + pandas only (safe on the live site).
"""

import html
import math

import pandas as pd

import public_help as PH
import shot_map as SM
from player_card import (SECTIONS, EDGE_ROWS, HIDDEN_ROWS, ERA_SENSITIVE, ROW_SUFFIX, FIRST_CLEAN_TRACKING_SEASON,
                         SMALL_SHOT_SAMPLE, MIN_EV_TOI)

SURFACE, INK, MUTED, TRACK = "#fcfcfb", "#0b0b0b", "#52514e", "#e6e5e1"
STYLE_GRAY = "#8f8e88"
DIVERGING_STOPS = ["#2a78d6", "#f0efec", "#e34948"]       # poor -> average -> great (player_card.DIVERGING)
N_COLORS = 256                                            # matplotlib's lookup-table size for that colormap
DASH = "–"                                            # draw_card's "missing" mark (an en dash)


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------
def _rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def percentile_color(pct):
    """The same color matplotlib's DIVERGING(pct / 100) gives, as '#rrggbb': a 256-entry table, linear between
    the three stops, and the entry is int(x * 256) (the top one for x = 1)."""
    x = pct / 100
    i = min(max(int(x * N_COLORS), 0), N_COLORS - 1)
    t = i / (N_COLORS - 1)                                # where entry i sits between 0 and 1
    stops = [_rgb(c) for c in DIVERGING_STOPS]
    seg = min(int(t * 2), 1)
    f = t * 2 - seg
    rgb = [a + (b - a) * f for a, b in zip(stops[seg], stops[seg + 1])]
    return "#" + "".join(f"{int(round(v * 255)):02x}" for v in rgb)


# ---------------------------------------------------------------------------
# The rows, as draw_card shows them
# ---------------------------------------------------------------------------
def _isnan(v):
    try:
        return v is None or math.isnan(float(v))
    except (TypeError, ValueError):
        return False


def card_rows(player, clutch_note=None):
    """Every rated row on the card, in draw_card's order: a list of sections
    {"title", "note" (Clutch in progress), "rows": [{col, label, suffix, small_note, value_text, value, pct, pct_text,
    color, gray, direction}]}."""
    season = player.get("season", float("nan"))
    early = not _isnan(season) and season < FIRST_CLEAN_TRACKING_SEASON
    out = []
    for title, rows in SECTIONS:
        sec = {"title": " ".join(title.split()), "note": None, "rows": []}
        if clutch_note and title.startswith("Clutch"):
            sec["note"] = clutch_note
            out.append(sec)
            continue
        for col, label, direction, fmt in rows:
            pct = float(player[f"pct_{col}"])
            era = early and col in ERA_SENSITIVE
            gray = direction in ("style", "context") or era
            color = STYLE_GRAY if gray else (percentile_color(pct) if not _isnan(pct) else TRACK)
            small = f"({ROW_SUFFIX[col]})" if col in ROW_SUFFIX else None
            suffix = None
            if small is None and direction == "style":
                suffix = "(style)"
            elif small is None and direction == "context":
                suffix = "(team context)"
            elif small is None and era:
                suffix = "(pre-2024-25)"
            v = player[col]
            sec["rows"].append({"col": col, "label": label, "suffix": suffix, "small_note": small,
                                "value_text": fmt.format(v) if not _isnan(v) else DASH, "value": v, "pct": pct,
                                "pct_text": None if _isnan(pct) else f"{pct:.0f}", "color": color, "gray": gray,
                                "direction": "era" if era else direction})
        out.append(sec)
    sec = {"title": "Skating and shot (NHL EDGE)", "note": None, "rows": []}
    from_file = f"pct_{EDGE_ROWS[0][0]}" in player.index
    for key, label, fmt in EDGE_ROWS:
        if key in HIDDEN_ROWS:
            continue
        val, pct = (float(player[key]), float(player[f"pct_{key}"])) if from_file else (float("nan"), float("nan"))
        sec["rows"].append({"col": key, "label": label, "suffix": None, "small_note": None,
                            "value_text": fmt.format(val) if not _isnan(val) else DASH, "value": val, "pct": pct,
                            "pct_text": None if _isnan(pct) else f"{pct:.0f}",
                            "color": percentile_color(pct) if not _isnan(pct) else TRACK, "gray": False,
                            "direction": "high"})
    out.append(sec)
    return out


# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s), quote=True)


def tip(label, text=None, context="card", cls=""):
    """A label with a hover tooltip (CSS, from the data-tip attribute) from the help dictionary."""
    t = text if text is not None else (PH.help_for(label, context) or "")
    if not t:
        return f'<span class="{cls}">{esc(label)}</span>'
    return (f'<span class="hc-tip {cls}" tabindex="0" data-tip="{esc(t)}" aria-label="{esc(label)}: {esc(t)}">'
            f'{esc(label)}</span>')


def dot_html(row, faint=False):
    """The percentile bar: track, colored fill up to the percentile, and a dot with the number."""
    pct = row["pct"]
    if _isnan(pct):
        return '<div class="hc-track"></div>'
    dark = pct >= 80 or pct <= 20 or row["color"] == STYLE_GRAY
    text_color = ("#ffffff" if dark else INK) if not faint else MUTED
    small = " hc-dot-100" if pct >= 100 else ""
    return (f'<div class="hc-track"><div class="hc-fill" style="width:{pct:.0f}%;background:{row["color"]}"></div>'
            f'<div class="hc-dot{small}" style="left:{pct:.0f}%;background:{row["color"]};color:{text_color}">'
            f'{row["pct_text"]}</div></div>')


def row_html(row, faint=False):
    label = tip(row["label"])
    extra = f' <span class="hc-suffix">{esc(row["suffix"])}</span>' if row["suffix"] else ""
    small = f'<div class="hc-small">{esc(row["small_note"])}</div>' if row["small_note"] else ""
    return (f'<div class="hc-row" data-col="{esc(row["col"])}" data-value="{esc(row["value_text"])}" '
            f'data-pct="{esc(row["pct_text"] or "")}"><div class="hc-label">{label}{extra}{small}</div>'
            f'<div class="hc-bar">{dot_html(row, faint)}</div><div class="hc-val">{esc(row["value_text"])}</div></div>')


def section_html(sec, faint=False):
    title = sec["title"]
    head = f'<div class="hc-head">{esc(title.upper())}</div>'
    if sec["note"]:
        return head + f'<div class="hc-note">{esc(sec["note"])}</div>'
    return head + "".join(row_html(r, faint) for r in sec["rows"])


def photo_div(url, size=96, cls="hc-photo"):
    return (f'<div class="{cls}" style="width:{size}px;height:{size}px;flex:0 0 {size}px;'
            f'background-image:url({esc(url)})"></div>')


def header_parts(player, season_label, min_ev_toi=MIN_EV_TOI):
    """The header's numbers, formatted as draw_card formats them."""
    pos_name = "defensemen" if player["pos_group"] == "D" else "forwards"
    bits = [player["team"], player["position"], season_label]
    if "age" in player.index and not _isnan(player["age"]):
        bits.append(f"Age {player['age']:.0f}")
    mins, secs = divmod(round(player["toi_per_gp"] * 60), 60)
    return {
        "war": f"{player['war']:.1f}",
        "bits": bits,
        "rank_pos": f"#{player['war_rank_pos']:.0f} among {pos_name}",
        "rank": f"#{player['war_rank']:.0f} overall",
        "draft": player["draft_text"] if "draft_text" in player.index and isinstance(player["draft_text"], str) else None,
        "stats": [("GP", f"{player['games_played']:.0f}"), ("G", f"{player['goals']:.0f}"),
                  ("A", f"{player['assists']:.0f}"), ("P", f"{player['points']:.0f}"), ("TOI/GP", f"{mins}:{secs:02d}")],
        "small": None if player["qualified"] else f"Below {min_ev_toi:.0f} 5v5 minutes: small sample",
    }


def header_html(player, season_label, photo, min_ev_toi=MIN_EV_TOI, season_note=None):
    h = header_parts(player, season_label, min_ev_toi)
    stats = "".join(f'<span class="hc-stat">{tip(k)} <b>{esc(v)}</b></span>' for k, v in h["stats"])
    return (f'<div class="hc-header">{photo_div(photo)}'
            f'<div class="hc-id"><div class="hc-name">{esc(player["name"])}</div>'
            f'<div class="hc-meta">{" &middot; ".join(esc(b) for b in h["bits"])}</div>'
            + (f'<div class="hc-draft">{tip("Draft", cls="hc-plain")}: {esc(h["draft"])}</div>' if h["draft"] else "")
            + f'<div class="hc-stats">{stats}</div>'
            + (f'<div class="hc-season-note">{esc(season_note)}</div>' if season_note else "")
            + f'</div><div class="hc-war"><div class="hc-war-num">{esc(h["war"])} {tip("WAR")}</div>'
            f'<div class="hc-rank">{tip(h["rank_pos"] + " · " + h["rank"], PH.help_for("Rank", "card"))}</div>'
            + (f'<div class="hc-smallsample">{esc(h["small"])}</div>' if h["small"] else "")
            + '</div></div>')


def shot_panel_parts(player, totals=None):
    """The shot panel's numbers. totals = {"shots", "goals", "attack"} from the NHL play-by-play squares the map draws
    (the Almanac passes them, so the panel and the map always agree): unblocked attempts, goals, goals per attempt,
    and attempts from the attacking half. Without totals: the card table's MoneyPuck counts, as draw_card shows them
    (unblocked shots, goals, shooting %, offensive-zone shots)."""
    if totals is not None:
        shots, goals, attack = int(totals["shots"]), int(totals["goals"]), int(totals["attack"])
        side = ("Attacking half", f"Attacking half: {attack} of {shots} attempts")
    else:
        shots = player.get("unblocked_shots", float("nan"))
        goals = player.get("unblocked_goals", float("nan"))
        shots = 0 if _isnan(shots) else shots
        goals = 0 if _isnan(goals) else goals
        oz = player.get("oz_shots", 0)
        oz = 0 if _isnan(oz) else int(oz)
        side = ("Offensive zone shots", f"Offensive zone: {oz} of {shots:.0f} shots")
    return {"shots": f"{shots:.0f}", "goals": f"{goals:.0f}", "pct": f"{goals / shots:.1%}" if shots else DASH,
            "oz": side[1], "oz_label": side[0],
            "small": f"Small sample: under {SMALL_SHOT_SAMPLE} unblocked shots" if shots < SMALL_SHOT_SAMPLE else None}


def shot_panel_html(player, map_html, totals=None):
    p = shot_panel_parts(player, totals)
    nums = (f'<div class="hc-shotnums">'
            f'<div>{tip("Unblocked shots")}<b>{esc(p["shots"])}</b></div>'
            f'<div>{tip("Goals", "Goals scored (all situations)")}<b>{esc(p["goals"])}</b></div>'
            f'<div>{tip("Goals per unblocked attempt")}<b>{esc(p["pct"])}</b></div></div>'
            f'<div class="hc-shotnote">{tip(p["oz_label"], cls="hc-plain")}: {esc(p["oz"].split(": ", 1)[1])}'
            + (f' &middot; {esc(p["small"])}' if p["small"] else "") + '</div>')
    return (f'<div class="hc-head">{tip("Shot map", cls="hc-plain")} (ALL SITUATIONS, UNBLOCKED ATTEMPTS)</div>'
            f'{nums}{map_html}')


FOOTER = (" vs. qualified players at the same position. Red = better, blue = worse, gray = style or team context (not a "
          "rating). Data: MoneyPuck.com, NHL EDGE, NHL play-by-play.")


def card_html(player, season_label, photo, map_html="", min_ev_toi=MIN_EV_TOI, season_note=None, clutch_note=None,
              shot_totals=None):
    """The whole card: one HTML string (with its own CSS) for st.html."""
    faint = not bool(player["qualified"])
    secs = card_rows(player, clutch_note)
    by = {s["title"].split(" (")[0]: s for s in secs}
    right = "".join(section_html(by[t], faint) for t in ["Value", "Scoring", "Playmaking", "Defense", "Stuff"])
    left = (shot_panel_html(player, map_html, shot_totals)
            + "".join(section_html(by[t], faint) for t in ["Skating and shot", "Clutch"]))
    pct_help = PH.help_for("Percentile", "card")
    return (f'<style>{CSS}</style><div class="hc{" hc-faint" if faint else ""}">'
            f'{header_html(player, season_label, photo, min_ev_toi, season_note)}'
            f'<div class="hc-grid"><div class="hc-col">{left}</div><div class="hc-col">{right}</div></div>'
            f'<div class="hc-foot">{tip("Percentiles", pct_help, cls="hc-plain")}{esc(FOOTER)}</div>'
            f'</div>')


CSS = """
.hc {max-width:1400px; margin:0 auto; background:#fcfcfb; color:#0b0b0b; border-radius:12px; padding:22px 28px 16px;
     box-shadow:0 1px 3px rgba(0,0,0,0.08); font-size:0.92rem; line-height:1.35;}
.hc * {box-sizing:border-box;}
.hc-header {display:flex; gap:18px; align-items:center; padding-bottom:14px; border-bottom:1px solid #e6e5e1;}
.hc-photo, .cmp-photo {border-radius:50%; background-color:#A5A8AC; background-size:115% auto; background-position:center top;
            background-repeat:no-repeat;}
.hc-id {flex:1 1 auto; min-width:0;}
.hc-name {font-size:1.7rem; font-weight:700; line-height:1.15;}
.hc-meta, .hc-draft, .hc-rank {color:#52514e; font-size:0.9rem;}
.hc-stats {margin-top:6px; display:flex; flex-wrap:wrap; gap:4px 16px;}
.hc-stat b {font-weight:700;}
.hc-season-note {color:#52514e; font-style:italic; font-size:0.85rem; margin-top:4px;}
.hc-war {text-align:right;}
.hc-war-num {font-size:1.7rem; font-weight:700;}
.hc-smallsample {color:#52514e; font-size:0.82rem; margin-top:4px;}
.hc-grid {display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:10px 40px; margin-top:6px;}
@media (max-width:900px) {.hc-grid {grid-template-columns:1fr;} .hc-header {flex-wrap:wrap;}
  .hc-grid > .hc-col:last-child {order:-1;}}
.hc-head {font-size:0.74rem; font-weight:700; letter-spacing:0.04em; color:#52514e; margin:16px 0 4px;}
.hc-row {display:grid; grid-template-columns:minmax(0,40%) minmax(0,1fr) 64px; align-items:center; gap:10px;
         min-height:30px;}
.hc-label {font-size:0.88rem;}
.hc-suffix, .hc-small {color:#8f8e88; font-size:0.76rem;}
.hc-small {line-height:1;}
.hc-val {text-align:right; color:#52514e; font-variant-numeric:tabular-nums;}
.hc-bar {padding:0 12px;}
.hc-track {position:relative; height:6px; border-radius:3px; background:#e6e5e1;}
.hc-fill {position:absolute; left:0; top:0; height:6px; border-radius:3px;}
.hc-dot {position:absolute; top:50%; transform:translate(-50%,-50%); width:24px; height:24px; border-radius:50%;
         border:2px solid #fcfcfb; font-size:10px; font-weight:700; display:flex; align-items:center; justify-content:center;}
.hc-dot-100 {font-size:9px;}
.hc-faint .hc-grid {opacity:0.55;}
.hc-note {color:#52514e; font-size:0.85rem; padding:4px 0;}
.hc-shotnums {display:flex; gap:28px; margin:2px 0 6px;}
.hc-shotnums div {display:flex; flex-direction:column; color:#52514e; font-size:0.8rem;}
.hc-shotnums b {font-size:1.35rem; color:#0b0b0b;}
.hc-shotnote {color:#52514e; font-size:0.8rem; margin-bottom:6px;}
.hc-foot {color:#52514e; font-size:0.75rem; margin-top:14px; padding-top:8px; border-top:1px solid #e6e5e1;}
.hc-tip {position:relative; cursor:help; border-bottom:1px dotted rgba(82,81,78,0.6);}
.hc-tip:hover::after, .hc-tip:focus::after {content:attr(data-tip); position:absolute; left:0; top:calc(100% + 6px);
         z-index:50; width:max-content; max-width:320px; white-space:normal; background:#262730; color:#fff;
         font-size:0.78rem; font-weight:400; line-height:1.35; padding:7px 9px; border-radius:6px; letter-spacing:0;
         text-transform:none; box-shadow:0 2px 8px rgba(0,0,0,0.25);}
.hc-war .hc-tip:hover::after {left:auto; right:0;}
""" + SM.LEGEND_CSS


# ---------------------------------------------------------------------------
# Compare (Autonomous Run 2, step 4): two player-seasons with the card's own pieces
# ---------------------------------------------------------------------------
UP = "\u25b2"                                             # the small triangle on the better percentile
COMPARE_FOOT = (f"{UP} and bold = the higher percentile (better), as shown in whole numbers; equal percentiles get no "
                f"mark, and gray rows (style or team context) are never marked. Each player is compared with "
                f"qualified players at his own position in his own season, so when the seasons differ the mark also "
                f"needs the better value itself (a higher percentile in a different season isn't enough). Data: "
                f"MoneyPuck.com, NHL EDGE.")


def marker(a_pct_text, b_pct_text, direction, a_value=None, b_value=None):
    """'a', 'b' or None. The higher percentile wins, compared as shown (whole numbers), so a tie after rounding gets
    no mark. Percentiles already point the same way for every rated row: player_card.percentile_in turns
    lower-is-better rows around (a lower value gets a higher percentile), so "higher percentile = better" holds for
    "high" and "low" rows alike. Gray rows (style, team context, pre-2024-25 tracking) and missing values: None."""
    if direction not in ("high", "low") or not a_pct_text or not b_pct_text:
        return None
    a, b = int(a_pct_text), int(b_pct_text)
    if a == b:
        return None
    win = "a" if a > b else "b"
    if a_value is not None and b_value is not None:          # different seasons: the raw value must agree too
        if _isnan(a_value) or _isnan(b_value) or a_value == b_value:
            return None
        a_better = a_value > b_value if direction == "high" else a_value < b_value
        if a_better != (win == "a"):
            return None
    return win


def _cmp_cell(row, win, faint):
    up = f' <span class="cmp-up" aria-label="higher percentile">{UP}</span>' if win else ""
    val = f'<b>{esc(row["value_text"])}</b>' if win else esc(row["value_text"])
    return (f'<div class="cmp-cell{" cmp-faint" if faint else ""}"><div class="hc-bar">{dot_html(row, faint)}</div>'
            f'<div class="hc-val cmp-val">{val}{up}</div></div>')


def _cmp_player(player, season_label, photo, min_ev_toi):
    h = header_parts(player, season_label, min_ev_toi)
    stats = "".join(f'<span class="hc-stat">{tip(k)} <b>{esc(v)}</b></span>' for k, v in h["stats"])
    return (f'<div class="cmp-player">{photo_div(photo, 72, "cmp-photo")}<div class="hc-id">'
            f'<div class="cmp-name">{esc(player["name"])}</div>'
            f'<div class="hc-meta">{" &middot; ".join(esc(b) for b in h["bits"])}</div>'
            f'<div class="hc-stats">{stats}</div>'
            f'<div class="cmp-war"><b>{esc(h["war"])}</b> {tip("WAR")} &middot; '
            f'{tip(h["rank_pos"], PH.help_for("Rank", "card"))}</div>'
            + (f'<div class="hc-smallsample">{esc(h["small"])}</div>' if h["small"] else "")
            + '</div></div>')


def compare_html(a, b, a_season, b_season, a_photo, b_photo, notes=(), min_ev_toi=(MIN_EV_TOI, MIN_EV_TOI),
                 clutch_notes=(None, None)):
    """Two player-seasons side by side: both photos in the header, then every rated card row with both values and
    both percentile bars, the better percentile marked (marker). Seasons may differ. One HTML string for st.html.
    min_ev_toi and clutch_notes: per player (the in-progress season has its own minutes line and Clutch note)."""
    fa, fb = not bool(a["qualified"]), not bool(b["qualified"])
    ra, rb = card_rows(a), card_rows(b)                      # every row for both, even Clutch (missing = '–')
    body = []
    for sa, sb in zip(ra, rb):
        body.append(f'<div class="hc-head cmp-sec">{esc(sa["title"].upper())}</div>')
        if sa["title"].startswith("Clutch"):
            for p, note in zip((a, b), clutch_notes):
                if note:
                    body.append(f'<div class="hc-note">{esc(p["name"])}, {esc(p["season_label"])}: {esc(note)}</div>')
        for x, y in zip(sa["rows"], sb["rows"]):
            direction = "era" if "era" in (x["direction"], y["direction"]) else x["direction"]
            raw = (x["value"], y["value"]) if a["season"] != b["season"] else (None, None)
            win = marker(x["pct_text"], y["pct_text"], direction, *raw)
            extra = f' <span class="hc-suffix">{esc(x["suffix"] or y["suffix"])}</span>' if (x["suffix"] or y["suffix"]) else ""
            small = f'<div class="hc-small">{esc(x["small_note"])}</div>' if x["small_note"] else ""
            body.append(f'<div class="cmp-row" data-col="{esc(x["col"])}" data-a="{esc(x["value_text"])}" '
                        f'data-b="{esc(y["value_text"])}" data-a-pct="{esc(x["pct_text"] or "")}" '
                        f'data-b-pct="{esc(y["pct_text"] or "")}" data-win="{win or ""}">'
                        f'<div class="hc-label">{tip(x["label"])}{extra}{small}</div>'
                        f'{_cmp_cell(x, win == "a", fa)}{_cmp_cell(y, win == "b", fb)}</div>')
    note_html = "".join(f'<div class="cmp-note">{esc(n)}</div>' for n in notes)
    pct_help = PH.help_for("Percentile", "card")
    return (f'<style>{CSS}{COMPARE_CSS}</style><div class="hc cmp">'
            f'<div class="cmp-top"><div></div>'
            f'{_cmp_player(a, a_season, a_photo, min_ev_toi[0])}'
            f'<div class="cmp-b"><div class="cmp-vs">vs.</div>{_cmp_player(b, b_season, b_photo, min_ev_toi[1])}</div>'
            f'</div>'
            f'{note_html}<div class="cmp-body">{"".join(body)}</div>'
            f'<div class="hc-foot">{tip("Percentiles", pct_help, cls="hc-plain")}: {esc(COMPARE_FOOT)}</div></div>')


COMPARE_CSS = """
.cmp-top, .cmp-row {display:grid; grid-template-columns:minmax(0,24%) minmax(0,1fr) minmax(0,1fr); gap:10px 28px;
                    align-items:center;}
.cmp-top {align-items:start; padding-bottom:14px; border-bottom:1px solid #e6e5e1;}
.cmp-b {position:relative;}
.cmp-vs {position:absolute; left:-26px; top:26px; font-size:1rem; color:#8f8e88; font-weight:700;}
.cmp-player {display:flex; gap:14px; align-items:flex-start; min-width:0;}
.cmp-name {font-size:1.35rem; font-weight:700; line-height:1.15;}
.cmp-war {margin-top:4px; color:#52514e; font-size:0.88rem;}
.cmp-war b {color:#0b0b0b; font-size:1.05rem;}
.cmp-row {min-height:30px;}
.cmp-cell {display:grid; grid-template-columns:minmax(0,1fr) 78px; align-items:center;}
.cmp-faint {opacity:0.55;}
.cmp-val {white-space:nowrap;}
.cmp-val b {color:#0b0b0b;}
.cmp-up {color:#e34948; font-size:0.7rem;}
.cmp-note {color:#52514e; font-size:0.85rem; margin-top:8px;}
@media (max-width:900px) {.cmp-top, .cmp-row {grid-template-columns:1fr 1fr;} .cmp-top > div:first-child {display:none;}
  .cmp-vs {left:-22px; font-size:0.85rem;}
  .cmp-row .hc-label {grid-column:1 / -1;} .cmp-player {flex-direction:column;}}
"""
