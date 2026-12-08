"""Inserts the "when" sections into chapters/jamuna/index.html.

Idempotent: every block it writes is delimited by HTML comment markers and is
replaced in place on a second run, so the page can be rebuilt without
accumulating copies.

THREE EDITS, AND WHY EACH ONE

1. The third headline figure is replaced. It read "1.4 km -- median westward
   move of the east bank in 38 years, about 36 m a year". That number is not
   measurable: see edit 3. In its place goes the saturation finding, which is
   an area statistic and survives every check this repository can run.

2. A "when it moved" section with the survival curve. Chapter one said in its
   own words that "nothing here says when it moved"; this is the answer.

3. A section on what one day of difference does, with the four answers the
   same 38-year east-bank displacement takes depending on which satellite and
   which resampling rule. The original figure is kept there, in the company of
   the other three, rather than deleted -- it is a correct measurement of a
   quantity that turns out not to be well posed, which is a different thing
   from a mistake, and the page is more useful for saying so.

The chart is static inline SVG rather than a canvas. It carries 35 points and
no interaction, so there is nothing for a script to do, and an SVG in the
markup can be checked by the page suite without a GPU.
"""
import json
import os

import measure as M

PAGE = os.path.normpath(os.path.join(M._HERE, os.pardir, os.pardir,
                                     "chapters", "jamuna", "index.html"))
DATA = os.path.join(M.DATA, "when.json")

# Chapter one's own data colours, reused so the new blocks belong to the page.
C_LINE = "var(--came)"      # #7ba0aa, the blue already used for "river now"
C_REF = "var(--left)"       # #d9a441, the amber already used for "river in 1988"
C_INK = "var(--ink)"
C_SOFT = "var(--ink-soft)"
C_FAINT = "var(--ink-faint)"


SHORT = {"avg30": "bands averaged to 30 m",
         "any9": "10 m, any of nine wet",
         "maj9": "10 m, five of nine wet"}


def km(m):
    return f"{m/1000:.2f}"


def survival_svg(d, W=618, narrow=False):
    """The answer to "when": share of the 1988 channel still channel, by year.

    Rendered twice at two widths rather than scaled. The reading column is
    648 px on a desktop and 358 px on a phone, so one SVG scaled to fit both
    would put 11 px type at 6 px on the phone. The narrow variant also drops
    most of the year labels, which is what it would want anyway.
    """
    pts = d["saturation"]["by_year"]
    H = 230 if narrow else 300
    ml, mr, mt, mb = (40, 10, 16, 34) if narrow else (52, 14, 18, 40)
    fs = 10 if narrow else 11
    x0, x1 = 1988, 2026
    def X(y): return ml + (y - x0) / (x1 - x0) * (W - ml - mr)
    def Y(v): return mt + (1 - v) * (H - mt - mb)
    poly = " ".join(f"{X(p['year']):.1f},{Y(p['surviving']):.1f}" for p in pts)
    dots = "".join(
        f'<circle cx="{X(p["year"]):.1f}" cy="{Y(p["surviving"]):.1f}" '
        f'r="{2.0 if narrow else 2.6}" fill="{C_LINE}"/>' for p in pts)
    grid = ""
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        grid += (f'<line x1="{ml}" y1="{Y(v):.1f}" x2="{W-mr}" y2="{Y(v):.1f}" '
                 f'stroke="var(--rule)" stroke-width="1"/>'
                 f'<text x="{ml-7}" y="{Y(v)+4:.1f}" text-anchor="end" '
                 f'font-size="{fs}" font-family="var(--mono)" fill="{C_FAINT}">'
                 f'{int(v*100)}%</text>')
    ticks = (1988, 2000, 2013, 2026) if narrow else (1988, 1995, 2000, 2005, 2010, 2015, 2020, 2026)
    for i, y in enumerate(ticks):
        anchor = "start" if i == 0 else ("end" if i == len(ticks) - 1 else "middle")
        grid += (f'<text x="{X(y):.1f}" y="{H-mb+18}" text-anchor="{anchor}" '
                 f'font-size="{fs}" font-family="var(--mono)" fill="{C_FAINT}">{y}</text>')
    hg = d["saturation"]["half_gone_by"]
    hv = [p for p in pts if p["year"] == hg][0]["surviving"]
    mark = (f'<line x1="{X(hg):.1f}" y1="{Y(hv):.1f}" x2="{X(hg):.1f}" y2="{Y(0):.1f}" '
            f'stroke="{C_REF}" stroke-width="1" stroke-dasharray="3 3"/>'
            f'<text x="{X(hg)+6:.1f}" y="{Y(0.12):.1f}" font-size="{fs+1}" '
            f'font-family="var(--mono)" fill="{C_REF}">half gone by {hg}</text>')
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
            f'aria-label="Share of the February 1988 channel that is still channel in '
            f'each later dry season. It falls from 100% to 60% in one year and 45% in two, '
            f'then drifts slowly to 20% by 2026.">'
            f'<title>The 1988 channel, year by year</title>{grid}'
            f'<polyline points="{poly}" fill="none" stroke="{C_LINE}" stroke-width="1.8"/>'
            f'{dots}{mark}</svg>')


def banks_svg(d, W=618, narrow=False):
    """The four answers the 2026 east bank takes, on one axis in km.

    The value label goes to the left of its marker once the marker is past the
    middle of the frame, because at 618 units a label hung off a marker near
    the right edge runs outside the box and is clipped by the card.
    """
    cs = d["cross_sensor"]
    e88 = [s for s in d["seasons"] if s["year"] == 1988][0]["med_east_m"]
    label = {"avg30": ("Sentinel-2, bands averaged to 30 m", "S-2, averaged to 30 m"),
             "any9": ("Sentinel-2, any of nine 10 m cells wet", "S-2, any of nine"),
             "maj9": ("Sentinel-2, five of nine 10 m cells wet", "S-2, five of nine")}
    rows = [(("Landsat 8, 18 Feb 2026, native 30 m", "Landsat 8, 30 m"),
             cs["landsat_2026"]["med_east_m"])]
    for r in cs["rows"]:
        rows.append((label[r["rule"]], r["med_east_m"]))
    lo = min([e88] + [v for _, v in rows]) - 700
    hi = max([e88] + [v for _, v in rows]) + 700
    ml, mr, mt = 14, 14, 30
    rh = 40 if narrow else 36
    H = mt + rh * len(rows) + 16
    fs = 10 if narrow else 11.5
    def X(v): return ml + (v - lo) / (hi - lo) * (W - ml - mr)
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" '
           f'aria-label="Where the east bank is in February 2026 according to four '
           f'readings of two satellites. The answers run from '
           f'{km(min(v for _,v in rows))} to {km(max(v for _,v in rows))} kilometres, '
           f'and the 1988 bank at {km(e88)} kilometres lies among them.">'
           f'<title>Four answers for one bank</title>']
    out.append(f'<line x1="{X(e88):.1f}" y1="{mt-10}" x2="{X(e88):.1f}" y2="{H-8}" '
               f'stroke="{C_REF}" stroke-width="1.5"/>'
               f'<text x="{X(e88):.1f}" y="{mt-16}" text-anchor="middle" font-size="{fs}" '
               f'font-family="var(--mono)" fill="{C_REF}">1988 bank &#160;{km(e88)} km</text>')
    for i, (names, v) in enumerate(rows):
        name = names[1] if narrow else names[0]
        y = mt + rh * i + rh * 0.62
        d_m = v - e88
        sign = "east" if d_m > 0 else "west"
        # Name and readout on one line above the row, not hung off the marker:
        # a label beside the marker sits on top of the connector it belongs to,
        # and at phone width it also lands on the 1988 reference line.
        out.append(
            f'<line x1="{X(e88):.1f}" y1="{y:.1f}" x2="{X(v):.1f}" y2="{y:.1f}" '
            f'stroke="{C_LINE}" stroke-width="1" opacity=".45"/>'
            f'<circle cx="{X(v):.1f}" cy="{y:.1f}" r="4.2" fill="{C_LINE}"/>'
            f'<text x="{ml}" y="{y-9:.1f}" font-size="{fs-0.5}" fill="{C_SOFT}">{name}'
            f'<tspan fill="{C_INK}" font-family="var(--mono)" font-size="{fs}">'
            f'&#160;&#160;{km(v)} km, {abs(d_m):.0f} m {sign}</tspan></text>')
    out.append('</svg>')
    return "".join(out)


def both(fn, d):
    """The wide and narrow renderings, swapped by a media query in the CSS."""
    return (f'<div class="wide">{fn(d, 618, False)}</div>'
            f'<div class="narrow">{fn(d, 340, True)}</div>')


def block(d):
    s = d["saturation"]
    by = {p["year"]: p for p in s["by_year"]}
    ch = d["churn"]
    cs = d["cross_sensor"]
    ov = d["overlap_1988_2026"]
    e88 = [x for x in d["seasons"] if x["year"] == 1988][0]
    pub_east, pub_width = -1365, -2400

    when = f"""
  <section>
    <h2>When it moved</h2>
    <p>Chapter one compared two Februaries and said plainly that nothing in it
    said <em>when</em> the river moved. It does now, from the same scene:
    <strong>{len(d['years_measured'])} cloud-free dry seasons</strong> of Landsat
    between 1988 and 2026, read on the same 30&nbsp;m grid over the same window.
    Four years have no usable scene and are absent rather than interpolated.</p>

    <p>The question is answered without using a bank at all, because a bank turns
    out not to be measurable here — see below. What is measured instead is area:
    how much of the February 1988 channel is still channel in each later season.</p>

    <figure class="chart">
      {both(survival_svg, d)}
      <figcaption>Share of the February 1988 channel that is still channel.
      Points are the {len(d['years_measured'])} measured seasons; the four
      missing years leave gaps in the line rather than guesses.</figcaption>
    </figure>

    <p>It went almost at once. <strong>{(1-by[1989]['surviving'])*100:.0f}% of the
    1988 channel was gone within a year</strong> and it was
    <strong>half gone by {s['half_gone_by']}</strong>.
    <strong>{by[1994]['share_of_total_loss']*100:.0f}% of everything it would lose
    in 38 years had been lost by 1994</strong> — in the first sixth of the record.
    After that it wobbles — it is
    {by[1993]['surviving']*100:.0f}% in 1993, higher than 1992 — and drifts
    slowly to {by[2026]['surviving']*100:.0f}% by 2026, but it never again comes
    near the {by[1989]['surviving']*100:.0f}% of its first year. The cliff is
    over and nothing like it happens again.</p>

    <div class="callout">
      <p>So the river is not drifting steadily away from 1988. It rearranges
      itself almost as hard every single year as it did in the first one — the
      overlap between consecutive dry seasons is
      <strong>{ch['median_iou']*100:.0f}%</strong> at the median and never leaves
      {ch['min_iou']*100:.0f}–{ch['max_iou']*100:.0f}%, with a slight upward
      drift over the record (r&nbsp;=&nbsp;{ch['trend']['r']:+.2f}). A river that
      churns that much that often stops resembling any particular earlier year
      within about two, and then cannot get any less like it.</p>
      <p>Which means the famous number is a plateau, not a journey. Comparing
      1988 with <em>any</em> February from 1992 onward gives an overlap between
      {s['after_1992']['iou_min']*100:.0f}% and
      {s['after_1992']['iou_max']*100:.0f}%. Four years of river took it from
      everything to {s['after_1992']['iou_max']*100:.0f}%; the next thirty-four
      took it from {s['after_1992']['iou_max']*100:.0f}% to
      {ov['share_of_union']*100:.0f}%.</p>
    </div>
  </section>
"""

    frag = f"""
  <section>
    <h2>What one day of difference does</h2>
    <p>The threshold table above asks how much of the result is the water cut.
    There is a larger question underneath it, and the answer is uncomfortable.</p>

    <p>Two satellites photographed this reach a day apart in February 2026:
    Sentinel-2 on the 17th, which is the image at the top of this page, and
    Landsat&nbsp;8 on the 18th. They agree on
    <strong>{cs['rows'][0]['iou_vs_landsat_same_week']*100:.0f}% of the channel
    area</strong>. Asked where its east edge is, they disagree by
    <strong>{cs['rows'][0]['east_bank_gap_vs_landsat_m']/1000:.1f}&nbsp;km</strong>.</p>

    <figure class="chart">
      {both(banks_svg, d)}
      <figcaption>The median east bank in February 2026, from two satellites and
      three rules for putting a 10&nbsp;m image onto a 30&nbsp;m grid. The amber
      line is where the bank was in 1988, so a marker to its left is a westward
      move over 38 years and a marker to its right an eastward one.</figcaption>
    </figure>

    <p>So the 38-year displacement of this bank is
    <strong>{cs['d_east_min_m']:+,.0f}&nbsp;m or {cs['d_east_max_m']:+,.0f}&nbsp;m</strong>
    depending on choices that have nothing to do with the river — a span of
    <strong>{cs['d_east_span_m']/1000:.1f}&nbsp;km</strong>, which is
    {cs['d_east_span_m']/abs(pub_east):.1f} times the displacement itself. The
    sign is not determined by the data.</p>

    <div class="tablewrap">
      <table>
        <thead><tr><th>2026 image, and how it was gridded</th><th>km²</th>
        <th>Belt</th><th>East bank</th><th>Overlap</th></tr></thead>
        <tbody>
        <tr><td>Landsat 8, 18 Feb, native 30 m</td>
            <td class="n">{cs['landsat_2026']['river_km2']:.1f}</td>
            <td class="n">{km([x for x in d['seasons'] if x['year']==2026][0]['med_width_m'])} km</td>
            <td class="n">{cs['landsat_2026']['d_east_vs_1988_m']:+,.0f} m</td>
            <td class="n">{ov['share_of_union']*100:.1f}%</td></tr>
        {"".join(f'''<tr><td>Sentinel-2, 17 Feb, {SHORT[r['rule']]}</td>
            <td class="n">{r['river_km2']:.1f}</td>
            <td class="n">{km(r['med_width_m'])} km</td>
            <td class="n">{r['d_east_vs_1988_m']:+,.0f} m</td>
            <td class="n">{r['iou_vs_1988']*100:.1f}%</td></tr>''' for r in cs['rows'])}
        </tbody>
      </table>
    </div>
    <p style="margin-top:16px;font-size:13px;color:var(--ink-faint)">The channel
    area and the overlap are steady across all four — {cs['iou_min']*100:.1f} to
    {cs['iou_max']*100:.1f}% overlap, which is why the
    {ov['share_of_union']*100:.0f}% at the top of this page is trustworthy and the
    bank numbers are not. A 30&nbsp;m pixel straddling a channel thread ten metres
    wide reads as water; the three 10&nbsp;m pixels under it resolve one wet and
    two dry, and a majority rule throws the thread away. On a braided river almost
    the whole bank is made of threads like that.</p>

    <div class="callout">
      <p>This page used to report the east bank as having moved
      <strong>{abs(pub_east)/1000:.1f}&nbsp;km west</strong>, about
      {abs(pub_east)/38:.0f}&nbsp;m a year, and the belt as narrowing from 6.6 to
      4.2&nbsp;km. Both were computed correctly from the Sentinel-2 image and both
      are reproduced exactly by the first Sentinel-2 row above. Neither was wrong
      arithmetic. They were confident answers to a question this imagery cannot
      settle, and that is the more interesting failure, so they are kept here
      instead of being quietly removed.</p>
    </div>
  </section>
"""
    return when, frag


def main():
    d = json.load(open(DATA))
    when, frag = block(d)
    html = open(PAGE).read()
    s = d["saturation"]
    by = {p["year"]: p for p in s["by_year"]}

    css = """
/* --- when-sections --- */
.chart{margin:26px 0 8px;padding:18px 14px 10px;background:var(--panel);
  border:1px solid var(--rule);border-radius:10px}
.chart svg{display:block;overflow:visible}
.chart figcaption{margin-top:14px;font-size:12.5px;line-height:1.55;
  color:var(--ink-faint);font-family:var(--sans)}
.chart .narrow{display:none}
@media (max-width:560px){.chart{padding:12px 8px 8px}
  .chart figcaption{font-size:12px}
  .chart .wide{display:none}
  .chart .narrow{display:block}}
/* --- end when-sections --- */
"""
    html = _splice(html, "when-css", f"<style>{css}</style>")

    # Edit 1: the contested headline figure becomes the saturation finding, and
    # the belt-width figure is marked as contested rather than silently left.
    old_fig = ('<div class="fig"><b>1.4 km</b><small>median westward move of the '
               'east bank in 38 years, about 36 m a year.</small></div>')
    new_fig = (f'<div class="fig"><b>half by {s["half_gone_by"]}</b><small>of the '
               f'February 1988 channel was gone within two years. '
               f'{by[1994]["share_of_total_loss"]*100:.0f}% of its whole 38-year '
               f'loss had happened by 1994.</small></div>')
    if old_fig in html:
        html = html.replace(old_fig, new_fig)
    elif new_fig not in html:
        raise SystemExit("could not find the headline figure to replace")

    old_w = ('<div class="fig"><b>6.6 → 4.2 km</b><small>median width of the active '
             'belt across 38 transects, 900 m apart.</small></div>')
    new_w = ('<div class="fig"><b>6.6 → 4.2 km</b><small>median width of the active '
             'belt across 38 transects, 900 m apart — on one of the two satellites. '
             'The other says it widened. See <em>What one day of difference does</em>.'
             '</small></div>')
    if old_w in html:
        html = html.replace(old_w, new_w)

    # Edit 2 and 3: the two new sections, each before a chosen anchor.
    a1 = '  <section>\n    <h2>The season moves the bank further than the decades do</h2>'
    if a1 not in html and "when-section" not in html:
        raise SystemExit("could not find the anchor for the when section")
    html = _splice(html, "when-section", when, before=a1)
    a2 = '  <section>\n    <h2>Method</h2>'
    html = _splice(html, "fragility-section", frag, before=a2)

    # The sentence that is no longer true. Matched as a regex over whitespace:
    # the source wraps it across a line with six spaces of indent, so an exact
    # string match written from the rendered text silently did nothing and the
    # page kept claiming it could not say when the river moved. The page suite
    # caught it; this now fails loudly instead.
    import re
    old_s = re.compile(r"Two dates are two dates\.\s+The river did not travel smoothly"
                       r"\s+from one to the other,\s+and\s+nothing here says when it moved\.")
    new_s = ("Two dates are two dates, and the river did not travel smoothly from "
             "one to the other. <em>When it moved</em> above answers that from "
             f"{len(d['years_measured'])} seasons; <em>What one day of difference "
             "does</em> shows which of this page&rsquo;s figures survive the "
             "question and which do not.")
    html, n = old_s.subn(new_s, html)
    if n == 0 and "When it moved</em> above answers" not in html:
        raise SystemExit("could not find the sentence this chapter outgrew")

    open(PAGE, "w").write(html)
    print(f"wrote {PAGE} ({os.path.getsize(PAGE)/1024:.0f} kB)")
    for marker in ("when-css", "when-section", "fragility-section"):
        print(f"  {marker}: {html.count(f'BEGIN {marker}')} block(s)")


def _splice(html, name, content, before=None):
    """Insert or replace a delimited block. Idempotent."""
    b, e = f"<!-- BEGIN {name} -->", f"<!-- END {name} -->"
    new = f"{b}{content}{e}"
    if b in html:
        i, j = html.index(b), html.index(e) + len(e)
        return html[:i] + new + html[j:]
    if before is None:
        return html.replace("</head>", new + "</head>", 1)
    return html.replace(before, new + "\n" + before, 1)


if __name__ == "__main__":
    main()
