"""
The shot map as an SVG drawing (Autonomous Run 2, steps 2 and 3). No matplotlib, so it runs on the live site.

What it draws, for one player-season (or the whole league):
  - the attacking half of the rink (center line to the end boards), net at the top, seen from the point: screen
    left = the shooter's left (the same view the old matplotlib card used);
  - a small inset for the other half (shots from his own half are rare, but they count);
  - one square per grid cell he shot from, colored by HOW MANY unblocked attempts came from it. The color bins are
    the same for every player and season (BINS), so a color always means the same number of shots. Squares are
    drawn edge to edge with a hair of overlap, so a busy area reads as one region with no white seams, and there is
    no blur: an empty square stays empty;
  - every goal as its own marker on top (white ring with a dark center, readable on white and on red);
  - a legend underneath: the color bins, the square size, the goal marker, this map's own totals and the source.

Coordinates: feet, in xg.game_shots's orientation (every shot turned so the shooting team attacks the net at
(+89, 0)); x from -100 to 100, y from -42.5 to 42.5. A cell (gx, gy) covers
  x in [-100 + gx * cell, -100 + (gx + 1) * cell), y in [-42.5 + gy * cell, -42.5 + (gy + 1) * cell).

Standard library only.
"""

import html
import math

RINK_X = (-100.0, 100.0)
RINK_Y = (-42.5, 42.5)
CORNER = 28.0

# Color stops, light to dark: pale pink, then red, deep red, orange, and a muted amber only for the densest cells.
# BINS[i] = (lowest count in the bin, color). Chosen in notebook 38 from the league distribution (see RUN_LOG_2.md).
BINS = [(1, "#fbe1df"), (2, "#f2a29c"), (3, "#e34948"), (5, "#a8191f"), (8, "#d9622b"), (12, "#c9962f")]
# The league map sums every player: its own fixed bins (attempts from a cell over the whole league season)
LEAGUE_BINS = [(1, "#fbe1df"), (25, "#f2a29c"), (100, "#e34948"), (250, "#a8191f"), (600, "#d9622b"), (1200, "#c9962f")]
LINE = "#52514e"
GOAL_FILL, GOAL_RING = "#111111", "#ffffff"


def bin_color(n, bins=BINS):
    """The color for a cell with n attempts (None for 0)."""
    color = None
    for low, c in bins:
        if n >= low:
            color = c
    return color


def bin_labels(bins=BINS):
    """'1', '2', '3-4', '5-7', '8-11', '12+'."""
    out = []
    for i, (low, _) in enumerate(bins):
        high = bins[i + 1][0] - 1 if i + 1 < len(bins) else None
        out.append(f"{low:,}+" if high is None else (f"{low:,}" if high == low else f"{low:,}-{high:,}"))
    return out


def _fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


class _Canvas:
    """Rink feet -> SVG pixels for one half: half = +1 (attacking, x 0..100) or -1 (own half, x -100..0, drawn with
    its far end boards at the bottom). Net at the top for the attacking half."""

    def __init__(self, scale, half=1, ox=0.0, oy=0.0):
        self.s, self.half, self.ox, self.oy = scale, half, ox, oy

    def pt(self, x, y):
        if self.half == 1:
            return self.ox + (RINK_Y[1] - y) * self.s, self.oy + (RINK_X[1] - x) * self.s
        return self.ox + (RINK_Y[1] - y) * self.s, self.oy + (0 - x) * self.s     # x = 0 at the top, -100 at the bottom


def _rink_path(cv):
    """The outline of one half: boards with rounded corners at the far end, straight at the center line."""
    pts = []
    sign = 1 if cv.half == 1 else -1
    end = 100.0 * sign
    cx = (100.0 - CORNER) * sign
    pts.append(cv.pt(0, RINK_Y[0]))
    pts.append(cv.pt(cx, RINK_Y[0]))
    for k in range(0, 31):                                           # corner on the y < 0 side
        t = math.pi / 2 * k / 30
        pts.append(cv.pt(cx + sign * CORNER * math.sin(t), RINK_Y[0] + CORNER - CORNER * math.cos(t)))
    for k in range(0, 31):                                           # corner on the y > 0 side
        t = math.pi / 2 * k / 30
        pts.append(cv.pt(end - sign * CORNER + sign * CORNER * math.cos(t), RINK_Y[1] - CORNER + CORNER * math.sin(t)))
    pts.append(cv.pt(0, RINK_Y[1]))
    return "M" + " L".join(f"{_fmt(a)},{_fmt(b)}" for a, b in pts) + " Z"


def _lines(cv, detail=True):
    """Rink markings for one half."""
    s = cv.half
    out = []

    def seg(x1, y1, x2, y2, w=1.0, color=LINE, op=0.8):
        a, b = cv.pt(x1, y1)
        c, d = cv.pt(x2, y2)
        out.append(f'<line x1="{_fmt(a)}" y1="{_fmt(b)}" x2="{_fmt(c)}" y2="{_fmt(d)}" stroke="{color}" '
                   f'stroke-width="{w}" opacity="{op}"/>')

    def circ(x, y, r, fill="none", w=1.0):
        a, b = cv.pt(x, y)
        out.append(f'<circle cx="{_fmt(a)}" cy="{_fmt(b)}" r="{_fmt(r * cv.s)}" fill="{fill}" stroke="{LINE if fill == "none" else "none"}" '
                   f'stroke-width="{w}" opacity="0.8"/>')

    goal_y = 14.5 + math.sqrt(CORNER ** 2 - (89 - 72) ** 2)
    seg(89 * s, -goal_y, 89 * s, goal_y, 1.0, "#c0392b", 0.7)                  # goal line
    seg(25 * s, RINK_Y[0], 25 * s, RINK_Y[1], 3.0 if detail else 2.0, "#2a78d6", 0.55)   # blue line
    seg(0, RINK_Y[0], 0, RINK_Y[1], 3.0 if detail else 2.0, "#c0392b", 0.45)           # center line
    if detail:
        a, b = cv.pt(89 * s, 3)
        c, d = cv.pt(92.3 * s if s == 1 else -92.3, -3)
        x0, x1 = sorted([a, c])
        y0, y1 = sorted([b, d])
        out.append(f'<rect x="{_fmt(x0)}" y="{_fmt(y0)}" width="{_fmt(x1 - x0)}" height="{_fmt(y1 - y0)}" fill="none" '
                   f'stroke="{LINE}" stroke-width="1" opacity="0.8"/>')                      # net
        arc = [cv.pt(89 * s - s * 6 * math.sin(math.pi * k / 20), 6 * math.cos(math.pi * k / 20)) for k in range(21)]
        out.append(f'<polyline points="{" ".join(f"{_fmt(p)},{_fmt(q)}" for p, q in arc)}" fill="none" '
                   f'stroke="{LINE}" stroke-width="1" opacity="0.8"/>')                     # crease
    for fy in (22, -22):
        circ(69 * s, fy, 15)                                                                  # faceoff circles
        circ(69 * s, fy, 1.0, fill=LINE)
        circ(20 * s, fy, 1.0, fill=LINE)                                                      # neutral-zone dots
    return "".join(out)


def _cells(cv, cells, cell, bins):
    """One square per cell (gx, gy, n), edge to edge with a hair of overlap so no seam shows between neighbors."""
    out = []
    pad = 0.25                                                   # pixels of overlap on every side
    for gx, gy, n in cells:
        color = bin_color(n, bins)
        if color is None:
            continue
        x0 = RINK_X[0] + gx * cell
        y0 = RINK_Y[0] + gy * cell
        if (cv.half == 1) != (x0 + cell / 2 >= 0):             # a square belongs to the half holding its center
            continue
        a, b = cv.pt(x0 + cell, y0 + cell)                      # top-left on screen in both halves (largest x, y)
        out.append(f'<rect x="{_fmt(a - pad)}" y="{_fmt(b - pad)}" width="{_fmt(cell * cv.s + 2 * pad)}" '
                   f'height="{_fmt(cell * cv.s + 2 * pad)}" fill="{color}"/>')
    return "".join(out)


GOAL_OFFSETS = [(0, 0), (-0.28, -0.28), (0.28, 0.28), (0.28, -0.28), (-0.28, 0.28), (0, -0.4), (0, 0.4)]


def _goals(cv, goals, cell, r):
    """Every goal as its own marker: at the cell's center, nudged apart when a cell holds several."""
    out = []
    for gx, gy, n in goals:
        x0 = RINK_X[0] + (gx + 0.5) * cell
        y0 = RINK_Y[0] + (gy + 0.5) * cell
        if (cv.half == 1) != (x0 >= 0):                         # x0 is the center here: same rule as the squares
            continue
        for k in range(int(n)):
            dx, dy = GOAL_OFFSETS[k % len(GOAL_OFFSETS)]
            a, b = cv.pt(x0 + dx * cell * (1 + k // len(GOAL_OFFSETS)), y0 + dy * cell)
            out.append(f'<circle cx="{_fmt(a)}" cy="{_fmt(b)}" r="{_fmt(r)}" fill="{GOAL_FILL}" stroke="{GOAL_RING}" '
                       f'stroke-width="{_fmt(r * 0.45)}"/>')
    return "".join(out)


def _half_svg(cv, cells, goals, cell, bins, goal_r, clip_id, detail):
    path = _rink_path(cv)
    return (f'<clipPath id="{clip_id}"><path d="{path}"/></clipPath>'
            f'<path d="{path}" fill="#ffffff" stroke="none"/>'
            f'<g clip-path="url(#{clip_id})" shape-rendering="crispEdges">{_cells(cv, cells, cell, bins)}</g>'
            f'{_lines(cv, detail)}<path d="{path}" fill="none" stroke="{LINE}" stroke-width="1.4"/>'
            f'<g>{_goals(cv, goals, cell, goal_r)}</g>')


def map_svg(cells, goals, cell, bins=BINS, scale=5.2, inset_scale=1.7, uid="m", faint=False, title=None,
            own_label="His own half"):
    """
    The map (both halves) as one <svg>.
    cells: [(gx, gy, attempts)], goals: [(gx, gy, goals)], cell: the square size in feet.
    scale: pixels per foot for the attacking half; inset_scale for the own-half inset.
    """
    w = (RINK_Y[1] - RINK_Y[0]) * scale                      # 85 ft wide
    h = 100 * scale                                          # center line to end boards
    iw, ih = (RINK_Y[1] - RINK_Y[0]) * inset_scale, 100 * inset_scale
    gap = 14
    total_w = w + gap + iw
    main = _Canvas(scale, 1, 0, 0)
    inset = _Canvas(inset_scale, -1, w + gap, h - ih)
    own = sum(n for gx, gy, n in cells if RINK_X[0] + (gx + 0.5) * cell < 0)
    faint_attr = ' opacity="0.45"' if faint else ""
    label_y = h - ih - 8
    out = [f'<svg class="sm-svg" viewBox="-2 -2 {_fmt(total_w + 4)} {_fmt(h + 4)}" width="100%" '
           f'preserveAspectRatio="xMinYMin meet" role="img" aria-label="{html.escape(title or "Shot map")}"'
           f'{faint_attr}>',
           _half_svg(main, cells, goals, cell, bins, max(2.6, cell * scale * 0.36), f"{uid}-a", True),
           f'<text x="{_fmt(w + gap)}" y="{_fmt(label_y - 14)}" font-size="11" font-family="Helvetica, Arial, sans-serif" fill="{LINE}">{html.escape(own_label)}</text>',
           f'<text x="{_fmt(w + gap)}" y="{_fmt(label_y)}" font-size="11" font-family="Helvetica, Arial, sans-serif" fill="{LINE}">{own:,} attempt'
           f'{"" if own == 1 else "s"}</text>',
           _half_svg(inset, cells, goals, cell, bins, max(1.8, cell * inset_scale * 0.4), f"{uid}-b", False),
           '</svg>']
    return "".join(out)


def as_img(svg, alt="Shot map"):
    """The SVG as an <img> with a data URI: Streamlit's st.html removes inline <svg> elements, but keeps images."""
    import base64
    if 'xmlns=' not in svg:
        svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img class="sm-svg" alt="{html.escape(alt)}" src="data:image/svg+xml;base64,{data}"/>'


def legend_html(cell, n_attempts, n_goals, bins=BINS, league=False, source="NHL play-by-play", note=None):
    """The legend under the map: color bins, square size, goal marker (not on the league map, which draws no
    goals), this map's own totals, the source, and an optional note."""
    sw = "".join(f'<span class="sm-sw"><i style="background:{c}"></i>{html.escape(lab)}</span>'
                 for (_, c), lab in zip(bins, bin_labels(bins)))
    who = "the whole league" if league else "him"
    return (f'<div class="sm-legend">'
            f'<div class="sm-row"><b>Unblocked attempts from each square</b> {sw}</div>'
            f'<div class="sm-row"><span class="sm-sq"></span>Each square = {_fmt(cell)} ft x {_fmt(cell)} ft'
            + ("" if league else '<span class="sm-goal"><i class="sm-goal-dot"></i> a goal</span>') + '</div>'
            f'<div class="sm-row">This map: {n_attempts:,} unblocked attempt{"" if n_attempts == 1 else "s"} and {n_goals:,} goal{"" if n_goals == 1 else "s"} by {who}. '
            f'Source: {html.escape(source)}.{" " + html.escape(note) if note else ""}</div></div>')


LEGEND_CSS = """
.sm-svg {display:block; max-width:100%; height:auto;}
.sm-legend {font-size:0.78rem; color:#52514e; margin-top:6px; line-height:1.5;}
.sm-legend .sm-row {display:flex; flex-wrap:wrap; align-items:center; gap:4px 10px; margin:2px 0;}
.sm-sw {display:inline-flex; align-items:center; gap:3px;}
.sm-sw i {display:inline-block; width:14px; height:14px; border:1px solid rgba(0,0,0,0.08);}
.sm-sq {display:inline-block; width:10px; height:10px; background:#ffffff; border:1.5px solid #52514e; margin-right:4px;}
.sm-goal {display:inline-flex; align-items:center; gap:4px; margin-left:8px;}
.sm-goal-dot {display:inline-block; width:11px; height:11px; border-radius:50%; background:#111111;
               border:2px solid #ffffff; box-shadow:0 0 0 1px #8f8e88;}
"""
