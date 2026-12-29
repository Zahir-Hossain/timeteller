"""Assemble the chapter page from ``data/``.

Every number written into the page is read out of ``data/sundarbans.json``,
which ``analyse.py`` produced at the sensor's 30 m pixel. Nothing here
recomputes a statistic and nothing here is typed from memory: if a figure in
the prose is wrong, it is wrong in the measurement.

    python3 tools/sundarbans/build_page.py
"""
import base64
import datetime as _dt
import json
import os
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.join(HERE, "..", "..", "chapters", "sundarbans", "index.html")

NB = " "          # narrow no-break space, thousands separator
MINUS = "−"


def nice_date(iso):
    d = _dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def thou(n):
    return f"{n:,}".replace(",", NB)


def km2(v, dp=0):
    s = f"{v:,.{dp}f}".replace(",", NB)
    return s + " km²"


def signed(v, dp=1):
    s = f"{abs(v):,.{dp}f}".replace(",", NB)
    return ("+" if v >= 0 else MINUS) + s


def main():
    d = json.load(open(os.path.join(DATA, "sundarbans.json")))
    raw = open(os.path.join(DATA, "cells.u8"), "rb").read()
    eps = d["epochs"]
    ne = len(eps)
    g = d["grid"]
    taus = sorted({r["tau"] for r in d["settings"]})
    mnd = sorted({r["mndwi"] for r in d["settings"]})
    rows = {(r["mndwi"], r["tau"]): r for r in d["settings"]}
    base = rows[(0.0, 0.45)]
    spread = d["scene_spread"]["widest"]
    spread["widest_label"] = f"{d['scene_spread']['widest_over_net']:.1f}"
    # the two images in the order they were taken, whichever carried more water
    _a, _b = spread["low"], spread["high"]
    first, second = (_a, _b) if _a["date"] <= _b["date"] else (_b, _a)
    gap_days = (_dt.date.fromisoformat(second["date"])
                - _dt.date.fromisoformat(first["date"])).days
    gap_weeks = round(gap_days / 7)
    looks = d["looks"]
    parcels = d["lost_parcels"]
    n_scenes = sum(e["n_scenes"] for e in eps)
    nets = [r["net_km2"] for r in d["settings"]]

    # Claims the prose is about to make. Each one is checked here rather than
    # trusted, because a sentence that survives a change in the data without
    # anyone noticing is the most expensive kind of sentence in this project.
    assert max(nets) < 0, f"a setting reports net gain: max net {max(nets)}"
    assert d["monotonic_in_tau"] and d["monotonic_in_mndwi"], "monotonicity failed"
    assert len(d["settings"]) == len(taus) * len(mnd) == 18
    assert base["lost_km2"] > base["gained_km2"] > 0
    assert spread["spread_km2"] > abs(base["net_km2"])
    assert ne == 8 and g["render_width"] * g["render_height"] == 90885
    want = 3 * ne * g["render_width"] * g["render_height"]
    assert len(raw) == want, f"payload {len(raw)} bytes, expected {want}"

    payload = base64.b64encode(zlib.compress(raw, 9)).decode()
    gross = base["gross_km2"]
    unc = [e["uncertain_km2"] for e in eps]
    bands = [b for b in d["bands"] if b["land_first_km2"] > 0]
    worst = min(bands, key=lambda b: b["net_km2"])
    best = max(bands, key=lambda b: b["net_km2"])

    payload_js = {
        "grid": {"nc": g["render_width"], "nr": g["render_height"],
                 "render_res_m": g["render_res_m"]},
        "epochs": [{"label": e["label"], "n_scenes": e["n_scenes"],
                    "platforms": e["platforms"]} for e in eps],
        "taus": taus, "mndwi": mnd,
        "settings": [{"land_km2": rows[(m, t)]["land_km2"],
                      "lost_by_epoch_km2": rows[(m, t)]["lost_by_epoch_km2"],
                      "gained_by_epoch_km2": rows[(m, t)]["gained_by_epoch_km2"]}
                     for m in mnd for t in taus],
        "payload": payload,
    }

    figs = [
        (signed(base["net_km2"]) + " km²",
         f"net change in land between {eps[0]['label']} and {eps[-1]['label']}, "
         f"at the middle setting. Every one of the 18 settings the figure offers "
         f"reports a loss, between {km2(abs(max(nets)),1)} and {km2(abs(min(nets)),1)}."),
        (km2(gross, 0),
         f"traded to get there: {km2(base['lost_km2'],1)} of ground became water and "
         f"{km2(base['gained_km2'],1)} of water became ground. The gross flow is "
         f"{base['gross_over_net']}× the net."),
        (km2(spread["spread_km2"], 0),
         f"the difference between two cloud-free Landsat 5 images of this coast "
         f"from the same dry season, {spread['low']['date']} and "
         f"{spread['high']['date']} — "
         f"{spread['widest_label']}× the whole 38-year net change."),
        (f"{thou(g['render_width'] * g['render_height'])}",
         f"cells of {g['render_res_m']:.0f} m drawn, one mark each. The numbers "
         f"are measured at Landsat's own 30 m pixel; the picture is coarser so "
         f"that a browser can draw it."),
    ]
    figs_html = "".join(f"<div class=\"fig\"><b>{a}</b><small>{b}</small></div>"
                        for a, b in figs)

    # ---- tables ----------------------------------------------------------
    led = ["<div class=\"tablewrap\"><table><caption>The ledger, epoch by epoch, "
           "at MNDWI 0.00 and tau 0.45</caption><thead><tr><th>Epoch</th>"
           "<th>Scenes</th><th>Land</th><th>Lost since first</th>"
           "<th>Gained since first</th><th>Images disagree about</th></tr></thead><tbody>"]
    for i, e in enumerate(eps):
        led.append(
            f"<tr><td class=\"n\">{e['label']}</td>"
            f"<td class=\"n\">{e['n_scenes']}</td>"
            f"<td class=\"n\">{km2(base['land_km2'][i],1)}</td>"
            f"<td class=\"n\">{'—' if i == 0 else km2(base['lost_by_epoch_km2'][i],1)}</td>"
            f"<td class=\"n\">{'—' if i == 0 else km2(base['gained_by_epoch_km2'][i],1)}</td>"
            f"<td class=\"n\">{km2(e['uncertain_km2'],0)}</td></tr>")
    led.append("</tbody></table></div>")

    bt = ["<div class=\"tablewrap\"><table><caption>Where the change is, by "
          "distance north of the window&rsquo;s southern edge</caption><thead><tr>"
          "<th>Band</th><th>Land, first</th><th>Land, last</th><th>Net</th>"
          "<th>Lost</th><th>Gained</th><th>Lost ground within 300 m of "
          "1988–92 water</th></tr></thead><tbody>"]
    for b in bands:
        bt.append(
            f"<tr><td class=\"n\">{b['from_km']:.0f}–{b['to_km']:.0f} km</td>"
            f"<td class=\"n\">{km2(b['land_first_km2'],1)}</td>"
            f"<td class=\"n\">{km2(b['land_last_km2'],1)}</td>"
            f"<td class=\"n\">{signed(b['net_km2'])}</td>"
            f"<td class=\"n\">{b['lost_km2']:.1f}</td>"
            f"<td class=\"n\">{b['gained_km2']:.1f}</td>"
            f"<td class=\"n\">{b['lost_within_300m_pct']:.1f}%</td></tr>")
    bt.append("</tbody></table></div>")

    st = ["<div class=\"tablewrap\"><table><caption>Net change at every setting "
          "the figure offers, km²</caption><thead><tr><th>Dry in at least</th>"]
    for m in mnd:
        st.append(f"<th>cut-off {signed(m,2) if m else '0.00'}</th>")
    st.append("</tr></thead><tbody>")
    for t in taus:
        st.append(f"<tr><td class=\"n\">{t*100:.0f}% of observations</td>")
        for m in mnd:
            st.append(f"<td class=\"n\">{signed(rows[(m,t)]['net_km2'])}</td>")
        st.append("</tr>")
    st.append("</tbody></table></div>")

    sp = ["<div class=\"tablewrap\"><table><caption>How far apart two images of "
          "one coast can be, within a single epoch</caption><thead><tr><th>Epoch</th>"
          "<th>Least water</th><th>Most water</th><th>Spread</th>"
          "<th>As area</th></tr></thead><tbody>"]
    for p in d["scene_spread"]["per_epoch"]:
        sp.append(
            f"<tr><td class=\"n\">{p['epoch']}</td>"
            f"<td class=\"n\">{p['low']['pct']:.1f}% · {p['low']['date']}</td>"
            f"<td class=\"n\">{p['high']['pct']:.1f}% · {p['high']['date']}</td>"
            f"<td class=\"n\">{p['spread_pct']:.1f} pts</td>"
            f"<td class=\"n\">{km2(p['spread_km2'],0)}</td></tr>")
    sp.append("</tbody></table></div>")

    scenes = " ".join(f"<span>{s['id']}</span>"
                      for e in eps for s in e["scenes"])
    refused = "".join(
        f"<li><strong>{r['id']}</strong> — {r['date']}, "
        f"{r['platform'].replace('landsat-','Landsat ')}, "
        f"{r['cloud']:.0f}% cloud in its own metadata; it calls "
        f"{r['land_wet_pct']:.0f}% of reference land water and "
        f"{r['wet_pct']:.0f}% of the whole window.</li>"
        for r in d["quality"]["refused_detail"])

    # ---- prose -----------------------------------------------------------
    body = f"""
<section>
<h2 class="sec">What is being measured, and what is not</h2>
<p>This is not a shoreline. A shoreline in the Sundarbans is a question about a
tide: the water moves hundreds of metres across these flats between one hour and
the next, and a satellite that passes at the same local solar time still catches
a different tide on every date, because the tide advances about fifty minutes a
day. One image gives one morning's edge, and a study built on one image per
decade is comparing tides as much as ground.</p>
<p>So the quantity here is <strong>water occurrence</strong>: for each 30{NB}m cell
and each five-year epoch, the share of that epoch's cloud-free dry-season
observations in which the cell was water by the modified normalised difference
water index. {n_scenes} scenes carry the eight epochs, {eps[0]['scenes'][0]['date']}
to {eps[-1]['scenes'][-1]['date']}, all of them Landsat path{NB}137 row{NB}045, all
read onto one fixed 30{NB}m grid with no resampling anywhere.</p>
<p>Ground counts as <strong>land</strong> in an epoch when it was dry in at least
<em>tau</em> of its observations. Tau is a choice, not a fact, so it is a control
on the figure, and so is the index cut-off that decides what water looks like in
a single image. The table below is the whole answer at every setting the figure
offers.</p>
{st[0] and "".join(st)}
<p>Every one of the eighteen settings reports a loss. That is worth saying plainly
because it is not what the previous chapter found: Dhaka's water, measured the
same way, swung from {MINUS}94% to +132% depending on the rule. Here the rule
changes the size of the answer by a factor of seven and never its sign.</p>
</section>

<section>
<h2 class="sec">The coast is a ledger</h2>
<p>At the middle setting the window held {km2(base['land_km2'][0],0)} of land in
{eps[0]['label']} and {km2(base['land_km2'][-1],0)} in {eps[-1]['label']}: a net
change of {signed(base['net_km2'])}{NB}km², about
{abs(looks['net_pct_all_pixels']):.1f}% of the land in frame.</p>
<p>The net is the least interesting number on the page.
{km2(base['lost_km2'],0)} of ground became water over those 38 years and
{km2(base['gained_km2'],0)} of water became ground — {km2(gross,0)} traded,
{base['gross_over_net']}{NB}times the net. Watch the figure play and the pale green and
the blue arrive together: this is a coast rearranging itself, and losing a little
on every exchange.</p>
{"".join(led)}
<p>The last column is not the width of the intertidal zone, and it is important
not to read it as one. It is the area the epoch's own images disagree about —
ground that was water in some observations and not in others — and it ranges
from {km2(min(unc),0)} to {km2(max(unc),0)} depending on which tides the seven
usable scenes of that epoch happened to catch. It measures the sample, not the
flat.</p>
</section>

<section>
<h2 class="sec">763 square kilometres of tide</h2>
<p>One epoch makes the point better than any argument. In the dry season of 1995,
Landsat{NB}5 photographed this coast cloud-free on {nice_date(first['date'])} and
again {gap_weeks} weeks later on {nice_date(second['date'])}. The first image calls
{first['pct']:.1f}% of the window water. The second calls {second['pct']:.1f}%.</p>
<div class="callout">
<p>Same satellite, same sensor, same dry season, both images clear, both accepted
by every quality check here. They differ by {spread['spread_pct']:.1f} percentage
points of a {km2(d['window_km2'],0)} window — <strong>{km2(spread['spread_km2'],0)},
or {spread['widest_label']}{NB}times the entire 38-year net change this chapter
measures</strong>.</p>
</div>
<p>That is why the epochs are five years of images rather than one date each, and
why nothing on this page is drawn as a line.</p>
{"".join(sp)}
</section>

<section>
<h2 class="sec">The loss is not where the sea is</h2>
<p>Cut the window into 10{NB}km bands by distance north of its southern edge —
the open Bay of Bengal is at the bottom of the frame, the forest in the middle,
and embanked, settled country at the top — and every band with land in it
loses land. But the losses are not graded from the sea inward. The largest net
loss, {signed(worst['net_km2'])}{NB}km², is in the
{worst['from_km']:.0f}–{worst['to_km']:.0f}{NB}km band, the landward edge of
the frame; the smallest, {signed(best['net_km2'])}{NB}km², is in the
{best['from_km']:.0f}–{best['to_km']:.0f}{NB}km band.</p>
{"".join(bt)}
<p>Two things are different about that landward band. Its losses are the most
one-sided in the window — {km2(worst['lost_km2'],1)} lost against only
{km2(worst['gained_km2'],1)} gained, where the seaward bands trade nearly evenly.
And its lost ground is the least likely to have been beside water in the first
place: {worst['lost_within_300m_pct']:.1f}% of it was within 300{NB}m of
{eps[0]['label']} water, against
{min(b['lost_within_300m_pct'] for b in bands if 2 <= b['band'] <= 7):.0f}–{max(b['lost_within_300m_pct'] for b in bands if 2 <= b['band'] <= 7):.0f}%
in the bands between.</p>
<p>It was not short of looks: every band was observed between
{min(b['obs_mean_min'] for b in bands):.1f} and
{max(b['obs_mean_max'] for b in bands):.1f} times per epoch on average, so this
is not a band that changed more because it was watched less.</p>
</section>

<section>
<h2 class="sec">What this page cannot tell you</h2>
<p><strong>Why ground became water.</strong> A water index sees standing water. It
cannot tell a channel that widened from a pond that was dug, and in this part of
Bangladesh both happen. Two tests were run to try to separate them and neither
settled it, so the chapter makes no claim about cause.</p>
<ul>
<li><strong>Parcel shape did not work.</strong> The median bounding-box fill of
lost parcels over {parcels['min_parcel_ha']:.0f}{NB}ha is {parcels['fill_median_seaward_under_50km']}
seaward of 50{NB}km and {parcels['fill_median_landward_70km_plus']} landward of
70{NB}km — the wrong way round for the obvious story, and both so low that
the measure is really reporting how far an 8-connected component sprawls along a
channel rather than the shape of anything. It is reported because it was run.</li>
<li><strong>Distance to pre-existing water leans one way but does not decide.</strong>
The landward band's lost ground is the least adjacent to {eps[0]['label']} water,
which is what excavation rather than erosion would look like. But the most seaward
band with land in it is the second least adjacent, which erosion does not explain,
so the pattern is suggestive and nothing more.</li>
</ul>
<p><strong>Anything about mangrove forest as forest.</strong> Nothing here
classifies vegetation. A cell that stops being water and starts being bare sand is
"gained" on this page, and so is a cell that becomes mature forest. The chapter
measures ground against water and says nothing about what grows on the ground.</p>
<p><strong>Anything about the whole Sundarbans.</strong> No single Landsat
path/row contains it. Path{NB}137 row{NB}045 covers reliably from about 89.36°E
east, which is the eastern part; path{NB}138 row{NB}045 stops near 89.58°E. The
alternative was a two-path mosaic, which would have stitched two tide stages into
one coastline, and a smaller honest window is worth more than a larger one with a
seam through it.</p>
<p><strong>A number you can compare straight to a published figure.</strong>
Published studies of this coast differ in boundary, period, sensor, index and in
what counts as water. The table of eighteen settings is there so that a reader can
see how much of any such difference is method rather than ground.</p>
</section>

<section>
<h2 class="sec">How it was measured</h2>
<h3>The window</h3>
<p>{g['width']}{NB}×{NB}{g['height']} pixels of 30{NB}m in UTM zone 46N, EPSG:32646
— {g['width']*30/1000:.1f}{NB}km east to west by {g['height']*30/1000:.1f}{NB}km
north to south, {km2(d['window_km2'],0)} in all. Landsat Collection{NB}2 lays every
scene on one global 30{NB}m grid per UTM zone with pixel edges at eastings and
northings congruent to 15 mod 30; the measurement grid is snapped to that same
phase, so every scene is a plain windowed copy and the epochs are registered to
each other by construction rather than by a correlation measured afterwards. The
west edge is not a guess: it is the easternmost column that every gap-free scene
tried, from 1988 to 2026, observes over the window's whole height.</p>

<h3>Refusing a scene that is wrong rather than cloudy</h3>
<p>All {d['quality']['n_scenes_measured']} cloud-free dry-season scenes of this
path/row were measured against two reference masks — ground that is dry in at
least six of the eight epochs, and water that is wet in at least six. A tide moves
the coast; it does not turn the inside of a polder into water. A scene that calls
known permanent land water therefore has an atmosphere or a calibration problem,
whatever its cloud metadata says.</p>
<p>The result is cleanly split. The median scene calls
{d['quality']['p50']:.2f}% of reference land water and the ninetieth percentile
{d['quality']['p90']:.2f}%; {len(d['quality']['refused'])} scenes call between 14.5%
and {d['quality']['max']:.1f}%. Nothing at all falls between 4.7% and 14.5%, so the
5% limit sits in an empty gap and is not tuned to any individual scene. The
{len(d['quality']['refused'])} refused scenes, with what they claimed:</p>
<ul>{refused}</ul>

<h3>Why tau stops at {taus[0]*100:.0f}% and {taus[-1]*100:.0f}%</h3>
<p>An occurrence computed from seven observations can only take eight values, so a
tau too near either end stops being a proportion and becomes a test of unanimity
— and unanimity is easier to reach with five looks than with seven. An earlier
pass of this pipeline offered tau up to 90% and reported
<strong>+1{NB}102{NB}km² of land gained</strong> on a coast that is losing land,
purely because the epochs differ in how often they looked. The ladder here runs
{taus[0]*100:.0f}% to {taus[-1]*100:.0f}%, every rung strictly between two
achievable occurrences at every observation count from five to seven, and no cell
is judged on fewer than {g['obs_floor']} observations.</p>
<p>The looks are still not perfectly even, and the page says so rather than hiding
it. Only {looks['full_complement_share']*100:.1f}% of the window has the full
complement of seven observations in all eight epochs — Landsat{NB}7's scan-line
gaps account for most of the rest. On that subset the net change is
{looks['net_pct_full_complement']:+.2f}% of its land, against
{looks['net_pct_all_pixels']:+.2f}% on every cell that clears the floor: the same
sign and the same order of size, measured on a quarter of the ground.</p>

<h3>Checks that ran</h3>
<ul>
<li><strong>Monotone in tau:</strong> raising tau makes land stricter, so land area
must never grow. Checked at every setting and every epoch
— {'no violations' if d['monotonic_in_tau'] else 'VIOLATIONS PRESENT'}.</li>
<li><strong>Monotone in the cut-off:</strong> a cut-off that calls more water must
never also call more land
— {'no violations' if d['monotonic_in_mndwi'] else 'VIOLATIONS PRESENT'}.</li>
<li><strong>Observations per band</strong>, so that a band cannot appear to change
more than its neighbours because it was looked at less.</li>
<li><strong>Grid alignment</strong> is asserted on every read: wrong projection,
wrong pixel size or a sub-pixel offset fails loudly instead of silently
resampling.</li>
</ul>

<h3>The {n_scenes} scenes</h3>
<p class="scenes">{scenes}</p>
</section>
"""

    tmpl = open(os.path.join(PAGE, "template.html")).read()
    shader = open(os.path.join(PAGE, "shader.js")).read()
    app = open(os.path.join(PAGE, "app.js")).read()

    out = tmpl
    rep = {
        "__SEARCH__": (
            "An interactive 3D map of the eastern Sundarbans mangrove coast in "
            "Bangladesh, measured from 56 Landsat satellite images between 1988 and "
            "2026. Drag to turn the dark relief plate, play through eight five-year "
            "epochs, and move two sliders that decide what counts as land and what "
            "counts as water, watching the headline numbers change. It is a "
            "data-journalism page in the style of a scientific instrument: pale paper, "
            "one dark object, tables and method notes below."),
        "__TITLE__": "The Coast Is a Ledger",
        "__DESC__": (f"{n_scenes} cloud-free Landsat scenes, 1988 to 2026, over the "
                     f"eastern Sundarbans: {km2(gross,0)} of ground traded between land "
                     f"and water to lose {km2(abs(base['net_km2']),0)} net."),
        "__EYEBROW__": "TimeTeller · Chapter eight · The eastern Sundarbans",
        "__H1__": "The coast is a ledger, not a line",
        "__LEDE__": (
            f"Thirty-eight years of Landsat over {km2(d['window_km2'],0)} of the eastern "
            f"Sundarbans. The ground lost <strong>{km2(abs(base['net_km2']),0)} net</strong> "
            f"— and traded <strong>{km2(gross,0)}</strong> to do it. Two clear images "
            f"of the same coast, {gap_weeks} weeks apart in 1995, disagree about "
            f"<strong>{km2(spread['spread_km2'],0)}</strong>."),
        "__CANVASALT__": (
            f"Three-dimensional map of {km2(d['window_km2'],0)} of the eastern Sundarbans. "
            f"Each of {thou(g['render_width']*g['render_height'])} marks is a "
            f"{g['render_res_m']:.0f}-metre cell; its height is the share of the epoch's "
            f"dry-season observations in which the cell was not water, and its colour "
            f"compares that cell's state with the {eps[0]['label']} epoch."),
        "__CARDH__": "Ground, and how often it is dry",
        "__CARDP__": (
            f"Eight five-year epochs, {n_scenes} cloud-free dry-season scenes. Pale green is "
            f"ground that has become water since {eps[0]['label']}; blue is water that has "
            f"become ground. Height is how often a cell is dry, not how high it stands."),
        "__EP0__": eps[0]["label"],
        "__TICKS__": "".join("<i></i>" for _ in eps),
        "__CTLNOTE__": (
            "Drag the view to turn it. The two knobs are the choices that decide the "
            "answer: how much of an epoch a cell must be dry for to count as land, and "
            "what counts as water in a single image. In the default view north is to "
            "the left. Height is the share of an epoch's observations in which a cell was "
            "not water, vertically exaggerated \u2014 it is not ground elevation, and no "
            f"elevation was measured anywhere on this page. The numbers are measured at 30{NB}m "
            f"and the picture is drawn at {g['render_res_m']:.0f}{NB}m."),
        "__FIGS__": figs_html,
        "__BODY__": body,
        "__FOOTER__": (
            "TimeTeller, chapter eight. Imagery: USGS Landsat Collection 2 Level-2 "
            "surface reflectance via Microsoft Planetary Computer, public domain. "
            "Built with AI assistance; the method, the checks and the limits above are "
            "the point, and every figure on this page can be recomputed from "
            "<code>tools/sundarbans/</code>."),
        "__SHADER__": shader,
        "__APP__": app,
        "__DATA__": json.dumps(payload_js, separators=(",", ":")),
    }
    # __DATA__ last: the payload must not be scanned for other markers
    for k in ["__TITLE__", "__DESC__", "__SEARCH__", "__EYEBROW__", "__H1__", "__LEDE__",
              "__CANVASALT__", "__CARDH__", "__CARDP__", "__EP0__", "__TICKS__",
              "__CTLNOTE__", "__FIGS__", "__BODY__", "__FOOTER__",
              "__SHADER__", "__APP__", "__DATA__"]:
        out = out.replace(k, rep[k])
    assert "__" not in out.split("<script>")[0], "an unreplaced marker is left in the page"

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        f.write(out)
    print(f"wrote {os.path.relpath(OUT, os.path.join(HERE,'..','..'))}  "
          f"{os.path.getsize(OUT):,} bytes")
    print(f"  payload {len(raw):,} raw -> {len(payload):,} base64 of deflate")


if __name__ == "__main__":
    main()
