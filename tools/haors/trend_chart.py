"""The trend figure: the forty-season slope, month by month, against zero.

One chart carries the whole argument, so its geometry is worth stating. The
horizontal axis is Sen's slope in hectares per year, with **zero drawn as a
rule** rather than as a tick, because every claim here is about which side of it
a number falls on. Each row is one way of building the annual series: the top row
takes any scene in the season, the six below it hold the month fixed.

Two marks per row and they mean different things, which is why only one of them
is coloured:

* the **coloured dot with a bar** is the forty-season result -- the median Sen
  slope over the draws, and the 2.5 to 97.5 percentile interval across them;
* the **neutral open dot** is the same measurement restricted to the eleven
  seasons observed in every month. It is a *control* on the first and is drawn
  as references are drawn in this project, in the neutral ink and without a fill,
  so it cannot be mistaken for a second measurement of the same thing. It
  answers a twenty-year question, and the caption says so.

Colour therefore carries measurement-against-control, not time, so the chapter's
epoch ramp is deliberately not reused: those inks already mean "earliest epoch"
and "latest epoch" on this page and would be a false cue here.

Both inks are already validated for this chapter. The contrast of each against
this figure's ground, and their separation from one another, are asserted in the
unit suite rather than taken on trust.
"""
import json
import os

import trend

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

PAGE = "#f4f1ea"
PANEL = "#ece7dc"
MEASURED = "#1d4f6e"      # the forty-season result
CONTROL = "#877f75"       # the eleven-season control, as a reference
# Was #8e8b81 until 29 December, which clears 3:1 against the PAGE
# (3.02:1) and not against the PANEL these marks are actually drawn on
# (2.76:1). 16 December's lesson, measured again on this figure before
# it was ever published: contrast is against the ground the marks sit
# on, not against the page behind it. #877f75 measures 3.20:1 on the
# panel and 3.50:1 on the page, stays 34.1 CIELAB units from the blue
# under all three colour-vision simulations, and sits 4.2 units from
# the ink it replaces -- the same design decision, corrected. The
# suite asserts all of this now; until 29 December this module's
# docstring CLAIMED it was asserted and nothing was.
AXIS = "#646c69"
RULE = "#ddd8cc"
ZERO = "#1b1d1c"
TEXT = "#1b1d1c"

MINUS = "\u2212"          # U+2212, not an ASCII hyphen
NBSP = "\u00a0"           # before a unit; a thin space is breakable

ROW_LABEL = {"whole": "any scene", "october": "October",
             "november": "November", "december": "December",
             "january": "January", "february": "February", "march": "March"}


def _num(v, dp=0):
    """A signed number with a real minus sign, built on its own line.

    Deliberately not an f-string with a .replace() chained onto it: implicitly
    concatenated literals are joined before the method runs, which has rewritten
    attribute names in this project before.
    """
    s = f"{v:+.{dp}f}"
    return s.replace("-", MINUS)


def _nice_step(span, target):
    """A gridline step from the data's own span, laddered on 1 / 2 / 2.5 / 5.

    Laddered from the span rather than from a constant, because a helper tuned
    to one order of magnitude silently removes the scale at another -- and
    chosen as the ladder rung NEAREST the target in log space rather than the
    first rung above it. Taking the first rung above turned a 2,100-wide axis
    into a single gridline stranded at its right-hand edge, which is the same
    defect in the other direction.
    """
    import math
    raw = span / max(target, 1)
    mag = 10.0 ** math.floor(math.log10(raw))
    ladder = sorted(m * mag for m in (0.5, 1, 2, 2.5, 5, 10))
    step = min(ladder, key=lambda c: abs(math.log10(c / raw)))
    # And then check what the axis actually produces rather than trusting the
    # ladder: the nearest rung can still leave a single gridline stranded at the
    # edge of a wide axis, which is what it did here at 390 px. Step down until
    # the axis carries at least three.
    while span / step < 3 and ladder.index(step) > 0:
        step = ladder[ladder.index(step) - 1]
    return step


def rows_from(summary):
    """[(key, forty-season result, common-season result)] top row first."""
    common = {r["stage"]: r["result"] for r in summary["by_stage_common"]}
    out = [("whole", summary["whole_season"], None)]
    for r in summary["by_stage"]:
        out.append((r["stage"], r["result"], common.get(r["stage"])))
    return out


def build(summary, wide=True):
    import math
    rows = rows_from(summary)
    W = 820 if wide else 390
    fs = 11.5 if wide else 10.0
    row_h = 30 if wide else 26
    label_w = 78 if wide else 66
    mr = 16

    vals = []
    for _k, a, b in rows:
        for d in (a, b):
            if d:
                vals += [d["lo95_ha_yr"], d["hi95_ha_yr"], d["slope_ha_yr"]]
    lo, hi = min(vals + [0.0]), max(vals + [0.0])
    pad = (hi - lo) * 0.06
    lo, hi = lo - pad, hi + pad
    step = _nice_step(hi - lo, 4 if wide else 3)

    plot_l = label_w
    plot_w = W - plot_l - mr
    top = 30 if wide else 26
    plot_h = row_h * len(rows)

    # The bottom margin is derived from what this figure stacks: tick labels,
    # then the axis title, then one line per legend entry, then a descender.
    # A helper sized for a one-line legend has cut text off three published
    # pages in this project.
    tick_h, title_h, legend_lines, desc = 15, 16, 2, 6
    legend_h = 13 * legend_lines
    H = top + plot_h + tick_h + title_h + legend_h + desc

    def x(v):
        return plot_l + (v - lo) / (hi - lo) * plot_w

    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" '
         f'xmlns="http://www.w3.org/2000/svg" role="img" '
         f'aria-label="Sen slope of water area by month of the drawdown, '
         f'with the 95 percent interval of the resampling draws, against zero">',
         f'<rect x="0" y="0" width="{W}" height="{H}" fill="{PANEL}"/>']

    # gridlines
    g = math.ceil(lo / step) * step
    while g <= hi + 1e-9:
        gx = x(g)
        if abs(g) > 1e-9:
            s.append(f'<line x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" '
                     f'y2="{top + plot_h}" stroke="{RULE}" stroke-width="1"/>')
            s.append(f'<text x="{gx:.1f}" y="{top + plot_h + 12}" '
                     f'text-anchor="middle" font-size="{fs - 1.5:.1f}" '
                     f'fill="{AXIS}" class="mono">{_num(g)}</text>')
        g += step

    # the zero rule: the thing every claim here is about
    zx = x(0.0)
    s.append(f'<line x1="{zx:.1f}" y1="{top - 6}" x2="{zx:.1f}" '
             f'y2="{top + plot_h + 2}" stroke="{ZERO}" stroke-width="1.4"/>')
    s.append(f'<text x="{zx:.1f}" y="{top - 10}" text-anchor="middle" '
             f'font-size="{fs - 1.5:.1f}" fill="{ZERO}" class="mono">0</text>')

    for i, (key, a, b) in enumerate(rows):
        cy = top + i * row_h + row_h / 2
        s.append(f'<text x="{plot_l - 8}" y="{cy + 3.4:.1f}" text-anchor="end" '
                 f'font-size="{fs - 1:.1f}" fill="{AXIS}" class="mono">'
                 f'{ROW_LABEL[key]}</text>')
        if i < len(rows) - 1:
            s.append(f'<line x1="{plot_l - 4}" y1="{cy + row_h / 2:.1f}" '
                     f'x2="{plot_l + plot_w}" y2="{cy + row_h / 2:.1f}" '
                     f'stroke="{RULE}" stroke-width="1" '
                     f'stroke-opacity="{1.0 if key == "whole" else 0.5}"/>')
        if b:
            s.append(f'<line x1="{x(b["lo95_ha_yr"]):.1f}" y1="{cy - 6:.1f}" '
                     f'x2="{x(b["hi95_ha_yr"]):.1f}" y2="{cy - 6:.1f}" '
                     f'stroke="{CONTROL}" stroke-width="1.3" '
                     f'stroke-opacity="0.75"/>')
            for e in ("lo95_ha_yr", "hi95_ha_yr"):
                s.append(f'<line x1="{x(b[e]):.1f}" y1="{cy - 9.5:.1f}" '
                         f'x2="{x(b[e]):.1f}" y2="{cy - 2.5:.1f}" '
                         f'stroke="{CONTROL}" stroke-width="1.1" '
                         f'stroke-opacity="0.75"/>')
            s.append(f'<circle cx="{x(b["slope_ha_yr"]):.1f}" cy="{cy - 6:.1f}" '
                     f'r="3.2" fill="{PANEL}" stroke="{CONTROL}" '
                     f'stroke-width="1.6"/>')
        if a:
            s.append(f'<line x1="{x(a["lo95_ha_yr"]):.1f}" y1="{cy + 4:.1f}" '
                     f'x2="{x(a["hi95_ha_yr"]):.1f}" y2="{cy + 4:.1f}" '
                     f'stroke="{MEASURED}" stroke-width="1.5" '
                     f'stroke-opacity="0.55"/>')
            for e in ("lo95_ha_yr", "hi95_ha_yr"):
                s.append(f'<line x1="{x(a[e]):.1f}" y1="{cy + 0.5:.1f}" '
                         f'x2="{x(a[e]):.1f}" y2="{cy + 7.5:.1f}" '
                         f'stroke="{MEASURED}" stroke-width="1.3" '
                         f'stroke-opacity="0.55"/>')
            s.append(f'<circle cx="{x(a["slope_ha_yr"]):.1f}" '
                     f'cy="{cy + 4:.1f}" r="3.4" fill="{MEASURED}"/>')

    ty = top + plot_h + tick_h + title_h - 4
    s.append(f'<text x="{plot_l + plot_w / 2:.1f}" y="{ty}" '
             f'text-anchor="middle" font-size="{fs - 1:.1f}" fill="{AXIS}" '
             f'class="mono">SEN{NBSP}SLOPE OF WATER AREA, HECTARES PER YEAR'
             f'</text>')

    ly = ty + 15
    n_common = len(summary["common_seasons"])
    span = summary["common_span_years"]
    s.append(f'<circle cx="{plot_l + 4}" cy="{ly - 3.4:.1f}" r="3.4" '
             f'fill="{MEASURED}"/>')
    s.append(f'<text x="{plot_l + 14}" y="{ly}" font-size="{fs - 1.5:.1f}" '
             f'fill="{TEXT}" class="mono">all {summary["seasons"]} seasons, '
             f'median and 95% of draws</text>')
    s.append(f'<circle cx="{plot_l + 4}" cy="{ly + 9.6:.1f}" r="3.2" '
             f'fill="none" stroke="{CONTROL}" stroke-width="1.6"/>')
    s.append(f'<text x="{plot_l + 14}" y="{ly + 13}" '
             f'font-size="{fs - 1.5:.1f}" fill="{TEXT}" class="mono">'
             f'the {n_common} seasons seen in every month ({span}-year span)'
             f'</text>')
    s.append("</svg>")
    return "\n".join(s)


def main():
    summary = json.load(open(os.path.join(DATA, "trend.json")))
    for wide, name in ((True, "trend_wide.svg"), (False, "trend_narrow.svg")):
        path = os.path.join(DATA, name)
        open(path, "w").write(build(summary, wide))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
