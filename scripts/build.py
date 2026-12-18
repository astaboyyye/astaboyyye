#!/usr/bin/env python3
"""Draws every animated SVG used by the profile README.

All text is converted to vector paths (no web fonts), so the images look the
same in every browser and inside GitHub's image proxy. Run:

    GITHUB_TOKEN=... python scripts/build.py

The contribution chart is fetched live from the GitHub GraphQL API.
"""
import datetime as dt
import json
import math
import os
import subprocess
import urllib.request
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"
USER = os.environ.get("PROFILE_USER", "astaboyyye")
W = 900


def f(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------- colours

THEMES = {
    "dark": dict(
        ink="#f1e8da", muted="#958d80", faint="#5d5a55", hair="#2b2f36",
        accent="#ff4b2b", soft="#ffb08a",
        l0="#171b22", scale=["#43200f", "#8a3414", "#d8521d", "#ff8a45"],
        peak="#ffe0c2", flash_empty="#2c1c1a", flash_mix="#fff1e0",
    ),
    "light": dict(
        ink="#1d1a16", muted="#6d665c", faint="#a8a093", hair="#ddd6ca",
        accent="#e3341a", soft="#f29a72",
        l0="#efeae2", scale=["#f9d2bb", "#f39c6c", "#df5626", "#a93010"],
        peak="#5c1604", flash_empty="#f3dcd2", flash_mix="#ff6a3a",
    ),
}


def rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def mix(a, b, t):
    ca, cb = rgb(a), rgb(b)
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


# ---------------------------------------------------------------- type

class Font:
    def __init__(self, key, file):
        path = ROOT / "fonts" / file
        self.key = key
        self.tt = TTFont(path)
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self._paths = {}

    def shape(self, s):
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        return [(i.codepoint, p.x_offset, p.y_offset, p.x_advance)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def path(self, gid):
        if gid not in self._paths:
            pen = SVGPathPen(self.gs, ntos=f)
            self.gs[self.order[gid]].draw(pen)
            self._paths[gid] = pen.getCommands()
        return self._paths[gid]

    def contour_boxes(self, char):
        name = self.tt.getBestCmap()[ord(char)]
        rec = RecordingPen()
        self.gs[name].draw(rec)
        boxes, pts = [], []
        for op, args in rec.value:
            pts += [a for a in args if a]
            if op in ("closePath", "endPath") and pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                boxes.append((min(xs), min(ys), max(xs), max(ys)))
                pts = []
        return boxes


SERIF = Font("s", "InstrumentSerif-Regular.ttf")
ITAL = Font("i", "InstrumentSerif-Italic.ttf")
SANS = Font("g", "Bricolage-Medium.ttf")
BOLD = Font("b", "Bricolage-Bold.ttf")

BASE_CSS = """
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
.up{animation:up 1s cubic-bezier(.2,.8,.2,1) both}
@keyframes up{from{opacity:0;transform:translateY(16px)}}
.fade{animation:fade 1.2s ease both}
@keyframes fade{from{opacity:0}}
.draw{animation:draw 1.6s cubic-bezier(.65,0,.25,1) both}
@keyframes draw{from{stroke-dashoffset:1000}to{stroke-dashoffset:0}}
.fb{transform-box:fill-box;transform-origin:center}
"""


class Doc:
    def __init__(self, w, h, theme):
        self.w, self.h, self.t = w, h, THEMES[theme]
        self.defs, self.ids, self.body, self.css = [], {}, [], [BASE_CSS]

    def add(self, *parts):
        self.body.extend(parts)

    def _id(self, font, gid):
        key = f"{font.key}{gid}"
        if key not in self.ids:
            d = font.path(gid)
            self.ids[key] = bool(d)
            if d:
                self.defs.append(f'<path id="{key}" d="{d}"/>')
        return key if self.ids[key] else None

    def run(self, s, font, size, ls=0):
        k = size / font.upem
        out, x = [], 0.0
        for gid, xo, yo, adv in font.shape(s):
            out.append((self._id(font, gid), (x + xo) * k, yo * k, adv * k))
            x += adv + ls / k
        width = x * k - (ls if out else 0)
        return out, width

    def width(self, s, font, size, ls=0):
        return self.run(s, font, size, ls)[1]

    def text(self, s, font, size, x, y, fill, anchor="start", ls=0, attrs=""):
        glyphs, w = self.run(s, font, size, ls)
        x -= {"start": 0, "middle": w / 2, "end": w}[anchor]
        k = size / font.upem
        uses = "".join(
            f'<use href="#{i}" x="{f(gx / k)}"' + (f' y="{f(gy / k)}"' if gy else "") + "/>"
            for i, gx, gy, _ in glyphs if i)
        return (f'<g transform="translate({f(x)} {f(y)}) scale({k:.6g} {-k:.6g})" '
                f'fill="{fill}"{attrs}>{uses}</g>')

    def letters(self, s, font, size, x, y, fill):
        glyphs, w = self.run(s, font, size)
        k = size / font.upem
        return [(f'<g transform="translate({f(x + gx)} {f(y - gy)}) scale({k:.6g} {-k:.6g})" '
                 f'fill="{fill}"><use href="#{i}"/></g>', x + gx, adv)
                for i, gx, gy, adv in glyphs if i], w

    def wrap(self, s, font, size, maxw):
        lines, cur = [], ""
        for word in s.split():
            test = (cur + " " + word).strip()
            if cur and self.width(test, font, size) > maxw:
                lines.append(cur)
                cur = word
            else:
                cur = test
        return lines + ([cur] if cur else [])

    def render(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}"><style>{"".join(self.css)}</style>'
                f'<defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>')


def anim(content, cls, delay=0.0, style=""):
    return f'<g class="{cls}" style="animation-delay:{f(delay)}s;{style}">{content}</g>'


def hline(doc, y, x1=0, x2=None, delay=0.0, color=None):
    x2 = doc.w if x2 is None else x2
    return (f'<path class="draw" d="M{f(x1)} {f(y)}H{f(x2)}" pathLength="1000" '
            f'stroke-dasharray="1000" stroke="{color or doc.t["hair"]}" stroke-width="1" '
            f'style="animation-delay:{f(delay)}s"/>')


def masthead(doc, left, right, y=16, center=None, delay=0.0):
    t = doc.t
    doc.add(anim(doc.text(left, BOLD, 10, 1, y, t["muted"], ls=2.2), "fade", delay))
    if center:
        doc.add(anim(doc.text(center, BOLD, 10, doc.w / 2, y, t["faint"], "middle", 2.2), "fade", delay + .15))
    doc.add(anim(doc.text(right, BOLD, 10, doc.w - 1, y, t["faint"], "end", 2.2), "fade", delay + .3))
    doc.add(hline(doc, y + 12, delay=delay))


# ---------------------------------------------------------------- motion helpers

def hop_motion(xs, tops, r, hop, gap):
    """A ball ping-ponging across landing spots on parabolic arcs (SMIL)."""
    n = len(xs)
    seq = list(range(n)) + list(range(n - 2, 0, -1))
    k = len(seq)
    period = k * hop
    cx = [xs[s] for s in seq] + [xs[seq[0]]]
    cy = []
    for i in range(k):
        a, b = seq[i], seq[(i + 1) % k]
        cy += [tops[a] - r, min(tops[a], tops[b]) - r - gap]
    cy.append(tops[seq[0]] - r)
    rise, fall = "0.33 0.67 0.67 1", "0.33 0 0.67 0.33"

    def anims(begin=0.0):
        b = f' begin="{f(begin)}s"' if begin else ""
        return (
            f'<animate attributeName="cx" dur="{f(period)}s"{b} repeatCount="indefinite" '
            f'values="{";".join(f(v) for v in cx)}" keyTimes="{";".join(f"{i / k:.4f}" for i in range(k + 1))}"/>'
            f'<animate attributeName="cy" dur="{f(period)}s"{b} repeatCount="indefinite" calcMode="spline" '
            f'keySplines="{";".join([rise, fall] * k)}" values="{";".join(f(v) for v in cy)}" '
            f'keyTimes="{";".join(f"{i / (2 * k):.4f}" for i in range(2 * k + 1))}"/>')

    lands = {i: [j * hop for j in range(k) if seq[j] == i] for i in range(n)}
    return period, anims, lands


def pulse(attr, base, hi, events, period, rise=0.06, fall=0.5):
    """Brighten `attr` from base to hi each time an event fires (SMIL, looped)."""
    def level(t):
        best = 0.0
        for e in events:
            for off in (-period, 0, period):
                d = t - (e + off)
                if 0 <= d < rise:
                    best = max(best, d / rise)
                elif rise <= d < rise + fall:
                    best = max(best, 1 - (d - rise) / fall)
        return best

    pts = {0.0, period}
    for e in events:
        for off in (-period, 0, period):
            for p in (e + off, e + off + rise, e + off + rise + fall):
                if 0 < p < period:
                    pts.add(p)
    keys, vals, last = [], [], None
    for p in sorted(pts):
        kt = f"{p / period:.4f}"
        if kt == last:
            continue
        last = kt
        keys.append(kt)
        vals.append(mix(base, hi, level(p)))
    keys[-1] = "1"
    return (f'<animate attributeName="{attr}" dur="{f(period)}s" repeatCount="indefinite" '
            f'values="{";".join(vals)}" keyTimes="{";".join(keys)}"/>')


def rand(*seed):
    x = math.sin(sum((i + 1) * 12.9898 * s for i, s in enumerate(seed)) + 78.233) * 43758.5453
    return x - math.floor(x)


# ---------------------------------------------------------------- data

def fetch_calendar():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        token = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    q = """query($u:String!){user(login:$u){createdAt contributionsCollection{
      restrictedContributionsCount contributionCalendar{totalContributions
      weeks{contributionDays{date contributionCount weekday}}}}}}"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": q, "variables": {"u": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-readme-builder"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)["data"]["user"]


def quartile_levels(values):
    nz = sorted(v for v in values if v > 0)
    if not nz:
        return lambda v: 0
    q = [nz[min(len(nz) - 1, int(len(nz) * p))] for p in (.25, .5, .75)]
    return lambda v: 0 if v <= 0 else 1 + sum(v > x for x in q)


def date(s):
    return dt.date.fromisoformat(s)


def md(d):
    return d.strftime("%b ") + str(d.day)


# ---------------------------------------------------------------- 1. contributions

def build_contrib(theme, user, today):
    t = THEMES[theme]
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    days = [d for w in weeks for d in w]
    total = cal["totalContributions"]
    private = cc["restrictedContributionsCount"]

    # streaks and peak
    best = cur = 0
    best_end = None
    run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] > 0 else 0
        if run > best:
            best, best_end = run, date(d["date"])
    tail = days[:-1] if days and days[-1]["contributionCount"] == 0 else days
    for d in reversed(tail):
        if d["contributionCount"] == 0:
            break
        cur += 1
    peak = max(days, key=lambda d: d["contributionCount"])
    peak_d = date(peak["date"])

    doc = Doc(W, 476, theme)
    first, last = date(days[0]["date"]), date(days[-1]["date"])
    masthead(doc, "§ THE YEAR IN SQUARES",
             f"{first.strftime('%b %Y').upper()} — {last.strftime('%b %Y').upper()}")

    # odometer total
    size, base_y, x = 112, 132, 0
    L = size * 1.04
    for i, ch in enumerate(str(total)):
        d = int(ch)
        target = 10 + d
        cw = doc.width(ch, SERIF, size)
        items = "".join(
            doc.text(str(j % 10), SERIF, size, x + (cw - doc.width(str(j % 10), SERIF, size)) / 2,
                     base_y + (target - j) * L, t["ink"])
            for j in range(target + 1))
        doc.css.append(f"@keyframes odo{i}{{from{{transform:translateY({f(-target * L)}px)}}}}")
        doc.defs.append(f'<clipPath id="oc{i}"><rect x="{f(x - 4)}" y="{f(base_y - size * .8)}" '
                        f'width="{f(cw + 8)}" height="{f(size * .9)}"/></clipPath>')
        doc.add(f'<g clip-path="url(#oc{i})"><g style="animation:odo{i} {f(1.6 + i * .25)}s '
                f'cubic-bezier(.16,.84,.24,1) {f(.2 + i * .12)}s both">{items}</g></g>')
        x += cw + 2
    doc.add(anim(doc.text("contributions", ITAL, 44, x + 16, 92, t["ink"]), "up", .9))
    sub = f"in the last year · {private} of them in private repos" if private else "in the last year"
    doc.add(anim(doc.text(sub, SANS, 13, x + 18, 120, t["muted"]), "up", 1.05))

    stats = [
        ("LONGEST STREAK", f"{best} day{'s' * (best != 1)}",
         f"ended {md(best_end)}" if best_end else "—"),
        ("CURRENT STREAK", f"{cur} day{'s' * (cur != 1)}", "keep it going" if cur else "fresh start"),
        ("BUSIEST DAY", md(peak_d), f"{peak['contributionCount']} contributions"),
    ]
    sx = 566
    for i, (lab, val, note) in enumerate(stats):
        cx = sx + i * 112
        doc.add(anim(doc.text(lab, BOLD, 8.5, cx, 66, t["faint"], ls=1.6)
                     + doc.text(val, ITAL, 30, cx, 100, t["ink"])
                     + doc.text(note, SANS, 11.5, cx, 120, t["muted"]), "up", 1.1 + i * .12))

    # geometry
    ML, P, S = 34, 16, 12
    gx = lambda wi: ML + wi * P
    grid_top, base = 296, 262
    weekly = [sum(d["contributionCount"] for d in w) for w in weeks]
    wmax = max(weekly) or 1
    heights = [5 + 70 * math.sqrt(v / wmax) if v else 2.5 for v in weekly]
    tops = [base - h for h in heights]
    xs = [gx(i) + S / 2 for i in range(len(weeks))]
    period, ball_anims, lands = hop_motion(xs, tops, 5.5, .3, 16)

    # skyline bars
    wlevel = quartile_levels(weekly)
    doc.css.append(".bar{transform-box:fill-box;transform-origin:50% 100%;"
                   "animation:grow 1s cubic-bezier(.2,.9,.25,1.15) both}"
                   "@keyframes grow{from{transform:scaleY(0)}}")
    bars = []
    for i, v in enumerate(weekly):
        lv = wlevel(v)
        col = t["scale"][lv - 1] if lv else t["hair"]
        hi = mix(col, t["flash_mix"], .55) if lv else t["flash_empty"]
        bars.append(
            f'<rect class="bar" x="{f(gx(i) + 2.5)}" y="{f(tops[i])}" width="7" height="{f(heights[i])}" '
            f'rx="2" fill="{col}" style="animation-delay:{f(.4 + i * .018)}s">'
            f'{pulse("fill", col, hi, lands[i], period)}</rect>')
    doc.add("".join(bars))
    doc.add(f'<path d="M{ML - 4} {base + .5}H{gx(len(weeks)) + 2}" stroke="{t["hair"]}"/>')

    # the ball, with a short motion trail
    trail = "".join(
        f'<circle r="{f(5.5 - j * .9)}" fill="{t["accent"]}" opacity="{f(.32 - j * .07)}">'
        f'{ball_anims(-(period - j * .045))}</circle>' for j in (1, 2, 3, 4))
    ball = (f'<circle r="13" fill="{t["accent"]}" opacity=".14">{ball_anims()}</circle>'
            f'<circle r="5.5" fill="{t["accent"]}">{ball_anims()}</circle>')
    doc.add(anim(trail + ball, "fade", 1.3))

    # month labels
    prev, last_x = None, -99
    for i, w in enumerate(weeks):
        m = date(w[0]["date"]).month
        if m != prev and gx(i) - last_x > 28:
            if prev is not None or w[0]["weekday"] == 0:
                doc.add(anim(doc.text(date(w[0]["date"]).strftime("%b"), SANS, 10.5, gx(i), grid_top - 9,
                                      t["muted"]), "fade", .6 + i * .015))
                last_x = gx(i)
        prev = m
    for r, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        doc.add(anim(doc.text(lab, SANS, 10.5, 0, grid_top + r * P + 9.5, t["faint"]), "fade", .6))

    # cells
    level = quartile_levels([d["contributionCount"] for d in days])
    doc.css.append(
        ".c{transform-box:fill-box;transform-origin:center;animation:pop .7s cubic-bezier(.2,.9,.3,1.3) both}"
        ".e{transform-box:fill-box;transform-origin:center;"
        "animation:pop .7s cubic-bezier(.2,.9,.3,1.3) both,breathe 5s ease-in-out infinite}"
        "@keyframes pop{from{opacity:0;transform:scale(.15)}}"
        "@keyframes breathe{0%,100%{opacity:1}50%{opacity:.6}}")
    cells = []
    peak_xy = None
    for wi, w in enumerate(weeks):
        for d in w:
            r = d["weekday"]
            x, y = gx(wi), grid_top + r * P
            n = d["contributionCount"]
            lv = level(n)
            is_peak = d is peak and n > 0
            col = t["peak"] if is_peak else (t["scale"][lv - 1] if lv else t["l0"])
            hi = mix(col, t["flash_mix"], .6) if lv else t["flash_empty"]
            delay = .5 + wi * .02 + r * .035
            ev = [e + r * .035 for e in lands[wi]]
            if lv:
                b = 2.2 + rand(wi, r) * 4
                style = (f"animation-delay:{f(delay)}s,{f(delay + 1 + rand(r, wi) * 3)}s;"
                         f"animation-duration:.7s,{f(b + 3)}s")
                cls = "e"
            else:
                style, cls = f"animation-delay:{f(delay)}s", "c"
            cells.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{S}" height="{S}" rx="3.2" '
                         f'fill="{col}" style="{style}">{pulse("fill", col, hi, ev, period)}</rect>')
            if is_peak:
                peak_xy = (x + S / 2, y + S / 2)
    doc.add("".join(cells))

    # today marker
    tw = len(weeks) - 1
    tr = weeks[-1][-1]["weekday"]
    doc.css.append(".blink{animation:blink 1.6s steps(1) infinite}@keyframes blink{50%{opacity:0}}")
    doc.add(anim(f'<rect class="blink" x="{gx(tw) - 2.5}" y="{grid_top + tr * P - 2.5}" width="{S + 5}" '
                 f'height="{S + 5}" rx="5" fill="none" stroke="{t["ink"]}" stroke-width="1.2"/>', "fade", 2))

    # peak: pulsing ring + annotation
    if peak_xy:
        px, py = peak_xy
        doc.css.append(".ring{transform-box:fill-box;transform-origin:center;animation:ring 2.4s ease-out infinite}"
                       "@keyframes ring{0%{transform:scale(.6);opacity:.9}80%,100%{transform:scale(2.6);opacity:0}}")
        doc.add(f'<circle class="ring" cx="{f(px)}" cy="{f(py)}" r="8" fill="none" stroke="{t["accent"]}" '
                f'stroke-width="1.5" style="animation-delay:2.2s"/>')
        note = f"{md(peak_d)} — {peak['contributionCount']} contributions in a single day."
        ty = grid_top + 7 * P + 34
        y0 = grid_top + 7 * P + 2
        right = px > W / 2
        tx = px - 26 if right else px + 26
        path = (f"M{f(px)} {f(py + 8)}C{f(px)} {f(y0 + 14)} {f(px)} {f(ty - 6)} "
                f"{f(tx + (16 if right else -16))} {f(ty - 6)}")
        doc.add(f'<path class="draw" d="{path}" pathLength="1000" stroke-dasharray="1000" fill="none" '
                f'stroke="{t["accent"]}" stroke-width="1.2" style="animation-delay:2.4s"/>')
        doc.add(anim(doc.text(note, ITAL, 19, tx, ty, t["ink"], "end" if right else "start"), "up", 2.9))

    # legend + stamp (on the side the annotation is not)
    right_note = not peak_xy or peak_xy[0] > W / 2
    lx = ML if right_note else W - 230
    ly = grid_top + 7 * P + 26
    leg = doc.text("less", SANS, 10.5, lx, ly + 9, t["muted"])
    cols = [t["l0"]] + t["scale"] + [t["peak"]]
    for i, c in enumerate(cols):
        leg += f'<rect x="{lx + 28 + i * 15}" y="{ly}" width="11" height="11" rx="2.8" fill="{c}"/>'
    leg += doc.text("more", SANS, 10.5, lx + 34 + len(cols) * 15, ly + 9, t["muted"])
    stamp = f"REDRAWN DAILY · LAST {today.strftime('%d %b %Y').upper()}"
    leg += doc.text(stamp, BOLD, 8.5, lx, ly + 34, t["faint"], ls=1.6)
    doc.add(anim(leg, "fade", 2.2))
    return doc.render()


# ---------------------------------------------------------------- 2. header

def build_header(theme, user, today):
    t = THEMES[theme]
    doc = Doc(W, 300, theme)
    since = date(user["createdAt"][:10])
    masthead(doc, USER.upper(), f"UTP · MALAYSIA · {today.year}", center="FIELD NOTES FROM A PLAYGROUND")

    size, base = 212, 250
    letters, nw = doc.letters("Azım", ITAL, size, -4, base, t["ink"])
    doc.defs.append(f'<clipPath id="nameclip"><rect x="-20" y="30" width="{f(nw + 60)}" '
                    f'height="{f(base - 30 + size * .26)}"/></clipPath>')
    doc.css.append(".rise{animation:rise 1.2s cubic-bezier(.16,.9,.2,1) both}"
                   "@keyframes rise{from{transform:translateY(240px)}}")
    doc.add('<g clip-path="url(#nameclip)">' + "".join(
        anim(svg, "rise", .15 + i * .09) for i, (svg, _, _) in enumerate(letters)) + "</g>")

    # the dot of the i is the Bounce Echo ball
    k = size / ITAL.upem
    boxes = ITAL.contour_boxes("i")
    dot = max(boxes, key=lambda b: b[1])
    _, ix, _ = letters[2]
    bx = ix + (dot[0] + dot[2]) / 2 * k
    by = base - (dot[1] + dot[3]) / 2 * k
    r = max((dot[2] - dot[0]) / 2 * k * 1.12, 10)
    doc.css.append(
        ".drop{animation:drop 1.1s 1s both}"
        "@keyframes drop{0%{transform:translateY(-300px);animation-timing-function:cubic-bezier(.5,0,1,.6)}"
        "62%{transform:translateY(0);animation-timing-function:cubic-bezier(0,.4,.5,1)}"
        "80%{transform:translateY(-34px);animation-timing-function:cubic-bezier(.5,0,1,.6)}100%{transform:none}}"
        ".hop{transform-box:fill-box;transform-origin:50% 100%;animation:hop 1.25s 2.1s infinite both}"
        "@keyframes hop{0%{transform:translateY(0) scale(1.3,.72);animation-timing-function:cubic-bezier(.2,.6,.4,1)}"
        "10%{transform:translateY(-8px) scale(.9,1.12);animation-timing-function:cubic-bezier(.33,.67,.67,1)}"
        "50%{transform:translateY(-64px) scale(1,1);animation-timing-function:cubic-bezier(.33,0,.67,.33)}"
        "90%{transform:translateY(-6px) scale(.92,1.1);animation-timing-function:linear}"
        "100%{transform:translateY(0) scale(1.3,.72)}}"
        ".echo{transform-box:fill-box;transform-origin:center;animation:echo 1.25s 2.1s ease-out infinite both}"
        "@keyframes echo{0%{transform:scale(.4);opacity:.85}70%,100%{transform:scale(3.4);opacity:0}}")
    floor = by + r
    for j in (0, 1):
        doc.add(f'<ellipse class="echo" cx="{f(bx)}" cy="{f(floor)}" rx="{f(r * 1.3)}" ry="{f(r * .38)}" '
                f'fill="none" stroke="{t["accent"]}" stroke-width="1.3" '
                f'style="animation-delay:{f(2.1 + j * .14)}s"/>')
    doc.add(f'<g class="drop"><g class="hop"><circle cx="{f(bx)}" cy="{f(by)}" r="{f(r)}" fill="{t["accent"]}"/>'
            f'<circle cx="{f(bx - r * .35)}" cy="{f(by - r * .38)}" r="{f(r * .26)}" fill="#fff" opacity=".55"/>'
            f'</g></g>')

    # blurb
    x0 = max(nw + 30, 420)
    maxw = W - x0
    doc.add(anim(doc.text("Muhammad Nur Azim bin Ayub", SERIF, 29, x0, 112, t["ink"]), "up", .7))
    blurb = ("Student at Universiti Teknologi PETRONAS. I build websites for clubs and small "
             "businesses, games for Windows and Android, and AI tools that started as quick experiments.")
    for i, line in enumerate(doc.wrap(blurb, ITAL, 21, maxw)):
        doc.add(anim(doc.text(line, ITAL, 21, x0, 146 + i * 26, t["muted"]), "up", .85 + i * .1))
    doc.add(anim(doc.text(f"ON GITHUB SINCE {since.strftime('%B %Y').upper()}", BOLD, 9, x0, 262,
                          t["faint"], ls=1.8), "fade", 1.6))
    doc.add(hline(doc, 286, delay=.6))
    return doc.render()


# ---------------------------------------------------------------- 3. stack marquee

STACK = ["TypeScript", "Next.js", "Svelte", "Supabase", "Godot", "React", "Python", "Three.js", "Tauri", "C#"]
STACK2 = ["GSAP", "Capacitor", "PostgreSQL + pgvector", "Vercel", "Claude API", "Groq", "GDScript",
          "PWA", "Server-sent events", "HTML & CSS"]


def build_stack(theme):
    t = THEMES[theme]
    doc = Doc(W, 128, theme)
    masthead(doc, "§ WHAT I BUILD WITH", "AND WHATEVER THE PROJECT NEEDS NEXT")

    def strip(items, font, size, y, ls, gap, dot_r, color, cls, dur_per_px):
        parts, x = [], 0.0
        for it in items:
            parts.append(doc.text(it, font, size, x, y, color, ls=ls))
            x += doc.width(it, font, size, ls) + gap / 2
            parts.append(f'<circle cx="{f(x)}" cy="{f(y - size * .28)}" r="{dot_r}" fill="{t["accent"]}"/>')
            x += gap / 2
        one = "".join(parts)
        doc.css.append(f"@keyframes {cls}{{to{{transform:translateX({f(-x)}px)}}}}")
        return (f'<g style="animation:{cls} {f(x * dur_per_px)}s linear infinite">{one}'
                f'<g transform="translate({f(x)} 0)">{one}</g><g transform="translate({f(2 * x)} 0)">{one}</g></g>'), x

    doc.defs.append(
        '<linearGradient id="fadeg"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".09" stop-color="#fff"/><stop offset=".91" stop-color="#fff"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'<mask id="edge"><rect width="{W}" height="128" fill="url(#fadeg)"/></mask>')
    a, _ = strip(STACK, ITAL, 40, 80, 0, 46, 3.2, t["ink"], "mq1", .028)
    b, wb = strip(STACK2, BOLD, 10, 110, 2.2, 34, 1.8, t["muted"], "mq2", .045)
    doc.css.append(f"@keyframes mq2{{from{{transform:translateX({f(-wb)}px)}}to{{transform:none}}}}")
    doc.add(f'<g mask="url(#edge)">{anim(a, "fade", .3)}{anim(b, "fade", .5)}</g>')
    return doc.render()


# ---------------------------------------------------------------- 4. work rows

WORK = [
    dict(slug="murderviral", title=[("MURDER VIRAL", SERIF), ("— Case 173", ITAL)],
         desc="A public health detective game, out now on Windows, Android and the web.",
         tags="SVELTE 5 · TAURI 2 · CAPACITOR 8 · PWA", motif="virus"),
    dict(slug="bounce-echo", title=[("Bounce", SERIF), ("Echo", ITAL)],
         desc="A bouncing red ball platformer: 4 worlds, 20 levels, 4 bosses.",
         tags="GODOT 4.7 · GDSCRIPT · WINDOWS · ANDROID TOUCH CONTROLS", motif="bounce"),
    dict(slug="qr-studio", title=[("QR", SERIF), ("Studio", ITAL)],
         desc="Ad-free QR codes made entirely in your browser: styles, logos, live scan check.",
         tags="INSTALLABLE PWA · PNG / SVG EXPORT · NOTHING LEAVES YOUR DEVICE", motif="qr"),
    dict(slug="rag-chatbot", title=[("RAG", SERIF), ("Chatbot", ITAL)],
         desc="Upload PDFs, ask questions, get answers streamed back with source citations.",
         tags="PGVECTOR COSINE SEARCH · CLAUDE · SERVER-SENT EVENTS", motif="rag"),
    dict(slug="resume-roaster", title=[("Resume", SERIF), ("Roaster", ITAL)],
         desc="Drop in a PDF resume and get honest feedback, with optional Groq AI.",
         tags="TYPESCRIPT · GROQ · PDF PARSING", motif="roast"),
]


def motif(doc, kind, x, y):
    """A 160x100 looping illustration at (x, y)."""
    t = doc.t
    a, ink, muted, hair = t["accent"], t["ink"], t["muted"], t["hair"]
    cx, cy = x + 80, y + 50
    if kind == "virus":
        doc.css.append(".spin{transform-box:view-box;transform-origin:%spx %spx;animation:spin 16s linear infinite}"
                       "@keyframes spin{to{transform:rotate(360deg)}}"
                       ".throb{transform-box:fill-box;transform-origin:center;animation:throb 1.8s ease-in-out infinite}"
                       "@keyframes throb{50%%{transform:scale(1.08)}}"
                       ".spread{transform-box:fill-box;transform-origin:center;animation:spread 3.6s ease-out infinite}"
                       "@keyframes spread{0%%{transform:scale(.5);opacity:.7}100%%{transform:scale(2.4);opacity:0}}"
                       % (f(cx), f(cy)))
        rings = "".join(f'<circle class="spread" cx="{f(cx)}" cy="{f(cy)}" r="20" fill="none" stroke="{a}" '
                        f'stroke-width="1" style="animation-delay:{j * 1.2}s"/>' for j in range(3))
        spikes = ""
        for j in range(11):
            ang = j / 11 * math.tau
            x1, y1 = cx + math.cos(ang) * 16, cy + math.sin(ang) * 16
            x2, y2 = cx + math.cos(ang) * 25, cy + math.sin(ang) * 25
            spikes += (f'<path d="M{f(x1)} {f(y1)}L{f(x2)} {f(y2)}" stroke="{a}" stroke-width="2"/>'
                       f'<circle cx="{f(x2)}" cy="{f(y2)}" r="3" fill="{a}"/>')
        body = (f'<circle cx="{f(cx)}" cy="{f(cy)}" r="16" fill="none" stroke="{a}" stroke-width="2"/>'
                f'<circle cx="{f(cx - 5)}" cy="{f(cy - 3)}" r="3.4" fill="{a}"/>'
                f'<circle cx="{f(cx + 5)}" cy="{f(cy + 5)}" r="2.2" fill="{a}" opacity=".6"/>')
        doc.add(rings + f'<g class="spin"><g class="throb">{spikes}{body}</g></g>')
        doc.add(doc.text("CASE 173", BOLD, 8, x + 160, y + 98, muted, "end", 1.8))
    elif kind == "bounce":
        plats = [(x + 10, y + 82, 34), (x + 62, y + 58, 34), (x + 114, y + 74, 36)]
        for px, py, pw in plats:
            doc.add(f'<rect x="{f(px)}" y="{f(py)}" width="{pw}" height="5" rx="2.5" fill="{muted}"/>')
        xs = [px + pw / 2 for px, py, pw in plats]
        tops = [py for _, py, _ in plats]
        period, anims, lands = hop_motion(xs, tops, 6, .55, 30)
        for i, (px, py, pw) in enumerate(plats):
            for e in lands[i]:
                doc.add(f'<ellipse cx="{f(xs[i])}" cy="{f(py)}" rx="6" ry="2" fill="none" stroke="{a}" '
                        f'stroke-width="1.2" opacity="0"><animate attributeName="rx" values="6;6;26;26" '
                        f'keyTimes="0;{f(e / period)};{f(min(e / period + .2, 1))};1" dur="{f(period)}s" '
                        f'repeatCount="indefinite"/><animate attributeName="opacity" values="0;0;.9;0;0" '
                        f'keyTimes="0;{f(max(e / period - .001, 0))};{f(e / period + .001)};'
                        f'{f(min(e / period + .2, .999))};1" dur="{f(period)}s" repeatCount="indefinite"/>'
                        f'</ellipse>')
        doc.add(f'<circle r="6" fill="{a}">{anims()}</circle>')
    elif kind == "qr":
        cell, gap, n = 8, 2, 9
        ox, oy = cx - (n * (cell + gap) - gap) / 2, y + 5
        doc.css.append(".px{animation:px 2.8s steps(1) infinite}@keyframes px{50%{opacity:.12}}"
                       ".scan{animation:scan 2.6s cubic-bezier(.6,0,.4,1) infinite alternate}"
                       f"@keyframes scan{{to{{transform:translateY({n * (cell + gap) - gap}px)}}}}")
        sq = ""
        for r in range(n):
            for c in range(n):
                finder = (r < 3 and c < 3) or (r < 3 and c >= n - 3) or (r >= n - 3 and c < 3)
                if finder:
                    continue
                if rand(r, c, 7) < .5:
                    st = "" if rand(c, r) < .55 else (
                        f' class="px" style="animation-delay:{f(rand(r * 3, c) * 2.8)}s"')
                    sq += (f'<rect x="{f(ox + c * (cell + gap))}" y="{f(oy + r * (cell + gap))}" width="{cell}" '
                           f'height="{cell}" rx="1.5" fill="{ink}"{st}/>')
        for fx, fy in ((0, 0), (n - 3, 0), (0, n - 3)):
            X, Y = ox + fx * (cell + gap), oy + fy * (cell + gap)
            s = 3 * cell + 2 * gap
            sq += (f'<rect x="{f(X + 1)}" y="{f(Y + 1)}" width="{f(s - 2)}" height="{f(s - 2)}" rx="3" fill="none" '
                   f'stroke="{ink}" stroke-width="2"/><rect x="{f(X + cell / 2 + 3)}" y="{f(Y + cell / 2 + 3)}" '
                   f'width="{f(s - cell - 6)}" height="{f(s - cell - 6)}" rx="1.5" fill="{a}"/>')
        sq += (f'<g class="scan"><rect x="{f(ox - 8)}" y="{f(oy - 1)}" width="{f(n * (cell + gap) + 14)}" '
               f'height="2" rx="1" fill="{a}"/><rect x="{f(ox - 8)}" y="{f(oy - 7)}" '
               f'width="{f(n * (cell + gap) + 14)}" height="14" fill="{a}" opacity=".12"/></g>')
        doc.add(sq)
    elif kind == "rag":
        px, py = x + 8, y + 18
        doc.css.append(".hl{animation:hl 2.4s ease-in-out infinite}@keyframes hl{0%,100%{opacity:.25}50%{opacity:1}}"
                       ".flow{animation:flow 1s linear infinite}@keyframes flow{to{stroke-dashoffset:-12}}"
                       ".dot{transform-box:fill-box;transform-origin:center;animation:dot 1.2s ease-in-out infinite}"
                       "@keyframes dot{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-5px)}}")
        page = (f'<rect x="{px + 6}" y="{py - 6}" width="46" height="62" rx="3" fill="none" stroke="{hair}"/>'
                f'<rect x="{px}" y="{py}" width="46" height="62" rx="3" fill="{t["l0"]}" stroke="{muted}"/>')
        for j, wdt in enumerate((32, 26, 34, 22, 30)):
            ly = py + 10 + j * 10
            page += f'<rect x="{px + 7}" y="{ly}" width="{wdt}" height="3" rx="1.5" fill="{muted}" opacity=".7"/>'
        page += (f'<rect class="hl" x="{px + 4}" y="{py + 27}" width="38" height="9" rx="2" fill="{a}" '
                 f'opacity=".5"/>')
        bx, by = x + 92, y + 22
        bubble = (f'<path d="M{bx} {by}h58a6 6 0 0 1 6 6v28a6 6 0 0 1-6 6h-40l-10 9v-9h-8a6 6 0 0 1-6-6v-28a6 6 0 0 1 '
                  f'6-6z" fill="none" stroke="{ink}" stroke-width="1.4"/>')
        dots = "".join(f'<circle class="dot" cx="{bx + 15 + j * 14}" cy="{by + 20}" r="3.4" fill="{a}" '
                       f'style="animation-delay:{f(j * .16)}s"/>' for j in range(3))
        cite = doc.text("[1]", BOLD, 9, bx + 58, by + 52, muted, "end")
        link = (f'<path class="flow" d="M{px + 46} {py + 31}C{px + 66} {py + 31} {bx - 22} {by + 20} {bx - 7} {by + 20}" '
                f'fill="none" stroke="{a}" stroke-width="1.4" stroke-dasharray="3 3"/>')
        doc.add(page + link + bubble + dots + cite)
    elif kind == "roast":
        px, py = x + 40, y + 8
        page = f'<rect x="{px}" y="{py}" width="62" height="84" rx="3" fill="{t["l0"]}" stroke="{muted}"/>'
        page += f'<rect x="{px + 8}" y="{py + 9}" width="28" height="5" rx="2" fill="{ink}"/>'
        for j, wdt in enumerate((44, 38, 46, 30, 42, 36)):
            page += (f'<rect x="{px + 8}" y="{py + 22 + j * 9}" width="{wdt}" height="3" rx="1.5" fill="{muted}" '
                     f'opacity=".7"/>')
        doc.css.append(
            ".mk{stroke-dasharray:1000;animation:mk 5s ease-in-out infinite both}"
            "@keyframes mk{0%{stroke-dashoffset:1000;opacity:1}18%{stroke-dashoffset:0}85%{stroke-dashoffset:0;opacity:1}"
            "100%{stroke-dashoffset:0;opacity:0}}"
            ".fl{transform-box:fill-box;transform-origin:50% 100%;animation:fl .5s ease-in-out infinite alternate}"
            "@keyframes fl{to{transform:scale(.86,1.14) skewX(-4deg)}}")
        marks = [
            f'M{px + 4} {py + 25}c10-7 44-6 48 0 3 5-40 7-48 1',
            f'M{px + 6} {py + 41}h46',
            f'M{px + 64} {py + 54}c6-4 12 2 6 6-3 2-3 5-2 7M{px + 68} {py + 72}v.5',
        ]
        for j, d in enumerate(marks):
            page += (f'<path class="mk" d="{d}" pathLength="1000" fill="none" stroke="{a}" stroke-width="1.8" '
                     f'stroke-linecap="round" style="animation-delay:{f(j * .5)}s"/>')
        fx, fy = px - 18, py + 84
        page += (f'<path class="fl" d="M{fx} {fy}c-9 0-12-8-8-15 2-4 5-6 4-11 6 3 9 8 8 12 2-1 3-3 3-5 4 5 3 19-7 19z" '
                 f'fill="{a}"/><path class="fl" d="M{fx} {fy}c-4 0-6-4-4-7 1-2 3-3 2-6 4 2 6 5 6 8 0 3-1 5-4 5z" '
                 f'fill="{t["soft"]}" style="animation-delay:.2s"/>')
        doc.add(page)


def build_work_row(theme, i, item):
    t = THEMES[theme]
    doc = Doc(W, 132, theme)
    doc.add(hline(doc, .5, delay=i * .1))
    doc.add(anim(doc.text(f"{i + 1:02d}", BOLD, 11, 1, 50, t["faint"], ls=1.5), "fade", .2))
    x, title = 50, ""
    for s, font in item["title"]:
        title += doc.text(s, font, 44, x, 56, t["ink"])
        x += doc.width(s, font, 44) + 11
    doc.add(anim(title, "up", .15))
    doc.add(anim(doc.text(item["desc"], SANS, 14.5, 52, 86, t["muted"]), "up", .3))
    doc.add(anim(doc.text(item["tags"], BOLD, 8.5, 52, 112, t["faint"], ls=1.7), "up", .45))
    doc.add(f'<g class="fade" style="animation-delay:.5s">')
    motif(doc, item["motif"], 690, 16)
    doc.add("</g>")
    doc.css.append(".nudge{animation:nudge 1.6s ease-in-out infinite}"
                   "@keyframes nudge{50%{transform:translate(3px,-3px)}}")
    ax, ay = W - 16, 34
    doc.add(f'<g class="nudge"><path d="M{ax - 12} {ay + 12}L{ax} {ay}M{ax - 9} {ay}H{ax}V{ay + 9}" '
            f'fill="none" stroke="{t["ink"]}" stroke-width="1.6" stroke-linecap="round"/></g>')
    return doc.render()


def build_work_head(theme):
    doc = Doc(W, 34, theme)
    masthead(doc, "§ SELECTED WORK", f"{len(WORK):02d} PROJECTS · TAP A ROW TO OPEN IT")
    doc.body.pop()  # the first row draws its own rule
    return doc.render()


# ---------------------------------------------------------------- 5. footer

def build_footer(theme):
    t = THEMES[theme]
    doc = Doc(W, 128, theme)
    doc.add(hline(doc, .5))
    doc.add(anim(doc.text("Just another", SERIF, 46, 0, 78, t["ink"])
                 + doc.text("playground.", ITAL, 46, doc.width("Just another", SERIF, 46) + 13, 78, t["ink"]),
                 "up", .2))
    doc.add(anim(doc.text("THANKS FOR SCROLLING THIS FAR", BOLD, 9, W - 1, 74, t["faint"], "end", 1.8), "fade", .5))
    floor = 112
    doc.add(f'<path d="M0 {floor + .5}H{W}" stroke="{t["hair"]}"/>')
    r = 7
    doc.css.append(f".roll{{animation:roll 11s linear infinite}}"
                   f"@keyframes roll{{from{{transform:translateX(-20px)}}to{{transform:translateX({W + 20}px)}}}}"
                   f".spinb{{transform-box:fill-box;transform-origin:center;animation:spinb .9s linear infinite}}"
                   f"@keyframes spinb{{to{{transform:rotate(360deg)}}}}")
    doc.add(f'<g class="roll"><g class="spinb"><circle cx="0" cy="{floor - r}" r="{r}" fill="{t["accent"]}"/>'
            f'<circle cx="-2.6" cy="{floor - r - 2.6}" r="1.9" fill="#fff" opacity=".6"/></g></g>')
    return doc.render()


# ---------------------------------------------------------------- main

def main():
    OUT.mkdir(exist_ok=True)
    data_file = os.environ.get("CONTRIB_JSON")
    user = json.load(open(data_file))["data"]["user"] if data_file else fetch_calendar()
    today = dt.date.today()
    for theme in THEMES:
        files = {
            "header": build_header(theme, user, today),
            "contributions": build_contrib(theme, user, today),
            "stack": build_stack(theme),
            "work": build_work_head(theme),
            "footer": build_footer(theme),
        }
        for i, item in enumerate(WORK):
            files[f"work-{item['slug']}"] = build_work_row(theme, i, item)
        for name, svg in files.items():
            (OUT / f"{name}-{theme}.svg").write_text(svg, encoding="utf-8")
    for p in sorted(OUT.glob("*-dark.svg")):
        print(f"{p.name:32} {p.stat().st_size / 1024:6.1f} KB")


if __name__ == "__main__":
    main()
