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


def shot_panel_parts(player):
    """The shot panel's numbers as draw_card shows them: unblocked shots, goals, shooting %, offensive-zone shots."""
    shots = player.get("unblocked_shots", float("nan"))
    goals = player.get("unblocked_goals", float("nan"))
    shots = 0 if _isnan(shots) else shots
    goals = 0 if _isnan(goals) else goals
    oz = player.get("oz_shots", 0)
    oz = 0 if _isnan(oz) else int(oz)
    return {"shots": f"{shots:.0f}", "goals": f"{goals:.0f}", "pct": f"{goals / shots:.1%}" if shots else DASH,
            "oz": f"Offensive zone: {oz} of {shots:.0f} shots",
            "small": f"Small sample: under {SMALL_SHOT_SAMPLE} unblocked shots" if shots < SMALL_SHOT_SAMPLE else None}


def shot_panel_html(player, map_html):
    p = shot_panel_parts(player)
    nums = (f'<div class="hc-shotnums">'
            f'<div>{tip("Unblocked shots")}<b>{esc(p["shots"])}</b></div>'
            f'<div>{tip("Goals", "Goals scored (all situations)")}<b>{esc(p["goals"])}</b></div>'
            f'<div>{tip("Shooting %")}<b>{esc(p["pct"])}</b></div></div>'
            f'<div class="hc-shotnote">{tip("Offensive zone shots", cls="hc-plain")}: {esc(p["oz"].split(": ", 1)[1])}'
            + (f' &middot; {esc(p["small"])}' if p["small"] else "") + '</div>')
    return (f'<div class="hc-head">{tip("Shot map", cls="hc-plain")} (ALL SITUATIONS, UNBLOCKED ATTEMPTS)</div>'
            f'{nums}{map_html}')


FOOTER = (" vs. qualified players at the same position. Red = better, blue = worse, gray = style or team context (not a "
          "rating). Data: MoneyPuck.com, NHL EDGE, NHL play-by-play.")


def card_html(player, season_label, photo, map_html="", min_ev_toi=MIN_EV_TOI, season_note=None, clutch_note=None):
    """The whole card: one HTML string (with its own CSS) for st.html."""
    faint = not bool(player["qualified"])
    secs = card_rows(player, clutch_note)
    by = {s["title"].split(" (")[0]: s for s in secs}
    right = "".join(section_html(by[t], faint) for t in ["Value", "Scoring", "Playmaking", "Defense", "Stuff"])
    left = (shot_panel_html(player, map_html)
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
@media (max-width:900px) {.hc-grid {grid-template-columns:1fr;} .hc-header {flex-wrap:wrap;}}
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
