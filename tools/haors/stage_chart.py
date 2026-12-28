"""The figure for the clock: three stages, before and after it is paid.

Why this figure and not a table. The table beneath it carries six rows and four
numeric columns and is the right place for the detail. The claim, though, is
about **which side of zero three numbers fall on and how wide each one is**, and
that is a geometric question: the early stage's interval sits wholly below zero
both before and after the adjustment, while the late stage's is centred almost
exactly on it afterwards. A reader can check that by looking. Checking it in a
table means comparing twelve numbers to one.

THE GRAMMAR, which is deliberately the same as ``trend_chart.py`` directly above
it on the page, because two figures in one chapter that use colour for opposite
purposes is worse than either choice alone:

* the **coloured dot with a bar** is what this page stands behind -- here the
  slope with the sampling clock paid for;
* the **neutral open dot** is what it is being set against -- here the slope as
  the record reports it, before the adjustment.

In the trend figure those are the forty-season result and its eleven-season
control. In both, colour means *the claim* and neutral means *the comparison*,
and neither figure uses the chapter's epoch ramp, whose inks already mean
"earliest" and "latest" on this page.

Both inks are the ones ``trend_chart.py`` already validated for this ground. The
unit suite asserts their contrast against the panel and their separation from
each other rather than taking either on trust, and it asserts that this module
and that one use the same two values -- if one figure's ink is changed and the
other's is not, the shared grammar is broken and nothing visual would say so.

The interval drawn is the 2.5 to 97.5 percentile of the draws, added to
``data/timing.json`` on 29 December for this figure. Drawing three point
estimates against a zero rule, with the spread left off, would be an argument
about signs with its uncertainty removed -- and the finding here is precisely
that one of these stages has no determined direction left.
"""
import json
import os

import trend_chart
from trend_chart import AXIS, CONTROL, MEASURED, PANEL, RULE, TEXT, ZERO

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

NBSP = trend_chart.NBSP
MINUS = trend_chart.MINUS

# Day-of-season windows, so the labels are the months the stage covers rather
# than the words "early", "mid" and "late", which mean nothing to a reader who
# has not read the pipeline. Derived from the record's own windows below, not
# typed: a stage whose window moves gets a label that moves with it.
MONTHS = ("October", "November", "December", "January", "February", "March")
MONTH_ABBR = ("Oct", "Nov", "Dec", "Jan", "Feb", "Mar")
FINE = ((0, 30), (31, 60), (61, 91), (92, 122), (123, 150), (151, 181))


def label_for(window):
    """"Oct–Nov" for the window the record gives, built from the fine stages.

    The coarse windows are exact unions of the fine ones -- a property
    ``changepoint.py``'s suite asserts, because one boundary moved by a day
    reclassifies scenes and turns the comparison into one between two different
    questions. This function relies on that union and raises if it does not
    hold, rather than labelling a window it cannot describe.
    """
    lo, hi = window
    first = [i for i, (a, _b) in enumerate(FINE) if a == lo]
    last = [i for i, (_a, b) in enumerate(FINE) if b == hi]
    if not first or not last or last[0] < first[0]:
        raise ValueError(
            f"window {window!r} is not a union of the fine stages {FINE!r}; "
            f"a label built from it would describe a different question")
    a, b = first[0], last[0]
    return MONTH_ABBR[a] if a == b else f"{MONTH_ABBR[a]}\u2013{MONTH_ABBR[b]}"


def rows_from(record, season_set="common_seasons"):
    """[(label, observed, adjusted, stage)] in the record's own stage order."""
    out = []
    for row in record["by_stage"]:
        s = row[season_set]
        out.append((label_for(tuple(row["window"])),
                    {"v": s["median_observed_ha_yr"],
                     "lo": s["lo95_observed_ha_yr"],
                     "hi": s["hi95_observed_ha_yr"]},
                    {"v": s["median_adjusted_ha_yr"],
                     "lo": s["lo95_adjusted_ha_yr"],
                     "hi": s["hi95_adjusted_ha_yr"]},
                    row["stage"], s["seasons"]))
    return out


def build(record, wide=True, season_set="common_seasons"):
    import math
    rows = rows_from(record, season_set)
    if not rows:
        raise ValueError("no stages in the timing record")
    W = 820 if wide else 390
    fs = 11.5 if wide else 10.0
    row_h = 34 if wide else 30
    label_w = 72 if wide else 62
    mr = 16

    vals = [0.0]
    for _l, a, b, _s, _n in rows:
        vals += [a["lo"], a["hi"], a["v"], b["lo"], b["hi"], b["v"]]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.06
    lo, hi = lo - pad, hi + pad
    step = trend_chart._nice_step(hi - lo, 4 if wide else 3)

    plot_l = label_w
    plot_w = W - plot_l - mr
    top = 30 if wide else 26
    plot_h = row_h * len(rows)
    tick_h, title_h, legend_lines, desc = 15, 16, 2, 6
    legend_h = 13 * legend_lines
    H = top + plot_h + tick_h + title_h + legend_h + desc

    def x(v):
        return plot_l + (v - lo) / (hi - lo) * plot_w

    n = rows[0][4]
    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" '
         f'xmlns="http://www.w3.org/2000/svg" role="img" '
         f'aria-label="Sen slope of water area for each of the three 60 day '
         f'stages of the drawdown season over {n} seasons, as the record '
         f'reports it and after the sampling clock is paid for, each with the '
         f'95 percent interval of the resampling draws, against zero">',
         f'<rect x="0" y="0" width="{W}" height="{H}" fill="{PANEL}"/>']

    g = math.ceil(lo / step) * step
    while g <= hi + 1e-9:
        gx = x(g)
        if abs(g) > 1e-9:
            s.append(f'<line x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" '
                     f'y2="{top + plot_h}" stroke="{RULE}" stroke-width="1"/>')
            s.append(f'<text x="{gx:.1f}" y="{top + plot_h + 12}" '
                     f'text-anchor="middle" font-size="{fs - 1.5:.1f}" '
                     f'fill="{AXIS}" class="mono">{trend_chart._num(g)}</text>')
        g += step

    zx = x(0.0)
    s.append(f'<line x1="{zx:.1f}" y1="{top - 6}" x2="{zx:.1f}" '
             f'y2="{top + plot_h + 2}" stroke="{ZERO}" stroke-width="1.4"/>')
    s.append(f'<text x="{zx:.1f}" y="{top - 10}" text-anchor="middle" '
             f'font-size="{fs - 1.5:.1f}" fill="{ZERO}" class="mono">0</text>')

    for i, (label, obs, adj, _stage, _n) in enumerate(rows):
        cy = top + i * row_h + row_h / 2
        s.append(f'<text x="{plot_l - 8}" y="{cy + 3.4:.1f}" text-anchor="end" '
                 f'font-size="{fs - 1:.1f}" fill="{AXIS}" class="mono">'
                 f'{label}</text>')
        if i < len(rows) - 1:
            s.append(f'<line x1="{plot_l - 4}" y1="{cy + row_h / 2:.1f}" '
                     f'x2="{plot_l + plot_w}" y2="{cy + row_h / 2:.1f}" '
                     f'stroke="{RULE}" stroke-width="1" stroke-opacity="0.5"/>')
        # What the clock bought, drawn as the segment between the two medians,
        # so the correction is a length on the page and not a subtraction the
        # reader has to do. Drawn first, under both marks.
        s.append(f'<line x1="{x(obs["v"]):.1f}" y1="{cy - 6:.1f}" '
                 f'x2="{x(adj["v"]):.1f}" y2="{cy + 4:.1f}" '
                 f'stroke="{AXIS}" stroke-width="1" stroke-opacity="0.45" '
                 f'stroke-dasharray="2 2"/>')
        # observed: the neutral open dot, as the comparison
        s.append(f'<line x1="{x(obs["lo"]):.1f}" y1="{cy - 6:.1f}" '
                 f'x2="{x(obs["hi"]):.1f}" y2="{cy - 6:.1f}" '
                 f'stroke="{CONTROL}" stroke-width="1.3" stroke-opacity="0.75"/>')
        for e in ("lo", "hi"):
            s.append(f'<line x1="{x(obs[e]):.1f}" y1="{cy - 9.5:.1f}" '
                     f'x2="{x(obs[e]):.1f}" y2="{cy - 2.5:.1f}" '
                     f'stroke="{CONTROL}" stroke-width="1.1" stroke-opacity="0.75"/>')
        s.append(f'<circle cx="{x(obs["v"]):.1f}" cy="{cy - 6:.1f}" r="3.2" '
                 f'fill="{PANEL}" stroke="{CONTROL}" stroke-width="1.6"/>')
        # adjusted: the coloured dot, as the claim
        s.append(f'<line x1="{x(adj["lo"]):.1f}" y1="{cy + 4:.1f}" '
                 f'x2="{x(adj["hi"]):.1f}" y2="{cy + 4:.1f}" '
                 f'stroke="{MEASURED}" stroke-width="1.5" stroke-opacity="0.55"/>')
        for e in ("lo", "hi"):
            s.append(f'<line x1="{x(adj[e]):.1f}" y1="{cy + 0.5:.1f}" '
                     f'x2="{x(adj[e]):.1f}" y2="{cy + 7.5:.1f}" '
                     f'stroke="{MEASURED}" stroke-width="1.3" stroke-opacity="0.55"/>')
        s.append(f'<circle cx="{x(adj["v"]):.1f}" cy="{cy + 4:.1f}" r="3.4" '
                 f'fill="{MEASURED}"/>')

    ty = top + plot_h + tick_h + title_h - 4
    s.append(f'<text x="{plot_l + plot_w / 2:.1f}" y="{ty}" '
             f'text-anchor="middle" font-size="{fs - 1:.1f}" fill="{AXIS}" '
             f'class="mono">SEN{NBSP}SLOPE OF WATER AREA, HECTARES PER YEAR'
             f'</text>')

    ly = ty + 15
    s.append(f'<circle cx="{plot_l + 4}" cy="{ly - 3.4:.1f}" r="3.2" '
             f'fill="none" stroke="{CONTROL}" stroke-width="1.6"/>')
    s.append(f'<text x="{plot_l + 14}" y="{ly}" font-size="{fs - 1.5:.1f}" '
             f'fill="{TEXT}" class="mono">as the record reports it, '
             f'{n} seasons</text>')
    s.append(f'<circle cx="{plot_l + 4}" cy="{ly + 9.6:.1f}" r="3.4" '
             f'fill="{MEASURED}"/>')
    s.append(f'<text x="{plot_l + 14}" y="{ly + 13}" '
             f'font-size="{fs - 1.5:.1f}" fill="{TEXT}" class="mono">'
             f'after paying for when the satellite looked</text>')
    s.append("</svg>")
    return "\n".join(s)


def main():
    record = json.load(open(os.path.join(DATA, "timing.json")))
    for wide, name in ((True, "stage_wide.svg"), (False, "stage_narrow.svg")):
        path = os.path.join(DATA, name)
        open(path, "w").write(build(record, wide))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
