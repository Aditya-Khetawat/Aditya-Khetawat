"""Generate the SVG assets for the GitHub profile README.

Run:  python build.py
Writes light/dark variants of the header banner, the contributions city (built
from GitHub's public contribution calendar), the project cards and the research
card into ./assets. Edit the data at the bottom and re-run to update; a daily
GitHub Action re-runs it so the city stays current.
Palette and type mirror adityakhetawat.vercel.app.
"""
import base64
import datetime as dt
import math
import os
import random
import re
import textwrap
import urllib.request
from xml.sax.saxutils import escape

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

SERIF = "'Instrument Serif','Iowan Old Style','Palatino Linotype',Palatino,Georgia,serif"
SANS = "Geist,-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "'Geist Mono',ui-monospace,'SF Mono','Cascadia Code',Consolas,Menlo,monospace"

# UI tokens copied from the portfolio's :root and .dark variables
UI = {
    "light": dict(bg="#fafafa", surface="#ffffff", surface2="#f2f2f4", rule="#e2e2e6",
                  fg="#18181b", muted="#62626d", live="#16a34a", award="#b45309", paper="#6d28d9"),
    "dark": dict(bg="#0e0e10", surface="#151518", surface2="#1c1c20", rule="#2a2a30",
                 fg="#ededef", muted="#9494a0", live="#22c55e", award="#f59e0b", paper="#a78bfa"),
}

# Pixel-banner palettes: night = portfolio's night sky, day = its daytime counterpart
SKY = {
    "dark": dict(sky=["#060918", "#0a0f26", "#0f1634", "#141d42", "#1a2550", "#222f5e"],
                 star="#f4f1ff", orb="#f1edd6", glow="#9aa8e0", cloud="#253058", cloudShade="#1a2347",
                 far="#26346a", farLit="#34477f", snow="#c6cfec", snowShade="#7d8aba",
                 near="#17214a", nearLit="#222e5f", nearSnow="#6f7cab",
                 forestFar="#0d142e", forestNear="#080d22", meadow="#0f1731", meadowLit="#141f3d",
                 cabin="#10162c", roof="#0a0e1f", window="#ffc56b",
                 ink="#eef1ff", inkShadow="#060918", sub="#c3c9e6", live="#22c55e",
                 water="#141f48", waterLit="#94a6e0", smoke="#3b4670"),
    "light": dict(sky=["#6fa8dc", "#7fb3e2", "#92bfe8", "#a6cbed", "#bcd8f1", "#d3e5f5"],
                  star=None, orb="#fff6cc", glow="#ffe38a", cloud="#ffffff", cloudShade="#dbe8f4",
                  far="#8ea6cb", farLit="#a9bedd", snow="#ffffff", snowShade="#d4e0ef",
                  near="#5d7ca5", nearLit="#7593bb", nearSnow="#e3ebf5",
                  forestFar="#3d6a4e", forestNear="#2a4c38", meadow="#5f9450", meadowLit="#6fa35d",
                  cabin="#6b4a32", roof="#46301f", window="#ffd98a",
                  ink="#0f1424", inkShadow="#ffffff", sub="#22304d", live="#16a34a",
                  water="#5d93c9", waterLit="#eaf4ff", smoke="#f4f7fb"),
}

W, H, PX = 256, 72, 5  # banner grid (cells) and cell size -> 1280 x 360


def rle_rects(grid):
    """Merge vertical runs of equal colour, then emit one <path> per colour (small files)."""
    paths = {}
    for x in range(W):
        y = 0
        while y < H:
            c = grid[y][x]
            y0 = y
            while y < H and grid[y][x] == c:
                y += 1
            if c:
                paths.setdefault(c, []).append(f"M{x*PX} {y0*PX}h{PX}v{(y-y0)*PX}h-{PX}z")
    return [f'<path fill="{c}" d="{"".join(d)}"/>' for c, d in paths.items()]


def ridge(seed, peaks, slope):
    """Pixel mountain range: each peak is (column, top row); slopes step down with a little jitter."""
    rnd = random.Random(seed)
    jitter = [rnd.choice((0, 0, 0, 1)) for _ in range(W)]
    hs, owner = [], []
    for x in range(W):
        best, who = H, 0
        for i, (px, top) in enumerate(peaks):
            v = top + int(abs(x - px) * slope) + jitter[x]
            if v < best:
                best, who = v, i
        hs.append(best)
        owner.append(peaks[who][0])
    return hs, owner


def paint_mountains(grid, rng, col, lit, snow, snow_shade, snow_line):
    hs, owner = rng
    for x in range(W):
        top = hs[x]
        sunny = x <= owner[x]  # faces left, toward the light
        cap = max(0, snow_line - top)  # higher peaks hold more snow
        for y in range(max(top, 0), H):
            depth = y - top
            c = lit if sunny else col
            if depth < cap // 2 + (1 if cap else 0) - (x % 3 == 0 and depth > 0):
                c = snow if sunny else snow_shade
            grid[y][x] = c


def pine(grid, cx, base, height, col):
    for r in range(height):
        half = (r * 3) // 5 if r < height - 1 else 0
        y = base - height + r
        for x in range(cx - half, cx + half + 1):
            if 0 <= x < W and 0 <= y < H:
                grid[y][x] = col
    if 0 <= base < H:
        grid[base][cx] = col


def banner(theme):
    p = SKY[theme]
    night = theme == "dark"
    rnd = random.Random(7)
    grid = [[None] * W for _ in range(H)]
    BW, BH = W * PX, H * PX

    # sky bands as whole rects; a checker pattern dithers each seam (keeps the file small)
    bands = p["sky"]
    band_rows = 8
    sky = []
    for i, c in enumerate(bands):
        rows = H if i == len(bands) - 1 else band_rows
        sky.append(f'<rect x="0" y="{i*band_rows*PX}" width="{BW}" height="{rows*PX}" fill="{c}"/>')
        if i + 1 < len(bands):
            sky.append(f'<pattern id="d{i}" width="{2*PX}" height="{2*PX}" patternUnits="userSpaceOnUse">'
                       f'<rect width="{PX}" height="{PX}" fill="{bands[i+1]}"/>'
                       f'<rect x="{PX}" y="{PX}" width="{PX}" height="{PX}" fill="{bands[i+1]}"/></pattern>'
                       f'<rect x="0" y="{((i+1)*band_rows-2)*PX}" width="{BW}" height="{2*PX}" fill="url(#d{i})"/>')

    # aurora (night) / sun haze (day), behind the mountains
    if night:
        sky.append(
            '<defs><linearGradient id="au" x1="0" y1="1" x2="0" y2="0">'
            '<stop offset="0" stop-color="#4ade80" stop-opacity=".55"/>'
            '<stop offset=".45" stop-color="#22c55e" stop-opacity=".22"/>'
            '<stop offset="1" stop-color="#22c55e" stop-opacity="0"/></linearGradient>'
            '<linearGradient id="au2" x1="0" y1="1" x2="0" y2="0">'
            '<stop offset="0" stop-color="#2dd4bf" stop-opacity=".45"/>'
            '<stop offset="1" stop-color="#818cf8" stop-opacity="0"/></linearGradient>'
            '<filter id="bl" x="-10%" y="-40%" width="120%" height="180%"><feGaussianBlur stdDeviation="7"/></filter></defs>'
            '<g filter="url(#bl)" opacity=".55">'
            '<path class="au1" fill="url(#au)" d="M-80 205C120 150 260 90 420 150S760 120 900 95 1180 140 1360 110V175C1180 205 1000 160 880 175S560 215 420 210 120 230 -80 250Z"/>'
            '<path class="au2" fill="url(#au2)" d="M-80 150C160 120 300 175 520 120S900 60 1060 110 1260 80 1360 70V120C1220 140 1080 150 980 150S700 175 520 175 200 180 -80 200Z"/>'
            '</g>')
    else:
        sky.append(f'<defs><radialGradient id="sun"><stop offset="0" stop-color="{p["glow"]}" stop-opacity=".55"/>'
                   f'<stop offset="1" stop-color="{p["glow"]}" stop-opacity="0"/></radialGradient></defs>'
                   f'<circle cx="1082" cy="62" r="170" fill="url(#sun)"/>')

    # tall peaks toward the edges, low ones behind the name (columns ~70-186)
    far = ridge(11, [(14, 30), (44, 35), (78, 42), (128, 45), (176, 41), (212, 31), (243, 36)], 0.75)
    near = ridge(23, [(0, 44), (34, 46), (100, 50), (156, 49), (226, 45), (255, 47)], 0.55)
    paint_mountains(grid, far, p["far"], p["farLit"], p["snow"], p["snowShade"], snow_line=40)
    paint_mountains(grid, near, p["near"], p["nearLit"], p["nearSnow"], p["nearSnow"], snow_line=46)

    for cx in range(2, W, 5):  # far treeline
        pine(grid, cx + rnd.randint(-1, 1), 57, rnd.randint(4, 7), p["forestFar"])
    for y in range(57, 59):
        for x in range(W):
            grid[y][x] = p["forestFar"]
    for y in range(59, 63):  # meadow with a lit edge
        for x in range(W):
            grid[y][x] = p["meadowLit"] if y == 59 else p["meadow"]

    # cabin (window is drawn separately so it can glow)
    cab_x, cab_y = 186, 61
    for y in range(cab_y - 4, cab_y + 1):
        for x in range(cab_x, cab_x + 9):
            grid[y][x] = p["cabin"]
    for r in range(4):
        for x in range(cab_x - 1 + r, cab_x + 10 - r):
            grid[cab_y - 5 - r][x] = p["roof"]
    for y in range(cab_y - 10, cab_y - 6):  # chimney
        grid[y][cab_x + 6] = p["roof"]
        grid[y][cab_x + 7] = p["roof"]

    for cx in list(range(0, 180, 7)) + list(range(201, W, 7)):  # near trees, leaving the cabin clear
        pine(grid, cx + rnd.randint(-2, 2), 62, rnd.randint(6, 9), p["forestNear"])

    # lake: dark shoreline reflection, then water
    for y in range(63, H):
        for x in range(W):
            grid[y][x] = p["water"]
    for x in range(W):
        for y in range(63, 63 + rnd.choice((1, 1, 2, 2, 3))):
            grid[y][x] = p["forestNear"]

    rects = rle_rects(grid)
    extra = []

    # moon / sun
    orb_x, orb_y = 1082.5, 62.5  # half-cell offsets keep the pixel rows on whole pixels
    extra.append(f'<circle cx="{orb_x}" cy="{orb_y}" r="46" fill="{p["glow"]}" opacity=".16"/>')
    extra.append(f'<circle cx="{orb_x}" cy="{orb_y}" r="30" fill="{p["glow"]}" opacity=".18"/>')
    for dy in range(-4, 5):
        half = int(math.sqrt(max(0, 20.25 - dy * dy)))
        extra.append(f'<rect x="{orb_x-(half+0.5)*PX:.0f}" y="{orb_y+dy*PX-PX/2:.0f}" '
                     f'width="{(2*half+1)*PX}" height="{PX}" fill="{p["orb"]}"/>')
    if night:  # carve a crescent
        for dy in range(-4, 5):
            half = int(math.sqrt(max(0, 16 - dy * dy)))
            if half:
                extra.append(f'<rect x="{orb_x+PX*2-(half+0.5)*PX:.0f}" y="{orb_y-PX+dy*PX-PX/2:.0f}" '
                             f'width="{(2*half+1)*PX}" height="{PX}" fill="{bands[1]}"/>')

    # reflection of the moon / sun on the lake, shimmering
    refl = []
    for k, (row, wid) in enumerate([(65, 8), (66, 5), (67, 9), (68, 4), (69, 7), (70, 3), (71, 5)]):
        x0 = int(orb_x // PX) - wid // 2 + rnd.randint(-1, 1)
        refl.append(f'<rect class="sh{k % 3}" x="{x0*PX}" y="{row*PX}" width="{wid*PX}" height="{PX}" '
                    f'fill="{p["waterLit"]}"/>')
    for k in range(16):  # glints elsewhere on the water
        x0, row = rnd.randrange(4, W - 6), rnd.randrange(65, H)
        if abs(x0 * PX - orb_x) < 70:
            continue
        refl.append(f'<rect class="sh{k % 3}" x="{x0*PX}" y="{row*PX}" width="{rnd.randint(2,4)*PX}" '
                    f'height="{PX}" fill="{p["waterLit"]}" opacity=".35"/>')
    extra.append("".join(refl))

    if p["star"]:
        stars = []
        for k in range(90):
            x, y = rnd.randrange(W), rnd.randrange(0, 30)
            if far[0][x] <= y + 2 or (72 <= x <= 184 and 11 <= y <= 37):  # keep the name clean
                continue
            size = PX if rnd.random() < 0.8 else PX * 2
            stars.append(f'<rect class="t{k % 3}" x="{x*PX}" y="{y*PX}" width="{size}" height="{size}" fill="{p["star"]}"/>')
        extra.insert(0, '<g>' + "".join(stars) + "</g>")
        # shooting star, top-left, clear of the name
        extra.append('<defs><linearGradient id="tail" x1="1" y1="1" x2="0" y2="0">'
                     f'<stop offset="0" stop-color="{p["star"]}"/><stop offset="1" stop-color="{p["star"]}" stop-opacity="0"/>'
                     '</linearGradient></defs>'
                     '<g class="shoot"><path d="M0 0L-90-34" stroke="url(#tail)" stroke-width="3"/>'
                     f'<rect x="-3" y="-3" width="6" height="6" fill="{p["star"]}"/></g>')

    def cloud(x, y, w, cls):
        cells = []
        for r, (off, ln) in enumerate([(3, w - 6), (1, w - 2), (0, w)]):
            col = p["cloud"] if r < 2 else p["cloudShade"]
            cells.append(f'<rect x="{(x+off)*PX}" y="{(y+r)*PX}" width="{ln*PX}" height="{PX}" fill="{col}"/>')
        return f'<g class="{cls}">' + "".join(cells) + "</g>"

    extra.append(cloud(18, 9, 22, "c1"))
    extra.append(cloud(150, 16, 16, "c2"))
    extra.append(cloud(228, 23, 12, "c1"))

    # chimney smoke
    sx, sy = (cab_x + 6) * PX, (cab_y - 11) * PX
    extra.append("".join(
        f'<rect class="puff" style="animation-delay:{d}s" x="{sx}" y="{sy}" width="{PX*2}" height="{PX*2}" '
        f'fill="{p["smoke"]}"/>' for d in (0, 1.6, 3.2)))

    # cabin window glow
    extra.append(f'<g opacity=".14"><rect class="win" x="{(cab_x+1)*PX}" y="{(cab_y-5)*PX}" width="{PX*7}" '
                 f'height="{PX*6}" fill="{p["window"]}"/></g>')
    extra.append(f'<rect class="win" x="{(cab_x+3)*PX}" y="{(cab_y-3)*PX}" width="{PX*3}" height="{PX*2}" '
                 f'fill="{p["window"]}"/>')

    if night:  # fireflies over the meadow
        flies = []
        for k in range(14):
            x0 = rnd.randrange(4, W - 4) * PX
            y0 = rnd.randrange(52, 62) * PX
            flies.append(f'<rect class="ff{k % 3}" x="{x0}" y="{y0}" width="{PX-1}" height="{PX-1}" fill="#d9f99d"/>')
        extra.append("".join(flies))
    else:  # birds crossing the sky
        birds = []
        for k, (y0, s, dur, delay) in enumerate([(70, 1.0, 46, 0), (88, .8, 46, 0), (60, .7, 58, 14)]):
            birds.append(
                f'<g class="bird" style="animation-duration:{dur}s;animation-delay:-{delay + k*3}s">'
                f'<g transform="translate(0 {y0})">'
                f'<path class="wa" d="M0 0l{7*s:.1f} {5*s:.1f}l{7*s:.1f}-{5*s:.1f}" fill="none" stroke="{p["ink"]}" stroke-width="2.4" opacity=".65"/>'
                f'<path class="wb" d="M0 {5*s:.1f}l{7*s:.1f}-{3*s:.1f}l{7*s:.1f} {3*s:.1f}" fill="none" stroke="{p["ink"]}" stroke-width="2.4" opacity=".65"/>'
                f'</g></g>')
        extra.append("".join(birds))

    title = "Aditya Khetawat"
    sub = "FULL-STACK &amp; AI ENGINEER"
    text = (
        f'<text x="640" y="134" text-anchor="middle" font-family="{SERIF}" font-size="76" '
        f'fill="{p["inkShadow"]}" opacity=".55" transform="translate(3 3)">{title}</text>'
        f'<text x="640" y="134" text-anchor="middle" font-family="{SERIF}" font-size="76" '
        f'fill="{p["ink"]}">{title}</text>'
        f'<text x="640" y="176" text-anchor="middle" font-family="{MONO}" font-size="17" '
        f'letter-spacing="5" fill="{p["sub"]}">{sub}<tspan class="cur" fill="{p["live"]}"> █</tspan></text>'
    )

    style = """
<style>
.t0{animation:tw 3.2s steps(2) infinite}
.t1{animation:tw 4.6s steps(2) infinite 1.3s}
.t2{animation:tw 5.8s steps(2) infinite 2.1s}
@keyframes tw{0%,100%{opacity:1}50%{opacity:.25}}
.c1{animation:drift 26s ease-in-out infinite alternate}
.c2{animation:drift 34s ease-in-out infinite alternate-reverse}
@keyframes drift{from{transform:translateX(-18px)}to{transform:translateX(18px)}}
.win{animation:glow 5s ease-in-out infinite}
@keyframes glow{0%,100%{opacity:1}45%{opacity:.82}55%{opacity:.95}}
.au1{animation:sway 18s ease-in-out infinite alternate}
.au2{animation:sway 24s ease-in-out infinite alternate-reverse}
@keyframes sway{from{transform:translateX(-40px);opacity:.75}to{transform:translateX(40px);opacity:1}}
.shoot{opacity:0;animation:shoot 11s linear infinite 3s}
@keyframes shoot{0%{transform:translate(140px,10px);opacity:0}1%{opacity:1}
  7%{transform:translate(330px,82px);opacity:0}100%{transform:translate(330px,82px);opacity:0}}
.sh0{animation:sh 2.4s steps(2) infinite}.sh1{animation:sh 3.1s steps(2) infinite .8s}
.sh2{animation:sh 3.7s steps(2) infinite 1.5s}
@keyframes sh{0%,100%{opacity:1}50%{opacity:.35}}
.puff{opacity:0;animation:puff 4.8s ease-out infinite}
@keyframes puff{0%{transform:translate(0,0);opacity:.6}100%{transform:translate(-16px,-48px);opacity:0}}
.ff0{animation:ff 4s ease-in-out infinite}.ff1{animation:ff 5.5s ease-in-out infinite 1.2s}
.ff2{animation:ff 6.5s ease-in-out infinite 2.6s}
@keyframes ff{0%,100%{opacity:0;transform:translate(0,0)}30%{opacity:1}60%{opacity:.7;transform:translate(8px,-6px)}}
.bird{animation:fly linear infinite}
@keyframes fly{from{transform:translateX(-60px)}to{transform:translateX(1340px)}}
.wa{animation:flap .5s steps(1) infinite}.wb{animation:flap .5s steps(1) infinite reverse}
@keyframes flap{0%{opacity:.65}50%{opacity:0}}
.cur{animation:blink 1.1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}.shoot,.puff{opacity:0}}
</style>"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{BW}" height="{BH}" viewBox="0 0 {BW} {BH}" '
        f'role="img" aria-labelledby="t">'
        f'<title id="t">Aditya Khetawat, Full-stack and AI Engineer</title>{style}'
        f'<defs><clipPath id="r"><rect width="{BW}" height="{BH}" rx="18"/></clipPath></defs>'
        f'<g clip-path="url(#r)" shape-rendering="crispEdges">{"".join(sky)}{"".join(rects)}{"".join(extra)}</g>'
        f'{text}</svg>'
    )


GITHUB_USER = "Aditya-Khetawat"


def fetch_contributions(user=GITHUB_USER):
    """Daily counts from GitHub's public contribution calendar: [(date, level 0-4, count)], oldest first."""
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "profile-readme-builder"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8")
    cells = re.findall(r'<td[^>]*data-date="([\d-]+)"[^>]*id="([^"]+)"[^>]*data-level="(\d)"', html)
    tips = dict(re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]+)</tool-tip>', html))
    days = []
    for date, cid, level in cells:
        m = re.match(r"(\d[\d,]*) contribution", tips.get(cid, ""))
        days.append((dt.date.fromisoformat(date), int(level), int(m.group(1).replace(",", "")) if m else 0))
    days.sort()
    if len(days) < 300:
        raise ValueError(f"only parsed {len(days)} days; GitHub's markup may have changed")
    return days


CITY = {
    "dark": dict(sky0="#060918", sky1="#141d42", star="#f4f1ff", ink="#eef1ff", muted="#9aa3c7",
                 body=("#121a34", "#151e3d", "#10172e"), roof="#0a0e1f", street="#0a0f22", lane="#2a3566",
                 win=("#1b2447", "#a77b3c", "#d9a04a", "#ffc56b", "#fff1c9"), glow="#ffc56b",
                 beacon="#ef4444", car="#c3c9e6", lamp="#ffe3a3", tail="#ef4444"),
    "light": dict(sky0="#eaf2fb", sky1="#d3e5f5", star=None, ink="#0f1424", muted="#4d5874",
                  body=("#a3b5cc", "#97abc5", "#aebfd4"), roof="#7f94b1", street="#9aabc1", lane="#eef3f9",
                  win=("#d3deeb", "#9be9a8", "#40c463", "#30a14e", "#216e39"), glow="#40c463",
                  beacon="#ef4444", car="#22304d", lamp="#fff6cc", tail="#ef4444"),
}


def city(theme, days):
    c = CITY[theme]
    night = theme == "dark"
    rnd = random.Random(42)
    CW, CH = 1280, 420
    base = 360  # street level
    weeks = [days[i:i + 7] for i in range(0, len(days), 7)]
    # pad a partial first week so weekdays line up (GitHub weeks start on Sunday)
    first_wd = (days[0][0].weekday() + 1) % 7
    if first_wd:
        weeks = [[None] * first_wd + days[:7 - first_wd]] + [days[i:i + 7] for i in range(7 - first_wd, len(days), 7)]

    total = sum(d[2] for d in days)
    active = sum(1 for d in days if d[2])
    best = max(days, key=lambda d: d[2])
    streak = run = 0
    for d in days:
        run = run + 1 if d[2] else 0
        streak = max(streak, run)

    x0, span = 40, 1200
    slot = span / len(weeks)
    bw = int(slot) - 4
    floor_h = 9
    weekly = [sum(d[2] for d in w if d) for w in weeks]
    peak_week = max(range(len(weeks)), key=lambda i: weekly[i])

    bodies, windows, glows, roofs, flicker = [], [], [], [], []
    month_labels = []
    last_month = None
    for i, w in enumerate(weeks):
        bx = round(x0 + i * slot + 2)
        extra = min(12, round(math.sqrt(weekly[i]) * 1.6)) + rnd.randint(0, 2)
        floors = 7 + extra
        top = base - floors * floor_h - 6
        bodies.append(f'<rect x="{bx}" y="{top}" width="{bw}" height="{base-top}" fill="{c["body"][i % 3]}"/>')
        # rooftop variety
        kind = rnd.randrange(4)
        if i == peak_week:
            roofs.append(f'<rect x="{bx + bw//2 - 1}" y="{top-26}" width="2" height="26" fill="{c["roof"]}"/>'
                         f'<rect class="beacon" x="{bx + bw//2 - 2}" y="{top-30}" width="4" height="4" fill="{c["beacon"]}"/>')
        elif kind == 0:
            roofs.append(f'<rect x="{bx+3}" y="{top-7}" width="{bw-6}" height="7" fill="{c["body"][i % 3]}"/>')
        elif kind == 1:
            roofs.append(f'<rect x="{bx+bw-8}" y="{top-9}" width="6" height="9" fill="{c["roof"]}"/>')
        elif kind == 2:
            roofs.append(f'<rect x="{bx+bw//2}" y="{top-12}" width="1.5" height="12" fill="{c["roof"]}"/>')
        # windows: bottom 7 floors are the days (Sunday on top, like GitHub's grid), the rest stay dark
        for f in range(floors):
            wy = base - (f + 1) * floor_h
            if f < 7:
                d = w[6 - f] if 6 - f < len(w) else None
                lvl = d[1] if d else 0
            else:
                lvl = 0
            col = c["win"][lvl]
            for wx in (bx + 3, bx + bw - 8):
                windows.append(f'<rect x="{wx}" y="{wy+2}" width="5" height="5" fill="{col}"/>')
            if lvl == 4:
                glows.append(f'<rect x="{bx}" y="{wy}" width="{bw}" height="{floor_h}" fill="{c["glow"]}"/>')
            elif lvl >= 2 and rnd.random() < 0.18:
                flicker.append(f'<rect class="fl{len(flicker) % 3}" x="{bx+3}" y="{wy+2}" width="5" height="5" fill="{c["win"][0]}"/>')
        first = next((d for d in w if d), None)
        if first and first[0].month != last_month:
            if last_month is not None or first[0].day <= 7:
                month_labels.append(f'<text x="{bx}" y="{base+46}" font-family="{MONO}" font-size="15" '
                                    f'fill="{c["muted"]}">{first[0].strftime("%b")}</text>')
            last_month = first[0].month

    stars = ""
    if c["star"]:
        stars = "".join(
            f'<rect class="t{k % 3}" x="{rnd.randrange(20, CW-20)}" y="{rnd.randrange(14, 170)}" width="3" height="3" '
            f'fill="{c["star"]}" opacity=".8"/>' for k in range(55))

    def stat(x, value, label):
        return (f'<text x="{x}" y="78" text-anchor="end" font-family="{SANS}" font-size="30" font-weight="600" '
                f'fill="{c["ink"]}">{escape(value)}</text>'
                f'<text x="{x}" y="100" text-anchor="end" font-family="{SANS}" font-size="14" '
                f'fill="{c["muted"]}">{escape(label)}</text>')

    head = (
        f'<text x="40" y="84" font-family="{SERIF}" font-size="64" fill="{c["ink"]}">{total:,}</text>'
        f'<text x="{54 + len(f"{total:,}") * 31}" y="84" font-family="{SERIF}" font-style="italic" font-size="28" '
        f'fill="{c["ink"]}">contributions in the last year</text>'
        f'<text x="41" y="116" font-family="{MONO}" font-size="16" letter-spacing=".4" fill="{c["muted"]}">'
        f'Each building is a week; each lit window, a day with commits.</text>'
        + stat(1240, f'{best[2]}', f'busiest day, {best[0]:%b} {best[0].day}')
        + stat(1060, f'{streak} days', 'longest streak')
        + stat(900, f'{active}', 'active days')
    )

    legend_x, ly = 92, 148
    legend = (f'<text x="{legend_x - 8}" y="{ly}" text-anchor="end" font-family="{MONO}" font-size="14" '
              f'fill="{c["muted"]}">less</text>'
              + "".join(f'<rect x="{legend_x + k*16}" y="{ly-11}" width="12" height="12" fill="{col}"/>'
                        for k, col in enumerate(c["win"]))
              + f'<text x="{legend_x + 5*16 + 4}" y="{ly}" font-family="{MONO}" font-size="14" '
              f'fill="{c["muted"]}">more</text>')

    street = (f'<rect x="0" y="{base}" width="{CW}" height="22" fill="{c["street"]}"/>'
              + "".join(f'<rect x="{k}" y="{base+10}" width="18" height="2" fill="{c["lane"]}"/>'
                        for k in range(10, CW, 42)))
    cars = (
        f'<g class="carA"><rect x="0" y="{base+3}" width="22" height="6" rx="2" fill="{c["car"]}"/>'
        f'<rect x="22" y="{base+5}" width="5" height="2" fill="{c["lamp"]}"/></g>'
        f'<g class="carB"><rect x="0" y="{base+13}" width="22" height="6" rx="2" fill="{c["car"]}"/>'
        f'<rect x="-3" y="{base+15}" width="3" height="2" fill="{c["tail"]}"/></g>'
    )

    style = """<style>
.t0{animation:tw 3.2s steps(2) infinite}.t1{animation:tw 4.6s steps(2) infinite 1.3s}
.t2{animation:tw 5.8s steps(2) infinite 2.1s}
@keyframes tw{0%,100%{opacity:.8}50%{opacity:.2}}
.beacon{animation:bk 1.6s steps(1) infinite}@keyframes bk{50%{opacity:.15}}
.fl0{opacity:0;animation:fl 7s steps(1) infinite}.fl1{opacity:0;animation:fl 9s steps(1) infinite 2s}
.fl2{opacity:0;animation:fl 11s steps(1) infinite 5s}
@keyframes fl{0%,88%{opacity:0}90%{opacity:1}94%{opacity:0}96%{opacity:1}98%{opacity:0}}
.carA{animation:ca 16s linear infinite}@keyframes ca{from{transform:translateX(-40px)}to{transform:translateX(1320px)}}
.carB{animation:cb 21s linear infinite 4s;transform:translateX(1320px)}
@keyframes cb{from{transform:translateX(1320px)}to{transform:translateX(-40px)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
</style>"""
    sky = (f'<defs><linearGradient id="cs" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["sky0"]}"/>'
           f'<stop offset="1" stop-color="{c["sky1"]}"/></linearGradient>'
           f'<clipPath id="cr"><rect width="{CW}" height="{CH}" rx="18"/></clipPath></defs>'
           f'<rect width="{CW}" height="{CH}" fill="url(#cs)"/>')
    desc = (f"{total:,} contributions in the last year, {active} active days, longest streak {streak} days, "
            f"busiest day {best[0].isoformat()} with {best[2]}.")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CW}" height="{CH}" viewBox="0 0 {CW} {CH}" '
        f'role="img" aria-labelledby="t"><title id="t">{escape(desc)}</title>{style}'
        f'<g clip-path="url(#cr)">{sky}{stars}'
        f'<g shape-rendering="crispEdges">{"".join(roofs)}{"".join(bodies)}'
        f'<g opacity="{".22" if night else ".18"}">{"".join(glows)}</g>{"".join(windows)}{"".join(flicker)}</g>'
        f'{street}{cars}</g>{head}{"".join(month_labels)}{legend}</svg>'
    )


STACK = [
    ("Languages", [("py", "Python"), ("ts", "TypeScript"), ("js", "JavaScript"), ("java", "Java"),
                   ("cpp", "C++"), ("matlab", "MATLAB")], ["SQL"]),
    ("Frontend", [("react", "React"), ("nextjs", "Next.js"), ("tailwind", "Tailwind"), ("html", "HTML"),
                  ("css", "CSS")], []),
    ("Backend", [("nodejs", "Node.js"), ("express", "Express"), ("fastapi", "FastAPI"), ("flask", "Flask"),
                 ("spring", "Spring Boot"), ("prisma", "Prisma")], ["REST APIs"]),
    ("AI / ML", [("pytorch", "PyTorch"), ("sklearn", "scikit-learn")],
     ["LLM agents", "Tool calling", "LLM evals", "Gemini", "Groq", "Ollama", "Hugging Face", "Pandas", "NumPy"]),
    ("Testing", [("vitest", "Vitest"), ("jest", "Jest")],
     ["pytest", "Playwright", "Hypothesis", "Deterministic simulation", "Property-based testing"]),
    ("Data & DevOps", [("postgres", "PostgreSQL"), ("mongodb", "MongoDB"), ("sqlite", "SQLite"),
                       ("supabase", "Supabase"), ("docker", "Docker"), ("aws", "AWS"),
                       ("githubactions", "Actions"), ("vercel", "Vercel"), ("git", "Git")], []),
]

_icon_cache = {}


def icon_uri(name, theme):
    """Fetch one skillicons.dev logo and return it as a data URI, so the card has no runtime dependency."""
    key = (name, theme)
    if key not in _icon_cache:
        req = urllib.request.Request(f"https://skillicons.dev/icons?i={name}&theme={theme}",
                                     headers={"User-Agent": "profile-readme-builder"})
        with urllib.request.urlopen(req, timeout=30) as r:
            svg = r.read()
        if len(svg) < 400:
            raise ValueError(f"skillicons has no icon named {name!r}")
        _icon_cache[key] = "data:image/svg+xml;base64," + base64.b64encode(svg).decode()
    return _icon_cache[key]


def stack_card(theme):
    t = UI[theme]
    CW, x_icons, slot, size, row_h, pad = 1200, 216, 100, 56, 132, 20
    rows = []
    for r, (label, icons, chips) in enumerate(STACK):
        y0 = pad + r * row_h
        cy = y0 + row_h / 2
        if r:
            rows.append(f'<line x1="40" y1="{y0}" x2="{CW-40}" y2="{y0}" stroke="{t["rule"]}"/>')
        rows.append(f'<text x="40" y="{cy+6}" font-family="{MONO}" font-size="16" letter-spacing="1.6" '
                    f'fill="{t["muted"]}">{escape(label.upper())}</text>')
        x = x_icons
        for key, name in icons:
            rows.append(f'<image x="{x + (slot-size)/2}" y="{cy-44}" width="{size}" height="{size}" '
                        f'href="{icon_uri(key, theme)}"/>'
                        f'<text x="{x + slot/2}" y="{cy+38}" text-anchor="middle" font-family="{SANS}" '
                        f'font-size="17" fill="{t["muted"]}">{escape(name)}</text>')
            x += slot
        if chips:  # tools without a logo: pills, wrapped to fit
            cx, lines = x + 10, [[]]
            width_left = CW - 40 - cx
            used = 0
            for c in chips:
                w = int(len(c) * 9.8) + 28
                if used + w > width_left and lines[-1]:
                    lines.append([])
                    used = 0
                lines[-1].append((c, w))
                used += w + 8
            top = cy - (len(lines) * 38 - 6) / 2
            for li, line in enumerate(lines):
                px = cx
                for c, w in line:
                    py = top + li * 38
                    rows.append(f'<rect x="{px}" y="{py}" width="{w}" height="32" rx="16" fill="{t["surface2"]}" '
                                f'stroke="{t["rule"]}"/>'
                                f'<text x="{px + w/2}" y="{py+21.5}" text-anchor="middle" font-family="{MONO}" '
                                f'font-size="16" fill="{t["muted"]}">{escape(c)}</text>')
                    px += w + 8
    CH = pad * 2 + row_h * len(STACK)
    names = ", ".join(n for _, icons, chips in STACK for n in [i[1] for i in icons] + chips)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CW}" height="{CH}" viewBox="0 0 {CW} {CH}" '
        f'role="img" aria-labelledby="t"><title id="t">Tech stack: {escape(names)}</title>'
        f'<rect x=".5" y=".5" width="{CW-1}" height="{CH-1}" rx="16" fill="{t["surface"]}" stroke="{t["rule"]}"/>'
        f'{"".join(rows)}</svg>'
    )


def chip_row(chips, x, y, t):
    out, cx = [], x
    for c in chips:
        w = int(len(c) * 8.5) + 22
        out.append(f'<rect x="{cx}" y="{y}" width="{w}" height="28" rx="14" fill="{t["surface2"]}" '
                   f'stroke="{t["rule"]}"/>'
                   f'<text x="{cx + w/2}" y="{y+19}" text-anchor="middle" font-family="{MONO}" '
                   f'font-size="14" fill="{t["muted"]}">{escape(c)}</text>')
        cx += w + 8
    return "".join(out)


def tag(label, kind, x_right, y, t):
    color = t[kind]
    w = int(len(label) * 9.6)
    return (f'<circle cx="{x_right - w - 12}" cy="{y-5}" r="4.5" fill="{color}"/>'
            f'<text x="{x_right}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="13" '
            f'letter-spacing="1.2" fill="{t["muted"]}">{escape(label)}</text>')


def card(theme, idx, name, blurb, kind, label, metrics, chips):
    t = UI[theme]
    Wc, Hc = 600, 330
    lines = textwrap.wrap(blurb, 50)[:2]
    body = "".join(
        f'<text x="32" y="{132 + i*26}" font-family="{SANS}" font-size="19" fill="{t["muted"]}">'
        f'{escape(l)}</text>' for i, l in enumerate(lines))
    cols = "".join(
        f'<text x="{32 + i*186}" y="{224}" font-family="{SANS}" font-size="29" font-weight="600" '
        f'fill="{t["fg"]}">{escape(v)}</text>'
        f'<text x="{32 + i*186}" y="{250}" font-family="{SANS}" font-size="16" fill="{t["muted"]}">'
        f'{escape(k)}</text>' for i, (v, k) in enumerate(metrics))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wc}" height="{Hc}" viewBox="0 0 {Wc} {Hc}" '
        f'role="img" aria-labelledby="t"><title id="t">{escape(name)}: {escape(blurb)}</title>'
        f'<rect x=".5" y=".5" width="{Wc-1}" height="{Hc-1}" rx="16" fill="{t["surface"]}" stroke="{t["rule"]}"/>'
        f'<text x="32" y="46" font-family="{MONO}" font-size="14" letter-spacing="1.2" fill="{t["muted"]}">{idx}</text>'
        f'{tag(label, kind, Wc-32, 46, t)}'
        f'<text x="32" y="98" font-family="{SERIF}" font-size="40" fill="{t["fg"]}">{escape(name)}</text>'
        f'{body}'
        f'<line x1="32" y1="184" x2="{Wc-32}" y2="184" stroke="{t["rule"]}"/>'
        f'{cols}{chip_row(chips, 32, 274, t)}</svg>'
    )


def research(theme, r):
    t = UI[theme]
    Wc, Hc = 1200, 330
    lines = textwrap.wrap(r["blurb"], 52)[:2]
    body = "".join(
        f'<text x="40" y="{150 + i*25}" font-family="{SANS}" font-size="18" fill="{t["muted"]}">'
        f'{escape(l)}</text>' for i, l in enumerate(lines))
    paper = (f'<text x="40" y="232" font-family="{SERIF}" font-style="italic" font-size="19" fill="{t["fg"]}">'
             f'{escape(r["paper"])}</text>'
             f'<text x="40" y="256" font-family="{SANS}" font-size="14" fill="{t["muted"]}">'
             f'{escape(r["venue"])}</text>')
    grid = []
    for i, (v, k) in enumerate(r["metrics"]):
        gx, gy = 690 + (i % 2) * 250, 104 + (i // 2) * 112
        grid.append(f'<text x="{gx}" y="{gy}" font-family="{SANS}" font-size="38" font-weight="600" '
                    f'fill="{t["fg"]}">{escape(v)}</text>'
                    + "".join(f'<text x="{gx}" y="{gy + 27 + j*21}" font-family="{SANS}" font-size="16" '
                              f'fill="{t["muted"]}">{escape(s)}</text>'
                              for j, s in enumerate(textwrap.wrap(k, 27))))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wc}" height="{Hc}" viewBox="0 0 {Wc} {Hc}" '
        f'role="img" aria-labelledby="t"><title id="t">{escape(r["name"])}: {escape(r["blurb"])}</title>'
        f'<rect x=".5" y=".5" width="{Wc-1}" height="{Hc-1}" rx="16" fill="{t["surface"]}" stroke="{t["rule"]}"/>'
        f'<line x1="640" y1="40" x2="640" y2="{Hc-40}" stroke="{t["rule"]}"/>'
        f'<circle cx="46" cy="47" r="4.5" fill="{t["paper"]}"/>'
        f'<text x="60" y="52" font-family="{MONO}" font-size="14" letter-spacing="1.2" fill="{t["muted"]}">'
        f'{escape(r["label"])}</text>'
        f'<text x="40" y="110" font-family="{SERIF}" font-size="48" fill="{t["fg"]}">{escape(r["name"])}</text>'
        f'{body}{paper}{chip_row(r["chips"], 40, 278, t)}{"".join(grid)}</svg>'
    )


PROJECTS = [
    ("archflow", "01", "ArchFlow AI", "Describe a system and watch it draw itself: a multiplayer design canvas with an AI architect.",
     "live", "LIVE", [("219", "unit tests in CI"), ("72", "Playwright E2E"), ("6", "node types")],
     ["Next.js", "Liveblocks", "Gemini", "Postgres"]),
    ("stocklens", "02", "StockLens", "A $100K paper-trading desk with an AI risk analyst and replayed Sharpe and volatility.",
     "live", "LIVE", [("$100K", "virtual cash"), ("117", "tests in CI"), ("60/min", "quote budget")],
     ["Next.js", "MongoDB", "Inngest", "Gemini"]),
    ("intentreceipt", "03", "IntentReceipt", "Signed, passkey-confirmed receipts for what your AI agent was asked to buy on PayPal.",
     "live", "LIVE", [("100%", "citations verified"), ("81 + 19", "unit + E2E tests"), ("6", "safety invariants")],
     ["Next.js", "WebAuthn", "PayPal", "Groq"]),
    ("faultbed", "04", "faultbed", "Deterministic simulation testing for the timing bugs in async Python services and AI agents.",
     "live", "ON PYPI", [("10/10", "planted bugs found"), ("55 ms", "median time to find"), ("7", "OSS projects hunted")],
     ["Python", "asyncio", "Hypothesis", "pytest"]),
]

RESEARCH = dict(
    name="PinCheck", label="PAPER · FIRST AUTHOR",
    blurb="A zero-dependency static analyzer that finds Hugging Face model loads not pinned to a revision.",
    paper="Floating on Main: Detecting Unpinned Model Dependencies in MLOps",
    venue="ICon INDIA 2026",
    metrics=[("99.8%", "detection precision (baseline: 90.2%)"),
             ("939", "actively maintained GitHub repos analyzed"),
             ("12,898", "model-loading call sites classified"),
             ("84.9%", "of projects never pin a model revision")],
    chips=["Python", "Static analysis", "MLOps"],
)


def main():
    os.makedirs(OUT, exist_ok=True)
    try:
        days = fetch_contributions()
    except Exception as exc:  # keep the last good city rather than failing the whole build
        print(f"contributions not refreshed: {exc}")
        days = None
    for theme in ("light", "dark"):
        files = {f"header-{theme}.svg": banner(theme),
                 f"research-pincheck-{theme}.svg": research(theme, RESEARCH)}
        if days:
            files[f"contributions-{theme}.svg"] = city(theme, days)
        try:
            files[f"stack-{theme}.svg"] = stack_card(theme)
        except Exception as exc:
            print(f"stack card not refreshed: {exc}")
        for slug, *rest in PROJECTS:
            files[f"card-{slug}-{theme}.svg"] = card(theme, *rest)
        for name, svg in files.items():
            with open(os.path.join(OUT, name), "w", encoding="utf-8") as fh:
                fh.write(svg)
    for f in sorted(os.listdir(OUT)):
        print(f"{f:34s} {os.path.getsize(os.path.join(OUT, f))/1024:6.1f} KB")


if __name__ == "__main__":
    main()
