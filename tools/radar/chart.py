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
both inks 23.3 CIELAB units apart at worst under protanopia, deuteranopia and
tritanopia and each clearing 3:1 against the page; and every series is labelled
directly rather than by colour alone.
"""
import math
import palette

RADAR_INK = palette.MARKS["slate (dark before the rains)"]     # #40708e
# A chart is drawn on the page and the object is drawn on the dark ground, so
# the charts take a dark ink of the same family as the object's pale end.
OPTICAL_INK = "#143c40"
AXIS = "#646c69"
RULE = "#ddd8cc"
BAND = "#e7e2d6"
NEUTRAL = "#8e8b81"
# The conversion control's ink, validated rather than chosen: 4.9:1 against the
# page, at least 18 CIELAB units from the sea ink and the neutral it shares this
# figure with under protanopia, deuteranopia and tritanopia, and as far from the
# slate that means "radar" in the figures above, so it cannot be read as that.
# palette.audit() asserts all of it; t_palette would fail if it were changed.
CONVERT_INK = "#b94650"
MINUS = "\u2212"                                 # U+2212, not ASCII hyphen
EN = "\u2013"                                    # a range dash, not a minus


def sgn(v, dp):
    """A signed number whose minus sign is a minus sign.

    ``f"{v:+.3f}"`` writes U+002D HYPHEN-MINUS, which is not a minus sign and
    does not look like one in this page's faces. This lived in ``build_page``
    and now lives here instead, so the figures and the prose cannot drift:
    ``build_page._sgn`` delegates to it, and ``t_chart`` asserts no ASCII
    hyphen reaches any signed number in any figure.
    """
    return f"{'+' if v >= 0 else MINUS}{abs(v):.{dp}f}"

MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
SHORT = ("Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
         "Jan", "Feb", "Mar")
MONSOON = (6, 7, 8, 9)


def _axis_step(top):
    """A gridline step giving at most six intervals over ``top``.

    The ladder used to start at 10, which was right for every axis on this page
    while every axis was an area in the hundreds of km2. The polarization
    scatter's axes are *percentages* running to about nine, and a step of 10
    drew exactly two gridlines -- one at zero and one underneath the axis title
    -- so the figure went out with no readable scale at all. The points were
    right and a reader had no way to tell 2% from 20%.

    Extending the ladder downwards changes nothing above it: a top of 60 still
    gives 10, 350 still gives 100, 700 still gives 200. ``t_chart`` asserts the
    property this exists for, at every top any figure here produces.
    """
    for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000):
        if top / s <= 6:
            return s
    return 2000


def _fit_legend(curves, wide, H, mb):
    """Make room under a narrow chart for its stacked legend.

    The narrow variants list their series below the plot, at baselines
    ``H - mb + 38 + 13*i``. With three series the last baseline landed 5 px
    past the bottom of the viewBox and **"-18 dB" -- the default rung, the one
    series the cycle chart is about -- was clipped in half on every phone**,
    published that way since this chapter was built. It was found by ``P30``,
    the general check that no chart text may leave its own viewBox, and by
    nothing else: it is below the fold of the figure, the colours and the line
    are all correct, and no check counted legend entries.

    Grow the canvas and the bottom margin by the same amount, so the plot's own
    height ``H - mt - mb`` does not move and the figure above the legend is
    unchanged.
    """
    if wide:
        return H, mb
    need = 46 + 13 * (max(len(curves), 1) - 1)
    return (H + need - mb, need) if mb < need else (H, mb)


def cycle(curves, wide=True):
    """The radar's annual cycle. ``curves`` is {label: {month: km2}}, outer last."""
    W, H = (820, 360) if wide else (390, 380)
    ml, mr = (58, 96) if wide else (46, 16)
    mt, mb = 18, (48 if wide else 62)
    H, mb = _fit_legend(curves, wide, H, mb)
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
DESC_INK = OPTICAL_INK


def geometries(curves, wide=True, ratio=None, tag=None, title=None,
               desc=None):
    """Two twelve-month series in one unit on one axis.

    Written for the two orbit geometries, and reused by the polarization
    section for two classes of ground. ``title`` and ``desc`` are therefore
    parameters with the orbit wording as their default: an accessible
    description that names relative orbits 41 and 77 on a chart of something
    else is not a cosmetic slip, it is the only description a screen-reader
    user gets, and it would be false.

    One year, measured twice from two look directions.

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
    # The right margin holds the direct labels, and it was the constant 150 --
    # enough for "orbit 77, desc" and not for "co-polarized, +2 dB", which ran
    # off the right edge of the viewBox and lost its unit. Size it to the
    # longest label actually passed. The advance was first guessed at 0.6 em
    # and MEASURED at 7.47 px for an 11.5 px label -- 0.65 em -- by reading the
    # rendered text's own bounding box. 0.70 em is used, because CI renders
    # with Google Fonts blocked and the fallback face is wider than IBM Plex
    # Mono. ``P30`` asserts the property rather than the constant: no text in
    # any chart may extend past its own viewBox, at any width, fonts or no
    # fonts.
    _lab = max((len(x) for x in curves), default=12)
    _mr = int(_lab * 0.70 * 11.5) + 26
    W, H = ((max(820, 58 + 400 + _mr), 340) if wide else (390, 390))
    ml, mr = ((58, _mr) if wide else (46, 16))
    mt, mb = 20, (48 if wide else 76)
    H, mb = _fit_legend(curves, wide, H, mb)
    fs = 11.5 if wide else 10.5
    tag = (tag or "gm") + ("-w" if wide else "-n")
    vals = [v for c in curves.values() for v in c.values() if v is not None]
    top = max(vals) * 1.12
    iw, ih = W - ml - mr, H - mt - mb
    X = lambda i: ml + iw * i / (len(MONTHS) - 1)
    Y = lambda v: mt + ih * (1 - v / top)
    names = list(curves)

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">' + (title or
         "The same year measured from two Sentinel-1 orbits") + '</title>',
         f'<desc id="d{tag}">' + (desc or
         ('Dark area by month of the water year, measured '
          'twice: once from relative orbit 41 ascending and once from relative '
          'orbit 77 descending, over the same pixels of the same window. Both '
          'curves rise from April to a peak in midsummer and fall to a minimum '
          'at the end of the dry season'
          + (f', the descending orbit reporting a median of {ratio:.2f} times '
             f'the ascending orbit' if ratio else '')
          + '. The shape of the year is the same from both look directions.'))
         + '</desc>']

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


# Where the narrow variant's legend starts below the plot, and its line
# spacing. Below the x-axis ticks (+17) and the x-axis title (+33).
LEG_TOP, LEG_STEP = 52, 14


def _sh(v):
    """A share, printed to a precision that cannot turn a measurement into 0.

    The agreed-dry curve reaches 0.34% at the ceiling. Printed with no decimal
    that is "0%", which reads as *none* rather than as *a third of a percent* --
    the precision a figure prints is part of what it claims, which is this
    project's own rule arriving in a new place.
    """
    return f"{v:.1f}%" if v < 1 else f"{v:.0f}%"


def distribution(curves, bins, ceiling, wide=True, order=("N", "D", "B"),
                 labels=None, tag="od"):
    """Cumulative distribution of near-infrared reflectance, three populations.

    A cumulative curve rather than a histogram, for one reason: the claim the
    section makes is *what share of each population is darker than the
    open-water ceiling*, and on a cumulative axis that share is the height the
    curve has reached where the ceiling rule crosses it. A reader checks the
    number by looking at it rather than by trusting a sentence. Histogram bin
    choice also moves a reader's impression of a distribution and a cumulative
    curve is insensitive to it.

    Three series, which is the most this page's palette will carry: two coloured
    and one neutral, exactly the pattern rule 22 of the house style prescribes
    after eight hues failed to separate under simulated dichromacy. The two
    carrying the argument are the agreed water and the disagreement; the ground
    both instruments call dry is the neutral reference, dashed, because it is a
    control and not a measurement of anything in dispute.

    ``curves`` is {name: [cumulative percent per bin edge]}, ``bins`` the shared
    left edges, ``ceiling`` the reflectance the vertical rule is drawn at.
    """
    labels = labels or {}
    W, H = (820, 380) if wide else (390, 400)
    ml, mr = (58, 104) if wide else (46, 14)
    mt = 20
    # NOT ``_fit_legend``. That helper sizes a bottom margin for a legend whose
    # first baseline is 38 px below the plot, which is right for every other
    # chart here because none of them has anything else down there. This one
    # has an x-axis TITLE at +33, and reusing the helper put the legend's first
    # entry 5 px under it -- overlapping, on the phone variant, found by
    # looking at the rendered figure. The margin is derived here from what this
    # figure actually stacks: the axis ticks, the axis title, then one line per
    # series.
    nser = sum(1 for k in order if curves.get(k))
    mb = 50 if wide else max(64, LEG_TOP + LEG_STEP * (nser - 1) + 6)
    fs = 11.5 if wide else 10.5
    tag = f"{tag}-w" if wide else f"{tag}-n"
    iw, ih = W - ml - mr, H - mt - mb
    x0, x1 = 0.0, 0.40
    X = lambda v: ml + iw * (min(max(v, x0), x1) - x0) / (x1 - x0)
    Y = lambda v: mt + ih * (1 - v / 100.0)

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">Near-infrared reflectance of three populations '
         f'of pixels, cumulatively</title>',
         f'<desc id="d{tag}">For each population, the share of its pixels '
         f'whose near-infrared surface reflectance is at or below the value on '
         f'the horizontal axis. Pixels both instruments call water rise almost '
         f'to the top before the open-water ceiling; pixels the two instruments '
         f'disagree about rise far less; ground both call dry barely leaves '
         f'the bottom until well past the ceiling. The vertical rule marks the '
         f'ceiling the section reports its shares at.</desc>']

    for v in (0, 25, 50, 75, 100):
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>')
        s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                 f'{v}</text>')
    s.append(f'<text x="{ml-7}" y="{mt-6}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">%</text>')
    xt = (0.0, 0.1, 0.2, 0.3, 0.4)
    for v in xt:
        if not wide and v not in (0.0, 0.2, 0.4):
            continue
        s.append(f'<text x="{X(v):.1f}" y="{mt+ih+17}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
                 f'{v:.1f}</text>')
    s.append(f'<text x="{ml+iw/2:.1f}" y="{mt+ih+33}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
             f'{"NEAR-INFRARED REFLECTANCE" if wide else "NIR REFLECTANCE"}'
             f'</text>')

    # The ceiling. Drawn before the curves so the data sits on top of it.
    #
    # Its caption sits in the TOP MARGIN, above the plot. Two other placements
    # were tried against the rendered figure and both were crossed by a curve:
    # at the head of the rule it ran through the agreed-water curve, which is
    # already near the top of the plot by this reflectance, and at the foot it
    # was crossed by the agreed-dry curve climbing out of the axis. Inside a
    # plot carrying three cumulative curves there is no band that is reliably
    # empty, because each curve traverses the full height somewhere. The margin
    # is empty by construction.
    s.append(f'<line x1="{X(ceiling):.1f}" y1="{mt}" x2="{X(ceiling):.1f}" '
             f'y2="{mt+ih}" stroke="{AXIS}" stroke-width="1" '
             f'stroke-dasharray="3 3"/>')
    s.append(f'<text x="{X(ceiling)+5:.1f}" y="{mt-6:.1f}" fill="{AXIS}" '
             f'font-size="{fs-2:.1f}" class="mono">'
             f'{"OPEN-WATER CEILING" if wide else "CEILING"}</text>')

    ends = []
    for name in order:
        cum = curves.get(name)
        if not cum:
            continue
        prime = name != order[0]
        ink = (OPTICAL_INK if name == "B" else RADAR_INK) if prime else NEUTRAL
        pts = [(X(b), Y(c)) for b, c in zip(bins, cum) if b >= x0 - 1e-9]
        d = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f} {y:.1f}"
                     for k, (x, y) in enumerate(pts))
        s.append(f'<path d="{d}" fill="none" stroke="{ink}" '
                 f'stroke-width="{2.3 if prime else 1.4}" '
                 f'stroke-linejoin="round"'
                 + ('' if prime else ' stroke-dasharray="4 3"') + '/>')
        # The one value the section quotes, marked on the curve itself.
        at = None
        for b, c in zip(bins, cum):
            if abs(b - ceiling) < 1e-9:
                at = c
        if at is not None:
            s.append(f'<circle cx="{X(ceiling):.1f}" cy="{Y(at):.1f}" r="3.2" '
                     f'fill="{ink}"/>')
            ends.append((Y(at), labels.get(name, name), ink, X(ceiling), at))

    if wide:
        ends.sort(key=lambda e: e[0])
        minsep = fs + 16
        for j in range(1, len(ends)):
            if ends[j][0] - ends[j - 1][0] < minsep:
                ends[j] = (ends[j - 1][0] + minsep,) + ends[j][1:]
        for y, name, ink, xa, at in ends:
            s.append(f'<line x1="{xa+4:.1f}" y1="{y:.1f}" x2="{ml+iw+6:.1f}" '
                     f'y2="{y:.1f}" stroke="{ink}" stroke-width="1" '
                     f'stroke-dasharray="2 2"/>')
            # The name goes ABOVE the leader and the figure ON it. Below, the
            # bottom entry's second line landed on the x-axis tick labels --
            # this figure's lowest curve sits at the axis, so there is no room
            # under it. Above costs nothing: the topmost entry is still well
            # inside the plot.
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y-6:.1f}" fill="{ink}" '
                     f'font-size="{fs-2.5:.1f}" class="mono">{name}</text>')
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y+3.5:.1f}" fill="{ink}" '
                     f'font-size="{fs:.1f}" class="mono">{_sh(at)}</text>')
    else:
        for i, (_y, name, ink, _x, at) in enumerate(
                sorted(ends, key=lambda e: -e[4])):
            s.append(f'<text x="{ml}" y="{mt+ih+LEG_TOP+i*LEG_STEP:.1f}" '
                     f'fill="{ink}" font-size="{fs-0.5:.1f}" class="mono">'
                     f'&#9679; {_sh(at)} {name}</text>')
    s.append("</svg>")
    return "\n".join(s)


def _dirn(dn, n_rising, n):
    """"7 of 9 up" or "7 of 9 down", counted the way the median points.

    Printing "2 of 9 up" beside a median of -0.046 is correct and reads as a
    weak result; the count a reader wants is the one agreeing with the line
    they are looking at. The count is still the measurement -- only which end
    of it is named changes with the sign.
    """
    return (f"{n_rising} of {n} up" if dn >= 0
            else f"{n - n_rising} of {n} down")


def cohort(seasons, summary, wide=True, tag="co"):
    """The same pixels, twice in one season: a slope chart on one axis.

    Two series, both in near-infrared surface reflectance, so there is one
    vertical axis and nothing to index -- the rule that sent chapter ten's
    radar-against-optical comparison to a scatter applies here too, and here it
    costs nothing because both series are the same quantity.

    * **Agreed water, same pixels** -- pixels both instruments call water and
      that sit at least ``interior_from`` cells inside the mapped water edge at
      BOTH looks of a season. Coloured, because it carries the argument.
    * **Agreed dry, same pixels** -- the control, neutral and dashed, exactly as
      the cumulative-distribution figure treats its control.

    The whole finding is the SIGN, and a slope chart is the only form in which a
    reader sees a sign without being told one: the water lines rise and the dry
    lines fall, in the same scene, between the same two dates. A chart of the
    two medians would have said the same thing and left the reader to trust
    that nine seasons agree.

    Each season is one thin line per series; the median change is drawn over
    them thickly, from the median early value to the median early value plus the
    median change, so the heavy line's own slope is the figure's headline and
    cannot disagree with the number printed beside it.
    """
    W, H = (820, 390) if wide else (390, 420)
    ml, mr = (58, 168) if wide else (46, 14)
    mt = 22
    # The narrow legend stacks TWO lines per series -- the change on one line
    # and the series name under it -- so ``_fit_legend``'s single-line spacing
    # is wrong here by exactly one line, and the first version of this chart
    # went out with "agreed dry, same pixels" cut 2.9 px off the bottom of its
    # viewBox. Caught by P30 and P31 and by nothing else, which is the third
    # time a legend below a plot has done this. Derived from what this figure
    # actually stacks rather than guessed: the legend's first baseline, one
    # double step per extra series, the second line of the last entry, and a
    # descender.
    nser = 2
    mb = 50 if wide else LEG_TOP + LEG_STEP * 2 * (nser - 1) + 13 + 8
    fs = 11.5 if wide else 10.5
    tag = f"{tag}-w" if wide else f"{tag}-n"
    iw, ih = W - ml - mr, H - mt - mb
    top = 0.35
    xa, xb = ml + iw * 0.18, ml + iw * 0.82
    Y = lambda v: mt + ih * (1 - min(max(v, 0.0), top) / top)
    series = (("water_interior", OPTICAL_INK, "agreed water, same pixels"),
              ("dry", NEUTRAL, "agreed dry, same pixels"))

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">Near-infrared reflectance of two fixed sets of '
         f'pixels at the start and end of each drawdown season</title>',
         f'<desc id="d{tag}">Each thin line joins one season\u2019s earlier '
         f'and later look at the same pixels. Pixels both instruments call '
         f'water, and that lie deep inside the mapped water body at both '
         f'looks, get brighter in near-infrared between the two looks. Ground '
         f'both instruments call dry at both looks gets darker over the same '
         f'interval. The two move in opposite directions, which rules out any '
         f'cause acting on the scene as a whole. The heavy line of each colour '
         f'is the median change across the seasons.</desc>']

    for v in (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35):
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>')
        if wide or v in (0.0, 0.10, 0.20, 0.30):
            s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                     f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                     f'{v:.2f}</text>')
    s.append(f'<text x="{ml-7}" y="{mt-7}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">NIR</text>')
    for x, lab in ((xa, "EARLIER LOOK"), (xb, "LATER LOOK")):
        s.append(f'<text x="{x:.1f}" y="{mt+ih+18}" fill="{AXIS}" '
                 f'font-size="{fs-1.5:.1f}" text-anchor="middle" '
                 f'class="mono">{lab}</text>')

    legend = []
    for name, ink, label in series:
        rows = [(x[f"{name}_nir_early"], x[f"{name}_nir_late"])
                for x in seasons
                if x.get(f"{name}_nir_early") is not None
                and x.get(f"{name}_nir_late") is not None]
        if not rows:
            continue
        for e, l in rows:
            s.append(f'<line x1="{xa:.1f}" y1="{Y(e):.1f}" x2="{xb:.1f}" '
                     f'y2="{Y(l):.1f}" stroke="{ink}" stroke-width="1.1" '
                     f'stroke-opacity="0.55"'
                     + ('' if name != "dry" else ' stroke-dasharray="4 3"')
                     + '/>')
            s.append(f'<circle cx="{xa:.1f}" cy="{Y(e):.1f}" r="2.1" '
                     f'fill="{ink}" fill-opacity="0.55"/>')
            s.append(f'<circle cx="{xb:.1f}" cy="{Y(l):.1f}" r="2.1" '
                     f'fill="{ink}" fill-opacity="0.55"/>')
        sm = summary.get(name) or {}
        dn = sm.get("median_dnir")
        med_e = sorted(e for e, _ in rows)[len(rows) // 2] if len(rows) % 2 \
            else sum(sorted(e for e, _ in rows)[len(rows)//2 - 1:
                                                len(rows)//2 + 1]) / 2
        if dn is not None:
            s.append(f'<line x1="{xa:.1f}" y1="{Y(med_e):.1f}" '
                     f'x2="{xb:.1f}" y2="{Y(med_e + dn):.1f}" '
                     f'stroke="{ink}" stroke-width="2.8" '
                     f'stroke-linecap="round"/>')
            legend.append((Y(med_e + dn), label, ink, dn,
                           sm.get("n_rising"), sm.get("n")))

    if wide:
        legend.sort(key=lambda e: e[0])
        minsep = fs + 20
        for j in range(1, len(legend)):
            if legend[j][0] - legend[j - 1][0] < minsep:
                legend[j] = (legend[j - 1][0] + minsep,) + legend[j][1:]
        for y, label, ink, dn, nr, n in legend:
            s.append(f'<line x1="{xb+4:.1f}" y1="{y:.1f}" x2="{ml+iw+6:.1f}" '
                     f'y2="{y:.1f}" stroke="{ink}" stroke-width="1" '
                     f'stroke-dasharray="2 2"/>')
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y-6:.1f}" fill="{ink}" '
                     f'font-size="{fs-2.5:.1f}" class="mono">{label}</text>')
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y+3.5:.1f}" fill="{ink}" '
                     f'font-size="{fs:.1f}" class="mono">'
                     f'{sgn(dn, 3)} ({_dirn(dn, nr, n)})</text>')
    else:
        for i, (_y, label, ink, dn, nr, n) in enumerate(legend):
            s.append(f'<text x="{ml}" y="{mt+ih+LEG_TOP+i*LEG_STEP*2:.1f}" '
                     f'fill="{ink}" font-size="{fs-0.5:.1f}" class="mono">'
                     f'&#9679; {sgn(dn, 3)} ({_dirn(dn, nr, n)})</text>')
            s.append(f'<text x="{ml}" y="{mt+ih+LEG_TOP+i*LEG_STEP*2+13:.1f}" '
                     f'fill="{ink}" font-size="{fs-2:.1f}" class="mono">'
                     f'{label}</text>')
    s.append("</svg>")
    return "\n".join(s)

def spectral(seasons, verdict, wide=True, tag="sp"):
    """The change in near-infrared against the change in red, per season.

    The question this figure answers is *what kind* of brightening the residual
    water underwent, and every candidate mechanism predicts a different
    **slope** on these two axes. So the slope is what the figure draws, and both
    axes are the same unit -- a change in surface reflectance over one drawdown
    season -- which is what makes a ray from the origin meaningful and keeps
    this out of the two-axis trap that sent the radar-against-optical
    comparison to a scatter on 16 December.

    * **Each point is one season's cohort**: pixels both instruments call water
      and that sit deep inside the mapped water body at both looks. Records,
      not a summary, because the finding is a slope and nine seasons either
      agree about it or do not -- the 21 December rule.
    * **The sea-ink ray** is the median slope through those points.
    * **The brick ray** is the same quantity measured on ground in the very
      same scenes that really did turn from water into crop between the two
      looks. That is what a full transition to vegetation does here, so it is
      the scale the cohort's slope is read against, and it is drawn as a ray
      because its own point is far off the top of a window sized to the data
      the figure is about.
    * **The dashed 1:1 line** is where red and near-infrared rise equally.

    A reader needs none of the prose to see the finding: the cohort's points lie
    in a shallow band near the 1:1 line, nowhere near the vegetation ray.
    """
    W, H = (520, 400) if wide else (390, 380)
    ml, mr = 58, (16 if wide else 14)
    mt = 18
    # This legend stacks two lines for its first entry and one for each of the
    # others. Derived from what the figure stacks rather than taken from
    # _fit_legend, which sizes for one line per series -- the defect that has
    # now cut legend text on three published figures of this chapter.
    mb = 102 if wide else LEG_TOP + 14 + LEG_STEP * 6 + 10
    fs = 11.5 if wide else 10.5
    tag = f"{tag}-w" if wide else f"{tag}-n"
    iw, ih = W - ml - mr, H - mt - mb

    pts = [(x["d"]["cohort"]["red"], x["d"]["cohort"]["nir"])
           for x in seasons
           if x["d"]["cohort"]["red"] is not None
           and x["d"]["cohort"]["nir"] is not None]
    dry = [(x["d"]["dry"]["red"], x["d"]["dry"]["nir"])
           for x in seasons
           if x["d"]["dry"]["red"] is not None
           and x["d"]["dry"]["nir"] is not None]
    if not pts:
        return ""
    allv = pts + dry
    hi = max(max(abs(a) for a, _ in allv), max(abs(b) for _, b in allv)) * 1.15
    lo = min(0.0, min(b for _, b in allv) * 1.15)
    # One season's red falls, so the horizontal axis has to reach left of
    # zero. Sized from the data rather than floored at zero: the first version
    # drew that point ON TOP OF the y tick labels, outside the plot entirely.
    xlo = min(0.0, min(a for a, _ in allv) * 1.15)
    sc = iw / (hi - xlo)
    X = lambda v: ml + (v - xlo) * sc
    ytop, ybot = hi, lo
    Y = lambda v: mt + ih * (ytop - v) / (ytop - ybot)

    cr = verdict.get("d_nir_over_d_red")
    vr = verdict.get("to_veg_d_nir_over_d_red")

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">Change in near-infrared reflectance against '
         f'change in red reflectance, one point per drawdown season</title>',
         f'<desc id="d{tag}">Both axes are a change in surface reflectance '
         f'between the earlier and later look of one drawdown season, so a ray '
         f'from the origin is a ratio. Each dark green point is the fixed cohort of '
         f'pixels both instruments call water deep inside the mapped water '
         f'body. Their median ray rises {cr:.2f} units of near-infrared per '
         f'unit of red. Ground in the same scenes that really did turn from '
         f'water into vegetation rises {vr:.2f} units per unit of red, '
         f'{verdict.get("growth_vector_multiple")} times steeper, and its ray '
         f'is drawn for comparison. The residual water therefore did not '
         f'become vegetation. Grey points are ground both instruments call dry '
         f'at both looks, which darkens in near-infrared while brightening in '
         f'red.</desc>']

    # Grid, including the zero rules, which carry meaning here: a point below
    # the horizontal zero got DARKER in near-infrared.
    st = 0.02
    v = round(math.ceil(xlo / st) * st, 10)
    while v <= hi + 1e-9:
        s.append(f'<line x1="{X(v):.1f}" y1="{mt}" x2="{X(v):.1f}" '
                 f'y2="{mt+ih}" stroke="{RULE}" stroke-width="1"/>')
        xlab = f"{v:+.2f}".replace("-", MINUS)
        s.append(f'<text x="{X(v):.1f}" y="{mt+ih+16}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
                 f'{xlab}</text>')
        v = round(v + st, 10)
    v = round(math.ceil(lo / st) * st, 10)
    while v <= hi + 1e-9:
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>')
        # The minus substitution is built on its OWN line. Written as a
        # ``.replace`` after the implicitly concatenated f-strings it applied
        # to the WHOLE joined string -- turning ``font-size`` into
        # ``font\u2212size`` and ``text-anchor`` into ``text\u2212anchor``, so
        # these labels rendered unanchored at the default size and ran across
        # the axis. Caught by looking at the figure. No other chart in this
        # portfolio uses that idiom; this one did for about ten minutes.
        lab = f"{v:+.2f}".replace("-", MINUS)
        s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                 f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
                 f'{lab}</text>')
        v = round(v + st, 10)
    # The two zero rules, drawn over the grid.
    s.append(f'<line x1="{ml}" y1="{Y(0):.1f}" x2="{ml+iw}" y2="{Y(0):.1f}" '
             f'stroke="{AXIS}" stroke-width="1"/>')
    s.append(f'<line x1="{X(0):.1f}" y1="{mt}" x2="{X(0):.1f}" '
             f'y2="{mt+ih}" stroke="{AXIS}" stroke-width="1"/>')
    s.append(f'<text x="{ml-7}" y="{mt-6}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
             f'\u0394 NIR</text>')
    s.append(f'<text x="{ml+iw/2:.1f}" y="{mt+ih+34}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="middle" class="mono">'
             f'\u0394 RED</text>')

    def ray(slope, ink, dash=None, wid=2.6):
        """A ray from the origin, clipped to whichever edge it leaves by."""
        if not slope:
            return
        xe = hi
        ye = slope * xe
        if ye > ytop:
            ye, xe = ytop, ytop / slope
        s.append(f'<line x1="{X(0):.1f}" y1="{Y(0):.1f}" x2="{X(xe):.1f}" '
                 f'y2="{Y(ye):.1f}" stroke="{ink}" stroke-width="{wid}" '
                 + (f'stroke-dasharray="{dash}" ' if dash else '')
                 + 'stroke-linecap="round"/>')
        return xe, ye

    ray(1.0, NEUTRAL, dash="5 4", wid=1.2)
    ray(vr, CONVERT_INK)
    ray(cr, OPTICAL_INK)

    for x, y in dry:
        s.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3.0" '
                 f'fill="none" stroke="{NEUTRAL}" stroke-width="1.4"/>')
    for x, y in pts:
        s.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3.6" '
                 f'fill="{OPTICAL_INK}" fill-opacity="0.85"/>')

    rows = [(f"water \u2192 vegetation, same scenes", CONVERT_INK,
             f"{vr:.2f} NIR per red, {verdict.get('growth_vector_multiple')}"
             f"\u00d7 steeper"),
            (f"the residual water, {len(pts)} seasons", OPTICAL_INK,
             f"{cr:.2f} NIR per red"),
            ("agreed dry, same pixels", NEUTRAL, None),
            ("equal rise in both bands", NEUTRAL, None)]
    if wide:
        y0 = mt + ih + 56
        for i, (label, ink, sub) in enumerate(rows):
            cx, cy = ml + (i % 2) * 238, y0 + (i // 2) * 26
            # Each key looks like the mark it stands for: a bar for a ray, an
            # open circle for the points drawn as open circles, a dashed rule
            # for the dashed reference.
            if i == 2:
                sw = (f'<circle cx="{cx+9}" cy="{cy-6.5}" r="3.0" '
                      f'fill="none" stroke="{ink}" stroke-width="1.4"/>')
            elif i == 3:
                sw = (f'<line x1="{cx}" y1="{cy-6.5}" x2="{cx+18}" '
                      f'y2="{cy-6.5}" stroke="{ink}" stroke-width="1.4" '
                      f'stroke-dasharray="5 4"/>')
            else:
                sw = f'<rect x="{cx}" y="{cy-8}" width="18" height="3" fill="{ink}"/>'
            s.append(sw)
            s.append(f'<text x="{cx + 24}" y="{cy-4}" fill="{AXIS}" '
                     f'font-size="{fs-1.5:.1f}" class="mono">{label}</text>')
            if sub:
                s.append(f'<text x="{cx + 24}" y="{cy+8}" fill="{AXIS}" '
                         f'font-size="{fs-1.5:.1f}" class="mono">{sub}</text>')
    else:
        # Narrow: the two entries that carry a number get a SECOND line for
        # it. Written as one line each, the first ran 38 px past this
        # viewBox and was cut -- caught by P30 and P31 and by nothing else,
        # the fourth legend below a plot to do this on this chapter. The y
        # accumulates over the lines actually emitted rather than stepping by
        # a per-entry constant, because the entries are not the same height.
        yy = mt + ih + LEG_TOP + 14
        for i, (label, ink, sub) in enumerate(rows):
            if i == 2:
                s.append(f'<circle cx="{ml+7}" cy="{yy-5.5}" r="2.8" '
                         f'fill="none" stroke="{ink}" stroke-width="1.3"/>')
            elif i == 3:
                s.append(f'<line x1="{ml}" y1="{yy-5.5}" x2="{ml+14}" '
                         f'y2="{yy-5.5}" stroke="{ink}" stroke-width="1.3" '
                         f'stroke-dasharray="4 3"/>')
            else:
                s.append(f'<rect x="{ml}" y="{yy-7}" width="14" height="3" '
                         f'fill="{ink}"/>')
            s.append(f'<text x="{ml+20}" y="{yy-3}" fill="{AXIS}" '
                     f'font-size="{fs-2:.1f}" class="mono">{label}</text>')
            yy += LEG_STEP
            if sub:
                s.append(f'<text x="{ml+20}" y="{yy-3}" fill="{AXIS}" '
                         f'font-size="{fs-2:.1f}" class="mono">{sub}</text>')
                yy += LEG_STEP
    s.append('</svg>')
    return "\n".join(s)


def profile(seasons, summary, strata, wide=True, tag="dp"):
    """The same two fixed cohorts, at four distances from the mapped edge.

    The question this figure answers is whether the near-infrared change
    *depends on distance to the water edge*, because that is the one lever the
    optical record still holds on shallowing over a reflecting bed: a bed can
    only brighten water that is thin, and water hundreds of metres inside a
    shrinking beel is not thin.

    So the headline is a SHAPE and specifically a flat one, which is an awkward
    thing to draw honestly -- a flat line is what a reader sees when nothing was
    measured at all. Three things keep it from reading that way:

    * **The records are drawn, not only the medians.** One thin line per season
      per series, the median over them thickly, the 21 December rule: when a
      finding is about a shape, a chart of the summary asks the reader to
      trust that the seasons agree.
    * **The control is on the same axis**, in the same unit, running flat at the
      opposite sign. Two flat profiles at opposite signs cannot be read as an
      instrument that is not responding.
    * **Zero is a drawn rule**, not an axis edge, so the sign of each series is
      visible without reading a label.

    Both inks are the ones the cohort figure above already uses for the same
    two populations -- sea ink for the agreed water that carries the argument,
    neutral and dashed for the control -- so the reader does not have to learn
    a second encoding for the same thing. ``t_chart_profile`` asserts they are
    those two and not a fresh pair.
    """
    W, H = (820, 390) if wide else (390, 430)
    ml, mr = (58, 168) if wide else (46, 14)
    mt = 26
    # Two series, and in the narrow variant each legend entry stacks TWO lines
    # -- the median change, then the series name. Derived from what this figure
    # stacks rather than taken from _fit_legend, which sizes for one line an
    # entry: rule 26, after three published pages lost legend text to that.
    nser = 2
    mb = 54 if wide else LEG_TOP + LEG_STEP * 2 * (nser - 1) + 13 + 8
    fs = 11.5 if wide else 10.5
    tag = f"{tag}-w" if wide else f"{tag}-n"
    iw, ih = W - ml - mr, H - mt - mb
    # Symmetric about zero, sized from the measured spread of every
    # (season, stratum) cell in the record: -0.1136 to +0.1051.
    lim = 0.12
    Y = lambda v: mt + ih * (1 - (min(max(v, -lim), lim) + lim) / (2 * lim))
    n = len(strata)
    xs = [ml + iw * (0.14 + 0.72 * i / (n - 1)) for i in range(n)]
    series = (("cohort", OPTICAL_INK, "agreed water, same pixels"),
              ("dry", NEUTRAL, "agreed dry, same pixels"))

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
         f'aria-labelledby="t{tag} d{tag}" '
         f'class="chart {"wide" if wide else "narrow"}">',
         f'<title id="t{tag}">Change in near-infrared reflectance by distance '
         f'inside the mapped water edge</title>',
         f'<desc id="d{tag}">Each thin line joins one season\u2019s '
         f'near-infrared change across four distance bands, from 90 metres '
         f'inside the mapped water edge to 450 metres and beyond. Water that '
         f'survives the drawdown gets brighter at every distance, including '
         f'the deepest band, where no reflecting bed can contribute. Ground '
         f'both instruments call dry gets darker at every distance. Neither '
         f'profile slopes appreciably, so the brightening is not concentrated '
         f'at the shallow margin. The heavy line of each colour is the median '
         f'across the seasons.</desc>']

    for v in (-0.12, -0.08, -0.04, 0.0, 0.04, 0.08, 0.12):
        zero = abs(v) < 1e-9
        s.append(f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{ml+iw}" '
                 f'y2="{Y(v):.1f}" stroke="{AXIS if zero else RULE}" '
                 f'stroke-width="{1.2 if zero else 1}"/>')
        if wide or v in (-0.12, -0.04, 0.04, 0.12) or zero:
            lab = f'{v:+.2f}'.replace("-", MINUS) if not zero else "0"
            s.append(f'<text x="{ml-7}" y="{Y(v)+3.5:.1f}" fill="{AXIS}" '
                     f'font-size="{fs-1:.1f}" text-anchor="end" '
                     f'class="mono">{lab}</text>')
    s.append(f'<text x="{ml-7}" y="{mt-9}" fill="{AXIS}" '
             f'font-size="{fs-1:.1f}" text-anchor="end" class="mono">'
             f'\u0394NIR</text>')
    for x, st_ in zip(xs, strata):
        # A RANGE dash, not a minus sign. The first version ran the record's
        # "90-120 m" through MINUS, which is U+2212, so the figure said
        # "90(minus)120 m" while the prose beside it said "90(en-dash)120 m" --
        # two glyphs a few pixels apart in width and a whole meaning apart.
        # Caught by reading the rendered figure, not by any check.
        lab = st_["metres"].replace(" and more", "+").replace("-", EN)
        s.append(f'<text x="{x:.1f}" y="{mt+ih+18}" fill="{AXIS}" '
                 f'font-size="{fs-2:.1f}" text-anchor="middle" '
                 f'class="mono">{lab}</text>')
    s.append(f'<text x="{ml+iw/2:.1f}" y="{mt+ih+33}" fill="{AXIS}" '
             f'font-size="{fs-2.5:.1f}" text-anchor="middle" class="mono">'
             f'DISTANCE INSIDE THE MAPPED WATER EDGE</text>')

    legend = []
    for name, ink, label in series:
        for row in seasons:
            pts = [(x, row[name][st_["name"]]["d"]["nir"])
                   for x, st_ in zip(xs, strata)
                   if row[name][st_["name"]]["enough"]
                   and row[name][st_["name"]]["d"]["nir"] is not None]
            if len(pts) < 2:
                continue
            d = " ".join(f'{"M" if i == 0 else "L"}{x:.1f},{Y(v):.1f}'
                         for i, (x, v) in enumerate(pts))
            s.append(f'<path d="{d}" fill="none" stroke="{ink}" '
                     f'stroke-width="1.1" stroke-opacity="0.55"'
                     + ('' if name != "dry" else ' stroke-dasharray="4 3"')
                     + '/>')
            for x, v in pts:
                s.append(f'<circle cx="{x:.1f}" cy="{Y(v):.1f}" r="2.1" '
                         f'fill="{ink}" fill-opacity="0.55"/>')
        med = [(x, summary[name][st_["name"]]["median_d_nir"])
               for x, st_ in zip(xs, strata)
               if summary[name][st_["name"]]["median_d_nir"] is not None]
        if len(med) < 2:
            continue
        d = " ".join(f'{"M" if i == 0 else "L"}{x:.1f},{Y(v):.1f}'
                     for i, (x, v) in enumerate(med))
        s.append(f'<path d="{d}" fill="none" stroke="{ink}" '
                 f'stroke-width="2.8" stroke-linecap="round" '
                 f'stroke-linejoin="round"/>')
        legend.append((med[-1][1], label, ink,
                       summary[name]["near"]["median_d_nir"],
                       summary[name]["deep"]["median_d_nir"]))

    if wide:
        rows = sorted(((Y(v), lab, ink, a, b)
                       for v, lab, ink, a, b in legend), key=lambda e: e[0])
        minsep = fs + 22
        for j in range(1, len(rows)):
            if rows[j][0] - rows[j - 1][0] < minsep:
                rows[j] = (rows[j - 1][0] + minsep,) + rows[j][1:]
        for y, label, ink, a, b in rows:
            s.append(f'<line x1="{xs[-1]+4:.1f}" y1="{y:.1f}" '
                     f'x2="{ml+iw+6:.1f}" y2="{y:.1f}" stroke="{ink}" '
                     f'stroke-width="1" stroke-dasharray="2 2"/>')
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y-6:.1f}" fill="{ink}" '
                     f'font-size="{fs-2.5:.1f}" class="mono">{label}</text>')
            s.append(f'<text x="{ml+iw+10:.1f}" y="{y+3.5:.1f}" fill="{ink}" '
                     f'font-size="{fs:.1f}" class="mono">'
                     f'{sgn(a, 3)} to {sgn(b, 3)}</text>')
    else:
        for i, (_v, label, ink, a, b) in enumerate(legend):
            s.append(f'<text x="{ml}" y="{mt+ih+LEG_TOP+i*LEG_STEP*2:.1f}" '
                     f'fill="{ink}" font-size="{fs-0.5:.1f}" class="mono">'
                     f'&#9679; {sgn(a, 3)} to {sgn(b, 3)}</text>')
            s.append(f'<text x="{ml}" y="{mt+ih+LEG_TOP+i*LEG_STEP*2+13:.1f}" '
                     f'fill="{ink}" font-size="{fs-2:.1f}" class="mono">'
                     f'{label}</text>')
    s.append("</svg>")
    return "\n".join(s)
