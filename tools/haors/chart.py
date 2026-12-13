"""The drawdown chart: water area against day of the season.

House rules this chart obeys, each learned somewhere else in this repository:

* **One vertical axis, always.** Every series here is in the same unit -- percent
  of the window's observed area that is water -- so nothing is indexed and no two
  bases have to be reconciled.
* **An SVG with ``width="100%"`` scales its type too**, so the chart is rendered
  twice, once for a wide column and once for a narrow one, and swapped by media
  query.
* **Validate the palette, do not pick it.** The first attempt here gave each of
  the eight epochs its own hue. Checked pairwise under protanopia, deuteranopia
  and tritanopia it failed outright: two of the eight came out **0.99 CIELAB
  units apart** under protanopia, which is to say identical. Eight hues cannot be
  separated under colour-vision deficiency, and a lightness ramp of one hue put
  its lightest step below 3:1 against the page.

  So the chart carries **two** coloured series -- the first epoch and the last,
  which is the comparison the chart exists to make -- against a neutral band
  holding every epoch in between. Those three inks are **35.2 CIELAB units apart
  at worst under all three simulations**, and each clears 3:1 against the page.
  Both coloured series are labelled directly at their right-hand end, so colour
  is never the only thing carrying which is which.
"""
import numpy as np

import fetch

FIRST_INK = "#1d4f6e"    # the earliest epoch
LAST_INK = "#a85a27"     # the most recent epoch
NEUTRAL = "#8e8b81"      # every epoch in between, and the scenes themselves
AXIS = "#646c69"
RULE = "#ddd8cc"
SOFT = "#5c6360"

MONTH_TICKS = [(a, fetch.STAGE_LABEL[n][:3]) for n, (a, _b) in fetch.STAGES]


def medians(curve, epochs, min_n):
    """Per-epoch median water percentage in each stage, or None if too few."""
    out = []
    for a, b in epochs:
        row = []
        for _n, (lo, hi) in fetch.STAGES:
            v = [r["water_pct"] for r in curve
                 if a <= r["season"] <= b and lo <= r["doy"] <= hi]
            row.append(round(float(np.median(v)), 3) if len(v) >= min_n else None)
        out.append(row)
    return out


def build(curve, epochs, min_n, wide=True):
    """One inline SVG of the drawdown, as a string."""
    W, H = (820, 380) if wide else (390, 400)
    ml, mr = (56, 104) if wide else (44, 14)
    mt, mb = 16, (50 if wide else 64)
    pw, ph = W - ml - mr, H - mt - mb
    fs = 11.5 if wide else 10.5
    tag = "w" if wide else "n"

    meds = medians(curve, epochs, min_n)
    ymax = max(5.0 * np.ceil(max(r["water_pct"] for r in curve) / 5.0), 5.0)
    xmax = fetch.SEASON_DAYS - 1

    def X(d):
        return ml + pw * d / xmax

    def Y(v):
        return mt + ph * (1 - v / ymax)

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="ct{tag} cd{tag}" class="chart {"wide" if wide else "narrow"}">',
         f'<title id="ct{tag}">The haor basin draining, every season of the '
         f'record</title>',
         f'<desc id="cd{tag}">Water area of the window as a percentage of its '
         f'observed area, plotted against the day of the drawdown season, for '
         f'every accepted Landsat scene. The earliest and most recent five-year '
         f'epochs are drawn as median lines; a grey band holds every epoch in '
         f'between.</desc>']

    step = 5 if ymax <= 30 else 10
    v = 0.0
    while v <= ymax + 1e-9:
        y = Y(v)
        s.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" '
                 f'stroke="{RULE}" stroke-width="1"/>')
        s.append(f'<text x="{ml-7}" y="{y+3.6:.1f}" text-anchor="end" '
                 f'font-size="{fs-1:.1f}" fill="{AXIS}" class="mono">{v:.0f}%</text>')
        v += step

    for d, lab in MONTH_TICKS:
        s.append(f'<line x1="{X(d):.1f}" y1="{mt+ph}" x2="{X(d):.1f}" '
                 f'y2="{mt+ph+5}" stroke="{AXIS}" stroke-width="1"/>')
        s.append(f'<text x="{X(d)+3:.1f}" y="{mt+ph+17:.1f}" '
                 f'font-size="{fs-1:.1f}" fill="{AXIS}" class="mono">{lab}</text>')

    # every accepted scene, one dot
    for r in curve:
        s.append(f'<circle cx="{X(r["doy"]):.1f}" cy="{Y(r["water_pct"]):.1f}" '
                 f'r="2.0" fill="{NEUTRAL}" fill-opacity="0.5"/>')

    centres = [(a + b) / 2 for _n, (a, b) in fetch.STAGES]

    # the band holding every epoch between the first and the last
    mid = meds[1:-1]
    band_hi, band_lo = [], []
    for j in range(len(centres)):
        vals = [row[j] for row in mid if row[j] is not None]
        if vals:
            band_hi.append((X(centres[j]), Y(max(vals))))
            band_lo.append((X(centres[j]), Y(min(vals))))
    if len(band_hi) > 1:
        pts = (" ".join(f"{x:.1f},{y:.1f}" for x, y in band_hi) + " "
               + " ".join(f"{x:.1f},{y:.1f}" for x, y in reversed(band_lo)))
        s.append(f'<polygon points="{pts}" fill="{NEUTRAL}" fill-opacity="0.26"/>')

    ends = []
    for idx, ink in ((0, FIRST_INK), (len(meds) - 1, LAST_INK)):
        row = meds[idx]
        run, drawn, last = [], [], None

        def flush(run=None, ink=ink, drawn=drawn):
            if len(run) > 1:
                s.append(_poly(run, ink))
            drawn.extend(run)

        for j, val in enumerate(row):
            if val is None:
                flush(run)
                run = []
            else:
                run.append((X(centres[j]), Y(val)))
        flush(run)
        for x, y in drawn:
            s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.9" fill="{ink}"/>')
        # The label hangs off the LAST point the series actually has, not off
        # the last contiguous run: a series whose final month is missing -- which
        # the most recent epoch's is -- ended with an empty run, so its line was
        # drawn and its direct label silently dropped, leaving colour as the only
        # thing saying which line it was.
        if drawn:
            last = drawn[-1]
            a, b = epochs[idx]
            ends.append([last[1], f"{a}–{str(b)[2:]}", ink, last[0]])

    if wide and ends:
        # Labels at the right need pushing apart, and the push has to be
        # exercised at every setting the reader can choose, not only the default.
        ends.sort(key=lambda e: e[0])
        gap = fs + 3.0
        for k in range(1, len(ends)):
            if ends[k][0] - ends[k - 1][0] < gap:
                ends[k][0] = ends[k - 1][0] + gap
        over = ends[-1][0] - (mt + ph)
        if over > 0:
            for e in ends:
                e[0] -= over
        for y, lab, ink, x0 in ends:
            s.append(f'<line x1="{x0+4:.1f}" y1="{y:.1f}" x2="{ml+pw+6}" '
                     f'y2="{y:.1f}" stroke="{ink}" stroke-width="1" '
                     f'stroke-opacity="0.45"/>')
            s.append(f'<text x="{ml+pw+10}" y="{y+3.6:.1f}" font-size="{fs:.1f}" '
                     f'fill="{ink}" class="mono">{lab}</text>')
    elif ends:
        for i, (_y, lab, ink, _x) in enumerate(sorted(ends, key=lambda e: e[1])):
            s.append(f'<text x="{ml}" y="{H-26+i*14}" font-size="{fs-0.5:.1f}" '
                     f'fill="{ink}" class="mono">&#9679; {lab}</text>')

    s.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" '
             f'stroke="{AXIS}" stroke-width="1"/>')
    s.append('</svg>')
    return "".join(s)


def _poly(run, ink):
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in run)
    return (f'<polyline points="{pts}" fill="none" stroke="{ink}" '
            f'stroke-width="1.9" stroke-linejoin="round"/>')
