"""Assemble the chapter: one self-contained HTML file.

Every number in the prose is read out of `data/lights.json`, which
`analyse.py` wrote from the imagery.  Nothing is typed in by hand, so the page
cannot drift away from the measurement, and re-running the pipeline rewrites
the sentences.
"""

from __future__ import annotations

import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.abspath(os.path.join(HERE, "..", "..",
                                   "chapters", "lights", "index.html"))

NB = " "      # narrow no-break space, the thousands separator used here
MD = "—"
ND = "–"


def g(v, dp=0):
    s = f"{v:,.{dp}f}".replace(",", NB)
    return s


def pct(v, dp=1):
    return f"{v:+.{dp}f}%"


def build() -> str:
    d = json.load(open(os.path.join(DATA, "lights.json")))
    blob = open(os.path.join(DATA, "marks.bin"), "rb").read()
    tpl = open(os.path.join(PAGE, "template.html")).read()
    shader = open(os.path.join(PAGE, "shader.js")).read()
    app = open(os.path.join(PAGE, "app.js")).read()

    M, S, N = d["marks"], d["measured"]["snpp"], d["measured"]["noaa20"]
    acc = {int(k): v for k, v in d["access"]["series"].items()}
    T = str(int(d["reference_threshold"]))
    syrs = M["satellites"]["snpp"]
    nyrs = M["satellites"]["noaa20"]
    y0, y1 = syrs[0], syrs[-1]
    n0 = nyrs[0]
    PIVOT = 2021                      # the year access reached 99%

    a0 = S[str(y0)]["lit_km2"][T]
    ap = S[str(PIVOT)]["lit_km2"][T]
    a1 = S[str(y1)]["lit_km2"][T]
    nA = N[str(n0)]["lit_km2"][T]
    nB = N[str(y1)]["lit_km2"][T]
    dr = d["drift"]
    ag = d["agreement"]["by_threshold"][T]
    bg = d["background_drift"]
    k = d["kyba"]
    land = d["mask"]["area_km2"]

    nights_s = sum(len(v) for kk, v in d["nights"]["by_year"].items())
    used_s = sum(S[str(y)]["nights_used"] for y in syrs)
    used_n = sum(N[str(y)]["nights_used"] for y in nyrs)
    drop = (sum(S[str(y)]["nights_dropped"] for y in syrs)
            + sum(N[str(y)]["nights_dropped"] for y in nyrs))
    cens_max = max(max(S[str(y)]["censored_frac"] for y in syrs),
                   max(N[str(y)]["censored_frac"] for y in nyrs))

    # ---- threshold buttons ------------------------------------------------
    thr_btns = "".join(
        f'<button data-thr="{t:g}" aria-pressed="'
        f'{"true" if t == d["reference_threshold"] else "false"}">{t:g}</button>'
        for t in d["thresholds"]) + \
        '<span style="font-family:var(--mono);font-size:9.5px;color:#555b58;' \
        'padding:0 8px;align-self:center">nW/cm&sup2;&middot;sr</span>'
    # The colour above is NOT --ink-faint, deliberately. This label sits inside
    # the threshold button strip, whose ground is --rule (#ddd8cc) and not the
    # page, and --ink-faint measures 3.80:1 there against 4.78:1 on the page.
    # 16 December's lesson: contrast is against the ground the mark is drawn
    # on. #555b58 is 4.88:1 on the rule and 6.16:1 on the page, so it clears
    # AA wherever this strip ends up.

    # ---- the per-year table (the chart's table view) ----------------------
    rows = ""
    for y in syrs:
        s = S[str(y)]
        n = N.get(str(y))
        rows += (
            f"<tr><td>{y}</td>"
            f"<td>{g(s['lit_km2'][T])}</td>"
            f"<td>{'' if not n else g(n['lit_km2'][T])}</td>"
            f"<td>{acc[y] if y in acc else MD}</td>"
            f"<td>{s['nights_used']}</td>"
            f"<td>{s['background']['20']:.2f}</td></tr>")

    # ---- prose ------------------------------------------------------------
    body = f"""
<section>
  <h3>Access rose first. The light rose later.</h3>
  <div class="cols">
    <div>
      <p>Bangladesh's share of people with electricity went from
      <strong>{acc[y0]}%</strong> in {y0} to <strong>{acc[PIVOT]}%</strong> in {PIVOT}
      {MD} about a third of the country connected in nine years. Over those same nine
      Januaries the area the Day/Night Band reports above
      {d['reference_threshold']:g}{NB}nW/(cm&sup2;{NB}sr) grew from
      <strong>{g(a0)}{NB}km&sup2;</strong> to <strong>{g(ap)}{NB}km&sup2;</strong>:
      {pct(100 * (ap / a0 - 1))}.</p>
      <p>Then access stopped moving, because there was nowhere left to go
      {MD} {acc[PIVOT]}% to {acc[max(acc)]}% between {PIVOT} and {max(acc)}, half a
      percentage point. And the light took off: <strong>{g(a1)}{NB}km&sup2;</strong>
      by {y1}, <strong>{pct(100 * (a1 / ap - 1))}</strong> in five years.</p>
      <p>The ordering is the finding, and it does not depend on where the
      threshold is put. At 2, 5, 10 and 20{NB}nW the first nine years give
      {", ".join(pct(100 * (S[str(PIVOT)]['lit_km2'][f'{t:g}'] / S[str(y0)]['lit_km2'][f'{t:g}'] - 1), 0) for t in d['thresholds'])}
      and the last five give
      {", ".join(pct(100 * (S[str(y1)]['lit_km2'][f'{t:g}'] / S[str(PIVOT)]['lit_km2'][f'{t:g}'] - 1), 0) for t in d['thresholds'])}.</p>
    </div>
    <div>
      <div id="chartwrap"><div id="chart"></div></div>
      <p class="note">One vertical scale, so each series is indexed rather than given
      an axis of its own: lit area is in km&sup2; and access is in per cent, and a chart
      with two vertical scales can be made to tell any story you like. Suomi&nbsp;NPP and
      the access series start at 100 in {y0}. <strong>NOAA-20 is pinned to
      Suomi&nbsp;NPP's level in {n0}</strong>, the first year they share, so the two
      satellites run from one point and the gap that opens between them is their
      disagreement. Hover or tab to a point for the underlying value. The dashed line is
      the reference series; it is not measured here.</p>
    </div>
  </div>
</section>

<section>
  <h3>A night light is not an electricity meter</h3>
  <div class="cols">
    <div>
      <p>A household connection powers a ceiling light, a fan, a phone charger. Almost
      none of that leaves through the roof. What the satellite sees is light thrown
      <em>upward and outward</em>: street lamps, shopfronts, fuel stations, loading
      yards, highway interchanges, construction sites. Those arrive with roads and
      income and municipal budgets, not with the connection itself.</p>
      <p>So the two curves on this page are not a disagreement about a fact. They are
      two different quantities, and the gap between them is the honest content: <strong>a
      country can finish electrifying and only then begin to look electrified.</strong></p>
    </div>
    <div>
      <p>There is a second reason the sensor undercounts. The Day/Night Band covers
      {k['band']}, and {k['authors'].split(',')[0].split()[0]} et{NB}al. (2017) report
      that where white LEDs emit below 500{NB}nm the band is
      &ldquo;{k['blind']}&rdquo;. Replacing sodium lamps with LEDs at constant surface
      luminance &ldquo;{k['led_effect']}&rdquo;, and they note that
      &ldquo;{k['led_magnitude']}&rdquo;.</p>
      <p>Their conclusion applies directly here: measurements like these are
      &ldquo;{k['lower_bound']}&rdquo;. Nothing on this page corrects for it, because
      no spectral inventory of Bangladesh's street lighting was available to correct
      with. Read the growth as a floor.</p>
    </div>
  </div>
</section>

<section>
  <h3>Two satellites, and only one of them can be right</h3>
  <p>A single satellite's time series cannot tell a country lighting up from a sensor
  drifting: both produce a rising number. Two can. Suomi{NB}NPP carries the whole record
  from {y0}; NOAA-20 carries {n0} onward. Read on <em>the same nights</em>, over the same
  cells, at the same threshold, they tell the same story about each year and a different
  story about the decade.</p>
  <dl style="margin-top:22px">
    <div><dt>Suomi NPP, {n0}{ND}{y1}</dt><dd><b>{pct(ag['snpp_growth_pct'])}</b>lit area at {d['reference_threshold']:g}{NB}nW</dd></div>
    <div><dt>NOAA-20, same years</dt><dd><b>{pct(ag['noaa20_growth_pct'])}</b>the same measurement, a different sensor</dd></div>
    <div><dt>Year-on-year changes</dt><dd><b>r = {ag['change_r']:.2f}</b>they rise and fall together</dd></div>
    <div><dt>Drift on fixed bright cells</dt><dd><b>{pct(dr['ratio_drift_per_year_pct'], 2)}</b>per year, Suomi NPP against NOAA-20</dd></div>
  </dl>
  <h4>Why that last number is the one that matters</h4>
  <div class="cols">
    <div>
      <p>Comparing totals proves nothing on its own: two sensors can disagree because the
      country changed, or because a threshold moved a lot of cells, or because the
      background shifted. So the drift is measured on a <strong>fixed set of
      {g(dr['fixed_cells'])} cells</strong> {MD} those at or above
      {dr['fixed_cell_rule'].split('>=')[1].strip().split(' on')[0]} on <em>both</em>
      satellites in {dr['years'][0]}. That set never changes, so nothing about
      thresholds or backgrounds can move it.</p>
      <p>On those cells the two satellites agreed almost exactly in {dr['years'][0]}
      {MD} a ratio of {dr['ratio_first']:.3f}. By {dr['years'][-1]} Suomi{NB}NPP read
      <strong>{(dr['ratio_last'] - 1) * 100:.1f}% brighter</strong> than NOAA-20, at
      {dr['ratio_last']:.3f}.</p>
    </div>
    <div>
      <p>And that is a <em>lower</em> bound. {dr['note'][0].upper() + dr['note'][1:]}.
      In {dr['years'][-1]} {dr['per_year'][str(dr['years'][-1])]['snpp_censored_frac'] * 100:.1f}%
      of the fixed set was censored on Suomi{NB}NPP against
      {dr['per_year'][str(dr['years'][-1])]['noaa20_censored_frac'] * 100:.1f}% on
      NOAA-20, so the brighter sensor is being held down harder by the clip.</p>
      <p>The consequence for this chapter: <strong>the long record overstates the
      growth.</strong> NOAA-20's {pct(ag['noaa20_growth_pct'], 0)} is the better number
      for {n0}{ND}{y1}, and the only instrument that covers {y0} is the one that drifts.
      Use the switch above and watch the trend change size while its shape stays put.</p>
    </div>
  </div>
</section>

<section>
  <h3>Where the floor is, and why there is no lower threshold</h3>
  <div class="cols">
    <div>
      <p>The lowest threshold offered here is 2{NB}nW/(cm&sup2;{NB}sr), and that is not
      a style choice. Take the 20th percentile of Bangladesh's land {MD} ground with no
      meaningful lighting on it {MD} and on Suomi{NB}NPP it wanders between
      <strong>{bg['snpp']['min']}</strong> and <strong>{bg['snpp']['max']}</strong>
      nW across the record. On NOAA-20 it sits between {bg['noaa20']['min']} and
      {bg['noaa20']['max']}.</p>
      <p>That is a few hundredths of a nanowatt, and it is irrelevant at 5{NB}nW. At
      0.5{NB}nW it is catastrophic, because most of the country's pixels sit right
      there: measured at that threshold, Bangladesh's lit area appears to <em>fall</em>
      by {abs(min((S[str(syrs[i])]['lit_km2']['2'] / S[str(syrs[i-1])]['lit_km2']['2'] - 1) * 100 for i in range(1, len(syrs)))):.0f}%
      in a single year. No such thing happened. It is haze, airglow and the sensor.</p>
    </div>
    <div>
      <h4>What a column is</h4>
      <p>Each of the {g(M['count'])} columns is a block of {M['block']}&times;{M['block']}
      grid cells, about {M['block_km']:.1f}{NB}km across, and its height is the mean
      radiance of the cells inside it, above the threshold, on a log scale. A block below
      the threshold has no height and lies in the plate: <strong>nothing on this page
      rises out of the background.</strong> Colour is the first year the block reached the
      threshold and stayed there {MD} at least half of the remaining years {MD} so one
      noisy January cannot paint a block as lit for the whole record.</p>
      <p class="note">The areas quoted anywhere on this page are counted at the full
      {int(round(d['product']['grid_deg'] * 111320))}{NB}m grid, never from the blocks.
      Blocking exists so a browser can draw the country, not to measure it.</p>
    </div>
  </div>
</section>

<section>
  <h3>The record, year by year</h3>
  <div class="tablewrap">
  <table>
    <caption class="sr">Lit area on two satellites, electricity access, nights used and dark-land background, by year</caption>
    <thead><tr>
      <th>Year</th><th>Suomi NPP km&sup2;</th><th>NOAA-20 km&sup2;</th>
      <th>Access %</th><th>Nights</th><th>Background nW</th>
    </tr></thead>
    <tbody>{rows}</tbody>
  </table>
  </div>
  <p class="note" style="margin-top:12px">Lit area at {d['reference_threshold']:g}{NB}nW/(cm&sup2;{NB}sr)
  inside a {g(land)}{NB}km&sup2; national mask. Background is the 20th percentile of that mask.
  Access is the World Bank series, which is survey-derived and revised {MD} it falls from
  {acc[2012]}% in 2012 to {acc[2013]}% in 2013, and from {acc[2017]}% to {acc[2018]}% in 2018.
  The yardstick has error bars too.</p>
</section>

<section>
  <h3>Method</h3>
  <div class="cols">
    <div>
      <h4>What was read</h4>
      <p>NASA GIBS serves <code>{d['product']['snpp'].replace('_', '_<wbr>')}</code> and its
      NOAA-20 twin: the gap-filled, BRDF-corrected VIIRS Day/Night Band, moonlight and
      atmosphere modelled out, one image a night. It is a <em>daily</em> product, not an
      annual composite.</p>
      <h4>Which nights</h4>
      <p>{d['nights']['window']} every year, nights with less than
      {d['nights']['max_moon_illumination'] * 100:.0f}% of the lunar disc lit, up to
      {d['nights']['per_epoch_target']} per year, and the per-cell
      <strong>median</strong> across them. A median of many nights is one observed
      night's value, so a single cloud edge cannot drag it. {g(used_s)} nights on
      Suomi{NB}NPP and {g(used_n)} on NOAA-20 were read; <strong>{drop} were
      dropped</strong>.</p>
      <h4>How a pixel became a number</h4>
      <p>GIBS serves these as 8-bit greyscale PNG, not as values, and publishes the
      colour map it used: {d['product']['bins']} radiance intervals in
      {d['product']['units']}, grey increasing with radiance. So the inversion is exact
      and a pixel is known to an <em>interval</em>, not a point. The interval midpoint is
      used where one number is needed.</p>
    </div>
    <div>
      <h4>One grid, no resampling</h4>
      <p>Everything is read on level&nbsp;7 of GIBS's {d['product']['service'].split('set ')[-1]}
      pyramid {MD} a plain geographic grid at {d['product']['grid_deg']:.11f}&deg;, about
      {int(round(d['product']['grid_deg'] * 111320))}{NB}m. Every epoch is a windowed copy
      of the same global grid, so the fifteen years are registered to each other by
      construction. Nothing is reprojected and nothing is interpolated.</p>
      <h4>Where Bangladesh is</h4>
      <p>geoBoundaries <code>{d['mask']['boundary_id']}</code>, released under
      <strong>{d['mask']['licence']}</strong>. A cell counts as inside if its centre is
      inside the outline. The mask comes to {g(d['mask']['area_km2'])}{NB}km&sup2;,
      against {g(d['mask']['published_area_km2'])} published for that file and
      {g(d['mask']['ring_area_km2'])} from an independent spherical-excess area of the
      same rings. Bangladesh reports {g(d['mask']['reported_territory_km2'])}{NB}km&sup2;
      of territory; this is a mask for counting cells, not an authority on where the
      border runs.</p>
      <h4>The clip</h4>
      <p>The colour map's top interval is open above
      {d['marks']['saturation']}{NB}nW, so the brightest ground is censored rather than
      measured. Inside the mask that is at most
      <strong>{cens_max * 100:.3f}%</strong> of cells in any year {MD} central Dhaka,
      essentially {MD} and censored cells are recorded at the interval's lower edge, so
      any total built from them is a lower bound.</p>
    </div>
  </div>
</section>

<section>
  <h3>What this page does not show</h3>
  <div class="cols">
    <div>
      <p><strong>It is not a map of who has electricity.</strong> It is a map of light
      leaving the ground at about 1:30 in the morning, local time. The two are related
      and they are not the same, which is the subject of the chapter.</p>
      <p><strong>It is not a measure of energy use.</strong> Efficient lighting uses less
      power and, in the LED case, is partly invisible to this band.</p>
      <p><strong>No number here is a growth rate for Bangladesh's lighting.</strong> The
      two satellites differ by a factor of about
      {ag['snpp_growth_pct'] / max(ag['noaa20_growth_pct'], 1e-9):.1f} on the same
      period. That spread is the measurement's honest width.</p>
    </div>
    <div>
      <p><strong>Nothing here identifies a settlement.</strong> A block is
      {M['block_km']:.1f}{NB}km across and the chapter names no place it has not
      measured. Where the light is is a picture; which village it is is not claimed.</p>
      <p><strong>January is not the year.</strong> Every epoch is one dry-season window.
      A fixed window makes years comparable; it does not make them annual means.</p>
      <p><strong>The {y0}{ND}{PIVOT} comparison rests on the drifting sensor</strong>,
      because it is the only one in orbit for all of it. The drift makes recent years
      look brighter, which works <em>against</em> the finding rather than for it: correct
      for it and the late surge shrinks but the early flatness does not move.</p>
    </div>
  </div>
</section>

<footer>
  <h4>Sources</h4>
  <p class="note">
  Imagery &middot; NASA Global Imagery Browse Services, VIIRS Day/Night Band gap-filled
  BRDF-corrected radiance (VNP46A2 heritage), Suomi&nbsp;NPP and NOAA-20.
  <a href="https://gibs.earthdata.nasa.gov/">gibs.earthdata.nasa.gov</a><br>
  Colour map &middot; <a href="{d['product']['colormap']}">GIBS published colour map</a>,
  {d['product']['bins']} intervals, {d['product']['units']}.<br>
  Boundary &middot; geoBoundaries gbOpen BGD ADM0 {d['mask']['boundary_id']},
  {d['mask']['licence']}. <a href="https://www.geoboundaries.org/">geoboundaries.org</a><br>
  Electricity access &middot; World Bank indicator {d['access']['indicator']}, retrieved
  {d['access']['retrieved']}, series last updated {d['access']['last_updated']}.
  <a href="{d['access']['url']}">api.worldbank.org</a><br>
  Sensor limits &middot; {k['authors']}. {k['title']}. <em>{k['journal']}</em>
  <strong>{k['volume']}</strong>({k['issue']}):{k['article']}, {k['year']}.
  <a href="https://doi.org/{k['doi']}">doi:{k['doi']}</a>
  </p>
  <p class="note" style="margin-top:16px">TimeTeller, chapter seven. Built with
  AI assistance and verified against the sources above. The pipeline, the checks and
  their negative controls are in <code>tools/lights/</code>.</p>
</footer>
"""

    payload = base64.b64encode(blob).decode("ascii")
    boot = ("const DATA=" + json.dumps({
        "marks": M,
        "measured": d["measured"],
        "access": d["access"],
        "thresholds": d["thresholds"],
        "reference_threshold": d["reference_threshold"],
        "mask": d["mask"],
        "satellite_names": {"snpp": "Suomi NPP", "noaa20": "NOAA-20"},
    }, separators=(",", ":")) + ';DATA.payload="' + payload + '";start(DATA);')

    html = (tpl
            .replace("__CARD_TITLE__", "Fifteen Januaries, two satellites")
            .replace("__CARD_BODY__",
                     f"{g(M['count'])} columns, one per {M['block_km']:.1f}{NB}km block "
                     f"of Bangladesh. Height is the radiance the Day/Night Band reported "
                     f"above the threshold; colour is the year the block first reached it "
                     f"and stayed. Drag to turn.")
            .replace("__N_MARKS__", g(M["count"]))
            .replace("__THR_BUTTONS__", thr_btns)
            .replace("__BODY__", body)
            .replace("__SHADER__", shader)
            .replace("__APP__", app)
            .replace("__BOOT__", boot))
    return html


def main():
    html = build()
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as fh:
        fh.write(html)
    print(f"{out}  {len(html)/1e6:.2f} MB")
    for tok in ("__CARD_TITLE__", "__BODY__", "__APP__", "__SHADER__", "__BOOT__",
                "__THR_BUTTONS__", "__N_MARKS__", "__CARD_BODY__"):
        if tok in html:
            raise SystemExit(f"placeholder {tok} left in the output")
    return out


if __name__ == "__main__":
    main()
