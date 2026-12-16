"""Two charts, deliberately two, because one would invite a false reading.

The obvious figure for this chapter is both instruments' water area on one axis
through the year. It was built that way first and then thrown away, because the
numbers make it a trap: the radar's **monsoon peak** is 341 km2 while the optical
record's **dry-season** figures run 445 to 775 km2, so a single shared axis shows
the flood season sitting below the drained season. The data is not saying the
monsoon is drier than February. It is saying the two instruments differ by a
factor of four, and a chart that lets a reader take the first meaning is a
dishonest chart however correct its arithmetic.

Indexing each series to its own March would fix the shapes and break a different
rule: two index series on one axis must share a base, or their heights mean
nothing. So the comparison is moved to where it can be made cleanly:

* **The cycle chart** carries the radar alone, twelve months, in km2. The four
  months the optical record cannot reach are a shaded band with the absence
  written in it, which states the chapter's reason to be without needing a
  second series to go missing.
* **The agreement chart** plots radar area against optical area on the dates when
  both instruments saw this ground within a day of each other, with the 1:1 line
  and the measured median ratio drawn on it. Both axes are the same unit, so
  there is nothing to index, and a scatter cannot be misread as a statement
  about seasons.

House rules obeyed: one vertical axis per chart; each rendered twice, wide and
narrow, and swapped by media query, because an SVG at ``width="100%"`` scales its
type with the box; the palette is validated in ``palette.py`` rather than chosen,
both inks 52.2 CIELAB units apart at worst under protanopia, deuteranopia and
tritanopia and each clearing 3:1 against the page; and every series is labelled
directly rather than by colour alone.
"""
import palette

RADAR_INK = palette.MARKS["slate (dark before the rains)"]     # #40708e
OPTICAL_INK = palette.MARKS["amber (dark only late)"]          # #b1762a
AXIS = "#646c69"
RULE = "#ddd8cc"
BAND = "#e7e2d6"
NEUTRAL = "#8e8b81"

MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
SHORT = ("Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
         "Jan", "Feb", "Mar")
MONSOON = (6, 7, 8, 9)


def _axis_step(top):
    for s in (10, 20, 50, 100, 200, 500, 1000):
        if top / s <= 6:
            return s
    return 2000


def cycle(curves, wide=True):
    """The radar's annual cycle. ``curves`` is {label: {month: km2}}, outer last."""
    W, H = (820, 360) if wide else (390, 380)
    ml, mr = (58, 96) if wide else (46, 16)
    mt, mb = 18, (48 if wide else 62)
    fs = 11.5 if wide else 10.5
    tag = "cy-w" if wide else "cy-n"
    vals = [v for c in curves.values() for v in c.values() if v is not None]
    top = max(vals) * 1.14
    iw, ih = W - ml - mr, H - mt - mb
    X = lambda i: ml + iw * i / (len(MONTHS) - 1)
    Y = lambda v: mt + ih * (1 - v / top)

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">Dark area through the water year, at three '
         f'decibel cut-offs</title>',
         f'<desc id="d{tag}">Area of the window returning backscatter below '
         f'each cut-off, by month of the water year, pooled over the whole '
         f'record. All three cut-offs rise from April to a peak in June or '
         f'July and fall to a minimum in March. The shaded band marks June to '
         f'September, for which the optical record of chapter nine has almost '
         f'no cloud-free scenes.</desc>']

    i0, i1 = MONTHS.index(MONSOON[0]) - 0.5, MONTHS.index(MONSOON[-1]) + 0.5
    s.append(f'<rect x="{X(i0):.1f}" y="{mt}" width="{X(i1)-X(i0):.1f}" '
             f'height="{ih}" fill="{BAND}"/>')
    s.append(f'<text x="{(X(i0)+X(i1))/2:.1f}" y="{mt+13}" fill="{AXIS}" '
             f'font-size="{fs-2:.1f}" text-anchor="middle" class="mono">'
             f'{"NO OPTICAL RECORD" if wide else "NO OPTICAL"}</text>')

    step = _axis_step(top)
    v = 0
    while v <= top:
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>')
        s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                 f'{v:,}</text>'.replace(",", " "))
        v += step
    s.append(f'<text x="{ml-7}" y="{mt-5}" fill="{AXIS}" font-size="{fs-1:.1f}" '
             f'text-anchor="end" class="mono">km²</text>')
    for i, lab in enumerate(SHORT):
        if not wide and i % 2 == 1:
            continue
        s.append(f'<text x="{X(i):.1f}" y="{mt+ih+16}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
                 f'{lab}</text>')

    ends = []
    names = list(curves)
    for j, name in enumerate(names):
        prime = j == len(names) - 1
        ink = RADAR_INK if prime else NEUTRAL
        pts = [(X(i), Y(curves[name][m]), curves[name][m])
               for i, m in enumerate(MONTHS) if curves[name].get(m) is not None]
        if len(pts) > 1:
            d = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f} {y:.1f}"
                         for k, (x, y, _v) in enumerate(pts))
            s.append(f'<path d="{d}" fill="none" stroke="{ink}" '
                     f'stroke-width="{2.3 if prime else 1.4}" '
                     f'stroke-linejoin="round"'
                     + ('' if prime else ' stroke-dasharray="4 3"') + '/>')
        if prime:
            for x, y, _v in pts:
                s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" '
                         f'fill="{ink}"/>')
        if pts:
            ends.append((pts[-1][1], name, ink, pts[-1][0]))

    if wide:
        ends.sort(key=lambda e: e[0])
        minsep = fs + 3
        for j in range(1, len(ends)):
            if ends[j][0] - ends[j - 1][0] < minsep:
                ends[j] = (ends[j - 1][0] + minsep,) + ends[j][1:]
        for y, name, ink, x0 in ends:
            s.append(f'<line x1="{x0+3:.1f}" y1="{y:.1f}" x2="{ml+iw+8:.1f}" '
                     f'y2="{y:.1f}" stroke="{ink}" stroke-width="1" '
                     f'stroke-dasharray="2 2"/>')
            s.append(f'<text x="{ml+iw+12:.1f}" y="{y+3.5:.1f}" fill="{ink}" '
                     f'font-size="{fs:.1f}" class="mono">{name}</text>')
    else:
        for i, (_y, name, ink, _x) in enumerate(ends):
            s.append(f'<text x="{ml}" y="{H-mb+38+i*13:.1f}" fill="{ink}" '
                     f'font-size="{fs-0.5:.1f}" class="mono">&#9679; {name}'
                     f'</text>')
    s.append("</svg>")
    return "\n".join(s)


def agreement(pairs, ratio, wide=True, xlab="optical km²", ylab="radar km²",
              tag=None, title=None, desc=None, ink=None):
    """Radar area against optical area on near-coincident dates.

    ``pairs`` is a list of (optical_km2, radar_km2, tight). Both axes carry the
    same unit over the same window, so the 1:1 line is meaningful and nothing is
    indexed. The 1:1 line and the measured median ratio are both drawn, because
    the distance between them *is* the finding.
    """
    W, H = (520, 400) if wide else (390, 380)
    ml, mr = 58, (92 if wide else 16)
    mt, mb = 18, 52
    fs = 11.5 if wide else 10.5
    tag = (tag or "ag") + ("-w" if wide else "-n")
    ink = ink or RADAR_INK
    top = max([p[0] for p in pairs] + [p[1] for p in pairs]) * 1.10
    iw = W - ml - mr
    ih = H - mt - mb
    sc = min(iw, ih) / top
    X = lambda v: ml + v * sc
    Y = lambda v: mt + ih - v * sc

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">' + (title or
         "Radar dark area against optical water area on near-coincident dates")
         + '</title>',
         f'<desc id="d{tag}">' + (desc or
         (f'Each point is one date on which a Landsat scene and a Sentinel-1 '
          f'pass of this window fall within one day of each other. The '
          f'horizontal axis is the optical water area, the vertical axis the '
          f'radar dark area, both in square kilometres over the same window. '
          f'Every point lies well below the one-to-one line: the radar reports '
          f'a median of {ratio:.2f} times the optical area.')) + '</desc>']
    step = _axis_step(top)
    v = 0
    while v <= top:
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" y2="{Y(v):.1f}" '
                 f'stroke="{RULE}" stroke-width="1"/>')
        s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                 f'{v:,}</text>'.replace(",", " "))
        s.append(f'<text x="{X(v):.1f}" y="{mt+ih+16}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
                 f'{v:,}</text>'.replace(",", " "))
        v += step
    # Anchored at the start, not the end: anchored at the end this label ran off
    # the left edge of the viewBox and rendered as "adar km²".
    s.append(f'<text x="{ml-50}" y="{mt-5}" fill="{AXIS}" font-size="{fs-1:.1f}" '
             f'text-anchor="start" class="mono">{ylab}</text>')
    s.append(f'<text x="{ml+iw:.1f}" y="{mt+ih+33}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
             f'{xlab}</text>')
    lim = min(top, (iw) / sc)
    # The ratio line leaves the plot through the TOP when the ratio is above
    # one, and this function was written when the only ratio it ever drew was
    # 0.22. Drawn to ``lim`` at a ratio of 1.07 it ran off the top edge and took
    # its own label with it -- the figure's one number, clipped. Stop the line
    # where it would reach the top of the plotted range, with a little headroom
    # so the label sits inside the frame. Below one, nothing changes.
    rlim = lim if ratio <= 1 else min(lim, (top * 0.92) / ratio)
    s.append(f'<line x1="{X(0):.1f}" y1="{Y(0):.1f}" x2="{X(lim):.1f}" '
             f'y2="{Y(lim):.1f}" stroke="{AXIS}" stroke-width="1" '
             f'stroke-dasharray="5 3"/>')
    s.append(f'<line x1="{X(0):.1f}" y1="{Y(0):.1f}" x2="{X(rlim):.1f}" '
             f'y2="{Y(rlim*ratio):.1f}" stroke="{ink}" '
             f'stroke-width="1.6"/>')
    for o, r, tight in pairs:
        s.append(f'<circle cx="{X(o):.1f}" cy="{Y(r):.1f}" r="{3.1 if tight else 2.3}" '
                 f'fill="{ink if tight else "none"}" '
                 f'stroke="{NEUTRAL}" stroke-width="{0 if tight else 1}" '
                 f'fill-opacity="{0.8 if tight else 0}"/>')
    lx, ly = X(lim), Y(lim)
    s.append(f'<text x="{lx - (6 if not wide else -6):.1f}" y="{ly+(14 if not wide else 4):.1f}" '
             f'fill="{AXIS}" font-size="{fs:.1f}" class="mono" '
             f'text-anchor="{"end" if not wide else "start"}">1:1</text>')
    # Above parity the ratio line stops short of the right edge and the 1:1
    # line passes to its RIGHT, so a label set out to the right lands on top of
    # the dashed line. Put it on the empty side instead.
    _right = wide and ratio <= 1
    s.append(f'<text x="{X(rlim)+(6 if _right else -6):.1f}" '
             f'y="{Y(rlim*ratio)+4:.1f}" fill="{ink}" font-size="{fs:.1f}" '
             f'class="mono" text-anchor="{"start" if _right else "end"}">'
             f'{ratio:.2f}:1</text>')
    s.append("</svg>")
    return "\n".join(s)

# The ink the descending orbit is drawn in. Both are audited mark colours, 52.2
# CIELAB units apart at worst under protanopia, deuteranopia and tritanopia, and
# both clear 3:1 against the page -- see ``palette.py``. In the cycle chart above
# the second ink is unused and the non-default rungs are drawn neutral and
# dashed, because they are the same measurement with the boundary moved. Here the
# two series are two *instruments*, so both get a real colour and a direct label.
ASC_INK = RADAR_INK                                            # #40708e
DESC_INK = OPTICAL_INK                                         # #b1762a


def geometries(curves, wide=True, ratio=None):
    """One year, measured twice from two look directions.

    ``curves`` is an ordered ``{label: {month: km2}}`` of exactly two series,
    ascending first. Both are the same quantity in the same unit over the same
    pixels, so they share one axis with no indexing: the question the chart is
    asked is whether the shape of the year survives a change of geometry, and a
    shared axis is the only way to show that the levels differ as well.

    No shaded monsoon band here. On the cycle chart that band carries a fact --
    the optical record has almost nothing in those months -- and on this chart it
    would carry nothing, because both of these series are radar and both cover
    the whole year. An unlabelled band would be decoration.
    """
    if len(curves) != 2:
        raise ValueError(f"geometries() takes exactly two series, got {len(curves)}")
    W, H = (820, 340) if wide else (390, 390)
    ml, mr = (58, 150) if wide else (46, 16)
    mt, mb = 20, (48 if wide else 76)
    fs = 11.5 if wide else 10.5
    tag = "gm-w" if wide else "gm-n"
    vals = [v for c in curves.values() for v in c.values() if v is not None]
    top = max(vals) * 1.12
    iw, ih = W - ml - mr, H - mt - mb
    X = lambda i: ml + iw * i / (len(MONTHS) - 1)
    Y = lambda v: mt + ih * (1 - v / top)
    names = list(curves)

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">The same year measured from two Sentinel-1 orbits'
         f'</title>',
         f'<desc id="d{tag}">Dark area by month of the water year, measured '
         f'twice: once from relative orbit 41 ascending and once from relative '
         f'orbit 77 descending, over the same pixels of the same window. Both '
         f'curves rise from April to a peak in midsummer and fall to a minimum '
         f'at the end of the dry season'
         + (f', the descending orbit reporting a median of {ratio:.2f} times '
            f'the ascending orbit' if ratio else '') +
         f'. The shape of the year is the same from both look directions.</desc>']

    step = _axis_step(top)
    v = 0
    while v <= top:
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>')
        s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                 f'{v:,}</text>'.replace(",", " "))
        v += step
    s.append(f'<text x="{ml-7}" y="{mt-6}" fill="{AXIS}" font-size="{fs-1:.1f}" '
             f'text-anchor="end" class="mono">km²</text>')
    for i, lab in enumerate(SHORT):
        if not wide and i % 2 == 1:
            continue
        s.append(f'<text x="{X(i):.1f}" y="{mt+ih+16}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
                 f'{lab}</text>')

    ends = []
    for j, name in enumerate(names):
        ink = ASC_INK if j == 0 else DESC_INK
        pts = [(X(i), Y(curves[name][m]), curves[name][m])
               for i, m in enumerate(MONTHS) if curves[name].get(m) is not None]
        if len(pts) > 1:
            dd = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f} {y:.1f}"
                          for k, (x, y, _v) in enumerate(pts))
            s.append(f'<path d="{dd}" fill="none" stroke="{ink}" '
                     f'stroke-width="2.1" stroke-linejoin="round"/>')
        for x, y, _v in pts:
            # Both series get marks, and the second gets hollow ones, so the two
            # are told apart by shape as well as by hue.
            if j == 0:
                s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" '
                         f'fill="{ink}"/>')
            else:
                s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" '
                         f'fill="{BAND}" stroke="{ink}" stroke-width="1.4"/>')
        if pts:
            ends.append((pts[-1][1], name, ink, pts[-1][0]))

    if wide:
        ends.sort(key=lambda e: e[0])
        minsep = fs + 3
        for j in range(1, len(ends)):
            if ends[j][0] - ends[j - 1][0] < minsep:
                ends[j] = (ends[j - 1][0] + minsep,) + ends[j][1:]
        for y, name, ink, x0 in ends:
            s.append(f'<line x1="{x0+3:.1f}" y1="{y:.1f}" x2="{ml+iw+8:.1f}" '
                     f'y2="{y:.1f}" stroke="{ink}" stroke-width="1" '
                     f'stroke-dasharray="2 2"/>')
            s.append(f'<text x="{ml+iw+12:.1f}" y="{y+3.5:.1f}" fill="{ink}" '
                     f'font-size="{fs:.1f}" class="mono">{name}</text>')
    else:
        for i, (_y, name, ink, _x) in enumerate(ends):
            s.append(f'<text x="{ml}" y="{H-mb+38+i*13:.1f}" fill="{ink}" '
                     f'font-size="{fs-0.5:.1f}" class="mono">&#9679; {name}'
                     f'</text>')
    s.append("</svg>")
    return "\n".join(s)
