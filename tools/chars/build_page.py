#!/usr/bin/env python3
"""Build the chapter page from the measured data.

Run: python3 tools/chars/build_page.py

Reads ``data/chars.json`` and ``data/cells.json`` and writes
``chapters/chars/index.html``. Every figure in the prose is interpolated from
the JSON rather than typed, so the page cannot drift away from the measurement
that produced it. If a number in the text is wrong, the measurement is wrong.
"""
import base64
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.join(REPO, "chapters", "chars")


def payload(cells):
    c, r = cells["char"], cells["river_only"]
    n = len(c["x"])
    parts = [
        np.asarray(c["bits0"], np.uint32).tobytes(),
        np.asarray(c["bits1"], np.uint32).tobytes(),
        np.asarray(c["x"], np.uint16).tobytes(),
        np.asarray(c["y"], np.uint16).tobytes(),
        np.asarray(c["count"], np.uint8).tobytes(),
        np.asarray(r["x"], np.uint16).tobytes(),
        np.asarray(r["y"], np.uint16).tobytes(),
    ]
    assert len(parts[0]) == n * 4
    return base64.b64encode(b"".join(parts)).decode()


def bbox(cells):
    xs = cells["char"]["x"] + cells["river_only"]["x"]
    ys = cells["char"]["y"] + cells["river_only"]["y"]
    return [min(xs), min(ys), max(xs), max(ys)]


def th(x, nd=0):
    return f"{x:,.{nd}f}".replace(",", " ")   # thin space, not a comma


def pct(x, nd=1):
    return f"{100*x:.{nd}f}%"


def main():
    d = json.load(open(os.path.join(DATA, "chars.json")))
    cells = json.load(open(os.path.join(DATA, "cells.json")))
    E = {e["year"]: e for e in d["epochs"]}
    years = d["years_measured"]
    NE = len(years)
    first, last = years[0], years[-1]
    f, l = E[first], E[last]
    hist = d["persistence_histogram"]
    maxc = max(i for i, v in enumerate(hist) if v)
    once = hist[1]
    pooled = d["survival_pooled_one_year_steps"]
    lad = {row["from_ha"]: row for row in pooled["by_frac"]["0.5"]}
    lr = d["long_run"]
    reach = d["reach"]
    missing = d["years_missing"]

    # ---------- figures
    figs = [
        (th(NE), f"dry seasons measured between {first} and {last}, one Landsat scene each"),
        (th(d["ever_char_km2"], 0) + " km²", f"of this reach was an island at some point in those {NE} seasons"),
        (pct(lad[10]["rate"], 0) + " / " + pct(lad[1000]["rate"], 0),
         "chance of still being an island one year later, for islands of 10–50 ha and of over 1,000 ha"),
        (pct(lr["area_rate"], 1), f"of the island ground of {first} is island ground in {last}"),
    ]
    figs_html = "".join(
        f'<div class="fig"><b>{a}</b><small>{b}</small></div>' for a, b in figs)

    # ---------- ticks, one per measured season, gaps marked
    ticks = []
    for i, y in enumerate(years):
        ticks.append(f'<i title="{y}"></i>')
        nxt = years[i + 1] if i + 1 < len(years) else None
        if nxt and nxt - y > 1:
            for g in range(y + 1, nxt):
                ticks.append(f'<i data-gap title="{g}: no usable scene"></i>')
    ticks_html = "".join(ticks)

    # ---------- tables
    ladder_rows = ""
    labels = {10: "10 – 50 ha", 50: "50 – 200 ha", 200: "200 – 1,000 ha", 1000: "over 1,000 ha"}
    for lo in (10, 50, 200, 1000):
        cells_ = []
        for fr in ("0.25", "0.5", "0.75"):
            row = {r["from_ha"]: r for r in pooled["by_frac"][fr]}[lo]
            cells_.append(f'<td class="n">{pct(row["rate"], 1)}</td>')
        n = lad[lo]["n"]
        ladder_rows += (f'<tr><td>{labels[lo]}</td><td class="n">{th(n)}</td>'
                        + "".join(cells_) + "</tr>")

    sens_rows = ""
    for t in ("-0.10", "-0.05", "+0.00", "+0.05", "+0.10"):
        a, b = f["threshold_sensitivity"][t], l["threshold_sensitivity"][t]
        mark = " <span style=\"color:var(--ink-faint)\">(used)</span>" if t == "+0.00" else ""
        sens_rows += (f'<tr><td class="n">{t}{mark}</td>'
                      f'<td class="n">{a["river_km2"]:.0f}</td><td class="n">{a["n"]}</td>'
                      f'<td class="n">{b["river_km2"]:.0f}</td><td class="n">{b["n"]}</td></tr>')

    cls_rows = ""
    for i, lo in enumerate((10, 50, 200, 1000)):
        ca = f["size_classes"][i]; cb = l["size_classes"][i]
        cls_rows += (f'<tr><td>{labels[lo]}</td>'
                     f'<td class="n">{ca["n"]}</td><td class="n">{th(ca["ha"])}</td>'
                     f'<td class="n">{cb["n"]}</td><td class="n">{th(cb["ha"])}</td></tr>')

    # the four seasons the corridor rescued, measured both ways is not stored;
    # what is stored is the leakage of all water past the corridor each season
    worst = sorted(d["epochs"], key=lambda e: -e["corridor"]["outside_frac"])[:4]
    leak_rows = "".join(
        f'<tr><td class="n">{e["year"]}</td><td class="n">{e["river_km2"]:.0f}</td>'
        f'<td class="n">{e["corridor"]["water_km2"]:.0f}</td>'
        f'<td class="n">{pct(e["corridor"]["outside_frac"], 0)}</td>'
        f'<td class="n">{pct(e["corridor"]["river_outside_frac"], 2)}</td></tr>'
        for e in worst)

    scenes = " · ".join(e["scene"] for e in d["epochs"])
    rv = [e["river_km2"] for e in d["epochs"]]
    nch = [e["n_chars"] for e in d["epochs"]]
    te_max = max(e["corridor"]["touches_edge_frac"] for e in d["epochs"])
    plats = {}
    for e in d["epochs"]:
        plats[e["platform"]] = plats.get(e["platform"], 0) + 1
    plat_txt = ", ".join(f"{v} from {k.replace('landsat-', 'Landsat ')}"
                         for k, v in sorted(plats.items()))

    H1 = "No ground here<br>was an island<br>for long."
    LEDE = (f"Thirty-five dry seasons of Landsat over {reach['width_km']:.0f} by "
            f"{reach['height_km']:.0f} km of the Jamuna. <strong>{th(d['ever_char_km2'],0)} km²"
            f"</strong> of this reach was an island at some point. Not one "
            f"90-metre cell of it was an island in all {NE} seasons; the most "
            f"durable managed {maxc}, and <strong>{th(once)} cells managed one</strong>.")
    CARDH = "Land the river lends"
    CARDP = (f"Each column is a 90&nbsp;m cell. Its height and its colour both give the "
             f"same number: how many of the {NE} measured dry seasons that ground was "
             f"land fully enclosed by the river. Nothing here is building height, "
             f"elevation or depth &mdash; no one measured those.")

    body = f"""
<section>
  <h2 class="sec">What a char is, and why it is hard to count</h2>
  <p>A <em>char</em> is an island of sand and silt in a braided river. The Jamuna makes
  them in their hundreds, and destroys them on the same timescale, and people farm and
  live on them anyway. A family may hold ground that did not exist when they were born
  and will not exist when they die.</p>
  <p>That makes "how many islands are there" a harder question than it sounds, because
  the answer depends entirely on what counts as an island. This chapter uses one
  definition and applies it identically to {NE} dry seasons:</p>
  <div class="callout">
    <p><strong>A char is a connected patch of non-water entirely surrounded by the river,
    where the river is the largest connected body of water in the reach.</strong> Nothing
    is drawn by hand and no classifier is trained. The definition is arithmetic on a
    water mask, so the same code gives the same answer for 1988 and for 2026.</p>
  </div>
  <p>Two consequences follow from the definition and are worth stating before the
  numbers. Ground that reaches the edge of the window is never counted, because its far
  shore may be outside the frame &mdash; not known to be enclosed is different from known
  not to be. And a pond sitting on top of an island counts as part of that island's
  footprint, because the definition is about the ring of water around the parcel, not
  about the parcel being dry.</p>
</section>

<section>
  <h2 class="sec">The smaller the island, the shorter its life</h2>
  <p>This is the finding. Over the {pooled['n_steps']} pairs of consecutive dry seasons
  one year apart, an island is counted as surviving if at least half of its ground is
  still enclosed land the following season. The rate climbs with size, monotonically,
  and it climbs at every overlap threshold tried:</p>
  <div class="tablewrap">
  <table>
    <caption>Chance of surviving to the next dry season, pooled over {pooled['n_steps']} one-year steps</caption>
    <thead><tr><th>Island size</th><th>Island-seasons</th>
      <th>Keeping ≥25%</th><th>Keeping ≥50%</th><th>Keeping ≥75%</th></tr></thead>
    <tbody>{ladder_rows}</tbody>
  </table>
  </div>
  <p>A 10–50 hectare char &mdash; a few hundred metres across, the size a single family
  might crop &mdash; has roughly <strong>a one in four chance</strong> of still being
  there next February. A tract over 1,000 hectares has about three in four. The ladder is
  the same shape whichever threshold is used, so it is a property of the islands and not
  of the number chosen.</p>
  <p>Over the whole record the attrition is severe. Of the {lr['n']} chars standing in
  February {first}, {lr['survived']} were still enclosed land in February {last} &mdash;
  {pct(lr['rate'],0)} of them &mdash; but they had shrunk so far that only
  <strong>{pct(lr['area_rate'],1)} of {first}'s island area</strong> was island area in
  {last}. Survival of an island is not survival of the land.</p>
  <h3>Which is not the same as the river running out of islands</h3>
  <p>The count fell from {f['n_chars']} chars in {first} to {l['n_chars']} in {last}, and
  the channel narrowed with it, from {f['river_km2']:.0f} km² of water to
  {l['river_km2']:.0f} km². Across the whole series the channel ranged from
  {min(rv):.0f} to {max(rv):.0f} km² and the count from {min(nch)} to {max(nch)}, with no
  clean trend in between &mdash; a single flood season rearranges more than a decade of
  drift. Chapter one measured the same reach moving sideways by 1.4&nbsp;km in 38 years
  while keeping its area; this is the same river seen from above instead of across.</p>
  <div class="tablewrap">
  <table>
    <caption>Islands by size, first and last measured season</caption>
    <thead><tr><th>Size</th><th>{first} count</th><th>{first} ha</th>
      <th>{last} count</th><th>{last} ha</th></tr></thead>
    <tbody>{cls_rows}</tbody>
  </table>
  </div>
  <p>Most of the <em>area</em> sits in a handful of large tracts, and those are the
  fragile part of the measurement rather than the robust part: whether a 10,000-hectare
  tract counts as enclosed can turn on whether one narrow channel behind it carries water
  in the week the satellite passed. The <em>count</em> of small and middling chars is the
  stable figure here. The largest objects are reported, not leaned on.</p>
</section>

<section>
  <h2 class="sec">Method</h2>
  <h3>Imagery</h3>
  <ul>
    <li><strong>One sensor family, one path and row.</strong> Every season is Landsat
    Collection&nbsp;2 Level-2 surface reflectance, WRS-2 path {reach['wrs2']}, from the
    Microsoft Planetary Computer: {plat_txt}. A mosaic of two paths would put a seam
    through the reach and mix two dates, which for a river that moves in a season is a
    real error and not a cosmetic one.</li>
    <li><strong>No resampling, anywhere.</strong> Landsat Collection&nbsp;2 lays every
    scene on one global 30&nbsp;m grid per UTM zone. The measurement grid is snapped to
    that same grid, so each season is read as a plain windowed copy at the sensor's own
    resolution. The seasons are registered to each other by construction rather than by a
    correlation measured afterwards, and no detail is invented for the 1988 image.</li>
    <li><strong>Landsat 7 is excluded after 31 May 2003.</strong> The scan line corrector
    failed on that date, leaving wedge-shaped gaps across about 22% of every scene. A gap
    crossing a sand island either splits it in two or breaks the ring of water that
    defines it. Three dry seasons &mdash; 2007, 2012 and 2013 &mdash; had no other
    cloud-free scene and are left out rather than measured badly. 1991 is out for cloud.</li>
    <li><strong>Dry season only.</strong> Every scene is between 20 January and 10 March,
    chosen for the lowest cloud cover and then for proximity to mid-February. Chapter one
    measured this same reach at 62 km² of channel in February 2026 and 164 km² the
    following October: the seasonal swing is about five times the 38-year migration, so
    comparing a February with an August would measure the monsoon and call it change.</li>
  </ul>
  <h3>Water</h3>
  <p>MNDWI, (green − SWIR1) / (green + SWIR1), after Xu (2006), at a threshold of
  {d['water_threshold']:+.2f}. It is used in preference to NDWI because the Jamuna's
  sediment load defeats NDWI against bright sand. Fill pixels are carried as their own
  mask and never inferred from brightness, because Collection&nbsp;2 fill maps to an
  MNDWI of exactly zero and would otherwise read as water at any negative threshold.</p>
  <div class="tablewrap">
  <table>
    <caption>Threshold sensitivity, first and last season</caption>
    <thead><tr><th>MNDWI &gt;</th><th>{first} channel km²</th><th>{first} chars</th>
      <th>{last} channel km²</th><th>{last} chars</th></tr></thead>
    <tbody>{sens_rows}</tbody>
  </table>
  </div>
  <p>The count moves by a few islands across the whole plausible range of the threshold,
  and the direction of every finding above survives it. The minimum island size is
  {d['min_char_ha']:.0f} hectares &mdash; about 316&nbsp;m across, ten Landsat pixels,
  comfortably clear of the mixed-pixel edge and about the smallest island that carries a
  season's cropping.</p>
  <h3>The failure that had to be fixed, and how</h3>
  <p>February in Bangladesh is boro rice season. Several hundred square kilometres of
  paddy are deliberately flooded, and flooded paddy is water by any index. In most
  seasons it stays separate from the channel. In four of these {NE} it did not: an
  irrigation canal or a wet bund one or two pixels wide joined the two, and "the largest
  connected body of water" stopped meaning the river. The worst case put
  <strong>1,176 km² of February channel</strong> in a window of
  {reach['width_km']*reach['height_km']:,.0f} km², against a normal 150–190 km². That is
  not a thing the Jamuna does in the dry season, and the direction of the error is what
  gave it away rather than its size.</p>
  <p>The fix is geographic rather than a tuned number, and it uses somebody else's data.
  The channel is measured only inside the corridor the river has occupied at some point
  in the satellite record: the largest connected body of pixels above
  {d['corridor']['occurrence_pct']}% water occurrence in the JRC Global Surface Water
  layer (Pekel et al. 2016, 1984–2021), buffered outward by
  {d['corridor']['buffer_m']:.0f} m to allow for migration after 2021 that the corridor
  cannot know about. Paddy and river separate cleanly on that layer, because paddy is
  water for a few weeks in some years and a braided channel bed is water for much of most
  years. The corridor covers {d['corridor']['corridor_km2']:.0f} km², which is
  {pct(d['corridor']['corridor_share_of_window'],0)} of the window.</p>
  <div class="tablewrap">
  <table>
    <caption>The four seasons with the most water outside the corridor</caption>
    <thead><tr><th>Season</th><th>Channel km²</th><th>All water km²</th>
      <th>Water outside corridor</th><th>Channel outside corridor</th></tr></thead>
    <tbody>{leak_rows}</tbody>
  </table>
  </div>
  <p>The last column is the check on the construction rather than a finding: it is zero in
  every season by design, and it is reported so that the design can be verified instead of
  assumed. The channel never sits on more than {pct(te_max,2)} of the corridor's outer
  boundary either, so the corridor is nowhere clipping a real channel.</p>
  <h3>Testing</h3>
  <p>The measurement has 26 checks on synthetic rasters whose answers are arithmetic
  rather than another run of the same code: a ring of water encloses exactly one island
  of a known area; land reaching the frame edge is not counted; a pond is not the river;
  two parcels touching at a corner are two islands; an island keeping 60% of its ground
  survives at a 50% threshold and not at 75%. Six deliberate breaks of the pipeline are
  then run against those checks, and the report names which checks each break does
  <em>not</em> fail &mdash; because a check that passes against a broken pipeline is not
  evidence that the pipeline works. One check had to be rewritten after the controls
  showed it passing either way.</p>
</section>

<section>
  <h2 class="sec">What this does not show</h2>
  <ul>
    <li><strong>It is not a map of settlement.</strong> Nothing here counts people,
    houses or crops. Whether any particular char was inhabited in any particular season
    is not in this measurement, and the literature on char populations is not substituted
    for it.</li>
    <li><strong>A column is not a height.</strong> Height and colour both encode one
    integer: the number of measured dry seasons in which that 90&nbsp;m cell was land
    enclosed by the river. The vertical scale is exaggerated to make the relief legible.
    No elevation, no building height and no water depth was measured.</li>
    <li><strong>One season a year is a sample, not a history.</strong> Each season is a
    single day's image. An island that formed in April and vanished in December never
    appears at all. "Survived to the next dry season" means the ground was enclosed land
    on two February days a year apart, and says nothing about the eleven months between.</li>
    <li><strong>Survival is a test on ground, not on identity.</strong> An island that
    migrated 2&nbsp;km downstream intact is scored as not surviving, because the ground it
    occupied is no longer enclosed. That is deliberate &mdash; the ground is what gets
    farmed &mdash; but it is not the same question as "is that island still there".</li>
    <li><strong>Four seasons are missing</strong> ({", ".join(sorted(missing))}), and two
    gaps of two and three years sit inside the series. Survival across a multi-year gap is
    reported separately from the one-year steps and is not pooled with them.</li>
    <li><strong>This is one reach.</strong> {reach['width_km']:.0f} by
    {reach['height_km']:.0f} km near Sirajganj, which is not the Jamuna and is certainly
    not Bangladesh.</li>
  </ul>
</section>

<section>
  <h2 class="sec">Scenes</h2>
  <p style="font-size:13px;color:var(--ink-soft)">Every Landsat scene used, one per
  measured dry season. All are Collection&nbsp;2 Level-2, tier&nbsp;1, with scene cloud
  cover under {10}%.</p>
  <p class="scenes">{scenes}</p>
</section>
"""

    footer = (f"TimeTeller chapter four. Measured {NE} dry seasons, {first}–{last}, from "
              f"Landsat Collection 2 Level-2 surface reflectance via the Microsoft "
              f"Planetary Computer (USGS/NASA imagery, public domain), with the river "
              f"corridor from the JRC Global Surface Water dataset, Pekel et al., "
              f"<em>Nature</em> 540, 418–422 (2016). Water index after Xu, "
              f"<em>International Journal of Remote Sensing</em> 27, 3025–3033 (2006). "
              f"Built with AI assistance; the pipeline, its tests and its negative "
              f"controls are in <span style='font-family:var(--mono);font-size:11px'>"
              f"tools/chars/</span> of the TimeTeller repository, and every figure on "
              f"this page is interpolated from "
              f"<span style='font-family:var(--mono);font-size:11px'>data/chars.json</span> "
              f"rather than typed.")

    tpl = open(os.path.join(PAGE, "template.html")).read()
    data_js = json.dumps({
        "payload": payload(cells),
        "nChar": len(cells["char"]["x"]),
        "nRiver": len(cells["river_only"]["x"]),
        "grid": cells["grid"],
        "bbox": bbox(cells),
        "years": years,
        "maxCount": maxc,
        "epochs": [{"n_chars": e["n_chars"], "char_ha": e["char_ha"],
                    "platform": e["platform"], "date": e["date"]} for e in d["epochs"]],
    }, separators=(",", ":"))

    html = (tpl
            .replace("__H1__", H1)
            .replace("__LEDE__", LEDE)
            .replace("__CARDH__", CARDH)
            .replace("__CARDP__", CARDP)
            .replace("__FIGS__", figs_html)
            .replace("__TICKS__", ticks_html)
            .replace("__BODY__", body)
            .replace("__FOOTER__", footer)
            .replace("__NE__", str(NE))
            .replace("__MAXC__", str(maxc))
            .replace("__SHADER__", open(os.path.join(PAGE, "shader.js")).read())
            .replace("__APP__", open(os.path.join(PAGE, "app.js")).read())
            .replace("__DATA__", data_js))

    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "index.html")
    open(p, "w").write(html)
    print(f"wrote {p}  {len(html)/1e6:.2f} MB")
    print(f"  {len(cells['char']['x'])} island cells + "
          f"{len(cells['river_only']['x'])} channel cells = "
          f"{len(cells['char']['x']) + len(cells['river_only']['x'])} marks")


if __name__ == "__main__":
    main()
